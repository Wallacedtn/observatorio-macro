"""Frente 2 (23/12/2026): big4 no padrão dos cards didáticos.

Selic/IPCA/Ibovespa/Dólar na gramática cb-* (rótulo, número+unidade,
ref., chips, leitura âmbar curta, faixa onde não duplica, gráfico
com janela declarada). Divisão de função: big4 = número do dia;
"O que mexe com o Brasil" = ensino — dólar/Ibovespa sem faixa nem
tendência repetidas no big4, fato uma vez.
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
  assert(c.includes("gráfico:"), "janela do gráfico declarada");
  assert(!c.includes('class="ctx"'), "ctx antigo fora");
  assert(!c.includes('class="ref-det"'), "ref-det antigo fora");
}
// Selic: fato uma vez (data cheia), mecanismo genérico fora,
// faixa histórica com janela declarada.
assert(selic.includes("nesse nível desde 17/09/2026"));
assert(!selic.includes("parada desde"), "parada desde duplicava a ref.");
assert(!selic.includes("pós-fixado acompanha"),
  "mecanismo genérico é ensino, não número do dia");
assert(selic.includes("faixa: 4 anos") && selic.includes("10,50%"));
// Ajuste final 23/12 (mesmo corte da frente 3): "parte alta da
// faixa" repetia barra+marcador+pontas — leitura da Selic sai.
assert(!selic.includes("parte alta da faixa"),
  "posição na faixa já está no marcador");
assert(!selic.includes("cb-ctx"), "Selic sem leitura âmbar");
assert(selic.includes("dia <b>sem mudança</b>"));
// IPCA: teto da meta é comparação que a faixa histórica não diz —
// fica, sem rótulo; delta em chip, faixa declarada.
assert(ipca.includes("Acima do teto (4,50%)."));
assert(ipca.includes("vs mês anterior") && ipca.includes("+0,19 p.p."));
assert(ipca.includes("faixa: 4 anos") && ipca.includes("3,16%"));
assert.strictEqual(ipca.split("Acima do teto").length - 1, 1);
// Ibovespa/Dólar: dia/semana em chip neutro com seta+sinal; faixa e
// tendência ficam no card didático, não repetem aqui.
assert(ibov.includes("dia") && ibov.includes("−0,86%"));
assert(ibov.includes("semana") && ibov.includes("+2,14%"));
assert(ibov.includes("máxima 5a"), "distância da máxima fica no big4");
assert(ibov.includes("cb-ctx"), "leitura da máxima fica, sem rótulo");
// Nenhum card do big4 carrega o rótulo cortado na frente 3.
for (const c of cards)
  assert(!c.includes("Nível:"), "rótulo de nível fora do big4");
assert(!ibov.includes('class="barra"'), "faixa do Ibovespa é do didático");
assert(dolar.includes("−0,22%") && dolar.includes("−2,13%"));
assert(!dolar.includes('class="barra"'), "faixa do dólar é do didático");
assert(!dolar.includes("cb-ctx"), "leitura do dólar é do didático");
assert(!dolar.includes("dólar mais barato"),
  "selo repetia a direção do chip do dia");
// Cor de direção do bloco é a do gráfico da janela declarada:
// chip dia/semana neutro, número da janela colorido embaixo dele.
assert(ibov.includes('class="neutro-txt">▼ −0,86%'));
assert(ibov.includes("30 pregões:") && ibov.includes('class="cai"'));
assert(dolar.includes("30 pregões:") && dolar.includes('class="sobe"'));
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
    assert "@media(max-width:1020px){.big4{" in css
    assert (ROOT / "front/app-js.txt").read_text(encoding="utf-8") == app
