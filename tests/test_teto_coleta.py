"""Teto de parede por requisição, por coletor e da coleta inteira.

Regressão 22/12/2026: crédito (14 séries x 3 tentativas, timeout só de
ociosidade) e balança BCB pingando devagar seguravam a coleta >15 min.
"""
import json
import signal
import time

import pandas as pd
import pytest
import requests

import atualiza_dados_pesados
import credito_bcb
from http_teto import get_com_teto


class _RespPingando:
    """Servidor que pinga 1 pedaço a cada 0,2s sem nunca calar."""

    status_code = 200
    headers = {}
    encoding = "utf-8"
    url = "https://api.bcb.gov.br/fake"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, chunk_size=16384):
        while True:
            time.sleep(0.2)
            yield b"x"


def test_get_com_teto_corta_servidor_pingando():
    inicio = time.monotonic()
    with pytest.raises(requests.Timeout):
        get_com_teto("https://api.bcb.gov.br/fake", teto_total_s=0.5,
                     tentativas=2, get=lambda *a, **k: _RespPingando())
    # 2 tentativas x 0,5s + pausa: longe dos minutos do timeout ocioso.
    assert time.monotonic() - inicio < 3.0


def test_get_com_teto_4xx_nao_retenta_e_devolve():
    chamadas = []

    class _Resp404(_RespPingando):
        status_code = 404

        def iter_content(self, chunk_size=16384):
            yield b"nao achei"

    def fake_get(*a, **k):
        chamadas.append(1)
        return _Resp404()

    resp = get_com_teto("https://x/fake", teto_total_s=5, tentativas=2,
                        get=fake_get)
    assert resp.status_code == 404
    assert len(chamadas) == 1
    with pytest.raises(requests.HTTPError):
        resp.raise_for_status()


def test_credito_prazo_estourado_pula_e_confessa(monkeypatch):
    monkeypatch.setattr(
        credito_bcb, "baixar_serie_credito",
        lambda chave: (_ for _ in ()).throw(AssertionError("não devia baixar")))
    with pytest.raises(RuntimeError, match="prazo do coletor"):
        credito_bcb.atualizar_credito_bcb(prazo_s=0)


@pytest.mark.skipif(not hasattr(signal, "SIGALRM"), reason="SIGALRM é Unix")
def test_teto_da_coleta_corta_e_publica_o_resto(monkeypatch, tmp_path):
    df = pd.DataFrame({"valor": [1.0]})
    ibc_csv = tmp_path / "ibcbr.csv"
    ibc_csv.write_text("data,valor\n2026-12-01,1.0\n", encoding="utf-8")
    retornos = {
        "atualizar_cache_curto_prazo": {"ok": ["selic"], "falhas": {}},
        "atualizar_cache_focus": None,
        "atualizar_todas_as_curvas": None,
        "atualizar_historico_ibovespa": df,
        "atualizar_cache_tesouro_bruto": df,
        "atualizar_csv_balanca_comercial": None,
        "atualizar_divida_bruta_csv": df,
        "atualizar_resultado_primario_csv": df,
        "atualizar_pnad_desemprego_csv": df,
        "atualizar_caged_saldo_brasil_csv": df,
        "atualizar_ipca_mensal_csv": df,
        "atualizar_ipca15_mensal_csv": df,
        "importar_sondagens_fgv_csv_wide": None,
        "atualizar_fgv_indice": None,
        "rebuild_sondagens_fgv_consolidado": None,
        "atualizar_ibcbr_csv": str(ibc_csv),
        "atualizar_pim_csv": df, "atualizar_pms_csv": df,
        "atualizar_pmc_csv": df, "atualizar_pib_trimestral_csv": df,
        "atualizar_nucleos_externo": {"serie": df},
        "atualizar_divida_dpf": df,
        "atualizar_noticias_multifonte_csv": df,
        "atualizar_mercados_globais_csv": df,
        "atualizar_spread_10y": df,
        "atualizar_agenda_releases_csv": (tmp_path / "a.csv", tmp_path / "s.json"),
        "validar_status_agenda_releases_ou_erro": None,
    }
    chamadas = []
    for nome, retorno in retornos.items():
        def fake(_nome=nome, _retorno=retorno, **kwargs):
            chamadas.append(_nome)
            return _retorno
        monkeypatch.setattr(atualiza_dados_pesados, nome, fake)

    def credito_travado():
        chamadas.append("atualizar_credito_bcb")
        time.sleep(30)

    monkeypatch.setattr(atualiza_dados_pesados, "atualizar_credito_bcb",
                        credito_travado)
    status_path = tmp_path / "status_coleta.json"
    monkeypatch.setattr(atualiza_dados_pesados, "STATUS_COLETA_PATH",
                        status_path)
    monkeypatch.setenv("COLETA_TETO_S", "0.5")

    inicio = time.monotonic()
    assert atualiza_dados_pesados.main() == 0  # parcial publica o resto
    assert time.monotonic() - inicio < 5.0
    assert "atualizar_noticias_multifonte_csv" not in chamadas
    status = json.loads(status_path.read_text(encoding="utf-8"))
    assert status["status"] == "parcial"
    assert any(f["coletor"] == "Teto da coleta" for f in status["falhas"])
