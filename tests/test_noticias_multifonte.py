import pandas as pd
import json

import atualizar_conteudo
from conteudo_curadoria import prepare_editorial_news, select_editorial_highlights
from noticias import API_IBGE_NOTICIAS, _parse_ibge_api_items


def test_parse_ibge_api_items_normaliza_schema_e_links():
    payload = {
        "items": [
            {
                "titulo": "Volume de serviços avança em junho",
                "introducao": "O setor de serviços cresceu frente ao mês anterior.",
                "data_publicacao": "15/07/2026 09:00:00",
                "link": "/agencia-noticias/2012-agencia-de-noticias/noticias/12345-servicos",
                "imagem_destaque": "/images/noticia.jpg",
            }
        ]
    }

    items = _parse_ibge_api_items(payload)

    assert len(items) == 1
    assert items[0]["data"] == pd.Timestamp("2026-07-15 09:00:00")
    assert items[0]["link"].startswith("https://agenciadenoticias.ibge.gov.br/")
    assert items[0]["imagem_url"].startswith("https://agenciadenoticias.ibge.gov.br/")
    assert items[0]["rss_url"] == API_IBGE_NOTICIAS


def test_curadoria_classifica_comunicado_macro_em_ingles():
    frame = pd.DataFrame(
        {
            "data": ["2026-07-30"],
            "titulo": ["Central bank keeps interest rates unchanged"],
            "resumo": ["The monetary policy decision reflects the inflation outlook."],
            "link": ["https://centralbank.example/decision"],
            "fonte": ["Federal Reserve"],
            "escopo": ["Global"],
        }
    )

    news = prepare_editorial_news(frame, today=pd.Timestamp("2026-07-31"), days=7)

    assert len(news) == 1
    assert news.iloc[0]["tema"] == "Inflação e juros"
    assert "política monetária" in news.iloc[0]["por_que_importa"]


def test_highlights_equilibram_temas_e_fontes_quando_disponiveis():
    news = pd.DataFrame(
        {
            "data": pd.to_datetime(
                ["2026-07-31", "2026-07-30", "2026-07-29", "2026-07-28"]
            ),
            "tema": [
                "Inflação e juros",
                "Atividade e crédito",
                "Atividade e crédito",
                "Fiscal e política econômica",
            ],
            "fonte": ["Agência Brasil", "Agência Brasil", "IBGE", "Agência Brasil"],
            "score": [20.0, 19.0, 18.0, 17.0],
            "titulo": ["A", "B", "C", "D"],
        }
    )

    highlights = select_editorial_highlights(news, limit=3)

    assert set(highlights["tema"]) == {
        "Inflação e juros",
        "Atividade e crédito",
        "Fiscal e política econômica",
    }
    assert "IBGE" in set(highlights["fonte"])


def test_atualizador_registra_diversidade_de_fontes(monkeypatch, tmp_path):
    frame = pd.DataFrame(
        {
            "data": [pd.Timestamp.now(), pd.Timestamp.now()],
            "fonte": ["IBGE", "Banco Central do Brasil"],
        }
    )
    status_file = tmp_path / "status_fontes.json"
    monkeypatch.setenv("TESOURO_ALLOW_NETWORK", "1")
    monkeypatch.setattr(
        atualizar_conteudo,
        "atualizar_noticias_multifonte_csv",
        lambda **_kwargs: frame,
    )
    monkeypatch.setattr(atualizar_conteudo, "NEWS_STATUS_FILE", status_file)

    assert atualizar_conteudo.main() == 0
    status = json.loads(status_file.read_text(encoding="utf-8"))
    assert status["active_sources"] == 2
    assert status["items_last_7_days"] == 2
    assert status["cost"] == "zero"
