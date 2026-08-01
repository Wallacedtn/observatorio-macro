from __future__ import annotations

from datetime import date

import pandas as pd

from risco_brasil_spread_10y import (
    atualizar_spread_10y,
    carregar_risco_brasil_spread_10y,
    carregar_serie_10y_brasil_historica,
    carregar_serie_10y_eua_historica,
)


def test_diferencial_usa_apenas_datas_comuns_e_fontes_consolidadas(tmp_path) -> None:
    curvas = tmp_path / "curvas.csv"
    mercados = tmp_path / "mercados.csv"
    output = tmp_path / "diferencial.csv"

    pd.DataFrame(
        {
            "data_curva": ["2026-07-29", "2026-07-29", "2026-07-30", "2026-07-30"],
            "PRAZO_DU": [2394, 2520, 2394, 2520],
            "TAXA_PREF": [14.80, 14.90, 14.85, 15.00],
        }
    ).to_csv(curvas, index=False)
    pd.DataFrame(
        {
            "data": ["2026-07-28", "2026-07-29", "2026-07-30", "2026-07-31"],
            "ust_10y": [4.50, 4.55, 4.60, None],
        }
    ).to_csv(mercados, index=False)

    result = atualizar_spread_10y(curvas, mercados, output)

    assert result["data"].tolist() == ["2026-07-29", "2026-07-30"]
    assert result["br_10y"].tolist() == [14.9, 15.0]
    assert result["us10y"].tolist() == [4.55, 4.6]
    assert result["spread_pb"].round(1).tolist() == [1035.0, 1040.0]
    assert output.exists()


def test_loaders_rejeitam_linhas_incompletas(tmp_path) -> None:
    curvas = tmp_path / "curvas.csv"
    mercados = tmp_path / "mercados.csv"
    pd.DataFrame(
        {
            "data_curva": ["2026-07-30", "invalida"],
            "PRAZO_DU": [2520, 2520],
            "TAXA_PREF": [15.0, "-"],
        }
    ).to_csv(curvas, index=False)
    pd.DataFrame(
        {
            "data": ["2026-07-30", "2026-07-31"],
            "ust_10y": [4.6, None],
        }
    ).to_csv(mercados, index=False)

    brasil = carregar_serie_10y_brasil_historica(curvas)
    eua = carregar_serie_10y_eua_historica(mercados)

    assert len(brasil) == 1
    assert len(eua) == 1


def test_resumo_oculta_diferencial_defasado(tmp_path) -> None:
    path = tmp_path / "diferencial.csv"
    pd.DataFrame(
        {
            "data": ["2026-07-29", "2026-07-30"],
            "spread_pb": [1035.0, 1040.0],
        }
    ).to_csv(path, index=False)

    hidden = carregar_risco_brasil_spread_10y(path, max_age_days=1)
    visible = carregar_risco_brasil_spread_10y(
        path,
        max_age_days=(date.today() - date(2026, 7, 30)).days + 1,
    )

    assert hidden == (None, None, None, None, None, None, None)
    assert visible[0] == 1040.0
    assert visible[4] == 5.0
