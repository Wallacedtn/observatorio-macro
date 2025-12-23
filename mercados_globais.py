# mercados_globais.py
# -*- coding: utf-8 -*-

"""Atualização offline de mercados globais.

Arquitetura (offline-first):
- Este módulo baixa dados SOMENTE quando `config.ALLOW_NETWORK=True`.
- O Streamlit (runtime) deve apenas ler o CSV gerado.

CSV gerado: `config.MERCADOS_GLOBAIS_CSV`
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from io import StringIO
from pathlib import Path
from typing import Optional

import pandas as pd

from config import ALLOW_NETWORK, MERCADOS_GLOBAIS_CSV
from data_helpers import _get_with_retry


@dataclass(frozen=True)
class _Quote:
    ref_date: pd.Timestamp
    close: float
    prev_close: Optional[float]

    @property
    def var_pct(self) -> Optional[float]:
        if self.prev_close is None:
            return None
        try:
            if float(self.prev_close) == 0:
                return None
            return (float(self.close) / float(self.prev_close) - 1.0) * 100.0
        except Exception:
            return None


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _download_csv_to_df(url: str) -> pd.DataFrame:
    resp = _get_with_retry(url, max_attempts=3, timeout=20)
    txt = resp.text
    return pd.read_csv(StringIO(txt))


def _stooq_daily(symbol: str) -> Optional[_Quote]:
    """Baixa OHLC diário do Stooq e retorna último close + variação vs dia anterior."""
    if not ALLOW_NETWORK:
        raise RuntimeError("Rede desabilitada. Rode com TESOURO_ALLOW_NETWORK=1.")

    sym = str(symbol or "").strip().lower()
    if not sym:
        return None

    url = f"https://stooq.com/q/d/l/?s={sym}&i=d"
    try:
        df = _download_csv_to_df(url)
    except Exception:
        return None

    if df is None or df.empty:
        return None

    # Stooq: Date, Open, High, Low, Close, Volume
    if "Date" not in df.columns or "Close" not in df.columns:
        return None

    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df["Close"] = pd.to_numeric(df["Close"], errors="coerce")
    df = df.dropna(subset=["Date", "Close"]).sort_values("Date")
    if df.empty:
        return None

    last = df.iloc[-1]
    prev_close = None
    if len(df) >= 2:
        prev_close = float(df.iloc[-2]["Close"])

    return _Quote(ref_date=pd.Timestamp(last["Date"]), close=float(last["Close"]), prev_close=prev_close)


def _fred_series_last_two(series_id: str) -> tuple[Optional[pd.Timestamp], Optional[float], Optional[float]]:
    """Baixa série do FRED via fredgraph.csv e retorna (data_ultima, valor_ultimo, valor_anterior)."""
    if not ALLOW_NETWORK:
        raise RuntimeError("Rede desabilitada. Rode com TESOURO_ALLOW_NETWORK=1.")

    sid = str(series_id or "").strip().upper()
    if not sid:
        return None, None, None

    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
    try:
        df = _download_csv_to_df(url)
    except Exception:
        return None, None, None

    # colunas típicas: observation_date, <SERIES>
    date_col = None
    for c in ["observation_date", "DATE", "date", "Date"]:
        if c in df.columns:
            date_col = c
            break
    if not date_col:
        return None, None, None

    val_col = None
    for c in df.columns:
        if c != date_col:
            val_col = c
            break
    if not val_col:
        return None, None, None

    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    df[val_col] = pd.to_numeric(df[val_col], errors="coerce")
    df = df.dropna(subset=[date_col, val_col]).sort_values(date_col)
    if df.empty:
        return None, None, None

    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) >= 2 else None

    return (
        pd.Timestamp(last[date_col]),
        float(last[val_col]),
        float(prev[val_col]) if prev is not None else None,
    )


def atualizar_mercados_globais_csv() -> pd.DataFrame:
    """Atualiza `data/mundo/mercados_globais.csv` com um snapshot diário.

    Não falha o job inteiro: se um ativo não baixar, escreve `NaN`.
    """

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (modo offline do runtime). Rode o job de atualização com TESOURO_ALLOW_NETWORK=1."
        )

    _ensure_parent(MERCADOS_GLOBAIS_CSV)

    # -----------------
    # Índices / futuros (Stooq)
    # -----------------
    # Observação: símbolos do Stooq podem variar; mantemos lista de tentativas.
    def pick(symbols: list[str]) -> Optional[_Quote]:
        for s in symbols:
            q = _stooq_daily(s)
            if q is not None:
                return q
        return None

    # Ásia
    nikkei = pick(["^n225", "n225", "nikkei"])
    kospi = pick(["^ks11", "ks11", "kospi"])
    hang_seng = pick(["^hsi", "hsi", "hangseng"])
    taiex = pick(["^twii", "twii", "taiex"])
    xangai = pick(["^000001", "^ssec", "000001"])
    shenzhen = pick(["^399001", "399001", "szcomp"])
    asx = pick(["^aord", "aord", "asx"])

    # Europa
    stoxx = pick(["^stoxx", "^stoxx600", "stoxx600"])
    dax = pick(["^dax", "dax"])
    ftse100 = pick(["^ftse", "ftse"])
    cac40 = pick(["^cac40", "cac40"])
    ftse_mib = pick(["^ftsemib", "ftsemib", "mib"])

    # Futuros EUA (tentativas comuns)
    dow_fut = pick(["ym.f", "dj.f", "dow.f"])
    sp_fut = pick(["es.f", "sp.f", "spx.f"])
    nasdaq_fut = pick(["nq.f", "nd.f", "nasdaq.f"])

    # FX (Stooq)
    eurusd = pick(["eurusd", "eurusd.f", "eurusd=x"])
    gbpusd = pick(["gbpusd", "gbpusd.f", "gbpusd=x"])
    usdjpy = pick(["usdjpy", "usdjpy.f", "jpy=x"])
    usdcny = pick(["usdcny", "usdcny.f", "cny=x"])

    # -----------------
    # Commodities + USD index + Treasuries (FRED)
    # -----------------
    wti_dt, wti_last, wti_prev = _fred_series_last_two("DCOILWTICO")
    brent_dt, brent_last, brent_prev = _fred_series_last_two("DCOILBRENTEU")
    iron_dt, iron_last, iron_prev = _fred_series_last_two("PIORECRUSDM")

    # Ouro: a série do FRED usada anteriormente retornava 404; usamos Stooq (XAUUSD) como proxy.
    ouro_q = pick(["xauusd"])

    usd_dt, usd_last, usd_prev = _fred_series_last_two("DTWEXBGS")  # broad USD index (proxy)

    dgs2_dt, dgs2_last, _ = _fred_series_last_two("DGS2")
    dgs5_dt, dgs5_last, _ = _fred_series_last_two("DGS5")
    dgs10_dt, dgs10_last, _ = _fred_series_last_two("DGS10")
    dgs30_dt, dgs30_last, _ = _fred_series_last_two("DGS30")

    def pct(last: Optional[float], prev: Optional[float]) -> Optional[float]:
        if last is None or prev is None:
            return None
        try:
            if float(prev) == 0:
                return None
            return (float(last) / float(prev) - 1.0) * 100.0
        except Exception:
            return None

    # Data de referência do snapshot: hoje (local)
    snap_date = pd.Timestamp(datetime.now().date())

    row = {
        "data": snap_date,
        # Ásia
        "nikkei_nivel": getattr(nikkei, "close", None),
        "nikkei_var_pct": getattr(nikkei, "var_pct", None),
        "kospi_nivel": getattr(kospi, "close", None),
        "kospi_var_pct": getattr(kospi, "var_pct", None),
        "hang_seng_nivel": getattr(hang_seng, "close", None),
        "hang_seng_var_pct": getattr(hang_seng, "var_pct", None),
        "taiex_nivel": getattr(taiex, "close", None),
        "taiex_var_pct": getattr(taiex, "var_pct", None),
        "xangai_nivel": getattr(xangai, "close", None),
        "xangai_var_pct": getattr(xangai, "var_pct", None),
        "shenzhen_nivel": getattr(shenzhen, "close", None),
        "shenzhen_var_pct": getattr(shenzhen, "var_pct", None),
        "asx_nivel": getattr(asx, "close", None),
        "asx_var_pct": getattr(asx, "var_pct", None),
        # Europa
        "stoxx600_var_pct": getattr(stoxx, "var_pct", None),
        "dax_var_pct": getattr(dax, "var_pct", None),
        "ftse100_var_pct": getattr(ftse100, "var_pct", None),
        "cac40_var_pct": getattr(cac40, "var_pct", None),
        "ftse_mib_var_pct": getattr(ftse_mib, "var_pct", None),
        # Futuros EUA
        "dow_fut_var_pct": getattr(dow_fut, "var_pct", None),
        "sp_fut_var_pct": getattr(sp_fut, "var_pct", None),
        "nasdaq_fut_var_pct": getattr(nasdaq_fut, "var_pct", None),
        # Commodities
        "wti_usd": wti_last,
        "wti_var_pct": pct(wti_last, wti_prev),
        "brent_usd": brent_last,
        "brent_var_pct": pct(brent_last, brent_prev),
        "ouro_usd": getattr(ouro_q, "close", None),
        "ouro_var_pct": getattr(ouro_q, "var_pct", None),
        "minerio_ferro_usd": iron_last,
        "minerio_ferro_var_pct": pct(iron_last, iron_prev),
        # FX
        "eurusd": getattr(eurusd, "close", None),
        "gbpusd": getattr(gbpusd, "close", None),
        "usdjpy": getattr(usdjpy, "close", None),
        "usdcny": getattr(usdcny, "close", None),
        "usd_index_var_pct": pct(usd_last, usd_prev),
        # Treasuries (yields, %)
        "ust_2y": dgs2_last,
        "ust_5y": dgs5_last,
        "ust_10y": dgs10_last,
        "ust_30y": dgs30_last,
    }

    # Append/replace por data
    df_new = pd.DataFrame([row])
    df_new["data"] = pd.to_datetime(df_new["data"], errors="coerce")

    if MERCADOS_GLOBAIS_CSV.exists() and MERCADOS_GLOBAIS_CSV.stat().st_size > 0:
        try:
            df_old = pd.read_csv(MERCADOS_GLOBAIS_CSV)
            df_old["data"] = pd.to_datetime(df_old.get("data"), errors="coerce")
        except Exception:
            df_old = pd.DataFrame()
    else:
        df_old = pd.DataFrame()

    df_all = pd.concat([df_old, df_new], ignore_index=True)
    df_all = df_all.dropna(subset=["data"])
    df_all = df_all.sort_values("data")
    df_all = df_all.drop_duplicates(subset=["data"], keep="last")

    df_all.to_csv(MERCADOS_GLOBAIS_CSV, index=False)
    return df_all
