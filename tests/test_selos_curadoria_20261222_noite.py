"""22/12 noite: Mpox no topo sem canal e maioria sem selo."""
import abertura_assessor as abertura
import exportar_front as ef
from conteudo_curadoria import _content_relevance, classify_news

FORA = [
    "Com 3.379 casos de Mpox, Brasil reforça importância da vacinação",
    "Magalu alonga dívida de R$ 2 bi com BB e mira maior share no varejo",
    "Diários Associados pedem recuperação judicial com dívida de R$ 313,5 mi",
    "S&P melhora avaliação de crédito da Raízen e eleva notas da companhia",
    "Seguro de vida movimenta R$ 33,88 bilhões até outubro e cresce acima da inflação",
    "Apê da Virada: como participar da promoção da MRV e utilizar a carta de crédito em caso de premiação",
]


def test_saude_e_corporativo_sem_canal_fora():
    for titulo in FORA:
        assert _content_relevance(titulo, "") == 0.0, titulo
    # importa != importância: Mpox não é comércio exterior
    assert classify_news(FORA[0]) is None
    # tema (rótulo) não contamina categoria
    imp = abertura.news_impact(FORA[0], "351 hospitalizadas",
                               "Fiscal e política econômica")
    assert imp["categoria"] == "sem_canal_mapeado"


def test_selos_fato_pregao_curva_commodity_credito():
    casos = [
        ("Ibovespa fecha com baixa, após quatro sessões de altas; dólar fica negativo",
         {("bolsa", "fato", "pressiona"), ("câmbio", "fato", "pressiona")}),
        ("Taxas dos DIs recuam de olho em dados de inflação",
         {("pré", "fato", "favorece")}),
        ("Petróleo fecha em alta de 3% com prêmio de risco elevado por tensões no Oriente Médio",
         {("pré", "fato", "pressiona")}),
        ("Crédito compensável: bancos ganham fôlego para emprestar",
         {("bolsa", "fato", "favorece")}),
    ]
    for titulo, esperado in casos:
        selos = {(s["classe"], s["estado"], s["direcao"])
                 for s in ef.selos_noticia("mercado", titulo, {})}
        assert esperado <= selos, (titulo, selos)


def test_selo_projecao_sem_azul_sem_base():
    selos = ef.selos_noticia(
        "inflacao",
        "Inflação, IA e dívida: Os maiores desafios para os bancos centrais em 2027",
        {})
    # Rodada 23/12: título de desafios sem fato nem projeção com
    # base é dúvida — sem selo (antes esperava ▲▼ genérico).
    assert selos == [], selos
    soja = ef.selos_noticia(
        "inflacao",
        "Soja, milho e trigo caem em Chicago enquanto operadores aguardam relatório de inflação dos EUA",
        {})
    # Rodada 23/12: queda de commodity de alimento é fato com
    # canal (alivia inflação esperada), não prévia de release.
    assert [(s["classe"], s["estado"], s["direcao"]) for s in soja] == [
        ("pré", "fato", "favorece")], soja


def test_front_espelho():
    app = open("front/app.js", encoding="utf-8").read()
    for trecho in ("fecha com baixa", "fica negativo", "taxas dos dis",
                   "folego para emprestar", "mpox|vacinação"):
        assert trecho in app, trecho
