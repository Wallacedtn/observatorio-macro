"""Próxima etapa (22/12/2026): defeitos graves das auditorias.

Montador/Focus prévia, respostas/alocação sem diagnóstico invertido,
selos azuis, automação honesta, Hoje/Dados.
"""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "front/app.js").read_text(encoding="utf-8")


def test_frases_dia_ressalva_previa_e_sem_focus_duplicado():
    d = json.loads((ROOT / "data/montador/frases_dia.json").read_text(encoding="utf-8"))
    todas = [t for tons in d["frases"].values() for ps in tons.values() for t in ps]
    assert not any("Focus tem o Focus" in t for t in todas)
    assert d["data"] == "2026-12-23"
    com_numero = [t for t in todas if "0,67%" in t]
    assert com_numero
    for t in com_numero:
        # Resultado divulgado, em linha com o consenso: nunca
        # "esperado 0,67" (resultado não é expectativa) nem Focus.
        assert "esperado 0,67" not in t and "esperando 0,67" not in t, t
        assert "Focus" not in t.split("0,67%")[0].rsplit(".", 1)[-1], t
    # previdência genérica não presume PGBL
    prev = " ".join(t for ps in d["frases"]["previdencia"].values() for t in ps)
    assert "se o seu caso for PGBL" in prev or "se for PGBL" in prev


def test_exportador_recusa_frase_previa_sem_ressalva(tmp_path):
    import exportar_front as ef
    exp = ef.Exportador.__new__(ef.Exportador)
    exp.raiz = tmp_path
    exp.agora = datetime(2026, 12, 22, 8, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))
    frases = {o: {tom: ["Quarta sai a prévia, esperado 0,70% no mês.",
                        "{produto}", "{argumento_tipo}", "Me sinaliza."]
                  for tom in ("direto", "consultivo")}
              for o in ("captacao", "saldo_parado", "realocacao", "dinheiro_novo",
                        "liquidez_vencendo", "retencao", "previdencia")}
    alvo = tmp_path / "data/montador"
    alvo.mkdir(parents=True)
    (alvo / "frases_dia.json").write_text(
        json.dumps({"data": "2026-12-22", "frases": frases}), encoding="utf-8")
    # Montador declarado (23/12): indisponível com motivo, não None mudo.
    montador = exp.montador_dia()
    assert montador["estado"] == "indisponivel"
    assert montador["frases"] is None and montador["motivo"]


def test_montador_front_tipo_qualidade_conta_vgbl():
    assert "Pós não herda a urgência do pré" in JS
    assert "produto digitado desconhecido" in JS
    assert "esse número aqui não é o da saída antecipada" in JS
    assert "Apagar o parágrafo inteiro apagava a proposta" in JS
    assert "Previdência genérica (sem PGBL digitado) não presume PGBL" in JS


def test_respostas_ausencia_nao_inverte_e_parse_robusto():
    assert "Sem a variação de 12 meses nesta edição, não dá pra dizer se a dívida parou de subir" in JS
    assert "Sem revisão do Focus nesta edição" in JS
    assert "Sem conta externa nesta edição pra julgar o câmbio" in JS
    assert "const numPP" in JS and "p[.,]?p[.,]?" in JS
    assert "ICE é a média dos setores" in JS
    assert "dirNeutroHTML" in JS
    # mediana par = média dos dois do meio
    assert "(ord[meio - 1] + ord[meio]) / 2" in JS
    # Caged milhar não vira -118: parseNum trata 118.034 como milhar
    assert "118.034" in JS  # comentário da regra


def test_alocacao_isento_fora_e_cenario_honesto():
    assert 'filter((i) => i.id !== "isento")' in JS
    assert "fora da ordem · comparação líquida" in JS
    assert "sem vencimento, se a Selic ficar" not in JS
    assert "não são os próximos 12 meses" in JS
    assert "referência antiga, não é taxa de hoje" in JS
    assert "Leitura de cenário pra conversa" in JS
    # imperativo título de qualidade só no montador
    aloc = JS.split("function prateleira")[1].split("function telaDados")[0]
    assert "entra agora, realiza quando o ciclo virar" not in aloc


def test_selos_azul_direcao_explicita_e_intencao():
    import exportar_front as ef
    # Azul só com número projetado ou base comparável (23/12):
    # direção explícita sem número/base fica ▲▼ neutro com nota.
    selos = ef.selos_noticia("juros", "Selic deve cair no próximo ano, diz mercado")
    assert selos and not any(x["espera"] for x in selos), selos
    assert any("sem lado azul" in x["porque"] for x in selos)
    com_base = ef.selos_noticia(
        "juros", "Selic deve cair no próximo ano, diz mercado",
        {"bases": {"selic": "Selic hoje 13,75% a.a."}})
    assert any(x["espera"] for x in com_base), com_base
    intencao = ef.selos_noticia(
        "fiscal", "Governo quer reduzir a Selic e cortar juros")
    assert not any(x["espera"] for x in intencao), intencao
    assert "É intenção declarada" in JS


def test_exportador_main_exit_e_dpf_gate():
    src = (ROOT / "exportar_front.py").read_text(encoding="utf-8")
    assert 'aprovado = bool(aud.get("vigente")) and not aud.get("erros")' in src
    assert 'if not self.ok("Dívida Pública Federal (estoque)")' in src
    assert "Agência Brasil é a fonte principal ENTRE COMPARÁVEIS" in src
    assert "Agenda indisponível nesta edição" in src


def test_automacao_strict_focus_vazio_frescor():
    ver = (ROOT / "verificar_dados.py").read_text(encoding="utf-8")
    mon = (ROOT / "monitorar_publicacao.py").read_text(encoding="utf-8")
    # verificar_dados strict segue ok-only; monitor strict reprova
    # só erro — atenção de fonte opcional não é falha de publicação
    # (23/12, #691/issue #31).
    assert 'payload["status"] == "ok"' in ver
    assert 'payload["status"] in ("ok", "atencao")' in mon
    foc = (ROOT / "dados_focus.py").read_text(encoding="utf-8")
    assert "_salvar_sem_regressao" in foc and "cache preservado" in foc
    trust = (ROOT / "data_trust_lens.py").read_text(encoding="utf-8")
    assert '{"atencao", "defasado", "indisponivel"}' in trust
    fresh = (ROOT / "data_freshness.py").read_text(encoding="utf-8")
    assert '"Dívida Pública Federal (estoque)": "mensal_lenta"' in fresh
    pesados = (ROOT / "atualiza_dados_pesados.py").read_text(encoding="utf-8")
    assert "_exigir_nao_vazio" in pesados and "America/Sao_Paulo" in pesados
    conteudo = (ROOT / "atualizar_conteudo.py").read_text(encoding="utf-8")
    assert "retornou vazio" in conteudo and "America/Sao_Paulo" in conteudo


def test_hoje_dados_vigente_e_agenda():
    assert "function auditoriaVigente" in JS
    assert "auditoria indisponível" in JS
    assert "fora da leitura até voltar a ficar em dia" in JS
    assert "entra só com a data declarada" not in JS
    assert "idade da coleta não declarada" in JS
    assert "Agenda indisponível nesta edição" in JS
    assert "_agIdx" in JS  # Agência Brasil no topo das notícias
