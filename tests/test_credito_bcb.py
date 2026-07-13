import pandas as pd
import pytest

from credito_bcb import SERIES_CREDITO, _normalizar_dataframe, resumir_serie_credito


def test_series_credito_usam_codigos_oficiais_esperados():
    codigos = {chave: meta["codigo"] for chave, meta in SERIES_CREDITO.items()}
    assert codigos == {
        "saldo_total": 20539,
        "credito_pib": 20622,
        "juros_total": 20714,
        "spread_total": 20783,
        "inadimplencia_total": 21082,
        "inadimplencia_pf": 21084,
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
