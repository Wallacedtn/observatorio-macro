"use strict";
/* Observatório Macro — protótipo simples aprovado pelo Wallace (20/12/2026).
   Número grande, selo curto, barrinha histórica, pouco texto.
   Ausência simplesmente não aparece. Sem tooltip.
   Montador de mensagem: objetivo + tipo + produto digitado + nome,
   gerando ao vivo com os números do dia. */
const $ = (s, el) => (el || document).querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g,
  (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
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
  if (n === "IPCA do mês") return valor >= 0.6 ? "mês pesado" : valor <= 0.25 ? "mês leve" : "inflação do mês";
  if (n === "IPCA-15 do mês") return "prévia da inflação";
  if (n === "Meta Selic") {
    const m = String(tile.leitura || "").match(/sem mudança desde \d{2}\/(\d{2})\/(\d{4})/);
    const meses = ["jan","fev","mar","abr","mai","jun","jul","ago","set","out","nov","dez"];
    return m ? `parada desde ${meses[Number(m[1]) - 1]}/${m[2]}` : valor >= 10 ? "juro alto" : "taxa básica";
  }
  if (n === "CDI 12 meses") return "pós-fixado em 12 meses";
  if (n.startsWith("Breakeven")) return valor > 4.5 ? "acima do teto da meta" : valor >= 3 ? "acima da meta (3%)" : "perto da meta (3%)";
  if (n === "PTAX venda") return !sinalDelta ? "dólar oficial" : sinalDelta < 0 ? "dólar mais barato" : "dólar mais caro";
  if (n === "Ibovespa") {
    const m = String(tile.leitura || "").match(/máxima de 5 anos \(([\d.]+) em (\d{2}\/\d{2})\/\d{4}\)/);
    return m ? `máxima 5a: ${m[1]} (${m[2]})` : "bolsa brasileira";
  }
  if (n === "ANBIMA 10a") return valor >= 13 ? "juro longo alto" : valor < 11 ? "juro longo menor" : "juro de 10 anos";
  if (n.startsWith("Diferencial")) return barra <= 15 && barra != null ? "perto do mínimo recente" : barra >= 85 ? "perto do máximo recente" : "prêmio pelo risco Brasil";
  if (n === "UST 10a") return valor >= 4.5 ? "juro americano alto" : valor < 3.5 ? "juro americano baixo" : "juro americano";
  if (n === "VIX") return valor < 20 ? "medo baixo (<20)" : valor < 25 ? "atenção (20–25)" : valor < 35 ? "medo alto (>25)" : "medo muito alto (>35)";
  if (n === "Desemprego PNAD") return barra <= 15 && barra != null ? "perto do mínimo histórico" : barra >= 85 ? "desemprego alto" : "mercado de trabalho";
  if (n === "Dívida bruta") return barra >= 85 ? "perto do recorde" : valor >= 80 ? "dívida alta" : "dívida do governo";
  if (n.startsWith("Primário")) return valor < 0 ? "déficit em 12 meses" : "superávit em 12 meses";
  if (n.startsWith("Balança")) return valor >= 0 ? "superávit no mês" : "déficit no mês";
  if (n === "Inadimplência total") return barra >= 85 ? "no topo da série" : valor >= 4 ? "inadimplência alta" : "atraso controlado";
  if (n.startsWith("Juros às famílias")) return valor >= 30 ? "crédito caro" : "custo do crédito";
  if (n === "Crédito / PIB") return barra >= 75 ? "crédito alto" : "tamanho do crédito";
  const rot = {"IBC-Br mensal":"atividade","PIB t/t":"economia","Indústria PIM m/m":"indústria","Serviços PMS m/m":"serviços","Varejo PMC m/m":"varejo"}[n];
  if (rot) {
    if (valor < -0.3) return rot === "economia" ? "economia encolheu" : rot === "serviços" ? "serviços fracos" : rot === "varejo" ? "varejo caiu" : `${rot} fraca`;
    if (valor > 0.5) return rot === "serviços" ? "serviços fortes" : rot === "varejo" ? "varejo cresceu" : `${rot} forte`;
    return rot === "atividade" ? "atividade quase parada" : rot === "serviços" ? "serviços estáveis" : `${rot} estável`;
  }
  return "";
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
  return {nomeOriginal: tile.nome, contexto: tile.contexto || "",
          explicacao: tile.explicacao || "", leitura: tile.leitura || "",
          nome: (tile.nome === "Breakeven 5a (Fisher)" ? NOME_CURTO[tile.nome]
                 : tile.nome_curto || NOME_CURTO[tile.nome] || tile.nome),
          valor: valorCurto, valorNum: valor, delta, barra, prox,
          spark: Array.isArray(tile.spark) ? tile.spark : [],
          referencia, selo: seloDe(tile, valor, barra), grupo: tile.grupo};
}
const barraHTML = (pos) => pos == null ? "" :
  `<div class="barra" aria-hidden="true"><span style="left:${pos}%"></span></div>`;
function sparkHTML(valores, grande) {
  const v = (valores || []).filter((x) => typeof x === "number" && Number.isFinite(x));
  if (v.length < 4) return "";
  const w = grande ? 260 : 150, h = grande ? 44 : 30;
  const min = Math.min(...v), max = Math.max(...v), faixa = (max - min) || 1;
  const pts = v.map((x, i) =>
    `${(i / (v.length - 1) * (w - 4) + 2).toFixed(1)},${(h - 3 - (x - min) / faixa * (h - 6)).toFixed(1)}`).join(" ");
  const subiu = v[v.length - 1] >= v[0];
  const cor = subiu ? "#4ade80" : "#f87171";
  const [lx, ly] = pts.split(" ").pop().split(",");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none" aria-hidden="true">
    <polyline fill="none" stroke="${cor}" stroke-width="2" points="${pts}"/>
    <circle cx="${lx}" cy="${ly}" r="3" fill="${cor}"/></svg>`;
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
    "Mês leve fica perto de 0,25% (ritmo da meta); 0,60% ou mais é mês pesado. Um mês isolado oscila com alimento e energia.",
    "Entra na correção do IPCA+ e na conta dos 12 meses; a tendência aparece nos núcleos."],
  "IPCA-15 do mês": ["Prévia da inflação do mês, coletada antes do IPCA cheio (IBGE).",
    "Compare com o mês anterior e com a expectativa do Focus: surpresa pra cima endurece a leitura de juros.",
    "Antecipa a direção do IPCA; não substitui o número final."],
  "Meta Selic": ["Taxa básica de juros, definida pelo Copom (Banco Central).",
    "Dois dígitos é juro alto: pós-fixado rende perto disso, sem precisar correr risco.",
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
    "Acima de 12,5% ao ano é juro longo alto; a faixa histórica está na box e na barrinha do card.",
    "Sobe quando a confiança fiscal piora ou a inflação esperada aumenta — e derruba o preço de quem já tem título longo no extrato."],
  "Diferencial BR–EUA 10a": ["Diferença entre o juro de 10 anos do Brasil e o dos EUA (100 bp = 1 ponto percentual). Não é EMBI+ nem CDS.",
    "É o prêmio que o mercado cobra pelo risco Brasil: perto do mínimo recente, o prêmio está menor; subindo, o risco percebido aumentou.",
    "Prêmio subindo pressiona dólar e juro longo daqui; caindo, abre espaço pra taxa longa menor."],
  "UST 10a": ["Taxa do título de 10 anos do governo americano: o custo do dinheiro no mundo.",
    "Julga-se pela faixa histórica (na box): perto do topo da faixa, é juro americano alto.",
    "Juro americano alto puxa o dólar pra cima, segura o juro longo no Brasil e compete com a renda fixa daqui — o investidor global exige mais pra ficar."],
  "VIX": ["Índice do medo: oscilação esperada da bolsa americana embutida nas opções do S&P 500, em pontos.",
    "Abaixo de 20, medo baixo; 20 a 25, atenção; acima de 25, medo alto.",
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
    "Perto do mínimo da série é mercado de trabalho apertado; acima de 8%, folgado.",
    "Desemprego baixo sustenta renda e consumo — e mantém pressão sobre a inflação de serviços."],
  "Dívida bruta": ["Tudo que o governo geral deve, em % do PIB (Banco Central).",
    "O nível importa menos que a trajetória: subindo vários pontos em 12 meses, o mercado cobra juro maior pra financiar o governo.",
    "Dívida subindo mantém o juro de longo prazo alto — bom pra quem compra título longo hoje, ruim pra quem já tem no extrato."],
  "Primário 12m gov. central": ["Receitas menos despesas do governo central em 12 meses, antes de pagar juros.",
    "Negativo é déficit primário: nem antes dos juros a conta fecha, e a dívida sobe pela conta de juros por cima.",
    "É o esforço fiscal que decide se a dívida estabiliza ou continua subindo."],
  "Balança comercial mês": ["Exportações menos importações de bens no mês, em dólares.",
    "Superávit traz dólar ao país; déficit tira. O acumulado de 12 meses diz mais que um mês.",
    "Superávit consistente ajuda a segurar o câmbio; virando déficit, o dólar fica mais sensível."],
  "Inadimplência total": ["Parcela do crédito com atraso acima de 90 dias (Banco Central).",
    "Acima de 4% já é patamar de atenção; no topo da série, o crédito está deteriorando.",
    "Inadimplência subindo aperta consumo, lucro de banco e varejo — e pede critério com emissor de crédito privado."],
  "Juros às famílias (PF)": ["Taxa média que as famílias pagam no crédito (Banco Central).",
    "Bem acima da Selic por risco e prazo: acima de 30% ao ano, crédito muito caro pra família.",
    "Compete com o consumo e com a renda disponível; é o outro lado do rendimento alto da renda fixa."],
  "Crédito / PIB": ["Estoque de crédito na economia em relação ao PIB (Banco Central).",
    "Subindo rápido com inadimplência junto é endividamento; estável é sistema financeiro do mesmo tamanho.",
    "Crédito crescendo sustenta consumo e investimento hoje — e vira atraso amanhã se a renda não acompanhar."],
};
function faixaJulgamento(t) {
  const ctx = String(t.contexto || "");
  const m = ctx.match(/faixa de (.+?) a (.+?)[.;]/);
  const desde = ctx.match(/desde ([a-zç]{3}\/\d{4})/);
  if (!m) return "";
  const onde = t.barra == null ? "" : t.barra >= 80 ? " — perto do topo dessa faixa"
    : t.barra <= 20 ? " — perto do fundo dessa faixa" : " — no meio dessa faixa";
  return `Pra julgar: faixa de ${m[1]} a ${m[2]}${desde ? ` desde ${desde[1]}` : ""}${onde}.`;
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
  if (n.resumo_curto !== undefined) return n.resumo_curto;
  let r = glossar(n.resumo || "");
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
const montador = {objetivo: "captacao", tipo: "", produto: "", nome: "", modelo: 0};
const MODELOS = [["0", "1 · Direto"], ["1", "2 · Consultivo"], ["2", "3 · Janela"]];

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
          dolar: ind["PTAX venda"]?.valorNum ?? null,
          dolarSemana: semanaNum("Dólar PTAX venda"),
          ibovSemana: semanaNum("Ibovespa")};
}
function produtoTexto(c) {
  const digitado = montador.produto.trim();
  if (digitado) return digitado;
  if (montador.objetivo === "previdencia") return "um plano de previdência bem escolhido";
  if (montador.tipo === "pos") return "CDB pós-fixado de banco de terceiros, atrelado ao CDI";
  if (montador.tipo === "pre") return "papel prefixado, travando a taxa de hoje";
  if (montador.tipo === "inflacao") return "papel indexado à inflação (IPCA+), como debênture, CRI ou CRA";
  return "CDB de terceiros, debênture incentivada e CRI/CRA isento";
}
/* Voz do Wallace (20/12/2026): 3 modelos com ESTRUTURA diferente, não
   troca de palavras. Modelo 1 = direto/curto (pergunta + produto +
   horário). Modelo 2 = contexto de mercado primeiro, gancho depois,
   tom consultivo. Modelo 3 = janela de prateleira com número,
   sóbrio, sem urgência barata (alta renda). Parágrafos separados por linha em
   branco, como WhatsApp de verdade. Nada presumido além do objetivo
   ticado e do produto digitado. */
function montarMensagem(d) {
  const c = cenario(d);
  const nome = montador.nome.trim() || "[nome]";
  const p = produtoTexto(c);
  const modelo = montador.modelo % 3;
  const alta = c.selic != null && c.selic >= 10;
  const nivel = alta ? "Com a Selic nesses patamares"
    : c.selic != null ? `Mesmo com a Selic em ${fmt(c.selic)}%`
    : "Com o juro do jeito que está";
  const numeros = c.selic != null
    ? `A Selic segue em ${fmt(c.selic)}%${c.ipca != null ? ` e a inflação em ${fmt(c.ipca)}% em 12 meses${c.ipca > 4.5 ? ", acima do teto da meta" : ""}` : ""}.`
    : "O cenário de juros segue favorável pra travar taxa.";
  const T = {
    captacao: [
      ["Identifiquei algumas oportunidades aqui e lembrei de você.",
       `Posso te mandar pra comparar com a outra instituição? Uma delas é ${p}.`,
       "Se preferir, me sinaliza melhor horário para contato."],
      [`${nivel}, a prateleira de renda fixa está pagando bem.`,
       `Separei algumas opções pra você comparar com o que tem na outra instituição, entre elas ${p}. Posso te mandar taxa, prazo e risco lado a lado?`,
       "Você avalia e me diz o que achou."],
      [numeros,
       `É uma janela boa pra travar taxa: ${p} está na prateleira hoje, nas condições atuais de mercado.`,
       "Posso te mandar a comparação? Se preferir, me sinaliza melhor horário para contato."],
    ],
    saldo_parado: [
      ["Aplicamos parte/totalidade de seu saldo em conta? Podemos dar um destino melhor pra ele.",
       `${nivel}, dá pra colocar esse dinheiro pra trabalhar em ${p}, sem correr risco desnecessário.`,
       "Se preferir, me sinaliza melhor horário para contato."],
      ["Com o juro nesse nível, saldo parado em conta perde pra inflação mês a mês.",
       `Que tal aplicarmos esse saldo em ${p}? Posso te mostrar quanto renderia e em quanto tempo você pode resgatar, se precisar.`,
       "Te mando a simulação por aqui e você avalia."],
      [numeros,
       `Saldo em conta não rende. Temos ${p} na prateleira hoje e posso aplicar parte ou a totalidade do saldo, como você preferir.`,
       "Me confirma por aqui ou me sinaliza melhor horário para contato."],
    ],
    realocacao: [
      ["Faz sentido revisarmos sua alocação?",
       `Posso montar uma comparação simples: o que sairia, o que entraria — ${p} é uma das opções — com taxa, prazo e risco de cada um.`,
       "Se preferir, me sinaliza melhor horário para contato."],
      [`${nivel}, vale revisar o que está rendendo pouco e o que dá pra melhorar sem aumentar o risco.`,
       `Montei um olhar rápido sobre ${p} pra compararmos com a posição atual. Posso te mandar?`,
       "Sem mexer em nada por enquanto — primeiro você vê os números e decide."],
      [numeros,
       `Parte do que rende pouco hoje pode migrar pra ${p}, travando a taxa atual.`,
       "Posso te ligar pra gente olhar isso junto? Me sinaliza melhor horário."],
    ],
    dinheiro_novo: [
      ["Quando esse dinheiro novo cair, já aplicamos direto?",
       `Posso deixar ${p} separado pra não ficar parado em conta nem um dia.`,
       "Se preferir, me sinaliza melhor horário para contato."],
      [`${nivel}, dinheiro novo já entra rendendo bem se for aplicado logo na chegada.`,
       `Quer que eu deixe as opções prontas, incluindo ${p}, pra você só aprovar quando cair?`,
       "Te mando antes, com taxa e prazo, e você escolhe."],
      [numeros,
       `${p} está na prateleira hoje; se deixar pra depois que o dinheiro cair, a taxa pode não ser a mesma.`,
       "Me confirma o valor aproximado e a data que eu deixo tudo pronto?"],
    ],
    liquidez_vencendo: [
      ["Sua liquidez que vence fora já tem destino?",
       `Posso deixar ${p} pronto pra compararmos antes do vencimento.`,
       "Se preferir, me sinaliza melhor horário para contato."],
      [`${nivel}, o vencimento é uma boa hora pra renegociar onde esse dinheiro fica.`,
       `Separei ${p} pra você comparar com a renovação lá fora: taxa, prazo e risco lado a lado. Posso te mandar?`,
       "Você decide com os números na mão."],
      [numeros,
       `Quando vencer, esse dinheiro não precisa ficar parado nem um dia. ${p} está na prateleira hoje e a taxa pode mudar até lá.`,
       "Quer que eu deixe a comparação pronta? Se preferir, me sinaliza melhor horário para contato."],
    ],
    retencao: [
      ["Antes de você movimentar qualquer valor, posso te mostrar a comparação aqui dentro?",
       `Temos ${p} na prateleira. Se fizer sentido, resolvemos sem você precisar tirar daqui.`,
       "Se preferir, me sinaliza melhor horário para contato."],
      [`${nivel}, vale comparar antes de decidir qualquer movimentação.`,
       `Posso te mandar ${p} com taxa, prazo e risco lado a lado com a outra opção? Aí você decide com tudo na mão.`,
       "Meu papel é te mostrar os números; a decisão é sua."],
      [numeros,
       `Nesse cenário, ${p} é um exemplo do que está na prateleira hoje.`,
       "Posso te ligar pra gente comparar antes de qualquer decisão? Me sinaliza melhor horário."],
    ],
    previdencia: [
      ["Podemos olhar sua previdência?",
       `Dependendo de como você declara o imposto, o benefício fiscal pode fazer diferença. Posso te mostrar a comparação com ${p}, já líquido de imposto?`,
       "Se preferir, me sinaliza melhor horário para contato."],
      [`${nivel}, previdência bem estruturada rende bem e ainda pode abater imposto, dependendo da sua declaração.`,
       `Quer que eu monte a comparação com ${p}, mostrando o efeito do benefício fiscal ano a ano?`,
       "Te mando por aqui e você avalia."],
      [numeros,
       `É uma janela boa pra estruturar a previdência aproveitando o juro de hoje. Posso comparar com ${p} e te mostrar os números dos dois caminhos?`,
       "Me sinaliza um horário bom que a gente olha isso junto."],
    ],
  };
  return [`Bom dia, ${nome}.`, ...T[montador.objetivo][modelo]].join("\n\n");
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
      <input id="m-produto" type="text" placeholder="Ex.: CDB banco X 115% do CDI, CRI tal IPCA+7,5%"
        value="${esc(montador.produto)}" autocomplete="off"></div>
    <div class="campo"><label for="m-nome">Nome do cliente</label>
      <input id="m-nome" type="text" placeholder="Ex.: Carlos" value="${esc(montador.nome)}" autocomplete="off"></div>
    <div class="campo"><label>Modelo da frase</label>
      <div class="chips">${chips(MODELOS, String(montador.modelo), "modelo")}</div></div>
    <div class="msg" id="m-msg">${esc(montarMensagem(d))}</div>
    <button type="button" class="btn" id="m-copiar">Copiar mensagem</button>
    <button type="button" class="btn" id="m-outra">Outra frase</button>
    <p class="nota">A mensagem usa só o objetivo que você ticou e o produto que você digitou — confira taxa, prazo e risco antes de enviar. Sem produto digitado, ela fala da prateleira em geral, sem inventar taxa.</p>
  </div>`;
}
function ligarMontador(d) {
  const caixa = $("#montador");
  if (!caixa) return;
  const atualizar = () => { $("#m-msg").textContent = montarMensagem(d); };
  const marcarModelo = () => caixa.querySelectorAll('.chip[data-campo="modelo"]')
    .forEach((x) => x.classList.toggle("sel", Number(x.dataset.valor) === montador.modelo));
  caixa.querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => {
    montador[b.dataset.campo] = b.dataset.campo === "modelo" ? Number(b.dataset.valor) : b.dataset.valor;
    caixa.querySelectorAll(`.chip[data-campo="${b.dataset.campo}"]`)
      .forEach((x) => x.classList.toggle("sel", x === b));
    atualizar();
  }));
  $("#m-produto").addEventListener("input", (e) => { montador.produto = e.target.value; atualizar(); });
  $("#m-nome").addEventListener("input", (e) => { montador.nome = e.target.value; atualizar(); });
  $("#m-outra").addEventListener("click", () => {
    montador.modelo = (montador.modelo + 1) % 3;
    marcarModelo();
    atualizar();
  });
  $("#m-copiar").addEventListener("click", async (e) => {
    try { await navigator.clipboard.writeText($("#m-msg").textContent);
      e.target.textContent = "Copiada ✓";
    } catch { e.target.textContent = "Selecione e copie o texto"; }
    setTimeout(() => { e.target.textContent = "Copiar mensagem"; }, 2000);
  });
}

/* ---------- blocos da home ---------- */
function bigCard(rot, num, ctx1, barra, ctx2, spark, referencia, tile) {
  const grafico = sparkHTML(spark, true);
  const titulo = tile && EXPLICA[tile.nomeOriginal]
    ? explicaTile({...tile, nome: rot}) : esc(rot);
  return `<div class="card big"><div class="rot">${titulo}</div>
    <div class="num">${esc(num)}</div><div class="ctx">${esc(ctx1)}</div>
    ${grafico || barraHTML(barra)}
    <div class="ctx">${esc(ctx2)}</div>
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
      else if (x.direcao !== direcao) selos.splice(selos.indexOf(x), 1);
      return; }
    selos.push({classe, estado: "fato", direcao, espera: null, porque});
  };
  const proj = (classe, espera, porque) => {
    const x = selos.find((y) => y.classe === classe);
    if (x) return; /* fato já selado manda */
    selos.push({classe, estado: "projecao", direcao: null, espera: espera || null, porque});
  };
  const tem = (...ks) => ks.some((k) => t.includes(k));
  const expectativa = tem("no radar","a espera","aguarda","aguardando",
    "pode ","podem ","deve ","devem ","espera ","esperam ","aposta",
    "antecipa","amanha","semana que vem","projeta","projetam","projecao",
    "estima ","estimam","estimativa","preve ","preveem","tende a",
    "sinaliza","deve fechar","fechar o ano","ameaca","risco de");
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
      selo("pré","pressiona","Fato: inflação esperada maior (revisão publicada) segura a Selic alta e pressiona a taxa longa.");
    if ((tem("inflacao nos eua","inflacao dos eua","inflacao americana") &&
         tem("subiu","sobe","acelerou","acelera","acima do esperado","veio acima","surpreendeu") &&
         !tem("menos que o esperado","abaixo do esperado","veio abaixo","desacelerou")) ||
        tem("juros nos eua sobem","juros nos eua subiram","juros americanos sobem",
            "fed elevou","fed eleva os juros","fed aumentou os juros"))
      selo("pré","pressiona","Fato: inflação/juro americano maior puxa a taxa longa no Brasil.");
    if (tem("ipca acima","inflacao acima do esperado"))
      selo("pré","pressiona","Fato: inflação acima do esperado adia corte de Selic e pressiona a taxa longa.");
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
    if (tem("divida publica","divida bruta","deficit") &&
        tem("sobe","subiu","aumenta","aumentou","recorde","atinge","atingiu")) {
      selo("pré","pressiona","Fato: dívida maior exige prêmio maior na taxa longa.");
      selo("IPCA+","pressiona","Fato: dívida maior exige prêmio maior também na taxa real longa.");
    }
    return selos.slice(0, 3);
  }
  /* Projeções: classe influenciada com ▲▼; azul = lado esperado. */
  const exp = expectativasAgenda(d);
  if (tem("inflacao nos eua","inflacao dos eua","inflacao americana","juros nos eua","juros americanos"," fed ","fed eleva","fed corta")) {
    let espera = null, nota = "ainda não saiu: quando sair, pode puxar a taxa longa pra qualquer lado.";
    if (tem("acima do esperado","antecipa altas","alta de juros","altas de juros","deve subir","pode subir","elevar os juros","subir os juros")) {
      espera = "pressiona"; nota = "a projeção publicada é de juro americano maior, que puxa a taxa longa aqui.";
    } else if (tem("corte de juros","cortar os juros","deve cair","pode cair")) {
      espera = "favorece"; nota = "a projeção publicada é de juro americano menor, que alivia a taxa longa aqui.";
    }
    proj("pré", espera, "Projeção: inflação/juro dos EUA " + nota);
  }
  if (tem("divida publica","divida bruta","deficit")) {
    let espera = null;
    if (tem("pode alcancar","alcancar","sobe","subir","recorde","aumentar","maior")) espera = "pressiona";
    if (tem("cair","queda","menor","reduzir")) espera = "favorece";
    const porque = "Projeção: dívida futura mexe com o prêmio da taxa longa" +
      (espera ? "; a projeção publicada aponta dívida " + (espera === "pressiona" ? "maior." : "menor.") : ", pra qualquer lado.");
    proj("pré", espera, porque);
    proj("IPCA+", espera, porque.replace("taxa longa", "taxa real longa"));
  }
  if (tem("selic","juros") && !tem("eua","americanos"," fed ")) {
    if (tem("selic sobe","selic subir","alta da selic","elevar a selic","subir a selic","juros sobem","alta de juros")) {
      proj("pós","favorece","Projeção: Selic maior aumentaria o carrego do pós; azul é o lado projetado.");
      proj("pré","pressiona","Projeção: Selic maior puxaria a curva; azul é o lado projetado.");
    } else if (tem("selic cai","selic cair","corte","cortar a selic","juros caem","queda de juros","reduzir a selic")) {
      proj("pré","favorece","Projeção: Selic menor valorizaria o pré travado; azul é o lado projetado.");
      proj("pós","pressiona","Projeção: Selic menor reduziria o carrego do pós; azul é o lado projetado.");
    }
  }
  if (tem("ipca-15","ipca","inflacao") && !tem("eua","americana")) {
    let espera = null, nota = "quando sair, acima do esperado pressiona a taxa longa e abaixo alivia.";
    if (tem("pode acelerar","deve acelerar","acelerar")) { espera = "pressiona"; nota = "a projeção publicada é de aceleração, que pressiona a taxa longa."; }
    else if (tem("pode desacelerar","deve desacelerar","desacelerar")) { espera = "favorece"; nota = "a projeção publicada é de desaceleração, que alivia a taxa longa."; }
    else if (tem("ipca-15") && exp["ipca-15"] && isFinite(exp["ipca-15"].valor) && isFinite(exp["ipca-15"].anterior)) {
      const e = exp["ipca-15"];
      espera = e.valor > e.anterior ? "pressiona" : e.valor < e.anterior ? "favorece" : null;
      nota = "mercado espera " + String(e.valor).replace(".", ",") + "% (" + e.rotulo + "), contra " +
        String(e.anterior).replace(".", ",") + "% no mês anterior.";
    }
    proj("pré", espera, "Projeção: inflação " + nota);
  }
  if (tem("dolar deve cair","dolar pode cair"))
    proj("câmbio","pressiona","Projeção: dólar menor reduziria o ganho de quem tem dólar; azul é o lado projetado.");
  if (tem("dolar deve subir","dolar pode subir"))
    proj("câmbio","favorece","Projeção: dólar maior aumentaria o ganho de quem tem dólar; azul é o lado projetado.");
  if (tem("bolsa deve subir","ibovespa deve subir","bolsa pode subir","ibovespa pode subir"))
    proj("bolsa","favorece","Projeção: bolsa maior beneficiaria quem está em ações; azul é o lado projetado.");
  if (tem("bolsa deve cair","ibovespa deve cair","bolsa pode cair","ibovespa pode cair"))
    proj("bolsa","pressiona","Projeção: bolsa menor prejudicaria quem está em ações; azul é o lado projetado.");
  if (tem("ormuz","petroleo") && tem("ameaca","restringir","risco"))
    proj("pré","pressiona","Projeção: choque de petróleo pressionaria a inflação e a taxa longa; azul é o lado do risco publicado.");
  return selos.slice(0, 3);
}
function noticiasHTML(d) {
  const cultura = /tributo a|festival|show |cinema|novela|futebol|recordar tv/i;
  const itens = (d.noticias || [])
    .filter((n) => !cultura.test(n.titulo || "") ||
            /imposto|taxa|orçamento|orcamento/i.test(n.titulo || ""))
    .slice(0, 12);
  if (!itens.length) return "";
  const render = (n) => {
    const titulo = n.titulo_curto || glossar(n.titulo);
    const resumo = resumoCurto(n);
    const selos = selosNoticia(n, d).map((x) => {
      if (x.estado === "projecao") {
        const cima = x.espera === "favorece" ? '<span class="seta-espera">▲</span>' : "▲";
        const baixo = x.espera === "pressiona" ? '<span class="seta-espera">▼</span>' : "▼";
        return `<span class="selo-classe projecao" title="${esc(x.porque)}">${cima}${baixo} ${esc(x.classe)}</span>`;
      }
      const seta = x.direcao === "favorece" ? "▲" : "▼";
      return `<span class="selo-classe ${esc(x.direcao)}" title="${esc(x.porque)}">${seta} ${esc(x.classe)}</span>`;
    }).join("");
    const data = String(n.data || "").slice(0, 5);
    return `<div class="noticia"><div class="tit">${n.url
      ? `<a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(titulo)}</a>` : esc(titulo)}</div>
      ${resumo ? `<div class="res">${esc(resumo)}</div>` : ""}
      ${selos ? `<div class="selos">${selos}</div>` : ""}
      <div class="fonte">${esc(n.fonte)}${data ? ` · ${esc(data)}` : ""}</div></div>`;
  };
  const resto = itens.slice(6);
  return `<div class="card"><h2>O que importa hoje</h2><div class="legenda-selos"><span class="sobe">▲</span><span class="cai">▼</span> fato &nbsp;·&nbsp; ▲▼ projeção, pode virar pra qualquer lado &nbsp;·&nbsp; <span class="seta-espera">▲</span> azul = lado que o mercado espera</div>` +
    itens.slice(0, 6).map(render).join("") +
    (resto.length ? `<details class="ver-mais"><summary>Ver mais ${resto.length} notícias</summary>${resto.map(render).join("")}</details>` : "") +
    `</div>`;
}
const EVENTO_SIMPLES = [
  [/^Focus/i, "Focus — expectativas dos economistas"],
  [/IPCA-15/i, "IPCA-15 — prévia da inflação"],
  [/^IPCA/i, "IPCA — inflação do mês"],
  [/Copom|Selic/i, "Copom — decisão de juros"],
  [/Desemprego|PNAD/i, "Desemprego (PNAD)"],
  [/Renda e gastos/i, "Renda e gastos nos EUA"],
  [/IBC/i, "Atividade mensal"],
  [/PIB/i, "PIB — crescimento da economia"],
];
function eventoSimples(e) {
  for (const [re, rot] of EVENTO_SIMPLES) if (re.test(e.evento || "")) return rot;
  return String(e.evento || "").replace(/\s*\((IBGE|BEA|BCB|Eurostat)\)\s*/g, "").trim();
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
        : /Desemprego|PNAD/i.test(e.evento) ? ind["Desemprego PNAD"]?.valor : null;
      const antNum = parseNum(e.anterior);
      ant = derivado || (antNum != null && /%/.test(e.anterior || "") &&
        !/Boletim|sem dado|sem consenso/.test(e.anterior || "") ? `${fmt(antNum)}%` : "");
    }
    const esp = e.expectativa_curta ||
      ((parseNum(e.expectativa) != null && /%/.test(e.expectativa || "") &&
        !/sem consenso|própria/.test(e.expectativa || ""))
        ? `${fmt(parseNum(e.expectativa))}%` : "");
    const antN = parseNum(ant), espN = parseNum(esp);
    let seta = "";
    if (antN != null && espN != null && espN !== antN) {
      const sobe = espN > antN;
      seta = ` <span class="${sobe ? "sobe" : "cai"}">${sobe ? "▲" : "▼"}</span>`;
    }
    const numeros = ant || esp
      ? `<div class="ag-num"><span>ant. <b>${esc(ant || "—")}</b></span>` +
        `<span>esp. <b>${esc(esp || "—")}</b>${seta}</span></div>` +
        (e.ano_passado ? `<div class="ag-ano">ano passado: ${esc(e.ano_passado)}</div>` : "")
      : "";
    const conceito = e.conceito ||
      (CONCEITOS.find(([re]) => re.test(e.evento || "")) || [])[1] || "";
    const importancia = String(e.porque || "").split(". ")[0];
    const nome = eventoSimples(e);
    const [conceitoNome, ...restoNome] = nome.split(" — ");
    const titulo = conceito
      ? `<details class="conceito"><summary><span class="palavra">${esc(conceitoNome)}</span>${restoNome.length ? ` — ${esc(restoNome.join(" — "))}` : ""}</summary><div class="det">${esc(conceito)}</div></details>`
      : esc(nome);
    return `<tr><td class="hora">${esc(semana)} ${esc(String(e.data || "").slice(0, 5))}${e.hora ? `<br>${esc(e.hora)}` : ""}</td>
      <td class="ev"><span class="dot ${/alto/i.test(e.impacto) ? "alto" : /médio|medio/i.test(e.impacto) ? "medio" : "baixo"}"></span>${titulo}
      ${importancia ? `<details class="imp-det"><summary><span class="info-i" title="importância">i</span> importância</summary><div class="det">${esc(importancia)}.</div></details>` : ""}</td>
      <td class="ag-dir">${numeros}</td></tr>`;
  }).join("");
  return `<div class="card"><h2>Próximos dias</h2><table class="agenda">${linhas}</table>
    <p class="nota">● impacto alto &nbsp; ● médio &nbsp;·&nbsp; ant. = leitura anterior · esp. = expectativa (Focus/consenso coletado)</p></div>`;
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
    "Petróleo Brent": ["Preço do barril de petróleo Brent, referência mundial.", "Petróleo subindo pressiona combustível e inflação; caindo, alivia os dois.", "Mexe em Petrobras, inflação esperada e, por tabela, na expectativa de Selic."],
  };
  const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, simples(t)]));
  const sel = quer.map((q) => rows.find((r) => r.ativo === q)).filter(Boolean);
  const ref = sel[0]?.referencia ? String(sel[0].referencia).slice(0, 5) : "";
  const linhas = sel.map((r) => {
    const sem = /na semana/.test(r.semana || "") && !/indisponível/.test(r.semana)
      ? `${r.semana.replace(" na semana", "").replace(/\s*\(vs.*\)/, "")} sem.` : "";
    const extra = r.ativo === "VIX"
      ? (parseNum(r.valor) < 20 ? "medo baixo" : parseNum(r.valor) < 25 ? "medo em atenção" : "medo alto")
      : sem;
    const bolsa = ["S&P 500", "Nasdaq", "Nikkei 225", "Stoxx 600 (ETF)"].includes(r.ativo);
    const valor = bolsa ? "" : r.ativo === "VIX" && !/pts/.test(r.valor) ? `${r.valor} pts` : r.valor;
    const tile = r.ativo === "UST 10a" ? ind["UST 10a"] : r.ativo === "VIX" ? ind["VIX"] : null;
    const nome = tile && EXPLICA[tile.nomeOriginal]
      ? explicaTile({...tile, nome: rotulo[r.ativo] || r.ativo})
      : EXPLICA_MUNDO[r.ativo]
        ? explicaTexto(rotulo[r.ativo] || r.ativo, rotulo[r.ativo] || r.ativo, EXPLICA_MUNDO[r.ativo])
        : esc(rotulo[r.ativo] || r.ativo);
    return `<tr><td>${nome}</td><td>${esc(valor)}</td>
      <td>${esc(r.variacao_pct || "")}</td><td class="sem">${esc(extra)}</td></tr>`;
  }).join("");
  return `<div class="card"><h2>Lá fora${ref ? ` · fechamento de ${esc(ref)}` : ""}</h2>
    <table class="mundo">${linhas}</table>
    <p class="nota">Foto do último fechamento, não é tempo real. Clique num nome pra ver o que ele muda aqui.</p></div>`;
}
function gradeHTML(d) {
  const grupos = {};
  for (const t of d.indicadores || []) (grupos[t.grupo] ||= []).push(simples(t));
  if (!Object.keys(grupos).length) return "";
  return `<h2 class="secao">Os números</h2><p class="sub">Clique no nome de qualquer número: o que é, como julgar se está alto ou baixo e o que ele muda. O gráfico pequeno mostra a trajetória recente.</p>` +
    Object.entries(grupos).map(([grupo, tiles]) =>
      `<h3 class="grupo">${esc(grupo)}</h3><div class="tiles">` + tiles.map((t) =>
        `<div class="tile"><div class="t-nome">${explicaTile(t) || esc(t.nome)}</div>
          <div class="t-valor">${esc(t.valor)}</div>
          <div class="t-delta">${esc(t.delta)}</div>
          ${sparkHTML(t.spark) || barraHTML(t.barra)}
          <div class="t-selo">${esc(t.selo)}</div>
          ${t.prox ? `<div class="t-prox">próximo: ${esc(t.prox)}</div>` : ""}</div>`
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
  const X = (a) => 40 + (Math.log(a) - Math.log(0.5)) / (Math.log(10) - Math.log(0.5)) * 450;
  const Y = (val) => 140 - (val - min) / (max - min) * 120;
  const linha = (vals, as) => vals.map((val, i) => val == null ? "" : `${X(as[i]).toFixed(0)},${Y(val).toFixed(0)}`).filter(Boolean).join(" ");
  const v5 = v.find((x) => x.anos === 5) || v[v.length - 1];
  const v10 = v.find((x) => x.anos === 10);
  return `<div class="card"><h2>Quanto o mercado paga pra emprestar ao governo</h2>
    <svg viewBox="0 0 520 170" width="100%" height="170" role="img" aria-label="Curva de juros">
    <line x1="40" y1="140" x2="500" y2="140" stroke="#24344f"/><line x1="40" y1="20" x2="40" y2="140" stroke="#24344f"/>
    <polyline fill="none" stroke="#f5b942" stroke-width="2.5" points="${linha(pref, anos)}"/>
    <polyline fill="none" stroke="#4ade80" stroke-width="2.5" points="${linha(real, anos)}"/>
    <polyline fill="none" stroke="#7aa2f7" stroke-width="2" stroke-dasharray="5 4" points="${linha(be, v.map((x) => x.anos))}"/>
    <g fill="#93a1b8" font-size="11"><text x="${X(1) - 12}" y="158">1 ano</text><text x="${X(2) - 4}" y="158">2</text><text x="${X(3) - 4}" y="158">3</text><text x="${X(5) - 4}" y="158">5</text><text x="${X(10) - 34}" y="158">10 anos</text></g>
    ${v10 ? `<g font-size="12" font-weight="700"><text x="428" y="${Y(v10.prefixada) - 6}" fill="#f5b942">${fmt(v10.prefixada)}%</text><text x="428" y="${Y(v10.ipca_mais) - 6}" fill="#4ade80">${fmt(v10.ipca_mais)}%</text></g>` : ""}
    </svg>
    <div class="legenda"><span>— taxa fixa (pré)</span><span>— IPCA + taxa real</span><span>- - inflação que o mercado espera</span></div>
    <p class="curva-num">Em 5 anos: pré paga <b>${fmt(v5.prefixada)}%</b> · IPCA+ paga inflação <b>+ ${fmt(v5.ipca_mais)}%</b></p>
    <details><summary>O que é isso?</summary><div class="det">Cada linha é a taxa de um prazo. A linha tracejada é a inflação que o mercado espera: em 5 anos, ${fmt(v5.breakeven)}% ao ano — bem acima da meta de 3,00% (teto 4,50%), ou seja, o mercado não acredita que a inflação volta pra meta tão cedo.<br><b>E daí:</b> se a inflação média de 5 anos ficar acima de ${fmt(v5.breakeven)}%, o IPCA+ ganha do pré; abaixo, o pré ganha. Quem já tem o título vê o preço oscilar no extrato, mas quem fica até o vencimento recebe a taxa contratada.</div></details>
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
    const l=ls.sort((a,b)=>b.ano-a.ano)[0]; return l?parseNum(l.revisao_4sem):null; };
  // sinal: +1 confirma a direção da frente, -1 vai contra, 0 neutro
  const S = (rotulo, valor, voto, antecedente) => ({rotulo, valor, voto, antecedente: !!antecedente});
  const frentes = [];
  { const sinais=[];
    if (val("IPCA 12 meses")!=null) sinais.push(S("IPCA 12m", ind["IPCA 12 meses"].valor, val("IPCA 12 meses")>4.5?1:val("IPCA 12 meses")<3?-1:0));
    if (delta("IPCA do mês")!=null) sinais.push(S("IPCA do mês", ind["IPCA do mês"].valor, delta("IPCA do mês")>0.05?1:delta("IPCA do mês")<-0.05?-1:0));
    if (delta("IPCA-15 do mês")!=null) sinais.push(S("IPCA-15", ind["IPCA-15 do mês"].valor, delta("IPCA-15 do mês")>0.05?1:delta("IPCA-15 do mês")<-0.05?-1:0, true));
    if (val("Breakeven 5a (Fisher)")!=null) sinais.push(S("Inflação que o mercado espera (5a)", ind["Breakeven 5a (Fisher)"].valor, val("Breakeven 5a (Fisher)")>5?1:val("Breakeven 5a (Fisher)")<4?-1:0, true));
    const fr=focusRev("IPCA (%)"); if (fr!=null) sinais.push(S("Focus inflação (revisão)", (fr>0?"▲ ":"▼ ")+fmt(Math.abs(fr))+" p.p.", fr>0.02?1:fr<-0.02?-1:0, true));
    frentes.push({nome:"Inflação", tese:"alta", teseContra:"caindo", cons:"segura a Selic alta por mais tempo", consContra:"abre espaço pra Selic cair", sinais}); }
  { const sinais=[];
    if (val("Meta Selic")!=null) sinais.push(S("Selic", ind["Meta Selic"].valor, val("Meta Selic")>=11?1:val("Meta Selic")<8?-1:0));
    if (val("ANBIMA 10a")!=null) sinais.push(S("Juro longo Brasil 10 anos", ind["ANBIMA 10a"].valor, val("ANBIMA 10a")>=12.5?1:val("ANBIMA 10a")<10.5?-1:0, true));
    if (val("UST 10a")!=null) sinais.push(S("Juro EUA 10 anos", ind["UST 10a"].valor, val("UST 10a")>=4.3?1:val("UST 10a")<3.5?-1:0));
    if (val("CDI 12 meses")!=null) sinais.push(S("CDI 12m", ind["CDI 12 meses"].valor, val("CDI 12 meses")>=12?1:val("CDI 12 meses")<8?-1:0));
    frentes.push({nome:"Juros", tese:"altos", teseContra:"baixos", cons:"pós-fixado e pré curto seguem pagando bem", consContra:"travar taxa longa fica mais importante", sinais}); }
  { const sinais=[];
    const neg=(n,r)=>{ if(val(n)!=null) sinais.push(S(r, ind[n].valor, val(n)<-0.1?1:val(n)>0.4?-1:0)); };
    neg("PIB t/t","PIB do trimestre"); neg("Indústria PIM m/m","Indústria"); neg("Serviços PMS m/m","Serviços");
    if (val("IBC-Br mensal")!=null) sinais.push(S("Atividade mensal", ind["IBC-Br mensal"].valor, val("IBC-Br mensal")<0.2?1:val("IBC-Br mensal")>0.6?-1:0));
    if (val("Varejo PMC m/m")!=null) sinais.push(S("Varejo", ind["Varejo PMC m/m"].valor, val("Varejo PMC m/m")<0?1:val("Varejo PMC m/m")>0.5?-1:0));
    if (val("Desemprego PNAD")!=null) sinais.push(S("Desemprego", ind["Desemprego PNAD"].valor, val("Desemprego PNAD")>8?1:val("Desemprego PNAD")<6?-1:0));
    const fr=focusRev("PIB Total (%)"); if (fr!=null) sinais.push(S("Focus PIB (revisão)", (fr>0?"▲ ":"▼ ")+fmt(Math.abs(fr))+" p.p.", fr<-0.02?1:fr>0.02?-1:0, true));
    frentes.push({nome:"Atividade", tese:"caindo", teseContra:"crescendo", cons:"lucro das empresas e emprego tendem a piorar", consContra:"lucro e emprego tendem a melhorar", sinais}); }
  { const sinais=[];
    if (val("Dívida bruta")!=null) sinais.push(S("Dívida bruta", ind["Dívida bruta"].valor, val("Dívida bruta")>=80?1:val("Dívida bruta")<65?-1:0));
    if (delta("Dívida bruta")!=null) sinais.push(S("Dívida (variação)", ind["Dívida bruta"].delta, delta("Dívida bruta")>0?1:delta("Dívida bruta")<0?-1:0));
    if (val("Primário 12m gov. central")!=null) sinais.push(S("Primário 12m", ind["Primário 12m gov. central"].valor, val("Primário 12m gov. central")<0?1:-1));
    frentes.push({nome:"Fiscal", tese:"dívida alta", teseContra:"dívida caindo", cons:"juro de longo prazo tende a ficar alto", consContra:"juro de longo prazo pode cair", sinais}); }
  { const sinais=[];
    if (val("Inadimplência total")!=null) sinais.push(S("Inadimplência", ind["Inadimplência total"].valor, (ind["Inadimplência total"].barra??0)>=80||delta("Inadimplência total")>0?1:-1, true));
    if (val("Juros às famílias (PF)")!=null) sinais.push(S("Juros às famílias", ind["Juros às famílias (PF)"].valor, val("Juros às famílias (PF)")>=30?1:val("Juros às famílias (PF)")<20?-1:0, true));
    if (val("Crédito / PIB")!=null) sinais.push(S("Crédito/PIB", ind["Crédito / PIB"].valor, (ind["Crédito / PIB"].barra??0)>=70?1:-1));
    frentes.push({nome:"Crédito", tese:"caro", teseContra:"mais barato", cons:"empréstimo caro e inadimplência alta", consContra:"empréstimo mais barato", sinais}); }
  { const sinais=[];
    if (val("VIX")!=null) sinais.push(S("Medo global (VIX)", ind["VIX"].valor, val("VIX")>=25?1:val("VIX")<20?-1:0, true));
    if (delta("PTAX venda")!=null) sinais.push(S("Dólar (dia)", ind["PTAX venda"].valor, delta("PTAX venda")>0.3?1:delta("PTAX venda")<-0.3?-1:0));
    if (delta("Diferencial BR–EUA 10a")!=null) sinais.push(S("Diferença de juro BR–EUA", ind["Diferencial BR–EUA 10a"].valor, delta("Diferencial BR–EUA 10a")>5?1:delta("Diferencial BR–EUA 10a")<-5?-1:0, true));
    if (val("Balança comercial mês")!=null) sinais.push(S("Balança comercial", ind["Balança comercial mês"].valor, val("Balança comercial mês")<0?1:-1));
    if (delta("Ibovespa")!=null) sinais.push(S("Ibovespa (dia)", ind["Ibovespa"].valor, delta("Ibovespa")<-0.5?1:delta("Ibovespa")>0.5?-1:0));
    frentes.push({nome:"Externo e mercado", tese:"mercado nervoso", teseContra:"mais calmos", cons:"dólar e bolsa sob estresse", consContra:"dólar e bolsa sem sinal de estresse", sinais}); }
  const validas = frentes.filter(f=>f.sinais.length);
  if (!validas.length) return "";
  for (const f of validas) {
    f.pro = f.sinais.filter(s=>s.voto>0).length;
    f.contra = f.sinais.filter(s=>s.voto<0).length;
    f.total = f.sinais.length;
    f.forca = f.pro - f.contra;
  }
  const get=(n)=>validas.find(f=>f.nome===n);
  const infl=get("Inflação"), ativ=get("Atividade"), ext=get("Externo e mercado");
  // síntese = implicação prática da soma dos sinais; sem repetir número dos cards
  let sintese;
  if (ativ?.forca>0 && infl?.forca>0) sintese="Atividade caindo e inflação alta apontam pra Selic alta por mais tempo";
  else if (ativ?.forca>0 && infl?.forca<0) sintese="Atividade caindo e inflação caindo abrem espaço pra Selic cair";
  else if (ativ?.forca<0 && infl?.forca>0) sintese="Economia crescendo com inflação alta: a Selic cai devagar, se cair";
  else if (ativ?.forca<0 && infl?.forca<0) sintese="Economia crescendo e inflação caindo: cenário pra Selic cair";
  else sintese="Sinais mistos: ainda não dá pra cravar a direção da Selic";
  if (ext?.forca<0) sintese += ". Dólar e bolsa não mostram estresse";
  else if (ext?.forca>0) sintese += ". Dólar e bolsa mostram estresse";
  const placar = validas.map(f=>{
    const pct = Math.round(f.pro/f.total*100);
    const cor = f.forca>0 ? "var(--ambar,#f5b942)" : f.forca<0 ? "#4ade80" : "#93a1b8";
    const seta = f.forca>0 ? "▲" : f.forca<0 ? "▼" : "●";
    const top = [...f.sinais].sort((a,b)=>b.voto-a.voto).slice(0,3);
    const det = f.sinais.map(s=>`<div class="cons-sinal"><span class="${s.voto>0?"cons-pro":s.voto<0?"cons-contra":"cons-neutro"}">${s.voto>0?"▲":s.voto<0?"▼":"●"}</span> ${esc(s.rotulo)} <b>${esc(s.valor)}</b>${s.antecedente?' <span class="cons-ant">antecedente</span>':""}</div>`).join("");
    return `<details class="cons-frente"><summary>
      <span class="cons-nome">${esc(f.nome)} <span class="cons-tese">${esc(f.forca>0?f.tese:f.forca<0?f.teseContra:"sinais mistos")}</span></span>
      <span class="cons-placar" style="color:${cor}">${seta} ${f.pro} de ${f.total} sinais</span>
      <span class="cons-barra"><span style="width:${pct}%;background:${cor}"></span></span>
      <span class="cons-top">${top.map(s=>esc(s.rotulo)+" "+esc(s.valor)).join(" · ")}${f.forca!==0?` — <span class="cons-cons">${esc(f.forca>0?f.cons:f.consContra)}</span>`:""}</span>
      </summary><div class="cons-det">${det}</div></details>`;
  }).join("");
  const totalPro = validas.reduce((a,f)=>a+f.pro,0), totalSinais = validas.reduce((a,f)=>a+f.total,0);
  return `<div class="card"><h2>Para onde a economia está indo</h2>
    <p class="cons-sintese">${esc(sintese)}.</p>
    ${placar}
    <p class="nota">${totalPro} de ${totalSinais} sinais confirmam a direção indicada em cada frente. Toque numa frente para ver um por um.</p>
    <details><summary>Como calculamos</summary><div class="det">Cada indicador recebe ▲, ▼ ou ● por uma regra fixa no código. Por exemplo: IPCA de 12 meses acima de 4,50% conta como inflação alta; PIB negativo conta como atividade caindo. O placar é só a contagem desses sinais. “Antecedente” é o dado que costuma mudar antes dos outros, como a prévia da inflação e as expectativas do Focus. Isso mostra a direção atual, não é uma previsão.</div></details>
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
  const linhas = nomes.map((nome) => {
    const cel = anos.map((ano) => {
      const l = f.linhas.find((x) => x.indicador === nome && x.ano === ano);
      if (!l) return "<td>—</td>";
      const prefixo = /Câmbio/.test(nome) ? "R$ " : "";
      const sufixo = /Câmbio/.test(nome) ? "" : "%";
      return `<td>${prefixo}${esc(l.mediana)}${sufixo}</td>`;
    }).join("");
    const rev = f.linhas.find((x) => x.indicador === nome && x.ano === anos[anos.length - 1]);
    const rv = parseNum(rev?.revisao_4sem);
    const revTxt = rv == null || rv === 0 ? "—" : `${rv > 0 ? "▲" : "▼"} ${fmt(Math.abs(rv))}`;
    return `<tr><td>${esc(rotulo(nome))}</td>${cel}<td>${revTxt}</td></tr>`;
  }).join("");
  return `<div class="card"><h2>${explicaTexto("Focus · o que os economistas esperam", "Focus", ["Pesquisa semanal do Banco Central com economistas de mercado: mediana do que eles esperam para inflação, Selic, PIB e câmbio.", "Pra julgar: inflação esperada acima do teto de 4,50% e Selic esperada alta no fim do ano dizem que o mercado não vê corte de juro tão cedo. A revisão mostra pra onde a expectativa andou em 4 semanas.", "E daí: expectativa piorando (inflação pra cima, PIB pra baixo) pressiona a taxa longa e a prateleira de pré; melhorando, abre espaço pra travar taxa antes de ela cair."])}</h2>
    <table><tr><th></th>${anos.map((a) => `<th>${a}</th>`).join("")}<th>revisão*</th></tr>${linhas}</table>
    <p class="nota">Boletim de ${esc(String(f.boletim || "").slice(0, 5))} · *mudança em 4 semanas, no ano de ${anos[anos.length - 1]}. Expectativa, não promessa.</p></div>`;
}

/* ---------- telas ---------- */
function telaHoje(d) {
  const c = cenario(d);
  let frase = d.veredito?.manchete || "";
  let sub = d.veredito?.subtitulo || "";
  if (!frase) {
    // JSON antigo: deriva gatilho + semana, nunca o regime óbvio.
    const alto = (d.agenda || []).find((e) => /alto/i.test(e.impacto) && (e.dias ?? 99) <= 3);
    const dolarSem = c.dolarSemana;
    if (alto) {
      const quando = alto.dias === 0 ? "Hoje" : alto.dias === 1 ? "Amanhã" : `Em ${alto.dias} dias`;
      frase = `${quando} sai ${eventoSimples(alto).toLowerCase()}` +
        (dolarSem != null && Math.abs(dolarSem) >= 0.7
          ? `; dólar ${dolarSem < 0 ? "caiu" : "subiu"} ${fmt(Math.abs(dolarSem))}% na semana` : "");
      sub = `${alto.data}${alto.hora ? ` · ${alto.hora}` : ""} — é o dado que pode mexer na prateleira.`;
    } else {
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
    selic && bigCard("Selic", selic.valor.replace(" a.a.", ""),
      `ao ano · ${selic.selo}`, selic.barra, "pós-fixado rende perto disso",
      selic.spark, selic.referencia, selic),
    ipca && bigCard("Inflação 12 meses", ipca.valor, ipca.selo, ipca.barra,
      ipca.prox ? `próximo IPCA: ${ipca.prox}` : "", ipca.spark, "", ipca),
    ibov && bigCard("Ibovespa", ibov.valor.replace(" pts", ""),
      diaSemana("Ibovespa", ibov.delta), ibov.barra, ibov.selo,
      ibov.spark, "", ibov),
    dolar && bigCard("Dólar", dolar.valorNum != null ? `R$ ${fmt(dolar.valorNum)}` : dolar.valor,
      diaSemana("Dólar PTAX venda", dolar.delta), dolar.barra,
      c.dolarSemana != null ? (c.dolarSemana < 0 ? "real mais forte na semana" : "real mais fraco na semana") : dolar.selo,
      dolar.spark, dolar.referencia, dolar),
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
  [/Investimento direto/i, "Dinheiro estrangeiro que entra pra investir no país (fábrica, empresa, participação), em 12 meses.", "Compare com o déficit em transações correntes: cobrindo o déficit, a conta externa fecha sem depender de dinheiro especulativo.", "É o financiamento externo mais estável que existe."],
  [/Reservas internacionais/i, "Dólares que o Banco Central guarda como colchão.", "Quanto maior, mais fôlego pra enfrentar crise cambial sem o dólar disparar.", "Reserva alta reduz o risco de crise de câmbio — não elimina, mas amortece."],
  [/Juro real esperado/i, "Selic menos a inflação que o Focus espera pros próximos 12 meses.", "É expectativa, não dado observado: se a inflação vier maior, o ganho real é menor.", "Acima de 6% ao ano é juro real muito alto: pós-fixado pagando bem acima da inflação esperada."],
  [/Juro real já realizado/i, "CDI de 12 meses menos o IPCA de 12 meses: o que sobrou acima da inflação no ano que passou.", "É o passado, não promessa: serve pra mostrar quanto o pós rendeu de verdade.", "Ganho real dessa ordem é raro no mundo — é o argumento central da renda fixa hoje."],
  [/IPCA\+ 5a de mercado/i, "Taxa real que o mercado paga no IPCA+ de 5 anos (curva ANBIMA): inflação + esse juro.", "Compare com a inflação que o mercado espera: é a conta pré contra IPCA+.", "Taxa real alta é janela pra travar ganho acima da inflação por anos."],
  [/Tesouro IPCA\+ 2032/i, "Taxa real do Tesouro IPCA+ com vencimento em 2032, na compra pelo Tesouro Direto.", "A faixa de 12 meses diz se a taxa de hoje está alta ou baixa pro padrão do ano.", "Quem compra e fica até o vencimento trava inflação + essa taxa; antes, o preço oscila no extrato."],
  [/Tesouro Prefixado 2032/i, "Taxa fixa do Tesouro Prefixado 2032, na compra pelo Tesouro Direto.", "A faixa de 12 meses diz se está pagando bem pro padrão do ano.", "Trava a taxa de hoje: ganha do IPCA+ se a inflação média ficar abaixo da esperada pelo mercado."],
  [/aberturas/i, "Focus por pedaço da inflação: preços administrados (energia, transporte), livres e serviços.", "Serviços acima do teto de 4,50% é a parte que mais demora a cair.", "Mostra onde a inflação está presa — e por que o Banco Central não baixa a Selic."],
  [/horizonte longo/i, "O que os economistas do Focus esperam pra inflação e Selic daqui a 2 a 4 anos.", "Inflação esperada acima da meta de 3,00% no longo prazo é descrença na meta.", "Expectativa longa desancorada mantém o juro longo alto."],
];
function telaBrasil(d) {
  const secoes = d.brasil?.secoes || [];
  const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, simples(t)]));
  const nomeLinha = (l) => {
    const rot = glossar(l.rotulo);
    const tile = ind[l.rotulo] || ind[Object.keys(ind).find((k) => rot.startsWith(k.split(" ")[0]) && k.length > 4 && rot.toLowerCase().includes(k.split(" ")[0].toLowerCase()))];
    const regra = EXPLICA_BRASIL.find(([re]) => re.test(l.rotulo || ""));
    if (regra) return explicaTexto(rot, rot, regra.slice(1));
    if (tile && EXPLICA[tile.nomeOriginal]) return explicaTile({...tile, nome: rot});
    return esc(rot);
  };
  return `<h1>Brasil em números</h1><p class="sub">Clique em qualquer nome: o que é, como julgar se está alto ou baixo e o que ele muda.</p><section class="grid2">${curvaHTML(d)}</section>` +
    secoes.map((sec) => `<div class="card secao"><h2>${esc(sec.titulo)}</h2><table>` +
      sec.linhas.map((l) => {
        const delta = glossar(String(l.delta || ""))
          .replace(/\s*·\s*percentil \d+ em 12 meses \([^)]*\)/g, "")
          .replace(/\s*·\s*\d+ pregões/g, "");
        return `<tr><td>${nomeLinha(l)}</td><td><b>${esc(glossar(String(l.valor || "")).replace(/^difusão /i, ""))}</b></td>
          <td class="sem">${esc(delta)}</td>
          <td class="sem">${esc(l.referencia || "")}${l.fonte ? ` · ${esc(l.fonte)}` : ""}</td></tr>`;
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
        !/IPCA|Crédito|imobili/i.test(m.classe)) return esc(preco);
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
      "CDI/IPCA + spread do emissor", "Crédito privado", [
      "Não existe taxa única: cada debênture/CRI/CRA paga CDI ou IPCA mais um spread pelo risco do emissor.",
      "Pra julgar: o spread tem que compensar o risco — compare com o Tesouro de prazo parecido, que não tem risco de emissor.",
      "E daí: spread apertado com inadimplência subindo é mau negócio; é o que a leitura ao lado está dizendo."]);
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
    return `<tr><td>${esc(m.classe)}</td><td><span class="selo-leitura">${esc(m.leitura)}</span></td>
     <td>${precoClasse(m)}</td><td class="sem">${esc(m.evidencia || "")}
     ${m.gatilho ? `<details class="imp-det"><summary>o que muda essa leitura</summary><div class="det">${esc(glossar(m.gatilho))}</div></details>` : ""}</td></tr>`;
  }).join("");
  const retornos = (a.retornos || []).map((r) =>
    `<tr><td>${esc(r.ativo.replace(/\s*\(.*\)/, ""))}</td><td><b>${esc(r.retorno_12m)}</b></td></tr>`).join("");
  const tipoTesouro = (t) => /Selic/.test(t.titulo)
    ? "Pós-fixado: rende a Selic mais esse ágio. A taxa mostrada é só o ágio, não o rendimento total."
    : /IPCA/.test(t.titulo)
    ? "Inflação do período mais essa taxa real. Trava ganho acima da inflação se ficar até o vencimento."
    : "Taxa fixa travada na compra. Ganha do IPCA+ se a inflação média ficar abaixo da que o mercado espera.";
  const tesouro = (a.tesouro || []).slice(0, 8).map((t) =>
    `<tr><td>${explicaTexto(t.titulo, t.titulo, [tipoTesouro(t), `Vence em ${t.vencimento}: antes disso o preço oscila no extrato; no vencimento, recebe a taxa contratada.`])}</td><td>${esc(t.vencimento)}</td><td><b>${esc(t.taxa)}</b></td></tr>`).join("");
  const eq = (a.cdi_equivalencia || []).map((e) =>
    `<tr><td>${esc(e.produto)}</td><td><b>${esc(e.percentual_cdi)}</b></td></tr>`).join("");
  return `<h1>Alocação</h1><p class="sub">Leitura por classe, retorno de 12 meses e taxas de hoje. Cenário, não promessa.</p>
    ${matriz ? `<div class="card secao"><h2>Como cada classe está</h2><table>
      <tr><th>Classe</th><th>Leitura</th><th>Quanto paga hoje</th><th>Por quê</th></tr>${matriz}</table></div>` : ""}
    <section class="grid2">
      ${retornos ? `<div class="card"><h2>Retorno em 12 meses</h2><table>${retornos}</table>
        <p class="nota">Passado, não garantia de futuro. Serve pra comparar: quem ficou no pós rendeu quanto, contra inflação, bolsa e dólar no mesmo período.</p></div>` : ""}
      <div class="card"><h2>Quanto rende em 12 meses</h2>
        <div class="sim"><div class="campo"><label for="sim-valor">Valor (R$)</label>
        <input id="sim-valor" type="number" value="100000" min="0" step="1000"></div></div>
        <table id="sim-tabela"></table>
        <p class="nota">Cenário com as taxas de hoje, antes de imposto salvo onde indicado. Não é promessa de rentabilidade.</p></div>
    </section>
    <section class="grid2">
      ${tesouro ? `<div class="card"><h2>Tesouro Direto · taxas de ${esc(String(a.tesouro_referencia || "").slice(0, 5))}</h2>
        <table><tr><th>Título</th><th>Vence</th><th>Taxa</th></tr>${tesouro}</table></div>` : ""}
      ${eq ? `<div class="card"><h2>CDB × isento: quanto precisa pagar pra empatar</h2>
        <table>${eq}</table><p class="nota">LCI/LCA é isenta pra pessoa física; CDB paga imposto de renda sobre o rendimento. A tabela mostra quanto o CDB precisa pagar pra empatar com o isento — compare a taxa da prateleira com esse número.</p></div>` : ""}
    </section>`;
}
function ligarSimulador(d) {
  const input = $("#sim-valor"), tabela = $("#sim-tabela");
  if (!input || !tabela) return;
  const s = d.alocacao?.simulador || {};
  const linhas = () => {
    const v = Math.max(0, Number(input.value) || 0);
    const cenarios = [
      ["Pós-fixado (CDI de hoje)", s.cdi_aa],
      ["Prefixado 5 anos (taxa de hoje)", s.prefixado_5a],
      ["IPCA+ 5 anos (inflação de hoje + taxa)", s.ipca_mais_5a != null && s.ipca_12m != null
        ? ((1 + s.ipca_mais_5a / 100) * (1 + s.ipca_12m / 100) - 1) * 100 : null],
    ].filter(([, taxa]) => taxa != null);
    tabela.innerHTML = cenarios.map(([rot, taxa]) => {
      const bruto = v * taxa / 100;
      const liquido = bruto * (1 - 0.175);
      return `<tr><td>${esc(rot)}<div class="sem">${fmt(taxa)}% ao ano</div></td>
        <td><b>R$ ${fmt(v + liquido, 0)}</b><div class="sem">líquido de IR (17,5%)</div></td></tr>`;
    }).join("") || `<tr><td>Sem taxas aprovadas nesta edição.</td></tr>`;
  };
  input.addEventListener("input", linhas);
  linhas();
}
function telaDados(d) {
  const aud = d.auditoria || {};
  const bases = (aud.bases || []).map((b) =>
    `<tr><td>${esc(b.nome)}</td><td class="estado-${esc(b.estado)}">${esc({ok: "em dia", atencao: "atenção", erro: "fora"}[b.estado] || b.estado)}</td>
     <td>${esc(b.referencia || "")}</td><td class="sem">${esc(b.fonte || "")}</td></tr>`).join("");
  const ausencias = (d.ausencias || []).map((a) =>
    `<tr><td>${esc(a.secao)}</td><td class="sem">${esc(a.motivo)}</td></tr>`).join("");
  return `<h1>Dados &amp; Fontes</h1>
    <p class="sub">É daqui que saem os números do site: base em dia sustenta a leitura; base fora sai da tela em vez de mostrar número velho. ${esc(aud.ok ?? "—")}/${esc(aud.total ?? "—")} bases em dia · leitura de ${esc(aud.gerada_em || "")}. Snapshot datado, sem tempo real.</p>
    <div class="card secao"><h2>Bases</h2><table>
      <tr><th>Base</th><th>Estado</th><th>Referência</th><th>Fonte</th></tr>${bases}</table></div>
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
  const itens = (DADOS.ticker || []).slice(0, 10).map((t) =>
    `<span>${esc(TICKER_NOME[t.rotulo] || t.rotulo)}<b>${esc(t.valor)}${t.rotulo === "VIX" && !/pts/.test(t.valor) ? " pts" : ""}</b></span>`).join("");
  $("#ticker").innerHTML = itens
    ? `<div class="ticker-track">${itens}${itens}</div>` : "";
  $("#rodape").textContent =
    "Fontes: Banco Central, IBGE, B3, ANBIMA, Tesouro Nacional, FGV e imprensa pública · " +
    "cada número com sua data de referência · informativo, sem recomendação de investimento.";
  render();
}
window.addEventListener("hashchange", render);
iniciar();
