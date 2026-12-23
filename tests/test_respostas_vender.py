"""Respostas pro cliente + O que vender hoje (21/12/2026).

Regressão central: frase/resposta é gerada dos números da edição —
mudou o número, muda o texto (texto fixo apodrece). E a ordem do
dia é leitura de cenário com gatilho, nunca recomendação.
"""
import copy
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_JS = ROOT / "front" / "app.js"
INDEX = ROOT / "front" / "index.html"

HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const code = fs.readFileSync(process.argv[2], "utf8");
const dados = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const el = () => ({innerHTML: "", textContent: "", className: "",
  classList: {toggle() {}}, querySelectorAll: () => [], scrollIntoView() {}});
const ctx = {console, URLSearchParams, Intl, Date, JSON, Math, Number,
  String, Array, Object, Set, Map, Promise,
  document: {querySelector: () => el(), querySelectorAll: () => [], title: ""},
  window: {addEventListener() {}, scrollTo() {}},
  location: {hash: "#brasil", search: ""}, navigator: {},
  sessionStorage: {_: {}, getItem(k) { return this._[k] || null; },
    setItem(k, v) { this._[k] = v; }, removeItem(k) { delete this._[k]; }},
  fetch: async () => { throw new Error("offline"); }};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(code + `;globalThis.__ = {telaBrasil, telaAlocacao,
  respostasCliente, prateleira, montador, aplicarPrefillMontador,
  faixaCurta, moedaSinal};`, ctx);
const out = {
  brasil: ctx.__.telaBrasil(dados),
  alocacao: ctx.__.telaAlocacao(dados),
  frases: ctx.__.respostasCliente(dados).map((c) => c.frase),
  perguntas: ctx.__.respostasCliente(dados).map((c) => c.pergunta),
  ordem: ctx.__.prateleira(dados).itens.map((i) => i.id),
  faixaMoeda: ctx.__.faixaCurta("R$ -260,1 bi", "R$ 111,2 bi"),
  moedaAntiga: ctx.__.moedaSinal("R$ -35,9 bi"),
};
ctx.sessionStorage.setItem("montador-prefill",
  JSON.stringify({objetivo: "realocacao", tipo: "inflacao"}));
ctx.__.aplicarPrefillMontador();
out.prefill = {objetivo: ctx.__.montador.objetivo, tipo: ctx.__.montador.tipo};
console.log(JSON.stringify(out));
"""


def edicao():
    """Edição sintética mínima no schema real do dados.json."""
    ind = lambda nome, valor, **kw: {"nome": nome, "valor": valor, **kw}
    return {
        "gerado_em": "2026-12-21T22:24:13-03:00",
        "indicadores": [
            ind("IPCA 12 meses", "4,82%", referencia="11/2026", barra=66),
            ind("Meta Selic", "13,75% a.a.", referencia="21/12/2026",
                referencia_detalhe="nesse nível desde 17/09/2026"),
            ind("Dívida bruta", "83,3% do PIB", referencia="10/2026", barra=98,
                referencia_detalhe="+5,4 p.p. em 12 meses"),
            ind("Primário 12m gov. central", "R$ -35,9 bi", referencia="10/2026"),
            ind("ANBIMA 10a", "14,16% a.a.", referencia="18/12/2026",
                delta="sem pregão anterior na base"),
            ind("PIB t/t", "-0,4% t/t", referencia="09/2026", barra=2),
            ind("IBC-Br mensal", "0,12%", referencia="10/2026"),
            ind("Desemprego PNAD", "5,1%", referencia="ago-set-out 2026", barra=2),
            ind("Inadimplência total", "5,1%", referencia="10/2026", barra=98,
                delta="+0,11 p.p. vs ant."),
            ind("Juros às famílias (PF)", "38,4% a.a.", referencia="10/2026"),
            ind("Crédito / PIB", "55,2% do PIB", referencia="10/2026",
                delta="-0,01 p.p. vs ant."),
            ind("PTAX venda", "R$ 5,6753", referencia="21/12/2026",
                leitura="Dólar oficial em R$ 5,6753 (-1,61% na semana (vs 14/12))"),
            ind("UST 10a", "5,01%", referencia="21/12/2026", barra=94),
            ind("Diferencial BR–EUA 10a", "918 bp", referencia="18/12/2026", barra=2),
        ],
        "focus": {"boletim": "18/12/2026", "linhas": [
            {"indicador": "IPCA (%)", "ano": 2027, "mediana": "5,38",
             "revisao_9sem": "+1,06",
             "sequencia": {"semanas": 9, "sobe": 8, "cai": 0}},
            {"indicador": "Selic fim de ano (%)", "ano": 2026, "mediana": "13,75",
             "revisao_9sem": "+0,50", "sequencia": {"semanas": 9, "sobe": 2}},
            {"indicador": "Selic fim de ano (%)", "ano": 2027, "mediana": "12,75",
             "revisao_9sem": "+0,75", "sequencia": {"semanas": 9, "sobe": 3}},
        ]},
        "agenda": [
            {"evento": "IPCA-15 (IBGE)", "data": "23/12/2026", "hora": "09:00",
             "anterior_curto": "0,22%",
             "expectativa_curta": "0,70% · Focus IPCA cheio (não é consenso da prévia)"},
            {"evento": "Desemprego PNAD Contínua (IBGE)", "data": "29/12/2026"},
        ],
        "brasil": {"secoes": [
            {"titulo": "Preços e inflação subjacente", "linhas": [
                {"rotulo": "Núcleo EX0", "valor": "4,48%",
                 "delta": "mês 0,06% · 3m anualizado 2,42%",
                 "referencia": "11/2026", "fonte": "Banco Central"},
                {"rotulo": "Núcleo P55", "valor": "4,65%",
                 "delta": "mês 0,30% · 3m anualizado 4,03%",
                 "referencia": "11/2026", "fonte": "Banco Central"},
            ]},
            {"titulo": "Atividade e trabalho", "linhas": [
                {"rotulo": "Confiança FGV — Confiança da Indústria (ICI)",
                 "valor": "91,4 pts", "delta": "+0,4 pts vs mês anterior",
                 "referencia": "11/2026", "fonte": "FGV IBRE"},
                {"rotulo": "Confiança FGV — Confiança do Comércio (ICOM)",
                 "valor": "74,9 pts", "delta": "-8,2 pts vs mês anterior",
                 "referencia": "11/2026", "fonte": "FGV IBRE"},
            ]},
            {"titulo": "Fiscal e crédito", "linhas": [
                {"rotulo": "Dívida bruta", "valor": "83,3% do PIB",
                 "delta": "+5,4 p.p. em 12m", "referencia": "10/2026",
                 "fonte": "BCB"},
            ]},
            {"titulo": "Setor externo", "linhas": [
                {"rotulo": "Transações correntes 12m", "valor": "US$ -61,8 bi",
                 "delta": "", "referencia": "11/2026", "fonte": "Banco Central"},
                {"rotulo": "Investimento direto no país 12m",
                 "valor": "US$ 91,3 bi", "delta": "", "referencia": "11/2026",
                 "fonte": "Banco Central"},
                {"rotulo": "Reservas internacionais (liquidez)",
                 "valor": "US$ 359,8 bi", "delta": "", "referencia": "11/2026",
                 "fonte": "Banco Central"},
            ]},
            {"titulo": "Juros reais e expectativas", "linhas": [
                {"rotulo": "Juro real esperado (Selic menos inflação esperada)",
                 "valor": "7,87% a.a.", "delta": "", "referencia": "",
                 "fonte": "Selic × Focus (BCB)"},
            ]},
        ]},
        "curva": {"data": "18/12/2026", "vertices": [], "explicacao": ""},
        "alocacao": {
            "matriz": [
                {"classe": "Pós-fixados", "leitura": "favorece",
                 "preco": "CDI a.a. 13,65%", "evidencia": "Selic 13,75%",
                 "gatilho": "Vira se a Selic cair abaixo de dois dígitos."},
                {"classe": "Prefixados", "leitura": "pede cautela",
                 "preco": "Pré 5 anos", "evidencia": "dívida subindo",
                 "gatilho": "Melhora se a dívida parar de subir."},
                {"classe": "Tesouro IPCA+", "leitura": "neutro",
                 "preco": "IPCA + 7,42%", "evidencia": "IPCA 12m 4,8%",
                 "gatilho": "Pressão fiscal cai se a dívida inverter."},
                {"classe": "Crédito privado", "leitura": "pede cautela",
                 "preco": "CDI/IPCA + prêmio", "evidencia": "inadimplência 5,1%",
                 "gatilho": "Melhora se a inadimplência voltar a <4,0%."},
            ],
            "retornos": [
                {"ativo": "CDI (pós-fixado)", "retorno_12m": "+14,08%",
                 "fonte": "BCB/B3"},
                {"ativo": "CDI acima da inflação em 12m", "retorno_12m": "+8,84%",
                 "fonte": "cálculo próprio"},
                {"ativo": "IPCA 12m (inflação, p/ comparar)",
                 "retorno_12m": "+4,82%", "fonte": "IBGE"},
            ],
            "tesouro": [
                {"titulo": "Tesouro Prefixado", "tipo": "prefixada",
                 "vencimento": "01/01/2029", "taxa": "13,60%"},
                {"titulo": "Tesouro Prefixado", "tipo": "prefixada",
                 "vencimento": "01/01/2032", "taxa": "14,01%"},
                {"titulo": "Tesouro IPCA+ com Juros Semestrais",
                 "tipo": "real s/ IPCA", "vencimento": "15/08/2032",
                 "taxa": "7,42%"},
            ],
            "tesouro_todos": [],
            "tesouro_referencia": "18/12/2026",
            "simulador": {"selic": 13.75, "cdi_aa": 13.65,
                          "prefixado_5a": 13.9782, "ipca_mais_5a": 7.4116,
                          "ipca_12m": 4.8164, "ipca_focus_proximo_ano": 5.3765,
                          "cdi_12m_passado": 14.0802},
            "cdi_equivalencia": [
                {"produto": "CDB p/ empatar LCI/LCA 90% do CDI (até 180 dias)",
                 "percentual_cdi": "116,1% do CDI",
                 "liquido": "IR 22,5% sobre o rendimento (regra geral)"},
                {"produto": "CDB p/ empatar LCI/LCA 100% do CDI (até 180 dias)",
                 "percentual_cdi": "129,0% do CDI",
                 "liquido": "IR 22,5% sobre o rendimento (regra geral)"},
            ],
            "traducao_perfil": [
                {"perfil": "Conservador (renda fixa)",
                 "leitura": "Pós-fixados: favorece"},
            ],
        },
        "veredito": {"juro_real_ex_ante": "7,87% a.a."},
    }


def render(tmp_path, dados):
    fixture = tmp_path / "edicao.json"
    harness = tmp_path / "harness.js"
    fixture.write_text(json.dumps(dados), encoding="utf-8")
    harness.write_text(HARNESS, encoding="utf-8")
    proc = subprocess.run(
        ["node", str(harness), str(APP_JS), str(fixture)],
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_seis_perguntas_com_frase_e_detalhe(tmp_path):
    out = render(tmp_path, edicao())
    assert out["perguntas"] == [
        "A inflação vai cair?", "A Selic cai quando?",
        "O governo está gastando demais?", "A economia está parando?",
        "Crédito está perigoso?", "E o dólar? O Brasil está bem lá fora?"]
    assert out["brasil"].count("resp-card") == 6
    assert out["brasil"].count("Copiar frase") == 6
    assert out["brasil"].count("Muda a leitura se") == 6
    assert out["brasil"].count("<details") >= 6  # detalhe atrás de clique
    assert "4,82%" in out["frases"][0] and "5,38%" in out["frases"][0]
    assert ">—<" not in out["brasil"]  # ausência sem travessão vazio
    assert "▼ -1,61%" in out["brasil"]  # dólar caiu na semana: sinal certo


def test_frase_muda_com_o_numero(tmp_path):
    antes = render(tmp_path, edicao())
    dados = edicao()
    for t in dados["indicadores"]:
        if t["nome"] == "IPCA 12 meses":
            t["valor"] = "2,90%"
        if t["nome"] == "Meta Selic":
            t["valor"] = "9,50% a.a."
        if t["nome"] == "Dívida bruta":
            t["valor"] = "70,0% do PIB"
            t["referencia_detalhe"] = "-1,2 p.p. em 12 meses"
            t["barra"] = 30
    dados["focus"]["linhas"][0]["mediana"] = "3,10"
    dados["focus"]["linhas"][0]["revisao_9sem"] = "-0,40"
    dados["alocacao"]["simulador"]["cdi_aa"] = 9.40
    dados["alocacao"]["simulador"]["selic"] = 9.50
    depois = render(tmp_path, dados)
    assert depois["frases"][0] != antes["frases"][0]
    assert "2,90%" in depois["frases"][0] and "3,10%" in depois["frases"][0]
    assert "abaixo do teto" in depois["frases"][0]
    assert "9,50%" in depois["frases"][1]
    assert "70,0% do PIB" in depois["frases"][2]
    assert "caiu 1,2 p.p." in depois["frases"][2]


def test_ordem_e_leitura_de_cenario_nao_recomendacao(tmp_path):
    out = render(tmp_path, edicao())
    texto = out["alocacao"].lower()
    assert "não é recomendação" in texto
    assert "quem recomenda é você" in texto
    assert "leitura de cenário" in texto
    assert "recomendamos" not in texto
    assert "compre" not in texto
    # ordem única: 4 tipos na ordem + isento fora, comparação líquida
    assert out["alocacao"].count("prat-row") == 6  # header + 4 + isento fora
    assert "Prateleira por tipo" not in out["alocacao"]
    assert "fora da ordem · comparação líquida" in out["alocacao"]
    ranking = out["alocacao"].split("cenário de 12 meses a partir da edição")[0]
    for nome in ("Pós-fixado", "IPCA+", "Prefixado", "Crédito privado",
                 "Isento (LCI/LCA)"):
        assert ranking.count(f"<b>{nome}</b>") == 1, nome
    assert ranking.count("Muda a leitura se") == 5  # gatilho em cada linha
    assert ranking.count("btn-montador") >= 5  # principal + chips de objetivo
    assert "Fora da ordem · comportamento a evitar" in out["alocacao"]
    assert "hipótese declarada" in texto
    # equivalência só na tabela, sem repetir o número na linha do isento
    assert out["alocacao"].count("116,1% do CDI") == 1
    # prazo rotulado: 7,42% vencimento 2032 no ranking x 7,41% 5 anos
    assert "vencimento 2032" in ranking
    assert "IPCA+ de 5 anos na curva" in out["alocacao"]
    assert "prazo diferente do Tesouro vencimento 2032" in out["alocacao"]
    # detalhe atrás de clique: matriz/tesouro fora da face
    assert "<details" in out["alocacao"]
    assert "Matriz completa por classe" in out["alocacao"]


def test_ordem_muda_com_a_matriz(tmp_path):
    dados = edicao()
    for m in dados["alocacao"]["matriz"]:
        if m["classe"] == "Pós-fixados":
            m["leitura"] = "pede cautela"
        if m["classe"] == "Prefixados":
            m["leitura"] = "favorece"
    out = render(tmp_path, dados)
    ordem_html = out["alocacao"].split("Taxas travadas hoje")[0]
    assert ordem_html.index("Prefixado") < ordem_html.index("Pós-fixado")


def test_frase_sem_final_generico(tmp_path):
    """Final de frase é mecanismo fato→bolso com número, não frase dourada."""
    out = render(tmp_path, edicao())
    todas = " ".join(out["frases"])
    for generico in ("É esse conjunto que paga", "segue pagando o que paga",
                     "precifica a taxa que você vê", "pagar o que paga"):
        assert generico not in todas
    assert "segura a inflação de serviços" in out["frases"][3]
    assert "13,65%" in out["frases"][3]  # CDI na frase da economia
    assert "exige taxa longa alta" in out["frases"][5]
    assert "US$ 359,8 bi" in out["frases"][5] and "5,01%" in out["frases"][5]


def test_botao_montador_preenche_objetivo_e_tipo(tmp_path):
    out = render(tmp_path, edicao())
    assert 'data-objetivo="saldo_parado" data-tipo="pos"' in out["alocacao"]
    assert 'data-objetivo="realocacao" data-tipo="inflacao"' in out["alocacao"]
    assert 'data-objetivo="captacao" data-tipo="pre"' in out["alocacao"]
    assert out["prefill"] == {"objetivo": "realocacao", "tipo": "inflacao"}


def test_ausencia_omite_card_sem_inventar(tmp_path):
    dados = copy.deepcopy(edicao())
    dados["indicadores"] = [t for t in dados["indicadores"]
                            if t["nome"] not in ("PTAX venda",
                                                 "Inadimplência total")]
    out = render(tmp_path, dados)
    assert len(out["perguntas"]) == 4
    assert ">—<" not in out["brasil"]


def test_rotulos_novos_rotas_antigas():
    html = INDEX.read_text(encoding="utf-8")
    assert 'href="#brasil" data-rota="brasil">Respostas pro cliente<' in html
    assert 'href="#alocacao" data-rota="alocacao">O que vender hoje<' in html


def test_v3_faixa_com_escala_e_sem_regua_inventada(tmp_path):
    dados = edicao()
    for t in dados["indicadores"]:
        if t["nome"] == "Dívida bruta":
            t["contexto"] = ("Percentil 99 desde nov/2021 (janela de 5 anos): "
                             "faixa de 71,4% do PIB a 83,3% do PIB.")
        if t["nome"] == "Diferencial BR–EUA 10a":
            t["contexto"] = ("Percentil 1 desde nov/2025 (janela de 13 meses "
                             "(base curta)): faixa de 918 bp a 1.033 bp.")
    out = render(tmp_path, dados)
    # faixa com escala e janela, bp virando p.p. na face
    assert "faixa 71,4–83,3% do PIB" in out["brasil"]
    assert "janela de 5 anos" in out["brasil"]
    assert "9,18–10,33 p.p." in out["brasil"]
    assert "(18/12/2026)" in out["brasil"]  # diferencial datado
    # causalidade do dolar: cobre 1,5 vez, nao "falta pouco"
    assert "cobre 1,5 vez o déficit" in out["frases"][5]
    assert "falta pouco" not in out["frases"][5]
    # gatilho da matriz com limiar inventado nao vai pra face
    for regua in ("dois dígitos", "<4,0%", "patamares de atenção"):
        assert regua not in out["alocacao"]
    # titulo com cupom rotulado e cenario liquido comparavel
    assert "com juros semestrais" in out["alocacao"]
    assert "líquido de IR em 12 meses" in out["alocacao"]
    # Brasil tambem leva ao montador pre-preenchido
    assert out["brasil"].count("btn-montador") == 6


def test_sem_compliance_na_face_brasil_alocacao(tmp_path):
    """21/12 23:57: linha aprovada do montador não bastou — sobrou
    compliance na face (Alocação/Brasil), "(breakeven)" como jargão,
    "R$ -35,9 bi"/faixa com sinal depois do R$, "1 meses", "1 vão
    contra". Face = fora de <details> (caixa didática de mecanismo
    pro assessor pode explicar; argumento/frase pronta, não)."""
    import re
    dados = edicao()
    dados["indicadores"].append(
        {"nome": "Breakeven 5a (Fisher)", "valor": "6,11%",
         "referencia": "18/12/2026", "barra": 80,
         "contexto": "Percentil 80 desde dez/2021 (janela de 5 anos): "
                     "faixa de 4,10% a 6,40%."})
    for t in dados["indicadores"]:
        if t["nome"].startswith("Primário"):
            t["contexto"] = ("Percentil 59 desde nov/2021 (janela de "
                             "5 anos): faixa de R$ -260,1 bi a "
                             "R$ 111,2 bi.")
    dados["alocacao"]["tesouro_todos"] = [
        {"titulo": "Tesouro Prefixado", "tipo": "prefixada",
         "vencimento": "01/01/2027", "taxa": "13,00%"}]
    out = render(tmp_path, dados)
    for tela in ("brasil", "alocacao"):
        face = re.sub(r"<details.*?</details>", "", out[tela],
                      flags=re.S)
        for banida in ("extrato oscila", "oscila no extrato",
                       "extrato cai", "até o vencimento",
                       "antes do vencimento", "se virar contra",
                       "(breakeven)", "do breakeven", "R$ -", "US$ -",
                       "1 meses", "1 vão contra"):
            assert banida not in face, (tela, banida)
    # Card inflação: número com referência humana, sem promessa.
    assert "inflação média de 6,11% ao ano" in out["brasil"]
    assert "média que empata pré e IPCA+" in out["brasil"]
    assert "o Focus acima é só para 2027" in out["brasil"]
    # Título de qualidade é linha do montador, não das abas.
    assert "título de qualidade" not in out["brasil"]
    assert "título de qualidade" not in out["alocacao"]
    assert "se o ciclo virar, quem travou ganha na marcação" in out["alocacao"]
    assert "realiza quando o ciclo virar, e o extrato" not in out["alocacao"]
    # Sinal antes da moeda, inclusive vindo de JSON antigo.
    assert "-R$ 35,9 bi" in out["brasil"]
    assert out["faixaMoeda"] == "-R$ 260,1–111,2 bi"
    assert out["moedaAntiga"] == "-R$ 35,9 bi"
    assert "-US$ 61,8 bi" in out["brasil"]
    # Concordância do prazo do Tesouro.
    assert "(1 mês)" in out["alocacao"]
    app = APP_JS.read_text(encoding="utf-8")
    assert 'contraDir === 1 ? "vai" : "vão"' in app
