"""Exportador do front novo: schema, ausência declarada e zero rede.

Roda sobre a base real do repo (cópia local ou PC): as asserções são
condicionais ao estado da auditoria, nunca a um número específico —
base fora da leitura tem de virar ausência, não valor velho.
"""
import json
import socket
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import exportar_front

ROOT = Path(__file__).resolve().parents[1]

SCHEMA = {
    "gerado_em": str,
    "auditoria": dict,
    "veredito": dict,
    "mudou": list,
    "agenda": list,
    "overnight": list,
    "indicadores": list,
    "curva": dict,
    "focus": dict,
    "conversa": dict,
    "brasil": dict,
    "alocacao": dict,
    "noticias": list,
}


def _agora_da_auditoria() -> datetime:
    payload = json.loads(
        (ROOT / "data/status_painel.json").read_text(encoding="utf-8"))
    return datetime.fromisoformat(payload["gerado_em"]) + timedelta(hours=1)


@pytest.fixture(scope="module")
def dados():
    return exportar_front.exportar(ROOT, _agora_da_auditoria())


def test_schema_obrigatorio(dados):
    for chave, tipo in SCHEMA.items():
        assert chave in dados, chave
        assert isinstance(dados[chave], tipo), chave
    aud = dados["auditoria"]
    assert {"ok", "total", "erros", "atencao", "bases"} <= set(aud)
    assert aud["ok"] + aud["erros"] + aud["atencao"] == aud["total"]
    for base in aud["bases"]:
        assert {"nome", "estado", "referencia", "fonte", "usada_em"} <= set(base)
        assert base["estado"] in {"ok", "atencao", "erro"}
    assert {"regime", "risco_prioritario", "juro_real_ex_ante",
            "leitura"} <= set(dados["veredito"])
    for item in dados["mudou"]:
        assert {"rotulo", "valor", "delta", "unidade", "referencia",
                "direcao"} <= set(item)
    for item in dados["agenda"]:
        assert {"data", "hora", "evento", "regiao", "impacto", "anterior",
                "expectativa", "fonte"} <= set(item)
    for item in dados["overnight"]:
        assert {"grupo", "ativo", "valor", "variacao_pct",
                "referencia"} <= set(item)
    assert len(dados["indicadores"]) == 24  # grade fixa 4 grupos x 6
    for item in dados["indicadores"]:
        assert {"grupo", "nome", "valor", "delta", "referencia", "fonte",
                "significado"} <= set(item)
    assert {"data", "vertices"} <= set(dados["curva"])
    for vertice in dados["curva"]["vertices"]:
        assert {"anos", "prefixada", "ipca_mais", "breakeven"} <= set(vertice)
    assert {"boletim", "linhas"} <= set(dados["focus"])
    for linha in dados["focus"]["linhas"]:
        assert {"indicador", "ano", "mediana", "revisao_4sem"} <= set(linha)
    assert {"conservador", "moderado", "arrojado", "reuniao",
            "pergunta"} <= set(dados["conversa"])
    assert all(dados["conversa"][chave] for chave in
               ("conservador", "moderado", "arrojado", "reuniao", "pergunta"))
    for secao in dados["brasil"]["secoes"]:
        assert {"titulo", "linhas"} <= set(secao)
        for linha in secao["linhas"]:
            assert {"rotulo", "valor", "delta", "referencia",
                    "fonte"} <= set(linha)
    aloc = dados["alocacao"]
    for item in aloc["matriz"]:
        assert {"classe", "leitura", "preco", "evidencia",
                "gatilho"} <= set(item)
    for item in aloc["retornos"]:
        assert {"ativo", "retorno_12m"} <= set(item)
    for item in aloc["tesouro"]:
        assert {"titulo", "tipo", "vencimento", "taxa"} <= set(item)
    assert {"selic", "cdi_aa", "prefixado_5a", "ipca_mais_5a",
            "ipca_12m"} <= set(aloc["simulador"])
    for valor in aloc["simulador"].values():
        assert valor is None or isinstance(valor, (int, float))
    for item in aloc["cdi_equivalencia"]:
        assert {"produto", "percentual_cdi", "liquido"} <= set(item)
    for item in dados["noticias"]:
        assert {"titulo", "fonte", "data", "tema", "resumo",
                "url"} <= set(item)


def test_base_fora_da_leitura_vira_ausencia_declarada(dados):
    estados = {b["nome"]: b["estado"] for b in dados["auditoria"]["bases"]}
    secoes_ausentes = {a["secao"] for a in dados["ausencias"]}
    if estados.get("Mercados globais") != "ok":
        assert dados["overnight"] == []
        assert dados["overnight_leitura"] is None
        assert "overnight" in secoes_ausentes
    if estados.get("Curvas ANBIMA") != "ok":
        assert dados["curva"] == {"data": None, "vertices": []}
        assert dados["alocacao"]["simulador"]["prefixado_5a"] is None
        assert dados["alocacao"]["simulador"]["ipca_mais_5a"] is None
        breakeven = next(i for i in dados["indicadores"]
                         if i["nome"] == "Breakeven 5a (Fisher)")
        assert breakeven["valor"] == "—"
    if estados.get("Focus") != "ok":
        assert dados["focus"]["linhas"] == []
        assert dados["veredito"]["juro_real_ex_ante"] == "—"
    # Toda base fora da leitura aparece declarada, com motivo.
    for nome, estado in estados.items():
        if estado != "ok":
            assert nome in secoes_ausentes


def test_auditoria_vencida_suspende_tudo():
    vencida = _agora_da_auditoria() + timedelta(days=30)
    dados = exportar_front.exportar(ROOT, vencida)
    assert dados["auditoria"]["vigente"] is False
    assert dados["auditoria"]["ok"] == 0
    assert dados["overnight"] == []
    assert dados["curva"]["vertices"] == []
    assert dados["focus"]["linhas"] == []
    assert dados["agenda"] == []
    assert dados["noticias"] == []
    assert dados["veredito"]["regime"] == "—"
    assert dados["alocacao"]["tesouro"] == []
    # Tiles com base auditada: ausência; sem base própria (fiscal/IPCA-15)
    # seguem a paridade do painel, declarada em auditoria.observacoes.
    auditadas = {b["nome"] for b in dados["auditoria"]["bases"]}
    for tile in dados["indicadores"]:
        if tile["fonte"] in auditadas:
            assert tile["valor"] == "—", tile


def test_sem_rede(monkeypatch):
    def proibido(*args, **kwargs):
        raise AssertionError("exportador tentou abrir socket")

    monkeypatch.setattr(socket, "socket", proibido)
    monkeypatch.setattr(socket, "create_connection", proibido)
    dados = exportar_front.exportar(ROOT, _agora_da_auditoria())
    assert dados["auditoria"]["total"] > 0


def test_deterministico_no_mesmo_relogio():
    agora = _agora_da_auditoria()
    primeiro = exportar_front.exportar(ROOT, agora)
    segundo = exportar_front.exportar(ROOT, agora)
    assert primeiro == segundo


def test_cli_escreve_json_valido(tmp_path):
    saida = tmp_path / "front" / "dados.json"
    codigo = exportar_front.main([
        "--raiz", str(ROOT), "--saida", str(saida),
        "--agora", _agora_da_auditoria().isoformat()])
    assert codigo == 0
    dados = json.loads(saida.read_text(encoding="utf-8"))
    assert set(SCHEMA) <= set(dados)
    assert not saida.with_suffix(".json.tmp").exists()
