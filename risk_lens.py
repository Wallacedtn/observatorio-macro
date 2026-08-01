"""Painel determinístico de riscos a partir das séries verificadas do site.

O módulo mede pressão observada, não probabilidade de ocorrência. Sua função é
organizar evidências, canais de transmissão e condições de piora ou alívio sem
produzir recomendação personalizada.
"""

from __future__ import annotations

from collections import Counter
import math


def _number(value: object) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _format_br(value: float | None, decimals: int = 1, suffix: str = "") -> str:
    if value is None:
        return "—"
    text = f"{value:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{text}{suffix}"


def _band(score: int) -> tuple[str, str]:
    if score >= 3:
        return "elevado", "critical"
    if score == 2:
        return "atenção", "warning"
    if score == 1:
        return "controlado", "stable"
    return "sem leitura", "neutral"


def _risk(
    *,
    title: str,
    score: int,
    impact: str,
    description: str,
    evidence: list[str],
    assets: tuple[str, ...],
    transmission: str,
    trigger: str,
    relief: str,
) -> dict:
    level, tone = _band(score)
    return {
        "title": title,
        "score": score,
        "level": level,
        "tone": tone,
        "impact": impact,
        "description": description,
        "evidence": evidence or ["Aguardando série dentro da cadência"],
        "assets": list(assets),
        "transmission": transmission,
        "trigger": trigger,
        "relief": relief,
    }


def build_risk_lens(data: dict) -> dict:
    """Constrói e prioriza riscos macro a partir do retrato aprovado do painel."""

    selic = _number(data.get("selic", {}).get("valor"))
    ipca = _number(data.get("ipca", {}).get("acum_12m"))
    debt_level = _number(data.get("divida", {}).get("nivel"))
    debt_change = _number(data.get("divida", {}).get("d12_pp"))
    credit = data.get("credito", {})
    borrower_rate = _number(credit.get("juros_total", {}).get("valor"))
    delinquency = _number(credit.get("inadimplencia_total", {}).get("valor"))
    world = data.get("world", {})
    vix = _number(world.get("vix_nivel"))

    inflation_known = ipca is not None or selic is not None
    if not inflation_known:
        inflation_score = 0
    elif (ipca is not None and ipca > 4.5) and (selic is not None and selic >= 10):
        inflation_score = 3
    elif (ipca is not None and ipca > 4.0) or (selic is not None and selic >= 10):
        inflation_score = 2
    else:
        inflation_score = 1

    fiscal_known = debt_level is not None or debt_change is not None
    if not fiscal_known:
        fiscal_score = 0
    elif (debt_level is not None and debt_level >= 80) or (debt_change is not None and debt_change >= 1):
        fiscal_score = 3
    elif (debt_level is not None and debt_level >= 75) or (debt_change is not None and debt_change > 0):
        fiscal_score = 2
    else:
        fiscal_score = 1

    credit_known = borrower_rate is not None or delinquency is not None
    if not credit_known:
        credit_score = 0
    elif (borrower_rate is not None and borrower_rate >= 30) or (delinquency is not None and delinquency >= 4.5):
        credit_score = 3
    elif (borrower_rate is not None and borrower_rate >= 25) or (delinquency is not None and delinquency >= 4):
        credit_score = 2
    else:
        credit_score = 1

    if vix is None:
        global_score = 0
    elif vix >= 25:
        global_score = 3
    elif vix >= 20:
        global_score = 2
    else:
        global_score = 1

    risks = [
        _risk(
            title="Inflação e trajetória dos juros",
            score=inflation_score,
            impact="alto",
            description="Pressão inflacionária e juros altos mantêm a curva de desconto sensível a novas surpresas.",
            evidence=[
                value for value in (
                    f"IPCA 12m {_format_br(ipca, 1, '%')}" if ipca is not None else "",
                    f"Selic {_format_br(selic, 2, '% a.a.')}" if selic is not None else "",
                ) if value
            ],
            assets=("Prefixados", "Tesouro IPCA+", "Fundos imobiliários", "Bolsa brasileira"),
            transmission="Inflação persistente adia cortes, eleva juros reais e pressiona ativos de maior duration.",
            trigger="Nova aceleração de serviços, núcleos ou expectativas de inflação.",
            relief="Desinflação ampla e expectativas convergindo de forma persistente.",
        ),
        _risk(
            title="Prêmio fiscal e curva longa",
            score=fiscal_score,
            impact="alto",
            description="Nível e direção da dívida influenciam o prêmio exigido para financiar o país e as empresas.",
            evidence=[
                value for value in (
                    f"Dívida {_format_br(debt_level, 1, '% do PIB')}" if debt_level is not None else "",
                    f"Variação 12m {_format_br(debt_change, 1, ' p.p.')}" if debt_change is not None else "",
                ) if value
            ],
            assets=("Prefixados", "Tesouro IPCA+", "Dólar e exterior", "Bolsa brasileira"),
            transmission="Piora fiscal abre a curva longa, encarece capital e pode pressionar câmbio e múltiplos.",
            trigger="Revisão adversa de metas, resultado primário ou projeção de dívida.",
            relief="Estabilização crível da dívida acompanhada por execução fiscal consistente.",
        ),
        _risk(
            title="Crédito e capacidade de pagamento",
            score=credit_score,
            impact="médio-alto",
            description="Juros ao tomador e inadimplência mostram quão restritivas permanecem as condições financeiras.",
            evidence=[
                value for value in (
                    f"Juros {_format_br(borrower_rate, 1, '% a.a.')}" if borrower_rate is not None else "",
                    f"Inadimplência {_format_br(delinquency, 1, '%')}" if delinquency is not None else "",
                ) if value
            ],
            assets=("Crédito privado", "Bolsa brasileira", "Fundos imobiliários"),
            transmission="Crédito caro reduz demanda, aperta caixa e aumenta a dispersão entre emissores e setores.",
            trigger="Alta adicional da inadimplência, dos spreads ou das recuperações judiciais.",
            relief="Queda consistente do custo ao tomador com melhora da inadimplência.",
        ),
        _risk(
            title="Volatilidade global e câmbio",
            score=global_score,
            impact="alto",
            description="Aversão global altera fluxos, câmbio, commodities e o prêmio dos ativos brasileiros.",
            evidence=[f"VIX {_format_br(vix, 1)}"] if vix is not None else [],
            assets=("Dólar e exterior", "Bolsa brasileira", "Crédito privado"),
            transmission="Choques externos fortalecem a busca por proteção e reduzem liquidez para mercados emergentes.",
            trigger="VIX acima de 25, choque geopolítico ou deterioração simultânea de China e commodities.",
            relief="Volatilidade abaixo de 20 acompanhada por condições financeiras globais estáveis.",
        ),
    ]
    risks.sort(key=lambda item: item["score"], reverse=True)

    elevated = sum(item["score"] >= 3 for item in risks)
    attention = sum(item["score"] == 2 for item in risks)
    covered = sum(item["score"] > 0 for item in risks)
    exposed_assets = Counter(
        asset
        for item in risks
        if item["score"] >= 2
        for asset in item["assets"]
    )
    top_asset = exposed_assets.most_common(1)[0][0] if exposed_assets else "Sem concentração"

    if covered < len(risks):
        regime = "COBERTURA PARCIAL"
        tone = "neutral"
    elif elevated >= 2:
        regime = "PRESSÃO ELEVADA"
        tone = "critical"
    elif elevated or attention:
        regime = "ATENÇÃO SELETIVA"
        tone = "warning"
    else:
        regime = "RISCOS CONTROLADOS"
        tone = "stable"

    return {
        "regime": regime,
        "tone": tone,
        "elevated_count": elevated,
        "attention_count": attention,
        "covered_count": covered,
        "priority": risks[0]["title"] if risks else "Sem prioridade definida",
        "top_asset": top_asset,
        "risks": risks,
    }
