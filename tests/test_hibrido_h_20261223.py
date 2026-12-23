"""Híbrido H (Wallace 23/12/2026): base E terminal premium +
barrinha G (trilha 10px, marcador rotulado) + seletor segmentado
de prazo em todos os cards (big4 e didáticos "O que mexe com o
Brasil"), substituindo chips de horizonte e gráfico/faixa
empilhados. Nota metodológica fora da face (método no clique ⓘ).

Interface consumida defensivamente: mudou[]/overnight[] com
`janelas` {dia,semana,mes,mes_ant,ano,m12} (null ou {delta,
faixa|null, sufixo?}), veredito.selic_janelas {decisao,ano,m12,
ciclo}, veredito.ipca_janelas {mes,ano,m12,a4},
veredito.proximo_copom {inicio,fim,decisao,fonte} e
veredito.apoio_big4 {diferencial_br_eua_10a {valor_bp,
referencia}, ibovespa_maxima_5a {valor,data,distancia_pct},
breakeven_5a {valor,referencia}} (null sem fonte aprovada;
apoio manda, derivação antiga é só fallback). Prazo null = botão riscado
disabled "sem observação nesta janela". Estado inicial semana
(Selic decisão, IPCA 12 meses); variação e faixa mudam juntas;
seletor independente por card. JSON antigo sem janelas degrada
com horizontes/faixa_12m/escada/spark, sem quebrar.

Cor de direção: convenção atual do site (verde subiu, vermelho
caiu, em tudo) — dólar caindo é vermelho, não o verde do
protótipo. Âmbar só ação/alerta (foco do botão).
"""
import shutil
import subprocess
from pathlib import Path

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


def test_app_js_identico_ao_txt_e_css_do_hibrido():
    assert (ROOT / "front/app.js").read_bytes() == \
        (ROOT / "front/app-js.txt").read_bytes(), \
        "app.js e app-js.txt idênticos byte a byte"
    css = (ROOT / "front/app.css").read_text()
    assert ".hh-trilha{position:relative;height:10px" in css, \
        "trilha grossa de 10px (barrinha G)"
    assert "linear-gradient(165deg,#131d31,#0d1526 60%)" in css, \
        "gradiente terminal premium (base E)"
    assert ".hh-card::before" in css, "fio de luz no topo"
    assert ".hh-seg-btn:disabled" in css and \
        "text-decoration:line-through" in css, "prazo null riscado"
    assert ".hh-apoio+.hh-apoio{border-left" in css, \
        "rodapé com 2 apoios divididos por fio"


def test_big4_e_didaticos_com_janelas_do_exportador():
    roda(r"""
eval(app + `
;const assert = require("assert");
const d = JSON.parse(fs.readFileSync("front/dados.json", "utf8"));
const F = (min, max, posicao, rotulo) => ({min, max, posicao, rotulo});
const J = (delta, faixa, sufixo) => ({delta, faixa: faixa || null, sufixo});
const mudou = Object.fromEntries(d.mudou.map((m) => [m.rotulo, m]));
const ov = Object.fromEntries(d.overnight.map((r) => [r.ativo, r]));
d.veredito.proximo_copom = "26–27/01";
d.veredito.selic_janelas = {
  decisao: J(0, F(10.50, 15.00, 72, "faixa 4 anos")),
  ano: J(-1.25, F(13.75, 15.00, 0, "faixa 2026"), "em 2026 até aqui"),
  m12: J(-1.25, F(13.75, 15.00, 0, "faixa 12 meses")),
  ciclo: J(3.25, F(10.50, 15.00, 72, "ciclo de alta"))};
d.veredito.ipca_janelas = {
  mes: J(0.36, F(-0.32, 0.88, 57, "meses do ano"),
    "em nov/2026 · mês fechado divulgado"),
  ano: J(4.10, F(0.36, 4.10, 100, "acumulado 2026"),
    "acumulado em 2026 até nov/2026"),
  m12: J(0.36, F(3.81, 4.82, 100, "faixa 12 meses")),
  a4: J(1.66, F(3.16, 5.90, 61, "faixa 4 anos"))};
mudou["Ibovespa"].janelas = {
  dia: J(-0.86, F(158142, 209067, 15, "faixa 12 meses")),
  semana: J(2.14, F(158142, 209067, 15, "faixa 12 meses")),
  mes: J(-0.26, F(162466, 174631, 29, "faixa dez/2026"),
    "em dez/2026 até aqui"),
  mes_ant: J(1.20, F(160000, 170000, 50, "faixa nov/2026"),
    "em nov/2026 · mês fechado"),
  ano: J(5.10, F(158142, 209067, 15, "faixa 2026"),
    "em 2026 até aqui"),
  m12: J(4.93, F(158142, 209067, 15, "faixa 12 meses"))};
mudou["Dólar PTAX venda"].janelas = {
  dia: J(-0.22, F(4.90, 5.97, 71, "faixa 12 meses")),
  semana: J(-2.13, F(4.90, 5.97, 71, "faixa 12 meses")),
  mes: J(-5.26, F(5.59, 5.88, 23, "faixa dez/2026"),
    "em dez/2026 até aqui"),
  mes_ant: J(-1.00, F(5.60, 5.95, 30, "faixa nov/2026"),
    "em nov/2026 · mês fechado"),
  ano: J(-2.00, F(4.90, 5.97, 71, "faixa 2026"),
    "em 2026 até aqui"),
  m12: J(1.66, F(4.90, 5.97, 71, "faixa 12 meses"))};
mudou["Prefixada 10a (ANBIMA)"].janelas = {
  dia: J(-0.10, F(13.20, 15.03, 44, "faixa 12 meses")),
  semana: null, mes: null, mes_ant: null, ano: null,
  m12: J(-0.04, F(13.20, 15.03, 44, "faixa 12 meses"))};
mudou["IPCA+ 5a (ANBIMA)"].janelas = {
  dia: J(-0.05, F(6.80, 7.90, 49, "faixa 12 meses")), semana: null,
  mes: J(-0.18, F(7.10, 7.62, 46, "faixa do mês")),
  m12: J(0.42, F(6.80, 7.90, 49, "faixa 12 meses"))};
for (const [ativo, dia, sem] of [["UST 10a", 0, 0.17],
    ["Petróleo Brent", 0.30, 9.27], ["VIX", 2.06, -31.69]])
  ov[ativo].janelas = {
    dia: J(dia, F(1, 2, 50, "faixa 12 meses")),
    semana: J(sem, F(1, 2, 50, "faixa 12 meses")),
    mes: J(0.5, F(1, 2, 50, "faixa do mês")),
    m12: J(1.5, F(1, 2, 50, "faixa 12 meses"))};
ov["Petróleo Brent"].por_que_hoje = {resumo: "Estoque sobe",
  fonte: "InfoMoney", hora: "14:16", data: "23/12/2026", url: ""};
d.overnight.push({grupo: "Commodities",
  ativo: "Minério de ferro 62% Fe", valor: "US$ 108",
  variacao_pct: "+0,85%", referencia: "22/12/2026", parcial: false,
  semana: "+1,90% na semana (vs 15/12)", spark: [],
  janelas: {dia: J(0.85, F(88, 124, 56, "faixa 12 meses")),
    semana: J(1.90, F(88, 124, 56, "faixa 12 meses")),
    mes: J(3.40, F(101, 112, 64, "faixa do mês")),
    m12: J(6.20, F(88, 124, 56, "faixa 12 meses"))}});
d.mudou.push(
  {rotulo: "DI futuro jan/2028 (B3)", valor: "13,10%",
   delta: "-8 bp vs pregão anterior", referencia: "22/12/2026",
   janelas: {dia: J(-0.08, F(12.4, 14.6, 32, "faixa 12 meses")),
     semana: J(-0.22, F(12.4, 14.6, 32, "faixa 12 meses")),
     mes: J(-0.45, F(13.02, 13.88, 9, "faixa do mês")),
     m12: J(-0.90, F(12.4, 14.6, 32, "faixa 12 meses"))}},
  {rotulo: "DI futuro jan/2031 (B3)", valor: "13,85%",
   delta: "-11 bp vs pregão anterior", referencia: "22/12/2026",
   janelas: {dia: J(-0.11, F(13.1, 15.2, 36, "faixa 12 meses")),
     semana: J(-0.30, F(13.1, 15.2, 36, "faixa 12 meses")),
     mes: null,
     m12: J(-0.35, F(13.1, 15.2, 36, "faixa 12 meses"))}},
  {rotulo: "IFIX", valor: "3.412",
   delta: "+0,42% vs pregão anterior", referencia: "22/12/2026",
   janelas: {dia: J(0.42, F(2980, 3520, 80, "faixa 12 meses")),
     semana: J(1.35, F(2980, 3520, 80, "faixa 12 meses")),
     mes: J(2.10, F(3310, 3455, 70, "faixa do mês")),
     m12: J(8.60, F(2980, 3520, 80, "faixa 12 meses"))}});
const html = telaHoje(d);
const big4 = html.split('<section class="big4">')[1]
  .split("</section>")[0];
const cards = big4.split('<div class="card big hh-card">').slice(1);
assert.strictEqual(cards.length, 4, "big4 com 4 cards");
const [selic, ipca, ibov, dolar] = cards;
// Gramática H nos quatro; chips/gráfico/nota metodológica fora.
for (const c of cards) {
  assert(c.includes("hh-seg"), "seletor segmentado");
  assert(c.includes("hh-trilha"), "barrinha G");
  assert(c.includes("hh-marcador"), "marcador rotulado");
  assert(c.includes("hh-apoios"), "rodapé de apoios");
  assert(!c.includes("cb-chip"), "chip de horizonte saiu");
  assert(!c.includes("spark"), "gráfico empilhado saiu");
}
assert(!html.includes("big4-regra"), "nota do gráfico fora da face");
assert(!html.includes("Chips de movimento"),
  "nota metodológica dos chips fora da face");
// Prazos no ritmo da série + estado inicial.
const on = (c) => (c.match(/hh-seg-btn on" data-prazo="(\\w+)"/) || [])[1];
assert(selic.includes('data-prazo="decisao"') &&
  selic.includes('data-prazo="ano"') &&
  selic.includes('data-prazo="ciclo"'), "Selic decisão·ano·12m·ciclo");
assert.strictEqual(on(selic), "decisao", "Selic abre na decisão");
assert(ipca.includes('data-prazo="ano"') &&
  ipca.includes("mês fech."), "IPCA mês fechado·ano·12m·4 anos");
assert.strictEqual(on(ipca), "m12", "IPCA abre em 12 meses");
assert.strictEqual(on(ibov), "semana", "Ibovespa abre na semana");
assert.strictEqual(on(dolar), "semana", "Dólar abre na semana");
// Delta + marcador iniciais; cor na convenção do site.
assert(selic.includes("sem mudança") &&
  selic.includes("na última decisão"), "Selic decisão sem mudança");
assert(ipca.includes("+0,36 p.p.") && ipca.includes("era 4,46%"),
  "IPCA 12m com era exato");
assert(ipca.includes("no topo · acima do teto"),
  "marcador IPCA no topo e acima do teto");
assert(ibov.includes("+2,14%") && ibov.includes("parte baixa"),
  "Ibovespa semana + parte baixa");
assert(dolar.includes('class="cai">▼ −2,13%'),
  "dólar caindo é vermelho (convenção do site, não a do protótipo)");
// Rodapé: 2 apoios reais por card.
assert(selic.includes("Juro real esperado") &&
  selic.includes("7,87% a.a.") &&
  selic.includes("Focus · Selic fim/2027") &&
  selic.includes("Copom 26–27/01"), "apoios Selic");
assert(ipca.includes("Meta / teto") &&
  ipca.includes("Inflação embutida 5a") &&
  ipca.includes("6,04%"), "apoios IPCA");
assert(ibov.includes("Da máxima de 5 anos") &&
  ibov.includes("−20,6%") &&
  ibov.includes("Posição na faixa de 12m") && ibov.includes("da faixa · 0 piso"), "apoios Ibovespa");
assert(dolar.includes("Focus · câmbio fim/2027") &&
  dolar.includes("R$ 5,55") &&
  dolar.includes("Diferencial BR–EUA 10a") &&
  dolar.includes("9,00 p.p."), "apoios Dólar");
// Método no clique ⓘ.
assert(selic.includes("ritmo da série"), "método Selic no ⓘ");
assert(dolar.includes("Prazo riscado não tem observação"),
  "método no ⓘ");
// Didáticos: 10 cards, todos com seletor; ensino preservado.
const grade = html.split('<div class="cb-grade">')[1];
const did = grade.split('<article class="cb-card hh-card').slice(1);
assert.strictEqual(did.length, 10, "10 didáticos");
for (const c of did) {
  assert(c.includes("hh-seg"), "didático com seletor");
  assert(c.includes("O que é") && c.includes("Por que mexe com o Brasil") &&
    c.includes("E daí pro cliente") && c.includes("Muda a leitura se"),
    "ensino preservado");
  assert(!c.includes("cb-chip"), "chip fora do didático");
}
const [pre, real, dolarD, ibovD] = did;
// Prazo null: riscado, disabled, title — e inicial cai pro dia.
assert(pre.includes('data-prazo="semana" disabled ') &&
  pre.includes('title="sem observação nesta janela"'),
  "pré semana riscada");
assert(pre.includes('data-prazo="mes" disabled'), "pré mês riscado");
assert.strictEqual(on(pre), "dia", "sem semana, abre no dia");
assert(real.includes("inflação embutida <b>6,04% a.a.</b>"),
  "extra embutida preservado sem chip");
// Dólar/Ibovespa didáticos: seletor sem repetir o nível do big4.
assert(!dolarD.includes("cb-num") && dolarD.includes("hh-seg"),
  "dólar didático sem nível, com seletor");
assert(!ibovD.includes("cb-num") && ibovD.includes("hh-seg"),
  "Ibovespa didático sem nível, com seletor");
assert(grade.includes("Por que hoje:"), "Por que hoje preservado");
assert(grade.includes("cb-largo"), "DI/IFIX largos");
`);
""")


def test_clique_troca_delta_e_faixa_juntos_e_independente():
    roda(r"""
eval(app + `
;const assert = require("assert");
// Marcador derivado da posição.
assert.strictEqual(marcadorH(0), "no piso");
assert.strictEqual(marcadorH(100), "no topo");
assert.strictEqual(marcadorH(15), "parte baixa");
assert.strictEqual(marcadorH(50), "meio da faixa");
assert.strictEqual(marcadorH(71), "parte alta");
assert.strictEqual(marcadorH(100, "acima do teto"),
  "no topo · acima do teto");
// Seletor isolado: clique troca delta+faixa e o botão ativo.
const F = (min, max, posicao, rotulo) => ({min, max, posicao, rotulo});
const html = seletorHTMLH({prazos: PRAZOS_H.diario, inicial: "semana",
  unidade: "%", fmtPonta: (v) => fmt(v),
  janelas: {dia: {delta: -0.22, faixa: F(4.90, 5.97, 71, "faixa 12 meses")},
    semana: {delta: -2.13, faixa: F(4.90, 5.97, 71, "faixa 12 meses")},
    mes: null, mes_ant: null, ano: null,
    m12: {delta: 1.66, faixa: F(4.90, 5.97, 71, "faixa 12 meses")}}});
assert(html.includes('data-prazo="mes" disabled ') &&
  html.includes('title="sem observação nesta janela"'),
  "mês null riscado");
assert(html.includes("−2,13%"), "abre na semana");
assert(html.includes("mês ant.") && html.includes("hh-seg-6"),
  "seis prazos com rótulo curto em duas linhas");
assert(html.includes('aria-label="mês passado fechado'),
  "nome inteiro no aria");
const id = html.match(/data-hh="(hh-\\d+)"/)[1];
const botoes = ["dia", "semana", "mes", "mes_ant", "ano", "m12"].map((p) => ({
  dataset: {prazo: p}, attrs: {},
  classList: {on: p === "semana",
    toggle(cls, v) { if (cls === "on") this.on = v; }},
  setAttribute(k, v) { this.attrs[k] = v; }}));
const deltaEl = {innerHTML: ""}, faixaEl = {innerHTML: ""};
const raiz = {dataset: {hh: id},
  querySelectorAll: () => botoes,
  querySelector: (s) => s === ".hh-delta" ? deltaEl : faixaEl};
assert.strictEqual(aplicarPrazoH(raiz, "mes"), false,
  "prazo null não aplica");
assert.strictEqual(aplicarPrazoH(raiz, "m12"), true);
assert(deltaEl.innerHTML.includes("+1,66%"), "delta trocou junto");
assert(faixaEl.innerHTML.includes("faixa 12 meses") &&
  faixaEl.innerHTML.includes("parte alta"), "faixa trocou junto");
assert(botoes[5].classList.on && !botoes[1].classList.on,
  "botão ativo trocou");
assert.strictEqual(botoes[5].attrs["aria-pressed"], "true");
// Delta sem faixa e faixa sem delta degradam sem quebrar.
const semFaixa = seletorHTMLH({prazos: PRAZOS_H.diario,
  inicial: "semana", unidade: "%", fmtPonta: (v) => fmt(v),
  janelas: {dia: null, semana: {delta: 1.0, faixa: null},
    mes: null, mes_ant: null, ano: null, m12: null}});
assert(semFaixa.includes("hh-faixa-vazia"), "sem faixa, espaço vazio");
const semDelta = janelaNormH({delta: null,
  faixa: F(1, 2, 50, "faixa 12 meses")});
assert(semDelta && semDelta.delta === null, "faixa sem delta existe");
assert.strictEqual(janelaNormH(null), null);
assert.strictEqual(janelaNormH({delta: null, faixa: null}), null);
assert.strictEqual(seletorHTMLH({prazos: PRAZOS_H.diario,
  inicial: "semana", unidade: "%", fmtPonta: (v) => fmt(v),
  janelas: {dia: null, semana: null, mes: null, mes_ant: null, ano: null, m12: null}}), "",
  "sem janela nenhuma, sem seletor");
`);
""")


def test_json_antigo_sem_janelas_degrada_sem_quebrar():
    roda(r"""
eval(app + `
;const assert = require("assert");
const d = JSON.parse(fs.readFileSync("front/dados.json", "utf8"));
// Edição local é antiga: sem janelas, sem horizontes, sem
// faixa_12m nos mudou, sem DI/IFIX/minério.
assert(!d.veredito.selic_janelas && !d.mudou[0].janelas);
const html = telaHoje(d);
const big4 = html.split('<section class="big4">')[1]
  .split("</section>")[0];
const cards = big4.split('<div class="card big hh-card">').slice(1);
assert.strictEqual(cards.length, 4, "big4 renderiza no JSON antigo");
const [selic, ipca, ibov, dolar] = cards;
for (const c of cards) assert(c.includes("hh-seg"),
  "seletor presente via fallback");
// Selic: escada sustenta decisão (última mudança datada), 12m e
// ciclo — sem afirmar manutenção que o JSON não traz.
assert(selic.includes("na última mudança · 17/09/2026"),
  "fallback Selic declara a última mudança");
const todosDeltas = Object.values(HH_DADOS)
  .flatMap((x) => Object.values(x).map((v) => v.delta)).join(" ");
assert(todosDeltas.includes("era 15,00%"), "12m da escada com era");
// IPCA: mês e 12m do spark; 4 anos sem delta = riscado.
assert(ipca.includes('data-prazo="a4" disabled'),
  "IPCA 4 anos riscado no JSON antigo");
assert(ipca.includes("no topo · acima do teto"),
  "marcador IPCA do spark");
// Dólar/Ibovespa: dia/semana/mês dos textos+spark, 12m riscado,
// faixa de contexto do spark rotulada.
assert(dolar.includes("faixa dos últimos ~30 dias"), "faixa do spark rotulada");
assert(dolar.includes('data-prazo="m12" disabled'),
  "12m sem observação é riscado, não zero");
assert(ibov.includes("hh-apoios-um") || ibov.includes("hh-apoios"),
  "apoio sem campo some sem quebrar o rodapé");
// Didáticos presentes degradam; ausentes seguem declarados.
const grade = html.split('<div class="cb-grade">')[1];
assert(grade.includes("hh-seg"), "didático com seletor no antigo");
assert(grade.includes("Sem dado nesta edição"),
  "ausência declarada uma vez");
assert(!html.includes("cb-chip"), "nenhum chip no JSON antigo");
`);
""")


def test_interface_exportador_copom_objeto_e_apoio_big4():
    # Forma real do exportador (integração 23/12): proximo_copom
    # é objeto do calendário BCB e apoio_big4 é estruturado —
    # nenhum campo órfão, nenhum nome divergente.
    roda(r"""
eval(app + `
;const assert = require("assert");
const d = JSON.parse(fs.readFileSync("front/dados.json", "utf8"));
d.veredito.proximo_copom = {inicio: "26/01/2027", fim: "27/01/2027",
  decisao: "27/01/2027", fonte: "calendário do BCB (agenda coletada)"};
d.veredito.apoio_big4 = {
  diferencial_br_eua_10a: {valor_bp: 900, referencia: "22/12/2026"},
  ibovespa_maxima_5a: {valor: 209067, data: "09/10/2026",
    distancia_pct: -20.6},
  breakeven_5a: {valor: 6.04, referencia: "22/12/2026"}};
const html = telaHoje(d);
assert(html.includes("Copom 26–27/01"), "intervalo da reunião");
assert(!html.includes("Copom 26/01/2027"), "não é só o 1º dia");
assert(html.includes("9,00 p.p.") &&
  html.includes("prêmio do juro longo · 22/12"),
  "diferencial valor_bp -> p.p. com referência");
assert(html.includes("−20,6%") &&
  html.includes("209.067 em 09/10/2026"), "máxima 5a estruturada");
assert(html.includes("Inflação embutida 5a") &&
  html.includes("6,04%") && html.includes("curva ANBIMA 22/12"),
  "breakeven estruturado com referência");
// Apoio null (base fora da leitura) não apaga o fallback antigo.
d.veredito.apoio_big4 = {diferencial_br_eua_10a: null,
  ibovespa_maxima_5a: null, breakeven_5a: null};
const html2 = telaHoje(d);
assert(html2.includes("9,00 p.p.") && html2.includes("6,04%"),
  "fallback sem apoio_big4");
// Sem proximo_copom, sub do Focus volta ao boletim (sem invenção).
d.veredito.proximo_copom = null;
assert(!telaHoje(d).includes("Copom 26"), "sem Copom inventado");
`);
""")
