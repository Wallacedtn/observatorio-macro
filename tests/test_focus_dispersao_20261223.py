"""Dispersão do Focus (23/12/2026): incerteza entre economistas.

A mediana sozinha escondia o acordo: no boletim de coleta 18/12/2026
(API Olinda/BCB, baseCalculo=0) o IPCA 2026 tinha desvio 0,11 p.p. e o
de 2027, 0,52 p.p. (149 respondentes nos dois). A API sempre teve
DesvioPadrao/numeroRespondentes; o coletor descartava no $select.
"""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

import dados_focus
import exportar_front
import terminal_shell as term

ROOT = Path(__file__).resolve().parents[1]


def _csv_focus(root, com_dispersao=True):
    # Valores reais da API em 18/12/2026 (base 0), incl. a Selic 2026
    # cuja última linha é 09/12 (some da coleta no fim do ano).
    rows = {
        "Indicador": ["IPCA", "IPCA", "Selic", "Selic"],
        "IndicadorDetalhe": [None] * 4,
        "Data": ["2026-12-18", "2026-12-18", "2026-12-09", "2026-12-18"],
        "DataReferencia": ["2026", "2027", "2026", "2027"],
        "Mediana": [5.2028, 5.3765, 13.75, 12.75],
        "baseCalculo": [0, 0, 0, 0],
    }
    if com_dispersao:
        rows["DesvioPadrao"] = [0.1135, 0.517, 0.0208, 0.6304]
        rows["numeroRespondentes"] = [149, 149, 143, 149]
    path = root / "data/expectativas/focus_expectativas_anuais.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)


def test_coletor_pede_dispersao_a_api(monkeypatch):
    urls = []

    class Resp:
        def json(self):
            return {"value": []}

    monkeypatch.setattr(dados_focus, "_get_with_retry",
                        lambda url, timeout=60: urls.append(url) or Resp())
    dados_focus._baixar_focus_anuais()
    assert "DesvioPadrao" in urls[0]
    assert "numeroRespondentes" in urls[0]
    assert "baseCalculo%20eq%200" in urls[0]


def test_focus_rows_dispersao_da_mesma_linha_da_mediana(tmp_path):
    _csv_focus(tmp_path)
    focus = term.focus_rows(tmp_path)
    ipca = next(r for r in focus["rows"] if "IPCA" in r["label"])
    selic = next(r for r in focus["rows"] if "Selic" in r["label"])
    assert ipca["dispersao"][2026] == {"desvio": pytest.approx(0.1135),
                                       "respondentes": 149}
    assert ipca["dispersao"][2027]["desvio"] == pytest.approx(0.517)
    # Selic 2026: mediana e desvio da linha de 09/12, juntos.
    assert selic["current"] == pytest.approx(13.75)
    assert selic["dispersao"][2026]["desvio"] == pytest.approx(0.0208)
    assert selic["dispersao"][2027]["desvio"] == pytest.approx(0.6304)


def test_focus_rows_cache_antigo_sem_coluna_nao_inventa(tmp_path):
    _csv_focus(tmp_path, com_dispersao=False)
    focus = term.focus_rows(tmp_path)
    assert focus["rows"]
    for row in focus["rows"]:
        assert row["dispersao"] == {2026: None, 2027: None}


def test_exportador_linha_focus_carrega_dispersao(tmp_path):
    _csv_focus(tmp_path)
    exp = exportar_front.Exportador(
        tmp_path, datetime(2026, 12, 23, 12, 0,
                           tzinfo=ZoneInfo("America/Sao_Paulo")))
    exp.approved = {"Focus"}
    exp.ausencias = []
    linhas = {(l["indicador"], l["ano"]): l for l in exp.focus()["linhas"]}
    assert linhas[("IPCA (%)", 2026)]["dispersao"] == "±0,11"
    assert linhas[("IPCA (%)", 2027)]["dispersao"] == "±0,52"
    assert linhas[("IPCA (%)", 2027)]["respondentes"] == 149
    assert linhas[("Selic fim de ano (%)", 2027)]["dispersao"] == "±0,63"


def test_front_mostra_dispersao_so_quando_existe():
    app = (ROOT / "front/app.js").read_text(encoding="utf-8")
    assert "l.dispersao" in app
    assert "temDisp" in app  # nota do ± só aparece com dado real
    assert "cenário disputado" in app
