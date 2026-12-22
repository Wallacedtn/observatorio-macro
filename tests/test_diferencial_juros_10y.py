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
            "ust_10y_data_ref": ["2026-07-28", "2026-07-29", "2026-07-30", "2026-07-31"],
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
            "ust_10y_data_ref": ["2026-07-30", "2026-07-31"],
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


def test_spread_pareia_pela_data_ref_nao_pela_coleta(tmp_path) -> None:
    """Snapshot de domingo repete o fechamento de sexta: o spread é de
    sexta (data_ref), nunca datado/pareado pelo dia da coleta."""
    curvas = tmp_path / "curvas.csv"
    mercados = tmp_path / "mercados.csv"
    output = tmp_path / "diferencial.csv"
    pd.DataFrame(
        {
            "data_curva": ["2026-07-31", "2026-08-02"],
            "PRAZO_DU": [2520, 2520],
            "TAXA_PREF": [15.0, 15.10],
        }
    ).to_csv(curvas, index=False)
    pd.DataFrame(
        {
            # coleta 02/08 (domingo) carregando o UST de 31/07 (sexta)
            "data": ["2026-07-31", "2026-08-02"],
            "ust_10y": [4.60, 4.60],
            "ust_10y_data_ref": ["2026-07-31", "2026-07-31"],
        }
    ).to_csv(mercados, index=False)

    result = atualizar_spread_10y(curvas, mercados, output)

    assert result["data"].tolist() == ["2026-07-31"]
    assert result["spread_pb"].round(1).tolist() == [1040.0]


def test_spread_sem_data_ref_nao_inventa_data(tmp_path) -> None:
    mercados = tmp_path / "mercados.csv"
    pd.DataFrame(
        {"data": ["2026-07-31"], "ust_10y": [4.60]}
    ).to_csv(mercados, index=False)

    try:
        carregar_serie_10y_eua_historica(mercados)
    except ValueError as exc:
        assert "ust_10y_data_ref" in str(exc)
    else:
        raise AssertionError("sem data_ref tinha de recusar, não datar pela coleta")


def test_spread_linha_sem_data_ref_fica_fora(tmp_path) -> None:
    mercados = tmp_path / "mercados.csv"
    pd.DataFrame(
        {
            "data": ["2026-07-30", "2026-07-31"],
            "ust_10y": [4.55, 4.60],
            "ust_10y_data_ref": [None, "2026-07-31"],
        }
    ).to_csv(mercados, index=False)

    eua = carregar_serie_10y_eua_historica(mercados)

    assert eua["data"].dt.strftime("%Y-%m-%d").tolist() == ["2026-07-31"]


def test_vertice_fora_da_tolerancia_nao_vira_10_anos(tmp_path) -> None:
    curvas = tmp_path / "curvas.csv"
    pd.DataFrame(
        {
            "data_curva": ["2026-07-30", "2026-07-31", "2026-07-31"],
            # 2.394 DU (9,5a) está a um passo da grade: "~10a" aceito.
            # 2.268 DU (9a) está a dois passos: fora, não renomeado.
            "PRAZO_DU": [2394, 2268, 2142],
            "TAXA_PREF": [14.90, 14.80, 14.70],
        }
    ).to_csv(curvas, index=False)

    brasil = carregar_serie_10y_brasil_historica(curvas)

    assert brasil["data"].dt.strftime("%Y-%m-%d").tolist() == ["2026-07-30"]
    assert brasil["br_10y"].tolist() == [14.90]


def test_resumo_spread_futuro_fica_fora(tmp_path) -> None:
    path = tmp_path / "diferencial.csv"
    pd.DataFrame(
        {"data": ["2026-08-05"], "spread_pb": [1040.0]}
    ).to_csv(path, index=False)

    assert carregar_risco_brasil_spread_10y(
        path, hoje=date(2026, 8, 1)) == (None,) * 7
