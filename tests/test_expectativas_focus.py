import pandas as pd
import pytest

from expectativas_focus import (
    clean_agenda_event,
    focus_history,
    focus_summary,
    format_agenda_date,
    prepare_agenda_events,
)


def test_focus_summary_calcula_revisoes_semanais():
    df = pd.DataFrame(
        {
            "Indicador": ["IPCA"] * 6 + ["Selic"],
            "Data": pd.to_datetime(
                ["2026-06-01", "2026-06-08", "2026-06-15", "2026-06-22", "2026-06-29", "2026-07-06", "2026-07-06"]
            ),
            "DataReferencia": [2026] * 7,
            "Mediana": [5.4, 5.3, 5.2, 5.1, 5.0, 4.9, 14.0],
        }
    )

    resumo = focus_summary(df, "IPCA", 2026)

    assert resumo["valor"] == 4.9
    assert resumo["valor_1s"] == 5.0
    assert resumo["valor_4s"] == 5.3
    assert resumo["delta_1s"] == pytest.approx(-0.1)
    assert resumo["delta_4s"] == pytest.approx(-0.4)
    assert len(focus_history(df, "Selic", 2026)) == 1


def test_prepare_agenda_consolida_reuniao_em_dias_consecutivos():
    df = pd.DataFrame(
        {
            "data": ["2026-08-04", "2026-08-05", "2026-08-10"],
            "regiao": ["BR", "BR", "BR"],
            "evento": ["Brasil: Copom (reunião)", "Brasil: Copom (reunião)", "Brasil: Focus (expectativas)"],
            "hora_local": ["", "", "08:30"],
            "importancia": ["alta", "alta", "média"],
            "fonte": ["BCB", "BCB", "BCB"],
            "url": ["https://bcb.gov.br"] * 3,
        }
    )

    agenda = prepare_agenda_events(df, today=pd.Timestamp("2026-07-13"), days=30)

    assert len(agenda) == 2
    copom = agenda.iloc[0]
    assert copom["data_inicio"] == pd.Timestamp("2026-08-04")
    assert copom["data_fim"] == pd.Timestamp("2026-08-05")
    assert copom["impacto"] == "Alto"
    assert copom["regiao"] == "Brasil"


def test_focus_history_respeita_detalhe_do_indicador():
    df = pd.DataFrame(
        {
            "Indicador": ["Balança comercial"] * 3,
            "IndicadorDetalhe": ["Saldo", "Importações", "Exportações"],
            "Data": ["2026-07-10"] * 3,
            "DataReferencia": [2026] * 3,
            "Mediana": [76.2, 289.1, 365.2],
        }
    )

    saldo = focus_summary(df, "Balança comercial", 2026, "Saldo")

    assert saldo["valor"] == 76.2


def test_agenda_padroniza_evento_e_janela_para_a_interface():
    event = clean_agenda_event("Europa: ECB: reunião de política monetária (dia 2) + coletiva")
    label = format_agenda_date("2026-07-22", "2026-07-23")

    assert event == "BCE: reunião de política monetária + coletiva"
    assert label == "22–23 JUL"


def test_agenda_remove_evento_do_dia_que_ja_ocorreu():
    df = pd.DataFrame(
        {
            "data": ["2026-07-31", "2026-08-04"],
            "regiao": ["BR", "BR"],
            "evento": ["Brasil: IPCA", "Brasil: Copom (reunião)"],
            "hora_local": ["09:00", "00:00"],
            "timezone": ["America/Sao_Paulo", "America/Sao_Paulo"],
            "importancia": ["alta", "alta"],
            "fonte": ["IBGE", "BCB"],
            "url": ["https://ibge.gov.br", "https://bcb.gov.br"],
        }
    )

    agenda = prepare_agenda_events(df, today=pd.Timestamp("2026-07-31 17:00"), days=30)

    assert list(agenda["evento"]) == ["Brasil: Copom (reunião)"]
    assert agenda.iloc[0]["hora_local"] == ""


def test_agenda_converte_horario_internacional_para_brasilia():
    df = pd.DataFrame(
        {
            "data": ["2026-08-09"],
            "regiao": ["CN"],
            "evento": ["China: CPI (inflação ao consumidor)"],
            "hora_local": ["09:30"],
            "timezone": ["Asia/Shanghai"],
            "importancia": ["alta"],
            "fonte": ["NBS"],
            "url": ["https://stats.gov.cn"],
        }
    )

    agenda = prepare_agenda_events(df, today=pd.Timestamp("2026-07-31 17:00"), days=30)

    assert agenda.iloc[0]["data_inicio"] == pd.Timestamp("2026-08-08")
    assert agenda.iloc[0]["hora_local"] == "22:30"
