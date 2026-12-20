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
  return Number(v || 0).toLocaleString("pt-BR", {style: "currency", currency: "BRL", maximumFractionDigits: 0});
}
/* valor/delta podem vir como string pronta do exportador ou número */
function valorFmt(v, dec) {
  if (!tem(v)) return null;
  return typeof v === "number" ? numBR(v, dec) : String(v);
}
function sinalFmt(v, dec, sufixo) {
  if (!tem(v)) return null;
  if (typeof v !== "number") return String(v);
  const s = numBR(Math.abs(v), dec == null ? 2 : dec);
  return (v > 0 ? "+" : v < 0 ? "−" : "") + s + (sufixo || "");
}
/* direcao: favoravel/desfavoravel/neutro (preferido) ou alta/baixa/estavel */
function direcaoInfo(d, delta) {
  const t = norm(d);
  if (/favor|positiv|bom/.test(t)) return {cls: "up", seta: "▲"};
  if (/desfavor|negativ|ruim/.test(t)) return {cls: "dn", seta: "▼"};
  if (/atenc|alerta/.test(t)) return {cls: "warn", seta: "●"};
  if (/alta|up|sobe/.test(t)) return {cls: "up", seta: "▲"};
  if (/baixa|queda|down|cai/.test(t)) return {cls: "dn", seta: "▼"};
  if (typeof delta === "number") return delta > 0 ? {cls: "up", seta: "▲"} : delta < 0 ? {cls: "dn", seta: "▼"} : {cls: "mut", seta: "●"};
  const ds = String(delta || "");
  if (/^\+/.test(ds)) return {cls: "up", seta: "▲"};
  if (/^[−-]/.test(ds)) return {cls: "dn", seta: "▼"};
  return {cls: "mut", seta: "●"};
}
function badgeLeitura(leitura) {
  const t = norm(leitura);
  if (/favor/.test(t)) return '<span class="badge badge-fav">▲ Favorece</span>';
  if (/cautela|desfavor|evitar/.test(t)) return '<span class="badge badge-cau">▼ Pede cautela</span>';
  if (/atenc/.test(t)) return '<span class="badge badge-ate">● Atenção</span>';
  return '<span class="badge badge-neu">● ' + esc(/neutro/i.test(leitura || "") ? "Neutro" : (leitura || "Neutro")) + "</span>";
}
function badgeImpacto(impacto) {
  const t = norm(impacto);
  if (/alto|alta/.test(t)) return '<span class="badge badge-alto">ALTO</span>';
  if (/medio|media/.test(t)) return '<span class="badge badge-medio">MÉDIO</span>';
  if (/baixo|baixa/.test(t)) return '<span class="badge badge-baixo">BAIXO</span>';
  return tem(impacto) ? '<span class="badge badge-neu">' + esc(impacto) + "</span>" : "—";
}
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
const ROTAS = {hoje: "Hoje — abertura do assessor", brasil: "Brasil", alocacao: "Alocação", dados: "Dados & Fontes"};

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
    DADOS = await r.json();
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
  const a = d.auditoria || {};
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
  /* ticker: principais números do fechamento (mudou), sem animação */
  const itens = (Array.isArray(d.ticker) && d.ticker.length ? d.ticker :
    Array.isArray(d.mudou) && d.mudou.length ? d.mudou :
    (Array.isArray(d.indicadores) ? d.indicadores.filter(i => tem(i.valor)).slice(0, 9)
      .map(i => ({rotulo: i.nome, valor: i.valor, delta: i.delta, referencia: i.referencia})) : []));
  $("#ticker").innerHTML = itens.map(i => {
    const di = direcaoInfo(i.direcao, i.delta);
    return '<span class="tick">' + esc(i.rotulo) + "<b>" + esc(valorFmt(i.valor) || "—") + "</b>" +
      (tem(i.delta) ? '<span class="' + di.cls + '">' + di.seta + " " + esc(sinalFmt(i.delta)) + "</span>" : "") +
      (tem(i.referencia) ? " <small>" + esc(i.referencia) + "</small>" : "") + "</span>";
  }).join("") || '<span class="tick">Sem números de fechamento nesta leitura.</span>';
  $("#footer-meta").textContent = "Leitura gerada em " + (tem(d.gerado_em) ? dataBR(d.gerado_em) : "data não informada") +
    " · auditoria " + (tem(a.total) ? (a.ok + "/" + a.total + " bases aptas") : "não informada") +
    " · Observatório Macro — snapshot datado, sem tempo real.";
}

/* ---------------- busca / comando ---------------- */
function indiceBusca() {
  const d = DADOS, idx = [];
  (d.indicadores || []).forEach(i => idx.push({titulo: i.nome, tipo: "Indicador · " + (i.grupo || "Hoje"), rota: "hoje", ancora: "ind-" + slug(i.nome)}));
  (d.agenda || []).forEach(e => idx.push({titulo: e.evento, tipo: "Agenda", rota: "hoje", ancora: "agenda"}));
  ((d.brasil || {}).secoes || []).forEach(s => {
    idx.push({titulo: s.titulo, tipo: "Brasil · seção", rota: "brasil", ancora: "br-" + slug(s.titulo)});
    (s.linhas || []).forEach(l => idx.push({titulo: l.rotulo, tipo: "Brasil · " + s.titulo, rota: "brasil", ancora: "br-" + slug(s.titulo)}));
  });
  ((d.alocacao || {}).matriz || []).forEach(m => idx.push({titulo: m.classe, tipo: "Alocação · matriz", rota: "alocacao", ancora: "matriz"}));
  ((d.alocacao || {}).tesouro || []).forEach(t => idx.push({titulo: t.titulo, tipo: "Alocação · Tesouro", rota: "alocacao", ancora: "tesouro"}));
  idx.push({titulo: "Simulador de renda fixa", tipo: "Alocação", rota: "alocacao", ancora: "simulador"});
  idx.push({titulo: "Conversa pronta para o cliente", tipo: "Hoje", rota: "hoje", ancora: "conversa"});
  idx.push({titulo: "Curva de juros e breakeven", tipo: "Hoje", rota: "hoje", ancora: "curva"});
  idx.push({titulo: "Overnight global", tipo: "Hoje", rota: "hoje", ancora: "overnight"});
  ((d.auditoria || {}).bases || []).forEach(b => idx.push({titulo: b.nome, tipo: "Dados & Fontes · base", rota: "dados", ancora: "bases"}));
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

/* ---------------- tela HOJE ---------------- */
function telaHoje(d) {
  let h = "";
  /* 1 · veredito na primeira dobra */
  const v = d.veredito || {};
  if (tem(v.regime) || tem(v.leitura)) {
    h += '<section class="panel c12 veredito" id="veredito">' +
      '<div class="veredito-top">' +
        "<div>" + '<span class="kicker">Hoje em 3 minutos · veredito</span>' +
          '<p class="regime">' + esc(v.regime || "Regime não informado") + "</p></div>" +
        '<div class="veredito-campo veredito-risco"><label>Risco prioritário</label><p>' +
          esc(v.risco_prioritario || "Não informado nesta leitura.") + "</p></div>" +
        '<div class="veredito-campo veredito-num"><label>Juro real ex-ante</label><b>' +
          esc(valorFmt(v.juro_real_ex_ante) || "—") + "</b><small>Selic × inflação esperada (Focus)</small></div>" +
      "</div>" +
      (tem(v.leitura) ? '<p class="leitura">' + esc(v.leitura) + "</p>" : "") +
      (Array.isArray(v.regua_juro_real) && v.regua_juro_real.length
        ? '<div class="tbl-wrap" style="margin-top:11px"><table><thead><tr><th>Régua do juro real</th><th>Valor</th><th>Como é calculado</th></tr></thead><tbody>' +
          v.regua_juro_real.map(r => "<tr><td>" + esc(r.rotulo) + "</td><td><strong>" + esc(valorFmt(r.valor) || "—") +
            '</strong></td><td class="mut" style="text-align:left">' + esc(r.regua || r.detalhe || "") + "</td></tr>").join("") +
          "</tbody></table></div>" : "") +
      '<p class="nota"><span class="selo">SNAPSHOT DATADO · SEM TEMPO REAL</span> &nbsp;Leitura gerada em ' +
        esc(tem(d.gerado_em) ? dataBR(d.gerado_em) : "data não informada") +
        ". Fechamentos e agenda com fonte e referência em cada bloco; expectativa é rotulada como expectativa.</p></section>";
  } else {
    h += '<section class="panel c12">' + ausenciaBloco("Veredito do dia ausente nesta leitura.", "Sem regime nem leitura, a abertura não é publicada pela metade.") + "</section>";
  }

  /* 2 · o que mudou + agenda */
  const mudou = Array.isArray(d.mudou) ? d.mudou : [];
  h += painel("c7", "Fechamento anterior", "O que mudou",
    mudou.length && tem(mudou[0].referencia) ? "referência: " + esc(mudou[0].referencia) : "",
    mudou.length
      ? '<div class="tbl-wrap"><table><thead><tr><th>Ativo / taxa</th><th>Valor</th><th>Variação</th><th>Base</th></tr></thead><tbody>' +
        mudou.map(m => {
          const di = direcaoInfo(m.direcao, m.delta);
          return "<tr><td>" + esc(m.rotulo) + "</td><td><strong>" + esc(valorFmt(m.valor) || "—") + "</strong></td>" +
            '<td class="' + di.cls + '"><strong>' + di.seta + " " + esc(sinalFmt(m.delta) || "—") + "</strong></td>" +
            '<td class="ref">' + esc([m.unidade, m.referencia].filter(tem).join(" · ") || "—") + "</td></tr>";
        }).join("") + "</tbody></table></div>" +
        '<p class="nota">▲/▼ indicam a direção do movimento no fechamento; a leitura para o cliente está no veredito e na matriz de alocação.</p>'
      : ausenciaBloco("Fechamento anterior fora da leitura aprovada."),
    "mudou");

  const agenda = Array.isArray(d.agenda) ? d.agenda : [];
  const linhaAgenda = e =>
    "<tr><td>" + esc(rotuloDataAgenda(e.data, d.gerado_em)) +
      (tem(e.hora) && e.hora !== "—" ? '<span class="sub">' + esc(e.hora) + "</span>" : "") + "</td>" +
    '<td style="text-align:left">' + esc(e.evento) + '<span class="sub">' + esc([e.regiao, e.fonte].filter(tem).join(" · ")) + "</span></td>" +
    "<td>" + badgeImpacto(e.impacto) + "</td>" +
    "<td>" + esc(valorFmt(e.anterior) || "—") +
      (tem(e.anterior) && e.anterior !== "—" ? '<span class="sub">anterior (observado)</span>' : "") + "</td>" +
    "<td>" + esc(valorFmt(e.expectativa) || "—") +
      (tem(e.expectativa) && e.expectativa !== "—" ? '<span class="sub">expectativa, não fato</span>' : "") + "</td></tr>";
  h += painel("c5", "Agenda com hora", "O que sai e quando",
    agenda.length ? agenda.length + " eventos" : "",
    agenda.length
      ? '<div class="tbl-wrap"><table class="tbl-larga"><thead><tr><th>Quando</th><th>Evento</th><th>Impacto</th><th>Anterior</th><th>Expectativa</th></tr></thead><tbody>' +
        agenda.slice(0, 6).map(linhaAgenda).join("") + "</tbody></table></div>" +
        (agenda.length > 6
          ? '<div id="agenda-completa" hidden><div class="tbl-wrap"><table><tbody>' +
            agenda.slice(6).map(linhaAgenda).join("") + "</tbody></table></div></div>" +
            '<button class="btn expandir" id="btn-agenda" aria-expanded="false">Ver agenda completa (' + agenda.length + " eventos)</button>"
          : "") +
        '<p class="nota">Horário de Brasília. Sem consenso comparável, a expectativa fica vazia — nada é inventado.</p>'
      : ausenciaBloco("Agenda fora da leitura aprovada."),
    "agenda");

  /* 3 · overnight resumido + completo */
  const over = Array.isArray(d.overnight) ? d.overnight : [];
  if (over.length) {
    const chave = /s&p|nasdaq|ust 10|vix|brent|nikkei|stoxx|dxy/i;
    let resumo = over.filter(o => chave.test(o.ativo || ""));
    if (resumo.length < 6) resumo = resumo.concat(over.filter(o => !resumo.includes(o))).slice(0, 8);
    resumo = resumo.slice(0, 8);
    const linhaOver = o => {
      const di = direcaoInfo(null, typeof o.variacao_pct === "number" ? o.variacao_pct : null);
      return "<tr><td>" + esc(o.ativo) + "</td><td>" +
        (tem(o.valor) ? "<strong>" + esc(valorFmt(o.valor)) + "</strong>" : '<span class="mut">só variação</span>') + "</td>" +
        '<td class="' + di.cls + '"><strong>' + di.seta + " " + esc(sinalFmt(o.variacao_pct, 2, "%") || "—") + "</strong></td>" +
        '<td class="ref">' + esc(o.referencia || "—") + "</td></tr>";
    };
    const grupos = [];
    over.forEach(o => {
      let g = grupos.find(x => x.nome === (o.grupo || "Outros"));
      if (!g) { g = {nome: o.grupo || "Outros", itens: []}; grupos.push(g); }
      g.itens.push(o);
    });
    h += painel("c12", "Mundo datado", "Overnight global",
      '<span class="selo">SNAPSHOT DA COLETA · SEM TEMPO REAL</span>',
      (tem(d.overnight_leitura) ? '<p class="leitura" style="border:none;margin:0 0 10px;padding:0">' + esc(d.overnight_leitura) + "</p>" : "") +
      '<div class="overnight-resumo">' +
        [resumo.slice(0, Math.ceil(resumo.length / 2)), resumo.slice(Math.ceil(resumo.length / 2))]
          .filter(parte => parte.length)
          .map(parte => '<div class="tbl-wrap"><table><thead><tr><th>Ativo (resumo)</th><th>Valor</th><th>Variação</th><th>Referência</th></tr></thead><tbody>' +
            parte.map(linhaOver).join("") + "</tbody></table></div>").join("") +
      "</div>" +
      '<div id="overnight-completo" hidden><div class="overnight-grupos">' +
        grupos.map(g => '<div class="overnight-grupo"><h3>' + esc(g.nome) + '</h3><div class="tbl-wrap"><table><tbody>' +
          g.itens.map(o => {
            const di = direcaoInfo(null, typeof o.variacao_pct === "number" ? o.variacao_pct : null);
            return "<tr><td>" + esc(o.ativo) + '<span class="sub">' + esc(o.referencia || "") + "</span></td><td>" +
              (tem(o.valor) ? esc(valorFmt(o.valor)) : '<span class="mut">só variação</span>') + "</td>" +
              '<td class="' + di.cls + '"><strong>' + esc(sinalFmt(o.variacao_pct, 2, "%") || "—") + "</strong></td></tr>";
          }).join("") + "</tbody></table></div></div>").join("") +
      "</div></div>" +
      '<button class="btn expandir" id="btn-overnight" aria-expanded="false">Ver overnight completo (' + over.length + " ativos)</button>" +
      '<p class="nota">Cada linha carrega a própria data de referência (fechamento ou snapshot da coleta). Não é cotação ao vivo e não deve ser lido como tal na conversa com o cliente.</p>',
      "overnight");
  } else {
    h += painel("c12", "Mundo datado", "Overnight global", "",
      ausenciaBloco("Overnight fora da leitura aprovada.", "Sem snapshot datado, não mostramos o mundo de ontem como se fosse o de hoje."), "overnight");
  }

  /* 4 · grade de indicadores */
  const inds = Array.isArray(d.indicadores) ? d.indicadores : [];
  if (inds.length) {
    const grupos = [];
    inds.forEach(i => {
      let g = grupos.find(x => x.nome === (i.grupo || "Indicadores"));
      if (!g) { g = {nome: i.grupo || "Indicadores", itens: []}; grupos.push(g); }
      g.itens.push(i);
    });
    h += '<h2 class="grupo-titulo" id="grade"><span>▸</span> Grade de indicadores — identidade fixa, ausência no próprio quadro</h2>';
    grupos.forEach(g => {
      h += '<h3 class="grupo-titulo">' + esc(g.nome) + "</h3>" + '<div class="tiles">' +
        g.itens.map(i => {
          if (!tem(i.valor) || String(i.valor).trim() === "—" || String(i.valor).trim() === "-") {
            return '<article class="tile tile-ausente" id="ind-' + slug(i.nome) + '"><label>' + esc(i.nome) + "</label>" +
              "<b>Fora da leitura aprovada</b>" +
              (tem(i.significado) ? '<p class="tile-sig">' + esc(i.significado) + "</p>" : "") +
              '<p class="tile-fonte">ausência declarada · sem estimativa</p></article>';
          }
          return '<article class="tile" id="ind-' + slug(i.nome) + '"><label>' + esc(i.nome) + "</label>" +
            "<b>" + esc(valorFmt(i.valor)) + "</b>" +
            (tem(i.delta) ? '<span class="tile-delta mut">' + esc(sinalFmt(i.delta)) + "</span>" : "") +
            (tem(i.significado) ? '<p class="tile-sig">' + esc(i.significado) + "</p>" : "") +
            '<p class="tile-fonte">' + esc([i.fonte, i.referencia].filter(tem).join(" · ") || "fonte não informada") + "</p></article>";
        }).join("") + "</div>";
    });
  }

  /* 5 · curva + Focus */
  h += painel("c7", "Curva de juros", "Prefixada, IPCA+ e breakeven",
    tem((d.curva || {}).data) ? esc(d.curva.data) : "",
    curvaSVG(d.curva) +
    '<p class="nota">Breakeven = inflação implícita pela equação de Fisher entre prefixada e IPCA+ do mesmo prazo. Acima do breakeven, o IPCA+ ganha do prefixado; abaixo, o contrário. Não é previsão de inflação.</p>',
    "curva");
  h += painel("c5", "Expectativa, não fato", "Boletim Focus (resumo)",
    tem((d.focus || {}).boletim) ? "boletim " + esc(d.focus.boletim) : "",
    focusTabela(d.focus) +
    '<p class="nota">Mediana das expectativas de mercado e revisão em 4 semanas (pp). Expectativa pode errar — o realizado é o que entra no veredito.</p>',
    "focus");

  /* 6 · conversa pronta + notícias lado a lado */
  const noticias = Array.isArray(d.noticias) ? d.noticias.slice(0, 5) : [];
  h += conversaPainel(d.conversa, noticias.length ? "c7" : "c12");
  if (noticias.length) {
    h += painel("c5", "Contexto", "Notícias para a conversa", "manchete + resumo",
      '<ul class="noticias">' + noticias.map(n =>
        "<li>" + '<p class="n-meta">' +
          (tem(n.tema) ? '<span class="n-tema">' + esc(n.tema) + "</span>" : "") +
          "<span>" + esc([n.fonte, n.data].filter(tem).join(" · ")) + "</span></p>" +
          '<p class="n-titulo">' + (tem(n.url) ? '<a href="' + esc(n.url) + '" target="_blank" rel="noopener noreferrer">' + esc(n.titulo) + "</a>" : esc(n.titulo)) + "</p>" +
          (tem(n.resumo) ? '<p class="n-resumo">' + esc(n.resumo) + "</p>" : "") + "</li>").join("") + "</ul>",
      "noticias");
  }
  return h;
}

function curvaSVG(curva) {
  const vs = curva && Array.isArray(curva.vertices) ? curva.vertices.filter(v => tem(v.anos)) : [];
  if (vs.length < 2) return ausenciaBloco("Curva fora da leitura aprovada.", "Sem vértices suficientes, nenhum gráfico é desenhado.");
  const W = 720, H = 290, m = {t: 14, r: 16, b: 30, l: 46};
  const series = [
    {campo: "prefixada", nome: "Prefixada", cor: "#4cc3d9", dash: ""},
    {campo: "ipca_mais", nome: "IPCA+ (juro real)", cor: "#e8a33d", dash: ""},
    {campo: "breakeven", nome: "Breakeven (inflação implícita)", cor: "#8b98a9", dash: ' stroke-dasharray="5 4"'}
  ].filter(s => vs.some(v => tem(v[s.campo])));
  const valores = [];
  series.forEach(s => vs.forEach(v => { const n = parseNum(v[s.campo]); if (isFinite(n)) valores.push(n); }));
  if (!valores.length) return ausenciaBloco("Curva fora da leitura aprovada.", "Vértices sem valor numérico, nenhum gráfico é desenhado.");
  let min = Math.floor(Math.min.apply(null, valores));
  let max = Math.ceil(Math.max.apply(null, valores));
  if (max - min < 4) { min -= 1; max += 1; }
  max += (4 - ((max - min) % 4)) % 4; /* fecha múltiplo de 4 sem loop */
  const xMax = Math.max.apply(null, vs.map(v => Number(v.anos)));
  const X = anos => m.l + (Number(anos) / xMax) * (W - m.l - m.r);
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
  const linhas = focus && Array.isArray(focus.linhas) ? focus.linhas : [];
  if (!linhas.length) return ausenciaBloco("Focus fora da leitura aprovada.");
  return '<div class="tbl-wrap"><table><thead><tr><th>Indicador (expectativa)</th><th>Ano</th><th>Mediana</th><th>Revisão 4 sem.</th></tr></thead><tbody>' +
    linhas.map(l => {
      let cls = "mut";
      const rev = typeof l.revisao_4sem === "number" ? l.revisao_4sem
        : parseFloat(String(l.revisao_4sem || "").replace(",", "."));
      if (!isNaN(rev) && rev !== 0) {
        const bomSeSobe = /pib|atividade|investimento/i.test(l.indicador || "");
        cls = (rev > 0) === bomSeSobe ? "up" : "dn";
      }
      const med = valorFmt(l.mediana);
      const sufixo = tem(med) && !/%/.test(med) && !/cambio|câmbio|dólar|dolar/i.test(l.indicador || "") ? "%" : "";
      return "<tr><td>" + esc(l.indicador) + "</td><td>" + esc(l.ano) + "</td><td><strong>" +
        esc(med || "—") + sufixo +
        '</strong></td><td class="' + cls + '">' +
        esc((sinalFmt(l.revisao_4sem, 2, " pp") || "—") +
          (typeof l.revisao_4sem === "string" && tem(l.revisao_4sem) && !/pp|%/.test(l.revisao_4sem) ? " pp" : "")) +
        "</td></tr>";
    }).join("") + "</tbody></table></div>";
}

const PERFIS = [
  ["conservador", "Conservador"], ["moderado", "Moderado"], ["arrojado", "Arrojado"],
  ["reuniao", "Pauta de reunião"], ["pergunta", "Pergunta para abrir a conversa"]
];
function conversaPainel(conversa, cls) {
  const c = conversa || {};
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
  const c = (DADOS || {}).conversa || {};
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
  const secoes = ((d.brasil || {}).secoes || []).filter(s => tem(s.titulo));
  if (!secoes.length) {
    return '<section class="panel c12">' + ausenciaBloco("Biblioteca Brasil fora da leitura aprovada.") + "</section>";
  }
  let h = '<section class="panel c12 veredito"><span class="kicker">Brasil em detalhe</span>' +
    '<p class="leitura" style="border:none;margin-top:4px;padding-top:0">Aprofundamento da leitura do dia: inflação subjacente, atividade, fiscal, externo e crédito — ' +
    'cada linha com valor observado, referência e fonte. Expectativa (Focus) fica rotulada como expectativa; o que não passou na auditoria aparece como ausência, não como estimativa.</p></section>';
  secoes.forEach(s => {
    const linhas = Array.isArray(s.linhas) ? s.linhas : [];
    h += painel(secoes.length === 1 ? "c12" : "c6", "Brasil", s.titulo, linhas.length ? linhas.length + " séries" : "",
      linhas.length
        ? '<div class="tbl-wrap"><table><thead><tr><th>Série (observado)</th><th>Valor</th><th>Leitura</th><th>Ref. · fonte</th></tr></thead><tbody>' +
          linhas.map(l => "<tr><td>" + esc(l.rotulo) + "</td><td>" +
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
  const a = d.alocacao || {};
  let h = "";
  const matriz = Array.isArray(a.matriz) ? a.matriz : [];
  h += painel("c12", "Decisão por classe", "Matriz de alocação",
    tem((d.veredito || {}).regime) ? "regime: " + esc(d.veredito.regime) : "",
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

  const perfis = Array.isArray(a.traducao_perfil) ? a.traducao_perfil.filter(p => tem(p.perfil) || tem(p.leitura)) : [];
  if (perfis.length) {
    h += painel("c12", "Tradução por perfil", "O que a matriz significa para cada cliente", "",
      '<div class="tbl-wrap"><table><tbody>' + perfis.map(p =>
        "<tr><td><strong>" + esc(p.perfil || "Perfil") + '</strong></td><td style="text-align:left">' +
        esc(p.leitura || p.texto || "—") + "</td></tr>").join("") + "</tbody></table></div>",
      "traducao-perfil");
  }
  const retornos = (Array.isArray(a.retornos) ? a.retornos : [])
    .map(r => ({ativo: r.ativo, fonte: r.fonte,
      retorno_12m: typeof r.retorno_12m === "number" ? r.retorno_12m
        : parseFloat(String(r.retorno_12m || "").replace("%", "").replace(",", "."))}))
    .filter(r => tem(r.retorno_12m) && !isNaN(r.retorno_12m));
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
          (v >= 0 ? "var(--up)" : "var(--dn)") + '"></span>' +
          '<span style="position:absolute;left:' + zero + '%;top:0;bottom:0;width:1px;background:var(--line)"></span></span>' +
          '<span class="barra-val ' + (v >= 0 ? "up" : "dn") + '">' + esc(sinalFmt(v, 1, "%")) + "</span></div>";
      }).join("") + "</div>" +
      '<p class="nota">Retorno acumulado de 12 meses até o fechamento da leitura. IPCA entra como régua: abaixo dele, o cliente perdeu poder de compra.</p>',
      "retornos");
  }

  const tesouro = Array.isArray(a.tesouro) ? a.tesouro : [];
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
  const equiv = Array.isArray(a.cdi_equivalencia) ? a.cdi_equivalencia : [];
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
  const s = a.simulador || {};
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
        '<input type="number" id="sim-inflacao" step="0.1" min="0" max="20" value="' + esc(tem(s.ipca_12m) ? Math.round(s.ipca_12m * 100) / 100 : 4.5) + '">' +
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
  const s = ((DADOS.alocacao || {}).simulador) || {};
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
    const cdi = Math.max(0, (Number(s.cdi_aa) || 0) + cenario);
    const selic = Math.max(0, (Number(s.selic) || 0) + cenario);
    const produtos = [
      {nome: "CDB " + pctCDB + "% do CDI", taxa: cdi * pctCDB / 100, tributado: true},
      {nome: "LCI/LCA 90% do CDI (isento)", taxa: cdi * 0.90, tributado: false},
      {nome: "Tesouro Selic", taxa: Math.max(0, selic - 0.20), tributado: true, obs: "Selic − custódia 0,20%"},
      {nome: "Tesouro Prefixado ~5 anos", taxa: tem(s.prefixado_5a) ? Number(s.prefixado_5a) : 0, tributado: true},
      {nome: "Tesouro IPCA+ ~5 anos",
       taxa: tem(s.ipca_mais_5a) ? ((1 + inflacao / 100) * (1 + Number(s.ipca_mais_5a) / 100) - 1) * 100 : 0,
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
      '<td class="up"><strong>+' + moedaBR(l.ganho) + "</strong></td>" +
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
  const a = d.auditoria || {};
  const bases = (Array.isArray(a.bases) ? a.bases : []).slice()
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
  const ausencias = Array.isArray(d.ausencias) ? d.ausencias.filter(x => tem(x.secao) || tem(x.motivo)) : [];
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
      ? '<p class="nota">' + d.notas.map(n => esc(n)).join(" ") + "</p>" : ""),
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
  ligarConversa();
  ligarSimulador();
  if (ancoraPendente) focarAncora();
  else window.scrollTo(0, 0);
}
window.addEventListener("hashchange", renderizar);
carregar();
