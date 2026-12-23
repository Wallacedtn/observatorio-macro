"""Rodada ciclo/faixa 23/12/2026.

Faixa da janela mais longa honesta (ciclo desde 18/09/2024 onde a
série alcança; desde dez/2024 onde ela começa; ANBIMA/DI sem faixa
fabricada), horizontes dia/semana/mês/3m/12m/ano/ciclo no
backend (front no híbrido H: seletor dia·semana·mês·12 meses),
mês falso do
pré corrigido, selos fato com canal macro, agenda Anterior |
Esperado | Resultado com barra de surpresa, frases genéricas fora.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pandas as pd

import abertura_assessor as abertura
import exportar_front as ef

ROOT = Path(__file__).resolve().parents[1]


def test_horizontes_ano_e_ciclo_so_com_base_real():
    datas = pd.bdate_range("2024-01-01", "2026-12-22")
    pairs = [(d, 100 + i * 0.1) for i, d in enumerate(datas)]
    h = abertura.horizontes_de(pairs)
    assert h["ano"] is not None and h["ano"] > 0
    assert h["ciclo"] is not None and h["ciclo"] > h["ano"]
    # Série que começa em dez/2024 não alcança o ciclo: None,
    # nunca variação desde o início renomeada de ciclo.
    curta = [(d, 100 + i * 0.1) for i, d in enumerate(
        pd.bdate_range("2024-12-20", "2026-12-22"))]
    hc = abertura.horizontes_de(curta)
    assert hc["ciclo"] is None
    assert hc["ano"] is not None and hc["meses12"] is not None
    # Sem fechamento de dezembro anterior, sem chip de ano.
    sem_ano = [(d, 10.0) for d in pd.bdate_range("2026-01-05",
                                                 "2026-12-22")]
    assert abertura.horizontes_de(sem_ano)["ano"] is None


def test_faixa_longa_janela_honesta_e_percentil():
    datas = pd.bdate_range("2024-01-01", "2026-12-22")
    pairs = [(d, 100 + i) for i, d in enumerate(datas)]
    faixa = abertura.faixa_longa_de(pairs)
    assert faixa["janela"] == "ciclo"
    assert faixa["desde"] == "18/09/2024"
    assert "ciclo" in faixa["rotulo"]
    assert faixa["posicao"] == 100 and faixa["percentil"] == 100
    # Desde dez/2024: janela própria declarada, sem rótulo de ciclo.
    curta = [(d, 5 + i * 0.01) for i, d in enumerate(
        pd.bdate_range("2024-12-20", "2026-12-22"))]
    fc = abertura.faixa_longa_de(curta)
    assert fc["janela"] == "serie"
    assert fc["rotulo"].startswith("desde dez/2024")
    assert "ciclo" not in fc["rotulo"]
    assert fc["percentil"] is not None
    # IFIX desde nov/2025 sustenta faixa declarada.
    ifix = [(d, 3400 + i) for i, d in enumerate(
        pd.bdate_range("2025-11-24", "2026-12-22"))]
    fi = abertura.faixa_longa_de(ifix)
    assert fi["rotulo"].startswith("desde nov/2025")
    # ANBIMA 1 data / DI 1 observação: sem faixa fabricada.
    assert abertura.faixa_longa_de([("2026-12-18", 13.8)]) is None
    assert abertura.faixa_longa_de(
        [(d, 13.8) for d in pd.bdate_range("2026-12-01",
                                           "2026-12-22")]) is None


def test_escada_selic_ciclo_inteiro_desde_minima():
    frame = pd.DataFrame({
        "data": pd.date_range("2024-01-01", "2026-12-20", freq="D"),
        "valor": [10.5] * 300 + [15.0] * 400 + [13.75] * 385})
    esc = ef._escada(frame, desde=abertura.SELIC_MINIMA_INICIO,
                     rotulo="ciclo de alta da Selic, desde a mínima "
                            "de 10,50% (09/05/2024)")
    assert esc["inicio"] == "2024-05-09"
    assert esc["degraus"][0][1] == 10.5
    assert "ciclo" in esc["rotulo"]


def test_selos_fato_canal_macro_sem_azul_inventado():
    casos = {
        "Soja, milho e trigo caem em Chicago": "pré",
        "Arrecadação federal sobe e atinge recorde no mês": "pré",
        "Inadimplência sobe pelo terceiro mês seguido": "bolsa",
        "Minério de ferro sobe com demanda da China": "bolsa",
    }
    for titulo, classe in casos.items():
        selos = ef.selos_noticia("", titulo, {})
        assert selos and selos[0]["classe"] == classe, titulo
        assert selos[0]["estado"] == "fato"
        assert selos[0]["espera"] is None
    # Reforma/tarifa: dois lados, ▲▼ sem azul.
    for titulo in (
            "Reforma tributária: CBS vai arrecadar R$ 65 bilhões "
            "a mais, diz estudo",
            "Governo prepara revisão de regras para proteger "
            "indústria de importações",
            "Acordo por adiamento da reforma tributária segue "
            "válido"):
        selos = ef.selos_noticia("fiscal", titulo, {})
        assert len(selos) == 2, titulo
        assert all(s["espera"] is None for s in selos), titulo
    # Dúvida/opinião/corporativo sem canal: continua sem selo.
    for titulo in (
            "Inflação, IA e dívida: os maiores desafios para os "
            "bancos centrais em 2027",
            "Reforma tributária e infraestrutura: a falta de "
            "planejamento pode comprometer a competitividade",
            "Shell e Eneva fecham acordos para explorar petróleo "
            "e gás na Venezuela",
            "Falhas expõem dados de 471 mil chaves Pix, diz Banco "
            "Central"):
        assert ef.selos_noticia("", titulo, {}) == [], titulo


def test_cobertura_selos_edicao_da_copia():
    dados = json.loads((ROOT / "front/dados.json").read_text(
        encoding="utf-8"))
    com = sum(1 for n in dados["noticias"]
              if ef.selos_noticia(n.get("categoria", ""),
                                  n["titulo"], {}))
    # Antes da rodada: 3/12. Depois: 7/12, sem azul novo
    # (opinião sobre adiamento continua sem selo).
    assert com == 7
    assert len(dados["noticias"]) == 12


def test_front_agenda_tres_colunas_e_surpresa():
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
const html = agendaHTML({agenda: [
  {evento: "IPCA-15 (IBGE)", regiao: "Brasil", impacto: "Alto",
   data: "23/12/2026", hora: "09:00", dias: 0, divulgado: true,
   anterior_curto: "0,22%",
   expectativa_curta: "0,67% · consenso Bloomberg via Exame",
   resultado_curto: "0,80%"},
  {evento: "IGP-M (FGV)", regiao: "Brasil", impacto: "Alto",
   data: "29/12/2026", hora: "08:00", dias: 6,
   anterior_curto: "0,10%",
   expectativa_curta: "0,29% · projeção Bradesco"},
], indicadores: []});
// Cabeçalho fixo: Anterior | Esperado | Resultado.
assert(html.includes(">Anterior</span>"));
assert(html.includes(">Esperado</span>"));
assert(html.includes(">Resultado</span>"));
// Divulgado: esperado e resultado nas suas colunas + surpresa.
assert(html.includes("0,67%") && html.includes("0,80%"));
assert(html.includes("ag-surpresa-barra"));
assert(html.includes("+0,13 p.p. vs esp."));
// Futuro não cai sob "Resultado": resultado é travessão e a
// projeção fica na coluna do esperado com a fonte.
assert(html.includes("0,29%") && html.includes("projeção Bradesco"));
assert(html.includes("ag-num-futuro"));
// Frases genéricas fora do consolidado e da segunda.
assert(!app.includes("puxa pro outro lado"));
assert(!app.includes("não mostram estresse"));
assert(!app.includes("sem sinal de estresse"));
console.log("agenda-ok");
`);
"""
    proc = subprocess.run([node, "-e", script], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "agenda-ok" in proc.stdout


def test_front_cards_faixa_e_chips():
    # Nome histórico; front no híbrido H (seletor, sem chips).
    app = (ROOT / "front/app.js").read_text(encoding="utf-8")
    assert "faixa_longa" in app and "percentil" in app
    assert "cb-chip" not in app and "chipsLongos" not in app
    # Seletor dos prazos do cliente: dia·sem·mês·mês ant.·ano·12m
    # (rótulo curto, nome inteiro no title/aria).
    assert '["mes_ant", "mês ant.", "mês passado fechado"]' in app
    assert '["ano", "ano", "ano até aqui"]' in app
    assert '["m12", "12m", "últimos 12 meses"]' in app
    # Dólar/Ibovespa: seletor completo sem repetir o nível do big4.
    assert "seletorDe(dolarM, hzDolar" in app
    assert "seletorDe(ibovM, hzIbov" in app
    # Mês falso do pré: gate de distância no front e no exportador.
    assert "gap >= 23 && gap <= 37" in app
    css = (ROOT / "front/app.css").read_text(encoding="utf-8")
    assert ".ag-surpresa-barra" in css
    assert (ROOT / "front/app-js.txt").read_text(
        encoding="utf-8") == app
