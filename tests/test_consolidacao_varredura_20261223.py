"""Consolidação da varredura 23/12/2026: pendências cruzadas das
seis frentes (selos/timestamp, dados faltantes na rodada e na
auditoria, parcial honesto, VIX chip=ticker, monitor Agência)."""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import abertura_assessor as ab
import terminal_shell as term
import verificar_dados
from exportar_front import selos_noticia
from monitorar_publicacao import check_fontes_noticias

ROOT = Path(__file__).resolve().parents[1]
LOCAL_TZ = ZoneInfo("America/Sao_Paulo")


# ------------------------------------------------------------- selos
def test_pressionam_inflacao_com_componente_subindo_e_fato_contra_pre():
    selos = selos_noticia(
        "", "Alimentos sobem 1,34% no IPCA-15 de dezembro e "
            "pressionam a inflação", {})
    assert [(s["classe"], s["estado"], s["direcao"]) for s in selos] == [
        ("pré", "fato", "pressiona")]


def test_engata_n_alta_e_dolar_com_distancia():
    selos = selos_noticia("", "Ibovespa engata 3ª alta seguida", {})
    assert selos[0]["classe"] == "bolsa"
    assert selos[0]["direcao"] == "favorece"
    selos = selos_noticia(
        "", "Dólar, com inflação nos EUA e no Brasil no radar, "
            "recua ante o real", {})
    cambio = [s for s in selos if s["classe"] == "câmbio"]
    assert cambio and cambio[0]["estado"] == "fato"
    assert cambio[0]["direcao"] == "pressiona"
    # "deve cair" continua projeção, nunca fato com distância.
    selos = selos_noticia("", "Dólar deve cair com inflação no radar", {})
    assert not [s for s in selos if s["estado"] == "fato"]


def test_azul_so_com_numero_ou_base_comparavel():
    # Direção explícita sem número e sem base: ▲▼ neutro com nota.
    selos = selos_noticia("", "Dívida pública deve subir, diz relatório", {})
    assert selos and all(s["espera"] is None for s in selos)
    assert "sem lado azul" in selos[0]["porque"]
    assert "azul é" not in selos[0]["porque"]
    # Com base comparável na base, azul fica.
    selos = selos_noticia(
        "", "Selic deve cair no ano que vem",
        {"bases": {"selic": "Selic hoje 13,75%"}})
    assert selos and all(s["espera"] for s in selos)
    # Sem base coletada, a mesma direção fica neutra.
    selos = selos_noticia("", "Selic deve cair no ano que vem", {})
    assert selos and all(s["espera"] is None for s in selos)


def test_conflito_de_direcao_vira_projecao_com_dois_porques():
    selos = selos_noticia("", "Ibovespa sobe e bolsa cai no pregão", {})
    assert len(selos) == 1
    assert selos[0]["estado"] == "projecao"
    assert selos[0]["espera"] is None
    assert "dois lados" in selos[0]["porque"]


def test_canal_macro_importancia_nao_e_importacao():
    fonte = (ROOT / "exportar_front.py").read_text(encoding="utf-8")
    assert r"\bimporta(?:cao|coes|r|ndo|dos?|das?)?\b" in fonte


# ------------------------------------------------- dados faltantes
def test_bases_novas_na_auditoria_com_aprovacao_propria():
    nomes = {spec.nome: spec for spec in verificar_dados.DATASETS}
    for nome in (term.SRC_MINERIO, term.SRC_DXY,
                 term.SRC_DI_JANEIRO, term.SRC_IFIX):
        assert nome in nomes, nome
        assert nomes[nome].bloqueante is False
        assert nomes[nome].dias_uteis is True
    assert nomes[term.SRC_IFIX].minimo_linhas == 1


def test_rodada_pesada_chama_dados_faltantes_apos_mercados():
    fonte = (ROOT / "atualiza_dados_pesados.py").read_text(encoding="utf-8")
    assert "atualizar_dados_faltantes()" in fonte
    assert fonte.index("atualizar_mercados_globais_csv()") < \
        fonte.index("atualizar_dados_faltantes()")
    # Falha parcial nomeada no status_coleta (via lista de falhas).
    assert 'f"Dados faltantes: {nome_faltante}"' in fonte


def test_overnight_nao_zera_sem_mercados_globais(tmp_path):
    # Só minério/DXY na base: linhas entram mesmo sem mercados_globais.
    (tmp_path / "data" / "mundo").mkdir(parents=True)
    datas = pd.bdate_range("2026-11-02", "2026-12-22")
    for nome, base in (("minerio_ferro_diario.csv", 100.0),
                       ("dxy_diario.csv", 105.0)):
        pd.DataFrame({
            "data": datas.strftime("%Y-%m-%d"),
            "valor": [base + i * 0.1 for i in range(len(datas))],
            "fonte": "teste", "simbolo": "X",
            "coletado_em": "2026-12-23T08:00:00-03:00",
        }).to_csv(tmp_path / "data" / "mundo" / nome, index=False)
    rows = ab.overnight_rows(
        tmp_path, today=pd.Timestamp("2026-12-23 10:14"))
    labels = {r["label"] for r in rows}
    assert "Minério de ferro 62% Fe" in labels
    assert "DXY (dólar global)" in labels
    minerio = next(r for r in rows
                   if r["label"] == "Minério de ferro 62% Fe")
    assert minerio["parcial"] is False  # referência de ontem = fechamento
    assert "CME" in minerio["fonte"]


def test_di_ifix_gate_por_base(tmp_path):
    (tmp_path / "data" / "curto_prazo").mkdir(parents=True)
    hoje = pd.Timestamp.now(tz="America/Sao_Paulo")
    pd.DataFrame([{
        "data": hoje.strftime("%Y-%m-%d"), "valor": 3571.81,
        "var_dia_pct": 0.299,
        "coletado_em": hoje.isoformat(timespec="seconds"),
    }]).to_csv(tmp_path / "data" / "curto_prazo" / "ifix_diario.csv",
               index=False)
    # Auditoria conhece IFIX e ele está fora: linha some.
    rows = ab._linhas_dados_faltantes_brasil(
        tmp_path, approved=set(), auditadas={term.SRC_IFIX})
    assert not [r for r in rows if r["label"].startswith("IFIX")]
    # Auditoria antiga sem a base: frescor protege, linha entra.
    rows = ab._linhas_dados_faltantes_brasil(
        tmp_path, approved=set(), auditadas=set())
    assert [r for r in rows if r["label"].startswith("IFIX")]


# ------------------------------------------------ parcial / VIX
def _mundo_csv(tmp_path, coletado_em):
    (tmp_path / "data" / "mundo").mkdir(parents=True)
    datas = pd.bdate_range("2026-11-02", "2026-12-23")
    n = len(datas)
    # Último dia (23/12) parcial: VIX sobe vs fechamento de ontem,
    # mas o snapshot intraday de ontem no CSV era mais alto — era a
    # origem do horizontes.dia com sinal contrário ao variacao_pct.
    vix = [20.0] * n
    vix[-2] = 17.35   # snapshot intraday de 22/12 gravado no CSV
    vix[-1] = 17.20   # parcial de 23/12
    frame = pd.DataFrame({
        "data": datas.strftime("%Y-%m-%d"),
        "vix_nivel": vix,
        "vix_var_pct": [0.0] * (n - 1) + [1.18],  # vs fechamento 17,00
        "vix_data_ref": datas.strftime("%Y-%m-%d"),
        "brent_usd": [90.0] * n,
        "brent_var_pct": [0.0] * (n - 1) + [-5.21],
        "brent_data_ref": datas.strftime("%Y-%m-%d"),
        "coletado_em": [None] * (n - 1) + [coletado_em],
    })
    frame.to_csv(tmp_path / "data" / "mundo" / "mercados_globais.csv",
                 index=False)


def test_parcial_pela_hora_de_coleta_e_chip_igual_ticker(tmp_path):
    _mundo_csv(tmp_path, "2026-12-23T10:14:00-03:00")
    rows = {r["label"]: r for r in ab.overnight_rows(
        tmp_path, today=pd.Timestamp("2026-12-23 10:14"))}
    assert rows["VIX"]["parcial"] is True
    assert rows["Petróleo Brent"]["parcial"] is True
    # Chip (horizontes.dia) conta a mesma história do ticker.
    assert rows["VIX"]["horizontes"]["dia"] == 1.18
    assert rows["VIX"]["variation"] == 1.18


def test_coleta_apos_fechamento_nao_e_parcial(tmp_path):
    _mundo_csv(tmp_path, "2026-12-23T20:30:00-03:00")
    rows = {r["label"]: r for r in ab.overnight_rows(
        tmp_path, today=pd.Timestamp("2026-12-23 20:30"))}
    assert rows["VIX"]["parcial"] is False
    assert rows["Petróleo Brent"]["parcial"] is False


def test_coletor_grava_coletado_em():
    fonte = (ROOT / "mercados_globais.py").read_text(encoding="utf-8")
    assert '"coletado_em": datetime.now(TZ).isoformat' in fonte


# ------------------------------------------------------------- monitor
def test_monitor_acusa_agencia_zerada_como_atencao(tmp_path):
    path = tmp_path / "status_fontes.json"
    path.write_text(json.dumps({
        "generated_at": "2026-12-23T08:00:00-03:00",
        "agencia_brasil_itens_rodada": 0,
        "falhas_fontes": [{"fonte": "Agência Brasil", "erro": "403"}],
    }), encoding="utf-8")
    result = check_fontes_noticias(
        path, now=datetime(2026, 12, 23, 10, 0, tzinfo=LOCAL_TZ))
    assert result.estado == "atencao"  # nomeada, não bloqueante
    assert "Agência Brasil zerada" in result.mensagem
    assert "falha de feed" in result.mensagem

    path.write_text(json.dumps({
        "generated_at": "2026-12-23T08:00:00-03:00",
        "agencia_brasil_itens_rodada": 12,
        "falhas_fontes": [],
    }), encoding="utf-8")
    result = check_fontes_noticias(
        path, now=datetime(2026, 12, 23, 10, 0, tzinfo=LOCAL_TZ))
    assert result.estado == "ok"
