"""Regras compartilhadas de recência; não consultam rede nem alteram bases."""
from __future__ import annotations

import re
from copy import deepcopy
import pandas as pd

LOCAL_TZ = "America/Sao_Paulo"
AUDIT_MAX_AGE_HOURS = 120


def local_now(value=None):
    parsed = pd.Timestamp.now(tz=LOCAL_TZ) if value is None else pd.Timestamp(value)
    return parsed.tz_localize(LOCAL_TZ) if parsed.tzinfo is None else parsed.tz_convert(LOCAL_TZ)


def audit_freshness(generated, *, now=None):
    try:
        if generated is None:
            raise ValueError("data ausente")
        stamp = local_now(generated)
        if pd.isna(stamp):
            raise ValueError("data inválida")
        hours = (local_now(now) - stamp).total_seconds() / 3600
    except (ValueError, TypeError, OverflowError):
        return False, "Auditoria ausente ou com data inválida"
    if hours < -3:
        return False, "Data da auditoria está no futuro"
    if hours > AUDIT_MAX_AGE_HOURS:
        return False, f"Auditoria vencida: última verificação há {int(hours // 24)} dias"
    return True, "Auditoria dentro do prazo de cinco dias"


def parse_reference_date(value):
    if value is None:
        return None
    try:
        text = str(value).strip()
        if re.fullmatch(r"\d{2}/\d{4}", text):
            parsed = pd.to_datetime(text, format="%m/%Y", errors="coerce")
        elif re.match(r"^\d{4}-\d{2}-\d{2}", text):
            parsed = pd.to_datetime(value, errors="coerce")
        else:
            parsed = pd.to_datetime(value, errors="coerce", dayfirst=True)
        if pd.isna(parsed):
            return None
        parsed = pd.Timestamp(parsed)
        if parsed.tzinfo is not None:
            parsed = parsed.tz_convert(LOCAL_TZ).tz_localize(None)
        return parsed.normalize()
    except (ValueError, TypeError, OverflowError):
        return None


# Mercado de pregão por fonte diária: feriado confirmado não é atraso.
# Sem mercado (notícia, por exemplo) a conta segue seg–sex.
SOURCE_MERCADOS = {
    **dict.fromkeys(("Selic", "CDI", "PTAX", "Ibovespa", "Tesouro Direto",
                     "DI futuro janeiro (B3)", "IFIX", "Agenda macro"),
                    "BR_B3"),
    "Curvas ANBIMA": "BR_ANBIMA",
    **dict.fromkeys(("Diferencial de juros BR–EUA", "Mercados globais",
                     "Minério de ferro (futuro CME)",
                     "DXY (dólar global)"), "US_NYSE"),
}


def mercado_da_fonte(nome: str):
    return SOURCE_MERCADOS.get(nome)


def freshness_state(reference, cadence: str, *, now=None,
                    mercado: str | None = None) -> tuple[str, str]:
    """Avalia frescor respeitando a frequência natural de cada indicador."""
    ref = parse_reference_date(reference)
    if ref is None:
        return "indisponivel", "Sem referência"

    today = local_now(now).normalize().tz_localize(None)
    days = int((today - ref).days)
    if days < -2:
        return "indisponivel", "Referência no futuro"
    days = max(0, days)

    if cadence == "mensal":
        months = max(0, (today.year - ref.year) * 12 + today.month - ref.month)
        if months <= 2:
            return "atualizado", "Dentro da cadência"
        if months <= 3:
            return "atencao", "Acompanhar próxima divulgação"
        return "defasado", "Fonte defasada"
    if cadence == "mensal_lenta":
        months = max(0, (today.year - ref.year) * 12 + today.month - ref.month)
        if months <= 2 or (months == 3 and today.day <= 20):
            return "atualizado", "Última divulgação oficial"
        if months == 3:
            return "atencao", "Nova divulgação esperada"
        return "defasado", "Fonte defasada"
    if cadence == "trimestral":
        months = max(0, (today.year - ref.year) * 12 + today.month - ref.month)
        if months <= 4:
            return "atualizado", "Último trimestre oficial"
        if months <= 5:
            return "atencao", "Nova divulgação esperada"
        return "defasado", "Fonte trimestral defasada"
    if cadence == "semanal":
        if days <= 10:
            return "atualizado", "Atualizado"
        if days <= 17:
            return "atencao", "Atualização esperada"
        return "defasado", "Fonte defasada"

    # Cadência diária é de pregão: fim de semana não é atraso.
    # Referência de sexta lida na terça são 2 dias úteis, não 4
    # corridos — contar corrido derrubava Ibovespa/CDI toda terça.
    uteis = None
    if mercado:
        # Pregão de verdade: 23/12 lido em 28/12 é 1 pregão (24/25 sem
        # sessão na B3), não 3 dias úteis. Sem cobertura confirmada,
        # cai pra seg–sex declarado, nunca pra feriado inventado.
        try:
            import feriados_mercado
            uteis = feriados_mercado.dias_pregao_entre(
                ref.date(), today.date(), mercado)
        except Exception:
            uteis = None
    if uteis is None:
        uteis = sum(1 for i in range(1, days + 1)
                    if (ref + pd.Timedelta(days=i)).weekday() < 5)
    if uteis <= 2:
        return "atualizado", "Dado recente"
    if uteis <= 5:
        return "atencao", "Atenção ao fechamento"
    return "defasado", "Fonte defasada"



SOURCE_CADENCES = {
    **dict.fromkeys(("Selic", "CDI", "PTAX", "Ibovespa", "Curvas ANBIMA", "Diferencial de juros BR–EUA", "Tesouro Direto", "Mercados globais", "Notícias", "Agenda macro",
                     # Bases de 23/12 (dados_faltantes_coletores): sem
                     # cadência cadastrada, caíam em "indisponivel" e
                     # ficavam em atenção mesmo com dado de hoje.
                     "Minério de ferro (futuro CME)", "DXY (dólar global)",
                     "DI futuro janeiro (B3)", "IFIX"), "diaria"),
    **dict.fromkeys(("IPCA", "IPCA por grupo", "IBC-Br", "Indústria", "Serviços", "Varejo", "Crédito BCB", "Emprego formal", "Confiança FGV", "Núcleos e difusão IPCA", "Setor externo BCB"), "mensal"),
    "Focus": "semanal", "Desemprego": "mensal_lenta", "PIB trimestral": "trimestral",
    # DPF: estoque do mês M sai no fim de M+1 (RMD/PAF) — cadência
    # mensal lenta, não diária; sem cadastro ela caía em
    # "indisponivel" e rebaixava sempre.
    "Dívida Pública Federal (estoque)": "mensal_lenta",
}


def filter_overview(data, *, now=None):
    """Retira valores vencidos antes de construir qualquer conclusão editorial."""
    result = deepcopy(data)
    for key, cadence in {"selic": "diaria", "ipca": "mensal", "ibc": "mensal", "pib": "trimestral", "pnad": "mensal_lenta", "divida": "mensal"}.items():
        item = result.get(key) or {}
        ref = item.get("data") if item.get("data") is not None else item.get("referencia")
        if freshness_state(ref, cadence, now=now, mercado="BR_B3" if cadence == "diaria" else None)[0] in {"defasado", "indisponivel"}:
            result[key] = {}
    for group in ("atividade", "credito"):
        result[group] = {
            key: item for key, item in (result.get(group) or {}).items()
            if freshness_state(item.get("data") if item.get("data") is not None else item.get("referencia"), "mensal_lenta" if key == "comprometimento_renda" else "mensal", now=now)[0] not in {"defasado", "indisponivel"}
        }
    world = result.get("world") or {}
    for value, ref in (("vix_nivel", "vix_data_ref"), ("ust_10y", "ust_10y_data_ref"), ("ouro_usd", "ouro_data_ref"), ("wti_usd", "wti_data_ref"), ("sp500_nivel", "sp500_data_ref")):
        if freshness_state(world.get(ref), "diaria", now=now, mercado="US_NYSE")[0] in {"defasado", "indisponivel"}:
            world.pop(value, None)
    result["world"] = world
    return result


def missing_overview_inputs(data):
    required = (("selic", "valor", "Selic"), ("ipca", "acum_12m", "IPCA"), ("ibc", "mm_pct", "IBC-Br"), ("divida", "d12_pp", "Dívida bruta"), ("pnad", "nivel", "Desemprego"))
    missing = [label for section, field, label in required if pd.isna((data.get(section) or {}).get(field))]
    for key, label in (("juros_total", "Juros do crédito"), ("inadimplencia_total", "Inadimplência")):
        if pd.isna((data.get("credito", {}).get(key) or {}).get("valor")):
            missing.append(label)
    return missing
