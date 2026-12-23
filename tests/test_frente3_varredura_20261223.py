"""Frente 3 (23/12/2026): falsos amigos de canal macro e magnitude.

- "fiscalizados" (Inmetro, Agência Brasil 23/12) casava com o padrão
  "fiscal" e a notícia de fiscalização de produtos de Natal entrou
  como Fiscal, com impacto fiscal inventado por regra.
- "tributo" (homenagem) e "tarifa de ônibus" idem em news_impact.
- Bolsa: movimento de atividade menor que 0,2% no mês é neutro
  (régua declarada em Dados & Fontes); sinal sozinho não vira cautela.
"""
import abertura_assessor as abertura
import conteudo_curadoria as curadoria
from investment_lens import build_allocation_view

INMETRO_T = "Inmetro: um em cada 5 produtos de Natal fiscalizados estão irregulares"
INMETRO_R = ("O Instituto Nacional de Metrologia, Qualidade e Tecnologia "
             "(Inmetro) fiscalizou 1.153.049 produtos durante a "
             "Operação Natal Seguro 2026.")


def test_inmetro_fiscalizado_nao_e_fiscal():
    assert curadoria.classify_news(INMETRO_T, INMETRO_R) is None
    assert curadoria._content_relevance(INMETRO_T, INMETRO_R) == 0.0
    assert curadoria.why_news_matters(INMETRO_T, INMETRO_R) == "—"
    impacto = abertura.news_impact(INMETRO_T, INMETRO_R)
    assert impacto["categoria"] == "sem_canal_mapeado"
    assert impacto["impacto_posicoes"] == []


def test_fiscal_de_verdade_continua_entrando():
    for titulo in ("Governo anuncia pacote fiscal e dívida cai",
                   "Risco fiscal pressiona dólar",
                   "Reforma tributária avança no Congresso"):
        assert curadoria._content_relevance(titulo, "") > 0
        assert abertura.news_impact(titulo)["categoria"] in (
            "fiscal", "cambio_bolsa")


def test_tributo_homenagem_e_tarifa_de_onibus_sem_canal():
    assert abertura.news_impact(
        "Tributo a Nara Leão lota teatro")["categoria"] == "sem_canal_mapeado"
    assert abertura.news_impact(
        "Tarifa de ônibus sobe na capital")["categoria"] == "sem_canal_mapeado"
    assert curadoria.classify_news("Tarifa de ônibus sobe na capital", "") is None
    # Tarifa de importação continua sendo canal comercial.
    assert abertura.news_impact(
        "EUA elevam tarifa de importação do aço")["categoria"] == "comercio_tarifas"
    assert curadoria._content_relevance(
        "EUA elevam tarifa de importação do aço", "") > 0


def _bolsa(ibc):
    dados = {"selic": {"valor": 13.75}, "ipca": {"acum_12m": 4.82},
             "ibc": {"mm_pct": ibc}, "divida": {"d12_pp": 5.4},
             "credito": {"inadimplencia_total": {"valor": 5.1},
                         "juros_total": {"valor": 38.4}}}
    return [x for x in build_allocation_view(dados)
            if x["asset_class"] == "Bolsa brasileira"][0]


def test_bolsa_movimento_pequeno_e_neutro_com_magnitude():
    for ibc in (0.12, -0.05, 0.0):
        bolsa = _bolsa(ibc)
        assert bolsa["stance"] == "neutro"
        assert "perto de zero" in bolsa["rationale"]
    assert _bolsa(-0.4)["stance"] == "pede cautela"
    assert "avanço mensal" in _bolsa(0.5)["rationale"]
