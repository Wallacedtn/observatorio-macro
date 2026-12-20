"""Responsivo do design system único (unificação 2026-12-20).

Substitui as asserções do tema legado (cards executivos, agenda em cards,
calc em rem) pelo comportamento atual: nav que quebra sem rolagem
horizontal, tiles 6→3→2, alvo de toque ≥44px e topbar enxuta no compacto.
"""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_navegacao_responsiva_nao_depende_de_rolagem_horizontal():
    css = (ROOT / "css" / "theme_ion.css").read_text(encoding="utf-8")

    tablet = css.split("@media (max-width: 1200px)", 1)[1]
    mobile = css.split("@media (max-width: 720px)", 1)[1]

    assert "flex-wrap: wrap" in tablet
    assert "overflow-x: visible" in tablet
    assert "calc(50% - 4px)" in tablet  # nav 2×2 no tablet/mobile
    assert ".term-tiles { grid-template-columns: repeat(3, minmax(0, 1fr)); }" in tablet
    assert ".term-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }" in mobile
    assert "min-height: 44px" in mobile
    assert "white-space: normal" in mobile


def test_layout_tem_breakpoint_para_celulares_compactos():
    css = (ROOT / "css" / "theme_ion.css").read_text(encoding="utf-8")

    compact = css.split("@media (max-width: 480px)", 1)[1]

    assert ".topbar-meta { display: none; }" in compact
    assert ".block-container { padding: 8px 12px 32px; }" in compact
