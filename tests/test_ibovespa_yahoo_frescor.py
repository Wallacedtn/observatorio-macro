# -*- coding: utf-8 -*-
"""Ibovespa Yahoo sem intraday + frescor diário em dias úteis."""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import ibovespa_ipea
import mercados_globais
import verificar_dados


def _fake_history(ticker, range_="2y"):
    assert ticker == "^BVSP"
    return pd.DataFrame(
        {
            "data": pd.to_datetime(["2026-12-18", "2026-12-21", "2026-12-22"]),
            "valor": [165061.0, 167388.0, 165094.875],
        }
    )


def test_yahoo_manha_exclui_intraday_de_hoje(monkeypatch):
    monkeypatch.setattr(mercados_globais, "_yahoo_history", _fake_history)
    agora = datetime(2026, 12, 22, 10, 30, tzinfo=ZoneInfo("America/Sao_Paulo"))
    df = ibovespa_ipea.baixar_serie_ibovespa_yahoo(agora=agora)
    assert str(df["data"].max()) == "2026-12-21"
    assert float(df.iloc[-1]["valor"]) == 167388.0


def test_yahoo_noite_inclui_fechamento_de_hoje(monkeypatch):
    monkeypatch.setattr(mercados_globais, "_yahoo_history", _fake_history)
    agora = datetime(2026, 12, 22, 19, 30, tzinfo=ZoneInfo("America/Sao_Paulo"))
    df = ibovespa_ipea.baixar_serie_ibovespa_yahoo(agora=agora)
    assert str(df["data"].max()) == "2026-12-22"


def test_frescor_diario_sexta_na_terca_e_atencao(tmp_path: Path):
    csv = tmp_path / "ibov.csv"
    pd.DataFrame(
        {"data": pd.date_range("2026-06-01", "2026-12-18", freq="B"), "valor": 1.0}
    ).to_csv(csv, index=False)
    spec = verificar_dados.DatasetSpec(
        "Ibovespa", "ibov.csv", ("data",), 1, 5, 100, dias_uteis=True
    )
    terca = verificar_dados.check_dataset(spec, tmp_path, pd.Timestamp("2026-12-22"))
    segunda = verificar_dados.check_dataset(spec, tmp_path, pd.Timestamp("2026-12-21"))
    assert segunda["estado"] == "ok" and segunda["idade_dias"] == 1
    assert terca["estado"] == "atencao" and terca["idade_dias"] == 2
