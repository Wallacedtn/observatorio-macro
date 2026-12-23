"""Híbrido H + prazos do cliente (23/12/2026): dia, semana, mês
corrente, mês passado fechado, ano e 12 meses, com faixa.

Cada item de mudou[]/overnight[] ganha ``janelas`` {dia, semana,
mes, mes_ant, ano, m12}: null sem base de calendário, ou {delta,
faixa, sufixo} com a faixa mín–máx EXATA do período (mês ->
mês-calendário corrente; mes_ant -> mês passado fechado; ano ->
ano-calendário; m12 -> 12 meses; dia/semana -> faixa de contexto
de 12 meses declarada). Veredito ganha selic_janelas {decisao,
ano, m12, ciclo}, ipca_janelas {mes, ano, m12, a4}, proximo_copom do calendário BCB
coletado e apoio_big4 estruturado — só fonte real aprovada, nada
inventado: série curta não ganha faixa nem rótulo que não sustenta.
"""
from datetime import datetime
from pathlib import Path

import pandas as pd

import abertura_assessor as abertura
import exportar_front as ef
import terminal_shell as term

ROOT = Path(__file__).resolve().parents[1]
AGORA = datetime.fromisoformat("2026-12-23T17:44:00-03:00")


def _exp(aprovadas):
    exp = ef.Exportador(ROOT, AGORA)
    exp.approved = set(aprovadas)
    return exp


def _serie_longa():
    datas = pd.bdate_range("2024-12-20", "2026-12-22")
    return [(d, 100 + i * 0.05) for i, d in enumerate(datas)]


def test_janelas_delta_e_faixa_exata_da_janela():
    pairs = _serie_longa()
    j = abertura.janelas_de(pairs)
    assert set(j) == {"dia", "semana", "mes", "mes_ant", "ano", "m12"}
    ultimo = pairs[-1][1]
    # Mês corrente (dez/2026 até aqui): faixa exata das obs. de
    # dezembro; delta contra o fechamento de novembro.
    janela_mes = [v for d, v in pairs
                  if d.year == 2026 and d.month == 12]
    assert j["mes"]["faixa"] == {
        "min": round(min(janela_mes), 4),
        "max": round(max(janela_mes), 4),
        "posicao": 100, "rotulo": "faixa dez/2026"}
    assert j["mes"]["sufixo"] == "em dez/2026 até aqui"
    fech_nov = [v for d, v in pairs
                if d.year == 2026 and d.month == 11][-1]
    fech_out = [v for d, v in pairs
                if d.year == 2026 and d.month == 10][-1]
    assert j["mes"]["delta"] == round(
        (ultimo / fech_nov - 1) * 100, 4)
    # Mês passado fechado: novembro inteiro, faixa e posição dele.
    janela_nov = [v for d, v in pairs
                  if d.year == 2026 and d.month == 11]
    assert j["mes_ant"]["delta"] == round(
        (fech_nov / fech_out - 1) * 100, 4)
    assert j["mes_ant"]["faixa"]["rotulo"] == "faixa nov/2026"
    assert j["mes_ant"]["faixa"]["min"] == round(min(janela_nov), 4)
    assert j["mes_ant"]["sufixo"] == "em nov/2026 · mês fechado"
    # Ano: contra o fechamento de dez/2025, faixa de 2026.
    fech_dez25 = [v for d, v in pairs
                  if d.year == 2025 and d.month == 12][-1]
    assert j["ano"]["delta"] == round(
        (ultimo / fech_dez25 - 1) * 100, 4)
    assert j["ano"]["faixa"]["rotulo"] == "faixa 2026"
    assert j["ano"]["sufixo"] == "em 2026 até aqui"
    # m12 e contexto de dia/semana: faixa 12 meses declarada.
    janela_12m = [v for d, v in pairs
                  if d >= pairs[-1][0] - pd.Timedelta(days=365)]
    for nome in ("dia", "semana", "m12"):
        assert j[nome]["faixa"]["min"] == round(min(janela_12m), 4)
        assert j[nome]["faixa"]["max"] == round(max(janela_12m), 4)
        assert j[nome]["faixa"]["rotulo"] == "faixa dez/25–dez/26"
        assert j[nome]["faixa"]["posicao"] == 100
    # Delta na mesma unidade de horizontes (% aqui).
    h = abertura.horizontes_de(pairs)
    assert j["dia"]["delta"] == h["dia"]
    assert j["semana"]["delta"] == h["semana"]
    # horizontes.mes segue 30 dias móveis (tabela de segunda);
    # janelas.mes é calendário — números diferentes de propósito.
    assert j["mes"]["delta"] != h["mes"]
    assert j["m12"]["delta"] == h["meses12"]
    assert ultimo > pairs[0][1]


def test_janelas_serie_curta_delta_sem_faixa_e_sem_base_null():
    # DI na cópia: poucos dias de série — dia existe (delta do
    # ajuste), faixa null, semana/mês/12m null sem base.
    pairs = [(pd.Timestamp("2026-12-21"), 13.90),
             (pd.Timestamp("2026-12-22"), 13.94)]
    j = abertura.janelas_de(pairs, mode="pp")
    assert j["dia"]["delta"] == 0.04 and j["dia"]["faixa"] is None
    assert j["dia"]["sufixo"] == "vs pregão anterior · 21/12/2026"
    assert j["semana"] is None and j["mes"] is None
    assert j["mes_ant"] is None and j["ano"] is None
    assert j["m12"] is None
    # Sem fechamento do mês anterior perto do fim dele (última
    # obs. de novembro no dia 18), mês corrente não é inventado
    # contra uma base de meio de mês.
    datas = [pd.Timestamp("2026-11-18"), pd.Timestamp("2026-12-18"),
             pd.Timestamp("2026-12-21"), pd.Timestamp("2026-12-22")]
    j2 = abertura.janelas_de([(d, 10 + i) for i, d in enumerate(datas)],
                             mode="pp")
    assert j2["mes"] is None and j2["mes_ant"] is None
    # Sem observação nenhuma: tudo null, chave sempre presente.
    assert abertura.janelas_de([]) == {
        "dia": None, "semana": None, "mes": None, "mes_ant": None,
        "ano": None, "m12": None}


def test_mudou_e_overnight_carregam_janelas_na_copia():
    exp = _exp({term.SRC_IBOV, term.SRC_PTAX, term.SRC_CURVAS,
                term.SRC_MUNDO})
    mudou = {r["rotulo"]: r for r in exp.mudou()}
    for row in mudou.values():
        assert set(row["janelas"]) == {"dia", "semana", "mes", "mes_ant", "ano", "m12"}
    ibov = mudou["Ibovespa"]["janelas"]
    assert ibov["mes"]["faixa"]["rotulo"] == "faixa dez/2026"
    assert ibov["m12"]["faixa"]["rotulo"].startswith("faixa ") and "–" in ibov["m12"]["faixa"]["rotulo"]
    assert ibov["dia"]["delta"] == mudou["Ibovespa"]["horizontes"]["dia"]
    # ANBIMA na cópia tem 1 data de curva: sem dia/semana/mês/12m
    # inventados — janelas null declaradas.
    pre5 = mudou["Prefixada 5a (ANBIMA)"]["janelas"]
    assert pre5 == {"dia": None, "semana": None, "mes": None,
                    "mes_ant": None, "ano": None, "m12": None}
    # DI (mudou): dia do ajuste em p.p., faixa null sem série.
    di = next(r for r in mudou.values()
              if r["rotulo"].startswith("DI futuro"))
    assert di["janelas"]["dia"]["delta"] is not None
    assert di["janelas"]["dia"]["faixa"] is None
    overnight, _ = exp.overnight()
    assert overnight  # minério/DXY de CSV próprio entram
    for row in overnight:
        assert set(row["janelas"]) == {"dia", "semana", "mes", "mes_ant", "ano", "m12"}
        # Dia da janela = dia publicado na linha (mesma história).
        assert row["janelas"]["dia"]["delta"] == \
            row["horizontes"]["dia"]


def test_selic_janelas_decisao_m12_ciclo_na_copia():
    exp = _exp({term.SRC_SELIC, term.SRC_AGENDA})
    j = exp._selic_janelas()
    # Última decisão (08–09/12/2026) manteve: delta 0, faixa da
    # série inteira rotulada pelo que ela sustenta (4 anos).
    assert j["decisao"]["delta"] == 0.0
    assert j["decisao"]["faixa"]["rotulo"] == "faixa desde dez/2022"
    assert j["decisao"]["sufixo"].startswith("na decisão de ")
    assert j["decisao"]["faixa"]["min"] == 10.5
    assert j["decisao"]["faixa"]["max"] == 15.0
    # Ano: contra o nível de dez/2025 (15,00), faixa de 2026.
    assert j["ano"]["delta"] == -1.25
    assert j["ano"]["faixa"]["rotulo"] == "faixa 2026"
    assert j["ano"]["sufixo"] == "em 2026 até aqui"
    # 12m: caiu de 15,00 para 13,75; faixa 12m exata.
    assert j["m12"]["delta"] == -1.25
    assert j["m12"]["faixa"]["min"] == 13.75
    assert j["m12"]["faixa"]["max"] == 15.0
    assert j["m12"]["faixa"]["rotulo"] == "faixa dez/25–dez/26"
    assert j["m12"]["sufixo"] == "em 12 meses · desde dez/2025"
    # Ciclo: desde a mínima de 10,50, faixa do ciclo de alta.
    assert j["ciclo"]["delta"] == 3.25
    assert j["ciclo"]["faixa"]["rotulo"] == "ciclo de alta · desde set/2024"
    assert j["ciclo"]["sufixo"] == ("desde a mínima de 10,50% em "
                                   "set/2024 · pico de 15,00%")
    assert j["ciclo"]["faixa"]["min"] == 10.5
    # Base fora da leitura aprovada: null declarado, sem número.
    assert _exp(set())._selic_janelas() == {
        "decisao": None, "ano": None, "m12": None, "ciclo": None}
    # Sem calendário aprovado, decisão não é adivinhada da série.
    assert _exp({term.SRC_SELIC})._selic_janelas()["decisao"] is None


def test_ipca_janelas_mes_m12_a4_na_copia():
    exp = _exp({term.SRC_IPCA})
    j = exp._ipca_janelas()
    mensal = pd.read_csv(ROOT / "data/precos/ipca_mensal_ibge.csv")
    # Mês: delta é a própria variação do mês; faixa dos meses do
    # último ano (12 observações).
    assert j["mes"]["delta"] == round(float(mensal["valor"].iloc[-1]), 4)
    ultimos12 = mensal["valor"].iloc[-12:]
    assert j["mes"]["faixa"]["min"] == round(float(ultimos12.min()), 4)
    assert j["mes"]["faixa"]["max"] == round(float(ultimos12.max()), 4)
    assert j["mes"]["faixa"]["rotulo"] == "meses de dez/2025 a nov/2026"
    assert j["m12"]["faixa"]["rotulo"] == "faixa dez/25–nov/26"
    assert j["m12"]["sufixo"] == "em 12 meses · vs nov/2025"
    assert j["a4"]["faixa"]["rotulo"] == "faixa nov/22–nov/26"
    assert j["a4"]["sufixo"] == "em 4 anos · vs nov/2022"
    assert 0 <= j["a4"]["faixa"]["posicao"] <= 100
    assert j["mes"]["sufixo"] == "em nov/2026 · mês fechado divulgado"
    # Ano: acumulado composto jan–nov/2026 dos meses divulgados.
    do_ano = mensal[pd.to_datetime(mensal["data"]).dt.year == 2026]
    esperado = round((float((1 + do_ano["valor"] / 100).prod()) - 1)
                     * 100, 4)
    assert j["ano"]["delta"] == esperado
    assert j["ano"]["faixa"]["rotulo"] == "acumulado 2026"
    assert j["ano"]["sufixo"] == "acumulado em 2026 até nov/2026"
    assert _exp(set())._ipca_janelas() == {
        "mes": None, "ano": None, "m12": None, "a4": None}


def test_proximo_copom_do_calendario_coletado():
    exp = _exp({term.SRC_AGENDA})
    # A agenda de 30 dias não alcança 26–27/01/2027 em 23/12; o
    # calendário BCB coletado alcança e é a fonte declarada.
    assert exp._proximo_copom() == {
        "inicio": "26/01/2027", "fim": "27/01/2027",
        "decisao": "27/01/2027",
        "fonte": "calendário do BCB (agenda coletada)"}
    assert _exp(set())._proximo_copom() is None


def test_apoio_big4_so_fonte_real_aprovada():
    exp = _exp({term.SRC_IBOV, term.SRC_CURVAS, term.SRC_DIFERENCIAL})
    apoio = exp._apoio_big4()
    assert apoio["ibovespa_maxima_5a"]["valor"] == 209067
    assert apoio["ibovespa_maxima_5a"]["data"] == "09/10/2026"
    assert apoio["ibovespa_maxima_5a"]["distancia_pct"] < 0
    assert apoio["breakeven_5a"]["valor"] is not None
    assert apoio["breakeven_5a"]["referencia"]
    # Diferencial: CSV ausente na cópia -> null honesto, sem número.
    if not (ROOT / "data/curto_prazo"
            / "risco_brasil_spread_10y.csv").exists():
        assert apoio["diferencial_br_eua_10a"] is None
    assert _exp(set())._apoio_big4() == {
        "diferencial_br_eua_10a": None, "ibovespa_maxima_5a": None,
        "breakeven_5a": None}
