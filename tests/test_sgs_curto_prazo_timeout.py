"""SGS curto prazo: teto total de tempo, retry limitado, série independente.

Regressão 22/12/2026: BCB pingando devagar segurou a coleta ~9 min (o
timeout do requests é ociosidade entre bytes, não total) e a falha derrubou
a publicação inteira. Agora: no máximo 2 tentativas com teto total por
série, e uma série falhando não impede as outras nem apaga o cache dela.
"""

import time

import pandas as pd
import pytest
import requests

import dados_curto_prazo_br as sgs


class _Resp:
    def __init__(self, chunks, status=200):
        self._chunks = chunks
        self.status_code = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def iter_content(self, chunk_size=65536):
        yield from self._chunks


def test_teto_total_corta_bcb_pingando(monkeypatch):
    monkeypatch.setattr(sgs, "SGS_TETO_TOTAL_S", 0.2)
    monkeypatch.setattr(sgs, "SGS_TENTATIVAS", 2)
    chamadas = []

    def pingando(url, timeout=None, stream=False):
        chamadas.append(timeout)
        def gen():
            for _ in range(100):
                time.sleep(0.05)
                yield b"x"
        return _Resp(gen())

    monkeypatch.setattr(sgs.requests, "get", pingando)
    inicio = time.monotonic()
    with pytest.raises(RuntimeError, match="teto"):
        sgs._get_sgs_json("https://api.bcb.gov.br/x", 432)
    # 2 tentativas x teto 0,2s (+ folga), nunca minutos.
    assert time.monotonic() - inicio < 3  # inclui 1s de backoff
    assert len(chamadas) == 2
    assert chamadas[0] == (sgs.SGS_TIMEOUT_CONEXAO_S, sgs.SGS_TIMEOUT_LEITURA_S)


def test_retry_limitado_e_sucesso_na_segunda(monkeypatch):
    tentativas = []

    def instavel(url, timeout=None, stream=False):
        tentativas.append(1)
        if len(tentativas) == 1:
            raise requests.ConnectTimeout("bcb lento")
        return _Resp([b'[{"data":"22/12/2026","valor":"13,75"}]'])

    monkeypatch.setattr(sgs.requests, "get", instavel)
    assert sgs._get_sgs_json("u", 432)[0]["valor"] == "13,75"
    assert len(tentativas) == 2


def test_http_4xx_nao_retenta(monkeypatch):
    chamadas = []
    monkeypatch.setattr(
        sgs.requests, "get",
        lambda url, timeout=None, stream=False: chamadas.append(1) or _Resp([], 404),
    )
    with pytest.raises(requests.HTTPError):
        sgs._get_sgs_json("u", 432)
    assert len(chamadas) == 1


def test_uma_serie_falha_outras_atualizam_e_cache_preservado(monkeypatch, tmp_path):
    df = pd.DataFrame({"data": pd.to_datetime(["2026-12-21"]), "valor": [1.0]})
    caminhos = {n: tmp_path / f"{n}.csv" for n in
                ("selic_meta_aa", "cdi_diario", "ptax_venda")}
    caminhos["selic_meta_aa"].write_text("data,valor\n2026-12-18,13.75\n")
    monkeypatch.setattr(sgs, "SGS_DIR", tmp_path)
    monkeypatch.setattr(sgs, "CAMINHO_SGS_SELIC", caminhos["selic_meta_aa"])
    monkeypatch.setattr(sgs, "CAMINHO_SGS_CDI", caminhos["cdi_diario"])
    monkeypatch.setattr(sgs, "CAMINHO_SGS_PTAX", caminhos["ptax_venda"])
    monkeypatch.setattr(sgs, "buscar_selic_meta_aa",
                        lambda **k: (_ for _ in ()).throw(TimeoutError("teto")))
    monkeypatch.setattr(sgs, "buscar_cdi_diario", lambda **k: df)
    monkeypatch.setattr(sgs, "buscar_ptax_venda", lambda: df)

    resultado = sgs.atualizar_cache_curto_prazo()

    assert resultado["ok"] == ["cdi_diario", "ptax_venda"]
    assert set(resultado["falhas"]) == {"selic_meta_aa"}
    # Cache anterior da série que falhou intacto; outras gravadas.
    assert "2026-12-18" in caminhos["selic_meta_aa"].read_text()
    assert caminhos["cdi_diario"].exists() and caminhos["ptax_venda"].exists()


def test_todas_falham_levanta(monkeypatch, tmp_path):
    monkeypatch.setattr(sgs, "SGS_DIR", tmp_path)
    for nome in ("buscar_selic_meta_aa", "buscar_cdi_diario", "buscar_ptax_venda"):
        monkeypatch.setattr(
            sgs, nome,
            lambda **k: (_ for _ in ()).throw(RuntimeError("bcb fora")))
    with pytest.raises(RuntimeError, match="todas as séries"):
        sgs.atualizar_cache_curto_prazo()
