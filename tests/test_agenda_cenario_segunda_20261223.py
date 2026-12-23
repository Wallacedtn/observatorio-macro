"""Frentes 2/3 (23/12/2026): cenário da agenda + bloco de segunda.

Agenda: evento futuro de alto impacto mostra acima/abaixo do
esperado com mecanismo do indicador (inflação→Selic/curva,
fiscal→prêmio/dólar, emprego com sinal certo), base declarada e
sem consenso inventado. Segunda: panorama semanal só com
magnitude e curva hoje vs 1 semana vs 1 mês só de série real —
janela sem observação declara "acumulando desde", sem número.
"""
import json
import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import exportar_front

ROOT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo("America/Sao_Paulo")


def test_cenario_por_indicador_e_base_declarada():
    c = exportar_front.agenda_cenario(
        "IPCA (IBGE)", "Brasil", "Alto", "0,70% · Focus de dez/26",
        "0,36%")
    assert c["base"] == "referencia"  # Focus não é consenso do dado
    assert "Selic" in c["acima"] and "curva" in c["acima"]
    assert "corte da Selic" in c["abaixo"]

    igp = exportar_front.agenda_cenario(
        "IGP-M (FGV)", "Brasil", "Alto", "0,29% · projeção Bradesco")
    assert igp["base"] == "projecao"
    assert "aluguel" in igp["acima"]  # canal do IGP-M, não genérico

    fiscal = exportar_front.agenda_cenario(
        "Resultado primário do Governo Central (Tesouro)", "Brasil",
        "Alto", "-R$ 9,2 bi · projeção Bradesco")
    assert fiscal["rotulo_acima"] == "Pior que o esperado"
    assert "prêmio" in fiscal["acima"] and "dólar" in fiscal["acima"]

    # Sem consenso público: base é o anterior, declarado.
    pim = exportar_front.agenda_cenario(
        "Indústria PIM (IBGE)", "Brasil", "Alto",
        "sem consenso público ainda", "-0,20%")
    assert pim["base"] == "anterior"
    # Sem consenso nem anterior: declara, não inventa comparável.
    fisc = exportar_front.agenda_cenario(
        "Estatísticas fiscais (BCB)", "Brasil", "Alto",
        "sem consenso público ainda")
    assert fisc["base"] == "sem_base"
    assert fisc["rotulo_acima"] == "Pior que o esperado"

    # Sinal do emprego: desemprego abaixo = emprego forte segura
    # o corte; Caged acima = vagas fortes, mesmo canal.
    pnad = exportar_front.agenda_cenario(
        "Desemprego PNAD Contínua (IBGE)", "Brasil", "Alto",
        "5,0% · projeção Bradesco/Genial", "5,1%")
    assert "segura o corte" in pnad["abaixo"]
    assert "abre espaço" in pnad["acima"] or "abrindo espaço" in pnad["acima"]
    caged = exportar_front.agenda_cenario(
        "Emprego formal Caged (MTE)", "Brasil", "Alto",
        "+26 mil · projeção Bradesco")
    assert "segurando o corte" in caged["acima"]

    # Ata não tem número: cenário é o tom.
    ata = exportar_front.agenda_cenario(
        "Ata do FOMC (Fed)", "EUA", "Alto", "sem número: tom do Fed")
    assert ata["rotulo_acima"] == "Tom duro"
    assert "dólar" in ata["acima"]

    # Médio não ganha cenário (poucos itens, sem poluir) e nenhum
    # texto promete direção de preço como certeza.
    assert exportar_front.agenda_cenario(
        "Focus (expectativas)", "Brasil", "Médio") == {}
    for cen in (c, igp, fiscal, pim, pnad, caged, ata):
        junto = cen["acima"] + cen["abaixo"]
        assert "tende" in junto or "abre espaço" in junto \
            or "segura" in junto or "sustenta" in junto


def test_cenario_so_futuro_divulgado_tem_resultado():
    exp = exportar_front.Exportador(
        ROOT, datetime(2026, 12, 23, 11, 0, tzinfo=TZ))
    base = {"evento": "IPCA-15 (IBGE)", "regiao": "Brasil",
            "impacto": "Alto", "expectativa_curta": "0,67% · consenso",
            "anterior_curto": "0,22%"}
    futuro = exp._finaliza_agenda_item(dict(base), False, None)
    assert futuro["cenario"]["acima"]
    divulgado = exp._finaliza_agenda_item(
        dict(base), True,
        {"resultado_curto": "0,67%", "resultado": 0.67,
         "resultado_texto": "x", "resultado_fonte": "IBGE"})
    assert divulgado["cenario"] == {}
    assert divulgado["leitura_pos"]


def _raiz_curva(tmp_path, datas_anbima, datas_di):
    raiz = tmp_path / "raiz"
    (raiz / "data/curvas_tesouro/curvas_anbima").mkdir(parents=True)
    (raiz / "data/curto_prazo").mkdir(parents=True)
    linhas = ["data_curva,PRAZO_DU,TAXA_PREF,TAXA_IPCA,data_ref"]
    for data, pre5 in datas_anbima:
        for du, taxa in ((504, pre5 - 0.4), (1260, pre5),
                         (2394, pre5 + 0.2)):
            linhas.append(f"{data},{du},{taxa:.4f},7.4000,{data}")
    (raiz / "data/curvas_tesouro/curvas_anbima"
     / "curvas_anbima_full.csv").write_text(
        "\n".join(linhas) + "\n", encoding="utf-8")
    linhas = ["data,ticker,vencimento,taxa_pct_aa"]
    for data, taxa in datas_di:
        linhas.append(f"{data},DI1F28,2028-01-03,{taxa}")
        linhas.append(f"{data},DI1F29,2029-01-02,{taxa - 0.1}")
    (raiz / "data/curto_prazo/di_futuro_janeiro.csv").write_text(
        "\n".join(linhas) + "\n", encoding="utf-8")
    return raiz


def _comparacao(tmp_path, datas_anbima, datas_di):
    exp = exportar_front.Exportador(
        ROOT, datetime(2026, 12, 28, 9, 0, tzinfo=TZ))
    exp.raiz = _raiz_curva(tmp_path, datas_anbima, datas_di)
    curve = {"date": date(2026, 12, 28), "vertices": [
        {"years": 5, "rate": 13.80, "real": 7.40}]}
    return exp._curva_comparacao(curve)


def test_curva_comparacao_semana_e_mes_reais(tmp_path):
    comp = _comparacao(
        tmp_path,
        [("2026-11-27", 14.10), ("2026-12-21", 13.95),
         ("2026-12-28", 13.80)],
        [("2026-11-27", 13.90), ("2026-12-21", 13.70),
         ("2026-12-28", 13.57)])
    anb = comp["anbima"]
    assert anb["desde"] == "27/11/2026"
    assert anb["semana"]["data"] == "21/12/2026"
    assert anb["semana"]["delta_bp"]["5"] == -15
    assert anb["mes"]["data"] == "27/11/2026"
    assert anb["mes"]["delta_bp"]["5"] == -30
    di = comp["di_janeiro"]["contratos"][0]
    assert di["rotulo"] == "DI jan/28"
    assert di["semana"]["delta_bp"] == -13
    assert di["mes"]["delta_bp"] == -33


def test_curva_sem_serie_declara_acumulando_sem_numero(tmp_path):
    # Cópia de 23/12: ANBIMA 1 data, DI 1 dia. Semana/mês não
    # existem e não são estimados de outra data.
    comp = _comparacao(
        tmp_path, [("2026-12-28", 13.80)], [("2026-12-28", 13.57)])
    assert comp["anbima"]["desde"] == "28/12/2026"
    assert comp["anbima"]["semana"] is None
    assert comp["anbima"]["mes"] is None
    assert comp["di_janeiro"]["contratos"][0]["semana"] is None
    # Leitura de 3 meses atrás não vira "1 mês".
    comp2 = _comparacao(
        tmp_path / "b",
        [("2026-09-08", 14.10), ("2026-12-28", 13.80)],
        [("2026-12-28", 13.57)])
    assert comp2["anbima"]["mes"] is None
    assert comp2["anbima"]["semana"] is None


def test_front_cenario_e_segunda_no_node():
    node = shutil.which("node")
    assert node, "node necessário para exercitar o front"
    script = r"""
global.window = {addEventListener() {}, scrollTo() {}};
global.location = {search: "", hash: "#hoje"};
global.document = {querySelector: () => ({}),
  querySelectorAll: () => [], title: ""};
global.fetch = async () => { throw new Error("sem rede no teste"); };
const fs = require("fs");
const app = fs.readFileSync("front/app.js", "utf8");
eval(app + `
;const assert = require("assert");
// Agenda: alto futuro ganha cenário do indicador; médio não.
const html = agendaHTML({agenda: [
  {evento: "IGP-M (FGV)", regiao: "Brasil", impacto: "Alto",
   data: "29/12/2026", hora: "08:00", dias: 6,
   anterior_curto: "", expectativa_curta: "0,29% · projeção Bradesco"},
  {evento: "Desemprego PNAD Contínua (IBGE)", regiao: "Brasil",
   impacto: "Alto", data: "29/12/2026", hora: "09:00", dias: 6,
   anterior_curto: "5,1%",
   expectativa_curta: "5,0% · projeção Bradesco/Genial"},
  {evento: "Focus (expectativas)", regiao: "Brasil", impacto: "Médio",
   data: "28/12/2026", hora: "08:30", dias: 5,
   anterior_curto: "", expectativa_curta: ""},
  {evento: "Estatísticas fiscais (BCB)", regiao: "Brasil",
   impacto: "Alto", data: "30/12/2026", hora: "08:30", dias: 7,
   anterior_curto: "", expectativa_curta: "sem consenso público ainda"},
  {evento: "Ata do FOMC (Fed)", regiao: "EUA", impacto: "Alto",
   data: "30/12/2026", hora: "16:00", dias: 7,
   anterior_curto: "", expectativa_curta: "sem número: tom do Fed"},
  {evento: "Emprego formal Caged (MTE)", regiao: "Brasil",
   impacto: "Alto", data: "30/12/2026", hora: "", dias: 7,
   anterior_curto: "", expectativa_curta: "+26 mil · projeção Bradesco"},
], indicadores: []});
assert(html.includes("Acima da projeção"), "base projeção rotulada");
assert(html.includes("aluguel"), "canal do IGP-M");
assert(html.includes("Pior que o esperado"), "fiscal rotulado");
assert(html.includes("Sem consenso público nem anterior comparável"));
assert(html.includes("Tom duro"), "ata é tom");
assert(html.includes("ag-mais"), "alto além das 5 linhas acessível");
assert(html.includes("Caged") || html.includes("Emprego formal"));
// Segunda só na segunda; panorama só com magnitude.
const dadosSeg = {
  gerado_em: "2026-12-28T08:00:00-03:00",
  mudou: [
    {rotulo: "Dólar PTAX venda", valor: "R$ 5,6629",
     semana: "-2,13% na semana (vs 21/12)"},
    {rotulo: "Ibovespa", valor: "165.945",
     semana: "+0,20% na semana (vs 21/12)"},
    {rotulo: "Prefixada 5a (ANBIMA)", valor: "13,83% a.a.",
     semana: "semana indisponível na base"}],
  overnight: [{ativo: "UST 10a", valor: "5,01%",
               semana: "+0,17 p.p. na semana (vs 21/12)"},
              {ativo: "Petróleo Brent", valor: "US$ 90,88",
               semana: "+9,27% na semana (vs 21/12)"}],
  curva: {data: "28/12/2026",
    vertices: [{anos: 2, prefixada: 13.45, delta_1mes_bp: "-22 bp"},
               {anos: 5, prefixada: 13.83, delta_1mes_bp: "-26 bp"},
               {anos: 10, prefixada: 14.01, delta_1mes_bp: "-17 bp"}],
    serie: {mes_anterior_data: "08/09/2026"},
    comparacao: {anbima: {desde: "18/12/2026",
      hoje: {data: "28/12/2026", pre: {"2": 13.45, "5": 13.83,
             "10": 14.01}, ipca_mais_5a: 7.34},
      semana: null, mes: null},
      di_janeiro: {desde: "23/12/2026", contratos: [
        {rotulo: "DI jan/28", hoje: 13.57, desde: "23/12/2026",
         semana: null, mes: null}]}}}};
const seg = segundaHTML(dadosSeg);
assert(seg.includes("panorama da semana"));
assert(seg.includes("Dólar PTAX") && seg.includes("2,13%"));
assert(!seg.includes("Ibovespa"), "sem magnitude, fora do panorama");
assert(seg.includes("Curva hoje contra 1 semana e 1 mês atrás"));
assert(seg.includes("acumulando desde 18/12"), "ANBIMA declarada");
assert(seg.includes("acumulando desde 23/12"), "DI declarado");
assert(seg.includes("sem série ainda"));
assert(segundaHTML({...dadosSeg,
  gerado_em: "2026-12-23T08:00:00-03:00"}) === "",
  "quarta não tem bloco de segunda");
console.log("front-ok");
`);
"""
    proc = subprocess.run([node, "-e", script], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "front-ok" in proc.stdout


def test_css_cenario_e_segunda_sem_overflow():
    css = (ROOT / "front/app.css").read_text(encoding="utf-8")
    for trecho in (".ag-cenario", ".ag-mais", ".segunda-card",
                   ".seg-grade", ".seg-tab-wrap{overflow-x:auto}"):
        assert trecho in css
    app = (ROOT / "front/app.js").read_text(encoding="utf-8")
    assert "${segundaHTML(d)}" in app
    # app-js.txt é a cópia de publicação: mesmo conteúdo do app.js.
    assert (ROOT / "front/app-js.txt").read_text(
        encoding="utf-8") == app
