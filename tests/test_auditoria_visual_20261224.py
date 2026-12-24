"""Auditoria visual 24/12/2026 (feriado, dados vivos das 00:23).

Defeitos vistos renderizando as 4 abas desktop+mobile com o
dados.json publicado: banner/agenda repetindo "(sem sessão)"
dentro de parêntese, subtítulo da manchete com ".." final,
tabela Focus cortada à direita no mobile (gráfico escondido no
corpo, visível no cabeçalho), seletor do IPCA sobrepondo o
vizinho no big4 mobile e cabeçalho mobile quebrando o frescor.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "front/app.js").read_text(encoding="utf-8")
CSS = (ROOT / "front/app.css").read_text(encoding="utf-8")


def test_feriado_sem_redundancia_sem_sessao():
    assert "function nomeFeriadoLimpo" in JS
    assert JS.count("nomeFeriadoLimpo(") >= 4  # banner + agenda B3/EUA
    assert "(${h.br_nome})" not in JS
    assert "(${cal.br_nome})" not in JS


def test_subtitulo_sem_ponto_duplicado():
    assert '${importa ? ` — ${importa}.`' not in JS
    assert "/[.!?]$/.test(importa)" in JS


def test_focus_mobile_sem_coluna_cortada():
    # cabeçalho da coluna do gráfico some junto com o corpo no mobile
    assert '<th class="focus-spark">gráfico: 9 semanas</th>' in JS
    assert '<table class="focus-tab">' in JS
    assert ".focus-tab{table-layout:fixed}" in CSS


def test_cabecalho_e_seletor_mobile():
    assert ".meta .ok{white-space:nowrap}" in CSS
    assert ".hh-seg-btn{font-size:9.5px" in CSS
