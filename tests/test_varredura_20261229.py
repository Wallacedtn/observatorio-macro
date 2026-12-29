"""Varredura 29/12/2026: resultado do dia, selos, dedup, categoria.

Defeitos ao vivo (edição 14:57): IGP-M 0,43% e desemprego 5,0%
saíram de manhã e estavam nas notícias, mas manchete/agenda diziam
"resultado ainda não entrou na base" e o subtítulo tinha "..";
10 de 12 notícias sem selo (desemprego, endividamento, bolsas
mistas, petróleo/Cuba, varejo); desemprego duplicado Agência
Brasil + IBGE; finança pessoal (13º, perdão MEI) na lista macro
categorizada como fiscal ("dívida" dentro de "endividamento").
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "front/app.js").read_text(encoding="utf-8")


def _exportador(tmp_path, noticias_csv):
    import exportar_front as ef
    alvo = tmp_path / "data/noticias"
    alvo.mkdir(parents=True, exist_ok=True)
    (alvo / "noticias.csv").write_text(noticias_csv, encoding="utf-8")
    exp = ef.Exportador.__new__(ef.Exportador)
    exp.raiz = tmp_path
    import pandas as pd
    exp.pd = pd
    exp.m = {"term": ef._modulos(ROOT)["term"]}
    return exp


_CSV = (
    "data,titulo,resumo,link,fonte,escopo\n"
    "2026-12-29 13:25:00,"
    "\"IGP-M desacelera para 0,43% em dezembro e fecha o ano em "
    "6,73%\",\"alta de 0,43% em dezembro, acumulado de 6,73% em "
    "12 meses; índice de 1,24% apurado em novembro\","
    "https://exemplo/igpm,Agência Brasil,Brasil\n"
    "2026-12-29 10:17:00,"
    "\"Desemprego cai para 5%, menor taxa desde 2012\","
    "\"taxa de 5% no trimestre encerrado em novembro\","
    "https://exemplo/pnad,Agência Brasil,Brasil\n"
    "2026-12-29 08:00:00,"
    "\"O que esperar do IGP-M que sai hoje\","
    "\"mercado espera 0,29%\",https://exemplo/previa,InfoMoney,"
    "Brasil\n"
)


def test_resultado_igpm_da_noticia_coletada(tmp_path):
    exp = _exportador(tmp_path, _CSV)
    r = exp._resultado_noticia("IGP-M (FGV)", "2026-12-29")
    assert r["resultado"] == 0.43
    assert r["resultado_curto"] == "0,43% no mês · 6,73% em 12m"
    assert r["anterior_curto"] == "1,24%"
    assert "Agência Brasil" in r["resultado_fonte"]


def test_resultado_desemprego_da_noticia_coletada(tmp_path):
    exp = _exportador(tmp_path, _CSV)
    r = exp._resultado_noticia(
        "Desemprego PNAD Contínua (IBGE)", "2026-12-29")
    assert r["resultado"] == 5.0
    assert r["resultado_curto"] == "5,0%"


def test_resultado_sem_noticia_do_dia_e_none(tmp_path):
    exp = _exportador(tmp_path, _CSV)
    assert exp._resultado_noticia(
        "IGP-M (FGV)", "2026-12-20") is None
    assert exp._resultado_noticia(
        "Focus dos economistas", "2026-12-29") is None


def test_selos_dos_titulos_de_2912():
    from exportar_front import selos_noticia
    casos = {
        "Desemprego cai para 5%, menor taxa desde 2012":
            {("bolsa", "favorece"), ("pré", "pressiona")},
        "Endividamento sobe em 2026, enquanto Banco Central "
        "reduz previsão para crédito": {("bolsa", "pressiona")},
        "Bolsas da Europa fecham mistas em meio a tensões":
            {("bolsa", None)},
        "Análise: Como o ataque a Cuba pode afetar o petróleo "
        "e o etanol": {("pré", None)},
        "Juros apertam caixa e reforçam cenário de risco ao "
        "varejo em 2027; analistas alertam": {("bolsa", None)},
    }
    for titulo, esperado in casos.items():
        selos = selos_noticia("", titulo)
        assert {(x["classe"], x["direcao"]) for x in selos} == \
            esperado, titulo
    # Espelho no front.
    for trecho in ("desemprego\",\"desocupacao",
                   "mistas\",\"mista",
                   "endividamento"):
        assert trecho in JS


def test_dedup_release_numero_sem_decimal():
    import conteudo_curadoria as cc
    a = cc._tema_repetido(
        "Desemprego cai para 5%, menor taxa desde 2012")
    b = cc._tema_repetido(
        "Desocupação cai para 5,0% no trimestre encerrado em "
        "novembro, a menor taxa da série histórica")
    assert a == b == "release_desemprego_5.00"


def test_financa_pessoal_fora_da_lista_macro():
    import conteudo_curadoria as cc
    assert cc._content_relevance(
        "13º salário: veja como dividir o dinheiro entre "
        "dívidas, reserva e investimentos",
        "organizar o orçamento", "") == 0.0
    assert cc._content_relevance(
        "Perdão de dívidas do MEI será automático em janeiro; "
        "veja quem tem direito",
        "contribuições previdenciárias", "") == 0.0


def test_endividamento_e_credito_nao_fiscal():
    import abertura_assessor as aa
    impacto = aa.news_impact(
        "Endividamento sobe em 2026, enquanto BC reduz previsão "
        "para crédito", "endividados passaram a 81,8%")
    assert impacto["categoria"] == "credito"
