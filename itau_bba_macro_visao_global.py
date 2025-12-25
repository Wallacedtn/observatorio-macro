# itau_bba_macro_visao_global.py
# -*- coding: utf-8 -*-

"""Itaú BBA — Macro Visão (Mundo) — PDF + resumo offline.

Offline-first:
- Runtime (Streamlit) lê apenas arquivos em data/.
- Rede só com TESOURO_ALLOW_NETWORK=1 (config.ALLOW_NETWORK).

Página: https://www.itau.com.br/itaubba-pt/analises-economicas/mundo
Seção: "Macro Visão".

A estrutura desta seção difere da versão Brasil: costuma ter título (h3) e
uma linha do tipo "Maio 2025 | ...".
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from bs4 import BeautifulSoup

from config import (
    ALLOW_NETWORK,
    ITAU_BBA_MUNDO_URL,
    ITAU_BBA_MACRO_VISAO_GLOBAL_DIR,
    ITAU_BBA_MACRO_VISAO_GLOBAL_LATEST_PDF,
    ITAU_BBA_MACRO_VISAO_GLOBAL_META_JSON,
    ITAU_BBA_MACRO_VISAO_GLOBAL_RESUMO_TXT,
    ITAU_BBA_MACRO_VISAO_GLOBAL_TEXTO_TXT,
)

from data_helpers import _get_with_retry

from itau_bba_cenario_brasil import (
    _clean,
    _extract_text_from_pdf_bytes,
    _extractive_summary_sectioned,
)


def _url_filename(url: str) -> str:
    try:
        return Path((url or "").split("?")[0]).name
    except Exception:
        return ""


def _is_macro_visao_pdf(url: str) -> bool:
    """Heurística: identifica PDFs do relatório Macro Visão (Mundo).

    Nota: a seção 'Macro Visão' do portal Mundo pode listar também materiais
    do tipo 'MacroInsights'. Esses PDFs continuam sendo válidos como segundo
    insumo do resumo Global quando forem os mais recentes.
    """

    fn = _url_filename(url).upper()
    if not fn:
        return False
    return ("MACRO_VISAO" in fn) or ("MACRO-VISAO" in fn)


def _parse_ddmmyyyy_prefix_from_filename(filename: str) -> Optional[Tuple[int, int, int]]:
    """Ex.: '27092024_MACRO_VISAO_...' -> (2024, 9, 27)."""
    m = re.match(r"^(\d{2})(\d{2})(\d{4})_", (filename or ""))
    if not m:
        return None
    dd, mm, yyyy = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= mm <= 12 and 1 <= dd <= 31):
        return None
    return (yyyy, mm, dd)


def carregar_itau_bba_macro_visao_global_resumo() -> str:
    p = ITAU_BBA_MACRO_VISAO_GLOBAL_RESUMO_TXT
    try:
        if not p.exists() or p.stat().st_size == 0:
            return ""
        return p.read_text(encoding="utf-8")
    except Exception:
        return ""


def _sha256_bytes(b: bytes) -> str:
    h = hashlib.sha256()
    h.update(b)
    return h.hexdigest()


def _http_get(url: str, timeout: int, headers: Optional[dict] = None) -> requests.Response:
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
        "Referer": ITAU_BBA_MUNDO_URL,
    }
    req_headers = {**default_headers, **(headers or {})}

    r = ccreq.get(url, headers=req_headers, timeout=timeout, impersonate="chrome")
    r.raise_for_status()
    return r  # type: ignore[return-value]


_MONTHS = {
    # abreviações comuns no portal
    "jan": 1,
    "fev": 2,
    "mar": 3,
    "abr": 4,
    "mai": 5,
    "jun": 6,
    "jul": 7,
    "ago": 8,
    "set": 9,
    "out": 10,
    "nov": 11,
    "dez": 12,
    # nomes completos
    "janeiro": 1,
    "fevereiro": 2,
    "março": 3,
    "marco": 3,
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


def _parse_month_year(line: str) -> Optional[Tuple[int, int]]:
    s = _clean(line).lower()
    if not s:
        return None

    # Ex.: "Maio 2025 | ..." ou "Set. 2024 | ..."
    m = re.search(r"\b([a-zçãõáéíóú\.]{3,})\s+(20\d{2})\b", s, flags=re.IGNORECASE)
    if not m:
        return None

    mon_raw = m.group(1).strip().replace(".", "")
    ano = int(m.group(2))
    mes = _MONTHS.get(mon_raw)
    if not mes:
        return None
    return (ano, mes)


def _find_macro_visao_global_entries(html: str) -> List[Dict[str, str]]:
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        soup = BeautifulSoup(html, "html.parser")

    anchor = soup.find(string=re.compile(r"\bMacro\s+Vis[aã]o\b", flags=re.IGNORECASE))
    if anchor is None:
        return []

    entries: List[Dict[str, str]] = []

    start_node = anchor.parent if getattr(anchor, "parent", None) is not None else soup
    for el in start_node.find_all_next(limit=1200):
        txt = _clean(getattr(el, "get_text", lambda **_: "")())

        # para no rodapé
        if re.search(r"\bAcompanhe\b", txt, flags=re.IGNORECASE):
            break

        # Procura título (h3) seguido de uma linha com mês/ano e link PDF.
        if el.name in {"h3", "h4"}:
            titulo = _clean(txt)
            if not titulo:
                continue

            # Evita capturar títulos de outras seções
            if re.search(r"Revis[ãa]o\s+de\s+Cen[áa]rio\s+Global", titulo, flags=re.IGNORECASE):
                continue
            if re.search(r"Indicadores\s+Macro", titulo, flags=re.IGNORECASE):
                continue
            if re.search(r"\bMacro\s+Vis[aã]o\b", titulo, flags=re.IGNORECASE):
                continue

            # Busca um parágrafo próximo com mês/ano
            periodo = ""
            ym: Optional[Tuple[int, int]] = None
            p = el.find_next("p")
            if p:
                periodo = _clean(p.get_text(" ", strip=True))
                ym = _parse_month_year(periodo)

            # Link PDF
            a = el.find_next("a", href=True)
            if not a:
                continue
            href = _clean(a.get("href"))
            if not href.lower().endswith(".pdf"):
                continue

            entries.append(
                {
                    "titulo": titulo,
                    "periodo": periodo,
                    "pdf_url": href,
                    "ym": f"{ym[0]:04d}-{ym[1]:02d}" if ym else "",
                }
            )

    # dedup por URL
    seen: set[str] = set()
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

    # Regra: pegar o item mais recente, mas evitando PDFs que não sejam do conjunto esperado.
    # No portal Mundo, podem aparecer PDFs como 'MACRO_GLOBAL_*' (ex.: releases/indicadores)
    # que não são o documento-alvo do nosso insumo 2.
    def _is_expected_second_pdf(url: str) -> bool:
        fn = _url_filename(url).upper()
        if not fn:
            return False
        return (
            ("MACROINSIGHTS" in fn)
            or ("MACRO_VISAO" in fn)
            or ("MACRO-VISAO" in fn)
        )

    expected = [e for e in entries if _is_expected_second_pdf(e.get("pdf_url", ""))]
    if expected:
        entries = expected

    def _key(e: Dict[str, str]) -> Tuple[int, int, int, str]:
        fn = _url_filename(e.get("pdf_url", ""))
        dmy = _parse_ddmmyyyy_prefix_from_filename(fn)
        if dmy:
            # ordena por data completa quando disponível
            return (dmy[0] * 10000 + dmy[1] * 100 + dmy[2], 2, 0, e.get("pdf_url", ""))

        ym = _clean(e.get("ym"))
        if re.match(r"^\d{4}-\d{2}$", ym):
            y, m = ym.split("-")
            return (int(y) * 100 + int(m), 1, 0, e.get("pdf_url", ""))

        # fallback: tenta extrair mês/ano direto do campo periodo
        yy_mm = _parse_month_year(e.get("periodo", ""))
        if yy_mm:
            return (yy_mm[0] * 100 + yy_mm[1], 1, 0, e.get("pdf_url", ""))

        # Último fallback: ainda ordena de forma determinística (não depende da ordem do HTML).
        is_macro_visao = 1 if _is_macro_visao_pdf(e.get("pdf_url", "")) else 0
        is_macroinsights = 1 if "MACROINSIGHTS" in fn.upper() else 0
        return (0, 0, is_macro_visao * 10 + is_macroinsights, e.get("pdf_url", ""))

    return sorted(entries, key=_key, reverse=True)[0]


def atualizar_itau_bba_macro_visao_global() -> Path:
    """Baixa o último PDF do Itaú BBA na seção 'Macro Visão' (Mundo) e gera resumo offline."""

    ITAU_BBA_MACRO_VISAO_GLOBAL_DIR.mkdir(parents=True, exist_ok=True)

    html = _http_get(ITAU_BBA_MUNDO_URL, timeout=30).text
    entries = _find_macro_visao_global_entries(html)
    latest = _pick_latest_entry(entries)
    if not latest:
        raise RuntimeError("Não encontrei links de PDF na seção 'Macro Visão' (Mundo) do Itaú BBA.")

    titulo = _clean(latest.get("titulo"))
    periodo = _clean(latest.get("periodo"))
    pdf_url = _clean(latest.get("pdf_url"))
    if not pdf_url:
        raise RuntimeError("Link do PDF vazio ao tentar identificar o último 'Macro Visão' (Mundo).")

    pdf_resp = _http_get(pdf_url, timeout=60, headers={"Accept": "application/pdf,*/*"})
    pdf_bytes = pdf_resp.content
    if not pdf_bytes:
        raise RuntimeError("Download do PDF retornou vazio.")

    sha = _sha256_bytes(pdf_bytes)

    pdf_name = Path(pdf_url.split("?")[0]).name or "MacroVisao_GLOBAL.pdf"
    doc_label = "MACROINSIGHTS" if "MACROINSIGHTS" in pdf_name.upper() else "MACRO VISÃO"
    pdf_versioned = ITAU_BBA_MACRO_VISAO_GLOBAL_DIR / pdf_name
    pdf_versioned.write_bytes(pdf_bytes)
    ITAU_BBA_MACRO_VISAO_GLOBAL_LATEST_PDF.write_bytes(pdf_bytes)

    text, extract_stats = _extract_text_from_pdf_bytes(pdf_bytes)

    try:
        ITAU_BBA_MACRO_VISAO_GLOBAL_TEXTO_TXT.write_text(text or "", encoding="utf-8")
    except Exception:
        pass

    bullets = _extractive_summary_sectioned(text, max_chars_total=3600, max_per_section=4)

    now = datetime.now().isoformat(timespec="seconds")
    header = [
        f"ITAÚ BBA — {doc_label} (MUNDO)",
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
    ITAU_BBA_MACRO_VISAO_GLOBAL_RESUMO_TXT.write_text(out_txt, encoding="utf-8")

    meta: Dict[str, Any] = {
        "titulo": titulo,
        "periodo": periodo,
        "pdf_url": pdf_url,
        "pdf_filename": pdf_name,
        "sha256": sha,
        "extraido_em": now,
        "source_page": ITAU_BBA_MUNDO_URL,
        "texto_chars": len(text or ""),
        "texto_lines": int((text or "").count("\n")),
        "resumo_sections": True,
        "resumo_lines": len(bullets or []),
        "extract": extract_stats,
    }

    ITAU_BBA_MACRO_VISAO_GLOBAL_META_JSON.write_text(
        __import__("json").dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return ITAU_BBA_MACRO_VISAO_GLOBAL_RESUMO_TXT
