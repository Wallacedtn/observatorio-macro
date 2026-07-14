import pandas as pd
import pytest

import credito_bcb
from credito_bcb import (
    SERIES_CREDITO,
    _normalizar_dataframe,
    resumir_serie_credito,
    salvar_serie_credito,
)


def test_series_credito_usam_codigos_oficiais_esperados():
    codigos = {chave: meta["codigo"] for chave, meta in SERIES_CREDITO.items()}
    assert codigos == {
        "saldo_total": 20539,
        "credito_pib": 20622,
        "saldo_pj": 20540,
        "saldo_pf": 20541,
        "concessoes_pj": 20632,
        "concessoes_pf": 20633,
        "juros_total": 20714,
        "juros_pj": 20715,
        "juros_pf": 20716,
        "spread_total": 20783,
        "inadimplencia_total": 21082,
        "inadimplencia_pf": 21084,
        "inadimplencia_pj": 21083,
        "comprometimento_renda": 29265,
    }


def test_resumo_calcula_variacoes_mensal_e_em_12_meses():
    df = pd.DataFrame(
        {
            "data": pd.date_range("2024-01-01", periods=13, freq="MS"),
            "valor": list(range(100, 113)),
        }
    )

    resumo = resumir_serie_credito(df)

    assert resumo["valor"] == 112.0
    assert resumo["valor_anterior"] == 111.0
    assert resumo["valor_12m"] == 100.0
    assert resumo["var_mensal_pp"] == 1.0
    assert resumo["var_12m_pp"] == 12.0
    assert resumo["var_12m_pct"] == pytest.approx(12.0)


def test_resumo_vazio_e_seguro():
    resumo = resumir_serie_credito(pd.DataFrame())
    assert resumo["valor"] is None
    assert resumo["data"] is None


def test_data_iso_nao_inverte_mes_e_dia():
    df = _normalizar_dataframe(pd.DataFrame({"data": ["2026-05-01"], "valor": [1]}))
    assert df.iloc[0]["data"] == pd.Timestamp("2026-05-01")


def test_salvar_serie_nao_substitui_cache_por_referencia_mais_antiga(tmp_path, monkeypatch):
    monkeypatch.setattr(credito_bcb, "DATA_CREDITO_DIR", tmp_path)
    recente = pd.DataFrame({"data": ["2026-05-01"], "valor": [100]})
    antiga = pd.DataFrame({"data": ["2026-04-01"], "valor": [99]})

    path = salvar_serie_credito("saldo_total", recente)
    with pytest.raises(RuntimeError, match="cache preservado"):
        salvar_serie_credito("saldo_total", antiga)

    salvo = pd.read_csv(path)
    assert salvo.iloc[-1]["data"] == "2026-05-01"
    assert salvo.iloc[-1]["valor"] == 100
    assert not path.with_suffix(path.suffix + ".tmp").exists()
