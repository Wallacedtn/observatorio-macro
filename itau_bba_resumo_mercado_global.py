# itau_bba_resumo_mercado_global.py
# -*- coding: utf-8 -*-

"""Resumo de Mercado Global Itaú BBA (offline) — consolidado.

Combina o texto extraído de:
- Revisão de Cenário Global
- Macro Visão (Mundo)

E gera um resumo extractivo em seções para o Streamlit.

Regras:
- Não faz rede.
- Não inventa números (extractivo).
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import Any, Dict, Optional

from config import (
    ITAU_BBA_CENARIO_GLOBAL_META_JSON,
    ITAU_BBA_CENARIO_GLOBAL_TEXTO_TXT,
    ITAU_BBA_MACRO_VISAO_GLOBAL_META_JSON,
    ITAU_BBA_MACRO_VISAO_GLOBAL_TEXTO_TXT,
    ITAU_BBA_RESUMO_MERCADO_GLOBAL_META_JSON,
    ITAU_BBA_RESUMO_MERCADO_GLOBAL_TXT,
)

from itau_bba_cenario_brasil import (
    _clean,
    _extractive_summary_sectioned,
    _strip_extractor_header,
    _split_sentences_pt,
    _score_sentence,
    _is_noisy_sentence,
    _is_boilerplate_sentence,
)


def _extractive_highlights(text: str, max_items: int = 6, max_chars: int = 900) -> list[str]:
    base = _strip_extractor_header(text)
    sents = _split_sentences_pt(base)
    if not sents:
        return []

    scored: list[tuple[int, str]] = []
    for s in sents:
        ss = _clean(s)
        if not ss:
            continue
        if _is_noisy_sentence(ss) or _is_boilerplate_sentence(ss):
            continue
        sc = _score_sentence(ss)
        if sc <= 0:
            continue
        if len(ss) > 420:
            continue
        scored.append((sc, ss))

    scored.sort(key=lambda x: x[0], reverse=True)

    out: list[str] = []
    seen: set[str] = set()
    total = 0
    for sc, s in scored:
        key = " ".join(_clean(s).lower().split())[:180]
        if not key or key in seen:
            continue
        seen.add(key)

        line = f"- {s}"
        if total + len(line) + 1 > max_chars:
            break
        out.append(line)
        total += len(line) + 1
        if len(out) >= max_items:
            break

    return out


def carregar_itau_bba_resumo_mercado_global() -> str:
    try:
        if not ITAU_BBA_RESUMO_MERCADO_GLOBAL_TXT.exists() or ITAU_BBA_RESUMO_MERCADO_GLOBAL_TXT.stat().st_size == 0:
            return ""
        return ITAU_BBA_RESUMO_MERCADO_GLOBAL_TXT.read_text(encoding="utf-8")
    except Exception:
        return ""


def _read_json(path) -> Dict[str, Any]:
    try:
        if path.exists() and path.stat().st_size > 0:
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {}


def _read_text(path) -> str:
    try:
        if path.exists() and path.stat().st_size > 0:
            return path.read_text(encoding="utf-8")
    except Exception:
        return ""
    return ""


def atualizar_itau_bba_resumo_mercado_global() -> Optional[str]:
    """Gera o resumo consolidado global a partir dos textos extraídos já persistidos."""

    t1 = _strip_extractor_header(_read_text(ITAU_BBA_CENARIO_GLOBAL_TEXTO_TXT))
    t2 = _strip_extractor_header(_read_text(ITAU_BBA_MACRO_VISAO_GLOBAL_TEXTO_TXT))

    if not _clean(t1) and not _clean(t2):
        return None

    combined = "\n\n".join([x for x in [t1, t2] if _clean(x)]).strip()


    # Seções regionais fixas para o resumo global
    regioes = [
        ("Estados Unidos", [
            "estados unidos", "eua", "fed", "federal reserve", "treasury", "dólar", "dolar", "yield", "powell", "us "
        ]),
        ("Europa", [
            "europa", "euro", "bce", "ecb", "alemanh", "fran", "zona do euro", "reino unido", "inglaterra", "ital", "espanha", "europeu"
        ]),
        ("China", [
            "china", "pequim", "yuan", "xi jinping", "shanghai", "shenzen"
        ]),
        ("América Latina", [
            "américa latina", "america latina", "latam", "méxic", "mexic", "brasil", "chile", "colômbia", "colombia", "peru", "argentin", "latino-american", "latino american"
        ]),
    ]
    highlights = _extractive_highlights(combined, max_items=6, max_chars=900)
    bullets = _extractive_summary_sectioned(combined, max_chars_total=4200, max_per_section=4, custom_sections=regioes)

    # Remove a seção "Outros" (tende a puxar trechos menos úteis/fora de contexto).
    def _drop_section(lines: list[str], title: str) -> list[str]:
        if not lines:
            return []
        out: list[str] = []
        skip = False
        heading = f"### {title}".strip()
        for ln in lines:
            s = (ln or "").strip()
            if s == heading:
                skip = True
                continue
            if skip:
                if s.startswith("### "):
                    skip = False
                    out.append(ln)
                continue
            out.append(ln)

        while out and not _clean(out[-1]):
            out.pop()
        return out

    bullets = _drop_section(bullets or [], "Outros")

    # Evita repetição: se uma frase já foi escolhida como destaque, não repete nas seções.
    def _norm_key(s: str) -> str:
        return " ".join(_clean(s).lower().split())[:180]

    highlight_keys: set[str] = set()
    for ln in highlights or []:
        s = (ln or "").strip()
        if s.startswith("- "):
            s = s[2:].strip()
        k = _norm_key(s)
        if k:
            highlight_keys.add(k)

    if highlight_keys and bullets:
        deduped: list[str] = []
        for ln in bullets:
            s = (ln or "").strip()
            if s.startswith("- "):
                k = _norm_key(s[2:].strip())
                if k and k in highlight_keys:
                    continue
            deduped.append(ln)
        bullets = deduped

    # Remove headings que ficaram sem bullets após o dedupe.
    def _drop_empty_sections(lines: list[str]) -> list[str]:
        if not lines:
            return []

        out: list[str] = []
        current_heading: Optional[str] = None
        current_block: list[str] = []
        current_has_bullet = False

        def _flush() -> None:
            nonlocal current_heading, current_block, current_has_bullet
            if current_heading is None:
                out.extend(current_block)
            else:
                if current_has_bullet:
                    out.append(current_heading)
                    out.extend(current_block)
            current_heading = None
            current_block = []
            current_has_bullet = False

        for ln in lines:
            s = (ln or "").strip()
            if s.startswith("### "):
                _flush()
                current_heading = s
                current_block = []
                current_has_bullet = False
                continue

            if current_heading is None:
                out.append(ln)
                continue

            if s.startswith("- "):
                current_has_bullet = True
            current_block.append(ln)

        _flush()

        while out and not _clean(out[-1]):
            out.pop()
        return out

    bullets = _drop_empty_sections(bullets or [])

    now = datetime.now().isoformat(timespec="seconds")

    body: list[str] = []
    if highlights:
        body.extend(["### Destaques", *highlights, ""])
    body.extend(bullets if bullets else ["- Não foi possível extrair texto suficiente para resumir."])

    meta2 = _read_json(ITAU_BBA_MACRO_VISAO_GLOBAL_META_JSON)
    fn2 = str(meta2.get("pdf_filename") or "")
    doc2 = "MacroInsights" if "macroinsights" in fn2.lower() else "Macro Visão"

    footer = [
        "",
        f"Fonte: Itaú BBA — relatórios 'Revisão de Cenário Global' e '{doc2}'",
    ]

    out_txt = "\n".join(body + footer).strip() + "\n"
    ITAU_BBA_RESUMO_MERCADO_GLOBAL_TXT.write_text(out_txt, encoding="utf-8")

    meta1 = _read_json(ITAU_BBA_CENARIO_GLOBAL_META_JSON)
    meta2 = meta2

    meta_out: Dict[str, Any] = {
        "gerado_em": now,
        "inputs": {
            "cenario_global": {"ok": bool(_clean(t1)), "meta": meta1},
            "macro_visao_global": {"ok": bool(_clean(t2)), "meta": meta2},
        },
        "resumo_sections": True,
        "resumo_lines": len(bullets or []),
        "highlights_lines": len(highlights or []),
        "combined_chars": len(combined),
    }

    ITAU_BBA_RESUMO_MERCADO_GLOBAL_META_JSON.write_text(
        json.dumps(meta_out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return out_txt
