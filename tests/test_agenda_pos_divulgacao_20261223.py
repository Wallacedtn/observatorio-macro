"""Agenda pós-divulgação (23/12/2026).

IPCA-15 saiu às 09:00 de Brasília (0,67% m/m, 5,08% 12m; esperado
0,67%/5,07%; anterior 0,22%) e sumia da agenda sem guardar
resultado, com manchete em enquadramento pré ("hoje sai"). Horário
também errava por alias de fuso (US/Eastern sem conversão).
"""
import shutil
import sys
import types
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import agenda_expectations as ae
import exportar_front

ROOT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo("America/Sao_Paulo")


def _raiz_fixture(tmp_path, ipca15_extra=""):
    raiz = tmp_path / "raiz"
    (raiz / "data/agenda").mkdir(parents=True)
    (raiz / "data/precos").mkdir(parents=True)
    shutil.copy(ROOT / "data/agenda/consenso_curado.json",
                raiz / "data/agenda/")
    for nome in ("ipca15_mensal_ibge.csv", "ipca_mensal_ibge.csv"):
        shutil.copy(ROOT / "data/precos" / nome, raiz / "data/precos/")
    if ipca15_extra:
        with open(raiz / "data/precos/ipca15_mensal_ibge.csv", "a") as fh:
            fh.write(ipca15_extra)
    (raiz / "data/agenda/agenda_releases.csv").write_text(
        "data,hora_local,timezone,regiao,pais,evento,referencia,tipo,"
        "importancia,fonte,url\n"
        "2026-12-23,09:00,America/Sao_Paulo,BR,Brasil,"
        "Brasil: IPCA-15 (IBGE),12/2026,inflação,alta,IBGE,https://x\n"
        # Alias antigo da base: 08:30 Eastern = 10:30 Brasília.
        "2026-12-23,08:30,US/Eastern,US,EUA,"
        "EUA: renda e gastos pessoais (BEA),Personal Income,"
        "atividade/inflação,alta,BEA,https://x\n"
        "2026-12-29,09:00,America/Sao_Paulo,BR,Brasil,"
        "Brasil: desemprego PNAD Contínua (IBGE),11/2026,trabalho,alta,"
        "IBGE,https://x\n"
        "2027-01-12,09:00,America/Sao_Paulo,BR,Brasil,"
        "Brasil: IPCA (IBGE),12/2026,inflação,alta,IBGE,https://x\n"
        "2027-01-27,00:00,America/Sao_Paulo,BR,Brasil,"
        "Brasil: Copom (reunião),Reunião,política monetária,alta,BCB,"
        "https://x\n", encoding="utf-8")
    return raiz


def _agenda(tmp_path, agora, **kw):
    exp = exportar_front.Exportador(ROOT, agora)
    exp.raiz = _raiz_fixture(tmp_path, **kw)
    exp.approved = {exp.m["term"].SRC_AGENDA, exp.m["term"].SRC_FOCUS}
    agenda, rotulo = exp.agenda({})
    return exp, agenda, rotulo


def test_consenso_e_resultado_sobrevivem_a_divulgacao():
    # valid_until do IPCA-15 era 12:00Z = 09:00 BRT, o instante da
    # divulgação: esperado não pode sumir quando vira comparável.
    item = ae.event_expectation(
        "Brasil: IPCA-15 (IBGE)", "2026-12-23",
        now=pd.Timestamp("2026-12-23T10:15:00-03:00"))
    assert item["esperado"] == 0.67 and item["esperado_12m"] == 5.07
    assert item["resultado"] == 0.67 and item["resultado_12m"] == 5.08
    assert item["anterior"] == 0.22
    # Replay pré-divulgação não sabe o resultado.
    antes = ae.event_expectation(
        "Brasil: IPCA-15 (IBGE)", "2026-12-23",
        now=pd.Timestamp("2026-12-22T10:00:00-03:00"))
    assert antes["esperado"] == 0.67 and "resultado" not in antes
    # Janela pós acaba: 26/12 já saiu da agenda.
    assert ae.event_expectation(
        "Brasil: IPCA-15 (IBGE)", "2026-12-23",
        now=pd.Timestamp("2026-12-26T10:00:00-03:00")) is None
    # Resultado sem fonte/data de coleta nunca entra.
    assert ae.resultado_curado({"resultado": 1.0}) is None
    assert ae.resultado_curado(
        {"resultado": 1.0, "resultado_fonte": "IBGE"}) is None


def test_ipca15_pre_pos_e_futuro(tmp_path):
    # 08:00 (hora errada antiga) ainda é pré; dado é 09:00.
    exp, agenda, _ = _agenda(tmp_path / "a",
                             datetime(2026, 12, 23, 8, 0, tzinfo=TZ))
    ipca = next(e for e in agenda if "IPCA-15" in e["evento"])
    assert ipca["hora"] == "09:00" and not ipca["divulgado"]
    assert ipca["resultado_curto"] == ""
    manchete, _ = exp._manchete({}, agenda, [], None, None, False)
    assert "Hoje sai prévia" in manchete
    # BEA: alias US/Eastern convertido (08:30 ET inverno = 10:30 BRT).
    bea = next(e for e in agenda if "enda" in e["evento"])
    assert bea["hora"] == "10:30"

    exp, agenda, rotulo = _agenda(
        tmp_path / "b", datetime(2026, 12, 23, 10, 15, tzinfo=TZ))
    ipca = next(e for e in agenda if "IPCA-15" in e["evento"])
    assert ipca["divulgado"] and ipca["status"] == "divulgado"
    assert ipca["resultado_curto"] == "0,67% no mês · 5,08% em 12m"
    assert ipca["anterior_curto"] == "0,22%"
    assert "0,67%" in ipca["expectativa_curta"]
    assert ipca["surpresa"] == "em linha com o esperado"
    assert "Selic" in ipca["leitura_pos"]
    assert "IPCA-15" not in rotulo  # próximo gatilho não é o divulgado
    manchete, sub = exp._manchete({}, agenda, [], None, None, False)
    assert "veio em 0,67%" in manchete
    assert "hoje sai" not in manchete.lower()
    assert "antes do dado" not in (manchete + sub).lower()
    # Subtítulo pós só consequência (23/12): esperado/anterior
    # ficam na linha da agenda, não repetem no subtítulo.
    assert "esperado" not in sub and "anterior" not in sub
    assert "não muda a leitura" in sub.lower()
    # Fato uma vez: o resultado já está na manchete ("veio em
    # 0,67%"); o subtítulo enxuto não o repete.
    assert "resultado 0,67%" not in sub

    # Dia seguinte: resultado retido, manchete já é o próximo gatilho.
    exp, agenda, _ = _agenda(tmp_path / "c",
                             datetime(2026, 12, 24, 9, 0, tzinfo=TZ))
    assert any("IPCA-15" in e["evento"] and e["divulgado"]
               for e in agenda)
    manchete, _ = exp._manchete({}, agenda, [], None, None, False)
    assert "hoje sai" not in manchete.lower()

    # Evento futuro segue pré normal.
    _, agenda, _ = _agenda(tmp_path / "d",
                           datetime(2026, 12, 28, 9, 0, tzinfo=TZ))
    pnad = next(e for e in agenda if "PNAD" in e["evento"])
    assert not pnad["divulgado"] and pnad["hora"] == "09:00"


def test_resultado_da_serie_coletada_e_anterior_certo(tmp_path):
    # Série já com dez/26: resultado vem da base e o anterior volta
    # a ser nov/26 (0,22), não o próprio resultado.
    _, agenda, _ = _agenda(tmp_path, datetime(2026, 12, 23, 10, 15,
                                              tzinfo=TZ),
                           ipca15_extra="2026-12-01,0.67\n")
    ipca = next(e for e in agenda if "IPCA-15" in e["evento"])
    assert ipca["resultado_curto"].startswith("0,67%")
    assert ipca["anterior_curto"] == "0,22%"


def test_surpresa_so_entre_comparaveis():
    assert exportar_front._agenda_surpresa(0.67, 0.67, "0,67%")[0] \
        == "em linha com o esperado"
    assert exportar_front._agenda_surpresa(0.72, 0.67, "0,67%")[0] \
        == "acima do esperado"
    assert exportar_front._agenda_surpresa(0.60, 0.67, "0,67%")[0] \
        == "abaixo do esperado"
    # Focus de outra série não gera surpresa.
    assert exportar_front._agenda_surpresa(
        0.67, 0.70, "referência Focus IPCA cheio: 0,70%") == ("", None)
    assert exportar_front._agenda_surpresa(
        0.67, None, "sem consenso público ainda") == ("", None)


def test_coletor_fusos_bls_e_ibge_html():
    # Ambiente de teste pode não ter bs4/icalendar: stub mínimo só
    # para importar o coletor e exercitar a conversão de fuso.
    if "bs4" not in sys.modules:
        try:
            import bs4  # noqa: F401
        except ImportError:
            mod = types.ModuleType("bs4")
            mod.BeautifulSoup = object
            sys.modules["bs4"] = mod
    if "icalendar" not in sys.modules:
        try:
            import icalendar  # noqa: F401
        except ImportError:
            ical = types.ModuleType("icalendar")

            class _Comp(dict):
                pass

            class _Cal:
                def __init__(self, evs):
                    self.evs = evs

                def walk(self, _):
                    return self.evs

            class _Calendar:
                @staticmethod
                def from_ical(text):
                    evs = []
                    for bloco in text.split("BEGIN:VEVENT")[1:]:
                        d = {}
                        for linha in bloco.splitlines():
                            if ":" in linha:
                                k, v = linha.split(":", 1)
                                d[k.strip()] = v.strip()
                        dt = datetime.strptime(
                            d["DTSTART"], "%Y%m%dT%H%M%SZ").replace(
                            tzinfo=timezone.utc)
                        evs.append(_Comp(
                            SUMMARY=d["SUMMARY"],
                            DTSTART=types.SimpleNamespace(dt=dt)))
                    return _Cal(evs)

            ical.Calendar = _Calendar
            sys.modules["icalendar"] = ical
    import agenda_releases as ar
    # BLS em UTC: 13:30Z inverno e 12:30Z verão = 08:30 Eastern.
    ics = ("BEGIN:VCALENDAR\nBEGIN:VEVENT\n"
           "DTSTART:20270113T133000Z\nSUMMARY:Consumer Price Index\n"
           "END:VEVENT\nBEGIN:VEVENT\nDTSTART:20270714T123000Z\n"
           "SUMMARY:Employment Situation\nEND:VEVENT\nEND:VCALENDAR\n")
    df = ar._parse_bls_ics(ics)
    assert list(df["hora_local"]) == ["08:30", "08:30"]
    assert set(df["timezone"]) == {"America/New_York"}
    # IBGE HTML sem hora na página: divulgação oficial é 09:00 BRT.
    html = ('<p>23/12/2026 <a href="/x">Índice Nacional de Preços '
            'ao Consumidor Amplo 15</a></p>')
    df = ar._parse_ibge_calendar(html)
    assert list(df["hora_local"]) == ["09:00"]


def test_front_pos_divulgacao_espelho():
    app = (ROOT / "front/app.js").read_text(encoding="utf-8")
    assert "divulgadoHoje" in app and "veio em" in app
    # Rodada 23/12: cabeçalho fixo Anterior | Esperado | Resultado.
    assert ">Esperado</span>" in app and ">Resultado</span>" in app
    assert "!e.divulgado" in app
