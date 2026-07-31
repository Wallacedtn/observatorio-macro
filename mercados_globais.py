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
import re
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


def _download_csv_to_df(
    url: str,
    *,
    max_attempts: int = 3,
    timeout: int = 20,
) -> pd.DataFrame:
    resp = _get_with_retry(url, max_attempts=max_attempts, timeout=timeout)
    txt = resp.text
    return pd.read_csv(StringIO(txt))


def _stooq_history(symbol: str, tail_rows: int = 90) -> pd.DataFrame:
    """Baixa histórico diário do Stooq e retorna DF com colunas: data, close.

    Usado para backfill quando o CSV local ainda não tem histórico suficiente.
    """
    sym = str(symbol or "").strip().lower()
    if not sym:
        return pd.DataFrame(columns=["data", "close"])

    url = f"https://stooq.com/q/d/l/?s={sym}&i=d"
    try:
        df = _download_csv_to_df(url)
    except Exception:
        return pd.DataFrame(columns=["data", "close"])

    if df is None or df.empty or ("Date" not in df.columns) or ("Close" not in df.columns):
        return pd.DataFrame(columns=["data", "close"])

    df = df[["Date", "Close"]].copy()
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df["Close"] = pd.to_numeric(df["Close"], errors="coerce")
    df = df.dropna(subset=["Date", "Close"]).sort_values("Date")
    if df.empty:
        return pd.DataFrame(columns=["data", "close"])

    if tail_rows is not None and int(tail_rows) > 0:
        df = df.tail(int(tail_rows))

    out = df.rename(columns={"Date": "data", "Close": "close"}).reset_index(drop=True)
    return out


def _stooq_daily(symbol: str) -> Optional[_Quote]:
    """Baixa OHLC diário do Stooq e retorna último close + variação vs dia anterior.

    Observação: alguns tickers (principalmente futuros) não retornam histórico no endpoint
    CSV (/q/d/l). Nesses casos, usamos fallback por parsing da página /q/?s=... para obter
    Last e Prev. (dados reais, mas tipicamente intraday).
    """
    if not ALLOW_NETWORK:
        raise RuntimeError("Rede desabilitada. Rode com TESOURO_ALLOW_NETWORK=1.")

    sym = str(symbol or "").strip().lower()
    if not sym:
        return None

    def _from_quote_page(sym_norm: str) -> Optional[_Quote]:
        url_q = f"https://stooq.com/q/?s={sym_norm}"
        try:
            resp = _get_with_retry(url_q, max_attempts=3, timeout=20)
            html = resp.text or ""
        except Exception:
            return None

        # IDs no HTML usam o símbolo em minúsculas (ex.: aq_es.f_l, aq_es.f_p)
        sym_esc = re.escape(sym_norm)

        def _extract_float(field: str) -> Optional[float]:
            m = re.search(rf"id=aq_{sym_esc}_{field}>([0-9\.,]+)<", html, flags=re.IGNORECASE)
            if not m:
                return None
            s = (m.group(1) or "").strip().replace(",", "")
            try:
                return float(s)
            except Exception:
                return None

        last = _extract_float("l")
        prev = _extract_float("p")
        if last is None:
            return None

        # Data: usa o primeiro link de "Last Session" (formato YYYYMMDD) se existir
        ref_date = None
        m_dt = re.search(rf"q/\?s={sym_esc}&d=(\d{{8}})", html, flags=re.IGNORECASE)
        if m_dt:
            try:
                ref_date = pd.to_datetime(m_dt.group(1), format="%Y%m%d", errors="coerce")
            except Exception:
                ref_date = None

        if ref_date is None or pd.isna(ref_date):
            ref_date = pd.Timestamp(datetime.now().date())

        return _Quote(ref_date=pd.Timestamp(ref_date), close=float(last), prev_close=float(prev) if prev is not None else None)

    url = f"https://stooq.com/q/d/l/?s={sym}&i=d"
    try:
        df = _download_csv_to_df(url)
    except Exception:
        # Alguns tickers (ex.: futuros) retornam corpo vazio nesse endpoint.
        return _from_quote_page(sym)

    if df is None or df.empty:
        return _from_quote_page(sym)

    # Stooq: Date, Open, High, Low, Close, Volume
    if "Date" not in df.columns or "Close" not in df.columns:
        return _from_quote_page(sym)

    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df["Close"] = pd.to_numeric(df["Close"], errors="coerce")
    df = df.dropna(subset=["Date", "Close"]).sort_values("Date")
    if df.empty:
        return _from_quote_page(sym)

    last = df.iloc[-1]
    prev_close = None
    if len(df) >= 2:
        prev_close = float(df.iloc[-2]["Close"])

    return _Quote(ref_date=pd.Timestamp(last["Date"]), close=float(last["Close"]), prev_close=prev_close)


def _fred_series_history(series_id: str, lookback_days: int = 550) -> pd.DataFrame:
    """Baixa uma janela recente do FRED com colunas ``data`` e ``valor``."""
    if not ALLOW_NETWORK:
        raise RuntimeError("Rede desabilitada. Rode com TESOURO_ALLOW_NETWORK=1.")

    sid = str(series_id or "").strip().upper()
    if not sid:
        return pd.DataFrame(columns=["data", "valor"])

    start = (pd.Timestamp.now().normalize() - pd.Timedelta(days=max(30, int(lookback_days)))).strftime("%Y-%m-%d")
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"
    try:
        # O painel consulta onze séries do FRED. Uma espera longa em cada uma
        # pode estourar o limite do job inteiro; a rotina diária prefere uma
        # tentativa curta e preserva o cache quando a fonte está indisponível.
        df = _download_csv_to_df(url, max_attempts=1, timeout=10)
    except Exception:
        return pd.DataFrame(columns=["data", "valor"])

    # colunas típicas: observation_date, <SERIES>
    date_col = None
    for c in ["observation_date", "DATE", "date", "Date"]:
        if c in df.columns:
            date_col = c
            break
    if not date_col:
        return pd.DataFrame(columns=["data", "valor"])

    val_col = None
    for c in df.columns:
        if c != date_col:
            val_col = c
            break
    if not val_col:
        return pd.DataFrame(columns=["data", "valor"])

    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    df[val_col] = pd.to_numeric(df[val_col], errors="coerce")
    df = df.dropna(subset=[date_col, val_col]).sort_values(date_col)
    if df.empty:
        return pd.DataFrame(columns=["data", "valor"])

    return (
        df[[date_col, val_col]]
        .rename(columns={date_col: "data", val_col: "valor"})
        .drop_duplicates(subset=["data"], keep="last")
        .reset_index(drop=True)
    )


def _fred_last_two_from_history(
    df: pd.DataFrame,
) -> tuple[Optional[pd.Timestamp], Optional[float], Optional[float]]:
    if df is None or df.empty:
        return None, None, None
    valid = df.dropna(subset=["data", "valor"]).sort_values("data")
    if valid.empty:
        return None, None, None
    last = valid.iloc[-1]
    prev = valid.iloc[-2] if len(valid) >= 2 else None

    return (
        pd.Timestamp(last["data"]),
        float(last["valor"]),
        float(prev["valor"]) if prev is not None else None,
    )


def _fred_series_last_two(series_id: str) -> tuple[Optional[pd.Timestamp], Optional[float], Optional[float]]:
    """Baixa série do FRED e retorna (data_ultima, valor_ultimo, valor_anterior)."""
    return _fred_last_two_from_history(_fred_series_history(series_id))


def _overlay_market_history(base: pd.DataFrame, overlay: pd.DataFrame) -> pd.DataFrame:
    """Sobrepõe séries verificadas por data sem apagar outras colunas do cache."""
    if overlay is None or overlay.empty:
        return base.copy() if base is not None else pd.DataFrame()
    if base is None or base.empty:
        return overlay.copy().sort_values("data").reset_index(drop=True)

    left = base.copy()
    left["data"] = pd.to_datetime(left.get("data"), errors="coerce")
    left = left.dropna(subset=["data"]).drop_duplicates(subset=["data"], keep="last").set_index("data")

    right = overlay.copy()
    right["data"] = pd.to_datetime(right.get("data"), errors="coerce")
    right = right.dropna(subset=["data"]).drop_duplicates(subset=["data"], keep="last").set_index("data")

    left = left.reindex(left.index.union(right.index)).sort_index()
    for col in right.columns:
        if col not in left.columns:
            left[col] = right[col]
        else:
            left[col] = right[col].combine_first(left[col])
    return left.reset_index()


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

    # Ásia (tickers válidos no Stooq: ver grupos "Indices Asia" / "Main Indices")
    nikkei = pick(["^nkx"])
    kospi = pick(["^kospi"])
    hang_seng = pick(["^hsi"])
    taiex = pick(["^twse"])
    xangai = pick(["^shc"])
    # Shenzhen: sem proxy. Se não houver ticker do alvo no Stooq, fica vazio.
    shenzhen = None
    # Austrália: índice All Ordinaries.
    asx = pick(["^aor"])

    # Europa
    # Nota: o Stooq não expõe um ticker do "STOXX 600" como índice. Usamos ETFs que replicam o índice.
    # EXSA.DE = iShares STOXX Europe 600 UCITS ETF (tracking do índice)
    # SXRT.DE = iShares Core STOXX Europe 600 UCITS ETF (tracking do índice)
    stoxx = pick(["exsa.de", "sxrt.de"])
    dax = pick(["^dax"])
    ftse100 = pick(["^ukx"])  # UK100 (proxy FTSE100)
    cac40 = pick(["^cac"])
    ftse_mib = pick(["^fmib"])

    # Futuros EUA (no Stooq, via página /q/?s=...; o endpoint CSV pode retornar vazio)
    dow_fut = pick(["ym.f"])
    sp_fut = pick(["es.f"])
    nasdaq_fut = pick(["nq.f"])

    # FX (Stooq)
    eurusd = pick(["eurusd", "eurusd.f", "eurusd=x"])
    gbpusd = pick(["gbpusd", "gbpusd.f", "gbpusd=x"])
    usdjpy = pick(["usdjpy", "usdjpy.f", "jpy=x"])
    usdcny = pick(["usdcny", "usdcny.f", "cny=x"])

    # -----------------
    # Commodities + USD index + Treasuries (FRED)
    # -----------------
    fred_ids = [
        "DCOILWTICO", "DCOILBRENTEU", "PIORECRUSDM", "DTWEXBGS", "VIXCLS",
        "SP500", "NASDAQCOM", "DGS2", "DGS5", "DGS10", "DGS30",
    ]
    fred_histories = {sid: _fred_series_history(sid) for sid in fred_ids}

    def fred_last_two(sid: str) -> tuple[Optional[pd.Timestamp], Optional[float], Optional[float]]:
        return _fred_last_two_from_history(fred_histories.get(sid, pd.DataFrame()))

    wti_dt, wti_last, wti_prev = fred_last_two("DCOILWTICO")
    brent_dt, brent_last, brent_prev = fred_last_two("DCOILBRENTEU")
    iron_dt, iron_last, iron_prev = fred_last_two("PIORECRUSDM")

    # Ouro: a série do FRED usada anteriormente retornava 404; usamos Stooq (XAUUSD) como proxy.
    ouro_q = pick(["xauusd"])

    usd_dt, usd_last, usd_prev = fred_last_two("DTWEXBGS")  # broad USD index (proxy)

    # Volatilidade implícita do S&P 500 (CBOE VIX, via FRED).
    vix_dt, vix_last, vix_prev = fred_last_two("VIXCLS")

    # Bolsas dos EUA à vista. São usadas no painel principal por terem uma
    # atualização mais estável que os futuros do Stooq.
    sp500_dt, sp500_last, sp500_prev = fred_last_two("SP500")
    nasdaq_dt, nasdaq_last, nasdaq_prev = fred_last_two("NASDAQCOM")

    dgs2_dt, dgs2_last, dgs2_prev = fred_last_two("DGS2")
    dgs5_dt, dgs5_last, dgs5_prev = fred_last_two("DGS5")
    dgs10_dt, dgs10_last, dgs10_prev = fred_last_two("DGS10")
    dgs30_dt, dgs30_last, dgs30_prev = fred_last_two("DGS30")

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

    # Colunas removidas por política "sem proxy" (mantém o snapshot limpo e consistente).
    drop_cols = [
        "shenzhen_nivel",
        "shenzhen_var_pct",
    ]

    row = {
        "data": snap_date,
        # Ásia
        "nikkei_nivel": getattr(nikkei, "close", None),
        "nikkei_var_pct": getattr(nikkei, "var_pct", None),
        "nikkei_data_ref": getattr(nikkei, "ref_date", None),
        "kospi_nivel": getattr(kospi, "close", None),
        "kospi_var_pct": getattr(kospi, "var_pct", None),
        "kospi_data_ref": getattr(kospi, "ref_date", None),
        "hang_seng_nivel": getattr(hang_seng, "close", None),
        "hang_seng_var_pct": getattr(hang_seng, "var_pct", None),
        "hang_seng_data_ref": getattr(hang_seng, "ref_date", None),
        "taiex_nivel": getattr(taiex, "close", None),
        "taiex_var_pct": getattr(taiex, "var_pct", None),
        "taiex_data_ref": getattr(taiex, "ref_date", None),
        "xangai_nivel": getattr(xangai, "close", None),
        "xangai_var_pct": getattr(xangai, "var_pct", None),
        "xangai_data_ref": getattr(xangai, "ref_date", None),
        "asx_nivel": getattr(asx, "close", None),
        "asx_var_pct": getattr(asx, "var_pct", None),
        "asx_data_ref": getattr(asx, "ref_date", None),
        # Europa
        "stoxx600_nivel": getattr(stoxx, "close", None),
        "stoxx600_var_pct": getattr(stoxx, "var_pct", None),
        "stoxx600_data_ref": getattr(stoxx, "ref_date", None),
        "dax_var_pct": getattr(dax, "var_pct", None),
        "dax_data_ref": getattr(dax, "ref_date", None),
        "ftse100_var_pct": getattr(ftse100, "var_pct", None),
        "ftse100_data_ref": getattr(ftse100, "ref_date", None),
        "cac40_var_pct": getattr(cac40, "var_pct", None),
        "cac40_data_ref": getattr(cac40, "ref_date", None),
        "ftse_mib_var_pct": getattr(ftse_mib, "var_pct", None),
        "ftse_mib_data_ref": getattr(ftse_mib, "ref_date", None),
        # Futuros EUA
        "dow_fut_nivel": getattr(dow_fut, "close", None),
        "dow_fut_var_pct": getattr(dow_fut, "var_pct", None),
        "dow_fut_data_ref": getattr(dow_fut, "ref_date", None),
        "sp_fut_nivel": getattr(sp_fut, "close", None),
        "sp_fut_var_pct": getattr(sp_fut, "var_pct", None),
        "sp_fut_data_ref": getattr(sp_fut, "ref_date", None),
        "nasdaq_fut_nivel": getattr(nasdaq_fut, "close", None),
        "nasdaq_fut_var_pct": getattr(nasdaq_fut, "var_pct", None),
        "nasdaq_fut_data_ref": getattr(nasdaq_fut, "ref_date", None),
        # Commodities
        "wti_usd": wti_last,
        "wti_var_pct": pct(wti_last, wti_prev),
        "wti_data_ref": wti_dt,
        "brent_usd": brent_last,
        "brent_var_pct": pct(brent_last, brent_prev),
        "brent_data_ref": brent_dt,
        "ouro_usd": getattr(ouro_q, "close", None),
        "ouro_var_pct": getattr(ouro_q, "var_pct", None),
        "ouro_data_ref": getattr(ouro_q, "ref_date", None),
        "minerio_ferro_usd": iron_last,
        "minerio_ferro_var_pct": pct(iron_last, iron_prev),
        "minerio_ferro_data_ref": iron_dt,
        # FX
        "eurusd": getattr(eurusd, "close", None),
        "gbpusd": getattr(gbpusd, "close", None),
        "usdjpy": getattr(usdjpy, "close", None),
        "usdcny": getattr(usdcny, "close", None),
        "usd_index_nivel": usd_last,
        "usd_index_var_pct": pct(usd_last, usd_prev),
        "usd_index_data_ref": usd_dt,
        # Volatilidade
        "vix_nivel": vix_last,
        "vix_var_pct": pct(vix_last, vix_prev),
        "vix_data_ref": vix_dt,
        # Bolsas dos EUA à vista (FRED)
        "sp500_nivel": sp500_last,
        "sp500_var_pct": pct(sp500_last, sp500_prev),
        "sp500_data_ref": sp500_dt,
        "nasdaq_nivel": nasdaq_last,
        "nasdaq_var_pct": pct(nasdaq_last, nasdaq_prev),
        "nasdaq_data_ref": nasdaq_dt,
        # Treasuries (yields, %)
        "ust_2y": dgs2_last,
        "ust_2y_var_pp": dgs2_last - dgs2_prev if dgs2_last is not None and dgs2_prev is not None else None,
        "ust_2y_data_ref": dgs2_dt,
        "ust_5y": dgs5_last,
        "ust_5y_var_pp": dgs5_last - dgs5_prev if dgs5_last is not None and dgs5_prev is not None else None,
        "ust_5y_data_ref": dgs5_dt,
        "ust_10y": dgs10_last,
        "ust_10y_var_pp": dgs10_last - dgs10_prev if dgs10_last is not None and dgs10_prev is not None else None,
        "ust_10y_data_ref": dgs10_dt,
        "ust_30y": dgs30_last,
        "ust_30y_var_pp": dgs30_last - dgs30_prev if dgs30_last is not None and dgs30_prev is not None else None,
        "ust_30y_data_ref": dgs30_dt,
    }

    # Append/replace por data
    df_new = pd.DataFrame([row])
    df_new["data"] = pd.to_datetime(df_new["data"], errors="coerce")

    if MERCADOS_GLOBAIS_CSV.exists() and MERCADOS_GLOBAIS_CSV.stat().st_size > 0:
        try:
            df_old = pd.read_csv(MERCADOS_GLOBAIS_CSV)
            df_old["data"] = pd.to_datetime(df_old.get("data"), errors="coerce")
            df_old = df_old.drop(columns=[c for c in drop_cols if c in df_old.columns], errors="ignore")
        except Exception:
            df_old = pd.DataFrame()
    else:
        df_old = pd.DataFrame()

    # Mantém uma janela histórica real para os gráficos. Antes, várias séries
    # do FRED só acrescentavam o último ponto, deixando o painel sem trajetória.
    fred_specs = [
        ("DCOILWTICO", "wti_usd", "wti_var_pct", "pct", "wti_data_ref"),
        ("DCOILBRENTEU", "brent_usd", "brent_var_pct", "pct", "brent_data_ref"),
        ("PIORECRUSDM", "minerio_ferro_usd", "minerio_ferro_var_pct", "pct", "minerio_ferro_data_ref"),
        ("DTWEXBGS", "usd_index_nivel", "usd_index_var_pct", "pct", "usd_index_data_ref"),
        ("VIXCLS", "vix_nivel", "vix_var_pct", "pct", "vix_data_ref"),
        ("SP500", "sp500_nivel", "sp500_var_pct", "pct", "sp500_data_ref"),
        ("NASDAQCOM", "nasdaq_nivel", "nasdaq_var_pct", "pct", "nasdaq_data_ref"),
        ("DGS2", "ust_2y", "ust_2y_var_pp", "diff", "ust_2y_data_ref"),
        ("DGS5", "ust_5y", "ust_5y_var_pp", "diff", "ust_5y_data_ref"),
        ("DGS10", "ust_10y", "ust_10y_var_pp", "diff", "ust_10y_data_ref"),
        ("DGS30", "ust_30y", "ust_30y_var_pp", "diff", "ust_30y_data_ref"),
    ]
    fred_parts: list[pd.DataFrame] = []
    for sid, value_col, change_col, change_kind, ref_col in fred_specs:
        history = fred_histories.get(sid, pd.DataFrame())
        if history is None or history.empty:
            continue
        part = history[["data", "valor"]].copy().sort_values("data")
        part[value_col] = pd.to_numeric(part.pop("valor"), errors="coerce")
        part[change_col] = (
            part[value_col].pct_change(fill_method=None) * 100.0
            if change_kind == "pct"
            else part[value_col].diff()
        )
        part[ref_col] = part["data"]
        fred_parts.append(part)

    if fred_parts:
        fred_overlay = fred_parts[0]
        for part in fred_parts[1:]:
            fred_overlay = fred_overlay.merge(part, on="data", how="outer")
        df_old = _overlay_market_history(df_old, fred_overlay)

    # Backfill do OURO (XAUUSD): atualizamos a janela curta em toda execução.
    # Antes, isso só acontecia quando o arquivo inteiro tinha menos de dez datas;
    # por isso a série podia congelar silenciosamente enquanto os outros ativos
    # continuavam sendo acrescentados.
    try:
        gold_hist = _stooq_history("xauusd", tail_rows=120)
        if gold_hist is not None and not gold_hist.empty:
            gold_hist["data"] = pd.to_datetime(gold_hist["data"], errors="coerce")
            gold_hist = gold_hist.dropna(subset=["data", "close"]).sort_values("data")
            gold_hist["ouro_usd"] = gold_hist["close"].astype(float)
            gold_hist["ouro_var_pct"] = gold_hist["ouro_usd"].pct_change() * 100.0
            gold_hist["ouro_data_ref"] = gold_hist["data"]
            gold_hist = gold_hist[["data", "ouro_usd", "ouro_var_pct", "ouro_data_ref"]]

            if df_old is None or df_old.empty:
                df_old = gold_hist.copy()
            else:
                # Atualiza somente colunas do ouro (sem sobrescrever outras colunas existentes)
                base = df_old.copy()
                base["data"] = pd.to_datetime(base.get("data"), errors="coerce")
                base = base.dropna(subset=["data"]).drop_duplicates(subset=["data"], keep="last")
                base = base.set_index("data")

                gh = gold_hist.dropna(subset=["data"]).drop_duplicates(subset=["data"], keep="last").set_index("data")
                # Expande para incluir datas do histórico (senão o combine_first não cria novas linhas)
                base = base.reindex(base.index.union(gh.index)).sort_index()
                for col in ["ouro_usd", "ouro_var_pct", "ouro_data_ref"]:
                    if col in gh.columns:
                        if col not in base.columns:
                            base[col] = gh[col]
                        else:
                            base[col] = gh[col].combine_first(base[col])
                df_old = base.reset_index()
    except Exception:
        # Backfill é best-effort; não quebra o job.
        pass

    df_new = df_new.drop(columns=[c for c in drop_cols if c in df_new.columns], errors="ignore")

    # Evita colunas integralmente vazias em cada bloco antes da união. Além de
    # manter o arquivo mais limpo, isso impede o aviso de inferência de tipos do
    # pandas quando uma fonte está temporariamente indisponível.
    partes = [
        frame.dropna(axis=1, how="all")
        for frame in (df_old, df_new)
        if frame is not None and not frame.empty
    ]
    df_all = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=["data"])
    df_all = df_all.dropna(subset=["data"])
    value_columns = [column for column in df_all.columns if column != "data"]
    if value_columns:
        df_all = df_all.dropna(subset=value_columns, how="all")
    df_all = df_all.sort_values("data")
    df_all = df_all.drop_duplicates(subset=["data"], keep="last")

    # Garante remoção no arquivo final (inclusive se aparecer via concat/union)
    df_all = df_all.drop(columns=[c for c in drop_cols if c in df_all.columns], errors="ignore")

    df_all.to_csv(MERCADOS_GLOBAIS_CSV, index=False)
    return df_all


def carregar_mercados_globais_csv(path: Path = MERCADOS_GLOBAIS_CSV) -> pd.DataFrame:
    """Carrega o histórico global local sem realizar chamadas de rede."""

    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame()
    try:
        df = pd.read_csv(path)
    except Exception:
        return pd.DataFrame()
    if df.empty or "data" not in df.columns:
        return pd.DataFrame()

    df = df.copy()
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    for coluna in df.columns:
        if coluna.endswith("_data_ref"):
            df[coluna] = pd.to_datetime(df[coluna], errors="coerce")
        elif coluna != "data":
            df[coluna] = pd.to_numeric(df[coluna], errors="coerce")
    return (
        df.dropna(subset=["data"])
        .sort_values("data")
        .drop_duplicates(subset=["data"], keep="last")
        .reset_index(drop=True)
    )


def ultimo_registro_disponivel(
    df: pd.DataFrame,
    coluna_principal: str,
) -> Optional[pd.Series]:
    """Retorna a linha mais recente em que o indicador principal possui valor."""

    if df is None or df.empty or coluna_principal not in df.columns:
        return None
    validos = df[df[coluna_principal].notna()].copy()
    if validos.empty:
        return None
    if "data" in validos.columns:
        validos = validos.sort_values("data")
    return validos.iloc[-1]
