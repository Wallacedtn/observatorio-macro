"use strict";
/* Observatório Macro — front novo (Caminho B). Sem framework, sem CDN, sem build.
   Um único carregamento de dados.json (ou ?dados=arquivo.json). Campo ausente
   vira ausência declarada na tela, nunca quebra a página. */
const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
const esc = v => String(v == null ? "" : v).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const tem = v => v !== null && v !== undefined && v !== "" && !(Array.isArray(v) && v.length === 0);
const norm = s => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const slug = s => norm(s).replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

/* Aceita número ou texto formatado do exportador ("13,46% a.a."): extrai o
   primeiro número (vírgula decimal BR). Sem número válido, NaN. */
function parseNum(v) {
  if (typeof v === "number") return v;
  if (!tem(v)) return NaN;
  const s = String(v);
  const m = s.match(/-?\d[\d.]*(?:,\d+)?/);
  if (!m) return NaN;
  return Number(m[0].includes(",") ? m[0].replace(/\./g, "").replace(",", ".") : m[0]);
}
function numBR(v, dec) {
  const n = parseNum(v);
  if (!isFinite(n)) return "—";
  return n.toLocaleString("pt-BR", {minimumFractionDigits: dec == null ? 2 : dec, maximumFractionDigits: dec == null ? 2 : dec});
}
function moedaBR(v) {
  const n = parseNum(v);
  return (isFinite(n) ? n : 0).toLocaleString("pt-BR", {style: "currency", currency: "BRL", maximumFractionDigits: 0});
}
/* valor/delta podem vir como string pronta do exportador ou número */
function valorFmt(v, dec) {
  if (!tem(v) || typeof v === "object") return null;
  return typeof v === "number" ? (isFinite(v) ? numBR(v, dec) : null) : String(v);
}
function sinalFmt(v, dec, sufixo) {
  if (!tem(v) || typeof v === "object") return null;
  if (typeof v !== "number") return String(v).replace(/^[▲▼●]\s*/, "");
  if (!isFinite(v)) return null;
  const s = numBR(Math.abs(v), dec == null ? 2 : dec);
  return (v > 0 ? "+" : v < 0 ? "−" : "") + s + (sufixo || "");
}
/* Direção é NEUTRA por desenho (feedback do Wallace): dólar caindo ou curva
   fechando não é "bom" nem "ruim" em abstrato — depende da posição do cliente.
   ▲▼ só dizem para onde foi; o juízo aparece escrito, por posição, na leitura.
   Verde/vermelho ficam só onde há juízo explícito (favorece/pede cautela por
   classe) ou fato de auditoria. */
function direcaoInfo(d, delta) {
  /* ausência declarada ("semana indisponível... ~7 dias") não tem direção:
     sem isto o parse numérico achava o 7 e desenhava ▲ numa ausência. */
  if (/indisponivel|sem observacao|sem divulgacao|fora da leitura/.test(norm(delta)))
    return {cls: "mut", seta: "●"};
  const t = norm(d);
  if (/alta|up|sobe|favor|positiv/.test(t)) return {cls: "dir", seta: "▲"};
  if (/baixa|queda|down|cai|desfavor|negativ|fecha|fechando/.test(t)) return {cls: "dir", seta: "▼"};
  if (/atenc|alerta/.test(t)) return {cls: "warn", seta: "●"};
  /* delta textual pode trazer a própria seta ("▼ 0,78%"): ela manda, porque
     o parse numérico enxergaria só o 0,78 positivo. */
  const ds = String(delta == null ? "" : delta).trim();
  if (/^[▲+]/.test(ds)) return {cls: "dir", seta: "▲"};
  if (/^[▼−-]/.test(ds)) return {cls: "dir", seta: "▼"};
  const n = typeof delta === "number" ? delta : parseNum(delta);
  if (isFinite(n) && n !== 0) return {cls: "dir", seta: n > 0 ? "▲" : "▼"};
  return {cls: "mut", seta: "●"};
}

/* célula "na semana": número com seta neutra; ausência declarada em texto
   miúdo, sem seta nem negrito (não é movimento, é falta de observação). */
function semanaCell(semana) {
  if (/indisponivel|sem observacao/.test(norm(semana)))
    return '<td class="mut"><span class="sub">' + esc(semana) + "</span></td>";
  const ds = direcaoInfo(null, semana);
  return '<td class="' + ds.cls + '"><strong>' + ds.seta + " " +
    esc(sinalFmt(semana) || "—") + "</strong></td>";
}
function badgeLeitura(leitura) {
  const t = norm(leitura);
  if (/favor/.test(t)) return '<span class="badge badge-fav">Favorece</span>';
  if (/cautela|desfavor|evitar/.test(t)) return '<span class="badge badge-cau">Pede cautela</span>';
  if (/atenc/.test(t)) return '<span class="badge badge-ate">Atenção</span>';
  return '<span class="badge badge-neu">' + esc(/neutro/i.test(leitura || "") ? "Neutro" : (leitura || "Neutro")) + "</span>";
}
/* Impacto alto não é notícia ruim: intensidade em âmbar/ciano/cinza, sem vermelho. */
function badgeImpacto(impacto) {
  const t = norm(impacto);
  if (/alto|alta/.test(t)) return '<span class="badge badge-alto">IMPACTO ALTO</span>';
  if (/medio|media/.test(t)) return '<span class="badge badge-medio">IMPACTO MÉDIO</span>';
  if (/baixo|baixa/.test(t)) return '<span class="badge badge-baixo">IMPACTO BAIXO</span>';
  return tem(impacto) ? '<span class="badge badge-neu">' + esc(impacto) + "</span>" : "—";
}
/* guardas de forma: dado antigo/parcial/torto nunca derruba a tela */
const arr = v => Array.isArray(v) ? v.filter(x => x && typeof x === "object") : [];
const obj = v => v && typeof v === "object" && !Array.isArray(v) ? v : {};
const txt = v => tem(v) ? String(v) : "";

/* Termo técnico com explicação: botão "i" tocável (mobile) e focável (teclado).
   O texto vem do campo `explicacao` do exportador; sem ele, cai no glossário
   local abaixo; sem nenhum dos dois, nenhum botão é desenhado. */
const GLOSSARIO = [
  [/juro real/, "Juro real é o que sobra do juro depois da inflação. É ele que diz se a renda fixa está aumentando o poder de compra do cliente ou só acompanhando os preços."],
  [/breakeven|inflacao implicita/, "Breakeven é a inflação que o mercado está precificando nos títulos. Se a inflação realizada ficar acima dele, o título IPCA+ ganha do prefixado; abaixo, o prefixado ganha. Não é previsão: é o preço de hoje."],
  [/curva|prefixad|anbima/, "A curva mostra a taxa que o mercado paga por cada prazo. Quando ela 'fecha' (taxas caem), quem já tem o título ganha na marcação a mercado; quem vai comprar agora trava uma taxa menor. Por isso fechar não é bom nem ruim em si: depende de o cliente já estar posicionado."],
  [/focus/, "O Boletim Focus reúne a mediana das expectativas de economistas de mercado. É opinião coletada, não fato: serve para saber o que já está no preço e para onde o consenso está andando."],
  [/ipca-15|ipca 15/, "IPCA-15 é a prévia da inflação oficial do mês, coletada um pouco antes. Antecipa a direção do IPCA cheio, mas não é o número final."],
  [/ipca|inflacao|nucleo|difusao/, "IPCA é a inflação oficial. O acumulado de 12 meses é a régua do poder de compra e da meta do Banco Central; núcleos e difusão mostram se a inflação está espalhada ou concentrada em poucos itens."],
  [/selic/, "Selic é a taxa básica de juros definida pelo Banco Central. Ela ancora o rendimento da renda fixa pós-fixada (CDI, Tesouro Selic) e o custo do crédito."],
  [/cdi/, "CDI é a taxa que remunera a maior parte da renda fixa pós-fixada (CDB, LCI/LCA, fundos DI). Anda colada na Selic."],
  [/ptax|dolar|cambio/, "PTAX é a taxa de câmbio oficial calculada pelo Banco Central. Dólar caindo ajuda quem tem gasto ou dívida em dólar e quem importa; pesa para quem tem investimento no exterior medido em reais e para exportadores."],
  [/ibovespa|ibov/, "Ibovespa é o principal índice da bolsa brasileira. Um dia de alta ou queda, sozinho, não muda a leitura de alocação: importa o tamanho da parcela de risco na carteira."],
  [/vix/, "VIX mede o medo implícito nas opções do S&P 500. Alto = mercado pagando caro por proteção; costuma acompanhar aversão a risco global."],
  [/ust|treasury|10 anos eua|eua 10/, "É a taxa do título de 10 anos do governo americano, a referência global de juro longo. Quando sobe, tende a pressionar câmbio e juros nos emergentes, Brasil incluído."],
  [/dxy/, "DXY mede a força do dólar contra uma cesta de moedas fortes. Dólar global forte costuma pesar sobre moedas emergentes, inclusive o real."],
  [/brent|petroleo/, "Brent é a referência internacional do preço do petróleo. Afeta inflação (combustíveis), Petrobras e países exportadores."],
  [/pib|ibc/, "PIB mede o tamanho da atividade econômica. IBC-Br é a prévia mensal do Banco Central, útil para sentir o ritmo antes do PIB trimestral do IBGE."],
  [/divida|fiscal|primario/, "Dívida/PIB mostra o tamanho da dívida pública em relação à economia. Trajetória de alta costuma cobrar prêmio nos juros longos: é o elo entre fiscal e a taxa que o cliente trava num título longo."],
  [/inadimplencia|credito/, "Inadimplência é a parcela do crédito em atraso. Alta indica famílias e empresas apertadas, o que pesa sobre consumo, bancos e o humor para risco."],
  [/duration|marcacao/, "Duration mede a sensibilidade do preço de um título à taxa de juros: quanto maior, mais o preço sobe quando a taxa cai — e mais cai quando a taxa sobe. Só vira ganho ou perda de verdade se vender antes do vencimento."],
  [/carrego/, "Carrego é o rendimento que a posição entrega só por passar o tempo, sem depender de o mercado andar a favor. Juro alto = carrego alto na renda fixa."],
  [/diferencial|premio soberano|cds/, "É o prêmio que o Brasil paga acima do juro americano de mesmo prazo. Alarga quando o mercado cobra mais pelo risco Brasil; fecha quando cobra menos."]
];
function explicacaoDe(nome, campo, significado) {
  if (tem(campo)) return String(campo);
  const t = norm(nome);
  for (const par of GLOSSARIO) if (par[0].test(t)) return par[1];
  return tem(significado) ? String(significado) : "";
}
let infoSeq = 0;
function infoBtn(rotulo, texto) {
  if (!tem(texto)) return "";
  const id = "info-" + (++infoSeq);
  return '<span class="info-wrap"><button type="button" class="info-btn" aria-expanded="false" aria-controls="' + id +
    '" aria-label="Explicar: ' + esc(rotulo || "termo") + '">i</button>' +
    '<span class="info-pop" id="' + id + '" role="tooltip" hidden>' + esc(texto) + "</span></span>";
}
function ligarInfos() {
  $$(".info-btn").forEach(btn => btn.addEventListener("click", ev => {
    ev.stopPropagation();
    const pop = document.getElementById(btn.getAttribute("aria-controls"));
    const abrir = pop && pop.hidden;
    $$(".info-pop").forEach(p => { p.hidden = true; });
    $$(".info-btn").forEach(b => b.setAttribute("aria-expanded", "false"));
    if (abrir) { pop.hidden = false; btn.setAttribute("aria-expanded", "true"); }
  }));
}
document.addEventListener("click", e => {
  if (!e.target.closest(".info-wrap")) {
    $$(".info-pop").forEach(p => { p.hidden = true; });
    $$(".info-btn").forEach(b => b.setAttribute("aria-expanded", "false"));
  }
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") {
    $$(".info-pop").forEach(p => { p.hidden = true; });
    $$(".info-btn").forEach(b => b.setAttribute("aria-expanded", "false"));
  }
});
/* estado da base: ok/apta · atenção · erro/suspensa/fora da leitura */
function estadoInfo(estado) {
  const t = norm(estado);
  if (/erro|falha|suspens|fora|bloque/.test(t)) return {ordem: 0, cls: "badge-cau", rotulo: "FORA DA LEITURA", linha: "base-erro"};
  if (/atenc|defasad|aguard|parcial/.test(t)) return {ordem: 1, cls: "badge-ate", rotulo: "ATENÇÃO", linha: "base-suspensa"};
  return {ordem: 2, cls: "badge-fav", rotulo: "APTA", linha: ""};
}
function ausenciaBloco(titulo, detalhe) {
  return '<div class="ausencia-bloco"><strong>Fora da leitura aprovada.</strong> ' +
    esc(titulo) + (detalhe ? " " + esc(detalhe) : "") + "</div>";
}
function painel(cls, kicker, titulo, nota, corpo, id) {
  return '<section class="panel ' + cls + '"' + (id ? ' id="' + esc(id) + '"' : "") + ">" +
    '<div class="ph"><h2>' + (kicker ? '<span class="kicker">' + esc(kicker) + "</span>" : "") + esc(titulo) + "</h2>" +
    (nota ? '<span class="ph-nota">' + nota + "</span>" : "") + "</div>" + corpo + "</section>";
}
const DIAS = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
function dataBR(iso) {
  const d = new Date(iso);
  if (isNaN(d)) return String(iso || "—");
  const p = {};
  new Intl.DateTimeFormat("pt-BR", {timeZone: "America/Sao_Paulo", weekday: "short",
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false})
    .formatToParts(d).forEach(x => { p[x.type] = x.value; });
  return String(p.weekday || "").replace(".", "") + ", " + p.day + " " +
    String(p.month || "").replace(".", "") + " " + p.year + " · " + p.hour + "h" + p.minute;
}
function rotuloDataAgenda(iso, geradoEm) {
  let d = new Date(String(iso) + "T12:00:00");
  const br = String(iso || "").match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  if (br) d = new Date(Number(br[3]), Number(br[2]) - 1, Number(br[1]), 12);
  if (isNaN(d)) return String(iso || "—");
  const base = DIAS[d.getDay()] + " " + String(d.getDate()).padStart(2, "0") + "/" + String(d.getMonth() + 1).padStart(2, "0");
  const gm = String(geradoEm || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!gm) return base;
  const g = new Date(Number(gm[1]), Number(gm[2]) - 1, Number(gm[3]), 12);
  const diff = Math.round((d - g) / 86400000);
  if (diff === 0) return base + " · hoje";
  if (diff === 1) return base + " · amanhã";
  return base;
}

/* ---------------- estado global ---------------- */
let DADOS = null;
let ancoraPendente = null;
const ROTAS = {hoje: "Hoje", brasil: "Brasil", alocacao: "Alocação", dados: "Dados & Fontes"};

function rotaAtual() {
  const h = norm(location.hash.replace(/^#\/?/, ""));
  return ROTAS[h] ? h : "hoje";
}

async function carregar() {
  const params = new URLSearchParams(location.search);
  const arquivo = params.get("dados") || "dados.json";
  try {
    const r = await fetch(arquivo, {headers: {"Accept": "application/json"}});
    if (!r.ok) throw new Error("HTTP " + r.status);
    const bruto = await r.json();
    DADOS = bruto && typeof bruto === "object" && !Array.isArray(bruto) ? bruto : {};
  } catch (e) {
    $("#app").innerHTML = '<section class="panel c12"><div class="ph"><h2><span class="kicker">Leitura indisponível</span>Não foi possível carregar ' +
      esc(arquivo) + '</h2></div><p>Sem o arquivo de dados, nenhuma tela é exibida com número inventado. ' +
      'Verifique se o exportador gerou <strong>' + esc(arquivo) + '</strong> nesta pasta e recarregue. ' +
      'Para ver o front com dados de exemplo: <a href="?dados=dados.exemplo.json">abrir com dados.exemplo.json</a>.</p>' +
      '<p class="nota">Erro: ' + esc(e.message) + "</p></section>";
    $("#topbar-auditoria").textContent = "sem leitura";
    $("#topbar-auditoria").className = "audit-pill audit-erro";
    return;
  }
  montarTopo();
  montarBusca();
  renderizar();
}

function montarTopo() {
  const d = DADOS;
  $("#topbar-data").textContent = tem(d.gerado_em) ? dataBR(d.gerado_em) : "sem data de geração";
  const a = obj(d.auditoria);
  const pill = $("#topbar-auditoria");
  if (tem(a.total)) {
    const erros = Number(a.erros || 0), atencao = Number(a.atencao || 0);
    pill.textContent = "auditoria " + (a.ok != null ? a.ok : "?") + "/" + a.total +
      (erros ? " · " + erros + " fora" : atencao ? " · " + atencao + " atenção" : " · aptas");
    pill.className = "audit-pill " + (erros ? "audit-erro" : atencao ? "audit-atencao" : "audit-ok");
  } else {
    pill.textContent = "auditoria não informada";
    pill.className = "audit-pill audit-atencao";
  }
  /* ticker rolante: trilha duplicada para o loop ser contínuo; pausa no
     hover/foco e fica parado (rolável na mão) com prefers-reduced-motion.
     Direção neutra: ▲▼ sem verde/vermelho. */
  const itens = (arr(d.ticker).length ? arr(d.ticker) :
    arr(d.mudou).length ? arr(d.mudou) :
    arr(d.indicadores).filter(i => tem(i.valor)).slice(0, 9)
      .map(i => ({rotulo: i.nome, valor: i.valor, delta: i.delta_rotulo || i.delta, referencia: i.referencia})));
  const tick = (i, copia) => {
    const di = direcaoInfo(i.direcao, i.delta);
    return '<span class="tick"' + (copia ? ' aria-hidden="true"' : "") + ">" + esc(i.rotulo || i.nome || "") +
      "<b>" + esc(valorFmt(i.valor) || "—") + "</b>" +
      (tem(i.delta) ? '<span class="' + di.cls + '">' + di.seta + " " + esc(sinalFmt(i.delta)) + "</span>" : "") +
      (tem(i.semana) && /^[+\-−]/.test(String(i.semana).trim()) ? ' <span class="tick-semana">semana ' + esc(sinalFmt(i.semana)) + "</span>" : "") +
      (tem(i.referencia) ? " <small>" + esc(i.referencia) + "</small>" : "") + "</span>";
  };
  $("#ticker").innerHTML = itens.length
    ? '<div class="ticker-track" style="animation-duration:' + Math.max(24, itens.length * 7) + 's">' +
      itens.map(i => tick(i, false)).join("") + itens.map(i => tick(i, true)).join("") + "</div>"
    : '<span class="tick">Sem números de fechamento nesta leitura.</span>';
  $("#footer-meta").textContent = "Leitura gerada em " + (tem(d.gerado_em) ? dataBR(d.gerado_em) : "data não informada") +
    " · auditoria " + (tem(a.total) ? (a.ok + "/" + a.total + " bases aptas") : "não informada") +
    " · Observatório Macro — snapshot datado, sem tempo real.";
}

/* ---------------- busca / comando ---------------- */
function indiceBusca() {
  const d = DADOS, idx = [];
  arr(d.indicadores).forEach(i => idx.push({titulo: i.nome, tipo: "Indicador · " + (i.grupo || "Hoje"), rota: "hoje", ancora: "ind-" + slug(i.nome)}));
  arr(d.agenda).forEach(e => idx.push({titulo: e.evento, tipo: "Agenda", rota: "hoje", ancora: "agenda"}));
  arr(obj(d.brasil).secoes).forEach(s => {
    idx.push({titulo: s.titulo, tipo: "Brasil · seção", rota: "brasil", ancora: "br-" + slug(s.titulo)});
    arr(s.linhas).forEach(l => idx.push({titulo: l.rotulo, tipo: "Brasil · " + s.titulo, rota: "brasil", ancora: "br-" + slug(s.titulo)}));
  });
  arr(obj(d.alocacao).matriz).forEach(m => idx.push({titulo: m.classe, tipo: "Alocação · matriz", rota: "alocacao", ancora: "matriz"}));
  arr(obj(d.alocacao).tesouro).forEach(t => idx.push({titulo: t.titulo, tipo: "Alocação · Tesouro", rota: "alocacao", ancora: "tesouro"}));
  idx.push({titulo: "Simulador de renda fixa", tipo: "Alocação", rota: "alocacao", ancora: "simulador"});
  arr(d.noticias).forEach(n => idx.push({titulo: n.titulo, tipo: "Hoje · notícia", rota: "hoje", ancora: "noticias"}));
  idx.push({titulo: "O que aconteceu", tipo: "Hoje · passo 1", rota: "hoje", ancora: "passo-1"});
  idx.push({titulo: "O que significa (veredito)", tipo: "Hoje · passo 2", rota: "hoje", ancora: "veredito"});
  idx.push({titulo: "Impacto por posição", tipo: "Hoje · passo 3", rota: "hoje", ancora: "impacto-posicoes"});
  idx.push({titulo: "Conversa pronta para o cliente", tipo: "Hoje", rota: "hoje", ancora: "conversa"});
  idx.push({titulo: "Curva de juros e breakeven", tipo: "Hoje", rota: "hoje", ancora: "curva"});
  idx.push({titulo: "Overnight global", tipo: "Hoje", rota: "hoje", ancora: "overnight"});
  arr(obj(d.auditoria).bases).forEach(b => idx.push({titulo: b.nome, tipo: "Dados & Fontes · base", rota: "dados", ancora: "bases"}));
  return idx;
}
function montarBusca() {
  const input = $("#busca"), lista = $("#busca-resultados");
  const idx = indiceBusca();
  let resultados = [], selecionado = -1;
  function fechar() { lista.hidden = true; input.setAttribute("aria-expanded", "false"); selecionado = -1; }
  function abrir() {
    const q = norm(input.value.trim());
    if (q.length < 2) { fechar(); return; }
    resultados = idx.filter(i => norm(i.titulo + " " + i.tipo).includes(q)).slice(0, 8);
    lista.innerHTML = resultados.length
      ? resultados.map((r, i) => '<li role="option" id="busca-op-' + i + '" aria-selected="' + (i === selecionado) + '" data-i="' + i + '">' +
          "<span>" + esc(r.titulo) + '</span><span class="sr-tipo">' + esc(r.tipo) + "</span></li>").join("")
      : '<li class="sr-vazio">Nada encontrado para “' + esc(input.value.trim()) + '”.</li>';
    lista.hidden = false;
    input.setAttribute("aria-expanded", "true");
  }
  function ir(r) {
    if (!r) return;
    fechar(); input.value = ""; input.blur();
    ancoraPendente = r.ancora;
    if (rotaAtual() === r.rota) { focarAncora(); }
    else location.hash = "#" + r.rota;
  }
  input.addEventListener("input", () => { selecionado = -1; abrir(); });
  input.addEventListener("keydown", e => {
    if (e.key === "Escape") { fechar(); input.blur(); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!resultados.length) return;
      selecionado = (selecionado + (e.key === "ArrowDown" ? 1 : -1) + resultados.length) % resultados.length;
      abrir();
      const el = $("#busca-op-" + selecionado);
      if (el) el.scrollIntoView({block: "nearest"});
    } else if (e.key === "Enter") { e.preventDefault(); ir(resultados[selecionado >= 0 ? selecionado : 0]); }
  });
  lista.addEventListener("mousedown", e => {
    const li = e.target.closest("li[data-i]");
    if (li) { e.preventDefault(); ir(resultados[Number(li.dataset.i)]); }
  });
  document.addEventListener("click", e => { if (!e.target.closest(".search")) fechar(); });
  document.addEventListener("keydown", e => {
    if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) {
      e.preventDefault(); input.focus(); input.select();
    }
  });
}
function focarAncora() {
  if (!ancoraPendente) return;
  const el = document.getElementById(ancoraPendente);
  ancoraPendente = null;
  if (!el) return;
  el.scrollIntoView({behavior: "smooth", block: "start"});
  el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
}

/* ---------------- tela HOJE ----------------
   Narrativa única, na ordem da conversa com o cliente:
   1 o que aconteceu → 2 o que significa → 3 impacto por posição →
   4 o que vem aí → 5 grade interpretada → 6 curva/Focus → 7 overnight.
   Campos novos do exportador são aditivos: presentes, são renderizados;
   ausentes, a tela degrada para o conteúdo antigo sem quebrar. */
function secaoNarrativa(num, titulo, descricao) {
  return '<div class="narrativa" id="passo-' + num + '"><span class="narrativa-num" aria-hidden="true">' + num + "</span>" +
    "<div><h2>" + esc(titulo) + "</h2><p>" + esc(descricao) + "</p></div></div>";
}

function telaHoje(d) {
  d = obj(d);
  const v = obj(d.veredito);
  let h = "";

  /* ===== 1 · O QUE ACONTECEU: notícia com resumo + fechamento dia/semana ===== */
  h += secaoNarrativa(1, "O que aconteceu",
    "A notícia e o fechamento, com resumo e leitura — manchete sozinha não entra.");
  const noticias = arr(d.noticias).slice(0, 5);
  const mudou = arr(d.mudou);
  if (noticias.length) {
    h += painel(mudou.length ? "c7" : "c12", "Notícias que mexem com a carteira", "O fato, resumido",
      noticias.length + (noticias.length === 1 ? " notícia" : " notícias"),
      '<ul class="noticias">' + noticias.map(n => {
        const impactos = arr(n.impacto_posicoes).filter(x => tem(x.posicao) || tem(x.leitura));
        const rel = txt(n.relevancia);
        return "<li>" + '<p class="n-meta">' +
          (tem(n.tema) ? '<span class="n-tema">' + esc(n.tema) + "</span>" : "") +
          (rel && rel.length <= 14 ? badgeImpacto(rel) : "") +
          "<span>" + esc([n.fonte, n.data].filter(tem).join(" · ")) + "</span></p>" +
          '<p class="n-titulo">' + (tem(n.url) && /^https?:\/\//.test(String(n.url))
            ? '<a href="' + esc(n.url) + '" target="_blank" rel="noopener noreferrer">' + esc(n.titulo || "Sem título") + "</a>"
            : esc(n.titulo || "Sem título")) + "</p>" +
          (tem(n.resumo) ? '<p class="n-resumo">' + esc(n.resumo) + "</p>"
            : '<p class="n-resumo n-sem-resumo">Resumo ainda não publicado nesta leitura — abra a fonte antes de citar ao cliente.</p>') +
          (rel && rel.length > 14 ? '<p class="n-relevancia"><strong>Por que importa:</strong> ' + esc(rel) + "</p>"
            : tem(n.por_que_importa) ? '<p class="n-relevancia"><strong>Por que importa:</strong> ' + esc(n.por_que_importa) + "</p>" : "") +
          (impactos.length
            ? '<ul class="n-impactos">' + impactos.map(x =>
                "<li><strong>" + esc(x.posicao || "Posição") + ":</strong> " + esc(x.leitura || "") + "</li>").join("") + "</ul>"
            : "") +
          "</li>";
      }).join("") + "</ul>",
      "noticias");
  }
  if (mudou.length) {
    const temSemana = mudou.some(m => tem(m.semana));
    h += painel(noticias.length ? "c5" : "c12", "Fechamento", "Como fechou: dia e semana",
      mudou.some(m => tem(m.referencia)) ? "referência em cada linha" : "",
      '<div class="tbl-wrap"><table><thead><tr><th>Ativo / taxa</th><th>Valor</th><th>No dia</th>' +
        (temSemana ? "<th>Na semana</th>" : "") + "</tr></thead><tbody>" +
        mudou.map(m => {
          const di = direcaoInfo(m.direcao, m.delta);
          const ds = direcaoInfo(null, m.semana);
          return "<tr><td>" + esc(m.rotulo || "—") + infoBtn(m.rotulo, explicacaoDe(m.rotulo, m.explicacao)) +
            (tem(m.leitura) ? '<span class="sub sub-leitura">' + esc(m.leitura) + "</span>" : "") +
            (tem(m.referencia) ? '<span class="sub">' + esc([m.unidade, m.referencia].filter(tem).join(" · ")) + "</span>" : "") +
            "</td><td><strong>" + esc(valorFmt(m.valor) || "—") + "</strong></td>" +
            '<td class="' + di.cls + '"><strong>' + di.seta + " " + esc(sinalFmt(m.delta) || "—") + "</strong></td>" +
            (temSemana ? semanaCell(m.semana) : "") +
            "</tr>";
        }).join("") + "</tbody></table></div>" +
        '<p class="nota">▲▼ mostram só a direção, sem juízo: dólar caindo ou curva fechando é bom ou ruim conforme a posição do cliente — a leitura por posição está no passo 3.</p>',
      "mudou");
  }
  if (!noticias.length && !mudou.length) {
    h += '<section class="panel c12" id="noticias">' +
      ausenciaBloco("Notícias e fechamento fora da leitura aprovada.", "Sem fato datado, a tela não inventa o que aconteceu.") + "</section>";
  }

  /* ===== 2 · O QUE SIGNIFICA: veredito em linguagem simples ===== */
  h += secaoNarrativa(2, "O que significa",
    "A tradução do dia em uma frase, antes de qualquer número técnico.");
  const tituloSimples = txt(v.titulo_simples) || txt(v.titulo) || txt(v.regime);
  const resumo = txt(v.resumo) || txt(v.leitura);
  if (tituloSimples || resumo) {
    h += '<section class="panel c12 veredito" id="veredito">' +
      '<div class="veredito-top">' +
        "<div>" + '<span class="kicker">Veredito do dia</span>' +
          '<p class="regime">' + esc(tituloSimples || "Leitura do dia") + "</p>" +
          (tem(v.regime) && norm(v.regime) !== norm(tituloSimples)
            ? '<p class="regime-tecnico">Regime técnico: ' + esc(v.regime) +
              infoBtn("regime", explicacaoDe("regime carrego", v.regime_explicacao)) + "</p>" : "") +
        "</div>" +
        '<div class="veredito-campo veredito-risco"><label>Risco prioritário</label><p>' +
          esc(v.risco_prioritario || "Não informado nesta leitura.") + "</p></div>" +
        '<div class="veredito-campo veredito-num"><label>Juro real esperado' +
          infoBtn("juro real ex-ante", explicacaoDe("juro real ex-ante", v.juro_real_explicacao, v.juro_real_detalhe)) +
          "</label><b>" + esc(valorFmt(v.juro_real_ex_ante) || "—") + "</b>" +
          "<small>o que a renda fixa paga acima da inflação esperada</small></div>" +
      "</div>" +
      (resumo ? '<p class="leitura">' + esc(resumo) + "</p>" : "") +
      (tem(v.resumo) && tem(v.leitura) && norm(v.resumo) !== norm(v.leitura)
        ? '<details class="detalhe-tecnico"><summary>Leitura técnica (números e limiares da regra)</summary><p>' +
          esc(v.leitura) + "</p></details>" : "") +
      (arr(v.regua_juro_real).length
        ? '<details class="detalhe-tecnico"><summary>Régua do juro real — como cada número é calculado</summary>' +
          '<div class="tbl-wrap"><table><thead><tr><th>Régua</th><th>Valor</th><th>Como é calculado</th></tr></thead><tbody>' +
          arr(v.regua_juro_real).map(r => "<tr><td>" + esc(r.rotulo) + "</td><td><strong>" + esc(valorFmt(r.valor) || "—") +
            '</strong></td><td class="mut" style="text-align:left">' + esc(r.regua || r.detalhe || "") + "</td></tr>").join("") +
          "</tbody></table></div></details>" : "") +
      (arr(v.riscos).length
        ? '<details class="detalhe-tecnico"><summary>Riscos monitorados (' + arr(v.riscos).length + ")</summary>" +
          '<div class="tbl-wrap"><table><thead><tr><th>Risco</th><th>Nível</th><th>Evidência</th></tr></thead><tbody>' +
          arr(v.riscos).map(r => "<tr><td>" + esc(r.titulo || "—") + "</td><td>" + esc(r.nivel || "—") +
            '</td><td class="mut" style="text-align:left">' + esc(r.evidencia || "") + "</td></tr>").join("") +
          "</tbody></table></div></details>" : "") +
      '<p class="nota"><span class="selo">SNAPSHOT DATADO · SEM TEMPO REAL</span> &nbsp;Leitura gerada em ' +
        esc(tem(d.gerado_em) ? dataBR(d.gerado_em) : "data não informada") +
        ". Expectativa é rotulada como expectativa em toda a tela.</p></section>";
  } else {
    h += '<section class="panel c12" id="veredito">' +
      ausenciaBloco("Veredito do dia ausente nesta leitura.", "Sem a tradução do dia, a leitura não é publicada pela metade.") + "</section>";
  }

  /* ===== 3 · IMPACTO POR POSIÇÃO + conversa pronta ===== */
  h += secaoNarrativa(3, "Impacto por posição",
    "O mesmo fato pesa diferente conforme o que o cliente já tem — e o texto pronto para enviar.");
  const classes = arr(v.significado_classes).filter(c => tem(c.classe) || tem(c.leitura));
  const matriz = arr(obj(d.alocacao).matriz);
  if (classes.length) {
    h += painel("c12", "Por classe de ativo", "Quem ganha, quem sente, quem espera", "",
      '<div class="classes-grid">' + classes.map(c =>
        '<article class="classe-card"><h3>' + esc(c.classe || "Classe") + "</h3>" +
        (tem(c.leitura) ? "<p>" + esc(c.leitura) + "</p>" : "") + "</article>").join("") + "</div>",
      "impacto-posicoes");
  } else if (matriz.length) {
    h += painel("c12", "Por classe de ativo", "Quem ganha, quem sente, quem espera",
      "matriz completa na aba Alocação",
      '<div class="classes-grid">' + matriz.map(m =>
        '<article class="classe-card"><h3>' + esc(m.classe || "Classe") + "</h3>" +
        "<p>" + badgeLeitura(m.leitura) + "</p>" +
        (tem(m.evidencia) ? "<p>" + esc(m.evidencia) + "</p>" : "") +
        (tem(m.gatilho) ? '<p class="classe-gatilho">Muda se: ' + esc(m.gatilho) + "</p>" : "") +
        "</article>").join("") + "</div>",
      "impacto-posicoes");
  }
  h += conversaPainel(d.conversa, "c12");

  /* ===== 4 · O QUE VEM AÍ: agenda com o porquê ===== */
  h += secaoNarrativa(4, "O que vem aí",
    "Os próximos dados que podem mexer com a leitura — e por que cada um importa.");
  const agenda = arr(d.agenda);
  const linhaAgenda = e =>
    "<tr><td>" + esc(rotuloDataAgenda(e.data, d.gerado_em)) +
      (tem(e.hora) && e.hora !== "—" ? '<span class="sub">' + esc(e.hora) + " (Brasília)</span>" : "") + "</td>" +
    '<td style="text-align:left">' + esc(e.evento || "—") +
      (tem(e.porque) ? '<span class="sub sub-leitura"><strong>Por que importa:</strong> ' + esc(e.porque) + "</span>" : "") +
      '<span class="sub">' + esc([e.regiao, e.fonte].filter(tem).join(" · ")) + "</span></td>" +
    "<td>" + badgeImpacto(e.impacto) + "</td>" +
    "<td>" + esc(valorFmt(e.anterior) || "—") +
      (tem(e.anterior) && e.anterior !== "—" ? '<span class="sub">anterior (observado)</span>' : "") + "</td>" +
    "<td>" + esc(valorFmt(e.expectativa) || "—") +
      (tem(e.expectativa) && e.expectativa !== "—" ? '<span class="sub">expectativa, não fato</span>' : "") + "</td></tr>";
  h += painel("c12", "Agenda com hora", "O que sai, quando — e por que importa",
    agenda.length ? agenda.length + " eventos" : "",
    agenda.length
      ? '<div class="tbl-wrap"><table class="tbl-larga"><thead><tr><th>Quando</th><th style="text-align:left">Evento</th><th>Impacto</th><th>Anterior</th><th>Expectativa</th></tr></thead><tbody>' +
        agenda.slice(0, 6).map(linhaAgenda).join("") + "</tbody></table></div>" +
        (agenda.length > 6
          ? '<div id="agenda-completa" hidden><div class="tbl-wrap"><table class="tbl-larga"><tbody>' +
            agenda.slice(6).map(linhaAgenda).join("") + "</tbody></table></div></div>" +
            '<button class="btn expandir" id="btn-agenda" aria-expanded="false">Ver agenda completa (' + agenda.length + " eventos)</button>"
          : "") +
        '<p class="nota">Horário de Brasília. Impacto alto não é notícia ruim: é o tamanho do estrago ou do alívio que o dado pode causar nos preços. Sem consenso comparável, a expectativa fica vazia — nada é inventado.</p>'
      : ausenciaBloco("Agenda fora da leitura aprovada."),
    "agenda");

  /* ===== 5 · GRADE COM INTERPRETAÇÃO ===== */
  h += secaoNarrativa(5, "A grade, interpretada",
    "Cada número com o que mudou, o contexto e a próxima divulgação. Toque no “i” para a explicação do termo.");
  const inds = arr(d.indicadores);
  if (inds.length) {
    const grupos = [];
    inds.forEach(i => {
      let g = grupos.find(x => x.nome === (i.grupo || "Indicadores"));
      if (!g) { g = {nome: i.grupo || "Indicadores", itens: []}; grupos.push(g); }
      g.itens.push(i);
    });
    grupos.forEach(g => {
      h += '<h3 class="grupo-titulo" id="grade-' + slug(g.nome) + '">' + esc(g.nome) + "</h3>" + '<div class="tiles">' +
        g.itens.map(i => {
          const nome = txt(i.nome) || "Indicador";
          const info = infoBtn(nome, explicacaoDe(nome, i.explicacao, tem(i.contexto) ? "" : i.significado));
          if (!tem(i.valor) || String(i.valor).trim() === "—" || String(i.valor).trim() === "-") {
            return '<article class="tile tile-ausente" id="ind-' + slug(nome) + '"><label>' + esc(nome) + info + "</label>" +
              "<b>Fora da leitura aprovada</b>" +
              (tem(i.leitura) ? '<p class="tile-leitura">' + esc(i.leitura) + "</p>" : "") +
              (tem(i.significado) ? '<p class="tile-sig">' + esc(i.significado) + "</p>" : "") +
              (tem(i.proxima) ? '<p class="tile-proxima">Próxima divulgação: ' + esc(i.proxima) + "</p>" : "") +
              '<p class="tile-fonte">ausência declarada · sem estimativa</p></article>';
          }
          const delta = tem(i.delta_rotulo) ? i.delta_rotulo : i.delta;
          const di = direcaoInfo(i.direcao, delta);
          return '<article class="tile" id="ind-' + slug(nome) + '"><label>' + esc(nome) + info + "</label>" +
            "<b>" + esc(valorFmt(i.valor)) + "</b>" +
            (tem(delta) ? '<span class="tile-delta ' + di.cls + '">' + di.seta + " " + esc(sinalFmt(delta)) + "</span>" : "") +
            (tem(i.leitura) ? '<p class="tile-leitura">' + esc(i.leitura) + "</p>" : "") +
            (tem(i.contexto) ? '<p class="tile-sig">' + esc(i.contexto) + "</p>"
              : tem(i.significado) ? '<p class="tile-sig">' + esc(i.significado) + "</p>" : "") +
            (tem(i.proxima) ? '<p class="tile-proxima">Próxima divulgação: ' + esc(i.proxima) + "</p>" : "") +
            '<p class="tile-fonte">' + esc([i.fonte, i.referencia].filter(tem).join(" · ") || "fonte não informada") + "</p></article>";
        }).join("") + "</div>";
    });
  } else {
    h += '<section class="panel c12" id="grade">' + ausenciaBloco("Grade de indicadores fora da leitura aprovada.") + "</section>";
  }

  /* ===== 6 · CURVA E FOCUS EXPLICADOS ===== */
  h += secaoNarrativa(6, "Curva e Focus, explicados",
    "O preço do juro por prazo e o que o mercado espera — com a leitura, não só o gráfico.");
  const curva = obj(d.curva), focus = obj(d.focus);
  h += painel("c7", "Curva de juros", "Quanto o mercado paga por cada prazo" ,
    tem(curva.data) ? esc(curva.data) : "",
    '<p class="painel-leitura">' + esc(txt(curva.explicacao) ||
      "A curva mostra a taxa de cada prazo. Quando ela fecha (taxas caem), quem já tem título prefixado ou IPCA+ ganha na marcação a mercado; quem vai comprar agora trava uma taxa menor. Quando abre, é o contrário. Por isso a direção vem sem cor de juízo: o efeito depende da posição do cliente.") + "</p>" +
    curvaSVG(curva) +
    '<p class="nota">Breakeven' + infoBtn("breakeven", explicacaoDe("breakeven")) +
    " é a inflação implícita nos preços: acima dela, o IPCA+ ganha do prefixado; abaixo, o contrário. Não é previsão de inflação.</p>",
    "curva");
  h += painel("c5", "Expectativa, não fato", "Boletim Focus: o que o mercado espera",
    tem(focus.boletim) ? "boletim " + esc(focus.boletim) : "",
    '<p class="painel-leitura">' + esc(txt(focus.leitura) ||
      "O Focus é a mediana do que os economistas de mercado esperam. Serve para saber o que já está no preço: surpresa é o dado vir diferente disso, e é a surpresa que mexe com câmbio e juros.") +
      infoBtn("Boletim Focus", explicacaoDe("focus")) + "</p>" +
    focusTabela(focus) +
    (arr(focus.aberturas).length || (Array.isArray(focus.aberturas) && focus.aberturas.length)
      ? '<p class="nota">' + (Array.isArray(focus.aberturas) ? focus.aberturas : [])
          .filter(tem).map(x => esc(x)).join("<br>") + "</p>" : "") +
    '<p class="nota">Revisão em 4 semanas (pp): ▲ expectativa subindo, ▼ caindo — sem juízo de bom ou ruim, porque IPCA esperado subindo e PIB esperado subindo pedem leituras opostas.</p>',
    "focus");

  /* ===== 7 · OVERNIGHT: dia, semana e motivo ===== */
  h += secaoNarrativa(7, "O mundo lá fora",
    "Overnight com variação do dia, da semana e o motivo do movimento quando ele é conhecido.");
  const over = arr(d.overnight);
  if (over.length) {
    const temSemana = over.some(o => tem(o.semana));
    const chave = /s&p|nasdaq|ust 10|vix|brent|nikkei|stoxx|dxy/i;
    let resumoOver = over.filter(o => chave.test(o.ativo || ""));
    if (resumoOver.length < 6) resumoOver = resumoOver.concat(over.filter(o => !resumoOver.includes(o))).slice(0, 8);
    resumoOver = resumoOver.slice(0, 8);
    const linhaOver = o => {
      const di = direcaoInfo(null, o.variacao_pct);
      const ds = direcaoInfo(null, o.semana);
      return "<tr><td>" + esc(o.ativo || "—") + infoBtn(o.ativo, explicacaoDe(o.ativo, o.explicacao)) +
        (tem(o.motivo) ? '<span class="sub sub-leitura">' + esc(o.motivo) + "</span>" : "") +
        '<span class="sub">' + esc(o.referencia || "") + "</span></td><td>" +
        (tem(o.valor) ? "<strong>" + esc(valorFmt(o.valor)) + "</strong>" : '<span class="mut">só variação</span>') + "</td>" +
        '<td class="' + di.cls + '"><strong>' + di.seta + " " + esc(sinalFmt(o.variacao_pct, 2, "%") || "—") + "</strong></td>" +
        (temSemana ? semanaCell(o.semana) : "") +
        "</tr>";
    };
    const grupos = [];
    over.forEach(o => {
      let g = grupos.find(x => x.nome === (o.grupo || "Outros"));
      if (!g) { g = {nome: o.grupo || "Outros", itens: []}; grupos.push(g); }
      g.itens.push(o);
    });
    h += painel("c12", "Mundo datado", "Overnight global",
      '<span class="selo">SNAPSHOT DA COLETA · SEM TEMPO REAL</span>',
      (tem(d.overnight_leitura) ? '<p class="painel-leitura">' + esc(d.overnight_leitura) + "</p>" : "") +
      '<div class="overnight-resumo">' +
        [resumoOver.slice(0, Math.ceil(resumoOver.length / 2)), resumoOver.slice(Math.ceil(resumoOver.length / 2))]
          .filter(parte => parte.length)
          .map(parte => '<div class="tbl-wrap"><table><thead><tr><th>Ativo (resumo)</th><th>Valor</th><th>No dia</th>' +
            (temSemana ? "<th>Na semana</th>" : "") + "</tr></thead><tbody>" +
            parte.map(linhaOver).join("") + "</tbody></table></div>").join("") +
      "</div>" +
      '<div id="overnight-completo" hidden><div class="overnight-grupos">' +
        grupos.map(g => '<div class="overnight-grupo"><h3>' + esc(g.nome) + '</h3><div class="tbl-wrap"><table><tbody>' +
          g.itens.map(linhaOver).join("") + "</tbody></table></div></div>").join("") +
      "</div></div>" +
      '<button class="btn expandir" id="btn-overnight" aria-expanded="false">Ver overnight completo (' + over.length + " ativos)</button>" +
      '<p class="nota">Cada linha carrega a própria data de referência (fechamento ou snapshot da coleta). Não é cotação ao vivo e não deve ser lido como tal na conversa com o cliente.</p>',
      "overnight");
  } else {
    h += painel("c12", "Mundo datado", "Overnight global", "",
      ausenciaBloco("Overnight fora da leitura aprovada.", "Sem snapshot datado, não mostramos o mundo de ontem como se fosse o de hoje."), "overnight");
  }
  return h;
}

function curvaSVG(curva) {
  /* todo número passa por parseNum + isFinite: vértice com NaN/texto é
     descartado, nunca entra em conta (foi NaN que travou a curva em loop). */
  const vs = arr(obj(curva).vertices)
    .filter(v => isFinite(parseNum(v.anos)) && parseNum(v.anos) > 0)
    .sort((a, b) => parseNum(a.anos) - parseNum(b.anos));
  if (vs.length < 2) return ausenciaBloco("Curva fora da leitura aprovada.", "Sem vértices suficientes, nenhum gráfico é desenhado.");
  const W = 720, H = 290, m = {t: 14, r: 16, b: 30, l: 46};
  const series = [
    {campo: "prefixada", nome: "Prefixada", cor: "#4cc3d9", dash: ""},
    {campo: "ipca_mais", nome: "IPCA+ (juro real)", cor: "#e8a33d", dash: ""},
    {campo: "breakeven", nome: "Breakeven (inflação implícita)", cor: "#8b98a9", dash: ' stroke-dasharray="5 4"'}
  ].filter(s => vs.some(v => isFinite(parseNum(v[s.campo]))));
  const valores = [];
  series.forEach(s => vs.forEach(v => { const n = parseNum(v[s.campo]); if (isFinite(n)) valores.push(n); }));
  if (!valores.length || !series.length) return ausenciaBloco("Curva fora da leitura aprovada.", "Vértices sem valor numérico, nenhum gráfico é desenhado.");
  let min = Math.floor(Math.min.apply(null, valores));
  let max = Math.ceil(Math.max.apply(null, valores));
  if (!isFinite(min) || !isFinite(max)) return ausenciaBloco("Curva fora da leitura aprovada.", "Vértices sem valor numérico, nenhum gráfico é desenhado.");
  if (max - min < 4) { min -= 1; max += 1; }
  max += (4 - ((max - min) % 4)) % 4; /* fecha múltiplo de 4 sem loop */
  const xMax = Math.max.apply(null, vs.map(v => parseNum(v.anos)));
  if (!isFinite(xMax) || xMax <= 0) return ausenciaBloco("Curva fora da leitura aprovada.");
  const X = anos => m.l + (parseNum(anos) / xMax) * (W - m.l - m.r);
  const Y = val => m.t + (1 - (parseNum(val) - min) / (max - min)) * (H - m.t - m.b);
  let svg = '<div class="legenda">' + series.map(s =>
    '<span><i style="background:' + s.cor + '"></i>' + esc(s.nome) + "</span>").join("") + "</div>";
  svg += '<svg class="curva-svg" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Gráfico da curva de juros: ' +
    series.map(s => s.nome).join(", ") + ' por prazo em anos">';
  for (let i = 0; i <= 4; i++) {
    const val = min + (max - min) * i / 4, y = Y(val);
    svg += '<line x1="' + m.l + '" y1="' + y + '" x2="' + (W - m.r) + '" y2="' + y + '" stroke="#1e2936" stroke-width="1"/>' +
      '<text x="' + (m.l - 7) + '" y="' + (y + 4) + '" fill="#71809a" font-size="11" text-anchor="end">' + numBR(val, (max - min) % 4 === 0 ? 0 : 1) + "%</text>";
  }
  vs.forEach(v => {
    svg += '<text x="' + X(v.anos) + '" y="' + (H - 8) + '" fill="#71809a" font-size="11" text-anchor="middle">' +
      esc(v.anos) + (Number(v.anos) === 1 ? " ano" : " anos") + "</text>";
  });
  series.forEach(s => {
    const pts = vs.filter(v => isFinite(parseNum(v[s.campo])));
    svg += '<polyline fill="none" stroke="' + s.cor + '" stroke-width="2.5"' + s.dash + ' points="' +
      pts.map(v => X(v.anos).toFixed(1) + "," + Y(v[s.campo]).toFixed(1)).join(" ") + '"/>';
    pts.forEach(v => {
      svg += '<circle cx="' + X(v.anos).toFixed(1) + '" cy="' + Y(v[s.campo]).toFixed(1) + '" r="3.5" fill="' + s.cor + '">' +
        "<title>" + esc(s.nome) + " · " + esc(v.anos) + " anos: " + numBR(v[s.campo]) + "% a.a.</title></circle>";
    });
    const ult = pts[pts.length - 1];
    svg += '<text x="' + (X(ult.anos) - 4) + '" y="' + (Y(ult[s.campo]) - 9) + '" fill="' + s.cor +
      '" font-size="12" font-weight="700" text-anchor="end">' + numBR(ult[s.campo]) + "%</text>";
  });
  svg += "</svg>";
  svg += '<div class="tbl-wrap"><table><thead><tr><th>Prazo</th>' +
    series.map(s => "<th>" + esc(s.nome) + "</th>").join("") + "</tr></thead><tbody>" +
    vs.map(v => "<tr><td>" + esc(v.anos) + (Number(v.anos) === 1 ? " ano" : " anos") + "</td>" +
      series.map(s => "<td>" + (tem(v[s.campo]) ? numBR(v[s.campo]) + "%" : "—") + "</td>").join("") + "</tr>").join("") +
    "</tbody></table></div>";
  return svg;
}

function focusTabela(focus) {
  const linhas = arr(obj(focus).linhas);
  if (!linhas.length) return ausenciaBloco("Focus fora da leitura aprovada.");
  return '<div class="tbl-wrap"><table><thead><tr><th>Indicador (expectativa)</th><th>Ano</th><th>Mediana</th><th>Revisão 4 sem.</th></tr></thead><tbody>' +
    linhas.map(l => {
      /* revisão neutra: expectativa de IPCA subindo e de PIB subindo pedem
         leituras opostas; a seta só diz a direção do consenso. */
      const di = direcaoInfo(null, l.revisao_4sem);
      const med = valorFmt(l.mediana);
      const sufixo = tem(med) && !/%/.test(med) && !/cambio|câmbio|dólar|dolar/i.test(l.indicador || "") ? "%" : "";
      const revTxt = sinalFmt(l.revisao_4sem, 2, " pp");
      return "<tr><td>" + esc(l.indicador || "—") + "</td><td>" + esc(l.ano == null ? "—" : l.ano) + "</td><td><strong>" +
        esc(med || "—") + sufixo +
        '</strong></td><td class="' + di.cls + '">' +
        esc(revTxt ? di.seta + " " + revTxt +
          (typeof l.revisao_4sem === "string" && !/pp|%/.test(l.revisao_4sem) ? " pp" : "") : "—") +
        "</td></tr>";
    }).join("") + "</tbody></table></div>";
}

const PERFIS = [
  ["conservador", "Conservador"], ["moderado", "Moderado"], ["arrojado", "Arrojado"],
  ["reuniao", "Pauta de reunião"], ["pergunta", "Pergunta para abrir a conversa"]
];
function conversaPainel(conversa, cls) {
  const c = obj(conversa);
  const disponiveis = PERFIS.filter(p => tem(c[p[0]]));
  if (!disponiveis.length) {
    return painel(cls || "c12", "Texto pronto", "Conversa pronta para o cliente", "",
      ausenciaBloco("Conversa pronta fora da leitura aprovada.", "Sem os números do dia validados, nenhum texto é gerado para o cliente."), "conversa");
  }
  return painel(cls || "c12", "Texto pronto · copiar e enviar", "Conversa pronta para o cliente",
    "por perfil · com fonte, data e sem recomendação de ativo",
    '<div class="conversa-tabs" role="tablist" aria-label="Versão da conversa por perfil">' +
      disponiveis.map((p, i) => '<button class="btn" role="tab" data-perfil="' + p[0] + '" aria-selected="' + (i === 0) + '">' + esc(p[1]) + "</button>").join("") +
    "</div>" +
    '<div class="conversa-texto" id="conversa-texto" tabindex="0">' + esc(c[disponiveis[0][0]]) + "</div>" +
    '<div class="conversa-acoes"><button class="btn btn-acc" id="btn-copiar">Copiar texto</button>' +
    '<span class="copiado" id="copiado-feedback" role="status" aria-live="polite"></span>' +
    '<span class="mut">Revise antes de enviar: o texto traz os números da leitura, a decisão é do cliente.</span></div>',
    "conversa");
}
function ligarConversa() {
  const c = obj(obj(DADOS).conversa);
  let atual = (PERFIS.find(p => tem(c[p[0]])) || [])[0];
  $$(".conversa-tabs [data-perfil]").forEach(btn => btn.addEventListener("click", () => {
    atual = btn.dataset.perfil;
    $$(".conversa-tabs [data-perfil]").forEach(b => b.setAttribute("aria-selected", String(b === btn)));
    $("#conversa-texto").textContent = c[atual] || "";
    $("#copiado-feedback").textContent = "";
  }));
  const btnCopiar = $("#btn-copiar");
  if (btnCopiar) btnCopiar.addEventListener("click", async () => {
    const texto = c[atual] || "";
    const feedback = $("#copiado-feedback");
    try {
      await navigator.clipboard.writeText(texto);
      feedback.textContent = "Copiado ✓ — pronto para colar no WhatsApp ou e-mail.";
    } catch (e) {
      const ta = document.createElement("textarea");
      ta.value = texto; ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      let ok = false;
      try { ok = document.execCommand("copy"); } catch (e2) { ok = false; }
      ta.remove();
      feedback.textContent = ok ? "Copiado ✓ — pronto para colar." :
        "Cópia automática bloqueada pelo navegador: selecione o texto acima e copie manualmente.";
      feedback.className = ok ? "copiado" : "copiado warn";
    }
  });
}
function ligarExpansores() {
  [["btn-agenda", "agenda-completa", "Ver agenda completa", "Recolher agenda"],
   ["btn-overnight", "overnight-completo", "Ver overnight completo", "Recolher overnight"]].forEach(cfg => {
    const btn = document.getElementById(cfg[0]), alvo = document.getElementById(cfg[1]);
    if (!btn || !alvo) return;
    const rotuloOriginal = btn.textContent;
    btn.addEventListener("click", () => {
      const abrir = alvo.hidden;
      alvo.hidden = !abrir;
      btn.setAttribute("aria-expanded", String(abrir));
      btn.textContent = abrir ? cfg[3] : rotuloOriginal;
    });
  });
}

/* ---------------- tela BRASIL ---------------- */
function telaBrasil(d) {
  d = obj(d);
  const secoes = arr(obj(d.brasil).secoes).filter(s => tem(s.titulo));
  if (!secoes.length) {
    return '<section class="panel c12">' + ausenciaBloco("Biblioteca Brasil fora da leitura aprovada.") + "</section>";
  }
  let h = '<section class="panel c12 veredito"><span class="kicker">Brasil em detalhe</span>' +
    '<p class="leitura" style="border:none;margin-top:4px;padding-top:0">Aprofundamento da leitura do dia: inflação subjacente, atividade, fiscal, externo e crédito — ' +
    'cada linha com valor observado, referência e fonte. Expectativa (Focus) fica rotulada como expectativa; o que não passou na auditoria aparece como ausência, não como estimativa.</p></section>';
  secoes.forEach(s => {
    const linhas = arr(s.linhas);
    h += painel(secoes.length === 1 ? "c12" : "c6", "Brasil", s.titulo, linhas.length ? linhas.length + " séries" : "",
      linhas.length
        ? '<div class="tbl-wrap"><table><thead><tr><th>Série (observado)</th><th>Valor</th><th>Leitura</th><th>Ref. · fonte</th></tr></thead><tbody>' +
          linhas.map(l => "<tr><td>" + esc(l.rotulo || "—") + infoBtn(l.rotulo, explicacaoDe(l.rotulo, l.explicacao)) + "</td><td>" +
            (tem(l.valor) ? "<strong>" + esc(valorFmt(l.valor)) + "</strong>" : '<span class="ausencia">fora da leitura</span>') + "</td>" +
            '<td style="text-align:left" class="mut">' + esc(sinalFmt(l.delta) || "—") + "</td>" +
            '<td class="ref">' + esc([l.referencia, l.fonte].filter(tem).join(" · ") || "—") + "</td></tr>").join("") +
          "</tbody></table></div>"
        : ausenciaBloco("Seção fora da leitura aprovada."),
      "br-" + slug(s.titulo));
  });
  return h;
}

/* ---------------- tela ALOCAÇÃO ---------------- */
function telaAlocacao(d) {
  d = obj(d);
  const a = obj(d.alocacao);
  let h = "";
  const matriz = arr(a.matriz);
  h += painel("c12", "Decisão por classe", "Matriz de alocação",
    tem(obj(d.veredito).regime) ? "regime: " + esc(obj(d.veredito).regime) : "",
    matriz.length
      ? '<div class="tbl-wrap"><table class="tbl-larga tbl-matriz"><thead><tr><th style="width:17%">Classe</th><th style="width:12%">Leitura</th><th style="width:17%">Preço hoje</th><th style="width:27%">Evidência</th><th style="width:27%">Gatilho que muda a leitura</th></tr></thead><tbody>' +
        matriz.map(m => "<tr><td><strong>" + esc(m.classe) + "</strong></td><td>" + badgeLeitura(m.leitura) + "</td>" +
          "<td>" + esc(valorFmt(m.preco) || "—") + "</td>" +
          '<td style="text-align:left">' + esc(m.evidencia || "—") + "</td>" +
          '<td style="text-align:left" class="mut">' + esc(m.gatilho || "—") + "</td></tr>").join("") +
        "</tbody></table></div>" +
        '<p class="nota">Leitura por classe a partir dos preços e dados da leitura do dia — não é recomendação de ativo nem de percentual para nenhum cliente específico.</p>'
      : ausenciaBloco("Matriz fora da leitura aprovada."),
    "matriz");

  const perfis = arr(a.traducao_perfil).filter(p => tem(p.perfil) || tem(p.leitura));
  if (perfis.length) {
    h += painel("c12", "Tradução por perfil", "O que a matriz significa para cada cliente", "",
      '<div class="tbl-wrap"><table><tbody>' + perfis.map(p =>
        "<tr><td><strong>" + esc(p.perfil || "Perfil") + '</strong></td><td style="text-align:left">' +
        esc(p.leitura || p.texto || "—") + "</td></tr>").join("") + "</tbody></table></div>",
      "traducao-perfil");
  }
  const retornos = arr(a.retornos)
    .map(r => ({ativo: r.ativo, fonte: r.fonte, retorno_12m: parseNum(r.retorno_12m)}))
    .filter(r => isFinite(r.retorno_12m));
  if (retornos.length) {
    const ordenados = retornos.slice().sort((x, y) => y.retorno_12m - x.retorno_12m);
    const maxPos = Math.max.apply(null, ordenados.map(r => r.retorno_12m).concat([0]));
    const maxNeg = Math.abs(Math.min.apply(null, ordenados.map(r => r.retorno_12m).concat([0])));
    const total = maxPos + maxNeg || 1;
    const zero = maxNeg / total * 100;
    h += painel("c6", "Últimos 12 meses", "Retornos por classe", "passado, não promessa",
      '<div class="barras">' + ordenados.map(r => {
        const v = Number(r.retorno_12m), larg = Math.abs(v) / total * 100;
        const esq = v >= 0 ? zero : zero - larg;
        return '<div class="barra"><span class="barra-nome" title="' + esc(r.ativo) + '">' + esc(r.ativo) + "</span>" +
          '<span class="barra-trilho"><span class="barra-fill" style="left:' + esq + "%;width:" + larg + "%;background:" +
          (v >= 0 ? "var(--acc)" : "#5b7a99") + '"></span>' +
          '<span style="position:absolute;left:' + zero + '%;top:0;bottom:0;width:1px;background:var(--line)"></span></span>' +
          '<span class="barra-val dir">' + (v >= 0 ? "▲ " : "▼ ") + + esc(sinalFmt(v, 1, "%")) + "</span></div>";
      }).join("") + "</div>" +
      '<p class="nota">Retorno acumulado de 12 meses até o fechamento da leitura. IPCA entra como régua: abaixo dele, o cliente perdeu poder de compra.</p>',
      "retornos");
  }

  const tesouro = arr(a.tesouro);
  h += painel(retornos.length ? "c6" : "c12", "Taxas do fechamento", "Tesouro Direto",
    "último dia disponível",
    tesouro.length
      ? '<div class="tbl-wrap"><table><thead><tr><th>Título</th><th>Tipo</th><th>Vencimento</th><th>Taxa</th></tr></thead><tbody>' +
        tesouro.map(t => "<tr><td><strong>" + esc(t.titulo) + "</strong></td><td>" + esc(t.tipo || "—") + "</td>" +
          "<td>" + esc(t.vencimento || "—") + "</td><td><strong>" + esc(valorFmt(t.taxa) || "—") + "</strong></td></tr>").join("") +
        "</tbody></table></div>" +
        '<p class="nota">Taxa de fechamento do Tesouro Direto; o preço executável no momento da ordem pode diferir. Marcação a mercado: vender antes do vencimento pode dar menos que o contratado.</p>'
      : ausenciaBloco("Tesouro Direto fora da leitura aprovada."),
    "tesouro");

  h += simuladorPainel(a);
  const equiv = arr(a.cdi_equivalencia);
  h += painel("c5", "Régua rápida", "Equivalência em % do CDI", "líquido aprox., prazo longo",
    equiv.length
      ? '<div class="tbl-wrap"><table><thead><tr><th>Produto</th><th>% CDI bruto</th><th>% CDI líquido</th></tr></thead><tbody>' +
        equiv.slice().sort((x, y) => (parseFloat(String(y.liquido).replace(",", ".")) || 0) -
                                      (parseFloat(String(x.liquido).replace(",", ".")) || 0)).map(e =>
          "<tr><td>" + esc(e.produto) + "</td><td>" +
          esc(typeof e.percentual_cdi === "number" ? numBR(e.percentual_cdi, 0) + "%" : (e.percentual_cdi || "—")) + "</td>" +
          "<td><strong>" +
          esc(typeof e.liquido === "number" ? numBR(e.liquido, 1) + "%" : (e.liquido || "—")) +
          "</strong></td></tr>").join("") +
        "</tbody></table></div>" +
        '<p class="nota">Líquido após IR na alíquota de longo prazo (15%) quando tributado; LCI/LCA e poupança são isentos para pessoa física. Use o simulador para o prazo exato do cliente.</p>'
      : ausenciaBloco("Equivalência %CDI fora da leitura aprovada."),
    "cdi-equivalencia");
  return h;
}

/* simulador interativo: valor, prazo, inflação assumida e cenário de juros */
function simuladorPainel(a) {
  const s = obj(a.simulador);
  if (!tem(s.cdi_aa) && !tem(s.selic)) {
    return painel("c7", "Simulador", "Quanto rende, líquido de IR", "",
      ausenciaBloco("Parâmetros do simulador fora da leitura aprovada.", "Sem Selic/CDI validados, nenhuma simulação é exibida."), "simulador");
  }
  return painel("c7", "Simulador interativo", "Quanto rende, líquido de IR",
    "taxas da leitura · ajuste os cenários",
    '<div class="sim-controles">' +
      '<div class="sim-campo"><label for="sim-valor">Valor aplicado (R$)</label>' +
        '<input type="text" id="sim-valor" inputmode="decimal" value="100.000"></div>' +
      '<div class="sim-campo"><label for="sim-meses">Prazo</label>' +
        '<input type="range" id="sim-meses" min="6" max="60" step="6" value="36">' +
        '<p class="sim-valor" id="sim-meses-rotulo">36 meses · IR de 15,0%</p></div>' +
      '<div class="sim-campo"><label for="sim-inflacao">Inflação assumida (% a.a.)</label>' +
        '<input type="number" id="sim-inflacao" step="0.1" min="0" max="20" value="' + esc(isFinite(parseNum(s.ipca_12m)) ? Math.round(parseNum(s.ipca_12m) * 100) / 100 : 4.5) + '">' +
        '<p class="sim-valor">padrão: IPCA de 12 meses da leitura</p></div>' +
      '<div class="sim-campo"><label>Cenário de juros (CDI/Selic médios)</label>' +
        '<div class="sim-cenarios" role="group" aria-label="Cenário de juros">' +
          '<button class="btn" data-cenario="-2" aria-pressed="false">Corte −2 pp</button>' +
          '<button class="btn" data-cenario="0" aria-pressed="true">Base</button>' +
          '<button class="btn" data-cenario="2" aria-pressed="false">Alta +2 pp</button>' +
        "</div>" +
        '<p class="sim-valor">simplificação declarada: desloca CDI/Selic médios do período</p></div>' +
      '<div class="sim-campo"><label for="sim-cdb">CDB (% do CDI)</label>' +
        '<input type="number" id="sim-cdb" step="1" min="50" max="150" value="100"></div>' +
    "</div>" +
    '<div class="tbl-wrap"><table class="tbl-larga"><thead><tr><th>Produto</th><th>Taxa assumida</th><th>Bruto</th><th>IR</th><th>Líquido</th><th>Ganho líquido</th><th>% CDI líq.</th></tr></thead>' +
    '<tbody id="sim-corpo"></tbody></table></div>' +
    '<p class="nota" id="sim-nota"></p>',
    "simulador");
}
function aliquotaIR(meses) {
  if (meses <= 6) return 0.225;
  if (meses <= 12) return 0.20;
  if (meses <= 24) return 0.175;
  return 0.15;
}
function ligarSimulador() {
  const corpo = $("#sim-corpo");
  if (!corpo) return;
  const s = obj(obj(obj(DADOS).alocacao).simulador);
  let cenario = 0;
  function parseValor(txt) {
    const n = parseFloat(String(txt).replace(/[^\d,.-]/g, "").replace(/\.(?=\d{3}(\D|$))/g, "").replace(",", "."));
    return isNaN(n) || n <= 0 ? 0 : n;
  }
  function calcular() {
    const valor = parseValor($("#sim-valor").value);
    const meses = Number($("#sim-meses").value);
    const anos = meses / 12;
    const inflacao = Number($("#sim-inflacao").value) || 0;
    const pctCDB = Number($("#sim-cdb").value) || 100;
    const ir = aliquotaIR(meses);
    $("#sim-meses-rotulo").textContent = meses + " meses · IR de " + numBR(ir * 100, 1) + "%";
    const cdi = Math.max(0, (isFinite(parseNum(s.cdi_aa)) ? parseNum(s.cdi_aa) : 0) + cenario);
    const selic = Math.max(0, (isFinite(parseNum(s.selic)) ? parseNum(s.selic) : 0) + cenario);
    const produtos = [
      {nome: "CDB " + pctCDB + "% do CDI", taxa: cdi * pctCDB / 100, tributado: true},
      {nome: "LCI/LCA 90% do CDI (isento)", taxa: cdi * 0.90, tributado: false},
      {nome: "Tesouro Selic", taxa: Math.max(0, selic - 0.20), tributado: true, obs: "Selic − custódia 0,20%"},
      {nome: "Tesouro Prefixado ~5 anos", taxa: isFinite(parseNum(s.prefixado_5a)) ? parseNum(s.prefixado_5a) : 0, tributado: true},
      {nome: "Tesouro IPCA+ ~5 anos",
       taxa: isFinite(parseNum(s.ipca_mais_5a)) ? ((1 + inflacao / 100) * (1 + parseNum(s.ipca_mais_5a) / 100) - 1) * 100 : 0,
       tributado: true, obs: "inflação assumida + " + numBR(s.ipca_mais_5a) + "%"},
      {nome: "Poupança (isenta)", taxa: (Math.pow(1.005, 12) - 1) * 100, tributado: false, obs: "0,50% a.m. + TR ≈ 0"}
    ].filter(p => p.taxa > 0);
    const linhas = produtos.map(p => {
      const bruto = valor * Math.pow(1 + p.taxa / 100, anos);
      const rendimento = bruto - valor;
      const imposto = p.tributado ? rendimento * ir : 0;
      const liquido = bruto - imposto;
      const taxaLiq = valor > 0 && anos > 0 ? (Math.pow(liquido / valor, 1 / anos) - 1) * 100 : 0;
      return {p, bruto, imposto, liquido, ganho: liquido - valor,
              pctCDI: cdi > 0 ? taxaLiq / cdi * 100 : 0};
    }).sort((x, y) => y.liquido - x.liquido);
    corpo.innerHTML = linhas.map((l, i) =>
      '<tr' + (i === 0 && valor > 0 ? ' class="sim-melhor"' : "") + "><td>" + esc(l.p.nome) +
        (l.p.obs ? '<span class="sub">' + esc(l.p.obs) + "</span>" : "") + "</td>" +
      "<td>" + numBR(l.p.taxa) + "% a.a.</td><td>" + moedaBR(l.bruto) + "</td>" +
      "<td>" + (l.imposto > 0 ? "−" + moedaBR(l.imposto) : "isento") + "</td>" +
      "<td><strong>" + moedaBR(l.liquido) + "</strong></td>" +
      '<td class="dir"><strong>+' + moedaBR(l.ganho) + "</strong></td>" +
      "<td>" + numBR(l.pctCDI, 1) + "%</td></tr>").join("");
    $("#sim-nota").textContent = "Premissas da leitura: CDI " + numBR(s.cdi_aa) + "% a.a., Selic " + numBR(s.selic) +
      "% a.a." + (tem(s.prefixado_5a) ? ", prefixado 5a " + numBR(s.prefixado_5a) + "% a.a." : ", prefixado fora da leitura") +
      (tem(s.ipca_mais_5a) ? ", IPCA+ 5a " + numBR(s.ipca_mais_5a) + "% a.a." : ", IPCA+ fora da leitura (produto omitido)") +
      ". IR regressivo sobre o rendimento (22,5% até 6 meses; 20% até 12; 17,5% até 24; 15% acima). " +
      "Prefixado e IPCA+ vendidos antes do vencimento sofrem marcação a mercado. Simulação com taxas constantes — não é promessa de retorno nem recomendação.";
  }
  ["sim-valor", "sim-meses", "sim-inflacao", "sim-cdb"].forEach(id =>
    document.getElementById(id).addEventListener("input", calcular));
  $$("[data-cenario]").forEach(btn => btn.addEventListener("click", () => {
    cenario = Number(btn.dataset.cenario);
    $$("[data-cenario]").forEach(b => b.setAttribute("aria-pressed", String(b === btn)));
    calcular();
  }));
  calcular();
}

/* ---------------- tela DADOS & FONTES ---------------- */
function telaDados(d) {
  d = obj(d);
  const a = obj(d.auditoria);
  const bases = arr(a.bases).slice()
    .sort((x, y) => estadoInfo(x.estado).ordem - estadoInfo(y.estado).ordem);
  const suspensas = bases.filter(b => estadoInfo(b.estado).ordem < 2);
  let h = painel("c12", "Auditoria da leitura", "O que está suspenso e por quê",
    tem(d.gerado_em) ? "leitura de " + esc(dataBR(d.gerado_em)) : "",
    '<div class="auditoria-resumo">' +
      '<div class="auditoria-num"><b class="up">' + esc(a.ok != null ? a.ok : "—") + "/" + esc(a.total != null ? a.total : "—") + "</b><span>bases aptas</span></div>" +
      '<div class="auditoria-num"><b class="warn">' + esc(a.atencao != null ? a.atencao : "—") + "</b><span>em atenção</span></div>" +
      '<div class="auditoria-num"><b class="' + (Number(a.erros) ? "dn" : "up") + '">' + esc(a.erros != null ? a.erros : "—") + "</b><span>fora da leitura</span></div>" +
    "</div>" +
    (suspensas.length
      ? '<p class="nota" style="font-size:12.5px;color:var(--txt)">Suspensas primeiro: ' +
        suspensas.map(b => "<strong>" + esc(b.nome) + "</strong> (" + estadoInfo(b.estado).rotulo.toLowerCase() +
          (tem(b.referencia) ? ", referência " + esc(b.referencia) : "") + ")").join("; ") +
        ". Base em atenção é exibida com a defasagem declarada; base fora da leitura some das telas e vira ausência declarada — nunca é estimada.</p>"
      : '<p class="nota" style="font-size:12.5px;color:var(--txt)">Nenhuma base suspensa nesta leitura: todas passaram na auditoria de frescor e consistência.</p>'),
    "auditoria");
  h += painel("c12", "Bases auditadas", "Fonte, referência e onde cada base é usada", "suspensas primeiro",
    bases.length
      ? '<div class="tbl-wrap"><table class="tbl-larga"><thead><tr><th>Base</th><th>Estado</th><th>Referência</th><th>Fonte</th><th>Usada em</th></tr></thead><tbody>' +
        bases.map(b => {
          const e = estadoInfo(b.estado);
          return '<tr class="' + e.linha + '"><td><strong>' + esc(b.nome) + "</strong></td>" +
            '<td><span class="badge ' + e.cls + '">' + e.rotulo + "</span></td>" +
            "<td>" + esc(b.referencia || "—") + "</td><td>" + esc(b.fonte || "—") + "</td>" +
            '<td class="mut">' + esc(b.usada_em || "—") + "</td></tr>";
        }).join("") + "</tbody></table></div>"
      : ausenciaBloco("Auditoria detalhada fora da leitura aprovada."),
    "bases");
  const ausencias = arr(d.ausencias).filter(x => tem(x.secao) || tem(x.motivo));
  if (ausencias.length) {
    h += painel("c12", "Ausências declaradas", "O que ficou fora desta leitura e por quê", ausencias.length + " itens",
      '<div class="tbl-wrap"><table><thead><tr><th>Seção</th><th>Motivo</th></tr></thead><tbody>' +
      ausencias.map(x => '<tr class="base-suspensa"><td><strong>' + esc(x.secao || "—") +
        '</strong></td><td style="text-align:left">' + esc(x.motivo || "—") + "</td></tr>").join("") +
      "</tbody></table></div>", "ausencias");
  }
  h += painel("c12", "Método", "Como ler esta tela sem ser enganado", "",
    '<div class="tbl-wrap"><table><tbody>' +
    "<tr><td><strong>Observado × expectativa</strong></td><td style=\"text-align:left\">Fechamento, IPCA, PIB e agenda anterior são fato observado com data. Focus e expectativa de agenda são opinião de mercado, rotulada como expectativa em toda tela.</td></tr>" +
    "<tr><td><strong>Snapshot, sem tempo real</strong></td><td style=\"text-align:left\">Overnight e mercados globais são foto da coleta com hora declarada. Não há cotação ao vivo da B3 nem de futuros nesta leitura — quem precisa de tempo real usa o home broker.</td></tr>" +
    "<tr><td><strong>Diferencial BR–EUA ≠ CDS</strong></td><td style=\"text-align:left\">O diferencial entre a prefixada de 10 anos (ANBIMA) e o UST de 10 anos é um proxy declarado de prêmio soberano. CDS e EMBI são dados licenciados e não são exibidos sem licença.</td></tr>" +
    "<tr><td><strong>Ausência declarada</strong></td><td style=\"text-align:left\">Base que falha na auditoria de frescor/consistência sai da leitura e o quadro mostra “fora da leitura aprovada”. Nenhum número é interpolado, repetido de ontem ou estimado para preencher espaço.</td></tr>" +
    "<tr><td><strong>Sem recomendação de ativo</strong></td><td style=\"text-align:left\">A matriz lê classes a partir de preços e dados; a conversa pronta traduz o dia por perfil. A decisão de investimento é do cliente com o assessor.</td></tr>" +
    "</tbody></table></div>" +
    (Array.isArray(d.notas) && d.notas.length
      ? '<p class="nota">' + d.notas.filter(tem).map(n => esc(n)).join(" ") + "</p>" : ""),
    "metodo");
  return h;
}

/* ---------------- roteamento ---------------- */
function renderizar() {
  if (!DADOS) return;
  const rota = rotaAtual();
  $$(".tabs a[data-rota]").forEach(a => {
    if (a.dataset.rota === rota) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  document.title = "Observatório Macro — " + ROTAS[rota];
  const app = $("#app");
  app.innerHTML = rota === "brasil" ? telaBrasil(DADOS)
    : rota === "alocacao" ? telaAlocacao(DADOS)
    : rota === "dados" ? telaDados(DADOS)
    : telaHoje(DADOS);
  ligarExpansores();
  ligarInfos();
  ligarConversa();
  ligarSimulador();
  if (ancoraPendente) focarAncora();
  else window.scrollTo(0, 0);
}
window.addEventListener("hashchange", renderizar);
carregar();
