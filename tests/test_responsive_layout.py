from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_navegacao_responsiva_nao_depende_de_rolagem_horizontal():
    css = (ROOT / "css" / "theme_ion.css").read_text(encoding="utf-8")

    tablet = css.split("@media (max-width: 1200px)", 1)[1]
    mobile = css.split("@media (max-width: 720px)", 1)[1]

    assert "flex-wrap: wrap" in tablet
    assert "overflow-x: visible" in tablet
    assert "calc(33.333% - .35rem)" in tablet
    assert "calc(50% - .35rem)" in tablet
    assert "min-height: 44px" in mobile
    assert "white-space: normal" in mobile
    assert ".executive-decision-grid { grid-template-columns: 1fr; }" in tablet


def test_layout_tem_breakpoint_para_celulares_compactos():
    css = (ROOT / "css" / "theme_ion.css").read_text(encoding="utf-8")

    compact = css.split("@media (max-width: 480px)", 1)[1]

    assert ".topbar-meta { display: none; }" in compact
    assert ".agenda-priority-card { grid-template-columns: 1fr; }" in compact
    assert ".block-container { padding: .5rem .75rem 2rem !important; }" in compact
