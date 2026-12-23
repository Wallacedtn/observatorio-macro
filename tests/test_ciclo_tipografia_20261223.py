"""Wallace 23/12: "ciclo" sem dizer que ciclo é esse + print com
layout incoerente na fonte (títulos quebrando, rodapé com
tamanhos/pesos diferentes, "parte baixa" repetido).

Prazo/faixa declaram a janela com data/número real; cards numa
escala tipográfica só; posição na faixa aparece uma vez.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "front/app.js").read_text()
CSS = (ROOT / "front/app.css").read_text()


def test_ciclo_declarado_no_front():
    assert 'ciclo: "desde a mínima do ciclo de alta"' in JS
    assert "ciclo de alta da Selic, desde a mínima" in JS
    assert "10,50% em set/2024, pico de 15,00%" in JS
    # Fallback da escada calcula mínima/pico da própria série.
    assert "desde a mínima de ${fmt(minimaEsc)}%" in JS
    assert '"no ciclo"' not in JS


def test_prazos_sem_adivinhacao():
    for trecho in ('m12: "nos últimos 12 meses"',
                   'a4: "nos últimos 4 anos"',
                   'decisao: "na última decisão do Copom"',
                   'semana: "em 7 dias"',
                   '"faixa dos últimos 12 meses"',
                   '"últimos 12 meses divulgados"'):
        assert trecho in JS, trecho
    assert '"meses do ano"' not in JS
    assert '"faixa 12 meses"' not in JS


def test_parte_baixa_uma_vez():
    # Marcador diz a posição; rodapé do Ibovespa quantifica e o
    # ctx do IFIX não repete a palavra do marcador.
    assert 'valor: `${Math.round(posIbov12)}%`' in JS
    assert "Cota na parte baixa" not in JS
    assert "Cota na parte alta" not in JS


def test_escala_tipografica_unica():
    assert "Escala tipográfica única dos cards" in CSS
    # Título reserva 2 linhas: número alinha mesmo com quebra.
    assert ".hh-card .cb-rot{font-size:11px" in CSS
    assert "min-height:31px" in CSS
    # Um tamanho de número por nível, largo não inventa outro.
    assert ".cb-card.hh-card .cb-num,.cb-card.hh-card.cb-largo .cb-num{font-size:32px}" in CSS
    # Apoio com peso declarado (antes herdava 400 ao lado do
    # delta 800 — o rodapé incoerente do print).
    assert ".hh-apoio strong{font-size:18px;font-weight:800" in CSS
