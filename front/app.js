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
  "Meta Selic": "Selic", "Breakeven 5a (Fisher)": "Inflação de equilíbrio 5a",
  "PTAX venda": "Dólar", "ANBIMA 10a": "Juro longo Brasil 10a",
  "Diferencial BR–EUA 10a": "Diferença de juro BR–EUA", "UST 10a": "Juro EUA 10a",
  "IBC-Br mensal": "Atividade (IBC-Br)", "Indústria PIM m/m": "Indústria",
  "Serviços PMS m/m": "Serviços", "Varejo PMC m/m": "Varejo",
  "Desemprego PNAD": "Desemprego", "Primário 12m gov. central": "Resultado primário 12m",
  "Balança comercial mês": "Balança comercial", "Juros às famílias (PF)": "Juros às famílias",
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
  const genericos = ["acima do teto da meta", "perto das máximas",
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
  if (n.startsWith("Breakeven")) return barra >= 85 ? "equilíbrio alto" : barra <= 15 && barra != null ? "equilíbrio baixo" : "mercado precifica";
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
  if (n === "Inadimplência total") return barra >= 85 ? "no topo da série" : valor >= 4 ? "crédito sob pressão" : "atraso controlado";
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
  return {nome: tile.nome_curto || NOME_CURTO[tile.nome] || tile.nome,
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

/* ---------- glossário mínimo p/ JSON antigo ---------- */
function glossar(t) {
  return String(t || "")
    .replace(/\bPAF\b/g, "plano de financiamento da dívida do Tesouro")
    .replace(/\bBC\b(?=\s+(reduz|eleva|mantém|corta|decide|anuncia))/g, "Banco Central")
    .replace(/papéis corrigidos pela Taxa Selic/g, "papéis atrelados à Selic")
    .replace(/composição da dívida pública/g, "mistura de papéis da dívida")
    .replace(/leve redução do peso/g, "redução leve da parcela")
    .replace(/pretende manter estável/g, "quer manter estável")
    .replace(/\s{2,}/g, " ").trim();
}
const IMPACTO_CURTO = {
  fiscal: "Dívida alta mantém o juro longo pressionado — taxa de emissão segue alta.",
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
function bigCard(rot, num, ctx1, barra, ctx2, spark, referencia) {
  const grafico = sparkHTML(spark, true);
  return `<div class="card big"><div class="rot">${esc(rot)}</div>
    <div class="num">${esc(num)}</div><div class="ctx">${esc(ctx1)}</div>
    ${grafico || barraHTML(barra)}
    <div class="ctx">${esc(ctx2)}</div>
    ${referencia ? `<div class="ref-det">${esc(referencia)}</div>` : ""}</div>`;
}
function selosNoticia(n) {
  if (Array.isArray(n.impacto_selos) && n.impacto_selos.length) return n.impacto_selos;
  const t = String(n.titulo || "").toLowerCase();
  const cat = n.categoria || "";
  const S = (classe, direcao) => ({classe, direcao});
  if (cat === "fiscal") return [S("pré", "pressiona"), S("IPCA+", "pressiona"), S("pós", "favorece")];
  if (cat === "inflacao" || cat === "juros_bc") return [S("pós", "favorece"), S("pré", "pressiona"), S("IPCA+", "mexe")];
  if (cat === "cambio_bolsa") {
    if (/dólar cai|dolar cai/.test(t)) return [S("câmbio", "pressiona"), S("bolsa", "favorece")];
    if (/dólar sobe|dolar sobe/.test(t)) return [S("câmbio", "favorece"), S("bolsa", "pressiona")];
    return [S("bolsa", "mexe"), S("câmbio", "mexe")];
  }
  if (cat === "atividade_emprego") return [S("bolsa", "mexe"), S("pré", "mexe")];
  if (cat === "credito") return [S("bolsa", "pressiona"), S("pré", "mexe")];
  if (cat === "commodities") return [S("câmbio", "mexe"), S("IPCA+", "mexe")];
  if (cat === "comercio_tarifas") return [S("câmbio", "mexe"), S("bolsa", "pressiona")];
  return [];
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
    const selos = selosNoticia(n).map((x) => {
      const seta = x.direcao === "favorece" ? "▲" : x.direcao === "pressiona" ? "▼" : "●";
      return `<span class="selo-classe ${esc(x.direcao)}" title="${esc(x.direcao)} ${esc(x.classe)}">${seta} ${esc(x.classe)}</span>`;
    }).join("");
    const data = String(n.data || "").slice(0, 5);
    return `<div class="noticia"><div class="tit">${n.url
      ? `<a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(titulo)}</a>` : esc(titulo)}</div>
      ${resumo ? `<div class="res">${esc(resumo)}</div>` : ""}
      ${selos ? `<div class="selos">${selos}</div>` : ""}
      <div class="fonte">${esc(n.fonte)}${data ? ` · ${esc(data)}` : ""}</div></div>`;
  };
  const resto = itens.slice(6);
  return `<div class="card"><h2>O que importa hoje</h2>` +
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
  [/IBC/i, "Atividade (IBC-Br)"],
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
  const sel = quer.map((q) => rows.find((r) => r.ativo === q)).filter(Boolean);
  const ref = sel[0]?.referencia ? String(sel[0].referencia).slice(0, 5) : "";
  const linhas = sel.map((r) => {
    const sem = /na semana/.test(r.semana || "") && !/indisponível/.test(r.semana)
      ? `${r.semana.replace(" na semana", "").replace(/\s*\(vs.*\)/, "")} sem.` : "";
    const extra = r.ativo === "VIX"
      ? (parseNum(r.valor) < 20 ? "medo baixo" : parseNum(r.valor) < 25 ? "medo em atenção" : "medo alto")
      : sem;
    const valor = r.ativo === "VIX" && !/pts/.test(r.valor) ? `${r.valor} pts` : r.valor;
    return `<tr><td>${esc(rotulo[r.ativo] || r.ativo)}</td><td>${esc(valor)}</td>
      <td>${esc(r.variacao_pct || "")}</td><td class="sem">${esc(extra)}</td></tr>`;
  }).join("");
  return `<div class="card"><h2>Lá fora${ref ? ` · fechamento de ${esc(ref)}` : ""}</h2>
    <table class="mundo">${linhas}</table>
    <p class="nota">Foto do último fechamento, não é tempo real.</p></div>`;
}
function gradeHTML(d) {
  const grupos = {};
  for (const t of d.indicadores || []) (grupos[t.grupo] ||= []).push(simples(t));
  if (!Object.keys(grupos).length) return "";
  return `<h2 class="secao">Os números · a barrinha mostra onde cada um está na própria história</h2>` +
    Object.entries(grupos).map(([grupo, tiles]) =>
      `<h3 class="grupo">${esc(grupo)}</h3><div class="tiles">` + tiles.map((t) =>
        `<div class="tile"><div class="t-nome">${esc(t.nome)}</div>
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
    <div class="legenda"><span>— taxa fixa (pré)</span><span>— IPCA + taxa real</span><span>- - inflação de equilíbrio</span></div>
    <p class="curva-num">Em 5 anos: pré paga <b>${fmt(v5.prefixada)}%</b> · IPCA+ paga inflação <b>+ ${fmt(v5.ipca_mais)}%</b></p>
    <details><summary>O que é isso?</summary><div class="det">É a taxa de cada prazo. Se a inflação média dos próximos 5 anos ficar acima de ${fmt(v5.breakeven)}% ao ano, o IPCA+ ganha do pré; abaixo, o pré ganha. Quem já tem o título vê o preço oscilar no extrato, mas quem fica até o vencimento recebe a taxa contratada.</div></details>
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
  return `<div class="card"><h2>Focus · o que os economistas esperam</h2>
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
      selic.spark, selic.referencia),
    ipca && bigCard("Inflação 12 meses", ipca.valor, ipca.selo, ipca.barra,
      ipca.prox ? `próximo IPCA: ${ipca.prox}` : "", ipca.spark, ipca.referencia),
    ibov && bigCard("Ibovespa", ibov.valor.replace(" pts", ""),
      diaSemana("Ibovespa", ibov.delta), ibov.barra, ibov.selo,
      ibov.spark, ibov.referencia),
    dolar && bigCard("Dólar", dolar.valorNum != null ? `R$ ${fmt(dolar.valorNum)}` : dolar.valor,
      diaSemana("Dólar PTAX venda", dolar.delta), dolar.barra,
      c.dolarSemana != null ? (c.dolarSemana < 0 ? "real mais forte na semana" : "real mais fraco na semana") : dolar.selo,
      dolar.spark, dolar.referencia),
  ].filter(Boolean).join("");
  return `<h1>${esc(frase)}${/[.!?]$/.test(frase) ? "" : "."}</h1><p class="sub">${esc(sub)}</p>
    <section class="big4">${big4}</section>
    <section class="grid2">${noticiasHTML(d)}${montadorHTML(d)}</section>
    <section class="grid2">${agendaHTML(d)}${mundoHTML(d)}</section>
    ${gradeHTML(d)}
    <section class="grid2">${curvaHTML(d)}${focusHTML(d)}</section>`;
}
function telaBrasil(d) {
  const secoes = d.brasil?.secoes || [];
  return `<h1>Brasil em números</h1><p class="sub">Cada número com sua data e fonte. Sem parágrafo.</p>` +
    secoes.map((s) => `<div class="card secao"><h2>${esc(s.titulo)}</h2><table>` +
      s.linhas.map((l) => {
        const delta = String(l.delta || "");
        let deltaCurto = delta.split("—")[0].split(";")[0].trim();
        if (deltaCurto.length > 54) deltaCurto = deltaCurto.slice(0, 54).trim() + "…";
        const valorCurto = String(l.valor || "").length > 34
          ? String(l.valor).slice(0, 34).trim() + "…" : l.valor;
        return `<tr><td>${esc(glossar(l.rotulo))}</td><td><b>${esc(valorCurto)}</b></td>
          <td class="sem">${esc(deltaCurto)}</td>
          <td class="sem">${esc(l.referencia || "")}${l.fonte ? ` · ${esc(l.fonte)}` : ""}</td></tr>`;
      }).join("") + `</table></div>`).join("");
}
function telaAlocacao(d) {
  const a = d.alocacao || {};
  const matriz = (a.matriz || []).map((m) =>
    `<tr><td>${esc(m.classe)}</td><td><span class="selo-leitura">${esc(m.leitura)}</span></td>
     <td>${esc(m.preco || "")}</td><td class="sem">${esc(m.evidencia || "")}</td></tr>`).join("");
  const retornos = (a.retornos || []).map((r) =>
    `<tr><td>${esc(r.ativo.replace(/\s*\(.*\)/, ""))}</td><td><b>${esc(r.retorno_12m)}</b></td></tr>`).join("");
  const tesouro = (a.tesouro || []).slice(0, 8).map((t) =>
    `<tr><td>${esc(t.titulo)}</td><td>${esc(t.vencimento)}</td><td><b>${esc(t.taxa)}</b></td></tr>`).join("");
  const eq = (a.cdi_equivalencia || []).map((e) =>
    `<tr><td>${esc(e.produto)}</td><td><b>${esc(e.percentual_cdi)}</b></td></tr>`).join("");
  return `<h1>Alocação</h1><p class="sub">Leitura por classe, retorno de 12 meses e taxas de hoje. Cenário, não promessa.</p>
    ${matriz ? `<div class="card secao"><h2>Como cada classe está</h2><table>
      <tr><th>Classe</th><th>Leitura</th><th>Preço</th><th>Evidência</th></tr>${matriz}</table></div>` : ""}
    <section class="grid2">
      ${retornos ? `<div class="card"><h2>Retorno em 12 meses</h2><table>${retornos}</table>
        <p class="nota">Passado, não garantia de futuro.</p></div>` : ""}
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
        <table>${eq}</table><p class="nota">Comparação líquido de imposto de renda, regra geral.</p></div>` : ""}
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
    `<tr><td>${esc(b.nome)}</td><td class="estado-${esc(b.estado)}">${esc(b.estado)}</td>
     <td>${esc(b.referencia || "")}</td><td class="sem">${esc(b.fonte || "")}</td></tr>`).join("");
  const ausencias = (d.ausencias || []).map((a) =>
    `<tr><td>${esc(a.secao)}</td><td class="sem">${esc(a.motivo)}</td></tr>`).join("");
  return `<h1>Dados &amp; Fontes</h1>
    <p class="sub">${esc(aud.ok ?? "—")}/${esc(aud.total ?? "—")} bases em dia · leitura de ${esc(aud.gerada_em || "")}. Snapshot datado, sem tempo real.</p>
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
  const itens = (DADOS.ticker || []).slice(0, 10).map((t) =>
    `<span>${esc(t.rotulo)}<b>${esc(t.valor)}</b></span>`).join("");
  $("#ticker").innerHTML = itens
    ? `<div class="ticker-track">${itens}${itens}</div>` : "";
  $("#rodape").textContent =
    "Fontes: Banco Central, IBGE, B3, ANBIMA, Tesouro Nacional, FGV e imprensa pública · " +
    "cada número com sua data de referência · informativo, sem recomendação de investimento.";
  render();
}
window.addEventListener("hashchange", render);
iniciar();
