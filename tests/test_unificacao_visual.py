"""Unificação visual: sistema único, home enxuta, nada some do site."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "css" / "theme_ion.css").read_text(encoding="utf-8")
HOME = (ROOT / "home_dashboard.py").read_text(encoding="utf-8")
APP = (ROOT / "indicadores_macro_br.py").read_text(encoding="utf-8")


def test_css_sistema_unico_escala_e_paleta():
    sizes = set(re.findall(r"font-size: (\d+)px", CSS))
    assert sizes == {"11", "12", "13", "15", "20"}  # 5 tamanhos, era 45
    assert len(CSS.splitlines()) <= 400  # era 1.215 linhas / 264 classes
    for legacy in ("#a985ff", "#7c9cff", "#66e3d4", "#ff718b", "#4adfa1",
                   "agenda-row", "term-kpi", "section-intro", "radial-gradient"):
        assert legacy not in CSS, legacy
    # cor com significado único
    assert "--amber: #e8a33d" in CSS and "--warn: #e8c33d" in CSS
    assert ".term-absence { color: var(--warn)" in CSS  # ausência = amarelo


def test_codigo_morto_removido_sem_chamador():
    assert not (ROOT / "ui_components.py").exists()
    assert not (ROOT / "theme.py").exists()
    assert "kpi_cards" not in (ROOT / "terminal_shell.py").read_text(encoding="utf-8")
    assert "_changes_panel" not in HOME and "_matrix_panel" not in HOME
    assert "_injetar_estilo_graficos_globais" not in APP


def test_home_hierarquia_veredito_primeiro_e_movimentos():
    render = HOME[HOME.index("def render_dashboard("):]
    order = [render.index(name) for name in (
        "_regime_strip(", "_opening_panel(", "_global_panel(",
        "_indicator_tiles(", "_curve_panel(", "_conversation_panel(",
        "_news_panel(")]
    assert order == sorted(order)  # veredito na primeira dobra
    # movidos, não apagados: funções vivem e são chamadas nas outras abas
    for moved in ("_real_rate_panel(BASE_DIR", "_nucleos_externo_panel(BASE_DIR",
                  "_profile_panel(overview)"):
        assert moved in APP, moved
    assert "render_full_agenda" not in APP.split("elif primary_page == \"Alocação\"")[1].split("else:")[0]
    assert "Agenda completa — próximos 30 dias" in HOME


def test_agenda_d_mais_e_tesouro_resumo_expander():
    import indicadores_macro_br as app
    assert app._agenda_d_label(0) == "hoje"
    assert app._agenda_d_label(1) == "amanhã"
    assert app._agenda_d_label(18) == "D+18"
    assert "Todos os títulos do Tesouro Direto" in APP
    assert "summary_idx" in APP  # resumo por família + completo no expander


def test_graficos_sem_fundo_branco():
    # todo altair_chart do app/home usa theme=None (tema único)
    for source in (HOME, APP):
        assert source.count("st.altair_chart(") == len(re.findall(r"theme=None[,)]", source))
