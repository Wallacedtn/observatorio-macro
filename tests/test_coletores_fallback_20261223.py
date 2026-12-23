# -*- coding: utf-8 -*-
"""Frente 6 (23/12/2026): coletores que falharam no CI.

SIDRA 403 (IPCA/IPCA-15/PIM/PMS/PMC/PIB/PNAD), Tesouro/DPF timeout
em CSV de 12-15 MB, Caged/IpeaData timeout. Correções: fallback
oficial servicodados -> SGS onde conferido, 1 requisição SIDRA por
série de atividade, tetos compatíveis com o tamanho do CSV, sem
retry do zero quando o teto estoura já transferindo, anti-regressão
antes de gravar, aviso de fallback confessado no status.

Roda sem pytest: ``python3 tests/test_coletores_fallback_20261223.py``
(também coletável pelo pytest quando houver).
"""
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import requests

import atividade_ibge
import caged_saldo_brasil
import dados_macro_fiscal_br as fiscal
import http_teto
import ibge_fallback
import ipca_ibge
import tesouro_direto
from http_teto import get_com_teto


class _Patch:
    """monkeypatch manual (sem pytest)."""

    def __init__(self):
        self._orig = []

    def set(self, obj, nome, valor):
        self._orig.append((obj, nome, getattr(obj, nome)))
        setattr(obj, nome, valor)

    def desfaz(self):
        for obj, nome, valor in reversed(self._orig):
            setattr(obj, nome, valor)
        self._orig.clear()


class _Resp:
    encoding = "utf-8"
    headers = {}

    def __init__(self, status=200, corpo=b"[]", url="https://x/fake"):
        self.status_code = status
        self._corpo = corpo
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, chunk_size=16384):
        yield self._corpo

    def json(self):
        return json.loads(self._corpo)


def _serie_mensal(n=60, fim="2026-11-01"):
    datas = pd.date_range(end=fim, periods=n, freq="MS")
    return pd.DataFrame({"data": datas, "valor": [0.3] * n})


# ---------------------------------------------------------------- http_teto
def test_pacing_inclui_ipeadata_e_ibge_espacado():
    assert http_teto.PACING_POR_HOST["www.ipeadata.gov.br"] >= 1.0
    assert http_teto.PACING_POR_HOST["apisidra.ibge.gov.br"] >= 1.0
    assert http_teto.PACING_POR_HOST["servicodados.ibge.gov.br"] >= 1.0


def test_teto_estourado_transferindo_nao_retenta_do_zero():
    chamadas = []

    class _Lento(_Resp):
        def iter_content(self, chunk_size=16384):
            yield b"x" * 100000
            time.sleep(1.2)  # teto minimo do get_com_teto e 1s
            yield b"y"

    def fake_get(url, **kwargs):
        chamadas.append(kwargs)
        return _Lento()

    try:
        get_com_teto("https://www.tesourotransparente.gov.br/fake",
                     teto_total_s=1.0, tentativas=2,
                     timeout_conexao_s=10.0, get=fake_get)
        raise AssertionError("devia estourar o teto")
    except requests.Timeout as erro:
        assert "100000 bytes" in str(erro)
        assert "connect 10s" in str(erro)
    assert len(chamadas) == 1  # não recomeçou o download do zero
    assert chamadas[0]["timeout"] == (10.0, http_teto.TIMEOUT_LEITURA_S)


def test_connect_timeout_retenta():
    chamadas = []

    def fake_get(url, **kwargs):
        chamadas.append(1)
        if len(chamadas) < 2:
            raise requests.ConnectTimeout("connect estourou")
        return _Resp(200, b'[{"ok": 1}]')

    resp = get_com_teto("https://www.ipeadata.gov.br/fake",
                        teto_total_s=5, tentativas=3, get=fake_get)
    assert resp.status_code == 200
    assert len(chamadas) == 2


# ---------------------------------------------------------------- IPCA
def test_ipca_cai_para_servicodados_e_registra_aviso():
    p = _Patch()
    ibge_fallback.AVISOS_FALLBACK.clear()
    try:
        p.set(ipca_ibge, "_baixar_ipca_sidra",
              lambda: (_ for _ in ()).throw(
                  requests.HTTPError("403 para apisidra")))
        linhas = [{"periodo": d.strftime("%Y%m"), "valor": 0.3,
                   "categoria": ""}
                  for d in pd.date_range(end="2026-11-01", periods=60,
                                         freq="MS")]
        p.set(ibge_fallback, "baixar_agregado_ibge",
              lambda *a, **k: {"63": linhas})
        df = ipca_ibge.baixar_ipca_mensal_ultimos_anos()
        assert len(df) == 60
        assert any("servicodados" in a
                   for a in ibge_fallback.AVISOS_FALLBACK)
    finally:
        p.desfaz()


def test_ipca15_cai_para_sgs_quando_ibge_bloqueia():
    p = _Patch()
    ibge_fallback.AVISOS_FALLBACK.clear()
    try:
        p.set(ipca_ibge, "_baixar_ipca15_sidra",
              lambda: (_ for _ in ()).throw(
                  requests.HTTPError("403 para apisidra")))
        p.set(ibge_fallback, "baixar_agregado_ibge",
              lambda *a, **k: (_ for _ in ()).throw(
                  requests.HTTPError("403 servicodados")))
        p.set(ibge_fallback, "baixar_serie_sgs",
              lambda codigo, meses=61: _serie_mensal(61, "2026-12-01"))
        df = ipca_ibge.baixar_ipca15_mensal_ultimos_anos()
        assert df["data"].max() == pd.Timestamp("2026-12-01")
        assert any("SGS/BCB 7478" in a
                   for a in ibge_fallback.AVISOS_FALLBACK)
    finally:
        p.desfaz()


def test_ipca_todas_as_vias_falham_nomeando():
    p = _Patch()
    try:
        for alvo, nome in ((ipca_ibge, "_baixar_ipca_sidra"),):
            p.set(alvo, nome, lambda: (_ for _ in ()).throw(
                requests.HTTPError("403 sidra")))
        p.set(ibge_fallback, "baixar_agregado_ibge",
              lambda *a, **k: (_ for _ in ()).throw(
                  requests.HTTPError("403 sd")))
        p.set(ibge_fallback, "baixar_serie_sgs",
              lambda *a, **k: (_ for _ in ()).throw(
                  requests.Timeout("sgs timeout")))
        try:
            ipca_ibge.baixar_ipca_mensal_ultimos_anos()
            raise AssertionError("devia falhar")
        except RuntimeError as erro:
            msg = str(erro)
            assert "SIDRA" in msg and "servicodados" in msg \
                and "SGS 433" in msg
    finally:
        p.desfaz()


def test_ipca_validar_nao_regride_cache():
    with tempfile.TemporaryDirectory() as tmp:
        cache = Path(tmp) / "ipca.csv"
        _serie_mensal(60, "2026-11-01").to_csv(cache, index=False)
        try:
            ipca_ibge._validar_e_salvar(
                _serie_mensal(60, "2026-10-01"), cache, "IPCA")
            raise AssertionError("devia preservar o cache")
        except RuntimeError as erro:
            assert "cache preservado" in str(erro)


# ---------------------------------------------------------------- atividade
def _linhas_sidra_3vars():
    linhas = [{"D2C": "variavel", "D3C": "periodo", "V": "valor"}]
    for var in ("11601", "11603", "11604"):
        for periodo in ("202609", "202610"):
            linhas.append({"D2C": var, "D3C": periodo, "V": "0,5"})
    return linhas


def test_pim_uma_requisicao_sidra_para_3_metricas():
    p = _Patch()
    chamadas = []
    try:
        def fake_retry(url, **kwargs):
            chamadas.append(url)
            return _Resp(200, json.dumps(_linhas_sidra_3vars()).encode())

        p.set(atividade_ibge, "ALLOW_NETWORK", True)
        p.set(atividade_ibge, "_get_with_retry", fake_retry)
        df = atividade_ibge._montar_3_metricas(
            "PIM-PF", 8888, (11601, 11603, 11604),
            "c544/129314", "544[129314]")
        assert len(chamadas) == 1
        assert "v/11601,11603,11604" in chamadas[0]
        assert list(df.columns) == ["data", "var_mom", "acum_ano",
                                    "acum_12m"]
        assert len(df) == 2
    finally:
        p.desfaz()


def test_pim_fallback_servicodados():
    p = _Patch()
    ibge_fallback.AVISOS_FALLBACK.clear()
    try:
        p.set(atividade_ibge, "_get_with_retry",
              lambda *a, **k: (_ for _ in ()).throw(
                  requests.HTTPError("403 apisidra")))
        linhas = {str(v): [{"periodo": "202610", "valor": 0.5,
                            "categoria": "129314"}]
                  for v in (11601, 11603, 11604)}
        p.set(ibge_fallback, "baixar_agregado_ibge",
              lambda *a, **k: linhas)
        df = atividade_ibge._montar_3_metricas(
            "PIM-PF", 8888, (11601, 11603, 11604),
            "c544/129314", "544[129314]")
        assert df.iloc[-1]["var_mom"] == 0.5
        assert any("PIM-PF" in a and "servicodados" in a
                   for a in ibge_fallback.AVISOS_FALLBACK)
    finally:
        p.desfaz()


def test_pib_fallback_servicodados():
    p = _Patch()
    ibge_fallback.AVISOS_FALLBACK.clear()
    try:
        p.set(atividade_ibge, "_get_json",
              lambda url: (_ for _ in ()).throw(
                  requests.HTTPError("403 apisidra")))
        linhas = {}
        for var in ("6561", "6562", "6564"):
            linhas[var] = [
                {"periodo": "202603", "valor": 1.0, "categoria": cat}
                for cat in ("90707", "93404", "93406", "93407", "93408")]
        p.set(ibge_fallback, "baixar_agregado_ibge",
              lambda *a, **k: linhas)
        with tempfile.TemporaryDirectory() as tmp:
            df = atividade_ibge.atualizar_pib_trimestral_csv(
                Path(tmp) / "pib.csv")
        assert df.iloc[-1]["pib_yoy"] == 1.0
        assert any("PIB" in a for a in ibge_fallback.AVISOS_FALLBACK)
    finally:
        p.desfaz()


# ---------------------------------------------------------------- PNAD/Caged
def test_pnad_rotulos_iguais_ao_cache():
    df = fiscal._pnad_df_de_codigos([(202610, 5.1), (202601, 5.4)])
    assert list(df["periodo_label"]) == ["nov-dez-jan 2026",
                                         "ago-set-out 2026"]
    assert list(df["tri_key"]) == ["nov-dez-jan", "ago-set-out"]


def test_pnad_fallback_sgs():
    p = _Patch()
    ibge_fallback.AVISOS_FALLBACK.clear()
    try:
        p.set(ibge_fallback, "baixar_agregado_ibge",
              lambda *a, **k: (_ for _ in ()).throw(
                  requests.HTTPError("403 sd")))
        sgs = _serie_mensal(60, "2026-10-01")
        sgs["valor"] = 5.1
        p.set(ibge_fallback, "baixar_serie_sgs",
              lambda codigo, meses=200: sgs)
        df = fiscal._baixar_pnad_fallback(
            requests.HTTPError("403 sidra"))
        assert df.iloc[-1]["periodo_label"] == "ago-set-out 2026"
        assert any("24369" in a for a in ibge_fallback.AVISOS_FALLBACK)
    finally:
        p.desfaz()


def test_caged_https_e_anti_regressao():
    assert caged_saldo_brasil.IPEADATA_URL.startswith("https://")
    p = _Patch()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "caged.csv"
            pd.DataFrame({"data": ["2026-10-01"],
                          "valor": [3271.0]}).to_csv(cache, index=False)
            p.set(caged_saldo_brasil, "CSV_CAGED_SALDO", cache)
            p.set(caged_saldo_brasil, "baixar_caged_saldo_ipeadata",
                  lambda max_anos=10: pd.DataFrame(
                      {"data": [pd.Timestamp("2026-09-01")],
                       "valor": [1.0]}))
            try:
                caged_saldo_brasil.atualizar_caged_saldo_brasil_csv()
                raise AssertionError("devia preservar o cache")
            except RuntimeError as erro:
                assert "cache preservado" in str(erro)
    finally:
        p.desfaz()


# ---------------------------------------------------------------- Tesouro/DPF
def test_tesouro_nao_regride_cache():
    p = _Patch()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "td.csv"
            pd.DataFrame({"Data Base": ["22/12/2026"]}).to_csv(
                cache, index=False)
            p.set(tesouro_direto, "TD_DATA_PATH", cache)
            velho = pd.DataFrame({"Data Base": ["01/12/2026"]})
            try:
                tesouro_direto._validar_contra_cache(velho)
                raise AssertionError("devia preservar o cache")
            except RuntimeError as erro:
                assert "cache preservado" in str(erro)
    finally:
        p.desfaz()


def test_dpf_teto_compativel_com_csv_grande():
    import divida_dpf_tesouro as dpf
    capturado = []

    meta = json.dumps({"result": {"resources": [
        {"format": "CSV", "url": "https://www.tesourotransparente"
                                 ".gov.br/estoquedpf.csv"}]}}).encode()
    csv = ("Valor do Estoque;Mes do Estoque;Classe da Carteira\n"
           "9.500.000.000.000,00;10/2026;Mercado\n").encode()

    class _Sessao:
        @staticmethod
        def get(url, **kwargs):
            capturado.append((url, kwargs))
            corpo = meta if "package_show" in url else csv
            return _Resp(200, corpo, url=url)

    p = _Patch()
    try:
        p.set(dpf, "ALLOW_NETWORK", True)
        df = dpf.baixar(session=_Sessao)
        assert df.iloc[-1]["valor"] == 9.5
        # connect de 10s nas duas chamadas (CSV de 12,3 MB)
        assert all(k["timeout"][0] == 10.0 for _, k in capturado)
    finally:
        p.desfaz()


def test_status_coleta_confessa_avisos_de_fallback():
    # Importa o orquestrador; sem as deps do CI (icalendar/bs4 nao
    # estao neste ambiente), executa so _gravar_status_coleta/_agora
    # extraidos do arquivo real — o codigo testado e o mesmo.
    try:
        import atualiza_dados_pesados as orq
        gravar = orq._gravar_status_coleta
        dono_status = orq
    except ImportError:
        import ast
        fonte = (Path(__file__).resolve().parent.parent
                 / "atualiza_dados_pesados.py").read_text(encoding="utf-8")
        arvore = ast.parse(fonte)
        trechos = [ast.get_source_segment(fonte, no)
                   for no in arvore.body
                   if isinstance(no, ast.FunctionDef)
                   and no.name in ("_agora", "_gravar_status_coleta")]
        assert len(trechos) == 2
        from datetime import datetime
        from zoneinfo import ZoneInfo
        espaco = {"datetime": datetime,
                  "LOCAL_TZ": ZoneInfo("America/Sao_Paulo"),
                  "STATUS_COLETA_PATH": Path("status.json")}
        exec("\n\n".join(trechos), espaco)
        gravar = espaco["_gravar_status_coleta"]
        dono_status = type("O", (), espaco)
    p = _Patch()
    ibge_fallback.AVISOS_FALLBACK.clear()
    ibge_fallback.AVISOS_FALLBACK.append("IPCA: veio do servicodados")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            # _gravar le STATUS_COLETA_PATH do seu namespace global
            p.set(dono_status, "STATUS_COLETA_PATH",
                  Path(tmp) / "status.json")
            gravar.__globals__["STATUS_COLETA_PATH"] = \
                Path(tmp) / "status.json"
            payload = gravar([], 15)
            assert payload["status"] == "ok"
            assert payload["avisos"] == ["IPCA: veio do servicodados"]
            gravado = json.loads(
                (Path(tmp) / "status.json").read_text(encoding="utf-8"))
            assert gravado["avisos"] == payload["avisos"]
    finally:
        p.desfaz()
        ibge_fallback.AVISOS_FALLBACK.clear()


def test_download_resumivel_continua_por_range():
    from http_teto import get_com_teto_resumivel
    corpo_total = b"a" * 1000 + b"b" * 1000 + b"c" * 1000
    pedidos = []

    class _Parcial(_Resp):
        def __init__(self, inicio):
            super().__init__(206 if inicio else 200)
            self._inicio = inicio
            self.headers = {
                "Content-Range": f"bytes {inicio}-{len(corpo_total)-1}"
                                 f"/{len(corpo_total)}"}

        def iter_content(self, chunk_size=65536):
            # servidor lento: entrega 1000 bytes e cala ate o prazo
            yield corpo_total[self._inicio:self._inicio + 1000]
            time.sleep(1.2)
            yield b"tarde demais"

    def fake_get(url, **kwargs):
        faixa = (kwargs.get("headers") or {}).get("Range", "")
        inicio = int(faixa.split("=")[1].split("-")[0]) if faixa else 0
        pedidos.append(inicio)
        return _Parcial(inicio)

    resp = get_com_teto_resumivel(
        "https://www.tesourotransparente.gov.br/fake.csv",
        teto_total_s=30, teto_tentativa_s=1.0, get=fake_get)
    assert resp.content == corpo_total
    assert pedidos == [0, 1000, 2000]  # retomou, nao recomecou


def test_download_resumivel_sem_progresso_corta_nomeado():
    from http_teto import get_com_teto_resumivel
    chamadas = []

    def fake_get(url, **kwargs):
        chamadas.append(1)
        raise requests.ConnectTimeout("connect estourou")

    try:
        get_com_teto_resumivel(
            "https://www.tesourotransparente.gov.br/fake.csv",
            teto_total_s=30, teto_tentativa_s=1.0, get=fake_get)
        raise AssertionError("devia falhar nomeado")
    except requests.Timeout as erro:
        assert "resumível" in str(erro)
    assert len(chamadas) == 2  # duas sem progresso e corta


if __name__ == "__main__":
    testes = [(nome, fn) for nome, fn in sorted(globals().items())
              if nome.startswith("test_") and callable(fn)]
    falhas = 0
    for nome, fn in testes:
        try:
            fn()
            print(f"OK    {nome}")
        except Exception as exc:  # noqa: BLE001
            falhas += 1
            print(f"FALHA {nome}: {type(exc).__name__}: {exc}")
    print(f"\n{len(testes) - falhas}/{len(testes)} testes passaram")
    raise SystemExit(1 if falhas else 0)
