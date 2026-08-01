# us10y_fred.py
# -*- coding: utf-8 -*-

from datetime import date, timedelta
import os
from typing import Optional

import pandas as pd
import requests

from config import ALLOW_NETWORK

# Compatibilidade com rotinas antigas. O painel principal usa o DGS10 já
# consolidado em data/mercados_globais.csv e não depende desta chave.
FRED_API_KEY = os.getenv("FRED_API_KEY", "").strip()
FRED_SERIES_US10Y = "DGS10"  # Treasury 10 anos

def carregar_serie_us10y(
    inicio: date = date(2000, 1, 1),
    fim: Optional[date] = None,
) -> pd.DataFrame:
    """
    Baixa a série DGS10 (10Y US Treasury) da FRED e devolve
    um DataFrame com colunas:
    - data  (datetime.date)
    - valor (yield em % a.a.)
    """
    if fim is None:
        fim = date.today()

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Atualize os CSVs via job com TESOURO_ALLOW_NETWORK=1."
        )

    if not FRED_API_KEY:
        raise RuntimeError(
            "FRED_API_KEY não configurada. O painel principal não precisa desta chave; "
            "ela só é exigida por esta rotina legada."
        )

    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": FRED_SERIES_US10Y,
        "api_key": FRED_API_KEY,
        "file_type": "json",
        "observation_start": inicio.strftime("%Y-%m-%d"),
        "observation_end": fim.strftime("%Y-%m-%d"),
    }

    resp = requests.get(url, params=params, timeout=20)
    resp.raise_for_status()
    dados = resp.json().get("observations", [])

    if not dados:
        return pd.DataFrame(columns=["data", "valor"])

    df = pd.DataFrame(dados)

    # 'date' vem como string "YYYY-MM-DD"
    df["data"] = pd.to_datetime(df["date"], errors="coerce").dt.date

    # 'value' vem como string; "." significa "sem dado"
    df["valor"] = (
        df["value"]
        .replace(".", pd.NA)
        .pipe(pd.to_numeric, errors="coerce")
    )

    df = (
        df.dropna(subset=["data", "valor"])
        .sort_values("data")
        .reset_index(drop=True)
    )

    return df[["data", "valor"]]


def obter_us10y_mais_recente(ate_quando: Optional[date] = None) -> Optional[float]:
    """
    Devolve o último valor disponível de US10Y (DGS10) até 'ate_quando'.
    Se não encontrar nada, devolve None.
    """
    if ate_quando is None:
        ate_quando = date.today()

    # Busca só uns 2 anos pra trás pra não ficar pesado
    inicio = ate_quando - timedelta(days=365 * 2)
    df = carregar_serie_us10y(inicio=inicio, fim=ate_quando)

    if df.empty:
        return None

    df = df[df["data"] <= ate_quando]
    if df.empty:
        return None

    return float(df.iloc[-1]["valor"])
