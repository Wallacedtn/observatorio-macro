from __future__ import annotations

from typing import Any

import pandas as pd
from data_freshness import (audit_freshness, freshness_state,
                            mercado_da_fonte, SOURCE_CADENCES)


_SOURCE_PROFILES: dict[str, dict[str, str]] = {
    "Selic": {"institution": "Banco Central do Brasil", "cadence": "A cada decisão do Copom", "purpose": "Taxa básica e ponto de partida para o custo do dinheiro.", "used_in": "Hoje · Respostas · O que vender hoje"},
    "CDI": {"institution": "B3", "cadence": "Diária, em dias úteis", "purpose": "Referência da renda fixa pós-fixada e do custo interbancário.", "used_in": "Hoje · Respostas · O que vender hoje"},
    "PTAX": {"institution": "Banco Central do Brasil", "cadence": "Diária, em dias úteis", "purpose": "Referência oficial do câmbio e das condições externas.", "used_in": "Hoje · O que vender hoje"},
    "Ibovespa": {"institution": "B3 via Yahoo Finance (^BVSP); reserva IpeaData", "cadence": "Diária, em dias úteis", "purpose": "Termômetro agregado do mercado acionário brasileiro.", "used_in": "Hoje · O que vender hoje"},
    "Curvas ANBIMA": {"institution": "ANBIMA", "cadence": "Diária, em dias úteis", "purpose": "Estrutura a termo usada na leitura de juros reais e nominais.", "used_in": "Hoje · Respostas · O que vender hoje"},
    "Diferencial de juros BR–EUA": {"institution": "ANBIMA / Yahoo Finance (^TNX)", "cadence": "Diária, em dias úteis", "purpose": "Compara as curvas nominais soberanas de 10 anos na mesma data; não equivale a EMBI+ ou CDS.", "used_in": "Hoje"},
    "Tesouro Direto": {"institution": "Tesouro Nacional", "cadence": "Diária, em dias úteis", "purpose": "Taxas e preços dos títulos públicos disponíveis ao investidor.", "used_in": "O que vender hoje"},
    "Mercados globais": {"institution": "Yahoo Finance / FRED", "cadence": "Diária, em dias úteis", "purpose": "Juros americanos, volatilidade, commodities e ativos globais.", "used_in": "Hoje · O que vender hoje"},
    "Focus": {"institution": "Banco Central do Brasil", "cadence": "Semanal", "purpose": "Expectativas do mercado para inflação, juros, câmbio e atividade.", "used_in": "Hoje · Respostas · O que vender hoje"},
    "IPCA": {"institution": "IBGE", "cadence": "Mensal", "purpose": "Inflação oficial e principal referência do poder de compra.", "used_in": "Hoje · Respostas · O que vender hoje"},
    "IPCA por grupo": {"institution": "IBGE (SIDRA tabela 7060)", "cadence": "Mensal", "purpose": "Contribuição de cada grupo ao IPCA do mês (variação × peso): o que puxou e o que segurou a inflação.", "used_in": "Respostas"},
    "IBC-Br": {"institution": "Banco Central do Brasil", "cadence": "Mensal", "purpose": "Sinal antecedente da direção da atividade econômica.", "used_in": "Hoje · Respostas"},
    "PIB trimestral": {"institution": "IBGE", "cadence": "Trimestral", "purpose": "Medida ampla da produção e do ritmo da economia.", "used_in": "Respostas"},
    "Indústria": {"institution": "IBGE", "cadence": "Mensal", "purpose": "Produção industrial e sensibilidade ao ciclo econômico.", "used_in": "Respostas (detalhe)"},
    "Serviços": {"institution": "IBGE", "cadence": "Mensal", "purpose": "Ritmo do setor com maior peso na economia brasileira.", "used_in": "Respostas (detalhe)"},
    "Varejo": {"institution": "IBGE", "cadence": "Mensal", "purpose": "Força do consumo e transmissão de renda e crédito.", "used_in": "Respostas (detalhe)"},
    "Crédito BCB": {"institution": "Banco Central do Brasil", "cadence": "Mensal", "purpose": "Custo, volume e qualidade do crédito para famílias e empresas.", "used_in": "Hoje · Respostas · O que vender hoje"},
    "Emprego formal": {"institution": "Ministério do Trabalho / Caged", "cadence": "Mensal", "purpose": "Criação líquida de vínculos formais e força da renda.", "used_in": "Respostas"},
    "Desemprego": {"institution": "IBGE / PNAD Contínua", "cadence": "Mensal", "purpose": "Ociosidade do trabalho, renda e pressão sobre serviços.", "used_in": "Hoje · Respostas"},
    "Confiança FGV": {"institution": "FGV IBRE", "cadence": "Mensal", "purpose": "Percepção de consumidores e empresas sobre o ciclo.", "used_in": "Respostas"},
    "Notícias": {"institution": "Fontes oficiais e imprensa pública", "cadence": "Contínua", "purpose": "Fatos recentes com relevância macroeconômica verificável.", "used_in": "Hoje"},
    "Agenda macro": {"institution": "Calendários oficiais", "cadence": "Diária, com horizonte de 30 dias", "purpose": "Eventos capazes de alterar expectativas e preços de ativos.", "used_in": "Hoje"},
    "Núcleos e difusão IPCA": {"institution": "Banco Central do Brasil (SGS)", "cadence": "Mensal", "purpose": "Inflação subjacente (EX0/EX3/MS/DP/P55) e difusão: qualidade do IPCA para a leitura do Copom.", "used_in": "Respostas"},
    "Dívida Pública Federal (estoque)": {"institution": "Tesouro Nacional (Tesouro Transparente)", "cadence": "Mensal", "purpose": "Estoque nominal da DPF em mercado (interna + externa, sem carteira do BC): cenário base das projeções de dívida.", "used_in": "Hoje · Respostas"},
    "Setor externo BCB": {"institution": "Banco Central do Brasil (SGS)", "cadence": "Mensal", "purpose": "Transações correntes, investimento direto e reservas: financiamento externo do país.", "used_in": "Respostas"},
    "Minério de ferro (futuro CME)": {"institution": "Futuro CME 62% Fe via Yahoo Finance", "cadence": "Diária, em dias úteis", "purpose": "Canal China→Brasil: Vale, balança comercial e câmbio.", "used_in": "Hoje"},
    "DXY (dólar global)": {"institution": "Índice ICE do dólar via Yahoo Finance", "cadence": "Diária, em dias úteis", "purpose": "Dólar contra as moedas fortes: pressão global sobre o real. Coletado e auditado; sem card próprio nesta edição.", "used_in": "Dados (auditoria)"},
    "DI futuro janeiro (B3)": {"institution": "B3", "cadence": "Diária, em dias úteis", "purpose": "Juro futuro curto negociado: expectativa de Selic no pregão.", "used_in": "Hoje"},
    "IFIX": {"institution": "B3 via Yahoo Finance", "cadence": "Diária, em dias úteis", "purpose": "Índice de fundos imobiliários: cota contra o carrego da Selic.", "used_in": "Hoje"},
}

_GROUPS = (
    ("Mercados e juros", {"Selic", "CDI", "PTAX", "Ibovespa", "Curvas ANBIMA", "Diferencial de juros BR–EUA", "Tesouro Direto", "Mercados globais", "Minério de ferro (futuro CME)", "DXY (dólar global)", "DI futuro janeiro (B3)", "IFIX"}),
    ("Economia brasileira", {"Focus", "IPCA", "IPCA por grupo", "IBC-Br", "PIB trimestral", "Indústria", "Serviços", "Varejo", "Crédito BCB", "Emprego formal", "Desemprego", "Confiança FGV", "Núcleos e difusão IPCA", "Setor externo BCB", "Dívida Pública Federal (estoque)"}),
    ("Conteúdo e calendário", {"Notícias", "Agenda macro"}),
)

_DEFAULT_PROFILE = {
    "institution": "Fonte registrada pelo Observatório",
    "cadence": "Conforme publicação oficial",
    "purpose": "Base auxiliar da leitura econômica.",
    "used_in": "Painel",
}


def _date_label(value: Any, *, include_time: bool = False) -> str:
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return "não informada"
    pattern = "%d/%m/%Y às %H:%M" if include_time else "%d/%m/%Y"
    return pd.Timestamp(parsed).strftime(pattern)


def _state_label(state: str) -> str:
    return {
        "ok": "Dentro da cadência",
        "atencao": "Fora da leitura",
        "erro": "Erro bloqueante",
    }.get(state, "Em verificação")


def build_data_trust_report(payload: dict[str, Any] | None, *, now=None) -> dict[str, Any]:
    """Transforma o relatório técnico de auditoria em uma camada pública de confiança."""

    payload = payload if isinstance(payload, dict) else {}
    audit_current, audit_message = audit_freshness(payload.get("gerado_em"), now=now)
    raw_sources = payload.get("fontes") or []
    if not isinstance(raw_sources, list):
        raw_sources = []
    items: list[dict[str, Any]] = []
    for raw in raw_sources:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("nome") or "Fonte sem nome").strip()
        state = str(raw.get("estado") or "atencao").strip().casefold()
        profile = _SOURCE_PROFILES.get(name, _DEFAULT_PROFILE)
        reference = raw.get("referencia") or raw.get("auditada_em")
        message = str(raw.get("mensagem") or "Situação não detalhada.")
        cadence = SOURCE_CADENCES.get(name)
        freshness, freshness_message = freshness_state(reference, cadence, now=now, mercado=mercado_da_fonte(name)) if cadence else ("indisponivel", "Ritmo de divulgação não declarado")
        if state not in {"ok", "atencao", "erro"}:
            state = "atencao"
            message = "Estado de auditoria desconhecido"
        if state != "erro" and not audit_current:
            state, message = "atencao", audit_message
        elif state == "ok" and freshness in {"atencao", "defasado", "indisponivel"}:
            # Atenção de frescor rebaixa: base ok no papel mas fora da
            # janela esperada não sustenta leitura como se estivesse
            # em dia.
            state, message = "atencao", freshness_message
        action = (
            "Atualizar as bases e renovar a auditoria." if not audit_current else
            "Volta automaticamente após uma referência válida."
            if state == "atencao"
            else "Precisa ser corrigida antes da publicação."
            if state == "erro"
            else "Pode sustentar as leituras publicadas."
        )
        items.append(
            {
                "name": name,
                "state": state,
                "state_label": _state_label(state),
                "reference": _date_label(reference),
                "message": message,
                "institution": profile["institution"],
                "cadence": profile["cadence"],
                "purpose": profile["purpose"],
                "used_in": profile["used_in"],
                "action": action,
            }
        )

    counts = {state: sum(item["state"] == state for item in items) for state in ("ok", "atencao", "erro")}
    total = len(items)
    coverage = round((counts["ok"] / total) * 100) if total else 0
    if total == 0:
        audit_current, audit_message = False, "Auditoria sem bases verificadas"
        tone = "neutral"
        title = "A auditoria ainda não possui bases registradas"
        summary = "Nenhuma leitura deve ser sustentada até a próxima verificação válida."
    elif not audit_current:
        tone = "warning"
        title = "Leituras suspensas: auditoria precisa de atualização"
        summary = audit_message + ". A aprovação anterior não confirma a situação atual das bases."
    elif counts["erro"]:
        tone = "negative"
        title = "A publicação exige correção antes de novas conclusões"
        summary = "Há falhas bloqueantes; as leituras afetadas devem permanecer suspensas."
    elif counts["atencao"]:
        tone = "warning"
        title = f"Leitura protegida: {counts['ok']} de {total} bases estão aptas"
        summary = "As fontes fora da cadência ficam visíveis para auditoria, mas não entram no cenário nem nos painéis."
    else:
        tone = "positive"
        title = "Todas as bases monitoradas estão dentro da cadência"
        summary = "O conjunto auditado pode sustentar as leituras publicadas neste momento."

    grouped: list[dict[str, Any]] = []
    assigned: set[str] = set()
    for group_name, members in _GROUPS:
        group_items = [item for item in items if item["name"] in members]
        assigned.update(item["name"] for item in group_items)
        if group_items:
            grouped.append({"name": group_name, "items": group_items})
    remaining = [item for item in items if item["name"] not in assigned]
    if remaining:
        grouped.append({"name": "Outras fontes", "items": remaining})

    return {
        "audit_current": audit_current and total > 0,
        "audit_message": audit_message,
        "tone": tone,
        "title": title,
        "summary": summary,
        "generated": _date_label(payload.get("gerado_em"), include_time=True),
        "total": total,
        "coverage": coverage,
        "ok_count": counts["ok"],
        "attention_count": counts["atencao"],
        "error_count": counts["erro"],
        "attention_items": [item for item in items if item["state"] != "ok"],
        "groups": grouped,
        "items": items,
    }

def build_compact_quality_summary(payload: dict[str, Any] | None, *, now=None) -> dict[str, Any]:
    """Resume a mesma auditoria usada pela Central de Confiança."""

    report = build_data_trust_report(payload, now=now)
    total = int(report["total"])
    ok_count = int(report["ok_count"])
    attention_count = int(report["attention_count"])
    error_count = int(report["error_count"])

    if total == 0:
        return {
            "tone": "attention",
            "label": "Auditoria consolidada aguardando atualização",
            "detail": "nenhuma base auditada",
        }

    if not report["audit_current"]:
        return {"tone": "attention", "label": "Leituras suspensas: auditoria precisa de atualização", "detail": report["audit_message"]}

    if error_count:
        return {
            "tone": "attention",
            "label": "Há erros bloqueantes na auditoria",
            "detail": f"{ok_count} aptas · {error_count} com erro",
        }

    if attention_count:
        suffix = "suspensa" if attention_count == 1 else "suspensas"
        return {
            "tone": "attention",
            "label": "Leitura protegida contra fontes defasadas",
            "detail": f"{ok_count} aptas · {attention_count} {suffix}",
        }

    return {
        "tone": "ok",
        "label": "Todas as bases auditadas estão aptas",
        "detail": f"{ok_count} de {total} bases aptas",
    }
