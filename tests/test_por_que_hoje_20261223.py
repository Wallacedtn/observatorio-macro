"""Por que hoje (23/12/2026): notícia relevante correlaciona o
número do card com a informação. Sem notícia que sustente, nada
aparece; movimento forte exige coerência de direção; expira."""
import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import exportar_front as ef

HOJE = datetime.date(2026, 12, 23)


def noticia(titulo, fonte="InfoMoney", data="23/12/2026",
            publicado="2026-12-23T10:00:00-03:00", resumo=""):
    return {"titulo": titulo, "fonte": fonte, "data": data,
            "publicado_em": publicado, "resumo": resumo,
            "url": "https://exemplo.invalid/noticia"}


def test_brent_forte_sem_noticia_nada_aparece():
    # Caso real 23/12: Brent -6,07% no parcial, edição viva sem
    # nenhuma notícia de petróleo -> bloco ausente, sem inventar.
    noticias = [noticia("IBGE: prévia da inflação sobe 0,67 em dezembro",
                        fonte="Agência Brasil")]
    assert ef.por_que_hoje("Petróleo Brent", -6.07, noticias, HOJE) is None


def test_brent_forte_com_causa_coerente():
    noticias = [noticia(
        "Petróleo cai forte após estoque dos EUA subir acima do esperado")]
    q = ef.por_que_hoje("Petróleo Brent", -6.07, noticias, HOJE)
    assert q and q["movimento_forte"] and q["hora"] == "10:00"
    assert "estoque" in q["resumo"]


def test_forte_direcao_contraditoria_rejeitada():
    noticias = [noticia("Petróleo sobe com temor de oferta menor")]
    assert ef.por_que_hoje("Petróleo Brent", -6.07, noticias, HOJE) is None


def test_relevante_sem_movimento_forte_entra():
    # Ampliação do Wallace: relevância pro indicador também qualifica.
    noticias = [noticia("Opep sinaliza manter cortes de produção de petróleo")]
    q = ef.por_que_hoje("Petróleo Brent", 0.3, noticias, HOJE)
    assert q and not q["movimento_forte"]


def test_mencao_sem_causa_em_movimento_forte_nao_entra():
    noticias = [noticia("Petróleo é tema de seminário em São Paulo")]
    assert ef.por_que_hoje("Petróleo Brent", -6.07, noticias, HOJE) is None


def test_expira_depois_de_ontem():
    velha = noticia("Petróleo cai após dado de estoque",
                    data="21/12/2026",
                    publicado="2026-12-21T10:00:00-03:00")
    assert ef.por_que_hoje("Petróleo Brent", -6.07, [velha], HOJE) is None
    ontem = noticia("Petróleo cai após dado de estoque",
                    data="22/12/2026",
                    publicado="2026-12-22T10:00:00-03:00")
    assert ef.por_que_hoje("Petróleo Brent", -6.07, [ontem], HOJE)


def test_agencia_brasil_preferida_entre_comparaveis():
    noticias = [
        noticia("Petróleo cai com demanda fraca", fonte="InfoMoney",
                publicado="2026-12-23T11:00:00-03:00"),
        noticia("Petróleo recua diante de expectativa de oferta maior",
                fonte="Agência Brasil",
                publicado="2026-12-23T09:00:00-03:00"),
    ]
    q = ef.por_que_hoje("Petróleo Brent", -6.07, noticias, HOJE)
    assert q["fonte"] == "Agência Brasil"


def test_pre_com_ipca15_relevante():
    noticias = [noticia("IBGE: prévia da inflação sobe 0,67 em dezembro",
                        fonte="Agência Brasil")]
    q = ef.por_que_hoje("Prefixada 10a (ANBIMA)", -0.05, noticias, HOJE)
    assert q and q["fonte"] == "Agência Brasil"


def test_brent_titulo_ira_ormuz_casa():
    # 23/12 real: queda veio de Trump afastar ataque ao Irã + estoque
    # EUA acima do esperado; título sem a palavra petróleo precisa
    # casar pelo contexto (Irã/Ormuz), com direção coerente.
    noticias = [noticia(
        "Petróleo cai após Trump afastar ataque ao Irã e estoque dos EUA subir")]
    assert ef.por_que_hoje("Petróleo Brent", -6.07, noticias, HOJE)
    so_contexto = [noticia("Trump diz não ter plano imediato de atacar o Irã; "
                           "petróleo recua")]
    assert ef.por_que_hoje("Petróleo Brent", -6.07, so_contexto, HOJE)
