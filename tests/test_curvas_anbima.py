"""Curva ANBIMA: data efetiva, tolerância de prazo e ausência declarada.

Regra: curva sem data no arquivo (ou com data futura) fica fora da
coleta — nunca é datada como hoje. Vértice fora do range ou separado
por buraco maior que a tolerância não é inventado.
"""
from datetime import date

import pandas as pd
import pytest

import curvas_anbima as ca


def _texto_anbima(data_linha: str | None) -> str:
    cabecalho = [
        "Estrutura a Termo das Taxas de Juros Estimada",
        data_linha or "sem data nesta linha",
        "parametros",
        "parametros",
        "parametros",
    ]
    vertices = [
        "126;3,50;13,50;9,66",
        "252;5,50;13,45;7,54",
        "1.260;7,40;13,97;6,12",
        "2.394;7,35;14,15;6,34",
    ]
    return "\n".join(cabecalho + vertices)


class _Resp:
    def __init__(self, text):
        self.text = text
        self.status_code = 200

    def raise_for_status(self):
        return None


def _baixar(monkeypatch, texto):
    import http_teto
    monkeypatch.setattr(ca, "ALLOW_NETWORK", True)
    # O download passa por http_teto.get_com_teto (import local em
    # curvas_anbima); mockar requests.get não intercepta mais.
    monkeypatch.setattr(http_teto, "get_com_teto",
                        lambda *a, **k: _Resp(texto))
    monkeypatch.setattr(ca, "_hoje_brt", lambda: date(2026, 12, 21))
    return ca._baixar_curva_zero_ultima()


def test_curva_com_data_e_datada_pelo_arquivo(monkeypatch, tmp_path):
    monkeypatch.setattr(ca, "BASE_DIR", str(tmp_path))
    df = _baixar(monkeypatch, _texto_anbima("Data de referência: 18/12/2026"))
    assert not df.empty
    assert set(df["data_curva"]) == {date(2026, 12, 18)}
    assert 2394 in set(df["PRAZO_DU"])


def test_curva_sem_data_nao_e_datada_como_hoje(monkeypatch, tmp_path):
    monkeypatch.setattr(ca, "BASE_DIR", str(tmp_path))
    df = _baixar(monkeypatch, _texto_anbima(None))
    assert df.empty


def test_curva_com_data_futura_fica_fora(monkeypatch, tmp_path):
    monkeypatch.setattr(ca, "BASE_DIR", str(tmp_path))
    df = _baixar(monkeypatch, _texto_anbima("Data de referência: 22/12/2026"))
    assert df.empty


def test_append_sem_data_curva_nao_grava(monkeypatch, tmp_path):
    destino = tmp_path / "curvas_anbima_full.csv"
    monkeypatch.setattr(ca, "PATH_FULL", str(destino))
    monkeypatch.setattr(ca, "_hoje_brt", lambda: date(2026, 12, 21))
    ca._append_historico_full(pd.DataFrame(
        {"PRAZO_DU": [126], "TAXA_PREF": [13.5], "TAXA_IPCA": [3.5]}))
    ca._append_historico_full(pd.DataFrame(
        {"data_curva": [None], "PRAZO_DU": [126],
         "TAXA_PREF": [13.5], "TAXA_IPCA": [3.5]}))
    assert not destino.exists()


def test_vertice_exato_e_interpolacao_curta():
    df = pd.DataFrame(
        {"PRAZO_DU": [1008, 1260, 1512],
         "TAXA_PREF": [13.8, 14.0, 14.1]})
    assert ca._extrair_vertice_dia(df, 5, "TAXA_PREF") == pytest.approx(14.0)
    # 4 anos = 1008 exato; 5 anos dentro da grade.
    assert ca._extrair_vertice_dia(df, 4, "TAXA_PREF") == pytest.approx(13.8)


def test_vertice_fora_do_range_nao_extrapola():
    # Curva usual termina em 2.394 DU (9,5a): 10a/15a não são inventados
    # a partir do último vértice.
    df = pd.DataFrame(
        {"PRAZO_DU": [126, 1260, 2394],
         "TAXA_PREF": [13.5, 14.0, 14.15]})
    assert ca._extrair_vertice_dia(df, 10, "TAXA_PREF") is None
    assert ca._extrair_vertice_dia(df, 15, "TAXA_PREF") is None


def test_vertice_buraco_maior_que_tolerancia_nao_interpola():
    df = pd.DataFrame(
        {"PRAZO_DU": [252, 2520],
         "TAXA_PREF": [13.4, 14.2]})
    assert ca._extrair_vertice_dia(df, 5, "TAXA_PREF") is None


def test_vertice_com_taxa_ausente_nao_usa_vizinho():
    df = pd.DataFrame(
        {"PRAZO_DU": [1008, 1260, 1512],
         "TAXA_PREF": [13.8, None, 14.1]})
    # Sem o ponto de 5a, o intervalo 1008-1512 (504 DU) passa da
    # tolerância: ausência, não interpolação por cima do buraco.
    assert ca._extrair_vertice_dia(df, 5, "TAXA_PREF") is None
