from __future__ import annotations

from typing import Any

import pandas as pd


_SOURCE_PROFILES: dict[str, dict[str, str]] = {
    "Selic": {"institution": "Banco Central do Brasil", "cadence": "A cada decisão do Copom", "purpose": "Taxa básica e ponto de partida para o custo do dinheiro.", "used_in": "Hoje · Brasil · Investimentos"},
    "CDI": {"institution": "B3", "cadence": "Diária, em dias úteis", "purpose": "Referência da renda fixa pós-fixada e do custo interbancário.", "used_in": "Hoje · Investimentos"},
    "PTAX": {"institution": "Banco Central do Brasil", "cadence": "Diária, em dias úteis", "purpose": "Referência oficial do câmbio e das condições externas.", "used_in": "Brasil · Investimentos"},
    "Ibovespa": {"institution": "B3 / IpeaData", "cadence": "Diária, em dias úteis", "purpose": "Termômetro agregado do mercado acionário brasileiro.", "used_in": "Hoje · Investimentos"},
    "Curvas ANBIMA": {"institution": "ANBIMA", "cadence": "Diária, em dias úteis", "purpose": "Estrutura a termo usada na leitura de juros reais e nominais.", "used_in": "Brasil · Investimentos"},
    "Diferencial de juros BR–EUA": {"institution": "ANBIMA / Federal Reserve (FRED)", "cadence": "Diária, em dias úteis", "purpose": "Compara as curvas nominais soberanas de 10 anos na mesma data; não equivale a EMBI+ ou CDS.", "used_in": "Brasil · Investimentos"},
    "Tesouro Direto": {"institution": "Tesouro Nacional", "cadence": "Diária, em dias úteis", "purpose": "Taxas e preços dos títulos públicos disponíveis ao investidor.", "used_in": "Investimentos"},
    "Mercados globais": {"institution": "FRED / Stooq", "cadence": "Diária, em dias úteis", "purpose": "Juros americanos, volatilidade, commodities e ativos globais.", "used_in": "Hoje · Investimentos"},
    "Focus": {"institution": "Banco Central do Brasil", "cadence": "Semanal", "purpose": "Expectativas do mercado para inflação, juros, câmbio e atividade.", "used_in": "Brasil · Radar"},
    "IPCA": {"institution": "IBGE", "cadence": "Mensal", "purpose": "Inflação oficial e principal referência do poder de compra.", "used_in": "Hoje · Brasil · Investimentos"},
    "IBC-Br": {"institution": "Banco Central do Brasil", "cadence": "Mensal", "purpose": "Sinal antecedente da direção da atividade econômica.", "used_in": "Hoje · Brasil"},
    "PIB trimestral": {"institution": "IBGE", "cadence": "Trimestral", "purpose": "Medida ampla da produção e do ritmo da economia.", "used_in": "Brasil"},
    "Indústria": {"institution": "IBGE", "cadence": "Mensal", "purpose": "Produção industrial e sensibilidade ao ciclo econômico.", "used_in": "Brasil"},
    "Serviços": {"institution": "IBGE", "cadence": "Mensal", "purpose": "Ritmo do setor com maior peso na economia brasileira.", "used_in": "Brasil"},
    "Varejo": {"institution": "IBGE", "cadence": "Mensal", "purpose": "Força do consumo e transmissão de renda e crédito.", "used_in": "Brasil"},
    "Crédito BCB": {"institution": "Banco Central do Brasil", "cadence": "Mensal", "purpose": "Custo, volume e qualidade do crédito para famílias e empresas.", "used_in": "Hoje · Brasil · Investimentos"},
    "Emprego formal": {"institution": "Ministério do Trabalho / Caged", "cadence": "Mensal", "purpose": "Criação líquida de vínculos formais e força da renda.", "used_in": "Brasil"},
    "Desemprego": {"institution": "IBGE / PNAD Contínua", "cadence": "Mensal", "purpose": "Ociosidade do trabalho, renda e pressão sobre serviços.", "used_in": "Hoje · Brasil"},
    "Confiança FGV": {"institution": "FGV IBRE", "cadence": "Mensal", "purpose": "Percepção de consumidores e empresas sobre o ciclo.", "used_in": "Brasil"},
    "Notícias": {"institution": "Fontes oficiais e imprensa pública", "cadence": "Contínua", "purpose": "Fatos recentes com relevância macroeconômica verificável.", "used_in": "Conteúdo"},
    "Agenda macro": {"institution": "Calendários oficiais", "cadence": "Diária, com horizonte de 30 dias", "purpose": "Eventos capazes de alterar expectativas e preços de ativos.", "used_in": "Hoje · Radar"},
}

_GROUPS = (
    ("Mercados e juros", {"Selic", "CDI", "PTAX", "Ibovespa", "Curvas ANBIMA", "Diferencial de juros BR–EUA", "Tesouro Direto", "Mercados globais"}),
    ("Economia brasileira", {"Focus", "IPCA", "IBC-Br", "PIB trimestral", "Indústria", "Serviços", "Varejo", "Crédito BCB", "Emprego formal", "Desemprego", "Confiança FGV"}),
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


def build_data_trust_report(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Transforma o relatório técnico de auditoria em uma camada pública de confiança."""

    payload = payload or {}
    raw_sources = list(payload.get("fontes") or [])
    items: list[dict[str, Any]] = []
    for raw in raw_sources:
        name = str(raw.get("nome") or "Fonte sem nome").strip()
        state = str(raw.get("estado") or "atencao").strip().casefold()
        profile = _SOURCE_PROFILES.get(name, _DEFAULT_PROFILE)
        reference = raw.get("referencia") or raw.get("auditada_em")
        action = (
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
                "message": str(raw.get("mensagem") or "Situação não detalhada."),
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
        tone = "neutral"
        title = "A auditoria ainda não possui bases registradas"
        summary = "Nenhuma leitura deve ser sustentada até a próxima verificação válida."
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

def build_compact_quality_summary(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Resume a mesma auditoria usada pela Central de Confiança."""

    report = build_data_trust_report(payload)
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
