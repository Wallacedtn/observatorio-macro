"""Prazos do cliente (Wallace 23/12/2026): dia, semana, mês
corrente, quanto deu no mês fechado passado, quanto está dando
no ano, últimos 12 meses — em todos os cards.

Mês é calendário, não janela móvel de 30 dias. Fechamento de
período exige observação perto do fim dele; sem ela, prazo null
(riscado na face), nada inventado. Selic/IPCA no ritmo deles:
Selic decisão·ano·12m·ciclo; IPCA mês fechado divulgado·ano
acumulado composto·12m·4 anos.
"""
import shutil
import subprocess
from pathlib import Path

import pandas as pd

import abertura_assessor as abertura

ROOT = Path(__file__).resolve().parents[1]

HARNESS = r"""
global.window = {addEventListener() {}, scrollTo() {}};
global.location = {search: "", hash: "#hoje"};
global.document = {querySelector: () => ({}),
  querySelectorAll: () => [], title: ""};
global.fetch = async () => { throw new Error("sem rede"); };
const fs = require("fs");
const app = fs.readFileSync("front/app.js", "utf8");
"""


def roda(script):
    node = shutil.which("node")
    assert node, "node necessário para exercitar o front"
    r = subprocess.run([node, "-e", HARNESS + script], cwd=ROOT,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-3000:]


def _serie(inicio, fim):
    datas = pd.bdate_range(inicio, fim)
    return [(d, 100 + i) for i, d in enumerate(datas)]


def test_virada_de_ano_mes_e_mes_ant_e_ano():
    # 06/01/2027: mês corrente = jan/2027 até aqui contra o
    # fechamento de dez/2026; mês ant. = dez/2026 fechado; ano =
    # 2027 até aqui contra dez/2026 (mesma base do mês em janeiro,
    # números iguais de propósito — é o calendário).
    pairs = _serie("2025-10-01", "2027-01-06")
    j = abertura.janelas_de(pairs)
    assert j["mes"]["sufixo"] == "em jan/2027 até aqui"
    assert j["mes"]["faixa"]["rotulo"] == "faixa jan/2027"
    assert j["mes_ant"]["sufixo"] == "em dez/2026 · mês fechado"
    assert j["mes_ant"]["faixa"]["rotulo"] == "faixa dez/2026"
    assert j["ano"]["sufixo"] == "em 2027 até aqui"
    assert j["ano"]["delta"] == j["mes"]["delta"]
    fech_dez = [v for d, v in pairs
                if d.year == 2026 and d.month == 12][-1]
    fech_nov = [v for d, v in pairs
                if d.year == 2026 and d.month == 11][-1]
    assert j["mes_ant"]["delta"] == round(
        (fech_dez / fech_nov - 1) * 100, 4)


def test_sem_fechamento_do_periodo_prazo_null():
    # Série que só começa em dezembro: sem fechamento de novembro
    # nem de dezembro anterior, mês/mês ant./ano são null — o
    # seletor risca, não estima.
    pairs = _serie("2026-12-01", "2026-12-22")
    j = abertura.janelas_de(pairs)
    assert j["mes"] is None
    assert j["mes_ant"] is None
    assert j["ano"] is None
    assert j["dia"] is not None and j["semana"] is not None
    # Buraco no fim de novembro (última obs. dia 10): base não é
    # fechamento, mês corrente não entra contra meio de mês.
    datas = [d for d in pd.bdate_range("2026-09-01", "2026-12-22")
             if not (d.month == 11 and d.day > 10)]
    j2 = abertura.janelas_de([(d, 100 + i)
                              for i, d in enumerate(datas)])
    assert j2["mes"] is None and j2["mes_ant"] is None
    assert j2["ano"] is None  # sem dez/2025 na série


def test_pp_juros_mes_calendario():
    # Taxa (p.p.): mês corrente é diferença contra o fechamento
    # do mês anterior, não janela de 30 dias.
    pairs = _serie("2025-12-01", "2026-12-22")
    pairs = [(d, 10 + i * 0.01) for i, (d, _v) in enumerate(pairs)]
    j = abertura.janelas_de(pairs, mode="pp")
    fech_nov = [v for d, v in pairs
                if d.year == 2026 and d.month == 11][-1]
    assert j["mes"]["delta"] == round(pairs[-1][1] - fech_nov, 4)
    assert j["ano"]["delta"] is not None


def test_front_seis_prazos_rotulos_e_sufixo_dinamico():
    roda(r"""
eval(app + `
;const assert = require("assert");
assert.deepStrictEqual(PRAZOS_H.diario.map(([k]) => k),
  ["dia", "semana", "mes", "mes_ant", "ano", "m12"]);
assert.deepStrictEqual(PRAZOS_H.selic.map(([k]) => k),
  ["decisao", "ano", "m12", "ciclo"]);
assert.deepStrictEqual(PRAZOS_H.ipca.map(([k]) => k),
  ["mes", "ano", "m12", "a4"]);
const F = (min, max, posicao, rotulo) => ({min, max, posicao, rotulo});
const J = (delta, faixa, sufixo) => ({delta, faixa, sufixo});
const html = seletorHTMLH({prazos: PRAZOS_H.diario, inicial: "semana",
  unidade: "%", fmtPonta: (v) => fmt(v),
  janelas: {
    dia: J(-0.22, F(4.9, 5.97, 71, "faixa 12 meses")),
    semana: J(-2.13, F(4.9, 5.97, 71, "faixa 12 meses")),
    mes: J(-1.10, F(5.59, 5.88, 23, "faixa dez/2026"),
      "em dez/2026 até aqui"),
    mes_ant: J(0.80, F(5.60, 5.95, 30, "faixa nov/2026"),
      "em nov/2026 · mês fechado"),
    ano: J(-2.00, F(4.9, 5.97, 71, "faixa 2026"),
      "em 2026 até aqui"),
    m12: J(1.66, F(4.9, 5.97, 71, "faixa 12 meses"))}});
for (const rot of [">dia<", ">sem<", ">mês<", ">mês ant.<",
    ">ano<", ">12m<"])
  assert(html.includes(rot), "rótulo curto " + rot);
assert(html.includes("hh-seg-6"), "seis prazos em duas linhas");
const id = html.match(/data-hh="(hh-\\d+)"/)[1];
const deltaEl = {innerHTML: ""}, faixaEl = {innerHTML: ""};
const raiz = {dataset: {hh: id}, querySelectorAll: () => [],
  querySelector: (s) => s === ".hh-delta" ? deltaEl : faixaEl};
assert(aplicarPrazoH(raiz, "mes_ant"));
assert(deltaEl.innerHTML.includes("+0,80%") &&
  deltaEl.innerHTML.includes("em nov/2026 · mês fechado"),
  "sufixo nomeia o mês fechado");
assert(faixaEl.innerHTML.includes("faixa nov/2026"),
  "faixa acompanha o mês passado");
assert(aplicarPrazoH(raiz, "ano"));
assert(deltaEl.innerHTML.includes("em 2026 até aqui"),
  "sufixo do ano");
// Edição anterior (janelas sem mes_ant): o mes de 30 dias dela
// não vira mês corrente; ano cai no horizontes.ano.
const antigo = janelasDeH({janelas: {
  dia: J(0.1, null), semana: J(0.2, null), mes: J(9.9, null),
  m12: J(1.0, F(4.9, 5.97, 71, "faixa 12 meses"))}},
  {ano: -2.0}, false, []);
assert.strictEqual(antigo.mes, null, "30 dias não é mês corrente");
assert.strictEqual(antigo.mes_ant, null);
assert.strictEqual(antigo.ano.delta, -2.0, "ano do horizontes");
// Sem janelas: fallback também não renomeia 30 dias.
const fb = janelasFallbackH({}, {dia: 0.1, semana: 0.2, mes: 9.9,
  ano: -2.0, meses12: 1.0}, []);
assert.strictEqual(fb.mes, null);
assert.strictEqual(fb.ano.delta, -2.0);
`);
""")


def test_css_seis_prazos_duas_linhas():
    css = (ROOT / "front/app.css").read_text()
    assert ".hh-seg-6{display:grid;grid-template-columns:repeat(3,1fr)" \
        in css, "seis prazos em duas linhas de três"
