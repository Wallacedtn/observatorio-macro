# mercados_globais.py
# -*- coding: utf-8 -*-

"""Atualização offline de mercados globais.

Arquitetura (offline-first):
- Este módulo baixa dados SOMENTE quando `config.ALLOW_NETWORK=True`.
- O Streamlit (runtime) deve apenas ler o CSV gerado.

CSV gerado: `config.MERCADOS_GLOBAIS_CSV`

Fontes (troca preparada em 2026-12-20; ver MERCADOS_GLOBAIS_YAHOO.md):
- Yahoo Finance (chart API pública, sem chave) para índices, futuros, FX,
  petróleo (contrato futuro próximo), ouro (futuro COMEX), VIX, bolsas dos
  EUA e yields de 5/10/30 anos (^FVX/^TNX/^TYX, já em % a.a.).
- FRED apenas onde não há equivalente Yahoo confiável com a mesma definição:
  dólar amplo ponderado por comércio (DTWEXBGS), Treasury de 2 anos (DGS2) e
  minério de ferro mensal (PIORECRUSDM). Uma tentativa curta por série; se o
  FRED estiver inacessível, a série fica ausente naquela execução e o
  histórico anterior é preservado (nunca é apagado nem substituído por proxy
  silencioso).
- Stooq foi abandonado: passou a responder página-desafio anti-robô e a
  coleta travava por dezenas de minutos.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from io import StringIO
from pathlib import Path
from typing import Optional
from urllib.parse import quote as _url_quote
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Sao_Paulo")


def _data_snapshot() -> date:
    """Dia da coleta em Brasília.

    O job roda em servidor UTC: ``datetime.now()`` local virava o dia às
    21h de Brasília e a linha de snapshot nascia datada de amanhã.
    """
    return datetime.now(TZ).date()

import pandas as pd

from config import ALLOW_NETWORK, MERCADOS_GLOBAIS_CSV
from data_helpers import _get_with_retry
from escrita_atomica import salvar_csv_atomico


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


# ---------------------------------------------------------------------------
# Yahoo Finance (chart API)
# ---------------------------------------------------------------------------
# Timeout curto e poucas tentativas: nenhum ativo pode travar o job inteiro.
_YAHOO_TIMEOUT = 8
_YAHOO_ATTEMPTS = 1
_YAHOO_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


def _yahoo_history(ticker: str, range_: str = "2y") -> pd.DataFrame:
    """Baixa histórico diário do Yahoo; retorna DF com colunas: data, valor.

    Falha de rede/formato retorna DF vazio (o chamador preserva o histórico
    local); nunca levanta por um ativo isolado.
    """
    vazio = pd.DataFrame(columns=["data", "valor"])
    if not ALLOW_NETWORK:
        raise RuntimeError("Rede desabilitada. Rode com TESOURO_ALLOW_NETWORK=1.")

    sym = str(ticker or "").strip()
    if not sym:
        return vazio

    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{_url_quote(sym, safe='')}?range={range_}&interval=1d"
    )
    try:
        resp = _get_with_retry(
            url,
            max_attempts=_YAHOO_ATTEMPTS,
            timeout=_YAHOO_TIMEOUT,
            headers=_YAHOO_HEADERS,
        )
        payload = resp.json()
        result = (payload.get("chart", {}).get("result") or [None])[0]
        if not result:
            return vazio
        timestamps = result.get("timestamp") or []
        quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
        closes = quote.get("close") or []
        if not timestamps or not closes:
            return vazio
        meta = result.get("meta") or {}
        tz = meta.get("exchangeTimezoneName") or "UTC"
        gmtoffset = meta.get("gmtoffset")
    except Exception:
        return vazio

    n = min(len(timestamps), len(closes))
    datas = pd.to_datetime(pd.Series(timestamps[:n]), unit="s", utc=True, errors="coerce")
    try:
        # Data do pregão no fuso da bolsa: meia-noite em Tóquio é o dia
        # anterior em UTC; normalizar em UTC datava a Ásia um dia antes.
        datas = datas.dt.tz_convert(tz).dt.tz_localize(None)
    except Exception:
        # Fuso inválido/ausente: usa o offset declarado pela fonte; sem
        # offset, UTC é a única referência comprovável (nunca o fuso do
        # servidor, que muda conforme onde o job roda).
        try:
            offset = timedelta(seconds=float(gmtoffset))
        except (TypeError, ValueError):
            offset = timedelta(0)
        datas = datas.dt.tz_localize(None) + offset
    df = pd.DataFrame(
        {"data": datas.dt.normalize(), "valor": pd.to_numeric(pd.Series(closes[:n]), errors="coerce")}
    )
    df = df.dropna(subset=["data", "valor"]).sort_values("data")
    df = df.drop_duplicates(subset=["data"], keep="last").reset_index(drop=True)
    # Barra do dia corrente vem com close=None no Yahoo mesmo depois do
    # fechamento da Ásia (22/12: Nikkei fechado 03h BRT, site mostrava
    # 21/12 às 14h); o preço do dia está em meta.regularMarketPrice.
    # Só entra se a data do meta (fuso da bolsa) é a da última barra e
    # ainda não há fechamento dela — intraday entra como parcial pela
    # regra de hora de coleta, nunca como fechamento afirmado.
    try:
        preco_meta = float(meta.get("regularMarketPrice"))
        ts_meta = float(meta.get("regularMarketTime"))
        data_meta = pd.Timestamp(ts_meta, unit="s", tz="UTC").tz_convert(tz).normalize().tz_localize(None)
        ultima_barra = datas.dt.normalize().max()
        if preco_meta > 0 and data_meta == ultima_barra and \
                (df.empty or data_meta > df["data"].max()):
            df = pd.concat([df, pd.DataFrame(
                [{"data": data_meta, "valor": preco_meta}])],
                ignore_index=True).sort_values("data").reset_index(drop=True)
    except Exception:
        pass
    return df


def _last_two_from_history(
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


# Nome histórico mantido: testes e rotinas antigas importam esta função.
_fred_last_two_from_history = _last_two_from_history


def _yahoo_quote(ticker: str) -> Optional[_Quote]:
    """Último fechamento diário do Yahoo + variação vs. dia anterior."""
    ref, last, prev = _last_two_from_history(_yahoo_history(ticker, range_="1mo"))
    if ref is None or last is None:
        return None
    return _Quote(ref_date=ref, close=last, prev_close=prev)


# ---------------------------------------------------------------------------
# FRED (somente séries sem equivalente Yahoo com a mesma definição)
# ---------------------------------------------------------------------------

def _download_csv_to_df(
    url: str,
    *,
    max_attempts: int = 1,
    timeout: int = 8,
) -> pd.DataFrame:
    resp = _get_with_retry(url, max_attempts=max_attempts, timeout=timeout)
    txt = resp.text
    return pd.read_csv(StringIO(txt))


def _fred_series_history(series_id: str, lookback_days: int = 550) -> pd.DataFrame:
    """Baixa uma janela recente do FRED com colunas ``data`` e ``valor``."""
    if not ALLOW_NETWORK:
        raise RuntimeError("Rede desabilitada. Rode com TESOURO_ALLOW_NETWORK=1.")

    sid = str(series_id or "").strip().upper()
    if not sid:
        return pd.DataFrame(columns=["data", "valor"])

    start = (pd.Timestamp(_data_snapshot()) - pd.Timedelta(days=max(30, int(lookback_days)))).strftime("%Y-%m-%d")
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"
    try:
        # Uma tentativa curta: se o FRED estiver inacessível, a série fica
        # ausente nesta execução e o cache anterior é preservado.
        df = _download_csv_to_df(url, max_attempts=1, timeout=8)
    except Exception:
        return pd.DataFrame(columns=["data", "valor"])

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

    Não falha o job inteiro: se um ativo não baixar, escreve `NaN` nele e
    preserva o histórico anterior das demais colunas.
    """

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (modo offline do runtime). Rode o job de atualização com TESOURO_ALLOW_NETWORK=1."
        )

    _ensure_parent(MERCADOS_GLOBAIS_CSV)
    ausentes: list[str] = []

    # Todos os ativos buscam HISTÓRICO (2 anos), não só o snapshot do dia:
    # semana e sparkline do Lá fora derivam da série; snapshot-only deixava
    # Ásia/Europa/futuros/FX sem semana nem gráfico até acumular coletas.
    # (chave, tickers em ordem, coluna de nível)
    snapshot_specs = [
        ("nikkei", ["^N225"], "nikkei_nivel"),
        ("kospi", ["^KS11"], "kospi_nivel"),
        ("hang_seng", ["^HSI"], "hang_seng_nivel"),
        ("taiex", ["^TWII"], "taiex_nivel"),
        ("xangai", ["000001.SS"], "xangai_nivel"),  # SSE Composite
        # Shenzhen: colunas removidas por política "sem proxy" (ver drop_cols).
        ("asx", ["^AORD"], "asx_nivel"),  # All Ordinaries
        # Mesmo instrumento de antes (ETF que replica o STOXX Europe 600)
        # para não quebrar a série de nível (~63, não ~640 do índice ^STOXX).
        ("stoxx600", ["EXSA.DE", "SXRT.DE"], "stoxx600_nivel"),
        ("dax", ["^GDAXI"], "dax_nivel"),
        ("ftse100", ["^FTSE"], "ftse100_nivel"),
        ("cac40", ["^FCHI"], "cac40_nivel"),
        ("ftse_mib", ["FTSEMIB.MI"], "ftse_mib_nivel"),
        ("dow_fut", ["YM=F"], "dow_fut_nivel"),
        ("sp_fut", ["ES=F"], "sp_fut_nivel"),
        ("nasdaq_fut", ["NQ=F"], "nasdaq_fut_nivel"),
        ("eurusd", ["EURUSD=X"], "eurusd"),
        ("gbpusd", ["GBPUSD=X"], "gbpusd"),
        ("usdjpy", ["JPY=X"], "usdjpy"),
        ("usdcny", ["CNY=X"], "usdcny"),
    ]
    snapshot_histories: dict[str, pd.DataFrame] = {}
    quotes: dict[str, Optional[_Quote]] = {}
    for chave, tickers, _col in snapshot_specs:
        history = pd.DataFrame(columns=["data", "valor"])
        for ticker in tickers:
            history = _yahoo_history(ticker, range_="2y")
            if not history.empty:
                break
        snapshot_histories[chave] = history
        ref, last, prev = _last_two_from_history(history)
        quotes[chave] = (
            _Quote(ref_date=ref, close=last, prev_close=prev)
            if ref is not None and last is not None else None
        )
        if quotes[chave] is None:
            ausentes.append(chave)

    nikkei = quotes["nikkei"]; kospi = quotes["kospi"]
    hang_seng = quotes["hang_seng"]; taiex = quotes["taiex"]
    xangai = quotes["xangai"]; asx = quotes["asx"]
    stoxx = quotes["stoxx600"]; dax = quotes["dax"]
    ftse100 = quotes["ftse100"]; cac40 = quotes["cac40"]
    ftse_mib = quotes["ftse_mib"]
    dow_fut = quotes["dow_fut"]; sp_fut = quotes["sp_fut"]
    nasdaq_fut = quotes["nasdaq_fut"]
    eurusd = quotes["eurusd"]; gbpusd = quotes["gbpusd"]
    usdjpy = quotes["usdjpy"]; usdcny = quotes["usdcny"]

    # -----------------
    # Séries com histórico sobreposto (janela de ~2 anos a cada execução)
    # -----------------
    # Yahoo: petróleo = futuro próximo (antes: spot FRED); ouro = futuro
    # COMEX GC=F (antes: XAUUSD spot); yields ^FVX/^TNX/^TYX já vêm em % a.a.
    # (antes: DGS5/DGS10/DGS30 do FRED, par yield H.15 — mesma grandeza,
    # metodologia/fonte distintas; diferenças típicas de poucos p.b.).
    yahoo_hist_specs = {
        "wti": "CL=F",
        "brent": "BZ=F",
        "ouro": "GC=F",
        "vix": "^VIX",
        "sp500": "^GSPC",
        "nasdaq": "^IXIC",  # Nasdaq Composite (antes: NASDAQCOM/FRED)
        "ust_5y": "^FVX",
        "ust_10y": "^TNX",
        "ust_30y": "^TYX",
    }
    # FRED residual: sem equivalente Yahoo com a mesma definição.
    # - DTWEXBGS: dólar amplo ponderado por comércio (o DXY/DX-Y.NYB é outro
    #   índice: 6 moedas, outro nível — não é substituto silencioso).
    # - DGS2: yield 2 anos (2YY=F é ilíquido, ~1 ponto/mês — não confiável).
    # - PIORECRUSDM: minério mensal FMI (TIO=F é futuro diário SGX — outra
    #   definição/frequência).
    fred_hist_specs = {
        "minerio": "PIORECRUSDM",
        "usd_index": "DTWEXBGS",
        "ust_2y": "DGS2",
    }

    histories: dict[str, pd.DataFrame] = {}
    for chave, ticker in yahoo_hist_specs.items():
        histories[chave] = _yahoo_history(ticker, range_="2y")
        if histories[chave].empty:
            ausentes.append(chave)
    for chave, sid in fred_hist_specs.items():
        histories[chave] = _fred_series_history(sid)
        if histories[chave].empty:
            ausentes.append(f"{chave} (FRED {sid})")

    def last_two(chave: str) -> tuple[Optional[pd.Timestamp], Optional[float], Optional[float]]:
        return _last_two_from_history(histories.get(chave, pd.DataFrame()))

    wti_dt, wti_last, wti_prev = last_two("wti")
    brent_dt, brent_last, brent_prev = last_two("brent")
    iron_dt, iron_last, iron_prev = last_two("minerio")
    ouro_dt, ouro_last, ouro_prev = last_two("ouro")
    usd_dt, usd_last, usd_prev = last_two("usd_index")
    vix_dt, vix_last, vix_prev = last_two("vix")
    sp500_dt, sp500_last, sp500_prev = last_two("sp500")
    nasdaq_dt, nasdaq_last, nasdaq_prev = last_two("nasdaq")
    dgs2_dt, dgs2_last, dgs2_prev = last_two("ust_2y")
    dgs5_dt, dgs5_last, dgs5_prev = last_two("ust_5y")
    dgs10_dt, dgs10_last, dgs10_prev = last_two("ust_10y")
    dgs30_dt, dgs30_last, dgs30_prev = last_two("ust_30y")

    class _Ouro:
        close = ouro_last
        ref_date = ouro_dt

        @property
        def var_pct(self) -> Optional[float]:
            if ouro_last is None or not ouro_prev:
                return None
            return (ouro_last / ouro_prev - 1.0) * 100.0

    ouro_q = _Ouro() if ouro_last is not None else None

    def pct(last: Optional[float], prev: Optional[float]) -> Optional[float]:
        if last is None or prev is None:
            return None
        try:
            if float(prev) == 0:
                return None
            return (float(last) / float(prev) - 1.0) * 100.0
        except Exception:
            return None

    if ausentes:
        print(f"[MERCADOS] Sem dados nesta execução (histórico preservado): {', '.join(ausentes)}")

    # Nenhuma fonte respondeu: não tocar no arquivo (a última base boa
    # permanece byte a byte como estava).
    snapshot_ok = any(
        q is not None
        for q in (nikkei, kospi, hang_seng, taiex, xangai, asx, stoxx, dax,
                  ftse100, cac40, ftse_mib, dow_fut, sp_fut, nasdaq_fut,
                  eurusd, gbpusd, usdjpy, usdcny)
    )
    historico_ok = any(not h.empty for h in histories.values())
    if not snapshot_ok and not historico_ok:
        raise RuntimeError(
            "Mercados globais: nenhuma fonte retornou dados; "
            "historico anterior preservado."
        )

    # Data da linha de snapshot: dia da coleta em Brasília. Ela NÃO é a
    # data de referência de nenhum ativo (cada coluna carrega seu
    # ``*_data_ref``); datar pelo relógio do servidor (UTC no job) punha
    # a coleta da noite de Brasília no dia seguinte.
    snap_date = pd.Timestamp(_data_snapshot())

    # Colunas removidas por política "sem proxy" (mantém o snapshot limpo e consistente).
    drop_cols = [
        "shenzhen_nivel",
        "shenzhen_var_pct",
    ]

    row = {
        "data": snap_date,
        # Hora da coleta (BRT): é ela que decide parcial vs
        # fechamento no overnight, não a hora da exportação.
        # Linhas de histórico sobreposto ficam sem coletado_em.
        "coletado_em": datetime.now(TZ).isoformat(timespec="seconds"),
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
        "dax_nivel": getattr(dax, "close", None),
        "dax_var_pct": getattr(dax, "var_pct", None),
        "dax_data_ref": getattr(dax, "ref_date", None),
        "ftse100_nivel": getattr(ftse100, "close", None),
        "ftse100_var_pct": getattr(ftse100, "var_pct", None),
        "ftse100_data_ref": getattr(ftse100, "ref_date", None),
        "cac40_nivel": getattr(cac40, "close", None),
        "cac40_var_pct": getattr(cac40, "var_pct", None),
        "cac40_data_ref": getattr(cac40, "ref_date", None),
        "ftse_mib_nivel": getattr(ftse_mib, "close", None),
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
        "eurusd_var_pct": getattr(eurusd, "var_pct", None),
        "eurusd_data_ref": getattr(eurusd, "ref_date", None),
        "gbpusd": getattr(gbpusd, "close", None),
        "gbpusd_var_pct": getattr(gbpusd, "var_pct", None),
        "gbpusd_data_ref": getattr(gbpusd, "ref_date", None),
        "usdjpy": getattr(usdjpy, "close", None),
        "usdjpy_var_pct": getattr(usdjpy, "var_pct", None),
        "usdjpy_data_ref": getattr(usdjpy, "ref_date", None),
        "usdcny": getattr(usdcny, "close", None),
        "usdcny_var_pct": getattr(usdcny, "var_pct", None),
        "usdcny_data_ref": getattr(usdcny, "ref_date", None),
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

    # Mantém uma janela histórica real para os gráficos: sobrepõe ~2 anos das
    # séries com histórico (Yahoo/FRED) sem apagar colunas/datas fora da janela.
    historico_specs = [
        ("wti", "wti_usd", "wti_var_pct", "pct", "wti_data_ref"),
        ("brent", "brent_usd", "brent_var_pct", "pct", "brent_data_ref"),
        ("minerio", "minerio_ferro_usd", "minerio_ferro_var_pct", "pct", "minerio_ferro_data_ref"),
        ("ouro", "ouro_usd", "ouro_var_pct", "pct", "ouro_data_ref"),
        ("usd_index", "usd_index_nivel", "usd_index_var_pct", "pct", "usd_index_data_ref"),
        ("vix", "vix_nivel", "vix_var_pct", "pct", "vix_data_ref"),
        ("sp500", "sp500_nivel", "sp500_var_pct", "pct", "sp500_data_ref"),
        ("nasdaq", "nasdaq_nivel", "nasdaq_var_pct", "pct", "nasdaq_data_ref"),
        ("ust_2y", "ust_2y", "ust_2y_var_pp", "diff", "ust_2y_data_ref"),
        ("ust_5y", "ust_5y", "ust_5y_var_pp", "diff", "ust_5y_data_ref"),
        ("ust_10y", "ust_10y", "ust_10y_var_pp", "diff", "ust_10y_data_ref"),
        ("ust_30y", "ust_30y", "ust_30y_var_pp", "diff", "ust_30y_data_ref"),
    ]
    historico_specs = historico_specs + [
        (chave, nivel_col, f"{chave}_var_pct", "pct", f"{chave}_data_ref")
        for chave, _tickers, nivel_col in snapshot_specs
    ]
    histories.update(snapshot_histories)
    partes_hist: list[pd.DataFrame] = []
    for chave, value_col, change_col, change_kind, ref_col in historico_specs:
        history = histories.get(chave, pd.DataFrame())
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
        partes_hist.append(part)

    if partes_hist:
        overlay = partes_hist[0]
        for part in partes_hist[1:]:
            overlay = overlay.merge(part, on="data", how="outer")
        df_old = _overlay_market_history(df_old, overlay)

    df_new = df_new.drop(columns=[c for c in drop_cols if c in df_new.columns], errors="ignore")
    # Coluna integralmente vazia no snapshot (ativo que falhou nesta
    # coleta) não entra na sobreposição: ela apagaria a coluna inteira
    # do histórico se fosse tratada como "valor novo".
    df_new = df_new.dropna(axis=1, how="all")

    # Sobreposição POR COLUNA, nunca concat+dedupe da linha inteira:
    # quando a data do snapshot coincide com uma data do histórico, a
    # linha nova (com NaN nos ativos que falharam e nas colunas só de
    # histórico, ex.: minério mensal) substituía a linha antiga e
    # apagava aqueles valores do dia. Valor novo vence onde existe;
    # onde é NaN, o histórico permanece.
    if df_old is None or df_old.empty:
        df_all = df_new.copy()
    else:
        df_all = _overlay_market_history(df_old, df_new)
    df_all = df_all.dropna(subset=["data"])
    value_columns = [column for column in df_all.columns if column != "data"]
    if value_columns:
        df_all = df_all.dropna(subset=value_columns, how="all")
    df_all = df_all.sort_values("data")
    df_all = df_all.drop_duplicates(subset=["data"], keep="last")

    # Garante remoção no arquivo final (inclusive se aparecer via concat/union)
    df_all = df_all.drop(columns=[c for c in drop_cols if c in df_all.columns], errors="ignore")

    # Se todas as fontes falharam, nao sobrescrever o historico valido com um
    # snapshot vazio (offline-first: a ultima base boa permanece publicada).
    value_columns = [column for column in df_all.columns if column != "data"]
    if not value_columns or df_all[value_columns].isna().all().all():
        raise RuntimeError(
            "Mercados globais: nenhuma fonte retornou dados; "
            "historico anterior preservado."
        )

    salvar_csv_atomico(df_all, MERCADOS_GLOBAIS_CSV, index=False)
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
        elif coluna not in ("data", "coletado_em"):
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

