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

import abertura_assessor as abertura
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
    # Manchete uma vez: regime/titulo_simples/titulo duplicados
    # saíram (23/12); manchete é o campo vivo.
    assert {"manchete", "risco_prioritario", "juro_real_ex_ante",
            "leitura", "resumo",
            "significado_classes"} <= set(dados["veredito"])
    assert dados["veredito"]["manchete"]
    assert "regime" not in dados["veredito"]
    assert "titulo_simples" not in dados["veredito"]
    assert "calendario" in dados
    assert {"data", "br", "br_nome", "eua", "eua_nome",
            "proximo_pregao_br", "proximo_pregao_eua"} <= \
        set(dados["calendario"]["hoje"])
    assert len(dados["calendario"]["proximos"]) == 14
    assert dados["veredito"]["resumo"]
    for item in dados["veredito"]["significado_classes"]:
        assert {"classe", "leitura"} <= set(item) and item["leitura"]
    for item in dados["mudou"]:
        assert {"rotulo", "valor", "delta", "unidade", "referencia",
                "direcao", "semana", "leitura"} <= set(item)
        assert item["semana"] and item["leitura"]
    for item in dados["agenda"]:
        assert {"data", "hora", "evento", "regiao", "impacto", "porque",
                "anterior", "expectativa", "fonte"} <= set(item)
        assert item["porque"]
        # ausência rotulada, nunca vazio nem consenso inventado
        assert item["anterior"] not in ("", "—")
        assert item["expectativa"] not in ("", "—")
    for item in dados["overnight"]:
        assert {"grupo", "ativo", "valor", "variacao_pct", "referencia",
                "semana", "motivo"} <= set(item)
        assert item["semana"] and item["motivo"]
    assert len(dados["indicadores"]) == 24  # grade fixa 4 grupos x 6
    for item in dados["indicadores"]:
        assert {"grupo", "nome", "valor", "delta", "referencia", "fonte",
                "significado", "delta_rotulo", "proxima", "contexto",
                "leitura", "explicacao"} <= set(item)
        for campo in ("delta_rotulo", "proxima", "contexto", "leitura",
                      "explicacao"):
            assert item[campo], (item["nome"], campo)
    assert {"data", "vertices", "explicacao"} <= set(dados["curva"])
    assert "prefixada" in dados["curva"]["explicacao"].lower()
    for vertice in dados["curva"]["vertices"]:
        assert {"anos", "prefixada", "ipca_mais", "breakeven"} <= set(vertice)
    assert {"boletim", "linhas", "leitura"} <= set(dados["focus"])
    assert dados["focus"]["leitura"]
    for linha in dados["focus"]["linhas"]:
        assert {"indicador", "ano", "mediana", "revisao_9sem"} <= set(linha)
    assert "conversa" not in dados  # morta fora do JSON público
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
        assert {"titulo", "fonte", "data", "tema", "resumo", "url",
                "relevancia", "impacto_posicoes"} <= set(item)
        assert item["resumo"] and item["relevancia"]
        for impacto in item["impacto_posicoes"]:
            assert impacto["posicao"] in ("pós-fixado", "pré-fixado",
                                          "IPCA+", "bolsa", "câmbio")
            assert impacto["leitura"]


def test_base_fora_da_leitura_vira_ausencia_declarada(dados):
    estados = {b["nome"]: b["estado"] for b in dados["auditoria"]["bases"]}
    secoes_ausentes = {a["secao"] for a in dados["ausencias"]}
    if estados.get("Mercados globais") != "ok":
        # Minério/DXY têm base própria e não zeram junto (23/12).
        assert {r["ativo"] for r in dados["overnight"]} <= {
            "Minério de ferro 62% Fe", "DXY (dólar global)"}
        assert "overnight" in secoes_ausentes
    if estados.get("Curvas ANBIMA") != "ok":
        assert dados["curva"]["data"] is None
        assert dados["curva"]["vertices"] == []
        assert dados["curva"]["explicacao"]  # definição mesmo sem curva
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
    assert dados["veredito"]["manchete"] == \
        "Sem dados aprovados para resumir o cenário"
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
    # Auditoria com erro bloqueante: exit 1 e destino publicado NÃO
    # é gravado; diagnóstico vai para .reprovado.json.
    assert codigo == 1
    assert not saida.exists()
    dados = json.loads((saida.with_name("dados.json.reprovado.json"))
                       .read_text(encoding="utf-8"))
    assert set(SCHEMA) <= set(dados)
    assert not saida.with_suffix(".json.tmp").exists()


# ------------------------------------- contrato dados/textos (feedback)
_JARGAO_BANIDO = ("carrego", "ex-ante", "ex-post", "limiar da regra",
                  "regra de 10", "nossa última conversa",
                  "abertura do assessor", "DEFENSIVO COM")


def test_textos_publicos_sem_jargao(dados):
    textos = [dados["veredito"]["manchete"], dados["veredito"]["resumo"],
              dados["veredito"]["leitura"],
              dados["veredito"]["juro_real_detalhe"],
              dados["focus"]["leitura"], dados["curva"]["explicacao"]]
    textos += [c["leitura"]
               for c in dados["veredito"]["significado_classes"]]
    textos += [i["leitura"] + i["explicacao"] + i["contexto"]
               for i in dados["indicadores"]]
    for texto in textos:
        for jargao in _JARGAO_BANIDO:
            assert jargao.lower() not in texto.lower(), (jargao, texto[:120])


def test_conversa_morta_fora_do_json_publico(dados):
    assert "conversa" not in dados


def test_conversa_sem_noticia_usa_semana_e_declara():
    textos = abertura.conversation_texts({
        "date_label": "20/12/2026", "sem_noticia_relevante": True,
        "semana": ["Ibovespa -0,33% na semana (vs 10/12)"],
        "selic": 13.75, "ipca12": 4.82})
    moderado = textos["WhatsApp — moderado"]
    assert "Sem manchete relevante" in moderado
    assert "-0,33%" in moderado
    assert "carteira" not in moderado.lower()
    for jargao in _JARGAO_BANIDO:
        assert jargao.lower() not in moderado.lower()


def test_glossario_e_resumo_curto():
    assert "PAF" not in abertura.glossar_texto("O novo PAF pretende")
    assert "Banco Central reduz" in abertura.glossar_texto("BC reduz a previsão")
    assert "prévia da inflação" in abertura.glossar_texto("IPCA-15 sobe")
    assert abertura.resumo_curto("A fonte publicou só o título, sem resumo.") == ""
    assert len(abertura.resumo_curto("frase. " * 60)) <= 195
    assert abertura.impacto_curto("fiscal")
    assert abertura.impacto_curto("sem_canal_mapeado") == ""


def test_tiles_simples_selo_barra_proxima(dados):
    for tile in dados["indicadores"]:
        assert {"nome_curto", "valor_curto", "delta_curto", "selo",
                "barra", "proxima_curta", "spark",
                "referencia_detalhe"} <= set(tile)
        assert isinstance(tile["spark"], list)
        assert tile["barra"] is None or 2 <= tile["barra"] <= 98
        assert len(tile["selo"].split()) <= 5
        if tile["valor"] == "—":
            assert tile["selo"] == "" and tile["barra"] is None
    ipca = next(t for t in dados["indicadores"] if t["nome"] == "IPCA 12 meses")
    if ipca["valor"] != "—":
        assert ipca["selo"] in ("acima do teto (4,50%)",
                                "dentro da meta (teto 4,50%)",
                                "abaixo da meta (piso 1,50%)")
    vix = exportar_front._tile_simples({
        "nome": "VIX", "valor": "17,4", "delta": "-14,67% vs ant.",
        "contexto": "Percentil 50 desde jan/2022", "leitura": "",
        "proxima": "preço de mercado, sem divulgação agendada"})
    assert vix["valor_curto"] == "17,4 pts" and vix["selo"] == "medo baixo (<20)"
    assert vix["barra"] == 50 and vix["proxima_curta"] is None
    # Régua VIX = convenção sólida: <20 calmo, 20–30 atenção, >30 medo.
    for valor, selo in ((17.4, "medo baixo (<20)"), (25.0, "atenção (20–30)"),
                        (31.0, "medo alto (30–40)"), (45.0, "medo extremo (>40)")):
        assert exportar_front._selo_tile("VIX", valor, None, 50, "") == selo
    # Corte absoluto inventado não volta: juro julga-se pela faixa histórica.
    assert exportar_front._selo_tile("UST 10a", 4.98, None, 50, "") == "juro americano"
    assert exportar_front._selo_tile("UST 10a", 4.98, None, 90, "") == "perto do topo da faixa"
    assert exportar_front._selo_tile("Inadimplência total", 4.2, None, 50, "") == "atraso no crédito"
    assert exportar_front._selo_tile("IPCA do mês", 0.36, None, 50, "") == "inflação do mês"
    assert exportar_front._selo_tile("IPCA do mês", 0.60, None, 50, "") == "acima do ritmo do teto"


def test_noticia_impacto_por_tema_e_sem_canal():
    inflacao = abertura.news_impact(
        "IPCA sobe acima do esperado em novembro", "", "Inflação e juros",
        "Brasil")
    assert inflacao["categoria"] == "inflacao"
    posicoes = {i["posicao"] for i in inflacao["impacto_posicoes"]}
    assert {"pós-fixado", "pré-fixado", "IPCA+", "bolsa"} <= posicoes
    fiscal = abertura.news_impact("Dívida pública sobe e déficit preocupa")
    assert fiscal["categoria"] == "fiscal"
    outro = abertura.news_impact("Festival de cinema anuncia programação")
    assert outro["impacto_posicoes"] == []
    assert "Não identifiquei canal direto" in outro["relevancia"]


def test_semana_rotulada_e_ausencia_declarada():
    texto, delta = abertura.week_text(
        [("2026-12-10", 100.0), ("2026-12-17", 101.2)])
    assert texto == "+1,20% na semana (vs 10/12)" and delta == pytest.approx(1.2)
    texto, delta = abertura.week_text([("2026-12-17", 100.0)])
    assert delta is None and "semana indisponível" in texto
    # observação velha demais não vira "semana"
    texto, delta = abertura.week_text(
        [("2026-11-20", 100.0), ("2026-12-17", 101.0)])
    assert delta is None


def test_motivo_overnight_so_com_fonte():
    noticias = [{"titulo": "Fed sinaliza juros altos", "fonte": "Federal Reserve",
                 "data": "18/12/2026", "resumo": ""}]
    motivo = exportar_front.motivo_overnight("UST 10a", noticias)
    assert "Federal Reserve" in motivo and "não causa confirmada" in motivo
    assert exportar_front.motivo_overnight("VIX", noticias) == \
        "sem motivo identificado nas fontes coletadas"
    assert exportar_front.motivo_overnight("UST 10a", []) == \
        "sem motivo identificado nas fontes coletadas"


def test_agenda_porque_por_tema():
    assert "expectativa de juros" in exportar_front.agenda_porque(
        "IPCA (mês)", "Brasil")
    assert "revisaram" in exportar_front.agenda_porque(
        "Focus (expectativas)", "Brasil")
    fora = exportar_front.agenda_porque("Inflação (HICP) (Eurostat)", "Europa")
    assert "dado de fora" in fora


def _exportador_forcado(aprovadas):
    from zoneinfo import ZoneInfo
    exp = exportar_front.Exportador(
        ROOT, _agora_da_auditoria().replace(tzinfo=ZoneInfo("America/Sao_Paulo")))
    exp.auditoria()
    exp.approved = set(exp.approved) | set(aprovadas)
    return exp


def test_overnight_e_curva_caminho_pc():
    """Na cópia local mundo/curva estão fora da auditoria; no PC, ok.

    Força a aprovação sobre os arquivos locais e confere semana, motivo
    e explicação com número — o código tem de funcionar lá.
    """
    exp = _exportador_forcado({"Mercados globais", "Curvas ANBIMA"})
    noticias = [{"titulo": "Fed sinaliza juros altos por mais tempo",
                 "fonte": "Federal Reserve", "data": "18/12/2026",
                 "resumo": ""}]
    overnight, _ = exp.overnight(noticias)
    assert overnight
    vix = next(r for r in overnight if r["ativo"] == "VIX")
    assert "na semana" in vix["semana"]  # histórico local tem ~2 anos
    ust = next(r for r in overnight if r["ativo"] == "UST 10a")
    assert "Federal Reserve" in ust["motivo"]
    curva = exp.curva()
    assert curva["vertices"] and "Em 5 anos" in curva["explicacao"]
    tiles = {t["nome"]: t for t in exp.indicadores([])}
    assert "abaixo de 20" in tiles["VIX"]["leitura"] or \
        "patamar" in tiles["VIX"]["leitura"]
    assert "Percentil" in tiles["VIX"]["contexto"]
    assert tiles["Breakeven 5a (Fisher)"]["valor"] != "—"


def test_diferencial_sintetico_contexto_e_semana(tmp_path):
    pasta = tmp_path / "data/curto_prazo"
    pasta.mkdir(parents=True)
    linhas = ["data,br_10y,us10y,spread_pb"]
    for i in range(30):
        linhas.append(f"2026-11-{i + 1:02d},14.0,5.0,{800 + i * 4}")
    linhas.append("2026-12-11,14.16,4.98,918")
    linhas.append("2026-12-18,14.16,4.98,918")
    (pasta / "risco_brasil_spread_10y.csv").write_text(
        "\n".join(linhas), encoding="utf-8")
    from zoneinfo import ZoneInfo
    exp = exportar_front.Exportador(
        tmp_path, _agora_da_auditoria().replace(
            tzinfo=ZoneInfo("America/Sao_Paulo")))
    exp.approved = {"Diferencial de juros BR–EUA"}
    tile = next(t for t in exp.indicadores([])
                if t["nome"] == "Diferencial BR–EUA 10a")
    assert tile["valor"] == "918 bp"
    assert "918 bp" in tile["leitura"] and "na semana" in tile["leitura"]
    assert "Percentil" in tile["contexto"]


def test_fgv_seis_indices_leitura_mais_recente(tmp_path):
    pasta = tmp_path / "data/sondagens_fgv"
    pasta.mkdir(parents=True)
    siglas = ["ICE", "ICC", "ICI", "ICS", "ICOM", "ICST"]
    linhas = ["sigla,nome,mes_ref,data_divulgacao,pontos,delta_pts,url,titulo"]
    # consolidado ordenado por (sigla, mes_ref), como o coletor grava
    for sigla in siglas:
        for mes, pontos in (("2026-10", 90.0), ("2026-11", 91.0),
                            ("2026-12", 92.5)):
            linhas.append(f"{sigla},Índice {sigla},{mes},2026-12-20,"
                          f"{pontos},1.5,,")
    (pasta / "sondagens_fgv_consolidado.csv").write_text(
        "\n".join(linhas), encoding="utf-8")
    from zoneinfo import ZoneInfo
    exp = exportar_front.Exportador(
        tmp_path, _agora_da_auditoria().replace(
            tzinfo=ZoneInfo("America/Sao_Paulo")))
    exp.approved = {"Confiança FGV"}
    brasil = exp.brasil({})
    fgv = [linha for secao in brasil["secoes"] for linha in secao["linhas"]
           if linha["rotulo"].startswith("Confiança FGV —")]
    assert len(fgv) == 6
    assert [linha["rotulo"].split("Índice ")[-1] for linha in fgv] == siglas
    assert all(linha["referencia"] == "12/2026" for linha in fgv)
    assert all(linha["valor"] == "92,5 pts" for linha in fgv)


def test_manchete_especifica_nao_obvia(dados):
    v = dados["veredito"]
    assert v["manchete"] and v["subtitulo"]
    assert "pagando bem quem fica" not in v["manchete"]
    assert "cautela com prazo longo" not in v["manchete"].lower()


def test_selos_noticia_seta_e_classe():
    # Sistema do Wallace (21/12): fato = seta única; projeção = ▲▼
    # juntas; azul (espera) só com expectativa conhecida.
    fiscal = exportar_front.selos_noticia(
        "fiscal", "Dívida Pública Federal sobe e atinge recorde")
    assert any(x["classe"] == "pré" and x["estado"] == "fato"
               and x["direcao"] == "pressiona" and x["porque"]
               for x in fiscal)
    assert not any(x["classe"] == "pós" for x in fiscal)
    # Projeção de dívida em nível nominal SEM cenário base
    # comparável: ▲▼ neutro, sem azul (Wallace 21/12: 11,5 tri
    # maior que o quê?). Hover diz o cenário base e o mecanismo:
    # dívida maior pressiona a taxa, pré/IPCA+ perdem (▼).
    bases = {"bases": {"divida": "dívida bruta do governo geral hoje "
                        "83,3% do PIB (10/2026)",
                       "selic": "Selic hoje 13,75% a.a. (20/12/2026)"}}
    div = exportar_front.selos_noticia(
        "fiscal",
        "Dívida Pública Federal pode alcançar até R$ 11,5 trilhões "
        "em 2027", bases)
    assert [(x["classe"], x["estado"], x["espera"]) for x in div] == [
        ("pré", "projecao", None),
        ("IPCA+", "projecao", None)]
    assert "Cenário base" in div[0]["porque"]
    assert "83,3% do PIB" in div[0]["porque"]
    assert "sem azul" in div[0]["porque"]
    assert "derruba o preço de quem já tem título prefixado longo" in div[0]["porque"]
    # Com cenário base nominal (estoque DPF): nominal futuro > hoje
    # é aritmética, não expectativa — sem azul, hover com horizonte,
    # crescimento implícito e os dois números.
    bases_dpf = {"bases": {**bases["bases"], "divida_dpf":
        "estoque da Dívida Pública Federal em mercado hoje "
        "R$ 9,50 tri (10/2026, Tesouro Nacional)"}}
    div_dpf = exportar_front.selos_noticia(
        "fiscal",
        "Dívida Pública Federal pode alcançar até R$ 11,5 trilhões "
        "em 2027", bases_dpf)
    assert [(x["classe"], x["espera"]) for x in div_dpf] == [
        ("pré", None), ("IPCA+", None)]
    assert "R$ 9,50 tri (10/2026" in div_dpf[0]["porque"]
    assert "R$ 11,5 trilhões" in div_dpf[0]["porque"]
    assert "em 2027" in div_dpf[0]["porque"]
    assert "sem azul" in div_dpf[0]["porque"]
    # Auditoria adversarial 21/12: intenção não é fato nem azul;
    # Ormuz risco sem azul; Selic deve cair projeta com número;
    # déficit fluxo != estoque.
    gov = exportar_front.selos_noticia(
        "fiscal", "Governo quer aumentar arrecadação para reduzir dívida pública", bases)
    assert gov and all(x["estado"] == "projecao" and x["espera"] is None for x in gov)
    ormuz = exportar_front.selos_noticia(
        "commodities", "Irã ameaça restringir petróleo no Estreito de Ormuz")
    assert ormuz[0]["espera"] is None
    selic12 = exportar_front.selos_noticia(
        "juros", "Selic deve cair para 12% em 2027, projeta Focus", bases)
    assert selic12[0]["espera"] == "favorece" and "12%" in selic12[0]["porque"]
    defic = exportar_front.selos_noticia(
        "fiscal", "Déficit deve aumentar para R$ 100 bilhões", bases)
    assert defic[0]["espera"] is None and "fluxo" in defic[0]["porque"]
    # % do PIB comparável à base: azul no lado certo.
    div_pct = exportar_front.selos_noticia(
        "fiscal", "Dívida bruta pode chegar a 90% do PIB em 2027",
        bases)
    assert div_pct[0]["espera"] == "pressiona"
    div_pct_menor = exportar_front.selos_noticia(
        "fiscal", "Dívida bruta pode cair para 75% do PIB em 2027",
        bases)
    assert div_pct_menor[0]["espera"] == "favorece"
    dolar = exportar_front.selos_noticia(
        "cambio_bolsa", "Dólar cai 0,31% e fecha a semana a R$ 5,65")
    assert [(x["classe"], x["estado"], x["direcao"]) for x in dolar] == [
        ("câmbio", "fato", "pressiona")]
    # Caso Wallace, contrato 23/12: fatos do pregão; inflação EUA
    # "no radar" sem marcador de release na agenda = sem selo de
    # projeção (não projeta "quando sair" sem release confirmado).
    caso = exportar_front.selos_noticia(
        "inflacao",
        "Ibovespa sobe com reforma tributária e inflação dos EUA no "
        "radar; dólar cai")
    assert [(x["classe"], x["estado"], x["direcao"], x["espera"])
            for x in caso] == [
        ("bolsa", "fato", "favorece", None),
        ("câmbio", "fato", "pressiona", None)]
    # Projeção com direção publicada: azul só com número projetado
    # ou base comparável (consolidação 23/12). Sem base, ▲▼ neutro
    # com a nota; com a base do UST 10a, azul no lado esperado.
    eua = exportar_front.selos_noticia(
        "inflacao", "Inflação nos EUA antecipa altas de juros: o que muda")
    assert [(x["classe"], x["estado"], x["espera"]) for x in eua] == [
        ("pré", "projecao", None)]
    assert "sem lado azul" in eua[0]["porque"]
    eua_base = exportar_front.selos_noticia(
        "inflacao", "Inflação nos EUA antecipa altas de juros: o que muda",
        {"bases": {"ust10": "juro EUA 10 anos hoje 5,01%"}})
    assert eua_base[0]["espera"] == "pressiona"
    assert "cenário base" in div[0]["porque"]
    selic = exportar_front.selos_noticia(
        "juros", "Selic cai para 13,25% em 2027, projeta Focus", bases)
    assert "Selic hoje 13,75%" in selic[0]["porque"]
    assert [(x["classe"], x["estado"], x["espera"]) for x in selic] == [
        ("pré", "projecao", "favorece"),
        ("pós", "projecao", "pressiona")]
    # Focus do IPCA cheio (0,70%) não é consenso da prévia: comparar
    # com o IPCA-15 anterior (0,22%) inventava azul. Sem lado marcado,
    # número rotulado pelo que é (rodada 21/12 20:17).
    exp = {"ipca-15": {"valor": 0.70, "anterior": 0.22,
                       "rotulo": "Focus IPCA 12/2026 (boletim 11/12)"}}
    ipca15 = exportar_front.selos_noticia(
        "inflacao", "Mercado à espera do IPCA-15, que sai amanhã", exp)
    assert [(x["classe"], x["estado"], x["espera"]) for x in ipca15] == [
        ("pré", "projecao", None)]
    assert "Focus" in ipca15[0]["porque"]
    assert "não é consenso da prévia" in ipca15[0]["porque"]
    # Sem marcador de release, prévia não ganha selo (23/12).
    sem = exportar_front.selos_noticia(
        "inflacao", "Mercado à espera do IPCA-15, que sai amanhã")
    assert sem == []
    # Fato publicado segue seta única.
    fato = exportar_front.selos_noticia(
        "inflacao", "Inflação nos EUA subiu acima do esperado")
    assert [(x["classe"], x["estado"], x["direcao"]) for x in fato] == [
        ("pré", "fato", "pressiona")]
    # Sem mecanismo defensável, sem selo; aceleração sem surpresa e
    # "início positivo" fora de bolsa também não selam.
    for titulo in (
            "IPCA acelera dentro do esperado em dezembro",
            "Início positivo do ano para o crédito imobiliário",
            "Setor produtivo elogia adiamento da reforma tributária",
            "Festival de cinema"):
        assert exportar_front.selos_noticia("fiscal", titulo) == [], titulo


def test_agenda_campos_curtos_e_conceito(dados):
    for e in dados["agenda"]:
        assert {"anterior_curto", "expectativa_curta", "ano_passado",
                "conceito"} <= set(e)


def test_tripe_numero_referencia_consequencia_no_front():
    """Regra Wallace 20/12 20:27: nível + referência pra julgar +
    consequência, clicável; termo difícil não fica solto na tela."""
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "Inflação que o mercado espera (5 anos)" in app
    assert '"Inflação de equilíbrio 5a"' not in app  # nome exibido
    assert "faixaJulgamento" in app and "Pra julgar: faixa de" in app
    assert "puxa o dólar" in app  # consequência do juro EUA 10a
    for termo in ("UST 10a", "VIX", "Diferencial BR–EUA 10a", "IBC-Br mensal",
                  "Breakeven 5a (Fisher)", "Crédito / PIB"):
        assert f'"{termo}"' in app
    assert exportar_front._NOME_CURTO["Breakeven 5a (Fisher)"] == \
        "Inflação que o mercado espera (5 anos)"


def test_matriz_sem_celula_em_branco(dados):
    """Wallace 21/12: TAXA DE HOJE em branco p/ IPCA+/Crédito/FIIs.
    IPCA+ usa taxa real do Tesouro da base; crédito/FII dizem como
    pagam (sem taxa única honesta) — nunca "sem preço"/vazio."""
    for item in dados["alocacao"]["matriz"]:
        assert item["preco"] and "sem preço" not in item["preco"], item
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "Quanto paga (data na linha)" in app and "precoClasse" in app
    assert 'test(/sem preço/.test(m.preco' not in app  # não apaga mais


def test_spark_janela_por_frequencia():
    """Wallace 21/12: gráfico tem que declarar a janela e terminar no
    valor exibido. Mensal não pode virar 90 meses (7,5 anos)."""
    import pandas as pd
    # Wallace 21/12 (tarde): caminho real, não reta de 2 pontos.
    # Diário 30 pregões, mensal 12 meses, trimestral 8 trimestres,
    # com ponto-base (31/13/9) pra variação ser exatamente a janela.
    for freq, rotulo, n in (("D", "30 pregões", 31), ("M", "12 meses", 13),
                            ("Q", "8 trimestres", 9)):
        frame = pd.DataFrame({
            "data": pd.date_range("2020-01-01", periods=200, freq=freq),
            "valor": range(200)})
        spark, janela = exportar_front._spark_com_janela(frame)
        assert rotulo in janela and spark[-1] == 199
        assert len(spark) == n and spark[0] == 199 - (n - 1)
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    # Combinado Wallace 21/12, sem desvio: verde subiu, vermelho caiu,
    # em tudo, gráfico com caminho real na janela rotulada e número
    # da mesma janela embaixo. Linha branca foi desvio e saiu; reta
    # de 2 pontos (sparkDelta na grade/card) também saiu.
    assert '"#e5e7eb"' not in app
    assert "linha branca" not in app.lower().replace(
        "nada de linha branca/âmbar/cinza", "")
    assert "sparkHTML(t.caminho)" in app
    assert "ibov.caminho" in app and "dolar.caminho" in app
    assert "ipca.caminho" in app
    assert "sparkHTML(t.sparkDelta)" not in app
    assert "gráfico ${t.janelaRotulo}:" in app  # sem repetir o período
    assert "em ${t.janelaRotulo}" not in app
    assert "histórico: ${esc(t.sparkJanela)}" not in app
    # Wallace 21/12 15:20: dia/semana e delta vs anterior neutros com
    # seta; uma cor de direção por bloco (gráfico da janela longa).
    # Frente 2 (23/12): o big4 trocou o texto corrido ctx1 (que
    # variacoesNeutras coloria) por chip neutro com seta+sinal
    # (chipBig) — a chamada antiga saiu de propósito e não volta.
    assert "variacoesNeutras(ctx1)" not in app
    assert "ctx1" not in app
    assert ('<b class="neutro-txt">${v > 0 ? "▲ +" : v < 0 ? "▼ −"'
            in app)  # chipBig: dia/semana neutros com seta+sinal
    assert "colorirVariacoes" not in app
    assert '<span class="neutro-txt">${seta}' in app
    # Wallace 21/12 15:37 (opção A): seta não substitui sinal —
    # dia/semana neutros com +/− e seta, cards, grade e Focus.
    assert '"▲ +" : "▼ -"' in app  # grade/Focus (seta+sinal)
    assert 'replace(/^[+-]/, "")' not in app  # grade não apaga o sinal
    assert 'q.acumulado < 0 ? "-"' in app  # sequência Focus com sinal


def test_spark_delta_e_semana_janela_exata():
    """Grade: anterior->atual. Card: ponto-base da semana->atual."""
    import pandas as pd
    from types import SimpleNamespace
    frame = pd.DataFrame({
        "data": pd.to_datetime(
            ["2026-12-04", "2026-12-11", "2026-12-14", "2026-12-18"]),
        "valor": [6.0, 5.74, 5.79, 5.68]})
    assert exportar_front._spark_delta(frame) == [5.79, 5.68]
    assert exportar_front._spark_delta(frame.assign(valor=[1, 1, 1, 1])) == []
    abertura = SimpleNamespace(
        week_change=lambda pairs: {"base_date": pd.Timestamp("2026-12-11"),
                                   "last_date": pd.Timestamp("2026-12-18")})
    assert exportar_front._spark_semana(frame, abertura) == [5.74, 5.79, 5.68]


def test_manchete_brasil_primeiro_com_pais_e_porque():
    """Regressão 21/12/2026: IPCA-15 e BEA no mesmo dia (23/12) e a
    manchete saiu "renda e gastos pessoais", sem país nem porquê."""
    exp = exportar_front.Exportador.__new__(exportar_front.Exportador)
    exp.m = {"term": type("T", (), {
        "fmt_br": staticmethod(lambda v, d=2, suf="": f"{v:.2f}".replace(".", ",") + suf)})()}
    agenda = [
        {"evento": "Renda e gastos pessoais (BEA)", "regiao": "EUA",
         "impacto": "Alto", "dias": 2, "data": "23/12/2026", "hora": "10:30",
         "anterior_curto": "", "expectativa_curta": "", "porque": ""},
        {"evento": "Brasil: IPCA-15 (IBGE)", "regiao": "Brasil",
         "impacto": "Alto", "dias": 2, "data": "23/12/2026", "hora": "09:00",
         "anterior_curto": "0,22%", "expectativa_curta": "", "porque": ""},
    ]
    manchete, subtitulo = exp._manchete({}, agenda, [], None, None, False)
    assert "prévia da inflação (IPCA-15)" in manchete
    assert "renda e gastos" not in manchete
    assert "prévia do IPCA" in subtitulo and "prateleira" not in subtitulo
    # Sem fato brasileiro: nome completo com país e porquê em meia frase.
    manchete, subtitulo = exp._manchete({}, agenda[:1], [], None, None, False)
    assert "renda e gastos das famílias nos EUA" in manchete
    assert "inflação de serviços nos EUA" in subtitulo


def test_agenda_curto_focus_proxy_rotulado_e_ano_passado_mes_certo():
    """Regressão 21/12/2026: "esperado 0,70%" do IPCA-15 era Focus do
    IPCA cheio sem rótulo, e "ano passado 0,20% em 11/25" era o mês
    errado (divulgação de 23/12 refere dez: 0,25% em 12/25)."""
    import pandas as pd
    exp = exportar_front.Exportador.__new__(exportar_front.Exportador)
    exp.pd = pd
    exp.m = {"term": type("T", (), {
        "fmt_br": staticmethod(
            lambda v, d=2, suf="": f"{v:.2f}".replace(".", ",") + suf)})()}
    def serie(valores):
        pad = pd.DataFrame({
            "data": pd.date_range("2024-01-01", periods=12, freq="MS"),
            "valor": [0.1] * 12})
        real = pd.DataFrame({
            "data": pd.to_datetime(
                ["2025-11-01", "2025-12-01", "2026-11-01"]),
            "valor": valores})
        return pd.concat([pad, real]).reset_index(drop=True)
    series = {
        "data/precos/ipca15_mensal_ibge.csv": serie([0.20, 0.25, 0.22]),
        "data/precos/ipca_mensal_ibge.csv": serie([0.18, 0.33, 0.36]),
    }
    exp._serie = lambda caminho: series[caminho]
    ant, esp, ano = exp._agenda_curto(
        "Brasil: IPCA-15 (IBGE)", "IPCA-15 (%): 0,22 (11/2026)",
        "Focus IPCA 12/2026: 0,70% (coleta até 15/12/2026)",
        data_evento=pd.Timestamp("2026-12-23"))
    assert ant == "0,22%"
    assert esp == "referência Focus IPCA cheio de dez/26: 0,70%"
    assert ano == "0,25% em 12/25"
    # IPCA cheio: Focus mensal é comparável, sem qualificador; a
    # divulgação de 12/01 refere dez, ano passado é dez/25.
    ant, esp, ano = exp._agenda_curto(
        "Brasil: IPCA (IBGE)", "IPCA (%): 0,36 (11/2026)",
        "Focus IPCA 12/2026: 0,70% (coleta até 15/12/2026)",
        data_evento=pd.Timestamp("2027-01-12"))
    assert (ant, esp, ano) == ("0,36%", "0,70% · Focus de dez/26", "0,33% em 12/25")
    # Copom: Focus de fim de ano não vira consenso da reunião.
    _, esp, _ = exp._agenda_curto(
        "Copom (BCB)", "",
        "Focus Selic fim de 2026: 13,75% (não é consenso da reunião)",
        data_evento=pd.Timestamp("2027-01-27"))
    assert esp == "referência Focus fim de ano: 13,75%"
    # Front: sem seta de direção comparando proxy Focus ao anterior.
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "espOutraSerie" in app

def test_escada_selic_decisoes_24_meses():
    """Wallace 21/12: Selic sem gráfico ficou ruim. Escada de decisões
    24 meses, degrau em cada mudança; parada sem mudança, sem gráfico."""
    import pandas as pd
    frame = pd.DataFrame({
        "data": pd.date_range("2024-01-01", "2026-12-20", freq="D"),
        "valor": [12.25] * 400 + [15.0] * 400 + [13.75] * 285})
    esc = exportar_front._escada(frame)
    assert esc["meses"] == 24 and esc["degraus"][0][1] == 12.25
    assert [d[1] for d in esc["degraus"]] == [12.25, 15.0, 13.75, 13.75]
    assert esc["degraus"][-1][0] == "2026-12-20"
    parada = frame.assign(valor=13.75)
    assert exportar_front._escada(parada) is None
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    # Híbrido H (23/12): sem gráfico de escada empilhado no big4;
    # a escada sustenta os prazos do fallback (JSON antigo) e o
    # gráfico segue na grade de indicadores.
    assert "escadaHTML(tile.escada, true)" not in app
    assert "selicJanelasFallbackH" in app
    assert "escadaHTML(t.escada)" in app
    assert "escada de decisões" in app

def test_proativa_1716_faixa_selo_e_linguagem():
    """Varredura 21/12 17:16: faixa truncada no ponto de milhar,
    selo IPCA+ com texto de pré, frase EUA quebrada, prateleira."""
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert r"faixa de (.+?) a (.+?)(?:;|\.(?:\s|$))" in app
    assert "some da prateleira" not in app
    selos = exportar_front.selos_noticia(
        "fiscal",
        "Dívida Pública Federal pode alcançar até R$ 11,5 trilhões em 2027",
        {"bases": {"divida_dpf": "estoque da Dívida Pública Federal em "
                   "mercado hoje R$ 9,50 tri (10/2026, Tesouro Nacional)"}})
    por_classe = {s["classe"]: s["porque"] for s in selos}
    assert "título prefixado longo" in por_classe["pré"]
    assert "tem IPCA+ longo" in por_classe["IPCA+"]
    assert "prêmio da taxa longa sobe" not in por_classe["pré"]
    selos_eua = exportar_front.selos_noticia(
        "inflacao", "Inflação nos EUA antecipa altas de juros", {})
    assert "EUA a projeção" not in selos_eua[0]["porque"]

def test_proativa_1724_montador_consolidado_agenda():
    """Rodada 21/12 17:24: pós nunca é travar taxa, carência não é
    prazo, consolidado sem total mágico, agenda comércio/serviços."""
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "function tipoEfetivo()" in app
    assert "car[êe]ncia" in app
    assert "pagando bem hoje" not in app
    assert "confirma a direção escrita na frente" in app
    assert "de ${totalSinais} sinais confirmam" not in app
    assert "inflação esperada" in app  # simulador compõe com Focus
    assert "tesouro_todos" in app  # filtro por tipo, sem corte silencioso
    assert "consumo das famílias" in exportar_front.agenda_porque(
        "Varejo PMC (IBGE)", "Brasil")
    assert "Fluxo de comércio" in exportar_front.agenda_porque(
        "Comércio internacional (BEA)", "EUA")
    assert "maior setor" in exportar_front.agenda_porque(
        "Serviços PMS (IBGE)", "Brasil")
    assert "gerentes de compras" in exportar_front._CONCEITO_AGENDA(
        "PMI (atividade)", "China")

def test_montador_frase_do_dia_dois_tons():
    """Montador novo 21/12: genérico por objetivo, frase do dia
    escrita, objeção esperar respondida, tons direto/consultivo."""
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "FRASES_DIA" in app and "montador_dia" in app
    assert '"direto", "Direto"' in app and '"consultivo", "Consultivo"' in app
    assert "uma operação de renda fixa" in app
    assert "um título de renda fixa" in app and "banco bom" not in app
    assert "um título pré-fixado" in app
    for banida in ("sem compromisso", "sem pressa", "rapidinho"):
        assert banida not in app
    frases = json.loads((ROOT / "data/montador/frases_dia.json")
                        .read_text(encoding="utf-8"))
    assert len(frases["frases"]) == 7
    for tons in frases["frases"].values():
        assert set(tons) == {"direto", "consultivo"}
        for paragrafos in tons.values():
            junto = " ".join(paragrafos)
            assert "{produto}" in junto
            assert "Me sinaliza o melhor horário" in junto
            # Chip de tipo muda o argumento mesmo com produto digitado
            # (defeito 21/12 17:53): marcador em todo texto e frase-base
            # neutra, sem lógica de pré vazando pro pós/IPCA+.
            assert "{argumento_tipo}" in junto
            assert "trava a taxa" not in junto
            assert "pré longo cai" not in junto
    assert "function argumentoTipo(c)" in app
    assert "if (montador.tipo) return montador.tipo;" in app
    # Argumento curto de vendedor, sem aula pro cliente (21/12 17:57).
    # Pré/IPCA+ não se vende como levar até o vencimento (21/12 23:35,
    # título de 20 anos pra cliente de 60) nem com compliance
    # ("extrato oscila", 23:40): linha aprovada 23:42 — título de
    # qualidade, taxa que só existe porque o juro está alto, entra
    # agora e realiza quando o ciclo virar, sem promessa de prazo.
    assert "título de qualidade, com taxa que só existe porque o " \
           "juro está alto. Entramos agora e realizamos quando o " \
           "ciclo virar" in app                                     # pré
    assert "acompanha o CDI enquanto a Selic estiver alta" in app  # pós
    assert "título de qualidade que protege da inflação, com taxa " \
           "que só existe porque o juro está alto" in app          # IPCA+
    # Varredura: nenhum argumento de venda do site com compliance.
    for compliance in ("se virar contra, o extrato oscila",
                       "contra, o extrato oscila",
                       "contra o extrato oscila",
                       "pode ajudar ou atrapalhar"):
        assert compliance not in app, compliance
    assert app.count("realizamos quando o ciclo virar") >= 4  # só montador (genérico/desconhecido, pré/IPCA+)
    for furada in ("trava a taxa de hoje até o vencimento",
                   "se ficar até o vencimento",
                   "você já entrou numa ótima operação",
                   "no vencimento${conta.premissa"):
        assert furada not in app, furada
    assert "esse número aqui não é o da saída antecipada" in app
    # Frase do dia futura não reintroduz a furada: exportador recusa.
    exportador = (ROOT / "exportar_front.py").read_text(encoding="utf-8")
    for banida in ('"até o vencimento"', '"levar até"', '"ótima operação"',
                   '"extrato oscila"', '"se virar contra"'):
        assert banida in exportador, banida
    for tons in frases["frases"].values():
        for paragrafos in tons.values():
            junto = " ".join(paragrafos).lower()
            assert "até o vencimento" not in junto
            assert "ótima operação" not in junto
    for aula in ("Sendo pré-fixado", "Sendo pós-fixado", "Sendo IPCA+",
                 "a lógica é", "poder de compra: ele paga"):
        assert aula not in app


def test_focus_didatico_consequencia_sem_repetir_periodo():
    """Wallace 21/12 18:34: "subiu em 7 das últimas 9 semanas
    +1,09 p.p. em 9 semanas" não dizia quem subiu o quê nem pra quê.
    Agora: mercado subiu/cortou a projeção, acumulado uma vez no
    período, consequência prática, gráfico na mesma janela (9 sem.)
    e sem a coluna revisão 4 sem. que brigava com a sequência."""
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "Mercado subiu a projeção de" in app
    assert "Mercado cortou a projeção de" in app
    assert "no período" in app
    assert "p.p. em ${q.semanas} semanas" not in app
    assert "revisão 4 sem.*" not in app
    assert "gráfico: 9 semanas" in app
    assert "pesa em lucro, emprego e crédito" not in app
    assert "rev.spark.slice(-10)" in app
    # Câmbio acumula em R$, não em p.p. (erro da tela antiga).
    assert 'sinal}R$ ${fmt(Math.abs(q.acumulado))}' in app
    for cons in ("segura o corte da Selic", "Pós segue acompanhando a Selic",
                 "derruba o lucro das empresas e aumenta o risco de quem emprestou pra elas",
                 "menos alívio no câmbio"):
        assert cons in app, cons
    # Varredura: número sem utilidade ganha consequência ou sai.
    for txt in ("ritmo recente:", "praticamente parado no mês",
                "colchão do BC contra saída de dólar",
                "prêmio pra ficar no Brasil",
                "parte que demora a cair"):
        assert txt in app, txt


def test_proximos_dias_igual_prototipo_opcao1():
    """Wallace 21/12 19:57: agenda igual ao protótipo aprovado
    (agenda-terminal Opção 1) — DATA | HORA | DADO | ANTERIOR |
    ESPERADO | IMPACTO, anterior/esperado lado a lado numa linha,
    variação com sinal e cor, consequência curta sem buraco."""
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "front" / "app.css").read_text(encoding="utf-8")
    # Grade de 6 colunas do protótipo, cabeçalho completo.
    assert "grid-template-columns:50px 42px minmax(0,1fr) 64px 118px 54px" in css
    assert "<span>Data</span><span>Hora</span><span>Dado</span>" in app
    assert '<span class="r">Anterior</span>' in app
    # Rodada 23/12: Anterior | Esperado | Resultado sempre.
    assert ">Esperado</span>" in app and ">Resultado</span>" in app
    assert "Anterior → esperado" not in app
    # Números lado a lado: duas células próprias, sem empilhar.
    assert 'class="ag-nums-m' in app and ".ag-nums-m{display:contents}" in css
    assert "ag-num-linha" not in app  # sem-nums: linha sem número, sem travessão
    # Variação com sinal e cor, inclusive no Focus proxy do protótipo.
    assert "▲ +" in app and "▼ -" in app
    assert "!/Focus/.test(esp)" not in app
    # Impacto: tracinhos neutros, sem pílula/âmbar de direção.
    assert ".ag-ticks i.on{background:#c9d4e4}" in css
    assert ".ag-imp.medio" not in css and "impacto alto" not in app
    # Redundância fora na tela (JSON antigo) e ruído de mês idem.
    assert 'replace(/\\s*um ano atrás\\s*$/i, "")' in app
    # Consequência curta igual ao protótipo, cadeia completa.
    assert "boletim anterior:" not in app and "base de comparação:" not in app
    assert "subirem segura o corte; caírem, a curva fecha" in app
    assert "Prévia forte segura o corte da Selic e a curva abre" in app
    assert "Consumo forte segura o juro dos EUA alto; canal aqui:" in app
    assert "China forte sustenta <b>minério e exportação</b>" in app
    # Rodapé do protótipo; clique no conceito preservado.
    assert "quanto o dado costuma mexer em juro, dólar e bolsa" in app
    assert "Toque no nome do dado: o que é e por que importa" in app
    assert '<details class="conceito">' in app


def test_noticia_horario_visivel_e_frescor_sem_hora_inventada():
    from pathlib import Path
    raiz = Path(__file__).resolve().parents[1]
    app = (raiz / "front" / "app.js").read_text(encoding="utf-8")
    exportador = (raiz / "exportar_front.py").read_text(encoding="utf-8")
    lens = (raiz / "content_lens.py").read_text(encoding="utf-8")
    # Instante atravessa coletor -> lens -> exportador -> front.
    assert "published_at" in lens and "publicado_em" in exportador
    assert "n.publicado_em" in app and "hoje" in app and "ontem" in app
    assert "há ${min} min" in app and "America/Sao_Paulo" in app
    # Meia-noite = só data; futuro = relógio errado, hora suprimida.
    assert "(ts.hour, ts.minute, ts.second) == (0, 0, 0)" in lens
    assert "Timedelta(minutes=10)" in exportador


def test_proativa_2017_gap_selos_agenda_montador():
    """Rodada 21/12 20:17: gap de curva não vira 30 pregões, IPCA-15
    sem delta/azul de série errada, selo alta/recua/engata, montador
    Selic+ágio pós, amortização sem conta, VGBL sem dedução."""
    import pandas as pd
    # Spark diário com buraco de 3 meses: suprime (sobram 2 pontos).
    datas = pd.bdate_range("2026-08-03", periods=29).tolist() + \
        [pd.Timestamp("2026-12-17"), pd.Timestamp("2026-12-18")]
    frame = pd.DataFrame({"data": datas, "valor": range(len(datas))})
    spark, rotulo = exportar_front._spark_com_janela(frame)
    assert spark == [] and rotulo == ""
    # Selos: padrões de pregão alta/recua/engata.
    for titulo, classe, direcao in (
            ("Ibovespa engata alta com dólar em queda", "bolsa", "favorece"),
            ("Bolsa recua e dólar sobe no pregão", "bolsa", "pressiona"),
            ("Dólar recua com fluxo estrangeiro", "câmbio", "pressiona")):
        selos = exportar_front.selos_noticia("mercado", titulo, {})
        assert any(s["classe"] == classe and s["direcao"] == direcao
                   for s in selos), (titulo, selos)
    # IPCA-15: Focus cheio não é consenso da prévia, sem azul.
    selos = exportar_front.selos_noticia(
        "inflacao", "IPCA-15 no radar do mercado",
        {"ipca-15": {"valor": 0.70, "anterior": 0.22,
                     "rotulo": "Focus IPCA cheio"},
         "bases": {}})
    assert selos and all(s["espera"] is None for s in selos)
    assert "não é consenso da prévia" in selos[0]["porque"]
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "const FRASES_DIA" not in app  # código morto removido
    assert "tesouro selic|selic" in app  # Selic+ágio é pós
    assert "amortiza|cupom" in app  # sem conta bullet
    assert "No VGBL não há dedução" in app
    assert "avisoConflito" in app and "estadoFraseDia" in app
    assert "209.067" not in app and "R$ 5,70" not in app  # sem hardcoded
    assert "taxas de hoje" not in app
    assert "idadeDias(n) <= 2" in app  # teto de idade do hoje
    assert "relevancia_num" in app
    # Curadoria: branded/corporativo sem canal macro fora.
    from conteudo_curadoria import _content_relevance
    assert _content_relevance(
        "PRIO vence cargas de petróleo em leilão", "") == 0.0
    assert _content_relevance(
        "Branded content: invista com juros altos", "") == 0.0


def test_rodada_2037_focus9_manchete_hoje_primario_url():
    """Rodada 21/12 20:37: Focus uma janela (9 sem.), manchete de
    hoje (dias=0), primário valor_bi, UST/PNAD, azul só com número
    projetado, notícia branded/esporte por URL, montador CRI/prazo."""
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "revisao_4sem" not in app and "(Focus, 4 sem.)" not in app
    assert "sequencia?.acumulado" in app and "(Focus, 9 sem.)" in app
    assert "\\b(cri|cra)\\b" in app  # sem FGC em CRI/CRA
    assert "\x08" not in app
    assert "prazos.reduce" in app  # prazo composto soma
    assert 'replaceAll("{produto}", () => prod)' in app
    assert "America/Sao_Paulo" in app and "(Brasília)" in app
    assert "branded[- ]content" in app and "esportes|futebol" in app
    exp = (ROOT / "exportar_front.py").read_text(encoding="utf-8")
    assert "revisao_4sem" not in exp and "revisao_9sem" in exp
    assert "Nas últimas 9 semanas" in exp
    assert "return 99 if d is None else d" in exp  # dias=0 é hoje
    assert "_primario12" in exp and "valor_bi" in exp
    assert 'coluna + "_data_ref"' in exp  # ust_10y_data_ref
    assert "periodo_codigo" in exp
    # Expectativa IPCA-15: número extraído mesmo com rótulo da fonte.
    agenda = [{"evento": "IPCA-15 (IBGE)", "expectativa_curta":
               "0,70% · Focus IPCA cheio (não é consenso da prévia)",
               "anterior_curto": "0,22%", "expectativa": "Focus IPCA cheio"}]
    got = exportar_front.expectativas_agenda(agenda)
    assert got["ipca-15"]["valor"] == 0.70
    assert got["ipca-15"]["anterior"] == 0.22
    # Curadoria: URL denuncia branded/esporte mesmo com dívida no título.
    from conteudo_curadoria import _content_relevance
    assert _content_relevance(
        "Inflação nos EUA antecipa altas de juros", "",
        "https://x.com/branded-content/itau") == 0.0
    assert _content_relevance(
        "Santos tem dívida e déficit recorde", "",
        "https://x.com/esportes/futebol/santos") == 0.0


def test_exportador_nao_publica_agenda_parcial_sem_essencial_br(tmp_path):
    """Auditoria gravada diz ok, mas o CSV é parcial (sem IPCA/Copom):
    agenda vira ausência declarada, não publica só estrangeiro/BR menor."""
    import pandas as pd

    agenda_dir = tmp_path / "data" / "agenda"
    agenda_dir.mkdir(parents=True)
    pd.DataFrame({
        "data": ["2026-12-23", "2026-12-24", "2026-12-28"],
        "evento": ["Brasil: varejo PMC (IBGE)",
                   "Brasil: Focus (expectativas)", "EUA: CPI"],
        "fonte": ["IBGE", "BCB", "BLS"],
        "regiao": ["BR", "BR", "US"],
    }).to_csv(agenda_dir / "agenda_releases.csv", index=False)

    class _Term:
        SRC_AGENDA = "Agenda macro"

        @staticmethod
        def read_csv(raiz, relativa):
            return pd.read_csv(raiz / relativa, dtype=str).fillna("")

    exp = exportar_front.Exportador.__new__(exportar_front.Exportador)
    exp.raiz = tmp_path
    exp.agora = datetime(2026, 12, 21, 12, 0)
    exp.m = {"term": _Term}
    exp.pd = pd
    exp.ausencias = []
    exp.approved = {"Agenda macro"}

    agenda, rotulo = exp.agenda({})
    assert agenda == [] and rotulo is None
    assert any(a["secao"] == "agenda" and "parcial" in a["motivo"]
               and "IPCA" in a["motivo"] for a in exp.ausencias)
    # Régua completa não bloqueia: IPCA + Copom futuros passam no helper.
    completa = pd.DataFrame({
        "data": ["2027-01-12", "2027-01-27"],
        "evento": ["Brasil: IPCA (IBGE)", "Brasil: Copom (reunião)"],
        "fonte": ["IBGE", "BCB"],
    })
    assert exportar_front._faltam_essenciais_br(
        completa, datetime(2026, 12, 21), pd) == []


# ---------------- frescor sem base auditada / tolerância de vértice
def _exportador_em(agora):
    exp = exportar_front.Exportador(ROOT, agora)
    exp.approved = set()
    return exp


def _frame_mensal(ultimo_mes: str):
    import pandas as pd
    datas = pd.date_range(end=ultimo_mes, periods=14, freq="MS")
    return pd.DataFrame({"data": datas, "valor": [1.0] * 14})


def test_tile_sem_base_auditada_defasado_sai():
    from zoneinfo import ZoneInfo
    exp = _exportador_em(datetime(2026, 12, 21, 12,
                                  tzinfo=ZoneInfo("America/Sao_Paulo")))
    tile = exp._tile("g", "IPCA-15 do mês", None, "significado",
                     frame=_frame_mensal("2026-06-01"))
    assert tile["valor"] == "—"
    assert tile["frescor"] == "defasado"
    assert "defasada" in tile["leitura"] or "cadência" in tile["leitura"]


def test_tile_sem_base_auditada_atraso_declarado():
    from zoneinfo import ZoneInfo
    exp = _exportador_em(datetime(2026, 12, 21, 12,
                                  tzinfo=ZoneInfo("America/Sao_Paulo")))
    # Referência de 09/2026 em 12/2026: atenção na cadência mensal.
    tile = exp._tile("g", "Dívida bruta", None, "significado",
                     frame=_frame_mensal("2026-09-01"),
                     leitura="Leitura do nível.")
    assert tile["valor"] != "—"
    assert tile["frescor"] == "atencao"
    assert "aguardando divulgação mais recente" in tile["leitura"]


def test_tile_sem_base_auditada_fresco_exibe():
    from zoneinfo import ZoneInfo
    exp = _exportador_em(datetime(2026, 12, 21, 12,
                                  tzinfo=ZoneInfo("America/Sao_Paulo")))
    tile = exp._tile("g", "Balança comercial mês", None, "significado",
                     frame=_frame_mensal("2026-11-01"))
    assert tile["valor"] != "—"
    assert tile["frescor"] == "atualizado"


def test_serie_curva_respeita_tolerancia_de_prazo(monkeypatch):
    import pandas as pd
    from zoneinfo import ZoneInfo
    exp = _exportador_em(datetime(2026, 12, 21, 12,
                                  tzinfo=ZoneInfo("America/Sao_Paulo")))
    term = exp.m["term"]
    exp.approved = {term.SRC_CURVAS}
    frame = pd.DataFrame({
        # 18/12 tem 2.394 DU (9,5a, dentro da tolerância do ~10a);
        # 17/12 só vai até 1.260 DU (5a): não vira "10a".
        "data_curva": pd.to_datetime(
            ["2026-12-17", "2026-12-18", "2026-12-18"]),
        "PRAZO_DU": [1260, 1260, 2394],
        "TAXA_PREF": [13.9, 14.0, 14.15],
        "TAXA_IPCA": [7.4, 7.4, 7.35],
    })
    monkeypatch.setattr(term, "_curve_frame", lambda raiz: frame)
    serie10 = exp._serie_curva(10, "TAXA_PREF")
    assert list(serie10["valor"]) == [14.15]
    assert list(serie10["data"].dt.strftime("%Y-%m-%d")) == ["2026-12-18"]


def test_serie_mundo_sem_coluna_data_ref_fica_fora(monkeypatch):
    import pandas as pd
    from zoneinfo import ZoneInfo
    exp = _exportador_em(datetime(2026, 12, 21, 12,
                                  tzinfo=ZoneInfo("America/Sao_Paulo")))
    term = exp.m["term"]
    exp.approved = {term.SRC_MUNDO}
    # Sem ust_10y_data_ref, datar pela coluna data (coleta) inventaria
    # a data de referência: série fora.
    frame = pd.DataFrame({
        "data": pd.to_datetime(["2026-12-21"]),
        "ust_10y": [4.60],
    })
    monkeypatch.setattr(term, "_world_frame", lambda raiz: frame)
    assert exp._serie_mundo("ust_10y").empty


def test_curva_vertice_fora_da_tolerancia_declarado(monkeypatch):
    import pandas as pd
    from zoneinfo import ZoneInfo
    exp = _exportador_em(datetime(2026, 12, 21, 12,
                                  tzinfo=ZoneInfo("America/Sao_Paulo")))
    term = exp.m["term"]
    exp.approved = {term.SRC_CURVAS}
    curve = {
        "date": pd.Timestamp("2026-12-18"),
        "previous_date": None,
        "previous_day_date": None,
        "years": [5.0, 9.5],
        "rates": [14.0, 14.15],
        "real_rates": [7.4, 7.35],
        "vertices": [
            {"years": 5, "du": 1260, "rate": 14.0, "real": 7.4,
             "breakeven": 6.1, "delta_bp": None, "delta_day_bp": None},
            # Rótulo 10a com vértice de 5a: fora da tolerância.
            {"years": 10, "du": 1260, "rate": 14.0, "real": 7.4,
             "breakeven": 6.1, "delta_bp": None, "delta_day_bp": None},
        ],
    }
    monkeypatch.setattr(term, "curve_data", lambda raiz: curve)
    saida = exp.curva()
    assert [v["anos"] for v in saida["vertices"]] == [5]
    assert "10a" in saida["explicacao"]
    assert "tolerância de prazo" in saida["explicacao"]


def test_tile_buraco_base_sem_delta_pregao_e_faixa_janela():
    """Wallace 21/12 22:01: anterior 08/09 não é pregão anterior de
    18/12; faixa declara duração (base curta), sem espaço morto."""
    import pandas as pd
    datas = pd.bdate_range("2026-01-05", "2026-09-08").tolist() + \
        [pd.Timestamp("2026-12-18")]
    frame = pd.DataFrame({"data": datas,
                          "valor": [14.0 + i / 1000 for i in range(len(datas))]})
    gap = exportar_front._gap_anterior(frame)
    assert gap and gap[0] > 90
    assert exportar_front._spark_delta(frame) == []
    # Série mensal: gap é cadência, não buraco.
    mensal = pd.DataFrame({"data": pd.date_range("2026-01-01", periods=6,
                                                 freq="MS"),
                           "valor": range(6)})
    assert exportar_front._gap_anterior(mensal) is None
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "front" / "app.css").read_text(encoding="utf-8")
    assert "sem pregão anterior na base" in app
    assert "faixaJanelaTxt" in app and "(base curta)" in app
    assert "align-items:start" in css
    assert ".t-cons{font-size:11.5px;color:#c3cede;line-height:1.4;" \
           "margin-top:auto" not in css
    exp = (ROOT / "exportar_front.py").read_text(encoding="utf-8")
    assert "janela_txt" in exp and "_gap_anterior" in exp
    assert '"vs observação anterior na base"' not in exp


def test_front_ticker_buraco_e_formatacao_pp():
    """Wallace 21/12 22:13: ticker "▼ -2,0,08 p.p." e variação contra
    08/09 onde o tile dizia "sem pregão anterior na base".

    Causa da formatação: semBp casava só a parte depois da vírgula
    decimal. Regressão executa o semBp/faixaPonta reais no node.
    """
    import re
    import shutil
    import subprocess

    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    # Defesa contra JSON já publicado com delta de buraco.
    assert "gapTicker" in app and "TICKER_DIARIO" in app
    assert "t.anterior" in app and "sem pregão anterior" in app
    # Exportador manda a data do anterior (só item diário).
    exp = (ROOT / "exportar_front.py").read_text(encoding="utf-8")
    assert '"anterior": i.get("anterior", "")' in exp
    # Breakeven no padrão dos outros tiles + pontas rotuladas.
    assert "faixaMin" in app and "faixaMax" in app
    assert "mín. ${esc(t.faixaMin)}" in app
    assert "máx. ${esc(t.faixaMax)}" in app

    node = shutil.which("node")
    if not node:
        pytest.skip("node indisponível p/ executar o semBp do front")
    trecho = app[app.index("const semBp"):app.index("const parseNum")]
    casos = {
        "▼ 2,08 bp": "▼ 0,02 p.p.",
        "▼ 19,38 bp": "▼ 0,19 p.p.",
        "918 bp": "9,18 p.p.",
        "1.033 bp": "10,33 p.p.",
        "-19,38 bp": "-0,19 p.p.",
        "+26 bp": "+0,26 p.p.",
        "faixa de 918 bp a 1.033 bp": "faixa de 9,18 p.p. a 10,33 p.p.",
    }
    script = trecho + "\n" + "\n".join(
        f"console.log(JSON.stringify(semBp({json.dumps(c)})));"
        for c in casos)
    script += '\nconsole.log(JSON.stringify(faixaPonta("14,99% a.a")));'
    saida = subprocess.run([node, "-e", script], capture_output=True,
                           text=True, timeout=30)
    assert saida.returncode == 0, saida.stderr
    obtidos = [json.loads(l) for l in saida.stdout.splitlines()]
    assert obtidos[:-1] == list(casos.values())
    # Nenhum número com duas vírgulas pode sair.
    assert not any(re.search(r"\d,\d+,\d", o) for o in obtidos)
    assert obtidos[-1] == "14,99% a.a."


def test_trava_familia_reprovada_na_origem_exportador():
    """21/12 23:57: a varredura antiga casava só "extrato oscila"
    literal no app.js/montador; a frase vazava do exportador/dados
    em variantes. Trava agora na origem (matriz, significado,
    montador) e moeda com sinal antes do símbolo."""
    for variante in ("realiza quando o ciclo virar, e o extrato oscila "
                     "antes disso",
                     "oscila no extrato se a taxa subir",
                     "o extrato cai antes do vencimento",
                     "protege o ganho real até o vencimento",
                     "se virar contra, perde"):
        assert exportar_front._frase_reprovada(variante), variante
        assert exportar_front._limpa_argumento(variante, "ok") == "ok"
    assert not exportar_front._frase_reprovada(
        "título de qualidade, com taxa que só existe porque o juro "
        "está alto: entra agora e realiza quando o ciclo virar")
    # Moeda pt-BR: sinal antes do R$/US$, faixa idem.
    assert exportar_front._moeda("R$ ", -35.9, 1, " bi") == "-R$ 35,9 bi"
    assert exportar_front._moeda("R$ ", -260.1, 1, " bi") == "-R$ 260,1 bi"
    assert exportar_front._moeda("US$ ", -61.8, 1, " bi") == "-US$ 61,8 bi"
    assert exportar_front._moeda("R$ ", 111.2, 1, " bi") == "R$ 111,2 bi"
    assert exportar_front._moeda("", -1.2, 1, " p.p.") == "-1,2 p.p."
    # Breakeven de outro módulo vira humano com artigo certo.
    assert exportar_front._sem_jargao(
        "Comparar com o breakeven da curva") == (
        "Comparar com a inflação que o mercado espera embutida nos preços")
    assert "breakeven" not in exportar_front._sem_jargao(
        "abaixo do breakeven, o pré ganha")
    assert exportar_front._sem_jargao("R$ -35,9 bi") == "-R$ 35,9 bi"
    # Textos de classe do exportador na linha aprovada.
    fonte = (ROOT / "exportar_front.py").read_text(encoding="utf-8")
    assert "oscila no \"\n                \"extrato" not in fonte
    assert "preço oscila antes do vencimento" not in fonte
