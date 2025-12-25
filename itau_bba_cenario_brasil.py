# itau_bba_cenario_brasil.py
# -*- coding: utf-8 -*-

"""Itaú BBA — Cenário Brasil (job-only).

Objetivo:
- Baixar o último PDF da seção "Cenário Brasil" (site Itaú BBA).
- Extrair texto e gerar um resumo EXTRATIVO (sem inventar números).
- Persistir tudo em data/ para o runtime Streamlit ser 100% offline.

Regras:
- Rede só com TESOURO_ALLOW_NETWORK=1 (config.ALLOW_NETWORK).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
import hashlib
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from bs4 import BeautifulSoup
import requests

from config import (
    ALLOW_NETWORK,
    ITAU_BBA_BRASIL_URL,
    ITAU_BBA_CENARIO_BR_DIR,
    ITAU_BBA_CENARIO_BR_LATEST_PDF,
    ITAU_BBA_CENARIO_BR_META_JSON,
    ITAU_BBA_CENARIO_BR_RESUMO_TXT,
    ITAU_BBA_CENARIO_BR_TEXTO_TXT,
)
from data_helpers import _get_with_retry


@dataclass(frozen=True)
class ItauBbaCenarioBrasilMeta:
    titulo: str
    periodo: str
    pdf_url: str
    pdf_filename: str
    sha256: str
    extraido_em: str


_MONTHS_PT = {
    "janeiro": 1,
    "fevereiro": 2,
    "marco": 3,
    "março": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}


def carregar_itau_bba_cenario_brasil_resumo() -> str:
    """Loader offline para o Streamlit (retorna texto ou vazio)."""

    p = ITAU_BBA_CENARIO_BR_RESUMO_TXT
    try:
        if not p.exists() or p.stat().st_size == 0:
            return ""
        return p.read_text(encoding="utf-8")
    except Exception:
        return ""


def _clean(s: Any) -> str:
    return str(s or "").strip()


def _sha256_bytes(b: bytes) -> str:
    h = hashlib.sha256()
    h.update(b)
    return h.hexdigest()


def _http_get(
    url: str,
    timeout: int,
    headers: Optional[dict] = None,
) -> requests.Response:
    """GET com fallback quando o provedor bloquear requests (403).

    Mantém a regra do projeto: rede só quando ALLOW_NETWORK=True.
    """

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (modo offline do runtime). Rode o job de atualização "
            "com TESOURO_ALLOW_NETWORK=1 para atualizar os arquivos."
        )

    try:
        return _get_with_retry(url, timeout=timeout, headers=headers)
    except requests.exceptions.HTTPError as e:
        resp = getattr(e, "response", None)
        code = getattr(resp, "status_code", None)
        if code != 403:
            raise

    # fallback: curl_cffi (já está nas deps) com impersonate=chrome
    try:
        from curl_cffi import requests as ccreq
    except Exception as e:  # pragma: no cover
        raise RuntimeError(
            "Recebi 403 do Itaú BBA via requests e não consegui usar curl_cffi. "
            "Instale/garanta curl_cffi no ambiente."
        ) from e

    default_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.7,en;q=0.6",
        "Referer": ITAU_BBA_BRASIL_URL,
    }
    req_headers = {**default_headers, **(headers or {})}

    r = ccreq.get(url, headers=req_headers, timeout=timeout, impersonate="chrome")
    r.raise_for_status()
    # curl_cffi resposta não é exatamente requests.Response, mas tem interface suficiente (text/content)
    return r  # type: ignore[return-value]


def _split_sentences_pt(text: str) -> List[str]:
    s = _clean(text)
    if not s:
        return []
    # Mantém quebras de linha como delimitadores suaves (ajuda a evitar frases coladas)
    s = re.sub(r"[\t\r\f\v]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    s = re.sub(r"[ ]+", " ", s).strip()
    parts = re.split(r"(?<=[\.!\?])\s+", s)
    out = [p.strip() for p in parts if p and p.strip()]
    return out


def _normalize_pdf_text(text: str) -> str:
    """Normaliza texto extraído de PDF (remove artefatos comuns).

    Não tenta "inventar" conteúdo; apenas limpa ruído visual.
    """

    s = _clean(text)
    if not s:
        return ""

    # Remove soft-hyphen
    s = s.replace("\u00ad", "")

    # Normaliza bullets/ícones para '-' (ou remove quando atrapalha)
    s = s.replace("", " ")
    s = s.replace("", " ")
    s = s.replace("•", " ")
    s = s.replace("◦", " ")
    s = s.replace("▪", " ")
    s = s.replace("–", "-")
    s = s.replace("—", "-")

    # Remove artefatos típicos de header/footer
    s = re.sub(r"\bCen[aá]rio\s+macro\s*-\s*Brasil\s*\|\s*\d{1,2}\s+de\s+\w+\s+de\s+\d{4}\b", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\bCen[aá]rio\s+macro\s*-\s*Brasil\b", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\bIta[uú]\s+BBA\b", " ", s, flags=re.IGNORECASE)

    # Remove sequências de controle
    s = re.sub(r"[\u0000-\u001F\u007F]", " ", s)

    # Colapsa espaços (preservando \n)
    s = re.sub(r"[\t\r\f\v]+", " ", s)
    s = re.sub(r"[ ]{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    s = s.strip()
    return s


def _reflow_pdf_text(text: str) -> str:
    """Reconstrói parágrafos a partir de linhas do PDF.

    PDFs com layout complexo podem colar títulos/colunas; reflow por linha tende a
    melhorar bastante a segmentação para resumo extractivo.
    """

    raw = _clean(text)
    if not raw:
        return ""

    # Normaliza antes de reflow
    raw = _normalize_pdf_text(raw)

    lines = [re.sub(r"\s+", " ", ln).strip() for ln in raw.split("\n")]
    lines = [ln for ln in lines if ln]

    cleaned_lines: List[str] = []
    for ln in lines:
        # Remove linhas claramente de rodapé/cabeçalho
        if re.search(r"\bCen[aá]rio\s+macro\b", ln, flags=re.IGNORECASE):
            continue
        if re.fullmatch(r"\d{1,3}", ln):
            continue
        if re.search(r"\bIta[uú]\s+BBA\b", ln, flags=re.IGNORECASE):
            continue
        if len(ln) < 20:
            continue
        cleaned_lines.append(ln)

    # Junta linhas em parágrafos, tentando parar em pontuação forte
    paras: List[str] = []
    buf: List[str] = []

    def _flush() -> None:
        if not buf:
            return
        p = " ".join(buf).strip()
        p = re.sub(r"\s+", " ", p).strip()
        if p:
            paras.append(p)
        buf.clear()

    for ln in cleaned_lines:
        buf.append(ln)
        if re.search(r"[\.!\?;]\s*$", ln):
            _flush()
            continue
        # evita parágrafos enormes (indício de colagem)
        if sum(len(x) for x in buf) > 420:
            _flush()

    _flush()
    return "\n\n".join(paras).strip()


def _is_noisy_sentence(s: str) -> bool:
    ss = _clean(s)
    if not ss:
        return True

    # muitos caracteres estranhos
    if "�" in ss:
        return True

    # headers/footers
    if re.search(r"\bCen[aá]rio\s+macro\b", ss, flags=re.IGNORECASE):
        return True

    # palavras muito quebradas (muitas letras isoladas)
    toks = re.findall(r"[A-Za-zÀ-ÿ0-9]+", ss)
    if len(toks) >= 12:
        one = sum(1 for t in toks if len(t) == 1)
        if (one / max(len(toks), 1)) >= 0.18:
            return True

    # excesso de símbolos fora do comum
    weird = re.findall(r"[^A-Za-zÀ-ÿ0-9\s\.,;:\-\(\)\/%$]", ss)
    if len(weird) >= 6:
        return True

    # frases "coladas" (sinais de OCR/layout ruim): muitas palavras iniciando em maiúscula no meio
    caps = len(re.findall(r"\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]{2,}\b", ss))
    if caps >= 8 and len(ss) > 200:
        return True

    # Muitas transições para Maiúscula no meio sem pontuação prévia (indica heading concatenado)
    mid_caps = len(re.findall(r"(?<![\.!\?])\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]{2,}\b", ss))
    if len(ss) > 180 and mid_caps >= 3:
        return True

    # combinação típica de colagem: frases longas com várias vírgulas e muitos caps
    if len(ss) > 180 and ss.count(",") >= 2 and caps >= 6:
        return True

    # mistura de muitos separadores/fragmentos
    if ss.count(":") >= 3:
        return True
    if ss.count("|") >= 1:
        return True

    # Filtro agressivo: para ir ao resumo, a frase precisa ter pontuação forte.
    if not re.search(r"[\.!\?;]", ss):
        return True

    # Cabeçalhos/labels no meio do texto (ex.: "Atividade:")
    if re.search(r"\b(Atividade|Infla[cç][aã]o|Fiscal|C[aâ]mbio|PIB)\s*:\s*", ss, flags=re.IGNORECASE):
        return True

    # Heurística: frases longas com pouca pontuação interna tendem a ser colagens
    if len(ss) > 180:
        punct = len(re.findall(r"[\.!\?;,:]", ss))
        if punct <= 1:
            return True
        if punct <= 2 and len(ss) > 260:
            return True

    return False


def _is_boilerplate_sentence(s: str) -> bool:
    sn = s.lower()
    boiler = [
        r"\best(e|a)\s+relat[óo]rio\b",
        r"\bn[aã]o\s+deve\s+ser\s+considerad[oa]\b",
        r"\boferta\s+de\s+compra\b|\boferta\s+de\s+venda\b",
        r"\bdisclaimer\b",
        r"\bcvm\b",
        r"\bouvidoria\b|\bsac\b",
        r"\bpol[ií]tica\s+de\s+privacidade\b",
        r"\bcontato\b|\btelefone\b",
    ]
    for pat in boiler:
        try:
            if re.search(pat, sn, flags=re.IGNORECASE):
                return True
        except Exception:
            continue
    return False


def _score_sentence(s: str) -> int:
    sn = s.lower()

    # Penaliza frases curtas demais e boilerplate
    if len(s) < 55:
        return -50
    if _is_noisy_sentence(s):
        return -120
    if _is_boilerplate_sentence(s):
        return -100

    score = 0

    # Bônus por termos macro relevantes
    kw_groups = [
        (12, ["selic", "copom", "banco central", "juros", "afrouxamento", "flexibiliza", "corte"     ]),
        (10, ["ipca", "infla", "nucleo", "expectativa", "proje", "mediana" ]),
        (8, ["pib", "atividade", "emprego", "desemprego", "caged", "varejo", "servi", "industri" ]),
        (7, ["fiscal", "arrecada", "orcamento", "divida", "resultado primario", "gasto" ]),
        (6, ["cambio", "dolar", "ptax", "balanca", "conta corrente" ]),
    ]

    for w, kws in kw_groups:
        for kw in kws:
            if kw in sn:
                score += w

    # Pequena penalização para frases com muita "explicação meta"
    if re.search(r"\beste\s+(relat[óo]rio|documento)\b", sn):
        score -= 20

    # Preferência leve por frases com números (mas não obrigatório)
    if re.search(r"\b\d{1,3}(?:[\.,]\d+)?\b", sn):
        score += 2

    # Evita frases muito longas
    if len(s) > 360:
        score -= 8

    return score


def _extractive_summary(text: str, max_bullets: int = 8, max_chars: int = 1400) -> List[str]:
    sents = _split_sentences_pt(text)
    if not sents:
        return []

    scored: List[Tuple[int, int]] = []
    for i, s in enumerate(sents):
        scored.append((_score_sentence(s), i))

    scored.sort(key=lambda x: x[0], reverse=True)

    def _clean_sentence_for_output(s: str) -> str:
        ss = (s or "").strip()
        if not ss:
            return ""
        # remove prefixos do tipo "17 de dezembro de 2025" e variações
        ss = re.sub(
            r"^\s*\d{1,2}\s+de\s+[A-Za-zÀ-ÿ]+\s+de\s+\d{4}\s+",
            "",
            ss,
            flags=re.IGNORECASE,
        ).strip()
        ss = re.sub(r"^\s*\d{1,2}/\d{1,2}/\d{2,4}\s+", "", ss).strip()
        # remove restos de caracteres invisíveis/bullets no começo
        ss = re.sub(r"^[^0-9A-Za-zÀ-ÿ]+", "", ss).strip()
        # normaliza espaços
        ss = re.sub(r"\s+", " ", ss).strip()
        return ss

    picked_idx: List[int] = []
    seen_norm: set[str] = set()

    for score, idx in scored:
        if score <= 0:
            continue
        s_raw = sents[idx].strip()
        if _is_noisy_sentence(s_raw):
            continue

        s = _clean_sentence_for_output(s_raw)
        if not s or _is_noisy_sentence(s):
            continue

        key = re.sub(r"\W+", " ", s.lower()).strip()
        key = key[:160]
        if not key or key in seen_norm:
            continue
        seen_norm.add(key)
        picked_idx.append(idx)
        if len(picked_idx) >= max(1, int(max_bullets)):
            break

    if not picked_idx:
        return []

    picked_idx.sort()
    bullets: List[str] = []
    total = 0
    for idx in picked_idx:
        s = _clean_sentence_for_output(sents[idx])
        if not s:
            continue
        if _is_noisy_sentence(s):
            continue
        line = f"- {s}"
        if total + len(line) + 1 > max_chars:
            break
        bullets.append(line)
        total += len(line) + 1

    return bullets


def _strip_extractor_header(text: str) -> str:
    s = _clean(text)
    if not s:
        return ""
    s = re.sub(r"^\[extractor=[^\]]+\]\s*\n+", "", s, flags=re.IGNORECASE)
    return s.strip()


def _summary_sections() -> List[Tuple[str, List[str]]]:
    """Ordem fixa de seções para o resumo de mercado (extractivo)."""

    return [
        (
            "Juros e política monetária",
            [
                "selic",
                "copom",
                "banco central",
                "juros",
                "corte",
                "alta",
                "afroux",
                "aperto",
            ],
        ),
        (
            "Inflação",
            [
                "ipca",
                "infla",
                "núcleo",
                "nucleo",
                "servi",
                "bens",
                "alimentos",
                "combust",
                "igp",
                "inpc",
            ],
        ),
        (
            "Atividade e trabalho",
            [
                "pib",
                "atividade",
                "crescimento",
                "indústr",
                "industr",
                "varejo",
                "servi",
                "produção",
                "produc",
                "emprego",
                "desemprego",
                "caged",
                "renda",
            ],
        ),
        (
            "Fiscal",
            [
                "fiscal",
                "arrecad",
                "orçamento",
                "orcamento",
                "dívida",
                "divida",
                "resultado prim",
                "gasto",
                "receita",
                "despesa",
            ],
        ),
        (
            "Câmbio e externo",
            [
                "câmbio",
                "cambio",
                "dólar",
                "dolar",
                "real",
                "r$/us$",
                "balança",
                "balanca",
                "conta corrente",
                "termos de troca",
            ],
        ),
        (
            "Mercados globais",
            [
                "eua",
                "fed",
                "treasury",
                "dxy",
                "china",
                "euro",
                "europa",
                "brent",
                "petróleo",
                "petroleo",
                "commodit",
                "guerra",
            ],
        ),
    ]


def _assign_section(sentence: str, sections: List[Tuple[str, List[str]]]) -> Optional[str]:
    sn = _clean(sentence).lower()
    if not sn:
        return None
    for title, kws in sections:
        for kw in kws:
            if kw in sn:
                return title
    return None


def _extractive_summary_sectioned(
    text: str,
    max_chars_total: int = 3200,
    max_per_section: int = 4,
) -> List[str]:
    """Resumo extractivo organizado por seções (ordem fixa)."""

    base = _strip_extractor_header(text)
    sents = _split_sentences_pt(base)
    if not sents:
        return []

    sections = _summary_sections()
    section_titles = [t for (t, _) in sections]
    buckets: Dict[str, List[Tuple[int, str]]] = {t: [] for t in section_titles}
    buckets["Outros"] = []

    # pré-filtra e pontua
    for s in sents:
        s_raw = _clean(s)
        if not s_raw:
            continue
        if _is_noisy_sentence(s_raw) or _is_boilerplate_sentence(s_raw):
            continue

        score = _score_sentence(s_raw)
        if score <= 0:
            continue

        s_out = re.sub(r"\s+", " ", s_raw).strip()
        # evita frases absurdamente longas
        if len(s_out) > 420:
            continue

        title = _assign_section(s_out, sections) or "Outros"
        buckets[title].append((score, s_out))

    # seleciona por seção com dedupe global
    out: List[str] = []
    total = 0
    seen_norm: set[str] = set()

    def _norm_key(s: str) -> str:
        k = re.sub(r"\W+", " ", s.lower()).strip()
        return k[:180]

    for title in section_titles + ["Outros"]:
        items = buckets.get(title) or []
        if not items:
            continue
        items.sort(key=lambda x: x[0], reverse=True)

        # adiciona heading
        heading = f"### {title}"
        if total + len(heading) + 1 > max_chars_total:
            break
        out.append(heading)
        total += len(heading) + 1

        picked = 0
        for score, sent in items:
            key = _norm_key(sent)
            if not key or key in seen_norm:
                continue
            seen_norm.add(key)

            # limpa prefixos de data no começo
            sent2 = re.sub(
                r"^\s*\d{1,2}\s+de\s+[A-Za-zÀ-ÿ]+\s+de\s+\d{4}\s+",
                "",
                sent,
                flags=re.IGNORECASE,
            ).strip()
            sent2 = re.sub(r"^\s*\d{1,2}/\d{1,2}/\d{2,4}\s+", "", sent2).strip()
            sent2 = re.sub(r"\s+", " ", sent2).strip()
            if not sent2:
                continue
            if _is_noisy_sentence(sent2):
                continue

            line = f"- {sent2}"
            if total + len(line) + 1 > max_chars_total:
                break
            out.append(line)
            total += len(line) + 1
            picked += 1
            if picked >= max(1, int(max_per_section)):
                break

        # separador leve entre seções
        if out and out[-1] != "":
            if total + 1 <= max_chars_total:
                out.append("")
                total += 1

    # remove trailing blank
    while out and not _clean(out[-1]):
        out.pop()

    return out


def _parse_periodo_to_ym(periodo: str) -> Optional[Tuple[int, int]]:
    """Converte 'Dezembro, 2025' -> (2025, 12) para ordenar."""
    p = _clean(periodo).lower()
    if not p:
        return None
    # tenta 'mês, aaaa'
    m = re.match(r"^([a-zçãõáéíóú]+)\s*,\s*(\d{4})$", p, flags=re.IGNORECASE)
    if not m:
        return None
    mes = _MONTHS_PT.get(m.group(1).strip().lower())
    ano = int(m.group(2))
    if not mes:
        return None
    return (ano, mes)


def _find_cenario_brasil_entries(html: str) -> List[Dict[str, str]]:
    """Retorna entradas encontradas na seção 'Cenário Brasil'."""

    soup = BeautifulSoup(html, "lxml")

    # Procura um elemento com texto "Cenário Brasil" e varre links .pdf a partir dali.
    anchor = soup.find(string=re.compile(r"Cen[áa]rio\s+Brasil", flags=re.IGNORECASE))
    if anchor is None:
        return []

    # Sobe para um contêiner razoável e varre depois do título.
    container = anchor
    for _ in range(0, 5):
        if getattr(container, "parent", None) is None:
            break
        container = container.parent

    # A estratégia abaixo é resiliente: coleta todos os blocos que parecem "Cenário | Mês, Ano".
    entries: List[Dict[str, str]] = []

    # Varre os próximos elementos do DOM após o título.
    start_node = anchor.parent if getattr(anchor, "parent", None) is not None else soup
    for el in start_node.find_all_next(limit=600):
        txt = _clean(getattr(el, "get_text", lambda **_: "")())
        if re.search(r"\bMacro\s+Vis[aã]o\b", txt, flags=re.IGNORECASE):
            break

        # Ex.: "Cenário | Dezembro, 2025"
        if el.name in {"h3", "h4", "p", "strong"} and re.search(r"^Cen[áa]rio\s*\|", txt, flags=re.IGNORECASE):
            titulo = txt

            # pega o próximo link .pdf
            a = el.find_next("a", href=True)
            if not a:
                continue
            href = _clean(a.get("href"))
            if not href.lower().endswith(".pdf"):
                continue

            # tenta extrair 'Dezembro, 2025' do próprio título
            periodo = ""
            m = re.search(r"\|\s*(.+)$", titulo)
            if m:
                periodo = _clean(m.group(1))

            entries.append({"titulo": titulo, "periodo": periodo, "pdf_url": href})

        # também aceita quando há parágrafo com período logo após
        if el.name in {"h3", "h4"} and re.search(r"^Cen[áa]rio\b", txt, flags=re.IGNORECASE) and "|" not in txt:
            # tenta achar um período num elemento seguinte
            periodo = ""
            nxt = el.find_next(string=re.compile(r",\s*\d{4}"))
            if nxt:
                periodo = _clean(nxt)
            a = el.find_next("a", href=True)
            if a:
                href = _clean(a.get("href"))
                if href.lower().endswith(".pdf"):
                    entries.append({"titulo": txt, "periodo": periodo, "pdf_url": href})

    # Dedup por URL
    seen = set()
    out: List[Dict[str, str]] = []
    for e in entries:
        u = e.get("pdf_url")
        if not u or u in seen:
            continue
        seen.add(u)
        out.append(e)

    return out


def _pick_latest_entry(entries: List[Dict[str, str]]) -> Optional[Dict[str, str]]:
    if not entries:
        return None

    def _key(e: Dict[str, str]) -> Tuple[int, int, str]:
        ym = _parse_periodo_to_ym(e.get("periodo", ""))
        if ym:
            return (ym[0], ym[1], e.get("pdf_url", ""))
        # fallback: mantém estável
        return (0, 0, e.get("pdf_url", ""))

    entries_sorted = sorted(entries, key=_key, reverse=True)
    return entries_sorted[0]


def _extract_text_from_pdf_bytes(pdf_bytes: bytes) -> Tuple[str, Dict[str, Any]]:
    def _score_text(t: str) -> int:
        tt = _clean(t)
        if not tt:
            return 0
        # prioriza quantidade de letras (evita escolher candidato cheio de espaços)
        letters = len(re.findall(r"[A-Za-zÀ-ÿ]", tt))
        lines = tt.count("\n")
        return int(letters + min(lines, 400))

    candidates: List[Tuple[str, str, Dict[str, Any]]] = []  # (label, text, stats)

    # 1) PyMuPDF (fitz): normalmente o melhor para extração robusta
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        total_pages = int(doc.page_count)
        pages: List[str] = []
        pages_with_text = 0
        for i in range(doc.page_count):
            try:
                page = doc.load_page(i)
                t = page.get_text("text") or ""
            except Exception:
                t = ""
            t = _clean(t)
            if t:
                pages.append(t)
                pages_with_text += 1
        doc.close()
        raw = "\n\n".join(pages)
        candidates.append(
            (
                "pymupdf",
                raw,
                {
                    "extractor": "pymupdf",
                    "pdf_pages": int(total_pages),
                    "pages_with_text": int(pages_with_text),
                    "raw_chars": int(len(raw)),
                    "score": int(_score_text(raw)),
                },
            )
        )
    except Exception:
        pass

    # 2) pdfplumber: bom para PDFs com layout/linhas
    try:
        import pdfplumber

        texts: List[str] = []
        pages_with_text = 0
        total_pages = 0
        with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
            total_pages = len(pdf.pages)
            for page in pdf.pages:
                try:
                    t = page.extract_text() or ""
                except Exception:
                    t = ""
                t = _clean(t)
                if t:
                    texts.append(t)
                    pages_with_text += 1
        raw = "\n\n".join(texts)
        candidates.append(
            (
                "pdfplumber",
                raw,
                {
                    "extractor": "pdfplumber",
                    "pdf_pages": int(total_pages),
                    "pages_with_text": int(pages_with_text),
                    "raw_chars": int(len(raw)),
                    "score": int(_score_text(raw)),
                },
            )
        )
    except Exception:
        pass

    # 3) pypdf / PyPDF2: fallback simples (às vezes pega texto onde o resto falha)
    try:
        try:
            from pypdf import PdfReader  # type: ignore
            label = "pypdf"
        except Exception:
            from PyPDF2 import PdfReader  # type: ignore
            label = "PyPDF2"

        reader = PdfReader(BytesIO(pdf_bytes))
        texts = []
        pages_with_text = 0
        for p in getattr(reader, "pages", []) or []:
            try:
                t = p.extract_text() or ""
            except Exception:
                t = ""
            t = _clean(t)
            if t:
                texts.append(t)
                pages_with_text += 1
        total_pages = len(getattr(reader, "pages", []) or [])
        raw = "\n\n".join(texts)
        candidates.append(
            (
                label,
                raw,
                {
                    "extractor": label,
                    "pdf_pages": int(total_pages),
                    "pages_with_text": int(pages_with_text),
                    "raw_chars": int(len(raw)),
                    "score": int(_score_text(raw)),
                },
            )
        )
    except Exception:
        pass

    # seleciona melhor candidato e aplica reflow/normalização
    best_raw = ""
    best_label = ""
    best_score = 0
    best_stats: Dict[str, Any] = {}
    for label, raw, stats in candidates:
        sc = int(stats.get("score", _score_text(raw)))
        if sc > best_score:
            best_score = sc
            best_label = label
            best_raw = raw
            best_stats = stats

    if not best_raw:
        return "", {"extractor": "", "pdf_pages": 0, "pages_with_text": 0, "raw_chars": 0, "score": 0}

    # Reflow preserva estrutura e reduz colagens
    out = _reflow_pdf_text(best_raw)
    # marca discretamente o extractor no começo (apenas no texto completo; resumo não usa isso)
    if best_label and out:
        out = f"[extractor={best_label}]\n\n" + out
    # guarda também métricas do texto pós-reflow
    best_stats = {**(best_stats or {})}
    best_stats["best_label"] = best_label
    best_stats["reflow_chars"] = int(len(out or ""))
    best_stats["reflow_lines"] = int((out or "").count("\n"))
    return out, best_stats


def atualizar_itau_bba_cenario_brasil() -> Path:
    """Baixa o último PDF do Itaú BBA (Cenário Brasil) e gera resumo offline.

    Retorna o path do TXT gerado.
    """

    ITAU_BBA_CENARIO_BR_DIR.mkdir(parents=True, exist_ok=True)

    html = _http_get(ITAU_BBA_BRASIL_URL, timeout=30).text
    entries = _find_cenario_brasil_entries(html)
    latest = _pick_latest_entry(entries)
    if not latest:
        raise RuntimeError("Não encontrei links de PDF na seção 'Cenário Brasil' do Itaú BBA.")

    titulo = _clean(latest.get("titulo"))
    periodo = _clean(latest.get("periodo"))
    pdf_url = _clean(latest.get("pdf_url"))
    if not pdf_url:
        raise RuntimeError("Link do PDF vazio ao tentar identificar o último 'Cenário Brasil'.")

    pdf_resp = _http_get(pdf_url, timeout=60, headers={"Accept": "application/pdf,*/*"})
    pdf_bytes = pdf_resp.content
    if not pdf_bytes:
        raise RuntimeError("Download do PDF retornou vazio.")

    sha = _sha256_bytes(pdf_bytes)

    # Nomeia o PDF a partir do filename da URL
    pdf_name = Path(pdf_url.split("?")[0]).name or "CenarioMacro_BRASIL.pdf"
    pdf_versioned = ITAU_BBA_CENARIO_BR_DIR / pdf_name
    pdf_versioned.write_bytes(pdf_bytes)

    # Atualiza o "latest"
    ITAU_BBA_CENARIO_BR_LATEST_PDF.write_bytes(pdf_bytes)

    text, extract_stats = _extract_text_from_pdf_bytes(pdf_bytes)

    # salva o texto completo extraído para uso no Streamlit (offline)
    try:
        ITAU_BBA_CENARIO_BR_TEXTO_TXT.write_text(text or "", encoding="utf-8")
    except Exception:
        # não falha o job por isso; o resumo ainda pode ser gerado
        pass

    # para o "resumo de mercado", organiza em seções (ainda extrativo)
    bullets = _extractive_summary_sectioned(text, max_chars_total=3600, max_per_section=4)

    now = datetime.now().isoformat(timespec="seconds")
    header = [
        "ITAÚ BBA — CENÁRIO BRASIL",
        f"Referência: {titulo}" + (f" ({periodo})" if periodo else ""),
        f"Extraído em: {now}",
        "",
    ]

    if bullets:
        body = ["RESUMO (EXTRATIVO)", "", *bullets, ""]
    else:
        body = ["RESUMO (EXTRATIVO)", "- Não foi possível extrair texto suficiente do PDF para resumir.", ""]

    footer = [
        f"Fonte (download): Itaú BBA ({now[:10]})",
    ]

    out_txt = "\n".join(header + body + footer).strip() + "\n"
    ITAU_BBA_CENARIO_BR_RESUMO_TXT.write_text(out_txt, encoding="utf-8")

    meta: Dict[str, Any] = {
        "titulo": titulo,
        "periodo": periodo,
        "pdf_url": pdf_url,
        "pdf_filename": pdf_name,
        "sha256": sha,
        "extraido_em": now,
        "source_page": ITAU_BBA_BRASIL_URL,
        "texto_chars": len(text or ""),
        "texto_lines": int((text or "").count("\n")),
        "resumo_sections": True,
        "resumo_lines": len(bullets or []),
        "extract": extract_stats,
    }
    ITAU_BBA_CENARIO_BR_META_JSON.write_text(
        __import__("json").dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return ITAU_BBA_CENARIO_BR_RESUMO_TXT
