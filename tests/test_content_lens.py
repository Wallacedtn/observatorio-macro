from __future__ import annotations

import pandas as pd

from content_lens import build_content_briefing


def _sample_news() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "data": "2026-07-31",
                "tema": "Inflação e juros",
                "score": 20,
                "titulo": "Inflação de serviços segue no radar",
                "resumo": "A composição do índice ainda limita uma desinflação mais rápida.",
                "por_que_importa": "A leitura afeta expectativas para a Selic e a curva de juros.",
                "fonte": "IBGE",
                "escopo": "Brasil",
                "link": "https://example.com/inflacao",
            },
            {
                "data": "2026-07-30",
                "tema": "Inflação e juros",
                "score": 18,
                "titulo": "Banco central reforça dependência dos dados",
                "resumo": "A comunicação manteve o mercado atento aos próximos indicadores.",
                "por_que_importa": "A sinalização influencia os prêmios dos títulos mais longos.",
                "fonte": "BCB",
                "escopo": "Brasil",
                "link": "https://example.com/juros",
            },
            {
                "data": "2026-07-29",
                "tema": "Mercados e cenário global",
                "score": 35,
                "titulo": "Juros globais pressionam emergentes",
                "resumo": "Os rendimentos dos Treasuries avançaram na sessão.",
                "por_que_importa": "O movimento pode afetar fluxos, câmbio e ativos de risco.",
                "fonte": "Federal Reserve",
                "escopo": "Global",
                "link": "https://example.com/global",
            },
        ]
    )


def test_builds_audit_metrics_and_dominant_theme() -> None:
    briefing = build_content_briefing(_sample_news())

    assert briefing["signal_count"] == 3
    assert briefing["source_count"] == 3
    assert briefing["sources"] == ["BCB", "Federal Reserve", "IBGE"]
    assert briefing["domestic_count"] == 2
    assert briefing["global_count"] == 1
    assert briefing["dominant_theme"] == "Inflação e juros"
    assert briefing["title"] == "Juros e inflação comandam a leitura"


def test_enriches_each_signal_with_an_investment_lens() -> None:
    briefing = build_content_briefing(_sample_news())
    first = briefing["items"][0]

    assert first["date"] == "31/07/2026"
    assert first["assets"] == [
        "Prefixados",
        "Tesouro IPCA+",
        "Fundos imobiliários",
        "Bolsa brasileira",
    ]
    assert "duration" in first["channel"]
    assert "expectativas" in first["watch"].casefold()
    assert briefing["top_asset"] in first["assets"]


def test_handles_empty_and_incomplete_inputs() -> None:
    empty = build_content_briefing(pd.DataFrame())
    assert empty["signal_count"] == 0
    assert empty["items"] == []
    assert empty["dominant_theme"] == "Sem sinais"

    incomplete = build_content_briefing(pd.DataFrame([{"tema": "Outro", "score": None}]))
    assert incomplete["signal_count"] == 1
    assert incomplete["items"][0]["source"] == "Fonte não identificada"
    assert incomplete["items"][0]["date"] == "Data não informada"


def test_generated_lens_avoids_imperative_recommendations() -> None:
    briefing = build_content_briefing(_sample_news())
    generated_text = " ".join(
        [briefing["summary"]]
        + [item["channel"] for item in briefing["items"]]
        + [item["watch"] for item in briefing["items"]]
    ).casefold()

    for forbidden in ("compre", "venda", "recomendamos"):
        assert forbidden not in generated_text

