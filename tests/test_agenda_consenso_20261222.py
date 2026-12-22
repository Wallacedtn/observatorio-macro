"""Agenda sem consenso: varejo euro com consenso, PPI/PIM/PMS/PMC
declarados sem consenso público — nunca modelo disfarçado."""
import agenda_expectations as ae
import pandas as pd

AGORA = pd.Timestamp("2026-12-22T17:00:00Z")

def _ev(evento, data):
    return ae.event_expectation(evento, data, now=AGORA)

def test_varejo_eurostat_com_consenso():
    r = _ev("Vendas no varejo (Eurostat)", "2027-01-08")
    assert r and "+0,2%" in r["esperado_curto"] and r["fonte"]

def test_sem_consenso_declarado_nao_inventado():
    for evento, data in [("Preços ao produtor (PPI) (Eurostat)", "2027-01-07"),
                         ("Indústria PIM (IBGE)", "2027-01-07"),
                         ("Serviços PMS (IBGE)", "2027-01-13"),
                         ("Varejo PMC (IBGE)", "2027-01-15")]:
        r = _ev(evento, data)
        assert r and r["esperado_curto"] == "sem consenso público ainda", evento
        assert "sem consenso" in r["esperado_texto"]
        assert r["anterior_curto"]
