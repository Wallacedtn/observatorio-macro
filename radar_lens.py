"""Mapa auditável entre eventos macroeconômicos e classes de ativos.

As regras deste módulo são determinísticas e não produzem recomendação
personalizada. Elas explicam o canal econômico pelo qual uma divulgação pode
afetar os ativos já acompanhados pelo Observatório Macro.
"""

from __future__ import annotations

from collections import Counter
import unicodedata


def _normalize(*values: object) -> str:
    text = " ".join(str(value or "") for value in values).casefold()
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(character)
    )


def _lens(
    theme: str,
    assets: tuple[str, ...],
    transmission: str,
    confirms: str,
    changes: str,
) -> dict:
    return {
        "theme": theme,
        "assets": list(assets),
        "transmission": transmission,
        "confirms": confirms,
        "changes": changes,
    }


def build_event_lens(event: object, *, region: object = "", context: object = "") -> dict:
    """Classifica um evento e descreve sua transmissão para os investimentos."""

    text = _normalize(event, region, context)

    if any(
        term in text
        for term in (
            "copom", "fomc", "selic", "fed ", "federal reserve", "bce",
            "ecb", "boe", "banco central", "politica monetaria", "taxa de juros",
        )
    ):
        return _lens(
            "Política monetária",
            ("Pós-fixados", "Prefixados", "Tesouro IPCA+", "Bolsa brasileira", "Fundos imobiliários"),
            "Decisão e comunicação alteram a trajetória esperada dos juros, a curva de desconto e o custo do crédito.",
            "Tom cauteloso ou cortes graduais preservam o carrego forte e a seletividade na duration.",
            "Desinflação reconhecida e cortes mais amplos favorecem prazos maiores e ativos sensíveis a juros.",
        )

    if "china" in text:
        return _lens(
            "China e commodities",
            ("Bolsa brasileira", "Dólar e exterior", "Crédito privado"),
            "Atividade e preços na China afetam a demanda por commodities, os termos de troca e o câmbio brasileiro.",
            "Dados fracos ou desiguais mantêm cautela com risco cíclico e empresas ligadas a commodities.",
            "Aceleração ampla ou estímulos efetivos melhoram o impulso para exportadoras e ativos de risco domésticos.",
        )

    if any(
        term in text
        for term in (
            "fiscal", "divida", "resultado primario", "orcamento", "deficit",
            "arrecadacao", "gasto publico", "contas publicas",
        )
    ):
        return _lens(
            "Fiscal e prêmio de risco",
            ("Prefixados", "Tesouro IPCA+", "Bolsa brasileira", "Dólar e exterior", "Crédito privado"),
            "A trajetória fiscal altera o prêmio de risco, sobretudo nos juros longos, no câmbio e no custo de capital.",
            "Ausência de estabilização fiscal mantém duration seletiva e maior exigência de prêmio.",
            "Melhora crível de dívida e resultado reduz prêmio na curva e amplia o espaço para risco doméstico.",
        )

    if any(
        term in text
        for term in (
            "payroll", "emprego", "desemprego", "caged", "pnad", "salario",
            "mercado de trabalho", "jobless", "nonfarm",
        )
    ):
        return _lens(
            "Emprego e renda",
            ("Prefixados", "Bolsa brasileira", "Crédito privado", "Dólar e exterior"),
            "Emprego e renda influenciam consumo, inflação de serviços, inadimplência e a reação dos bancos centrais.",
            "Mercado de trabalho resiliente, sem nova pressão salarial, sustenta atividade e risco seletivo.",
            "Aceleração salarial reabre pressão de juros; piora brusca eleva o risco para consumo e crédito.",
        )

    if any(
        term in text
        for term in (
            "ipca", "inflacao", "cpi", "pce", "ppi", "hicp", "precos ao consumidor",
            "precos ao produtor", "indice de precos",
        )
    ):
        return _lens(
            "Inflação",
            ("Pós-fixados", "Prefixados", "Tesouro IPCA+", "Bolsa brasileira"),
            "A surpresa de inflação muda juros reais, expectativa de política monetária e marcação a mercado da duration.",
            "Inflação persistente ou acima do consenso reforça carrego forte e cautela nos prazos longos.",
            "Desinflação ampla e recorrente abre espaço para queda de juros e reavaliação da duration.",
        )

    if any(
        term in text
        for term in (
            "pib", "gdp", "ibc-br", "atividade", "pmi", "producao industrial",
            "varejo", "servicos", "confianca", "renda e gastos", "desempenho economico",
        )
    ):
        return _lens(
            "Atividade econômica",
            ("Bolsa brasileira", "Crédito privado", "Prefixados", "Dólar e exterior"),
            "O ritmo de atividade afeta lucros, qualidade do crédito e o espaço para mudanças na política monetária.",
            "Crescimento moderado, sem reaceleração inflacionária, mantém risco seletivo e carrego dominante.",
            "Aceleração forte pressiona juros; contração ampla deteriora lucros e risco de crédito.",
        )

    if any(term in text for term in ("focus", "expectativa", "consenso", "projecao")):
        return _lens(
            "Expectativas de mercado",
            ("Prefixados", "Tesouro IPCA+", "Dólar e exterior", "Bolsa brasileira"),
            "Revisões de consenso mostram se inflação, juros e câmbio estão convergindo ou exigindo prêmio adicional.",
            "Revisões altistas para inflação ou juros mantêm a cautela com duration e risco doméstico.",
            "Convergência persistente das projeções reduz prêmio e melhora a leitura dos ativos sensíveis a juros.",
        )

    return _lens(
        "Macro global",
        ("Dólar e exterior", "Bolsa brasileira", "Prefixados"),
        "A surpresa pode alterar crescimento esperado, liquidez global e os prêmios exigidos pelos mercados.",
        "Resultado próximo do consenso preserva a hierarquia atual entre carrego, duration e risco.",
        "Surpresa ampla e persistente exige reavaliar juros, câmbio e ativos de risco em conjunto.",
    )


def summarize_event_lenses(lenses: list[dict]) -> dict:
    """Resume a concentração temática e a classe mais exposta da agenda."""

    themes = Counter(
        str(item.get("theme") or "").strip()
        for item in lenses
        if str(item.get("theme") or "").strip()
    )
    assets = Counter(
        str(asset).strip()
        for item in lenses
        for asset in item.get("assets", [])
        if str(asset).strip()
    )
    return {
        "event_count": len(lenses),
        "top_theme": themes.most_common(1)[0][0] if themes else "Agenda diversificada",
        "top_asset": assets.most_common(1)[0][0] if assets else "Sem concentração",
    }
