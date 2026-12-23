"""Varredura final das 4 abas (23/12/2026, frente 5).

Defeitos achados com o dado vivo de 23/12 11:31 e corrigidos na
fonte: posição na faixa da box brigando com o card, instrução
interna vazando na agenda, ausência repetida três vezes, movimento
sem magnitude votando, jargão de dev na tela, bases novas em atenção
permanente sem cadência/perfil.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "front/app.js").read_text(encoding="utf-8")
EXP = (ROOT / "exportar_front.py").read_text(encoding="utf-8")


def test_box_e_card_mesma_posicao_na_faixa():
    # faixaJulgamento usa a posição na faixa impressa, não o percentil
    trecho = JS.split("function faixaJulgamento")[1].split("function explicaTile")[0]
    assert "posicaoNaFaixa(t, parseNum(t.valor))" in trecho
    assert "t.barra >= 80" not in trecho


def test_sem_jargao_de_dev_na_tela():
    for termo in ("na box", "barrinha do card", "coletado na base",
                  "ainda não na base", "não usar enquadramento",
                  "pendência registrada", "Cadência não cadastrada",
                  "volatilidade sem leitura"):
        assert termo not in JS, termo
        assert termo not in EXP, termo


def test_ausencia_uma_vez():
    # minério/sem-dado: selo declara, ref não repete, gatilho não meta
    assert "sem número: não inventamos dado" not in JS
    assert "ausência declarada, sem número inventado" not in JS
    assert "o card ensina o canal" not in JS
    # Dados: ausência que já é base da tabela não volta no fim
    assert "nomesBases" in JS


def test_movimento_so_com_magnitude():
    # consolidado e detalhe das Respostas: |dado| < 0,2 p.p. é neutro
    assert "Math.abs(val(n))<0.2?0" in JS
    assert "movimento pequeno no mês" in JS
    assert "atividade quase parada" in JS  # gênero certo


def test_consolidado_fato_uma_vez():
    # topo da frente só consequência; números ficam no detalhe
    assert 'top.map(s=>esc(s.rotulo)' not in JS


def test_tesouro_selic_sem_ganho_de_marcacao():
    assert "não há ganho de marcação pra realizar" in JS
    assert "A taxa de entrada é a que só existe porque o juro está alto; se o ciclo virar e a taxa longa fechar" not in JS


def test_bases_novas_com_cadencia_e_perfil():
    from data_freshness import SOURCE_CADENCES
    from data_trust_lens import _SOURCE_PROFILES
    for nome in ("Minério de ferro (futuro CME)", "DXY (dólar global)",
                 "DI futuro janeiro (B3)", "IFIX"):
        assert SOURCE_CADENCES[nome] == "diaria", nome
        perfil = _SOURCE_PROFILES[nome]
        assert perfil["institution"] != "Fonte registrada pelo Observatório"
        assert perfil["used_in"] != "Painel"


def test_gloss_nao_duplica_parentese():
    from abertura_assessor import glossar_texto
    saida = glossar_texto(
        "O Índice Nacional de Preços ao Consumidor Amplo 15 (IPCA-15) "
        "foi de 0,67% em dezembro.")
    assert "(IPCA-15 (prévia" not in saida
    assert "(IPCA-15, prévia da inflação)" in saida


def test_agenda_divulgado_sem_resultado_texto_humano():
    assert "resultado na próxima edição" in EXP
    assert "Já divulgado; o resultado entra na próxima edição" in EXP
