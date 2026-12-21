"use strict";
/* Observatório Macro — protótipo simples aprovado pelo Wallace (20/12/2026).
   Número grande, selo curto, barrinha histórica, pouco texto.
   Ausência simplesmente não aparece. Sem tooltip.
   Montador de mensagem: objetivo + tipo + produto digitado + nome,
   gerando ao vivo com os números do dia. */
const $ = (s, el) => (el || document).querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g,
  (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const semBp = (t) => String(t || "").replace(/(\d+(?:\.\d{3})*)\s*bp/g,
  (_, n) => (parseFloat(n.replace(".", "")) / 100).toFixed(2).replace(".", ",") + " p.p.");
const parseNum = (t) => {
  if (t == null) return null;
  if (typeof t === "number") return Number.isFinite(t) ? t : null;
  const m = String(t).match(/-?\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\d+(?:,\d+)?/);
  if (!m) return null;
  const v = Number(m[0].replace(/\./g, "").replace(",", "."));
  return Number.isFinite(v) ? v : null;
};
const fmt = (v, d = 2) => v == null ? "—" :
  v.toLocaleString("pt-BR", {minimumFractionDigits: d, maximumFractionDigits: d});

/* ---------- camada simples: usa campos novos, deriva dos antigos ---------- */
const NOME_CURTO = {
  "Meta Selic": "Selic", "Breakeven 5a (Fisher)": "Inflação que o mercado espera (5 anos)",
  "PTAX venda": "Dólar", "ANBIMA 10a": "Juro longo Brasil 10a",
  "Diferencial BR–EUA 10a": "Diferença de juro BR–EUA", "UST 10a": "Juro EUA 10a",
  "IBC-Br mensal": "Atividade mensal", "Indústria PIM m/m": "Indústria",
  "Serviços PMS m/m": "Serviços", "Varejo PMC m/m": "Varejo",
  "Desemprego PNAD": "Desemprego", "Primário 12m gov. central": "Contas do governo 12m",
  "Balança comercial mês": "Balança comercial", "Juros às famílias (PF)": "Juros às famílias",
  "VIX": "Medo global (VIX)", "PIB t/t": "PIB do trimestre",
  "Crédito / PIB": "Crédito na economia",
};
function barraDe(tile) {
  if (typeof tile.barra === "number") return tile.barra;
  const m = String(tile.contexto || "").match(/[Pp]ercentil\s+(\d+(?:,\d+)?)/);
  if (m) return Math.max(2, Math.min(98, Math.round(parseNum(m[1]))));
  if (/menor leitura da janela/.test(tile.contexto || "")) return 2;
  if (/maior leitura da janela/.test(tile.contexto || "")) return 98;
  return null;
}
function seloDe(tile, valor, barra) {
  const genericos = ["equilíbrio alto", "equilíbrio baixo", "mercado precifica",
    "acima do teto da meta", "perto das máximas",
    "longe das máximas", "medo baixo", "parada desde set"];
  if (tile.selo && !genericos.includes(tile.selo)) return tile.selo;
  if (valor == null) return "";
  const n = tile.nome, d = parseNum(tile.delta);
  const sinalDelta = String(tile.delta || "").trim().startsWith("-") && d != null ? -Math.abs(d) : d;
  if (n === "IPCA 12 meses") return valor > 4.5 ? "acima do teto (4,50%)" : valor >= 1.5 ? "dentro da meta (teto 4,50%)" : "abaixo da meta (piso 1,50%)";
  if (n === "IPCA do mês") return valor > 0.37 ? "acima do ritmo do teto" : valor <= 0.25 ? "ritmo da meta" : "inflação do mês";
  if (n === "IPCA-15 do mês") return "prévia da inflação";
  if (n === "Meta Selic") {
    const m = String(tile.leitura || "").match(/sem mudança desde \d{2}\/(\d{2})\/(\d{4})/);
    const meses = ["jan","fev","mar","abr","mai","jun","jul","ago","set","out","nov","dez"];
    return m ? `parada desde ${meses[Number(m[1]) - 1]}/${m[2]}` : "taxa básica";
  }
  if (n === "CDI 12 meses") return "pós-fixado em 12 meses";
  if (n.startsWith("Breakeven")) return valor > 4.5 ? "acima do teto (4,50%)" : valor >= 3 ? "acima da meta (3%)" : "abaixo da meta (3%)";
  if (n === "PTAX venda") return !sinalDelta ? "dólar oficial" : sinalDelta < 0 ? "dólar mais barato" : "dólar mais caro";
  if (n === "Ibovespa") {
    const m = String(tile.leitura || "").match(/máxima de 5 anos \(([\d.]+) em (\d{2}\/\d{2})\/\d{4}\)/);
    return m ? `máxima 5a: ${m[1]} (${m[2]})` : "bolsa brasileira";
  }
  if (n === "ANBIMA 10a") return barra >= 85 && barra != null ? "perto do topo da faixa" : barra <= 15 && barra != null ? "perto do fundo da faixa" : "juro de 10 anos";
  if (n.startsWith("Diferencial")) return barra <= 15 && barra != null ? "perto do mínimo recente" : barra >= 85 ? "perto do máximo recente" : "prêmio pelo risco Brasil";
  if (n === "UST 10a") return barra >= 85 && barra != null ? "perto do topo da faixa" : barra <= 15 && barra != null ? "perto do fundo da faixa" : "juro americano";
  if (n === "VIX") return valor < 20 ? "medo baixo (<20)" : valor < 30 ? "atenção (20–30)" : valor < 40 ? "medo alto (30–40)" : "medo extremo (>40)";
  if (n === "Desemprego PNAD") return barra <= 15 && barra != null ? "perto do mínimo histórico" : barra >= 85 ? "desemprego alto" : "mercado de trabalho";
  if (n === "Dívida bruta") return barra >= 85 && barra != null ? "perto do recorde" : "dívida do governo";
  if (n.startsWith("Primário")) return valor < 0 ? "déficit em 12 meses" : "superávit em 12 meses";
  if (n.startsWith("Balança")) return valor >= 0 ? "superávit no mês" : "déficit no mês";
  if (n === "Inadimplência total") return barra >= 85 && barra != null ? "no topo da faixa" : barra <= 15 && barra != null ? "perto do fundo da faixa" : "atraso no crédito";
  if (n.startsWith("Juros às famílias")) return barra >= 85 && barra != null ? "perto do topo da faixa" : barra <= 15 && barra != null ? "perto do fundo da faixa" : "custo do crédito";
  if (n === "Crédito / PIB") return barra >= 85 && barra != null ? "perto do topo da faixa" : "tamanho do crédito";
  const rot = {"IBC-Br mensal":"atividade","PIB t/t":"economia","Indústria PIM m/m":"indústria","Serviços PMS m/m":"serviços","Varejo PMC m/m":"varejo"}[n];
  if (rot) {
    if (valor < 0) return rot === "economia" ? "economia encolheu" : rot === "serviços" ? "serviços caíram" : rot === "varejo" ? "varejo caiu" : `${rot} caiu`;
    if (valor > 0) return rot === "serviços" ? "serviços cresceram" : rot === "varejo" ? "varejo cresceu" : `${rot} cresceu`;
    return rot === "atividade" ? "atividade quase parada" : rot === "serviços" ? "serviços estáveis" : `${rot} estável`;
  }
  return "";
}
/* Combinado Wallace 21/12, sem desvio: verde subiu, vermelho caiu,
   em tudo. Gráfico com CAMINHO real (não reta de 2 pontos): diário
   últimos 30 pregões, mensal últimos 12 meses, trimestral últimos
   8 trimestres. Cor do gráfico = variação dessa janela, e o número
   embaixo do gráfico é essa mesma variação, rotulada. O delta vs
   anterior (e dia/semana nos cards) vai neutro com seta ▲▼, pra
   uma cor de direção por bloco. JSON antigo (spark
   amostrado 90 pregões/24 meses/24 trimestres) é recortado pra mesma
   janela; exportador novo já manda o caminho exato com ponto-base. */
function caminhoDe(tile) {
  const s = (Array.isArray(tile.spark) ? tile.spark : [])
    .filter((x) => typeof x === "number" && Number.isFinite(x));
  const j = tile.spark_janela || "";
  if (/30 pregões/.test(j)) return {pontos: s.slice(-31), rotulo: "30 pregões"};
  if (/pregões/.test(j)) return {pontos: s.slice(-13), rotulo: "30 pregões"}; // amostrado antigo
  if (/meses/.test(j)) return {pontos: s.slice(-13), rotulo: "12 meses"};
  if (/trimestres/.test(j)) return {pontos: s.slice(-9), rotulo: "8 trimestres"};
  return {pontos: [], rotulo: ""};
}
function janelaDeltaDe(tile, caminho, delta) {
  const v = caminho.pontos;
  if (v.length < 2) return null;
  const a = v[0], b = v[v.length - 1];
  if (a === b) return null; // sem direção líquida na janela: sem número
  let valor, texto;
  if (/bp/.test(delta || "")) {
    valor = /^Diferencial/.test(tile.nome) ? b - a : (b - a) * 100;
    texto = `${fmt(Math.abs(valor), 0)} bp`;
  } else if (/bi/.test(delta || "")) {
    valor = b - a; texto = `${fmt(Math.abs(valor), 1)} bi`;
  } else if (/%/.test(delta || "") && a > 0) {
    valor = (b / a - 1) * 100; texto = `${fmt(Math.abs(valor))}%`;
  } else { // p.p. (inclui CDI acumulado e "sem mudança")
    valor = b - a; texto = `${fmt(Math.abs(valor))} p.p.`;
  }
  return {valor, texto: (valor > 0 ? "+" : "-") + texto,
          cls: valor > 0 ? "sobe" : "cai",
          seta: valor > 0 ? "▲" : "▼"};
}
function sparkDeltaDe(tile, valor, delta) {
  if (Array.isArray(tile.spark_delta) && tile.spark_delta.length >= 2)
    return tile.spark_delta;
  if (valor == null) return [];
  if (delta === "em 12 meses") return valor ? [0, valor] : [];
  const d0 = parseNum(delta);
  if (d0 == null || d0 === 0 || /sem mudança/.test(delta || "")) return [];
  const d = String(delta).trim().startsWith("-") ? -Math.abs(d0) : Math.abs(d0);
  let anterior;
  if (/%/.test(delta)) anterior = valor / (1 + d / 100);
  else if (/bp/.test(delta))
    anterior = /^Diferencial/.test(tile.nome) ? valor - d : valor - d / 100;
  else anterior = valor - d; // p.p., bi: mesma unidade do valor
  return anterior === valor ? [] : [anterior, valor];
}
function sparkSemanaDe(tile, valor) {
  const m = String(tile.leitura || "").match(/([+-][\d.,]+)% na semana/);
  if (!m || valor == null) return [];
  const d = parseNum(m[1]);
  if (d == null || d === 0) return [];
  const sinal = m[1].startsWith("-") ? -Math.abs(d) : Math.abs(d);
  return [valor / (1 + sinal / 100), valor];
}
function simples(tile) {
  const valor = parseNum(tile.valor);
  const barra = valor == null ? null : barraDe(tile);
  let delta = tile.delta_curto;
  if (delta == null) {
    delta = String(tile.delta || "").replace(" vs ant.", "").replace(" vs pregão anterior", "").trim();
    if (/^sem (alteração|mudança)/.test(delta)) delta = "sem mudança";
    else if (delta === "acumulado 12m") delta = "em 12 meses";
    else if (/fora da leitura|sem dado|sem Δ/.test(delta)) delta = "";
  }
  let prox = tile.proxima_curta;
  if (prox === undefined) {
    const m = String(tile.proxima || "").match(/(\d{2})\/(\d{2})\/\d{4}/);
    prox = m ? `${m[1]}/${m[2]}` : null;
  }
  let valorCurto = tile.valor_curto || tile.valor || "—";
  if (/^\d[\d.,]*\s*bp$/.test(String(valorCurto).trim()))
    valorCurto = fmt(parseNum(valorCurto) / 100) + " p.p."; // bp é jargão na face
  if (typeof delta === "string")
    delta = delta.replace(/([+-]?[\d.,]+)\s*bp/g, (m, n) =>
      (String(n).startsWith("-") ? "-" : String(n).startsWith("+") ? "+" : "") +
      fmt(Math.abs(parseNum(n)) / 100) + " p.p.");
  if ((tile.nome === "VIX" || tile.nome === "Ibovespa") && valor != null && !/pts/.test(valorCurto)) valorCurto += " pts";
  let referencia = tile.referencia_detalhe || "";
  if (!referencia && tile.nome === "IPCA 12 meses") referencia = "meta 3,00% · teto 4,50%";
  if (!referencia && tile.nome === "Meta Selic") {
    const m = String(tile.leitura || "").match(/sem mudança desde (\d{2}\/\d{2}\/\d{4})/);
    if (m) referencia = `nesse nível desde ${m[1]}`;
  }
  if (!referencia && tile.nome === "Ibovespa") {
    const m = String(tile.leitura || "").match(/([\d,]+)% (abaixo|acima) da máxima de 5 anos \(([\d.]+) em (\d{2}\/\d{2})\/\d{2}(\d{2})\)/);
    if (m) referencia = `máxima 5a ${m[3]} em ${m[4]}/${m[5]} · ${m[1]}% ${m[2]} dela`;
  }
  // Frase dourada genérica não entra: referência numérica específica do dia.
  const faixaM = String(tile.contexto || "").match(/faixa de (.+?) a (.+?)(?:;|\.(?:\s|$))/);
  const desdeM = String(tile.contexto || "").match(/desde ([a-zç]{3}\/\d{4})/);
  let refEsp = "";
  if (tile.nome === "IPCA 12 meses") refEsp = "meta 3,00% · teto 4,50%";
  else if (tile.nome.startsWith("Breakeven")) refEsp = "meta 3,00% · teto 4,50% · pré ganha se inflação média < isso";
  else if (tile.nome === "VIX") refEsp = "abaixo de 20 calmo · 20–30 atenção · acima de 30 medo";
  else if (faixaM) refEsp = `faixa ${semBp(faixaM[1])}–${semBp(faixaM[2])}${desdeM ? " desde " + desdeM[1] : ""}`;
  const caminho = caminhoDe(tile);
  return {nomeOriginal: tile.nome, contexto: tile.contexto || "", refEsp,
          caminho: caminho.pontos, janelaRotulo: caminho.rotulo,
          janelaDelta: janelaDeltaDe(tile, caminho, delta),
          explicacao: tile.explicacao || "", leitura: tile.leitura || "",
          nome: (tile.nome === "Breakeven 5a (Fisher)" ? NOME_CURTO[tile.nome]
                 : tile.nome_curto || NOME_CURTO[tile.nome] || tile.nome),
          valor: valorCurto, valorNum: valor, delta, barra, prox,
          spark: Array.isArray(tile.spark) ? tile.spark : [], sparkJanela: tile.spark_janela || "",
          sparkDelta: sparkDeltaDe(tile, valor, delta),
          sparkSemana: Array.isArray(tile.spark_semana) && tile.spark_semana.length >= 2
            ? tile.spark_semana : sparkSemanaDe(tile, valor),
          escada: tile.escada || null,
          referencia, refData: tile.referencia || "", selo: seloDe(tile, valor, barra), grupo: tile.grupo};
}
const barraHTML = (pos) => pos == null ? "" :
  `<div class="barra" aria-hidden="true"><span style="left:${pos}%"></span></div>`;
function sparkHTML(valores, grande, minPontos = 2) {
  const v = (valores || []).filter((x) => typeof x === "number" && Number.isFinite(x));
  if (v.length < minPontos || Math.max(...v) === Math.min(...v)) return "";
  const w = grande ? 260 : 150, h = grande ? 44 : 30;
  // Escala com folga de 15% da faixa: min–max colado nas bordas exagera
  // qualquer oscilação pequena e faz o gráfico gritar o que o número não diz.
  const bruto = Math.max(...v) - Math.min(...v), folga = (bruto || 1) * 0.15;
  const min = Math.min(...v) - folga, max = Math.max(...v) + folga, faixa = max - min;
  const pts = v.map((x, i) =>
    `${(i / (v.length - 1) * (w - 4) + 2).toFixed(1)},${(h - 3 - (x - min) / faixa * (h - 6)).toFixed(1)}`).join(" ");
  // Combinado Wallace 21/12: verde subiu, vermelho caiu, em tudo.
  // Cor = variação da janela do gráfico (primeiro -> último ponto do
  // caminho); o número dessa janela vai rotulado embaixo dele.
  const cor = v[v.length - 1] > v[0] ? "#4ade80" : "#f87171";
  const [lx, ly] = pts.split(" ").pop().split(",");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none" aria-hidden="true">
    <polyline fill="none" stroke="${cor}" stroke-width="2" points="${pts}"/>
    <circle cx="${lx}" cy="${ly}" r="3" fill="${cor}"/></svg>`;
}
function escadaHTML(escada, grande) {
  /* Escada de decisões (Wallace 21/12): Selic parada na janela curta
     não fica sem gráfico nem vira reta — degrau em cada mudança dos
     últimos 24 meses, x proporcional ao tempo, ponto em cada degrau.
     Verde subiu, vermelho caiu na janela, número dela embaixo. */
  const dg = (escada && escada.degraus) || [];
  if (dg.length < 3) return "";
  const t0 = Date.parse(escada.inicio), t1 = Date.parse(escada.fim);
  const vals = dg.map((d) => d[1]);
  if (!(t1 > t0) || Math.max(...vals) === Math.min(...vals)) return "";
  const w = grande ? 260 : 150, h = grande ? 44 : 30;
  const bruto = Math.max(...vals) - Math.min(...vals), folga = bruto * 0.15;
  const min = Math.min(...vals) - folga, faixa = bruto + 2 * folga;
  const X = (iso) => (2 + (Date.parse(iso) - t0) / (t1 - t0) * (w - 4)).toFixed(1);
  const Y = (v) => (h - 3 - (v - min) / faixa * (h - 6)).toFixed(1);
  let pts = `${X(dg[0][0])},${Y(dg[0][1])}`;
  for (let i = 1; i < dg.length; i++)
    pts += ` ${X(dg[i][0])},${Y(dg[i - 1][1])} ${X(dg[i][0])},${Y(dg[i][1])}`;
  const dif = vals[vals.length - 1] - vals[0];
  const cor = dif > 0 ? "#4ade80" : dif < 0 ? "#f87171" : "#c3cede";
  const pontos = dg.slice(1, -1).map((d) =>
    `<circle cx="${X(d[0])}" cy="${Y(d[1])}" r="2.2" fill="${cor}"/>`).join("");
  const [lx, ly] = pts.split(" ").pop().split(",");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none" aria-hidden="true">
    <polyline fill="none" stroke="${cor}" stroke-width="2" points="${pts}"/>${pontos}
    <circle cx="${lx}" cy="${ly}" r="3" fill="${cor}"/></svg>`;
}
function escadaRotulo(escada) {
  const dg = (escada && escada.degraus) || [];
  if (dg.length < 3) return "";
  const dif = dg[dg.length - 1][1] - dg[0][1];
  const meses = escada.meses || 24;
  if (!dif) return `escada de decisões, últimos ${meses} meses · sem variação líquida`;
  const cls = dif > 0 ? "sobe" : "cai", seta = dif > 0 ? "▲" : "▼";
  return `escada de decisões, últimos ${meses} meses · <span class="${cls}">${seta} ${dif > 0 ? "+" : "-"}${fmt(Math.abs(dif))} p.p. em ${meses} meses</span>`;
}


/* ---------- tripé de cada número (regra do Wallace, 20/12 20:27) ----------
   Nível + referência pra julgar (alto/baixo vs quê) + consequência.
   Sem propósito no card, o item sai; difícil de interpretar vira
   clicável com box de 2-3 linhas. Nada de número solto. */
const EXPLICA = {
  "IPCA 12 meses": ["Inflação oficial acumulada em 12 meses (IBGE).",
    "Meta de 3,00% ao ano, teto de 4,50%: acima do teto, o Banco Central não tem espaço pra baixar a Selic.",
    "Corrige o IPCA+ e corrói o poder de compra: é contra ela que o rendimento real se mede."],
  "IPCA do mês": ["Inflação oficial de um mês (IBGE).",
    "A meta de 3,00% ao ano equivale a cerca de 0,25% ao mês; o teto de 4,50%, a cerca de 0,37% ao mês. Mês isolado oscila com alimento, energia e época do ano: a tendência aparece nos 12 meses e nos núcleos.",
    "Entra na correção do IPCA+ e na conta dos 12 meses; a tendência aparece nos núcleos."],
  "IPCA-15 do mês": ["Prévia da inflação do mês, coletada antes do IPCA cheio (IBGE).",
    "Compare com o mês anterior e com a expectativa do Focus: surpresa pra cima endurece a leitura de juros.",
    "Antecipa a direção do IPCA; não substitui o número final."],
  "Meta Selic": ["Taxa básica de juros, definida pelo Copom (Banco Central).",
    "Julga-se contra a inflação: Selic bem acima do IPCA de 12 meses é juro real alto, e o pós-fixado rende perto dela sem precisar correr risco de prazo.",
    "Define o rendimento do pós-fixado (CDI anda colado nela) e o custo do dinheiro na economia."],
  "CDI 12 meses": ["Quanto rendeu em 12 meses a taxa do pós-fixado (CDB, LCI/LCA e fundo DI acompanham o CDI).",
    "Compare com a inflação de 12 meses: a diferença é o ganho real de quem ficou no pós.",
    "É a régua pra julgar qualquer promessa de rentabilidade em renda fixa."],
  "Breakeven 5a (Fisher)": ["Inflação média dos próximos 5 anos embutida nos preços: pré de 5 anos paga a taxa fixa, IPCA+ paga inflação + taxa real, e a diferença entre os dois é essa inflação esperada.",
    "Meta de 3,00% ao ano (teto 4,50%): bem acima disso, o mercado não acredita que a inflação volta pra meta tão cedo.",
    "Se a inflação média de 5 anos ficar abaixo desse número, o pré ganha do IPCA+; acima, o IPCA+ ganha. É a conta pra escolher entre os dois."],
  "PTAX venda": ["Cotação oficial do dólar apurada pelo Banco Central a cada pregão.",
    "Julga-se pela faixa de 12 meses e pelo movimento da semana, não pelo nível sozinho.",
    "Dólar subindo encarece importado e viagem e infla o retorno em reais de ativo lá fora; caindo, o contrário."],
  "Ibovespa": ["Índice das ações mais negociadas da B3, em pontos, sem contar dividendos.",
    "Nível sozinho não diz se está caro: compare com a máxima de 5 anos e com o movimento da semana.",
    "Bolsa subindo com juro alto costuma vir de lucro ou fluxo estrangeiro; caindo, o pós-fixado fica ainda mais atraente na comparação."],
  "ANBIMA 10a": ["Taxa que o mercado cobra pra emprestar ao governo por 10 anos em taxa fixa (curva ANBIMA).",
    "Julga-se pela faixa histórica (na box e na barrinha do card): perto do topo da faixa, é juro longo alto pra história recente.",
    "Se o governo parece menos capaz de pagar, ou a inflação esperada sobe, o investidor exige taxa maior pra emprestar por 10 anos. Taxa maior hoje significa preço menor pra quem já comprou título longo antes: é a queda que aparece no extrato. Quem fica até o vencimento recebe a taxa combinada."],
  "Diferencial BR–EUA 10a": ["Diferença entre o juro de 10 anos do Brasil e o dos EUA (100 bp = 1 ponto percentual). Não é EMBI+ nem CDS.",
    "É quanto a mais o Brasil paga de juro que os EUA pra atrair o mesmo investidor. Perto do mínimo recente, o investidor aceita menos a mais; subindo, ele exige mais pra ficar.",
    "Quando essa diferença aumenta, o investidor de fora vende real pra ir pro dólar e o juro longo daqui sobe: quem já tem título longo vê o preço cair no extrato. Caindo, o caminho inverso."],
  "UST 10a": ["Taxa do título de 10 anos do governo americano: o custo do dinheiro no mundo.",
    "Julga-se pela faixa histórica (na box): perto do topo da faixa, é juro americano alto.",
    "Juro americano alto puxa o dólar pra cima, segura o juro longo no Brasil e compete com a renda fixa daqui — o investidor global exige mais pra ficar."],
  "VIX": ["Índice do medo: oscilação esperada da bolsa americana embutida nas opções do S&P 500, em pontos.",
    "Convenção de mercado (não é régua oficial): abaixo de 20, medo baixo; 20 a 30, atenção; acima de 30, medo alto. A média histórica fica perto de 19–20 e a mediana, perto de 17,6.",
    "VIX subindo costuma vir com dólar forte e bolsa caindo aqui; baixo, o ambiente pra risco fica mais calmo."],
  "IBC-Br mensal": ["Índice mensal de atividade do Banco Central; antecede o PIB trimestral. Não é o PIB.",
    "Perto de zero é atividade parada; negativo vários meses é economia encolhendo.",
    "Atividade fraca piora lucro e emprego, mas abre espaço pro Banco Central baixar o juro se a inflação deixar."],
  "PIB t/t": ["Crescimento da economia de um trimestre pro outro (IBGE), descontada a época do ano.",
    "Negativo é economia encolhendo; dois trimestres negativos seguidos é o critério técnico de recessão.",
    "Sustenta (ou não) lucro das empresas, emprego e arrecadação do governo."],
  "Indústria PIM m/m": ["Produção da indústria no mês (IBGE).",
    "É o setor que mais oscila com juro e crédito; um mês isolado não faz tendência, o trimestre confirma.",
    "Indústria fraca por vários meses antecipa emprego e lucro industrial piores."],
  "Serviços PMS m/m": ["Volume de serviços no mês (IBGE), maior pedaço do PIB.",
    "Serviço é o setor mais ligado a renda e emprego — e o que mais pressiona a inflação de serviços.",
    "Serviço forte com desemprego baixo segura a inflação e, com ela, a Selic alta."],
  "Varejo PMC m/m": ["Vendas do varejo no mês (IBGE): termômetro do consumo das famílias.",
    "Consumo forte sustenta receita das empresas; fraco por vários meses é sinal de renda apertada.",
    "Varejo aquecido com crédito caro costuma virar inadimplência depois."],
  "Desemprego PNAD": ["Taxa de desocupação (IBGE), média de três meses: parcela de quem procura trabalho e não encontra.",
    "Julga-se pela própria história: perto do mínimo da série é mercado de trabalho apertado; perto do topo da faixa, folgado. Não há um nível oficial de desemprego “certo”.",
    "Desemprego baixo sustenta renda e consumo — e mantém pressão sobre a inflação de serviços."],
  "Dívida bruta": ["Tudo que o governo geral deve, em % do PIB (Banco Central).",
    "O nível importa menos que a trajetória: subindo vários pontos em 12 meses, o mercado cobra juro maior pra financiar o governo.",
    "Dívida maior faz o investidor exigir juro maior pra emprestar ao governo por muitos anos. Quem compra título longo hoje trava essa taxa alta; quem já tinha, vê o preço do título cair no extrato enquanto a taxa sobe."],
  "Primário 12m gov. central": ["Receitas menos despesas do governo central em 12 meses, antes de pagar juros.",
    "Negativo é déficit primário: nem antes dos juros a conta fecha, e a dívida sobe pela conta de juros por cima.",
    "É o esforço fiscal que decide se a dívida estabiliza ou continua subindo."],
  "Balança comercial mês": ["Exportações menos importações de bens no mês, em dólares.",
    "Superávit traz dólar ao país; déficit tira. O acumulado de 12 meses diz mais que um mês.",
    "Superávit consistente ajuda a segurar o câmbio; virando déficit, o dólar fica mais sensível."],
  "Inadimplência total": ["Parcela do crédito com atraso acima de 90 dias (Banco Central).",
    "Julga-se pela faixa histórica e pela direção: subindo e perto do topo da faixa, o crédito está deteriorando; caindo, o atraso está cedendo.",
    "Inadimplência subindo aperta consumo, lucro de banco e varejo — e pede critério com emissor de crédito privado."],
  "Juros às famílias (PF)": ["Taxa média que as famílias pagam no crédito (Banco Central).",
    "Bem acima da Selic por risco e prazo. Julga-se pela faixa histórica (na box): perto do topo, o crédito está no mais caro da história recente.",
    "Compete com o consumo e com a renda disponível; é o outro lado do rendimento alto da renda fixa."],
  "Crédito / PIB": ["Estoque de crédito na economia em relação ao PIB (Banco Central).",
    "Subindo rápido com inadimplência junto é endividamento; estável é sistema financeiro do mesmo tamanho.",
    "Crédito crescendo sustenta consumo e investimento hoje — e vira atraso amanhã se a renda não acompanhar."],
};
function faixaJulgamento(t) {
  const ctx = String(t.contexto || "");
  const m = ctx.match(/faixa de (.+?) a (.+?)(?:;|\.(?:\s|$))/);
  const desde = ctx.match(/desde ([a-zç]{3}\/\d{4})/);
  if (!m) return "";
  const onde = t.barra == null ? "" : t.barra >= 99 ? " — é a maior leitura dessa faixa"
    : t.barra <= 1 ? " — é a menor leitura dessa faixa"
    : t.barra >= 80 ? " — perto do topo dessa faixa"
    : t.barra <= 20 ? " — perto do fundo dessa faixa" : " — no meio dessa faixa";
  return `Pra julgar: faixa de ${semBp(m[1])} a ${semBp(m[2])}${desde ? ` desde ${desde[1]}` : ""}${onde}.`;
}
function explicaTile(t) {
  const e = EXPLICA[t.nomeOriginal];
  if (!e) return "";
  const faixa = faixaJulgamento(t);
  return `<details class="conceito explica"><summary><span class="palavra">${esc(t.nome)}</span> <span class="info-i" title="o que é, como julgar e o que muda">i</span></summary>
    <div class="det"><b>${esc(t.nome)} · ${esc(t.valor)}</b><br>${esc(e[0])}<br>${esc(e[1])}${faixa ? `<br>${esc(faixa)}` : ""}<br><b>E daí:</b> ${esc(e[2])}</div></details>`;
}
function explicaTexto(rotulo, titulo, linhas) {
  return `<details class="conceito explica"><summary><span class="palavra">${esc(rotulo)}</span> <span class="info-i" title="o que é, como julgar e o que muda">i</span></summary>
    <div class="det"><b>${esc(titulo)}</b><br>${linhas.map(esc).join("<br>")}</div></details>`;
}

/* ---------- glossário mínimo p/ JSON antigo ---------- */
function glossar(t) {
  return String(t || "")
    .replace(/inflação de equilíbrio( da curva)?( \(breakeven\))?/gi, "inflação que o mercado espera")
    .replace(/\bbreakeven\b/gi, "inflação que o mercado espera")
    .replace(/\bPAF\b/g, "plano de financiamento da dívida do Tesouro")
    .replace(/\bBC\b(?=\s+(reduz|eleva|mantém|corta|decide|anuncia))/g, "Banco Central")
    .replace(/papéis corrigidos pela Taxa Selic/g, "papéis atrelados à Selic")
    .replace(/composição da dívida pública/g, "mistura de papéis da dívida")
    .replace(/leve redução do peso/g, "redução leve da parcela")
    .replace(/pretende manter estável/g, "quer manter estável")
    .replace(/para o inflação/g, "para a inflação")
    .replace(/\bo inflação\b/g, "a inflação")
    .replace(/\bIBS\b/g, "imposto sobre consumo (IBS)")
    .replace(/\bCBS\b/g, "contribuição sobre consumo (CBS)")
    .replace(/crescimento do crescimento da economia \(PIB\)/g, "crescimento da economia (PIB)")
    .replace(/previsão de crescimento do PIB/g, "previsão de crescimento da economia (PIB)")
    .replace(/\s{2,}/g, " ").trim();
}
const IMPACTO_CURTO = {
  fiscal: "Dívida alta mantém o juro de longo prazo alto.",
  juros_bc: "Mexe na expectativa de Selic, que é o que define a taxa das emissões.",
  inflacao: "Inflação mexe na expectativa de juros — e na taxa que as emissões pagam.",
  credito: "Crédito apertando pede mais critério com o emissor.",
  atividade_emprego: "Atividade e emprego mexem na pressa do Banco Central com os juros.",
  cambio_bolsa: "Dólar e bolsa mexem no apetite por risco.",
  commodities: "Commodity mexe em inflação e câmbio.",
  comercio_tarifas: "Comércio exterior mexe em dólar e inflação.",
};
function resumoCurto(n) {
  const limpa = (r) => r.replace(/\s*The post .*$/i, "").replace(/\s*appeared first on .*$/i, "")
    .replace(/[,;:]\s*$/, ".").replace(/\b(no|na|de|do|da|e|para|com)…$/, "…");
  if (n.resumo_curto) return limpa(glossar(n.resumo_curto));
  let r = limpa(glossar(n.resumo || ""));
  if (r.startsWith("A fonte publicou só o título")) return "";
  if (r.length > 190) {
    const corte = r.slice(0, 190);
    const pos = Math.max(corte.lastIndexOf(". "), corte.lastIndexOf(", "));
    r = pos > 100 ? corte.slice(0, pos + 1) : corte.trimEnd() + "…";
  }
  return r;
}

/* ---------- montador de mensagem ---------- */
const OBJETIVOS = [
  ["captacao", "Captação"],
  ["saldo_parado", "Saldo parado em conta"],
  ["realocacao", "Realocação"],
  ["dinheiro_novo", "Dinheiro novo"],
  ["liquidez_vencendo", "Liquidez vencendo fora"],
  ["retencao", "Retenção"],
  ["previdencia", "Previdência"],
];
const TIPOS = [["", "Sem tipo"], ["pos", "Pós-fixado"], ["pre", "Pré-fixado"], ["inflacao", "Inflação (IPCA+)"]];
const montador = {objetivo: "captacao", tipo: "", produto: "", nome: "", tom: "direto"};
const TONS = [["direto", "Direto"], ["consultivo", "Consultivo"]];

function cenario(d) {
  const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, simples(t)]));
  const selic = ind["Meta Selic"]?.valorNum ?? null;
  const ipca = ind["IPCA 12 meses"]?.valorNum ?? null;
  const mudou = Object.fromEntries((d.mudou || []).map((m) => [m.rotulo, m]));
  const semanaNum = (rot) => {
    const s = mudou[rot]?.semana || "";
    return /na semana/.test(s) && !/indisponível/.test(s) ? parseNum(s) : null;
  };
  return {selic, ipca, ind,
          cdi: d.alocacao?.simulador?.cdi_aa ?? null, // CDI de hoje, nunca o realizado de 12m
          dolar: ind["PTAX venda"]?.valorNum ?? null,
          ipcaFocus: d.alocacao?.simulador?.ipca_focus_proximo_ano ?? null,
          dolarSemana: semanaNum("Dólar PTAX venda"),
          ibovSemana: semanaNum("Ibovespa")};
}
function produtoTexto(c) {
  const digitado = montador.produto.trim();
  /* Previdência só aceita produto de previdência: CDB digitado não
     ganha benefício fiscal nem sucessão na mensagem. */
  if (montador.objetivo === "previdencia" && digitado &&
      !/prev|pgbl|vgbl/i.test(digitado)) return "um plano de previdência";
  if (digitado) return digitado;
  if (montador.objetivo === "previdencia")
    return "um plano de previdência adequado ao seu perfil";
  if (montador.tipo === "pos") return "renda fixa pós-fixada de banco bom";
  if (montador.tipo === "pre") return "um título pré-fixado mais longo";
  if (montador.tipo === "inflacao") return "um título IPCA+";
  /* Genérico inteligente por objetivo: abrange as opções sem
     prometer produto que o assessor não tem. Específico, só digitado. */
  return {
    captacao: "uma operação de renda fixa",
    saldo_parado: "renda fixa de banco bom",
    realocacao: "um título pré-fixado mais longo",
    dinheiro_novo: "renda fixa de banco bom",
    liquidez_vencendo: "uma operação de renda fixa",
    retencao: "renda fixa de banco bom",
    previdencia: "um plano de previdência adequado ao seu perfil",
  }[montador.objetivo];
}
function tipoEfetivo() {
  /* O chip marcado manda no argumento, mesmo com produto digitado:
     marcar pré/pós/IPCA+ tem que mudar o texto (defeito 21/12 17:53,
     produto digitado engolia o chip). Sem chip, o produto digitado
     sugere o tipo. Pós nunca é "travar taxa", pré nunca "acompanha
     o CDI", IPCA+ é proteção do poder de compra. */
  if (montador.objetivo === "previdencia") return ""; // plano não é título
  const t = montador.produto.trim().toLowerCase();
  /* Produto digitado é a verdade: chip contraditório não vende
     pós-fixado como "trava a taxa" (auditoria 21/12). */
  if (/ipca\s*\+/.test(t)) return "inflacao";
  if (/%\s*(do\s+)?cdi|pós|pos-fixado|cdi/.test(t)) return "pos";
  if (/pré|prefixado/.test(t)) return "pre";
  if (montador.tipo) return montador.tipo;
  if (/\d\s*%/.test(t)) return "pre";
  return "";
}
function argumentoTipo(c) {
  /* Argumento do tipo em {argumento_tipo}: uma frase de vendedor,
     sem aula pro cliente (Wallace 21/12 17:57). É ele que muda
     quando o chip muda. */
  const tipo = tipoEfetivo();
  if (tipo === "pre") return "E trava a taxa de hoje: se o dado vier fraco, você já entrou numa ótima operação.";
  if (tipo === "pos") return "E acompanha a Selic enquanto ela estiver alta.";
  if (tipo === "inflacao") return "E protege da inflação e ainda paga ganho real.";
  return "";
}
/* Voz do Wallace: pergunta direta, produto digitado, objetivo ticado,
   nada presumido, sem frase fuleira. 3 modelos com estrutura diferente:
   1 Direto (pergunta + produto + horário), 2 Comparação (conta lado a
   lado; número só quando o produto digitado traz taxa e prazo),
   3 Contexto (um dado do dia que justifica ligar hoje). */
function contaProduto(d) {
  const c = cenario(d);
  /* Carência não é prazo: "carência 90 dias, prazo 2 anos" conta 2 anos. */
  const t = " " + montador.produto.trim().toLowerCase().replace(/\s+/g, " ")
    .replace(/car[êe]ncia[^,;]*/g, " ") + " ";
  const num = (x) => parseFloat(String(x).replace(",", "."));
  if (/prev|pgbl|vgbl|fundo/.test(t)) return null; // regime próprio, sem conta de CDB
  if (/\bcdb\b/.test(t) && /isento/.test(t) && !/\b(lci|lca|cri|cra)\b/.test(t)) return null;
  const prazoM = t.match(/(\d+(?:[.,]\d+)?)\s*(anos?|meses|m[êe]s|dias?)(?![a-z])/);
  if (!prazoM) return null;
  const qtd = num(prazoM[1]);
  const anos = /ano/.test(prazoM[2]) ? qtd : /dia/.test(prazoM[2]) ? qtd / 365 : qtd / 12;
  if (!(anos >= 0.08 && anos <= 40)) return null;
  const isento = /\b(lci|lca|cri|cra)\b|incentivad|isento/.test(t);
  const tributado = /\bcdb\b|tesouro|deb[êe]nture(?! incentivada)|fundo|prev/.test(t);
  if (!isento && !tributado) return null; // sem saber o imposto, sem número
  let taxaAno = null, premissa = "";
  const mCdiSpread = t.match(/cdi\s*\+\s*(\d+(?:[.,]\d+)?)\s*%/);
  const mCdi = mCdiSpread ? null : t.match(/(\d+(?:[.,]\d+)?)\s*%\s*(?:do\s+)?cdi/);
  const mIpca = t.match(/ipca\s*\+\s*(\d+(?:[.,]\d+)?)\s*%/);
  const mPre = t.match(/(?:pr[ée](?:fixado)?\s*(?:de\s*)?)?(\d+(?:[.,]\d+)?)\s*%\s*(?:a\.a\.|ao ano)/)
    || t.match(/\b(?:cdb|deb[êe]nture|cri|cra|lci|lca)\b[^%]{0,30}?(\d+(?:[.,]\d+)?)\s*%(?!\s*(?:do\s+)?cdi)/);
  const achados = [mCdiSpread, mCdi, mIpca, mIpca || mCdiSpread ? null : mPre].filter(Boolean);
  if (achados.length !== 1) return null; // ambíguo: sem número
  if ((t.match(/%/g) || []).length > 1) return null; // duas taxas: sem número
  if (mCdiSpread) {
    const spread = num(mCdiSpread[1]);
    if (!(spread > 0 && spread <= 15) || c.cdi == null) return null;
    taxaAno = c.cdi + spread;
    premissa = `se o CDI ficar em ${fmt(c.cdi)}% ao ano`;
  } else if (mCdi) {
    const pct = num(mCdi[1]);
    if (!(pct >= 30 && pct <= 250) || c.cdi == null) return null;
    taxaAno = c.cdi * pct / 100;
    premissa = `se o CDI ficar em ${fmt(c.cdi)}% ao ano`;
  } else if (mIpca) {
    const real = num(mIpca[1]);
    const infl = c.ipcaFocus ?? c.ipca;
    if (!(real > 0 && real <= 25) || infl == null) return null;
    taxaAno = ((1 + infl / 100) * (1 + real / 100) - 1) * 100;
    premissa = `se a inflação ficar em ${fmt(infl)}% ao ano em todo o prazo${c.ipcaFocus != null ? " (Focus de 12 meses, premissa simplificada)" : ""}`;
  } else {
    taxaAno = num(mPre[1]);
    if (!(taxaAno > 0 && taxaAno <= 40)) return null;
  }
  const dias = Math.round(anos * 365);
  const aliq = isento ? 0 : dias > 720 ? 0.15 : dias > 360 ? 0.175 : dias > 180 ? 0.20 : 0.225;
  const bruto = Math.pow(1 + taxaAno / 100, anos) - 1;
  const liq = bruto * (1 - aliq);
  const liqAno = Math.pow(1 + liq, 1 / anos) - 1;
  const mil = (v) => "R$ " + Math.round(v * 100000).toLocaleString("pt-BR");
  return {anos, liqAno: liqAno * 100, por100: mil(liq), premissa, isento, aliq};
}
/* Frase do dia escrita (não modelo fixo): toda manhã entram textos
   novos por objetivo x tom, com o fato do dia e a objeção "vamos
   esperar" respondida. O exportador pode mandar d.montador_dia.frases
   (arquivo do dia); sem ele, vale este texto escrito em 21/12/2026
   para 22/12: IPCA-15 quarta, esperado 0,70% (Focus IPCA cheio),
   dólar -1,61% na semana, Selic 13,75%, inflação 12m 4,82%.
   {produto} = genérico do objetivo, ou o específico digitado;
   {argumento_tipo} = argumento do chip pré/pós/IPCA+ (argumentoTipo),
   por isso a frase-base é neutra de tipo, sem "travar taxa". */
const FRASES_DIA = {
  captacao: {
    direto: [
      "Quarta sai a prévia da inflação (IPCA-15) e o mercado espera 0,70% no mês, pelo Focus do IPCA cheio. Se vier forte, a Selic fica nos 13,75% por mais tempo; se vier fraco, a condição boa some da mesa.",
      "Por isso não vale esperar quarta pra decidir: tenho {produto} pra te mostrar hoje e a gente decide antes do dado, com a condição de hoje na mesa.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário que eu te passo taxa, prazo e risco."],
    consultivo: [
      "Queria te mostrar uma operação antes de quarta, quando sai a prévia da inflação. O Focus espera 0,70% no mês, no IPCA cheio, e a inflação em 12 meses está em 4,82%, acima do teto da meta. É o tipo de dado que define por quanto tempo a Selic fica em 13,75%.",
      "Se a gente esperar o número, decide junto com todo mundo — e condição boa de {produto} não fica esperando. Decidindo hoje, você usa a condição atual, sem depender do número de quarta.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente olhar isso com calma, com os números na mesa."],
  },
  saldo_parado: {
    direto: [
      "Aplicamos parte ou a totalidade do seu saldo em conta? Quarta sai a prévia da inflação, com o mercado esperando 0,70% no mês, e saldo parado não rende nada enquanto a inflação em 12 meses está em 4,82%.",
      "Esperar o dado não melhora sua posição: se a inflação confirmar, a Selic segue em 13,75% e você perdeu dias de rendimento; se vier menor, a condição de {produto} que tenho hoje pode mudar junto. Melhor dar destino ao saldo agora.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário que eu te mostro as opções."],
    consultivo: [
      "Podemos dar um destino melhor pro seu saldo em conta? Com a Selic em 13,75% e a inflação em 4,82% em 12 meses, dinheiro parado perde justamente o rendimento que esse juro alto oferece.",
      "Quarta sai a prévia da inflação, esperado 0,70% no mês pelo Focus do IPCA cheio. Esperar pra decidir parece cautela, mas aqui custa dos dois lados: inflação forte mantém o juro alto e você ficou fora; inflação fraca pode derrubar a condição de {produto} que existe hoje. Aplicando agora, você não perde nem o rendimento nem a condição de hoje.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente definir quanto aplicar e em qual prazo."],
  },
  realocacao: {
    direto: [
      "Podemos revisar uma parte da sua alocação antes de quarta? Sai a prévia da inflação, esperado 0,70% no mês, e é esse dado que mexe na expectativa de quando a Selic sai dos 13,75%.",
      "Minha proposta é mover uma parte para {produto}. Esperar quarta parece prudente, mas é o contrário: se o dado vier fraco, as taxas podem cair na hora e a condição de hoje desaparecer. Se vier forte, você já fez a troca com a condição atual.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente olhar os números juntos."],
    consultivo: [
      "Queria revisitar sua alocação com um dado concreto: quarta sai a prévia da inflação, o Focus espera 0,70% no mês no IPCA cheio e a inflação em 12 meses, 4,82%, segue acima do teto da meta. Isso mantém a Selic em 13,75% por mais tempo — mas o mercado se antecipa e as taxas se mexem antes da decisão do Banco Central.",
      "É por isso que faz sentido mover uma parte para {produto} agora, e não depois do dado. Esperando, você só usa a condição de hoje se ela sobreviver ao número; decidindo hoje, a troca é feita com ela na mesa.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente comparar com o que você tem hoje, posição a posição."],
  },
  dinheiro_novo: {
    direto: [
      "Quando esse recurso novo entrar, já deixamos o destino definido? Quarta sai a prévia da inflação, esperado 0,70% no mês, e é esse dado que pode mexer nas taxas antes mesmo de o dinheiro chegar.",
      "Minha sugestão é {produto}, pra ele já começar rendendo na chegada. Esperar o dado e depois decidir significa dinheiro parado na conta nos primeiros dias — justamente com a Selic em 13,75%, quando cada dia parado custa caro.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente alinhar valor e data."],
    consultivo: [
      "Pra esse recurso novo, vale a gente definir o destino antes de ele entrar. O cenário de hoje é Selic em 13,75%, inflação em 4,82% em 12 meses e, quarta, a prévia da inflação com o mercado esperando 0,70% no mês pelo Focus do IPCA cheio.",
      "Se esperarmos o dado pra só então pensar, o dinheiro chega, fica parado e a gente decide correndo — possivelmente com condição pior, se a inflação vier menor e as taxas caírem. Deixando {produto} escolhido agora, o recurso entra já rendendo, sem dia parado na conta.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente alinhar valor, data e prazo."],
  },
  liquidez_vencendo: {
    direto: [
      "Com esse vencimento chegando fora, você topa trazer o recurso pra cá? Tenho {produto} pra reaplicar o valor na sequência, sem ficar parado entre um vencimento e outro.",
      "E tem o timing: quarta sai a prévia da inflação, esperado 0,70% no mês. Esperar o dado pra reaplicar deixa o dinheiro parado e ainda corre o risco de a condição mudar se a inflação vier menor. Com a Selic em 13,75%, cada dia parado é rendimento perdido.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente combinar a transferência."],
    consultivo: [
      "Queria te propor o destino desse vencimento antes de ele cair na conta. Hoje a Selic está em 13,75%, a inflação em 12 meses em 4,82% e, quarta, sai a prévia da inflação com o Focus esperando 0,70% no mês no IPCA cheio.",
      "Se a gente esperar o vencimento e o dado pra decidir, o recurso fica parado justamente no juro mais alto — e, se a inflação surpreender pra baixo, a condição de {produto} que consigo hoje pode não estar mais lá. Trazendo pra cá com a reaplicação já combinada, você não perde um dia de rendimento nem a condição atual.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente combinar valor e data da transferência."],
  },
  retencao: {
    direto: [
      "Antes de você fechar qualquer movimentação, posso te mostrar uma alternativa aqui? Tenho {produto} e te passo taxa, prazo, risco e rendimento líquido pra comparar item a item.",
      "Quarta sai a prévia da inflação, esperado 0,70% no mês, mas esperar o dado não muda essa comparação — só pode mudar a condição, e pra pior, se a inflação vier menor. Com a Selic em 13,75%, vale comparar com a condição que existe hoje, não com a que sobrar depois do dado.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário que eu te mando os números."],
    consultivo: [
      "Se a decisão for pelos números, queria que você visse a conta completa antes de movimentar. O cenário é Selic em 13,75%, inflação em 4,82% em 12 meses, quarta, a prévia da inflação com o mercado esperando 0,70% no mês pelo Focus do IPCA cheio.",
      "Esperar quarta não melhora a comparação: o dado mexe com a expectativa de juro pra todo mundo ao mesmo tempo, e a condição de {produto} que tenho hoje pode mudar junto com as taxas. Comparando agora, você decide com a condição real na mesa, não com uma promessa pós-dado.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente passar item a item."],
  },
  previdencia: {
    direto: [
      "Podemos falar do seu aporte em previdência ainda este ano? Quero te mostrar {produto} e como ele se combina com o benefício fiscal e a sucessão.",
      "Aqui esperar tem custo concreto: o aporte feito até o fim do ano é o que deduz no Imposto de Renda, até 12% da renda tributável no PGBL, pra quem declara no modelo completo. Quarta sai a prévia da inflação e o dado pode mexer nas taxas, mas não muda esse prazo — dezembro é o limite.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente desenhar isso."],
    consultivo: [
      "Queria revisitar sua previdência com o calendário a favor: aporte até o fim do ano, no PGBL, deduz até 12% da renda tributável de quem declara no modelo completo, e ainda organiza a sucessão fora do inventário. Com a Selic em 13,75% e a inflação em 4,82% em 12 meses, o aporte também entra num juro alto, não num dinheiro parado.",
      "Quarta sai a prévia da inflação, esperado 0,70% no mês pelo Focus do IPCA cheio, e faz sentido olhar o dado — mas ele não é motivo pra adiar o aporte: o benefício fiscal é do ano-calendário e não volta em janeiro. A gente escolhe {produto} agora, preserva a chance da dedução deste ano, pra quem declara no modelo completo, e a gente ajusta a carteira depois do dado.",
      "{argumento_tipo}",
      "Me sinaliza o melhor horário pra gente montar os dois cenários com os seus números."],
  },
};
function montarMensagem(d) {
  const nomeBruto = montador.nome.trim();
  const nome = nomeBruto ? nomeBruto.charAt(0).toUpperCase() + nomeBruto.slice(1) : "";
  const c = cenario(d);
  const prod = produtoTexto(c);
  /* Frase do dia vence: data fora de hoje/amanhã não serve fato
     velho como se fosse de hoje; sem frase válida, texto sem fato
     datado (objetivo + produto + horário). */
  const hojeISO = new Date().toISOString().slice(0, 10);
  const amanhaISO = new Date(Date.now() + 864e5).toISOString().slice(0, 10);
  const fraseValida = [hojeISO, amanhaISO].includes(d.montador_dia?.data);
  const SEM_FATO = Object.fromEntries(OBJETIVOS.map(([o]) => [o, {
    direto: ["Tenho {produto} pra te mostrar hoje, com a condição atual na mesa.", "{argumento_tipo}",
             "Me sinaliza o melhor horário que eu te passo taxa, prazo e risco."],
    consultivo: ["Queria te mostrar {produto} com os números na mesa, sem depender de dado que ainda vai sair.",
                 "{argumento_tipo}", "Me sinaliza o melhor horário pra gente olhar isso com calma."]} ]));
  const frases = fraseValida ? d.montador_dia.frases : SEM_FATO;
  const texto = frases[montador.objetivo]?.[montador.tom] || SEM_FATO[montador.objetivo][montador.tom];
  const argumento = argumentoTipo(c);
  const paragrafos = texto
    .map((t) => t.replaceAll("{produto}", prod)
                  .replaceAll("{argumento_tipo}", argumento))
    .filter((t) => t.trim());
  /* Frase do dia antiga, sem o marcador, não engole o chip: o
     argumento do tipo entra antes do fechamento mesmo assim. */
  if (argumento && !texto.some((t) => t.includes("{argumento_tipo}")))
    paragrafos.splice(paragrafos.length - 1, 0, argumento);
  /* Conta só quando o produto digitado traz taxa e prazo com certeza;
     genérico nunca ganha número inventado. */
  const conta = montador.produto.trim() && montador.objetivo !== "previdencia" ? contaProduto(d) : null;
  if (conta) {
    const ehCredito = /(cri|cra)|deb[êe]nture/i.test(montador.produto);
    paragrafos.splice(paragrafos.length - 1, 0,
      `Na conta: a cada R$ 100 mil, o rendimento é de ${conta.por100} ${conta.isento ? "isentos de IR" : "líquidos de IR"} no vencimento${conta.premissa ? `, ${conta.premissa}` : ""} — ${fmt(conta.liqAno)}% ao ano já líquido.${ehCredito ? " Sem FGC: o risco é do emissor e do lastro, e a gente confere isso antes de qualquer decisão." : ""}`);
  }
  const h = new Date().getHours();
  const saudacao = h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite";
  return [nome ? `${saudacao}, ${nome}.` : `${saudacao}.`, ...paragrafos].join("\n\n");
}
function montadorHTML(d) {
  const chips = (lista, atual, campo) => lista.map(([v, rot]) =>
    `<button type="button" class="chip${atual === v ? " sel" : ""}" data-campo="${campo}" data-valor="${esc(v)}">${esc(rot)}</button>`).join("");
  return `<div class="card montador" id="montador">
    <h2>Montador de mensagem pro cliente</h2>
    <div class="campo"><label>Objetivo de hoje</label>
      <div class="chips">${chips(OBJETIVOS, montador.objetivo, "objetivo")}</div></div>
    <div class="campo"><label>Tipo de produto</label>
      <div class="chips">${chips(TIPOS, montador.tipo, "tipo")}</div></div>
    <div class="campo"><label for="m-produto">Produto específico (você digita)</label>
      <input id="m-produto" type="text" placeholder="Ex.: CDB banco X 115% do CDI 2 anos, CRI tal IPCA+7,5% 6 anos"
        value="${esc(montador.produto)}" autocomplete="off"></div>
    <div class="campo"><label for="m-nome">Nome do cliente</label>
      <input id="m-nome" type="text" placeholder="Ex.: Carlos" value="${esc(montador.nome)}" autocomplete="off"></div>
    <div class="campo"><label>Tom da mensagem</label>
      <div class="chips">${chips(TONS, montador.tom, "tom")}</div></div>
    <div class="msg" id="m-msg">${esc(montarMensagem(d))}</div>
    <button type="button" class="btn" id="m-copiar">Copiar mensagem</button>
    <p class="nota">Confira taxa, prazo e risco antes de enviar. Sem produto digitado, a mensagem fala em geral, sem inventar taxa. A frase do dia é escrita toda manhã com o fato do dia.</p>
  </div>`;
}
function ligarMontador(d) {
  const caixa = $("#montador");
  if (!caixa) return;
  const atualizar = () => { $("#m-msg").textContent = montarMensagem(d); };
  caixa.querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => {
    montador[b.dataset.campo] = b.dataset.valor;
    caixa.querySelectorAll(`.chip[data-campo="${b.dataset.campo}"]`)
      .forEach((x) => x.classList.toggle("sel", x === b));
    atualizar();
  }));
  $("#m-produto").addEventListener("input", (e) => { montador.produto = e.target.value; atualizar(); });
  $("#m-nome").addEventListener("input", (e) => { montador.nome = e.target.value; atualizar(); });
  $("#m-copiar").addEventListener("click", async (e) => {
    try { await navigator.clipboard.writeText($("#m-msg").textContent);
      e.target.textContent = "Copiada ✓";
    } catch { e.target.textContent = "Selecione e copie o texto"; }
    setTimeout(() => { e.target.textContent = "Copiar mensagem"; }, 2000);
  });
}

/* ---------- blocos da home ---------- */
function variacoesNeutras(texto) {
  /* Decisão Wallace 21/12 15:20: dia/semana (e vs anterior) em cor
     neutra, seta ▲▼ mostra a direção. A única cor de direção do
     bloco é a do gráfico da janela longa (30 pregões/12 meses) com
     o número dela embaixo — número curto colorido brigava com ele. */
  /* Seta não substitui sinal (Wallace 21/12): ▲ +0,87% · ▼ -0,78%. */
  return esc(texto).replace(/([+\-−])(\d[\d.,]*\s*(?:%|p\.p\.|bp|bi))/g, (m, sinal, num) =>
    `<span class="neutro-txt">${sinal === "+" ? "▲ +" : "▼ -"}${num}</span>`);
}
function janelaHTML(t) {
  return t && t.janelaDelta
    ? `${t.janelaRotulo}: <span class="${t.janelaDelta.cls}">${t.janelaDelta.seta} ${t.janelaDelta.texto}</span>`
    : "";
}
function bigCard(rot, num, ctx1, barra, ctx2, spark, referencia, tile, janelaGrafico) {
  /* Gráfico = caminho real (30 pregões / 12 meses), verde subiu/
     vermelho caiu na janela, número da janela embaixo. Selic parada
     na janela curta: escada de decisões de 24 meses. */
  const grafico = (tile && tile.escada && escadaHTML(tile.escada, true))
    || sparkHTML(spark, true);
  if (tile && tile.escada && grafico) janelaGrafico = escadaRotulo(tile.escada);
  const titulo = tile && EXPLICA[tile.nomeOriginal]
    ? explicaTile({...tile, nome: rot}) : esc(rot);
  return `<div class="card big"><div class="rot">${titulo}</div>
    <div class="num">${esc(num)}</div><div class="ctx">${variacoesNeutras(ctx1)}</div>
    ${grafico || ""}${grafico && janelaGrafico ? `<div class="t-janela">gráfico: ${janelaGrafico}</div>` : ""}
    <div class="ctx">${variacoesNeutras(ctx2)}</div>
    ${referencia ? `<div class="ref-det">${esc(referencia)}</div>` : ""}</div>`;
}
function expectativasAgenda(d) {
  const out = {};
  for (const a of (d && d.agenda) || []) {
    if (/ipca-15/i.test(a.evento || "") && a.expectativa_curta && a.anterior_curto) {
      const num = (s) => parseFloat(String(s).replace(".", "").replace(",", "."));
      out["ipca-15"] = {valor: num(a.expectativa_curta), anterior: num(a.anterior_curto),
        rotulo: a.expectativa || ("Focus " + a.expectativa_curta)};
    }
  }
  return out;
}
function selosNoticia(n, d) {
  /* Sistema do Wallace (21/12): FATO publicado = seta única verde/
     vermelha. PROJEÇÃO de fato futuro = as duas setas juntas ▲▼
     neutras (pode puxar pra qualquer lado quando virar fato); se há
     expectativa de mercado conhecida (título com direção projetada
     ou Focus/agenda na base), a seta do lado esperado fica azul.
     Sem mecanismo defensável, sem selo. Recalcula sempre.
     Espelho de selos_noticia no exportador. */
  const t = String(n.titulo || "").toLowerCase()
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const selos = [];
  const selo = (classe, direcao, porque) => {
    const x = selos.find((y) => y.classe === classe);
    if (x) { if (x.estado === "projecao") { x.estado = "fato"; x.direcao = direcao; x.porque = porque; }
      else if (x.direcao !== direcao) {
        x.estado = "projecao"; x.direcao = null; x.espera = null;
        x.porque = "Fato com dois lados pra esta classe: " + x.porque + " Ao mesmo tempo: " + porque +
          " Sem saber qual domina, fica ▲▼ sem lado marcado."; }
      return; }
    selos.push({classe, estado: "fato", direcao, espera: null, porque});
  };
  const numeroTitulo = () => {
    const m = String(n.titulo || "").match(/R\$\s*[\d.,]+\s*(?:trilhões|trilhão|bilhões|bilhão|milhões|milhão)?|[\d.,]+\s*%|[\d.,]+\s*(?:pontos|p\.p\.)/i);
    return m ? m[0].trim() : null;
  };
  const proj = (classe, espera, porque) => {
    const x = selos.find((y) => y.classe === classe);
    if (x) return; /* fato já selado manda */
    if (espera && !(numeroTitulo() && porque.includes(numeroTitulo()))) {
      const num = numeroTitulo();
      if (num) porque += " Número projetado no título: " + num + " (fonte: " + (n.fonte || "notícia") + "; sem consenso coletado na base).";
      else { espera = null; porque += " Projeção publicada sem número: sem lado esperado marcado."; }
    }
    selos.push({classe, estado: "projecao", direcao: null, espera: espera || null, porque});
  };
  const tem = (...ks) => ks.some((k) => t.includes(k));
  const expectativa = tem("no radar","a espera","aguarda","aguardando",
    "pode ","podem ","deve ","devem ","espera ","esperam ","aposta",
    "antecipa","amanha","semana que vem","projeta","projetam","projecao",
    "estima ","estimam","estimativa","preve ","preveem","tende a",
    "sinaliza","deve fechar","fechar o ano","ameaca","risco de","quer ","pretende","planeja","promete");
  /* Fatos de pregão */
  if (!tem("bolsa deve","ibovespa deve","bolsa pode","ibovespa pode") &&
      (tem("ibovespa sobe","bolsa sobe","ibovespa alta","bolsa em alta","bolsa avanca") ||
       (tem("inicio positivo") && tem("ibovespa","bolsa"))))
    selo("bolsa","favorece","Fato: bolsa subindo no pregão, quem está em ações ganha.");
  if (tem("ibovespa cai","bolsa cai","ibovespa recua","bolsa em queda") &&
      !tem("bolsa deve","ibovespa deve","bolsa pode","ibovespa pode"))
    selo("bolsa","pressiona","Fato: bolsa caindo no pregão, quem está em ações perde.");
  if (tem("dolar cai","dolar recua","dolar fecha em queda") &&
      !tem("dolar deve","dolar pode"))
    selo("câmbio","pressiona","Fato: dólar caindo, quem tem dólar perde na conversão pra real.");
  if (tem("dolar sobe","dolar alta","dolar avanca") && !tem("dolar deve","dolar pode"))
    selo("câmbio","favorece","Fato: dólar subindo, quem tem dólar ganha na conversão pra real.");
  if (!expectativa) {
    if (tem("expectativa de inflacao","previsao de inflacao","inflacao em 2027") &&
        tem("aumenta","aumentou","sobe","subiu","eleva","elevou"))
      selo("pré","pressiona","Fato: inflação esperada maior (revisão publicada) segura a Selic alta; a curva tende a abrir e quem tem pré longo perde na marcação.");
    if ((tem("inflacao nos eua","inflacao dos eua","inflacao americana") &&
         tem("subiu","sobe","acelerou","acelera","acima do esperado","veio acima","surpreendeu") &&
         !tem("menos que o esperado","abaixo do esperado","veio abaixo","desacelerou")) ||
        tem("juros nos eua sobem","juros nos eua subiram","juros americanos sobem",
            "fed elevou","fed eleva os juros","fed aumentou os juros"))
      selo("pré","pressiona","Fato: juro americano maior puxa o juro longo no Brasil pra cima; quem tem pré longo perde na marcação.");
    if (tem("reduz previsao do pib","reduz previsao para o pib","corta previsao do pib","previsao do pib cai") ||
        (tem("previsao do pib","projecao do pib") && tem("reduz","corta","caiu")))
      selo("bolsa","pressiona","Fato: previsão de crescimento menor (revisão publicada) derruba lucro esperado das empresas; quem está em ações perde.");
    if (tem("ipca acima","inflacao acima do esperado"))
      selo("pré","pressiona","Fato: inflação acima do esperado adia o corte da Selic; a curva tende a abrir e quem tem pré longo perde na marcação.");
    if (tem("ipca abaixo","inflacao abaixo do esperado"))
      selo("pré","favorece","Fato: inflação abaixo do esperado abre espaço pra Selic cair.");
    if (tem("reduz previsao para juros","reduz a de juros","previsao de juros cai",
            "selic cai","selic caiu","corta a selic","cortou a selic","decide cortar")) {
      selo("pré","favorece","Fato: juro esperado menor (revisão publicada ou corte decidido), pré travado valoriza.");
      selo("pós","pressiona","Fato: Selic esperada menor reduz o carrego futuro do pós-fixado.");
    }
    if (tem("selic sobe","selic subiu","eleva a selic","elevou a selic",
            "aumenta a selic","aumentou a selic","anuncia alta da selic")) {
      selo("pós","favorece","Fato: Selic maior aumenta o carrego do pós-fixado.");
      selo("pré","pressiona","Fato: Selic maior puxa a curva, pré travado perde na marcação.");
    }
    if (tem("divida publica","divida bruta") &&
        !tem("arrecadacao","reduzir a divida","reduzir divida","quer ","pretende") &&
        tem("divida sobe","divida subiu","federal sobe","federal subiu","bruta sobe","bruta subiu","atinge recorde","atingiu recorde","divida aumenta","divida aumentou","divida recorde","divida atinge","divida atingiu","endividamento sobe","endividamento subiu")) {
      selo("pré","pressiona","Fato: dívida maior faz o investidor exigir juro maior pra emprestar ao governo por muitos anos. Juro longo maior derruba o preço de quem já tem título prefixado longo — é a perda que aparece no extrato. Quem fica até o vencimento recebe a taxa combinada.");
      selo("IPCA+","pressiona","Fato: dívida maior faz o investidor exigir juro real maior no IPCA+ longo. Taxa real maior derruba o preço de quem já tem IPCA+ longo no extrato; quem fica até o vencimento recebe inflação mais a taxa combinada.");
    }
    return selos.slice(0, 3);
  }
  /* Projeções: classe influenciada com ▲▼; azul = lado esperado. */
  const exp = expectativasAgenda(d);
  const ind = (nome) => (d.indicadores || []).find((x) => x.nome === nome) || {};
  const baseTxt = (nome, rotulo) => { const x = ind(nome);
    return x.valor ? rotulo + " " + x.valor + (x.referencia ? " (" + x.referencia + ")" : "") : null; };
  const baseSelic = baseTxt("Meta Selic", "Selic hoje");
  const baseDivida = baseTxt("Dívida bruta", "dívida bruta do governo geral hoje");
  const baseIpca = baseTxt("IPCA do mês", "IPCA do mês anterior");
  const baseUst = baseTxt("UST 10a", "juro EUA 10 anos hoje");
  const basePtax = baseTxt("PTAX venda", "dólar hoje");
  const baseIbov = baseTxt("Ibovespa", "Ibovespa hoje");
  const comBase = (nota, base) => nota + (base ? " Cenário base: " + base + "." :
    " Sem cenário base coletado na base.");
  if (tem("inflacao nos eua","inflacao dos eua","inflacao americana","juros nos eua","juros americanos"," fed ","fed eleva","fed corta")) {
    let espera = null, nota = "ainda não saiu: quando sair, pode puxar a taxa longa pra qualquer lado.";
    if (tem("acima do esperado","antecipa altas","alta de juros","altas de juros","deve subir","pode subir","elevar os juros","subir os juros")) {
      espera = "pressiona"; nota = "a projeção publicada é de juro americano maior, que puxaria o juro longo aqui e faria quem tem pré longo perder na marcação.";
    } else if (tem("corte de juros","cortar os juros","deve cair","pode cair")) {
      espera = "favorece"; nota = "a projeção publicada é de juro americano menor, que derrubaria o juro longo aqui e faria quem tem pré longo ganhar na marcação.";
    }
    proj("pré", espera, comBase(nota.startsWith("a projeção") ? "Projeção: " + nota : "Projeção: inflação/juro dos EUA " + nota, baseUst));
  }
  if (tem("deficit") && !tem("divida publica","divida bruta")) {
    const prim = ind("Primário 12m gov. central");
    proj("pré", null, "Projeção: déficit é fluxo (quanto falta no período), não o estoque da dívida. Se vier maior que o cenário base, a curva abre e quem tem pré longo perde na marcação (▼); menor, a curva fecha e ganha." + (prim.valor ? " Cenário base: resultado primário do governo central em 12 meses " + prim.valor + " (pode ser conceito diferente do déficit do título)." : " Sem cenário base coletado."));
  } else if (tem("divida publica","divida bruta","deficit")) {
    /* Nível projetado (ex.: R$ 11,5 tri) sem cenário base comparável
       NÃO ganha azul: não dá pra dizer se é maior que o esperado.
       Azul só com direção explícita (subir/cair) ou % do PIB
       comparável à dívida bruta da base. Dívida maior pressiona a
       taxa longa: pré/IPCA+ perdem (▼), nunca inflação pra baixo. */
    let espera = null, notaBase;
    const pctPib = String(n.titulo || "").match(/([\d.,]+)\s*%\s*(?:do\s*)?PIB/i);
    const divNum = parseFloat(String(ind("Dívida bruta").valor || "").replace(".", "").replace(",", "."));
    if (tem("quer ","pretende","planeja","promete")) espera = null;
    else if (tem("deve subir","pode subir","vai subir","aumentar","crescer")) espera = "pressiona";
    else if (tem("deve cair","pode cair","vai cair","reduzir","queda da divida")) espera = "favorece";
    else if (pctPib && isFinite(divNum)) {
      const projNum = parseFloat(pctPib[1].replace(".", "").replace(",", "."));
      espera = projNum > divNum ? "pressiona" : projNum < divNum ? "favorece" : null;
    }
    const tri = String(n.titulo || "").match(/R\$\s*([\d.,]+)\s*(?:trilhões|trilhão)/i);
    const dpf = d.divida_dpf || null;
    const baseDpf = dpf && isFinite(dpf.valor_tri)
      ? "estoque da Dívida Pública Federal em mercado hoje R$ " +
        String(dpf.valor_tri.toFixed(2)).replace(".", ",") + " tri (" +
        dpf.referencia + ", Tesouro Nacional)" : null;
    /* Nominal futuro > estoque hoje é aritmética (cresce com inflação/
       PIB), não expectativa: sem trajetória esperada, sem azul. */
    const numTit = numeroTitulo();
    notaBase = baseDivida
      ? " Cenário base: " + baseDivida + " — conceito diferente da Dívida Pública Federal nominal do título" + (numTit ? " (" + numTit + " projetados)" : "") + "; sem o nível atual dela na base, não dá pra dizer se é maior que o cenário base, por isso sem azul."
      : " Sem cenário base coletado na base, por isso sem azul.";
    if (tri && baseDpf) { const _h = String(n.titulo||"").match(/em (20\d\d)/); const _pt = parseFloat(tri[1].replace(".","").replace(",",".")); const _cresc = isFinite(_pt) && dpf.valor_tri ? Math.round((_pt/dpf.valor_tri-1)*100) : null;
      notaBase = " Cenário base: " + baseDpf + "; projeção de " + tri[0] + (_h ? " em " + _h[1] : "") + (_cresc != null ? " (+" + _cresc + "% sobre o estoque de hoje)" : "") + ". Dívida nominal cresce com inflação e PIB: sem a trajetória que o mercado esperava, maior que hoje não diz se é pior que o esperado — por isso sem azul."; espera = null; }
    else if (espera && pctPib) notaBase = " Cenário base: " + baseDivida + "; projeção de " + pctPib[0] + " difere dela na direção do azul.";
    else if (espera) notaBase = " Cenário base: " + (baseDivida || "sem cenário base coletado") + "; azul é a direção explícita do título.";
    const porquePre = "Projeção: se a dívida vier maior que o cenário base, o investidor vai exigir juro maior pra emprestar ao governo por muitos anos. Juro longo maior derruba o preço de quem já tem título prefixado longo no extrato (▼); menor que o base, o preço sobe. Quem fica até o vencimento recebe a taxa combinada." + notaBase;
    const porqueIpca = "Projeção: se a dívida vier maior que o cenário base, o investidor vai exigir juro real maior no IPCA+ longo. Taxa real maior derruba o preço de quem já tem IPCA+ longo no extrato (▼); menor que o base, o preço sobe. Quem fica até o vencimento recebe inflação mais a taxa combinada." + notaBase;
    proj("pré", espera, porquePre);
    proj("IPCA+", espera, porqueIpca);
  }
  if (tem("selic","juros") && !tem("eua","americanos"," fed ")) {
    if (tem("selic sobe","selic subir","selic deve subir","selic pode subir","alta da selic","elevar a selic","subir a selic","juros sobem","juros devem subir","alta de juros")) {
      proj("pós","favorece",comBase("Projeção: Selic maior aumentaria o carrego do pós; azul é o lado projetado.", baseSelic));
      proj("pré","pressiona",comBase("Projeção: Selic maior puxaria a curva; azul é o lado projetado.", baseSelic));
    } else if (tem("selic cai","selic cair","selic deve cair","selic pode cair","deve cair para","corte","cortar a selic","juros caem","juros devem cair","queda de juros","reduzir a selic")) {
      proj("pré","favorece",comBase("Projeção: Selic menor valorizaria o pré travado; azul é o lado projetado.", baseSelic));
      proj("pós","pressiona",comBase("Projeção: Selic menor reduziria o carrego do pós; azul é o lado projetado.", baseSelic));
    }
  }
  if (tem("ipca-15","ipca","inflacao") && !tem("eua","americana")) {
    let espera = null, nota = "quando sair, acima do esperado abre a curva e quem tem pré longo perde na marcação; abaixo, fecha e ganha.";
    if (tem("pode acelerar","deve acelerar","acelerar")) { espera = "pressiona"; nota = "a projeção publicada é de aceleração, que abriria a curva e faria quem tem pré longo perder na marcação."; }
    else if (tem("pode desacelerar","deve desacelerar","desacelerar")) { espera = "favorece"; nota = "a projeção publicada é de desaceleração, que fecharia a curva e faria quem tem pré longo ganhar na marcação."; }
    else if (tem("ipca-15") && exp["ipca-15"] && isFinite(exp["ipca-15"].valor) && isFinite(exp["ipca-15"].anterior)) {
      const e = exp["ipca-15"];
      espera = e.valor > e.anterior ? "pressiona" : e.valor < e.anterior ? "favorece" : null;
      nota = "mercado espera " + String(e.valor).replace(".", ",") + "% (" + e.rotulo + "), contra " +
        String(e.anterior).replace(".", ",") + "% no mês anterior.";
    }
    proj("pré", espera, nota.includes("mercado espera") ? "Projeção: inflação " + nota : comBase("Projeção: inflação " + nota, baseIpca));
  }
  if (tem("dolar deve cair","dolar pode cair"))
    proj("câmbio","pressiona",comBase("Projeção: dólar menor reduziria o ganho de quem tem dólar; azul é o lado projetado.", basePtax));
  if (tem("dolar deve subir","dolar pode subir"))
    proj("câmbio","favorece",comBase("Projeção: dólar maior aumentaria o ganho de quem tem dólar; azul é o lado projetado.", basePtax));
  if (tem("bolsa deve subir","ibovespa deve subir","bolsa pode subir","ibovespa pode subir"))
    proj("bolsa","favorece",comBase("Projeção: bolsa maior beneficiaria quem está em ações; azul é o lado projetado.", baseIbov));
  if (tem("bolsa deve cair","ibovespa deve cair","bolsa pode cair","ibovespa pode cair"))
    proj("bolsa","pressiona",comBase("Projeção: bolsa menor prejudicaria quem está em ações; azul é o lado projetado.", baseIbov));
  if (tem("ormuz","petroleo") && tem("ameaca","restringir","risco"))
    proj("pré",null,"Projeção: choque de petróleo encareceria combustível e inflação e abriria a curva, com perda na marcação do pré longo; sem choque, o contrário. É risco publicado, não expectativa de mercado — por isso sem azul. Sem cenário base de preço do petróleo coletado para comparar.");
  return selos.slice(0, 3);
}
function noticiasHTML(d) {
  const cultura = /tributo a|festival|show |cinema|novela|futebol|recordar tv|triplica em reais|perde força em dólar/i;
  const diaNum = (n) => { const [dd, mm, aa] = String(n.data || "").split("/").map(Number);
    return aa ? aa * 10000 + mm * 100 + dd : 0; };
  const hojeNum = Math.max(0, ...(d.noticias || []).map(diaNum));
  const pontos = (n) => (diaNum(n) === hojeNum ? 10 : diaNum(n) >= hojeNum - 1 ? 4 : 0)
    + (/agência brasil/i.test(n.fonte || "") ? 6 : 0)
    + (selosNoticia(n, d).length ? 3 : 0)
    + Math.min(3, Number(n.relevancia) || 0);
  const itens = (d.noticias || [])
    .filter((n) => !cultura.test(n.titulo || "") ||
            /imposto|taxa|orçamento|orcamento/i.test(n.titulo || ""))
    .filter((n) => selosNoticia(n, d).length || pontos(n) >= 13 ||
            /selic|ipca|infla|juros|dólar|dolar|ibovespa|bolsa|dívida|divida|pib|focus|reforma tributária/i.test(n.titulo || ""))
    .map((n, i) => [n, i])
    .sort((a, b) => pontos(b[0]) - pontos(a[0]) || diaNum(b[0]) - diaNum(a[0]) || a[1] - b[1])
    .map(([n]) => n)
    .slice(0, 12);
  if (!itens.length) return "";
  const render = (n) => {
    const titulo = glossar(n.titulo_curto || n.titulo);
    const resumo = resumoCurto(n);
    const selos = selosNoticia(n, d).map((x) => {
      if (x.estado === "projecao") {
        const cima = x.espera === "favorece" ? '<span class="seta-espera">▲</span>' : "▲";
        const baixo = x.espera === "pressiona" ? '<span class="seta-espera">▼</span>' : "▼";
        return `<details class="selo-det"><summary class="selo-classe projecao" title="${esc(x.porque)}">${cima}${baixo} ${esc(x.classe)}</summary><div class="selo-porque">${esc(x.porque)}</div></details>`;
      }
      const seta = x.direcao === "favorece" ? "▲" : "▼";
      return `<details class="selo-det"><summary class="selo-classe ${esc(x.direcao)}" title="${esc(x.porque)}">${seta} ${esc(x.classe)}</summary><div class="selo-porque">${esc(x.porque)}</div></details>`;
    }).join("");
    const data = String(n.data || "").slice(0, 5);
    // Horário só quando a fonte deu hora (publicado_em); fonte só com
    // data mostra só a data. "Há X" calculado no navegador, não envelhece
    // entre exportações; hora no futuro não vira frescor inventado.
    let quando = data;
    const pub = n.publicado_em ? new Date(n.publicado_em) : null;
    if (pub && !isNaN(pub)) {
      const agora = new Date();
      const partes = (x) => Object.fromEntries(new Intl.DateTimeFormat("pt-BR",
        {timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit",
         day: "2-digit", hour: "2-digit", minute: "2-digit",
         hourCycle: "h23"}).formatToParts(x).map((p) => [p.type, p.value]));
      const pa = partes(agora), pp = partes(pub);
      const dias = Math.round((Date.UTC(pa.year, pa.month - 1, pa.day) -
        Date.UTC(pp.year, pp.month - 1, pp.day)) / 86400000);
      const hora = `${pp.hour}h${pp.minute}`;
      const rotulo = dias === 0 ? "hoje" : dias === 1 ? "ontem" : data;
      const min = Math.floor((agora - pub) / 60000);
      let ha = "";
      if (min >= 1 && min < 60) ha = ` · há ${min} min`;
      else if (min >= 60 && min < 48 * 60) {
        const h = Math.floor(min / 60), m = min % 60;
        ha = ` · há ${h}h${m ? String(m).padStart(2, "0") : ""}`;
      }
      quando = `${rotulo} às ${hora}${ha}`;
    }
    return `<div class="noticia"><div class="tit">${n.url
      ? `<a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(titulo)}</a>` : esc(titulo)}</div>
      ${resumo ? `<div class="res">${esc(resumo)}</div>` : ""}
      ${selos ? `<div class="selos">${selos}</div>` : ""}
      <div class="fonte">${esc(n.fonte)}${quando ? ` · ${esc(quando)}` : ""}</div></div>`;
  };
  const resto = itens.slice(6);
  return `<div class="card"><h2>O que importa hoje</h2><div class="legenda-selos"><span class="sobe">▲</span> classe ganha · <span class="cai">▼</span> classe perde (fato) &nbsp;·&nbsp; ▲▼ projeção, pode virar pra qualquer lado &nbsp;·&nbsp; <span class="seta-espera">▲</span> azul = lado projetado/esperado · toque no selo pra ver o número e o porquê</div>` +
    itens.slice(0, 6).map(render).join("") +
    (resto.length ? `<details class="ver-mais"><summary>Ver mais ${resto.length} notícias</summary>${resto.map(render).join("")}</details>` : "") +
    `</div>`;
}
const EVENTO_SIMPLES = [
  [/^Focus/i, "Focus — expectativas dos economistas"],
  [/IPCA-15/i, "IPCA-15 — prévia da inflação"],
  [/^IPCA/i, "IPCA — inflação do mês"],
  [/Copom|Selic/i, "Copom — decisão de juros"],
  [/Desemprego|PNAD/i, "Desemprego — PNAD"],
  [/Renda e gastos/i, "Renda e gastos das famílias — EUA"],
  [/PMI/i, "PMI da China — atividade"],
  [/HICP|Inflação.*Eurostat/i, "Inflação na Europa (HICP)"],
  [/IBC/i, "Atividade mensal"],
  [/PIB/i, "PIB — crescimento da economia"],
];
function eventoSimples(e) {
  for (const [re, rot] of EVENTO_SIMPLES) if (re.test(e.evento || "")) return rot;
  let nome = String(e.evento || "").replace(/\s*\((IBGE|BEA|BCB|Eurostat)\)\s*/g, "").trim();
  const pais = {EUA: " nos EUA", China: " na China", Europa: " na Europa"}[e.regiao];
  if (pais && !nome.toLowerCase().includes(pais.trim().split(" ").pop().toLowerCase()))
    nome += pais;
  return nome;
}
function porqueImporta(e) {
  const t = String(e.evento || "").toLowerCase();
  if (/ipca-15/.test(t)) return "é a prévia do IPCA: antecipa a inflação do mês e mexe na expectativa de quando a Selic cai";
  if (/copom/.test(t)) return "decide a Selic e o tom do comunicado move a curva inteira";
  if (/ipca/.test(t)) return "é a inflação oficial: acima do esperado, o Banco Central demora a baixar a Selic";
  if (/focus/.test(t)) return "mostra se os economistas revisaram inflação e Selic pra cima ou pra baixo";
  if (/renda e gastos/.test(t)) return "termômetro do consumo e da inflação de serviços nos EUA, que puxa o juro americano e o dólar";
  const p = String(e.porque || "").split(". ")[0].trim();
  return p ? p.charAt(0).toLowerCase() + p.slice(1) : "";
}
const CONCEITOS = [
  [/focus/i, "Pesquisa semanal do Banco Central com economistas de mercado: o que eles esperam para inflação, Selic, PIB e câmbio."],
  [/ipca-15/i, "Prévia da inflação do mês, coletada antes do IPCA cheio. Antecipa a direção; não substitui o número final."],
  [/ipca/i, "Inflação oficial do mês (IBGE). Corrige o IPCA+ e é o índice que a meta do Banco Central persegue."],
  [/copom/i, "Comitê do Banco Central que decide a Selic. A decisão e o comunicado movem a curva inteira."],
  [/pnad|desemprego/i, "Taxa de desocupação (IBGE), média de três meses."],
  [/ibc/i, "Índice mensal de atividade do Banco Central; antecede o PIB."],
  [/pib/i, "Produção da economia no trimestre (IBGE)."],
  [/renda e gastos/i, "Renda e consumo das famílias nos EUA; termômetro da inflação de serviços americana."],
  [/pmi/i, "Pesquisa com gerentes de compras: acima de 50, atividade expandindo; abaixo, contraindo."],
  [/comércio internacional|comercio internacional/i, "Exportações menos importações: saldo do comércio com o exterior."],
  [/indústria|industria|pim/i, "Produção industrial do mês (IBGE)."],
  [/serviços|servicos|pms/i, "Volume de serviços do mês (IBGE), maior setor da economia."],
  [/varejo|pmc/i, "Vendas do varejo no mês (IBGE): consumo das famílias em lojas."],
];
function agendaHTML(d) {
  const itens = (d.agenda || [])
    .filter((e) => !/monthly report|economic benefits/i.test(e.evento || ""))
    .slice(0, 5);
  const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, t]));
  if (!itens.length) return "";
  const dias = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
  const linhas = itens.map((e) => {
    const [dia, mes, ano] = String(e.data || "").split("/").map(Number);
    const semana = dia ? dias[new Date(ano, mes - 1, dia).getDay()] : "";
    let ant = e.anterior_curto || "";
    if (!ant) {
      const derivado = /IPCA-15/i.test(e.evento) ? ind["IPCA-15 do mês"]?.valor
        : /Desemprego|PNAD/i.test(e.evento) && !/Eurostat/i.test(e.evento) ? ind["Desemprego PNAD"]?.valor
        : /Indústria|PIM/i.test(e.evento) && /IBGE/i.test(e.evento) ? ind["Indústria PIM m/m"]?.valor
        : /Serviços|PMS/i.test(e.evento) && /IBGE/i.test(e.evento) ? ind["Serviços PMS m/m"]?.valor
        : /Varejo|PMC/i.test(e.evento) && /IBGE/i.test(e.evento) ? ind["Varejo PMC m/m"]?.valor
        : /IBC/i.test(e.evento) ? ind["IBC-Br mensal"]?.valor : null;
      const antNum = parseNum(e.anterior);
      ant = derivado || (antNum != null && /%/.test(e.anterior || "") &&
        !/Boletim|sem dado|sem consenso/.test(e.anterior || "") ? `${fmt(antNum)}%` : "");
    }
    const esp = e.expectativa_curta ||
      ((parseNum(e.expectativa) != null && /%/.test(e.expectativa || "") &&
        !/sem consenso|própria/.test(e.expectativa || ""))
        ? `${fmt(parseNum(e.expectativa))}%` : "");
    const antN = parseNum(ant), espN = parseNum(esp);
    const antLongo = ant && ant.length > 22 ? ant : "";
    if (antLongo) ant = "";
    /* "ano passado: 5,4% um ano atrás" e "0,25% em 12/25": ruído fora. */
    const anoPassado = String(e.ano_passado || "")
      .replace(/\s*um ano atrás\s*$/i, "").replace(/\s+em \d{2}\/\d{2}$/, "");
    const [espValor, ...espRef] = String(esp || "").split(" · ");
    const temNum = Boolean(ant || espValor);
    /* Variação esperado vs. anterior, como no protótipo aprovado:
       sinal sempre, cor só na direção (verde subiu, vermelho caiu). */
    let delta = "";
    if (antN != null && espN != null && espN !== antN) {
      const dif = espN - antN;
      delta = `<span class="ag-delta ${dif > 0 ? "sobe" : "cai"}">${dif > 0 ? "▲ +" : "▼ -"}${fmt(Math.abs(dif))} p.p.</span>`;
    }
    /* Anterior e esperado lado a lado, cada um na sua coluna, numa
       linha só — igual ao protótipo aprovado (Opção 1). Sem número,
       travessão discreto na coluna; no mobile o bloco some. */
    const numeros = `<div class="ag-nums-m${temNum ? "" : " vazio"}">
      <div class="ag-num"><span class="ag-lab">Anterior</span><div class="ag-v dim">${ant ? esc(ant) : '<span class="ag-dash">—</span>'}</div>${anoPassado && !espValor ? `<div class="ag-ref">ano passado ${esc(anoPassado)}</div>` : ""}</div>
      <div class="ag-num"><span class="ag-lab">Esperado</span><div class="ag-v">${espValor ? esc(espValor) : '<span class="ag-dash">—</span>'}</div>${delta ? `<div>${delta}</div>` : ""}${espRef.length ? `<div class="ag-ref">${esc(espRef.join(" · "))}</div>` : ""}${anoPassado && espValor ? `<div class="ag-ref">ano passado ${esc(anoPassado)}</div>` : ""}</div>
    </div>`;
    const conceito = e.conceito ||
      (CONCEITOS.find(([re]) => re.test(e.evento || "")) || [])[1] || "";
    const importancia = String(e.porque || "").split(". ")[0];
    const nome = eventoSimples(e);
    const [conceitoNome, ...restoNome] = nome.split(" — ");
    const titulo = conceito
      ? `<details class="conceito"><summary><span class="palavra">${esc(conceitoNome)}</span>${restoNome.length ? ` <span class="ag-sub">— ${esc(restoNome.join(" — "))}</span>` : ""}</summary><div class="det">${esc(conceito)}${importancia ? `<br><b>Por que importa:</b> ${esc(importancia.replace(/\.$/, ""))}.` : ""}</div></details>`
      : esc(nome);
    /* Consequência em toda linha, cadeia completa e curta: número
       sem utilidade prática não serve. Boletim anterior do Focus só
       como base de comparação, com % e o que olhar na revisão. */
    /* Base do Focus curta, como no protótipo: "Base: IPCA 2026
       5,22% · Selic 13,75%. Subirem segura o corte; caírem, a
       curva fecha." */
    const baseFocus = antLongo
      ? "Base: " + antLongo.replace(/Selic fim de ano \d{4}/, "Selic")
          .replace(/(\d+,\d+)(?!\s*%)/g, "$1%")
          .split(" · ").map((t) => `<b>${esc(t)}</b>`).join(" · ") +
        (/focus/i.test(e.evento || "") ? ". Subirem segura o corte; caírem, a curva fecha" : "")
      : "";
    let consequencia = baseFocus ||
      (/ipca-15/i.test(e.evento || "") ? "Acima do esperado, segura o corte da Selic; a curva abre e o pré longo perde na marcação"
      : /renda e gastos/i.test(e.evento || "") ? "Consumo forte segura o juro dos EUA alto; canal aqui: <b>dólar e juro longo</b>"
      : /pmi/i.test(e.evento || "") && /china/i.test(e.regiao || e.evento || "") ? "China forte sustenta <b>minério e exportação</b>; fraca pesa em Vale e dólar"
      : /pmi/i.test(e.evento || "") ? "Acima de 50, atividade expandindo; abaixo, contraindo — mexe em dólar e apetite por risco"
      : /desemprego|pnad/i.test(e.evento || "") && /brasil|^br$/i.test(e.regiao || "") ? "Emprego forte sustenta renda e consumo — e segura o corte da Selic"
      : esc(porqueImporta(e)));
    consequencia = consequencia.charAt(0).toUpperCase() + consequencia.slice(1);
    if (!/[.!?]$/.test(consequencia)) consequencia += ".";
    const imp = /alto/i.test(e.impacto) ? ["alto", 3] : /médio|medio/i.test(e.impacto) ? ["médio", 2] : ["baixo", 1];
    const ticks = `<span class="ag-ticks" aria-hidden="true">${[1, 2, 3].map((i) => `<i class="${i <= imp[1] ? "on" : ""}"></i>`).join("")}</span>`;
    const mesmoDia = e.data && e.data === agendaHTML._ultimaData;
    agendaHTML._ultimaData = e.data;
    return `<div class="ag-row">
      <div class="ag-data${mesmoDia ? " mesmo" : ""}"><span class="ag-dow">${esc(semana)}</span><span class="ag-dia">${esc(String(e.data || "").slice(0, 5))}</span></div>
      <div class="ag-hora">${esc(e.hora || "")}</div>
      <div class="ag-ev">${titulo}<div class="ag-cons">${consequencia}</div></div>
      ${numeros}
      <div class="ag-imp">${ticks}<span>${imp[0]}</span></div></div>`;
  }).join("");
  agendaHTML._ultimaData = null;
  return `<div class="card agenda-card">
    <div class="ag-head"><h2>Próximos dias</h2><span class="ag-head-sub">o que pode mexer no preço</span><span class="ag-head-dir">horário de Brasília</span></div>
    <div class="ag-cols"><span>Data</span><span>Hora</span><span>Dado</span><span class="r">Anterior</span><span class="r">Esperado</span><span class="r">Impacto</span></div>
    ${linhas}
    <div class="ag-foot"><span><b>Impacto</b> = quanto o dado costuma mexer em juro, dólar e bolsa</span><span>Toque no nome do dado: o que é e por que importa</span></div></div>`;
}
function mundoHTML(d) {
  const rows = d.overnight || [];
  if (!rows.length) return "";
  const quer = ["S&P 500", "Nasdaq", "Nikkei 225", "Stoxx 600 (ETF)", "UST 10a", "VIX", "Ouro", "Petróleo Brent"];
  const rotulo = {"Stoxx 600 (ETF)": "Europa (Stoxx)", "UST 10a": "Juro EUA 10 anos",
                  "VIX": "VIX — medo do mercado", "Nikkei 225": "Nikkei (Japão)",
                  "S&P 500": "S&P 500 (EUA)", "Nasdaq": "Nasdaq (EUA)", "Petróleo Brent": "Petróleo Brent"};
  const EXPLICA_MUNDO = {
    "S&P 500": ["Índice das 500 maiores empresas dos EUA.", "O que importa é a direção do dia e da semana, não o nível em pontos.", "Bolsa americana subindo costuma ajudar a bolsa daqui e segurar o dólar; caindo forte, o contrário."],
    "Nasdaq": ["Índice das empresas de tecnologia dos EUA.", "É o índice que mais oscila lá fora: direção do dia e da semana é o que conta.", "Tecnologia caindo lá fora costuma pesar no apetite por risco aqui também."],
    "Nikkei 225": ["Índice da bolsa do Japão, que fecha antes de o Brasil abrir.", "Serve como termômetro da madrugada: direção, não nível.", "Ásia em alta na madrugada tende a abrir o dia com apetite por risco; em queda, cautela."],
    "Stoxx 600 (ETF)": ["Índice amplo das bolsas da Europa.", "Só a variação interessa aqui: Europa subindo ou caindo no dia.", "Europa em queda costuma vir com dólar forte no mundo todo, inclusive aqui."],
    "Ouro": ["Preço da onça de ouro em dólar.", "Ouro subindo forte costuma ser busca de proteção em momento de medo; caindo, alívio.", "Não mexe direto na renda fixa daqui, mas confirma (ou não) o clima de medo do VIX."],
    "Petróleo Brent": ["Preço do barril de petróleo Brent, referência mundial.", "Petróleo subindo encarece combustível e empurra a inflação; caindo, barateia os dois.", "Mexe em Petrobras, inflação esperada e, por tabela, na expectativa de Selic."],
  };
  const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, simples(t)]));
  const sel = quer.map((q) => rows.find((r) => r.ativo === q)).filter(Boolean);
  const ref = sel[0]?.referencia ? String(sel[0].referencia).slice(0, 5) : "";
  const pill = (txt, rot) => {
    if (!txt) return "";
    const v = parseNum(txt);
    const neg = String(txt).trim().startsWith("-");
    /* Uma cor por bloco: gráfico é da semana, então só o pill da
       semana é colorido; o do dia vai neutro com seta e sinal. */
    const cls = rot !== "semana" || v == null || v === 0 ? "neutro" : neg ? "cai" : "sobe";
    const seta = v == null || v === 0 ? "●" : neg ? "▼" : "▲";
    /* Seta não substitui sinal, pill do Lá fora idem: ▲ +1,20% · ▼ -0,06%. */
    const sinal = v == null || v === 0 ? "" : neg ? "-" : "+";
    return `<span class="var-pill ${cls}"><small>${rot}</small> ${seta} ${sinal}${esc(String(txt).trim().replace(/^[+\-−]/, ""))}</span>`;
  };
  const linhas = sel.map((r) => {
    const semTxt = /na semana/.test(r.semana || "") && !/indisponível/.test(r.semana)
      ? r.semana.replace(" na semana", "").replace(/\s*\(vs.*\)/, "") : "";
    const bolsa = ["S&P 500", "Nasdaq", "Nikkei 225", "Stoxx 600 (ETF)"].includes(r.ativo);
    const valor = bolsa ? "" : r.ativo === "VIX" && !/pts/.test(r.valor) ? `${r.valor} pts` : r.valor;
    const tile = r.ativo === "UST 10a" ? ind["UST 10a"] : r.ativo === "VIX" ? ind["VIX"] : null;
    const nome = tile && EXPLICA[tile.nomeOriginal]
      ? explicaTile({...tile, nome: rotulo[r.ativo] || r.ativo})
      : EXPLICA_MUNDO[r.ativo]
        ? explicaTexto(rotulo[r.ativo] || r.ativo, rotulo[r.ativo] || r.ativo, EXPLICA_MUNDO[r.ativo])
        : esc(rotulo[r.ativo] || r.ativo);
    // Gráfico = semana do pill, ponto-base idêntico (spark_semana).
    // JSON antigo sem o campo: últimos 6 pontos da série de 24, nunca
    // a janela inteira nem o gráfico longo do tile de juro/VIX.
    const spark = r.spark_semana?.length >= 2 ? r.spark_semana
      : r.spark?.length >= 4 ? r.spark.slice(-6) : [];
    const consequencia = r.ativo === "Petróleo Brent" ? `<div class="mundo-nota">mexe em combustível, inflação e Petrobras</div>`
      : r.ativo === "Ouro" ? `<div class="mundo-nota">subindo forte, costuma ser busca de proteção</div>` : "";
    const vixNota = r.ativo === "VIX"
      ? `<div class="mundo-nota">${parseNum(r.valor) < 20 ? "abaixo de 20: medo baixo" : parseNum(r.valor) < 30 ? "20–30: atenção" : "acima de 30: medo alto"}</div>` : "";
    const refLinha = r.referencia ? String(r.referencia).slice(0, 5) : "";
    return `<div class="mundo-row">
      <div class="mundo-nome">${nome}${valor ? `<span class="mundo-valor">${esc(valor)}${refLinha ? ` · ${esc(refLinha)}` : ""}</span>` : refLinha ? `<span class="mundo-valor">${esc(refLinha)}</span>` : ""}${vixNota}${consequencia}</div>
      <div class="mundo-spark">${sparkHTML(spark, false)}</div>
      <div class="mundo-vars">${pill(r.variacao_pct, refLinha && refLinha !== ref ? refLinha : "dia")}${pill(semTxt, "semana") || `<span class="var-pill neutro"><small>semana</small> —</span>`}</div></div>`;
  }).join("");
  return `<div class="card"><h2>Lá fora · dia e semana</h2>
    ${linhas}
    <p class="nota">Foto do último fechamento. Verde subiu, vermelho caiu — gráfico da semana, igual ao número ao lado.</p></div>`;
}
function gradeHTML(d) {
  const grupos = {};
  for (const t of d.indicadores || []) (grupos[t.grupo] ||= []).push(simples(t));
  if (!Object.keys(grupos).length) return "";
  const deltaHTML = (t) => {
    /* Uma cor de direção por bloco (Wallace 21/12 15:20): o delta vs
       anterior vai neutro com seta; a cor é do gráfico da janela
       longa e do número dela embaixo do gráfico. */
    if (!t.delta) return "";
    const neg = String(t.delta).trim().startsWith("-");
    const pos = String(t.delta).trim().startsWith("+");
    const seta = neg ? "▼ " : pos ? "▲ " : "";
    const sufixo = pos || neg ? " vs anterior" : "";
    /* Seta não substitui sinal: ▲ +0,19 p.p. · ▼ -0,10 p.p. */
    return `<span class="neutro-txt">${seta}${esc(String(t.delta).trim())}</span>${sufixo}`;
  };
  return `<h2 class="secao">Indicadores · nível, movimento e referência</h2><p class="sub">Clique no nome pra ver o que é e como julgar. Verde subiu, vermelho caiu na janela do gráfico, escrita embaixo dele.</p>` +
    Object.entries(grupos).map(([grupo, tiles]) =>
      `<h3 class="grupo">${esc(grupo)}</h3><div class="tiles">` + tiles.map((t) =>
        `<div class="tile"><div class="t-nome">${explicaTile(t) || esc(t.nome)}</div>
          <div class="t-valor">${esc(t.valor)}</div>
          <div class="t-delta">${deltaHTML(t)}</div>
          ${t.escada ? escadaHTML(t.escada) + `<div class="t-janela">gráfico: ${escadaRotulo(t.escada)}</div>` : sparkHTML(t.caminho) + (t.caminho.length >= 2 && t.janelaDelta ? `<div class="t-janela">gráfico ${t.janelaRotulo}: <span class="${t.janelaDelta.cls}">${t.janelaDelta.seta} ${t.janelaDelta.texto}</span></div>` : "")}
          <div class="t-ref">${esc([t.refEsp || t.referencia || "", t.refData ? "ref. " + t.refData : ""].filter(Boolean).join(" · "))}</div>
          ${t.prox ? `<div class="t-prox">próxima divulgação: ${esc(t.prox)}</div>` : ""}</div>`
      ).join("") + `</div>`).join("");
}
function curvaHTML(d) {
  const curva = d.curva || {};
  const v = curva.vertices || [];
  if (!v.length) return "";
  const serie = curva.serie || {};
  const anos = serie.anos?.length ? serie.anos : v.map((x) => x.anos);
  const pref = serie.prefixada?.length ? serie.prefixada : v.map((x) => x.prefixada);
  const real = serie.ipca_mais?.length ? serie.ipca_mais : v.map((x) => x.ipca_mais);
  const be = v.map((x) => x.breakeven);
  const todos = [...pref, ...real, ...be].filter((x) => x != null);
  const min = Math.floor(Math.min(...todos)) - 1, max = Math.ceil(Math.max(...todos)) + 1;
  const X = (a) => 40 + a / 10 * 450; // eixo linear: log comprimia o prazo longo sem avisar
  const Y = (val) => 140 - (val - min) / (max - min) * 120;
  const linha = (vals, as) => vals.map((val, i) => val == null ? "" : `${X(as[i]).toFixed(0)},${Y(val).toFixed(0)}`).filter(Boolean).join(" ");
  const v5 = v.find((x) => x.anos === 5) || v[v.length - 1];
  const v10 = v.find((x) => x.anos === 10);
  return `<div class="card"><h2>Quanto o mercado paga pra emprestar ao governo</h2><p class="nota">Curva ANBIMA${curva.data ? " de " + esc(curva.data) : ""}.</p>
    <svg viewBox="0 0 520 170" width="100%" height="170" role="img" aria-label="Curva de juros">
    <line x1="40" y1="140" x2="500" y2="140" stroke="#24344f"/><line x1="40" y1="20" x2="40" y2="140" stroke="#24344f"/>
    ${[min, Math.round((min + max) / 2), max].map((g) => `<g font-size="10" fill="#93a1b8"><line x1="40" y1="${Y(g)}" x2="500" y2="${Y(g)}" stroke="#1a2740"/><text x="2" y="${Y(g) + 3}">${g}%</text></g>`).join("")}
    <polyline fill="none" stroke="#f5b942" stroke-width="2.5" points="${linha(pref, anos)}"/>
    <polyline fill="none" stroke="#38bdf8" stroke-width="2.5" points="${linha(real, anos)}"/>
    <polyline fill="none" stroke="#7aa2f7" stroke-width="2" stroke-dasharray="5 4" points="${linha(be, v.map((x) => x.anos))}"/>
    <g fill="#93a1b8" font-size="11"><text x="${X(1) - 12}" y="158">1 ano</text><text x="${X(2) - 4}" y="158">2</text><text x="${X(3) - 4}" y="158">3</text><text x="${X(5) - 4}" y="158">5</text><text x="${X(10) - 34}" y="158">10 anos</text></g>
    ${v10 ? `<g font-size="12" font-weight="700"><text x="428" y="${Y(v10.prefixada) - 6}" fill="#f5b942">${fmt(v10.prefixada)}%</text><text x="428" y="${Y(v10.ipca_mais) - 6}" fill="#38bdf8">${fmt(v10.ipca_mais)}%</text></g>` : ""}
    </svg>
    <div class="legenda"><span style="color:#f5b942">— taxa fixa (pré)</span><span style="color:#38bdf8">— IPCA + taxa real</span><span>- - inflação que o mercado espera</span></div>
    <p class="nota">Eixo de baixo: prazo em anos. Eixo da esquerda: taxa ao ano. Linha tracejada só nos prazos marcados (1, 2, 3, 5 e 10 anos).</p>
    <p class="curva-num">Em 5 anos: pré paga <b>${fmt(v5.prefixada)}%</b> · IPCA+ paga inflação <b>+ ${fmt(v5.ipca_mais)}%</b></p>
    <details><summary>O que é isso?</summary><div class="det">Cada linha é a taxa de um prazo. A linha tracejada é a inflação que o mercado espera: em 5 anos, ${fmt(v5.breakeven)}% ao ano — ${v5.breakeven > 4.5 ? "acima do teto da meta de 4,50%: o mercado não espera inflação de volta à meta tão cedo" : "dentro da faixa da meta (teto 4,50%)"}.<br><b>E daí:</b> se a inflação média de 5 anos ficar acima de ${fmt(v5.breakeven)}%, o IPCA+ ganha do pré; abaixo, o pré ganha. Quem já tem o título vê o preço oscilar no extrato, mas quem fica até o vencimento recebe a taxa contratada.</div></details>
  </div>`;
}

/* ---------- consolidado: para onde a economia está indo ---------- */
function consolidadoHTML(d) {
  const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, simples(t)]));
  const raw = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, t]));
  const delta = (n) => { const t = raw[n]; if (!t) return null;
    const v = parseNum(t.delta); if (v == null) return null;
    return String(t.delta).trim().startsWith("-") ? -Math.abs(v) : v; };
  const val = (n) => ind[n]?.valorNum ?? null;
  const focusRev = (nome) => { const ls=(d.focus?.linhas||[]).filter(l=>l.indicador===nome);
    const l=ls.sort((a,b)=>b.ano-a.ano)[0];
    return l?{v:parseNum(l.revisao_4sem), ano:l.ano}:null; };
  // sinal: +1 confirma a direção da frente, -1 vai contra, 0 neutro
  const S = (rotulo, valor, voto, antecedente) => ({rotulo, valor, voto, antecedente: !!antecedente});
  const frentes = [];
  { const sinais=[];
    if (val("IPCA 12 meses")!=null) sinais.push(S("IPCA 12m", ind["IPCA 12 meses"].valor, val("IPCA 12 meses")>4.5?1:val("IPCA 12 meses")<3?-1:0));
    if (delta("IPCA-15 do mês")!=null) sinais.push(S("IPCA-15", ind["IPCA-15 do mês"].valor, delta("IPCA-15 do mês")>0.05?1:delta("IPCA-15 do mês")<-0.05?-1:0, true));
    if (val("Breakeven 5a (Fisher)")!=null) sinais.push(S("Inflação que o mercado espera (5a)", ind["Breakeven 5a (Fisher)"].valor, val("Breakeven 5a (Fisher)")>5?1:val("Breakeven 5a (Fisher)")<4?-1:0, true));
    const fr=focusRev("IPCA (%)"); if (fr?.v!=null) sinais.push(S(`Expectativa de inflação ${fr.ano} (Focus, 4 sem.)`, (fr.v>0?"+":fr.v<0?"-":"")+fmt(Math.abs(fr.v))+" p.p.", fr.v>0.02?1:fr.v<-0.02?-1:0, true));
    frentes.push({nome:"Inflação", tese:"alta", teseContra:"caindo", cons:"segura a Selic alta por mais tempo", consContra:"abre espaço pra Selic cair", sinais}); }
  { const sinais=[];
    if (val("Meta Selic")!=null) sinais.push(S("Selic", ind["Meta Selic"].valor, val("Meta Selic")>=11?1:val("Meta Selic")<8?-1:0));
    if (val("ANBIMA 10a")!=null) sinais.push(S("Juro longo Brasil 10 anos", ind["ANBIMA 10a"].valor, val("ANBIMA 10a")>=12.5?1:val("ANBIMA 10a")<10.5?-1:0));
    /* Sem revisão Focus de 4 semanas: bloco Focus usa 9 semanas. */
    frentes.push({nome:"Juros", tese:"altos", teseContra:"baixos", cons:"pós acompanha a Selic alta; pré longo oscila no extrato se a curva abrir", consContra:"travar taxa longa fica mais importante", sinais}); }
  { const sinais=[];
    const neg=(n,r)=>{ if(val(n)!=null) sinais.push(S(r, ind[n].valor, val(n)<-0.1?1:val(n)>0.4?-1:0)); };
    neg("PIB t/t","PIB do trimestre"); neg("Indústria PIM m/m","Indústria"); neg("Serviços PMS m/m","Serviços");
    if (val("IBC-Br mensal")!=null) sinais.push(S("Atividade mensal", ind["IBC-Br mensal"].valor, val("IBC-Br mensal")<0?1:val("IBC-Br mensal")>0.4?-1:0));
    if (val("Varejo PMC m/m")!=null) sinais.push(S("Varejo", ind["Varejo PMC m/m"].valor, val("Varejo PMC m/m")<0?1:val("Varejo PMC m/m")>0.5?-1:0));
    if (val("Desemprego PNAD")!=null) sinais.push(S("Desemprego", ind["Desemprego PNAD"].valor, val("Desemprego PNAD")>8?1:val("Desemprego PNAD")<6?-1:0));
    const fr=focusRev("PIB Total (%)"); if (fr?.v!=null) sinais.push(S(`Expectativa de PIB ${fr.ano} (Focus, 4 sem.)`, (fr.v>0?"+":fr.v<0?"-":"")+fmt(Math.abs(fr.v))+" p.p.", fr.v<-0.02?1:fr.v>0.02?-1:0, true));
    frentes.push({nome:"Atividade", tese:"caindo", teseContra:"crescendo", cons:"lucro das empresas e emprego tendem a piorar", consContra:"lucro e emprego tendem a melhorar", sinais}); }
  { const sinais=[];
    if (val("Dívida bruta")!=null) sinais.push(S("Dívida bruta", ind["Dívida bruta"].valor, val("Dívida bruta")>=80?1:val("Dívida bruta")<65?-1:0));
    if (val("Primário 12m gov. central")!=null) sinais.push(S("Primário 12m", ind["Primário 12m gov. central"].valor, val("Primário 12m gov. central")<0?1:-1));
    frentes.push({nome:"Fiscal", tese:"dívida alta", teseContra:"dívida caindo", cons:"juro de longo prazo tende a ficar alto", consContra:"juro de longo prazo pode cair", sinais}); }
  { const sinais=[];
    if (val("Inadimplência total")!=null) sinais.push(S("Inadimplência", ind["Inadimplência total"].valor, delta("Inadimplência total")>0.05?1:delta("Inadimplência total")<-0.05?-1:0));
    if (val("Juros às famílias (PF)")!=null) sinais.push(S("Juros às famílias", ind["Juros às famílias (PF)"].valor, val("Juros às famílias (PF)")>=30?1:val("Juros às famílias (PF)")<20?-1:0));
    frentes.push({nome:"Crédito", tese:"caro", teseContra:"mais barato", cons:"empréstimo caro e inadimplência alta", consContra:"empréstimo mais barato", sinais}); }
  { const sinais=[];
    if (val("VIX")!=null) sinais.push(S("Medo global (VIX)", ind["VIX"].valor, val("VIX")>=30?1:val("VIX")<20?-1:0, true));
    if (delta("PTAX venda")!=null) sinais.push(S("Dólar (dia)", ind["PTAX venda"].valor, delta("PTAX venda")>0.3?1:delta("PTAX venda")<-0.3?-1:0));
    if (delta("Diferencial BR–EUA 10a")!=null) sinais.push(S("Diferença de juro BR–EUA", ind["Diferencial BR–EUA 10a"].valor, delta("Diferencial BR–EUA 10a")>5?1:delta("Diferencial BR–EUA 10a")<-5?-1:0));
    if (val("Balança comercial mês")!=null) sinais.push(S("Balança comercial", ind["Balança comercial mês"].valor, val("Balança comercial mês")<0?1:-1));
    if (delta("Ibovespa")!=null) sinais.push(S("Ibovespa (dia)", ind["Ibovespa"].valor, delta("Ibovespa")<-0.5?1:delta("Ibovespa")>0.5?-1:0));
    frentes.push({nome:"Externo", tese:"mercado nervoso", teseContra:"mercado mais calmo", cons:"dólar e bolsa sob estresse", consContra:"dólar e bolsa sem sinal de estresse", sinais}); }
  const validas = frentes.filter(f=>f.sinais.length);
  if (!validas.length) return "";
  for (const f of validas) {
    f.pro = f.sinais.filter(s=>s.voto>0).length;
    f.contra = f.sinais.filter(s=>s.voto<0).length;
    f.total = f.sinais.length;
    f.forca = f.pro - f.contra;
  }
  const get=(n)=>validas.find(f=>f.nome===n);
  const infl=get("Inflação"), ativ=get("Atividade"), ext=get("Externo");
  // síntese = implicação prática da soma dos sinais; sem repetir número dos cards
  let sintese;
  const focusSelicLin=(d.focus?.linhas||[]).filter(l=>/Selic/.test(l.indicador)).sort((a,b)=>b.ano-a.ano)[0];
  if (ativ?.forca>0 && infl?.forca>0) sintese="Inflação alta segura a Selic; atividade caindo puxa pro outro lado" +
    (focusSelicLin?`. Por enquanto o Focus projeta Selic em ${focusSelicLin.mediana}% no fim de ${focusSelicLin.ano}`:"");
  else if (ativ?.forca>0 && infl?.forca<0) sintese="Atividade caindo e inflação caindo abrem espaço pra Selic cair";
  else if (ativ?.forca<0 && infl?.forca>0) sintese="Economia crescendo com inflação alta: a Selic cai devagar, se cair";
  else if (ativ?.forca<0 && infl?.forca<0) sintese="Economia crescendo e inflação caindo: cenário pra Selic cair";
  else sintese="Sinais mistos: ainda não dá pra cravar a direção da Selic";
  if (ext?.forca<0) sintese += ". Dólar e bolsa não mostram estresse";
  else if (ext?.forca>0) sintese += ". Dólar e bolsa mostram estresse";
  const placar = validas.map(f=>{
    /* Numerador e barra acompanham a direção EXIBIDA: frente que
       inverteu (externo calmo) conta quem confirma o calmo, não 0. */
    const confirma = f.forca>0 ? f.pro : f.forca<0 ? f.contra : 0;
    const contraDir = f.forca>0 ? f.contra : f.forca<0 ? f.pro : 0;
    const pct = Math.round(confirma/f.total*100);
    const cor = f.forca!==0 ? "var(--ambar,#f5b942)" : "#93a1b8";
    const votoDir = (s)=> f.forca<0 ? -s.voto : s.voto;
    const top = [...f.sinais].sort((a,b)=>votoDir(b)-votoDir(a)).slice(0,3);
    const det = f.sinais.map(s=>{ const v=votoDir(s);
      return `<div class="cons-sinal"><span class="${v>0?"cons-pro":v<0?"cons-contra":"cons-neutro"}">${v>0?"confirma":v<0?"vai contra":"neutro"}</span> ${esc(s.rotulo)} <b>${esc(s.valor)}</b>${s.antecedente?' <span class="cons-ant">antecedente</span>':""}</div>`;}).join("");
    return `<details class="cons-frente"><summary>
      <span class="cons-nome">${esc(f.nome)} <span class="cons-tese">${esc(f.forca>0?f.tese:f.forca<0?f.teseContra:"sinais mistos")}</span></span>
      <span class="cons-placar" style="color:${cor}">${confirma} de ${f.total} sinais</span>
      <span class="cons-barra" title="${confirma} confirmam a direção da frente, ${contraDir} vão contra, ${f.total-confirma-contraDir} neutros"><span style="width:${pct}%;background:${cor}"></span><span style="width:${Math.round(contraDir/f.total*100)}%;background:#5b6b85;opacity:.7"></span></span>
      <span class="cons-top">${top.map(s=>esc(s.rotulo)+" "+esc(s.valor)).join(" · ")}${f.forca!==0?` — <span class="cons-cons">${esc(f.forca>0?f.cons:f.consContra)}</span>`:""}</span>
      </summary><div class="cons-det">${det}</div></details>`;
  }).join("");
  return `<div class="card"><h2>Para onde a economia está indo</h2>
    <p class="cons-sintese">${esc(sintese)}.</p>
    ${placar}
    <p class="nota">Placar por frente, sem índice único: barra âmbar confirma a direção escrita na frente, cinza vai contra, resto neutro. Cor aqui não diz bom ou ruim. Toque numa frente para ver um por um.</p>
    <details><summary>Como calculamos</summary><div class="det">Cada indicador confirma, vai contra ou fica neutro por uma regra fixa do painel — os cortes são do painel, não réguas oficiais. Cortes: IPCA 12m acima do teto de 4,50% (meta oficial) confirma inflação alta e abaixo de 3,00% vai contra; inflação esperada 5a acima de 5% confirma, abaixo de 4% vai contra; Selic de 11% ou mais e juro longo de 12,5% ou mais confirmam juros altos; PIB/indústria/serviços abaixo de -0,1% confirmam atividade caindo e acima de +0,4% vão contra; desemprego acima de 8% confirma queda, abaixo de 6% vai contra; dívida de 80% do PIB ou mais e primário negativo confirmam fiscal pressionado; inadimplência subindo mais de 0,05 p.p. e juros às famílias de 30% ou mais confirmam crédito caro; VIX de 30 ou mais confirma mercado nervoso e abaixo de 20 vai contra (convenção de mercado). “Antecedente” é o dado que costuma mudar antes dos outros, como a prévia da inflação e as expectativas do Focus. Isso mostra a direção atual, não é uma previsão.</div></details>
  </div>`;
}

function focusHTML(d) {
  const f = d.focus || {};
  if (!f.linhas?.length) return "";
  const anos = [...new Set(f.linhas.map((l) => l.ano))].sort();
  const nomes = [...new Set(f.linhas.map((l) => l.indicador))];
  const rotulo = (n) => n.replace("IPCA (%)", "Inflação (IPCA)")
    .replace("Selic fim de ano (%)", "Selic no fim do ano")
    .replace("PIB Total (%)", "Crescimento (PIB)")
    .replace("Câmbio fim de ano (R$)", "Dólar no fim do ano");
  const anoSeq = anos[anos.length - 1];
  const seqTxt = (l, nome) => {
    const q = l?.sequencia;
    if (!q || !q.semanas) return "";
    /* Número com utilidade (Wallace 21/12): quem mudou o quê, quanto
       no período (sem repetir "9 semanas") e o que isso muda na
       conversa com o cliente. Câmbio acumula em R$, não em p.p. */
    const sinal = q.acumulado > 0 ? "+" : q.acumulado < 0 ? "-" : "";
    const acum = q.acumulado == null ? "" : /Câmbio/.test(nome)
      ? `${sinal}R$ ${fmt(Math.abs(q.acumulado))}`
      : `${sinal}${fmt(Math.abs(q.acumulado))} p.p.`;
    const sobe = q.sobe >= 3 && q.sobe > q.cai && q.acumulado > 0;
    const cai = q.cai >= 3 && q.cai > q.sobe && q.acumulado < 0;
    if (!sobe && !cai)
      return `Mercado sem direção clara na projeção de ${anoSeq} (${acum} no período): sozinho, não muda a conversa com o cliente.`;
    const fato = sobe
      ? `▲ Mercado subiu a projeção de ${anoSeq} em ${q.sobe} de ${q.semanas} semanas (${acum} no período).`
      : `▼ Mercado cortou a projeção de ${anoSeq} em ${q.cai} de ${q.semanas} semanas (${acum} no período).`;
    /* Cadeia completa (Wallace 21/12): fato -> mecanismo -> bolso.
       Nada de "pressiona o pré" sem dizer que a curva abre e quem
       tem o título perde na marcação. */
    const cons = /IPCA/.test(nome)
      ? sobe ? "Inflação esperada mais alta segura o corte da Selic; quem tem pré longo perde na marcação se a curva abrir. IPCA+ acompanha a inflação e protege o ganho real até o vencimento — mas, se a taxa real subir, o preço dele também oscila no extrato."
             : "Inflação esperada caindo abre espaço pra Selic cair; a curva tende a fechar e quem tem pré longo ganha na marcação."
      : /Selic/.test(nome)
      ? sobe ? "Projeção subindo não é alta da Selic: é corte menor que o esperado antes. Pós segue acompanhando a Selic enquanto ela estiver alta; pré longo só ganha na marcação se o corte vier maior que o projetado."
             : "Mercado vê o corte da Selic chegando: a taxa do pré novo tende a cair, então travar pré hoje ganha sentido antes da queda."
      : /PIB/.test(nome)
      ? sobe ? "Economia mais forte eleva o lucro das empresas e reduz o risco de quem emprestou pra elas — bolsa e crédito privado ganham. Em compensação, segura o corte da Selic, então pré longo não ganha pela taxa."
             : "Economia mais fraca derruba o lucro das empresas e aumenta o risco de quem emprestou pra elas — bolsa e crédito privado sofrem. Em compensação, ajuda a Selic a cair, e quem tem pré longo ganha na marcação."
      : sobe ? "Dólar esperado mais alto encarece o que o Brasil importa e empurra a inflação pra cima; quem tem gasto ou dívida em dólar paga mais caro."
             : "Dólar esperado mais baixo barateia o que o Brasil importa e ajuda a inflação a cair; quem tem gasto em dólar paga menos.";
    return `<span class="neutro-txt">${fato}</span> ${cons}`;
  };
  const linhas = nomes.map((nome) => {
    const cel = anos.map((ano) => {
      const l = f.linhas.find((x) => x.indicador === nome && x.ano === ano);
      if (!l) return "<td>—</td>";
      const prefixo = /Câmbio/.test(nome) ? "R$&nbsp;" : "";
      const sufixo = /Câmbio/.test(nome) ? "" : "%";
      return `<td><b>${prefixo}${esc(l.mediana)}${sufixo}</b></td>`;
    }).join("");
    const rev = f.linhas.find((x) => x.indicador === nome && x.ano === anoSeq);
    /* Uma janela só: gráfico das mesmas 9 semanas da sequência
       (10 boletins = 9 revisões), verde subiu/vermelho caiu. A antiga
       coluna "revisão 4 sem." brigava com a sequência (Selic subia em
       9 semanas e caía em 4) e saiu: número sem utilidade prática. */
    const janelaSeq = rev?.spark?.length >= 10 ? rev.spark.slice(-10) : [];
    const spark = sparkHTML(janelaSeq);
    const seq = seqTxt(rev, nome);
    return `<tr><td>${esc(rotulo(nome))}${seq ? `<div class="focus-seq">${seq}</div>` : ""}</td>${cel}<td class="focus-spark">${spark}</td></tr>`;
  }).join("");
  return `<div class="card"><h2>${explicaTexto("Focus · o que os economistas esperam", "Focus", ["Pesquisa semanal do Banco Central com economistas de mercado: mediana do que eles esperam para inflação, Selic, PIB e câmbio.", "Pra julgar: inflação esperada acima do teto de 4,50% e Selic esperada alta no fim do ano dizem que o mercado não vê corte de juro tão cedo. Embaixo de cada linha, o que o mercado mudou na projeção nas últimas 9 semanas e o que isso muda pra você.", "E daí: inflação esperada subindo segura a Selic e pode abrir a curva, derrubando quem tem pré longo na marcação; inflação esperada caindo faz o contrário e abre espaço pra travar taxa antes de ela cair."])}</h2>
    <table><tr><th>projeção do mercado</th>${anos.map((a) => `<th>${a}</th>`).join("")}<th>gráfico: 9 semanas</th></tr>${linhas}</table>
    <p class="nota">Coleta até ${esc(String(f.boletim || "").slice(0, 5))} · mediana de quem respondeu nos últimos 30 dias, a base do boletim semanal. Verde subiu, vermelho caiu no gráfico das últimas 9 semanas — a mesma janela do texto embaixo de cada linha, último ponto é a projeção de ${anoSeq} da tabela. Expectativa, não promessa.</p></div>`;
}

/* ---------- telas ---------- */
function telaHoje(d) {
  const c = cenario(d);
  let frase = d.veredito?.manchete || "";
  let sub = d.veredito?.subtitulo || "";
  {
    // Deriva sempre da agenda da edição (espelho do exportador): manchete
    // gravada em JSON antigo não segura fato brasileiro fora da tela.
    const agendaLimpa = (d.agenda || []).filter((e) => !/monthly report|economic benefits/i.test(e.evento || ""));
    const alto = agendaLimpa.find((e) => /alto/i.test(e.impacto) && /brasil|^br$/i.test(e.regiao || "") && (e.dias ?? 99) <= 5)
      || agendaLimpa.find((e) => /alto/i.test(e.impacto) && (e.dias ?? 99) <= 3);
    const dolarSem = c.dolarSemana;
    if (alto) {
      const quando = alto.dias === 0 ? "Hoje" : alto.dias === 1 ? "Amanhã" : `Em ${alto.dias} dias (${String(alto.data || "").slice(0, 5)})`;
      let nomeAlto = eventoSimples(alto);
      nomeAlto = /^IPCA-15/.test(nomeAlto) ? "prévia da inflação (IPCA-15)"
        : nomeAlto.charAt(0).toLowerCase() + nomeAlto.slice(1);
      frase = `${quando} sai ${nomeAlto}` +
        (dolarSem != null && Math.abs(dolarSem) >= 0.7
          ? `; dólar ${dolarSem < 0 ? "caiu" : "subiu"} ${dolarSem < 0 ? "-" : "+"}${fmt(Math.abs(dolarSem))}% na semana` : "");
      const importa = porqueImporta(alto);
      const nums = [alto.anterior_curto ? `anterior ${alto.anterior_curto}` : "",
        alto.expectativa_curta ? `esperado ${alto.expectativa_curta}` : "",
        alto.ano_passado ? `ano passado ${alto.ano_passado}` : ""].filter(Boolean).join(" · ");
      sub = `${alto.data}${alto.hora ? ` · ${alto.hora}` : ""}${nums ? ` · ${nums}` : ""}${importa ? ` — ${importa}.` : "."}`;
    } else if (!frase) {
      frase = "Sem gatilho novo hoje";
      sub = "Nenhum dado de alto impacto nos próximos 3 dias.";
    }
  }
  const selic = c.ind["Meta Selic"], ipca = c.ind["IPCA 12 meses"];
  const ibov = c.ind["Ibovespa"], dolar = c.ind["PTAX venda"];
  const mudou = Object.fromEntries((d.mudou || []).map((m) => [m.rotulo, m]));
  const diaSemana = (rot, fallback) => {
    const m = mudou[rot];
    if (!m) return fallback || "";
    const dia = String(m.delta || "").replace(" vs pregão anterior", "");
    const sem = /na semana/.test(m.semana || "") && !/indisponível/.test(m.semana)
      ? ` · ${m.semana.replace(" na semana", " na semana").replace(/\s*\(vs.*\)/, "")}` : "";
    return dia + sem;
  };
  const big4 = [
    selic && bigCard("Selic · taxa básica", selic.valor.replace(" a.a.", ""),
      `ao ano · ${selic.selo}`, selic.barra,
      c.ind["CDI 12 meses"] && ipca ? `CDI 12m rendeu ${c.ind["CDI 12 meses"].valor} · inflação 12m ${ipca.valor}` : "",
      selic.caminho, "", selic),
    ipca && bigCard("Inflação · IPCA 12 meses", ipca.valor,
      ipca.delta ? `${ipca.selo} · ${ipca.delta} vs mês anterior` : ipca.selo,
      ipca.barra,
      (() => { const prox15 = (d.agenda || []).find((e) => /IPCA-15/i.test(e.evento || ""));
        return prox15 ? `próxima prévia (IPCA-15): ${String(prox15.data || "").slice(0, 5)}`
          : ipca.prox ? `próximo IPCA cheio: ${ipca.prox}` : ""; })(), ipca.caminho,
      "meta 3,00% · teto 4,50%", ipca, janelaHTML(ipca)),
    ibov && bigCard("Ibovespa · pontos", ibov.valor.replace(" pts", ""),
      diaSemana("Ibovespa", ibov.delta), ibov.barra, ibov.selo,
      ibov.caminho, "", ibov, janelaHTML(ibov)),
    dolar && bigCard("Dólar · PTAX venda", dolar.valorNum != null ? `R$ ${dolar.valorNum.toFixed(4).replace(".", ",")}` : dolar.valor,
      diaSemana("Dólar PTAX venda", dolar.delta), dolar.barra,
      dolar.referencia || "",
      dolar.caminho, "", dolar, janelaHTML(dolar)),
  ].filter(Boolean).join("");
  return `<h1>${esc(frase)}${/[.!?]$/.test(frase) ? "" : "."}</h1><p class="sub">${esc(sub)}</p>
    <section class="big4">${big4}</section>
    <section class="grid2">${noticiasHTML(d)}${montadorHTML(d)}</section>
    <section class="grid2">${agendaHTML(d)}${mundoHTML(d)}</section>
    ${gradeHTML(d)}
    <section class="grid2">${consolidadoHTML(d)}${focusHTML(d)}</section>`;
}
/* Brasil: cada linha com tripé clicável; sigla nunca solta. */
const EXPLICA_BRASIL = [
  [/Núcleo EX0/i, "Inflação sem alimento no domicílio e sem energia (exclusão).", "Compare com a meta de 3,00% (teto 4,50%) e com o ritmo de 3 meses anualizado: núcleo acima do teto é inflação resistente.", "Núcleo alto segura a Selic alta; caindo de forma consistente, abre espaço pra corte."],
  [/Núcleo EX3/i, "Inflação sem alimento, energia, bens semiduráveis e duráveis.", "Mesma régua: meta 3,00%, teto 4,50%, e o ritmo de 3 meses anualizado diz a tendência.", "É um dos núcleos que o Banco Central mais olha pra decidir a Selic."],
  [/Núcleo MS/i, "Inflação de serviços e bens industriais, sem os itens que mais oscilam (médias aparadas).", "Acima do teto de 4,50% é pressão persistente, não ruído de um mês.", "Serviço pressionado com desemprego baixo é o que mais segura a Selic alta."],
  [/Núcleo DP/i, "Inflação sem preços administrados e sem alimento no domicílio (dupla ponderação).", "Meta 3,00%, teto 4,50%; o 3 meses anualizado mostra se está acelerando.", "Confirma (ou não) os outros núcleos: todos altos juntos é inflação espalhada."],
  [/Núcleo P55/i, "Inflação do percentil 55: o item do meio da distribuição de preços.", "Acima do teto de 4,50% indica que a inflação típica, não só a média, está alta.", "Ajuda a separar choque pontual de inflação disseminada."],
  [/Difusão/i, "Parcela dos itens do IPCA que subiram de preço no mês.", "Acima de 50%, a maioria dos preços subiu: inflação espalhada. Abaixo, concentrada em poucos itens.", "Difusão alta por vários meses é sinal de inflação resistente, que segura a Selic."],
  [/Saldo Caged/i, "Vagas formais criadas menos fechadas no mês (Ministério do Trabalho).", "Compare com o mês anterior e com o mesmo mês do ano passado: saldo perto de zero é mercado de trabalho esfriando.", "Emprego esfriando reduz renda e consumo — e a pressão sobre a inflação de serviços."],
  [/Confiança.*Empresarial|\(ICE\)/i, "Confiança empresarial da FGV: indústria, serviços, comércio e construção juntos.", "100 é o nível neutro: abaixo, pessimismo; acima, otimismo. A variação do mês diz a direção.", "Confiança caindo antecipa investimento e contratação menores."],
  [/Confiança.*Consumidor|\(ICC\)/i, "Confiança do consumidor da FGV: como as famílias veem renda e emprego.", "100 é neutro; abaixo, família pessimista tende a gastar menos.", "Antecipa varejo e serviços — e a disposição pra assumir crédito."],
  [/Confiança.*Indústria|\(ICI\)/i, "Confiança da indústria da FGV.", "100 é neutro; abaixo, indústria pessimista produz e investe menos.", "Antecipa produção industrial e emprego na indústria."],
  [/Confiança.*Serviços|\(ICS\)/i, "Confiança de serviços da FGV, maior setor da economia.", "100 é neutro; queda forte no mês é sinal de demanda esfriando.", "Serviço esfriando reduz a pressão sobre a inflação de serviços."],
  [/Confiança.*Comércio|\(ICOM\)/i, "Confiança do comércio da FGV.", "100 é neutro; bem abaixo, lojista esperando venda fraca.", "Antecipa varejo e inadimplência do consumo."],
  [/Confiança.*Construção|\(ICST\)/i, "Confiança da construção da FGV.", "100 é neutro; abaixo, obra e lançamento tendem a desacelerar.", "Construção é sensível a juro: confiança baixa com Selic alta é o esperado."],
  [/Juros ao tomador/i, "Taxa média de todo o crédito na economia, famílias e empresas (Banco Central).", "Compare com a Selic: a diferença é o custo de risco e prazo que o tomador paga.", "Crédito caro freia consumo e investimento — e aumenta a inadimplência depois."],
  [/Transações correntes/i, "Resultado do Brasil com o exterior em 12 meses: comércio, serviços, juros e dividendos.", "Negativo é déficit: o país gasta mais dólar do que recebe e precisa de financiamento externo.", "Déficit coberto pelo investimento direto é tranquilo; descoberto, o dólar fica sensível."],
  [/Investimento direto/i, "Dinheiro estrangeiro que entra pra investir no país (fábrica, empresa, participação), em 12 meses.", "Compare com o déficit em transações correntes: cobrindo o déficit, a conta externa fecha sem depender de dinheiro especulativo.", "Financia o déficit sem depender de dinheiro que sai rápido; se ele cair abaixo do déficit, o dólar fica mais sensível."],
  [/Reservas internacionais/i, "Dólares que o Banco Central guarda como colchão.", "Julga-se contra o déficit externo e a dívida em dólar: reserva grande amortece saída de dólar, não elimina o risco.", "Reserva alta reduz o risco de crise de câmbio — não elimina, mas amortece."],
  [/Juro real esperado/i, "Selic menos a inflação que o Focus espera pros próximos 12 meses.", "É expectativa, não dado observado: se a inflação vier maior, o ganho real é menor.", "É o ganho acima da inflação esperada se ela se confirmar; compare com a taxa real do IPCA+ de prazo parecido, abaixo."],
  [/Juro real já realizado/i, "CDI de 12 meses menos o IPCA de 12 meses: o que sobrou acima da inflação no ano que passou.", "É o passado, não promessa: serve pra mostrar quanto o pós rendeu de verdade.", "Mostra quanto o pós rendeu acima da inflação no ano que passou; não garante o próximo."],
  [/IPCA\+ 5a de mercado/i, "Taxa real que o mercado paga no IPCA+ de 5 anos (curva ANBIMA): inflação + esse juro.", "Compare com a inflação que o mercado espera: é a conta pré contra IPCA+.", "Quem compra e fica até o vencimento trava inflação + essa taxa; antes, o preço oscila no extrato."],
  [/Tesouro IPCA\+ 2032/i, "Taxa real do Tesouro IPCA+ com vencimento em 2032, na compra pelo Tesouro Direto.", "A faixa de 12 meses diz se a taxa de hoje está alta ou baixa pro padrão do ano.", "Quem compra e fica até o vencimento trava inflação + essa taxa; antes, o preço oscila no extrato."],
  [/Tesouro Prefixado 2032/i, "Taxa fixa do Tesouro Prefixado 2032, na compra pelo Tesouro Direto.", "A faixa de 12 meses diz se está pagando bem pro padrão do ano.", "Trava a taxa de hoje: ganha do IPCA+ se a inflação média ficar abaixo da esperada pelo mercado."],
  [/aberturas|inflação por pedaço/i, "Focus por pedaço da inflação: preços administrados (energia, transporte), livres e serviços.", "Serviços acima do teto de 4,50% é a parte que mais demora a cair.", "Mostra onde a inflação está presa — e por que o Banco Central não baixa a Selic."],
  [/horizonte longo/i, "O que os economistas do Focus esperam pra inflação e Selic daqui a 2 a 4 anos.", "Inflação esperada acima da meta de 3,00% no longo prazo é descrença na meta.", "Se o economista espera inflação acima da meta daqui a 3 anos, ele exige juro longo maior hoje pra emprestar ao governo — e o preço do título longo que o cliente já tem cai no extrato."],
];
function telaBrasil(d) {
  const secoes = d.brasil?.secoes || [];
  const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, simples(t)]));
  const nomeLinha = (l) => {
    let rot = glossar(l.rotulo);
    if (/^Focus — aberturas/.test(rot)) rot = /horizonte longo/.test(l.valor || "") ? "Focus — horizonte longo (2 a 4 anos)" : "Focus — inflação por pedaço";
    const tile = ind[l.rotulo] || ind[Object.keys(ind).find((k) => rot.startsWith(k.split(" ")[0]) && k.length > 4 && rot.toLowerCase().includes(k.split(" ")[0].toLowerCase()))];
    const regra = EXPLICA_BRASIL.find(([re]) => re.test(l.rotulo || ""));
    if (regra) return explicaTexto(rot, rot, regra.slice(1));
    if (tile && EXPLICA[tile.nomeOriginal]) return explicaTile({...tile, nome: rot});
    return esc(rot);
  };
  const ordenadas = [...secoes].sort((a, b) =>
    (/Juros reais/.test(b.titulo) ? 1 : 0) - (/Juros reais/.test(a.titulo) ? 1 : 0));
  const deltaBrasil = (delta) => {
    /* Uma cor por bloco: delta da linha neutro com seta e sinal;
       verde/vermelho em toda linha lia como bom/ruim. */
    const txt = String(delta || "").trim();
    if (!txt || txt === "variação mensal") return "";
    const m = txt.match(/^([+-])\s*([\d.,]+\s*(?:%|p\.p\.|bi|pts|vagas)?)(.*)$/);
    if (m) return `<span class="neutro-txt">${m[1] === "+" ? "▲ +" : "▼ -"}${esc(m[2])}</span>${esc(m[3])}`;
    return esc(txt.replace(/^(a\/a|4 trimestres|mês|3m anualizado) (\d)/, "$1 +$2"));
  };
  return `<h1>Brasil em números</h1><p class="sub">Clique em qualquer nome: o que é, como julgar se está alto ou baixo e o que ele muda. Seta e sinal mostram a direção.</p><section class="grid2">${curvaHTML(d)}</section>` +
    ordenadas.map((sec) => `<div class="card secao"><h2>${esc(sec.titulo)}</h2>` +
      (sec.titulo === "Preços e inflação subjacente"
        ? `<p class="nota">Núcleos: o valor é a inflação de 12 meses sem os itens que mais oscilam. Ritmo recente perto da meta de 3,00% mostra a inflação subjacente esfriando; acima do teto de 4,50% de forma persistente, segura a Selic.</p>` : "") +
      (sec.titulo === "Atividade e trabalho"
        ? `<p class="nota">Confiança FGV: 100 é neutro; abaixo, pessimismo — antecipa gasto e investimento menores.</p>` : "") +
      `<table>` +
      (sec.titulo === "Setor externo" ? (() => {
        const tc = sec.linhas.find((l) => /Transações correntes/.test(l.rotulo));
        const idp = sec.linhas.find((l) => /Investimento direto/.test(l.rotulo));
        const a = parseNum(tc?.valor), b = parseNum(idp?.valor);
        return a != null && b != null && a < 0
          ? `<p class="nota">Conexão: o investimento direto (${esc(idp.valor)}) ${b >= Math.abs(a) ? "cobre" : "não cobre"} o déficit com o exterior (${esc(tc.valor)}) em 12 meses.</p>` : "";
      })() : "") +
      sec.linhas.filter((l) => !/Confiança Empresarial|\(ICE\)|Juros ao tomador \(total\)/.test(l.rotulo || "")).map((l) => {
        let delta = glossar(String(l.delta || ""))
          .replace(/\s*·\s*percentil \d+ em 12 meses \([^)]*\)/g, "")
          .replace(/\s*·\s*\d+ pregões/g, "")
          .replace(/(-?\d+) bp \((-?[\d,]+) p\.p\.\)/g, "$2 p.p.")
          .replace(/^mês (\d)/, "mês +$1");
        /* Número sem utilidade prática não fica solto: ou ganha
           consequência, ou a repetição sai (meta/teto e 100=neutro
           viraram nota única da seção, não em toda linha). */
        if (/^Núcleo/.test(l.rotulo || ""))
          delta = delta.replace(/^mês [+-]?[\d.,]+% · 3m anualizado ([+-]?[\d.,]+%)/,
            "ritmo recente: $1 ao ano (3 meses anualizado)");
        if (/^Difusão/.test(l.rotulo || "")) delta = "acima de 50%: maioria dos preços subiu";
        if (/^Dívida bruta/.test(l.rotulo || "")) delta += " · dívida subindo faz investidor exigir juro maior no prazo longo; quem tem pré longo perde na marcação se a curva abrir";
        if (/^Inadimplência/.test(l.rotulo || "") && /^\+/.test(delta))
          delta += " · crédito privado tem que pagar prêmio maior pelo risco";
        if (/^Crédito \/ PIB/.test(l.rotulo || "") && Math.abs(parseNum(delta) || 0) < 0.05)
          delta = "praticamente parado no mês";
        if (/^Reservas internacionais/.test(l.rotulo || ""))
          delta = "colchão do BC contra saída de dólar";
        if (/^Diferencial BR/.test(l.rotulo || "")) {
          const bp = parseNum(l.valor);
          delta = bp != null ? `= ${fmt(bp / 100)} p.p. a mais que o juro longo dos EUA: é o prêmio pra ficar no Brasil; se ele subir, a curva abre e quem tem pré longo perde na marcação` : delta;
        }
        if (/Focus — inflação por pedaço/.test(l.rotulo || ""))
          delta = "serviços dentro de livres; acima do teto de 4,50%, é a parte que demora a cair e segura o corte da Selic";
        if (/Focus — horizonte longo/.test(l.rotulo || ""))
          delta = "inflação esperada acima da meta no longo prazo faz o investidor exigir juro longo maior hoje; quem tem título longo perde no extrato se essa taxa subir";
        const fonteLinha = /^Tesouro (IPCA\+|Prefixado) 2032/.test(l.rotulo || "") ? "Tesouro Direto" : l.fonte;
        const refFonte = [l.referencia, fonteLinha].filter(Boolean).join(" · ");
        return `<tr><td>${nomeLinha(l)}</td><td><b>${esc(semBp(glossar(String(l.valor || "")).replace(/^difusão /i, "").replace(/^IPCA (\d{4}) por abertura \(Focus\): /, "IPCA $1: ").replace(/^Focus horizonte longo: /, "")))}</b></td>
          <td class="sem">${deltaBrasil(delta)}</td>
          <td class="sem">${esc(refFonte)}</td></tr>`;
      }).join("") + `</table></div>`).join("");
}
function telaAlocacao(d) {
  const a = d.alocacao || {};
  const precoClasse = (m) => {
    let preco = (m.preco || "")
      .replace("ANBIMA 10a", "Juro longo Brasil 10 anos")
      .replace("PTAX", "Dólar")
      .replace("IBOVESPA", "Ibovespa")
      .replace("CDI a.a.", "CDI ao ano");
    if (!/sem preço|^—?$/.test(preco.trim()) &&
        !/IPCA|Crédito|imobili/i.test(m.classe)) {
      const sim2 = a.simulador || {};
      const refClasse = /Bolsa/.test(m.classe) ? " · máxima 5a 209.067"
        : /Dólar/.test(m.classe) ? " · Focus fim de ano R$ 5,70"
        : /Prefix/.test(m.classe) && sim2.prefixado_5a != null && sim2.ipca_mais_5a != null
          ? ` · pré ganha se inflação média < ${fmt(((1 + sim2.prefixado_5a / 100) / (1 + sim2.ipca_mais_5a / 100) - 1) * 100)}%`
        : /Pós/.test(m.classe) ? " · acima da inflação esperada" : "";
      return esc(preco + refClasse);
    }
    // JSON antigo: deriva da própria edição, nunca célula em branco.
    if (/IPCA/.test(m.classe)) {
      const reais = (a.tesouro || []).filter((t) => t.tipo === "real s/ IPCA" && t.taxa);
      if (reais.length) {
        const t = reais[Math.floor(reais.length / 2)];
        preco = `IPCA + ${t.taxa} (Tesouro ${String(t.vencimento).slice(-4)})`;
      } else preco = "IPCA + taxa real do título";
      return explicaTexto(preco, "Tesouro IPCA+", [
        "Inflação do período mais essa taxa real, travada na compra.",
        "Pra julgar: compare com a inflação que o mercado espera — acima dela o IPCA+ ganha do pré, abaixo o pré ganha.",
        "E daí: taxa real alta é janela pra travar ganho acima da inflação por anos; antes do vencimento o preço oscila no extrato."]);
    }
    if (/Crédito/.test(m.classe)) return explicaTexto(
      "CDI/IPCA + prêmio do emissor", "Crédito privado", [
      "Não existe taxa única: cada debênture/CRI/CRA paga CDI ou IPCA mais um prêmio pelo risco de quem emitiu.",
      "Pra julgar: esse prêmio tem que compensar o risco — compare com o Tesouro de prazo parecido, que não tem risco de emissor.",
      "E daí: se o papel paga pouco a mais que o Tesouro e a inadimplência está subindo, o cliente corre risco de emissor sem ser pago por isso."]);
    if (/imobili/i.test(m.classe)) return explicaTexto(
      "Renda mensal isenta, varia por fundo", "Fundos imobiliários", [
      "Não existe taxa única: cada fundo paga renda mensal dos imóveis, isenta de IR pra pessoa física, e a cota oscila na bolsa.",
      "Pra julgar: compare a renda anual do fundo com o CDI — com a Selic alta, o pós-fixado compete forte sem risco de cota.",
      "E daí: FII volta a brilhar quando a Selic cai; hoje a renda precisa ser alta pra compensar."]);
    const sim = a.simulador || {};
    if (/Prefix/.test(m.classe) && sim.prefixado_5a != null)
      return esc(`Pré 5 anos ${fmt(sim.prefixado_5a)}% ao ano`);
    if (/Pós/.test(m.classe) && sim.cdi_aa != null)
      return esc(`CDI ao ano ${fmt(sim.cdi_aa)}%`);
    return esc(preco);
  };
  const matriz = (a.matriz || []).map((m) => {
    const corLeitura = /favorece/i.test(m.leitura) ? "sobe" : "neutro";
    return `<tr><td>${esc(m.classe)}</td><td><span class="var-pill ${corLeitura}">${esc(m.leitura)}</span></td>
     <td>${precoClasse(m)}</td><td class="sem">${esc(m.evidencia || "")}
     ${m.gatilho ? `<details class="imp-det"><summary>o que muda essa leitura</summary><div class="det">${esc(glossar(m.gatilho))}</div></details>` : ""}</td></tr>`;
  }).join("");
  const retMax = Math.max(1, ...(a.retornos || []).map((r) => Math.abs(parseNum(r.retorno_12m) || 0)));
  const retornos = (a.retornos || []).map((r) => {
    const v = parseNum(r.retorno_12m) || 0;
    const ehInflacao = /^IPCA/.test(r.ativo);
    const ate = (String(r.fonte || "").match(/até [\d/]+/) || [])[0] || "";
    return `<tr><td>${esc(r.ativo.replace(/\s*\(.*\)/, ""))}${ehInflacao ? " (inflação, pra comparar)" : /acima da inflação/.test(r.ativo) ? " (ganho real)" : ""}${ate ? ` <span class="sem">${esc(ate)}</span>` : ""}${ehInflacao ? "" : `<div class="ret-barra"><span style="width:${Math.round(Math.abs(v) / retMax * 100)}%;background:${v >= 0 ? "#4ade80" : "#f87171"}"></span></div>`}</td><td><b>${esc(r.retorno_12m)}</b></td></tr>`;
  }).join("");
  const tipoTesouro = (t) => /Selic/.test(t.titulo)
    ? "Pós-fixado: rende a Selic mais esse ágio. A taxa mostrada é só o ágio, não o rendimento total."
    : /Educa/.test(t.titulo)
    ? "IPCA + taxa real, com pagamento mensal no período de estudos: não é título de taxa fixa."
    : /Renda\+/.test(t.titulo)
    ? "IPCA + taxa real, com renda mensal na aposentadoria: não é título de taxa fixa."
    : /IGPM/.test(t.titulo)
    ? "IGP-M + taxa real, com juros semestrais: acompanha o IGP-M, não o IPCA."
    : /IPCA/.test(t.titulo)
    ? "Inflação do período mais essa taxa real. Trava ganho acima da inflação se ficar até o vencimento."
    : "Taxa fixa travada na compra. Ganha do IPCA+ se a inflação média ficar abaixo da que o mercado espera.";
  const linhaTesouro = (t) => {
    const [dv, mv, av] = String(t.vencimento).split("/").map(Number);
    const base = d.gerado_em ? new Date(d.gerado_em) : new Date();
    const meses = av ? Math.max(0, (av - base.getFullYear()) * 12 + (mv - 1 - base.getMonth())) : null;
    const prazo = meses != null ? ` (${meses >= 24 ? Math.round(meses / 12) + " anos" : meses + " meses"})` : "";
    return `<tr><td>${explicaTexto(t.titulo, t.titulo, [tipoTesouro(t), `Vence em ${t.vencimento}: antes disso o preço oscila no extrato; no vencimento, recebe a taxa contratada.`])}</td><td>${esc(t.vencimento)}${prazo}</td><td><b>${esc(/Selic/.test(t.titulo) ? `Selic + ${String(t.taxa).replace("%", " p.p.")}`
      : /IGPM/.test(t.titulo) ? `IGP-M + ${t.taxa}`
      : /IPCA|Educa|Renda\+/.test(t.titulo) ? `IPCA + ${t.taxa}` : t.taxa)}</b></td></tr>`;
  };
  const tesouro = (a.tesouro || []).map(linhaTesouro).join("");
  const todos = a.tesouro_todos || [];
  const grupoTesouro = (rot, filtro) => {
    const itens = todos.filter(filtro);
    return itens.length ? `<details><summary>${rot} (${itens.length} títulos)</summary><table>${itens.map(linhaTesouro).join("")}</table></details>` : "";
  };
  const tesouroTodos = todos.length
    ? grupoTesouro("Pós-fixado (Selic)", (t) => /Selic/.test(t.titulo))
      + grupoTesouro("Prefixado", (t) => /Prefixado/.test(t.titulo))
      + grupoTesouro("IPCA+", (t) => /IPCA/.test(t.titulo))
      + grupoTesouro("Outros (IGPM+, Educa+, Renda+)", (t) => !/Selic|Prefixado|IPCA/.test(t.titulo))
    : "";
  const eq = (a.cdi_equivalencia || []).filter((e) => /^CDB p\/ empatar LCI\/LCA 100%/.test(e.produto)).map((e) =>
    `<tr><td>${esc(e.produto)}</td><td><b>${esc(e.percentual_cdi)}</b></td></tr>`).join("");
  return `<h1>Alocação</h1><p class="sub">Leitura por classe, retorno de 12 meses e taxas de hoje. Cenário, não promessa.</p>
    ${matriz ? `<div class="card secao"><h2>Como cada classe está</h2><table>
      <tr><th>Classe</th><th>Leitura</th><th>Quanto paga hoje</th><th>Por quê</th></tr>${matriz}</table></div>` : ""}
    <section class="grid2">
      ${retornos ? `<div class="card"><h2>Retorno em 12 meses</h2><table>${retornos}</table>
        <p class="nota">Verde ganhou, vermelho perdeu em 12 meses. Barra proporcional ao retorno, a partir do zero. Passado, não garantia de futuro. Serve pra comparar: quem ficou no pós rendeu quanto, contra inflação, bolsa e dólar — datas de cada linha ao lado do nome.</p></div>` : ""}
      <div class="card"><h2>Quanto rende em 12 meses</h2>
        <div class="sim"><div class="campo"><label for="sim-valor">Valor (R$)</label>
        <input id="sim-valor" type="number" value="100000" min="0" step="1000"></div></div>
        <table id="sim-tabela"></table>
        <p class="nota" id="sim-nota">Cenário com as taxas de hoje, já líquido de IR de 17,5% (alíquota de 12 meses). Pré e IPCA+ de 5 anos simulados por 12 meses: se vender antes, o preço oscila no extrato. Não é promessa de rentabilidade.</p></div>
    </section>
    <section class="grid2">
      ${tesouro ? `<div class="card"><h2>Tesouro Direto · taxas de ${esc(a.tesouro_referencia || "")}</h2>
        <table><tr><th>Título</th><th>Vence</th><th>Taxa</th></tr>${tesouro}</table>
        ${tesouroTodos ? `<p class="nota">Todos os títulos por tipo:</p>${tesouroTodos}` : ""}</div>` : ""}
      ${eq ? `<div class="card"><h2>CDB × isento: quanto precisa pagar pra empatar</h2>
        <table>${eq}</table><p class="nota">LCI/LCA é isenta pra pessoa física; CDB paga imposto de renda sobre o rendimento. A tabela mostra quanto o CDB precisa pagar pra empatar com o isento — compare a taxa oferecida com esse número.</p></div>` : ""}
    </section>`;
}
function ligarSimulador(d) {
  const input = $("#sim-valor"), tabela = $("#sim-tabela");
  if (!input || !tabela) return;
  const s = d.alocacao?.simulador || {};
  const linhas = () => {
    const v = Math.max(0, Number(input.value) || 0);
    const inflEsp = s.ipca_focus_proximo_ano ?? s.ipca_12m;
    const cenarios = [
      ["Pós-fixado (CDI de hoje)", s.cdi_aa],
      ["Prefixado 5 anos (taxa de hoje)", s.prefixado_5a],
      [`IPCA+ 5 anos (inflação esperada ${inflEsp != null ? fmt(inflEsp) + "% Focus" : ""} + taxa)`,
        s.ipca_mais_5a != null && inflEsp != null
        ? ((1 + s.ipca_mais_5a / 100) * (1 + inflEsp / 100) - 1) * 100 : null],
    ].filter(([, taxa]) => taxa != null);
    const liquidos = cenarios.map(([, taxa]) => v * taxa / 100 * (1 - 0.175));
    const melhor = Math.max(...liquidos, 0);
    tabela.innerHTML = cenarios.map(([rot, taxa], i) => {
      const dif = liquidos[i] - melhor;
      return `<tr><td>${esc(rot)}<div class="sem">${fmt(taxa)}% ao ano</div></td>
        <td><b>R$ ${fmt(v + liquidos[i], 0)}</b><div class="sem">líquido de IR (17,5%)${dif < -0.5 ? ` · <span class="cai">▼ -R$ ${fmt(Math.abs(dif), 0)} vs melhor</span>` : " · melhor cenário"}</div></td></tr>`;
    }).join("") || `<tr><td>Sem taxas aprovadas nesta edição.</td></tr>`;
    const nota = $("#sim-nota");
    if (nota && s.prefixado_5a != null && s.ipca_mais_5a != null) {
      const be = ((1 + s.prefixado_5a / 100) / (1 + s.ipca_mais_5a / 100) - 1) * 100;
      nota.textContent = `Pré ganha do IPCA+ se a inflação média de 5 anos ficar abaixo de ${fmt(be)}% ao ano; acima, o IPCA+ ganha. Quem ganha no rendimento de 12 meses pode perder no extrato se vender antes do vencimento — é essa a cautela com prazo longo na leitura acima. Cenário líquido de IR de 17,5%; não é promessa.`;
    }
  };
  input.addEventListener("input", linhas);
  linhas();
}
function telaDados(d) {
  const aud = d.auditoria || {};
  const refCurta = (r) => { const m = String(r || "").match(/^01\/(\d{2})\/(\d{4})$/);
    return m ? `${m[1]}/${m[2]}` : String(r || ""); };
  const bases = (aud.bases || []).map((b) =>
    `<tr><td>${esc(b.nome)}</td><td class="estado-${esc(b.estado)}">${esc({ok: "em dia", atencao: "atenção", erro: "fora"}[b.estado] || b.estado)}</td>
     <td>${esc(refCurta(b.referencia))}</td><td class="sem">${esc(b.cadencia || "")}</td>
     <td class="sem">${esc(b.usada_em || "")}</td>
     <td class="sem">${esc(String(b.fonte || "").replace(/\s*\(\^TNX\)/, ""))}</td></tr>`).join("");
  const motivoHumano = (m) => String(m || "")
    .replace(/^atencao:\s*verificar defasagem:\s*(\d+) dias \(referência ([^)]+)\)$/,
      "em atenção: último dado de $2, há $1 dias — usado só com a data declarada")
    .replace(/^atencao:/, "atenção:");
  const ausencias = (d.ausencias || []).map((a) =>
    `<tr><td>${esc(a.secao)}</td><td class="sem">${esc(motivoHumano(a.motivo))}</td></tr>`).join("");
  return `<h1>Dados &amp; Fontes</h1>
    <p class="sub">É daqui que saem os números do site: base em dia sustenta a leitura; base em atenção só entra com a data declarada; base fora sai da tela. ${esc(aud.ok ?? "—")}/${esc(aud.total ?? "—")} bases em dia · leitura de ${esc((d.gerado_em || "").slice(8,10) + "/" + (d.gerado_em || "").slice(5,7) + "/" + (d.gerado_em || "").slice(0,4) + " às " + (d.gerado_em || "").slice(11,16))} · auditoria das bases de ${esc(aud.gerada_em || "")}. Foto do fechamento, com data — não é tempo real.</p>
    <div class="card secao"><h2>Bases</h2><table>
      <tr><th>Base</th><th>Estado</th><th>Referência</th><th>Cadência</th><th>Onde é usada</th><th>Fonte</th></tr>${bases}</table></div>
    ${(aud.observacoes || []).length ? `<div class="card secao"><h2>Limites desta auditoria</h2>${aud.observacoes.map((o) => `<p class="nota">${esc(o)}</p>`).join("")}</div>` : ""}
    ${aud.vigente === false ? `<p class="nota"><b>Auditoria vencida:</b> as bases abaixo não sustentam leitura nova até a próxima auditoria.</p>` : ""}
    ${ausencias ? `<div class="card secao"><h2>Fora desta edição</h2><table>${ausencias}</table></div>` : ""}`;
}

/* ---------- arranque ---------- */
let DADOS = null;
function rota() {
  const r = (location.hash || "#hoje").replace("#", "");
  return ["hoje", "brasil", "alocacao", "dados"].includes(r) ? r : "hoje";
}
function render() {
  if (!DADOS) return;
  const r = rota();
  document.querySelectorAll(".tabs a").forEach((a) =>
    a.classList.toggle("ativa", a.dataset.rota === r));
  document.title = `Observatório Macro — ${r[0].toUpperCase() + r.slice(1)}`;
  $("#app").innerHTML = r === "brasil" ? telaBrasil(DADOS)
    : r === "alocacao" ? telaAlocacao(DADOS)
    : r === "dados" ? telaDados(DADOS) : telaHoje(DADOS);
  if (r === "hoje") ligarMontador(DADOS);
  if (r === "alocacao") ligarSimulador(DADOS);
  window.scrollTo(0, 0);
}
async function iniciar() {
  const params = new URLSearchParams(location.search);
  const arquivo = params.get("dados") || "dados.json";
  try {
    const resp = await fetch(arquivo, {headers: {"Accept": "application/json"}});
    if (!resp.ok) throw new Error(resp.status);
    DADOS = await resp.json();
  } catch {
    $("#app").innerHTML = `<p class="loading">Não consegui carregar os dados agora. Recarregue a página.</p>`;
    return;
  }
  const gerado = DADOS.gerado_em ? new Date(DADOS.gerado_em) : null;
  if (gerado && !Number.isNaN(gerado)) {
    const dias = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"];
    const meses = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
    $("#meta-data").textContent =
      `${dias[gerado.getDay()]}, ${gerado.getDate()} ${meses[gerado.getMonth()]} ${gerado.getFullYear()} · leitura das ${String(gerado.getHours()).padStart(2, "0")}:${String(gerado.getMinutes()).padStart(2, "0")}`;
  }
  const aud = DADOS.auditoria || {};
  $("#meta-auditoria").textContent = `● ${aud.ok ?? "—"}/${aud.total ?? "—"} bases em dia`;
  const TICKER_NOME = {"PTAX": "Dólar", "ANBIMA 10a": "Juro longo BR 10a",
    "DIF. BR–EUA": "Diferença juro BR–EUA", "UST 10a": "Juro EUA 10a",
    "IBC-Br m/m": "Atividade (IBC-Br)", "VIX": "VIX (medo)", "CDI a.a.": "CDI ao ano"};
  const itens = (DADOS.ticker || []).slice(0, 10).map((t) => {
    const dl = String(t.delta || "").trim();
    const dm = dl.match(/^([▲▼])\s*(.+)$/);
    const deltaTxt = dm ? ` <span class="neutro-txt">${dm[1]} ${dm[1] === "▼" ? "-" : "+"}${esc(dm[2])}</span>` : "";
    return `<span>${esc(TICKER_NOME[t.rotulo] || t.rotulo)}<b>${esc(t.valor)}${t.rotulo === "VIX" && !/pts/.test(t.valor) ? " pts" : ""}</b>${deltaTxt}</span>`;
  }).join("");
  $("#ticker").innerHTML = itens
    ? `<div class="ticker-track">${itens}${itens}</div>` : "";
  $("#rodape").textContent =
    "Fontes: Banco Central, IBGE, B3, ANBIMA, Tesouro Nacional, FGV e imprensa pública · " +
    "cada número com sua data de referência · informativo, sem recomendação de investimento.";
  render();
}
window.addEventListener("hashchange", render);
iniciar();
