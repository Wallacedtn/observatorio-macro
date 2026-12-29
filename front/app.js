"use strict";
/* Observatório Macro — protótipo simples aprovado pelo Wallace (20/12/2026).
   Número grande, selo curto, barrinha histórica, pouco texto.
   Ausência simplesmente não aparece. Sem tooltip.
   Montador de mensagem: objetivo + tipo + produto digitado + nome,
   gerando ao vivo com os números do dia. */
const $ = (s, el) => (el || document).querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g,
  (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
/* bp -> p.p. com número pt-BR inteiro: a regex antiga casava só a
   parte depois da vírgula decimal ("19,38 bp" virava "19,0,38 p.p."
   no ticker, 21/12). Sinal fica fora do casamento e é preservado. */
const semBp = (t) => String(t || "").replace(
  /(\d{1,3}(?:\.\d{3})*(?:,\d+)?)\s*bp/g,
  (_, n) => (Number(n.replace(/\./g, "").replace(",", ".")) / 100)
    .toFixed(2).replace(".", ",") + " p.p.");
/* Ponta de faixa vinda do contexto: o ponto final da frase é o
   terminador da regex e comia o ponto de "14,99% a.a."/"0,19 p.p.". */
/* Sinal antes da moeda (formato brasileiro): JSON antigo trazia
   "R$ -35,9 bi"/"R$ -260,1 bi"; na face é "-R$ 35,9 bi". */
const moedaSinal = (t) => String(t ?? "")
  .replace(/\b(R\$|US\$)\s*-\s*/g, "-$1 ");
const faixaPonta = (s) => {
  const x = moedaSinal(semBp(s)).trim();
  return /(?:^|\s)(a\.a|p\.p)$/.test(x) ? x + "." : x;
};
const parseNum = (t) => {
  if (t == null) return null;
  if (typeof t === "number") return Number.isFinite(t) ? t : null;
  /* Robusto a schema variado: sinal unicode (−), milhar com ponto ou
     espaço ("118.034", "118 034"), decimal com vírgula ou ponto
     ("5,4 p.p.", "5,4 p,p,", "5.4"), sinal solto ("+ 5,4"). */
  const txt = String(t).replace(/[−–]/g, "-");
  const m = txt.match(/[-+]?\s*(?:R\$|US\$)?\s*\d{1,3}(?:[.\s]\d{3})+(?:,\d+)?|[-+]?\s*(?:R\$|US\$)?\s*\d+(?:,\d+)?|[-+]?\s*(?:R\$|US\$)?\s*\d+\.\d+/);
  if (!m) return null;
  let bruto = m[0].replace(/R\$|US\$/g, "").replace(/\s/g, "");
  if (/,\d+$/.test(bruto)) bruto = bruto.replace(/\./g, "").replace(",", ".");
  else if (/^[-+]?\d{1,3}(\.\d{3})+$/.test(bruto)) bruto = bruto.replace(/\./g, "");
  const v = Number(bruto);
  return Number.isFinite(v) ? v : null;
};
/* Extrai número antes de "p.p."/"p,p,"/"pp" em texto livre. */
const numPP = (txt) => {
  const m = String(txt || "").match(/([-+]?[\d.,]+)\s*p[.,]?p[.,]?/i);
  return m ? parseNum(m[1]) : null;
};
const fmt = (v, d = 2) => v == null ? "—" :
  v.toLocaleString("pt-BR", {minimumFractionDigits: d, maximumFractionDigits: d});

/* ---------- calendário de pregão + agenda efetiva (23/12) ----------
   Contrato novo: dados.calendario.hoje {data, br, br_nome, eua,
   eua_nome, proximo_pregao_br, proximo_pregao_eua} e .proximos[].
   br/eua podem vir booleanos ou texto ("feriado"/"pregão"): os dois
   formatos são lidos. JSON velho sem calendario degrada sem inventar
   feriado. Agenda efetiva deriva "divulgado" de data+hora contra o
   relógio de Brasília quando o campo não veio — sem inventar
   resultado: divulgado derivado não ganha número nenhum. */
let SELIC_EDICAO = null;
const selicDe = (d) => parseNum(((d && d.indicadores) || [])
  .find((t) => t.nome === "Meta Selic")?.valor);
/* "Taxa que só existe porque o juro está alto" só com Selic >= 10%:
   abaixo disso (ou sem Selic na edição) a frase vira condicional. */
function suavizarTaxaAlta(txt, selic) {
  const v = selic === undefined ? SELIC_EDICAO : selic;
  if (v != null && v >= 10) return String(txt ?? "");
  return String(txt ?? "")
    .replace(/taxa alta que só existe porque o juro está alto/g,
      "taxa travada na entrada, que pode não se repetir se o juro cair")
    .replace(/taxa que só existe porque o juro está alto/g,
      "taxa travada na entrada, que pode não se repetir se o juro cair")
    .replace(/a que só existe porque o juro está alto/g,
      "a travada na entrada, que pode não se repetir se o juro cair")
    .replace(/Taxa nesse nível só existe porque o juro está alto/g,
      "Taxa travada na entrada, que pode não se repetir se o juro cair");
}
const diaSPde = (ms) => new Intl.DateTimeFormat("en-CA",
  {timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit",
   day: "2-digit"}).format(new Date(ms));
const dataISOde = (t) => {
  const x = String(t || "").trim();
  let m = x.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (m) return `${m[1]}-${m[2]}-${m[3]}`;
  m = x.match(/^(\d{2})\/(\d{2})\/(\d{4})/);
  return m ? `${m[3]}-${m[2]}-${m[1]}` : null;
};
const dataBRdeISO = (iso) => iso
  ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : "";
function semPregaoDe(valor, nome) {
  if (valor === false) return true;
  if (valor === true) return false;
  const t = `${valor ?? ""} ${nome ?? ""}`.toLowerCase();
  if (/feriado|sem preg|fechad|recesso/.test(t)) return true;
  if (/preg[aã]o|abert|[uú]til/.test(t)) return false;
  return null; // desconhecido: não afirma nada
}
/* Nome do feriado sem redundância (auditoria visual 24/12): o
   calendário traz "Véspera de Natal (sem sessão)" e a frase já diz
   "sem pregão" — parêntese dentro de parêntese, fato duas vezes. */
function nomeFeriadoLimpo(nome) {
  return String(nome || "").replace(/\s*\(sem sessão\)\s*/i, "").trim();
}
function calendarioHoje(d) {
  const h = d && d.calendario && d.calendario.hoje;
  if (!h) return null;
  const iso = dataISOde(h.data);
  if (iso && iso !== diaSPde(Date.now())) return null; // calendário de outro dia não vira feriado de hoje
  return {...h, _iso: iso,
    _semBR: semPregaoDe(h.br, h.br_nome),
    _semEUA: semPregaoDe(h.eua, h.eua_nome)};
}
function agendaEventoMs(e) {
  const iso = dataISOde(e && e.data);
  if (!iso) return null;
  const h = String((e && e.hora) || "").match(/^(\d{1,2}):(\d{2})/);
  if (!h) return null;
  return Date.parse(`${iso}T${h[1].padStart(2, "0")}:${h[2]}:00-03:00`);
}
function agendaEfetiva(d) {
  const hojeISO = diaSPde(Date.now());
  const hojeMs = Date.parse(`${hojeISO}T12:00:00Z`);
  return ((d && d.agenda) || []).map((e) => {
    const iso = dataISOde(e.data);
    const dias = iso
      ? Math.round((Date.parse(`${iso}T12:00:00Z`) - hojeMs) / 86400000)
      : e.dias;
    if (e.divulgado != null) return {...e, dias};
    const ms = agendaEventoMs(e);
    const divulgado = ms != null ? Date.now() >= ms
      : iso ? iso < hojeISO : false;
    return {...e, dias, divulgado, _divulgadoDerivado: divulgado};
  });
}
/* leitura_pos é só consequência: prefixo de surpresa ("acima do
   esperado, ...") repete o resultado da coluna/manchete e sai. */
const leituraPosLimpa = (t) => String(t || "")
  .replace(/^(em linha com o esperado|inflação (acima|abaixo) do esperado|veio (acima|abaixo) do esperado|acima do esperado|abaixo do esperado|dentro do esperado)[,;:\-—]*\s*/i, "")
  .trim();

/* ---------- camada simples: usa campos novos, deriva dos antigos ---------- */
const NOME_CURTO = {
  "Meta Selic": "Selic", "Breakeven 5a (Fisher)": "Inflação que o mercado espera (5 anos)",
  "PTAX venda": "Dólar", "ANBIMA 10a": "Juro longo Brasil 10a",
  "Diferencial BR–EUA 10a": "Diferença de juro BR–EUA", "UST 10a": "Juro EUA 10a",
  "IBC-Br mensal": "Atividade mensal", "Indústria PIM m/m": "Indústria",
  "Serviços PMS m/m": "Serviços", "Varejo PMC m/m": "Varejo",
  "Desemprego PNAD": "Desemprego", "Primário 12m gov. central": "Contas do governo 12m",
  "Balança comercial mês": "Balança comercial", "Juros às famílias": "Juros às famílias",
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
  if (tile.nome === "Ibovespa") {
    const mi = String(tile.leitura || "").match(/([\d,]+)% (abaixo|acima) da máxima de 5 anos \(([\d.]+) em (\d{2}\/\d{2})\/\d{4}\)/);
    if (mi) return `${mi[2] === "abaixo" ? "-" : "+"}${mi[1]}% da máxima 5a ${mi[3]} (${mi[4]})`;
  }
  if (tile.selo && !genericos.includes(tile.selo)) return tile.selo;
  if (valor == null) return "";
  const n = tile.nome, d = parseNum(tile.delta);
  const sinalDelta = String(tile.delta || "").trim().startsWith("-") && d != null ? -Math.abs(d) : d;
  if (n === "IPCA 12 meses") return valor > 4.5 ? "acima do teto (4,50%)" : valor >= 3 ? "acima do centro (3,00%), dentro da faixa" : valor >= 1.5 ? "abaixo do centro (3,00%), dentro da faixa" : "abaixo do piso (1,50%)";
  if (n === "IPCA do mês") return valor > 0.37 ? "acima do ritmo do teto" : valor <= 0.25 ? "ritmo da meta" : "inflação do mês";
  if (n === "IPCA-15 do mês") return "prévia da inflação";
  if (n === "Meta Selic") {
    const m = String(tile.leitura || "").match(/sem mudança desde \d{2}\/(\d{2})\/(\d{4})/);
    const meses = ["jan","fev","mar","abr","mai","jun","jul","ago","set","out","nov","dez"];
    return m ? `parada desde ${meses[Number(m[1]) - 1]}/${m[2]}` : "taxa básica";
  }
  if (n === "CDI 12 meses") return "pós-fixado em 12 meses";
  if (n.startsWith("Breakeven")) return valor > 4.5 ? "acima do teto (4,50%)" : valor >= 3 ? "acima do centro (3,00%), dentro da faixa" : valor >= 1.5 ? "abaixo do centro (3,00%), dentro da faixa" : "abaixo do piso (1,50%)";
  if (n === "PTAX venda") return !sinalDelta ? "dólar oficial" : sinalDelta < 0 ? "dólar mais barato" : "dólar mais caro";
  if (n === "Ibovespa") {
    const m = String(tile.leitura || "").match(/([\d,]+)% (abaixo|acima) da máxima de 5 anos \(([\d.]+) em (\d{2}\/\d{2})\/\d{4}\)/);
    return m ? `${m[2] === "abaixo" ? "-" : "+"}${m[1]}% da máxima 5a ${m[3]} (${m[4]})` : "bolsa brasileira";
  }
  if (n === "ANBIMA 10a") return barra >= 85 && barra != null ? "perto do topo da faixa" : barra <= 15 && barra != null ? "perto do fundo da faixa" : "juro de 10 anos";
  if (n.startsWith("Diferencial")) return barra <= 15 && barra != null ? "perto do mínimo recente" : barra >= 85 ? "perto do máximo recente" : "prêmio pelo risco Brasil";
  if (n === "UST 10a") return barra >= 85 && barra != null ? "perto do topo da faixa" : barra <= 15 && barra != null ? "perto do fundo da faixa" : "juro americano";
  if (n === "VIX") return valor < 20 ? "medo baixo (<20)" : valor < 30 ? "atenção (20–30)" : valor < 40 ? "medo alto (30–40)" : "medo extremo (>40)";
  if (n === "Desemprego PNAD") return barra <= 15 && barra != null ? "perto do mínimo da janela" : barra >= 85 ? "desemprego alto" : "mercado de trabalho";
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
let GAP_CURVA_DATA = null; // pregão anterior da curva (JSON da edição)
function gapDeclarado(tile) {
  /* Anterior de meses atrás não é pregão anterior (curva 08/09 ->
     18/12, Wallace 21/12 22:01): tile diário (referência dd/mm/aaaa)
     cujo delta_rotulo declara anterior a mais de 10 dias da
     referência tem buraco na base — delta de pregão suprimido e
     gráfico sem caminho inventado, em qualquer tile, não só curva. */
  const r = String(tile.referencia || "").match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  if (!r) return null;
  const ref = Date.UTC(+r[3], +r[2] - 1, +r[1]);
  const datas = [String(tile.delta_rotulo || "").match(/(\d{2})\/(\d{2})\/(\d{4})/)];
  if (GAP_CURVA_DATA && /ANBIMA|Breakeven|Diferencial/.test(tile.nome || ""))
    datas.push(GAP_CURVA_DATA.match(/(\d{2})\/(\d{2})\/(\d{4})/));
  for (const m of datas) {
    if (!m) continue;
    const dias = (ref - Date.UTC(+m[3], +m[2] - 1, +m[1])) / 86400000;
    if (dias > 10) return `${m[1]}/${m[2]}/${m[3]}`;
  }
  return null;
}
function caminhoDe(tile) {
  if (gapDeclarado(tile)) return {pontos: [], rotulo: ""};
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

/* Grade de tiles (Wallace 21/12 21:51): posição na faixa na face,
   "vs anterior" com a data do anterior, consequência prática na
   face, ref. curta na linha do delta (sem linha repetida) e, sem
   caminho de gráfico honesto, barrinha de posição na faixa com
   escala — nunca reta inventada nem tile sem visual. */
const MESES_CURTO = ["jan","fev","mar","abr","mai","jun","jul","ago","set","out","nov","dez"];
function dataCurta(t) {
  const x = String(t || "").trim();
  let m = x.match(/^(\d{2})\/(\d{2})\/\d{4}$/);
  if (m) return `${m[1]}/${m[2]}`;
  m = x.match(/^(\d{2})\/(\d{4})$/);
  if (m) return `${MESES_CURTO[Number(m[1]) - 1]}/${m[2].slice(2)}`;
  m = x.match(/^([a-zç]{3})-[a-zç]{3}-([a-zç]{3}) (\d{4})$/);
  if (m) return `${m[1]}–${m[2]}/${m[3].slice(2)}`;
  return x;
}
function rotuloAnterior(tile) {
  let r = String(tile.delta_rotulo || "").trim().replace(/^vs\s+/i, "");
  if (!r) return "";
  r = r.replace(/^curva anterior \((\d{2}\/\d{2})\/\d{4}\)$/, "$1")
       .replace(/^12 meses até (\d{2})\/(\d{4})$/,
         (_, mm, aa) => `12m até ${MESES_CURTO[Number(mm) - 1]}/${aa.slice(2)}`)
       .replace(/^(\d{2})\/(\d{2})\/\d{4}$/, "$1/$2")
       .replace(/^(\d{2})\/(\d{4})$/,
         (_, mm, aa) => `${MESES_CURTO[Number(mm) - 1]}/${aa.slice(2)}`)
       .replace(/^observação anterior na base$/, "leitura anterior")
       .replace(/^acumulado de 12 meses até .*$/, "");
  return r;
}
function posicaoFaixa(barra) {
  if (barra == null) return "";
  if (barra <= 2) return "no piso da faixa";
  if (barra <= 20) return "perto do fundo da faixa";
  if (barra < 40) return "na parte baixa da faixa";
  if (barra <= 60) return "no meio da faixa";
  if (barra < 80) return "na parte alta da faixa";
  if (barra < 98) return "perto do topo da faixa";
  return "no topo da faixa";
}
/* Posição do valor DENTRO da faixa mín–máx exibida ao lado da frase.
   A palavra vinha do percentil (tempo no nível) e brigava com a
   faixa impressa: Selic "no meio" numa faixa 10,50–15,00 com valor
   13,75 (posição 72%); Ibovespa "perto do topo" de 96 mil–209 mil
   com 165.945 (62%). Percentil continua valendo onde não há faixa. */
function posicaoNaFaixa(tile, valor) {
  if (valor == null) return null;
  const m = String(tile?.contexto || "").match(/faixa de (.+?) a (.+?)(?:;|\.(?:\s|$))/);
  if (!m) return null;
  const num = (x) => {
    const v = parseNum(String(x).replace(/^-US\$/, "-").replace(/^-R\$/, "-"));
    return v == null ? null : /bp/.test(x) ? v / 100 : v;
  };
  const lo = num(m[1]), hi = num(m[2]);
  const v = /bp/.test(String(tile.valor || "")) ? valor / 100 : valor;
  if (lo == null || hi == null || !(hi > lo)) return null;
  return Math.max(0, Math.min(100, Math.round((v - lo) / (hi - lo) * 100)));
}
function faixaCurta(a, b) {
  /* Unidade repetida fora: "13,28% a.a.–14,99% a.a." vira
     "13,28–14,99% a.a."; "-R$ 260,1 bi a R$ 111,2 bi" idem. */
  let x = faixaPonta(a), y = faixaPonta(b);
  const un = y.match(/(% a\.a\.|% do PIB|%|p\.p\.|bi|pts)$/);
  if (un && x.endsWith(un[1])) x = x.slice(0, -un[1].length).trim();
  if (/^-?R\$/.test(x) && /^-?R\$/.test(y)) y = y.replace(/^-?R\$\s*/, "");
  if (/^-?US\$/.test(x) && /^-?US\$/.test(y)) y = y.replace(/^-?US\$\s*/, "");
  return `${x}–${y}`;
}
function consequenciaTile(tile, valor, barra) {
  const n = tile.nome;
  const d0 = parseNum(tile.delta_curto ?? tile.delta);
  const d = d0 == null ? null
    : String(tile.delta_curto ?? tile.delta).trim().startsWith("-") ? -Math.abs(d0) : Math.abs(d0);
  if (n === "IPCA 12 meses") return valor > 4.5
    ? "acima do teto: segura o corte da Selic"
    : valor < 1.5 ? "abaixo do piso da meta: abre espaço pro corte da Selic"
    : "dentro da faixa da meta: abre espaço pro corte da Selic";
  if (n === "IPCA do mês") return "entra nos 12 meses e na correção do IPCA+";
  if (n === "IPCA-15 do mês") return "antecipa o IPCA cheio do mês";
  if (n === "Meta Selic") return "pós-fixado rende perto dela";
  if (n === "CDI 12 meses") {
    const m = String(tile.leitura || "").match(/([\d,]+)% acima da inflação/);
    return m ? `ganho real de ${m[1]}% sobre o IPCA` : "régua de quem ficou no pós";
  }
  if (n.startsWith("Breakeven")) return `pré ganha se a inflação média ficar abaixo de ${fmt(valor)}%`;
  if (n === "PTAX venda") return d == null || d === 0
    ? "câmbio estável no dia: importado e viagem sem alívio novo"
    : d < 0 ? "dólar mais barato alivia importado e viagem"
    : "dólar mais caro encarece importado e viagem";
  if (n === "Ibovespa") {
    const m = String(tile.leitura || "").match(/([\d,]+)% (abaixo|acima) da máxima de 5 anos/);
    return m && m[2] === "acima"
      ? "bolsa acima da máxima de 5 anos: pós segue competindo sem risco de bolsa"
      : "bolsa abaixo da máxima de 5 anos: pós segue competindo forte";
  }
  if (n === "ANBIMA 10a") return valor >= 10
    ? "taxa longa alta; se o ciclo virar, quem travou ganha na marcação"
    : "taxa longa fora do topo da faixa; travar prazo rende menos que no pico";
  if (n.startsWith("Diferencial")) return barra != null && barra <= 20
    ? "menor prêmio recente sobre os EUA: ajuda dólar e juro longo"
    : "prêmio maior pressiona dólar e juro longo";
  if (n === "UST 10a") return valor >= 4.5
    ? "juro dos EUA alto puxa o dólar e segura o juro longo aqui"
    : "juro dos EUA fora do topo: menos pressão sobre dólar e juro longo aqui";
  if (n === "VIX") return valor < 20 ? "medo baixo: ambiente calmo pra risco"
    : valor < 30 ? "atenção: risco pede cautela" : "medo alto: dólar e cautela sobem";
  if (n === "Desemprego PNAD") return barra != null && barra <= 40
    ? "trabalho apertado sustenta consumo e inflação de serviços"
    : "desemprego mais alto alivia a inflação de serviços e pesa no consumo";
  if (n === "Dívida bruta") return d != null && d < 0
    ? "dívida cedendo no mês tira pressão do juro longo"
    : "investidor exige juro maior no prazo longo";
  if (n.startsWith("Primário")) return valor < 0
    ? "conta não fecha antes dos juros: dívida sobe" : "conta fecha antes dos juros: ajuda a dívida";
  if (n.startsWith("Balança")) return valor >= 0
    ? "traz dólar e ajuda a segurar o câmbio" : "tira dólar e pressiona o câmbio";
  if (n === "Inadimplência total") return d != null && d > 0
    ? "crédito deteriorando: critério com emissor privado" : "atraso cedendo: crédito respirando";
  if (n.startsWith("Juros às famílias")) return "crédito caro compete com o consumo das famílias";
  if (n === "Crédito / PIB") return d != null && Math.abs(d) <= 0.05
    ? "praticamente parado no mês" : d > 0 ? "crédito crescendo mais que a economia"
    : "crédito encolhendo em relação à economia";
  /* Cada vizinho com a própria consequência: a mesma frase em
     atividade e varejo era redundância, e +0,1% não é "crescendo". */
  const ativ = {
    "IBC-Br mensal": ["atividade quase parada", "sinal antecedente do ritmo da economia",
                      "atividade fraca antecipa lucro e emprego menores"],
    "PIB t/t": ["economia quase parada", "crescimento sustenta lucro e emprego",
                "economia encolhendo pesa em lucro e emprego"],
    "Indústria PIM m/m": ["indústria quase parada", "produção subindo sustenta emprego industrial",
                          "indústria caindo pesa em emprego e investimento"],
    "Serviços PMS m/m": ["serviços quase parados", "serviços fortes seguram a inflação de serviços",
                         "serviços fracos aliviam a inflação de serviços"],
    "Varejo PMC m/m": ["varejo quase parado", "consumo forte sustenta receita do comércio",
                       "varejo fraco mostra o consumo das famílias cedendo"],
  }[n];
  if (ativ) {
    if (Math.abs(valor) < 0.2) return `${ativ[0]} no período: sem empurrão novo`;
    return valor > 0 ? ativ[1] : ativ[2];
  }
  return "";
}

function faixaJanelaTxt(tile) {
  /* Janela da faixa em duração, mesma régua em todo tile (alvo 5
     anos): "faixa de 5 anos" ou "faixa de 12 meses".
     "desde jan/26" obrigava o leitor a fazer a conta e escondia que
     as janelas diferem porque a base é curta. Exportador novo já
     declara "janela de ..."; JSON antigo deriva de desde+referência. */
  const ctx = String(tile.contexto || "");
  const j = ctx.match(/janela de (\d+ (?:anos|meses)(?: \(base curta\))?)/);
  if (j) return `janela de ${j[1].replace(" (base curta)", "")}`;
  const desdeM = ctx.match(/desde ([a-zç]{3})\/(\d{4})/);
  if (!desdeM) return "";
  const ini = MESES_CURTO.indexOf(desdeM[1]) + Number(desdeM[2]) * 12;
  let fim = null;
  const r = String(tile.referencia || "");
  let m = r.match(/^\d{2}\/(\d{2})\/(\d{4})$/);
  if (m) fim = Number(m[1]) - 1 + Number(m[2]) * 12;
  else if ((m = r.match(/^(\d{2})\/(\d{4})$/))) fim = Number(m[1]) - 1 + Number(m[2]) * 12;
  else if ((m = r.match(/([a-zç]{3}) (\d{4})$/))) fim = MESES_CURTO.indexOf(m[1]) + Number(m[2]) * 12;
  if (fim == null || fim < ini) return "";
  const meses = Math.max(1, fim - ini + 1);
  if (meses >= 54) return "janela de 5 anos";
  if (meses >= 24) return `janela de ${Math.floor(meses / 12)} anos`;
  return `janela de ${meses} ${meses === 1 ? "mês" : "meses"}`;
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
  let valorCurto = moedaSinal(tile.valor_curto || tile.valor || "—");
  if (/^\d[\d.,]*\s*bp$/.test(String(valorCurto).trim()))
    valorCurto = fmt(parseNum(valorCurto) / 100) + " p.p."; // bp é jargão na face
  if (typeof delta === "string")
    delta = delta.replace(/([+-]?[\d.,]+)\s*bp/g, (m, n) =>
      (String(n).startsWith("-") ? "-" : String(n).startsWith("+") ? "+" : "") +
      fmt(Math.abs(parseNum(n)) / 100) + " p.p.");
  if ((tile.nome === "VIX" || tile.nome === "Ibovespa") && valor != null && !/pts/.test(valorCurto)) valorCurto += " pts";
  const gapData = gapDeclarado(tile);
  if (gapData && delta && /^[+-]/.test(String(delta).trim()))
    delta = "sem pregão anterior na base";
  let referencia = String(tile.referencia_detalhe || "")
    .replace(/p,p,/g, "p.p.").replace(/a,a,/g, "a.a.");
  if (!referencia && tile.nome === "IPCA 12 meses") referencia = "meta 3,00% · faixa 1,50–4,50%";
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
  if (tile.nome === "IPCA 12 meses") refEsp = "meta 3,00% · faixa 1,50–4,50%";
  else if (tile.nome.startsWith("Breakeven")) {
    /* Mesmo padrão dos outros tiles: posição na faixa + janela real
       da base, além da meta — só "meta · teto" deixava a barrinha
       sem frase de faixa/janela (21/12). */
    const pos = posicaoFaixa(posicaoNaFaixa(tile, valor) ?? barra), janela = faixaJanelaTxt(tile);
    refEsp = `meta 3,00% · faixa 1,50–4,50%${pos ? ` · ${pos}` : ""}` +
      `${janela ? ` · ${janela}` : ""}`;
  }
  else if (tile.nome === "VIX") refEsp = "abaixo de 20 calmo · 20–30 atenção · acima de 30 medo";
  else if (faixaM) {
    const desde = faixaJanelaTxt(tile);
    const pos = posicaoFaixa(posicaoNaFaixa(tile, valor) ?? barra);
    /* Sem caminho de gráfico, a barrinha mostra a escala min–max;
       a linha de referência diz só a posição. Com gráfico, a
       faixa curta entra na mesma linha. */
    refEsp = caminhoDe(tile).pontos.length >= 2 || tile.escada
      ? `${pos ? pos + " · " : ""}faixa ${faixaCurta(faixaM[1], faixaM[2])}${desde ? " · " + desde : ""}`
      : `${pos || "faixa histórica"}${desde ? " · " + desde : ""}`;
  }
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
          referencia, refData: tile.referencia || "", selo: seloDe(tile, valor, barra), grupo: tile.grupo,
          deltaRotulo: rotuloAnterior(tile),
          posicao: posicaoFaixa(posicaoNaFaixa(tile, valor) ?? barra),
          posFaixa: posicaoNaFaixa(tile, valor),
          faixaJanela: faixaJanelaTxt(tile),
          faixaMin: faixaM ? faixaPonta(faixaM[1]) : "",
          faixaMax: faixaM ? faixaPonta(faixaM[2]) : "",
          consequencia: consequenciaTile(tile, valor, barra)};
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
  const difSpark = v[v.length - 1] - v[0];
  const cor = difSpark > 0 ? "#4ade80" : difSpark < 0 ? "#f87171" : "#c3cede";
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
  const cor = "#c3cede"; /* escada é trajetória de decisão, não direção de mercado: verde/vermelho confundia (subiu no ciclo, vem caindo do pico) */
  const pontos = dg.slice(1, -1).map((d) =>
    `<circle cx="${X(d[0])}" cy="${Y(d[1])}" r="2.2" fill="${cor}"/>`).join("");
  const [lx, ly] = pts.split(" ").pop().split(",");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none" aria-hidden="true">
    <polyline fill="none" stroke="${cor}" stroke-width="2" points="${pts}"/>${pontos}
    <circle cx="${lx}" cy="${ly}" r="3" fill="${cor}"/></svg>`;
}
function escadaRotulo(escada, curto) {
  const dg = (escada && escada.degraus) || [];
  if (dg.length < 3) return "";
  const dif = dg[dg.length - 1][1] - dg[0][1];
  const meses = escada.meses || 24;
  /* Selic: janela é o ciclo inteiro desde a mínima, rotulada
     pelo exportador — "últimos 24 meses" cortava a mínima. No
     big4 a faixa histórica já mostra a mínima (10,50%): repetir
     valor e data no rótulo era o fato duas vezes, fica "ciclo". */
  const janela = escada.rotulo
    ? (curto ? `escada de decisões desde a mínima de ${fmt(dg[0][1])}%`
             : `escada de decisões · ${escada.rotulo}`)
    : `escada de decisões, últimos ${meses} ${meses === 1 ? "mês" : "meses"}`;
  if (!dif) return `${janela} · sem variação líquida`;
  const seta = dif > 0 ? "▲" : "▼";
  const pico = dg.reduce((a, d) => d[1] > a[1] ? d : a, dg[0]);
  const atual = dg[dg.length - 1][1];
  const doPico = atual < pico[1]
    ? ` · pico ${fmt(pico[1])}% em ${pico[0].slice(5, 7)}/${pico[0].slice(2, 4)}, ▼ -${fmt(pico[1] - atual)} p.p. desde então` : "";
  return `${janela} · ${seta} ${dif > 0 ? "+" : "-"}${fmt(Math.abs(dif))} p.p. na janela${doPico}`;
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
    "Meta de 3,00% ao ano, faixa de 1,50% (piso) a 4,50% (teto): bem acima do teto, o mercado não acredita que a inflação volta pra meta tão cedo; abaixo do piso, espera inflação fraca demais.",
    "Se a inflação média de 5 anos ficar abaixo desse número, o pré ganha do IPCA+; acima, o IPCA+ ganha. É a conta pra escolher entre os dois."],
  "PTAX venda": ["Cotação oficial do dólar apurada pelo Banco Central a cada pregão.",
    "Julga-se pela faixa de 12 meses e pelo movimento da semana, não pelo nível sozinho.",
    "Dólar subindo encarece importado e viagem e infla o retorno em reais de ativo lá fora; caindo, o contrário."],
  "Ibovespa": ["Índice das ações mais negociadas da B3, em pontos, sem contar dividendos.",
    "Nível sozinho não diz se está caro: compare com a máxima de 5 anos e com o movimento da semana.",
    "Bolsa subindo com juro alto costuma vir de lucro ou fluxo estrangeiro; caindo, o pós-fixado fica ainda mais atraente na comparação."],
  "ANBIMA 10a": ["Taxa que o mercado cobra pra emprestar ao governo por 10 anos em taxa fixa (curva ANBIMA).",
    "Julga-se pela faixa histórica ao lado: perto do topo, é juro longo alto pra história recente.",
    "Se o governo parece menos capaz de pagar, ou a inflação esperada sobe, o investidor exige taxa maior pra emprestar por 10 anos. Taxa maior hoje significa preço menor na marcação pra quem já comprou título longo antes. Quem entra agora pega a taxa que só existe porque o juro está alto e realiza quando o ciclo virar."],
  "Diferencial BR–EUA 10a": ["Diferença entre o juro de 10 anos do Brasil e o dos EUA (100 bp = 1 ponto percentual). Não é EMBI+ nem CDS.",
    "É quanto a mais o Brasil paga de juro que os EUA pra atrair o mesmo investidor. Perto do mínimo recente, o investidor aceita menos a mais; subindo, ele exige mais pra ficar.",
    "Quando essa diferença aumenta, o investidor de fora vende real pra ir pro dólar e o juro longo daqui sobe: quem já tem título longo vê o preço cair no extrato. Caindo, o caminho inverso."],
  "UST 10a": ["Taxa do título de 10 anos do governo americano: o custo do dinheiro no mundo.",
    "Julga-se pela faixa histórica ao lado: perto do topo, é juro americano alto.",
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
    "Julga-se pela própria história: perto do mínimo da janela é mercado de trabalho apertado; perto do topo da faixa, folgado. Não há um nível oficial de desemprego “certo”.",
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
    "Bem acima da Selic por risco e prazo. Julga-se pela faixa histórica ao lado: perto do topo, o crédito está no mais caro da história recente.",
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
  /* Mesma régua do card: posição dentro da faixa impressa. O
     percentil (t.barra) dizia "no meio"/"perto do fundo" brigando
     com a faixa ao lado e com o card (Selic 72% da faixa, Serviços
     51%): box e card agora falam a mesma posição. */
  const posFaixa = posicaoNaFaixa(t, parseNum(t.valor)) ?? t.barra;
  const onde = posFaixa == null ? "" : posFaixa >= 99 ? " — é a maior leitura dessa faixa"
    : posFaixa <= 1 ? " — é a menor leitura dessa faixa"
    : ` — ${posicaoFaixa(posFaixa).replace(/ da faixa$/, " dessa faixa")}`;
  const janela = faixaJanelaTxt({contexto: ctx, referencia: t.refData});
  return `Pra julgar: faixa de ${faixaPonta(m[1])} a ${faixaPonta(m[2])}${janela ? ` (${janela})` : desde ? ` desde ${desde[1]}` : ""}${onde}.`;
}
function explicaTile(t, metodo) {
  const e = EXPLICA[t.nomeOriginal];
  if (!e) return "";
  const faixa = faixaJulgamento(t);
  return `<details class="conceito explica"><summary><span class="palavra">${esc(t.nome)}</span> <span class="info-i" title="o que é, como julgar e o que muda">i</span></summary>
    <div class="det"><b>${esc(t.nome)} · ${esc(t.valor)}</b><br>${esc(suavizarTaxaAlta(e[0]))}<br>${esc(suavizarTaxaAlta(e[1]))}${faixa ? `<br>${esc(faixa)}` : ""}${metodo ? `<br>${esc(metodo)}` : ""}<br><b>E daí:</b> ${esc(suavizarTaxaAlta(e[2]))}</div></details>`;
}
function explicaTexto(rotulo, titulo, linhas) {
  return `<details class="conceito explica"><summary><span class="palavra">${esc(rotulo)}</span> <span class="info-i" title="o que é, como julgar e o que muda">i</span></summary>
    <div class="det"><b>${esc(titulo)}</b><br>${linhas.map((l) => esc(suavizarTaxaAlta(l))).join("<br>")}</div></details>`;
}

/* ---------- glossário mínimo p/ JSON antigo ---------- */
function glossar(t) {
  return moedaSinal(String(t || ""))
    .replace(/inflação de equilíbrio( da curva)?( \(breakeven\))?/gi, "inflação que o mercado espera")
    .replace(/\bbreakeven\b/gi, "inflação que o mercado espera")
    .replace(/\bPAF\b/g, "plano de financiamento da dívida do Tesouro")
    .replace(/\bBC\b(?=\s+(reduz|eleva|mantém|corta|decide|anuncia))/g, "Banco Central")
    .replace(/papéis corrigidos pela Taxa Selic/g, "papéis atrelados à Selic")
    .replace(/composição da dívida pública/g, "mistura de papéis da dívida")
    .replace(/leve redução do peso/g, "redução leve da parcela")
    .replace(/pretende manter estável/g, "quer manter estável")
    .replace(/para o inflação/g, "para a inflação")
    .replace(/com o inflação/g, "com a inflação")
    .replace(/do inflação/g, "da inflação")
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
  // Resumo que repete o título não acrescenta: sai (23/12/2026).
  const norm = (t) => String(t || "").toLowerCase().normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9 ]/g, " ")
    .replace(/\s+/g, " ").trim();
  const tit = norm(n.titulo), res = norm(r);
  if (tit && res && (res.startsWith(tit.slice(0, 60))
      || tit.startsWith(res.slice(0, 60)))) return "";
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
const TIPOS = [["", "Sem tipo"], ["pos", "Pós-fixado"], ["pre", "Pré-fixado"], ["inflacao", "Inflação (IPCA+)"], ["credito", "Crédito privado"], ["isento", "Isento (LCI/LCA)"]];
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
          ipcaFocusAno: (Number(String(d.gerado_em || "").slice(0, 4)) || new Date().getFullYear()) + 1,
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
  if (montador.tipo === "pos") return "um título pós-fixado";
  if (montador.tipo === "pre") return "um título pré-fixado";
  if (montador.tipo === "inflacao") return "um título IPCA+";
  if (montador.tipo === "credito") return "um título de crédito privado";
  if (montador.tipo === "isento") return "um título isento de imposto de renda";
  /* Genérico inteligente por objetivo: abrange as opções sem
     prometer produto que o assessor não tem. Específico, só digitado. */
  return {
    captacao: "uma operação de renda fixa",
    saldo_parado: "um título de renda fixa",
    realocacao: "uma alternativa de renda fixa",
    dinheiro_novo: "um título de renda fixa",
    liquidez_vencendo: "uma operação de renda fixa",
    retencao: "um título de renda fixa",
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
  if (/\b(cri|cra)\b|deb[êe]nture/.test(t)) return "credito";
  if (/\b(lci|lca)\b/.test(t)) return "isento";
  if (/ipca\s*\+/.test(t)) return "inflacao";
  if (/tesouro selic|selic\s*\+|%\s*(do\s+)?cdi|pós|pos-fixado|cdi/.test(t)) return "pos";
  if (/pré|prefixado/.test(t)) return "pre";
  if (montador.tipo) return montador.tipo;
  if (/\d\s*%/.test(t)) return "pre";
  return "";
}
function detectarTipoProduto() {
  const t = montador.produto.trim().toLowerCase();
  if (!t || montador.objetivo === "previdencia") return "";
  if (/\b(cri|cra)\b|deb[êe]nture/.test(t)) return "credito";
  if (/\b(lci|lca)\b/.test(t)) return "isento";
  if (/ipca\s*\+/.test(t)) return "inflacao";
  if (/tesouro selic|selic\s*\+|%\s*(do\s+)?cdi|pós|pos-fixado|cdi/.test(t)) return "pos";
  if (/pré|prefixado/.test(t)) return "pre";
  if (/\d\s*%/.test(t)) return "pre";
  return "";
}
function argumentoTipo(c) {
  /* Argumento do tipo em {argumento_tipo}: uma frase de vendedor,
     sem aula pro cliente (Wallace 21/12 17:57). É ele que muda
     quando o chip muda. */
  const tipo = tipoEfetivo();
  /* Pré/IPCA+ não se vende como levar até o vencimento (título de
     20 anos pra cliente de 60 é furada, Wallace 21/12 23:35), nem
     com frase de compliance sobre o extrato (23:40): linha aprovada 23:42 — título de qualidade, taxa que
     só existe porque o juro está alto, entra agora e realiza
     quando o ciclo virar. Sem promessa de prazo nem de ganho. */
  /* "Título de qualidade" só pro genérico ou título conhecido
     (Tesouro/título): produto digitado desconhecido (CDB de banco X,
     CRI tal) não ganha selo de qualidade que ninguém conferiu. */
  const prodDigitado = montador.produto.trim().toLowerCase();
  const qualidade = !prodDigitado || /tesouro|título|titulo/.test(prodDigitado);
  if (tipo === "pre") return suavizarTaxaAlta(qualidade
    ? "E a ideia é um título de qualidade, com taxa que só existe porque o juro está alto. Entramos agora e realizamos quando o ciclo virar."
    : "E a taxa fica travada na entrada, num nível que só existe porque o juro está alto. Entramos agora e realizamos quando o ciclo virar.", c.selic);
  if (tipo === "pos") return "E acompanha o CDI enquanto a Selic estiver alta.";
  if (tipo === "credito") return "E o prêmio precisa compensar o emissor: olhamos quem paga, a garantia e o prazo antes da taxa. Sem FGC em CRI, CRA e debênture.";
  if (tipo === "isento") return "E é isento de imposto de renda para pessoa física: no líquido, pode render mais que um CDB de taxa maior na vitrine, sobretudo no prazo curto.";
  if (tipo === "inflacao") return suavizarTaxaAlta(qualidade
    ? "E a ideia é um título de qualidade que protege da inflação, com taxa que só existe porque o juro está alto. Entramos agora e realizamos quando o ciclo virar."
    : "E protege da inflação, com taxa que só existe porque o juro está alto. Entramos agora e realizamos quando o ciclo virar.", c.selic);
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
  /* Amortização/cupom pagam no caminho: conta bullet (tudo no
     vencimento) seria número errado. Sem conta. */
  if (/amortiza|cupom|juros semestrais|pagamento mensal|renda mensal/.test(t)) return null;
  if (/\bcdb\b/.test(t) && /isento/.test(t) && !/\b(lci|lca|cri|cra)\b/.test(t)) return null;
  /* Prazo composto soma ("2 anos e 6 meses" = 2,5 anos); pegar só
     o primeiro token contava número errado com cara de certeza. */
  const prazos = [...t.matchAll(/(\d+(?:[.,]\d+)?)\s*(anos?|meses|m[êe]s|dias?)(?![a-z])/g)];
  if (!prazos.length) return null;
  const anos = prazos.reduce((acc, m) => acc + (/ano/.test(m[2]) ? num(m[1])
    : /dia/.test(m[2]) ? num(m[1]) / 365 : num(m[1]) / 12), 0);
  /* Acima de 10 anos, CDI/Selic/inflação constantes viram ficção:
     sem conta, a conversa é taxa e risco, não projeção. */
  if (!(anos >= 0.08 && anos <= 10)) return null;
  const isento = /\b(lci|lca|cri|cra)\b|incentivad|isento/.test(t);
  const tributado = /\bcdb\b|tesouro|deb[êe]nture(?! incentivada)|fundo|prev/.test(t);
  if (!isento && !tributado) return null; // sem saber o imposto, sem número
  let taxaAno = null, premissa = "";
  const mSelicSpread = t.match(/selic\s*\+\s*(\d+(?:[.,]\d+)?)\s*%/);
  const mCdiSpread = mSelicSpread ? null : t.match(/cdi\s*\+\s*(\d+(?:[.,]\d+)?)\s*%/);
  const mCdi = mCdiSpread ? null : t.match(/(\d+(?:[.,]\d+)?)\s*%\s*(?:do\s+)?cdi/);
  const mIpca = t.match(/ipca\s*\+\s*(\d+(?:[.,]\d+)?)\s*%/);
  const mPre = t.match(/(?:pr[ée](?:fixado)?\s*(?:de\s*)?)?(\d+(?:[.,]\d+)?)\s*%\s*(?:a\.a\.|ao ano)/)
    || t.match(/\b(?:cdb|deb[êe]nture|cri|cra|lci|lca)\b[^%]{0,30}?(\d+(?:[.,]\d+)?)\s*%(?!\s*(?:do\s+)?cdi)/);
  const achados = [mSelicSpread, mCdiSpread, mCdi, mIpca,
                   mIpca || mCdiSpread || mSelicSpread ? null : mPre].filter(Boolean);
  if (achados.length !== 1) return null; // ambíguo: sem número
  if ((t.match(/%/g) || []).length > 1) return null; // duas taxas: sem número
  if (mSelicSpread) {
    /* Tesouro Selic + ágio é pós: ágio soma na Selic, nunca vira
       taxa pré de 0,05% ao ano. */
    const spread = num(mSelicSpread[1]);
    if (!(spread >= 0 && spread <= 5) || c.selic == null) return null;
    taxaAno = c.selic + spread;
    premissa = `se a Selic ficar em ${fmt(c.selic)}% ao ano`;
  } else if (mCdiSpread) {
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
    premissa = `se a inflação ficar em ${fmt(infl)}% ao ano em todo o prazo${c.ipcaFocus != null ? ` (Focus para ${c.ipcaFocusAno}, premissa simplificada)` : ""}`;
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
/* Frase do dia escrita (não modelo fixo): vem do exportador em
   d.montador_dia.frases (arquivo do dia, objetivo x tom, com o fato
   do dia). Sem frase válida, texto sem fato datado. {produto} =
   genérico do objetivo ou específico digitado; {argumento_tipo} =
   argumento do chip pré/pós/IPCA+, por isso a frase-base é neutra
   de tipo. (FRASES_DIA embutido removido: código morto, nunca lido
   — a validade é do arquivo do dia, não de texto congelado.) */
function montarMensagem(d) {
  const nomeBruto = montador.nome.trim();
  const nome = nomeBruto ? nomeBruto.charAt(0).toUpperCase() + nomeBruto.slice(1) : "";
  const c = cenario(d);
  const prod = produtoTexto(c);
  /* Frase do dia vence: data fora de hoje/amanhã — e fora do
     vale_ate sem pregão — não serve fato velho como se fosse de
     hoje; sem frase válida, texto sem fato datado (objetivo +
     produto + horário). */
  /* Validade no fuso do leitor (America/Sao_Paulo), não em UTC:
     às 22h de SP o UTC já virou o dia e mataria a frase de hoje. */
  const diaSP = (ms) => new Intl.DateTimeFormat("en-CA",
    {timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit",
     day: "2-digit"}).format(new Date(ms));
  const hojeISO = diaSP(Date.now());
  const amanhaISO = diaSP(Date.now() + 864e5);
  /* Sem pregão (feriado/fim de semana), a frase do último pregão
     segue valendo: o exportador declara vale_ate (véspera do
     próximo pregão B3) e o front respeita — JSON gerado no último
     pregão aberto no feriado não perde a frase. Sem vale_ate
     (JSON velho/sem calendário), regra antiga hoje/amanhã. */
  const valeAte = dataISOde(d.montador_dia?.vale_ate);
  const fraseValida = [hojeISO, amanhaISO].includes(d.montador_dia?.data)
    || Boolean(valeAte && d.montador_dia?.data < hojeISO
               && hojeISO <= valeAte);
  /* Sem fato do dia, cada objetivo mantém a própria conversa —
     molde único apagava saldo/retenção/captação. */
  const SEM_FATO = {
    captacao: {direto: ["Identifiquei {produto} para te mostrar hoje, com a condição atual na mesa.", "{argumento_tipo}", "Me sinaliza o melhor horário que eu te passo taxa, prazo e risco."],
      consultivo: ["Queria te mostrar {produto} com os números na mesa, para você comparar com o que tem hoje.", "{argumento_tipo}", "Me sinaliza o melhor horário para nós olharmos isso com calma."]},
    saldo_parado: {direto: ["Aplicamos parte do seu saldo em conta? Tenho {produto} para dar um destino melhor para ele.", "{argumento_tipo}", "Me sinaliza o melhor horário que eu te passo taxa, prazo e risco."],
      consultivo: ["Seu saldo em conta não rende nada parado. Queria te mostrar {produto} com os números na mesa.", "{argumento_tipo}", "Me sinaliza o melhor horário para nós decidirmos."]},
    realocacao: {direto: ["Queria revisar sua alocação: tenho {produto} para comparar com o que você já tem.", "{argumento_tipo}", "Me sinaliza o melhor horário que eu te passo taxa, prazo e risco."],
      consultivo: ["Vale olhar se a sua alocação continua fazendo sentido: {produto} pode melhorar o conjunto.", "{argumento_tipo}", "Me sinaliza o melhor horário para nós compararmos com calma."]},
    dinheiro_novo: {direto: ["Se entrar dinheiro novo, já tenho {produto} para ele não ficar parado.", "{argumento_tipo}", "Me sinaliza o melhor horário que eu te passo taxa, prazo e risco."],
      consultivo: ["Para dinheiro novo, o ideal é já entrar com destino: {produto}, com os números na mesa.", "{argumento_tipo}", "Me sinaliza o melhor horário para nós alinharmos."]},
    liquidez_vencendo: {direto: ["Sua liquidez vencendo fora pode render mais aqui: tenho {produto} para te mostrar.", "{argumento_tipo}", "Me sinaliza o melhor horário que eu te passo taxa, prazo e risco."],
      consultivo: ["Antes de renovar a liquidez onde está, vale comparar com {produto} aqui.", "{argumento_tipo}", "Me sinaliza o melhor horário para nós compararmos."]},
    retencao: {direto: ["Antes de qualquer movimentação, queria te mostrar {produto} e comparar com o que você tem.", "{argumento_tipo}", "Me sinaliza o melhor horário que eu te passo taxa, prazo e risco."],
      consultivo: ["Queria que você visse {produto} antes de decidir qualquer saída — comparação completa, com os números na mesa.", "{argumento_tipo}", "Me sinaliza o melhor horário para nós conversarmos."]},
    previdencia: {direto: ["Queria te mostrar {produto} pensando no seu imposto e na sucessão.", "{argumento_tipo}", "Me sinaliza o melhor horário que eu te passo as condições."],
      consultivo: ["Previdência bem montada organiza imposto e sucessão: {produto}, com os números na mesa.", "{argumento_tipo}", "Me sinaliza o melhor horário para nós olharmos seu caso."]},
  };
  const frases = fraseValida ? d.montador_dia.frases : SEM_FATO;
  const texto = frases[montador.objetivo]?.[montador.tom] || SEM_FATO[montador.objetivo][montador.tom];
  const argumento = argumentoTipo(c);
  let paragrafos = texto
    .map((t) => t.replace(/prateleira/gi, "mesa").replaceAll("{produto}", () => prod)
                  .replaceAll("{argumento_tipo}", () => argumento))
    .filter((t) => t.trim());
  /* Pós não herda a urgência do pré: "condição some se a inflação
     vier fraca" é argumento de taxa travada. No pós, a urgência é
     outra — render o CDI alto agora, sem esperar dado pra começar. */
  if (tipoEfetivo() === "pos") {
    paragrafos = paragrafos.map((t) => t
      .replace(/[^.]*condição[^.]*\./gi, "")
      .replace(/[^.]*taxas se mexem antes[^.]*\./gi, "")
      .replace(/\s{2,}/g, " ").trim()).filter(Boolean);
    paragrafos.splice(paragrafos.length - 1, 0,
      c.selic != null && c.selic >= 10
        ? "No pós-fixado não há taxa para travar antes do dado: o que conta é começar a render o CDI alto agora, em vez de deixar o dinheiro parado esperando."
        : "No pós-fixado não há taxa para travar antes do dado: o que conta é começar a render o CDI agora, em vez de deixar o dinheiro parado esperando.");
  }
  /* Frase do dia antiga, sem o marcador, não engole o chip: o
     argumento do tipo entra antes do fechamento mesmo assim. */
  if (argumento && !texto.some((t) => t.includes("{argumento_tipo}")))
    paragrafos.splice(paragrafos.length - 1, 0, argumento);
  /* Conta só quando o produto digitado traz taxa e prazo com certeza;
     genérico nunca ganha número inventado. */
  const conta = montador.produto.trim() && montador.objetivo !== "previdencia" ? contaProduto(d) : null;
  if (conta) {
    const ehCredito = /\b(cri|cra)\b|deb[êe]nture/i.test(montador.produto);
    /* Número é do vencimento/prazo digitado; saída antes é outra
       conversa, sem número — misturar vendia marcação com número
       de vencimento. */
    const marcacao = ["pre", "inflacao"].includes(tipoEfetivo())
      ? " Se sair antes desse prazo, o valor é o preço de mercado do dia, que pode ser maior ou menor — esse número aqui não é o da saída antecipada." : "";
    paragrafos.splice(paragrafos.length - 1, 0,
      `Na conta do prazo digitado, do início ao fim dele: a cada R$ 100 mil, o rendimento é de ${conta.por100} ${conta.isento ? "isentos de IR" : "líquidos de IR"}${conta.premissa ? `, ${conta.premissa}` : ""} — ${fmt(conta.liqAno)}% ao ano já líquido.${marcacao}${ehCredito ? " Sem FGC: o risco é do emissor e do lastro, e nós conferimos isso antes de qualquer decisão." : ""}`);
  }
  /* VGBL não deduz no IR (isso é do PGBL): produto VGBL digitado
     não pode herdar a frase de dedução. Tira a cláusula e diz o
     que vale, sem aula. */
  if (montador.objetivo === "previdencia" && /vgbl/i.test(montador.produto)) {
    /* Só a frase da dedução sai — a proposta (produto, prazo,
       sucessão) fica. Apagar o parágrafo inteiro apagava a proposta. */
    paragrafos = paragrafos.map((t) => t.split(/(?<=\.)\s+/)
      .filter((frase) => !/deduz|dedução|benefício fiscal/i.test(frase))
      .join(" ").trim()).filter(Boolean);
    if (!paragrafos.some((t) => t.includes(prod)))
      paragrafos.splice(0, 0, `Queria te mostrar ${prod} pensando na sucessão e no imposto sobre o rendimento.`);
    paragrafos.splice(paragrafos.length - 1, 0,
      "No VGBL não há dedução no Imposto de Renda — isso é do PGBL. O que ele organiza é a sucessão, com tributação só sobre o rendimento.");
  }
  /* Previdência genérica (sem PGBL digitado) não presume PGBL:
     dedução só como condicional de quem declara no modelo completo. */
  if (montador.objetivo === "previdencia" && !/pgbl/i.test(montador.produto)
      && !/vgbl/i.test(montador.produto)) {
    paragrafos = paragrafos.map((t) => t
      .replace(/o aporte feito até o fim do ano é o que deduz/gi,
               "se o seu caso for PGBL e você declarar no modelo completo, o aporte feito até o fim do ano é o que deduz")
      .replace(/aporte até o fim do ano, no PGBL, deduz/gi,
               "se for PGBL e você declarar no modelo completo, aporte até o fim do ano deduz")
      .replace(/preserva a chance da dedução deste ano, pra quem declara no modelo completo/gi,
               "preserva, no PGBL de quem declara no modelo completo, a chance da dedução deste ano"));
  }
  const h = Number(new Intl.DateTimeFormat("pt-BR",
    {timeZone: "America/Sao_Paulo", hour: "2-digit", hourCycle: "h23"})
    .format(new Date()));
  const saudacao = h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite";
  return [nome ? `${saudacao}, ${nome}.` : `${saudacao}.`, ...paragrafos].join("\n\n");
}
function estadoFraseDia(d) {
  const diaSP = (ms) => new Intl.DateTimeFormat("en-CA",
    {timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit",
     day: "2-digit"}).format(new Date(ms));
  const data = d.montador_dia?.data;
  if (data === diaSP(Date.now())) return "Frase do dia de hoje, com o fato do dia.";
  if (data === diaSP(Date.now() + 864e5))
    return `Frase do dia de amanhã (${data.slice(8, 10)}/${data.slice(5, 7)}), já escrita.`;
  const valeAte = dataISOde(d.montador_dia?.vale_ate);
  if (valeAte && data && data < diaSP(Date.now())
      && diaSP(Date.now()) <= valeAte)
    return `Frase do último pregão (${data.slice(8, 10)}/${data.slice(5, 7)}), valendo sem pregão.`;
  return ""; // frase ausente não se anuncia na face: a mensagem sai sem fato datado
}
function avisoConflito() {
  const det = detectarTipoProduto();
  if (!det || !montador.tipo || det === montador.tipo) return "";
  const rot = {pos: "pós-fixado", pre: "pré-fixado", inflacao: "IPCA+", credito: "crédito privado", isento: "isento (LCI/LCA)"};
  return `Produto digitado é ${rot[det]} e o chip está em ${rot[montador.tipo]}: o argumento segue o produto digitado.`;
}
function montadorHTML(d) {
  const chips = (lista, atual, campo) => lista.map(([v, rot]) =>
    `<button type="button" class="chip${atual === v ? " sel" : ""}" data-campo="${campo}" data-valor="${esc(v)}">${esc(rot)}</button>`).join("");
  const ehPrev = montador.objetivo === "previdencia";
  return `<div class="card montador" id="montador">
    <h2>Montador de mensagem pro cliente</h2>
    <div class="campo"><label>Objetivo de hoje</label>
      <div class="chips">${chips(OBJETIVOS, montador.objetivo, "objetivo")}</div></div>
    ${ehPrev ? "" : `<div class="campo" id="m-campo-tipo"><label>Tipo de produto</label>
      <div class="chips">${chips(TIPOS, montador.tipo, "tipo")}</div></div>`}
    <p class="nota aviso-conflito" id="m-aviso" ${avisoConflito() ? "" : "hidden"}>${esc(avisoConflito())}</p>
    <div class="campo"><label for="m-produto">Produto específico (você digita)</label>
      <input id="m-produto" type="text" placeholder="Ex.: CDB banco X 115% do CDI 2 anos, CRI tal IPCA+7,5% 6 anos"
        value="${esc(montador.produto)}" autocomplete="off"></div>
    <div class="campo"><label for="m-nome">Nome do cliente</label>
      <input id="m-nome" type="text" placeholder="Ex.: Carlos" value="${esc(montador.nome)}" autocomplete="off"></div>
    <div class="campo"><label>Tom da mensagem</label>
      <div class="chips">${chips(TONS, montador.tom, "tom")}</div></div>
    <div class="msg" id="m-msg">${esc(montarMensagem(d))}</div>
    <button type="button" class="btn" id="m-copiar">Copiar mensagem</button>
    <p class="nota">Confira taxa, prazo e risco antes de enviar. Sem produto digitado, a mensagem fala em geral, sem inventar taxa.${estadoFraseDia(d) ? ` ${esc(estadoFraseDia(d))}` : ""}</p>
  </div>`;
}
function ligarMontador(d) {
  const caixa = $("#montador");
  if (!caixa) return;
  const atualizar = () => {
    $("#m-msg").textContent = montarMensagem(d);
    const aviso = $("#m-aviso");
    if (aviso) { aviso.textContent = avisoConflito();
                 aviso.hidden = !avisoConflito(); }
  };
  caixa.querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => {
    montador[b.dataset.campo] = b.dataset.valor;
    if (b.dataset.campo === "objetivo") {
      /* Previdência não tem chip de tipo (plano não é título):
         troca o bloco inteiro e religa os eventos. */
      caixa.outerHTML = montadorHTML(d);
      ligarMontador(d);
      return;
    }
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

/* Pré-preenchimento do montador vindo de "O que vender hoje":
   botão grava objetivo/tipo e leva pra Hoje; aqui aplica uma vez. */
let MONTADOR_FOCO = false;
function aplicarPrefillMontador() {
  try {
    const bruto = sessionStorage.getItem("montador-prefill");
    if (!bruto) return;
    sessionStorage.removeItem("montador-prefill");
    const pre = JSON.parse(bruto);
    if (OBJETIVOS.some(([v]) => v === pre.objetivo)) montador.objetivo = pre.objetivo;
    if (TIPOS.some(([v]) => v === pre.tipo)) montador.tipo = pre.tipo;
    MONTADOR_FOCO = true;
  } catch {}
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
/* ---------- híbrido H (Wallace 23/12/2026, protótipo aprovado
   opcao-h-hibrido-seletor): base E terminal premium (gradiente,
   fio de luz no topo, número grande, rodapé com 2 apoios) +
   barrinha G (trilha grossa 10px, marcador rotulado com a
   posição) + seletor segmentado de prazo por card. Substitui
   chips de horizonte e gráfico/faixa empilhados do big4; a nota
   metodológica sai da face e o método fica no clique ⓘ.
   Interface do exportador (frente paralela, consumo defensivo):
   mudou[]/overnight[] trazem `janelas` {dia,semana,mes,mes_ant,
   ano,m12} — as perguntas do cliente (Wallace 23/12): mês é o
   mês-calendário corrente, mês ant. o mês passado fechado, ano
   o ano-calendário até aqui; cada prazo null ou {delta, faixa:
   {min,max,posicao,rotulo}|null, sufixo?} com o período nomeado
   no sufixo; veredito.selic_janelas {decisao,ano,m12,ciclo} e
   veredito.ipca_janelas {mes,ano,m12,a4} no ritmo deles (ipca
   mês = mês fechado divulgado, ano = acumulado composto, em %;
   m12/a4 em p.p.); veredito.proximo_copom {inicio,fim,decisao,fonte}
   e veredito.apoio_big4 {diferencial_br_eua_10a {valor_bp,
   referencia}, ibovespa_maxima_5a {valor,data,distancia_pct},
   breakeven_5a {valor,referencia}} — null sem fonte aprovada.
   JSON antigo sem janelas degrada sem quebrar:
   horizontes/faixa_12m/faixa_longa quando existirem, escada da
   Selic e spark do IPCA pros prazos que eles sustentam.
   Prazo null = botão riscado, disabled, "sem observação nesta
   janela" — ausência declarada, nunca zero inventado. Variação
   e faixa mudam juntas; seletor independente por card; estado
   inicial semana (Selic decisão, IPCA 12 meses).
   Cor: convenção atual do site, sem desvio (21/12) — verde
   subiu, vermelho caiu, em tudo; o dólar caindo verde do
   protótipo NÃO entra. Âmbar só ação/alerta (foco do botão). */
/* Rótulo curto na face (seis prazos cabem no mobile), nome
   inteiro no title/aria e no sufixo do delta. */
const PRAZOS_H = {
  diario: [["dia", "dia", "dia"], ["semana", "sem", "semana"],
           ["mes", "mês", "mês corrente"],
           ["mes_ant", "mês ant.", "mês passado fechado"],
           ["ano", "ano", "ano até aqui"],
           ["m12", "12m", "últimos 12 meses"]],
  selic: [["decisao", "decisão", "última decisão"],
          ["ano", "ano", "ano até aqui"],
          ["m12", "12m", "últimos 12 meses"],
          ["ciclo", "ciclo", "ciclo de alta da Selic, desde a mínima"]],
  ipca: [["mes", "mês fech.", "mês fechado divulgado"],
         ["ano", "ano", "acumulado no ano"],
         ["m12", "12m", "últimos 12 meses"],
         ["a4", "4 anos", "últimos 4 anos"]],
};
/* Sufixo padrão declara a janela (Wallace 23/12: leitor não
   adivinha que ciclo/12m/4 anos são esses); o exportador manda
   o sufixo datado, este é o fallback de JSON antigo. */
const SUFIXO_H = {dia: "vs pregão anterior", semana: "em 7 dias",
  mes: "no mês corrente", mes_ant: "no mês passado fechado",
  ano: "no ano até aqui", m12: "nos últimos 12 meses",
  decisao: "na última decisão do Copom",
  ciclo: "desde a mínima do ciclo de alta",
  a4: "nos últimos 4 anos"};
const METODO_H = {
  diario: "Seletor de prazo: dia, semana, mês corrente (contra o fechamento do mês anterior), mês passado fechado inteiro, ano até aqui (contra o fechamento de dezembro anterior) e últimos 12 meses. A variação e a faixa do período mudam juntas; em dia e semana a faixa é a de contexto de 12 meses, declarada no rótulo. Prazo riscado não tem observação nesta janela.",
  selic: "A Selic não muda em pregão: o seletor usa o ritmo da série — última decisão do Copom, ano até aqui, últimos 12 meses e o ciclo de alta desde a mínima (10,50% em set/2024, pico de 15,00%). Prazo riscado não tem observação nesta janela. A faixa exibida é a declarada no rótulo dela.",
  ipca: "Inflação é mensal: mês fechado é o último divulgado (não há mês corrente antes da divulgação), ano é o acumulado composto dos meses divulgados, e últimos 12 meses/4 anos são a variação da inflação de 12 meses em pontos percentuais. Prazo riscado não tem observação nesta janela.",
};
const rotuloFaixaH = (rot, padrao) => {
  const r = String(rot || "").trim();
  if (!r) return padrao || "faixa";
  if (/^faixa\b/i.test(r) || /^(ciclo|desde|meses)\b/i.test(r)) return r;
  return `faixa ${r}`;
};
function faixaNormH(f, padrao) {
  if (!f || typeof f !== "object") return null;
  const min = parseNum(f.min), max = parseNum(f.max);
  const pos = parseNum(f.posicao ?? f.pos);
  if (min == null || max == null || !(max > min) || pos == null)
    return null;
  return {min, max, pos: Math.max(0, Math.min(100, pos)),
          rot: rotuloFaixaH(f.rotulo ?? f.rot, padrao)};
}
function janelaNormH(j) {
  if (!j || typeof j !== "object") return null;
  const delta = typeof j.delta === "number" && Number.isFinite(j.delta)
    ? j.delta : parseNum(j.delta);
  const faixa = faixaNormH(j.faixa);
  if (delta == null && !faixa) return null;
  return {delta, faixa,
          sufixo: typeof j.sufixo === "string" ? j.sufixo : null};
}
const janelasNormH = (src, prazos) => Object.fromEntries(
  prazos.map(([k]) => [k, janelaNormH(src ? src[k] : null)]));
/* Fallback série diária (JSON antigo): delta dos horizontes já
   calculados na face; faixa de contexto é a de 12 meses (ou a
   longa, com o rótulo dela), declarada no rótulo, nunca
   disfarçada de faixa do prazo. Mês/mês ant. ficam null: o
   horizontes.mes antigo é janela móvel de 30 dias, não o
   mês-calendário — renomear seria o rótulo desonesto que o
   Wallace pegou. Ano vem do horizontes.ano (calendário). Sem
   delta, prazo null (riscado), mesmo com faixa conhecida. */
function janelasFallbackH(entry, hz, spark) {
  const f12 = faixaNormH(entry?.faixa_12m, "faixa dos últimos 12 meses");
  const fl = faixaNormH(entry?.faixa_longa);
  /* Sem faixa exportada, a barrinha lê o spark da edição
     (~1 mês, rotulado) em vez de sumir da face. */
  const sp = (entry?.spark || spark || [])
    .filter((x) => typeof x === "number");
  const fSpark = sp.length >= 12 &&
    Math.max(...sp) > Math.min(...sp)
    ? {min: Math.min(...sp), max: Math.max(...sp),
       pos: Math.round((sp[sp.length - 1] - Math.min(...sp)) /
         (Math.max(...sp) - Math.min(...sp)) * 100),
       rot: "faixa dos últimos ~30 dias"} : null;
  const ctx = f12 || fl || fSpark;
  const mk = (delta, faixa) => delta == null ? null
    : {delta, faixa: faixa || null};
  const h = hz || {};
  return {dia: mk(h.dia, ctx), semana: mk(h.semana, ctx),
          mes: null, mes_ant: null, ano: mk(h.ano, ctx),
          m12: mk(h.meses12, f12 || fl)};
}
function janelasDeH(entry, hz, stale, spark) {
  if (stale) return {dia: null, semana: null, mes: null,
                     mes_ant: null, ano: null, m12: null};
  if (entry && entry.janelas && typeof entry.janelas === "object") {
    const j = janelasNormH(entry.janelas, PRAZOS_H.diario);
    /* Edição anterior aos prazos do cliente: o mes dela é 30
       dias móveis, não mês corrente — sai até a rodada nova;
       ano cai no horizontes.ano de calendário. */
    if (!("mes_ant" in entry.janelas)) {
      j.mes = null;
      if (!j.ano && hz?.ano != null)
        j.ano = {delta: hz.ano, faixa: j.m12?.faixa || null};
    }
    return j;
  }
  return janelasFallbackH(entry, hz, spark);
}
/* Marcador rotulado (barrinha G): palavra derivada da posição
   dentro da faixa exibida; extremo ~0/100 vira "no piso"/"no
   topo". Extra é leitura que a posição não diz (IPCA acima do
   teto da meta). */
function marcadorH(pos, extra) {
  const base = pos <= 2 ? "no piso" : pos >= 98 ? "no topo"
    : pos < 40 ? "parte baixa" : pos <= 60 ? "meio da faixa"
    : "parte alta";
  return extra ? `${base} · ${extra}` : base;
}
function deltaHTMLH(j, prazo, cfg) {
  const sufixo = j?.sufixo || (cfg.sufixos && cfg.sufixos[prazo]) ||
    SUFIXO_H[prazo];
  if (!j || j.delta == null)
    return `<span class="neutro-txt">sem variação calculada</span> <span class="hh-delta-sub">${esc(sufixo)}</span>`;
  const v = j.delta;
  /* "era X" só onde a conta é exata (delta em p.p. sobre o nível
     atual: Selic/IPCA); em % seria derivação com arredondamento
     disfarçado de fato. */
  const era = cfg.eraPrazos?.includes(prazo) && cfg.valor != null && v !== 0
    ? ` · era ${cfg.fmtPonta(cfg.valor - v, true)}` : "";
  if (v === 0)
    return `<span class="neutro-txt">sem mudança</span> <span class="hh-delta-sub">${esc(sufixo)}${esc(era)}</span>`;
  const unidade = (cfg.unidades && cfg.unidades[prazo]) || cfg.unidade;
  return `<span class="${v > 0 ? "sobe" : "cai"}">${v > 0 ? "▲ +" : "▼ −"}${fmt(Math.abs(v), cfg.casas ?? 2)}${unidade}</span> <span class="hh-delta-sub">${esc(sufixo)}${esc(era)}</span>`;
}
function faixaHTMLH(j, prazo, cfg) {
  if (!j || !j.faixa)
    return `<div class="hh-faixa hh-faixa-vazia">sem faixa nesta janela — só a variação do prazo</div>`;
  /* Aceita faixa normalizada e a crua do exportador
     (posicao/rotulo), pra nenhum caminho depender da ordem. */
  const f = {min: j.faixa.min, max: j.faixa.max,
    pos: Math.max(0, Math.min(100, j.faixa.pos ?? j.faixa.posicao ?? 50)),
    rot: j.faixa.rot || rotuloFaixaH(j.faixa.rotulo)};
  const extra = cfg.marcadorExtra ? cfg.marcadorExtra(prazo, f) : "";
  const cls = f.pos < 28 ? " hh-mk-esq" : f.pos > 72 ? " hh-mk-dir" : "";
  return `<div class="hh-faixa"><span class="hh-marcador${cls}" style="left:${f.pos}%">${esc(marcadorH(f.pos, extra))}</span><div class="hh-trilha" aria-hidden="true"><span class="hh-ponto" style="left:${f.pos}%"></span></div><div class="hh-pontas"><span>${esc(cfg.fmtPonta(f.min, false))}</span><span class="hh-faixa-rot">${esc(f.rot)}</span><span>${esc(cfg.fmtPonta(f.max, true))}</span></div></div>`;
}
/* Registro dos prazos renderizados: o clique troca delta+faixa
   juntos sem re-renderizar a tela (estado independente por
   card, some no próximo render como o resto da face). */
const HH_DADOS = {};
let HH_SEQ = 0;
function seletorHTMLH(cfg) {
  const disponiveis = cfg.prazos.filter(([k]) => cfg.janelas[k]);
  if (!disponiveis.length) return "";
  const inicial = cfg.janelas[cfg.inicial] ? cfg.inicial
    : disponiveis[0][0];
  const id = `hh-${++HH_SEQ}`;
  const dados = {};
  for (const [k] of cfg.prazos)
    if (cfg.janelas[k]) dados[k] = {
      delta: deltaHTMLH(cfg.janelas[k], k, cfg),
      faixa: faixaHTMLH(cfg.janelas[k], k, cfg)};
  HH_DADOS[id] = dados;
  const btns = cfg.prazos.map(([k, rot, nome]) => cfg.janelas[k]
    ? `<button type="button" class="hh-seg-btn${k === inicial ? " on" : ""}" data-prazo="${k}" aria-pressed="${k === inicial}" aria-label="${esc(nome || rot)}" title="${esc(nome || rot)}">${esc(rot)}</button>`
    : `<button type="button" class="hh-seg-btn" data-prazo="${k}" disabled aria-label="${esc(nome || rot)}: sem observação nesta janela" title="sem observação nesta janela">${esc(rot)}</button>`
  ).join("");
  return `<div class="hh-seletor" data-hh="${id}"><div class="hh-seg hh-seg-${cfg.prazos.length}" role="group" aria-label="Prazo da leitura">${btns}</div><div class="hh-delta" aria-live="polite">${dados[inicial].delta}</div><div class="hh-faixa-wrap">${dados[inicial].faixa}</div></div>`;
}
function aplicarPrazoH(raiz, prazo) {
  const dados = raiz && HH_DADOS[raiz.dataset?.hh];
  if (!dados || !dados[prazo]) return false;
  raiz.querySelectorAll(".hh-seg-btn").forEach((b) => {
    const on = b.dataset.prazo === prazo;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  });
  const d = raiz.querySelector(".hh-delta");
  if (d) d.innerHTML = dados[prazo].delta;
  const f = raiz.querySelector(".hh-faixa-wrap");
  if (f) f.innerHTML = dados[prazo].faixa;
  return true;
}
function ligarSeletoresH(escopo) {
  (escopo || document).querySelectorAll(".hh-seletor").forEach((raiz) =>
    raiz.querySelectorAll(".hh-seg-btn:not([disabled])").forEach((b) =>
      b.addEventListener("click", () =>
        aplicarPrazoH(raiz, b.dataset.prazo))));
}
/* Rodapé do big4 (base E): 2 números de apoio reais divididos
   por fio; campo que falta, apoio some — nada inventado. */
function apoiosHTMLH(apoios) {
  const lista = (apoios || []).filter((a) => a && a.valor);
  if (!lista.length) return "";
  return `<div class="hh-apoios${lista.length === 1 ? " hh-apoios-um" : ""}">${
    lista.map((a) => `<div class="hh-apoio"><small>${esc(a.rot)}</small><strong>${esc(a.valor)}</strong>${a.sub ? `<span>${esc(a.sub)}</span>` : ""}</div>`).join("")}</div>`;
}
const focusLinhaH = (d, re, ano) => {
  const linhas = ((d.focus || {}).linhas || [])
    .filter((l) => re.test(l.indicador || ""));
  if (!linhas.length) return null;
  return ano === "maior"
    ? linhas.reduce((a, b) => (b.ano > a.ano ? b : a))
    : linhas.reduce((a, b) => (b.ano < a.ano ? b : a));
};
/* Fallback Selic (JSON antigo, sem selic_janelas): escada de
   decisões sustenta 12 meses (nível vigente há 12 meses e
   mín–máx do período) e a última mudança; ciclo é contra a
   mínima da faixa histórica do contexto. "Decisão" aqui é a
   última mudança datada — sem a data da última reunião na
   edição, não se afirma manutenção que o JSON não traz. */
function selicJanelasFallbackH(tile) {
  const atual = tile?.valorNum;
  const dg = (tile?.escada?.degraus || [])
    .filter((x) => Array.isArray(x) && typeof x[1] === "number");
  const faixaCtx = tile && tile.posFaixa != null && tile.faixaMin &&
    tile.faixaMax ? faixaNormH({min: tile.faixaMin, max: tile.faixaMax,
      posicao: tile.posFaixa,
      rotulo: String(tile.faixaJanela || "").replace(/^janela de /, "")},
      "faixa histórica") : null;
  if (atual == null || dg.length < 2)
    return {janelas: {decisao: null, ano: null, m12: null,
                      ciclo: null}, sufixos: {}};
  const fim = dg[dg.length - 1][0];
  const corte = (() => { const d = new Date(fim + "T00:00:00Z");
    d.setUTCFullYear(d.getUTCFullYear() - 1);
    return d.toISOString().slice(0, 10); })();
  const vigentes = dg.filter(([data]) => data <= corte);
  const nivel12 = vigentes.length ? vigentes[vigentes.length - 1][1]
    : null;
  const vals12 = dg.filter(([data]) => data > corte)
    .map(([, v]) => v).concat(nivel12 ?? [], atual);
  const min12 = Math.min(...vals12), max12 = Math.max(...vals12);
  const m12 = nivel12 == null ? null : {delta: atual - nivel12,
    faixa: max12 > min12 ? {min: min12, max: max12,
      pos: Math.round((atual - min12) / (max12 - min12) * 100),
      rot: "faixa dos últimos 12 meses"} : null};
  let mudanca = null;
  for (let i = dg.length - 1; i > 0; i--)
    if (dg[i][1] !== dg[i - 1][1]) { mudanca = i; break; }
  const decisao = mudanca == null ? null
    : {delta: dg[mudanca][1] - dg[mudanca - 1][1], faixa: faixaCtx};
  const minimaEsc = Math.min(...dg.map(([, v]) => v));
  const picoEsc = Math.max(...dg.map(([, v]) => v));
  const dataMinima = dg.filter(([, v]) => v === minimaEsc).pop()[0];
  const sufixos = {ciclo:
    `desde a mínima de ${fmt(minimaEsc)}% em ${dataMinima.slice(5, 7)}/${dataMinima.slice(0, 4)} · pico de ${fmt(picoEsc)}%`,
    m12: `em 12 meses · desde ${corte.slice(5, 7)}/${corte.slice(0, 4)}`};
  if (mudanca != null) sufixos.decisao =
    `na última mudança · ${dg[mudanca][0].slice(8, 10)}/${dg[mudanca][0].slice(5, 7)}/${dg[mudanca][0].slice(0, 4)}`;
  const ciclo = faixaCtx ? {delta: atual - faixaCtx.min,
    faixa: faixaCtx} : null;
  /* Ano: nível vigente no fim de dezembro anterior, da escada. */
  const anoAtual = Number(fim.slice(0, 4));
  const vigDez = dg.filter(([data]) => data <= `${anoAtual - 1}-12-31`);
  const nivelDez = vigDez.length ? vigDez[vigDez.length - 1][1] : null;
  const valsAno = dg.filter(([data]) =>
    data >= `${anoAtual}-01-01`).map(([, v]) => v)
    .concat(nivelDez ?? [], atual);
  const minAno = Math.min(...valsAno), maxAno = Math.max(...valsAno);
  const ano = nivelDez == null ? null : {delta: atual - nivelDez,
    faixa: maxAno > minAno ? {min: minAno, max: maxAno,
      pos: Math.round((atual - minAno) / (maxAno - minAno) * 100),
      rot: `faixa ${anoAtual}`} : null,
    sufixo: `em ${anoAtual} até aqui`};
  return {janelas: {decisao, ano, m12, ciclo}, sufixos};
}
/* Fallback IPCA (JSON antigo, sem ipca_janelas): mês do tile
   "IPCA do mês" com a faixa dos meses do spark dele; 12 meses
   do spark de 13 pontos do IPCA 12m (primeiro ponto = 12 meses
   atrás, mín–máx do período). 4 anos sem delta na edição:
   prazo null, riscado — a faixa histórica sozinha não vira
   variação inventada. */
function ipcaJanelasFallbackH(d, tile) {
  const atual = tile?.valorNum;
  const mesTile = (d.indicadores || [])
    .find((t) => t.nome === "IPCA do mês");
  const mesVal = parseNum(mesTile?.valor);
  const sparkMes = (mesTile?.spark || [])
    .filter((x) => typeof x === "number").slice(-12);
  const faixaMes = sparkMes.length >= 6 &&
    Math.max(...sparkMes) > Math.min(...sparkMes)
    ? {min: Math.min(...sparkMes), max: Math.max(...sparkMes),
       pos: Math.round((mesVal - Math.min(...sparkMes)) /
         (Math.max(...sparkMes) - Math.min(...sparkMes)) * 100),
       rot: "últimos 12 meses divulgados"} : null;
  const spark12 = (tile?.spark || [])
    .filter((x) => typeof x === "number");
  const faixa12 = spark12.length >= 6 &&
    Math.max(...spark12) > Math.min(...spark12)
    ? {min: Math.min(...spark12), max: Math.max(...spark12),
       pos: Math.round((atual - Math.min(...spark12)) /
         (Math.max(...spark12) - Math.min(...spark12)) * 100),
       rot: "faixa dos últimos 12 meses"} : null;
  return {
    mes: mesVal == null ? null : {delta: mesVal, faixa: faixaMes},
    m12: atual == null || spark12.length < 13 ? null
      : {delta: atual - spark12[spark12.length - 13], faixa: faixa12},
    ano: null, a4: null};
}
function bigCard(c) {
  const titulo = c.tile && EXPLICA[c.tile.nomeOriginal]
    ? explicaTile({...c.tile, nome: c.rot}, c.metodo) : esc(c.rot);
  return `<div class="card big hh-card"><div class="cb-rot">${titulo}</div>
    <div class="cb-num">${esc(c.num)}${c.unidade ? ` <small>${esc(c.unidade)}</small>` : ""}</div>
    ${c.ref ? `<div class="cb-ref">${esc(c.ref)}</div>` : ""}
    ${c.seletor || ""}
    ${apoiosHTMLH(c.apoios)}
  </div>`;
}
function expectativasAgenda(d) {
  /* Divulgado entra também: notícia de prévia publicada antes da
     divulgação continua comparável ao consenso — e o selo sabe que
     já saiu, em vez de falar "quando sair" depois do fato. */
  const out = {};
  for (const a of agendaEfetiva(d)) {
    if (/ipca-15/i.test(a.evento || "") && a.expectativa_curta && a.anterior_curto) {
      const num = (s) => parseFloat(String(s).replace(".", "").replace(",", "."));
      out["ipca-15"] = {valor: num(a.expectativa_curta), anterior: num(a.anterior_curto),
        rotulo: a.expectativa || ("Focus " + a.expectativa_curta),
        divulgado: !!a.divulgado, resultado: a.resultado_curto || "",
        surpresa: a.surpresa || "",
        expectativaCurta: String(a.expectativa_curta || "").split(" · ")[0]};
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
    if (x) { /* fato já selado manda; projeções opostas viram ▲▼ */
      if (x.estado === "projecao" && x.espera && espera && x.espera !== espera) {
        x.espera = null;
        x.porque += " Ao mesmo tempo, outra projeção no título aponta pro lado contrário: " +
          porque + " Sem saber qual domina, fica ▲▼ sem azul.";
      }
      return; }
    /* Pergunta não é direção explícita publicada: sem azul. */
    if (espera && String(n.titulo || "").includes("?")) {
      espera = null;
      porque += " É pergunta, não projeção com direção publicada — por isso sem azul.";
    }
    /* Intenção declarada não é projeção de mercado com base. */
    if (espera && tem("quer ", "pretende", "planeja", "promete", "estuda ")
        && !tem("projeta", "projetam", "projecao", "espera ", "esperam ",
                "focus", "consenso", "estima", "preve")) {
      espera = null;
      porque += " É intenção declarada, não projeção de mercado com base comparável — por isso sem azul.";
    }
    if (espera && !numeroTitulo() && !/focus|(?<!sem )consenso|cenário base: (?!sem\b)/i.test(porque)) {
      /* Azul só com número+fonte+base comparável (Wallace): direção
         explícita sem número fica ▲▼ neutro. */
      espera = null;
      porque += " Sem número projetado nem base comparável coletados, fica ▲▼ sem lado azul.";
    }
    if (espera && !(numeroTitulo() && porque.includes(numeroTitulo()))) {
      const num = numeroTitulo();
      if (num) porque += " Número projetado no título: " + num + " (fonte: " + (n.fonte || "notícia") + "; sem consenso nesta edição).";
      else porque += " Direção explícita publicada no título (fonte: " + (n.fonte || "notícia") + "); sem número projetado nesta edição.";
    }
    selos.push({classe, estado: "projecao", direcao: null, espera: espera || null, porque});
  };
  const tem = (...ks) => ks.some((k) => t.includes(k));
  /* "aguarda/desafios" genéricos não são projeção de release:
     sem marcador de dado/consenso/direção, dúvida fica sem selo. */
  const expectativa = tem("no radar","a espera",
    "pode ","podem ","deve ","devem ","espera ","esperam ","aposta",
    "antecipa","amanha","semana que vem","projeta","projetam","projecao",
    "estima ","estimam","estimativa","preve ","preveem","tende a",
    "sinaliza","deve fechar","fechar o ano","ameaca","risco de","quer ","pretende","planeja","promete",
    "sai hoje","sai amanha","sera divulgado","sera divulgada","divulgacao hoje",
    "antes da divulgacao","de olho no","de olho na");
  /* Fatos de pregão. Ativo e verbo com distância ("dólar, com
     inflação no radar, recua"; "engata 3ª alta") sem atravessar
     deve/pode (projeção) nem outro ativo. Espelho do exportador. */
  const distTxt = (a, verbos) => new RegExp(
    "\\b" + a + "\\b(?:(?!\\bdeve\\b|\\bpode\\b|\\bdolar\\b|" +
    "\\bibovespa\\b|\\bbolsa\\b)[^.;:]){0,60}?\\b(?:" + verbos + ")\\b")
    .test(t);
  const sobeTxt = (a) => tem(a+" sobe", a+" subiu", a+" em alta", a+" alta",
    a+" avanca", a+" avancou", a+" engata alta", a+" fecha em alta",
    a+" fecha no azul", a+" opera em alta", a+" fecha com alta",
    a+" fica positivo", a+" fecha positivo", a+" termina em alta",
    a+" encerra em alta") ||
    distTxt(a, "engata\\s+(?:\\d+[ªa°]?\\s+|primeira\\s+|segunda\\s+|" +
      "terceira\\s+|quarta\\s+|quinta\\s+|sexta\\s+)?alta|sobe|subiu|" +
      "avanca|avancou|tem\\s+(?:leve\\s+|discreta\\s+|forte\\s+)?alta");
  const caiTxt = (a) => tem(a+" cai", a+" caiu", a+" recua", a+" recuou",
    a+" em queda", a+" queda", a+" engata queda", a+" fecha em queda",
    a+" fecha no vermelho", a+" opera em queda", a+" desaba",
    a+" fecha com baixa", a+" em baixa", a+" fica negativo",
    a+" fecha negativo", a+" termina em baixa", a+" encerra em baixa") ||
    distTxt(a, "engata\\s+(?:\\d+[ªa°]?\\s+|primeira\\s+|segunda\\s+|" +
      "terceira\\s+|quarta\\s+|quinta\\s+|sexta\\s+)?(?:queda|baixa)|" +
      "cai|caiu|recua|recuou|desaba|" +
      "tem\\s+(?:leve\\s+|discreta\\s+|forte\\s+)?(?:queda|baixa)");
  /* Em linha com o esperado não é surpresa: ▲▼ neutro com o
     mecanismo, nunca seta inventada pelo verbo do nível. */
  const emLinha = tem("em linha com o esperado","em linha com o consenso",
    "dentro do esperado","conforme o esperado","em linha com as projecoes",
    "em linha com as estimativas");
  if (emLinha && tem("ipca","inflacao","pce") && /[\d.,]+\s*%/.test(n.titulo || "") &&
      !sobeTxt("ibovespa") && !caiTxt("ibovespa") &&
      !sobeTxt("dolar") && !caiTxt("dolar"))
    return [{classe: "pré", estado: "projecao", direcao: null,
      espera: null, porque: "Fato: dado divulgado em linha com o esperado não traz surpresa pra curva: nem segura nem antecipa o corte da Selic. Por isso ▲▼ sem lado."}];
  /* Resultado do IPCA/IPCA-15 no título é fato com canal: sela.
     Direção só pela surpresa conhecida; sem ela, ▲▼ neutro. */
  if (/(ipca-15|previa da inflacao|ipca)\b[^.;:]{0,30}\b(sobe|cai|e de|fecha em|fica em|veio)\b/.test(t)
      && !tem("deve","pode","espera","pressiona","pressionam","alivia","aliviam")) {
    const e15 = expectativasAgenda(d)["ipca-15"];
    const surp = String(e15?.surpresa || "").toLowerCase();
    if (/acima do esperado/.test(surp))
      selo("pré","pressiona","Fato: inflação divulgada acima do esperado segura o corte da Selic; a curva tende a abrir e quem tem pré longo perde na marcação.");
    else if (/abaixo do esperado/.test(surp))
      selo("pré","favorece","Fato: inflação divulgada abaixo do esperado abre espaço pra Selic cair; o pré travado valoriza na marcação.");
    else
      selos.push({classe: "pré", estado: "projecao", direcao: null,
        espera: null, porque: "Fato: inflação divulgada sem surpresa que mude a curva — nem segura nem antecipa o corte da Selic, por isso ▲▼ sem lado."
          + (e15?.resultado && e15?.expectativaCurta
            ? ` Resultado ${e15.resultado} contra esperado ${e15.expectativaCurta}.` : "")});
    return selos.slice(0, 3).map((x) =>
      ({...x, porque: suavizarTaxaAlta(x.porque, selicDe(d))}));
  }
  /* Fato acima/abaixo do esperado: seta única, mesmo com "esperado"
     no título — já saiu, não é projeção. */
  if (tem("ipca","inflacao") && !emLinha) {
    if (tem("acima do esperado","acima das expectativas","veio acima",
            "surpreendeu para cima","surpresa para cima","mais forte que o esperado"))
      selo("pré","pressiona","Fato: inflação acima do esperado adia o corte da Selic; a curva tende a abrir e quem tem pré longo perde na marcação.");
    else if (tem("abaixo do esperado","abaixo das expectativas","veio abaixo",
            "surpreendeu para baixo","surpresa para baixo","mais fraca que o esperado","mais fraco que o esperado"))
      selo("pré","favorece","Fato: inflação abaixo do esperado abre espaço pra Selic cair; a curva tende a fechar e quem tem pré longo ganha na marcação.");
    if (selos.length) return selos.slice(0, 3).map((x) =>
      ({...x, porque: suavizarTaxaAlta(x.porque, selicDe(d))}));
  }
  /* Revisão do Focus é fato publicado, não projeção solta: a mediana
     mudou, e é isso que o selo marca (seta única). */
  if (tem("focus") && tem("eleva","elevou","sobe","subiu","aumenta","aumentou",
        "reduz","reduziu","corta","cortou","cai","caiu","revisa para cima",
        "revisa para baixo","revisou para cima","revisou para baixo")) {
    const sobeRev = tem("eleva","elevou","sobe","subiu","aumenta","aumentou",
      "revisa para cima","revisou para cima");
    if (tem("inflacao","ipca","selic","juros")) {
      if (sobeRev) {
        selo("pré","pressiona","Fato: revisão do Focus para cima (expectativa publicada) segura a Selic alta por mais tempo; a curva tende a abrir e quem tem pré longo perde na marcação.");
        if (tem("selic","juros"))
          selo("pós","favorece","Fato: Selic esperada maior na revisão do Focus mantém o rendimento do pós-fixado por mais tempo.");
      } else {
        selo("pré","favorece","Fato: revisão do Focus para baixo (expectativa publicada) abre espaço pra Selic cair; a curva tende a fechar e quem tem pré longo ganha na marcação.");
        if (tem("selic","juros"))
          selo("pós","pressiona","Fato: Selic esperada menor na revisão do Focus reduz o rendimento futuro do pós-fixado.");
      }
      return selos.slice(0, 3).map((x) =>
        ({...x, porque: suavizarTaxaAlta(x.porque, selicDe(d))}));
    }
    if (tem("pib","crescimento")) {
      selo("bolsa", sobeRev ? "favorece" : "pressiona",
        sobeRev ? "Fato: revisão do Focus para cima no crescimento eleva o lucro esperado das empresas; quem está em ações ganha."
                : "Fato: revisão do Focus para baixo no crescimento derruba o lucro esperado das empresas; quem está em ações perde.");
      return selos.slice(0, 3);
    }
  }
  if (!tem("bolsa deve","ibovespa deve","bolsa pode","ibovespa pode") &&
      (sobeTxt("ibovespa") || sobeTxt("bolsa") ||
       (tem("inicio positivo") && tem("ibovespa","bolsa"))))
    selo("bolsa","favorece","Fato: bolsa subindo no pregão, quem está em ações ganha.");
  if ((caiTxt("ibovespa") || caiTxt("bolsa")) &&
      !tem("bolsa deve","ibovespa deve","bolsa pode","ibovespa pode"))
    selo("bolsa","pressiona","Fato: bolsa caindo no pregão, quem está em ações perde.");
  if (caiTxt("dolar") && !tem("dolar deve","dolar pode"))
    selo("câmbio","pressiona","Fato: dólar caindo, quem tem dólar perde na conversão pra real.");
  if (sobeTxt("dolar") && !tem("dolar deve","dolar pode"))
    selo("câmbio","favorece","Fato: dólar subindo, quem tem dólar ganha na conversão pra real.");
  /* Fatos de curva/commodity/crédito (espelho do exportador). */
  /* DI misto ("curtas caem e longas sobem") é torção: ▲▼ sem lado. */
  const _di = tem("taxas dos dis","taxa dos dis","dos dis","juros futuros","taxas de juros futuros");
  const _diCai = _di && tem("recuam","recua","caem","cai","cedem","fecham em queda");
  const _diSobe = _di && tem("sobem","sobe","avancam","avanca","fecham em alta");
  if (_diCai && _diSobe)
    selos.push({classe:"pré",estado:"projecao",direcao:null,espera:null,
      porque:"Fato: curva torcendo — taxa curta e longa em direções opostas; o efeito no pré depende do prazo do título, por isso ▲▼ sem lado."});
  else if (_diCai)
    selo("pré","favorece","Fato: taxa de juro futuro recuando valoriza o pré travado na marcação.");
  else if (_diSobe)
    selo("pré","pressiona","Fato: taxa de juro futuro subindo derruba o preço do pré travado na marcação.");
  /* Petróleo: direção do próprio sujeito, não de outro do título
     ("Wall Street fecha em alta ... queda do petróleo"). */
  const _petAlta = /petroleo[^.;:]{0,30}\b(sobe|subiu|avanca|avancou|fecha em alta|fechou em alta|em alta)\b|\balta do petroleo\b/.test(t);
  const _petQueda = /petroleo[^.;:]{0,30}\b(cai|caiu|recua|recuou|fecha em queda|fechou em queda|em queda|em baixa)\b|\b(queda|baixa) do petroleo\b/.test(t);
  if (_petAlta && !_petQueda)
    selo("pré","pressiona","Fato: petróleo em alta pressiona combustível e inflação esperada; a curva tende a abrir e quem tem pré longo perde na marcação.");
  if (_petQueda && !_petAlta)
    selo("pré","favorece","Fato: petróleo em queda alivia combustível e inflação esperada; a curva tende a fechar e o pré travado valoriza na marcação.");
  if (tem("folego para emprestar","credito compensavel") && tem("bancos","credito"))
    selo("bolsa","favorece","Fato: regra que dá fôlego pros bancos emprestarem sustenta receita de crédito; quem está em ações de bancos ganha.");
  /* Fato com canal macro sem verbo de preço (auditoria 23/12:
     fiscal/reforma/tarifa/commodity saíam sem selo). Direção só
     do fato publicado; dois lados defensáveis = ▲▼ sem azul;
     opinião vaga ("pode comprometer", "desafios") segue sem selo.
     Espelho de selos_noticia no exportador. */
  const _agro = tem("soja","milho","trigo","cafe","acucar");
  if (_agro && !tem("deve","pode")) {
    if (tem("caem","cai","caiu","cairam","em queda","recuam","recua"))
      selo("pré","favorece","Fato: commodity de alimento em queda alivia o preço de comida e a inflação esperada; a curva tende a fechar e o pré travado valoriza na marcação.");
    else if (tem("sobem","sobe","subiu","subiram","em alta","avancam","avanca"))
      selo("pré","pressiona","Fato: commodity de alimento em alta pressiona o preço de comida e a inflação esperada; a curva tende a abrir e quem tem pré longo perde na marcação.");
  }
  if (tem("minerio de ferro") && !tem("deve","pode")) {
    if (tem("sobe","subiu","em alta","avanca","avancou"))
      selo("bolsa","favorece","Fato: minério em alta sustenta receita de exportação e de mineradora; quem está em ações ganha.");
    else if (tem("cai","caiu","em queda","recua","recuou"))
      selo("bolsa","pressiona","Fato: minério em queda derruba receita de exportação e de mineradora; quem está em ações perde.");
  }
  if (!tem("deve","pode","quer ","pretende")) {
    if (tem("arrecadacao") && tem("sobe","subiu","em alta","recorde","cresce","cresceu","aumenta","aumentou"))
      selo("pré","favorece","Fato: arrecadação maior reduz a necessidade de o governo se endividar; prêmio do prazo longo tende a cair e o pré travado valoriza.");
    else if (tem("arrecadacao") && tem("cai","caiu","em queda","recua","recuou"))
      selo("pré","pressiona","Fato: arrecadação menor aumenta a necessidade de o governo se endividar; prêmio do prazo longo tende a subir e quem tem pré longo perde na marcação.");
    if (tem("superavit primario","superavit do governo","superavit fiscal"))
      selo("pré","favorece","Fato: superávit primário reduz a trajetória da dívida; prêmio do prazo longo tende a cair e o pré travado valoriza.");
    if (tem("deficit primario") && tem("aumenta","aumentou","sobe","subiu","maior"))
      selo("pré","pressiona","Fato: déficit primário maior acelera a dívida; prêmio do prazo longo tende a subir e quem tem pré longo perde na marcação.");
    if (tem("corte de gastos","contencao de gastos","congelamento de gastos") &&
        tem("anuncia","anunciado","aprovado","aprova","decide","decidiu"))
      selo("pré","favorece","Fato: contenção de gasto decidida alivia a trajetória da dívida; prêmio do prazo longo tende a cair e o pré travado valoriza.");
    if (tem("inadimplencia","endividamento") && tem("sobe","subiu","em alta","aumenta","aumentou"))
      selo("bolsa","pressiona","Fato: endividamento/inadimplência subindo aumenta a perda de quem emprestou; ação de banco e de varejo sofre.");
    else if (tem("inadimplencia","endividamento") && tem("cai","caiu","em queda","recua","recuou"))
      selo("bolsa","favorece","Fato: endividamento/inadimplência caindo reduz a perda de quem emprestou; ação de banco e de varejo ganha.");
    if (tem("concessoes de credito","credito concedido") &&
        tem("sobem","sobe","subiu","em alta","cresce"))
      selo("bolsa","favorece","Fato: crédito sendo concedido sustenta consumo e receita de banco; quem está em ações ganha.");
  }
  /* IGP-M divulgado não é IPCA: canal é reajuste indexado/atacado,
     sem seta de corte da Selic inventada (espelho do exportador). */
  if (tem("igp-m","igp-di","igp-10") && !tem("deve","pode","espera","projecao","projeta")) {
    selos.push({classe: "pré", estado: "projecao", direcao: null, espera: null,
      porque: "Fato: IGP-M é o índice da FGV do atacado e dos aluguéis, não o IPCA da meta — mexe em reajuste indexado e é sinal de atacado pro Banco Central, sem decidir a Selic sozinho. Por isso ▲▼ sem lado."});
    return selos.slice(0, 3);
  }
  /* Desemprego divulgado (29/12: 5,0% sem selo): emprego forte
     sustenta renda/lucro (bolsa ▲) e segura o corte (pré ▼). */
  if (tem("desemprego","desocupacao") && !tem("deve","pode","espera","projecao","projeta")) {
    if (tem("cai","caiu","recua","recuou","menor taxa","menor da serie","minima")) {
      selo("bolsa","favorece","Fato: desemprego caindo sustenta renda e consumo; receita de varejo e banco ganha.");
      selo("pré","pressiona","Fato: emprego forte pressiona preço de serviços e segura o corte da Selic; a curva tende a abrir e quem tem pré longo perde na marcação.");
      return selos.slice(0, 3);
    }
    if (tem("sobe","subiu","avanca","avancou","maior taxa")) {
      selo("bolsa","pressiona","Fato: desemprego subindo corta renda e consumo; receita de varejo e banco sofre.");
      selo("pré","favorece","Fato: emprego fraco alivia a inflação de serviços e abre espaço pra Selic cair; o pré travado valoriza na marcação.");
      return selos.slice(0, 3);
    }
  }
  if (tem("bolsas","bolsa") && tem("mistas","mista","misto","mistos")) {
    selos.push({classe: "bolsa", estado: "projecao", direcao: null, espera: null,
      porque: "Fato: fechamento misto — parte das bolsas subiu, parte caiu; sem um lado dominante, fica ▲▼ sem lado."});
    return selos.slice(0, 3);
  }
  if (tem("varejo") && tem("risco","alertam","alerta","apertam caixa","recuperacoes")) {
    proj("bolsa", null, "Projeção: juro alto apertando o caixa do varejo pressionaria lucro e crédito do setor (▼ na bolsa); é alerta de analistas, sem número com base comparável — por isso sem azul.");
    return selos.slice(0, 3);
  }
  if (tem("salario minimo") && tem("decreto","confirma","reajuste","alta de","sobe","subiu","aumento")
      && !tem("deve","pode","quer ")) {
    selo("pré","pressiona","Fato: salário mínimo maior reajusta benefício do INSS e BPC e pressiona o gasto público; prêmio do prazo longo tende a subir e quem tem pré longo perde na marcação.");
    selo("bolsa","favorece","Fato: o mesmo reajuste sustenta renda e consumo das famílias; varejo e serviços sentem a favor.");
    return selos.slice(0, 3);
  }
  if (tem("imposto de exportacao") && tem("prorroga","prorrogado","mantem","mantido","confirma","publica")
      && !tem("deve","pode","estuda")) {
    selo("bolsa","pressiona","Fato: imposto de exportação mantido é custo pra quem exporta (petróleo e commodities); ação do setor sente.");
    selo("pré","favorece","Fato: a mesma prorrogação mantém receita do governo e alivia a necessidade de se endividar; prêmio do prazo longo tende a cair.");
    return selos.slice(0, 3);
  }
  /* Tarifa/proteção e reforma tributária: fato decidido ganha
     seta por classe; intenção/projeção fica ▲▼ sem azul. */
  const _retornaSelos = () => selos.slice(0, 3).map((x) =>
    ({...x, porque: suavizarTaxaAlta(x.porque, selicDe(d))}));
  if (tem("tarifa sobre import","tarifas sobre import","imposto de importacao",
          "proteger a industria","proteger industria","protecao a industria",
          "taxar importac","taxacao de importac")) {
    if (tem("prepara","estuda","quer ","pretende","planeja","pode","deve","avalia")) {
      proj("pré", null, "Projeção: proteção à indústria encareceria o importado e pressionaria preço e inflação (▼ no pré); é intenção declarada, sem decisão nem número com base comparável — sem azul.");
      proj("bolsa", null, "Projeção: a mesma proteção sustentaria a receita da indústria local (▲ na bolsa); intenção declarada não é fato, por isso ▲▼ sem azul.");
    } else {
      selo("pré","pressiona","Fato: tarifa/proteção decidida encarece o importado e pressiona preço e inflação; a curva tende a abrir e quem tem pré longo perde.");
      selo("bolsa","favorece","Fato: tarifa/proteção decidida sustenta a receita da indústria local; quem está em ações do setor ganha.");
    }
    return _retornaSelos();
  }
  if (tem("reforma tributaria","tributaria","cbs","ibs") &&
      tem("arrecadar","arrecadacao","aliquota","carga tributaria")) {
    proj("pré", null, "Projeção: arrecadação maior aliviaria a dívida e o prêmio do prazo longo (▲ no pré); sem base comparável coletada pra dizer se é mais que o esperado, sem azul.");
    proj("bolsa", null, "Projeção: o mesmo aumento é custo pra empresa e pode comprimir lucro (▼ na bolsa); sem o desenho final, ▲▼ sem azul.");
    return _retornaSelos();
  }
  /* Adiamento só sela como fato/acordo publicado; elogio ou
     opinião sobre o adiamento é opinião, sem selo. */
  if (tem("reforma tributaria","tributaria") &&
      tem("acordo por adiamento","adiamento segue valido",
          "adiamento aprovado","adiamento decidido",
          "adia a reforma","reforma tributaria adiada",
          "tributaria adiada")) {
    proj("pré", null, "Fato com dois lados: adiamento posterga a arrecadação nova e mantém a pressão sobre a dívida (▼ no pré); sem número com base comparável, sem azul.");
    proj("bolsa", null, "Fato com dois lados: adiamento alivia o custo de adaptação das empresas no curto prazo (▲ na bolsa); sem saber o desenho final, ▲▼ sem azul.");
    return _retornaSelos();
  }
  if (!expectativa) {
    /* Componente subindo pressionando a inflação: fato contra o
       pré (23/12, alimentos no IPCA-15); caindo aliviando, a favor. */
    if (tem("pressiona a inflacao","pressionam a inflacao",
            "pressiona inflacao","pressionam inflacao") &&
        tem("sobem","sobe","subiu","subiram","em alta","acelerou","acelera"))
      selo("pré","pressiona","Fato: componente da inflação subindo e pressionando o índice segura o corte da Selic; a curva tende a abrir e quem tem pré longo perde na marcação.");
    if (tem("alivia a inflacao","aliviam a inflacao",
            "alivia inflacao","aliviam inflacao") &&
        tem("caem","cai","caiu","cairam","recua","recuam","em queda",
            "desacelerou","desacelera"))
      selo("pré","favorece","Fato: componente da inflação caindo e aliviando o índice abre espaço pra Selic cair; o pré travado valoriza na marcação.");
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
      selo("pós","pressiona","Fato: Selic esperada menor reduz o rendimento futuro do pós-fixado.");
    }
    if (tem("selic sobe","selic subiu","eleva a selic","elevou a selic",
            "aumenta a selic","aumentou a selic","anuncia alta da selic")) {
      selo("pós","favorece","Fato: Selic maior aumenta o rendimento do pós-fixado.");
      selo("pré","pressiona","Fato: Selic maior puxa a curva, pré travado perde na marcação.");
    }
    if (tem("divida publica","divida bruta") &&
        !tem("arrecadacao","reduzir a divida","reduzir divida","quer ","pretende") &&
        tem("divida sobe","divida subiu","federal sobe","federal subiu","bruta sobe","bruta subiu","atinge recorde","atingiu recorde","divida aumenta","divida aumentou","divida recorde","divida atinge","divida atingiu","endividamento sobe","endividamento subiu")) {
      selo("pré","pressiona","Fato: dívida maior faz o investidor exigir juro maior pra emprestar ao governo por muitos anos. Juro longo maior derruba o preço de quem já tem título prefixado longo na marcação. Quem entra agora pega a taxa que só existe porque o juro está alto e realiza quando o ciclo virar.");
      selo("IPCA+","pressiona","Fato: dívida maior faz o investidor exigir juro real maior no IPCA+ longo. Taxa real maior derruba o preço de quem já tem IPCA+ longo na marcação. Quem entra agora trava inflação mais a taxa que só existe porque o juro está alto e realiza quando o ciclo virar.");
    }
    return selos.slice(0, 3).map((x) =>
      ({...x, porque: suavizarTaxaAlta(x.porque, selicDe(d))}));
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
    " Sem cenário base nesta edição.");
  if (tem("inflacao nos eua","inflacao dos eua","inflacao americana","juros nos eua","juros americanos"," fed ","fed eleva","fed corta")) {
    let espera = null, nota = agendaEfetiva(d).some((e) =>
        e.divulgado && /renda e gastos|pce/i.test(e.evento || ""))
      ? "já saiu: acima do esperado, puxa a taxa longa pra cima; abaixo, alivia. Sem o resultado no título, sem lado marcado."
      : "ainda não saiu: quando sair, pode puxar a taxa longa pra qualquer lado.";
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
      : " Sem cenário base nesta edição, por isso sem azul.";
    if (tri && baseDpf) { const _h = String(n.titulo||"").match(/em (20\d\d)/); const _pt = parseFloat(tri[1].replace(".","").replace(",",".")); const _cresc = isFinite(_pt) && dpf.valor_tri ? Math.round((_pt/dpf.valor_tri-1)*100) : null;
      notaBase = " Cenário base: " + baseDpf + "; projeção de " + tri[0] + (_h ? " em " + _h[1] : "") + (_cresc != null ? " (+" + _cresc + "% sobre o estoque de hoje)" : "") + ". Dívida nominal cresce com inflação e PIB: sem a trajetória que o mercado esperava, maior que hoje não diz se é pior que o esperado — por isso sem azul."; espera = null; }
    else if (espera && pctPib) notaBase = " Cenário base: " + baseDivida + "; projeção de " + pctPib[0] + " difere dela na direção do azul.";
    else if (espera && baseDivida) notaBase = " Cenário base: " + baseDivida + "; azul é a direção explícita do título.";
    else if (espera) notaBase = " Sem cenário base nesta edição.";
    const porquePre = "Projeção: se a dívida vier maior que o cenário base, o investidor vai exigir juro maior pra emprestar ao governo por muitos anos. Juro longo maior derruba o preço de quem já tem título prefixado longo na marcação (▼); menor que o base, o preço sobe e quem travou a taxa alta realiza quando o ciclo virar." + notaBase;
    const porqueIpca = "Projeção: se a dívida vier maior que o cenário base, o investidor vai exigir juro real maior no IPCA+ longo. Taxa real maior derruba o preço de quem já tem IPCA+ longo na marcação (▼); menor que o base, o preço sobe e quem travou inflação mais a taxa alta realiza quando o ciclo virar." + notaBase;
    proj("pré", espera, porquePre);
    proj("IPCA+", espera, porqueIpca);
  }
  if (tem("selic","juros") && !tem("eua","americanos"," fed ")) {
    if (tem("selic sobe","selic subir","selic deve subir","selic pode subir","alta da selic","elevar a selic","subir a selic","juros sobem","juros devem subir","alta de juros")) {
      proj("pós","favorece",comBase("Projeção: Selic maior aumentaria o rendimento do pós; azul é o lado projetado.", baseSelic));
      proj("pré","pressiona",comBase("Projeção: Selic maior puxaria a curva; azul é o lado projetado.", baseSelic));
    } else if (tem("selic cai","selic cair","selic deve cair","selic pode cair","deve cair para","corte","cortar a selic","juros caem","juros devem cair","queda de juros","reduzir a selic")) {
      proj("pré","favorece",comBase("Projeção: Selic menor valorizaria o pré travado; azul é o lado projetado.", baseSelic));
      proj("pós","pressiona",comBase("Projeção: Selic menor reduziria o rendimento do pós; azul é o lado projetado.", baseSelic));
    }
  }
  if (tem("ipca-15","ipca","inflacao") && !tem("eua","americana")) {
    let espera = null, nota = "quando sair, acima do esperado abre a curva e quem tem pré longo perde na marcação; abaixo, fecha e ganha.";
    if (tem("pode acelerar","deve acelerar","acelerar")) { espera = "pressiona"; nota = "a projeção publicada é de aceleração, que abriria a curva e faria quem tem pré longo perder na marcação."; }
    else if (tem("pode desacelerar","deve desacelerar","desacelerar")) { espera = "favorece"; nota = "a projeção publicada é de desaceleração, que fecharia a curva e faria quem tem pré longo ganhar na marcação."; }
    else if (tem("ipca-15") && exp["ipca-15"] && exp["ipca-15"].divulgado) {
      /* Prévia já divulgada: nada de "quando sair" nem azul depois
         do fato. Sem resultado no título, fica ▲▼ de mecanismo. */
      nota = "a prévia já saiu: acima do esperado, segura o corte da Selic e a curva abre (pré longo perde na marcação); abaixo, faz o contrário. Sem o resultado no título, sem lado marcado.";
    }
    else if (tem("ipca-15") && exp["ipca-15"] && isFinite(exp["ipca-15"].valor)) {
      /* Focus do IPCA cheio NÃO é consenso da prévia: comparar com
         o IPCA-15 anterior inventava direção (+0,48 p.p. falso).
         Sem azul; o número entra rotulado pelo que é. */
      const e = exp["ipca-15"];
      nota = "a referência do Focus é " + String(e.valor).replace(".", ",") +
        "% pro IPCA cheio do mês inteiro (" + e.rotulo + ") — não é consenso da prévia, por isso sem lado esperado marcado. Prévia forte segura o corte da Selic e a curva abre (pré longo perde na marcação); prévia fraca faz o contrário.";
    }
    proj("pré", espera, nota.includes("referência do Focus") ? "Projeção: inflação — " + nota : comBase("Projeção: inflação " + nota, baseIpca));
  }
  if (tem("dolar deve cair","dolar pode cair"))
    proj("câmbio","pressiona",comBase("Projeção: dólar menor reduziria o ganho de quem tem dólar; azul é o lado projetado.", basePtax));
  if (tem("dolar deve subir","dolar pode subir"))
    proj("câmbio","favorece",comBase("Projeção: dólar maior aumentaria o ganho de quem tem dólar; azul é o lado projetado.", basePtax));
  if (tem("bolsa deve subir","ibovespa deve subir","bolsa pode subir","ibovespa pode subir"))
    proj("bolsa","favorece",comBase("Projeção: bolsa maior beneficiaria quem está em ações; azul é o lado projetado.", baseIbov));
  if (tem("bolsa deve cair","ibovespa deve cair","bolsa pode cair","ibovespa pode cair"))
    proj("bolsa","pressiona",comBase("Projeção: bolsa menor prejudicaria quem está em ações; azul é o lado projetado.", baseIbov));
  if (tem("ormuz","petroleo") && tem("ameaca","restringir","risco","pode afetar","pode beneficiar","ataque"))
    proj("pré",null,"Projeção: choque de petróleo encareceria combustível e inflação e abriria a curva, com perda na marcação do pré longo; sem choque, o contrário. É risco publicado, não expectativa de mercado — por isso sem azul. Sem cenário base de preço do petróleo coletado para comparar.");
  return selos.slice(0, 3).map((x) =>
    ({...x, porque: suavizarTaxaAlta(x.porque, selicDe(d))}));
}
function caixaSelo(n, porque) {
  /* Porquê do selo é mecanismo e consequência. Fonte e hora já estão
     no rodapé da notícia — repetir aqui era redundância. Número só
     entra quando autoriza o azul, e quem põe é o proj() com a base. */
  return porque;
}
function noticiasHTML(d) {
  const cultura = /tributo a|festival|show |cinema|novela|futebol|recordar tv|triplica em reais|perde força em dólar/i;
  /* Branded content e fato corporativo solto (leilão de empresa,
     resultado de uma companhia) sem canal macro não é "o que
     importa hoje": só entra se o título traz o canal (juros,
     inflação, dólar, bolsa, fiscal). */
  const branded = /branded[- ]content|conteúdo patrocinado|conteudo patrocinado|publicidade|informe publicitário|publieditorial/i;
  const corporativo = /leilão|leilao|vence(m)? cargas|resultado (do|da) (trimestre|companhia|empresa)|lucro (da|do) [A-Z]|anuncia (compra|aquisição|fusão)/i;
  const canalMacro = /selic|ipca|infla|juros|dólar|dolar|ibovespa|bolsa|dívida|divida|pib|focus|fiscal|reforma tributária|câmbio|cambio|petróleo|petroleo/i;
  const diaNum = (n) => { const [dd, mm, aa] = String(n.data || "").split("/").map(Number);
    return aa ? aa * 10000 + mm * 100 + dd : 0; };
  const _gNum = String(d.gerado_em || "").match(/(\d{4})-(\d{2})-(\d{2})/);
  const hojeNum = _gNum ? Number(_gNum[1]) * 10000 + Number(_gNum[2]) * 100 + Number(_gNum[3])
    : Math.max(0, ...(d.noticias || []).map(diaNum));
  /* Relevância numérica da curadoria manda na ordem quando existe
     (relevancia_num do exportador novo; relevancia numérica em JSON
     futuro). Texto de impacto não é número e não pontua. */
  const relNum = (n) => {
    const v = Number(n.relevancia_num ?? (typeof n.relevancia === "number" ? n.relevancia : NaN));
    return Number.isFinite(v) ? Math.min(12, Math.max(0, v)) : 0;
  };
  /* Intraday de mercado velho (publicado há mais de 6h ou em dia
     anterior ao da edição) não lidera nem se repete: contradiz o
     fechamento (22/12: dólar cai/sobe/recua, todos de ontem). */
  const intradayVelho = (n) => {
    if (!/(dólar|dolar|ibovespa|bolsa|juros futuros).{0,60}(sobe|cai|recua|avança|fecha|oscila|vira|alta|queda|recuo)|(sobe|cai|recua|avança|fecha|oscila).{0,40}(dólar|dolar|ibovespa|bolsa)/i
        .test(n.titulo || "")) return false;
    const pub = n.publicado_em ? Date.parse(n.publicado_em) : NaN;
    const ger = d.gerado_em ? Date.parse(d.gerado_em) : NaN;
    if (Number.isFinite(pub) && Number.isFinite(ger))
      return ger - pub > 6 * 3600000;
    return idadeDiasRef(n) >= 1;
  };
  const idadeDiasRef = (n) => {
    const a = diaNum(n); if (!a) return 99;
    const g = String(d.gerado_em || "").match(/(\d{4})-(\d{2})-(\d{2})/);
    if (!g) return 99;
    const gerNum = Number(g[1]) * 10000 + Number(g[2]) * 100 + Number(g[3]);
    const toMs = (x) => Date.UTC(Math.floor(x / 10000),
      Math.floor(x / 100) % 100 - 1, x % 100);
    return Math.round((toMs(gerNum) - toMs(a)) / 86400000);
  };
  /* Frescor é tier (Wallace 22/12: últimas e mais importantes):
     fato de hoje sempre acima de ontem; Agência (+6) só desempata
     dentro do dia. Liveblog e notícia de serviço não lideram. */
  const servico = (n) => /malha fina|lote (da|de) restitui|consulta a lote|vale mais a pena|viagens de férias|cartão de crédito ou débito/i
    .test(n.titulo || "");
  const pontos = (n) => (diaNum(n) === hojeNum ? 30 : idadeDiasRef(n) === 1 ? 10 : 0)
    + (/agência brasil/i.test(n.fonte || "") ? 6 : 0)
    + (selosNoticia(n, d).length ? 2 : 0)
    + Math.min(6, relNum(n) / 2)
    - (/\bao vivo\b|liveblog/i.test(n.titulo || "") ? 8 : 0)
    - (servico(n) ? 14 : 0)
    /* Sem canal macro mapeado é ruído (22/12: geopolítica China/EUA
       liderou a lista): nunca no topo entre comparáveis. */
    - (n.categoria === "sem_canal_mapeado" ? 14 : 0)
    - (intradayVelho(n) ? 30 : 0)
    - (idadeDiasRef(n) >= 2 ? 20 : 0);
  /* Teto de idade do "hoje": notícia de 3+ dias atrás não disputa
     com fato de hoje (16/12 no topo em 21/12 era velha). */
  const geradoNum = (() => { const g = String(d.gerado_em || "");
    const m = g.match(/(\d{4})-(\d{2})-(\d{2})/);
    return m ? Number(m[1]) * 10000 + Number(m[2]) * 100 + Number(m[3]) : hojeNum; })();
  const idadeDias = (n) => {
    const a = diaNum(n); if (!a || !geradoNum) return 99;
    const toMs = (x) => Date.UTC(Math.floor(x / 10000), Math.floor(x / 100) % 100 - 1, x % 100);
    return Math.round((toMs(geradoNum) - toMs(a)) / 86400000);
  };
  /* Prévia vencida fora da lista: IPCA-15 já divulgado (agenda
     efetiva, inclusive derivado do relógio) e título ainda em modo
     prévia ("deve/pode/espera/sai hoje") é notícia velha disfarçada.
     Fato do resultado (veio/acima/abaixo/em linha) fica. */
  const previaVencida = (n) => {
    const exp15 = expectativasAgenda(d)["ipca-15"];
    if (!exp15 || !exp15.divulgado) return false;
    const t = String(n.titulo || "").toLowerCase()
      .normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    if (!/ipca-15|previa da inflacao/.test(t)) return false;
    if (/veio|acima do esperado|abaixo do esperado|em linha|resultado|sobe \d|cai \d|fica em|fecha em/.test(t))
      return false;
    return /deve|pode|espera|projeta|aguarda|antes|sai hoje|sera divulgad|no radar|de olho/.test(t);
  };
  let itens = (d.noticias || [])
    .filter((n) => !previaVencida(n))
    .filter((n) => idadeDias(n) <= 2)
    .filter((n) => !branded.test(`${n.titulo || ""} ${n.resumo || ""} ${n.fonte || ""} ${n.url || ""}`))
    .filter((n) => !/\/(esportes|futebol)\//i.test(n.url || ""))
    .filter((n) => !corporativo.test(n.titulo || "") || canalMacro.test(n.titulo || ""))
    /* Saúde pública e corporativo de uma empresa sem canal macro
       fora, mesmo em JSON já publicado (Mpox no topo, 22/12 noite);
       "dívida"/"inflação"/"crédito" soltos não escapam. */
    .filter((n) => !/fiscalizad|inmetro/i.test(`${n.titulo || ""} ${n.resumo || ""}`))
    .filter((n) => !(/mpox|vacinação|vacinacao|doença infecciosa|hospitalizad|dengue|alonga dívida|recuperação judicial|eleva notas|avaliação de crédito d[aeo]|seguro de vida|como participar da promoção|carta de crédito em caso de|share no varejo/i
        .test(n.titulo || "")
      && !/selic|copom|ipca|focus|fiscal|arcabouço|arrecadação|reforma tributária|pib|dívida pública|dívida bruta/i
        .test(n.titulo || "")))
    .filter((n) => !cultura.test(n.titulo || "") ||
            /imposto|taxa|orçamento|orcamento/i.test(n.titulo || ""))
    .filter((n) => selosNoticia(n, d).length || pontos(n) >= 13 ||
            /selic|ipca|infla|juros|dólar|dolar|ibovespa|bolsa|dívida|divida|pib|focus|reforma tributária/i.test(n.titulo || ""))
    /* Acordo tributário municipal/corporativo sem canal macro fora
       (Terra Santa, 22/12), mesmo em JSON já publicado. */
    .filter((n) => !(/acordo tributário|desconto de \d+% sobre (a )?dívida|prefeitura|câmara municipal|dívida municipal/i
        .test(n.titulo || "")
      && !/reforma tributária|arrecadação federal|receita federal|arcabouço|fiscal|selic|ipca|focus/i
        .test(n.titulo || "")))
    .map((n, i) => [n, i])
    .sort((a, b) => pontos(b[0]) - pontos(a[0]) || diaNum(b[0]) - diaNum(a[0]) || a[1] - b[1])
    .map(([n]) => n);
  /* Dedup temática e intraday velho único, também na defesa do
     front: STF/reforma em capítulos entra uma vez (o mais
     recente); intraday velho, no máximo um, no fim da lista. */
  {
    /* Ruído sem canal sai quando há fato com canal (defesa pra JSON
       já publicado, antes da curadoria nova). */
    if (itens.some((n) => n.categoria !== "sem_canal_mapeado"))
      itens = itens.filter((n) => n.categoria !== "sem_canal_mapeado");
    const stf = itens.filter((n) => /reforma tributária/i.test(n.titulo || "")
      && /\bstf\b|toffoli|dino|fux|plenário|supremo/i.test(n.titulo || ""));
    if (stf.length > 1) {
      const manter = stf.slice().sort((a, b) =>
        String(b.publicado_em || b.data).localeCompare(
          String(a.publicado_em || a.data)))[0];
      itens = itens.filter((n) => !stf.includes(n) || n === manter);
    }
    /* Mesmo fato intraday em duas fontes entra uma vez (dólar
       sobe CNN + InfoMoney no mesmo pregão). */
    for (const reTema of [/dólar|dolar/i, /ibovespa (futuro|hoje)/i]) {
      const mesmo = itens.filter((n) => reTema.test(n.titulo || "")
        && /sobe|cai|recua|avança|fecha|oscila|alta|queda|baixa/i.test(n.titulo || ""));
      if (mesmo.length > 1) {
        const manter = mesmo[0]; // já ordenado por pontos
        itens = itens.filter((n) => !mesmo.includes(n) || n === manter);
      }
    }
    const velhos = itens.filter(intradayVelho);
    if (velhos.length > 1) {
      const manter = velhos.slice().sort((a, b) =>
        String(b.publicado_em || b.data).localeCompare(
          String(a.publicado_em || a.data)))[0];
      itens = itens.filter((n) => !velhos.includes(n) || n === manter);
    }
    itens = itens.slice(0, 12);
  }
  /* Agência Brasil é a fonte principal: presente na seleção, abre a
     lista; o restante mantém a ordem de relevância. */
  const _agIdx = itens.findIndex((n) => /agência brasil/i.test(n.fonte || "")
    && !servico(n) && n.categoria !== "sem_canal_mapeado"
    && canalMacro.test(n.titulo || ""));
  /* Principal entre comparáveis: Agência só abre se for do mesmo
     dia do topo e estiver perto dele em pontos — Agência de ontem
     ou de serviço não enterra fato fresco de hoje. */
  if (_agIdx > 0 && idadeDias(itens[_agIdx]) === idadeDias(itens[0])
      && pontos(itens[0]) - pontos(itens[_agIdx]) <= 3)
    itens.unshift(itens.splice(_agIdx, 1)[0]);
  if (!itens.length) return "";
  const render = (n) => {
    const titulo = glossar(n.titulo_curto || n.titulo);
    const resumo = resumoCurto(n);
    const selos = selosNoticia(n, d).map((x0) => {
      const x = {...x0, porque: caixaSelo(n, x0.porque)};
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
    // data rotula hoje/ontem a partir de n.data, sem inventar hora.
    // "Há X" calculado no navegador; publicado no futuro (>10 min)
    // cai pra só-data: relógio errado não vira frescor.
    const rotuloData = () => {
      const m = String(n.data || "").match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
      if (!m) return data;
      const pa = Object.fromEntries(new Intl.DateTimeFormat("pt-BR",
        {timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit",
         day: "2-digit"}).formatToParts(new Date())
        .map((p) => [p.type, p.value]));
      const dias = Math.round((Date.UTC(pa.year, pa.month - 1, pa.day) -
        Date.UTC(+m[3], +m[2] - 1, +m[1])) / 86400000);
      return dias === 0 ? "hoje" : dias === 1 ? "ontem" : data;
    };
    let quando = rotuloData();
    const pub = n.publicado_em ? new Date(n.publicado_em) : null;
    if (pub && !isNaN(pub) && pub - Date.now() <= 10 * 60000) {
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
  return `<div class="card"><h2>O que importa hoje</h2><div class="legenda-selos"><span class="sobe">▲</span> a favor da posição · <span class="cai">▼</span> contra (fato) · ▲▼ sem direção (projeção ou fato de dois lados) · <span class="seta-espera">▲</span> azul = lado esperado · toque no selo: porquê</div>` +
    itens.slice(0, 6).map(render).join("") +
    (resto.length ? `<details class="ver-mais"><summary>Ver mais ${resto.length} notícias</summary>${resto.map(render).join("")}</details>` : "") +
    `</div>`;
}
const EVENTO_SIMPLES = [
  [/IGP-M/i, "IGP-M — atacado e aluguéis (FGV)"],
  [/INPC/i, "INPC — inflação da cesta de menor renda"],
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
  if (/desemprego/i.test(e.evento || "") && /europa|euro/i.test(e.regiao || e.evento || ""))
    return "Desemprego na Europa";
  if (/pmi/i.test(e.evento || "") && !/china/i.test(e.regiao || e.evento || ""))
    return "PMI — atividade" + (e.regiao ? ` (${e.regiao})` : "");
  for (const [re, rot] of EVENTO_SIMPLES) if (re.test(e.evento || "")) return rot;
  let nome = String(e.evento || "").replace(/\s*\((IBGE|BEA|BCB|Eurostat|FGV|Tesouro|MTE|Fed)\)\s*/g, "").trim();
  const pais = {EUA: " nos EUA", China: " na China", Europa: " na Europa"}[e.regiao];
  if (pais && !nome.toLowerCase().includes(pais.trim().split(" ").pop().toLowerCase()))
    nome += pais;
  return nome;
}
function porqueImporta(e) {
  const t = String(e.evento || "").toLowerCase();
  if (/ipca-15/.test(t)) return "é a prévia do IPCA: antecipa a inflação do mês e mexe na expectativa de quando a Selic cai";
  if (/copom/.test(t)) return "decide a Selic e o tom do comunicado move a curva inteira";
  if (/igp/.test(t)) return "acima do esperado, o reajuste de aluguel e contrato fica maior e o sinal de atacado reforça a cautela com a Selic";
  if (/inpc/.test(t)) return "reajusta benefício e salário, sem decidir a Selic sozinho";
  if (/hicp/.test(t)) return "é a régua do Banco Central Europeu: forte, segura o alívio do juro global e pressiona dólar e curva aqui";
  if (/cpi/.test(t)) return "é a régua do Fed: forte, segura o corte lá fora e pressiona dólar e juro longo aqui";
  if (/precos ao produtor|ppi/.test(t)) return "preço na fábrica antecede a inflação ao consumidor e segura o alívio do juro lá fora";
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
  [/igp/i, "Índice da FGV puxado pelo preço no atacado; corrige aluguel e contrato. Não é o IPCA da meta nem corrige IPCA+."],
  [/inpc/i, "Inflação da cesta de menor renda (IBGE); reajusta benefício e salário. Não é o IPCA da meta."],
  [/crédito|credito/i, "Nota do Banco Central sobre crédito: quanto se empresta, a que taxa e quanto está atrasado."],
  [/fiscais/i, "Contas do setor público (Banco Central): resultado primário e dívida bruta do mês."],
  [/primário|primario/i, "Receita menos despesa do governo central, antes dos juros da dívida (Tesouro Nacional)."],
  [/ata/i, "Registro da reunião de juros: o tom sobre os próximos passos, sem decisão nova."],
];
/* Cenário acima/abaixo de evento futuro de alto impacto (23/12):
   espelho de agenda_cenario no exportador, para JSON antigo sem o
   campo. Curto, condicional e do indicador — mecanismo e
   consequência para o Brasil/cliente, sem prometer direção de
   preço e sem repetir o fato da manchete. Base declarada:
   consenso, projeção de casa, referência de outra série ou, sem
   consenso público, o anterior como comparável. */
function cenarioAgenda(e) {
  if (e.divulgado || !/alto/i.test(e.impacto || "")) return null;
  if (/estatísticas fiscais|estatisticas fiscais/i.test(e.evento || ""))
    return {base: e.anterior_curto ? "anterior" : "sem_base",
      rotulo_acima: "Pior que o esperado",
      rotulo_abaixo: "Melhor que o esperado",
      acima: "Dívida bruta/primário do setor público piores que o contexto confirmam a trajetória da dívida: prêmio do prazo longo tende a subir e o pré longo perde na marcação",
      abaixo: "Dívida/primário melhores que o contexto aliviam a trajetória: prêmio do prazo longo tende a cair e quem travou taxa longa ganha na marcação"};
  if (e.cenario && e.cenario.acima && e.cenario.abaixo) return e.cenario;
  const t = String(e.evento || "").toLowerCase()
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const reg = String(e.regiao || "").toLowerCase()
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const fora = !["", "br", "brasil"].includes(reg);
  const esp = String(e.expectativa_curta || "").toLowerCase()
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const base = (/^sem consenso|^sem numero/.test(esp) || !esp)
    ? (e.anterior_curto ? "anterior" : "sem_base")
    : /projecao/.test(esp) ? "projecao"
    : (/^referencia/.test(esp) || /focus/.test(esp)) ? "referencia"
    : "consenso";
  let rotulo_acima = "", rotulo_abaixo = "";
  const par = (acima, abaixo) => ({acima, abaixo, base,
    rotulo_acima, rotulo_abaixo});
  if (/ata/.test(t) && /fomc/.test(t)) {
    rotulo_acima = "Tom duro"; rotulo_abaixo = "Tom brando";
    return par("Fed sinalizando juro alto por mais tempo tende a manter dólar e juro americano pressionados; aqui, real e juro longo sentem primeiro",
      "Fed mais perto de cortar tende a aliviar dólar e juro americano; aqui, abre espaço para a curva fechar e quem travou taxa ganhar na marcação");
  }
  if (/ata/.test(t) && /copom|banco central/.test(t)) {
    rotulo_acima = "Tom duro"; rotulo_abaixo = "Tom brando";
    return par("Banco Central preocupado com inflação segura a Selic alta por mais tempo: pós-fixado segue pagando bem e a curva tende a abrir",
      "Banco Central mais confortável abre espaço para corte mais cedo: a curva tende a fechar e quem travou taxa ganha na marcação");
  }
  if (/copom/.test(t) || (/selic/.test(t) && !/focus/.test(t)))
    return par("Selic maior ou tom mais duro que o esperado mantém o pós-fixado pagando o juro alto por mais tempo; a curva tende a abrir e o pré longo perde na marcação",
      "Corte ou tom mais brando que o esperado tende a fechar a curva: quem travou taxa ganha na marcação, e o pós-fixado passa a render menos daqui para frente");
  if (/focus/.test(t))
    return par("Revisão de inflação e Selic para cima segura o corte esperado e tende a abrir a curva",
      "Revisão para baixo abre espaço para corte mais cedo e tende a fechar a curva");
  if (/igp/.test(t))
    return par("Reajuste de aluguel e contrato indexado tende a ficar maior e o sinal de preço no atacado reforça a cautela do Banco Central com a Selic",
      "Reajuste indexado menor e menos pressão de atacado aliviam um canal de inflação que o Banco Central acompanha");
  if (!fora && /ipca|inpc|inflacao/.test(t))
    return par("O Banco Central demora mais a baixar a Selic: a curva tende a abrir, o pré longo perde na marcação e o pós-fixado segue pagando o juro alto",
      "Abre espaço para corte da Selic mais cedo: a curva tende a fechar e quem travou taxa ganha na marcação; no mês, o IPCA+ corrige menos");
  if (/renda e gastos|pce|cpi/.test(t) || (fora && /inflacao/.test(t) && /eua/.test(reg)))
    return par("Inflação de serviços americana forte faz o Fed demorar a cortar: juro americano e dólar tendem a subir, pressionando real e juro longo aqui",
      "Inflação americana mais fraca alivia juro americano e dólar; aqui, abre espaço para a curva fechar");
  if (/hicp/.test(t) || (fora && /inflacao/.test(t)))
    return par("O Banco Central Europeu demora a aliviar: euro e juro global mais pressionados pesam no apetite por risco e no dólar aqui",
      "Inflação europeia mais fraca alivia o juro global e o apetite por risco; o canal para cá é dólar e fluxo");
  if (/precos ao produtor|ppi/.test(t))
    return par("Preço na fábrica subindo antecede inflação ao consumidor e segura o alívio do juro lá fora; aqui, dólar e juro longo sentem",
      "Preço na fábrica cedendo reduz a pressão futura sobre a inflação ao consumidor e o juro lá fora");
  if (/primario|fiscal|fiscais|divida|resultado do governo/.test(t)) {
    rotulo_acima = "Pior que o esperado";
    rotulo_abaixo = "Melhor que o esperado";
    return par("Déficit maior ou dívida subindo mais rápido faz o investidor cobrar prêmio maior pelo prazo longo: a curva tende a abrir, o dólar fica pressionado e o pré longo perde na marcação",
      "Conta melhor que o esperado alivia o prêmio fiscal: a curva tende a fechar e quem travou taxa longa ganha na marcação");
  }
  if (!fora && /desemprego|pnad/.test(t))
    return par("Desemprego maior esfria renda e consumo e alivia a inflação de serviços, abrindo espaço para a Selic cair; o outro lado é varejo e banco com cliente mais apertado",
      "Desemprego menor é emprego forte: sustenta renda, consumo e inflação de serviços, e segura o corte da Selic");
  if (/caged/.test(t) || (!fora && /emprego formal/.test(t)))
    return par("Mais vagas formais sustentam renda e consumo e a inflação de serviços, segurando o corte da Selic",
      "Menos vagas esfriam renda e consumo e aliviam a inflação de serviços, abrindo espaço para a Selic cair");
  if (fora && /desemprego|payroll|emprego/.test(t))
    return par("Mercado de trabalho fraco lá fora aproxima corte de juro do banco central de lá e tende a aliviar dólar e juro global aqui",
      "Emprego forte lá fora segura o juro de lá alto por mais tempo e tende a pressionar dólar e juro longo aqui");
  if (/pmi/.test(t) && /china/.test(reg + t))
    return par("Atividade chinesa mais forte sustenta demanda por minério e exportação brasileira: ajuda Vale, bolsa e real",
      "Atividade chinesa fraca pesa em minério e exportação: Vale e real sentem primeiro");
  if (/pmi/.test(t))
    return par("Atividade expandindo sustenta lucro e apetite por risco; o canal para cá é dólar e fluxo",
      "Atividade contraindo pesa em lucro e apetite por risco; o canal para cá é dólar e fluxo");
  if (!fora && /servicos|pms/.test(t))
    return par("Serviço forte é o que mais pressiona a inflação persistente: segura a Selic alta por mais tempo",
      "Serviço fraco alivia a inflação persistente e abre espaço para a Selic cair, mas pesa em renda e lucro");
  if (!fora && /varejo|pmc/.test(t))
    return par("Consumo forte sustenta varejo e arrecadação, mas também a inflação de serviços que segura a Selic",
      "Consumo fraco alivia a pressão de preço e abre espaço para a Selic cair, mas pesa em varejo e crédito");
  if (!fora && /industria|pim/.test(t))
    return par("Indústria reagindo sustenta emprego e lucro do setor; sozinha, não muda a Selic — o conjunto da atividade muda",
      "Indústria fraca confirma atividade esfriando e alivia a pressão para manter a Selic alta");
  if (!fora && /ibc|pib|atividade/.test(t))
    return par("Atividade forte sustenta lucro das empresas e arrecadação, mas segura o corte da Selic",
      "Atividade fraca abre espaço para a Selic cair e a curva fechar, mas pesa em lucro e arrecadação");
  if (/credito|inadimpl/.test(t))
    return par("Crédito mais caro ou atraso subindo pesa em consumo e no risco de quem emprestou: crédito privado precisa pagar prêmio maior para compensar",
      "Crédito e atraso cedendo aliviam consumo e o risco de quem emprestou; o prêmio do crédito privado tende a ficar menos exigente");
  if (/comercio internacional|balanca|conta corrente|exporta/.test(t))
    return par("Saldo externo maior é mais dólar entrando e tende a segurar o câmbio",
      "Saldo externo menor é menos dólar entrando e tende a pressionar o câmbio");
  if (fora && /pib|gdp|industrial|producao|varejo|consumo/.test(t))
    return par("Atividade forte lá fora sustenta apetite por risco e exportação brasileira, mas pode segurar o juro de lá alto; o canal para cá é dólar e fluxo",
      "Atividade fraca lá fora pesa em apetite por risco e exportação; o canal para cá é dólar e fluxo");
  if (/fomc|fed|bce|ecb|politica monetaria/.test(t))
    return par("Juro lá fora alto por mais tempo tende a manter dólar e juro global pressionados; aqui, real e juro longo sentem",
      "Alívio do juro lá fora tende a aliviar dólar e juro global; aqui, abre espaço para a curva fechar");
  return par("Surpresa para cima tende a mexer primeiro em juro e dólar, pelo canal do dado; o tamanho depende da distância para a base ao lado",
    "Surpresa para baixo tende a mexer primeiro em juro e dólar, pelo canal do dado; o tamanho depende da distância para a base ao lado");
}
function cenarioAgendaHTML(e) {
  const c = cenarioAgenda(e);
  if (!c) return "";
  const rot = (padrao, custom) => custom || padrao;
  const espSemConsenso = /^sem consenso/i.test(String(e.expectativa_curta || ""));
  const [ra, rb, nota] = c.base === "anterior"
    ? ["Acima do anterior", "Abaixo do anterior",
       espSemConsenso ? "" : "Sem consenso público: a leitura é contra o anterior."]
    : c.base === "sem_base"
    ? ["Mais forte que o contexto", "Mais fraco que o contexto",
       espSemConsenso ? "Sem anterior comparável pra comparar."
         : "Sem consenso público nem anterior comparável pra comparar."]
    : c.base === "projecao"
    ? ["Acima da projeção", "Abaixo da projeção", ""]
    : c.base === "referencia"
    ? ["Acima da referência", "Abaixo da referência",
       "Referência de outra série, não é consenso deste dado."]
    : ["Acima do esperado", "Abaixo do esperado", ""];
  return `<div class="ag-cenario">${nota ? `<span class="ag-cenario-base">${esc(nota)}</span>` : ""}<span><b>${esc(rot(ra, c.rotulo_acima))}:</b> ${esc(c.acima)}.</span><span><b>${esc(rot(rb, c.rotulo_abaixo))}:</b> ${esc(c.abaixo)}.</span></div>`;
}
function agendaHTML(d) {
  const todos = agendaEfetiva(d)
    .filter((e) => !/monthly report|economic benefits/i.test(e.evento || ""));
  const itens = todos.slice(0, 5);
  /* Alto impacto além das 5 primeiras linhas não some: entra atrás
     de um clique, com o cenário, sem alongar a agenda dos outros
     dias (23/12: PNAD/primário de 29/12 ficavam fora da tela). */
  const extras = todos.slice(5)
    .filter((e) => !e.divulgado && /alto/i.test(e.impacto || "")
      && (e.dias ?? 99) <= 14)
    .slice(0, 6);
  const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, t]));
  if (!itens.length) return "";
  const dias = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
  const linha = (e) => {
    const [dia, mes, ano] = String(e.data || "").split("/").map(Number);
    const semana = dia ? dias[new Date(ano, mes - 1, dia).getDay()] : "";
    let ant = e.anterior_curto || "";
    /* Pós-divulgação o tile já pode trazer o resultado como valor
       atual: derivar "anterior" dele repetiria o fato. */
    if (!ant && !e.divulgado) {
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
    /* Referência de outra série (Focus IPCA cheio na prévia, Focus
       fim de ano no Copom) não é "esperado": coluna vira
       "Referência" e o número vem rotulado (Wallace 22/12). */
    const ehReferencia = /^referência/i.test(String(esp || ""))
      || /focus ipca cheio|focus fim de ano|focus pib no ano/i
        .test(String(e.expectativa_curta || ""));
    let [espValor, ...espRef] = String(esp || "").split(" · ");
    if (ehReferencia) {
      const mRef = String(esp).match(/^(?:referência\s+)?(.+?):\s*([\d.,]+%)/i)
        || String(esp).match(/^([\d.,]+%)\s*·\s*(.+)$/);
      if (mRef && /%/.test(mRef[2] || "")) { espValor = mRef[2]; espRef = [mRef[1]]; }
      else if (mRef) { espValor = mRef[1]; espRef = [mRef[2]]; }
    }
    const temNum = Boolean(ant || espValor || e.divulgado);
    /* Variação esperado vs. anterior, como no protótipo aprovado:
       sinal sempre, cor só na direção (verde subiu, vermelho caiu). */
    let delta = "";
    /* Esperado de outra série (Focus IPCA cheio na linha do
       IPCA-15) não gera delta contra o anterior da prévia: era o
       +0,48 p.p. falso. Delta só entre comparáveis. */
    const espOutraSerie = /focus ipca cheio|focus fim de ano|focus pib no ano/i
      .test(String(e.expectativa_curta || ""));
    if (!espOutraSerie && antN != null && espN != null && espN !== antN) {
      const dif = espN - antN;
      delta = `<span class="ag-delta ${dif > 0 ? "sobe" : "cai"}">${dif > 0 ? "▲ +" : "▼ -"}${fmt(Math.abs(dif))} p.p. <span class="ag-delta-lab">vs anterior</span></span>`;
    }
    /* Anterior e esperado lado a lado, cada um na sua coluna, numa
       linha só — igual ao protótipo aprovado (Opção 1). Sem número,
       travessão discreto na coluna; no mobile o bloco some. */
    const espRefTxt = (ehReferencia
      ? espRef.join(" · ").replace(/\s*\(não é consenso[^)]*\)/gi, "")
        + (/ipca-15/i.test(e.evento || "")
          ? " — mês cheio, não é consenso da prévia"
          : /copom|selic/i.test(e.evento || "")
            ? " — não é consenso da decisão" : "")
      : espRef.join(" · "));
    /* Linha sem número: sem travessão feio nas colunas — a
       consequência ocupa a largura. Grade terminal aprovada fica
       nas linhas com número. */
    /* Número com rótulo ("PCE núcleo +0,3% m/m"): rótulo pequeno em
       cima, valor numa linha só — fontes conversando, sem empilhar
       palavra por palavra na coluna estreita (Wallace 22/12 noite). */
    const numFmt = (txt, cls) => {
      if (!txt) return "";
      if (/^sem consenso/i.test(txt)) return `<div class="ag-v sem-consenso">${esc(txt)}</div>`;
      const m = String(txt).match(/^([^\d+\-−]*?)\s*([+\-−]?\d[\d.,]*\s*%.*)$/);
      if (m && m[1].trim()) return `<div class="ag-vlab">${esc(m[1].trim())}</div><div class="ag-v ${cls}">${esc(m[2].trim())}</div>`;
      return `<div class="ag-v ${cls}">${esc(txt)}</div>`;
    };
    /* Três colunas sempre, na mesma semântica (auditoria 23/12:
       o cabeçalho desktop virava "Resultado" pra coluna inteira
       se qualquer item tivesse saído, e projeção futura caía sob
       ele): Anterior | Esperado (consenso/projeção rotulada com
       a fonte; referência de outra série vem rotulada como
       referência, não como esperado) | Resultado (só divulgado;
       futuro mostra travessão). */
    /* Agenda divulgada sem resultado, mas a notícia da mesma
       edição traz o número (PCE 23/12): agenda e notícias não
       se contradizem — resultado vem do título, rotulado. */
    let resultadoCurto = e.resultado_curto || "";
    if (e.divulgado && !resultadoCurto && /renda e gastos|pce/i.test(e.evento || "")) {
      const notPce = (d.noticias || []).find((n) =>
        /pce/i.test(n.titulo || "") && /[\d.,]+\s*%/.test(n.titulo || ""));
      const mPce = notPce && String(notPce.titulo).match(/pce[^0-9]{0,30}([+\-−]?[\d.,]+\s*%)/i);
      if (mPce) resultadoCurto = `PCE núcleo ${mPce[1].replace(/\s+/g, "")} no mês`;
    }
    const resPartes = String(resultadoCurto || "").split(" · ");
    /* Barra de surpresa neutra (Trading Economics: realizado −
       esperado em barra curta): só divulgado com consenso/
       projeção com fonte e números comparáveis (% único dos dois
       lados). Comprimento = |surpresa| em % do esperado, teto
       100%; cor neutra, seta diz o lado — surpresa não é bom/ruim
       por si, depende do dado. */
    const surpresaHTML = (() => {
      if (!e.divulgado || ehReferencia || !espValor ||
          !resultadoCurto) return "";
      const comFonte = espRefTxt ||
        /consenso|projeção|projecao/i.test(
          String(e.expectativa_curta || "") + " " +
          String(e.expectativa || ""));
      const pctUnico = (t) => /^[+\-−]?\d[\d.,]*\s*%$/.test(
        String(t || "").trim());
      if (!comFonte || !pctUnico(espValor) ||
          !pctUnico(resPartes[0])) return "";
      const espN2 = parseNum(espValor), resN = parseNum(resPartes[0]);
      if (espN2 == null || resN == null || espN2 === 0) return "";
      const dif = resN - espN2;
      const largura = Math.min(100, Math.abs(dif / espN2) * 100);
      const rot = dif === 0 ? "em linha com o esperado"
        : `${dif > 0 ? "▲ +" : "▼ -"}${fmt(Math.abs(dif))} p.p. vs esp.`;
      return `<div class="ag-surpresa" title="surpresa = resultado menos esperado; barra = tamanho da surpresa em % do esperado"><span class="ag-surpresa-barra"><i style="width:${largura.toFixed(0)}%"></i></span><span class="ag-surpresa-rot">${esc(rot)}</span></div>`;
    })();
    const espRefFinal = ehReferencia && espRefTxt
      ? `referência: ${espRefTxt}` : espRefTxt;
    const numeros = (temNum || e.divulgado) ? `<div class="ag-nums-m">
      <div class="ag-num"><span class="ag-lab">Anterior</span>${ant ? numFmt(ant, "dim") : `<div class="ag-v dim">—</div>`}${anoPassado && !espValor && !e.divulgado ? `<div class="ag-ref">ano passado ${esc(anoPassado)}</div>` : ""}</div>
      <div class="ag-num"><span class="ag-lab">${ehReferencia ? "Referência" : "Esperado"}</span>${espValor ? numFmt(espValor, e.divulgado ? "dim" : "") : `<div class="ag-v dim">—</div>`}${!e.divulgado && delta ? `<div>${delta}</div>` : ""}${espRefFinal ? `<div class="ag-ref">${esc(espRefFinal)}</div>` : ""}${anoPassado && espValor && !e.divulgado ? `<div class="ag-ref">ano passado ${esc(anoPassado)}</div>` : ""}</div>
      <div class="ag-num${e.divulgado ? "" : " ag-num-futuro"}"><span class="ag-lab">Resultado</span>${e.divulgado ? (resultadoCurto ? numFmt(resPartes[0], "") : `<div class="ag-v sem-consenso">resultado na próxima edição</div>`) : `<div class="ag-v dim">—</div>`}${e.divulgado && resPartes.slice(1).join(" · ") ? `<div class="ag-ref">${esc(resPartes.slice(1).join(" · "))}</div>` : ""}${surpresaHTML}${e.divulgado && e.surpresa && !surpresaHTML ? `<div class="ag-ref">${esc(e.surpresa)}</div>` : ""}</div>
    </div>` : "";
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
      ? "Base: " + antLongo.replace(/Selic fim de ano (\d{4})/, "Selic fim/$1")
          .replace(/(\d+,\d+)(?!\s*%)/g, "$1%")
          .split(" · ").map((t) => `<b>${esc(t)}</b>`).join(" · ") +
        (/focus/i.test(e.evento || "") ? " — subirem segura o corte; caírem, a curva fecha" : "")
      : "";
    let consequencia = e.divulgado
      ? esc(resultadoCurto && !e.resultado_curto
          ? "Resultado em linha com o esperado: sem surpresa pra curva americana nem pra daqui."
          : leituraPosLimpa(e.leitura_pos) || porqueImporta(e))
      : baseFocus ||
      (/ipca-15/i.test(e.evento || "") ? (espValor && /\d/.test(espValor) && !ehReferencia ? "Prévia acima do esperado segura o corte da Selic e a curva abre (pré longo perde na marcação); abaixo faz o contrário" : "Sem consenso da prévia na base: compare com o anterior e com o mesmo mês do ano passado. Prévia forte segura o corte da Selic e a curva abre (pré longo perde na marcação); fraca faz o contrário")
      : /crédito e política monetária|credito e politica monetaria/i.test(e.evento || "") ? "Crédito caro ou inadimplência subindo pesa no consumo e no risco de quem emprestou: prêmio de crédito privado precisa compensar mais"
      : /renda e gastos/i.test(e.evento || "") ? "Consumo forte segura o juro dos EUA alto; canal aqui: <b>dólar e juro longo</b>"
      : /pmi/i.test(e.evento || "") && /china/i.test(e.regiao || e.evento || "") ? "China forte sustenta <b>minério e exportação</b>; fraca pesa em Vale e dólar"
      : /pmi/i.test(e.evento || "") ? "Acima de 50, atividade expandindo; abaixo, contraindo — mexe em dólar e apetite por risco"
      : /desemprego|pnad/i.test(e.evento || "") && /brasil|^br$/i.test(e.regiao || "") ? "Emprego forte sustenta renda e consumo — e segura o corte da Selic"
      : esc(porqueImporta(e)));
    const cenarioHTML = cenarioAgendaHTML(e);
    /* Com cenário acima/abaixo, a consequência genérica repetia o
       mesmo mecanismo em frase única: sai, o cenário fica. */
    if (cenarioHTML) consequencia = "";
    consequencia = consequencia.charAt(0).toUpperCase() + consequencia.slice(1);
    consequencia = consequencia.replace(/\s+([.!?])$/, "$1"); if (consequencia && !/[.!?]$/.test(consequencia)) consequencia += ".";
    const imp = /alto/i.test(e.impacto) ? ["alto", 3] : /médio|medio/i.test(e.impacto) ? ["médio", 2] : ["baixo", 1];
    const ticks = `<span class="ag-ticks" aria-hidden="true">${[1, 2, 3].map((i) => `<i class="${i <= imp[1] ? "on" : ""}"></i>`).join("")}</span>`;
    const mesmoDia = e.data && e.data === agendaHTML._ultimaData;
    agendaHTML._ultimaData = e.data;
    return `<div class="ag-row${temNum ? "" : " sem-nums"}">
      <div class="ag-data${mesmoDia ? " mesmo" : ""}"><span class="ag-dow">${esc(semana)}</span><span class="ag-dia">${esc(String(e.data || "").slice(0, 5))}</span></div>
      <div class="ag-hora">${esc(e.hora || "")}</div>
      <div class="ag-ev">${titulo}${consequencia ? `<div class="ag-cons">${consequencia}</div>` : ""}${cenarioHTML}</div>
      ${numeros}
      <div class="ag-imp">${ticks}<span>${imp[0]}</span></div></div>`;
  };
  const linhas = itens.map(linha).join("");
  const extrasHTML = extras.length
    ? `<details class="ag-mais"><summary>Mais ${extras.length} ${extras.length === 1 ? "dado" : "dados"} de alto impacto até ${esc(String(extras[extras.length - 1].data || "").slice(0, 5))} — o que muda em cada cenário</summary>${extras.map(linha).join("")}</details>`
    : "";
  agendaHTML._ultimaData = null;
  const temDivulgado = itens.some((e) => e.divulgado);
  /* Feriado na janela da agenda: nota curta, uma vez, com data e
     próximo pregão — sem transformar cada linha em aviso. Sem
     calendario no JSON, nenhuma nota inventada. */
  const notaFeriado = (() => {
    const cal = d.calendario || {};
    const datasJanela = todos.map((e) => dataISOde(e.data)).filter(Boolean);
    if (!datasJanela.length) return "";
    const ini = datasJanela.reduce((a, b) => a < b ? a : b);
    const fim = datasJanela.reduce((a, b) => a > b ? a : b);
    const entradas = [cal.hoje, ...(cal.proximos || [])].filter(Boolean);
    const vistos = new Set(), notas = [];
    for (const h of entradas) {
      const iso = dataISOde(h.data);
      if (!iso || iso < ini || iso > fim || vistos.has(iso)) continue;
      const partes = [];
      const fimDeSemana = (nome) => /^(sábado|domingo)$/i.test(String(nome || "").trim());
      if (semPregaoDe(h.br, h.br_nome) && !fimDeSemana(h.br_nome))
        partes.push(`sem pregão na B3${nomeFeriadoLimpo(h.br_nome) ? ` (${nomeFeriadoLimpo(h.br_nome)})` : ""}`);
      if (semPregaoDe(h.eua, h.eua_nome) && !fimDeSemana(h.eua_nome))
        partes.push(`sem pregão nos EUA${nomeFeriadoLimpo(h.eua_nome) ? ` (${nomeFeriadoLimpo(h.eua_nome)})` : ""}`);
      else if (h.eua === true && /fecha/i.test(h.eua_nome || "")) {
        /* "Christmas Eve (fecha às 13h ET)": fica só a hora. */
        const horaFecha = String(h.eua_nome).match(/\(([^)]*fecha[^)]*)\)/i);
        partes.push(`EUA fecha cedo${horaFecha ? ` (${horaFecha[1]})` : ""}`);
      }
      if (!partes.length) continue;
      vistos.add(iso);
      notas.push(`${dataBRdeISO(iso)}: ${partes.join(" · ")}`);
      if (notas.length >= 3) break;
    }
    return notas.length
      ? `<div class="ag-feriado">${esc(notas.join(" · "))}.</div>` : "";
  })();
  return `<div class="card agenda-card">
    <div class="ag-head"><h2>${temDivulgado ? "Hoje e próximos dias" : "Próximos dias"}</h2><span class="ag-head-sub">${temDivulgado ? "o que já saiu e o que pode mexer no preço" : "o que pode mexer no preço"}</span><span class="ag-head-dir">horário de Brasília</span></div>
    <div class="ag-cols"><span>Data</span><span>Hora</span><span>Dado</span><span class="r">Anterior</span><span class="r">Esperado</span><span class="r">Resultado</span><span class="r">Impacto</span></div>
    ${notaFeriado}${linhas}${extrasHTML}
    <div class="ag-foot"><span><b>Impacto</b> = quanto o dado costuma mexer em juro, dólar e bolsa</span></div></div>`;
}
/* "O que mexe com o Brasil" (23/12, protótipo aprovado pelo
   Wallace; substitui o mapa de 27 células que ele rejeitou: índice
   sem influência aqui é balela, célula que só diz caiu/subiu não
   ensina). Oito cards didáticos, cada frase ganhando o lugar:
   leitura curta diz o fato do dia, o corpo não repete. Número vem
   do JSON na hora de desenhar; frase que depende de nível é
   calculada (acima/abaixo da Selic, inflação embutida vs teto,
   VIX vs 20/30) ou genérica verdadeira. Dado que some degrada o
   card declarando, sem quebrar a página. Horizonte que a série
   não sustenta simplesmente não vira chip. */
/* Widgets v3 (aplicados 24/12/2026, autorização do Wallace):
   W1 travar a taxa alta + W4 o que o mercado precifica, W2 mapa de
   horizontes, W3 agenda só Brasil+Fed. Todo número sai do
   dados.json da edição na hora de desenhar; campo que falta
   degrada declarando, nunca inventa. */
const WIDGETS_V3 = (() => {
  const escW = (s) => String(s ?? "").replace(/[&<>"']/g,
    (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const f = (v, dec = 2, sinal = false) => v == null || !Number.isFinite(+v) ? "—"
    : (sinal && +v > 0 ? "+" : "") + (+v).toFixed(dec).replace(".", ",").replace("-", "−");
  const parseW = (s) => {
    const m = String(s ?? "").replace(/\./g, "").replace(",", ".").match(/-?\d+(\.\d+)?/);
    return m ? parseFloat(m[0]) : null;
  };
  const idx = (d) => ({
    mudou: Object.fromEntries((d.mudou || []).map((m) => [m.rotulo, m])),
    ov: Object.fromEntries((d.overnight || []).map((o) => [o.ativo, o])),
    ind: Object.fromEntries((d.indicadores || []).map((i) => [i.nome, i])),
    foc: Object.fromEntries((d.focus?.linhas || []).map((l) => [`${l.indicador}|${l.ano}`, l])),
    vert: Object.fromEntries((d.curva?.vertices || []).map((v) => [v.anos, v])),
    anoEd: +(String(d.gerado_em || "").slice(0, 4)) || new Date().getFullYear(),
  });
  const metodo = (txt) => `<details class="w-metodo"><summary>Método e fonte</summary><div>${txt}</div></details>`;

  /* ---------- 1. Travar a taxa alta por mais tempo ---------- */
  function travar(d) {
    const {ind, foc, vert, anoEd} = idx(d);
    const selic = parseW(ind["Meta Selic"]?.valor);
    const anoF = anoEd + 1;
    const fIpca = foc[`IPCA (%)|${anoF}`];
    const f27 = fIpca ? parseW(fIpca.mediana) : null;
    if (!vert[2] || !vert[5] || !vert[10])
      return `<section class="card w-card" id="w-decisao"><h2 class="w-tit">Travar a taxa alta por mais tempo</h2>
        <p class="w-sub">Curva ANBIMA sem os vértices de 2/5/10 anos nesta edição — sem número, sem escada.</p></section>`;
    const degraus = [2, 5, 10].map((a) => {
      const v = vert[a];
      return `<div class="w-degrau${a === 10 ? " destaque" : ""}">
        <span>${a} anos${a === 10 ? " · travar mais tempo" : ""}</span>
        <b>pré ${f(v.prefixada)}%</b>
        <small>IPCA+ inflação + ${f(v.ipca_mais)}% · empate ${f(v.breakeven)}%</small></div>`;
    }).join("");
    const bp = Math.round((vert[10].prefixada - vert[2].prefixada) * 100);
    const frase = "É um título de qualidade, com taxa que só existe porque o juro está alto. "
      + "A gente entra agora, alonga o prazo e realiza quando o ciclo virar.";
    return `<section class="card w-card" id="w-decisao">
      <p class="w-kicker">Duration · decisão</p>
      <h2 class="w-tit">Travar a taxa alta por mais tempo</h2>
      <p class="w-sub">Selic a ${f(selic)}% não é para sempre. Quem alonga trava hoje uma taxa que
      só existe porque o juro está alto — e, se o ciclo virar e a curva fechar, o título
      longo valoriza na marcação e realiza.</p>
      <div class="w-escada">${degraus}</div>
      <p class="w-leitura">Esticar de 2 para 10 anos paga <b>${bp > 0 ? "+" : ""}${bp} bp</b>
      ao ano — pouco em taxa, muito em tempo travado: é uma década a <b>${f(vert[10].prefixada)}%</b>,
      ou inflação + <b>${f(vert[10].ipca_mais)}%</b> com proteção. O empate em 10 anos é
      <b>${f(vert[10].breakeven)}%</b> de inflação média${f27 != null
        ? `; o Focus espera ${f(f27)}% em ${anoF}` : ""}.
      A mesma régua vale para o crédito longo: CRI, CRA e debênture se precificam como
      prêmio sobre esta curva — é aqui que o cliente vê se o prêmio compensa.</p>
      <p class="w-frase">“${escW(frase)}”</p>
      <button type="button" class="w-copiar" data-frase="${escW(frase)}">Copiar frase</button>
      <p class="w-nota">Curva Zero ANBIMA (ETTJ), vértices interpolados, ${escW(d.curva?.data || "sem data na edição")}.
      Risco declarado: se o juro subir mais, a marcação do título longo cai — duration é para dinheiro que pode esperar.</p>
      ${metodo(`Pré = taxa prefixada do vértice; IPCA+ = taxa real; empate (breakeven) = inflação média
      que iguala os dois no prazo. Vértices interpolados da ETTJ ANBIMA de ${escW(d.curva?.data || "—")};
      Focus é a mediana do boletim de ${escW(d.focus?.boletim || "—")}. Não é recomendação de produto:
      é a régua soberana sobre a qual o crédito longo cobra prêmio.`)}
    </section>`;
  }

  /* ---------- 2. Mapa de horizontes (só canal Brasil) ---------- */
  function mapa(d) {
    const {mudou, ov} = idx(d);
    const linhas = [
      ["BRASIL — o que o cliente tem", null, null],
      ["Ibovespa", mudou["Ibovespa"], "bolsa do cliente"],
      ["IFIX", mudou["IFIX (fundos imobiliários)"], "FII do cliente"],
      ["Dólar PTAX", mudou["Dólar PTAX venda"], "câmbio e importado"],
      ["FORA — o que mexe com o Brasil", null, null],
      ["Juro EUA 10a (bp)", ov["UST 10a"], "dólar e fluxo pra EM"],
      ["DXY", ov["DXY (dólar global)"], "força do dólar no mundo"],
      ["S&P 500", ov["S&P 500"], "apetite global por risco"],
      ["VIX (medo)", ov["VIX"], "medo global; cai = alívio"],
      ["Brent", ov["Petróleo Brent"], "combustível e inflação"],
      ["Minério de ferro", ov["Minério de ferro 62% Fe"], "Vale e termos de troca"],
    ];
    const cel = (v, bp) => {
      if (v == null) return `<td class="w-na">—</td>`;
      const val = bp ? v * 100 : v;
      const cls = val > 0 ? "up" : val < 0 ? "dn" : "flat";
      const inten = Math.min(Math.abs(val) / (bp ? 60 : 12), 1) * .55 + .12;
      return `<td class="${cls}" style="--i:${inten.toFixed(2)}">${bp ? f(val, 0, true) : f(val, 1, true) + "%"}</td>`;
    };
    /* Nenhuma célula vazia: série sem os quatro prazos sai inteira e é declarada. */
    const fora = [];
    let rows = "";
    for (const [nome, item, canal] of linhas) {
      if (!item && canal === null) {
        rows += `<tr class="w-grupo"><td colspan="5">${escW(nome)}</td></tr>`; continue;
      }
      const h = item?.horizontes || {};
      if (!item || ["dia", "semana", "meses3", "meses12"].some((k) => h[k] == null)) {
        fora.push(nome); continue;
      }
      const bp = nome.includes("(bp)");
      rows += `<tr><th scope="row">${escW(nome)}<small>${escW(canal)}</small></th>`
        + cel(h.dia, bp) + cel(h.semana, bp) + cel(h.meses3, bp) + cel(h.meses12, bp) + "</tr>";
    }
    const refBR = mudou["Ibovespa"]?.referencia || "";
    const parciais = linhas.filter(([, i]) => i?.parcial).map(([, i]) => i.referencia).filter(Boolean);
    const refFora = parciais[0] || ov["UST 10a"]?.referencia || "";
    const sem = (r) => r?.horizontes?.semana, m3 = (r) => r?.horizontes?.meses3;
    const alivio = sem(mudou["Ibovespa"]) > 0 && sem(mudou["Dólar PTAX venda"]) < 0 && sem(ov["VIX"]) < 0;
    const leitura = alivio
      ? `Semana de alívio (bolsa +, dólar −, medo −)${m3(mudou["Ibovespa"]) < 0 && m3(mudou["IFIX (fundos imobiliários)"]) < 0
          ? " dentro de 3 meses ainda negativos em bolsa e FII" : ""}.`
      : "Cada linha é um canal pro Brasil; a cor diz a direção em cada janela, não um juízo.";
    return `<section class="card w-card" id="w-mapa">
      <p class="w-kicker">Mapa de horizontes</p>
      <h2 class="w-tit">O que mexe com o Brasil</h2>
      <p class="w-sub">${escW(leitura)} Nenhuma célula vazia: só entra série com os quatro prazos.</p>
      <div class="w-tab-wrap"><table class="w-mapa-tab">
        <thead><tr><th scope="col"></th><th scope="col">Dia</th><th scope="col">Semana</th>
        <th scope="col">3 meses</th><th scope="col">12 meses</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
      <p class="w-nota">Pré 10a fora do mapa: a edição não tem semana/3 meses dele — célula vazia soa defeito;
      ele vive na escada de duration, com fonte declarada. Fechamentos ${escW(String(refBR).slice(0, 5))} (Brasil),
      parcial ${escW(String(refFora).slice(0, 5))} (fora). Verde subiu, vermelho caiu — direção, não juízo.
      ${fora.length ? `Fora nesta edição por janela incompleta: ${escW(fora.join(", "))}.` : ""}</p>
      ${metodo(`Variação de cada série até a referência da edição, nas janelas dia/semana/3 meses/12 meses
      do campo <code>horizontes</code> do dados.json. Juro EUA em pontos-base (bp = 0,01 p.p.).
      Lacuna declarada: o JSON não traz a data-base de cada janela — a referência final está na nota acima.`)}
    </section>`;
  }

  /* ---------- 3. Agenda visual (só Brasil + ata do Fed) ---------- */
  const CANAL = {
    "IGP-M (FGV)": "reajuste de aluguel e preço no atacado",
    "Desemprego PNAD Contínua (IBGE)": "atividade e renda",
    "Resultado primário do Governo Central (Tesouro)": "fiscal que o mercado precifica",
    "Estatísticas fiscais (BCB)": "dívida e resultado nominal",
    "Ata do FOMC (Fed)": "tom do Fed → dólar",
    "Emprego formal Caged (MTE)": "emprego formal",
    "Focus (expectativas)": "revisão de cenário",
    "Crédito e política monetária (BCB)": "crédito e inadimplência",
    "IPCA (IBGE)": "o dado que mexe com a Selic",
    "Indústria PIM (IBGE)": "atividade",
    "IPCA-15 (IBGE)": "prévia da inflação do mês",
  };
  function agenda(d) {
    const ger = new Date(d.gerado_em || Date.now());
    const limite = new Date(ger.getTime() + 19 * 86400000);
    const chave = (a) => { const [dd, mm, aa] = String(a.data || "").split("/").map(Number);
      return new Date(aa, mm - 1, dd); };
    const fut = (d.agenda || [])
      .filter((a) => !a.divulgado && chave(a) <= limite
        && (a.regiao === "Brasil" || /^Ata do FOMC/.test(a.evento || "")))
      .sort((a, b) => chave(a) - chave(b) || String(a.hora || "").localeCompare(String(b.hora || "")));
    const dias = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
    const itens = fut.map((a) => {
      const nome = String(a.evento || "").split(" (")[0];
      const canal = CANAL[a.evento] || "";
      const esp = a.expectativa_curta || "sem consenso público ainda";
      const ant = a.anterior_curto || "";
      const alto = /alto/i.test(a.impacto || "");
      return `<li class="${alto ? "w-alto-li" : ""}">
        <div class="w-quando"><b>${escW(String(a.data).slice(0, 5))}</b>
        <span>${dias[chave(a).getDay()]} · ${escW(a.hora || "sem hora")}</span></div>
        <div class="w-oque"><b>${escW(nome)}</b>${canal ? ` <em>${escW(canal)}</em>` : ""}
        ${alto ? `<span class="w-alto">alto impacto</span>` : ""}
        <span>${escW(/^sem|^sem número/.test(esp) ? esp : "esperado " + esp)}${ant && ant.length <= 40 ? ` · anterior ${escW(ant)}` : ""}</span></div></li>`;
    }).join("");
    /* Já saiu hoje (lacuna fechada 24/12): divulgado alto do Brasil
       na data da edição ganha linha no topo, com resultado e
       surpresa do JSON — num dia de IPCA o resultado tem casa. */
    const hojeBR = String(d.gerado_em || "").slice(0, 10)
      .split("-").reverse().join("/");
    const jaSaiu = (d.agenda || []).filter((a) => a.divulgado
      && a.regiao === "Brasil" && /alto/i.test(a.impacto || "")
      && a.data === hojeBR);
    const jaSaiuHTML = jaSaiu.length ? `<div class="w-ja-saiu">
      <b>Já saiu hoje</b>${jaSaiu.map((a) => `<span><b>${escW(String(a.evento || "").split(" (")[0])}</b>${a.hora ? ` · ${escW(a.hora)}` : ""}: ${escW(a.resultado_curto || "resultado na próxima edição")}${a.surpresa ? ` · ${escW(a.surpresa)}` : ""}${a.expectativa_curta ? ` (esperado ${escW(a.expectativa_curta)})` : ""}</span>`).join("")}</div>` : "";
    const proxPregao = d.calendario?.hoje?.proximo_pregao_br;
    const semPregao = d.calendario?.hoje && d.calendario.hoje.br === false && proxPregao;
    const igpm = fut.find((a) => /^IGP-M/.test(a.evento || ""));
    const ipca = fut.find((a) => /^IPCA \(/.test(a.evento || ""));
    const sub = [
      semPregao ? `Sem pregão na B3 até ${proxPregao.slice(8, 10)}/${proxPregao.slice(5, 7)}.` : "",
      igpm ? `O próximo dado que mexe com juro é o <b>IGP-M de ${String(igpm.data).slice(0, 5)}</b>.` : "",
      ipca ? `O IPCA cheio só em <b>${String(ipca.data).slice(0, 5)}</b>.` : "",
    ].filter(Boolean).join(" ");
    return `<section class="card w-card" id="w-agenda">
      <p class="w-kicker">Agenda · horário de Brasília</p>
      <h2 class="w-tit">Próximos 19 dias — só Brasil e o Fed</h2>
      ${sub ? `<p class="w-sub">${sub}</p>` : ""}
      ${jaSaiuHTML}
      <ul class="w-agenda">${itens || `<li><div class="w-oque"><span>Sem evento do Brasil ou ata do Fed nos próximos 19 dias nesta edição.</span></div></li>`}</ul>
      <p class="w-nota">Esperado sempre com a fonte nomeada (Bradesco, Focus, consenso). Resultado só depois da divulgação.</p>
      ${metodo(`Filtro: eventos futuros do Brasil mais a ata do FOMC, até 19 dias da edição
      (${escW(String(d.gerado_em || "").slice(0, 10))}). Esperado/anterior vêm de
      <code>expectativa_curta</code>/<code>anterior_curto</code> do dados.json; sem consenso coletado,
      a linha declara em vez de estimar. Evento de fora sem canal direto (PCE, PMI China, Eurostat) não entra.
      Divulgado alto do Brasil na data da edição entra no topo como "já saiu hoje", com
      <code>resultado_curto</code>/<code>surpresa</code> do JSON.`)}
    </section>`;
  }

  /* ---------- 4. O que o mercado precifica agora ---------- */
  function precifica(d) {
    const {mudou, ov, ind, foc, anoEd} = idx(d);
    const selic = parseW(ind["Meta Selic"]?.valor);
    const anoF = anoEd + 1;
    const di28 = mudou["DI futuro jan/28 (B3)"], di29 = mudou["DI futuro jan/29 (B3)"];
    const fIpca = foc[`IPCA (%)|${anoF}`], fSelic = foc[`Selic fim de ano (%)|${anoF}`];
    const ust = ov["UST 10a"], dxy = ov["DXY (dólar global)"], vix = ov["VIX"];
    const vixVal = parseW(vix?.valor);
    const seq = fIpca?.sequencia || {};
    const blocos = [];
    if (di28 || di29) blocos.push(`<div><span>DI futuro jan/28 · jan/29 (B3) · ${escW(String((di28 || di29).referencia || "").slice(0, 5))}</span>
      <b>${escW(di28?.valor || "—")} · ${escW(di29?.valor || "—")}</b>
      <p>a curva que precifica a Selic futura${selic != null && di29 && parseW(di29.valor) < selic
        ? ` — abaixo da Selic de hoje (${f(selic)}%): pouca queda precificada, argumento para travar taxa longa agora`
        : ""}.</p></div>`);
    if (fIpca && fSelic) blocos.push(`<div><span>Focus IPCA ${anoF} · Selic fim/${anoF} · boletim ${escW(String(d.focus?.boletim || "").slice(0, 5))}</span>
      <b>${escW(fIpca.mediana)}% · ${escW(fSelic.mediana)}%</b>
      <p>${seq.sobe != null ? `IPCA ${anoF} subiu em ${seq.sobe} das últimas ${seq.semanas} semanas
      (${f(seq.acumulado, 2, true)} p.p.): expectativa desancorando segura a Selic e mantém
      o carrego do pós — e a taxa do título longo.` : "Mediana dos economistas ouvidos pelo BCB."}</p></div>`);
    if (ust || dxy) blocos.push(`<div><span>Juro EUA 10a · DXY · ${escW(String((ust || dxy).referencia || "").slice(0, 5))}${ust?.parcial ? " parcial" : ""}</span>
      <b>${escW(ust?.valor || "—")} · ${escW(dxy?.valor || "—")}</b>
      <p>o canal externo do dólar: Treasury sobe ou DXY firma, fluxo sai de emergente e o
      câmbio sente antes da bolsa.</p></div>`);
    if (vix) blocos.push(`<div><span>VIX (medo global) · ${escW(String(vix.referencia || "").slice(0, 5))}${vix.parcial ? " parcial" : ""}</span>
      <b>${escW(vix.valor)}</b>
      <p>${vixVal != null && vixVal < 20
        ? "abaixo de 20 é calmaria: sem medo lá fora, o risco Brasil é doméstico — fiscal e curva."
        : vixVal != null && vixVal < 30
          ? "entre 20 e 30, proteção ficou cara: atenção ao fluxo pra emergente."
          : "acima de 30 é fuga de risco: dólar e bolsa daqui sentem primeiro."}</p></div>`);
    return `<section class="card w-card" id="w-precifica">
      <p class="w-kicker">Precificação</p>
      <h2 class="w-tit">O que o mercado precifica agora</h2>
      <p class="w-sub">Só o que está na tela de quem abre o dia: DI futuro e Treasury, VIX e DXY
      no monitor de risco, revisão do Focus nos calls.</p>
      <div class="w-gatilhos">${blocos.join("")}</div>
      <p class="w-nota">Fora, declarado: CDS Brasil, EWZ e fluxo estrangeiro estão nas telas das casas,
      mas não têm fonte gratuita auditável para nós — não entram com número inventado.</p>
      ${metodo(`DI futuro de janeiro (B3) precifica o CDI acumulado até janeiro do ano do contrato — trajetória da Selic
      no preço, não previsão do BCB. Focus: mediana do boletim de ${escW(d.focus?.boletim || "—")}.
      Treasury/DXY/VIX da edição, com referência e parcial declarados em cada bloco.`)}
    </section>`;
  }

  document.addEventListener?.("click", (e) => {
    const btn = e.target.closest?.(".w-copiar");
    if (!btn) return;
    const done = () => { btn.textContent = "Frase copiada"; setTimeout(() => btn.textContent = "Copiar frase", 1800); };
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(btn.dataset.frase).then(done, done);
    else done();
  });

  return {travar, mapa, agenda, precifica};
})();

/* Segunda-feira (23/12; enxuto 24/12 com os widgets v3): só a
   curva hoje contra 1 semana e 1 mês atrás — comparação da curva
   mostra prêmio entrando/saindo melhor que número isolado (lição
   XP 14/12). O panorama da semana saiu: duplicaria a coluna
   "semana" do mapa de horizontes (W2). Só aparece na segunda
   (data da edição); nos outros dias não polui. Só série real:
   janela sem observação na tolerância declara "acumulando desde
   DD/MM", sem número fabricado. Sem curva, sem bloco. */
function ehSegunda(d) {
  const m = String(d.gerado_em || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return false;
  return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay() === 1;
}
function segundaHTML(d) {
  if (!ehSegunda(d)) return "";
  /* Curva comparada: comparacao do exportador novo; JSON antigo
     deriva dos vértices, com mês só se a leitura anterior estiver
     de fato a ~1 mês (08/09 não vira "1 mês atrás"). */
  const curva = d.curva || {};
  const comp = curva.comparacao || {};
  const anb = comp.anbima || null;
  const vert = Object.fromEntries((curva.vertices || [])
    .map((v) => [v.anos, v]));
  const parseData = (t) => {
    const m = String(t || "").match(/(\d{2})\/(\d{2})\/(\d{4})/);
    return m ? Date.UTC(+m[3], +m[2] - 1, +m[1]) : null;
  };
  const diasEntre = (a, b) => (a != null && b != null)
    ? Math.round((a - b) / 86400000) : null;
  let linhasCurva = [], notas = [], premioSemana = null;
  const celula = (taxa, deltaBp) => taxa == null
    ? `<span class="seg-sem">sem série ainda</span>`
    : `${fmt(taxa)}%${deltaBp != null ? ` <span class="neutro-txt">(${deltaBp > 0 ? "▲ +" : deltaBp < 0 ? "▼ -" : "● "}${fmt(Math.abs(deltaBp) / 100)} p.p.)</span>` : ""}`;
  if (anb && anb.hoje) {
    const rotulos = [["2", "Pré 2 anos"], ["5", "Pré 5 anos"],
                     ["10", "Pré 10 anos"]];
    linhasCurva = rotulos.filter(([a]) => anb.hoje.pre?.[a] != null)
      .map(([a, rot]) => `<tr><td>${rot}</td><td><b>${fmt(anb.hoje.pre[a])}%</b></td><td>${celula(anb.semana?.pre?.[a], anb.semana?.delta_bp?.[a])}</td><td>${celula(anb.mes?.pre?.[a], anb.mes?.delta_bp?.[a])}</td></tr>`);
    if (anb.hoje.ipca_mais_5a != null)
      linhasCurva.push(`<tr><td>IPCA+ 5 anos (taxa real)</td><td><b>${fmt(anb.hoje.ipca_mais_5a)}%</b></td><td>${celula(anb.semana?.ipca_mais_5a, anb.semana?.delta_ipca_mais_5a_bp)}</td><td>${celula(anb.mes?.ipca_mais_5a, anb.mes?.delta_ipca_mais_5a_bp)}</td></tr>`);
    premioSemana = anb.semana?.delta_bp?.["5"] ?? null;
    if (!anb.semana)
      notas.push(`Curva ANBIMA acumulando desde ${String(anb.desde || "").slice(0, 5)}: a comparação de 1 semana entra quando houver observação de ~7 dias atrás.`);
    if (!anb.mes && anb.desde)
      notas.push(`Comparação de 1 mês da ANBIMA entra quando a série acumulada desde ${String(anb.desde).slice(0, 5)} tiver observação de ~30 dias atrás.`);
    if (anb.semana?.data)
      notas.push(`Semana da curva: ${String(anb.semana.data).slice(0, 5)} contra ${String(anb.hoje.data || curva.data || "").slice(0, 5)}; entre parênteses, quanto a taxa de hoje está acima ou abaixo daquela data.`);
  } else if (vert[5]) {
    const hojeMs = parseData(curva.data);
    const mesMs = parseData(curva.serie?.mes_anterior_data);
    const gapMes = diasEntre(hojeMs, mesMs);
    const mesOk = gapMes != null && gapMes >= 23 && gapMes <= 37;
    linhasCurva = [[2, "Pré 2 anos"], [5, "Pré 5 anos"], [10, "Pré 10 anos"]]
      .filter(([a]) => vert[a])
      .map(([a, rot]) => {
        const dMes = parseNum(String(vert[a].delta_1mes_bp || "").replace("bp", ""));
        const sinal = String(vert[a].delta_1mes_bp || "").trim().startsWith("-")
          ? -Math.abs(dMes ?? 0) : Math.abs(dMes ?? 0);
        return `<tr><td>${rot}</td><td><b>${fmt(vert[a].prefixada)}%</b></td><td>${celula(null)}</td><td>${mesOk && dMes != null ? celula(vert[a].prefixada - sinal / 100, sinal) : celula(null)}</td></tr>`;
      });
    notas.push("Curva ANBIMA ainda sem observação de ~7 dias atrás nesta base: a comparação de 1 semana entra quando a série acumulada sustentar.");
    if (!mesOk && curva.serie?.mes_anterior_data && vert[5].delta_1mes_bp)
      notas.push(`Leitura anterior da curva é de ${String(curva.serie.mes_anterior_data).slice(0, 5)} (pré 5 anos ${esc(semBp(vert[5].delta_1mes_bp))} desde então): não é 1 mês, por isso não entra na coluna do mês.`);
  }
  /* DI de janeiro: mesmo contrato contra ele mesmo. */
  const diComp = comp.di_janeiro?.contratos || [];
  if (diComp.length) {
    for (const c of diComp)
      linhasCurva.push(`<tr><td>${esc(c.rotulo)} (B3)</td><td><b>${fmt(c.hoje)}%</b></td><td>${celula(c.semana?.taxa, c.semana?.delta_bp)}</td><td>${celula(c.mes?.taxa, c.mes?.delta_bp)}</td></tr>`);
    if (diComp.every((c) => !c.semana))
      notas.push(`DI futuro de janeiro acumulando desde ${String(comp.di_janeiro.desde || diComp[0].desde || "").slice(0, 5)}: a comparação de 1 semana entra quando houver 1 semana de série do mesmo contrato.`);
  } else {
    for (const m of (d.mudou || []).filter((x) => /^DI futuro jan\//.test(x.rotulo || ""))) {
      const hojeTaxa = parseNum(m.valor);
      const sem = m.horizontes?.semana, mes = m.horizontes?.mes;
      linhasCurva.push(`<tr><td>${esc(m.rotulo.replace(" (B3)", ""))} (B3)</td><td><b>${esc(m.valor)}</b></td><td>${sem != null && hojeTaxa != null ? celula(hojeTaxa - sem, Math.round(sem * 100)) : celula(null)}</td><td>${mes != null && hojeTaxa != null ? celula(hojeTaxa - mes, Math.round(mes * 100)) : celula(null)}</td></tr>`);
    }
  }
  if (!linhasCurva.length) return "";
  const leituraPremio = premioSemana == null ? ""
    : Math.abs(premioSemana) < 5
    ? `Na semana, a curva de 5 anos mexeu ${premioSemana > 0 ? "+" : premioSemana < 0 ? "-" : ""}${fmt(Math.abs(premioSemana) / 100)} p.p. (abaixo de 0,05 p.p.): prêmio praticamente estável, sem efeito relevante no extrato de quem tem o título.`
    : premioSemana < 0
    ? `Na semana, prêmio saindo da curva de 5 anos (${fmt(Math.abs(premioSemana) / 100)} p.p. a menos): preço de quem já tem o título subindo na marcação.`
    : `Na semana, prêmio entrando na curva de 5 anos (${fmt(Math.abs(premioSemana) / 100)} p.p. a mais): preço de quem já tem o título caindo na marcação.`;
  return `<section class="segunda-wrap"><div class="card segunda-card">
    <div class="seg-head"><h2>Segunda-feira · curva da semana</h2><span class="seg-sub">o prêmio entrando ou saindo, contra 1 semana e 1 mês atrás</span></div>
    ${leituraPremio ? `<p class="seg-leitura">${esc(leituraPremio)}</p>` : ""}
    ${linhasCurva.length ? `<h3 class="seg-tit">Curva hoje contra 1 semana e 1 mês atrás</h3>
    <div class="seg-tab-wrap"><table class="seg-tab"><tr><th>Taxa ao ano</th><th>Hoje${curva.data ? ` (${esc(String(curva.data).slice(0, 5))})` : ""}</th><th>1 semana atrás</th><th>1 mês atrás</th></tr>${linhasCurva.join("")}</table></div>` : ""}
    ${notas.map((n) => `<p class="nota">${esc(n)}</p>`).join("")}
  </div></section>`;
}
function cardsBrasilHTML(d) {
  const mudou = Object.fromEntries((d.mudou || []).map((m) => [m.rotulo, m]));
  const ov = Object.fromEntries((d.overnight || []).map((r) => [r.ativo, r]));
  const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, t]));
  const vert = Object.fromEntries(((d.curva || {}).vertices || [])
    .map((v) => [v.anos, v]));
  const selic = parseNum(ind["Meta Selic"]?.valor);
  /* Stale fora: referência com 3+ dias úteis até a edição não entra
     com variação enganosa (mesma defesa do mapa). */
  const diasUteisAteEdicao = (ref) => {
    const m = String(ref || "").match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
    const g = String(d.gerado_em || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (!m || !g) return 0;
    let cursor = Date.UTC(+m[3], +m[2] - 1, +m[1]);
    const alvo = Date.UTC(+g[1], +g[2] - 1, +g[3]);
    let dias = 0;
    while (cursor < alvo) {
      cursor += 86400000;
      const dow = new Date(cursor).getUTCDay();
      if (dow >= 1 && dow <= 5) dias++;
    }
    return dias;
  };
  const semanaDoTexto = (txt) => {
    const m = String(txt || "").match(/([+-][\d.,]+)\s*(%|p\.p\.) na semana/);
    return m ? parseNum(m[1]) : null;
  };
  /* Mês do spark de 24 pregões (21 atrás ≈ 1 mês), só sem o
     horizonte calculado pelo exportador na série datada. */
  const mesDoSpark = (spark, pp) => {
    const s = (spark || []).filter((x) => typeof x === "number");
    if (s.length < 22) return null;
    const base = s[s.length - 22], last = s[s.length - 1];
    if (!base) return null;
    return pp ? last - base : (last / base - 1) * 100;
  };
  /* Faixa: a janela mais longa honesta que a série sustenta
     (exportador: ciclo desde 18/09/2024 onde a série alcança;
     senão a própria janela declarada, ex. desde dez/2024). A
     faixa de 12 meses sai do card: o chip de 12m já diz o
     movimento do ano e duas faixas seriam redundância. JSON
     antigo sem faixa_longa cai na de 12m, rotulada. */
  const faixaDe = (r, spark, semFallbackSpark) => {
    if (r?.faixa_longa && r.faixa_longa.max > r.faixa_longa.min)
      return {pos: r.faixa_longa.posicao, rot: r.faixa_longa.rotulo,
              min: r.faixa_longa.min, max: r.faixa_longa.max,
              percentil: r.faixa_longa.percentil};
    if (r?.faixa_12m && r.faixa_12m.max > r.faixa_12m.min)
      return {pos: r.faixa_12m.posicao, rot: "12 meses",
              min: r.faixa_12m.min, max: r.faixa_12m.max};
    /* Dólar/Ibovespa sem faixa longa no JSON: o fallback ~1 mês
       repetia as pontas do mín–máx do gráfico no big4 (23/12). */
    if (semFallbackSpark) return null;
    const s = (spark || []).filter((x) => typeof x === "number");
    if (s.length >= 12) {
      const min = Math.min(...s), max = Math.max(...s);
      if (max > min) return {pos: Math.round((s[s.length - 1] - min) /
        (max - min) * 100), rot: "~1 mês", min, max};
    }
    return null;
  };
  /* Horizontes de uma linha do "mudou" (curva, Ibovespa, dólar):
     exportador novo manda calculados; sem eles, dia/semana dos
     textos e mês do spark do indicador irmão, quando existe. */
  const hzMudou = (rotulo, pp, sparkIrmao) => {
    const m = mudou[rotulo];
    if (!m) return {};
    const hz = m.horizontes || {};
    return {
      dia: hz.dia ?? parseNum(semBp(String(m.delta || ""))),
      semana: hz.semana ?? semanaDoTexto(m.semana),
      mes: hz.mes ?? mesDoSpark(sparkIrmao, pp),
      meses3: hz.meses3 ?? null, meses12: hz.meses12 ?? null,
      ano: hz.ano ?? null, ciclo: hz.ciclo ?? null,
    };
  };
  const hzOvernight = (ativo, pp) => {
    const r = ov[ativo];
    if (!r || diasUteisAteEdicao(r.referencia) >= 3) return {};
    const hz = r.horizontes || {};
    return {
      /* Dia é a variação do coletor (vs fechamento anterior), a
         mesma do ticker: horizontes.dia de JSON antigo contradizia
         (VIX 23/12: chip -0,86% vs ticker +1,18%). */
      dia: parseNum(r.variacao_pct) ?? hz.dia,
      semana: hz.semana ?? semanaDoTexto(r.semana),
      mes: hz.mes ?? mesDoSpark(r.spark, pp),
      meses3: hz.meses3 ?? null, meses12: hz.meses12 ?? null,
      ano: hz.ano ?? null, ciclo: hz.ciclo ?? null,
    };
  };
  /* Híbrido H: chips de horizonte e faixa solta viram seletor
     segmentado (dia·sem·mês·mês ant.·ano·12m) + barrinha G com
     marcador rotulado; variação e faixa mudam juntas. Dólar e
     Ibovespa ganham o seletor sem repetir o nível do big4 —
     fato uma vez vale pro número, seletor é leitura de prazo.
     Método no clique ⓘ do rótulo, não em nota na face. */
  const seletorDe = (entry, hz, unidade, fmtPonta, stale, spark) =>
    seletorHTMLH({prazos: PRAZOS_H.diario,
      janelas: janelasDeH(entry, hz, stale, spark),
      inicial: "semana", unidade, fmtPonta});
  const infoMetodo = `<details class="conceito explica hh-info"><summary><span class="info-i" title="como ler o seletor de prazo">i</span></summary><div class="det">${esc(METODO_H.diario)}</div></details>`;
  /* Referência de hoje com coleta da manhã não é fechamento:
     Brent/VIX de 23/12 às 10:14 vinham rotulados "fechamento".
     Regra pela data da edição (vale mesmo se a flag parcial do
     exportador falhar); referência anterior é fechamento. */
  const hojeEdicao = (() => {
    const g = String(d.gerado_em || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
    return g ? `${g[3]}/${g[2]}/${g[1]}` : "";
  })();
  const horaEdicao = (() => {
    const g = String(d.gerado_em || "").match(/T(\d{2}):(\d{2})/);
    return g ? Number(g[1]) + Number(g[2]) / 60 : null;
  })();
  const refFoto = (ref, parcial) => !ref ? ""
    : parcial || (ref === hojeEdicao &&
        (horaEdicao == null || horaEdicao < 18))
      ? `coleta de hoje · parcial, sem fechamento · ${ref}`
      : `fechamento · ${ref}`;
  /* Leitura neutra (revisão de relevância 23/12; cor 23/12 noite): só o que faixa e
     chips não dizem — comparação com Selic/meta/diferencial, caro
     ou barato, ruído, parcial. Posição na faixa em palavra e
     direção do mês/semana repetiam barra e chip: saíram. */
  const leitura = (...partes) => partes.filter(Boolean).join(" ");
  const bloco = (rot, txt) => txt ?
    `<div class="cb-bloco"><b>${rot}</b>${txt}</div>` : "";
  /* "Por que hoje" (23/12): uma notícia que correlaciona o número
     com a informação, com fonte/hora/link. Sem notícia que sustente,
     nada aparece — o exportador decide, o front só expira o velho
     (mais de 1 dia da edição some, mesmo com JSON antigo). */
  const pqHoje = (entry) => {
    const q = entry?.por_que_hoje;
    if (!q || !q.resumo) return "";
    const parseBR = (t) => { const m = String(t || "").match(/(\d{2})\/(\d{2})\/(\d{4})/);
      return m ? Date.UTC(+m[3], +m[2] - 1, +m[1]) : null; };
    const dq = parseBR(q.data), de = parseBR(hojeEdicao);
    if (dq != null && de != null && de - dq > 86400000) return "";
    /* Notícia de ontem (feriado: número é do último pregão) não
       é "por que hoje" sem data — o rótulo diz o dia dela. */
    const deOntem = dq != null && de != null && de - dq > 0;
    const meta = [q.fonte, q.data && deOntem ? q.data.slice(0, 5) : null,
      q.hora || null].filter(Boolean).join(" · ");
    const titulo = q.url
      ? `<a href="${esc(q.url)}" target="_blank" rel="noopener">${esc(q.resumo)}</a>`
      : esc(q.resumo);
    const rotulo = deOntem ? "Por que no último pregão:" : "Por que hoje:";
    return `<p class="cb-porquehoje"><b>${rotulo}</b> ${titulo}${meta ? ` <span class="cb-pq-meta">(${esc(meta)})</span>` : ""}</p>`;
  };
  /* Card sem dado some da grade; a ausência vira um aviso único
     embaixo dela, sem cartões de travessão. */
  const faltantes = [];
  const card = (c) => `<article class="cb-card hh-card${c.largo ? " cb-largo" : ""}">
    <div class="cb-rot hh-rot"><span>${esc(c.rot)}</span>${infoMetodo}</div>
    ${c.num ? `<div class="cb-num${c.falta ? " cb-num-falta" : ""}">${c.num}</div>` : ""}
    ${c.ref ? `<div class="cb-ref">${esc(c.ref)}</div>` : ""}
    ${c.seletor || ""}
    ${c.extra ? `<p class="cb-extra">${c.extra}</p>` : ""}
    ${c.ctx ? `<p class="cb-ctx">${c.ctx}</p>` : ""}
    ${c.porqueHoje || ""}
    ${bloco("O que é", c.que)}
    ${bloco("Por que mexe com o Brasil", c.porque)}
    <div class="cb-cliente"><div class="cb-caixa"><b>E daí pro cliente</b>${c.cliente}</div>
    ${c.gatilho ? `<p class="cb-gatilho"><b>${c.falta ? "Pra entrar:" : "Muda a leitura se:"}</b> ${c.gatilho}</p>` : ""}</div>
  </article>`;
  const semDado = (rot) => { faltantes.push(rot); return ""; };

  /* --- Pré 10 anos --- */
  const pre10m = mudou["Prefixada 10a (ANBIMA)"];
  const pre10 = parseNum(pre10m?.valor) ?? vert[10]?.prefixada ?? null;
  const hzPre = hzMudou("Prefixada 10a (ANBIMA)", true);
  /* Mês falso fora: delta_1mes_bp de JSON antigo é contra a
     leitura anterior na base (08/09/2026), não contra 1 mês
     atrás. Só entra com a anterior a 23–37 dias da curva. */
  if (hzPre.mes == null && vert[10]?.delta_1mes_bp != null) {
    const parseBR = (t) => { const m = String(t || "").match(/(\d{2})\/(\d{2})\/(\d{4})/);
      return m ? Date.UTC(+m[3], +m[2] - 1, +m[1]) : null; };
    const gap = (parseBR(d.curva?.data) != null &&
        parseBR(d.curva?.serie?.mes_anterior_data) != null)
      ? Math.round((parseBR(d.curva.data) -
          parseBR(d.curva.serie.mes_anterior_data)) / 86400000)
      : null;
    if (gap != null && gap >= 23 && gap <= 37)
      hzPre.mes = parseNum(vert[10].delta_1mes_bp) / 100;
  }
  const cardPre = pre10 == null ? semDado("Juro longo Brasil · pré 10 anos",
    "Taxa fixa que o governo paga pra captar por 10 anos — o <strong>preço do dinheiro longo</strong> e a régua de todo título pré-fixado.",
    "Juro longo subindo derruba o preço de quem já tem título longo no extrato; caindo, faz o contrário.",
    "É a taxa que decide se travar pré longo hoje compensa — sem ela, não dá pra afirmar.")
  : card({
    rot: "Juro longo Brasil · pré 10 anos",
    porqueHoje: pqHoje(pre10m),
    num: `${fmt(pre10)}% <small>ao ano</small>`,
    ref: `curva ANBIMA${pre10m?.referencia ? " · " + pre10m.referencia : d.curva?.data ? " · " + d.curva.data : ""}`,
    seletor: seletorDe(pre10m, hzPre, " p.p.", (v) => `${fmt(v)}%`),
    ctx: leitura(
      [selic == null ? "" : pre10 > selic
        ? `Acima da Selic (${fmt(selic)}%) — o mercado cobra prêmio pra emprestar por 10 anos.`
        : pre10 < selic
          ? `Abaixo da Selic (${fmt(selic)}%) — o mercado espera juro menor no caminho.`
          : `igual à Selic (${fmt(selic)}%) — sem prêmio pelo prazo de 10 anos.`]
        .filter(Boolean).join("; ")),
    que: "Taxa fixa que o governo paga pra captar por 10 anos — o <strong>preço do dinheiro longo</strong> e a régua de todo título pré-fixado.",
    porque: "Quando sobe, o preço de quem já tem título longo <strong>cai no extrato</strong> (marcação a mercado) e o crédito longo encarece. Quando cai, o contrário.",
    cliente: suavizarTaxaAlta("A taxa contratada não muda, o caminho sim. Taxa nesse nível só existe porque o juro está alto: entrar agora e realizar quando o ciclo virar.", selic),
    gatilho: "abrir por fiscal ou inflação — o extrato do pré longo sofre primeiro.",
  });

  /* --- IPCA+ 5 anos --- */
  const real5m = mudou["IPCA+ 5a (ANBIMA)"];
  const real5 = parseNum(real5m?.valor) ?? vert[5]?.ipca_mais ?? null;
  const pre5 = parseNum(mudou["Prefixada 5a (ANBIMA)"]?.valor) ??
    vert[5]?.prefixada ?? null;
  /* Inflação embutida por Fisher, dos dois vértices de 5 anos. */
  const embutida = vert[5]?.breakeven ??
    (pre5 != null && real5 != null
      ? ((1 + pre5 / 100) / (1 + real5 / 100) - 1) * 100 : null);
  const hzReal = hzMudou("IPCA+ 5a (ANBIMA)", true);
  const cardReal = real5 == null ? semDado("IPCA+ 5 anos · juro real",
    "Quanto o título paga <strong>acima do IPCA</strong>, travado na compra.",
    "É a proteção contra inflação precificada: inflação média acima da embutida, IPCA+ ganha do pré; abaixo, perde.",
    "Pra objetivo longo, é o ganho real contratado — sem o número, não dá pra comparar com o pré.")
  : card({
    rot: "IPCA+ 5 anos · juro real",
    porqueHoje: pqHoje(real5m),
    num: `${fmt(real5)}% <small>acima da inflação</small>`,
    ref: `curva ANBIMA${real5m?.referencia ? " · " + real5m.referencia : d.curva?.data ? " · " + d.curva.data : ""}`,
    seletor: seletorDe(real5m, hzReal, " p.p.", (v) => `${fmt(v)}%`),
    extra: embutida == null ? ""
      : `inflação embutida <b>${fmt(embutida)}% a.a.</b>`,
    ctx: leitura(
      [embutida == null ? "" : embutida > 4.5
        ? "Inflação embutida acima do teto da meta (4,50%) — o mercado não acredita em inflação na meta em 5 anos."
        : embutida >= 3
          ? "Inflação embutida dentro da faixa da meta (1,50–4,50%), acima do centro (3,00%)."
          : embutida >= 1.5
            ? "Inflação embutida dentro da faixa da meta (1,50–4,50%), abaixo do centro (3,00%) — o mercado acredita no Banco Central."
            : "Inflação embutida abaixo do piso da meta (1,50%) — o mercado espera inflação fraca demais."]
        .filter(Boolean).join("; ")),
    que: `Quanto o título paga <strong>acima do IPCA</strong>.${embutida != null && pre5 != null ? ` Com a inflação embutida, empata com o pré de 5 anos (${fmt(pre5)}%).` : ""}`,
    porque: embutida == null
      ? "É a proteção contra inflação precificada: inflação média acima da embutida, IPCA+ ganha do pré; abaixo, perde."
      : `Inflação média acima de ${fmt(embutida)}% ao ano, o IPCA+ ganha do pré; abaixo, perde.`,
    cliente: suavizarTaxaAlta("Pra objetivo longo — aposentadoria, previdência — é ganho real contratado com proteção, com taxa que só existe porque o juro está alto.", selic),
    gatilho: embutida != null && embutida > 4.5
      ? "a inflação embutida cair pra dentro da faixa da meta — sinal de credibilidade de volta."
      : "a inflação embutida sair da faixa da meta pra cima — sinal de credibilidade em risco.",
  });

  /* --- Dólar PTAX (nível já está no big4: aqui entra a leitura) --- */
  const dolarM = mudou["Dólar PTAX venda"];
  const dolarInd = ind["PTAX venda"];
  const dolar = parseNum(dolarM?.valor) ?? parseNum(dolarInd?.valor);
  const hzDolar = hzMudou("Dólar PTAX venda", false, dolarInd?.spark);
  const faixaDolar = faixaDe(dolarM, dolarInd?.spark, true);
  const cardDolar = dolar == null ? semDado("Dólar · PTAX venda",
    "Preço oficial do dólar. Caiu = real valorizou; subiu = real desvalorizou.",
    "Dólar alto encarece importado e combustível, pressiona a inflação e segura o corte da Selic.",
    "Quem tem ativo lá fora sente no extrato em reais — sem a cotação, não dá pra medir.")
  : card({
    rot: "Dólar · PTAX venda",
    porqueHoje: pqHoje(dolarM),
    /* Nível fica no big4/faixa; a referência datada fica aqui pra
       chip e faixa terem base declarada (PTAX é fechamento oficial
       do dia da referência, nunca parcial intraday). */
    num: "", ref: dolarM?.referencia
      ? `PTAX venda · fechamento · ${dolarM.referencia}` : "",
    seletor: seletorDe(dolarM, hzDolar, "%",
      (v, ehMax) => ehMax ? fmt(v) : `R$ ${fmt(v)}`, false,
      dolarInd?.spark),
    ctx: leitura(
      faixaDolar
        ? faixaDolar.pos >= 60
          ? "Dólar ainda caro nesse retrato."
          : faixaDolar.pos <= 40
            ? "Dólar barato nesse retrato."
            : "Sem extremo pra chamar de caro ou barato."
        : ""),
    que: "Preço oficial do dólar. Caiu = real valorizou; subiu = real desvalorizou.",
    porque: "Dólar alto encarece importado e combustível → <strong>inflação</strong> → Banco Central segura o corte da Selic. Baixo faz o caminho inverso e ajuda a bolsa.",
    cliente: "Quem tem fundo cambial ou ativo lá fora perde em reais quando o dólar cai — é o preço da proteção, não erro da carteira.",
    gatilho: "o juro dos EUA subir de forma consistente e puxar o dólar global — aí a proteção volta a custar caro.",
  });

  /* --- Ibovespa (idem: leitura, não repetição do big4) --- */
  const ibovM = mudou["Ibovespa"];
  const ibovInd = ind["Ibovespa"];
  const ibov = parseNum(ibovM?.valor) ?? parseNum(ibovInd?.valor);
  const hzIbov = hzMudou("Ibovespa", false, ibovInd?.spark);
  const faixaIbov = faixaDe(ibovM, ibovInd?.spark, true);
  const max5 = String(ibovInd?.leitura || "").match(
    /([\d,]+)% (abaixo|acima) da máxima de 5 anos \(([\d.]+) em (\d{2}\/\d{2}\/\d{4})\)/);
  const ruido = hzIbov.dia != null && hzIbov.semana != null &&
    hzIbov.dia * hzIbov.semana < 0;
  const cardIbov = ibov == null ? semDado("Ibovespa",
    "Índice das ações mais negociadas da B3 — bancos, Petrobras e Vale pesam muito.",
    "Com a Selic alta, a renda fixa paga bem sem risco de bolsa: ação precisa prometer mais pra atrair dinheiro.",
    "Sem o índice, não dá pra separar ruído de tendência na conversa.")
  : card({
    rot: "Ibovespa",
    porqueHoje: pqHoje(ibovM),
    num: "", ref: ibovM?.referencia
      ? `B3 · ${refFoto(ibovM.referencia, ibovM.parcial)}` : "",
    seletor: seletorDe(ibovM, hzIbov, "%", (v) => fmt(v, 0), false,
      ibovInd?.spark),
    ctx: leitura(
      ruido ? "Dia e semana em direções opostas — ruído, não tendência." : ""),
    que: "Índice das ações mais negociadas da B3 — bancos, Petrobras e Vale pesam muito. Não é “a bolsa inteira”.",
    porque: selic == null
      ? "Juro caindo no futuro é o vento a favor clássico da bolsa; juro alto faz a renda fixa competir sem risco."
      : `Com Selic a ${fmt(selic)}%, a renda fixa paga bem sem risco de bolsa: ação precisa prometer mais. Juro caindo no futuro é o vento a favor.`,
    cliente: ruido
      ? "Dia contra a semana é ruído, não tendência. Quem vende no susto troca o ativo barato pelo caro."
      : "Nível sozinho não diz se está caro ou barato — a faixa e o juro longo dizem mais que o dia.",
    gatilho: "o juro longo fechar de forma consistente — aí o dinheiro migra da renda fixa pra bolsa.",
  });

  /* --- Juro EUA 10 anos --- */
  const ust = ov["UST 10a"];
  const ustVal = ust && diasUteisAteEdicao(ust.referencia) < 3
    ? parseNum(ust.valor) : parseNum(ind["UST 10a"]?.valor);
  const hzUst = hzOvernight("UST 10a", true);
  const faixaUst = faixaDe(ust, ust?.spark || ind["UST 10a"]?.spark);
  const difTile = ind["Diferencial BR–EUA 10a"];
  const diferenca = (difTile
    ? parseNum(difTile.valor) / (/bp/.test(difTile.valor || "") ? 100 : 1)
    : null) ?? (pre10 != null && ustVal != null ? pre10 - ustVal : null);
  const cardUst = ustVal == null ? semDado("Juro EUA 10 anos",
    "Quanto o governo dos EUA paga pra captar por 10 anos — a <strong>régua do dinheiro no mundo</strong>.",
    "Juro americano subindo puxa o dólar global e pressiona real e curva longa aqui.",
    "É o canal externo que explica pré e bolsa sofrendo sem notícia brasileira.")
  : card({
    rot: "Juro EUA 10 anos",
    porqueHoje: pqHoje(ust),
    num: `${fmt(ustVal)}% <small>ao ano</small>`,
    ref: `Treasury 10a${(ust?.referencia || ind["UST 10a"]?.referencia) ? " · " + refFoto(ust?.referencia || ind["UST 10a"].referencia, ust?.parcial) : ""}`,
    seletor: seletorDe(ust, hzUst, " p.p.", (v) => `${fmt(v)}%`,
      ust && diasUteisAteEdicao(ust.referencia) >= 3,
      ind["UST 10a"]?.spark),
    ctx: leitura(
      diferenca != null
        ? `Diferença pro juro longo brasileiro de ${fmt(diferenca)} p.p. — é o prêmio pra ficar no Brasil.`
        : ""),
    que: "Quanto o governo dos EUA paga pra captar por 10 anos — a <strong>régua do dinheiro no mundo</strong>: todo o resto compete com ela.",
    porque: "Sobe → dólar global forte → dinheiro sai de emergente → <strong>real pressionado e curva longa abrindo</strong>. O canal externo mais direto que existe.",
    cliente: "Na conversa, separa o que veio de fora do que é a carteira: extrato caindo com esse juro subindo não é erro de escolha aqui.",
    gatilho: faixaUst && faixaUst.pos <= 20
      ? "subir de forma consistente — pressiona dólar e juro longo aqui."
      : "recuar de forma consistente — alivia dólar e juro longo aqui.",
  });

  /* --- Brent --- */
  const brent = ov["Petróleo Brent"];
  const brentVal = brent && diasUteisAteEdicao(brent.referencia) < 3
    ? parseNum(brent.valor) : null;
  const hzBrent = hzOvernight("Petróleo Brent", false);
  const faixaBrent = faixaDe(brent, brent?.spark);
  const cardBrent = brentVal == null ? semDado("Petróleo Brent",
    "Preço de referência do petróleo no mundo. O Brasil exporta petróleo, mas importa derivados.",
    "Petróleo subindo ajuda Petrobras e royalties, mas pressiona combustível e inflação.",
    "O mesmo fato ajuda um bolso e atrapalha o outro — sem o preço, não dá pra medir.")
  : card({
    rot: "Petróleo Brent",
    porqueHoje: pqHoje(brent),
    num: `US$ ${fmt(brentVal)}`,
    ref: refFoto(brent?.referencia, brent?.parcial),
    seletor: seletorDe(brent, hzBrent, "%", (v) => `US$ ${fmt(v)}`),
    ctx: leitura(
      hzBrent.dia != null && Math.abs(hzBrent.dia) >= 2
        ? `${hzBrent.dia < 0 ? "Queda" : "Alta"} forte ${brent?.parcial || (brent?.referencia === hojeEdicao && (horaEdicao == null || horaEdicao < 18)) ? "hoje, ainda no parcial — dia parcial não fecha tendência" : "no fechamento"}${hzBrent.semana != null && hzBrent.semana * hzBrent.dia < 0 ? `, ainda ${hzBrent.semana > 0 ? "acima" : "abaixo"} do nível de uma semana atrás` : ""}.`
        : hzBrent.semana != null && hzBrent.mes != null && hzBrent.semana * hzBrent.mes < 0
          ? "Semana e mês em direções opostas — movimento dentro da faixa, não tendência longa confirmada."
          : ""),
    que: "Preço de referência do petróleo no mundo. O Brasil exporta petróleo, mas importa derivados.",
    porque: "Sobe → <strong>Petrobras e royalties ganham</strong>, mas o combustível pressiona a <strong>inflação</strong> e segura o corte da Selic. Ajuda a bolsa e atrapalha o juro.",
    cliente: "Quem tem Petrobras comemora; quem espera corte de juro pro pré longo ganhar, espera mais. Mesmo fato, dois bolsos opostos.",
    gatilho: faixaBrent
      ? `romper o topo da faixa (US$ ${fmt(faixaBrent.max)}) e ficar — vira pressão de inflação, não ruído.`
      : "alta consistente virar pressão de inflação, não só oscilação da semana.",
  });

  /* --- VIX --- */
  const vix = ov["VIX"];
  const vixVal = vix && diasUteisAteEdicao(vix.referencia) < 3
    ? parseNum(vix.valor) : parseNum(ind["VIX"]?.valor);
  const hzVix = hzOvernight("VIX", false);
  const faixaVix = faixaDe(vix, vix?.spark || ind["VIX"]?.spark);
  const cardVix = vixVal == null ? semDado("VIX · medo do mercado",
    "Preço do “seguro” contra queda da bolsa americana: sobe quando o investidor paga caro por proteção.",
    "Medo alto lá fora tira dinheiro de emergente primeiro: dólar sobe e Ibovespa cai aqui.",
    "É o termômetro do apetite por risco na conversa com o cliente.")
  : card({
    rot: "VIX · medo do mercado",
    porqueHoje: pqHoje(vix),
    num: `${fmt(vixVal, 1)} <small>pontos</small>`,
    ref: refFoto(vix?.referencia || ind["VIX"]?.referencia, vix?.parcial),
    seletor: seletorDe(vix, hzVix, "%", (v) => fmt(v, 1),
      vix && diasUteisAteEdicao(vix.referencia) >= 3,
      ind["VIX"]?.spark),
    ctx: leitura(
      vixVal < 20 ? "Abaixo de 20 — medo baixo."
        : vixVal < 30 ? "Entre 20 e 30 — atenção, proteção ficou cara."
        : "Acima de 30 — medo alto, fuga de risco."),
    que: "Preço do “seguro” contra queda da bolsa americana: sobe quando o investidor paga caro por proteção.",
    porque: "Medo alto lá fora → dinheiro foge de emergente primeiro → <strong>dólar sobe e Ibovespa cai aqui</strong>, mesmo sem notícia brasileira.",
    cliente: vixVal < 20
      ? "Medo baixo não é sinal de comprar tudo: é o ambiente em que o cliente aceita risco — e em que se combina o plano pra quando o medo voltar."
      : "Medo alto não é ordem de vender: é o momento de conferir se o plano combinado aguenta a oscilação.",
    gatilho: vixVal < 20
      ? "passar de 20 e acelerar — atenção; acima de 30, fuga de risco."
      : "voltar pra baixo de 20 de forma consistente — alívio confirmado.",
  });

  /* --- China/minério: futuro CME 62% Fe CFR China (não é spot);
     sem dado fresco degrada pra proposta declarada, sem número. --- */
  const minerio = ov["Minério de ferro 62% Fe"];
  const minerioVal = minerio && diasUteisAteEdicao(minerio.referencia) < 3
    ? parseNum(minerio.valor) : null;
  const hzMinerio = hzOvernight("Minério de ferro 62% Fe", false);
  const faixaMinerio = faixaDe(minerio, minerio?.spark);
  const cardMinerio = minerioVal == null
    ? semDado("China · minério de ferro") : card({
    rot: "China · minério de ferro",
    porqueHoje: pqHoje(minerio),
    num: `US$ ${fmt(minerioVal)} <small>/t</small>`,
    ref: `futuro CME 62% Fe CFR China · ${refFoto(minerio.referencia, minerio.parcial)}`,
    seletor: seletorDe(minerio, hzMinerio, "%",
      /* Ponta com as mesmas casas do número: 88,89 no piso com
         ponta "US$ 89" lia valor abaixo do mínimo da faixa. */
      (v) => `US$ ${fmt(v)}`),
    ctx: "",
    que: "Preço do minério que a China compra do Brasil (futuro CME 62% Fe, entregue na China — não é o preço à vista).",
    porque: "Minério sobe → <strong>Vale e balança comercial ganham</strong> → dólar entra, real ajuda. O canal China→Brasil mais direto — mais que qualquer índice asiático.",
    cliente: "Quem tem Vale ou fundo de ações sente esse preço no extrato sem saber o nome dele — é ele que explica parte do dia da bolsa.",
    gatilho: faixaMinerio
      ? `romper o topo da faixa (US$ ${fmt(faixaMinerio.max, 0)}/t) e ficar — vira vento a favor de Vale e do real, não ruído.`
      : "alta consistente virar vento a favor de Vale e do real, não só oscilação da semana.",
  });

  /* DI de janeiro e IFIX (revisão 23/12): a faixa "Pregão BR" em
     texto corrido era estranha ao modelo — mesmo padrão didático
     dos outros cards, ocupando a linha inteira em duas metades
     (grade de 4: 8 cards + 2 largos, sem órfão). DI é a trajetória
     de Selic precificada (conversa de pré/pós); IFIX é a cota dos
     fundos imobiliários que o cliente tem. Sem dado fresco, o card
     some e a ausência é declarada uma vez, como os demais. */
  const fresco = (m) => m && diasUteisAteEdicao(m.referencia) < 3
    && parseNum(m.valor) != null;
  const dis = Object.values(mudou)
    .filter((m) => /^DI futuro jan\//.test(m.rotulo || "") && fresco(m))
    .sort((a, b) => a.rotulo.localeCompare(b.rotulo));
  const di = dis[dis.length - 1] || null;  // janeiro mais longo
  const diCurto = dis.length > 1 ? dis[0] : null;
  const hzDI = di ? (di.horizontes || {}) : {};
  const diVal = di ? parseNum(di.valor) : null;
  const cardDI = !di ? semDado("DI futuro · trajetória da Selic") : card({
    largo: true,
    rot: `${di.rotulo.replace(" (B3)", "")} · trajetória da Selic`,
    porqueHoje: pqHoje(di),
    num: `${fmt(diVal)}% <small>ao ano</small>`,
    ref: `B3 · ${refFoto(di.referencia, di.parcial)}`,
    seletor: seletorDe(di, {dia: hzDI.dia ??
        parseNum(semBp(String(di.delta || ""))),
      semana: hzDI.semana, mes: hzDI.mes, meses12: hzDI.meses12},
      " p.p.", (v) => `${fmt(v)}%`),
    extra: diCurto ? `${esc(diCurto.rotulo.replace("DI futuro ", "").replace(" (B3)", ""))} <b>${fmt(parseNum(diCurto.valor))}%</b>` : "",
    ctx: leitura(selic == null ? "" : diVal < selic
      ? `Abaixo da Selic de hoje (${fmt(selic)}%): o mercado precifica juro menor no caminho até esse janeiro.`
      : diVal > selic
        ? `Acima da Selic de hoje (${fmt(selic)}%): o mercado precifica juro maior no caminho até esse janeiro.`
        : `Igual à Selic de hoje (${fmt(selic)}%): sem corte nem alta precificados até esse janeiro.`),
    que: "Taxa que o mercado trava hoje pro CDI acumulado até esse janeiro — é a <strong>trajetória da Selic precificada</strong>, não uma previsão do Banco Central.",
    porque: "É dessa curva que saem os preços do pré e do pós na prateleira: DI caindo, quem já travou pré ganha na marcação; DI subindo, o contrário.",
    cliente: "Quando o cliente pergunta “a Selic cai quando?”, é esse número que responde o que o mercado já colocou no preço — o resto é opinião.",
    gatilho: "o Focus ou o Banco Central mudarem a trajetória esperada — o DI repricifica antes da reunião.",
  });
  const ifixM = Object.values(mudou)
    .find((m) => /^IFIX/.test(m.rotulo || "") && fresco(m)) || null;
  const hzIfix = ifixM ? (ifixM.horizontes || {}) : {};
  const faixaIfix = ifixM ? faixaDe(ifixM) : null;
  const cardIfix = !ifixM ? semDado("IFIX · fundos imobiliários") : card({
    largo: true,
    rot: "IFIX · fundos imobiliários",
    porqueHoje: pqHoje(ifixM),
    num: `${fmt(parseNum(ifixM.valor), 0)} <small>pontos</small>`,
    ref: `B3 · ${refFoto(ifixM.referencia, ifixM.parcial)}`,
    seletor: seletorDe(ifixM, {dia: hzIfix.dia ??
        parseNum(semBp(String(ifixM.delta || ""))),
      semana: hzIfix.semana, mes: hzIfix.mes,
      meses12: hzIfix.meses12}, "%", (v) => fmt(v, 0)),
    ctx: leitura(faixaIfix
      ? faixaIfix.pos >= 60
        ? "Aqui o rendimento da renda fixa compete menos com a cota."
        : faixaIfix.pos <= 40
          ? "É o juro alto cobrando da cota, não necessariamente do imóvel."
          : "Sem extremo pra chamar a cota de barata ou cara."
      : ""),
    que: "Índice das cotas dos fundos imobiliários listados na B3 — mede <strong>preço de cota</strong>, não o rendimento mensal que cai na conta.",
    porque: "Selic e juro longo altos fazem a renda fixa competir com o dividendo do fundo: a cota cai mesmo com o imóvel alugado. Juro caindo faz o caminho inverso.",
    cliente: "Cota oscilando não é o fundo quebrando: separar preço de cota e renda mensal evita vender no susto o que foi comprado pra renda.",
    gatilho: faixaIfix
      ? `romper o topo da faixa (${fmt(faixaIfix.max, 0)} pontos) e ficar — sinal de que o juro longo aliviou de forma consistente.`
      : "o juro longo fechar de forma consistente — é o vento a favor da cota.",
  });
  return `<div class="cb-head"><h2>O que mexe com o Brasil</h2></div>
    <div class="cb-grade">${[cardPre, cardReal, cardDolar, cardIbov,
      cardUst, cardBrent, cardVix, cardMinerio, cardDI, cardIfix].join("")}</div>
    ${faltantes.length ? `<p class="nota">Sem dado nesta edição, fora da leitura: ${esc(faltantes.join(" · "))}.</p>` : ""}`;
}
function gradeHTML(d) {
  const grupos = {};
  for (const t of d.indicadores || []) {
    const st = simples(t);
    if (!st.valor || st.valor === "—") continue; // fora da leitura não vira tile de travessão
    (grupos[t.grupo] ||= []).push(st);
  }
  if (!Object.keys(grupos).length) return "";
  const deltaHTML = (t) => {
    /* Uma cor de direção por bloco (Wallace 21/12 15:20): o delta vs
       anterior vai neutro com seta; a cor é do gráfico da janela
       longa e do número dela embaixo do gráfico. */
    if (!t.delta) return "";
    const neg = String(t.delta).trim().startsWith("-");
    const pos = String(t.delta).trim().startsWith("+");
    const seta = neg ? "▼ " : pos ? "▲ " : "";
    /* "vs anterior" sem data não diz nada: a data do anterior vem
       do delta_rotulo (out/26, 12m até out/26...). Anterior com
       buraco vira "sem pregão anterior na base", sem número. */
    const sufixo = /desde| vs |sem pregão anterior/.test(String(t.delta))
      ? "" : t.deltaRotulo ? ` vs ${esc(t.deltaRotulo)}`
      : pos || neg ? " vs anterior" : "";
    /* Seta não substitui sinal: ▲ +0,19 p.p. · ▼ -0,10 p.p. */
    return `<span class="neutro-txt">${seta}${esc(String(t.delta).trim())}</span>${sufixo}`;
  };
  const graficoHTML = (t) => {
    if (t.escada) return escadaHTML(t.escada) +
      `<div class="t-janela">gráfico: ${escadaRotulo(t.escada)}</div>`;
    if (t.caminho.length >= 2) return sparkHTML(t.caminho) +
      (t.janelaDelta ? `<div class="t-janela">gráfico ${t.janelaRotulo}: <span class="${t.janelaDelta.cls}">${t.janelaDelta.seta} ${t.janelaDelta.texto}</span></div>` : "");
    /* Sem caminho honesto (buraco na base da curva): barrinha de
       posição na faixa com escala min–max, marcador neutro —
       posição não é direção, sem verde/vermelho/âmbar. */
    if (t.barra != null && t.faixaMin && t.faixaMax) return barraHTML(t.posFaixa ?? t.barra) +
      `<div class="t-faixa-escala"><span>mín. ${esc(t.faixaMin)}</span><span>máx. ${esc(t.faixaMax)}</span></div>`;
    return "";
  };
  return `<h2 class="secao">Indicadores · nível, movimento e referência</h2><p class="sub">Clique no nome: o que é, como julgar e o que muda. A faixa de cada cartão declara a própria janela.</p>` +
    Object.entries(grupos).map(([grupo, tiles]) =>
      `<h3 class="grupo">${esc(grupo)}</h3><div class="tiles">` + tiles.map((t) =>
        `<div class="tile"><div class="t-nome">${explicaTile(t) || esc(t.nome)}</div>
          <div class="t-valor">${esc(t.valor)}</div>
          <div class="t-delta">${deltaHTML(t)}${t.refData ? `<span class="t-refdata">${t.delta ? " · " : ""}ref. ${esc(dataCurta(t.refData))}</span>` : ""}</div>
          ${graficoHTML(t)}
          <div class="t-ref">${esc(t.refEsp || t.referencia || "")}</div>
          ${t.consequencia && ![t.selo, t.refEsp, t.referencia].some((x) => x && String(x).toLowerCase().includes(String(t.consequencia).toLowerCase().slice(0, 24))) ? `<div class="t-cons">${esc(t.consequencia)}</div>` : ""}
          ${t.prox ? `<div class="t-prox">próxima divulgação: ${esc(t.prox)}</div>` : ""}</div>`
      ).join("") + `</div>`).join("");
}
function curvaHTML(d) {
  const curva = d.curva || {};
  const v = curva.vertices || [];
  if (!v.length) return "";
  const serie = curva.serie || {};
  const anos = serie.anos?.length ? serie.anos : v.map((x) => x.anos);
  let pref = serie.prefixada?.length ? [...serie.prefixada] : v.map((x) => x.prefixada);
  let real = serie.ipca_mais?.length ? [...serie.ipca_mais] : v.map((x) => x.ipca_mais);
  const anosLinha = [...anos];
  /* Série ANBIMA para em 9,5a e o vértice de 10a ficava solto no
     fim da linha: anexa o vértice rotulado à própria linha. */
  const v10tmp = v.find((x) => x.anos === 10);
  if (v10tmp && Math.max(...anosLinha) < 10) {
    anosLinha.push(10); pref.push(v10tmp.prefixada); real.push(v10tmp.ipca_mais);
  }
  const be = v.map((x) => x.breakeven);
  const todos = [...pref, ...real, ...be].filter((x) => x != null);
  /* Eixo apertado nos dados (folga de 0,5 p.p.): min/max redondos
     com 1 p.p. de folga achatavam a curva num canto do gráfico. */
  const min = Math.floor((Math.min(...todos) - 0.5) * 2) / 2;
  const max = Math.ceil((Math.max(...todos) + 0.5) * 2) / 2;
  const X = (a) => 44 + a / 10 * 452; // eixo linear: log comprimia o prazo longo sem avisar
  const Y = (val) => 140 - (val - min) / (max - min) * 118;
  const linha = (vals, as) => vals.map((val, i) => val == null ? "" : `${X(as[i]).toFixed(1)},${Y(val).toFixed(1)}`).filter(Boolean).join(" ");
  const v5 = v.find((x) => x.anos === 5) || v[v.length - 1];
  const v10 = v.find((x) => x.anos === 10);
  /* Delta da janela com cor, sinal e data anterior declarada:
     "pregão anterior"/"1 mês" de 08/09 não é pregão nem mês. */
  const parseData = (t) => { const m = String(t || "").match(/(\d{2})\/(\d{2})\/(\d{4})/);
    return m ? Date.UTC(+m[3], +m[2] - 1, +m[1]) : null; };
  const deltaCurva = (vert, campo, dataAnt) => {
    /* delta_1mes_bp só existe com anterior a ~1 mês; fora disso o
       exportador manda delta_anterior_bp e a data dele — o fato
       entra com a data, nunca renomeado de mês. */
    let valor = vert?.[campo];
    if (parseNum(String(valor || "").replace("bp", "")) == null &&
        vert?.delta_anterior_bp) valor = vert.delta_anterior_bp;
    const bp = parseNum(String(valor || "").replace("bp", ""));
    if (bp == null || !dataAnt) return "";
    const sinal = String(valor).trim().startsWith("-") ? -Math.abs(bp) : Math.abs(bp);
    const dias = Math.round((parseData(curva.data) - parseData(dataAnt)) / 86400000);
    const janela = dias <= 10 ? "vs pregão anterior"
      : dias >= 23 && dias <= 37 ? "em ~1 mês"
      : `desde ${String(dataAnt).slice(0, 5)}`;
    const cls = sinal > 0 ? "sobe" : sinal < 0 ? "cai" : "neutro-txt";
    const seta = sinal > 0 ? "▲ +" : sinal < 0 ? "▼ -" : "";
    return ` <span class="${cls}">${seta}${fmt(Math.abs(sinal) / 100)} p.p.</span> <span class="sem">${janela}</span>`;
  };
  return `<div class="card"><h2>Quanto o mercado paga pra emprestar ao governo</h2><p class="nota">Curva ANBIMA${curva.data ? " de " + esc(curva.data) : ""} · prazo em anos × taxa ao ano.</p>
    <svg class="curva-svg" viewBox="0 0 520 170" width="100%" role="img" aria-label="Curva de juros">
    <line x1="40" y1="140" x2="500" y2="140" stroke="#24344f"/><line x1="40" y1="20" x2="40" y2="140" stroke="#24344f"/>
    ${[min, (min + max) / 2, max].map((g) => `<g font-size="10" fill="#93a1b8"><line x1="44" y1="${Y(g).toFixed(1)}" x2="496" y2="${Y(g).toFixed(1)}" stroke="#1a2740"/><text x="2" y="${(Y(g) + 3).toFixed(1)}">${fmt(g, 1)}%</text></g>`).join("")}
    <polyline fill="none" stroke="#f5b942" stroke-width="2.5" points="${linha(pref, anosLinha)}"/>
    <polyline fill="none" stroke="#38bdf8" stroke-width="2.5" points="${linha(real, anosLinha)}"/>
    <polyline fill="none" stroke="#7aa2f7" stroke-width="2" stroke-dasharray="5 4" points="${linha(be, v.map((x) => x.anos))}"/>
    ${v.map((x) => `<circle cx="${X(x.anos).toFixed(1)}" cy="${Y(x.prefixada).toFixed(1)}" r="3" fill="#f5b942"/><circle cx="${X(x.anos).toFixed(1)}" cy="${Y(x.ipca_mais).toFixed(1)}" r="3" fill="#38bdf8"/>`).join("")}
    <g fill="#93a1b8" font-size="11">${[1, 2, 3, 5, 10].map((a) => `<text x="${X(a).toFixed(1)}" y="158" text-anchor="middle">${a === 1 ? "1 ano" : a === 10 ? "10 anos" : a}</text>`).join("")}</g>
    ${v10 ? `<g font-size="12" font-weight="700" text-anchor="end"><text x="494" y="${(Y(v10.prefixada) - 7).toFixed(1)}" fill="#f5b942">${fmt(v10.prefixada)}%</text><text x="494" y="${(Y(v10.ipca_mais) - 7).toFixed(1)}" fill="#38bdf8">${fmt(v10.ipca_mais)}%</text></g>` : ""}
    </svg>
    <div class="legenda"><span style="color:#f5b942">— taxa fixa (pré)</span><span style="color:#38bdf8">— IPCA + taxa real</span><span style="color:#7aa2f7">- - inflação que o mercado espera</span></div>
    <p class="curva-num">Em 5 anos: pré paga <b>${fmt(v5.prefixada)}%</b>${deltaCurva(v5, "delta_1mes_bp", serie.mes_anterior_data)} · IPCA+ paga inflação <b>+ ${fmt(v5.ipca_mais)}%</b>${v10 ? ` · em 10 anos, pré <b>${fmt(v10.prefixada)}%</b>${deltaCurva(v10, "delta_1mes_bp", serie.mes_anterior_data)}` : ""}</p>
    <details><summary>O que é isso?</summary><div class="det">A linha tracejada é a inflação que o mercado espera: em 5 anos, ${fmt(v5.breakeven)}% ao ano — ${v5.breakeven > 4.5 ? "acima do teto da meta de 4,50%: o mercado não espera inflação de volta à meta tão cedo" : v5.breakeven < 1.5 ? "abaixo do piso da meta de 1,50%: o mercado espera inflação fraca demais" : "dentro da faixa da meta (piso 1,50%, teto 4,50%)"}.<br><b>E daí:</b> inflação média de 5 anos acima de ${fmt(v5.breakeven)}%, o IPCA+ ganha do pré; abaixo, o pré ganha. ${esc(suavizarTaxaAlta("A taxa de entrada é a que só existe porque o juro está alto, e quem travou realiza quando o ciclo virar.", selicDe(d)))}</div></details>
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
    /* Mesma janela do bloco Focus: acumulado de 9 semanas. */
    const v = l?.sequencia?.acumulado ?? parseNum(l?.revisao_9sem);
    return l && v != null ? {v, ano:l.ano} : null; };
  // sinal: +1 confirma a direção da frente, -1 vai contra, 0 neutro
  const S = (rotulo, valor, voto, antecedente) => ({rotulo, valor, voto, antecedente: !!antecedente});
  const frentes = [];
  { const sinais=[];
    if (val("IPCA 12 meses")!=null) sinais.push(S("IPCA 12m", ind["IPCA 12 meses"].valor, val("IPCA 12 meses")>4.5?1:val("IPCA 12 meses")<3?-1:0));
    if (delta("IPCA-15 do mês")!=null) sinais.push(S("IPCA-15", ind["IPCA-15 do mês"].valor, delta("IPCA-15 do mês")>0.05?1:delta("IPCA-15 do mês")<-0.05?-1:0, true));
    if (val("Breakeven 5a (Fisher)")!=null) sinais.push(S("Inflação que o mercado espera (5a)", ind["Breakeven 5a (Fisher)"].valor, val("Breakeven 5a (Fisher)")>4.5?1:val("Breakeven 5a (Fisher)")<3?-1:0, true));
    const fr=focusRev("IPCA (%)"); if (fr?.v!=null) sinais.push(S(`Expectativa de inflação ${fr.ano} (Focus, 9 sem.)`, (fr.v>0?"+":fr.v<0?"-":"")+fmt(Math.abs(fr.v))+" p.p.", fr.v>0.02?1:fr.v<-0.02?-1:0, true));
    frentes.push({nome:"Inflação", tese:"alta", teseContra:"caindo", cons:"segura a Selic alta por mais tempo", consContra:"abre espaço pra Selic cair", sinais}); }
  { const sinais=[];
    /* Régua: Selic contra inflação 12m (juro real), não corte absoluto. */
    if (val("Meta Selic")!=null && val("IPCA 12 meses")!=null) {
      /* Mesma conta composta do resto do site: subtração simples
         (8,93 p.p.) brigava com o juro real de Respostas (7,87%). */
      const real12 = ((1 + val("Meta Selic") / 100) / (1 + val("IPCA 12 meses") / 100) - 1) * 100;
      sinais.push(S("Juro real (Selic contra IPCA 12m)", fmt(real12)+"%",
        real12>4?1:real12<1?-1:0));
    }
    if (val("ANBIMA 10a")!=null) sinais.push(S("Juro longo Brasil 10 anos", ind["ANBIMA 10a"].valor,
      /topo|perto do topo/i.test(ind["ANBIMA 10a"].selo||"")?1:/fundo/i.test(ind["ANBIMA 10a"].selo||"")?-1:0));
    /* Juros sem voto Focus duplicado: inflação/atividade já carregam a expectativa. */
    frentes.push({nome:"Juros", tese:"altos", teseContra:"baixos", cons:"pós acompanha a Selic alta; pré longo perde na marcação se a curva abrir", consContra:"travar taxa longa fica mais importante", sinais}); }
  { const sinais=[];
    /* Movimento só com magnitude: |dado| < 0,2 p.p. é neutro, não
       voto (+0,12% de atividade não é "crescendo" contra a frente). */
    const neg=(n,r)=>{ if(val(n)!=null) sinais.push(S(r, ind[n].valor, Math.abs(val(n))<0.2?0:val(n)<0?1:-1)); };
    neg("PIB t/t","PIB do trimestre"); neg("Indústria PIM m/m","Indústria"); neg("Serviços PMS m/m","Serviços");
    neg("IBC-Br mensal","Atividade mensal"); neg("Varejo PMC m/m","Varejo");
    if (val("Desemprego PNAD")!=null) sinais.push(S("Desemprego", ind["Desemprego PNAD"].valor, /mínimo|fundo/i.test(ind["Desemprego PNAD"].selo||"")?-1:/máximo|topo/i.test(ind["Desemprego PNAD"].selo||"")?1:0));
    const fr=focusRev("PIB Total (%)"); if (fr?.v!=null) sinais.push(S(`Expectativa de PIB ${fr.ano} (Focus, 9 sem.)`, (fr.v>0?"+":fr.v<0?"-":"")+fmt(Math.abs(fr.v))+" p.p.", fr.v<-0.02?1:fr.v>0.02?-1:0, true));
    frentes.push({nome:"Atividade", tese:"caindo", teseContra:"crescendo", cons:"lucro das empresas e emprego tendem a piorar", consContra:"lucro e emprego tendem a melhorar", sinais}); }
  { const sinais=[];
    if (val("Dívida bruta")!=null) sinais.push(S("Dívida bruta", ind["Dívida bruta"].valor, /recorde|topo/i.test(ind["Dívida bruta"].selo||"")||delta("Dívida bruta")>0.2?1:delta("Dívida bruta")<-0.2?-1:0));
    if (val("Primário 12m gov. central")!=null) sinais.push(S("Primário 12m", ind["Primário 12m gov. central"].valor, val("Primário 12m gov. central")<0?1:-1));
    frentes.push({nome:"Fiscal", tese:"dívida alta", teseContra:"pressão fiscal menor", cons:"juro de longo prazo tende a ficar alto", consContra:"juro de longo prazo pode cair", sinais}); }
  { const sinais=[];
    if (val("Inadimplência total")!=null) sinais.push(S("Inadimplência", ind["Inadimplência total"].valor, delta("Inadimplência total")>0.05?1:delta("Inadimplência total")<-0.05?-1:0));
    if (val("Juros às famílias (PF)")!=null) sinais.push(S("Juros às famílias", ind["Juros às famílias (PF)"].valor, /topo/i.test(ind["Juros às famílias (PF)"].selo||"")?1:/fundo/i.test(ind["Juros às famílias (PF)"].selo||"")?-1:0));
    frentes.push({nome:"Crédito", tese:"caro", teseContra:"mais barato", cons:"empréstimo caro e inadimplência alta", consContra:"empréstimo mais barato", sinais}); }
  { const sinais=[];
    if (val("VIX")!=null) sinais.push(S("Medo global (VIX)", ind["VIX"].valor, val("VIX")>=30?1:val("VIX")<20?-1:0, true));
    if (delta("PTAX venda")!=null) sinais.push(S("Dólar (dia)", ind["PTAX venda"].valor, delta("PTAX venda")>0.3?1:delta("PTAX venda")<-0.3?-1:0));
    if (delta("Diferencial BR–EUA 10a")!=null) sinais.push(S("Diferença de juro BR–EUA", ind["Diferencial BR–EUA 10a"].valor, delta("Diferencial BR–EUA 10a")>5?1:delta("Diferencial BR–EUA 10a")<-5?-1:0));
    if (val("Balança comercial mês")!=null) sinais.push(S("Balança comercial", ind["Balança comercial mês"].valor, val("Balança comercial mês")<0?1:-1));
    if (delta("Ibovespa")!=null) sinais.push(S("Ibovespa (dia)", ind["Ibovespa"].valor, delta("Ibovespa")<-0.5?1:delta("Ibovespa")>0.5?-1:0));
    /* Consequência com mecanismo e régua, não "estresse" solto. */
    const vixV = val("VIX");
    frentes.push({nome:"Externo", tese:"mercado nervoso", teseContra:"mercado mais calmo",
      cons: vixV != null && vixV >= 30
        ? `VIX em ${fmt(vixV, 1)} (acima de 30): fuga de risco pressiona dólar e bolsa aqui`
        : "medo lá fora pressiona dólar e bolsa aqui, mesmo sem notícia brasileira",
      consContra: vixV != null && vixV < 20
        ? `VIX em ${fmt(vixV, 1)} (abaixo de 20): medo baixo lá fora não pressiona dólar nem curva aqui`
        : "canal externo sem pressão sobre dólar e curva nesta leitura",
      sinais}); }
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
  /* Síntese = mecanismo + número + consequência: cada afirmação
     carrega o número que a sustenta ou não entra. */
  const ipca12 = val("IPCA 12 meses"), selicV = val("Meta Selic");
  const inflTxt = ipca12 != null
    ? `inflação de 12 meses em ${fmt(ipca12)}% (${ipca12 > 4.5 ? "acima do teto de 4,50%" : ipca12 >= 3 ? "acima do centro de 3,00%" : "abaixo do centro de 3,00%"})`
    : "inflação";
  const ativTxt = ativ
    ? `atividade com ${ativ.forca > 0 ? ativ.pro : ativ.contra} de ${ativ.total} sinais ${ativ.forca > 0 ? "caindo" : "crescendo"}`
    : "atividade";
  let sintese;
  const focusSelicLin=(d.focus?.linhas||[]).filter(l=>/Selic/.test(l.indicador)).sort((a,b)=>b.ano-a.ano)[0];
  const focusTxt = focusSelicLin && selicV != null
    ? (parseNum(focusSelicLin.mediana) < selicV
        ? `. O Focus projeta Selic de ${fmt(parseNum(focusSelicLin.mediana))}% no fim de ${focusSelicLin.ano}, abaixo dos ${fmt(selicV)}% de hoje`
        : `. O Focus projeta Selic de ${fmt(parseNum(focusSelicLin.mediana))}% no fim de ${focusSelicLin.ano}, sem corte líquido até lá`)
    : "";
  if (ativ?.forca>0 && infl?.forca>0)
    sintese = `${inflTxt.charAt(0).toUpperCase() + inflTxt.slice(1)} segura a Selic${selicV != null ? ` em ${fmt(selicV)}%` : ""}; ${ativTxt} abre espaço pro corte — as duas forças disputam o próximo passo do Copom` + focusTxt;
  else if (ativ?.forca>0 && infl?.forca<0)
    sintese = `${ativTxt.charAt(0).toUpperCase() + ativTxt.slice(1)} e ${inflTxt} abrem espaço pra Selic cair` + focusTxt;
  else if (ativ?.forca<0 && infl?.forca>0)
    sintese = `${ativTxt.charAt(0).toUpperCase() + ativTxt.slice(1)} com ${inflTxt}: o Copom não tem pressa de cortar a Selic` + focusTxt;
  else if (ativ?.forca<0 && infl?.forca<0)
    sintese = `${ativTxt.charAt(0).toUpperCase() + ativTxt.slice(1)} e ${inflTxt}: cenário pra Selic cair sem machucar o crescimento` + focusTxt;
  else
    sintese = `Sinais sem direção conjunta (${inflTxt}; ${ativTxt}): ainda não dá pra cravar o próximo passo da Selic` + focusTxt;
  if (ext && ext.total>=3 && ext.forca!==0) {
    const dolarD = delta("PTAX venda");
    const partes = [];
    /* VIX tem card logo abaixo com o número: aqui só a
       consequência do canal, sem repetir o nível. Dólar é PTAX
       do último fechamento, com a data — não "no dia" de hoje. */
    if (dolarD != null) {
      const refPtax = String(ind["PTAX venda"]?.refData || "").slice(0, 5);
      partes.push(`dólar ${dolarD > 0 ? "▲ +" : dolarD < 0 ? "▼ -" : ""}${fmt(Math.abs(dolarD))}% no último fechamento PTAX${refPtax ? ` (${refPtax})` : ""}`);
    }
    if (partes.length)
      sintese += `. Lá fora: ${partes.join(" e ")} — ${ext.forca < 0 ? "canal externo sem pressionar dólar e curva aqui" : "canal externo pressionando dólar e bolsa aqui"}`;
  }
  const placar = validas.map(f=>{
    /* Numerador e barra acompanham a direção EXIBIDA: frente que
       inverteu (externo calmo) conta quem confirma o calmo, não 0. */
    const confirma = f.forca>0 ? f.pro : f.forca<0 ? f.contra : 0;
    const contraDir = f.forca>0 ? f.contra : f.forca<0 ? f.pro : 0;
    const pct = Math.round(confirma/f.total*100);
    const incompleta = f.total < 3;
    const cor = f.forca!==0 ? "var(--ambar,#f5b942)" : "#93a1b8";
    const votoDir = (s)=> f.forca<0 ? -s.voto : s.voto;
    return `<div class="cons-frente">
      <span class="cons-nome">${esc(f.nome)} <span class="cons-tese">${esc(f.forca>0?f.tese:f.forca<0?f.teseContra:"sinais mistos")}</span></span>
      <span class="cons-placar" style="color:${cor}">${confirma} de ${f.total} ${f.total===1?"sinal":"sinais"}</span>
      <span class="cons-barra" title="${confirma} ${confirma === 1 ? "confirma" : "confirmam"} a direção da frente, ${contraDir} ${contraDir === 1 ? "vai" : "vão"} contra, ${f.total-confirma-contraDir} ${f.total-confirma-contraDir === 1 ? "neutro" : "neutros"}"><span style="width:${pct}%;background:${cor}"></span><span style="width:${Math.round(contraDir/f.total*100)}%;background:#5b6b85;opacity:.7"></span></span>
      <span class="cons-top"><span class="cons-cons">${esc(f.forca>0?f.cons:f.forca<0?f.consContra:"sinais em direções opostas — não crava direção")}</span></span>
      </div>`;
  }).join("");
  return `<div class="card"><h2>Para onde a economia está indo</h2>
    <p class="cons-sintese">${esc(sintese)}.</p>
    ${placar}
    <p class="nota">Barra âmbar confirma a direção da frente; cinza vai contra. Cor aqui não diz bom ou ruim.</p>
  </div>`;
}
/* Metodologia do consolidado mora em Dados & Fontes, fora da face
   de Hoje: quem quer auditar o placar acha lá, com as fontes. */
function metodologiaConsolidadoHTML() {
  return `<div class="card secao"><h2>Para onde a economia está indo · como calculamos</h2>
    <p class="nota">Placar por frente, sem índice único. Cada indicador confirma, vai contra ou fica neutro por uma regra fixa do painel — os cortes são do painel, não réguas oficiais. Réguas: IPCA 12m e inflação esperada 5a contra a meta de 3,00% e a faixa de 1,50–4,50%; Selic contra a inflação de 12 meses (juro real); atividade pelo sinal do dado, com movimento menor que 0,2% no mês neutro; desemprego, dívida e juros às famílias pela posição na faixa histórica; primário pelo sinal; inadimplência pela direção; VIX pela convenção de mercado (abaixo de 20 calmo, 20–30 atenção, acima de 30 medo). Expectativa Focus entra pela revisão acumulada de 9 semanas. Isso mostra a direção atual, não é uma previsão.</p></div>`;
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
    /* Virada recente: última revisão contra a janela de 9 semanas
       (Selic 2027 subiu no período, mas cortou 13,00 -> 12,75 na
       última). Declarar a virada e a consequência segue a recente,
       não a janela velha. */
    const sp = Array.isArray(l.spark) ? l.spark.filter((x) => typeof x === "number") : [];
    const ult = sp.length >= 2 ? sp[sp.length - 1] - sp[sp.length - 2] : 0;
    const virada = (sobe && ult < 0) || (cai && ult > 0);
    const fmtVal = (v) => /Câmbio/.test(nome) ? `R$ ${fmt(v)}` : `${fmt(v)}%`;
    const viradaTxt = virada
      ? ` Mas virou na última semana: ${ult < 0 ? "cortou" : "subiu"} de ${fmtVal(sp[sp.length - 2])} para ${fmtVal(sp[sp.length - 1])}.`
      : "";
    if (!sobe && !cai)
      return `Projeção de ${anoSeq} subiu em ${q.sobe} e caiu em ${q.cai} das ${q.semanas} semanas (${acum} no período): sem revisão consistente, sozinha não muda a conversa com o cliente.`;
    const fato = (sobe
      ? `▲ Mercado subiu a projeção de ${anoSeq} em ${q.sobe} de ${q.semanas} ${q.semanas === 1 ? "semana" : "semanas"} (${acum} no período).`
      : `▼ Mercado cortou a projeção de ${anoSeq} em ${q.cai} de ${q.semanas} ${q.semanas === 1 ? "semana" : "semanas"} (${acum} no período).`)
      + viradaTxt;
    const sobeEfetivo = virada ? ult > 0 : sobe;
    /* Cadeia completa (Wallace 21/12): fato -> mecanismo -> bolso.
       Nada de "pressiona o pré" sem dizer que a curva abre e quem
       tem o título perde na marcação. */
    const cons = /IPCA/.test(nome)
      ? sobeEfetivo ? suavizarTaxaAlta("Inflação esperada mais alta segura o corte da Selic; quem tem pré longo perde na marcação se a curva abrir. IPCA+ acompanha a inflação, com taxa que só existe porque o juro está alto; se o ciclo virar, quem travou ganha na marcação.", selicDe(d))
             : "Inflação esperada caindo abre espaço pra Selic cair; a curva tende a fechar e quem tem pré longo ganha na marcação."
      : /Selic/.test(nome)
      ? sobeEfetivo ? "Projeção subindo não é alta da Selic: é corte menor que o esperado antes. Pós segue acompanhando a Selic enquanto ela estiver alta; pré longo só ganha na marcação se o corte vier maior que o projetado."
             : "Mercado vê o corte da Selic chegando: a taxa do pré novo tende a cair, então travar pré hoje ganha sentido antes da queda."
      : /PIB/.test(nome)
      ? sobeEfetivo ? "Economia mais forte eleva o lucro das empresas e reduz o risco de quem emprestou pra elas — bolsa e crédito privado ganham. Em compensação, segura o corte da Selic, então pré longo não ganha pela taxa."
             : "Economia mais fraca derruba o lucro das empresas e aumenta o risco de quem emprestou pra elas — bolsa e crédito privado sofrem. Em compensação, ajuda a Selic a cair, e quem tem pré longo ganha na marcação."
      : sobeEfetivo ? "Projeção revisada pra cima é menos alívio no câmbio do que o mercado via antes: importado e gasto em dólar seguem caros, e a inflação sente."
             : "Projeção revisada pra baixo é mais alívio no câmbio do que o mercado via antes: importado e gasto em dólar ficam mais baratos, e a inflação agradece.";
    return `<span class="neutro-txt">${fato}</span> ${cons}`;
  };
  const linhas = nomes.map((nome) => {
    const cel = anos.map((ano) => {
      const l = f.linhas.find((x) => x.indicador === nome && x.ano === ano);
      if (!l) return "<td>—</td>";
      const prefixo = /Câmbio/.test(nome) ? "R$&nbsp;" : "";
      const sufixo = /Câmbio/.test(nome) ? "" : "%";
      /* ± = desvio entre os economistas na mesma coleta: mede o
         acordo em volta da mediana, não é outra projeção. */
      const disp = l.dispersao
        ? `<div class="focus-disp" title="Desvio-padrão entre os economistas que responderam${l.respondentes ? ` (${l.respondentes} respostas)` : ""}: quanto maior, menos acordo sobre a projeção">${esc(l.dispersao)}${l.respondentes ? ` · ${esc(l.respondentes)} resp.` : ""}</div>`
        : "";
      return `<td><b>${prefixo}${esc(l.mediana)}${sufixo}</b>${disp}</td>`;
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
  const temDisp = f.linhas.some((l) => l.dispersao);
  return `<div class="card"><h2>${explicaTexto("Focus · o que os economistas esperam", "Focus", ["Pesquisa semanal do Banco Central com economistas de mercado: mediana do que eles esperam para inflação, Selic, PIB e câmbio.", "Pra julgar: inflação esperada acima do teto de 4,50% e Selic esperada alta no fim do ano dizem que o mercado não vê corte de juro tão cedo. Embaixo de cada linha, o que o mercado mudou na projeção nas últimas 9 semanas e o que isso muda pra você.", "E daí: inflação esperada subindo segura a Selic e pode abrir a curva, derrubando quem tem pré longo na marcação; inflação esperada caindo faz o contrário e abre espaço pra travar taxa antes de ela cair."])}</h2>
    <table class="focus-tab"><tr><th>projeção do mercado</th>${anos.map((a) => `<th>${a}</th>`).join("")}<th class="focus-spark">gráfico: 9 semanas</th></tr>${linhas}</table>
    <p class="nota">Respostas até ${esc(String(f.boletim || "").slice(0, 5))} · mediana de quem respondeu nos últimos 30 dias.${temDisp ? " O ± embaixo de cada projeção é o desvio entre os economistas: ± pequeno é acordo, ± grande é cenário disputado — trate a mediana como centro de uma faixa, não como número fechado." : ""} Gráfico e texto de cada linha: últimas 9 semanas, último ponto é a projeção de ${anoSeq}. Expectativa, não promessa.</p></div>`;
}

/* ---------- telas ---------- */
/* Frescor honesto (22/12/2026): site abriu a manhã com leitura da
   01:03 e notícias de ontem, sem aviso, porque as rodadas do
   GitHub atrasaram. O banner é calculado no navegador (relógio do
   leitor em Brasília), então envelhece junto com a página: dia
   útil, das 7h às 19h, leitura com mais de 3h — ou, a partir das
   9h, nenhuma notícia de hoje — declara a automação atrasada em
   vez de fingir edição da manhã. */
function bannerFrescorHTML(d, agoraMs) {
  /* Feriado é feriado: com calendario declarando sem pregão no
     Brasil em dia útil, o banner diz isso — não "automação
     atrasada" porque a leitura é do último fechamento. */
  const cal = calendarioHoje(d);
  if (cal && cal._semBR) {
    const dow = new Date(`${diaSPde(Date.now())}T12:00:00Z`).getUTCDay();
    const nome = nomeFeriadoLimpo(cal.br_nome) ? ` (${nomeFeriadoLimpo(cal.br_nome)})` : "";
    const prox = dataISOde(cal.proximo_pregao_br);
    if (dow >= 1 && dow <= 5)
      return `<p class="banner-feriado"><b>Hoje é feriado no Brasil${esc(nome)}:</b> sem pregão na B3${prox ? `; próximo pregão em ${esc(dataBRdeISO(prox))}` : ""}. Os números são do último fechamento, cada um com sua data.</p>`;
  }
  const gerado = d.gerado_em ? Date.parse(d.gerado_em) : NaN;
  if (!Number.isFinite(gerado)) return `<p class="banner-atraso"><b>Leitura sem hora declarada:</b> confira a data de cada número antes de usar — nada aqui é tempo real.</p>`;
  const agora = agoraMs != null ? agoraMs : Date.now();
  const partes = (ms) => Object.fromEntries(new Intl.DateTimeFormat("pt-BR",
    {timeZone: "America/Sao_Paulo", weekday: "short", day: "2-digit",
     month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
     hourCycle: "h23"}).formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
  const pa = partes(agora), pg = partes(gerado);
  const diaUtil = !["sáb", "dom"].some((s) => pa.weekday.startsWith(s));
  const hora = Number(pa.hour);
  if (!diaUtil || hora < 7 || hora >= 19) return "";
  const idadeH = (agora - gerado) / 3600000;
  const hojeTxt = `${pa.day}/${pa.month}/${pa.year}`;
  const datas = (d.noticias || []).map((n) => String(n.data || ""));
  const temHoje = datas.includes(hojeTxt);
  const maisRecente = datas.filter(Boolean).sort((a, b) => {
    const k = (s) => s.split("/").reverse().join("");
    return k(a) < k(b) ? -1 : 1;
  }).pop() || "";
  const semNoticiaHoje = !temHoje && hora >= 9;
  if (idadeH < -0.25) return `<p class="banner-atraso"><b>Hora da leitura no futuro:</b> confira a data de cada número antes de usar — nada aqui é tempo real.</p>`;
  if (idadeH <= 3 && !semNoticiaHoje) return "";
  const leitura = pg.day === pa.day && pg.month === pa.month
    ? `leitura das ${pg.hour}:${pg.minute}`
    : `leitura de ${pg.day}/${pg.month} às ${pg.hour}:${pg.minute}`;
  const noticiasTxt = temHoje ? "notícias de hoje"
    : maisRecente ? `notícias mais recentes de ${maisRecente.slice(0, 5)}`
    : "sem notícias nesta edição";
  return `<p class="banner-atraso"><b>Automação atrasada nesta manhã:</b> ` +
    `${esc(leitura)} · ${esc(noticiasTxt)}. Confira a data de cada ` +
    `número antes de usar — nada aqui é tempo real.</p>`;
}
function telaHoje(d) {
  const c = cenario(d);
  let frase = d.veredito?.manchete || "";
  let sub = d.veredito?.subtitulo || "";
  {
    // Deriva sempre da agenda da edição (espelho do exportador): manchete
    // gravada em JSON antigo não segura fato brasileiro fora da tela.
    const agendaLimpa = agendaEfetiva(d).filter((e) => !/monthly report|economic benefits/i.test(e.evento || ""));
    /* Divulgado não é gatilho futuro nem "hoje sai" (23/12/2026):
       alto futuro exclui divulgado; divulgado alto de hoje lidera
       em enquadramento pós, espelho do exportador. */
    const futuros = agendaLimpa.filter((e) => !e.divulgado);
    const alto = futuros.find((e) => /alto/i.test(e.impacto) && /brasil|^br$/i.test(e.regiao || "") && (e.dias ?? 99) <= 5)
      || futuros.find((e) => /alto/i.test(e.impacto) && (e.dias ?? 99) <= 3);
    const divulgadoHoje = agendaLimpa.filter((e) => e.divulgado && e.dias === 0 && /alto/i.test(e.impacto))
      .sort((a, b) => (/brasil|^br$/i.test(a.regiao || "") ? 0 : 1) - (/brasil|^br$/i.test(b.regiao || "") ? 0 : 1))[0];
    const dolarSem = c.dolarSemana;
    /* Pregão de hoje manda sobre a semana (22/12: manchete dizia
       "dólar caiu na semana" com bolsa caindo >1% e dólar subindo
       hoje). Fato intraday fresco (hoje, até 6h da edição, com hora
       da fonte) vira a cláusula; semana só como contraste no sub. */
    const gerMs = Date.parse(d.gerado_em || "");
    const hojeDir = {}, hojeMov = [];
    const frescas = (d.noticias || [])
      .map((n) => [Date.parse(n.publicado_em || ""), String(n.titulo || "")])
      .filter(([t]) => Number.isFinite(t) && Number.isFinite(gerMs)
        && gerMs - t >= 0 && gerMs - t <= 6 * 3600000
        && new Intl.DateTimeFormat("en-CA", {timeZone: "America/Sao_Paulo"}).format(new Date(t))
           === new Intl.DateTimeFormat("en-CA", {timeZone: "America/Sao_Paulo"}).format(new Date(gerMs)))
      .sort((a, b) => b[0] - a[0]);
    for (const [, titulo] of frescas) {
      for (const [ativo, rotulo] of [[/ibovespa/i, "bolsa"], [/dólar|dolar/i, "dólar"]]) {
        if (hojeDir[rotulo]) continue;
        const m = titulo.match(new RegExp(
          "(?:" + ativo.source + ").{0,40}?\\b(cai|sobe|recua|avança|queda|alta|baixa|negativo|positivo)\\b\\s*(mais de\\s*)?(\\d{1,2}(?:[.,]\\d{1,2})?\\s*%)?", "i"));
        if (!m || !m[3]) continue; // sem magnitude, não entra (23/12)
        const mag = parseFloat(m[3].replace("%", "").replace(",", "."));
        if (!(mag >= (rotulo === "bolsa" ? 0.7 : 0.4))) continue;
        const dir = /cai|recua|queda|baixa|negativo/i.test(m[1]) ? -1 : 1;
        hojeDir[rotulo] = dir;
        hojeMov.push(`${rotulo} ${dir < 0 ? "cai" : "sobe"} ${m[2] || ""}${m[3]} hoje`);
      }
    }
    /* Sem pregão no Brasil não há "bolsa hoje" na manchete, mesmo
       se notícia velha disser que caiu/subiu. */
    const calHoje = calendarioHoje(d);
    if (calHoje && calHoje._semBR) {
      delete hojeDir["bolsa"];
      for (let i = hojeMov.length - 1; i >= 0; i--)
        if (hojeMov[i].startsWith("bolsa")) hojeMov.splice(i, 1);
    }
    hojeMov.sort((a, b) => (a.startsWith("bolsa") ? 0 : 1) - (b.startsWith("bolsa") ? 0 : 1));
    const ibovSemM = String((d.mudou || []).find((m) => m.rotulo === "Ibovespa")?.semana || "")
      .match(/([+-][\d.,]+)% na semana/);
    const ibovSem = ibovSemM ? parseNum(ibovSemM[1]) : null;
    const semanaContra = [];
    if (hojeDir["dólar"] && dolarSem != null && dolarSem * hojeDir["dólar"] < 0
        && Math.abs(dolarSem) >= 0.7)
      semanaContra.push(`dólar ${dolarSem < 0 ? "caiu" : "subiu"} ${fmt(Math.abs(dolarSem))}%`);
    if (hojeDir["bolsa"] && ibovSem != null && ibovSem * hojeDir["bolsa"] < 0
        && Math.abs(ibovSem) >= 1)
      semanaContra.push(`bolsa ${ibovSem < 0 ? "caiu" : "subiu"} ${fmt(Math.abs(ibovSem))}%`);
    const notaSemana = semanaContra.length
      ? ` Na semana, porém, ${semanaContra.join(" e ")}.`
      : "";
    if (divulgadoHoje) {
      const e = divulgadoHoje;
      let nomePos = eventoSimples(e);
      nomePos = /^IPCA-15/.test(nomePos) ? "prévia da inflação (IPCA-15)"
        : nomePos.charAt(0).toLowerCase() + nomePos.slice(1);
      nomePos = nomePos.charAt(0).toUpperCase() + nomePos.slice(1);
      frase = (e.resultado_curto
        ? `${nomePos} veio em ${e.resultado_curto}${e.surpresa ? `, ${e.surpresa}` : ""}`
        : `${nomePos} já saiu hoje; resultado ainda não entrou na base`)
        + (hojeMov.length ? `; ${hojeMov.slice(0, 2).join(" e ")}` : "");
      /* Subtítulo pós-divulgação é só consequência: resultado,
         esperado e anterior já estão na manchete e na linha da
         agenda; repetir aqui era o fato três vezes. */
      const leituraPos = leituraPosLimpa(e.leitura_pos);
      const consPos = leituraPos || porqueImporta(e);
      sub = (consPos
        ? consPos.charAt(0).toUpperCase() + consPos.slice(1) +
          (/[.!?]$/.test(consPos) ? "" : ".")
        : "")
        + (futuros[0] && (futuros[0].dias ?? 99) <= 2 ? ` Próximo: ${eventoSimples(futuros[0]).toLowerCase()}, ${futuros[0].dias === 0 ? "hoje" : futuros[0].dias === 1 ? "amanhã" : `em ${futuros[0].dias} dias (${String(futuros[0].data || "").slice(0, 5)})`}.` : "")
        + notaSemana;
    } else if (alto) {
      const quando = alto.dias === 0 ? "Hoje" : alto.dias === 1 ? "Amanhã" : `Em ${alto.dias} dias (${String(alto.data || "").slice(0, 5)})`;
      let nomeAlto = eventoSimples(alto);
      /* Sigla não vira minúscula: "sai IGP-M", nunca "iGP-M"/"igp-m". */
      nomeAlto = /^IPCA-15/.test(nomeAlto) ? "prévia da inflação (IPCA-15)"
        : /^[A-Z]{2,}/.test(nomeAlto) ? nomeAlto
        : nomeAlto.charAt(0).toLowerCase() + nomeAlto.slice(1);
      frase = `${quando} sai ${nomeAlto}` +
        (hojeMov.length ? `; ${hojeMov.slice(0, 2).join(" e ")}`
          : dolarSem != null && Math.abs(dolarSem) >= 0.7
            ? `; dólar ${dolarSem < 0 ? "caiu" : "subiu"} ${fmt(Math.abs(dolarSem))}% na semana` : "");
      const importa = porqueImporta(alto);
      const espCurta = String(alto.expectativa_curta || "");
      const ehRef = /^referência/i.test(espCurta)
        || /focus ipca cheio|focus fim de ano/i.test(espCurta);
      if (ehRef && /ipca-15/i.test(alto.evento || "")) {
        /* Máximo informativo sem chamar Focus de esperado: anterior
           datado, ano passado, sem consenso, referência com coleta
           e a diferença de janela (prévia ≠ mês cheio). */
        const meses = ["jan","fev","mar","abr","mai","jun","jul","ago","set","out","nov","dez"];
        const mAnt = String(alto.anterior || "").match(/\((\d{1,2})\/(\d{4})\)/);
        const antRef = mAnt ? ` em ${meses[Number(mAnt[1]) - 1]}/${mAnt[2].slice(2)}` : "";
        const mColeta = String(alto.expectativa || "").match(/coleta até (\d{2}\/\d{2})\/\d{4}/);
        const ref = /^referência/i.test(espCurta) ? espCurta
          : `referência Focus IPCA cheio: ${espCurta.split(" · ")[0]}`;
        const nums = [alto.anterior_curto ? `anterior ${alto.anterior_curto}${antRef}` : "",
          alto.ano_passado ? `ano passado ${alto.ano_passado}` : "",
          "sem consenso da prévia na base",
          ref + (mColeta ? ` (coleta até ${mColeta[1]})` : "")].filter(Boolean).join(" · ");
        sub = `${alto.data}${alto.hora ? ` · ${alto.hora}` : ""} · ${nums} — prévia e Focus medem janelas diferentes: referência, não o mesmo esperado. Prévia forte segura o corte da Selic; fraca abre espaço pra ele.` + notaSemana;
      } else {
        const rotulaAA = (t) => String(t || "").replace(/([+-]?[\d.,]+%\s*)a\/a/g, "$1em 12 meses");
        const nums = [alto.anterior_curto ? `anterior ${rotulaAA(alto.anterior_curto)}` : "",
          espCurta ? (ehRef ? `sem consenso da decisão na base · ${rotulaAA(espCurta)}` : `esperado ${rotulaAA(espCurta)}`)
            : (/ipca-15/i.test(alto.evento || "") ? "sem consenso da prévia coletado" : ""),
          alto.ano_passado ? `ano passado ${String(alto.ano_passado).replace(/\s+em \d{2}\/\d{2}$/, "")}` : ""].filter(Boolean).join(" · ");
        sub = `${alto.data}${alto.hora ? ` · ${alto.hora}` : ""}${nums ? ` · ${nums}` : ""}${importa ? ` — ${importa}${/[.!?]$/.test(importa) ? "" : "."}` : "."}` + notaSemana;
      }
    } else if (!agendaLimpa.length) {
      frase = "Agenda indisponível nesta edição";
      sub = "Sem agenda aprovada nesta edição: não dá pra afirmar o próximo gatilho — confira a data antes de usar fato datado na mensagem ao cliente.";
    } else if (!frase) {
      frase = "Sem gatilho novo hoje";
      sub = "Nenhum dado de alto impacto nos próximos 3 dias.";
    }
  }
  const selic = c.ind["Meta Selic"], ipca = c.ind["IPCA 12 meses"];
  const ibov = c.ind["Ibovespa"], dolar = c.ind["PTAX venda"];
  const mudou = Object.fromEntries((d.mudou || []).map((m) => [m.rotulo, m]));
  /* Movimento dia/semana em número (chip), do horizonte calculado
     ou do texto do "mudou"; semana indisponível não vira chip. */
  const movDe = (rot, tile) => {
    const m = mudou[rot], hz = m?.horizontes || {};
    const semanaTxt = /na semana/.test(m?.semana || "") &&
      !/indisponível/.test(m.semana) ? parseNum(m.semana) : null;
    return {
      dia: hz.dia ?? parseNum(m?.delta) ?? parseNum(tile?.delta),
      semana: hz.semana ?? semanaTxt,
    };
  };
  const refDe = (t) => t && t.refData ? `ref. ${t.refData}` : "";
  const fechamentoDe = (t) => {
    if (!t || !t.refData) return "";
    const m = String(t.refData).match(/(\d{2})\/(\d{2})\/(\d{4})/);
    const g = String(d.gerado_em || "").slice(0, 10).match(/(\d{4})-(\d{2})-(\d{2})/);
    if (!m || !g) return `último fechamento ${t.refData}`;
    let uteis = 0; const cur = new Date(+m[3], +m[2] - 1, +m[1]);
    const fim = new Date(+g[1], +g[2] - 1, +g[3]);
    while (cur < fim) { cur.setDate(cur.getDate() + 1); if (cur.getDay() % 6) uteis++; }
    return `último fechamento ${t.refData}` + (uteis > 1 ? " · aguardando atualização" : "");
  };
  /* Cortes de redundância (23/12): "parada desde set/2026" +
     "nesse nível desde 17/09/2026" era o mesmo fato duas vezes —
     fica a data cheia na ref. "Pós-fixado acompanha a Selic" é
     mecanismo genérico (ensino, não número do dia) — sai; CDI só
     entra como número, quando existe. Dólar/Ibovespa: faixa,
     nível/tendência e mecanismo ficam no card didático; aqui só
     nível, dia/semana e gráfico (Ibovespa mantém a distância da
     máxima de 5 anos, que o didático não repete). */
  const proxIpca = (() => {
    const prox15 = agendaEfetiva(d).find((e) => /IPCA-15/i.test(e.evento || "") && !e.divulgado);
    return prox15 ? `próxima prévia (IPCA-15): ${String(prox15.data || "").slice(0, 5)}`
      : ipca?.prox ? `próximo IPCA cheio: ${ipca.prox}` : "";
  })();
  const movIbov = movDe("Ibovespa", ibov);
  const movDolar = movDe("Dólar PTAX venda", dolar);
  /* Híbrido H: seletor por card + rodapé de 2 apoios reais.
     Janelas do exportador quando vierem; JSON antigo cai nos
     fallbacks (horizontes/faixa_12m, escada, spark). Apoio sem
     campo na edição some, sem número inventado. */
  const hzBig = (rot, tile, mov) => {
    const hz = mudou[rot]?.horizontes || {};
    return {dia: hz.dia ?? mov.dia, semana: hz.semana ?? mov.semana,
            ano: hz.ano ?? null, meses12: hz.meses12 ?? null};
  };
  const selicJan = d.veredito?.selic_janelas
    ? {janelas: janelasNormH(d.veredito.selic_janelas, PRAZOS_H.selic),
       sufixos: {}}
    : selicJanelasFallbackH(selic);
  const ipcaJan = d.veredito?.ipca_janelas
    ? janelasNormH(d.veredito.ipca_janelas, PRAZOS_H.ipca)
    : ipcaJanelasFallbackH(d, ipca);
  const ibovJan = janelasDeH(mudou["Ibovespa"],
    hzBig("Ibovespa", ibov, movIbov), false, ibov?.spark);
  const dolarJan = janelasDeH(mudou["Dólar PTAX venda"],
    hzBig("Dólar PTAX venda", dolar, movDolar), false, dolar?.spark);
  const focusSelic = focusLinhaH(d, /selic/i, "maior");
  const focusCambio = focusLinhaH(d, /c[âa]mbio/i, "maior");
  const focusIpca = focusLinhaH(d, /^ipca/i, "menor");
  const boletim = d.focus?.boletim
    ? `mediana Focus · boletim ${d.focus.boletim}` : "mediana Focus";
  /* Exportador: proximo_copom {inicio, fim, decisao, fonte} do
     calendário BCB coletado — a face mostra o intervalo da
     reunião ("Copom 26–27/01"), não só o primeiro dia. String
     (fixture/edição antiga) passa como veio. */
  const copom = (() => {
    const pc = d.veredito?.proximo_copom;
    if (!pc) return "";
    if (typeof pc === "string")
      return /copom/i.test(pc) ? pc : `Copom ${pc}`;
    const ini = String(pc.inicio || pc.data || pc.quando || "");
    const fim = String(pc.fim || pc.decisao || "");
    if (!ini) return "";
    if (!fim || fim === ini) return `Copom ${ini.slice(0, 5)}`;
    return ini.slice(3) === fim.slice(3)
      ? `Copom ${ini.slice(0, 2)}–${fim.slice(0, 5)}`
      : `Copom ${ini.slice(0, 5)}–${fim.slice(0, 5)}`;
  })();
  const juroReal = d.veredito?.juro_real_ex_ante;
  const focusInfl12 = String(d.veredito?.juro_real_detalhe || "")
    .match(/Focus espera para os próximos 12 meses \(([\d,]+%)/);
  /* Apoios estruturados do exportador (veredito.apoio_big4, só
     fonte aprovada) mandam; JSON antigo sem o campo cai na
     derivação anterior (indicador/curva/leitura/ticker). */
  const apoio = d.veredito?.apoio_big4 || {};
  const embutida5 = apoio.breakeven_5a?.valor ??
    parseNum(c.ind["Breakeven 5a (Fisher)"]?.valor) ??
    (d.curva?.vertices || []).find((v) => v.anos === 5)?.breakeven ??
    null;
  const embutidaRef = apoio.breakeven_5a?.referencia
    ? `curva ANBIMA ${String(apoio.breakeven_5a.referencia).slice(0, 5)}`
    : "curva ANBIMA";
  const maxIbov = apoio.ibovespa_maxima_5a?.valor != null
    ? {valor: `${apoio.ibovespa_maxima_5a.distancia_pct < 0 ? "−" : "+"}${fmt(Math.abs(apoio.ibovespa_maxima_5a.distancia_pct), 1)}%`,
       sub: `${fmt(apoio.ibovespa_maxima_5a.valor, 0)} em ${apoio.ibovespa_maxima_5a.data}`}
    : (() => {
        const m = String(ibov?.leitura || "").match(
          /([\d,]+)% (abaixo|acima) da máxima de 5 anos \(([\d.]+) em (\d{2}\/\d{2}\/\d{4})\)/);
        return m ? {valor: `${m[2] === "abaixo" ? "−" : "+"}${m[1]}%`,
                    sub: `${m[3]} em ${m[4]}`} : null;
      })();
  const posIbov12 = ibovJan.m12?.faixa?.pos;
  const diferenca = apoio.diferencial_br_eua_10a?.valor_bp != null
    ? apoio.diferencial_br_eua_10a.valor_bp / 100
    : (() => {
        const t = c.ind["Diferencial BR–EUA 10a"];
        const v = parseNum(t?.valor);
        if (v != null) return /bp/.test(t.valor || "") ? v / 100 : v;
        const tk = (d.ticker || [])
          .find((x) => /DIF\. BR/.test(x.rotulo || ""));
        return parseNum(tk?.valor);
      })();
  const diferencaSub = apoio.diferencial_br_eua_10a?.referencia
    ? `prêmio do juro longo · ${String(apoio.diferencial_br_eua_10a.referencia).slice(0, 5)}`
    : "prêmio do juro longo";
  const big4 = [
    selic && bigCard({
      rot: "Selic · taxa básica", tile: selic, metodo: METODO_H.selic,
      num: selic.valor.replace(" a.a.", ""), unidade: "ao ano",
      ref: selic.referencia || refDe(selic),
      seletor: seletorHTMLH({prazos: PRAZOS_H.selic,
        janelas: selicJan.janelas, inicial: "decisao",
        unidade: " p.p.", valor: selic.valorNum,
        sufixos: selicJan.sufixos, eraPrazos: ["ano", "m12"],
        fmtPonta: (v) => `${fmt(v)}%`}),
      apoios: [
        juroReal && {rot: "Juro real esperado", valor: juroReal,
          sub: focusInfl12
            ? `Selic descontada a inflação Focus 12m (${focusInfl12[1]})`
            : "Selic descontada a inflação esperada (Focus 12m)"},
        focusSelic && {rot: `Focus · Selic fim/${focusSelic.ano}`,
          valor: `${focusSelic.mediana}%`,
          sub: copom || boletim},
      ],
    }),
    ipca && bigCard({
      rot: "Inflação · IPCA 12 meses", tile: ipca, metodo: METODO_H.ipca,
      num: ipca.valor,
      ref: [ipca.refData ? `ref. ${ipca.refData}` : "", proxIpca]
        .filter(Boolean).join(" · "),
      seletor: seletorHTMLH({prazos: PRAZOS_H.ipca,
        janelas: ipcaJan, inicial: "m12", unidade: " p.p.",
        valor: ipca.valorNum, eraPrazos: ["m12", "a4"],
        sufixos: {mes: "no mês fechado divulgado"},
        unidades: {mes: "%", ano: "%"},
        marcadorExtra: (prazo) => (prazo === "m12" || prazo === "a4") &&
          ipca.valorNum != null && ipca.valorNum > 4.5
          ? "acima do teto" : "",
        fmtPonta: (v) => `${fmt(v)}%`}),
      apoios: [
        {rot: "Meta / teto", valor: "3,00% / 4,50%",
         sub: ipca.valorNum == null ? ""
           : ipca.valorNum > 4.5 ? "acima do teto"
           : ipca.valorNum >= 1.5 ? "dentro da faixa da meta"
           : "abaixo do piso"},
        embutida5 != null
          ? {rot: "Inflação embutida 5a", valor: `${fmt(embutida5)}%`,
             sub: focusIpca
               ? `${embutidaRef} · Focus ${focusIpca.ano}: ${focusIpca.mediana}%`
               : embutidaRef}
          : focusIpca && {rot: `Focus · IPCA ${focusIpca.ano}`,
              valor: `${focusIpca.mediana}%`, sub: boletim},
      ],
    }),
    ibov && bigCard({
      rot: "Ibovespa", tile: ibov, metodo: METODO_H.diario,
      num: ibov.valor.replace(" pts", ""), unidade: "pontos",
      ref: fechamentoDe(ibov),
      seletor: seletorHTMLH({prazos: PRAZOS_H.diario,
        janelas: ibovJan, inicial: "semana", unidade: "%",
        fmtPonta: (v) => fmt(v, 0)}),
      apoios: [
        maxIbov && {rot: "Da máxima de 5 anos",
          valor: maxIbov.valor, sub: maxIbov.sub},
        posIbov12 != null && {rot: "Posição na faixa de 12m",
          valor: `${Math.round(posIbov12)}%`,
          sub: "da faixa · 0 piso, 100 topo"},
      ],
    }),
    dolar && bigCard({
      rot: "Dólar · PTAX venda", tile: dolar, metodo: METODO_H.diario,
      num: dolar.valorNum != null
        ? `R$ ${dolar.valorNum.toFixed(4).replace(".", ",")}` : dolar.valor,
      ref: fechamentoDe(dolar),
      seletor: seletorHTMLH({prazos: PRAZOS_H.diario,
        janelas: dolarJan, inicial: "semana", unidade: "%",
        fmtPonta: (v, ehMax) => ehMax ? fmt(v) : `R$ ${fmt(v)}`}),
      apoios: [
        focusCambio && {rot: `Focus · câmbio fim/${focusCambio.ano}`,
          valor: `R$ ${focusCambio.mediana}`, sub: boletim},
        diferenca != null && {rot: "Diferencial BR–EUA 10a",
          valor: `${fmt(diferenca)} p.p.`,
          sub: diferencaSub},
      ],
    }),
  ].filter(Boolean).join("");
  /* Ordem (24/12, widgets v3): motorista do dia (manchete + big4)
     -> segunda (só curva comparada) -> W1 travar a taxa alta + W4
     o que o mercado precifica lado a lado -> W2 mapa de horizontes
     (didático dos cards em details fechado) -> W3 agenda só
     Brasil+Fed -> notícias + montador. Grade de indicadores é
     biblioteca: vem depois. */
  return `<h1>${esc(frase)}${/[.!?]$/.test(frase) ? "" : "."}</h1><p class="sub">${esc(sub)}</p>
    <section class="big4">${big4}</section>
    ${segundaHTML(d)}
    <section class="w-grid">${WIDGETS_V3.travar(d)}${WIDGETS_V3.precifica(d)}</section>
    <section class="cb-wrap">${WIDGETS_V3.mapa(d)}
      <details class="w-cards-metodo"><summary>Por que cada um mexe com o Brasil — o didático, no clique</summary>
      ${cardsBrasilHTML(d)}</details></section>
    <section class="agenda-wrap">${WIDGETS_V3.agenda(d)}</section>
    <section class="grid2">${noticiasHTML(d)}${montadorHTML(d)}</section>
    ${consolidadoHTML(d)}
    <details class="biblioteca"><summary>Biblioteca de indicadores e Focus · nível, referência e expectativa, pra consultar</summary>
      ${gradeHTML(d)}${focusHTML(d)}</details>`;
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
  [/Juro real esperado/i, "Selic descontada da inflação que o Focus espera pros próximos 12 meses (conta composta, não subtração simples).", "É expectativa, não dado observado: se a inflação vier maior, o ganho real é menor.", "É o ganho acima da inflação esperada se ela se confirmar; compare com a taxa real do IPCA+ de prazo parecido, abaixo."],
  [/Juro real já realizado/i, "CDI de 12 meses descontada a inflação de 12 meses, em conta composta (não é subtração simples): o que sobrou acima da inflação no ano que passou.", "É o passado, não promessa: serve pra mostrar quanto o pós rendeu de verdade.", "Mostra quanto o pós rendeu acima da inflação no ano que passou; não garante o próximo."],
  [/IPCA\+ 5a de mercado/i, "Taxa real que o mercado paga no IPCA+ de 5 anos (curva ANBIMA): inflação + esse juro.", "Compare com a inflação que o mercado espera: é a conta pré contra IPCA+.", "Quem compra trava inflação + essa taxa, que só existe porque o juro está alto; se o ciclo virar, realiza na marcação."],
  [/Tesouro IPCA\+ 2032/i, "Taxa real do Tesouro IPCA+ com vencimento em 2032, na compra pelo Tesouro Direto.", "A faixa de 12 meses diz se a taxa de hoje está alta ou baixa pro padrão do ano.", "Quem compra trava inflação + essa taxa, que só existe porque o juro está alto; se o ciclo virar, realiza na marcação."],
  [/Tesouro Prefixado 2032/i, "Taxa fixa do Tesouro Prefixado 2032, na compra pelo Tesouro Direto.", "A faixa de 12 meses diz se a taxa está alta para o padrão do ano.", "Trava a taxa de hoje: ganha do IPCA+ se a inflação média ficar abaixo da esperada pelo mercado."],
  [/Diferencial BR|Diferença de juro/i, "Juro longo do Brasil menos juro longo dos EUA, na mesma data.", "É o prêmio pra ficar no Brasil: prêmio subindo é investidor exigindo mais pra correr o risco daqui.", "Prêmio subindo abre a curva e quem tem pré longo perde na marcação; caindo, o contrário."],
  [/horizonte longo/i, "O que os economistas do Focus esperam pra inflação e Selic daqui a 2 a 4 anos.", "Inflação esperada acima da meta de 3,00% no longo prazo é descrença na meta.", "Descrença na meta faz o investidor exigir juro longo maior hoje — e o preço do título longo cai no extrato."],
  [/aberturas|inflação por pedaço/i, "Focus por pedaço da inflação: preços administrados (energia, transporte), livres e serviços.", "Serviços acima do teto de 4,50% é a parte que mais demora a cair.", "Mostra onde a inflação está presa — e por que o Banco Central não baixa a Selic."],
  [/horizonte longo/i, "O que os economistas do Focus esperam pra inflação e Selic daqui a 2 a 4 anos.", "Inflação esperada acima da meta de 3,00% no longo prazo é descrença na meta.", "Se o economista espera inflação acima da meta daqui a 3 anos, ele exige juro longo maior hoje pra emprestar ao governo — e o preço do título longo que o cliente já tem cai no extrato."],
];
/* O que puxou a inflação do mês: contribuição por grupo em p.p.,
   dentro da seção de preços (o IPCA do mês já está na tabela acima;
   aqui entra só a composição). Barra pra direita puxou o índice pra
   cima, pra esquerda segurou — âmbar/azul, sem verde/vermelho de
   bom/ruim, que nesta tabela já foi cortado por confundir. */
function contribuicaoIpcaHTML(sec) {
  const c = sec?.contribuicao_ipca;
  if (!c || !Array.isArray(c.grupos) || c.grupos.length !== 9) return "";
  const max = Math.max(...c.grupos.map((g) => Math.abs(g.contribuicao_pp)), 0.01);
  /* -0,004 p.p. arredonda pra 0,00: sinal em zero arredondado é
     ruído ("-0,00"), some. Barra mínima idem: zero não desenha. */
  const sinal = (v, casas = 2) => {
    const arredondado = Math.round(Math.abs(v) * 10 ** casas) / 10 ** casas;
    return `${arredondado === 0 ? "" : v > 0 ? "+" : "-"}${fmt(Math.abs(v), casas)}`;
  };
  const linhas = c.grupos.map((g) => {
    const largura = Math.abs(g.contribuicao_pp) < 0.005 ? 0
      : Math.max(1.5, Math.abs(g.contribuicao_pp) / max * 50);
    const barra = g.contribuicao_pp >= 0
      ? `<span class="contrib-barra sobe" style="left:50%;width:${largura}%"></span>`
      : `<span class="contrib-barra segura" style="right:50%;width:${largura}%"></span>`;
    return `<div class="contrib-linha">
      <div class="contrib-nome">${esc(g.nome)}
        <span class="contrib-sub">${sinal(g.variacao_pct)}% no mês · peso ${fmt(g.peso_pct, 1)}%</span></div>
      <div class="contrib-trilho">${barra}</div>
      <div class="contrib-valor">${sinal(g.contribuicao_pp)} p.p.</div>
    </div>`;
  }).join("");
  return `<div class="contrib-ipca">
    <h3>O que puxou a inflação do mês (${esc(c.referencia)})</h3>
    <p class="contrib-leitura">${esc(c.leitura)}</p>
    ${linhas}
    <p class="nota">Contribuição em pontos percentuais: variação do grupo × peso dele na cesta do IPCA. Somando os 9 grupos fecha o IPCA do mês da tabela acima (diferença só de arredondamento). ${esc(c.fonte)}.</p>
  </div>`;
}
function tabelasBrasilHTML(d, filtro) {
  const secoes = d.brasil?.secoes || [];
  const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, simples(t)]));
  const nomeLinha = (l) => {
    let rot = glossar(l.rotulo)
      .replace(/^Núcleo EX0$/, "Núcleo EX0 (sem alimento e energia)")
      .replace(/^Núcleo EX3$/, "Núcleo EX3 (sem alimento, energia e duráveis)")
      .replace(/^Núcleo MS$/, "Núcleo MS (médias aparadas)")
      .replace(/^Núcleo DP$/, "Núcleo DP (dupla ponderação)")
      .replace(/^Núcleo P55$/, "Núcleo P55 (item do meio)")
      .replace(/^IBC-Br mensal$/, "Atividade mensal (IBC-Br)")
      .replace(/^Indústria PIM m\/m$/, "Indústria (produção no mês)")
      .replace(/^Serviços PMS m\/m$/, "Serviços (volume no mês)")
      .replace(/^Varejo PMC m\/m$/, "Varejo (vendas no mês)")
      .replace(/^Desemprego PNAD$/, "Desemprego (PNAD)")
      .replace(/^Saldo Caged \(mês\)$/, "Emprego formal no mês (Caged)")
      .replace(/^Diferencial BR–EUA 10a.*$/, "Diferença de juro BR–EUA 10 anos")
      .replace(/^Juros às famílias \(PF\)$/, "Juros às famílias")
      .replace(/^Juro real esperado \(Selic menos inflação esperada\)$/, "Juro real esperado (Selic contra a inflação esperada)")
      .replace(/^Transações correntes 12m$/, "Conta com o exterior 12m")
      .replace(/^Investimento direto no país 12m$/, "Investimento direto estrangeiro 12m");
    if (/^Focus — aberturas/.test(rot)) rot = /horizonte longo/.test(l.valor || "") ? "Focus — horizonte longo (2 a 4 anos)" : "Focus — inflação por pedaço";
    const tile = ind[l.rotulo] || ind[Object.keys(ind).find((k) => rot.startsWith(k.split(" ")[0]) && k.length > 4 && rot.toLowerCase().includes(k.split(" ")[0].toLowerCase()))];
    const regra = EXPLICA_BRASIL.find(([re]) => re.test(l.rotulo || ""));
    if (regra) return explicaTexto(rot, rot, regra.slice(1));
    if (tile && EXPLICA[tile.nomeOriginal]) return explicaTile({...tile, nome: rot});
    return esc(rot);
  };
  /* Ordem de leitura: causas primeiro (preços, atividade, fiscal,
     externo), juros reais fechando — é a conclusão, não a abertura. */
  /* Filtro string (seção inteira) ou objeto {secao, linhas, titulo}:
     Fiscal e Crédito dividiam a seção "Fiscal e crédito" e a mesma
     tabela aparecia atrás de duas perguntas. Com filtro de linhas,
     cada pergunta mostra só a evidência dela, no dados antigo e no
     novo (seções separadas no exportador). */
  const filtroNorm = (filtro || []).map((f) => typeof f === "string"
    ? {secao: new RegExp(f.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "i")}
    : f);
  const ordenadas = [...secoes]
    .map((sec) => {
      if (!filtro) return sec;
      const f = filtroNorm.find((x) => x.secao.test(sec.titulo || ""));
      if (!f) return null;
      return {...sec, titulo: f.titulo || sec.titulo,
        linhas: f.linhas ? (sec.linhas || []).filter(
          (l) => f.linhas.test(l.rotulo || "")) : sec.linhas};
    })
    .filter((sec) => sec && (!filtro || (sec.linhas || []).length))
    .sort((a, b) =>
    (/Juros reais/.test(a.titulo) ? 1 : 0) - (/Juros reais/.test(b.titulo) ? 1 : 0));
  const deltaBrasil = (delta) => {
    /* Uma cor por bloco: delta da linha neutro com seta e sinal;
       verde/vermelho em toda linha lia como bom/ruim. */
    const txt = String(delta || "").trim();
    if (!txt || txt === "variação mensal") return "";
    const m = txt.match(/^([+-])\s*([\d.,]+\s*(?:%|p\.p\.|bi|pts|vagas)?)(.*)$/);
    if (m) return `<span class="neutro">${m[1] === "+" ? "▲ +" : "▼ -"}${esc(m[2])}</span>${esc(m[3])}`;
    /* Sinal sempre: número positivo sem sinal ganha + (ritmo
       recente, a/a, 4 trimestres); seta não substitui sinal. */
    return esc(txt
      .replace(/^(a\/a|4 trimestres|mês|3m anualizado) (\d)/, "$1 +$2")
      .replace(/(ritmo recente: )(-?)([\d.,]+%)/, (mm, a, sinal, num) =>
        a + (sinal === "-" ? "-" : "+") + num)
      .replace(/(4 trimestres )(\d)/, "$1+$2"));
  };
  /* Tabelas atuais da antiga tela Brasil, agora detalhe atrás de
     clique de cada resposta (filtro = seção da pergunta). */
  return (!filtro || filtroNorm.some((f) => /Juros reais/.test(f.secao.source))
      ? `<section class="curva-cheia">${curvaHTML(d)}</section>` : "") +
    ordenadas.map((sec) => `<div class="card secao"><h2>${esc(sec.titulo)}</h2>` +
      (sec.titulo === "Preços e inflação subjacente" && sec.linhas.some((l) => /^Núcleo/.test(l.rotulo || ""))
        ? `<p class="nota">Núcleos: o valor é a inflação de 12 meses sem os itens que mais oscilam. Ritmo recente perto da meta de 3,00% mostra a inflação subjacente esfriando; acima do teto de 4,50% de forma persistente, segura a Selic.</p>` : "") +
      (sec.titulo === "Atividade e trabalho" && sec.linhas.some((l) => /^Confiança/.test(l.rotulo || ""))
        ? `<p class="nota">Confiança FGV: 100 é neutro; abaixo, pessimismo — antecipa gasto e investimento menores.</p>` : "") +
      `<table class="brasil-tab"><colgroup><col class="c-nome"><col class="c-valor"><col class="c-leitura"><col class="c-ref"></colgroup>
      <tr><th>Indicador</th><th>Valor</th><th class="th-leitura">Movimento e consequência</th><th>Referência · fonte</th></tr>` +
      (sec.titulo === "Setor externo" ? (() => {
        const tc = sec.linhas.find((l) => /Transações correntes/.test(l.rotulo));
        const idp = sec.linhas.find((l) => /Investimento direto/.test(l.rotulo));
        const a = parseNum(tc?.valor), b = parseNum(idp?.valor);
        return a != null && b != null && a < 0
          ? `<tr><td colspan="4" class="nota-celula">Conexão: o investimento direto (${esc(idp.valor)}) ${b >= Math.abs(a) ? "cobre" : "não cobre"} o déficit com o exterior (${esc(tc.valor)}) em 12 meses.</td></tr>` : "";
      })() : "") +
      (() => {
        /* Primário e balança existem nos indicadores da edição:
           entram na seção certa em vez de sumirem da tela Brasil. */
        const linhas = [...sec.linhas];
        const injeta = (nomeInd, rotulo, fonte) => {
          const t = (d.indicadores || []).find((x) => x.nome === nomeInd);
          if (t && !linhas.some((l) => l.rotulo === rotulo))
            linhas.push({rotulo, valor: t.valor, delta: t.delta || "",
                         referencia: t.referencia || "", fonte});
        };
        if (/Fiscal/.test(sec.titulo)) injeta("Primário 12m gov. central",
          "Primário 12m gov. central", "Tesouro Nacional");
        if (/Setor externo/.test(sec.titulo)) injeta("Balança comercial mês",
          "Balança comercial mês", "Ministério do Desenvolvimento");
        return linhas;
      })().filter((l) => !/Confiança Empresarial|\(ICE\)|Juros ao tomador \(total\)/.test(l.rotulo || ""))
        .filter((l) => !/^\s*(—\s*$|fora da leitura|sem dado)/i.test(String(l.valor || "")))
        .map((l) => {
        let delta = glossar(String(l.delta || ""))
          .replace(/\s*·\s*percentil \d+ em 12 meses \([^)]*\)/g, "")
          .replace(/\s*·\s*\d+ pregões/g, "")
          .replace(/([+-]?[\d.,]+) bp \(([+-]?[\d,]+) p\.p\.\)/g, "$2 p.p.")
          .replace(/^mês (\d)/, "mês +$1");
        /* Número sem utilidade prática não fica solto: ou ganha
           consequência, ou a repetição sai (meta/teto e 100=neutro
           viraram nota única da seção, não em toda linha). */
        if (/^Núcleo/.test(l.rotulo || ""))
          delta = delta.replace(/^mês [+-]?[\d.,]+% · 3m anualizado ([+-]?[\d.,]+%)/,
            "ritmo recente: $1 ao ano (3 meses anualizado)");
        if (/^Difusão/.test(l.rotulo || "")) delta = "acima de 50%: maioria dos preços subiu";
        if (/^Dívida bruta/.test(l.rotulo || "")) {
          const sinalDiv = String(l.delta || "").trim();
          delta += sinalDiv.startsWith("+")
            ? " · dívida subindo faz investidor exigir juro maior no prazo longo; quem tem pré longo perde na marcação se a curva abrir"
            : sinalDiv.startsWith("-")
            ? " · dívida cedendo tira pressão do juro longo; quem tem pré longo ganha na marcação se a curva fechar"
            : " · trajetória da dívida é o que pressiona ou alivia o juro longo";
        }
        if (/^Inadimplência/.test(l.rotulo || "") && /^\+/.test(delta))
          delta += " · crédito privado tem que pagar prêmio maior pelo risco";
        if (/^Crédito \/ PIB/.test(l.rotulo || "") && Math.abs(parseNum(delta) || 0) < 0.05)
          delta = "praticamente parado no mês";
        if (/^Reservas internacionais/.test(l.rotulo || ""))
          delta = "colchão do BC contra saída de dólar";
        if (/^Diferencial BR/.test(l.rotulo || "")) {
          delta = "prêmio pra ficar no Brasil acima do juro longo dos EUA; se ele subir, a curva abre e quem tem pré longo perde na marcação";
        }
        if (/^Primário/.test(l.rotulo || "") && delta && !/déficit|superávit/.test(delta))
          delta += parseNum(l.valor) < 0 ? " · déficit antes dos juros: a dívida sobe pela conta de juros por cima"
                                         : " · superávit antes dos juros: ajuda a estabilizar a dívida";
        if (/^Balança/.test(l.rotulo || "") && delta && !/superávit|déficit/.test(delta))
          delta += parseNum(l.valor) >= 0 ? " · superávit traz dólar e ajuda a segurar o câmbio"
                                          : " · déficit tira dólar e pressiona o câmbio";
        if (/Focus — inflação por pedaço|Focus — aberturas/.test(l.rotulo || "") && !/horizonte longo/.test(l.valor || ""))
          delta = "serviços dentro de livres; acima do teto de 4,50%, é a parte que demora a cair e segura o corte da Selic";
        if (/Focus — horizonte longo/.test(l.rotulo || "") || (/Focus — aberturas/.test(l.rotulo || "") && /horizonte longo/.test(l.valor || "")))
          delta = "inflação esperada acima da meta no longo prazo faz o investidor exigir juro longo maior hoje; quem tem título longo perde na marcação se essa taxa subir";
        /* Célula de leitura vazia não fica: direção ou consequência
           curta, com a régua na face das linhas-chave. */
        if (!delta || delta === "variação mensal") {
          delta = /^Desemprego/.test(l.rotulo || "") ? "emprego forte sustenta renda e consumo — e segura o corte da Selic"
            : /^Transações correntes/.test(l.rotulo || "") ? "déficit com o exterior em 12 meses: precisa de financiamento de fora"
            : /^Investimento direto/.test(l.rotulo || "") ? "dinheiro que financia o déficit sem sair rápido"
            : /^Reservas/.test(l.rotulo || "") ? "colchão do BC contra saída de dólar"
            : /^Primário/.test(l.rotulo || "") ? (parseNum(l.valor) < 0 ? "déficit antes dos juros: a dívida sobe pela conta de juros por cima" : "superávit antes dos juros: ajuda a estabilizar a dívida")
            : /^Balança/.test(l.rotulo || "") ? (parseNum(l.valor) >= 0 ? "superávit traz dólar e ajuda a segurar o câmbio" : "déficit tira dólar e pressiona o câmbio")
            : /Focus — inflação por pedaço/.test(l.rotulo || "") ? delta
            : /Focus — horizonte longo/.test(l.rotulo || "") ? delta
            : /^IBC|^Indústria|^Serviços|^Varejo/.test(l.rotulo || "")
              ? (Math.abs(parseNum(l.valor) || 0) < 0.2 ? "movimento pequeno no mês: um mês isolado não fecha tendência"
                 : parseNum(l.valor) < 0 ? "caiu no mês: atividade fraca piora lucro e emprego, mas abre espaço pra Selic cair se a inflação deixar"
                 : "cresceu no mês: sustenta lucro e emprego — e pode segurar o corte da Selic")
            : delta;
        }
        /* Régua (meta/faixa, 100 = neutro) fica na nota única da
           seção, não repetida linha a linha. */
        /* Ref/fonte das linhas de juros reais: data da curva/Tesouro/
           Focus da própria edição, nunca "cálculo próprio" solto. */
        let refLinha = l.referencia || (String(l.valor || "").match(/\((\d{2}\/\d{4})\)/) || [])[1] || "";
        let fonteLinha = /^Tesouro (IPCA\+|Prefixado) 2032/.test(l.rotulo || "") ? "Tesouro Direto" : l.fonte;
        if (/Juro real esperado/.test(l.rotulo || "")) {
          refLinha = refLinha || (d.focus?.boletim ? `Focus ${String(d.focus.boletim).slice(0, 5)}` : "");
          fonteLinha = "Selic × Focus (BCB)";
        } else if (/Juro real já realizado/.test(l.rotulo || "")) {
          refLinha = refLinha || "12 meses";
          fonteLinha = "CDI × IPCA (BCB/IBGE)";
        } else if (/IPCA\+ 5a de mercado/.test(l.rotulo || "")) {
          refLinha = refLinha || (d.curva?.data || "");
          fonteLinha = "curva ANBIMA";
        } else if (/^Tesouro (IPCA\+|Prefixado) 2032/.test(l.rotulo || "")) {
          refLinha = refLinha || (d.alocacao?.tesouro_referencia || "");
        } else if (/^Focus —/.test(l.rotulo || "")) {
          refLinha = refLinha || (d.focus?.boletim ? `coleta até ${String(d.focus.boletim).slice(0, 5)}` : "");
          fonteLinha = "Banco Central · Focus";
        }
        fonteLinha = String(fonteLinha || "").replace(/BCB\/SGS|Banco Central do Brasil \(SGS\)/g, "Banco Central");
        const refFonte = [refLinha, fonteLinha].filter(Boolean).join(" · ");
        const valorLimpo = semBp(glossar(String(l.valor || ""))
          .replace(/^difusão ([\d,]+%) dos subitens em alta.*$/i, "$1")
          .replace(/^IPCA (\d{4}) por abertura \(Focus\): /, "IPCA $1: ")
          .replace(/^Focus horizonte longo: /, ""));
        return `<tr><td>${nomeLinha(l)}</td><td><b>${esc(valorLimpo)}</b></td>
          <td class="sem leitura-cell">${deltaBrasil(delta)}</td>
          <td class="sem ref-cell">${esc(refFonte)}</td></tr>`;
      }).join("") + `</table>${contribuicaoIpcaHTML(sec)}</div>`).join("");
}
function detalheAlocacaoHTML(d) {
  const a = d.alocacao || {};
  const precoClasse = (m) => {
    let preco = (m.preco || "")
      .replace("ANBIMA 10a", "Juro longo Brasil 10 anos")
      .replace("PTAX", "Dólar")
      .replace("IBOVESPA", "Ibovespa")
      .replace("CDI a.a.", "CDI ao ano");
    if (!/sem preço|^—?$/.test(preco.trim()) &&
        !/IPCA|Crédito|imobili/i.test(m.classe)) {
      /* Referência vem do JSON da edição (máxima do Ibovespa,
         Focus do câmbio), nunca hardcoded: número velho na face
         vira mentira na edição seguinte. Sem dado, omite. */
      const sim2 = a.simulador || {};
      const ind = Object.fromEntries((d.indicadores || []).map((t) => [t.nome, t]));
      const ibovLeitura = String(ind["Ibovespa"]?.leitura || "");
      const maxM = ibovLeitura.match(/([\d,]+)% (abaixo|acima) da máxima de 5 anos \(([\d.]+)/);
      const focusCamb = (d.focus?.linhas || [])
        .filter((l) => /Câmbio/.test(l.indicador))
        .sort((x, y) => x.ano - y.ano)[0];
      const dataCurva = d.curva?.data ? ` · curva ${String(d.curva.data).slice(0, 5)}` : "";
      const refClasse = /Bolsa/.test(m.classe)
          ? (maxM ? ` · ${maxM[2] === "abaixo" ? "-" : "+"}${maxM[1]}% da máxima 5a ${maxM[3]}` : "")
            + (ind["Ibovespa"]?.referencia ? ` · ref. ${String(ind["Ibovespa"].referencia).slice(0, 5)}` : "")
        : /Dólar/.test(m.classe)
          ? (focusCamb ? ` · Focus fim de ${focusCamb.ano} R$ ${focusCamb.mediana}` : "")
            + (ind["PTAX venda"]?.referencia ? ` · ref. ${String(ind["PTAX venda"].referencia).slice(0, 5)}` : "")
        : /Prefix/.test(m.classe) && sim2.prefixado_5a != null && sim2.ipca_mais_5a != null
          ? ` · pré ganha se inflação média < ${fmt(((1 + sim2.prefixado_5a / 100) / (1 + sim2.ipca_mais_5a / 100) - 1) * 100)}%${dataCurva}`
        : /Pós/.test(m.classe) ? " · acima da inflação esperada" : "";
      /* Horizonte único do prefixado: 5 anos, o mesmo do simulador
         e da comparação com IPCA+ 5a. ANBIMA 10a na matriz brigava. */
      if (/Prefix/.test(m.classe) && sim2.prefixado_5a != null)
        preco = `Pré 5 anos ${fmt(sim2.prefixado_5a)}% ao ano`;
      return esc(preco + refClasse);
    }
    // JSON antigo: deriva da própria edição, nunca célula em branco.
    if (/IPCA/.test(m.classe)) {
      const reais = (a.tesouro || []).filter((t) => t.tipo === "real s/ IPCA" && t.taxa);
      if (reais.length) {
        /* 2032 com juros semestrais x 2032 sem cupom: taxas
           diferentes, papéis diferentes — prefere sem cupom e
           rotula sempre. */
        const semCupom = reais.filter((t) => !/Semestrais/.test(t.titulo || ""));
        const base = semCupom.length ? semCupom : reais;
        const t = base[Math.floor(base.length / 2)];
        const cupom = t.cupom || (/Semestrais/.test(t.titulo || "")
          ? "com juros semestrais" : "sem cupom");
        preco = `IPCA + ${t.taxa} (Tesouro ${String(t.vencimento).slice(-4)}, ${cupom}${a.tesouro_referencia ? ", taxas de " + String(a.tesouro_referencia).slice(0, 5) : ""})`;
      } else preco = "IPCA + taxa real do título";
      return explicaTexto(preco, "Tesouro IPCA+", [
        "Inflação do período mais essa taxa real, travada na compra.",
        "Pra julgar: compare com a inflação que o mercado espera — acima dela o IPCA+ ganha do pré, abaixo o pré ganha.",
        "E daí: taxa real alta é janela pra travar ganho acima da inflação com taxa que só existe porque o juro está alto; se o ciclo virar, quem travou realiza na marcação."]);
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
  const consequenciaClasse = (m) =>
    /Pós/.test(m.classe) ? "acompanha a Selic enquanto ela estiver alta; se o corte vier, o rendimento cai junto"
    : /Prefix/.test(m.classe) ? suavizarTaxaAlta("taxa que só existe porque o juro está alto; se o ciclo virar, quem travou ganha na marcação", selicDe(d))
    : /IPCA/.test(m.classe) ? suavizarTaxaAlta("protege da inflação, com taxa que só existe porque o juro está alto; se o ciclo virar, quem travou ganha na marcação", selicDe(d))
    : /Crédito/.test(m.classe) ? "prêmio tem que pagar o risco do emissor: sem FGC em CRI/CRA/debênture"
    : /Bolsa/.test(m.classe) ? "ganha com lucro e fluxo; com Selic alta, o pós compete forte sem risco de cota"
    : /imobili/i.test(m.classe) ? "renda mensal isenta, mas a cota oscila; Selic alta compete com a renda"
    : /Dólar/.test(m.classe) ? "protege gasto em dólar; dólar caindo corrói o retorno em reais"
    : "";
  const matriz = (a.matriz || []).map((m) => {
    /* Cautela com cor própria (âmbar), distinta do neutro cinza,
       sem virar vermelho: vermelho é direção (caiu), não opinião. */
    const corLeitura = /favorece/i.test(m.leitura) ? "favorece"
      : /cautela/i.test(m.leitura) ? "cautela" : "neutro";
    return `<tr><td>${esc(m.classe)}</td><td><span class="var-pill ${corLeitura}">${esc(m.leitura)}</span></td>
     <td class="txt-cell">${precoClasse(m)}</td><td class="sem txt-cell">${esc(m.evidencia || "")}${consequenciaClasse(m) ? ` · ${esc(consequenciaClasse(m))}` : ""}
     ${(() => { /* Gatilho das classes do ranking ja esta na face,
        sem regua inventada da matriz; detalhe so pras demais. */
        if (/Pós|Prefix|IPCA|Crédito/.test(m.classe) || !m.gatilho) return "";
        const g = String(m.gatilho)
          .replace(/cair abaixo de dois dígitos \([^)]*\) \(distância [^)]*\)/, "cair de forma consistente")
          .replace(/em queda rumo a um dígito/, "em queda");
        return `<details class="imp-det"><summary>o que muda essa leitura</summary><div class="det">${esc(glossar(g))}</div></details>`; })()}</td></tr>`;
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
    ? "Inflação do período mais essa taxa real, que só existe porque o juro está alto; se o ciclo virar, quem travou ganha na marcação."
    : "Taxa da edição, que só existe porque o juro está alto. Ganha do IPCA+ se a inflação média ficar abaixo da que o mercado espera; se o ciclo virar, quem travou ganha na marcação.";
  const linhaTesouro = (t) => {
    const [dv, mv, av] = String(t.vencimento).split("/").map(Number);
    const base = d.gerado_em ? new Date(d.gerado_em) : new Date();
    const meses = av ? Math.max(0, (av - base.getFullYear()) * 12 + (mv - 1 - base.getMonth())) : null;
    const prazo = meses != null ? ` (${meses === 0 ? "este mês" : meses === 1 ? "1 mês" : meses >= 24 ? Math.round(meses / 12) + (Math.round(meses / 12) === 1 ? " ano" : " anos") : meses + " meses"})` : "";
    const cupomTxt = t.cupom || (/Semestrais/.test(t.titulo || "")
      ? "com juros semestrais"
      : /Educa|Renda\+/.test(t.titulo || "") ? "renda mensal" : "sem cupom");
    const tituloTxt = `${t.titulo} (${/Semestrais/.test(t.titulo || "")
      ? "com cupom" : cupomTxt})`;
    const caminho = /Selic/.test(t.titulo)
      ? "Acompanha a Selic: se ela cair, o rendimento cai junto — não há ganho de marcação pra realizar."
      : /Educa|Renda\+/.test(t.titulo)
      ? "O pagamento mensal é o objetivo do título; sair no meio do caminho sai a preço de mercado."
      : /IGPM/.test(t.titulo)
      ? "Segue o IGP-M, que oscila mais que o IPCA; sair no meio do caminho sai a preço de mercado."
      : "Sair no meio do caminho sai a preço de mercado: taxa caindo, preço subindo — é aí que quem travou realiza.";
    return `<tr><td>${explicaTexto(tituloTxt, tituloTxt, [tipoTesouro(t), `Vence em ${t.vencimento}. ${caminho}`])}</td><td>${esc(t.vencimento)}${prazo}</td><td><b>${esc(/Selic/.test(t.titulo) ? `Selic + ${String(t.taxa).replace("%", " p.p.")}`
      : /IGPM/.test(t.titulo) ? `IGP-M + ${t.taxa}`
      : /IPCA|Educa|Renda\+/.test(t.titulo) ? `IPCA + ${t.taxa}` : t.taxa)}</b></td></tr>`;
  };
  const tesouro = (a.tesouro || []).map(linhaTesouro).join("");
  const todos = a.tesouro_todos || [];
  const grupoTesouro = (rot, filtro) => {
    const itens = todos.filter(filtro);
    return itens.length ? `<details><summary>${rot} (${itens.length} ${itens.length === 1 ? "título" : "títulos"})</summary><table>${itens.map(linhaTesouro).join("")}</table></details>` : "";
  };
  const tesouroTodos = todos.length
    ? grupoTesouro("Pós-fixado (Selic)", (t) => /Selic/.test(t.titulo))
      + grupoTesouro("Prefixado", (t) => /Prefixado/.test(t.titulo))
      + grupoTesouro("IPCA+", (t) => /IPCA/.test(t.titulo))
      + grupoTesouro("Outros (IGPM+, Educa+, Renda+)", (t) => !/Selic|Prefixado|IPCA/.test(t.titulo))
    : "";
  const eq = (a.cdi_equivalencia || []).filter((e) => /^CDB p\/ empatar LCI\/LCA 100%/.test(e.produto)).map((e) =>
    `<tr><td>${esc(e.produto)}</td><td><b>${esc(e.percentual_cdi)}</b></td></tr>`).join("");
  const dataCurvaTxt = d.curva?.data ? `curva de ${d.curva.data}` : "curva da edição";
  const dataTesouroTxt = a.tesouro_referencia ? `Tesouro de ${a.tesouro_referencia}` : "Tesouro da edição";
  const traducao = (a.traducao_perfil || []).map((t) =>
    `<tr><td>${esc(t.perfil)}</td><td class="txt-cell">${esc(t.leitura)}</td></tr>`).join("");
  /* Matriz e equivalência já estão na face (ordem + tabela): o
     detalhe não repete as duas. */
  return `<div class="card secao"><h2>Quanto rende em 12 meses · taxas da ${esc(dataCurvaTxt)}</h2>
        <div class="sim"><div class="campo"><label for="sim-valor">Valor (R$)</label>
        <input id="sim-valor" type="number" value="100000" min="0" step="1000"></div></div>
        <table id="sim-tabela"></table>
        <p class="nota" id="sim-nota">Cenário com as taxas da ${esc(dataCurvaTxt)}, já líquido de IR de 17,5% (alíquota de 12 meses). Não é promessa de rentabilidade.</p></div>
    ${tesouro ? `<div class="card secao"><h2>Tesouro Direto · taxas de ${esc(a.tesouro_referencia || "")}</h2>
        <table><tr><th>Título</th><th>Vence</th><th>Taxa</th></tr>${tesouro}</table>
        ${tesouroTodos ? `<p class="nota">Lista completa por tipo — os destaques acima se repetem aqui:</p>${tesouroTodos}` : ""}</div>` : ""}
    ${traducao ? `<div class="card secao"><h2>Tradução por perfil</h2><table>${traducao}</table></div>` : ""}`;
}
function ligarSimulador(d) {
  const input = $("#sim-valor"), tabela = $("#sim-tabela");
  if (!input || !tabela) return;
  const s = d.alocacao?.simulador || {};
  const linhas = () => {
    const v = Math.max(0, Number(input.value) || 0);
    const inflEsp = s.ipca_focus_proximo_ano ?? s.ipca_12m;
    const anoFocus = (Number(String(d.gerado_em || "").slice(0, 4)) || new Date().getFullYear()) + 1;
    const cenarios = [
      ["Pós-fixado (CDI da edição)", s.cdi_aa],
      ["Prefixado 5 anos (curva da edição)", s.prefixado_5a],
      [`IPCA+ 5 anos (inflação esperada ${inflEsp != null ? fmt(inflEsp) + "% no Focus pra " + anoFocus : ""} + taxa real)`,
        s.ipca_mais_5a != null && inflEsp != null
        ? ((1 + s.ipca_mais_5a / 100) * (1 + inflEsp / 100) - 1) * 100 : null],
    ].filter(([, taxa]) => taxa != null);
    const liquidos = cenarios.map(([, taxa]) => v * taxa / 100 * (1 - 0.175));
    const melhor = Math.max(...liquidos, 0);
    tabela.innerHTML = cenarios.map(([rot, taxa], i) => {
      const dif = liquidos[i] - melhor;
      return `<tr><td>${esc(rot)}<div class="sem">${fmt(taxa)}% ao ano</div></td>
        <td><b>R$ ${fmt(v + liquidos[i], 0)}</b><div class="sem">líquido de IR (17,5%)${dif < -0.5 ? ` · <span class="cai">▼ -R$ ${fmt(Math.abs(dif), 0)} vs maior neste cenário</span>` : " · maior líquido neste cenário, sem contar a oscilação de preço se vender antes do prazo"}</div></td></tr>`;
    }).join("") || `<tr><td>Sem taxas aprovadas nesta edição.</td></tr>`;
    const nota = $("#sim-nota");
    if (nota && cenarios.length === 1) {
      nota.textContent = "Só o pós tem taxa aprovada nesta edição; pré e IPCA+ fora da simulação. Cenário líquido de IR de 17,5%; não é promessa.";
    } else if (nota && s.prefixado_5a != null && s.ipca_mais_5a != null) {
      const be = ((1 + s.prefixado_5a / 100) / (1 + s.ipca_mais_5a / 100) - 1) * 100;
      nota.textContent = `Pré ganha do IPCA+ se a inflação média de 5 anos ficar abaixo de ${fmt(be)}% ao ano; acima, o IPCA+ tende a ganhar. Cenário líquido de IR de 17,5%, sem marcação a mercado; não é promessa.`;
    }
  };
  input.addEventListener("input", linhas);
  linhas();
}

/* ---------- Respostas pro cliente + O que vender hoje ----------
   Wallace 21/12: Brasil/Alocação viram porta de entrada útil.
   Nenhuma frase/resposta com número fixo: cada texto é montado por
   regra dos valores da edição (dados.json). Se o número muda, a
   resposta, a frase pronta e o gatilho mudam junto — texto fixo
   apodrece em uma semana. Ausência: número que não veio na edição
   simplesmente não entra (sem travessão vazio, sem inventar). */
const indDe = (d, nome) => (d.indicadores || []).find((t) => t.nome === nome) || null;
function linhaDe(d, re) {
  for (const s of d.brasil?.secoes || [])
    for (const l of s.linhas || []) if (re.test(l.rotulo || "")) return l;
  return null;
}
const anoEdicao = (d) => Number(String(d.gerado_em || "").slice(0, 4)) || new Date().getFullYear();
function focusLinhas(d, re) {
  return (d.focus?.linhas || []).filter((l) => re.test(l.indicador || ""))
    .map((l) => ({...l, ano: Number(l.ano)}))
    .filter((l) => Number.isFinite(l.ano))
    .sort((a, b) => a.ano - b.ano);
}
const pct = (v, dec = 2) => v == null ? "" : fmt(v, dec) + "%";
const sinalNum = (v, dec = 2, un = "%") => v == null ? ""
  : (v > 0 ? "+" : v < 0 ? "-" : "") + fmt(Math.abs(v), dec) + un;
/* Cor só direção, sempre com seta e sinal: verde subiu, vermelho caiu.
   Onde subir não é bom (dívida, inadimplência, desemprego, expectativa
   de inflação), delta vai neutro com seta e sinal — verde ali lia
   como "bom". */
const dirHTML = (v, texto) => v == null || v === 0 ? esc(texto)
  : `<span class="${v > 0 ? "sobe" : "cai"}">${v > 0 ? "▲" : "▼"} ${esc(texto)}</span>`;
const dirNeutroHTML = (v, texto) => v == null || v === 0 ? esc(texto)
  : `<span class="neutro-txt">${v > 0 ? "▲" : "▼"} ${esc(texto)}</span>`;
const posFaixaDe = (tile, faixaLonga) => {
  if (!tile) return "";
  /* Mesma faixa de Hoje quando o mudou traz faixa_longa (juro
     longo: tile tinha janela de 11 meses, tripé desde nov/2025
     — mesma taxa, vereditos diferentes sem dizer por quê). */
  if (faixaLonga && faixaLonga.max > faixaLonga.min) {
    const pos = posicaoFaixa(faixaLonga.posicao);
    return `${pos.replace(/ da faixa$/, "")} da faixa ${fmt(faixaLonga.min)}–${fmt(faixaLonga.max)}% a.a. · ${faixaLonga.rotulo}`;
  }
  const pos = posicaoFaixa(posicaoNaFaixa(tile, parseNum(tile.valor)) ?? barraDe(tile));
  if (!pos) return "";
  /* Faixa sem escala e regua invisivel: posicao vem com min-max e
     janela do contexto da edicao (mesma regua dos tiles). */
  const m = String(tile.contexto || "").match(/faixa de (.+?) a (.+?)(?:;|\.(?:\s|$))/);
  let faixa = "";
  if (m) {
    const bp = (x) => { const v = parseNum(x); return /bp/.test(x) && v != null
      ? fmt(v / 100) + " p.p." : semBp(x); };
    faixa = ` ${faixaCurta(bp(m[1]), bp(m[2]))}`;
  }
  const janela = faixaJanelaTxt(tile);
  return `${faixa ? `${pos.replace(/ da faixa$/, "")} da faixa${faixa}` : pos}${janela ? ` · ${janela}` : ""}`;
};
const valorTile = (tile) => tile ? moedaSinal(semBp(String(tile.valor_curto || tile.valor || ""))) : "";
/* Gatilho com data que já passou não é gatilho: evento da agenda só
   entra se ainda está à frente da edição (data e, havendo, hora).
   Sem isso, IPCA-15 das 09:00 seguia como "o que mudaria" à tarde. */
function eventoFuturo(d, e) {
  if (!e || e.divulgado) return false;
  const m = String(e.data || "").match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  const g = String(d.gerado_em || "").match(
    /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/);
  if (!m || !g) return true;
  const diaEv = Date.UTC(+m[3], +m[2] - 1, +m[1]);
  const diaEd = Date.UTC(+g[1], +g[2] - 1, +g[3]);
  if (diaEv !== diaEd) return diaEv > diaEd;
  const h = String(e.hora || "").match(/^(\d{2}):(\d{2})/);
  if (!h || g[4] == null) return true;
  return (+h[1] * 60 + +h[2]) > (+g[4] * 60 + +g[5]);
}
const proximoEvento = (d, re) => agendaEfetiva(d)
  .find((e) => re.test(e.evento || "") && eventoFuturo(d, e)) || null;

function respostasCliente(d) {
  const cards = [];
  const ipcaT = indDe(d, "IPCA 12 meses"), selicT = indDe(d, "Meta Selic");
  const ipca = parseNum(ipcaT?.valor), selic = parseNum(selicT?.valor);
  const cdi = d.alocacao?.simulador?.cdi_aa ?? null;
  const ano = anoEdicao(d);

  /* 1 · Inflação */
  {
    const nucleos = (d.brasil?.secoes || []).flatMap((s) => s.linhas || [])
      .filter((l) => /^Núcleo/.test(l.rotulo || ""));
    const ritmo = nucleos.map((l) => {
      const m = String(l.delta || "").match(/3m anualizado\s*([+-]?[\d.,]+)%/);
      return m ? parseNum(m[1]) : null;
    }).filter((v) => v != null);
    const ritmoMin = ritmo.length ? Math.min(...ritmo) : null;
    const ritmoMax = ritmo.length ? Math.max(...ritmo) : null;
    const ritmoMed = ritmo.length ? (() => {
      const ord = ritmo.slice().sort((a, b) => a - b);
      const meio = Math.floor(ord.length / 2);
      return ord.length % 2 ? ord[meio] : (ord[meio - 1] + ord[meio]) / 2;
    })() : null;
    const difusao = parseNum(String(linhaDe(d, /^Difusão/)?.valor || "")
      .match(/([\d.,]+)%/)?.[1]);
    const breakeven = parseNum(indDe(d, "Breakeven 5a (Fisher)")?.valor);
    const foc = focusLinhas(d, /^IPCA/);
    const focProx = foc.find((l) => l.ano === ano + 1) || foc[foc.length - 1] || null;
    const focVal = focProx ? parseNum(focProx.mediana) : null;
    const focRev = focProx ? parseNum(focProx.revisao_9sem) : null;
    const focSobe = focProx?.sequencia?.sobe, focSem = focProx?.sequencia?.semanas;
    const agenda15 = proximoEvento(d, /IPCA-15/);
    if (ipca != null) {
      const acimaTeto = ipca > 4.5;
      const mioloAlivia = ritmoMax != null && ritmoMax < ipca;
      const expectativaPiora = focRev != null && focRev > 0;
      const titulo = ipca < 1.5 ? "Abaixo do piso da meta."
        : mioloAlivia && expectativaPiora
        ? "No miolo, alivia; na expectativa, piorou."
        : acimaTeto && expectativaPiora ? "Acima do teto e com expectativa subindo."
        : acimaTeto && focRev != null && focRev < 0 ? "Acima do teto, expectativa melhorando."
        : !acimaTeto && expectativaPiora ? "Dentro da faixa, expectativa piorando."
        : !acimaTeto && focRev != null && focRev < 0 ? "Dentro da faixa e expectativa melhorando."
        : acimaTeto ? "Acima do teto da meta."
        : "Dentro da faixa da meta, sem alívio garantido.";
      const nums = [{v: pct(ipca), r: `IPCA 12 meses${ipcaT.referencia ? ` (${esc(ipcaT.referencia)})` : ""} · meta 3,00% · faixa 1,50–4,50%${posFaixaDe(ipcaT) ? ` · ${esc(posFaixaDe(ipcaT))}` : ""}`}];
      if (ritmoMin != null) nums.push({v: `${fmt(ritmoMin, 1)}–${fmt(ritmoMax, 1)}%`,
        r: `miolo da inflação (núcleos, sem os itens mais voláteis) em 3 meses anualizados · mediana ${fmt(ritmoMed, 1)}%${difusao != null ? ` · ${fmt(difusao, 1)}% dos preços subiram no mês${difusao > 50 ? " (maioria)" : ""}` : ""}`});
      if (focVal != null) nums.push({v: pct(focVal),
        r: `Focus IPCA ${focProx.ano} (expectativa)${focRev != null && focRev !== 0
          ? ` · ${dirNeutroHTML(focRev, sinalNum(focRev, 2, " p.p."))} em ${focSem || 9} ${(focSem || 9) === 1 ? "semana" : "semanas"}${focSobe != null ? `, subiu em ${focSobe} ${focSobe === 1 ? "dela" : "delas"}` : ""}` : ""}`});
      cards.push({
        pergunta: "A inflação vai cair?", montador: {objetivo: "realocacao", tipo: "inflacao", rot: "realocação · IPCA+"},
        resposta: `<b>${esc(titulo)}</b>`,
        nums,
        consequencia: (focRev == null
          ? "Sem revisão do Focus nesta edição, não dá pra dizer se a expectativa piorou ou melhorou — e é ela, não o IPCA passado, que segura ou abre espaço pro corte da Selic."
          : expectativaPiora
          ? "Inflação esperada subindo segura o corte da Selic e pode abrir a curva longa: quem tem pré longo perde na marcação, e a taxa de entrada continua alta."
          : focRev < 0
          ? "Inflação esperada caindo abre espaço pra Selic cair e pra curva fechar: quem travou pré longo ganha na marcação, e a taxa nova de entrada tende a ficar menor."
          : "Expectativa estável: sem revisão pra cima nem pra baixo, o corte da Selic depende do próximo dado de inflação.")
          + (breakeven != null && focVal != null
            ? ` Em 5 anos, os preços embutem inflação média de ${pct(breakeven)} ao ano — a média que empata pré e IPCA+ nesse prazo (o Focus acima é só para ${focProx.ano}, outra conta): média abaixo dela, o pré tende a ganhar; acima, o IPCA+, com taxa que só existe porque o juro está alto.`
            : " IPCA+ acompanha a inflação, com taxa que só existe porque o juro está alto; se o ciclo virar, quem travou ganha na marcação."),
        evitar: breakeven != null
          ? `decidir pré contra IPCA+ pelo IPCA de um mês. A conta é a média de 5 anos contra os ${pct(breakeven)} embutidos — um dado isolado não muda essa média.`
          : "decidir pré contra IPCA+ pelo IPCA de um mês: a conta é a inflação média do prazo inteiro, não um dado isolado.",
        frase: `A inflação de 12 meses está em ${pct(ipca)}, ${acimaTeto ? "acima" : "abaixo"} do teto de 4,50%${ritmoMin != null ? `, com o miolo rodando entre ${fmt(ritmoMin, 1)}% e ${fmt(ritmoMax, 1)}% ao ano nos últimos 3 meses` : ""}${focVal != null ? `. O mercado projeta ${pct(focVal)} pra ${focProx.ano}${expectativaPiora ? " e vem piorando essa projeção" : focRev < 0 ? " e vem melhorando essa projeção" : ""}` : ""}. ${breakeven != null ? `Em 5 anos o mercado embute inflação média de ${pct(breakeven)}: abaixo disso o pré tende a ganhar, acima o IPCA+ tende a ganhar — é essa conta que decide o prazo, não a espera pelo próximo dado.` : "É essa conta — inflação esperada contra taxa travada — que decide o prazo, não a espera pelo próximo dado."}`,
        gatilho: [agenda15 ? `${esc(agenda15.evento)} em ${esc(agenda15.data)}${agenda15.hora ? ` às ${esc(agenda15.hora)}` : ""}${agenda15.anterior_curto ? ` (anterior ${esc(agenda15.anterior_curto)})` : ""}${agenda15.expectativa_curta ? ` · ${esc(/^referência/i.test(agenda15.expectativa_curta) ? agenda15.expectativa_curta + " (mês cheio, não é consenso da prévia)" : "esperado " + agenda15.expectativa_curta)}` : ""}` : "",
          focRev != null && focRev !== 0 ? `próximo Focus${proximoEvento(d, /^Focus/) ? ` em ${esc(proximoEvento(d, /^Focus/).data)}` : ""} ${expectativaPiora ? "parando de subir" : "voltando a subir"}` : ""]
          .filter(Boolean).join(" · "),
        fonte: `IBGE · Banco Central${d.focus?.boletim ? ` · Focus coleta até ${esc(d.focus.boletim)}` : ""}`,
        detalhe: ["Preços e inflação"],
      });
    }
  }

  /* 2 · Selic */
  {
    const foc = focusLinhas(d, /^Selic/);
    const focAtual = foc.find((l) => l.ano === ano) || foc[0] || null;
    const focProx = foc.find((l) => l.ano === ano + 1) || foc[foc.length - 1] || null;
    const vAtual = focAtual ? parseNum(focAtual.mediana) : null;
    const vProx = focProx && focProx !== focAtual ? parseNum(focProx.mediana) : null;
    const revProx = focProx ? parseNum(focProx.revisao_9sem) : null;
    const realEsp = parseNum(linhaDe(d, /^Juro real esperado/)?.valor)
      ?? parseNum(d.veredito?.juro_real_ex_ante);
    const foc12m = parseNum(String(linhaDe(d, /^Juro real esperado/)?.delta || "")
      .match(/próximos 12 meses \(([\d.,]+)%\)/)?.[1])
      ?? parseNum(String(d.veredito?.juro_real_detalhe || "")
        .match(/próximos 12 meses \(([\d.,]+)%/)?.[1]);
    if (selic != null) {
      const semCorte = vAtual != null && Math.abs(vAtual - selic) < 0.01;
      const corte = vAtual != null && vAtual < selic;
      const distProx = vProx != null && selic != null ? selic - vProx : null;
      const titulo = distProx != null && distProx > 0
        ? `Corte de ${fmt(distProx)} p.p. até o fim de ${focProx.ano}, no Focus.`
        : semCorte ? `Sem corte projetado pra ${ano}.`
        : corte ? `O mercado espera corte ainda em ${ano}.`
        : vAtual != null && vAtual > selic ? `O mercado espera alta ainda em ${ano}.`
        : "Depende da inflação esperada.";
      const nums = [{v: pct(selic), r: `Selic hoje${selicT.referencia ? ` (${esc(selicT.referencia)})` : ""}${selicT.referencia_detalhe ? ` · ${esc(selicT.referencia_detalhe)}` : ""}${posFaixaDe(selicT) ? ` · ${esc(posFaixaDe(selicT))}` : ""}`}];
      if (vAtual != null) nums.push({v: pct(vAtual),
        r: `Focus Selic fim de ${focAtual.ano} (mediana dos economistas, base da frase acima)`});
      if (vProx != null) nums.push({v: pct(vProx),
        r: `Focus Selic fim de ${focProx.ano} (expectativa, não decisão do Banco Central)${revProx ? ` · ${dirNeutroHTML(revProx, sinalNum(revProx, 2, " p.p."))} em ${focProx.sequencia?.semanas || 9} semanas` : ""}`});
      if (realEsp != null) nums.push({v: pct(realEsp),
        r: `juro real esperado (conta composta: Selic dividida pela inflação esperada, não subtração simples)${foc12m != null ? ` · Selic ${pct(selic)} e Focus 12m de ${pct(foc12m)}` : " · Selic contra a inflação que o Focus espera para os próximos 12 meses"}`});
      cards.push({
        pergunta: "A Selic cai quando?", montador: {objetivo: "saldo_parado", tipo: "pos", rot: "saldo parado · pós"},
        resposta: `<b>${esc(titulo)}</b> Expectativa do mercado, não decisão do Banco Central.`,
        nums,
        consequencia: realEsp == null
          ? "Sem juro real esperado nesta edição (Selic ou Focus fora da leitura), não fecho a conta do pós contra a inflação esperada."
          : realEsp > 0
          ? "Se a inflação esperada se confirmar, o pós-fixado paga acima dela sem depender de queda de taxa — é rendimento mês a mês, não aposta. Pré só ganha de verdade se a queda vier maior que a já precificada nos preços."
          : "Nesse nível de juro real esperado, o pós rende pouco acima da inflação esperada: travar taxa em pré/IPCA+ passa a pesar mais na conversa.",
        evitar: selic >= 10
          ? `usar “bater o CDI todo mês” como meta. Com a Selic em ${pct(selic)}, o rendimento já paga; perseguir o CDI mês a mês empurra pra prazo longo, crédito e bolsa em excesso — o desafio é controlar risco e comportamento, não caçar retorno.`
          : "trocar o pós por prazo longo ou crédito só pra não ficar atrás do CDI num mês: mês é ruído, o prazo do objetivo é que manda.",
        frase: semCorte
          ? `O mercado não projeta corte até o fim de ${ano}: a Selic está em ${pct(selic)}${vProx != null ? ` e a projeção é ${pct(vProx)} no fim de ${focProx.ano}` : ""}${cdi != null ? `, com o CDI perto de ${pct(cdi)} ao ano` : ""}. A conversa é travar prazo onde a taxa compensa, não esperar o corte.`
          : `A Selic está em ${pct(selic)}${vAtual != null ? ` e o mercado projeta ${pct(vAtual)} no fim de ${focAtual.ano}` : ""}${cdi != null ? `, com o CDI perto de ${pct(cdi)} ao ano` : ""}. Se o corte vier como projetado, o CDI cai junto — a taxa travada hoje em pré ou IPCA+ não cai.`,
        gatilho: `próximo Focus${proximoEvento(d, /^Focus/) ? ` em ${esc(proximoEvento(d, /^Focus/).data)}` : ""} mudando a projeção de Selic`,
        fonte: `Banco Central${d.focus?.boletim ? ` · Focus coleta até ${esc(d.focus.boletim)}` : ""}`,
        detalhe: ["Juros reais"],
      });
    }
  }

  /* 3 · Fiscal */
  {
    const divT = indDe(d, "Dívida bruta"), primT = indDe(d, "Primário 12m gov. central");
    const longoT = indDe(d, "ANBIMA 10a");
    const div = parseNum(divT?.valor), prim = parseNum(primT?.valor);
    const longo = parseNum(longoT?.valor);
    const divLinha = linhaDe(d, /^Dívida bruta/);
    const div12 = numPP(String(divT?.referencia_detalhe || divLinha?.delta || "")
      .match(/([-+]?[\d.,]+\s*p[.,]?p[.,]?)\s*em 12/i)?.[1]);
    if (div != null) {
      const subindo = div12 != null && div12 > 0;
      const nums = [{v: `${fmt(div, 1)}% do PIB`,
        r: `dívida bruta${divT.referencia ? ` (${esc(divT.referencia)})` : ""}${div12 != null ? ` · ${dirNeutroHTML(div12, sinalNum(div12, 1, " p.p."))} em 12 meses` : ""}${posFaixaDe(divT) ? ` · ${esc(posFaixaDe(divT))}` : ""}`}];
      const primDelta = parseNum(String(primT?.delta || "").match(/([+-][\d.,]+)\s*bi/)?.[1]);
      if (prim != null) nums.push({v: esc(moedaSinal(primT.valor)),
        r: `primário do governo central em 12 meses${primT.referencia ? ` (${esc(primT.referencia)})` : ""} · ${prim < 0 ? "déficit antes dos juros" : "superávit antes dos juros"}${primDelta != null && primDelta !== 0 ? ` · ${primDelta > 0 ? "melhorou" : "piorou"} ${fmt(Math.abs(primDelta), 1)} bi vs mês anterior` : ""}${posFaixaDe(primT) ? ` · ${esc(posFaixaDe(primT))}` : ""}`});
      const v10 = (d.curva?.vertices || []).find((v) => v.anos === 10);
      const d10 = parseNum(String(v10?.delta_1mes_bp || "").match(/([+-]?[\d.,]+)\s*bp/)?.[1]);
      const mesAntData = d.curva?.serie?.mes_anterior_data || "";
      const gapCurva = (() => { const a = Date.parse(mesAntData.split("/").reverse().join("-"));
        const b = Date.parse(String(d.gerado_em || "").slice(0, 10));
        return Number.isFinite(a) && Number.isFinite(b) ? (b - a) / 86400000 : null; })();
      if (longo != null) nums.push({v: pct(longo),
        r: `juro longo Brasil 10 anos${longoT.referencia ? ` (${esc(longoT.referencia)})` : ""}${posFaixaDe(longoT, (d.mudou || []).find((m) => m.rotulo === "Prefixada 10a (ANBIMA)")?.faixa_longa) ? ` · ${esc(posFaixaDe(longoT, (d.mudou || []).find((m) => m.rotulo === "Prefixada 10a (ANBIMA)")?.faixa_longa))}` : ""}${d10 != null && d10 !== 0 ? ` · ${dirHTML(d10, sinalNum(d10 / 100, 2, " p.p."))} ${gapCurva != null && gapCurva > 45 ? `desde ${esc(mesAntData)}, leitura anterior da curva na base (não é 1 mês)` : "em 1 mês na curva"}` : ""}`});
      cards.push({
        pergunta: "O governo está gastando demais?", montador: {objetivo: "captacao", tipo: "pre", rot: "captação · pré"},
        resposta: `<b>${div12 == null ? "Sem a variação de 12 meses nesta edição, não dá pra dizer se a dívida parou de subir." : subindo ? "A dívida é o ponto de atenção." : "A dívida parou de subir em 12 meses."}</b>`,
        nums,
        consequencia: div12 == null
          ? "Sem a trajetória de 12 meses, o nível sozinho não diz se a pressão sobre o juro longo aumentou ou diminuiu."
          : subindo
          ? "O mecanismo: dívida subindo faz o investidor exigir juro maior pra emprestar longo pro governo. A taxa longa sobe, o título antigo perde na marcação — e a taxa de entrada fica alta justamente porque o juro está alto."
          : "O mecanismo: dívida estável ou caindo tira pressão do juro longo. A taxa longa pode fechar, quem tem título longo ganha na marcação — e a taxa nova de entrada tende a ficar menor.",
        evitar: "concentrar tudo em pré muito longo só porque a taxa é a maior da vitrine. Taxa fixa no contrato não é preço fixo: se a dívida seguir pressionando a curva, quem alongou demais sente primeiro na marcação.",
        frase: `A dívida está em ${fmt(div, 1)}% do PIB${div12 != null ? ` e ${div12 > 0 ? "subiu" : div12 < 0 ? "caiu" : "ficou estável"} ${div12 !== 0 ? fmt(Math.abs(div12), 1) + " p.p. " : ""}em 12 meses` : ""}${longo != null ? `, com o juro longo em ${pct(longo)}` : ""}. ${div12 == null ? "O nível importa menos que a trajetória: é ela que diz se o investidor vai cobrar mais ou menos pra emprestar longo." : subindo ? "Dívida subindo faz o investidor cobrar mais pra emprestar longo: quem entra hoje pega a taxa alta que só existe porque o juro está alto, e realiza quando o ciclo virar." : "Dívida sem subir tira pressão do juro longo: se a taxa longa fechar, quem já travou prazo ganha na marcação e a taxa nova de entrada fica menor."}`,
        gatilho: div12 != null ? `a dívida em 12 meses ${subindo ? "parar de subir (variação perto de zero ou negativa)" : "voltar a subir"}` : "a próxima leitura da dívida em 12 meses",
        fonte: "Banco Central · Tesouro Nacional · ANBIMA",
        detalhe: [{secao: /fiscal/i, titulo: "Fiscal",
                   linhas: /^(Dívida bruta|Primário)/}],
      });
    }
  }

  /* 4 · Atividade */
  {
    const pibT = indDe(d, "PIB t/t"), ibcT = indDe(d, "IBC-Br mensal");
    const desT = indDe(d, "Desemprego PNAD");
    const pib = parseNum(pibT?.valor), ibc = parseNum(ibcT?.valor);
    const des = parseNum(desT?.valor);
    /* ICE é a média dos setores: contar ICE + setores é dupla
       contagem. Só os 5 setores entram na conta de quantos caem. */
    const fgvLinhas = (d.brasil?.secoes || []).flatMap((s) => s.linhas || [])
      .filter((l) => /^Confiança FGV/.test(l.rotulo || "")
        && !/Empresarial|\(ICE\)/.test(l.rotulo || ""));
    const fgv = fgvLinhas.map((l) => parseNum(l.valor)).filter((v) => v != null);
    const fgvCaem = fgvLinhas.filter((l) =>
      String(l.delta || "").trim().startsWith("-")).length;
    const caged = linhaDe(d, /^Saldo Caged/);
    const pibLinha = linhaDe(d, /^PIB t\/t/);
    if (pib != null || ibc != null) {
      const desBaixo = des != null && (barraDe(desT) ?? 50) <= 20;
      const titulo = pib != null && pib < 0 && desBaixo ? "Desacelerando, sem desemprego."
        : pib != null && pib < 0 ? "Encolhendo no trimestre."
        : pib != null && pib >= 0.5 && desBaixo ? "Crescendo com emprego forte."
        : pib != null && pib >= 0.5 ? "Crescendo; emprego é o termômetro."
        : pib != null && pib > 0 && desBaixo ? "Ritmo fraco, emprego ainda forte."
        : pib == null && desBaixo ? "Sem PIB nesta edição; emprego segue forte."
        : "Ritmo fraco, emprego é o termômetro.";
      const nums = [];
      if (pib != null) nums.push({vHTML: dirHTML(pib, sinalNum(pib, 1)),
        r: `PIB no trimestre${pibT.referencia ? ` (${esc(pibT.referencia)})` : ""}${posFaixaDe(pibT) ? ` · ${esc(posFaixaDe(pibT))}` : ""}${pibLinha?.delta ? ` · ${esc(pibLinha.delta.replace(/a\/a ([+-]?[\d.,]+%)/, "vs mesmo trimestre do ano anterior +$1").replace(/4 trimestres ([+-]?[\d.,]+%)/, "acumulado 4 trimestres +$1"))}` : ""}`});
      if (ibc != null) nums.push({vHTML: dirHTML(ibc, sinalNum(ibc)),
        r: `atividade mensal (IBC-Br)${ibcT.referencia ? ` (${esc(ibcT.referencia)})` : ""}${posFaixaDe(ibcT) ? ` · ${esc(posFaixaDe(ibcT))}` : ""} · sinal antecedente, não é o PIB`});
      const desDelta = parseNum(String(desT?.delta || "").match(/([+-][\d.,]+)/)?.[1]);
      if (des != null) nums.push({v: pct(des, 1),
        r: `desemprego${desT.referencia ? ` (${esc(desT.referencia)})` : ""}${/mínimo da (série|base)/.test(desT.referencia_detalhe || "") ? ` · ${esc(desT.referencia_detalhe.replace(/: [\d,]+%$/, "").replace("mínimo da série", "mínimo da janela"))}${posFaixaDe(desT) ? ` (${esc(posFaixaDe(desT))})` : ""}` : posFaixaDe(desT) ? ` · ${esc(posFaixaDe(desT))}` : ""}${desDelta != null && desDelta !== 0 ? ` · ${dirNeutroHTML(desDelta, sinalNum(desDelta, 2, " p.p."))} vs anterior` : ""}`});
      const agendaPnad = proximoEvento(d, /PNAD/);
      cards.push({
        pergunta: "A economia está parando?", montador: {objetivo: "saldo_parado", tipo: "pos", rot: "saldo parado · pós"},
        resposta: `<b>${esc(titulo)}</b>${fgv.length ? ` Confiança FGV entre ${fmt(Math.min(...fgv), 1)} (${esc((fgvLinhas.find((l) => parseNum(l.valor) === Math.min(...fgv))?.rotulo || "").replace(/^Confiança FGV — Confiança (do |da |de )?/, "").replace(/ \(.*$/, "").toLowerCase())}) e ${fmt(Math.max(...fgv), 1)} pts (${esc((fgvLinhas.find((l) => parseNum(l.valor) === Math.max(...fgv))?.rotulo || "").replace(/^Confiança FGV — Confiança (do |da |de )?/, "").replace(/ \(.*$/, "").toLowerCase())}; 100 é neutro)${fgvCaem ? `, com ${fgvCaem} de ${fgvLinhas.length} caindo no mês` : ""}.` : ""}${caged ? ` Emprego formal (Caged): ${esc(caged.valor)}${caged.referencia ? ` em ${esc(caged.referencia)}` : " no mês"}${caged.delta ? ` (${esc(caged.delta)})` : ""} — um mês isolado oscila com a época do ano, não fecha tendência sozinho.` : ""}`,
        nums,
        consequencia: pib != null && pib < 0 && (ibc == null || ibc < -0.2)
          ? "Economia encolhendo derruba o lucro das empresas e aumenta o risco de quem emprestou para elas — bolsa e crédito privado sofrem. Em compensação, ajuda a Selic a cair, e quem tem pré longo ganha na marcação."
          : pib != null && pib < 0
          ? "PIB caiu no trimestre, mas a atividade mensal não confirma encolhimento: é desaceleração, não crise — lucro e emprego sofrem menos que o título sugere, e o corte da Selic não vem só por esse dado."
          : desBaixo
          ? "Emprego forte sustenta renda e consumo, mas segura a inflação de serviços e atrasa o corte da Selic: o pós continua pagando o rendimento, e a taxa longa de entrada continua alta."
          : "Atividade sem força clara deixa o corte da Selic dependente da inflação: sem emprego desabando, o Banco Central não tem pressa; o pós paga o rendimento enquanto isso.",
        evitar: "mudar a carteira por um trimestre ou um mês de atividade. O dado muda o ritmo esperado do corte de juro; quem vende bolsa ou crédito no susto, ou alonga tudo num dado fraco, troca plano por ruído.",
        frase: `${pib != null ? `O PIB variou ${sinalNum(pib, 1)} no trimestre` : ibc != null ? `A atividade mensal (IBC-Br) variou ${sinalNum(ibc)} no mês` : "Sem PIB nem atividade mensal nesta edição"}${des != null ? `, ${desBaixo ? "mas" : "e"} o desemprego está em ${pct(des, 1)}` : ""}. ${des == null
          ? "Sem desemprego nesta edição, não dá pra fechar se o mercado de trabalho segura ou alivia a inflação de serviços."
          : pib != null && pib < 0 && desBaixo
          ? `PIB em queda no trimestre com emprego ainda forte é desaceleração, não crise: o lucro das empresas sofre, mas a renda sustenta o consumo e segura a inflação de serviços — por isso o corte da Selic não vem rápido, e o pós-fixado acompanha o CDI${cdi != null ? ` perto de ${pct(cdi)} ao ano` : ""} sem precisar trocar de risco.`
          : desBaixo
          ? `Emprego forte sustenta renda e consumo, segura a inflação de serviços e atrasa o corte da Selic; enquanto o corte não vem, o pós-fixado acompanha o CDI${cdi != null ? ` perto de ${pct(cdi)} ao ano` : ""} sem precisar trocar de risco.`
          : `Atividade fraca ajuda a inflação a ceder e abre espaço pra Selic cair; se o corte vier, o CDI${cdi != null ? ` de ${pct(cdi)} ao ano` : ""} cai junto — por isso travar taxa hoje pesa mais que esperar.`}`,
        gatilho: [agendaPnad ? `a próxima PNAD em ${esc(agendaPnad.data)} confirmar ou não o emprego forte` : "",
          fgv.length && Math.max(...fgv) < 100 ? "a confiança FGV voltar acima de 100 (neutro)" : ""]
          .filter(Boolean).join(" · ") || (des != null ? `o próximo desemprego ${desBaixo ? "subir de forma consistente" : "recuar de forma consistente"}` : "a próxima leitura de desemprego"),
        fonte: "IBGE · Banco Central · FGV IBRE",
        detalhe: ["Atividade e trabalho"],
      });
    }
  }

  /* 5 · Crédito */
  {
    const inadT = indDe(d, "Inadimplência total"), famT = indDe(d, "Juros às famílias (PF)")
      || indDe(d, "Juros às famílias");
    const inad = parseNum(inadT?.valor), fam = parseNum(famT?.valor);
    if (inad != null) {
      const topo = (barraDe(inadT) ?? 0) >= 85;
      const inadDelta = parseNum(String(inadT?.delta || "").match(/([+-][\d.,]+)/)?.[1]);
      const famDelta = parseNum(String(famT?.delta || "").match(/([+-][\d.,]+)/)?.[1]);
      const nums = [{v: pct(inad, 1),
        r: `inadimplência total${inadT.referencia ? ` (${esc(inadT.referencia)})` : ""}${posFaixaDe(inadT) ? ` · ${esc(posFaixaDe(inadT))}` : ""}${inadDelta != null && inadDelta !== 0 ? ` · ${dirNeutroHTML(inadDelta, sinalNum(inadDelta, 2, " p.p."))} no mês` : ""}`}];
      if (fam != null) nums.push({v: pct(fam, 1),
        r: `juros às famílias ao ano${famT.referencia ? ` (${esc(famT.referencia)})` : ""}${famDelta != null && famDelta !== 0 ? ` · ${dirNeutroHTML(famDelta, sinalNum(famDelta, 2, " p.p."))} no mês` : ""}${posFaixaDe(famT) ? ` · ${esc(posFaixaDe(famT))}` : ""} · custo de quem toma, não prêmio de quem investe`});
      /* Crédito/PIB fora da face: tamanho do sistema não responde
         se o crédito está perigoso — fica no detalhe. */
      cards.push({
        pergunta: "Crédito está perigoso?", montador: {objetivo: "captacao", tipo: "", rot: "captação · crédito"},
        resposta: `<b>${topo && inadDelta != null && inadDelta > 0
          ? "No topo da faixa e piorando: seleção importa mais que taxa."
          : topo ? "No topo da faixa: seleção importa mais que taxa."
          : inadDelta != null && inadDelta > 0
          ? "Piorando no mês: seleção importa mais que taxa."
          : "Risco sob controle, seleção continua valendo."}</b>`,
        nums,
        consequencia: topo
          ? `Mais gente sem pagar${inadDelta != null && inadDelta > 0 ? ", e piorando no mês" : ""}: o prêmio do crédito privado precisa compensar esse risco. CRI, CRA e debênture não têm FGC — se o emissor não paga, não há fundo cobrindo; emissor, garantia e prazo vêm antes da taxa.`
          : "Inadimplência fora do topo não elimina o risco do emissor: CRI, CRA e debênture não têm FGC — se o emissor não paga, não há fundo cobrindo; emissor, garantia e prazo vêm antes da taxa.",
        evitar: "alongar crédito de emissor fraco só pra bater o CDI no mês. O prêmio a mais é o preço do risco de não receber; quando ele aparece, costuma ser maior que meses de prêmio acumulado.",
        frase: `A inadimplência está em ${pct(inad, 1)}${fam != null ? ` e a família paga ${pct(fam, 1)} ao ano no crédito` : ""}. Em crédito, hoje eu olho primeiro quem está pagando e qual a garantia — a taxa vem depois.`,
        gatilho: `a inadimplência ${topo ? "sair do topo da faixa por duas leituras seguidas" : "voltar ao topo da faixa"}`,
        fonte: `Banco Central${inadT.referencia ? ` · ${esc(inadT.referencia)}` : ""}`,
        detalhe: [{secao: /crédito/i, titulo: "Crédito",
                   linhas: /^(Juros|Inadimplência|Crédito)/}],
      });
    }
  }

  /* 6 · Dólar / externo */
  {
    const ptaxT = indDe(d, "PTAX venda"), ustT = indDe(d, "UST 10a");
    const ptax = parseNum(ptaxT?.valor), ust = parseNum(ustT?.valor);
    const semanaM = String(ptaxT?.leitura || "").match(/([-+−][\d.,]+)% na semana/);
    const semana = semanaM ? parseNum(semanaM[1]) : null;
    const reservas = linhaDe(d, /^Reservas internacionais/);
    const idp = linhaDe(d, /^Investimento direto/);
    const tc = linhaDe(d, /^Transações correntes/);
    const idpV = parseNum(idp?.valor), tcV = parseNum(tc?.valor);
    const difT = indDe(d, "Diferencial BR–EUA 10a");
    const dif = difT ? parseNum(difT.valor) : null;
    const difPP = dif != null && /bp/.test(difT.valor || "") ? dif / 100 : dif;
    if (ptax != null) {
      const temExterno = idpV != null && tcV != null;
      const cobre = temExterno && tcV < 0 && idpV >= Math.abs(tcV);
      const ustTopo = ust != null && (barraDe(ustT) ?? 0) >= 85;
      const nums = [{v: esc(valorTile(ptaxT)),
        r: `dólar oficial (PTAX)${ptaxT.referencia ? ` ${esc(ptaxT.referencia)}` : ""}${semana != null ? ` · ${dirHTML(semana, sinalNum(semana))} na semana` : ""}${posFaixaDe(ptaxT) ? ` · ${esc(posFaixaDe(ptaxT))}` : ""}`}];
      if (reservas) nums.push({v: esc(reservas.valor),
        r: `reservas, o colchão do Banco Central contra saída de dólar${reservas.referencia ? ` (${esc(reservas.referencia)})` : ""}${idp && tc ? ` · investimento direto 12m ${esc(moedaSinal(idp.valor))} contra conta externa ${esc(moedaSinal(tc.valor))}` : ""}`});
      if (ust != null) nums.push({v: pct(ust),
        r: `juro EUA 10 anos${ustT.referencia ? ` (${esc(ustT.referencia)})` : ""}${posFaixaDe(ustT) ? ` · ${esc(posFaixaDe(ustT))}` : ""}`});
      cards.push({
        pergunta: "E o dólar? O Brasil está bem lá fora?", montador: {objetivo: "retencao", tipo: "pos", rot: "retenção · pós"},
        resposta: `<b>${!temExterno ? "Sem conta externa nesta edição pra julgar o câmbio"
          : cobre && semana != null && semana > 1.5 ? "Conta externa cobre, mas o dólar subiu forte na semana"
          : cobre ? "Sem estresse no câmbio" : "Conta externa pede atenção"}${ustTopo ? ", com juro americano alto" : ""}.</b>`,
        nums,
        consequencia: `${!temExterno ? "Sem investimento direto e conta externa nesta edição, não dá pra dizer se o dólar está coberto ou descoberto." : cobre ? "O investimento direto é dinheiro que entra pra ficar (empresa, planta), não pra sair no primeiro susto: cobrindo o déficit externo, o câmbio não depende de dinheiro apressado — importado e viagem ficam mais baratos." : "Conta externa descoberta deixa o dólar dependente de dinheiro que pode sair rápido: qualquer susto lá fora vira pressão no câmbio e, depois, na inflação."}${ustTopo ? " Do outro lado, juro americano alto compete com o título longo daqui e segura a taxa longa nesse nível." : ""}${difPP != null ? ` A diferença de juro de 10 anos BR–EUA está em ${fmt(difPP)} p.p.${difT.referencia ? ` (${esc(difT.referencia)})` : ""}${posFaixaDe(difT) ? `, ${esc(posFaixaDe(difT))}` : ""} — é o prêmio pra ficar no Brasil.` : ""}`,
        evitar: semana != null && semana < 0
          ? `desfazer proteção em dólar porque ele caiu ${fmt(Math.abs(semana))}% na semana. Proteção se julga pelo gasto ou objetivo em dólar, não pelo movimento de uma semana.`
          : semana != null && semana > 0
          ? `comprar dólar depois da alta de ${fmt(semana)}% na semana, por medo de ficar de fora. Proteção se dimensiona pelo gasto ou objetivo em dólar, não pela semana.`
          : "tratar dólar como aposta de curto prazo: proteção se dimensiona pelo gasto ou objetivo em dólar, não pelo movimento da semana.",
        frase: `${reservas ? `O Brasil tem ${esc(moedaSinal(reservas.valor))} de reservas` : `O dólar oficial está em ${esc(valorTile(ptaxT))}`}${cobre && idpV != null && tcV ? ` e o investimento direto de ${esc(moedaSinal(idp.valor))} em 12 meses cobre ${fmt(idpV / Math.abs(tcV), 1)} vez${idpV / Math.abs(tcV) >= 2 ? "es" : ""} o déficit da conta externa de ${esc(moedaSinal(tc.valor).replace(/^-/, ""))}` : ""} — ${!temExterno ? "sem a conta externa desta edição, não fecho se há pressão de falta de dólar" : cobre ? `o dólar em ${esc(valorTile(ptaxT))} não está sob pressão de falta de dólar` : `mas a conta externa descoberta deixa o dólar em ${esc(valorTile(ptaxT))} mais sensível a saída de dinheiro`}. ${ust != null
          ? `Do outro lado, o juro americano de 10 anos em ${pct(ust)} compete com o título longo daqui: pra ficar no Brasil, o investidor exige taxa longa alta, e é isso que segura o pré e o IPCA+ longo nesse nível.`
          : temExterno && cobre ? "Sem pressão de saída de dólar, o câmbio não é o que está segurando a taxa longa daqui." : "Sem o juro americano nesta edição, não fecho o canal externo da taxa longa."}`,
        gatilho: ust != null ? `o juro EUA de 10 anos ${ustTopo ? "recuar de forma consistente" : "subir de forma consistente"} ou o investimento direto deixar de cobrir o déficit externo` : "o investimento direto deixar de cobrir o déficit externo",
        fonte: "Banco Central · MDIC · ANBIMA × Treasury",
        detalhe: ["Setor externo"],
      });
    }
  }
  return cards;
}

function telaBrasil(d) {
  const cards = respostasCliente(d);
  const corpo = cards.map((c) => `<article class="card resp-card">
    <div class="resp-q">“${esc(c.pergunta)}”</div>
    <p class="resp-resp">${c.resposta}</p>
    <div class="resp-nums">${c.nums.map((n) => `<div class="resp-num">
      <div class="resp-v">${n.vHTML || esc(n.v)}</div><div class="resp-r">${n.r}</div></div>`).join("")}</div>
    <p class="resp-cons"><b>E daí pro cliente:</b> ${esc(suavizarTaxaAlta(c.consequencia, selicDe(d)))}</p>
    ${c.evitar ? `<p class="resp-evitar"><b>Erro a evitar:</b> ${esc(c.evitar)}</p>` : ""}
    <div class="frase-pronta"><div class="frase-rot">Frase pronta pra falar</div>
      <p class="frase-txt">“${esc(suavizarTaxaAlta(c.frase, selicDe(d)))}”</p>
      <div class="resp-acoes"><button type="button" class="btn btn-copiar-frase">Copiar frase</button>${c.montador ? `<button type="button" class="btn btn-montador btn-sec" data-objetivo="${esc(c.montador.objetivo)}" data-tipo="${esc(c.montador.tipo)}">Montar mensagem · ${esc(c.montador.rot)}</button>` : ""}</div></div>
    ${c.gatilho ? `<p class="resp-gatilho"><b>Muda a leitura se:</b> ${esc(c.gatilho)}.</p>` : ""}
    <details class="resp-det"><summary>Ver o detalhe</summary>
      ${tabelasBrasilHTML(d, c.detalhe)}</details>
    <p class="fonte">${esc(c.fonte)}</p></article>`).join("");
  return `<h1>Respostas pro cliente</h1>
    <p class="sub">Resposta curta, mecanismo, erro a evitar e frase pronta — com os números desta edição.</p>
    <section class="resp-grid">${corpo}</section>`;
}
function ligarCopiarFrases() {
  document.querySelectorAll(".btn-copiar-frase").forEach((b) => {
    b.addEventListener("click", async () => {
      const txt = b.closest(".frase-pronta")?.querySelector(".frase-txt")?.textContent || "";
      try { await navigator.clipboard.writeText(txt.replace(/^[“"]|[”"]$/g, ""));
        b.textContent = "Copiada ✓";
      } catch { b.textContent = "Selecione e copie o texto"; }
      setTimeout(() => { b.textContent = "Copiar frase"; }, 2000);
    });
  });
}

/* ---------- O que vender hoje ----------
   Ordem do dia é LEITURA DE CENÁRIO com gatilho, nunca recomendação:
   quem recomenda é o assessor, que conhece o cliente. A ordem sai
   da matriz da edição (favorece > neutro > pede cautela) e, no
   empate, do cenário bruto de 12 meses com hipótese declarada. */
function prateleira(d) {
  const a = d.alocacao || {}, sim = a.simulador || {};
  const matrizDe = (re) => (a.matriz || []).find((m) => re.test(m.classe || "")) || null;
  const leituraDe = (m) => String(m?.leitura || "neutro");
  const pontos = (m) => /favorece/i.test(leituraDe(m)) ? 2
    : /cautela/i.test(leituraDe(m)) ? 0 : 1;
  const selic = sim.selic ?? parseNum(indDe(d, "Meta Selic")?.valor);
  const cdi = sim.cdi_aa ?? null;
  const ipca12 = sim.ipca_12m ?? parseNum(indDe(d, "IPCA 12 meses")?.valor);
  const focusIpca = sim.ipca_focus_proximo_ano ?? null;
  const anoFocus = anoEdicao(d) + 1;
  const tesouros = (a.tesouro_todos && a.tesouro_todos.length) ? a.tesouro_todos : (a.tesouro || []);
  const dataTesouro = a.tesouro_referencia ? ` · taxas de ${a.tesouro_referencia}` : "";
  const itens = [];

  const mPos = matrizDe(/^Pós/);
  const retCdi = (a.retornos || []).find((r) => /^CDI \(/.test(r.ativo || ""));
  const retReal = (a.retornos || []).find((r) => /acima da inflação/.test(r.ativo || ""));
  /* CDI fora da leitura (base defasada) não apaga a classe da
     ordem: entra com a Selic como referência declarada, sem taxa
     de CDI inventada e sem cenário numérico no desempate. */
  if (cdi != null || selic != null) itens.push({
    id: "pos", nome: "Pós-fixado", tipo: "pos", objetivo: "saldo_parado",
    objetivoRot: "saldo parado", leitura: leituraDe(mPos), pontos: pontos(mPos),
    cenario: cdi, taxa: cdi != null ? `CDI ${pct(cdi)} ao ano${(d.auditoria?.bases || []).find((b) => b.nome === "CDI")?.referencia ? ` · ref. ${esc((d.auditoria.bases.find((b) => b.nome === "CDI")).referencia)}` : ""}`
      : `acompanha a Selic de ${pct(selic)} · CDI desta edição fora da leitura, sem taxa inventada`,
    argumento: `Rendimento sem depender de queda de taxa: rende perto da Selic${cdi != null && selic != null ? ` de ${pct(selic)}` : ""} enquanto ela estiver alta${retReal ? ` · ganho real passado de 12 meses ${esc(retReal.retorno_12m)} acima da inflação` : ""}.`,
    evitar: selic != null && selic >= 10
      ? "deixar saldo parado esperando o corte, ou sair do pós alongando prazo e crédito sem objetivo. Com esse rendimento, controlar risco e comportamento vale mais que caçar retorno."
      : "deixar saldo parado esperando um sinal perfeito, ou alongar prazo e crédito sem objetivo.",
    serve: "Saldo parado · captação · dinheiro novo", evidencia: mPos?.evidencia || "",
    objetivos: [["saldo_parado","saldo parado"],["captacao","captação"],["dinheiro_novo","dinheiro novo"]],
    gatilho: (() => { const f = focusLinhas(d, /^Selic/)
        .find((l) => l.ano === anoEdicao(d) + 1);
      const v = f ? parseNum(f.mediana) : null;
      return v != null && selic != null
        ? "o corte vier maior que o projetado no Focus: o CDI cai junto e travar prazo passa a ganhar."
        : "o corte de Selic vier maior que o projetado no Focus: o CDI cai junto e travar prazo passa a ganhar."; })(),
  });

  const mIpca = matrizDe(/IPCA/);
  const reais = tesouros.filter((t) => t.tipo === "real s/ IPCA" && parseNum(t.taxa) != null);
  const alvoAno = anoEdicao(d) + 6;
  const tIpca = reais.slice().sort((x, y) =>
    Math.abs(Number(String(x.vencimento).slice(-4)) - alvoAno)
    - Math.abs(Number(String(y.vencimento).slice(-4)) - alvoAno)
    || (/Juros Semestrais/.test(x.titulo || "") ? 1 : 0)
       - (/Juros Semestrais/.test(y.titulo || "") ? 1 : 0)
    || parseNum(y.taxa) - parseNum(x.taxa))[0] || null;
  const taxaReal = tIpca ? parseNum(tIpca.taxa) : sim.ipca_mais_5a ?? null;
  if (taxaReal != null) itens.push({
    id: "ipca", nome: "IPCA+", tipo: "inflacao", objetivo: "realocacao",
    objetivoRot: "realocação", leitura: leituraDe(mIpca), pontos: pontos(mIpca),
    cenario: sim.ipca_mais_5a != null && focusIpca != null
      ? ((1 + sim.ipca_mais_5a / 100) * (1 + focusIpca / 100) - 1) * 100 : null,
    taxa: `IPCA + ${pct(taxaReal)} ao ano${tIpca ? ` · vencimento ${esc(String(tIpca.vencimento).slice(-4))}${/Juros Semestrais/.test(tIpca.titulo || "") ? " com juros semestrais" : " sem cupom"} (Tesouro${dataTesouro})${(() => { const sem = reais.filter((t) => !/Juros Semestrais/.test(t.titulo || "")).sort((x, y) => parseNum(y.taxa) - parseNum(x.taxa))[0]; return sem && sem !== tIpca ? ` · outro sem cupom ${esc(String(sem.vencimento).slice(-4))}: IPCA + ${pct(parseNum(sem.taxa))}` : ""; })()}` : ` · curva 5 anos${d.curva?.data ? ` de ${esc(d.curva.data)}` : ""}`}`,
    argumento: suavizarTaxaAlta("Protege da inflação e paga ganho real acima dela: taxa que só existe porque o juro está alto; se o ciclo virar e a taxa real fechar, quem travou ganha na marcação e realiza.", selic),
    evitar: "usar prazo longo pra dinheiro de objetivo curto, ou vender no susto quando a taxa real abre e o preço de mercado cai. O ganho real contratado é do prazo; o caminho oscila com a curva.",
    serve: "Realocação · previdência · meta longa", evidencia: mIpca?.evidencia || "",
    objetivos: [["realocacao","realocação"],["previdencia","previdência"]],
    gatilho: (() => { const div12 = parseNum(String(indDe(d, "Dívida bruta")
        ?.referencia_detalhe || "").match(/([+-]?[\d.,]+)\s*p[.,]p[.,]\s*em 12/)?.[1]);
      return div12 != null
        ? `Dívida ${div12 > 0 ? "subindo em 12 meses mantém pressão na taxa real; parando de subir, a taxa real tende a fechar e quem já travou ganha na marcação" : "sem subir em 12 meses tira pressão da taxa real; voltando a subir, a taxa real abre e quem travou perde na marcação"}.`
        : "Dívida voltando a subir em 12 meses abre a taxa real e quem travou perde na marcação."; })(),
  });

  const mPre = matrizDe(/^Prefix/);
  const presTodos = tesouros.filter((t) => /Prefixado/.test(t.titulo || "")
    && !/Juros Semestrais/.test(t.titulo || "") && parseNum(t.taxa) != null
    && Number(String(t.vencimento).slice(-4)) >= anoEdicao(d) + 2);
  const pres = [anoEdicao(d) + 3, anoEdicao(d) + 6].map((alvo) =>
    presTodos.slice().sort((x, y) =>
      Math.abs(Number(String(x.vencimento).slice(-4)) - alvo)
      - Math.abs(Number(String(y.vencimento).slice(-4)) - alvo))[0])
    .filter((t, i, arr) => t && arr.indexOf(t) === i);
  const breakeven = sim.prefixado_5a != null && sim.ipca_mais_5a != null
    ? ((1 + sim.prefixado_5a / 100) / (1 + sim.ipca_mais_5a / 100) - 1) * 100 : null;
  if (pres.length || sim.prefixado_5a != null) itens.push({
    id: "pre", nome: "Prefixado", tipo: "pre", objetivo: "captacao",
    objetivoRot: "captação", leitura: leituraDe(mPre), pontos: pontos(mPre),
    cenario: sim.prefixado_5a ?? null,
    taxa: pres.length
      ? `${pres.map((t) => `${pct(parseNum(t.taxa))} (${esc(String(t.vencimento).slice(-4))})`).join(" · ")} ao ano, sem cupom (Tesouro${dataTesouro})${(() => { const cup = tesouros.filter((t) => /Prefixado com Juros Semestrais/.test(t.titulo || "") && parseNum(t.taxa) != null).sort((x, y) => parseNum(y.taxa) - parseNum(x.taxa))[0]; return cup ? ` · com juros semestrais ${esc(String(cup.vencimento).slice(-4))}: ${pct(parseNum(cup.taxa))}` : ""; })()}`
      : `${pct(sim.prefixado_5a)} ao ano · curva 5 anos${d.curva?.data ? ` de ${esc(d.curva.data)}` : ""}`,
    argumento: suavizarTaxaAlta(`Taxa que só existe porque o juro está alto${breakeven != null ? ": ganha do IPCA+ se a inflação média do prazo ficar abaixo da embutida nos preços (conta no cenário abaixo)" : ""}; entrar agora e realizar quando o ciclo virar.`, selic),
    evitar: "concentrar em prazo muito longo só pela taxa maior, como se fosse sem risco. Se a curva abrir por fiscal ou inflação, quem alongou demais perde primeiro na marcação.",
    serve: "Captação · liquidez vencendo", evidencia: mPre?.evidencia || "",
    objetivos: [["captacao","captação"],["liquidez_vencendo","liquidez vencendo"]],
    gatilho: ipca12 != null && ipca12 > 4.5
      ? "o IPCA 12m voltar pra dentro do teto de 4,50% e a dívida parar de subir em 12 meses — curva fecha e quem travou ganha na marcação."
      : ipca12 != null
      ? "o IPCA 12m seguir dentro do teto e a dívida parar de subir em 12 meses — curva fecha e quem travou ganha na marcação; inflação voltando pra cima do teto faz o contrário."
      : "a inflação e a dívida em 12 meses mudarem de direção: curva fecha ou abre, e quem travou sente na marcação.",
  });

  const mCred = matrizDe(/Crédito/);
  const inadT = indDe(d, "Inadimplência total");
  const inad = parseNum(inadT?.valor);
  itens.push({
    id: "credito", nome: "Crédito privado", tipo: "credito", objetivo: "captacao",
    objetivoRot: "captação", leitura: leituraDe(mCred), pontos: pontos(mCred),
    cenario: null, taxa: "CDI/IPCA + prêmio do emissor · sem taxa de oferta nesta edição",
    argumento: `Prêmio precisa compensar o emissor${inad != null ? ` — inadimplência em ${pct(inad, 1)}${posFaixaDe(inadT) ? `, ${esc(posFaixaDe(inadT))}` : ""}` : ""}.`,
    evitar: "comprar o prêmio sem ler emissor, garantia e prazo — e alongar crédito fraco pelo prêmio. Sem FGC em CRI, CRA e debênture, o prêmio é o preço do risco de não receber.",
    serve: "Captação qualificada, com emissor e garantia lidos", evidencia: mCred?.evidencia || "",
    objetivos: [["captacao","captação"]],
    gatilho: inad != null
      ? `a próxima inadimplência vier abaixo de ${pct(inad, 1)} — sinal de alívio no atraso; prêmio de emissor fraco continua sem compensar.`
      : "a inadimplência recuar da leitura atual.",
  });

  const eq90 = (a.cdi_equivalencia || []).find((e) =>
    /^CDB p\/ empatar LCI\/LCA 90%.*até 180 dias/.test(e.produto || ""));
  if (eq90) itens.push({
    id: "isento", nome: "Isento (LCI/LCA)", tipo: "isento", objetivo: "saldo_parado",
    objetivoRot: "saldo parado", leitura: "comparar líquido", pontos: 1,
    cenario: null, taxa: "Exemplo de comparação: LCI/LCA a 90% do CDI (não é oferta da prateleira)",
    argumento: "Isenta de imposto de renda pra pessoa física: taxa menor na vitrine pode render mais no líquido que CDB maior — a vantagem é maior no prazo curto, quando o imposto do CDB é mais alto.",
    evitar: "comparar só a taxa da vitrine. Isento contra CDB se decide no líquido, no mesmo prazo — e conferindo prazo e liquidez do produto concreto que você tem na mesa.",
    serve: "Saldo parado · retenção", evidencia: "",
    objetivos: [["saldo_parado","saldo parado"],["retencao","retenção"]],
    gatilho: "o prazo alongar: menor o imposto do CDB e menor a vantagem do isento — o CDB que empata, por prazo, está na tabela de equivalência abaixo.",
  });
  return {itens, sim, selic, cdi, ipca12, focusIpca, anoFocus, breakeven,
          retCdi, retReal, dataTesouro,
          ipcaAno: tIpca ? String(tIpca.vencimento).slice(-4) : null};
}

const btnMontador = (item, rotulo) =>
  `<button type="button" class="btn btn-montador" data-objetivo="${esc(item.objetivo)}" data-tipo="${esc(item.tipo)}">${esc(rotulo || `Montar mensagem · ${item.objetivoRot}`)}</button>`;

function telaAlocacao(d) {
  const a = d.alocacao || {};
  const p = prateleira(d);
  /* Ranking único: cada tipo aparece uma vez, na ordem da leitura
     de cenário (favorece > neutro/comparar > pede cautela; empate
     pelo cenário de 12 meses). Sem repetir card + prateleira. */
  const ranking = p.itens.filter((i) => i.id !== "isento").slice()
    .sort((x, y) => y.pontos - x.pontos || (y.cenario ?? -1) - (x.cenario ?? -1));
  const isentoItem = p.itens.find((i) => i.id === "isento") || null;
  const pillClasse = (l) => /favorece/i.test(l) ? "favorece"
    : /cautela/i.test(l) ? "cautela" : "neutro";
  const rankingHTML = `<div class="prat-row prat-head"><div>Tipo</div><div>Taxa da edição</div><div>Por quê · erro a evitar · gatilho</div><div>Ação</div></div>`
    + ranking.map((item, i) => `<div class="prat-row">
    <div class="prat-tipo"><span class="ordem-rank">${i + 1}º na leitura</span>
      <b>${esc(item.nome)}</b>
      <span class="var-pill ${pillClasse(item.leitura)}">${esc(item.leitura)}</span></div>
    <div class="prat-taxa">${item.taxa}</div>
    <div class="prat-arg">${esc(item.argumento)}
      ${item.evitar ? `<div class="resp-evitar"><b>Erro a evitar:</b> ${esc(item.evitar)}</div>` : ""}
      <div class="sem">Serve pra: ${esc(item.serve.toLowerCase())}</div>
      ${item.gatilho ? `<div class="resp-gatilho"><b>Muda a leitura se:</b> ${esc(semBp(glossar(item.gatilho)))}</div>` : ""}</div>
    <div class="prat-btn">${btnMontador(item)}
      ${(item.objetivos || []).filter(([o]) => o !== item.objetivo)
        .map(([o, rot]) => `<button type="button" class="btn btn-montador btn-sec btn-chip" data-objetivo="${esc(o)}" data-tipo="${esc(item.tipo)}">Montar mensagem · ${esc(rot)}</button>`).join("")}</div></div>`).join("");

  const sim = p.sim;
  const cenarioIpca = sim.ipca_mais_5a != null && p.focusIpca != null
    ? ((1 + sim.ipca_mais_5a / 100) * (1 + p.focusIpca / 100) - 1) * 100 : null;
  const liq = (bruto) => bruto == null ? "" : `${fmt(bruto * (1 - 0.175), 1)}% líquido`;
  const liqNota = "líquido de IR em 12 meses (alíquota de 17,5%)";
  const edicaoTxt = d.gerado_em ? `${String(d.gerado_em).slice(8, 10)}/${String(d.gerado_em).slice(5, 7)}/${String(d.gerado_em).slice(0, 4)}` : "";
  const curvaIdade = (() => {
    const m = String(d.curva?.data || "").match(/(\d{2})\/(\d{2})\/(\d{4})/);
    if (!m || !d.gerado_em) return null;
    const ref = Date.UTC(+m[3], +m[2] - 1, +m[1]);
    const ger = Date.parse(d.gerado_em);
    return Number.isFinite(ger) ? Math.round((ger - ref) / 86400000) : null;
  })();
  const taxaRotulo = curvaIdade != null && curvaIdade > 5
    ? `taxas da curva de ${esc(d.curva.data)} (referência antiga, não é taxa de hoje)`
    : `taxas da edição${edicaoTxt ? ` de ${edicaoTxt}` : ""}`;
  /* Cenário não repete a taxa bruta da ordem acima: mostra o
     líquido de 12 meses e a hipótese que o sustenta. */
  const cenarioHTML = [
    p.cdi != null ? {v: liq(p.cdi), r: `pós a 100% do CDI, ${liqNota} · hipótese: Selic parada por 12 meses`}
      : p.selic != null ? {v: liq(p.selic), r: `pós acompanhando a Selic parada, ${liqNota} · referência declarada, CDI fora da leitura nesta edição`} : null,
    sim.prefixado_5a != null ? {v: liq(sim.prefixado_5a), r: `prefixado de 5 anos da curva, ${liqNota} · taxa travada na compra`} : null,
    cenarioIpca != null ? {v: liq(cenarioIpca),
      r: `IPCA+ de 5 anos da curva, ${liqNota} · com Focus de inflação pro ano-calendário de ${p.anoFocus} (não são os próximos 12 meses) — expectativa, não contrato`} : null,
    p.breakeven != null ? {v: pct(p.breakeven), r: "inflação média de 5 anos que empata pré e IPCA+ · acima dela, IPCA+ tende a ganhar"} : null,
  ].filter(Boolean).map((n) => `<div class="resp-num"><div class="resp-v">${esc(n.v)}</div>
    <div class="resp-r">${n.r}</div></div>`).join("");

  /* Crédito e pré já têm o erro a evitar na própria linha; este
     bloco é só o que ficou fora da ordem — comportamento, não
     segunda cópia da cautela. */
  const foraMatriz = Object.fromEntries((a.matriz || [])
    .map((m) => [String(m.classe || "").toLowerCase(), m]));
  const nao = [
    p.selic != null && p.selic >= 10
      ? `<li><b>Bolsa como atalho de retorno mensal</b> — a renda fixa paga rendimento alto sem risco de cota; bolsa entra pelo prazo e pelo lucro das empresas, não pelo mês.</li>` : "",
    p.selic != null && p.selic >= 10
      ? `<li><b>Fundo imobiliário como substituto de renda fixa</b> — a renda mensal isenta compete com esse rendimento; juro alto pressiona a cota, e cota não é título.</li>` : "",
    foraMatriz["dólar e exterior"]
      ? `<li><b>Dólar como aposta</b> — proteção se dimensiona pelo gasto ou objetivo em dólar; comprar depois da alta ou desfazer depois da queda é comportamento, não proteção.</li>` : "",
  ].filter(Boolean).join("");

  const retornosHTML = (a.retornos || []).map((r) => {
    const v = parseNum(r.retorno_12m);
    const ehIpca = /^IPCA/.test(r.ativo || "");
    const nome = String(r.ativo || "").replace(/\s*\(.*\)/, "");
    const refRet = /CDI \(/.test(r.ativo || "") ? indDe(d, "CDI 12 meses")?.referencia
      : ehIpca || /acima da inflação/.test(r.ativo || "") ? indDe(d, "IPCA 12 meses")?.referencia : null;
    return `<div class="ret-item"><div class="resp-v">${v == null
      ? esc(r.retorno_12m) : ehIpca ? dirNeutroHTML(v, r.retorno_12m) : dirHTML(v, r.retorno_12m)}</div>
      <div class="resp-r">${esc(nome)}${ehIpca ? " · régua de comparação" : ""}${r.fonte ? ` · ${esc(String(r.fonte).replace(/\s*\(\^BVSP\)/, ""))}` : ""}${refRet && !/até/.test(r.fonte || "") ? ` · 12m até ${esc(refRet)}` : ""}</div></div>`;
  }).join("");

  const eqHTML = (a.cdi_equivalencia || [])
    .filter((e) => /^CDB p\/ empatar LCI\/LCA 90%/.test(e.produto || ""))
      .map((e) => `<tr><td>${esc((e.produto.match(/\(([^)]+)\)/) || [])[1] || e.produto)}</td>
      <td><b>${esc(e.percentual_cdi)}</b></td><td class="sem">${esc(e.liquido || "")}</td></tr>`).join("");

  const carrego = p.selic != null && p.selic >= 10
    ? `<p class="carrego"><b>Com a Selic em ${pct(p.selic)}, o rendimento já paga</b> — cai mês a mês sem depender de queda de taxa. O desafio é controlar risco e comportamento, não perseguir retorno mês a mês. Cada linha abaixo traz o erro a evitar junto da taxa.</p>`
    : `<p class="carrego"><b>Taxa não é meta mensal.</b> Perseguir retorno mês a mês empurra o cliente pra prazo longo, crédito e bolsa em excesso; cada linha abaixo traz o erro a evitar junto da taxa.</p>`;
  return `<h1>Leitura de cenário pra conversa</h1>
    <p class="sub">Ordem de conversa dos tipos de <b>renda fixa</b> nesta edição — <b>não é recomendação</b>: quem recomenda é você, assessor, que conhece o cliente, o prazo e o risco dele.${(() => { const fora = (a.matriz || []).filter((m) => /Bolsa|Dólar|imobili/i.test(m.classe || "")); return fora.length ? ` Fora da ordem: ${fora.map((m) => `${esc(m.classe.toLowerCase())}: ${esc(m.leitura)}${m.evidencia ? ` (${esc(m.evidencia)})` : ""}`).join(" · ")}.` : ""; })()}</p>
    ${carrego}
    <h2 class="secao-tit">Ordem de conversa · leitura de cenário${d.gerado_em ? ` · edição de ${esc(String(d.gerado_em).slice(8, 10))}/${esc(String(d.gerado_em).slice(5, 7))}` : ""}</h2>
    <div class="card prat">${rankingHTML}
      <p class="nota">Ordem de conversa pela leitura de cenário e pelo risco de cada tipo, não pelo maior retorno do cenário abaixo: o cenário líquido pode ordenar diferente porque mistura taxa travada, rendimento mês a mês e hipótese de inflação. No empate da leitura, desempata o cenário.</p>
      ${isentoItem ? `<div class="prat-row prat-isento">
        <div class="prat-tipo"><span class="ordem-rank">fora da ordem · comparação líquida</span>
          <b>${esc(isentoItem.nome)}</b>
          <span class="var-pill neutro">${esc(isentoItem.leitura)}</span></div>
        <div class="prat-taxa">${isentoItem.taxa}</div>
        <div class="prat-arg">${esc(isentoItem.argumento)}
          ${isentoItem.evitar ? `<div class="resp-evitar"><b>Erro a evitar:</b> ${esc(isentoItem.evitar)}</div>` : ""}
          <div class="sem">Serve pra: ${esc(isentoItem.serve.toLowerCase())}</div>
          <div class="resp-gatilho"><b>Muda a leitura se:</b> ${esc(isentoItem.gatilho)}</div></div>
        <div class="prat-btn">${btnMontador(isentoItem)}</div></div>
      ` : ""}</div>
    ${cenarioHTML ? `<h2 class="secao-tit">${taxaRotulo.charAt(0).toUpperCase() + taxaRotulo.slice(1)} · cenário de 12 meses a partir da edição, hipótese declarada</h2>
    <div class="card"><div class="resp-nums cenario-nums">${cenarioHTML}</div>
      <p class="nota">Conta de 12 meses a partir da edição${edicaoTxt ? ` de ${edicaoTxt}` : ""}, taxa mantida no período, só IR regressivo — sem custódia, taxas nem marcação a mercado. Pré/IPCA+ vendidos antes do prazo saem a preço de mercado: esse líquido não é preço de saída.</p></div>` : ""}
    <section class="grid2">
      ${nao ? `<article class="card nao-card"><h2>Fora da ordem · comportamento a evitar</h2><ul>${nao}</ul></article>` : ""}
      ${retornosHTML ? `<article class="card"><h2>Retorno de 12 meses · pra responder “rendeu quanto?”</h2>
        <div class="ret-grid">${retornosHTML}</div>
        <p class="nota">Passado, não garantia de futuro.${(a.retornos || []).some((r) => /^CDI \(/.test(r.ativo || "")) ? "" : " CDI de 12 meses fora desta edição: sem ele, não compare o retorno com o pós."}</p></article>` : ""}
    </section>
    ${eqHTML ? `<div class="card secao"><h2>Equivalência líquida · CDB pra empatar isento de 90% do CDI</h2>
      <table><tr><th>Prazo</th><th>CDB pra empatar</th><th>Imposto do CDB</th></tr>${eqHTML}</table>
      <p class="nota">LCI/LCA é isenta pra pessoa física; CDB paga imposto sobre o rendimento. CDB ofertado acima desse número, no mesmo prazo, ganha no líquido; abaixo, o isento ganha.</p></div>` : ""}
    <details class="resp-det detalhe-geral"><summary>Ver o detalhe: Tesouro, simulador e perfis</summary>
      ${detalheAlocacaoHTML(d)}</details>`;
}
function ligarBotoesMontador() {
  document.querySelectorAll(".btn-montador").forEach((b) => {
    b.addEventListener("click", () => {
      montador.objetivo = b.dataset.objetivo || montador.objetivo;
      montador.tipo = b.dataset.tipo || "";
      try { sessionStorage.setItem("montador-prefill",
        JSON.stringify({objetivo: montador.objetivo, tipo: montador.tipo})); } catch {}
      MONTADOR_FOCO = true;
      if (location.hash === "#hoje") render();
      else location.hash = "#hoje";
    });
  });
}

/* Vigente recalculado no navegador: JSON velho não finge auditoria
   vigente; ausente/inválida/futura não é vigente. Prazo: 120h. */
function auditoriaVigente(d) {
  const aud = d.auditoria || {};
  const m = String(aud.gerada_em || "").match(/(\d{2})\/(\d{2})\/(\d{4})(?: às (\d{2}):(\d{2}))?/);
  if (!m) return {vigente: false, idadeHoras: null, rotulo: "auditoria indisponível"};
  const quando = Date.UTC(+m[3], +m[2] - 1, +m[1], +(m[4] || 0) + 3, +(m[5] || 0));
  const idadeHoras = (Date.now() - quando) / 3600000;
  if (idadeHoras < -3) return {vigente: false, idadeHoras, rotulo: "auditoria com data no futuro"};
  if (idadeHoras > 120) return {vigente: false, idadeHoras,
    rotulo: `auditoria vencida (há ${Math.floor(idadeHoras / 24)} dias)`};
  return {vigente: true, idadeHoras,
    rotulo: idadeHoras < 24 ? "auditoria em dia (hoje)"
      : `auditoria em dia (há ${Math.floor(idadeHoras / 24)} dia${idadeHoras >= 48 ? "s" : ""})`};
}
function telaDados(d) {
  const aud = d.auditoria || {};
  const refCurta = (r) => { const m = String(r || "").match(/^01\/(\d{2})\/(\d{4})$/);
    return m ? `${m[1]}/${m[2]}` : String(r || ""); };
  /* Grade terminal: atenção/fora no topo, em dia depois. */
  const ordemEstado = {erro: 0, atencao: 1, ok: 2};
  const basesOrdenadas = [...(aud.bases || [])].sort((a, b) =>
    (ordemEstado[a.estado] ?? 3) - (ordemEstado[b.estado] ?? 3));
  const bases = basesOrdenadas.map((b) =>
    `<tr><td>${esc(String(b.nome).replace(/ BCB$/, ""))}</td><td class="estado-${esc(b.estado)}">${esc({ok: "em dia", atencao: "atenção", erro: "fora"}[b.estado] || b.estado)}</td>
     <td>${esc(refCurta(b.referencia))}</td><td class="sem">${esc(b.cadencia || "")}</td>
     <td class="sem">${esc(String(b.usada_em || "").replaceAll("Brasil","Respostas").replaceAll("Alocação","O que vender hoje"))}</td>
     <td class="sem">${esc(String(b.fonte || "").replace(/\s*\(\^[A-Z]+\)/g, "").replace(/ \(SGS\)/, ""))}</td></tr>`).join("");
  const nomeHumano = (x) => ({"overnight": "Lá fora (overnight)", "curva": "Curva de juros",
    "nucleos": "Núcleos de inflação", "setor_externo": "Setor externo",
    "noticias": "Notícias", "agenda": "Agenda de divulgações", "divida_dpf": "Dívida Pública Federal (estoque)"}[x] || String(x || "").replace(/_/g, " "));
  const motivoHumano = (m) => String(m || "")
    .replace(/^atencao:\s*verificar defasagem:\s*(\d+) dias \(referência ([^)]+)\)$/,
      "último dado de $2, há $1 dias — fora da leitura até voltar a ficar em dia; fica visível aqui para conferência")
    .replace(/^atencao:\s*/, "")
    .replace(/^(?:atencao|erro):\s*apenas \d+ linhas; mínimo esperado: \d+.*$/,
      "coleta insuficiente nesta edição — não entra")
    .replace(/^(?:atencao|erro):\s*Cadência não [a-z]+.*$/,
      "ritmo de divulgação não declarado — fora da leitura até voltar a ficar em dia")
    .replace(/^erro:\s*arquivo ausente$/, "sem coleta nesta edição — não entra")
    .replace(/^erro:\s*/, "coleta falhou nesta edição — não entra (")
    .replace(/fora da leitura aprovada/g, "não entra nesta edição")
    .replace(/sem dado na base/g, "sem dado coletado")
    .replace(/^—$/, "sem registro nesta edição");
  /* Base que já está na tabela acima (atenção no topo) não volta
     como card no fim: era a mesma ausência três vezes na tela. */
  const nomesBases = new Set(basesOrdenadas.map((b) => String(b.nome).toLowerCase()));
  const ausencias = (d.ausencias || []).filter((a) => !nomesBases.has(String(a.secao || "").toLowerCase()))
    .filter((a, i, arr) => !(/^[a-z_]+$/.test(a.secao || "") && arr.some((b) => b !== a && String(b.secao || "").toLowerCase().includes(String(a.secao).toLowerCase())))).map((a) => {
    let mot = motivoHumano(a.motivo);
    if (mot.includes("não entra (") && !mot.endsWith(")")) mot += ")";
    return `<tr><td>${esc(nomeHumano(a.secao))}</td><td class="sem txt-cell">${esc(mot)}</td></tr>`;
  }).join("");
  /* Estado real derivado das bases, não de texto gravado que pode
     contradizer a grade (atenção listado como "fora"). */
  const emAtencao = basesOrdenadas.filter((b) => b.estado === "atencao");
  const fora = basesOrdenadas.filter((b) => b.estado === "erro");
  const estadoReal = [
    emAtencao.length ? `Em atenção: ${emAtencao.map((b) => b.nome).join(", ")} — fora da leitura até voltar a ficar em dia.` : "",
    fora.length ? `Fora desta edição: ${fora.map((b) => b.nome).join(", ")} — não sustenta leitura.` : "",
    basesOrdenadas.length && !emAtencao.length && !fora.length ? "Todas as séries auditadas em dia nesta edição." : "",
    !basesOrdenadas.length ? "Auditoria indisponível nesta edição." : "",
  ].filter(Boolean).join(" ");
  const leituraTxt = (d.gerado_em || "").length >= 16 &&
      !(aud.gerada_em || "").includes(`${(d.gerado_em).slice(8, 10)}/${(d.gerado_em).slice(5, 7)}/${(d.gerado_em).slice(0, 4)} às ${(d.gerado_em).slice(11, 16)}`)
    ? `leitura de ${(d.gerado_em).slice(8, 10)}/${(d.gerado_em).slice(5, 7)} às ${(d.gerado_em).slice(11, 16)}` : "";
  const vig = auditoriaVigente(d);
  const audTxt = aud.gerada_em ? `auditoria de ${aud.gerada_em} · ${vig.rotulo}` : vig.rotulo;
  return `<h1>Dados &amp; Fontes</h1>
    <p class="sub">${audTxt ? esc(audTxt.charAt(0).toUpperCase() + audTxt.slice(1)) : "Auditoria indisponível"}${leituraTxt ? " · " + esc(leituraTxt) : ""} · foto da coleta, não é tempo real (mercado de hoje entra parcial onde indicado). Notícias de imprensa pública e fontes oficiais; mercados globais vêm de agregador (Yahoo Finance), não de fonte oficial.</p>
    ${!vig.vigente ? `<p class="nota"><b>${esc(vig.rotulo.charAt(0).toUpperCase() + vig.rotulo.slice(1))}:</b> as bases não sustentam leitura nova até a próxima auditoria.</p>` : ""}
    <div class="card secao dados-card"><h2>${emAtencao.length || fora.length ? "Séries · fora e atenção primeiro" : "Séries auditadas"}</h2>
      <table class="dados-tab">
      <tr><th>Série</th><th>Estado</th><th>Referência</th><th>Ritmo de divulgação</th><th>Onde é usada</th><th>Fonte</th></tr>${bases}</table></div>
    ${(aud.observacoes || []).length ? `<div class="card secao"><h2>O que esta auditoria não cobre</h2>${aud.observacoes.map((o) => `<p class="nota">${esc(String(o)
      .replace(/ Criar a linha própria de cada um é [^.]*\./, "")
      .replace(/Séries fiscais\/externas exibidas no painel atual sem base própria na auditoria \(dívida, primário, balança, IPCA-15\) seguem exibidas com fonte e referência próprias, com o frescor conferido pela cadência mensal no exportador \(defasada sai, atraso é declarado\); criar bases próprias para elas é [^.]*\./,
        "Alguns números fiscais e do setor externo (dívida, resultado do governo, balança comercial e prévia da inflação) ainda não têm uma linha própria nesta auditoria. Eles aparecem sempre com fonte e data, e saem da leitura quando a referência passa de 3 meses (com 3 meses, entram em atenção).")
      .replace(/base aprovada/gi, "base em dia").replace(/cadência/gi, "ritmo de divulgação"))}</p>`).join("")}</div>` : ""}
    ${ausencias ? `<div class="card secao"><h2>${fora.length ? "Fora ou em atenção nesta edição" : "Em atenção nesta edição"}</h2><table>${ausencias}</table></div>` : ""}
    ${metodologiaConsolidadoHTML()}`;
}

/* ---------- arranque ---------- */
let DADOS = null;
function rota() {
  const r = (location.hash || "#hoje").replace("#", "");
  return ["hoje", "brasil", "alocacao", "dados"].includes(r) ? r : "hoje";
}
function render() {
  if (!DADOS) return;
  GAP_CURVA_DATA = DADOS.curva?.serie?.pregao_anterior_data || null;
  SELIC_EDICAO = selicDe(DADOS);
  const r = rota();
  /* Ticker fora de Hoje: lá os big cards já dizem esses números.
     Nas outras abas ele fica como resumo persistente, porque o
     big4 não está na tela. */
  const tickerEl = $("#ticker");
  if (tickerEl) tickerEl.hidden = r === "hoje";
  document.querySelectorAll(".tabs a").forEach((a) =>
    a.classList.toggle("ativa", a.dataset.rota === r));
  document.title = `Observatório Macro — ${{hoje: "Hoje", brasil: "Respostas pro cliente", alocacao: "Leitura de cenário", dados: "Dados & Fontes"}[r]}`;
  if (r === "hoje") aplicarPrefillMontador();
  $("#app").innerHTML = bannerFrescorHTML(DADOS) + (r === "brasil" ? telaBrasil(DADOS)
    : r === "alocacao" ? telaAlocacao(DADOS)
    : r === "dados" ? telaDados(DADOS) : telaHoje(DADOS));
  if (r === "hoje") { ligarMontador(DADOS); ligarSeletoresH(); }
  if (r === "brasil") { ligarCopiarFrases(); ligarBotoesMontador(); }
  if (r === "alocacao") { ligarSimulador(DADOS); ligarBotoesMontador(); }
  window.scrollTo(0, 0);
  if (r === "hoje" && MONTADOR_FOCO) {
    MONTADOR_FOCO = false;
    $("#montador")?.scrollIntoView({block: "start"});
  }
}
async function iniciar() {
  const params = new URLSearchParams(location.search);
  const arquivo = params.get("dados") || "dados.json";
  try {
    const resp = await fetch(arquivo, {cache: "no-store", headers: {"Accept": "application/json"}});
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
    const pp = Object.fromEntries(new Intl.DateTimeFormat("pt-BR",
      {timeZone: "America/Sao_Paulo", weekday: "short", day: "numeric",
       month: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit",
       hourCycle: "h23"}).formatToParts(gerado).map((x) => [x.type, x.value]));
    const dow = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"]
      .findIndex((x) => pp.weekday.startsWith(x));
    $("#meta-data").textContent =
      `${dias[dow < 0 ? gerado.getDay() : dow]}, ${pp.day} ${meses[Number(pp.month) - 1]} ${pp.year} · leitura das ${pp.hour}:${pp.minute} (Brasília)`;
  }
  const aud = DADOS.auditoria || {};
  const metaAud = $("#meta-auditoria");
  const vigMeta = auditoriaVigente(DADOS);
  metaAud.textContent = `● ${aud.ok ?? "—"}/${aud.total ?? "—"} fontes em dia` +
    (aud.atencao ? ` · ${aud.atencao} em atenção` : "") +
    (aud.erros ? ` · ${aud.erros} fora` : "") +
    (!vigMeta.vigente ? ` · ${vigMeta.rotulo}` : "");
  /* Cor = estado real: verde só se tudo em dia e vigente (recalculado). */
  metaAud.className = aud.erros || !vigMeta.vigente ? "estado-erro"
    : aud.atencao ? "estado-atencao" : "ok";
  /* Nome curto que cabe na coluna sem cortar a referência
     (23/12: "Diferença juro BR–EUA … 22/12" truncava com "…"). */
  const TICKER_NOME = {"SELIC": "Selic", "PTAX": "Dólar",
    "IBOVESPA": "Ibovespa", "ANBIMA 10a": "BR 10a",
    "DIF. BR–EUA": "Dif. juro BR–EUA", "UST 10a": "EUA 10a",
    "IBC-Br m/m": "IBC-Br", "VIX": "VIX", "CDI a.a.": "CDI ao ano",
    "WTI": "Petróleo WTI", "S&P 500": "S&P 500"};
  /* Ticker: bp vira p.p. (jargão fora da face) e número velho
     carrega a data — Ibovespa de 17/12 não se vende como de hoje.
     Data vem do JSON novo (referencia) ou dos indicadores/overnight
     da mesma edição; sem data conhecida, sem data inventada. */
  const TICKER_INDICADOR = {"SELIC": "Meta Selic", "IPCA 12m": "IPCA 12 meses",
    "IBC-Br m/m": "IBC-Br mensal", "PTAX": "PTAX venda",
    "IBOVESPA": "Ibovespa", "ANBIMA 10a": "ANBIMA 10a",
    "DIF. BR–EUA": "Diferencial BR–EUA 10a", "UST 10a": "UST 10a",
    "VIX": "VIX", "CDI 12m": "CDI 12 meses"};
  const refTicker = (rot) => {
    const curta = (r) => /^\d{2}\/\d{4}$/.test(String(r)) ? String(r)
      : String(r).slice(0, 5);
    const ind = (DADOS.indicadores || []).find((x) => x.nome === TICKER_INDICADOR[rot]);
    if (ind?.referencia) return curta(ind.referencia);
    const ov = (DADOS.overnight || []).find((x) =>
      x.ativo === rot || (rot === "WTI" && x.ativo === "Petróleo WTI"));
    return ov?.referencia ? curta(ov.referencia) : "";
  };
  const hojeRef = gerado ? `${String(gerado.getDate()).padStart(2, "0")}/${String(gerado.getMonth() + 1).padStart(2, "0")}` : "";
  /* Defesa do ticker (21/12): diário com buraco > 10 dias entre
     anterior e referência não mostra variação — só nível + ref.,
     igual ao tile. JSON novo traz "anterior"; JSON já publicado sem
     ele cai no indicador correspondente da mesma edição (delta
     "sem pregão anterior na base" / anterior declarado no rótulo)
     e na data da curva anterior. Mensal fora: gap é a cadência. */
  const TICKER_DIARIO = new Set(["SELIC", "PTAX", "IBOVESPA", "ANBIMA 10a",
    "DIF. BR–EUA", "UST 10a", "S&P 500", "VIX", "WTI"]);
  const dataUTC = (s) => {
    const m = String(s || "").match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
    return m ? Date.UTC(+m[3], +m[2] - 1, +m[1]) : null;
  };
  const gapTicker = (t) => {
    const ref = dataUTC(t.referencia), ant = dataUTC(t.anterior);
    /* Anterior no mesmo dia da referência não é pregão anterior
       (UST/S&P/VIX em 22/12): sem variação, só nível + data. */
    if (ref != null && ant != null)
      return (ref - ant) / 86400000 > 10 || ant >= ref;
    if (!TICKER_DIARIO.has(t.rotulo)) return false;
    const ind = (DADOS.indicadores || [])
      .find((x) => x.nome === TICKER_INDICADOR[t.rotulo]);
    if (ind && (/sem pregão anterior/.test(ind.delta || "") || gapDeclarado(ind)))
      return true;
    if ((t.rotulo === "ANBIMA 10a" || t.rotulo === "DIF. BR–EUA") &&
        ref != null && dataUTC(GAP_CURVA_DATA) != null)
      return (ref - dataUTC(GAP_CURVA_DATA)) / 86400000 > 10;
    return false;
  };
  /* 13 itens em grade 5x2 cortavam S&P/VIX/WTI (slice cego):
     curadoria de 10 que fecham a grade sem buraco; CDI 12m, IBC-Br
     e diferencial seguem nos tiles/cards e só completam a grade
     se algum dos 10 faltar na edição. */
  const TICKER_ORDEM = ["SELIC", "CDI a.a.", "IPCA 12m", "PTAX",
    "IBOVESPA", "ANBIMA 10a", "UST 10a", "S&P 500", "VIX", "WTI"];
  const tickerPorRotulo = Object.fromEntries(
    (DADOS.ticker || []).map((t) => [t.rotulo, t]));
  const tickerSel = TICKER_ORDEM.map((r) => tickerPorRotulo[r])
    .filter(Boolean);
  for (const t of DADOS.ticker || []) {
    if (tickerSel.length >= 10) break;
    if (!tickerSel.includes(t)) tickerSel.push(t);
  }
  const itens = tickerSel.slice(0, 10).map((t) => {
    const valor = semBp(String(t.valor || ""));
    let dl = gapTicker(t) ? "" : semBp(String(t.delta || "").trim());
    /* Unidade do delta igual à do valor não repete ("9,00 p.p.
       ▼ -0,10", não "▼ -0,10 p.p."): é o que fazia a data cair
       fora da coluna. */
    if (/p\.p\.$/.test(valor)) dl = dl.replace(/\s*p\.p\.$/, "");
    const dm = dl.match(/^([▲▼])\s*(.+)$/);
    const janelaDelta = /^(IPCA 12m|IBC-Br m\/m)$/.test(t.rotulo || "") ? " m/m" : "";
    const deltaTxt = dm ? ` <span class="neutro-txt">${dm[1]} ${dm[1] === "▼" ? "-" : "+"}${esc(dm[2])}${janelaDelta}</span>` : "";
    const ref = t.referencia
      ? (/^\d{2}\/\d{4}$/.test(String(t.referencia)) ? String(t.referencia)
         : /^(IPCA 12m|IBC-Br m\/m)$/.test(t.rotulo || "")
           ? String(t.referencia).slice(3, 5) + "/" + String(t.referencia).slice(8, 10)
           : String(t.referencia).slice(0, 5))
      : refTicker(t.rotulo);
    const ovT = (DADOS.overnight || []).find((x) =>
      x.ativo === t.rotulo || (t.rotulo === "WTI" && x.ativo === "Petróleo WTI"));
    const parcial = t.parcial || ovT?.parcial;
    const refTxt = ref && ref !== hojeRef
      ? ` <span class="ticker-ref">${esc(ref)}${parcial ? " · parcial" : ""}</span>`
      : parcial ? ` <span class="ticker-ref">parcial</span>` : "";
    const flT = ovT?.faixa_longa;
    const tituloT = flT && flT.max > flT.min
      ? ` title="faixa ${esc(flT.rotulo)}: ${fmt(flT.min)}–${fmt(flT.max)}"` : "";
    return `<span class="ticker-item"${tituloT}><span class="ticker-nome">${esc(TICKER_NOME[t.rotulo] || t.rotulo)}</span><b>${esc(valor)}${t.rotulo === "VIX" && !/pts/.test(valor) ? " pts" : ""}</b>${deltaTxt}${refTxt}</span>`;
  }).join("");
  $("#ticker").innerHTML = itens
    ? `<div class="ticker-track">${itens}</div>` : "";
  $("#rodape").textContent =
    "Fontes: Banco Central, IBGE, B3, ANBIMA, Tesouro Nacional, FGV e imprensa pública · " +
    "cada número com sua data de referência · informativo, sem recomendação de investimento.";
  render();
}
window.addEventListener("hashchange", render);
iniciar();
