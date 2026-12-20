"""Rodada 2 profunda: 4 abas, Fisher, forwards, Tesouro, cortes de blog."""
import json
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from paineis_rodada2 import (
    cdb_pct_cdi_to_match_lci,
    cdi_accumulated_12m,
    fisher_breakeven,
    forward_rate,
    interpolate_rate,
    ir_aliquota,
    real_rate_fisher,
    slope_bp,
    stabilizing_primary_pct_pib,
    tesouro_carry_12m,
    tesouro_duration_years,
    tesouro_last_day,
)

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "indicadores_macro_br.py").read_text(encoding="utf-8")
HOME = (ROOT / "home_dashboard.py").read_text(encoding="utf-8")


def test_navegacao_4_abas_sem_subabas_brasil():
    assert '["Hoje", "Brasil", "Alocação", "Dados & Fontes"]' in APP
    assert '"Mercados", "Atividade", "Crédito", "Expectativas"' not in APP
    assert "brasil_navigation" not in APP
    assert "daily_brasil" not in HOME  # botões duplicados da home cortados
    assert "Histórico — IPCA 12m" in HOME and "expanded=False" in HOME


def test_breakeven_fisher_valor_conhecido_e_vertice_curto():
    # pré 13,9782 / real 7,4116 (5a ANBIMA 18/12/2026): Fisher, não subtração
    value = fisher_breakeven(13.9782, 7.4116, 1260)
    assert value == pytest.approx(((1.139782 / 1.074116) - 1) * 100)
    assert value == pytest.approx(6.11, abs=0.01)
    assert abs(value - (13.9782 - 7.4116)) > 0.4  # subtração erraria ~46 bp
    assert fisher_breakeven(13.5598, 3.5775, 126) is None  # real curto anômalo
    assert fisher_breakeven(None, 7.0, 1260) is None


def test_inclinacao_forward_e_interpolacao():
    assert slope_bp(13.9782, 13.4578) == pytest.approx(52.04)
    fwd = forward_rate(13.4578, 1, 13.5114, 2)
    assert fwd == pytest.approx(((1.135114 ** 2) / 1.134578 - 1) * 100)
    assert forward_rate(13.0, 2, 13.0, 2) is None
    vertices = [(1, 13.45), (2, 13.51), (5, 13.97)]
    assert interpolate_rate(vertices, 3) == pytest.approx(13.51 + (13.97 - 13.51) / 3)
    assert interpolate_rate(vertices, 10) is None  # sem extrapolação
    assert interpolate_rate(vertices, 0.5) is None


def test_juro_real_ex_ante_ex_post_fisher():
    assert real_rate_fisher(13.75, 5.0) == pytest.approx(((1.1375 / 1.05) - 1) * 100)
    assert real_rate_fisher(13.75, None) is None


def test_cdi_12m_exige_cobertura():
    dates = pd.bdate_range("2025-12-01", periods=270)
    frame = pd.DataFrame({"data": dates, "valor": [0.05] * 270})
    result = cdi_accumulated_12m(frame)
    assert result["valor"] == pytest.approx(((1.0005 ** result["dias"]) - 1) * 100)
    assert cdi_accumulated_12m(frame.tail(60)) is None


def test_tesouro_ultimo_dia_e_carry(tmp_path):
    path = tmp_path / "tesouro.csv"
    pd.DataFrame({
        "Tipo Titulo": ["Tesouro Prefixado", "Tesouro IPCA+", "Tesouro Selic", "Tesouro Prefixado"],
        "Data Vencimento": ["01/01/2030", "15/08/2030", "01/03/2029", "01/01/2020"],
        "Data Base": ["18/12/2026", "18/12/2026", "18/12/2026", "17/12/2026"],
        "Taxa Compra Manha": [13.5, 7.4, 0.05, 10.0],
    }).to_csv(path, index=False)
    last = tesouro_last_day(path)
    assert len(last) == 3
    assert set(last["Data Base"].dt.strftime("%Y-%m-%d")) == {"2026-12-18"}
    assert tesouro_last_day(tmp_path / "ausente.csv").empty
    assert tesouro_carry_12m("pre", 13.5) == pytest.approx(13.5)
    assert tesouro_carry_12m("pos", 0.05, selic_focus_pct=13.0) == pytest.approx(
        ((1.13 * 1.0005) - 1) * 100)
    assert tesouro_carry_12m("ipca", 7.4, ipca_focus_pct=5.4) == pytest.approx(
        ((1.054 * 1.074) - 1) * 100)
    assert tesouro_carry_12m("igpm", 7.0, ipca_focus_pct=5.4) is None
    assert tesouro_duration_years("Tesouro Prefixado", 4.0, 13.5) == pytest.approx(4 / 1.135)
    assert tesouro_duration_years("Tesouro Prefixado com Juros Semestrais", 4.0, 13.5) is None
    assert tesouro_duration_years("Tesouro Selic", 2.0, 0.05) is None


def test_equivalencia_cdi_liquido_ir():
    assert ir_aliquota(180) == 22.5 and ir_aliquota(181) == 20.0
    assert ir_aliquota(720) == 17.5 and ir_aliquota(721) == 15.0
    assert cdb_pct_cdi_to_match_lci(100, 721) == pytest.approx(100 / 0.85)


def test_primario_estabilizador_modelo_simples():
    # d=80, r=13, g=8: pb* = 80*(0,05)/1,08
    assert stabilizing_primary_pct_pib(80, 13, 8) == pytest.approx(80 * 0.05 / 1.08)
    assert stabilizing_primary_pct_pib(None, 13, 8) is None


def test_textos_blog_cortados_amostra():
    for phrase in ("Tendências que importam", "Como a atividade entra na alocação",
                   "Como o crédito entra na alocação", "Como as expectativas entram na alocação",
                   "Entenda os indicadores", "Crescimento perde força em 2027",
                   "Abrir painel técnico", "Abrir comparação técnica",
                   "investment-axis-grid", "curadoria automática"):
        assert phrase not in APP and phrase not in HOME, phrase
    assert "growth_title" in APP  # título dinâmico com magnitude


def test_disclaimers_nao_duplicados_amostra():
    assert APP.count("sem recomendação de investimento") == 2  # rodapé + resumo p/ cliente
    assert HOME.count("sem recomendação") == 0
    assert HOME.count("curadoria por regras") == 1
    assert APP.count("bases aptas") == 1  # só cabeçalho


def _approved_payload(tmp_path):
    payload = json.loads((ROOT / "data" / "status_painel.json").read_text(encoding="utf-8"))
    payload["gerado_em"] = pd.Timestamp.now(tz="America/Sao_Paulo").isoformat()
    for fonte in payload["fontes"]:
        fonte["estado"] = "ok"
        fonte["referencia"] = pd.Timestamp.now().strftime("%Y-%m-%d")
    path = tmp_path / "status.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


@pytest.mark.parametrize("page,markers", [
    ("Hoje", ["Regime", "Breakeven 5a (Fisher)", "mais assertivas", "Notícias — últimos 7 dias", "Preços e juros", "Fiscal, crédito e externo"]),
    ("Brasil", ["Termômetro Macro — Brasil", "Inclinação e forwards", "Focus × curva",
                "DISPERSÃO MENSAL", "Primário estabilizador", "Régua do juro real",
                "Inflação subjacente — núcleos e difusão", "coleta nova no job"]),
    ("Alocação", ["REGIME", "Preço de referência", "RISCOS MONITORADOS", "TESOURO DIRETO",
                  "Equivalência %CDI", "Conversa pronta para o cliente", "Tradução por perfil",
                  "Retornos acumulados em 12 meses", "Quanto rende em 12 meses"]),
    ("Dados & Fontes", ["Auditoria das bases", "Cadência"]),
])
def test_apptest_4_telas_auditoria_aprovada(tmp_path, page, markers):
    path = _approved_payload(tmp_path)
    code = (f"import indicadores_macro_br as app\nfrom pathlib import Path\n"
            f"app.DATA_STATUS_JSON = Path({str(path)!r})\napp.main()")
    at = AppTest.from_string(code, default_timeout=60)
    at.session_state["primary_navigation"] = page
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    text = " ".join(str(m.value) for m in at.markdown)
    for marker in markers:
        assert marker in text, (page, marker)


def test_resumo_cliente_copiavel_com_fonte_e_data():
    import indicadores_macro_br as app
    data = {"selic": {"valor": 13.75}, "ipca": {"acum_12m": 4.82},
            "ibc": {"mm_pct": 0.12}, "divida": {"d12_pp": 5.4},
            "credito": {"juros_total": {"valor": 32.9},
                        "inadimplencia_total": {"valor": 5.1}}}
    text = app.build_client_summary(data)
    assert "Regime:" in text and "Selic 13,75%" in text
    assert "Fontes: BCB" in text and "sem recomendação" in text
