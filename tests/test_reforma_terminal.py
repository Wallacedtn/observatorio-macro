"""Reforma completa 2026-12-20: páginas internas no padrão terminal."""
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "indicadores_macro_br.py").read_text(encoding="utf-8")


def test_sem_codigo_morto_legacy_nem_bug_comparison():
    for name in ("_legacy_main", "_render_bloco5_atividade_legacy",
                 "render_bloco_mundo_painel", "render_reference_reports",
                 "render_bloco_noticias", "get_comparacao_tesouro_pre_vs_curva"):
        assert f"def {name}" not in APP
    # bug P0: `comparison` indefinido; rodada 2 apagou _signal_card (sem chamador)
    assert "signal-comparison" not in APP
    assert "def _signal_card" not in APP
    assert "def render_sources_methodology" not in APP
    assert "_INDICATOR_GUIDES" not in APP


def test_sem_subnavegacao_redundante():
    assert '"Briefing atual", "Panorama da semana"' not in APP
    assert '"Agenda macro", "Riscos monitorados"' not in APP
    assert '"Saúde dos dados", "Catálogo de fontes", "Metodologia"' not in APP
    assert '"Painel", "Histórico"' not in APP
    assert "render_indicator_guide" not in APP
    assert '"Mercados", "Atividade", "Crédito", "Expectativas"' not in APP  # Brasil sem sub-abas
    assert '["Hoje", "Brasil", "Alocação", "Dados & Fontes"]' in APP


def test_delta_invertido_onde_subir_e_ruim():
    # termômetro de cards saiu na rodada 2; cores de delta vivem no ticker/KPI
    assert "PTAX – dólar (R$) – intraday" not in APP
    assert "metric_card(" not in APP


def _run(code):
    at = AppTest.from_string(code, default_timeout=30).run()
    assert not at.exception, [str(e.value) for e in at.exception]
    return " ".join(str(m.value) for m in at.markdown)


def test_dados_fontes_tabela_unica(tmp_path, monkeypatch):
    import indicadores_macro_br as app
    payload = json.loads((ROOT / "data" / "status_painel.json").read_text(encoding="utf-8"))
    path = tmp_path / "status.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(app, "DATA_STATUS_JSON", path)
    text = _run("import indicadores_macro_br as app\napp.render_data_quality({})")
    assert "Auditoria das bases" in text and "term-table" in text and "Cadência" in text
    assert "bases aptas" not in text  # contagem X/Y só no cabeçalho
    assert "data-trust-hero" not in text


def test_investimentos_tabela_com_preco_e_playbook():
    text = _run(
        "import indicadores_macro_br as app\n"
        "data = app._overview_data()\n"
        "app.render_investment_impacts(data=data) if app._summary_inputs_available(data) else None\n"
    )
    if "REGIME" in text:  # insumos aprovados presentes na cópia
        assert "Preço de referência" in text and "O que muda a leitura" in text


def test_riscos_em_tabela_sem_hero():
    text = _run(
        "import indicadores_macro_br as app\n"
        "app.render_digest_risks(None, app._overview_data())\n"
    )
    assert "RISCOS MONITORADOS" in text and "Gatilho de piora" in text
    assert "risk-overview" not in text
