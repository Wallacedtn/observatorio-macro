# -*- coding: utf-8 -*-
"""Rodada de ajustes 23/12/2026 (backend): feriados, selos, leitura_pos."""
import io
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

import exportar_front as ef
import feriados_mercado as fm
import monitorar_publicacao as mon

TZ = ZoneInfo("America/Sao_Paulo")


def test_feriado_23_para_28_dezembro():
    # 23/12 qua pregão; 24/12 B3 sem sessão (NYSE cedo), 25/12 feriado
    # nos dois, 26-27 fim de semana, 28/12 pregão.
    assert fm.eh_pregao("2026-12-23", "BR_B3") is True
    assert fm.eh_pregao("2026-12-24", "BR_B3") is False
    assert fm.eh_pregao("2026-12-24", "BR_ANBIMA") is True
    assert fm.status_dia("2026-12-24", "US_NYSE")["estado"] == \
        "pregao_parcial"
    assert fm.eh_pregao("2026-12-25", "BR_B3") is False
    assert fm.eh_pregao("2026-12-25", "US_NYSE") is False
    assert fm.dias_pregao_entre("2026-12-23", "2026-12-28", "BR_B3") == 1
    assert fm.dias_pregao_entre("2026-12-23", "2026-12-28", "US_NYSE") == 2
    assert fm.proximo_pregao("2026-12-23", "BR_B3").isoformat() == \
        "2026-12-28"
    assert fm.proximo_pregao("2026-12-23", "US_NYSE").isoformat() == \
        "2026-12-24"
    resumo = fm.resumo_hoje(date(2026, 12, 23))
    assert resumo["hoje"]["br"] is True
    assert resumo["hoje"]["proximo_pregao_br"] == "2026-12-28"
    assert len(resumo["proximos"]) == 14


def test_b3_2027_sem_cobertura_declarada():
    status = fm.status_dia("2027-01-04", "BR_B3")
    assert status["pregao"] is None
    assert status["estado"] == "sem_cobertura"
    assert status["atencao"]
    assert fm.dias_pregao_entre("2026-12-31", "2027-01-04", "BR_B3") \
        is None
    # ANBIMA/NYSE/Fed têm 2027 confirmado.
    assert fm.eh_pregao("2027-01-04", "BR_ANBIMA") is True
    assert fm.eh_pregao("2027-12-24", "US_NYSE") is False


def test_calendario_ausente_declarado_sem_excecao(tmp_path):
    status = fm.status_dia("2026-12-23", "BR_B3",
                           path=tmp_path / "nao_existe.json")
    assert status["pregao"] is None
    assert status["estado"] == "calendario_indisponivel"
    assert status["atencao"]


class _Resp:
    status = 200

    def __init__(self, payload):
        self._body = json.dumps(payload).encode()

    def read(self, _n=-1):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_monitor_25_dezembro_sem_cobranca():
    payload = {"gerado_em": "2026-12-23T18:00:00-03:00",
               "noticias": [{"data": "23/12/2026"}]}
    resultado = mon.check_front_publicado(
        now=datetime(2026, 12, 25, 10, 0, tzinfo=TZ),
        opener=lambda req, timeout=20: _Resp(payload))
    assert resultado.estado == "ok"
    assert "sem pregão no Brasil hoje" in resultado.mensagem
    assert "Natal" in resultado.mensagem


def _exp_ipca15_divulgado(surpresa="acima do esperado"):
    return ef.expectativas_agenda([{
        "evento": "IBGE: IPCA-15", "data": "23/12/2026",
        "divulgado": True, "resultado_curto": "0,67%",
        "surpresa": surpresa, "expectativa_curta": "0,60%",
        "anterior_curto": "0,22%", "expectativa": "consenso"}])


def test_selo_previa_vencida_vira_divulgado():
    selos = ef.selos_noticia(
        "inflacao", "O que esperar do IPCA-15 que sai hoje",
        _exp_ipca15_divulgado(),
        publicado_em="2026-12-23T10:00:00-03:00")
    assert len(selos) == 1
    assert selos[0]["estado"] == "divulgado"
    assert selos[0]["direcao"] == "pressiona"
    assert "quando sair" not in selos[0]["porque"]
    # Em linha: prévia vencida não ganha selo.
    assert ef.selos_noticia(
        "inflacao", "O que esperar do IPCA-15 que sai hoje",
        _exp_ipca15_divulgado("em linha com o esperado"),
        publicado_em="2026-12-23T10:00:00-03:00") == []


def test_selo_sem_marcador_de_release_sem_selo():
    assert ef.selos_noticia(
        "inflacao", "Mercado à espera do IPCA-15, que sai amanhã") == []
    selos = ef.selos_noticia(
        "", "Ibovespa sobe e inflação dos EUA no radar; dólar cai")
    assert all("quando sair" not in s["porque"] for s in selos)
    assert not any(s["estado"] == "projecao" for s in selos)


def test_selo_fato_acima_abaixo_e_focus():
    selos = ef.selos_noticia("", "IPCA veio abaixo do esperado")
    assert selos[0]["estado"] == "fato"
    assert selos[0]["direcao"] == "favorece"
    selos = ef.selos_noticia(
        "", "Focus eleva projeção de inflação para 5,10%")
    assert selos[0]["estado"] == "fato"
    assert selos[0]["direcao"] == "pressiona"


def test_leitura_pos_sem_prefixo_de_surpresa():
    item = {"evento": "IBGE: IPCA-15",
            "expectativa_curta": "0,60%", "anterior_curto": "0,22%"}
    exp = ef.Exportador.__new__(ef.Exportador)
    exp._finaliza_agenda_item(item, True, {
        "resultado_curto": "0,67%", "resultado": 0.67,
        "resultado_texto": "0,67% no mês",
        "resultado_fonte": "IBGE"})
    assert item["leitura_pos"]
    assert not item["leitura_pos"].startswith("acima do esperado")
    assert "Selic" in item["leitura_pos"]
