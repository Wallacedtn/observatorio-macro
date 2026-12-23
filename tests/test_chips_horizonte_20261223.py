"""Frente 1 (23/12/2026): horizontes e dólar; front no híbrido H.

Backend (horizontes_de/mudou) segue como adotado: dia é o pregão
anterior até 10 dias (buraco maior, sem dia em nenhum bloco —
chip, big4, tile e ticker contam a mesma história) e ciclo só
com base real. No front, os chips de horizonte viraram o
seletor segmentado do híbrido H (dia · semana · mês · 12 meses
em todos os cards "O que mexe com o Brasil", dólar/Ibovespa
inclusive, sem repetir o nível do big4); janela que a série não
alcança é botão riscado disabled, método no clique ⓘ e nenhuma
nota metodológica na face.
"""
import shutil
import subprocess
from pathlib import Path

import pandas as pd

import abertura_assessor as abertura
import terminal_shell as term

ROOT = Path(__file__).resolve().parents[1]
ORDEM = ["dia", "semana", "mês", "3m", "12m", "ano", "ciclo"]


def test_dia_feriadao_eh_pregao_anterior_buraco_nao():
    # Natal: 23/12 -> 29/12 (6 dias corridos) é o pregão anterior;
    # com o corte antigo de 5 dias o chip sumia e o big card
    # mostrava o dia — dois padrões pro mesmo fato.
    feriadao = [("2026-12-23", 5.60), ("2026-12-29", 5.66)]
    assert abertura.horizontes_de(feriadao)["dia"] is not None
    # Buraco de coleta >10 dias não é dia em nenhum bloco.
    buraco = [("2026-12-01", 5.60), ("2026-12-22", 5.66)]
    assert abertura.horizontes_de(buraco)["dia"] is None


def _raiz_ptax(tmp_path, linhas):
    pasta = tmp_path / "data" / "curto_prazo"
    pasta.mkdir(parents=True)
    (pasta / "ptax_venda.csv").write_text(
        "data,valor\n" + "\n".join(linhas) + "\n", encoding="utf-8")
    return tmp_path


def test_mudou_dolar_buraco_sem_dia_feriadao_com_dia(tmp_path):
    # Buraco >10d: mudou não vende variação contra leitura velha
    # como "vs pregão anterior" (big4 e chip contam a mesma
    # história: sem dia).
    raiz = _raiz_ptax(tmp_path / "a", ["2026-12-01,5.60",
                                       "2026-12-22,5.66"])
    rows = {r["label"]: r for r in abertura.brazil_close_rows(
        raiz, {term.SRC_PTAX})}
    dolar = rows["Dólar PTAX venda"]
    assert dolar["change"] == "sem pregão anterior na base"
    assert dolar["horizontes"]["dia"] is None
    assert dolar["raw_delta_pct"] is None
    # Feriadão de 6 dias: dia existe, igual ao chip.
    raiz = _raiz_ptax(tmp_path / "b", ["2026-12-23,5.60",
                                       "2026-12-29,5.66"])
    rows = {r["label"]: r for r in abertura.brazil_close_rows(
        raiz, {term.SRC_PTAX})}
    dolar = rows["Dólar PTAX venda"]
    assert "vs pregão anterior" in dolar["change"]
    assert dolar["horizontes"]["dia"] is not None
    assert abs(dolar["horizontes"]["dia"]
               - dolar["raw_delta_pct"]) < 0.01


def test_horizontes_dolar_serie_desde_dez2024_sem_ciclo():
    # PTAX da cópia começa 20/12/2024: mês/3m/12m/ano com base
    # real, ciclo None declarado — nunca renomear o início da
    # série de ciclo.
    frame = pd.read_csv(ROOT / "data/curto_prazo/ptax_venda.csv")
    h = abertura.horizontes_de(list(zip(frame["data"],
                                        frame["valor"])))
    assert h["ciclo"] is None
    assert all(h[k] is not None for k in
               ("dia", "semana", "mes", "meses3", "meses12", "ano"))


def test_front_ordem_chips_nota_unica_e_ref_dolar():
    # Nome histórico mantido; a gramática é a do híbrido H:
    # seletor dia·semana·mês·12m, sem nota na face.
    node = shutil.which("node")
    assert node, "node necessário para exercitar o front"
    script = r"""
global.window = {addEventListener() {}, scrollTo() {}};
global.location = {search: "", hash: "#hoje"};
global.document = {querySelector: () => ({}),
  querySelectorAll: () => [], title: ""};
global.fetch = async () => { throw new Error("sem rede"); };
const fs = require("fs");
const app = fs.readFileSync("front/app.js", "utf8");
eval(app + `
;const assert = require("assert");
const hz = {dia: -0.22, semana: -2.13, mes: -1.5, meses3: 2.0,
  meses12: 3.0, ano: 1.0, ciclo: null};
const hzFull = {...hz, ciclo: 5.0};
const faixa = {min: 4.9, max: 6.2, posicao: 60, percentil: 70,
  rotulo: "desde dez/2024 · ~2 anos", janela: "serie"};
const d = {gerado_em: "2026-12-23T14:30:00-03:00",
  indicadores: [{nome: "Meta Selic", valor: "13,75% a.a."},
    {nome: "PTAX venda", valor: "R$ 5,6629", spark: []},
    {nome: "Ibovespa", valor: "165.945", spark: [], leitura: ""}],
  curva: {vertices: [{anos: 5, prefixada: 13.83, ipca_mais: 7.34,
    breakeven: 6.04}, {anos: 10, prefixada: 14.01}]},
  mudou: [
    {rotulo: "Prefixada 10a (ANBIMA)", valor: "14,01% a.a.",
     delta: "-0,10 p.p. vs pregão anterior", referencia: "22/12/2026",
     horizontes: {dia: -0.10}},
    {rotulo: "IPCA+ 5a (ANBIMA)", valor: "7,34% a.a. real",
     delta: "-0,05 p.p. vs pregão anterior", referencia: "22/12/2026",
     horizontes: {dia: -0.05, semana: null, mes: null}},
    {rotulo: "Dólar PTAX venda", valor: "R$ 5,6629",
     delta: "-0,22% vs pregão anterior",
     semana: "-2,13% na semana (vs 15/12)", referencia: "22/12/2026",
     horizontes: hz, faixa_longa: faixa},
    {rotulo: "Ibovespa", valor: "165.945",
     delta: "-0,86% vs pregão anterior",
     semana: "+2,14% na semana (vs 15/12)", referencia: "22/12/2026",
     horizontes: hzFull, faixa_longa: {...faixa, min: 118533,
       max: 209067, rotulo: "ciclo de alta da Selic · desde 18/09/2024"}},
    {rotulo: "DI futuro jan/29 (B3)", valor: "13,44% a.a.",
     delta: "+6 bp vs ajuste anterior", referencia: "23/12/2026",
     parcial: true, horizontes: {dia: 0.065}},
    {rotulo: "IFIX (fundos imobiliários)", valor: "3.572",
     delta: "+0,30% vs pregão anterior", referencia: "23/12/2026",
     parcial: true, horizontes: hzFull, faixa_longa: faixa},
  ],
  overnight: [
    {ativo: "UST 10a", valor: "5,01%", variacao_pct: "0,00 p.p.",
     referencia: "22/12/2026", horizontes: hz, spark: []},
    {ativo: "Petróleo Brent", valor: "US$ 90,88",
     variacao_pct: "+0,30%", referencia: "22/12/2026",
     horizontes: hz, spark: []},
    {ativo: "VIX", valor: "17,4", variacao_pct: "+2,06%",
     referencia: "22/12/2026", horizontes: hz, spark: []},
    {ativo: "Minério de ferro 62% Fe", valor: "US$ 89,00",
     variacao_pct: "-0,18%", referencia: "22/12/2026",
     horizontes: hz, spark: []},
  ]};
const html = cardsBrasilHTML(d);
// Cada card: seletor na ordem dia·semana·mês·12 meses, sem chip.
for (const card of html.split('<article class="cb-card').slice(1)) {
  const prazos = [...card.matchAll(/data-prazo="(\\w+)"/g)]
    .map((m) => m[1]);
  assert.deepStrictEqual(prazos,
    ["dia", "semana", "mes", "mes_ant", "ano", "m12"],
    "ordem do seletor quebrada: " + prazos.join(","));
  assert(!card.includes("cb-chip"), "chip fora do didático");
  assert(card.includes("hh-info"), "método no clique ⓘ");
}
// Prazo sem base: riscado disabled com title, nunca zero nem
// "sem série" repetido (pré/IPCA+/DI só têm o dia aqui).
assert(html.includes('data-prazo="semana" disabled ') &&
  html.includes('title="sem observação nesta janela"'),
  "semana sem base riscada");
assert(!html.includes("sem série"));
// Dólar/Ibovespa: seletor completo no H, sem repetir o nível
// do big4 (fato uma vez vale pro número).
const dolarCard = html.split("Dólar · PTAX venda")[1]
  .split("</article>")[0];
assert(!dolarCard.includes("cb-num"), "dólar repetiu o nível do big4");
assert(dolarCard.includes('data-prazo="dia"') &&
  dolarCard.includes('data-prazo="m12"'), "seletor completo");
// Referência datada do dólar: PTAX fechamento, nunca parcial.
assert(html.includes("PTAX venda · fechamento · 22/12/2026"));
assert(!/PTAX[^<]*parcial/.test(html));
// Nota metodológica fora da face; método no ⓘ de cada card.
assert(!html.includes("cb-nota-chips"));
assert(!html.includes("ausência não é zero"));
assert(html.includes("Prazo riscado não tem observação"));
// Ciclo declarado no rótulo da faixa, não em chip de ciclo.
assert(html.includes("desde 18/09/2024"));
// Extra que não é horizonte (inflação embutida) segue como
// linha própria, sem chip tracejado.
assert(html.includes("inflação embutida <b>6,04% a.a.</b>"));
console.log("chips-ok");
`);
"""
    proc = subprocess.run([node, "-e", script], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "chips-ok" in proc.stdout


def test_retorno_12m_alocacao_mesma_tolerancia_do_chip():
    # Origem: base do retorno 12m (Alocação) a até 30 dias do alvo,
    # igual ao prazo meses12 — buraco não vira 12m contra 14 meses.
    src = (ROOT / "exportar_front.py").read_text(encoding="utf-8")
    trecho = src[src.index("def retorno_12m"):src.index("retornos = []")]
    assert "> 30" in trecho
    css = (ROOT / "front/app.css").read_text(encoding="utf-8")
    assert ".cb-chip" not in css and ".hh-seg-btn:disabled" in css
