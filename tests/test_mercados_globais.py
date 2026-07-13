from pathlib import Path

import pandas as pd

from mercados_globais import carregar_mercados_globais_csv, ultimo_registro_disponivel


def test_loader_global_normaliza_e_ordena_datas(tmp_path: Path):
    csv_path = tmp_path / "mundo.csv"
    pd.DataFrame(
        {
            "data": ["2026-07-11", "2026-07-10"],
            "ust_10y": ["4.50", "4.40"],
            "ust_10y_data_ref": ["2026-07-10", "2026-07-09"],
        }
    ).to_csv(csv_path, index=False)

    df = carregar_mercados_globais_csv(csv_path)

    assert list(df["data"]) == [pd.Timestamp("2026-07-10"), pd.Timestamp("2026-07-11")]
    assert list(df["ust_10y"]) == [4.4, 4.5]
    assert list(df["ust_10y_data_ref"]) == [
        pd.Timestamp("2026-07-09"),
        pd.Timestamp("2026-07-10"),
    ]


def test_ultimo_registro_ignora_linha_recente_sem_dado():
    df = pd.DataFrame(
        {
            "data": pd.to_datetime(["2026-07-10", "2026-07-11"]),
            "sp_fut_var_pct": [0.7, None],
        }
    )

    linha = ultimo_registro_disponivel(df, "sp_fut_var_pct")

    assert linha is not None
    assert linha["data"] == pd.Timestamp("2026-07-10")
    assert linha["sp_fut_var_pct"] == 0.7


def test_ultimo_registro_retorna_none_para_coluna_ausente():
    assert ultimo_registro_disponivel(pd.DataFrame({"data": []}), "vix_nivel") is None
