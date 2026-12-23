"""Frente 3 (23/12/2026): relevância dos cards didáticos + DI/IFIX.

- Faixa "Pregão BR" em texto corrido sai; DI futuro e IFIX viram
  cards didáticos largos no mesmo padrão (número, chips, faixa,
  leitura, o que é, por que mexe, e daí, muda a leitura).
- Leitura âmbar só interpretação: posição na faixa em palavra e
  direção do mês/semana repetiam barra e chip ("Nível:/Tendência:").
- Notícia de fiscalização (Inmetro) não é canal fiscal no front,
  mesmo com JSON antigo classificado errado.
- Respostas: 4 números em meia largura viram 2x2, sem órfão 3+1.
"""
from pathlib import Path

FRONT = Path(__file__).resolve().parent.parent / "front"
APP = (FRONT / "app.js").read_text(encoding="utf-8")
CSS = (FRONT / "app.css").read_text(encoding="utf-8")
CARDS = APP[APP.index("function cardsBrasilHTML"):APP.index("function gradeHTML")]


def test_sem_faixa_pregao_em_texto_corrido():
    assert "cb-faixa-br" not in APP and "cb-faixa-br" not in CSS
    assert "Pregão BR ·" not in APP
    assert "faixaBR" not in APP


def test_di_e_ifix_sao_cards_didaticos_largos():
    assert "cardDI" in CARDS and "cardIfix" in CARDS
    assert CARDS.count("largo: true") == 2
    assert ".cb-largo{grid-column:span 2}" in CSS
    for trecho in ("trajetória da Selic precificada",
                   "preço de cota", "E daí pro cliente"):
        assert trecho in CARDS or trecho in APP
    # ausência declarada uma vez, como os demais cards
    assert 'semDado("DI futuro · trajetória da Selic")' in CARDS
    assert 'semDado("IFIX · fundos imobiliários")' in CARDS


def test_leitura_sem_repetir_faixa_e_chip():
    assert "Nível:" not in CARDS and "Tendência:" not in CARDS
    assert "nivelTendencia" not in APP
    # interpretação que fica: benchmark e régua declarada
    assert "Acima da Selic" in CARDS
    assert "Abaixo de 20 — medo baixo" in CARDS


def test_fiscalizado_nao_entra_como_noticia_macro():
    assert "fiscalizad|inmetro" in APP


def test_respostas_quatro_numeros_sem_orfao():
    assert ".resp-nums:has(>.resp-num:nth-child(4):last-child)" in CSS
