"""Frente 2 (23/12/2026): Agência Brasil zerada sem confissão,
mesmo release repetido, liveblog/corporativo na lista e
"importância" casando com importação."""
import json

import pandas as pd

import atualizar_conteudo
from conteudo_curadoria import (
    _content_relevance,
    classify_news,
    prepare_editorial_news,
    select_editorial_highlights,
    why_news_matters,
)
from noticias import _DEFAULT_FEED_HEADERS, _economia_score


def test_importancia_nao_e_importacao():
    titulo = "Com 3.379 casos de Mpox, Brasil reforça importância da vacinação"
    assert _economia_score(titulo) == 0
    assert _content_relevance(titulo, "") == 0.0
    assert classify_news(titulo) is None
    assert "comércio exterior" not in why_news_matters(titulo)
    # Importação de verdade continua entrando.
    assert _economia_score("Importação de bens sobe em novembro") >= 1
    assert classify_news("Importações sobem e balança comercial cai")


def test_economia_score_sem_substring_acidental():
    assert _economia_score("Parte do governo anuncia ajuste fiscal") >= 1
    assert _economia_score("Série histórica da inflação sobe") >= 1
    assert _economia_score("Gás natural sobe no mercado") >= 1
    assert _economia_score("Show de música e festival de cinema") == 0


def test_ua_identificado_nao_desfaz_waf_gov():
    assert "ObservatorioMacro" in _DEFAULT_FEED_HEADERS["User-Agent"]
    assert "TesouroMacroDashboard" not in _DEFAULT_FEED_HEADERS["User-Agent"]


def _pool_2312():
    # Manchetes reais da edição viva de 23/12 10:14 (IPCA-15).
    linhas = [
        ("2026-12-23 09:01", "InfoMoney",
         "IPCA-15: prévia da inflação sobe 0,67% em dezembro e avança 5,08% em 2026"),
        ("2026-12-23 09:00", "IBGE", "O IPCA-15 é de 0,67% em dezembro"),
        ("2026-12-23 09:00", "IBGE", "Prévia da inflação foi de 0,67% em dezembro"),
        ("2026-12-23 09:01", "CNN Brasil",
         "IPCA-15: “Prévia da inflação” tem alta de 0,67% em dezembro, aponta IBGE"),
        ("2026-12-23 09:01", "Poder360",
         "Prévia da inflação sobe 0,67% em dezembro; em 12 meses, vai a 5,08%"),
        ("2026-12-23 09:28", "CNN Brasil",
         "Alimentos sobem 1,34% no IPCA-15 de dezembro e pressionam a inflação"),
        ("2026-12-23 10:06", "InfoMoney",
         "Ibovespa Hoje Ao Vivo: Confira o que movimenta Bolsa, Dólar e Juros nesta quarta"),
        ("2026-12-23 08:54", "CNN Brasil",
         "Light perde na Justiça disputa sobre créditos tributários e reajuste da conta de luz cai para 8,59%"),
        ("2026-12-23 08:50", "InfoMoney",
         "Maior baixa do Ibovespa em 2026, ação da CSN (CSNA3) volta a patamares de 2016"),
        ("2026-12-23 09:27", "Brazil Journal",
         "Farmtech vira financeira em meio ao sufoco do crédito rural"),
    ]
    return pd.DataFrame([
        {"data": data, "titulo": titulo, "resumo": "",
         "link": f"https://exemplo/{i}", "fonte": fonte, "escopo": "Brasil"}
        for i, (data, fonte, titulo) in enumerate(linhas)])


def test_release_repetido_entra_uma_vez_pela_fonte_oficial():
    out = prepare_editorial_news(
        _pool_2312(), today=pd.Timestamp("2026-12-23 10:14"), days=2)
    ipca15 = [t for t in out["titulo"] if "0,67%" in t]
    assert len(ipca15) == 1, list(out["titulo"])
    assert out[out["titulo"].str.contains("0,67%")].iloc[0]["fonte"] == "IBGE"
    # Ângulo com outro número fica.
    assert any("Alimentos sobem 1,34%" in t for t in out["titulo"])
    # Liveblog e corporativo de empresa única fora.
    for fora in ("Ao Vivo", "Light perde", "ação da CSN", "Farmtech"):
        assert not any(fora in t for t in out["titulo"]), fora


def test_prepare_aceita_data_tz_aware_sem_derrubar_edicao():
    frame = _pool_2312()
    frame["data"] = pd.to_datetime(frame["data"]).dt.tz_localize(
        "America/Sao_Paulo")
    out = prepare_editorial_news(
        frame, today=pd.Timestamp("2026-12-23 10:14"), days=2)
    assert len(out) >= 1
    assert out["data"].dt.tz is None


def test_agencia_comparavel_nao_some_do_ranking():
    # Pool em que complementares de hoje ocupam o limite e a Agência
    # comparável (hoje, perto) ficaria fora só por ranking.
    linhas = [
        ("2026-12-22 18:00", "CNN Brasil", "Inflação e juros: Copom sinaliza Selic alta", 30.0),
        ("2026-12-22 17:00", "InfoMoney", "Dólar e Ibovespa sobem com inflação", 29.0),
        ("2026-12-22 16:00", "Poder360", "Reforma tributária e dívida fiscal em debate", 28.0),
        ("2026-12-22 15:00", "Agência Brasil", "Focus: mercado mantém expectativa de inflação", 24.0),
    ]
    news = pd.DataFrame([
        {"data": pd.Timestamp(data), "titulo": titulo, "fonte": fonte,
         "tema": "Inflação e juros", "score": score}
        for data, fonte, titulo, score in linhas])
    sel = select_editorial_highlights(news, limit=3)
    assert "Agência Brasil" in list(sel["fonte"])
    # Agência velha (3 dias) não enterra fato fresco de hoje.
    news.loc[3, "data"] = pd.Timestamp("2026-12-19 15:00")
    sel2 = select_editorial_highlights(news, limit=3)
    assert "Agência Brasil" not in list(sel2["fonte"])


def test_status_confessa_agencia_zerada(monkeypatch, tmp_path):
    frame = pd.DataFrame({
        "data": [pd.Timestamp.now()],
        "fonte": ["CNN Brasil"],
    })
    frame.attrs["agencia_brasil_itens_rodada"] = 0
    frame.attrs["falhas_fontes"] = [
        {"fonte": "Agência Brasil", "url": "x", "erro": "403"}]
    status_file = tmp_path / "status_fontes.json"
    monkeypatch.setenv("TESOURO_ALLOW_NETWORK", "1")
    monkeypatch.setattr(atualizar_conteudo, "atualizar_cache_focus",
                        lambda: None)
    monkeypatch.setattr(atualizar_conteudo,
                        "atualizar_noticias_multifonte_csv",
                        lambda **_kwargs: frame)
    monkeypatch.setattr(atualizar_conteudo, "NEWS_STATUS_FILE", status_file)
    assert atualizar_conteudo.main() == 0  # publica o resto, confessando
    status = json.loads(status_file.read_text(encoding="utf-8"))
    assert status["status"] == "parcial"
    assert status["agencia_brasil_itens_rodada"] == 0
    assert status["falhas_fontes"]


def test_coletor_rss_primeiro_scrape_so_complemento(monkeypatch, tmp_path):
    import noticias

    chamadas = {"scrape": 0}
    xml_cnn = """<?xml version="1.0"?><rss version="2.0"><channel>
      <title>x</title><item><title>Inflação e Selic em foco</title>
      <link>https://exemplo.br/cnn</link>
      <pubDate>Tue, 22 Dec 2026 20:00:00 -0300</pubDate></item>
      </channel></rss>"""
    xml_agencia = """<?xml version="1.0"?><rss version="2.0"><channel>
      <title>x</title><item><title>Focus mantém expectativa de inflação</title>
      <link>https://agenciabrasil.ebc.com.br/economia/noticia/2026-12/focus</link>
      <pubDate>Tue, 22 Dec 2026 13:45:00 -0300</pubDate></item>
      </channel></rss>"""

    def feed(url, timeout=30, max_attempts=2):
        if "agenciabrasil" in url:
            raise RuntimeError("403 para " + url)
        if "cnnbrasil" in url:
            return xml_cnn
        raise RuntimeError("fora do ar: " + url)

    def scrape_economia(max_pages=3, max_links=60):
        chamadas["scrape"] += 1
        return ["https://agenciabrasil.ebc.com.br/economia/noticia/2026-12/focus"]

    monkeypatch.setattr(noticias, "ALLOW_NETWORK", True)
    monkeypatch.setattr(noticias, "NOTICIAS_CSV", tmp_path / "noticias.csv")
    monkeypatch.setattr(noticias, "_fetch_feed_text", feed)
    monkeypatch.setattr(noticias, "_fetch_json_payload",
                        lambda *a, **k: (_ for _ in ()).throw(
                            RuntimeError("IBGE 403")))
    monkeypatch.setattr(noticias, "_scrape_agencia_brasil_listagem_economia",
                        scrape_economia)
    monkeypatch.setattr(noticias, "_scrape_agencia_brasil_listagem_internacional",
                        lambda max_pages=3, max_links=60: [])
    monkeypatch.setattr(noticias, "_parse_agencia_brasil_artigo",
                        lambda url: {"data": pd.Timestamp("2026-12-22 13:45"),
                                     "titulo": "Focus mantém expectativa de inflação",
                                     "resumo": "", "link": url,
                                     "imagem_url": ""})
    df = noticias.atualizar_noticias_multifonte_csv(
        max_items_por_fonte=10, max_total=50, baixar_imagens=False,
        baixar_conteudo=False)
    # RSS da Agência quebrou, listagem resgatou; falha registrada.
    assert chamadas["scrape"] == 1
    assert df.attrs["agencia_brasil_itens_rodada"] >= 1
    assert any(f["fonte"] == "Agência Brasil" for f in df.attrs["falhas_fontes"])
    assert (tmp_path / "noticias.csv").exists()

    # RSS da Agência saudável e farto: scrape nem é chamado.
    chamadas["scrape"] = 0
    itens = "".join(
        f"<item><title>Inflação e juros {i}</title>"
        f"<link>https://agenciabrasil.ebc.com.br/economia/noticia/2026-12/n{i}</link>"
        f"<pubDate>Tue, 22 Dec 2026 1{i}:00:00 -0300</pubDate></item>"
        for i in range(10))
    xml_farto = ('<?xml version="1.0"?><rss version="2.0"><channel>'
                 f"<title>x</title>{itens}</channel></rss>")

    def feed_ok(url, timeout=30, max_attempts=2):
        if "agenciabrasil" in url:
            return xml_farto
        raise RuntimeError("fora do ar: " + url)

    monkeypatch.setattr(noticias, "_fetch_feed_text", feed_ok)
    df2 = noticias.atualizar_noticias_multifonte_csv(
        max_items_por_fonte=10, max_total=50, baixar_imagens=False,
        baixar_conteudo=False)
    assert chamadas["scrape"] == 0
    assert df2.attrs["agencia_brasil_itens_rodada"] >= 10
