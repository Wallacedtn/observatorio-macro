"""Wallace 23/12/2026: manchete/subtítulo redundantes.

Print vivo: manchete com resultado+surpresa+"bolsa sobe hoje e
dólar sobe hoje" e subtítulo repetindo resultado/esperado/
anterior, leitura, próximo gatilho em 5 dias e pregão vs semana.
Regra: manchete diz o fato uma vez; subtítulo só acrescenta
(esperado/anterior + consequência); movimento do dia só com
magnitude relevante; próximo gatilho só se perto (<=2 dias).
"""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import exportar_front

ROOT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo("America/Sao_Paulo")


def _exp(agora):
    exp = exportar_front.Exportador.__new__(exportar_front.Exportador)
    exp.agora = agora
    exp.m = {"term": type("T", (), {
        "fmt_br": staticmethod(
            lambda v, d=2, suf="": f"{v:.2f}".replace(".", ",") + suf)})()}
    return exp


_DIVULGADO = [{
    "evento": "IPCA-15 (IBGE)", "regiao": "Brasil", "impacto": "alto",
    "dias": 0, "data": "23/12/2026", "hora": "09:00", "divulgado": True,
    "resultado_curto": "0,67% no mês · 5,08% em 12m",
    "surpresa": "em linha com o esperado",
    "expectativa_curta": "0,67% · consenso Bloomberg via Exame",
    "anterior_curto": "0,22%",
    "leitura_pos": exportar_front._agenda_leitura_pos(
        "IPCA-15", "Brasil", "em linha com o esperado"),
}, {
    "evento": "Focus", "regiao": "Brasil", "impacto": "médio",
    "dias": 5, "data": "28/12/2026", "hora": "08:30",
}]
_MUDOU = [
    {"rotulo": "Dólar PTAX venda", "semana": "-2,13% na semana (vs 15/12)"},
    {"rotulo": "Ibovespa", "semana": "+2,14% na semana (vs 15/12)"},
]
_NOTICIAS_SEM_MAGNITUDE = [
    {"titulo": "Ibovespa sobe hoje com dados no radar",
     "publicado_em": "2026-12-23T10:40:00-03:00"},
    {"titulo": "Dólar sobe hoje ante o real",
     "publicado_em": "2026-12-23T10:41:00-03:00"},
]


def test_divulgado_hoje_enxuto():
    manchete, sub = _exp(datetime(2026, 12, 23, 11, 17, tzinfo=TZ)) \
        ._manchete({}, _DIVULGADO, _MUDOU, None, None, False,
                   noticias=_NOTICIAS_SEM_MAGNITUDE)
    assert manchete == ("Prévia da inflação (IPCA-15) veio em "
                        "0,67% no mês · 5,08% em 12m, "
                        "em linha com o esperado")
    # Subtítulo não repete resultado/data/surpresa nem gatilho longe.
    assert "resultado" not in sub
    assert "23/12/2026" not in sub
    assert "em linha" not in sub
    assert "Próximo" not in sub
    # Subtítulo pós só consequência: esperado/anterior na agenda.
    assert "esperado" not in sub and "anterior" not in sub
    assert "não muda a leitura" in sub.lower()


def test_pre_divulgacao_enxuto():
    agenda = [dict(_DIVULGADO[0], divulgado=False, dias=0,
                   resultado_curto="", surpresa="", leitura_pos="")]
    manchete, sub = _exp(datetime(2026, 12, 23, 7, 40, tzinfo=TZ)) \
        ._manchete({}, agenda, _MUDOU, None, None, False, noticias=[])
    assert manchete.startswith("Hoje sai prévia da inflação (IPCA-15)")
    assert "anterior 0,22%" in sub and "esperado 0,67%" in sub
    assert sub.count("0,67%") == 1


def test_sem_evento_sem_clausula_fraca():
    manchete, sub = _exp(datetime(2026, 12, 23, 11, 17, tzinfo=TZ)) \
        ._manchete({}, [], _MUDOU, None, None, False,
                   noticias=_NOTICIAS_SEM_MAGNITUDE)
    assert "sobe hoje" not in manchete
    # Sem evento, o movimento semanal com magnitude é a manchete.
    assert "dólar caiu 2,13%" in manchete.lower() and manchete.count("na semana") == 1


def test_front_espelho_enxuto():
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "if (!m || !m[3]) continue" in app
    assert "Na semana, porém," in app
    assert "resultado ${e.resultado_curto}" not in app
    assert "(futuros[0].dias ?? 99) <= 2" in app
