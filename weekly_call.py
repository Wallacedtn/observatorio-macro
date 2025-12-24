# weekly_call.py
# -*- coding: utf-8 -*-

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import math
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from collections import Counter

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

    # base completa de notícias filtrada na semana (para resumo macro por clustering)
    noticias_semana: List[Dict[str, Any]]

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


# Frases com "moral da história"/recomendação (migração de investimentos) ou
# causalidade simplista ("levou a") tendem a soar opinativas. Como o objetivo
# é um resumo macro semanal factual, evitamos esse tipo de recorte.
_EXCLUDE_SPECULATIVE_OR_ADVICE_REGEXES: List[str] = [
    r"\bmigra\w+\b",
    r"\brenda\s+fixa\b",
    r"\bmercado\s+de\s+a[cç][oõ]es\b",
    r"\binvestiment\w+\b",
    r"\bincentiv\w+\b",
    r"\bestimul\w+\b",
    r"\breflete\b",
    r"\bpor\s+causa\b",
    r"\bpor\s+conta\b",
    r"\bdevido\s+a\b",
    r"\bpor\s+isso\b",
    # causalidade simplista (inclui contrações: "à")
    r"\blevou\s+a\b",
    r"\blevou\s+à\b",
    r"\blevaram\s+a\b",
    r"\blevaram\s+à\b",
    r"\bo\s+que\s+levou\b",
    # linguagem probabilística/comportamental (tende a introduzir inferência)
    r"\breduz\s+as\s+chances\b",
    r"\baumenta\s+as\s+chances\b",
    r"\bchances?\s+de\b",
    r"\btende\s+a\b",
]


# Boilerplate típico de matérias (definições/explicações repetitivas) que não
# agrega informação no resumo semanal.
_EXCLUDE_BOILERPLATE_SUMMARY_REGEXES: List[str] = [
    r"\bpesquisa\s+divulgad[ao]\s+semanalmente\b",
    r"\bpublicad[ao]\s+semanalmente\b",
    r"\bestimativa\s+foi\s+publicad[ao]\b",
    r"\bfoi\s+publicad[ao]\s+no\s+boletim\s+focus\b",
    r"\bcom\s+a\s+expectativa\s+de\s+institui[cç][oõ]es\s+financeiras\b",
    r"\ba\s+finalidade\b",
    r"\bserve\s+para\b",
    r"\bprincipal\s+instrumento\b",
    r"\bjuros\s+b[aá]sicos\s+da\s+economia\b",
    r"\bconsiderad[ao]\s+a\s+infla[cç][aã]o\s+oficial\b",
    r"\bo\s+efeito\s+colateral\b",
]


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
    require_regexes: Optional[List[str]] = None,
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

    rx_req: List[re.Pattern] = []
    for pat in (require_regexes or []):
        try:
            rx_req.append(re.compile(pat, flags=re.IGNORECASE))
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

    def _required(s: str) -> bool:
        if not rx_req:
            return True
        for rx in rx_req:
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
        if not _required(ss):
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

        # Evita frases que soam como "recomendação" ou causalidade especulativa.
        for pat in _EXCLUDE_SPECULATIVE_OR_ADVICE_REGEXES:
            try:
                if re.search(pat, ss, flags=re.IGNORECASE):
                    score -= 8
                    break
            except Exception:
                continue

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


def _summary_full_sentences(
    text: str,
    keywords: Optional[List[str]] = None,
    max_sentences: int = 2,
    max_chars: int = 320,
    require_regexes: Optional[List[str]] = None,
    exclude_regexes: Optional[List[str]] = None,
) -> str:
    """Resumo curto usando frases completas (sem reticências).

    Estratégia: escolhe frases relevantes e mantém apenas frases inteiras.
    Se estourar tamanho, remove a última frase; se ainda estourar, encurta
    a primeira frase via _shorten_sentence_to_fit (sem '…').
    """

    txt = (text or "").strip()
    if not txt:
        return ""

    cands = _rank_sentences_for_snippet(
        txt,
        include_keywords=keywords,
        exclude_regexes=exclude_regexes,
        mode="highlight",
        require_regexes=require_regexes,
    )
    if not cands:
        # fallback: mantém os mesmos filtros (quando possível)
        cands = []
        for s in _split_sentences(txt):
            ss = (s or "").strip()
            if not ss:
                continue
            ok_req = True
            if require_regexes:
                ok_req = False
                for pat in require_regexes:
                    try:
                        if re.search(pat, ss, flags=re.IGNORECASE):
                            ok_req = True
                            break
                    except Exception:
                        continue
            if not ok_req:
                continue
            ok_ex = True
            for pat in (exclude_regexes or []):
                try:
                    if re.search(pat, ss, flags=re.IGNORECASE):
                        ok_ex = False
                        break
                except Exception:
                    continue
            if not ok_ex:
                continue
            cands.append(ss)

    picked: List[str] = []
    for s in cands:
        ss = (s or "").strip()
        if not ss:
            continue
        # evita frases obviamente cortadas do scraping
        ss = ss.strip(" \t\n\r\u2026")
        ss = re.sub(r"\s+", " ", ss).strip()
        if len(ss) < 45:
            continue
        picked.append(ss)
        if len(picked) >= max(1, int(max_sentences)):
            break

    if not picked:
        return ""

    # preserva ordem original do texto para ficar mais natural
    sents_all = _split_sentences(txt)
    idx_map = {s.strip(): i for i, s in enumerate(sents_all) if str(s or "").strip()}
    picked_sorted = sorted(picked, key=lambda s: idx_map.get(s, 10**9))
    out = " ".join(picked_sorted).strip()

    # garante limite sem usar reticências
    while len(out) > max_chars and len(picked_sorted) > 1:
        picked_sorted = picked_sorted[:-1]
        out = " ".join(picked_sorted).strip()

    if len(out) > max_chars:
        out = _shorten_sentence_to_fit(out, max_chars=max_chars)

    out = out.strip(" \t\n\r\u2026")
    return out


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


def _select_noticias_semana(
    df_news: pd.DataFrame,
    start: Optional[pd.Timestamp],
    end: Optional[pd.Timestamp],
    escopo: Optional[str] = None,
    limit: int = 600,
) -> List[Dict[str, Any]]:
    """Carrega TODAS as notícias do recorte semanal (para clustering/resumo macro).

    Importante: mantém offline-first (dados vêm do CSV). Usa 'conteudo' quando existir.
    """

    if df_news is None or df_news.empty or start is None or end is None:
        return []

    tmp = df_news.copy()
    if "data" not in tmp.columns:
        return []

    tmp["data"] = pd.to_datetime(tmp["data"], errors="coerce")
    tmp = tmp[tmp["data"].notna()].copy()
    tmp = tmp[(tmp["data"] >= start) & (tmp["data"] <= (end + pd.Timedelta(days=1)))].copy()
    if tmp.empty:
        return []

    if escopo and ("escopo" in tmp.columns):
        tmp["_esc"] = tmp["escopo"].astype(str).str.strip().str.lower()
        esc = str(escopo).strip().lower()
        tmp = tmp[tmp["_esc"].str.contains(esc, na=False)].copy()
        if tmp.empty:
            return []

    # ordena por data desc para priorizar mais recente no recorte
    tmp = tmp.sort_values(["data"], ascending=[False]).head(max(int(limit), 50))

    items: List[Dict[str, Any]] = []
    for _, row in tmp.iterrows():
        titulo = _clean_text_field(row.get("titulo", ""))
        fonte = _clean_text_field(row.get("fonte", ""))
        link = _clean_text_field(row.get("link", ""))
        resumo = _clean_text_field(row.get("resumo", ""))
        conteudo = _clean_text_field(row.get("conteudo", ""))
        esc = _clean_text_field(row.get("escopo", ""))

        # precisa ter algum conteúdo útil
        base = conteudo if conteudo else _clean_resumo(resumo)
        if not titulo or len(base.strip()) < 60:
            continue

        items.append(
            {
                "data": _ts(row.get("data")),
                "titulo": titulo,
                "resumo": resumo,
                "conteudo": conteudo,
                "fonte": fonte,
                "link": link,
                "escopo": esc,
            }
        )

    return items


def _doc_text_for_similarity(it: Dict[str, Any]) -> str:
    titulo = _clean_text_field(it.get("titulo", ""))
    conteudo = _clean_text_field(it.get("conteudo", ""))
    resumo = _clean_text_field(it.get("resumo", ""))
    base = conteudo if conteudo else _clean_resumo(resumo)
    return f"{titulo}. {base}".strip()


def _tokenize_doc(text: str) -> List[str]:
    s = _norm(text or "")
    toks = re.findall(r"[a-z0-9_\u00c0-\u00ff]{3,}", s, flags=re.IGNORECASE)
    out = [t for t in toks if t and (t not in _STOPWORDS_PT) and (len(t) >= 3)]
    return out


def _tfidf_vectors(texts: List[str], max_terms: int = 6000) -> List[Dict[str, float]]:
    """TF-IDF simples em Python puro (sparse dict), sem sklearn."""

    docs_tokens = [_tokenize_doc(t) for t in (texts or [])]
    if not docs_tokens:
        return []

    # limita vocabulário a termos mais frequentes para reduzir custo
    tf_all = Counter()
    for toks in docs_tokens:
        tf_all.update(toks)
    vocab = {w for w, _ in tf_all.most_common(max(int(max_terms), 1000))}

    N = len(docs_tokens)
    df = Counter()
    for toks in docs_tokens:
        seen = set([t for t in toks if t in vocab])
        df.update(seen)

    idf: Dict[str, float] = {}
    for t, c in df.items():
        # idf suavizado
        idf[t] = math.log((N + 1.0) / (c + 1.0)) + 1.0

    vecs: List[Dict[str, float]] = []
    for toks in docs_tokens:
        tf = Counter([t for t in toks if t in vocab])
        if not tf:
            vecs.append({})
            continue
        m = float(max(tf.values()))
        v: Dict[str, float] = {}
        for t, c in tf.items():
            # tf normalizado
            v[t] = (float(c) / m) * idf.get(t, 0.0)
        vecs.append(v)
    return vecs


def _cosine_sparse(a: Dict[str, float], b: Dict[str, float]) -> float:
    if (not a) or (not b):
        return 0.0
    # itera no menor
    if len(a) > len(b):
        a, b = b, a
    dot = 0.0
    for k, av in a.items():
        bv = b.get(k)
        if bv is None:
            continue
        dot += av * bv
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return float(dot / (na * nb))


def _dedupe_items(items: List[Dict[str, Any]], sim_threshold: float = 0.93) -> List[Dict[str, Any]]:
    """Remove duplicatas e quase-duplicatas (republicações) no recorte semanal."""

    if not items:
        return []

    # 1) dedupe exato por assinatura canônica
    seen = set()
    unique: List[Dict[str, Any]] = []
    for it in items:
        txt = _doc_text_for_similarity(it)
        key = _norm(txt)
        key = re.sub(r"\s+", " ", key).strip()
        key = key[:2500]
        h = hash(key)
        if h in seen:
            continue
        seen.add(h)
        unique.append(it)

    if len(unique) <= 2:
        return unique

    # 2) dedupe por similaridade TF-IDF (O(n^2) em semana: aceitável)
    texts = [_doc_text_for_similarity(it) for it in unique]
    vecs = _tfidf_vectors(texts)

    keep = [True] * len(unique)
    for i in range(len(unique)):
        if not keep[i]:
            continue
        for j in range(i + 1, len(unique)):
            if not keep[j]:
                continue
            sim = _cosine_sparse(vecs[i], vecs[j])
            if sim >= float(sim_threshold):
                # mantém o mais "rico" (conteúdo maior), senão o mais recente
                li = len(_clean_text_field(unique[i].get("conteudo", "")) or _clean_text_field(unique[i].get("resumo", "")))
                lj = len(_clean_text_field(unique[j].get("conteudo", "")) or _clean_text_field(unique[j].get("resumo", "")))
                if lj > li:
                    keep[i] = False
                    break
                keep[j] = False

    return [it for it, k in zip(unique, keep) if k]


def _topic_defs() -> Dict[str, Dict[str, Any]]:
    """Definições de tópicos macro (keywords e filtros de sentença)."""

    return {
        "Inflação e juros": {
            "keywords": ["ipca", "inflacao", "juros", "selic", "copom", "banco central", "bc", "expectativa", "focus"],
            "require": [r"\b(ipca|inflac\w+|selic|juros|copom|banco\s+central|mediana|projec\w+|expectativ\w+)\b"],
        },
        "Atividade e emprego": {
            "keywords": ["pib", "atividade", "ibcbr", "ibc-br", "varejo", "servicos", "industria", "pmc", "pms", "pim", "emprego", "desemprego", "caged", "pnad"],
            "require": [r"\b(pib|atividade|ibc\s*-?\s*br|industr\w+|servic\w+|varej\w+|empreg\w+|desempreg\w+|caged|pnad)\b"],
        },
        "Fiscal e política": {
            "keywords": ["fiscal", "divida", "resultado primario", "orcamento", "arrecadacao", "tribut", "gasto", "tesouro", "congresso", "governo"],
            "require": [r"\b(fiscal|d[íi]vida|orcament\w+|arrecad\w+|tribut\w+|gasto\w+|tesouro|congresso|governo)\b"],
        },
        "Exterior e commodities": {
            "keywords": ["fed", "bce", "banco central", "juros", "inflacao", "pmi", "pib", "emprego", "china", "eua", "europa", "tarifa", "comercio", "commodit", "petroleo", "gas", "ouro"],
            "require": [r"\b(fed|bce|banco\s+central|juros|inflac\w+|pmi|pib|empreg\w+|china|eua|europa|tarif\w+|comerc\w+|commodit\w+|petrole\w+|ouro|gas)\b"],
        },
    }


def _topic_priority_for_scope(scope: str) -> List[str]:
    """Ordem editorial fixa (prioridade) para o resumo macro."""

    s = str(scope or "").strip().lower()
    if "global" in s or "mundo" in s or "extern" in s:
        return [
            "Exterior e commodities",
            "Inflação e juros",
            "Atividade e emprego",
            "Fiscal e política",
        ]
    # Brasil: normalmente começa por juros/inflação, depois atividade, fiscal e, por fim, exterior.
    return [
        "Inflação e juros",
        "Atividade e emprego",
        "Fiscal e política",
        "Exterior e commodities",
    ]


def _topic_score(it: Dict[str, Any], topic_keywords: List[str]) -> int:
    txt = _doc_text_for_similarity(it)
    return int(_score_keywords(txt, topic_keywords))


def _cluster_items(items: List[Dict[str, Any]], topic_keywords: List[str], sim_threshold: float = 0.22) -> List[List[int]]:
    """Clustering guloso por similaridade TF-IDF. Retorna clusters como índices."""

    if not items:
        return []

    texts = [_doc_text_for_similarity(it) for it in items]
    vecs = _tfidf_vectors(texts)

    scored_idx = list(range(len(items)))
    scored_idx.sort(
        key=lambda i: (
            _topic_score(items[i], topic_keywords),
            len(_clean_text_field(items[i].get("conteudo", "")) or _clean_text_field(items[i].get("resumo", ""))),
            items[i].get("data") or pd.Timestamp.min,
        ),
        reverse=True,
    )

    clusters: List[List[int]] = []
    reps: List[int] = []
    for i in scored_idx:
        assigned = False
        for cpos, rep in enumerate(reps):
            sim = _cosine_sparse(vecs[i], vecs[rep])
            if sim >= float(sim_threshold):
                clusters[cpos].append(i)
                assigned = True
                break
        if not assigned:
            clusters.append([i])
            reps.append(i)
        if len(clusters) >= 18:  # trava de segurança
            continue

    # ordena clusters por relevância (tamanho e score)
    def _cscore(c: List[int]) -> Tuple[int, int]:
        s = sum(_topic_score(items[i], topic_keywords) for i in c)
        return (len(c), s)

    clusters.sort(key=_cscore, reverse=True)
    return clusters


def _macro_digest_lines(
    items: List[Dict[str, Any]],
    escopo: str,
    max_topics: int = 3,
    bullets_per_topic: int = 2,
) -> List[str]:
    """Gera linhas (bullets) de resumo macro a partir das notícias, por escopo."""

    if not items:
        return []

    esc_norm = str(escopo or "").strip().lower()
    pool = [it for it in items if str(it.get("escopo", "") or "").strip().lower().find(esc_norm) >= 0]
    if not pool:
        return []

    # trava de performance: recorte semanal pode ser grande dependendo das fontes
    if len(pool) > 320:
        pool = pool[:320]

    pool = _dedupe_items(pool)
    tdefs = _topic_defs()

    # calcula melhor tópico por notícia
    assigned: Dict[str, List[Dict[str, Any]]] = {k: [] for k in tdefs.keys()}
    for it in pool:
        best_t = None
        best_s = 0
        for tname, cfg in tdefs.items():
            s = _topic_score(it, cfg.get("keywords") or [])
            if s > best_s:
                best_s = s
                best_t = tname
        if best_t and best_s > 0:
            assigned[best_t].append(it)

    # escolhe tópicos que realmente têm material, em ordem lógica fixa
    preferred = _topic_priority_for_scope(esc_norm)
    topic_order = [t for t in preferred if assigned.get(t)]
    if not topic_order:
        topic_order = [t for t in tdefs.keys() if assigned.get(t)]
    topic_order = topic_order[: max(int(max_topics), 1)]

    lines: List[str] = []
    for tname in topic_order:
        cfg = tdefs[tname]
        topic_items = assigned.get(tname) or []
        if not topic_items:
            continue

        # trava por tópico para manter clustering leve
        if len(topic_items) > 220:
            topic_items = topic_items[:220]

        clusters = _cluster_items(topic_items, cfg.get("keywords") or [])
        if not clusters:
            continue

        topic_lines: List[str] = []
        bullets = 0
        for cl in clusters:
            rep = topic_items[cl[0]]
            base = _clean_text_field(rep.get("conteudo", ""))
            base = base if base else _clean_resumo(_clean_text_field(rep.get("resumo", "")))
            resumo = _summary_full_sentences(
                base,
                keywords=cfg.get("keywords") or [],
                max_sentences=2,
                max_chars=320,
                require_regexes=cfg.get("require") or None,
                exclude_regexes=[
                    r"[\"\u201c\u201d\u2018\u2019]",
                    r"\bdisse\b",
                    r"\bafirmou\b",
                    r"\bdeclarou\b",
                    *_EXCLUDE_BOILERPLATE_SUMMARY_REGEXES,
                    *_EXCLUDE_SPECULATIVE_OR_ADVICE_REGEXES,
                ],
            )
            if not resumo:
                continue
            fonte = _clean_text_field(rep.get("fonte", ""))
            ref = f"{fonte} ({_fmt_dt_pt(rep.get('data'))})" if fonte else f"({_fmt_dt_pt(rep.get('data'))})"
            topic_lines.append(f"- {ref}: {resumo}")
            bullets += 1
            if bullets >= max(1, int(bullets_per_topic)):
                break

        # evita deixar títulos de tópico sem bullets (fica feio no texto final)
        if topic_lines:
            lines.append(tname.upper())
            lines.extend(topic_lines)

    # evita lista vazia com só títulos
    out = [ln for ln in lines if str(ln or "").strip()]
    return out


def _best_destaque(
    df_news: pd.DataFrame,
    start: Optional[pd.Timestamp],
    end: Optional[pd.Timestamp],
    escopo: str,
    exclude_links: set,
    keywords: Optional[List[str]] = None,
    require_keyword_hit: bool = False,
    exclude_title_patterns: Optional[List[str]] = None,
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

    # 1) Exclui títulos obviamente fora do tema (opcional)
    if exclude_title_patterns:
        for pat in exclude_title_patterns:
            try:
                rx = re.compile(pat, flags=re.IGNORECASE)
                tnorm = tmp.get("titulo", "").astype(str)
                tmp = tmp[~tnorm.map(lambda s: bool(rx.search(str(s or ""))))].copy()
            except Exception:
                continue

    if tmp.empty:
        return None

    kws = [k for k in (keywords or []) if str(k or "").strip()]

    def _row_score(r: pd.Series) -> int:
        title = str(r.get("titulo", "") or "")
        full = _news_text(r)
        title_hits = _score_keywords(title, kws) if kws else 0
        full_hits = _score_keywords(full, kws) if kws else 0
        # bônus leve por conteúdo mais completo (sem dominar o score)
        content_len = len(str(r.get("conteudo", "") or "").strip())
        len_bonus = min(int(content_len / 800), 8)
        return 10 * title_hits + 4 * full_hits + len_bonus

    tmp["_score"] = tmp.apply(_row_score, axis=1)
    if require_keyword_hit and kws:
        tmp = tmp[tmp["_score"] > 0].copy()

    # fallback: se nada casar com keywords, volta para uma heurística geral, mas mantendo exclusões de título
    if tmp.empty:
        tmp = df_news.copy()
        tmp["data"] = pd.to_datetime(tmp.get("data"), errors="coerce")
        tmp = tmp[tmp["data"].notna()].copy()
        tmp = tmp[(tmp["data"] >= start) & (tmp["data"] <= (end + pd.Timedelta(days=1)))].copy()
        if "escopo" in tmp.columns:
            tmp["_esc"] = tmp["escopo"].astype(str).str.strip().str.lower()
            tmp = tmp[tmp["_esc"].str.contains(str(escopo).strip().lower(), na=False)].copy()
        if exclude_title_patterns:
            for pat in exclude_title_patterns:
                try:
                    rx = re.compile(pat, flags=re.IGNORECASE)
                    tnorm = tmp.get("titulo", "").astype(str)
                    tmp = tmp[~tnorm.map(lambda s: bool(rx.search(str(s or ""))))].copy()
                except Exception:
                    continue

    if tmp.empty:
        return None

    # ordenação final: score (se existir) e data
    if "_score" in tmp.columns:
        tmp = tmp.sort_values(["_score", "data"], ascending=[False, False])
    else:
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
    require_sentence_regexes: Optional[List[str]] = None,
) -> List[str]:
    out: List[str] = []
    mode_norm = str(mode or "default").strip().lower()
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
            require_regexes=require_sentence_regexes,
        )

        def _repair_after_sanitize(txt: str) -> str:
            s = (txt or "").strip()
            if not s:
                return ""
            # Após remover números, estruturas do tipo "passou de X para Y" viram "passou de para".
            # Fazemos uma reparação mínima para manter a frase legível sem inventar valores.
            s = re.sub(r"\bpassou\s+de\s+para\b", "foi revisada", s, flags=re.IGNORECASE)
            s = re.sub(r"\bsubiu\s+de\s+para\b", "foi revisada", s, flags=re.IGNORECASE)
            s = re.sub(r"\bcaiu\s+de\s+para\b", "foi revisada", s, flags=re.IGNORECASE)
            s = re.sub(r"\s+", " ", s).strip()
            return s
        for s in cands[:6]:
            # No Focus, números são parte da informação (projeções/medianas), então não sanitizamos.
            s2 = (s or "").strip() if mode_norm == "focus" else _sanitize_numbers_in_text(s)
            if mode_norm == "focus":
                s2 = re.sub(r"\s+", " ", s2).strip()
            if len(s2.strip()) < 40:
                continue
            # evita frases corrompidas por remoção de números (aplica-se ao modo default)
            if mode_norm != "focus" and re.search(r"\b(passou|subiu|caiu)\s+de\s+para\b", s2, flags=re.IGNORECASE):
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

        # Referência à fonte sem link (mais limpo que parênteses)
        head = f"{titulo}{f' — {fonte}' if fonte else ''}"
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

    # Base completa para o resumo macro por clustering
    noticias_semana = _select_noticias_semana(df_news, start, end, escopo=None, limit=900)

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

    macro_kws_br = [
        "selic",
        "copom",
        "banco central",
        "bc",
        "ipca",
        "inflacao",
        "juros",
        "pib",
        "atividade",
        "ibcbr",
        "ibc-br",
        "emprego",
        "desemprego",
        "caged",
        "pnad",
        "fiscal",
        "divida",
        "tesouro",
        "leilao",
        "orcamento",
        "arrecadacao",
        "tribut",
        "cambio",
        "dolar",
        "ptax",
        "balanca",
        "export",
        "import",
        "mercosul",
        "uniao europeia",
        "ue",
        "acordo",
        "tarifa",
        "comercio",
        "investimento",
    ]

    destaque_br = _best_destaque(
        df_news,
        start,
        end,
        escopo="brasil",
        exclude_links=exclude_links,
        keywords=macro_kws_br,
        require_keyword_hit=True,
        exclude_title_patterns=[
            r"\binmetro\b",
            r"\bnatal\b",
            r"\bprodut\w*\b",
            r"\bconsumidor\b",
            r"\bluzes\b",
            r"\birregularidad\w*\b",
        ],
    )
    if destaque_br and destaque_br.get("link"):
        exclude_links.add(destaque_br["link"])

    # global highlight
    macro_kws_global = [
        "fed",
        "bce",
        "banco central",
        "juros",
        "inflacao",
        "tarifa",
        "tarifas",
        "comercio",
        "trade",
        "gdp",
        "pib",
        "pmi",
        "employment",
        "emprego",
        "desemprego",
        "yields",
        "yield",
        "treasury",
        "t-bond",
        "bond",
        "titulo",
        "oil",
        "petróleo",
        "petroleo",
        "gas",
        "commodit",
        "china",
        "eua",
        "euro",
    ]

    exclude_global_base = [
        r"\barmas?\b",
        r"\bmassacre\b",
        r"\btiroteio\b",
        r"\bataque\b",
        r"\bcrime\b",
        r"\bpolicia\b",
        r"\baborto\b",
    ]

    # Evita repetir o mesmo tema do Destaque Brasil quando possível (ex.: Mercosul–UE nos dois).
    exclude_global_topic: List[str] = []
    try:
        if destaque_br and destaque_br.get("titulo"):
            tbr = _norm(str(destaque_br.get("titulo") or ""))
            if ("mercosul" in tbr) or ("uniao europeia" in tbr) or re.search(r"\bue\b", tbr):
                exclude_global_topic.extend(
                    [
                        r"\bmercosul\b",
                        r"\buni[aã]o\s+europeia\b",
                        r"\bacordo\b",
                        r"\bue\b",
                    ]
                )
    except Exception:
        exclude_global_topic = []

    def _pick_global(exclude_topic: bool) -> Optional[Dict[str, Any]]:
        pats = list(exclude_global_base)
        if exclude_topic and exclude_global_topic:
            pats.extend(exclude_global_topic)
        it = _best_destaque(
            df_news,
            start,
            end,
            escopo="global",
            exclude_links=exclude_links,
            keywords=macro_kws_global,
            require_keyword_hit=True,
            exclude_title_patterns=pats,
        )
        if it:
            return it
        sel = _select_noticias(
            df_news,
            start,
            end,
            escopo="global",
            keywords=macro_kws_global,
            k=1,
            exclude_links=exclude_links,
            exclude_title_patterns=pats,
        )
        return sel[0] if sel else None

    # 1ª tentativa: não repetir tema do Brasil (quando detectável)
    destaque_global = _pick_global(exclude_topic=True)
    # 2ª tentativa: se não houver alternativa, permite repetir tema (mas ainda evita crime/armas)
    if not destaque_global:
        destaque_global = _pick_global(exclude_topic=False)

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
        noticias_semana=noticias_semana,
        agenda_semana=agenda_semana,
    )


def gerar_weekly_call(d: WeeklyCallDados) -> str:
    start = d.week_start
    end = d.week_end

    if start is None or end is None:
        return "CALL SEMANAL\nSem dados suficientes para compor a semana (verifique os CSVs offline).\n"

    header = "CALL SEMANAL\n" + f"Semana: {_fmt_dt_pt(start)}–{_fmt_dt_pt(end)}\n"

    def _pick_first_digest_bullet(
        digest: List[str],
        skip_regexes: Optional[List[str]] = None,
    ) -> Optional[Tuple[str, str]]:
        for ln in (digest or []):
            s = str(ln or "").strip()
            if not s.startswith("- "):
                continue
            body = s[2:].strip()
            if ":" not in body:
                continue
            ref, txt = body.split(":", 1)
            ref = ref.strip()
            txt = txt.strip()
            if skip_regexes:
                skip = False
                for pat in skip_regexes:
                    try:
                        if re.search(pat, txt, flags=re.IGNORECASE):
                            skip = True
                            break
                    except Exception:
                        continue
                if skip:
                    continue
            if ref and txt:
                return ref, txt
        return None

    # -----------------------------------------------------------------
    # 1) Brasil: Ibov + Dólar (séries) + contexto (notícias) + Focus
    # -----------------------------------------------------------------
    ib = d.ibov or {}
    px = d.ptax or {}

    ib_var = ib.get("var_pct")
    px_var = px.get("var_pct")

    ib_move = _classificar_movimento(ib_var)
    px_move = _classificar_movimento(px_var)

    def _first_last_hint(sd: Any, ed: Any, label_first: str = "no primeiro dado da semana", label_last: str = "no último dado da semana") -> Tuple[str, str]:
        sd_t = _ts(sd)
        ed_t = _ts(ed)
        first_hint = label_first
        last_hint = label_last
        try:
            if sd_t is not None and pd.Timestamp(sd_t).normalize() == pd.Timestamp(start).normalize():
                first_hint = "na segunda-feira"
        except Exception:
            pass
        try:
            if ed_t is not None and pd.Timestamp(ed_t).normalize() == pd.Timestamp(end).normalize():
                last_hint = "na sexta-feira"
        except Exception:
            pass
        return first_hint, last_hint

    ib_txt = ""
    if ib.get("end_value") is not None:
        first_hint, last_hint = _first_last_hint(ib.get("start_date"), ib.get("end_date"))
        end_points = _fmt_int_pt(ib.get("end_value"))
        end_date = _fmt_dt_pt(ib.get("end_date"))
        start_points = _fmt_int_pt(ib.get("start_value")) if ib.get("start_value") is not None else "•"
        start_date = _fmt_dt_pt(ib.get("start_date"))

        # Estilo mais natural: "caiu X% e fechou em Y; vindo de Z"
        ib_txt = (
            f"O Ibovespa {ib_move} {_fmt_pct_pt(abs(ib_var) if ib_var is not None else None)} "
            f"na semana e fechou aos {end_points} pontos ({last_hint}, {end_date}), "
            f"vindo de {start_points} ({first_hint}, {start_date})."
        )

    px_txt = ""
    if px.get("end_value") is not None:
        first_hint, last_hint = _first_last_hint(px.get("start_date"), px.get("end_date"))
        end_brl = _fmt_brl(px.get("end_value"))
        end_date = _fmt_dt_pt(px.get("end_date"))
        start_brl = _fmt_brl(px.get("start_value")) if px.get("start_value") is not None else "•"
        start_date = _fmt_dt_pt(px.get("start_date"))
        px_txt = (
            f"No câmbio, o dólar (PTAX) {px_move} {_fmt_pct_pt(abs(px_var) if px_var is not None else None)} "
            f"e terminou em {end_brl} ({last_hint}, {end_date}), "
            f"partindo de {start_brl} ({first_hint}, {start_date})."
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
            *_EXCLUDE_SPECULATIVE_OR_ADVICE_REGEXES,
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
            *_EXCLUDE_SPECULATIVE_OR_ADVICE_REGEXES,
        ],
    )

    ctx_parts: List[str] = []
    s1 = _journalistic_from_snips(ib_snip, "No mercado doméstico, destaque para")
    # Se já houver um bloco anterior, usa conectivo para soar mais natural.
    s2_lead = "No câmbio, destaque para" if not s1 else "Além disso, no câmbio, destaque para"
    s2 = _journalistic_from_snips(px_snip, s2_lead)
    if s1:
        ctx_parts.append(s1)
    if s2:
        ctx_parts.append(s2)

    if ctx_parts:
        temas_txt = " ".join(ctx_parts)
    else:
        temas_txt = "Nesta semana, a base offline de notícias não trouxe itens suficientes para contextualizar bolsa/câmbio."

    br_mercado_txt = (ib_txt + (" " if ib_txt and px_txt else "") + px_txt).strip()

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

    def _fmt_focus_move(year: int, val: Any, prev: Any, delta_pp: Optional[float]) -> str:
        val_txt = _fmt_pct_pt(val, digits=2) if val is not None else "•"
        prev_txt = _fmt_pct_pt(prev, digits=2) if prev is not None else "•"
        if delta_pp is None:
            return f"para {year}, a mediana foi {val_txt} (sem comparação vs. edição anterior)."
        if abs(float(delta_pp)) < 1e-9:
            return f"para {year}, a mediana ficou em {val_txt} (estável vs. {prev_txt})."
        # Mantém natural e explícito: "caiu de X para Y" / "subiu de X para Y"
        verbo = "subiu" if float(delta_pp) > 0 else "caiu"
        return f"para {year}, a mediana {verbo} de {prev_txt} para {val_txt}."

    if fdate is not None:
        suffix = ""
        try:
            if (pd.Timestamp(end).normalize() - pd.Timestamp(fdate).normalize()).days > 10:
                suffix = f" (última edição no CSV até {_fmt_dt_pt(end)})"
        except Exception:
            suffix = ""

        foco_l1 = (
            f"A divulgação do Boletim Focus ({_fmt_dt_pt(fdate)}){suffix} trouxe revisão nas projeções: "
            f"{_fmt_focus_move(fy, ipca_curr, ipca_curr_prev, d_curr)} "
            f"{_fmt_focus_move(fy + 1, ipca_next, ipca_next_prev, d_next)}"
        )
    else:
        foco_l1 = (
            f"Pelo CSV offline do Focus, a última leitura para IPCA {fy} foi {_fmt_pct_pt(ipca_curr, digits=2)} "
            f"({_fmt_dt_pt(fdate_curr)}; {_stable_or_move(d_curr)}). "
            f"Para IPCA {fy+1}, a última leitura foi {_fmt_pct_pt(ipca_next, digits=2)} "
            f"({_fmt_dt_pt(fdate_next)}; {_stable_or_move(d_next)})."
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
            r"\bmeta\s+de\s+inflac\w+\b",
            r"\bprincipal\s+instrumento\b",
            r"\btaxa\s+b[aá]sica\s+de\s+juros\b",
            r"\busa\s+como\s+principal\s+instrumento\b",
            r"\bpara\s+alcan\w+ar\s+a\s+meta\b",
            # frases definicionais/enciclopédicas
            r"\bconsiderad[oa]\s+a\s+inflac\w+\s+oficial\b",
            r"\bconsiderad[oa]\s+o\s+indice\b",
            *_EXCLUDE_SPECULATIVE_OR_ADVICE_REGEXES,
        ],
        mode="focus",
        # Exige que a frase selecione algo concreto sobre projeções/revisões.
        require_sentence_regexes=[
            # precisa falar de revisão/projeção e amarrar a um tema (juros/selic, câmbio ou inflação)
            r"\b(previs\w+|projec\w+|estimativ\w+|revis\w+|reduz\w+|aument\w+|mantev\w+|ajust\w+|expectativ\w+|mediana)\b",
            r"\b(selic|juros|copom|cambio|dolar|ipca|inflac\w+|pib|crescimento)\b",
        ],
    )
    if focus_snip:
        foco_l2 = _journalistic_from_snips(focus_snip, "Além disso, na cobertura de inflação e juros, destaque para")
    else:
        foco_l2 = "Nesta semana, a base offline de notícias não trouxe itens suficientes para contextualizar inflação/juros."

    # -----------------------------------------------------------------
    # 2) Resumo macro semanal (notícias) — extrativo, por clustering
    # -----------------------------------------------------------------
    digest_br = _macro_digest_lines(d.noticias_semana or [], escopo="brasil", max_topics=3, bullets_per_topic=2)

    # -----------------------------------------------------------------
    # 3) Internacional: Ouro + resumo macro global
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
                same_week = (pd.Timestamp(ou_sd).normalize() == start.normalize()) and (
                    pd.Timestamp(ou_ed).normalize() == end.normalize()
                )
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

    digest_gl = _macro_digest_lines(d.noticias_semana or [], escopo="global", max_topics=2, bullets_per_topic=2)

    # -----------------------------------------------------------------
    # 4) RESUMO (estilo editorial) — sem links; sem inventar números
    # -----------------------------------------------------------------
    def _lower_first(s: str) -> str:
        ss = str(s or "").strip()
        if not ss:
            return ""
        return ss[:1].lower() + ss[1:]

    resumo_parts: List[str] = []
    if br_mercado_txt:
        resumo_parts.append(f"No Brasil, {_lower_first(br_mercado_txt)}")
    if foco_l1:
        resumo_parts.append(foco_l1)
    br_pick = _pick_first_digest_bullet(
        digest_br,
        skip_regexes=[*_EXCLUDE_BOILERPLATE_SUMMARY_REGEXES, *_EXCLUDE_SPECULATIVE_OR_ADVICE_REGEXES],
    )
    if br_pick:
        ref, txt = br_pick
        resumo_parts.append(f"Destaque na semana: {txt} (Fonte: {ref}).")

    resumo_int_parts: List[str] = []
    if ou_txt:
        resumo_int_parts.append(ou_txt)
    gl_pick = _pick_first_digest_bullet(
        digest_gl,
        skip_regexes=[*_EXCLUDE_BOILERPLATE_SUMMARY_REGEXES, *_EXCLUDE_SPECULATIVE_OR_ADVICE_REGEXES],
    )
    if gl_pick:
        ref, txt = gl_pick
        resumo_int_parts.append(f"Destaque no exterior: {txt} (Fonte: {ref}).")

    p_resumo = "RESUMO"
    if resumo_parts:
        p_resumo += "\n" + " ".join([s.strip() for s in resumo_parts if str(s or "").strip()]).strip()
    if resumo_int_parts:
        p_resumo += "\n" + " ".join([s.strip() for s in resumo_int_parts if str(s or "").strip()]).strip()

    # -----------------------------------------------------------------
    # 5) CENÁRIO INTERNACIONAL — tópicos + bullets (extrativo)
    # -----------------------------------------------------------------
    p_int = "CENÁRIO INTERNACIONAL"
    p_int += "\n" + ou_txt
    if digest_gl:
        p_int += "\n" + "\n".join(digest_gl)
    else:
        if d.destaque_global:
            it = d.destaque_global
            conteudo = str(it.get("conteudo", "") or "").strip()
            base = conteudo if conteudo else _clean_resumo(str(it.get("resumo", "") or ""))
            resumo = _summary_full_sentences(base, max_sentences=2, max_chars=320)
            fonte = str(it.get("fonte", "") or "").strip()
            ref = f"{fonte} ({_fmt_dt_pt(it.get('data'))})" if fonte else f"({_fmt_dt_pt(it.get('data'))})"
            p_int += "\n" + f"- {ref}: {resumo or it.get('titulo','').strip()}"
        else:
            p_int += "\n" + "Sem notícias globais suficientes no recorte para compor um resumo macro."

    # -----------------------------------------------------------------
    # 6) ENQUANTO ISSO, NO BRASIL… — mercado/focus + tópicos macro
    # -----------------------------------------------------------------
    p_br = "ENQUANTO ISSO, NO BRASIL…"
    if br_mercado_txt:
        p_br += "\n" + br_mercado_txt
    if temas_txt:
        p_br += "\n" + temas_txt
    p_br += "\n" + foco_l1
    p_br += "\n" + foco_l2

    if digest_br:
        p_br += "\n" + "\n".join(digest_br)
    else:
        if d.destaque_br:
            it = d.destaque_br
            conteudo = str(it.get("conteudo", "") or "").strip()
            base = conteudo if conteudo else _clean_resumo(str(it.get("resumo", "") or ""))
            resumo = _summary_full_sentences(base, max_sentences=2, max_chars=320)
            fonte = str(it.get("fonte", "") or "").strip()
            ref = f"{fonte} ({_fmt_dt_pt(it.get('data'))})" if fonte else f"({_fmt_dt_pt(it.get('data'))})"
            p_br += "\n" + f"- {ref}: {resumo or it.get('titulo','').strip()}"
        else:
            p_br += "\n" + "Sem notícias suficientes no recorte para compor um resumo macro Brasil."

    # -----------------------------------------------------------------
    # 7) Destaques da próxima semana (agenda Mon–Fri seguinte)
    # -----------------------------------------------------------------
    p_next = "DESTAQUES DA PRÓXIMA SEMANA"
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
        p_next += "\n" + "\n".join(linhas)
    else:
        p_next += "\n" + "Sem eventos relevantes no calendário offline para a semana seguinte."

    return "\n\n".join([header.strip(), p_resumo.strip(), p_int.strip(), p_br.strip(), p_next.strip()]) + "\n"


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
