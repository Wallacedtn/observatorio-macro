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
    ALLOW_NETWORK,
)

try:
    from noticias import enriquecer_conteudo_noticias_para_links
except Exception:  # pragma: no cover
    enriquecer_conteudo_noticias_para_links = None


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


def _clean_text_field(v: Any) -> str:
    if v is None:
        return ""
    try:
        if isinstance(v, float) and pd.isna(v):
            return ""
    except Exception:
        pass
    try:
        if pd.isna(v):
            return ""
    except Exception:
        pass
    s = str(v).strip()
    if not s:
        return ""
    if s.lower() in {"nan", "nat", "none"}:
        return ""
    return s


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

    # Trabalha em nível de dia (Mon–Fri), evitando capturar observações de sábado/domingo
    # quando o CSV tiver timestamps fora do padrão.
    tmp["_d"] = tmp[date_col].dt.normalize()
    mask = (tmp["_d"] >= pd.Timestamp(start).normalize()) & (tmp["_d"] <= pd.Timestamp(end).normalize())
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

    tmp["_d"] = tmp[date_col].dt.normalize()

    lookback = pd.Timedelta(days=max(int(max_lookback_days), 0))
    start_lb = start - lookback
    end_lb = end - lookback

    s = tmp[(tmp["_d"] <= pd.Timestamp(start).normalize()) & (tmp["_d"] >= pd.Timestamp(start_lb).normalize())].copy()
    e = tmp[(tmp["_d"] <= pd.Timestamp(end).normalize()) & (tmp["_d"] >= pd.Timestamp(end_lb).normalize())].copy()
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
    t = _clean_text_field(row.get("titulo", ""))
    r = _clean_text_field(row.get("resumo", ""))
    f = _clean_text_field(row.get("fonte", ""))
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


_STOPWORDS_PT = {
    "a", "o", "os", "as", "um", "uma", "uns", "umas",
    "de", "da", "do", "das", "dos", "em", "no", "na", "nos", "nas",
    "por", "para", "com", "sem", "sobre", "entre", "até", "após", "antes",
    "e", "ou", "mas", "porque", "que", "se", "ao", "aos", "à", "às",
    "como", "quando", "onde", "qual", "quais", "quem", "cujo", "cuja",
    "já", "ainda", "também", "mais", "menos", "muito", "muita", "muitos", "muitas",
    "ser", "estar", "ter", "há", "foi", "foram", "é", "são", "era", "eram",
    "uma", "um", "isso", "isto", "aquele", "aquela", "aquilo", "este", "esta",
    "diz", "disse", "afirmou", "segundo", "então",
}


def _split_sentences(text: str) -> List[str]:
    s = (text or "").strip()
    if not s:
        return []
    # Normaliza espaços mantendo pontuação.
    s = re.sub(r"\s+", " ", s).strip()
    parts = re.split(r"(?<=[\.!\?])\s+", s)
    out = [p.strip() for p in parts if p and p.strip()]
    return out


def _contextual_snippet(
    text: str,
    include_keywords: Optional[List[str]] = None,
    exclude_regexes: Optional[List[str]] = None,
    max_chars: int = 160,
) -> str:
    """Gera um snippet curto por sentença, evitando misturar temas e repetição de números."""

    txt = (text or "").strip()
    if not txt:
        return ""

    sents = _split_sentences(txt)
    if not sents:
        return _truncate(txt, n=max_chars)

    rx_ex: List[re.Pattern] = []
    for pat in (exclude_regexes or []):
        try:
            rx_ex.append(re.compile(pat, flags=re.IGNORECASE))
        except Exception:
            continue

    def _excluded(s: str) -> bool:
        for rx in rx_ex:
            try:
                if rx.search(s):
                    return True
            except Exception:
                continue
        return False

    cand: List[Tuple[int, str]] = []
    kws = [k for k in (include_keywords or []) if str(k or "").strip()]
    for s in sents:
        ss = (s or "").strip()
        if not ss:
            continue
        if _excluded(ss):
            continue

        score = 0
        # bônus para termos do contexto
        if kws:
            score += 5 * _score_keywords(ss, kws)

        # penaliza números (evitar repetir %/R$ já citados no parágrafo principal)
        if re.search(r"\b\d{1,3}(?:[\.,]\d+)?\s*%\b", ss):
            score -= 8
        if re.search(r"\bR\$\s*\d", ss):
            score -= 8
        if re.search(r"\bUS\$\s*\d", ss):
            score -= 6

        # penaliza sentenças muito longas
        if len(ss) > 240:
            score -= 4

        cand.append((score, ss))

    cand.sort(key=lambda x: x[0], reverse=True)
    best = cand[0][1] if cand else ""
    # Se o filtro excluiu tudo (caso comum quando só sobram frases com R$/%),
    # preferimos retornar vazio a reintroduzir uma frase que conflite com o parágrafo.
    if not best:
        return ""
    return _truncate(best, n=max_chars)


def _rank_sentences_for_snippet(
    text: str,
    include_keywords: Optional[List[str]] = None,
    exclude_regexes: Optional[List[str]] = None,
    mode: str = "default",
) -> List[str]:
    """Retorna sentenças candidatas ordenadas por relevância (maior primeiro)."""

    txt = (text or "").strip()
    if not txt:
        return []

    sents = _split_sentences(txt)
    if not sents:
        return []

    rx_ex: List[re.Pattern] = []
    for pat in (exclude_regexes or []):
        try:
            rx_ex.append(re.compile(pat, flags=re.IGNORECASE))
        except Exception:
            continue

    def _excluded(s: str) -> bool:
        for rx in rx_ex:
            try:
                if rx.search(s):
                    return True
            except Exception:
                continue
        return False

    kws = [k for k in (include_keywords or []) if str(k or "").strip()]

    mode_norm = str(mode or "default").strip().lower()
    # No Focus, frases com números costumam ser as mais informativas (projeções/medianas),
    # então reduzimos a penalização para não favorecer 'boilerplate' sobre política monetária.
    if mode_norm == "focus":
        pct_pen = -2
        brl_pen = -2
        usd_pen = -2
    else:
        pct_pen = -8
        brl_pen = -8
        usd_pen = -6

    ranked: List[Tuple[int, int]] = []
    for i, s in enumerate(sents):
        ss = (s or "").strip()
        if not ss:
            continue
        if _excluded(ss):
            continue

        score = 0
        if kws:
            score += 5 * _score_keywords(ss, kws)

        # penaliza números (evitar repetir %/R$ já citados no parágrafo principal)
        if re.search(r"\b\d{1,3}(?:[\.,]\d+)?\s*%", ss):
            score += pct_pen
        if re.search(r"\bR\$\s*\d", ss):
            score += brl_pen
        if re.search(r"\bUS\$\s*\d", ss):
            score += usd_pen

        # Penaliza frases muito genéricas (boilerplate) — especialmente no Focus.
        if mode_norm == "focus":
            sn = _norm(ss)
            if re.search(r"\bquando\s+o\s+copom\b", sn):
                score -= 25
            if re.search(r"\ba\s+finalidade\b|\bserve\s+para\b", sn):
                score -= 18
            if re.search(r"\b(reflexos?|impactos?)\s+nos\s+precos\b", sn):
                score -= 14
            if re.search(r"\bpesquisa\s+divulgad[ao]\s+semanalmente\b|\bpublicad[ao]\s+semanalmente\b", sn):
                score -= 14
            # bônus para frases sobre revisão/projeção (tendem a ser mais objetivas)
            if re.search(r"\b(mediana|projec|previs|estimativ|revis|reduz|aument|mantev|ajust|expectativ)\b", sn):
                score += 8

        # sentenças que dependem de nível/fechamento tendem a ficar quebradas depois da sanitização
        if re.search(r"\b(aos\s+\d|aos\s+pontos|encerrou|fechou|cotad[oa]|em\s+\d)", ss, flags=re.IGNORECASE):
            score -= 4

        if len(ss) > 240:
            score -= 4

        ranked.append((score, i))

    ranked.sort(key=lambda x: x[0], reverse=True)
    return [sents[i] for _, i in ranked]


def _sanitize_numbers_in_text(s: str) -> str:
    """Remove números/valores do snippet para evitar repetição com o parágrafo principal."""
    txt = (s or "").strip()
    if not txt:
        return ""

    # moeda / percentuais
    txt = re.sub(r"\bR\$\s*\d[\d\.,]*\b", "", txt)
    txt = re.sub(r"\bUS\$\s*\d[\d\.,]*\b", "", txt)
    txt = re.sub(r"\d{1,3}(?:[\.,]\d+)?\s*%", "", txt)

    # números em geral (datas/níveis) – mantém legibilidade sem duplicar valores
    txt = re.sub(r"\b\d[\d\.,]*\b", "", txt)

    # remove parênteses vazios após remoção de números
    txt = re.sub(r"\(\s*\)", "", txt)

    # remove caudas que ficam sem número
    txt = re.sub(r"\baos\s+pontos\b", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\bcom\s+(alta|queda)\s+de\b\s*$", "", txt, flags=re.IGNORECASE)

    txt = re.sub(r"\s+", " ", txt).strip(" -–—:;,.\t")
    return txt


def _shorten_sentence_to_fit(s: str, max_chars: int) -> str:
    """Encurta uma sentença sem usar reticências.

    Estratégia: tenta cortar em separadores comuns mantendo um trecho informativo.
    """
    txt = (s or "").strip()
    if not txt:
        return ""
    if len(txt) <= max_chars:
        return txt

    # pontos de corte (do mais forte para o mais fraco)
    cut_markers = [
        " porque ",
        " pois ",
        " para ",
        " com ",
        ";",
        " — ",
        " - ",
        ",",
    ]

    for m in cut_markers:
        if m.strip() in {";", ","}:
            parts = [p.strip() for p in txt.split(m) if p.strip()]
        else:
            parts = [p.strip() for p in txt.split(m) if p.strip()]
        if not parts:
            continue
        cand = parts[0].strip(" -–—:;,.\t")
        if 45 <= len(cand) <= max_chars:
            return cand

    # último recurso: cortar em word boundary sem ellipsis
    cut = txt[:max_chars].rstrip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0].rstrip()
    cut = cut.strip(" -–—:;,.\t")

    # evita terminar com conectores/preposições que deixam o texto 'pendurado'
    cut = re.sub(
        r"\s+\b(de|do|da|dos|das|para|por|com|em|no|na|nos|nas|a|o|e)\b\s*$",
        "",
        cut,
        flags=re.IGNORECASE,
    ).strip(" -–—:;,.\t")

    return cut


def _extractive_summary(text: str, keywords: Optional[List[str]] = None, max_sentences: int = 2, max_chars: int = 280) -> str:
    """Resumo curto (extrativo) a partir do texto completo.

    Nota: evita depender de rede no runtime; o texto completo vem do CSV.
    Mantém o resumo curto para não 'colar a matéria'.
    """

    txt = (text or "").strip()
    if not txt:
        return ""

    sents = _split_sentences(txt)
    if not sents:
        return _truncate(txt, n=max_chars)

    # Frequência simples de termos
    tokens = re.findall(r"[A-Za-zÀ-ÿ0-9_]+", _norm(txt))
    freq: Dict[str, int] = {}
    for t in tokens:
        if len(t) < 3:
            continue
        if t in _STOPWORDS_PT:
            continue
        freq[t] = freq.get(t, 0) + 1

    kws = [k for k in (keywords or []) if str(k or "").strip()]
    kws_norm = [_norm(k) for k in kws]

    scored: List[Tuple[int, int]] = []  # (score, idx)
    for i, s in enumerate(sents):
        sn = _norm(s)
        score = 0
        # bônus por keywords do parágrafo
        for kw in kws_norm:
            if not kw:
                continue
            if re.search(rf"\b{re.escape(kw)}\b", sn):
                score += 10
        # peso por termos frequentes
        for tok in re.findall(r"[a-z0-9_]+", sn):
            score += min(freq.get(tok, 0), 5)
        # penaliza sentenças muito longas
        if len(s) > 260:
            score -= 5
        scored.append((score, i))

    scored.sort(key=lambda x: x[0], reverse=True)
    chosen_idx = sorted([i for _, i in scored[: max(int(max_sentences), 1)]])
    chosen = [sents[i] for i in chosen_idx if 0 <= i < len(sents)]
    out = " ".join(chosen).strip()
    return _truncate(out, n=max_chars)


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
        for pat in exclude_title_patterns:
            try:
                rx = re.compile(pat, flags=re.IGNORECASE)
                tnorm = tmp.get("titulo", "").astype(str).map(_norm)
                mask = tnorm.map(lambda s: bool(rx.search(s)))
                tmp = tmp[~mask].copy()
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
        link = _clean_text_field(row.get("link", ""))
        if link and link in exclude_links:
            continue
        titulo = _clean_text_field(row.get("titulo", ""))
        resumo = _clean_text_field(row.get("resumo", ""))
        fonte = _clean_text_field(row.get("fonte", ""))
        data_ = row.get("data")

        if not titulo:
            continue

        items.append(
            {
                "data": _ts(data_),
                "titulo": titulo,
                "resumo": resumo,
                "conteudo": _clean_text_field(row.get("conteudo", "")),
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
    if "conteudo" in tmp.columns:
        tmp["_res_len"] = tmp.get("conteudo", "").astype(str).map(lambda s: len(s.strip()))
    else:
        tmp["_res_len"] = tmp.get("resumo", "").astype(str).map(lambda s: len(s.strip()))
    tmp = tmp.sort_values(["_res_len", "data"], ascending=[False, False])

    for _, row in tmp.iterrows():
        link = _clean_text_field(row.get("link", ""))
        if link and link in exclude_links:
            continue
        titulo = _clean_text_field(row.get("titulo", ""))
        if not titulo:
            continue
        return {
            "data": _ts(row.get("data")),
            "titulo": titulo,
            "resumo": _clean_resumo(_clean_text_field(row.get("resumo", ""))),
            "conteudo": _clean_text_field(row.get("conteudo", "")),
            "fonte": _clean_text_field(row.get("fonte", "")),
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


def _news_snippets(
    items: List[Dict[str, Any]],
    max_items: int = 2,
    max_len: int = 160,
    sanitize_percent_in_title: bool = False,
    context_keywords: Optional[List[str]] = None,
    exclude_sentence_regexes: Optional[List[str]] = None,
    mode: str = "default",
) -> List[str]:
    out: List[str] = []
    for it in (items or [])[: max(int(max_items), 0)]:
        titulo = _clean_text_field(it.get("titulo", ""))
        fonte = _clean_text_field(it.get("fonte", ""))
        conteudo = _clean_text_field(it.get("conteudo", ""))
        base = conteudo if conteudo else _clean_resumo(_clean_text_field(it.get("resumo", "")))

        r1 = ""
        cands = _rank_sentences_for_snippet(
            base,
            include_keywords=context_keywords,
            exclude_regexes=exclude_sentence_regexes,
            mode=mode,
        )
        for s in cands[:6]:
            s2 = _sanitize_numbers_in_text(s)
            if len(s2.strip()) < 40:
                continue
            # evita trechos que ficaram claramente incompletos
            if re.search(r"\b(aos\s+pontos|aos\s*$|com\s+(alta|queda)\s+de\s*$)", s2, flags=re.IGNORECASE):
                continue
            # evita terminar em conectores após remover números
            if re.search(r"\b(de|do|da|dos|das|para|por|com|em|no|na|nos|nas)\s*$", s2, flags=re.IGNORECASE):
                continue
            s2 = _shorten_sentence_to_fit(s2, max_chars=max_len)
            if len(s2.strip()) < 40:
                continue
            if len(s2) > max_len:
                continue
            r1 = s2
            break

        # Fallback: só quando NÃO há exclusões (para não misturar temas)
        if (not r1) and base and (not exclude_sentence_regexes):
            r1 = _extractive_summary(base, keywords=context_keywords, max_sentences=1, max_chars=max_len)
            r1 = _sanitize_numbers_in_text(r1)
            if len(r1.strip()) < 40:
                r1 = ""
            else:
                r1 = _shorten_sentence_to_fit(r1, max_chars=max_len)
                if len(r1) > max_len:
                    r1 = ""
        if not titulo:
            continue

        if sanitize_percent_in_title:
            # Evita conflito do headline (% do título) com a variação calculada do indicador.
            titulo2 = re.sub(r"\d{1,3}(?:[\.,]\d+)?\s*%", "", titulo)
            titulo2 = re.sub(r"\s+", " ", titulo2).strip(" -–—:\t")
            if titulo2:
                titulo = titulo2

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
    # Se faltar a observação de 6ª feira por algum motivo (feriado/falha de coleta),
    # tenta usar 'asof' para garantir que o fechamento seja o último dado disponível <= sexta.
    if start is not None and end is not None:
        if (not ibov) or (ibov.get("end_value") is None) or (ibov.get("end_date") is None):
            ibov = _asof_change_from_df(df_ibov, start, end, "data", "valor", max_lookback_days=21)
        if (not ptax) or (ptax.get("end_value") is None) or (ptax.get("end_date") is None):
            ptax = _asof_change_from_df(df_ptax, start, end, "data", "valor", max_lookback_days=21)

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
        require_title_hit=True,
        exclude_title_patterns=[
            # Evita matérias de atividade/IBC-Br no bloco de inflação/juros
            r"\bibc\s*-?\s*br\b",
            r"\batividade\b",
            r"\beconomia\s+recu\w*\b",
            r"\bprodu\w+\b",
            r"\bvendas\b",
            r"\bv\w+jo\w+\b",  # ruído
        ],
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
        ib_ed = _ts(ib.get("end_date"))
        ib_is_fri = False
        try:
            ib_is_fri = (ib_ed is not None) and (pd.Timestamp(ib_ed).normalize() == pd.Timestamp(end).normalize())
        except Exception:
            ib_is_fri = False
        ib_day_hint = "na sexta-feira" if ib_is_fri else "no último dado disponível no CSV"
        ib_txt = (
            f"O Ibovespa {ib_move} {_fmt_pct_pt(abs(ib_var) if ib_var is not None else None)} "
            f"na semana, encerrando aos {_fmt_int_pt(ib.get('end_value'))} pontos "
            f"({ib_day_hint}, {_fmt_dt_pt(ib.get('end_date'))})."
        )

    px_txt = ""
    if px.get("end_value") is not None:
        px_ed = _ts(px.get("end_date"))
        px_is_fri = False
        try:
            px_is_fri = (px_ed is not None) and (pd.Timestamp(px_ed).normalize() == pd.Timestamp(end).normalize())
        except Exception:
            px_is_fri = False
        px_day_hint = "na sexta-feira" if px_is_fri else "no último dado disponível no CSV"
        px_txt = (
            f"No câmbio, o dólar (PTAX) {px_move} {_fmt_pct_pt(abs(px_var) if px_var is not None else None)} "
            f"e fechou em {_fmt_brl(px.get('end_value'))} ({px_day_hint}, {_fmt_dt_pt(px.get('end_date'))})."
        )

    # contexto: usa resumos curtos para soar mais natural (sem inferir causalidade)
    ib_ctx_kws = ["ibovespa", "bovespa", "bolsa", "b3", "acoes", "pregao", "mercado"]
    px_ctx_kws = ["dolar", "cambio", "ptax", "usd", "brl"]

    ib_snip = _news_snippets(
        d.noticias_ibov,
        max_items=2,
        sanitize_percent_in_title=True,
        context_keywords=ib_ctx_kws,
        exclude_sentence_regexes=[
            r"\bd[óo]lar\b",
            r"\bptax\b",
            r"\bc[âa]mbio\b",
        ],
    )
    px_snip = _news_snippets(
        d.noticias_dolar,
        max_items=2,
        sanitize_percent_in_title=True,
        context_keywords=px_ctx_kws,
        exclude_sentence_regexes=[
            r"\bibovespa\b",
            r"\bbolsa\b",
            r"\bb3\b",
        ],
    )

    ctx_parts: List[str] = []
    s1 = _journalistic_from_snips(ib_snip, "No noticiário local, destaque para")
    s2 = _journalistic_from_snips(px_snip, "No câmbio, destaque para")
    if s1:
        ctx_parts.append(s1)
    if s2:
        ctx_parts.append(s2)

    if ctx_parts:
        temas_txt = " ".join(ctx_parts)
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

    def _round_pp(delta_pp: Optional[float], digits: int = 2) -> Optional[float]:
        if delta_pp is None:
            return None
        try:
            if pd.isna(delta_pp):
                return None
            return float(round(float(delta_pp), int(digits)))
        except Exception:
            return None

    ipca_curr = f.get("ipca_curr")
    ipca_next = f.get("ipca_next")
    ipca_curr_prev = f.get("ipca_curr_prev")
    ipca_next_prev = f.get("ipca_next_prev")

    d_curr = _round_pp(_delta(ipca_curr, ipca_curr_prev), digits=2)
    d_next = _round_pp(_delta(ipca_next, ipca_next_prev), digits=2)

    def _dir_txt(delta_pp: Optional[float]) -> str:
        if delta_pp is None:
            return "não foi possível comparar"
        # Importante: decide a direção com base no valor já arredondado (o que o usuário vê).
        if abs(float(delta_pp)) < 1e-9:
            return "ficou estável"
        return "subiu" if float(delta_pp) > 0 else "caiu"

    def _fmt_pp(delta_pp: Optional[float]) -> str:
        if delta_pp is None:
            return "•"
        return _fmt_pct_pt(abs(float(delta_pp)), digits=2).replace("%", " p.p.")

    def _stable_or_move(delta_pp: Optional[float]) -> str:
        if delta_pp is None:
            return "não foi possível comparar"
        return "estável" if abs(float(delta_pp)) < 1e-9 else _dir_txt(delta_pp)

    def _vs_prev(prev_val: Any, delta_pp: Optional[float]) -> str:
        prev_txt = _fmt_pct_pt(prev_val, digits=2) if prev_val is not None else "•"
        if delta_pp is None:
            return "(sem comparação vs. edição anterior)"
        if abs(float(delta_pp)) < 1e-9:
            return f"(estável vs. edição anterior: {prev_txt})"
        return f"({_dir_txt(delta_pp)} {_fmt_pp(delta_pp)} vs. edição anterior: {prev_txt})"

    if fdate is not None:
        suffix = ""
        try:
            if (pd.Timestamp(end).normalize() - pd.Timestamp(fdate).normalize()).days > 10:
                suffix = f"; última edição no CSV até {_fmt_dt_pt(end)}"
        except Exception:
            suffix = ""
        curr_txt = _fmt_pct_pt(ipca_curr, digits=2) if ipca_curr is not None else "•"
        next_txt = _fmt_pct_pt(ipca_next, digits=2) if ipca_next is not None else "•"

        curr_vs = _vs_prev(ipca_curr_prev, d_curr)
        next_vs = _vs_prev(ipca_next_prev, d_next)

        foco_l1 = (
            f"No Boletim Focus ({_fmt_dt_pt(fdate)}{suffix}), a mediana para IPCA {fy} foi {curr_txt} {curr_vs}, "
            f"e para IPCA {fy+1} foi {next_txt} {next_vs}."
        )
    else:
        curr_txt = _fmt_pct_pt(ipca_curr, digits=2) if ipca_curr is not None else "•"
        next_txt = _fmt_pct_pt(ipca_next, digits=2) if ipca_next is not None else "•"
        curr_vs = _vs_prev(ipca_curr_prev, d_curr)
        next_vs = _vs_prev(ipca_next_prev, d_next)
        foco_l1 = (
            f"No Boletim Focus, a última leitura disponível para IPCA {fy} foi {curr_txt} "
            f"({_fmt_dt_pt(fdate_curr)}; {_stable_or_move(d_curr)}), {curr_vs}. "
            f"Para IPCA {fy+1}, a última leitura disponível foi {next_txt} "
            f"({_fmt_dt_pt(fdate_next)}; {_stable_or_move(d_next)}), {next_vs}."
        )

    focus_ctx_kws = ["focus", "boletim focus", "ipca", "inflacao", "selic", "copom", "juros"]
    focus_snip = _news_snippets(
        d.noticias_focus,
        max_items=2,
        sanitize_percent_in_title=True,
        context_keywords=focus_ctx_kws,
        exclude_sentence_regexes=[
            r"\bibc\s*-?\s*br\b",
            r"\batividade\b",
            r"\beconomia\s+recu\w*\b",
            r"\bquando\s+o\s+copom\b",
            r"\ba\s+finalidade\b",
            r"\bserve\s+para\b",
            r"\b(reflexos?|impactos?)\s+nos\s+precos\b",
            r"\bpesquisa\s+divulgad[ao]\s+semanalmente\b",
            r"\bpublicad[ao]\s+semanalmente\b",
        ],
        mode="focus",
    )
    if focus_snip:
        foco_l2 = _journalistic_from_snips(focus_snip, "Na cobertura sobre inflação e juros, destaque para")
    else:
        foco_l2 = "Nesta semana, a base offline de notícias não trouxe itens suficientes para contextualizar inflação/juros."

    p2 = "\n".join(["FOCUS", foco_l1, foco_l2])

    # -----------------------------------------------------------------
    # 3) Destaque Brasil
    # -----------------------------------------------------------------
    p3 = "DESTAQUE BRASIL"
    if d.destaque_br:
        it = d.destaque_br
        conteudo = str(it.get("conteudo", "") or "").strip()
        base = conteudo if conteudo else _clean_resumo(str(it.get("resumo", "") or ""))
        resumo = _extractive_summary(base, max_sentences=2, max_chars=320)
        fonte = str(it.get("fonte", "") or "").strip()
        link = str(it.get("link", "") or "").strip()
        p3 += "\n" + f"{it.get('titulo','').strip()} ({_fmt_dt_pt(it.get('data'))}{' | ' + fonte if fonte else ''}).\n{resumo}" + (f"\nLink: {link}" if link else "")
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
        conteudo = str(it.get("conteudo", "") or "").strip()
        base = conteudo if conteudo else _clean_resumo(str(it.get("resumo", "") or ""))
        resumo = _extractive_summary(base, max_sentences=2, max_chars=320)
        fonte = str(it.get("fonte", "") or "").strip()
        link = str(it.get("link", "") or "").strip()
        gl_txt = f"Destaque global: {it.get('titulo','').strip()} ({_fmt_dt_pt(it.get('data'))}{' | ' + fonte if fonte else ''}). {resumo}" + (f" Link: {link}" if link else "")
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

    # 1) Coleta inicial (pode ser apenas com título/resumo)
    d0 = coletar_dados_weekly_call()

    # 2) Se rede estiver habilitada (job), prioriza baixar o texto completo exatamente
    # das notícias que serão citadas no call (para o resumo ficar informativo offline).
    if ALLOW_NETWORK and callable(enriquecer_conteudo_noticias_para_links):
        links: List[str] = []

        def _add_link(v: Any) -> None:
            s = str(v or "").strip()
            if s and s.lower().startswith("http"):
                links.append(s)

        for it in (d0.noticias_ibov or []) + (d0.noticias_dolar or []) + (d0.noticias_focus or []):
            _add_link(it.get("link"))
        if d0.destaque_br:
            _add_link(d0.destaque_br.get("link"))
        if d0.destaque_global:
            _add_link(d0.destaque_global.get("link"))

        # dedupe preservando ordem
        seen: set[str] = set()
        links2: List[str] = []
        for u in links:
            if u in seen:
                continue
            seen.add(u)
            links2.append(u)

        try:
            if links2:
                enriquecer_conteudo_noticias_para_links(links2, conteudo_max_chars=15000, timeout=25, max_attempts=2)
        except Exception:
            pass

    # 3) Recoleta (agora com conteudo preenchido para os links priorizados)
    d = coletar_dados_weekly_call()
    txt = gerar_weekly_call(d)

    DATA_WEEKLY_CALL_DIR.mkdir(parents=True, exist_ok=True)
    WEEKLY_CALL_TXT.write_text(txt, encoding="utf-8")
    gerar_status_weekly_call(d, WEEKLY_CALL_TXT)
    return WEEKLY_CALL_TXT
