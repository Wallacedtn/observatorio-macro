from __future__ import annotations

from collections import Counter
from typing import Any

import pandas as pd


_THEME_LENSES = {
    "Inflação e juros": {
        "headline": "Juros e inflação em foco",
        "assets": ["Prefixados", "Tesouro IPCA+", "Fundos imobiliários", "Bolsa brasileira"],
        "channel": "Expectativas de inflação alteram juros reais, duration, crédito e taxa de desconto.",
        "watch": "Núcleos e serviços, expectativas, curva de juros e comunicação dos bancos centrais.",
    },
    "Atividade e crédito": {
        "headline": "Atividade e crédito em foco",
        "assets": ["Bolsa brasileira", "Crédito privado", "Fundos imobiliários"],
        "channel": "Emprego, renda e crédito chegam ao consumo, aos lucros e à capacidade de pagamento.",
        "watch": "Renda real, inadimplência, concessões de crédito e revisões para atividade e lucros.",
    },
    "Fiscal e política econômica": {
        "headline": "Fiscal e política econômica em foco",
        "assets": ["Prefixados", "Tesouro IPCA+", "Dólar e exterior", "Bolsa brasileira"],
        "channel": "Dívida e execução fiscal afetam a curva longa, o câmbio e o custo de capital.",
        "watch": "Metas fiscais, resultado primário, projeções de dívida e reação da curva longa.",
    },
    "Mercados e cenário global": {
        "headline": "Mercados e cenário global em foco",
        "assets": ["Dólar e exterior", "Bolsa brasileira", "Crédito privado"],
        "channel": "Juros globais, commodities e aversão a risco alteram fluxos, câmbio e liquidez.",
        "watch": "Treasuries, dólar, petróleo, volatilidade e direção dos fluxos para emergentes.",
    },
}

_DEFAULT_LENS = {
    "headline": "Sinais para acompanhar o cenário",
    "assets": ["Pós-fixados", "Prefixados", "Bolsa brasileira"],
    "channel": "O dado pode alterar expectativas, prêmio de risco e condições financeiras.",
    "watch": "Confirmação em fontes oficiais e reação conjunta de juros, câmbio e ativos de risco.",
}


def _text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _date_label(value: Any) -> str:
    parsed = pd.to_datetime(value, errors="coerce")
    return "Data não informada" if pd.isna(parsed) else pd.Timestamp(parsed).strftime("%d/%m/%Y")


def _published_at(value: Any) -> str:
    """Instante de publicação ISO (Brasília) ou "" se a fonte só deu data.

    Meia-noite exata é o marcador de "só data" do coletor: sem hora
    inventada. A base guarda horário de Brasília tz-naive.
    """
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return ""
    ts = pd.Timestamp(parsed)
    if (ts.hour, ts.minute, ts.second) == (0, 0, 0):
        return ""
    return ts.strftime("%Y-%m-%dT%H:%M:%S-03:00")


def build_content_briefing(news: pd.DataFrame | None) -> dict[str, Any]:
    """Transforma notícias já curadas em uma leitura editorial auditável."""

    if news is None or news.empty:
        return {
            "title": "Aguardando sinais dentro da janela editorial",
            "summary": "Nenhum fato recente passou simultaneamente pelos filtros de recência, relevância e fonte.",
            "signal_count": 0,
            "source_count": 0,
            "sources": [],
            "dominant_theme": "Sem sinais",
            "top_asset": "—",
            "domestic_count": 0,
            "global_count": 0,
            "items": [],
        }

    items: list[dict[str, Any]] = []
    theme_scores: dict[str, float] = {}
    theme_counts: Counter[str] = Counter()
    asset_counts: Counter[str] = Counter()

    for _, row in news.reset_index(drop=True).iterrows():
        theme = _text(row.get("tema")) or "Macro"
        lens = _THEME_LENSES.get(theme, _DEFAULT_LENS)
        raw_score = pd.to_numeric(pd.Series([row.get("score")]), errors="coerce").iloc[0]
        score = 0.0 if pd.isna(raw_score) else float(raw_score)
        theme_counts[theme] += 1
        theme_scores[theme] = theme_scores.get(theme, 0.0) + score
        asset_counts.update(lens["assets"])
        items.append(
            {
                "theme": theme,
                "title": _text(row.get("titulo")),
                "summary": _text(row.get("resumo")),
                "why_it_matters": _text(row.get("por_que_importa")),
                "source": _text(row.get("fonte")) or "Fonte não identificada",
                "scope": _text(row.get("escopo")) or "Global",
                "date": _date_label(row.get("data")),
                "published_at": _published_at(row.get("data")),
                "link": _text(row.get("link")),
                "score": score,
                "assets": list(lens["assets"]),
                "channel": str(lens["channel"]),
                "watch": str(lens["watch"]),
            }
        )

    dominant_theme = max(
        theme_counts,
        key=lambda theme: (theme_counts[theme], theme_scores.get(theme, 0.0)),
    )
    dominant_lens = _THEME_LENSES.get(dominant_theme, _DEFAULT_LENS)
    top_asset = max(asset_counts, key=asset_counts.get) if asset_counts else "—"
    sources = sorted({_text(item["source"]) for item in items if _text(item["source"]) and item["source"] != "Fonte não identificada"})
    domestic_count = sum(item["scope"].casefold() == "brasil" for item in items)
    global_count = len(items) - domestic_count

    return {
        "title": str(dominant_lens["headline"]),
        "summary": (
            f"A edição organiza {len(items)} sinais pela transmissão para investimentos. "
            f"{dominant_theme} é o tema mais recorrente nesta seleção. "
            "A frequência das notícias não mede o impacto econômico nem a reação dos mercados."
        ),
        "signal_count": len(items),
        "source_count": len(sources),
        "sources": sources,
        "dominant_theme": dominant_theme,
        "top_asset": top_asset,
        "domestic_count": domestic_count,
        "global_count": global_count,
        "items": items,
    }
