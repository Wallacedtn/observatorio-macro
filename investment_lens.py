"""Síntese auditável do cenário macro para a página de investimentos.

O módulo não produz recomendação personalizada. Ele apenas organiza relações
entre dados já aprovados pelo painel e as classes de ativos exibidas no site.
"""

from __future__ import annotations

import math
from typing import Iterable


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


def _join_evidence(parts: Iterable[tuple[str, float | None, int, str]]) -> str:
    visible = [
        f"{label} {_format_br(value, decimals, suffix)}"
        for label, value, decimals, suffix in parts
        if value is not None
    ]
    return " · ".join(visible) or "Aguardando bases dentro da cadência"


def _asset_names(allocation: list[dict], stance: str) -> list[str]:
    return [
        str(item.get("asset_class") or "").strip()
        for item in allocation
        if str(item.get("stance") or "neutro").strip().casefold() == stance.casefold()
        and str(item.get("asset_class") or "").strip()
    ]


def build_global_market_readout(data: dict) -> dict[str, str]:
    """Resume as bases globais sem manter um aviso de suspensão estático."""

    world = data.get("world", {}) or {}
    vix = _number(world.get("vix_nivel"))
    treasury_10y = _number(world.get("ust_10y"))

    if vix is None and treasury_10y is None:
        return {
            "evidence": "Sinal tático global aguardando bases dentro da cadência; diversificação permanece estrutural.",
            "watch": "A leitura tática volta quando ao menos uma referência internacional estiver disponível.",
        }

    return {
        "evidence": _join_evidence(
            [
                ("VIX", vix, 1, ""),
                ("Treasury 10 anos", treasury_10y, 2, "%"),
            ]
        ),
        "watch": (f"VIX {_format_br(vix, 1)} vs limiares 20 (atenção) e 30 (medo alto)"
                  + (f"; distância ao 30: {_format_br(30 - vix, 1)} pontos." if vix is not None else ".")
                  if vix is not None else
                  f"Treasury 10 anos {_format_br(treasury_10y, 2, '%')} — juro americano nesse nível compete com o título longo daqui e segura a taxa longa."),
    }


def build_investment_lens(data: dict, allocation: list[dict]) -> dict:
    """Transforma o cenário aprovado em uma hierarquia de leitura por ativos."""

    selic = _number(data.get("selic", {}).get("valor"))
    ipca = _number(data.get("ipca", {}).get("acum_12m"))
    ibc = _number(data.get("ibc", {}).get("mm_pct"))
    debt_change = _number(data.get("divida", {}).get("d12_pp"))
    credit = data.get("credito", {})
    borrower_rate = _number(credit.get("juros_total", {}).get("valor"))
    delinquency = _number(credit.get("inadimplencia_total", {}).get("valor"))

    rates_restrictive = selic is not None and selic >= 10
    inflation_pressure = ipca is not None and ipca > 4.5
    activity_positive = ibc is not None and ibc > 0
    fiscal_pressure = debt_change is not None and debt_change > 0
    credit_pressure = (
        (borrower_rate is not None and borrower_rate >= 25)
        or (delinquency is not None and delinquency >= 4)
    )

    if rates_restrictive and (inflation_pressure or fiscal_pressure):
        title = "Carrego forte, duration seletiva"
        regime = "DEFENSIVO COM CARREGO"
        headline = "Carrego continua forte."
        headline_accent = "Duração pede disciplina."
        tone = "warning"
    elif rates_restrictive:
        title = "Juros ainda dominam a leitura"
        regime = "CARREGO DOMINANTE"
        headline = "Juros ainda dominam."
        headline_accent = "Carrego guia o curto prazo."
        tone = "positive"
    elif activity_positive and not fiscal_pressure:
        title = "Atividade sustenta risco seletivo"
        regime = "CONSTRUTIVO SELETIVO"
        headline = "Atividade sustenta o risco."
        headline_accent = "Seleção continua essencial."
        tone = "positive"
    else:
        title = "Equilíbrio entre proteção e risco"
        regime = "CENÁRIO EQUILIBRADO"
        headline = "Proteção e risco equilibrados."
        headline_accent = "Os próximos dados definem a convicção."
        tone = "neutral"

    summary_parts = []
    if selic is not None:
        summary_parts.append(f"Selic {_format_br(selic, 2, '%')} (limiar de carrego forte da regra: 10,00%)")
    if ipca is not None:
        summary_parts.append(f"IPCA 12m {_format_br(ipca, 2, '%')} (teto da faixa da meta: 4,50%)")
    if ibc is not None:
        summary_parts.append(f"IBC-Br {_format_br(ibc, 2, '%')} m/m")
    if debt_change is not None:
        summary_parts.append(f"dívida {_format_br(debt_change, 1, ' p.p.')} em 12m")
    if delinquency is not None:
        summary_parts.append(f"inadimplência {_format_br(delinquency, 1, '%')} (limiar de pressão: 4,0%)")
    summary = ("; ".join(summary_parts) + ".") if summary_parts else "Sem insumos aprovados para resumir o regime."

    if rates_restrictive:
        carry_state, carry_tone = "forte", "positive"
    elif selic is None:
        carry_state, carry_tone = "em observação", "neutral"
    else:
        carry_state, carry_tone = "moderado", "neutral"

    if inflation_pressure or fiscal_pressure:
        duration_state, duration_tone = "seletiva", "warning"
    elif ipca is None and debt_change is None:
        duration_state, duration_tone = "em observação", "neutral"
    else:
        duration_state, duration_tone = "mais favorável", "positive"

    if ibc is None:
        risk_state, risk_tone = "em observação", "neutral"
    elif activity_positive and (fiscal_pressure or credit_pressure):
        risk_state, risk_tone = "misto", "warning"
    elif activity_positive:
        risk_state, risk_tone = "construtivo", "positive"
    else:
        risk_state, risk_tone = "defensivo", "warning"

    axes = [
        {
            "label": "Carrego",
            "state": carry_state,
            "tone": carry_tone,
            "evidence": _join_evidence([("Selic", selic, 2, "%"), ("IPCA", ipca, 1, "%")]),
        },
        {
            "label": "Duration",
            "state": duration_state,
            "tone": duration_tone,
            "evidence": _join_evidence([("IPCA", ipca, 1, "%"), ("dívida 12m", debt_change, 1, " p.p.")]),
        },
        {
            "label": "Risco doméstico",
            "state": risk_state,
            "tone": risk_tone,
            "evidence": _join_evidence([("IBC-Br", ibc, 2, "%"), ("inadimplência", delinquency, 1, "%")]),
        },
        {
            "label": "Diversificação",
            "state": "estrutural",
            "tone": "neutral",
            "evidence": "Reduz a concentração no ciclo e no risco Brasil",
        },
    ]

    favored = _asset_names(allocation, "favorece")
    neutral = _asset_names(allocation, "neutro")
    caution = _asset_names(allocation, "pede cautela")
    buckets = [
        {"label": "Favorece", "tone": "positive", "assets": favored},
        {"label": "Neutro", "tone": "neutral", "assets": neutral},
        {"label": "Pede cautela", "tone": "warning", "assets": caution},
    ]

    changes = []
    if ipca is not None:
        changes.append(f"IPCA 12m {_format_br(ipca, 2, '%')} cruzar o teto de 4,50% "
                       f"(distância {_format_br(abs(ipca - 4.5), 2, ' p.p.')})")
    if selic is not None:
        changes.append(f"Selic {_format_br(selic, 2, '%')} cruzar o limiar de 10,00% da regra "
                       f"(distância {_format_br(abs(selic - 10), 2, ' p.p.')})")
    if debt_change is not None:
        changes.append(f"variação da dívida em 12m ({_format_br(debt_change, 1, ' p.p.')}) inverter de sinal")
    if delinquency is not None:
        changes.append(f"inadimplência {_format_br(delinquency, 1, '%')} cruzar 4,0% "
                       f"(distância {_format_br(abs(delinquency - 4), 1, ' p.p.')})")
    if not changes:
        changes.append("bases aprovadas voltarem a sustentar a leitura")

    dominant_assets = ", ".join(favored) if favored else "nenhuma classe com sinal dominante"
    caution_assets = ", ".join(caution) if caution else "nenhuma classe em cautela adicional"
    playbook = [
        {
            "label": "Leitura dominante",
            "text": f"{dominant_assets} — {summary} O sinal resume o cenário-base; não define peso de carteira.",
        },
        {
            "label": "Onde exigir prêmio",
            "text": f"{caution_assets}. Exigir prêmio enquanto os limiares da linha seguinte não forem cruzados.",
        },
        {
            "label": "O que pode virar a leitura",
            "text": "; ".join(changes) + ".",
        },
    ]

    return {
        "regime": regime,
        "title": title,
        "headline": headline,
        "headline_accent": headline_accent,
        "tone": tone,
        "summary": summary,
        "axes": axes,
        "buckets": buckets,
        "playbook": playbook,
    }



def build_scenario_narratives(data: dict) -> list[dict[str, str]]:
    """Distingue observação e interpretação sem extrapolar um dado mensal."""
    ibc = _number(data.get("ibc", {}).get("mm_pct"))
    unemployment = _number(data.get("pnad", {}).get("nivel"))
    credit = data.get("credito", {})
    rate = _number(credit.get("juros_total", {}).get("valor"))
    delinquency = _number(credit.get("inadimplencia_total", {}).get("valor"))
    debt = _number(data.get("divida", {}).get("nivel"))
    change = _number(data.get("divida", {}).get("d12_pp"))
    if ibc is None:
        activity = "A atividade aguarda uma referência válida; não há base para classificar sua direção."
    else:
        direction = "avançou" if ibc > 0 else "recuou" if ibc < 0 else "ficou estável"
        activity = f"O IBC-Br {direction} na comparação mensal ({_format_br(ibc, 2, '%')}). "
        if unemployment is not None:
            activity += f"A taxa de desemprego é de {_format_br(unemployment, 1, '%')}. "
        activity += "Um mês isolado não define a tendência; compare com o trimestre e os demais setores."
    if rate is None or delinquency is None:
        credit_text = "A leitura do crédito aguarda dados válidos de juros e inadimplência."
    else:
        credit_text = f"Juros médios de {_format_br(rate, 1, '% a.a.')} e inadimplência de {_format_br(delinquency, 1, '%')}. "
        credit_text += ("O custo de financiamento e os atrasos exigem atenção à capacidade de pagamento."
                        if rate >= 25 or delinquency >= 4 else
                        "Acompanhar a evolução conjunta do custo, das concessões e dos atrasos antes de concluir sobre a demanda.")
    if debt is None or change is None:
        fiscal = "A leitura fiscal aguarda dados válidos de dívida e de sua variação em 12 meses."
    else:
        fiscal = f"A dívida bruta está em {_format_br(debt, 1, '% do PIB')}, com variação de {_format_br(change, 1, ' p.p.')} em 12 meses. "
        fiscal += ("A alta da relação dívida/PIB exige atenção ao prêmio dos juros longos." if change > 0 else
                   "A queda da relação dívida/PIB é um sinal a acompanhar; não elimina os riscos fiscais." if change < 0 else
                   "A relação dívida/PIB ficou estável; a sustentabilidade depende também de juros, crescimento e resultado primário.")
    return [{"title":"Ciclo doméstico", "text":activity}, {"title":"Condições financeiras", "text":credit_text}, {"title":"Risco fiscal", "text":fiscal}]


def build_allocation_view(data: dict) -> list[dict]:
    selic = data.get("selic", {})
    selic_value = _number(selic.get("valor"))
    ipca = _number(data.get("ipca", {}).get("acum_12m"))
    ibc = _number(data.get("ibc", {}).get("mm_pct"))
    divida = _number(data.get("divida", {}).get("d12_pp"))
    credit = data.get("credito", {})
    inad = _number(credit.get("inadimplencia_total", {}).get("valor"))
    juros = _number(credit.get("juros_total", {}).get("valor"))

    rates_restrictive = selic_value is not None and float(selic_value) >= 10
    inflation_pressure = ipca is not None and float(ipca) > 4.5
    fiscal_pressure = divida is not None and float(divida) > 0
    activity_positive = ibc is not None and float(ibc) > 0
    credit_pressure = (
        (inad is not None and float(inad) >= 4)
        or (juros is not None and float(juros) >= 25)
    )
    selic_text = _format_br(selic_value, 2, "%")
    ipca_text = _format_br(ipca, 1, "%")
    ibc_text = _format_br(ibc, 2, "%")
    debt_text = _format_br(divida, 1, " p.p.")
    inad_text = _format_br(inad, 1, "%")
    juros_text = _format_br(juros, 1, "% a.a.")
    global_readout = build_global_market_readout(data)

    return [
        {
            "asset_class": "Pós-fixados",
            "stance": "favorece" if rates_restrictive else "neutro",
            "rationale": ("Juros elevados sustentam a remuneração corrente dos pós-fixados." if rates_restrictive else "O retorno dos pós-fixados acompanha a taxa básica; a leitura depende da trajetória dos juros."),
            "evidence": f"Selic {selic_text} · IPCA 12m {ipca_text}",
            f"watch": f"Vira se a Selic ({selic_text}) cair abaixo do limiar de 10,00% da regra (distância {_format_br(abs(selic_value - 10) if selic_value is not None else None, 2, ' p.p.')}).",
        },
        {
            "asset_class": "Prefixados",
            "stance": "pede cautela" if inflation_pressure or fiscal_pressure else "neutro",
            "rationale": ("A pressão fiscal exige prêmio e atenção à sensibilidade dos títulos longos." if fiscal_pressure else "A inflação exige atenção ao prêmio e à trajetória esperada dos juros." if inflation_pressure else "Comparar a taxa contratada com a trajetória esperada dos juros e o prazo de investimento."),
            "evidence": f"IPCA 12m {ipca_text} · dívida {debt_text} em 12m",
            f"watch": f"Melhora se o IPCA 12m ({ipca_text}) voltar a ≤4,50% e a dívida parar de subir em 12m (hoje {debt_text}).",
        },
        {
            "asset_class": "Tesouro IPCA+",
            "stance": "neutro",
            # "Taxa que só existe porque o juro está alto" só com
            # Selic >= 10% (limiar do carrego forte); abaixo, neutro.
            "rationale": ("Protege da inflação, com taxa que só existe porque o juro está alto; se o ciclo virar, quem travou ganha na marcação."
                          if rates_restrictive else
                          "Protege da inflação com taxa real travada na compra; se o ciclo virar, quem travou ganha na marcação."),
            "evidence": f"IPCA 12m {ipca_text} · dívida {debt_text} em 12m",
            f"watch": f"Comparar a taxa real do título com a inflação que o mercado espera embutida nos preços; pressão fiscal cai se a dívida 12m ({debt_text}) inverter de sinal.",
        },
        {
            "asset_class": "Crédito privado",
            "stance": "pede cautela" if credit_pressure else "neutro",
            "rationale": "Spreads precisam compensar juros ao tomador e inadimplência; seleção de emissores permanece central.",
            "evidence": f"Juros ao tomador total {juros_text} · inadimplência {inad_text}",
            f"watch": f"Melhora se a inadimplência ({inad_text}) voltar a <4,0% e os juros ao tomador ({juros_text}) a <25,0% a.a. (limiares da regra).",
        },
        {
            "asset_class": "Bolsa brasileira",
            # Movimento menor que 0,2% no mês é neutro (mesma régua
            # declarada em Dados & Fontes): sinal sozinho não vira
            # cautela nem avanço — magnitude primeiro.
            "stance": "pede cautela" if ibc is not None and ibc < -0.2 else "neutro",
            "rationale": ("O avanço mensal da atividade ajuda a leitura de receitas; juros e crédito ainda exigem seleção setorial." if ibc is not None and ibc > 0.2 else "A atividade aguarda uma referência válida." if ibc is None else "O recuo mensal da atividade pede atenção às receitas e margens. Um mês isolado não caracteriza uma tendência." if ibc < -0.2 else f"Atividade estável, perto de zero no mês (IBC-Br {ibc_text} m/m): movimento assim não muda a leitura de receitas; juros e crédito seguem exigindo seleção setorial."),
            "evidence": f"IBC-Br {ibc_text} m/m · Selic {selic_text}",
            f"watch": f"Ganha força se o IBC-Br ({ibc_text} m/m) seguir ≥0 com a Selic ({selic_text}) em queda rumo ao limiar de 10,00%.",
        },
        {
            "asset_class": "Fundos imobiliários",
            "stance": "pede cautela" if rates_restrictive else "neutro",
            "rationale": ("Juros altos elevam a taxa de desconto; renda, contratos e qualidade dos imóveis exigem atenção." if rates_restrictive else "Renda recorrente, vacância, contratos e endividamento orientam a análise dos fundos."),
            "evidence": f"Selic {selic_text} · juros ao tomador total {juros_text}",
            f"watch": f"Melhora se a Selic ({selic_text}) cair abaixo de 10,00% (distância {_format_br(abs(selic_value - 10) if selic_value is not None else None, 2, ' p.p.')}) sem deterioração da renda dos fundos.",
        },
        {
            "asset_class": "Dólar e exterior",
            "stance": "neutro",
            "rationale": "A diversificação externa reduz a concentração doméstica, mas o câmbio permanece sensível ao diferencial de juros e ao fiscal.",
            "evidence": global_readout["evidence"],
            "watch": global_readout["watch"],
        },
    ]
