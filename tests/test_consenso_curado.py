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
    assert ae.event_expectation("Brasil: IPCA-15 (IBGE)", "2026-12-23",
        now=pd.Timestamp("2026-12-24T10:00:00-03:00")) is None
