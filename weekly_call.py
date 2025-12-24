# weekly_call.py
# -*- coding: utf-8 -*-

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import re
import unicodedata

from config import (
    AGENDA_RELEASES_CSV,
    FOCUS_CACHE_FILE,
    MERCADOS_GLOBAIS_CSV,
    NOTICIAS_CSV,
    WEEKLY_CALL_STATUS_JSON,
    WEEKLY_CALL_TXT,
    DATA_WEEKLY_CALL_DIR,
)


@dataclass(frozen=True)
class WeeklyCallDados:
    week_start: Optional[pd.Timestamp]
    week_end: Optional[pd.Timestamp]

    ibov: Dict[str, Any]
    ptax: Dict[str, Any]
    ouro: Dict[str, Any]

    focus: Dict[str, Any]

    # listas já selecionadas para o texto (derivadas de noticias.csv)
    noticias_ibov: List[Dict[str, Any]]
    noticias_dolar: List[Dict[str, Any]]
    noticias_focus: List[Dict[str, Any]]
    destaque_br: Optional[Dict[str, Any]]
    destaque_global: Optional[Dict[str, Any]]

    agenda_semana: List[Dict[str, Any]]


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

def _ts(d: Any) -> Optional[pd.Timestamp]:
    if d is None or (isinstance(d, float) and pd.isna(d)):
        return None
    try:
        out = pd.to_datetime(d)
        if pd.isna(out):
            return None
        return out
    except Exception:
        return None


def _fmt_dt_pt(d: Any) -> str:
    t = _ts(d)
    if t is None:
        return "-"
    try:
        return t.strftime("%d/%m/%Y")
    except Exception:
        return str(d)


def _fmt_brl(x: Any, digits: int = 4) -> str:
    try:
        v = float(x)
    except Exception:
        return "•"
    s = f"{v:.{digits}f}".replace(".", ",")
    return f"R$ {s}"


def _fmt_int_pt(x: Any) -> str:
    try:
        v = int(round(float(x)))
    except Exception:
        return "•"
    return f"{v:,}".replace(",", ".")


def _fmt_pct_pt(x: Any, digits: int = 2) -> str:
    try:
        v = float(x)
    except Exception:
        return "•"
    return f"{v:.{digits}f}".replace(".", ",") + "%"


def _classificar_movimento(pct: Optional[float], tol: float = 0.10) -> str:
    """tol em % (ex.: 0.10 = 0,10%)."""
    if pct is None or pd.isna(pct):
        return "andou de lado"
    if abs(float(pct)) <= tol:
        return "andou de lado"
    return "subiu" if pct > 0 else "caiu"


def _safe_read_csv(path: Path, **kwargs) -> pd.DataFrame:
    try:
        if not path.exists() or path.stat().st_size == 0:
            return pd.DataFrame()
        # Preferência: UTF-8 (arquivos gerados pelo job). Fallbacks ajudam em Windows.
        try:
            return pd.read_csv(path, encoding="utf-8", **kwargs)
        except Exception:
            pass
        try:
            return pd.read_csv(path, encoding="utf-8-sig", **kwargs)
        except Exception:
            pass
        return pd.read_csv(path, encoding="latin1", **kwargs)
    except Exception:
        return pd.DataFrame()


def _week_window_from_series(df: pd.DataFrame, date_col: str = "data") -> Tuple[Optional[pd.Timestamp], Optional[pd.Timestamp]]:
    if df is None or df.empty or date_col not in df.columns:
        return None, None
    d = pd.to_datetime(df[date_col], errors="coerce")
    d = d.dropna()
    if d.empty:
        return None, None
    end = pd.Timestamp(d.max()).normalize()
    # Janela “semanal” deve cobrir uma semana COMPLETA (Mon–Fri).
    # Então usamos a última 6ª feira <= data máxima disponível.
    last_friday = (end - pd.Timedelta(days=(int(end.weekday()) - 4) % 7)).normalize()
    start = (last_friday - pd.Timedelta(days=4)).normalize()  # monday of that week
    return start, last_friday


def _weekly_change_from_df(
    df: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    date_col: str,
    value_col: str,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "start_date": None,
        "end_date": None,
        "start_value": None,
        "end_value": None,
        "var_pct": None,
    }
    if df is None or df.empty or date_col not in df.columns or value_col not in df.columns:
        return out

    tmp = df[[date_col, value_col]].copy()
    tmp[date_col] = pd.to_datetime(tmp[date_col], errors="coerce")
    tmp[value_col] = pd.to_numeric(tmp[value_col], errors="coerce")
    tmp = tmp.dropna(subset=[date_col, value_col])
    if tmp.empty:
        return out

    mask = (tmp[date_col] >= start) & (tmp[date_col] <= (end + pd.Timedelta(days=1)))
    w = tmp.loc[mask].sort_values(date_col)
    if w.empty:
        return out

    srow = w.iloc[0]
    erow = w.iloc[-1]

    sv = float(srow[value_col])
    ev = float(erow[value_col])

    out["start_date"] = pd.Timestamp(srow[date_col]).normalize()
    out["end_date"] = pd.Timestamp(erow[date_col]).normalize()
    out["start_value"] = sv
    out["end_value"] = ev
    if sv != 0:
        out["var_pct"] = (ev / sv - 1.0) * 100.0

    return out


def _asof_change_from_df(
    df: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    date_col: str,
    value_col: str,
    max_lookback_days: int = 14,
) -> Dict[str, Any]:
    """Variação usando 'asof' (último dado conhecido) para start e end.

    Útil quando o CSV não tem observação exatamente dentro da janela Mon–Fri,
    mas tem dados imediatamente antes (ex.: feriados ou falhas de coleta).
    """
    out: Dict[str, Any] = {
        "start_date": None,
        "end_date": None,
        "start_value": None,
        "end_value": None,
        "var_pct": None,
    }
    if df is None or df.empty or date_col not in df.columns or value_col not in df.columns:
        return out

    tmp = df[[date_col, value_col]].copy()
    tmp[date_col] = pd.to_datetime(tmp[date_col], errors="coerce")
    tmp[value_col] = pd.to_numeric(tmp[value_col], errors="coerce")
    tmp = tmp.dropna(subset=[date_col, value_col]).sort_values(date_col)
    if tmp.empty:
        return out

    lookback = pd.Timedelta(days=max(int(max_lookback_days), 0))
    start_lb = start - lookback
    end_lb = end - lookback

    s = tmp[(tmp[date_col] <= start) & (tmp[date_col] >= start_lb)].copy()
    e = tmp[(tmp[date_col] <= (end + pd.Timedelta(days=1))) & (tmp[date_col] >= end_lb)].copy()
    if s.empty or e.empty:
        return out

    srow = s.iloc[-1]
    erow = e.iloc[-1]

    sv = float(srow[value_col])
    ev = float(erow[value_col])

    out["start_date"] = pd.Timestamp(srow[date_col]).normalize()
    out["end_date"] = pd.Timestamp(erow[date_col]).normalize()
    out["start_value"] = sv
    out["end_value"] = ev
    if sv != 0:
        out["var_pct"] = (ev / sv - 1.0) * 100.0
    return out


def _news_text(row: pd.Series) -> str:
    t = str(row.get("titulo", "") or "")
    r = str(row.get("resumo", "") or "")
    f = str(row.get("fonte", "") or "")
    return f"{t}\n{r}\n{f}".strip()


def _norm(s: str) -> str:
    s = str(s or "")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    return s


def _score_keywords(text: str, keywords: List[str]) -> int:
    s = _norm(text or "")
    score = 0
    for kw in keywords:
        kw2 = _norm((kw or "").strip())
        if not kw2:
            continue
        # keywords curtas podem gerar falso positivo se usadas como substring.
        # Aqui usamos word-boundary quando o token é alfanumérico simples.
        if re.fullmatch(r"[a-z0-9_]+", kw2):
            score += len(re.findall(rf"\b{re.escape(kw2)}\b", s))
        else:
            score += s.count(kw2)
    return int(score)


def _clean_resumo(resumo: str) -> str:
    s = (resumo or "").strip()
    if not s:
        return ""
    # remove artefatos comuns de portais (menus/boilerplate)
    # 1) remove tokens explícitos
    s = re.sub(r"A\+\s*A-", " ", s)
    s = s.replace("-->", " ")
    s = re.sub(r"\bPOR\s*-\s*Portugu[eê]s\b", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\bENG\s*-\s*English\b", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\bESP\s*-\s*Espa[ñn]ol\b", " ", s, flags=re.IGNORECASE)
    # 2) corta no primeiro bloco de boilerplate quando aparecer
    for marker in ["Menu A+", "Início Últimas Notícias", "Feed Rss", "Whatsapp", "Tabelas", "Radioagência"]:
        idx = s.find(marker)
        if idx >= 0:
            s = s[:idx].strip()
    s = re.sub(r"\s+", " ", s).strip()
    # se sobrar só boilerplate curto (ex.: "POR"), descarta
    if len(s) < 40:
        return ""
    return s


def _themes_from_news(items: List[Dict[str, Any]]) -> str:
    if not items:
        return ""

    theme_map = {
        "juros": ["juros", "selic", "copom", "fed", "bce"],
        "inflação": ["inflacao", "ipca", "precos"],
        "atividade": ["pib", "atividade", "industria", "servicos", "varejo", "desaceleracao", "recu"],
        "fiscal": ["orcamento", "divida", "gasto", "arcabouco"],
        "externo": ["china", "eua", "dolar", "cambio", "exporta", "importa"],
    }

    counts = {k: 0 for k in theme_map}
    for it in items:
        t = _norm(str(it.get("titulo", "") or "") + " " + str(it.get("resumo", "") or ""))
        for theme, kws in theme_map.items():
            for kw in kws:
                if _norm(kw) and re.search(rf"\b{re.escape(_norm(kw))}\b", t):
                    counts[theme] += 1
                    break

    ranked = [k for k, v in sorted(counts.items(), key=lambda kv: kv[1], reverse=True) if v > 0]
    if not ranked:
        return ""
    return ", ".join(ranked[:3])


def _recent_change_from_df(
    df: pd.DataFrame,
    date_col: str,
    value_col: str,
    n: int = 5,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "start_date": None,
        "end_date": None,
        "start_value": None,
        "end_value": None,
        "var_pct": None,
    }
    if df is None or df.empty or date_col not in df.columns or value_col not in df.columns:
        return out

    tmp = df[[date_col, value_col]].copy()
    tmp[date_col] = pd.to_datetime(tmp[date_col], errors="coerce")
    tmp[value_col] = pd.to_numeric(tmp[value_col], errors="coerce")
    tmp = tmp.dropna(subset=[date_col, value_col]).sort_values(date_col)
    if tmp.empty:
        return out

    w = tmp.tail(max(int(n), 2))
    srow = w.iloc[0]
    erow = w.iloc[-1]
    sv = float(srow[value_col])
    ev = float(erow[value_col])

    out["start_date"] = pd.Timestamp(srow[date_col]).normalize()
    out["end_date"] = pd.Timestamp(erow[date_col]).normalize()
    out["start_value"] = sv
    out["end_value"] = ev
    if sv != 0:
        out["var_pct"] = (ev / sv - 1.0) * 100.0
    return out


def _select_noticias(
    df_news: pd.DataFrame,
    start: Optional[pd.Timestamp],
    end: Optional[pd.Timestamp],
    escopo: Optional[str],
    keywords: List[str],
    k: int = 3,
    exclude_links: Optional[set] = None,
    require_title_hit: bool = False,
    exclude_title_patterns: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    if exclude_links is None:
        exclude_links = set()

    if df_news is None or df_news.empty or start is None or end is None:
        return []

    tmp = df_news.copy()
    if "data" in tmp.columns:
        tmp["data"] = pd.to_datetime(tmp["data"], errors="coerce")
    else:
        return []

    tmp = tmp[tmp["data"].notna()].copy()
    tmp = tmp[(tmp["data"] >= start) & (tmp["data"] <= (end + pd.Timedelta(days=1)))].copy()

    if escopo and "escopo" in tmp.columns:
        tmp["_esc"] = tmp["escopo"].astype(str).str.strip().str.lower()
        esc = str(escopo).strip().lower()
        tmp = tmp[tmp["_esc"].str.contains(esc, na=False)].copy()

    if tmp.empty:
        return []

    if exclude_title_patterns:
        tnorm = tmp.get("titulo", "").astype(str).map(_norm)
        for pat in exclude_title_patterns:
            try:
                rx = re.compile(pat, flags=re.IGNORECASE)
                tmp = tmp[~tnorm.map(lambda s: bool(rx.search(s)))].copy()
            except Exception:
                continue
        if tmp.empty:
            return []

    def _row_score(r: pd.Series) -> int:
        title = str(r.get("titulo", "") or "")
        full = _news_text(r)
        title_hits = _score_keywords(title, keywords)
        return 3 * title_hits + _score_keywords(full, keywords)

    tmp["_score"] = tmp.apply(_row_score, axis=1)
    if require_title_hit:
        tmp["_title_hits"] = tmp["titulo"].astype(str).map(lambda s: _score_keywords(s, keywords))
        tmp = tmp[tmp["_title_hits"] > 0].copy()
    tmp = tmp[tmp["_score"] > 0].copy()
    if tmp.empty:
        return []

    tmp = tmp.sort_values(["_score", "data"], ascending=[False, False]).head(max(k * 10, 20))

    # dedupe por título (remove variações triviais e repetição)
    def _title_key(s: Any) -> str:
        t = _norm(str(s or ""))
        t = re.sub(r"[^a-z0-9\s]", " ", t)
        t = re.sub(r"\s+", " ", t).strip()
        return t

    tmp["_tkey"] = tmp.get("titulo", "").map(_title_key)
    tmp = tmp[tmp["_tkey"] != ""].copy()
    tmp = tmp.drop_duplicates(subset=["_tkey"], keep="first")

    items: List[Dict[str, Any]] = []
    for _, row in tmp.iterrows():
        link = str(row.get("link", "") or "").strip()
        if link and link in exclude_links:
            continue
        titulo = str(row.get("titulo", "") or "").strip()
        resumo = str(row.get("resumo", "") or "").strip()
        fonte = str(row.get("fonte", "") or "").strip()
        data_ = row.get("data")

        if not titulo:
            continue

        items.append(
            {
                "data": _ts(data_),
                "titulo": titulo,
                "resumo": resumo,
                "fonte": fonte,
                "link": link,
            }
        )
        if link:
            exclude_links.add(link)
        if len(items) >= k:
            break

    return items


def _best_destaque(
    df_news: pd.DataFrame,
    start: Optional[pd.Timestamp],
    end: Optional[pd.Timestamp],
    escopo: str,
    exclude_links: set,
) -> Optional[Dict[str, Any]]:
    if df_news is None or df_news.empty or start is None or end is None:
        return None

    tmp = df_news.copy()
    if "data" not in tmp.columns:
        return None

    tmp["data"] = pd.to_datetime(tmp["data"], errors="coerce")
    tmp = tmp[tmp["data"].notna()].copy()
    tmp = tmp[(tmp["data"] >= start) & (tmp["data"] <= (end + pd.Timedelta(days=1)))].copy()

    if "escopo" in tmp.columns:
        tmp["_esc"] = tmp["escopo"].astype(str).str.strip().str.lower()
        tmp = tmp[tmp["_esc"].str.contains(str(escopo).strip().lower(), na=False)].copy()

    if tmp.empty:
        return None

    # heurística simples: maior resumo + mais recente
    tmp["_res_len"] = tmp.get("resumo", "").astype(str).map(lambda s: len(s.strip()))
    tmp = tmp.sort_values(["_res_len", "data"], ascending=[False, False])

    for _, row in tmp.iterrows():
        link = str(row.get("link", "") or "").strip()
        if link and link in exclude_links:
            continue
        titulo = str(row.get("titulo", "") or "").strip()
        if not titulo:
            continue
        return {
            "data": _ts(row.get("data")),
            "titulo": titulo,
            "resumo": _clean_resumo(str(row.get("resumo", "") or "")),
            "fonte": str(row.get("fonte", "") or "").strip(),
            "link": link,
        }

    return None


def _truncate(txt: str, n: int = 260) -> str:
    s = (txt or "").strip()
    if len(s) <= n:
        return s
    cut = s[: n - 1].rstrip()
    # tenta não cortar no meio da palavra
    if " " in cut:
        cut2 = cut.rsplit(" ", 1)[0].rstrip()
        if len(cut2) >= max(40, int(n * 0.6)):
            cut = cut2
    return cut + "…"


def _first_sentence(txt: str) -> str:
    s = (txt or "").strip()
    if not s:
        return ""
    m = re.search(r"(.+?[\.!\?])\s+", s)
    if m:
        return m.group(1).strip()
    return s


def _news_snippets(items: List[Dict[str, Any]], max_items: int = 2, max_len: int = 160) -> List[str]:
    out: List[str] = []
    for it in (items or [])[: max(int(max_items), 0)]:
        titulo = str(it.get("titulo", "") or "").strip()
        fonte = str(it.get("fonte", "") or "").strip()
        resumo = _clean_resumo(str(it.get("resumo", "") or ""))
        r1 = _first_sentence(resumo)
        r1 = _truncate(r1, max_len) if r1 else ""
        if not titulo:
            continue
        head = f"{titulo}{f' ({fonte})' if fonte else ''}"
        # Evita caracteres que podem quebrar em alguns consoles/encodings
        out.append(f"{head} - {r1}" if r1 else head)
    return out


def _journalistic_from_snips(snips: List[str], lead: str) -> str:
    sn = [str(s).strip() for s in (snips or []) if str(s or "").strip()]
    if not sn:
        return ""
    def _end(s: str) -> str:
        s = (s or "").strip()
        if not s:
            return ""
        return s if s[-1] in ".!?" else (s + ".")
    if len(sn) == 1:
        return f"{lead} {_end(sn[0])}"
    # duas frases curtas, mais fluídas do que uma lista grande
    return f"{lead} {_end(sn[0])} Também chamou atenção: {_end(sn[1])}"


def _fmt_news_inline(items: List[Dict[str, Any]]) -> str:
    if not items:
        return ""
    parts = []
    for it in items:
        titulo = str(it.get("titulo", "") or "").strip()
        fonte = str(it.get("fonte", "") or "").strip()
        if not titulo:
            continue
        if fonte:
            parts.append(f"{titulo} ({fonte})")
        else:
            parts.append(titulo)
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return parts[0] + "; " + parts[1]
    return "; ".join(parts[:3])


def _load_focus_ipca_current_and_next_year(
    focus_csv: Path,
    year: int,
    max_date: Optional[pd.Timestamp] = None,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "data": None,
        "data_prev": None,
        "data_curr": None,
        "data_curr_prev": None,
        "data_next": None,
        "data_next_prev": None,
        "ipca_curr": None,
        "ipca_next": None,
        "ipca_curr_prev": None,
        "ipca_next_prev": None,
        "year": year,
    }

    df = _safe_read_csv(focus_csv)
    if df.empty:
        return out

    # Compatibilidade com o schema atual do CSV do Focus:
    # - o job salva CSV "cru" (Indicador, Data, DataReferencia, Mediana, ...)
    # - o app pode ter versões antigas que salvavam colunas derivadas (ano_ref, indicador_norm)
    if "Data" not in df.columns or "Mediana" not in df.columns:
        return out

    tmp = df.copy()

    if "indicador_norm" not in tmp.columns:
        if "Indicador" not in tmp.columns:
            return out
        tmp["indicador_norm"] = tmp["Indicador"].astype(str).apply(_norm)
    else:
        tmp["indicador_norm"] = tmp["indicador_norm"].astype(str).apply(_norm)

    if "ano_ref" not in tmp.columns:
        if "DataReferencia" not in tmp.columns:
            return out
        tmp["ano_ref"] = tmp["DataReferencia"].astype(str).str[:4]

    tmp["Data"] = pd.to_datetime(tmp["Data"], errors="coerce")
    tmp["Mediana"] = pd.to_numeric(tmp["Mediana"], errors="coerce")
    tmp["ano_ref"] = pd.to_numeric(tmp["ano_ref"], errors="coerce")
    tmp = tmp.dropna(subset=["Data", "Mediana", "ano_ref"])

    if max_date is not None:
        md = pd.Timestamp(max_date).normalize()
        tmp = tmp[tmp["Data"] <= (md + pd.Timedelta(days=1))].copy()

    tmp = tmp[tmp["indicador_norm"].astype(str).str.contains(r"\bipca\b", na=False)].copy()
    if tmp.empty:
        return out

    # Resolve duplicidade: agrega por Data e ano_ref
    g = tmp.groupby(["Data", "ano_ref"], as_index=False)["Mediana"].median()

    # seleciona apenas ano corrente e próximo
    g = g[g["ano_ref"].isin([year, year + 1])].copy()
    if g.empty:
        return out

    # tenta compor uma edição com ambos anos; se não der, cai para um resumo por ano
    pivot = g.pivot(index="Data", columns="ano_ref", values="Mediana").sort_index()
    pivot = pivot.dropna(how="all")
    if pivot.empty:
        return out

    # 1) preenche por ano (mais robusto quando um dos anos "some" em edições mais recentes)
    if year in pivot.columns:
        s = pivot[year].dropna()
        if not s.empty:
            d_last = s.index.max()
            out["data_curr"] = pd.Timestamp(d_last).normalize()
            out["ipca_curr"] = float(s.loc[d_last])
            prev = [d for d in s.index if d < d_last]
            if prev:
                d_prev = prev[-1]
                out["data_curr_prev"] = pd.Timestamp(d_prev).normalize()
                out["ipca_curr_prev"] = float(s.loc[d_prev])

    if (year + 1) in pivot.columns:
        s2 = pivot[year + 1].dropna()
        if not s2.empty:
            d_last2 = s2.index.max()
            out["data_next"] = pd.Timestamp(d_last2).normalize()
            out["ipca_next"] = float(s2.loc[d_last2])
            prev2 = [d for d in s2.index if d < d_last2]
            if prev2:
                d_prev2 = prev2[-1]
                out["data_next_prev"] = pd.Timestamp(d_prev2).normalize()
                out["ipca_next_prev"] = float(s2.loc[d_prev2])

    # 2) se existir uma edição com ambos anos, usa apenas se não estiver muito defasada vs o mais recente por ano
    pivot2 = pivot.dropna(subset=[year, year + 1], how="any")
    if not pivot2.empty:
        last_both = pd.Timestamp(pivot2.index.max()).normalize()

        newest = None
        for dk in [out.get("data_curr"), out.get("data_next")]:
            if dk is None:
                continue
            newest = dk if newest is None else max(pd.Timestamp(newest).normalize(), pd.Timestamp(dk).normalize())

        # se a última edição com ambos estiver bem atrás do mais recente, preferimos o modo "por ano"
        if newest is not None and (pd.Timestamp(newest).normalize() - last_both).days > 7:
            return out

        out["data"] = last_both
        out["ipca_curr"] = float(pivot2.loc[last_both].get(year)) if year in pivot2.columns else out.get("ipca_curr")
        out["ipca_next"] = float(pivot2.loc[last_both].get(year + 1)) if (year + 1) in pivot2.columns else out.get("ipca_next")

        prev_dates = [d for d in pivot2.index if d < last_both]
        if prev_dates:
            prev_both = pd.Timestamp(prev_dates[-1]).normalize()
            out["data_prev"] = prev_both
            out["ipca_curr_prev"] = float(pivot2.loc[prev_both].get(year)) if year in pivot2.columns else out.get("ipca_curr_prev")
            out["ipca_next_prev"] = float(pivot2.loc[prev_both].get(year + 1)) if (year + 1) in pivot2.columns else out.get("ipca_next_prev")

    return out


def coletar_dados_weekly_call() -> WeeklyCallDados:
    # 1) séries BR (Ibov/PTAX) definem a janela “da semana”
    df_ibov = _safe_read_csv(Path("data/curto_prazo/ibovespa_ipea.csv"))
    df_ptax = _safe_read_csv(Path("data/curto_prazo/ptax_venda.csv"))

    ib_start, ib_end = _week_window_from_series(df_ibov, "data")
    px_start, px_end = _week_window_from_series(df_ptax, "data")

    # usa o fim mais conservador (garante que ambos tenham observações próximas)
    ends = [d for d in [ib_end, px_end] if d is not None]
    end = min(ends) if ends else None

    start = None
    if end is not None:
        # start sempre é 2ª feira da semana terminando na 6ª
        start = (end - pd.Timedelta(days=4)).normalize()

    ibov = _weekly_change_from_df(df_ibov, start, end, "data", "valor") if start is not None and end is not None else {}
    ptax = _weekly_change_from_df(df_ptax, start, end, "data", "valor") if start is not None and end is not None else {}

    # 2) ouro (mercados globais)
    df_mundo = _safe_read_csv(MERCADOS_GLOBAIS_CSV)
    ouro: Dict[str, Any] = {}
    if start is not None and end is not None:
        ouro = _weekly_change_from_df(df_mundo, start, end, "data", "ouro_usd")
        if (not ouro) or (ouro.get("end_value") is None):
            ouro = _asof_change_from_df(df_mundo, start, end, "data", "ouro_usd", max_lookback_days=21)
    # fallback final: usa as últimas observações disponíveis
    if (not ouro) or (ouro.get("end_value") is None):
        ouro = _recent_change_from_df(df_mundo, "data", "ouro_usd", n=5)

    # 3) Focus (IPCA ano corrente e próximo)
    base_year = int((end.year if end is not None else date.today().year))
    focus = _load_focus_ipca_current_and_next_year(FOCUS_CACHE_FILE, base_year, max_date=end)

    # 4) notícias da semana
    df_news = _safe_read_csv(NOTICIAS_CSV)
    exclude_links: set = set()

    # Evita 'bolsa' (captura Bolsa Família). Usa termos mais específicos de mercado.
    kw_ibov = ["ibovespa", "bovespa", "bolsa", "bolsa de valores", "b3", "acoes", "pregao", "mercado acionario"]
    kw_dolar = ["dolar", "cambio", "ptax", "brl", "usd"]
    kw_focus = ["boletim focus", "focus", "ipca", "inflacao", "selic", "copom", "juros", "expectativa"]

    noticias_ibov = _select_noticias(
        df_news,
        start,
        end,
        escopo="brasil",
        keywords=kw_ibov,
        k=3,
        exclude_links=exclude_links,
        require_title_hit=False,
        exclude_title_patterns=[r"\bbolsa\s+famil"],
    )
    noticias_dolar = _select_noticias(
        df_news,
        start,
        end,
        escopo="brasil",
        keywords=kw_dolar,
        k=3,
        exclude_links=exclude_links,
        require_title_hit=False,
    )
    noticias_focus = _select_noticias(
        df_news,
        start,
        end,
        escopo="brasil",
        keywords=kw_focus,
        k=3,
        exclude_links=exclude_links,
        require_title_hit=False,
    )

    destaque_br = _best_destaque(df_news, start, end, escopo="brasil", exclude_links=exclude_links)
    if destaque_br and destaque_br.get("link"):
        exclude_links.add(destaque_br["link"])

    # global highlight
    kw_global = ["eua", "fed", "powell", "china", "europa", "bce", "geopol", "guerra", "petróleo", "petroleo", "ouro", "gold"]
    destaque_global = _best_destaque(df_news, start, end, escopo="global", exclude_links=exclude_links)
    if not destaque_global:
        sel = _select_noticias(df_news, start, end, escopo="global", keywords=kw_global, k=1, exclude_links=exclude_links)
        destaque_global = sel[0] if sel else None

    # 5) agenda: semana seguinte (2ª a 6ª da semana seguinte)
    agenda_semana: List[Dict[str, Any]] = []
    df_ag = _safe_read_csv(AGENDA_RELEASES_CSV)
    if start is not None and end is not None and (df_ag is not None) and (not df_ag.empty) and ("data" in df_ag.columns):
        tmp = df_ag.copy()
        tmp["data"] = pd.to_datetime(tmp["data"], errors="coerce")
        tmp = tmp[tmp["data"].notna()].copy()

        next_monday = (end + pd.Timedelta(days=(7 - int(end.weekday())))).normalize()
        next_end = next_monday + pd.Timedelta(days=4)  # Friday

        tmp = tmp[(tmp["data"] >= next_monday) & (tmp["data"] <= next_end)].copy()
        if not tmp.empty:
            tmp = tmp.sort_values(["data", "regiao", "evento"], ascending=[True, True, True])
            for _, r in tmp.head(12).iterrows():
                agenda_semana.append(
                    {
                        "data": _ts(r.get("data")),
                        "regiao": str(r.get("regiao", "") or "").strip(),
                        "evento": str(r.get("evento", "") or "").strip(),
                        "hora_local": str(r.get("hora_local", "") or "").strip(),
                        "fonte": str(r.get("fonte", "") or "").strip(),
                    }
                )

    return WeeklyCallDados(
        week_start=start,
        week_end=end,
        ibov=ibov,
        ptax=ptax,
        ouro=ouro,
        focus=focus,
        noticias_ibov=noticias_ibov,
        noticias_dolar=noticias_dolar,
        noticias_focus=noticias_focus,
        destaque_br=destaque_br,
        destaque_global=destaque_global,
        agenda_semana=agenda_semana,
    )


def gerar_weekly_call(d: WeeklyCallDados) -> str:
    start = d.week_start
    end = d.week_end

    if start is None or end is None:
        return "CALL SEMANAL\nSem dados suficientes para compor a semana (verifique os CSVs offline).\n"

    header = "CALL SEMANAL\n" + f"Semana: {_fmt_dt_pt(start)}–{_fmt_dt_pt(end)}\n"

    # -----------------------------------------------------------------
    # 1) Brasil: Ibov + Dólar + contexto por notícias (sem inventar)
    # -----------------------------------------------------------------
    ib = d.ibov or {}
    px = d.ptax or {}

    ib_var = ib.get("var_pct")
    px_var = px.get("var_pct")

    ib_move = _classificar_movimento(ib_var)
    px_move = _classificar_movimento(px_var)

    ib_txt = ""
    if ib.get("end_value") is not None:
        ib_txt = (
            f"O Ibovespa {ib_move} {_fmt_pct_pt(abs(ib_var) if ib_var is not None else None)} "
            f"na semana, encerrando aos {_fmt_int_pt(ib.get('end_value'))} pontos "
            f"({_fmt_dt_pt(ib.get('end_date'))})."
        )

    px_txt = ""
    if px.get("end_value") is not None:
        px_txt = (
            f"No câmbio, o dólar (PTAX) {px_move} {_fmt_pct_pt(abs(px_var) if px_var is not None else None)} "
            f"e fechou em {_fmt_brl(px.get('end_value'))} ({_fmt_dt_pt(px.get('end_date'))})."
        )

    # contexto: usa resumos curtos para soar mais natural (sem inferir causalidade)
    ib_snip = _news_snippets(d.noticias_ibov, max_items=2)
    px_snip = _news_snippets(d.noticias_dolar, max_items=2)

    ctx_parts: List[str] = []
    s1 = _journalistic_from_snips(ib_snip, "No noticiário local, destaque para")
    s2 = _journalistic_from_snips(px_snip, "No câmbio, destaque para")
    if s1:
        ctx_parts.append(s1)
    if s2:
        ctx_parts.append(s2)

    if ctx_parts:
        temas_txt = " ".join(ctx_parts)
        th = _themes_from_news(d.noticias_ibov + d.noticias_dolar)
        if th:
            temas_txt += f" Nos temas recorrentes, apareceram: {th}."
    else:
        temas_txt = "Nesta semana, a base offline de notícias não trouxe itens suficientes para contextualizar bolsa/câmbio."

    p1 = "\n".join([s for s in ["BRASIL", ib_txt + (" " if ib_txt and px_txt else "") + px_txt, temas_txt] if s.strip()])

    # -----------------------------------------------------------------
    # 2) Focus: direção e magnitude (ano corrente e próximo) + notícias
    # -----------------------------------------------------------------
    f = d.focus or {}
    fy = int(f.get("year") or end.year)
    fdate = f.get("data")
    fdate_curr = f.get("data_curr")
    fdate_next = f.get("data_next")

    def _delta(a: Any, b: Any) -> Optional[float]:
        try:
            if a is None or b is None:
                return None
            if pd.isna(a) or pd.isna(b):
                return None
            return float(a) - float(b)
        except Exception:
            return None

    ipca_curr = f.get("ipca_curr")
    ipca_next = f.get("ipca_next")
    ipca_curr_prev = f.get("ipca_curr_prev")
    ipca_next_prev = f.get("ipca_next_prev")

    d_curr = _delta(ipca_curr, ipca_curr_prev)
    d_next = _delta(ipca_next, ipca_next_prev)

    def _dir_txt(delta_pp: Optional[float]) -> str:
        if delta_pp is None:
            return "não foi possível comparar"
        if abs(delta_pp) < 1e-9:
            return "ficou estável"
        return "subiu" if delta_pp > 0 else "caiu"

    def _fmt_pp(delta_pp: Optional[float]) -> str:
        if delta_pp is None:
            return "•"
        return _fmt_pct_pt(abs(delta_pp), digits=2).replace("%", " p.p.")

    if fdate is not None:
        suffix = ""
        try:
            if (pd.Timestamp(end).normalize() - pd.Timestamp(fdate).normalize()).days > 10:
                suffix = f"; última edição no CSV até {_fmt_dt_pt(end)}"
        except Exception:
            suffix = ""
        foco_l1 = (
            f"No Boletim Focus ({_fmt_dt_pt(fdate)}{suffix}), a mediana para IPCA {fy} foi "
            f"{_fmt_pct_pt(ipca_curr, digits=2) if ipca_curr is not None else '•'} "
            f"({_dir_txt(d_curr)} {_fmt_pp(d_curr)} vs. o relatório anterior), "
            f"e para IPCA {fy+1} foi {_fmt_pct_pt(ipca_next, digits=2) if ipca_next is not None else '•'} "
            f"({_dir_txt(d_next)} {_fmt_pp(d_next)})."
        )
    else:
        foco_l1 = (
            f"No Boletim Focus, a última leitura disponível para IPCA {fy} foi "
            f"{_fmt_pct_pt(ipca_curr, digits=2) if ipca_curr is not None else '•'} "
            f"({_fmt_dt_pt(fdate_curr)}; {_dir_txt(d_curr)} {_fmt_pp(d_curr)} vs. a edição anterior). "
            f"Para IPCA {fy+1}, a última leitura disponível foi "
            f"{_fmt_pct_pt(ipca_next, digits=2) if ipca_next is not None else '•'} "
            f"({_fmt_dt_pt(fdate_next)}; {_dir_txt(d_next)} {_fmt_pp(d_next)})."
        )

    focus_snip = _news_snippets(d.noticias_focus, max_items=2)
    if focus_snip:
        foco_l2 = _journalistic_from_snips(focus_snip, "Na cobertura sobre inflação e juros, destaque para")
        th = _themes_from_news(d.noticias_focus)
        if th:
            foco_l2 += f" Entre os temas mais citados, estiveram: {th}."
    else:
        foco_l2 = "Nesta semana, a base offline de notícias não trouxe itens suficientes para contextualizar inflação/juros."

    p2 = "\n".join(["FOCUS", foco_l1, foco_l2])

    # -----------------------------------------------------------------
    # 3) Destaque Brasil
    # -----------------------------------------------------------------
    p3 = "DESTAQUE BRASIL"
    if d.destaque_br:
        it = d.destaque_br
        resumo = _truncate(_clean_resumo(str(it.get("resumo", "") or "")), 320)
        fonte = str(it.get("fonte", "") or "").strip()
        p3 += "\n" + f"{it.get('titulo','').strip()} ({_fmt_dt_pt(it.get('data'))}{' | ' + fonte if fonte else ''}).\n{resumo}"
    else:
        p3 += "\n" + "Sem destaque selecionado (poucas notícias Brasil no recorte da semana)."

    # -----------------------------------------------------------------
    # 4) Internacional: Ouro + destaque global
    # -----------------------------------------------------------------
    ou = d.ouro or {}
    ou_var = ou.get("var_pct")
    ou_move = _classificar_movimento(ou_var)

    ou_txt = ""
    if ou.get("end_value") is not None:
        ou_sd = ou.get("start_date")
        ou_ed = ou.get("end_date")
        same_week = False
        try:
            if ou_sd is not None and ou_ed is not None:
                same_week = (pd.Timestamp(ou_sd).normalize() == start.normalize()) and (pd.Timestamp(ou_ed).normalize() == end.normalize())
        except Exception:
            same_week = False

        end_val = str(round(float(ou.get("end_value")), 2)).replace(".", ",")
        if same_week:
            ou_txt = (
                f"No ouro, o metal {ou_move} {_fmt_pct_pt(abs(ou_var) if ou_var is not None else None)} "
                f"na semana e encerrou em US$ {end_val} ({_fmt_dt_pt(ou.get('end_date'))})."
            )
        else:
            ou_txt = (
                f"No ouro, no último período disponível no CSV ({_fmt_dt_pt(ou_sd)}–{_fmt_dt_pt(ou_ed)}), "
                f"o metal {ou_move} {_fmt_pct_pt(abs(ou_var) if ou_var is not None else None)} "
                f"e encerrou em US$ {end_val} ({_fmt_dt_pt(ou.get('end_date'))})."
            )
    else:
        ou_txt = "Sem dado de ouro disponível no CSV offline desta semana."

    gl_txt = ""
    if d.destaque_global:
        it = d.destaque_global
        resumo = _truncate(_clean_resumo(str(it.get("resumo", "") or "")), 320)
        fonte = str(it.get("fonte", "") or "").strip()
        gl_txt = f"Destaque global: {it.get('titulo','').strip()} ({_fmt_dt_pt(it.get('data'))}{' | ' + fonte if fonte else ''}). {resumo}"
    else:
        gl_txt = "Sem notícia global selecionada no recorte da semana."

    p4 = "\n".join(["INTERNACIONAL", ou_txt, gl_txt])

    # -----------------------------------------------------------------
    # 5) Agenda da semana (próxima semana)
    # -----------------------------------------------------------------
    p5 = "AGENDA"
    if d.agenda_semana:
        reg_map = {"BR": "Brasil", "US": "EUA", "EU": "Europa", "CN": "China"}
        linhas = []
        for ev in d.agenda_semana[:10]:
            reg = reg_map.get(str(ev.get("regiao", "")).strip(), str(ev.get("regiao", "")).strip())
            hora = ev.get("hora_local", "")
            hora = "" if (hora is None or (isinstance(hora, float) and pd.isna(hora))) else str(hora).strip()
            hora = "" if hora.lower() == "nan" else hora
            hora_txt = f" {hora}" if hora else ""
            linhas.append(f"- {_fmt_dt_pt(ev.get('data'))}{hora_txt} | {reg}: {ev.get('evento','').strip()}")
        p5 += "\n" + "Principais eventos mapeados no calendário offline para a semana seguinte:\n" + "\n".join(linhas)
    else:
        p5 += (
            "\n" +
            "Sem eventos relevantes no calendário offline para a semana seguinte. "
            "(Se você quiser o fallback de ‘maiores altas/baixas de ações BR’, preciso de um CSV offline com preços/retornos por ticker.)"
        )

    return "\n\n".join([header.strip(), p1.strip(), p2.strip(), p3.strip(), p4.strip(), p5.strip()]) + "\n"


def gerar_status_weekly_call(d: WeeklyCallDados, out_path: Path) -> Path:
    required = {
        "ibovespa": Path("data/curto_prazo/ibovespa_ipea.csv"),
        "ptax": Path("data/curto_prazo/ptax_venda.csv"),
        "noticias": NOTICIAS_CSV,
        "mercados_globais": MERCADOS_GLOBAIS_CSV,
        "focus": FOCUS_CACHE_FILE,
    }

    missing_required = [k for k, p in required.items() if (not p.exists() or p.stat().st_size == 0)]

    # diagnóstico extra (sem rede): quão defasado está o Focus no CSV
    focus_info = d.focus or {}
    focus_last = None
    for k in ["data", "data_curr", "data_next"]:
        v = focus_info.get(k)
        if v is None:
            continue
        try:
            t = pd.to_datetime(v)
            if pd.isna(t):
                continue
            focus_last = t.normalize() if focus_last is None else max(focus_last, t.normalize())
        except Exception:
            continue

    focus_days_behind = None
    if focus_last is not None and d.week_end is not None:
        try:
            focus_days_behind = int((pd.Timestamp(d.week_end).normalize() - focus_last).days)
        except Exception:
            focus_days_behind = None

    payload = {
        "ok": len(missing_required) == 0 and (d.week_start is not None) and (d.week_end is not None),
        "week_start": _fmt_dt_pt(d.week_start),
        "week_end": _fmt_dt_pt(d.week_end),
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "missing_required": missing_required,
        "missing_required_count": len(missing_required),
        "focus_last_date": _fmt_dt_pt(focus_last) if focus_last is not None else None,
        "focus_days_behind_week_end": focus_days_behind,
        "out_path": str(out_path),
    }

    DATA_WEEKLY_CALL_DIR.mkdir(parents=True, exist_ok=True)
    WEEKLY_CALL_STATUS_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return WEEKLY_CALL_STATUS_JSON


def atualizar_weekly_call_cache(only_if_monday: bool = True) -> Optional[Path]:
    if only_if_monday:
        try:
            if date.today().weekday() != 0:  # Monday
                return None
        except Exception:
            return None

    d = coletar_dados_weekly_call()
    txt = gerar_weekly_call(d)

    DATA_WEEKLY_CALL_DIR.mkdir(parents=True, exist_ok=True)
    WEEKLY_CALL_TXT.write_text(txt, encoding="utf-8")
    gerar_status_weekly_call(d, WEEKLY_CALL_TXT)
    return WEEKLY_CALL_TXT
