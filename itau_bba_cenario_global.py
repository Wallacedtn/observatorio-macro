# itau_bba_cenario_global.py
# -*- coding: utf-8 -*-

"""Itaú BBA — Revisão de Cenário Global (Mundo) — PDF + resumo offline.

Offline-first:
- Runtime (Streamlit) lê apenas arquivos em data/.
- Rede só com TESOURO_ALLOW_NETWORK=1 (config.ALLOW_NETWORK).

Este módulo baixa o último PDF da seção "Revisão de Cenário Global" em:
https://www.itau.com.br/itaubba-pt/analises-economicas/mundo

E persiste:
- PDF latest
- texto extraído
- resumo extractivo (seções)
- meta JSON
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
    ITAU_BBA_CENARIO_GLOBAL_DIR,
    ITAU_BBA_CENARIO_GLOBAL_LATEST_PDF,
    ITAU_BBA_CENARIO_GLOBAL_META_JSON,
    ITAU_BBA_CENARIO_GLOBAL_RESUMO_TXT,
    ITAU_BBA_CENARIO_GLOBAL_TEXTO_TXT,
)

from data_helpers import _get_with_retry

from itau_bba_cenario_brasil import (
    _clean,
    _extract_text_from_pdf_bytes,
    _extractive_summary_sectioned,
    _parse_periodo_to_ym,
)


def carregar_itau_bba_cenario_global_resumo() -> str:
    p = ITAU_BBA_CENARIO_GLOBAL_RESUMO_TXT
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
    """GET com fallback (403) e gate de rede."""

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

    # fallback: curl_cffi com impersonate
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


def _find_cenario_global_entries(html: str) -> List[Dict[str, str]]:
    """Retorna entradas encontradas na seção 'Revisão de Cenário Global'."""


    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        soup = BeautifulSoup(html, "html.parser")

    anchor = soup.find(string=re.compile(r"Revis[ãa]o\s+de\s+Cen[áa]rio\s+Global", flags=re.IGNORECASE))
    if anchor is None:
        return []

    entries: List[Dict[str, str]] = []

    start_node = anchor.parent if getattr(anchor, "parent", None) is not None else soup
    for el in start_node.find_all_next(limit=800):
        txt = _clean(getattr(el, "get_text", lambda **_: "")())

        # para quando entrar em outra seção relevante
        if re.search(r"\bIndicadores\s+Macro\b", txt, flags=re.IGNORECASE):
            break
        if re.search(r"\bMacro\s+Vis[aã]o\b", txt, flags=re.IGNORECASE):
            break

        # Ex.: "Cenário | Dezembro, 2025"
        if el.name in {"h3", "h4", "p", "strong"} and re.search(r"^Cen[áa]rio\s*\|", txt, flags=re.IGNORECASE):
            titulo = txt
            a = el.find_next("a", href=True)
            if not a:
                continue
            href = _clean(a.get("href"))
            if not href.lower().endswith(".pdf"):
                continue

            periodo = ""
            m = re.search(r"\|\s*(.+)$", titulo)
            if m:
                periodo = _clean(m.group(1))

            entries.append({"titulo": titulo, "periodo": periodo, "pdf_url": href})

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

    def _key(e: Dict[str, str]) -> Tuple[int, int, str]:
        ym = _parse_periodo_to_ym(e.get("periodo", ""))
        if ym:
            return (ym[0], ym[1], e.get("pdf_url", ""))
        return (0, 0, e.get("pdf_url", ""))

    return sorted(entries, key=_key, reverse=True)[0]


def atualizar_itau_bba_cenario_global() -> Path:
    """Baixa o último PDF do Itaú BBA (Revisão de Cenário Global) e gera resumo offline."""

    ITAU_BBA_CENARIO_GLOBAL_DIR.mkdir(parents=True, exist_ok=True)

    html = _http_get(ITAU_BBA_MUNDO_URL, timeout=30).text
    entries = _find_cenario_global_entries(html)
    latest = _pick_latest_entry(entries)
    if not latest:
        raise RuntimeError("Não encontrei links de PDF na seção 'Revisão de Cenário Global' do Itaú BBA.")

    titulo = _clean(latest.get("titulo"))
    periodo = _clean(latest.get("periodo"))
    pdf_url = _clean(latest.get("pdf_url"))
    if not pdf_url:
        raise RuntimeError("Link do PDF vazio ao tentar identificar o último 'Cenário Global'.")

    pdf_resp = _http_get(pdf_url, timeout=60, headers={"Accept": "application/pdf,*/*"})
    pdf_bytes = pdf_resp.content
    if not pdf_bytes:
        raise RuntimeError("Download do PDF retornou vazio.")

    sha = _sha256_bytes(pdf_bytes)

    pdf_name = Path(pdf_url.split("?")[0]).name or "CenarioMacro_GLOBAL.pdf"
    pdf_versioned = ITAU_BBA_CENARIO_GLOBAL_DIR / pdf_name
    pdf_versioned.write_bytes(pdf_bytes)
    ITAU_BBA_CENARIO_GLOBAL_LATEST_PDF.write_bytes(pdf_bytes)

    text, extract_stats = _extract_text_from_pdf_bytes(pdf_bytes)

    try:
        ITAU_BBA_CENARIO_GLOBAL_TEXTO_TXT.write_text(text or "", encoding="utf-8")
    except Exception:
        pass

    bullets = _extractive_summary_sectioned(text, max_chars_total=3600, max_per_section=4)

    now = datetime.now().isoformat(timespec="seconds")
    header = [
        "ITAÚ BBA — REVISÃO DE CENÁRIO GLOBAL",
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
    ITAU_BBA_CENARIO_GLOBAL_RESUMO_TXT.write_text(out_txt, encoding="utf-8")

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

    ITAU_BBA_CENARIO_GLOBAL_META_JSON.write_text(
        __import__("json").dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return ITAU_BBA_CENARIO_GLOBAL_RESUMO_TXT
