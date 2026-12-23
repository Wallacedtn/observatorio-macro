"""Frente 4 da varredura 23/12/2026: defeitos conhecidos.

1. Tabela "Fiscal e crédito" duplicada atrás de duas perguntas.
2. IPCA+ 2032 com/sem cupom sem distinção na matriz de Alocação.
3. Ticker truncando a referência com "…".
4. Nikkei com referência atrasada ao lado das outras Ásia.
5. Variantes banidas de venda em exportador/dados/front.
6. Monitor de atualidade reprovando por limiar incompatível com a
   agenda de rodadas (#706 08:55, #691/issue #31 "atencao").

Sem fixtures de pytest: roda também com `python3` puro.
"""
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TZ = ZoneInfo("America/Sao_Paulo")
APP = (ROOT / "front/app.js").read_text(encoding="utf-8")
CSS = (ROOT / "front/app.css").read_text(encoding="utf-8")
EXP = (ROOT / "exportar_front.py").read_text(encoding="utf-8")


def test_item1_secoes_fiscal_e_credito_separadas():
    assert '"titulo": "Fiscal e crédito"' not in EXP
    assert '"titulo": "Fiscal"' in EXP and '"titulo": "Crédito"' in EXP
    # front filtra linhas por pergunta (dados antigo e novo)
    assert 'detalhe: ["Fiscal e crédito"]' not in APP
    assert "linhas: /^(Dívida bruta|Primário)/" in APP
    assert "linhas: /^(Juros|Inadimplência|Crédito)/" in APP


def test_item2_cupom_rotulado_na_matriz_e_na_tabela():
    import exportar_front as exp
    tesouro = [
        {"titulo": "Tesouro IPCA+ com Juros Semestrais",
         "tipo": "real s/ IPCA", "vencimento": "15/08/2032",
         "taxa": "7,47%"},
        {"titulo": "Tesouro IPCA+", "tipo": "real s/ IPCA",
         "vencimento": "15/08/2032", "taxa": "7,42%"}]
    preco = exp.Exportador._preco_classe(
        object.__new__(exp.Exportador), "Tesouro IPCA+", {}, tesouro)
    assert "7,42%" in preco and "sem cupom" in preco and "2032" in preco
    assert '"cupom":' in EXP  # campo explícito por título
    assert "cupomTxt" in APP  # tabela Tesouro rotula todo título


def test_item3_ticker_nao_corta_referencia():
    assert '"Dif. juro BR–EUA"' in APP and '"BR 10a"' in APP and '"EUA 10a"' in APP
    assert "ticker-item" in APP and "ticker-nome" in APP
    # só o nome encolhe; valor/delta/data fixos
    assert ".ticker-item>b,.ticker-item>.neutro-txt" in CSS
    assert "flex:none" in CSS


def test_item4_nikkei_atrasado_declarado():
    import abertura_assessor as ab
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "data/mundo").mkdir(parents=True)
        bases = ("nikkei", "kospi", "hang_seng", "xangai", "taiex", "asx")
        cols = ["data"] + [f"{b}_{s}" for b in bases
                           for s in ("nivel", "var_pct", "data_ref")]
        linha = ["2026-12-23"]
        for b in bases:
            linha += ["60000", "0.5",
                      "2026-12-22" if b == "nikkei" else "2026-12-23"]
        (root / "data/mundo/mercados_globais.csv").write_text(
            ",".join(cols) + "\n" + ",".join(linha) + "\n",
            encoding="utf-8")
        rows = ab.overnight_rows(root, today=datetime(2026, 12, 23, 8, 0))
    nik = next(r for r in rows if r["label"] == "Nikkei 225")
    assert nik["ref_atrasada"] and "não é o mesmo pregão" in nik["nota_ref"]
    assert not any(r["ref_atrasada"] for r in rows
                   if r["label"] != "Nikkei 225")
    assert '"ref_atrasada"' in EXP and '"nota_ref"' in EXP


def test_item5_variantes_banidas_fora_das_fontes():
    banidas = ("até o vencimento", "antes do vencimento", "levar até",
               "ficar até", "carregar até", "extrato oscila",
               "oscila no extrato", "se virar contra", "sem compromisso",
               "sem pressa", "rapidinho", "ótima operação")
    # fora: lista de trava e comentários que explicam a trava
    for nome, texto in (("app.js", APP), ("exportar_front.py", EXP)):
        for linha in texto.splitlines():
            limpa = linha.strip()
            if limpa.startswith(("#", "/*", "*", "//")):
                continue
            if any(f'"{b}"' in linha for b in banidas) and \
                    nome == "exportar_front.py":
                continue  # definição da trava _FRASE_REPROVADA
            for b in banidas:
                assert b not in linha.lower(), (nome, b, linha.strip()[:100])
    frases = json.loads(
        (ROOT / "data/montador/frases_dia.json").read_text("utf-8"))
    junto = json.dumps(frases, ensure_ascii=False).lower()
    for b in banidas + ("topa", "bora", "rapidinho"):
        assert b not in junto, b


def test_item6_monitor_limiar_compativel_com_agenda():
    import monitorar_publicacao as mon
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "status_painel.json"
        path.write_text(json.dumps({
            "ok": True, "status": "atencao",
            "gerado_em": "2026-12-22T20:17:00-03:00",
            "resumo": {"ok": 22, "atencao": 2, "erro": 0},
            "fontes": [{"nome": f"F{i}", "estado": "ok"}
                       for i in range(24)]}), encoding="utf-8")
        # auditoria local da véspera não reprova de manhã/tarde:
        # ela só renova na coleta de dados; frescor é do front.
        for h, m in ((8, 55), (11, 30), (15, 0)):
            r = mon.check_data_status(
                path, now=datetime(2026, 12, 23, h, m, tzinfo=TZ))
            assert r.estado == "atencao", (h, m, r.mensagem)

    class FakeResp:
        def __init__(self, body):
            self.body, self.status = body.encode(), 200
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def getcode(self):
            return 200
        def read(self, n):
            return self.body

    def front(gerado, noticias):
        payload = json.dumps({"gerado_em": gerado,
                              "noticias": [{"data": d} for d in noticias]})
        return lambda req, timeout: FakeResp(payload)

    # buraco programado 08:17 -> 12:37 não é atraso
    r = mon.check_front_publicado(
        now=datetime(2026, 12, 23, 11, 30, tzinfo=TZ),
        opener=front("2026-12-23T08:20:00-03:00", ["23/12/2026"]))
    assert r.estado == "ok"
    # manhã sem publicação continua erro (#706 com leitura 00:26)
    r = mon.check_front_publicado(
        now=datetime(2026, 12, 23, 8, 55, tzinfo=TZ),
        opener=front("2026-12-23T00:26:00-03:00", ["22/12/2026"]))
    assert r.estado == "erro"
    # atenção não reprova nem no strict (#691/issue #31)
    mon_src = (ROOT / "monitorar_publicacao.py").read_text("utf-8")
    assert 'payload["status"] in ("ok", "atencao")' in mon_src


def test_render_brasil_sem_tabela_duplicada():
    """Render real (node) com o dados.json da cópia: Fiscal só com
    dívida/primário, Crédito só com juros/inadimplência."""
    harness = r"""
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
vm.runInContext(code + ";globalThis.__ = {telaBrasil};", ctx);
console.log(ctx.__.telaBrasil(dados));
"""
    with tempfile.TemporaryDirectory() as td:
        script = Path(td) / "harness.js"
        script.write_text(harness, encoding="utf-8")
        out = subprocess.run(
            ["node", str(script), str(ROOT / "front/app.js"),
             str(ROOT / "front/dados.json")],
            capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    html = out.stdout
    assert "Fiscal e crédito" not in html
    blocos = html.split('class="card resp-card"')[1:]
    fiscal = next(b for b in blocos if "gastando demais" in b)
    credito = next(b for b in blocos if "Crédito está perigoso" in b)
    assert "Dívida bruta" in fiscal and "Inadimplência" not in fiscal
    assert "Inadimplência" in credito and "Dívida bruta" not in credito


if __name__ == "__main__":
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_"):
            fn()
            print("ok", nome)
    print("todos os testes da frente 4 passaram")
