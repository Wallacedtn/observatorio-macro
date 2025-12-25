# itau_bba_macro_visao.py
# -*- coding: utf-8 -*-

"""Itaú BBA — Macro Visão (job-only).

Objetivo:
- Baixar o último PDF da seção "Macro Visão" (site Itaú BBA).
- Extrair texto e gerar um resumo EXTRATIVO (sem inventar números).
- Persistir tudo em data/ para o runtime Streamlit ser 100% offline.

Regras:
- Rede só com TESOURO_ALLOW_NETWORK=1 (config.ALLOW_NETWORK).

Notas:
- Reusa utilitários e heurísticas do pipeline de "Cenário Brasil" para manter consistência.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import re

from bs4 import BeautifulSoup

from config import (
    ITAU_BBA_BRASIL_URL,
    ITAU_BBA_MACRO_VISAO_DIR,
    ITAU_BBA_MACRO_VISAO_LATEST_PDF,
    ITAU_BBA_MACRO_VISAO_META_JSON,
    ITAU_BBA_MACRO_VISAO_RESUMO_TXT,
    ITAU_BBA_MACRO_VISAO_TEXTO_TXT,
)

# Reuso do pipeline já testado (rede + extração + scoring + seções)
from itau_bba_cenario_brasil import (  # noqa: F401
    _http_get,
    _clean,
    _sha256_bytes,
    _extract_text_from_pdf_bytes,
    _extractive_summary_sectioned,
    _parse_periodo_to_ym,
)


def carregar_itau_bba_macro_visao_resumo() -> str:
    p = ITAU_BBA_MACRO_VISAO_RESUMO_TXT
    try:
        if not p.exists() or p.stat().st_size == 0:
            return ""
        return p.read_text(encoding="utf-8")
    except Exception:
        return ""


def _find_macro_visao_entries(html: str) -> List[Dict[str, str]]:
    """Retorna entradas encontradas na seção 'Macro Visão'."""

    soup = BeautifulSoup(html, "lxml")

    anchor = soup.find(string=re.compile(r"Macro\s+Vis[aã]o", flags=re.IGNORECASE))
    if anchor is None:
        return []

    entries: List[Dict[str, str]] = []
    start_node = anchor.parent if getattr(anchor, "parent", None) is not None else soup

    # No HTML real, os cards de Macro Visão aparecem como:
    # - <h3> Título </h3>
    # - linha: "dd/mm/aaaa | ..."
    # - link "clique aqui" -> PDF (macroattachment.../*.pdf)
    # Então: varre a seção após o anchor e captura links .pdf, atribuindo o título e a data mais próximos.
    for el in start_node.find_all_next(limit=1400):
        txt = _clean(getattr(el, "get_text", lambda **_: "")())

        # Para quando sair da seção
        if txt and re.search(r"^Hist[óo]rico\s*-\s*Macro\s+Vis[aã]o\b", txt, flags=re.IGNORECASE):
            break

        if el.name != "a" or not getattr(el, "get", None):
            continue
        href = _clean(el.get("href"))
        if not href:
            continue

        href_l = href.lower()
        if ".pdf" not in href_l:
            continue

        # tenta puxar o título do card: h3/h4 anterior mais próximo
        titulo = ""
        try:
            prev_h = el.find_previous(["h3", "h4"])
            if prev_h is not None:
                titulo = _clean(prev_h.get_text(" ", strip=True))
        except Exception:
            titulo = ""

        # tenta puxar a data dd/mm/aaaa imediatamente anterior no texto
        data_ddmmyyyy = ""
        try:
            prev_txt = el.find_previous(string=re.compile(r"\b\d{2}/\d{2}/\d{4}\b"))
            if prev_txt:
                m = re.search(r"(\d{2}/\d{2}/\d{4})", _clean(prev_txt))
                if m:
                    data_ddmmyyyy = m.group(1)
        except Exception:
            data_ddmmyyyy = ""

        # Muitas vezes o período textual não vem como 'Mês, Ano'; guardamos a data como 'periodo'
        periodo = data_ddmmyyyy

        # Heurística: manter só links que parecem ser do Macro Visão
        # (o nome do arquivo tipicamente contém 'MACRO_VISAO' mas não garantimos)
        if "macro_visao" not in href_l and "macro%20vis" not in href_l:
            # se o título parece da seção Macro Visão, aceita; caso contrário pode ser vazamento de seção anterior
            if not titulo:
                continue

        entries.append({"titulo": titulo or "Macro Visão", "periodo": periodo, "pdf_url": href})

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
        # 1) tenta dd/mm/aaaa
        p = _clean(e.get("periodo", ""))
        m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", p)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return (y * 10000 + mo * 100 + d, 0, e.get("pdf_url", ""))

        # 2) tenta 'mês, aaaa'
        ym = _parse_periodo_to_ym(p)
        if ym:
            return (ym[0] * 100 + ym[1], 0, e.get("pdf_url", ""))

        return (0, 0, e.get("pdf_url", ""))

    return sorted(entries, key=_key, reverse=True)[0]


def atualizar_itau_bba_macro_visao() -> Path:
    """Baixa o último PDF do Itaú BBA (Macro Visão) e gera resumo offline."""

    ITAU_BBA_MACRO_VISAO_DIR.mkdir(parents=True, exist_ok=True)

    html = _http_get(ITAU_BBA_BRASIL_URL, timeout=30).text
    entries = _find_macro_visao_entries(html)
    latest = _pick_latest_entry(entries)
    if not latest:
        raise RuntimeError("Não encontrei links de PDF na seção 'Macro Visão' do Itaú BBA.")

    titulo = _clean(latest.get("titulo"))
    periodo = _clean(latest.get("periodo"))
    pdf_url = _clean(latest.get("pdf_url"))
    if not pdf_url:
        raise RuntimeError("Link do PDF vazio ao tentar identificar o último 'Macro Visão'.")

    pdf_resp = _http_get(pdf_url, timeout=60, headers={"Accept": "application/pdf,*/*"})
    pdf_bytes = pdf_resp.content
    if not pdf_bytes:
        raise RuntimeError("Download do PDF retornou vazio.")

    sha = _sha256_bytes(pdf_bytes)

    pdf_name = Path(pdf_url.split("?")[0]).name or "MacroVisao_BRASIL.pdf"
    pdf_versioned = ITAU_BBA_MACRO_VISAO_DIR / pdf_name
    pdf_versioned.write_bytes(pdf_bytes)

    ITAU_BBA_MACRO_VISAO_LATEST_PDF.write_bytes(pdf_bytes)

    text, extract_stats = _extract_text_from_pdf_bytes(pdf_bytes)

    try:
        ITAU_BBA_MACRO_VISAO_TEXTO_TXT.write_text(text or "", encoding="utf-8")
    except Exception:
        pass

    bullets = _extractive_summary_sectioned(text, max_chars_total=3600, max_per_section=4)

    now = datetime.now().isoformat(timespec="seconds")
    header = [
        "ITAÚ BBA — MACRO VISÃO",
        f"Referência: {titulo}" + (f" ({periodo})" if periodo else ""),
        f"Extraído em: {now}",
        "",
    ]

    if bullets:
        body = ["RESUMO (EXTRATIVO)", "", *bullets, ""]
    else:
        body = ["RESUMO (EXTRATIVO)", "- Não foi possível extrair texto suficiente do PDF para resumir.", ""]

    footer = [f"Fonte (download): Itaú BBA ({now[:10]})"]

    out_txt = "\n".join(header + body + footer).strip() + "\n"
    ITAU_BBA_MACRO_VISAO_RESUMO_TXT.write_text(out_txt, encoding="utf-8")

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

    ITAU_BBA_MACRO_VISAO_META_JSON.write_text(
        __import__("json").dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return ITAU_BBA_MACRO_VISAO_RESUMO_TXT
