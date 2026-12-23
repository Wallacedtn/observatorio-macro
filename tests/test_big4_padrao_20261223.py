"""Big4 no híbrido H (Wallace 23/12/2026), substituindo a
gramática cb-* com chips/gráfico empilhados deste mesmo dia.

Selic/IPCA/Ibovespa/Dólar: rótulo/número/ref., seletor
segmentado de prazo no ritmo da série (Selic decisão·12m·ciclo,
IPCA mês·12m·4 anos, mercado dia·semana·mês·12 meses),
barrinha G com marcador rotulado e rodapé com 2 apoios reais.
Divisão de função mantida: big4 = número do dia; "O que mexe
com o Brasil" = ensino (dólar/Ibovespa sem repetir o nível).
Nota metodológica fora da face (método no clique ⓘ); CDI não
vira prazo disfarçado nem apoio inventado. Cor de direção na
convenção do site (verde subiu, vermelho caiu); âmbar só
ação/alerta clicável. JSON antigo sem janelas degrada pelos
fallbacks (escada/spark/horizontes) sem quebrar.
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
const cards = big4.split('<div class="card big hh-card">').slice(1);
assert.strictEqual(cards.length, 4, "big4 com 4 cards");
const [selic, ipca, ibov, dolar] = cards;
// Gramática H nos quatro; chips/gráfico/nota da gramática
// substituída fora da face.
for (const c of cards) {
  assert(c.includes('class="cb-rot"'), "rótulo cb-rot");
  assert(c.includes('class="cb-num"'), "número cb-num");
  assert(c.includes('class="cb-ref"'), "ref. cb-ref");
  assert(c.includes("hh-seg"), "seletor segmentado");
  assert(c.includes("hh-trilha"), "barrinha G");
  assert(c.includes("hh-marcador"), "marcador rotulado");
  assert(c.includes("hh-apoios"), "rodapé de apoios");
  assert(!c.includes("cb-chip"), "chip de horizonte saiu");
  assert(!c.includes("gráfico ·"), "gráfico empilhado saiu");
  assert(!c.includes('class="ctx"'), "ctx antigo fora");
  assert(!c.includes('class="ref-det"'), "ref-det antigo fora");
  assert(!c.includes("Nível:"), "rótulo de nível fora do big4");
}
assert(!html.includes("big4-regra"), "nota do gráfico fora");
assert(!html.includes("Chips de movimento"),
  "nota metodológica dos chips fora da face");
assert(!html.includes("Gráfico no ritmo da série"),
  "regra da janela do gráfico fora; método fica no ⓘ");
// Prazos no ritmo da série + estado inicial.
const on = (c) => (c.match(/hh-seg-btn on" data-prazo="(\\w+)"/) || [])[1];
assert(selic.includes('data-prazo="decisao"') &&
  selic.includes('data-prazo="ciclo"'), "Selic decisão·12m·ciclo");
assert.strictEqual(on(selic), "decisao", "Selic abre na decisão");
assert(ipca.includes('data-prazo="a4"'), "IPCA mês·12m·4 anos");
assert.strictEqual(on(ipca), "m12", "IPCA abre em 12 meses");
assert.strictEqual(on(ibov), "semana", "Ibovespa abre na semana");
assert.strictEqual(on(dolar), "semana", "Dólar abre na semana");
// Selic: fato uma vez (data cheia), mecanismo genérico fora.
// JSON antigo: a escada sustenta a decisão como última mudança
// datada, sem afirmar manutenção que a edição não traz.
assert(selic.includes("nesse nível desde 17/09/2026"));
assert(!selic.includes("parada desde"), "parada desde duplicava a ref.");
assert(!selic.includes("pós-fixado acompanha"),
  "mecanismo genérico é ensino, não número do dia");
assert(selic.includes("na última mudança · 17/09/2026"));
assert(selic.includes("10,50%") && selic.includes("15,00%"),
  "pontas da faixa do ciclo");
assert(!selic.includes("parte alta da faixa"),
  "posição na faixa já está no marcador");
assert(selic.includes("Juro real esperado"), "apoio Selic");
// IPCA: teto da meta é comparação que a faixa não diz — fica
// no marcador e no apoio, sem leitura solta.
assert(ipca.includes("acima do teto"));
assert(ipca.includes("faixa dos últimos 12 meses") && ipca.includes("3,81%"));
assert(ipca.includes("Meta / teto"), "apoio IPCA");
// Ibovespa/Dólar: semana inicial com seta+sinal na cor da
// convenção do site; distância da máxima de 5 anos no rodapé.
assert(ibov.includes("+2,14%") && ibov.includes("em 7 dias"));
assert(ibov.includes("Da máxima de 5 anos") && ibov.includes("−20,6%"));
assert(dolar.includes('class="cai">▼ −2,13%'),
  "dólar caindo é vermelho (convenção do site)");
assert(dolar.includes("Diferencial BR–EUA 10a") &&
  dolar.includes("9,00 p.p."), "apoio Dólar");
assert(!dolar.includes("dólar mais barato"),
  "selo repetia a direção do movimento");
// CDI presente: não vira prazo do seletor nem apoio inventado
// no card-número (segue na grade de indicadores).
const d2 = JSON.parse(JSON.stringify(d));
const cdiT = d2.indicadores.find((i) => i.nome === "CDI 12 meses");
cdiT.valor = "14,50%"; cdiT.valor_curto = "14,50%";
const selic2 = telaHoje(d2).split('<section class="big4">')[1]
  .split('<div class="card big hh-card">')[1];
assert(!selic2.includes("14,50%"), "CDI fora do card Selic");
assert(!selic2.includes('data-prazo="cdi"'), "CDI não é prazo");
// Escada do ciclo (exportador): sustenta os prazos do fallback,
// sem gráfico de escada empilhado no big4.
const selicT = d2.indicadores.find((i) => i.nome === "Meta Selic");
selicT.escada = {inicio: "2024-05-09", fim: "2026-12-23", meses: 32,
  rotulo: "ciclo de alta da Selic, desde a mínima de 10,50% (09/05/2024)",
  degraus: [["2024-05-09", 10.5], ["2025-06-19", 15],
            ["2026-09-17", 13.75], ["2026-12-23", 13.75]]};
const selic3 = telaHoje(d2).split('<section class="big4">')[1]
  .split('<div class="card big hh-card">')[1];
assert(!selic3.includes("gráfico · escada"), "escada não é gráfico no H");
assert(selic3.includes("na última mudança · 17/09/2026"));
assert(selic3.includes("10,50%") && selic3.includes("15,00%"));
// Didáticos dólar/Ibovespa: seletor sem repetir o nível do big4.
const did = cardsBrasilHTML(d);
for (const rot of ["Dólar · PTAX venda", "Ibovespa"]) {
  const card = did.split(rot)[1].split("</article>")[0];
  assert(!card.includes("cb-num"), rot + " repetiu o nível do big4");
  assert(card.includes("hh-seg"), rot + " com seletor H");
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
    # Híbrido H: trilha grossa, prazo null riscado, rodapé com
    # fio, gradiente terminal premium; CSS morto dos chips e do
    # gráfico empilhado fora.
    assert ".hh-trilha{position:relative;height:10px" in css
    assert ".hh-seg-btn:disabled" in css and \
        "text-decoration:line-through" in css
    assert ".hh-apoio+.hh-apoio{border-left" in css
    assert "linear-gradient(165deg,#131d31,#0d1526 60%)" in css
    assert ".cb-chip" not in css and ".big-grafico" not in css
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
    # Ação/alerta mantém âmbar: botão, evitar.
    assert ".btn{background:var(--ambar)" in css
    assert ".resp-evitar b{color:var(--ambar)" in css
    assert (ROOT / "front/app-js.txt").read_text(encoding="utf-8") == app
