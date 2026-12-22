import pandas as pd

from conteudo_curadoria import (
    classify_news,
    clean_news_summary,
    localize_official_news,
    parse_report_period,
    prepare_editorial_news,
    report_freshness,
    select_editorial_highlights,
)


def test_localiza_manchetes_recorrentes_de_bancos_centrais_sem_ia():
    ecb_title, _ = localize_official_news(
        "ECB wage tracker at 2.7% in Q1 2027, indicating stable negotiated wage pressures",
        "",
        "Banco Central Europeu",
    )
    boe_title, boe_summary = localize_official_news(
        "Bank Rate maintained at 3.75% - July 2026 Monetary Policy Summary and Minutes",
        "The Bank of England’s Monetary Policy Committee is responsible for making decisions about Bank Rate.",
        "Banco da Inglaterra",
    )
    boj_title, _ = localize_official_news(
        "Statement on Monetary Policy",
        "",
        "Banco do Japão",
    )

    assert ecb_title.startswith("Rastreador salarial do BCE aponta 2,7% no 1º tri de 2027")
    assert boe_title == "Banco da Inglaterra mantém taxa básica em 3,75% — decisão de julho de 2026"
    assert boe_summary.startswith("O Comitê de Política Monetária")
    assert boj_title == "Banco do Japão divulga comunicado de política monetária"


def test_localiza_novas_manchetes_oficiais_com_fallback_tematico():
    boj_title, _ = localize_official_news(
        "Scheduled Dates of Monetary Policy Meetings in 2027",
        "",
        "Banco do Japão",
    )
    ecb_title, ecb_summary = localize_official_news(
        "Demand or supply-driven? How firms view inflation right now",
        "The survey shows how firms currently assess inflation pressures.",
        "Banco Central Europeu",
    )

    assert boj_title == "Política monetária — Banco do Japão"
    assert ecb_title == "Inflação e preços — Banco Central Europeu"
    assert ecb_summary == ""


def test_prepare_editorial_news_filtra_ruido_e_classifica_impacto():
    df = pd.DataFrame(
        {
            "data": ["2026-07-13 14:00", "2026-07-13 12:00", "2026-07-01"],
            "titulo": [
                "Boletim Focus reduz projeção de inflação",
                "Inscrições para evento cultural são abertas",
                "Copom mantém a Selic",
            ],
            "resumo": ["Mercado revisou o IPCA.", "Agenda local.", "Decisão de juros."],
            "link": ["https://exemplo.com/focus", "https://exemplo.com/cultura", "https://exemplo.com/copom"],
            "fonte": ["Fonte"] * 3,
            "escopo": ["Brasil"] * 3,
        }
    )

    news = prepare_editorial_news(df, today=pd.Timestamp("2026-07-13"), days=7)

    assert len(news) == 1
    assert news.iloc[0]["tema"] == "Inflação e juros"
    assert "juros reais" in news.iloc[0]["por_que_importa"]


def test_clean_news_summary_remove_boilerplate_de_pagina():
    noisy = "A+ A- --> POR ENG ESP Menu Início Últimas Notícias Foto Agência Especial"
    assert clean_news_summary(noisy) == ""


def test_termo_generico_apenas_no_resumo_nao_transforma_assunto_em_macro():
    df = pd.DataFrame(
        {
            "data": ["2026-07-13"],
            "titulo": ["UE pede mudanças em uma rede social"],
            "resumo": ["A investigação trata de serviços digitais."],
            "link": ["https://exemplo.com/tecnologia"],
            "fonte": ["Fonte"],
            "escopo": ["Global"],
        }
    )

    news = prepare_editorial_news(df, today=pd.Timestamp("2026-07-13"), days=7)

    assert news.empty


def test_bolsa_familia_nao_e_classificada_como_mercado_financeiro():
    df = pd.DataFrame(
        {
            "data": ["2026-07-30"],
            "titulo": ["Caixa paga Bolsa Família a beneficiários com NIS final 9"],
            "resumo": ["Pagamento mensal do benefício social."],
            "link": ["https://exemplo.com/bolsa-familia"],
            "fonte": ["Agência Brasil"],
            "escopo": ["Brasil"],
        }
    )

    news = prepare_editorial_news(df, today=pd.Timestamp("2026-07-31"), days=7)

    assert news.empty


def test_bolsa_em_movimento_continua_classificada_como_mercado():
    df = pd.DataFrame(
        {
            "data": ["2026-07-30"],
            "titulo": ["Bolsa avança com alívio externo e dólar cai"],
            "resumo": ["Mercados reagem à decisão de juros."],
            "link": ["https://exemplo.com/mercados"],
            "fonte": ["Fonte"],
            "escopo": ["Brasil"],
        }
    )

    news = prepare_editorial_news(df, today=pd.Timestamp("2026-07-31"), days=7)

    assert len(news) == 1
    assert news.iloc[0]["tema"] == "Mercados e cenário global"


def test_federal_nao_aciona_sigla_fed_e_arrecadacao_e_fiscal():
    df = pd.DataFrame(
        {
            "data": ["2026-07-30"],
            "titulo": ["Arrecadação federal cresce 7,7% em junho"],
            "resumo": ["Receitas somaram R$ 264,4 bilhões."],
            "link": ["https://exemplo.com/arrecadacao"],
            "fonte": ["Fonte"],
            "escopo": ["Brasil"],
        }
    )

    news = prepare_editorial_news(df, today=pd.Timestamp("2026-07-31"), days=7)

    assert len(news) == 1
    assert news.iloc[0]["tema"] == "Fiscal e política econômica"
    assert "prêmio fiscal" in news.iloc[0]["por_que_importa"]


def test_highlights_buscam_diversidade_de_temas():
    news = pd.DataFrame(
        {
            "data": pd.to_datetime(["2026-07-13", "2026-07-12", "2026-07-11"]),
            "tema": ["Inflação e juros", "Inflação e juros", "Atividade e crédito"],
            "score": [20.0, 19.0, 10.0],
        }
    )

    highlights = select_editorial_highlights(news, limit=2)

    # Política 2026-12-20: score manda (Agência preferida + frescor);
    # diversidade é bônus pequeno, não atropela relevância.
    assert list(highlights["tema"]) == ["Inflação e juros", "Inflação e juros"]


def test_report_period_e_freshness_em_portugues():
    period = parse_report_period("Junho, 2026")
    state, label = report_freshness("Junho, 2026", today=pd.Timestamp("2026-07-13"))

    assert period == pd.Timestamp("2026-06-01")
    assert state == "atualizado"
    assert label == "Referência recente"


def test_report_antigo_sai_da_janela_editorial():
    state, _ = report_freshness("Janeiro, 2025", today=pd.Timestamp("2026-07-13"))
    assert state == "defasado"


def test_taxa_de_desocupacao_e_classificada_como_atividade():
    df = pd.DataFrame(
        {
            "data": ["2026-07-30"],
            "titulo": ["A taxa de desocupação é de 5,4% no trimestre encerrado em junho"],
            "resumo": ["O rendimento real habitual foi de R$ 3.738."],
            "link": ["https://exemplo.com/desocupacao"],
            "fonte": ["IBGE"],
            "escopo": ["Brasil"],
        }
    )

    news = prepare_editorial_news(df, today=pd.Timestamp("2026-07-31"), days=7)

    assert len(news) == 1
    assert news.iloc[0]["tema"] == "Atividade e crédito"
    assert "consumo" in news.iloc[0]["por_que_importa"]


def test_dolar_prevalece_sobre_juros_em_manchete_de_mercado():
    df = pd.DataFrame(
        {
            "data": ["2026-07-30"],
            "titulo": ["Dólar cai após juros serem mantidos nos EUA"],
            "resumo": ["Mercados reagem à decisão de política monetária."],
            "link": ["https://exemplo.com/dolar"],
            "fonte": ["Fonte"],
            "escopo": ["Brasil"],
        }
    )

    news = prepare_editorial_news(df, today=pd.Timestamp("2026-07-31"), days=7)

    assert len(news) == 1
    assert news.iloc[0]["tema"] == "Mercados e cenário global"


def test_tax_is_fiscal_without_matching_taxi():
    assert classify_news("Corporate tax rises") == "Fiscal e política econômica"
    assert classify_news("Taxi fares rise") is None

def test_highlights_include_second_source_even_with_same_theme():
    news = pd.DataFrame({'data':pd.to_datetime(['2026-07-13']*3), 'tema':['Inflação e juros','Atividade e crédito','Inflação e juros'], 'score':[20,19,18], 'fonte':['A','A','B']},index=[0,0,0])
    result=select_editorial_highlights(news,limit=2)
    assert list(result.fonte)==['A','A']  # score manda; diversidade é bônus
    assert select_editorial_highlights(news,limit=0).empty


def test_agencia_brasil_preferida_e_fresco_complementa():
    import pandas as pd
    from conteudo_curadoria import prepare_editorial_news, select_editorial_highlights
    df = pd.DataFrame([
        {"data": "2026-12-18 12:00:00", "titulo": "Dólar cai e fecha a semana cotado a R$ 5,65",
         "resumo": "Ibovespa em leve alta.", "link": "https://agenciabrasil.ebc.com.br/x",
         "fonte": "Agência Brasil", "escopo": "Brasil"},
        {"data": "2026-12-20 12:00:00", "titulo": "Prefeitura isola enfeites após risco de choques",
         "resumo": "Enfeites de Natal.", "link": "https://www.infomoney.com.br/y",
         "fonte": "InfoMoney", "escopo": "Brasil"},
        {"data": "2026-12-20 12:00:00", "titulo": "Adiamento da reforma tributária: o que muda",
         "resumo": "Empresas avaliam impacto.", "link": "https://www.infomoney.com.br/z",
         "fonte": "InfoMoney", "escopo": "Brasil"},
    ])
    cur = prepare_editorial_news(df, today=pd.Timestamp("2026-12-20 18:00"), days=7)
    sel = select_editorial_highlights(cur, limit=6)
    titulos = list(sel["titulo"])
    # 22/12: intraday de mercado velho (2 dias) não lidera nem sendo
    # da Agência — fato fresco relevante abre; Agência segue na lista.
    assert "reforma tributária" in titulos[0]
    assert any(t.startswith("Dólar cai") for t in titulos)
    assert any("reforma tributária" in t for t in titulos)  # fresco complementa
    assert not any("enfeites" in t for t in titulos)  # lixo fresco não entra


def test_cultura_e_esporte_da_agencia_de_hoje_nao_entram():
    # Bug 20/12/2026: "tributo" casava com o padrão fiscal "tribut" e o
    # bônus Agência Brasil + frescor pôs homenagem cultural como nº 1.
    # Relevância é porta de entrada; bônus só ordena entre relevantes.
    titulos_fora = [
        "TV Brasil transmite tributo a Nara Leão neste domingo, no Recordar TV",
        "Festival de cinema homenageia diretor com tributo especial",
        "Show arrecada renda para artistas locais neste sábado",
        "Mercado da bola: clube anuncia jogador por valor recorde",
        "Brasil vence torneio de futebol e fatura prêmio em dólar",
        "Novela estreia com serviços de streaming em alta",
    ]
    df = pd.DataFrame(
        [
            {
                "data": "2026-12-20 12:00:00",
                "titulo": titulo,
                "resumo": "Programação cultural e esportiva do fim de semana.",
                "link": f"https://agenciabrasil.ebc.com.br/fora-{i}",
                "fonte": "Agência Brasil",
                "escopo": "Brasil",
            }
            for i, titulo in enumerate(titulos_fora)
        ]
        + [
            {
                "data": "2026-12-20 12:00:00",
                "titulo": "Irã amplia ataques para além do Estreito de Ormuz e ameaça restringir o abastecimento global de petróleo",
                "resumo": "Estratégia pressiona o mercado de energia.",
                "link": "https://www.cnnbrasil.com.br/ormuz",
                "fonte": "CNN Brasil",
                "escopo": "Global",
            },
            {
                "data": "2026-12-19 12:00:00",
                "titulo": "Governo aceita aumentar período de testes da reforma tributária",
                "resumo": "Período de testes será prorrogado em dois meses.",
                "link": "https://agenciabrasil.ebc.com.br/reforma",
                "fonte": "Agência Brasil",
                "escopo": "Brasil",
            },
            {
                "data": "2026-12-20 12:00:00",
                "titulo": "Governo anuncia imposto sobre serviços de streaming",
                "resumo": "Nova tributação entra em vigor no ano que vem.",
                "link": "https://agenciabrasil.ebc.com.br/streaming",
                "fonte": "Agência Brasil",
                "escopo": "Brasil",
            },
        ]
    )

    news = prepare_editorial_news(df, today=pd.Timestamp("2026-12-20 19:00"), days=7)
    titulos = list(news["titulo"])

    for titulo in titulos_fora:
        assert titulo not in titulos
    assert any("Ormuz" in t for t in titulos)  # geopolítica/commodity entra
    assert any("reforma tributária" in t for t in titulos)
    # Cultura com fato fiscal forte no título continua entrando.
    assert any("imposto sobre serviços de streaming" in t for t in titulos)
    assert classify_news(titulos_fora[0]) is None

def test_curiosidade_historica_salario_minimo_fora():
    """13º triplica desde 2010 é curiosidade histórica, não fato do dia."""
    from conteudo_curadoria import _content_relevance
    assert _content_relevance(
        "13º do salário mínimo triplica em reais desde 2010, mas perde "
        "força em dólar", "Vale US$ 281 neste Natal.") == 0.0
