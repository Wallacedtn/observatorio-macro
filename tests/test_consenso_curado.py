import pandas as pd
import agenda_expectations as ae

def test_consenso_ipca15_2312_com_fonte_e_validade():
    item = ae.event_expectation("Brasil: IPCA-15 (IBGE)", "2026-12-23",
        now=pd.Timestamp("2026-12-22T10:00:00-03:00"))
    assert item["esperado"] == 0.67 and item["esperado_12m"] == 5.07
    assert "Bloomberg" in item["fonte"] and "Exame" in item["fonte"]
    # Outro evento/data ou vencido: some, sem Focus substituto.
    assert ae.event_expectation("Brasil: IPCA-15 (IBGE)", "2027-01-23",
        now=pd.Timestamp("2026-12-22T10:00:00-03:00")) is None
    # Pós-divulgação o consenso continua comparável do resultado
    # (23/12: valid_until era o instante da divulgação); sai depois
    # da janela de exibição do resultado.
    pos = ae.event_expectation("Brasil: IPCA-15 (IBGE)", "2026-12-23",
        now=pd.Timestamp("2026-12-24T10:00:00-03:00"))
    assert pos["esperado"] == 0.67 and pos["resultado"] == 0.67
    assert ae.event_expectation("Brasil: IPCA-15 (IBGE)", "2026-12-23",
        now=pd.Timestamp("2026-12-26T10:00:00-03:00")) is None

def test_consensos_agenda_proxima_com_fonte_e_validade():
    agora = pd.Timestamp("2026-12-22T10:00:00-03:00")
    casos = [("Renda e gastos pessoais (BEA)", "2026-12-23", "PCE núcleo"),
             ("Desemprego PNAD Contínua (IBGE)", "2026-12-29", "5,0%"),
             ("PMI (atividade)", "2026-12-30", "49,5"),
             ("Inflação (HICP) (Eurostat)", "2027-01-06", "3,7%"),
             ("Desemprego (Eurostat)", "2027-01-07", "6,6%")]
    for evento, data, trecho in casos:
        item = ae.event_expectation(evento, data, now=agora)
        assert item and trecho in item["esperado_texto"], evento
        assert item["fonte"] and item["valid_until"] and item["url"]
    # Sem consenso publicado: texto declara a ausência, sem número.
    item = ae.event_expectation("Comércio internacional (BEA)",
                                "2027-01-07", now=agora)
    assert item and "sem consenso" in item["esperado_texto"]
    assert "120,3" in item["anterior_texto"]

def test_frescor_diario_conta_dia_util():
    from data_freshness import freshness_state
    # Sexta 18/12 lida terça 22/12: 2 dias úteis, atualizado.
    estado, _ = freshness_state("2026-12-18", "diaria",
                                now=pd.Timestamp("2026-12-22T10:00:00-03:00"))
    assert estado == "atualizado"
    estado, _ = freshness_state("2026-12-11", "diaria",
                                now=pd.Timestamp("2026-12-22T10:00:00-03:00"))
    assert estado == "defasado"
