"""Frente 2 + ajuste do print (23/12/2026): big4 no padrão didático.

Selic/IPCA/Ibovespa/Dólar na gramática cb-* (rótulo, número+unidade,
ref., chips, leitura curta neutra, faixa, gráfico). Divisão de
função: big4 = número do dia; "O que mexe com o Brasil" = ensino.
Janela do gráfico, uma lógica declarada sob a grade: caminho
recente no ritmo da série (30 pregões mercado diário, 12 meses
inflação mensal, escada de decisões no ciclo da Selic). Faixa
histórica (Selic/IPCA) com janela própria, distinta da do gráfico;
dólar/Ibovespa com mín–máx do gráfico no mesmo lugar, sem repetir
a faixa longa/tendência do card didático. CDI é referência do
pós-fixado, chip tracejado, não horizonte. Âmbar só ação/alerta
clicável; leitura neutra, direção só verde/vermelho.
"""
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_big4_gramatica_didatica_sem_redundancia():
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
const d = JSON.parse(fs.readFileSync("front/dados.json", "utf8"));
const html = telaHoje(d);
const big4 = html.split('<section class="big4">')[1]
  .split("</section>")[0];
const cards = big4.split('<div class="card big">').slice(1);
assert.strictEqual(cards.length, 4, "big4 com 4 cards");
const [selic, ipca, ibov, dolar] = cards;
// Mesma gramática dos cards didáticos nos quatro.
for (const c of cards) {
  assert(c.includes('class="cb-rot"'), "rótulo cb-rot");
  assert(c.includes('class="cb-num"'), "número cb-num");
  assert(c.includes('class="cb-ref"'), "ref. cb-ref");
  assert(c.includes('class="cb-chips"'), "chips cb-chips");
  assert(c.includes('class="cb-chip"'), "chip cb-chip");
  assert(c.includes("gráfico ·"), "janela do gráfico declarada");
  assert(c.includes("big-contexto"), "contexto alinhado nos quatro");
  assert(c.includes('class="barra"'), "faixa/mín–máx nos quatro, sem buraco");
  assert(!c.includes('class="ctx"'), "ctx antigo fora");
  assert(!c.includes('class="ref-det"'), "ref-det antigo fora");
}
// Selic: fato uma vez (data cheia), mecanismo genérico fora,
// faixa histórica com janela declarada.
assert(selic.includes("nesse nível desde 17/09/2026"));
assert(!selic.includes("parada desde"), "parada desde duplicava a ref.");
assert(!selic.includes("pós-fixado acompanha"),
  "mecanismo genérico é ensino, não número do dia");
assert(selic.includes("faixa histórica · 4 anos") && selic.includes("10,50%"));
assert(!selic.includes("faixa: 4 anos"), "faixa sem dizer histórica brigava com o ciclo");
// Ajuste final 23/12 (mesmo corte da frente 3): "parte alta da
// faixa" repetia barra+marcador+pontas — leitura da Selic sai.
assert(!selic.includes("parte alta da faixa"),
  "posição na faixa já está no marcador");
assert(!selic.includes("cb-ctx"), "Selic sem leitura");
assert(selic.includes("dia <b>sem mudança</b>"));
// IPCA: teto da meta é comparação que a faixa histórica não diz —
// fica, sem rótulo; delta em chip, faixa declarada.
assert(ipca.includes("Acima do teto (4,50%)."));
assert(ipca.includes("vs mês anterior") && ipca.includes("+0,19 p.p."));
assert(ipca.includes("faixa histórica · 4 anos") && ipca.includes("3,16%"));
assert.strictEqual(ipca.split("Acima do teto").length - 1, 1);
// Ibovespa/Dólar: dia/semana em chip neutro com seta+sinal; faixa
// longa e tendência ficam no card didático — aqui, no lugar da
// faixa, o mín–máx do gráfico (estrutura alinhada, sem buraco).
assert(ibov.includes("dia") && ibov.includes("−0,86%"));
assert(ibov.includes("semana") && ibov.includes("+2,14%"));
assert(ibov.includes("máxima 5a"), "distância da máxima fica no big4");
assert(ibov.includes("cb-ctx"), "leitura da máxima fica, sem rótulo");
// Nenhum card do big4 carrega o rótulo cortado na frente 3.
for (const c of cards)
  assert(!c.includes("Nível:"), "rótulo de nível fora do big4");
assert(ibov.includes("mín–máx do gráfico"));
assert(ibov.includes("162.466") && ibov.includes("178.348"),
  "pontas são mín/máx reais dos pontos exportados");
assert(dolar.includes("−0,22%") && dolar.includes("−2,13%"));
assert(dolar.includes("mín–máx do gráfico"));
assert(dolar.includes("R$ 5,51") && dolar.includes("5,97"));
assert(!dolar.includes("cb-ctx"), "leitura do dólar é do didático");
assert(!dolar.includes("dólar mais barato"),
  "selo repetia a direção do chip do dia");
// Cor de direção do bloco é a do gráfico da janela declarada:
// chip dia/semana neutro, número da janela colorido embaixo dele.
assert(ibov.includes('class="neutro-txt">▼ −0,86%'));
assert(ibov.includes("gráfico · 30 pregões:") && ibov.includes('class="cai"'));
assert(dolar.includes("gráfico · 30 pregões:") && dolar.includes('class="sobe"'));
assert(ipca.includes("gráfico · 12 meses:"));
// Regra da janela declarada uma vez, sob a grade.
assert(html.includes("Gráfico no ritmo da série: 30 pregões no mercado diário, 12 meses na inflação mensal, escada de decisões no ciclo da Selic."));
assert(html.includes("faixa longa de dólar e Ibovespa fica no card abaixo"));
// CDI presente: referência do pós-fixado, tracejado, com verbo —
// nunca chip de horizonte disfarçado.
const d2 = JSON.parse(JSON.stringify(d));
const cdiT = d2.indicadores.find((i) => i.nome === "CDI 12 meses");
cdiT.valor = "14,50%"; cdiT.valor_curto = "14,50%";
const selic2 = telaHoje(d2).split('<section class="big4">')[1]
  .split('<div class="card big">')[1];
assert(selic2.includes("cb-chip cb-chip-extra"), "CDI tracejado");
assert(selic2.includes("pós-fixado · CDI 12m rendeu <b>14,50%</b>"));
assert(!selic2.includes(">CDI 12 meses <b>"), "CDI não é horizonte");
// Escada do ciclo (exportador novo): rótulo curto no big4, sem
// repetir a mínima que a faixa histórica já mostra.
const selicT = d2.indicadores.find((i) => i.nome === "Meta Selic");
selicT.escada = {inicio: "2024-05-09", fim: "2026-12-23", meses: 32,
  rotulo: "ciclo de alta da Selic, desde a mínima de 10,50% (09/05/2024)",
  degraus: [["2024-05-09", 10.5], ["2025-06-19", 15],
            ["2026-09-17", 13.75], ["2026-12-23", 13.75]]};
const selic3 = telaHoje(d2).split('<section class="big4">')[1]
  .split('<div class="card big">')[1];
assert(selic3.includes("gráfico · escada de decisões do ciclo de alta"));
assert(!selic3.includes("desde a mínima"), "mínima já está na faixa");
assert(selic3.includes("faixa histórica · 4 anos"));
// JSON antigo sem faixa longa: didático de dólar/Ibovespa não
// repete o mín–máx do big4 como faixa "~1 mês".
const did = cardsBrasilHTML(d);
for (const rot of ["Dólar · PTAX venda", "Ibovespa"]) {
  const card = did.split(rot)[1].split("</article>")[0];
  assert(!card.includes("~1 mês"), rot + " repetiu mín–máx do big4");
}
console.log("big4-ok");
`);
"""
    proc = subprocess.run([node, "-e", script], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "big4-ok" in proc.stdout


def test_big4_css_e_copia_publicacao():
    app = (ROOT / "front/app.js").read_text(encoding="utf-8")
    css = (ROOT / "front/app.css").read_text(encoding="utf-8")
    assert ".big-grafico{margin-top:auto" in css
    assert ".big-contexto{display:flex" in css
    assert "@media(max-width:1020px){.big4{" in css
    # Cor: âmbar só ação/alerta clicável; leitura neutra nos cards
    # didáticos/big4 e na face (selo do tile, importância da notícia,
    # cenário da agenda, caixa do cliente, marcador da faixa).
    assert ".cb-ctx{font-size:12.5px;color:var(--txt2)" in css
    assert ".cb-caixa b{" in css and "color:var(--mut)" in css
    assert ".ag-cenario b{color:var(--txt2)" in css
    assert ".t-selo{font-size:12px;color:#c3cede" in css
    assert ".noticia .imp{font-size:13px;color:#c3cede" in css
    assert ".barra span{" in css and "background:#e8edf5" in css
    # Ação/alerta mantém âmbar: botão, chip selecionado, evitar.
    assert ".btn{background:var(--ambar)" in css
    assert ".resp-evitar b{color:var(--ambar)" in css
    assert (ROOT / "front/app-js.txt").read_text(encoding="utf-8") == app
