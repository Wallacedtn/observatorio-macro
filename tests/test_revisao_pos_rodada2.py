"""Revisão pós-rodada 2: quadradinhos restaurados e defeitos corrigidos."""
from pathlib import Path

import pandas as pd

import terminal_shell as term

ROOT = Path(__file__).resolve().parents[1]
HOME = (ROOT / "home_dashboard.py").read_text(encoding="utf-8")
APP = (ROOT / "indicadores_macro_br.py").read_text(encoding="utf-8")


def test_fmt_br_sem_zero_assinado():
    assert term.fmt_br(-0.001, 2, "%", signed=True) == "0,00%"
    assert term.fmt_br(0.0, 2, "", signed=True) == "0,00"
    assert term.fmt_br(-0.01, 2, "", signed=True) == "-0,01"


def test_focus_revisao_dois_anos_e_cor_por_indicador():
    focus = term.focus_rows(ROOT)
    assert focus is not None
    by_label = {row["label"]: row for row in focus["rows"]}
    assert by_label["PIB Total (%)"]["up_is_bad"] is False
    assert by_label["IPCA (%)"]["up_is_bad"] is True
    # revisão do ano seguinte existe (era a notícia escondida: PIB 2027)
    assert by_label["PIB Total (%)"]["revision_next"] is not None
    # janela única de 28 dias, igual ao focus_summary de Brasil
    from expectativas_focus import focus_summary
    raw = pd.read_csv(ROOT / "data/expectativas/focus_expectativas_anuais.csv")
    brasil = focus_summary(raw, "IPCA", focus["current_year"])
    assert by_label["IPCA (%)"]["revision"] == brasil["delta_4s"]


def test_focus_ipca_mes_corrente_primeiro():
    extra = term.focus_extra(ROOT)
    if extra["ipca_next_month"] is not None:
        assert extra["ipca_next_month"]["periodo"] == pd.Timestamp.now().to_period("M")


def test_grade_quadradinhos_identidade_fixa():
    assert "_indicator_tiles" in HOME
    for group in ("Preços e juros", "Mercado", "Atividade e trabalho",
                  "Fiscal, crédito e externo"):
        assert group in HOME
    assert "fora da leitura aprovada" in HOME  # ausência no tile, sem substituição
    assert "kpi_cards" not in HOME  # grade instável de 6 KPIs saiu da home


def test_agenda_cronologica_e_noticias_sem_template():
    assert 'sort_values(["_dias", "_score"]' in APP
    assert "real_items" in HOME and "Sem notícias do Brasil" in HOME


def test_restaurados_retornos_e_simulador():
    assert "render_returns_12m" in APP and "render_amount_simulator" in APP
    assert "Retornos acumulados em 12 meses" in APP
    assert "Quanto rende em 12 meses" in APP


def test_agenda_dado_brasileiro_so_em_evento_do_brasil():
    # defeito real: "PIB (Eurostat)" exibia PIB/Focus do Brasil
    assert "region: str" in APP and "is_br and" in APP
    assert 'event + " brasil"' not in APP
    assert APP.count('_agenda_anterior_consenso(event, row.get("data_fim"), overview, region=') == 2


def test_carry_tesouro_sem_ficcao_12m():
    from paineis_rodada2 import tesouro_carry_12m
    assert tesouro_carry_12m("pre", 13.5, prazo_anos=14 / 365) is None
    assert tesouro_carry_12m("pre", 13.5, prazo_anos=2) == 13.5
    assert "amortizante" in APP and "zero_cupom" in APP


def test_cdi_12m_igual_nas_duas_telas():
    import indicadores_macro_br as app
    from paineis_rodada2 import cdi_accumulated_12m
    table = app.montar_tabela_cdi()
    accumulated = cdi_accumulated_12m(
        term._series(ROOT, "data/curto_prazo/cdi_diario.csv"))
    if accumulated and not table.empty:
        assert table.iloc[0]["CDI em 12 meses"] == f"{accumulated['valor']:.2f}%"
    assert "Fonte: B3" not in APP
