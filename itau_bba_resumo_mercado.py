# itau_bba_resumo_mercado.py
# -*- coding: utf-8 -*-

"""Resumo de Mercado Itaú BBA (offline) — consolidado.

Combina o texto extraído de:
- Cenário Brasil
- Macro Visão

E gera um resumo extractivo em seções para o Streamlit.

Regras:
- Não faz rede.
- Não inventa números (extractivo).
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import Any, Dict, Optional, Tuple

from config import (
    ITAU_BBA_CENARIO_BR_META_JSON,
    ITAU_BBA_CENARIO_BR_TEXTO_TXT,
    ITAU_BBA_MACRO_VISAO_META_JSON,
    ITAU_BBA_MACRO_VISAO_TEXTO_TXT,
    ITAU_BBA_RESUMO_MERCADO_META_JSON,
    ITAU_BBA_RESUMO_MERCADO_TXT,
)

from itau_bba_cenario_brasil import _clean, _extractive_summary_sectioned, _strip_extractor_header


def carregar_itau_bba_resumo_mercado() -> str:
    try:
        if not ITAU_BBA_RESUMO_MERCADO_TXT.exists() or ITAU_BBA_RESUMO_MERCADO_TXT.stat().st_size == 0:
            return ""
        return ITAU_BBA_RESUMO_MERCADO_TXT.read_text(encoding="utf-8")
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


def atualizar_itau_bba_resumo_mercado() -> Optional[str]:
    """Gera o resumo consolidado a partir dos textos extraídos já persistidos.

    Retorna o texto final (ou None se não houver insumo suficiente).
    """

    t1 = _strip_extractor_header(_read_text(ITAU_BBA_CENARIO_BR_TEXTO_TXT))
    t2 = _strip_extractor_header(_read_text(ITAU_BBA_MACRO_VISAO_TEXTO_TXT))

    if not _clean(t1) and not _clean(t2):
        return None

    combined = "\n\n".join([x for x in [t1, t2] if _clean(x)]).strip()

    bullets = _extractive_summary_sectioned(combined, max_chars_total=4200, max_per_section=4)

    now = datetime.now().isoformat(timespec="seconds")
    header = [
        "ITAÚ BBA — RESUMO DE MERCADO (CONSOLIDADO)",
        f"Gerado em: {now}",
        "",
        "RESUMO (EXTRATIVO)",
        "",
    ]

    body = bullets if bullets else ["- Não foi possível extrair texto suficiente para resumir."]

    footer = [
        "",
        f"Fonte: Itaú BBA ({now[:10]})",
    ]

    out_txt = "\n".join(header + body + footer).strip() + "\n"
    ITAU_BBA_RESUMO_MERCADO_TXT.write_text(out_txt, encoding="utf-8")

    meta1 = _read_json(ITAU_BBA_CENARIO_BR_META_JSON)
    meta2 = _read_json(ITAU_BBA_MACRO_VISAO_META_JSON)

    meta_out: Dict[str, Any] = {
        "gerado_em": now,
        "inputs": {
            "cenario_brasil": {
                "ok": bool(_clean(t1)),
                "meta": meta1,
            },
            "macro_visao": {
                "ok": bool(_clean(t2)),
                "meta": meta2,
            },
        },
        "resumo_sections": True,
        "resumo_lines": len(bullets or []),
        "combined_chars": len(combined),
    }

    ITAU_BBA_RESUMO_MERCADO_META_JSON.write_text(
        json.dumps(meta_out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return out_txt
