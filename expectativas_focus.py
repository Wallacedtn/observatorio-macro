from __future__ import annotations

import re
import unicodedata
from typing import Optional

import pandas as pd


def _normalizar(texto: object) -> str:
    bruto = "" if texto is None else str(texto)
    bruto = unicodedata.normalize("NFKD", bruto)
    return "".join(ch for ch in bruto if not unicodedata.combining(ch)).lower().strip()


def focus_history(
    df: pd.DataFrame,
    indicador: str,
    ano: int,
    detalhe: Optional[str] = None,
) -> pd.DataFrame:
    """Retorna uma observação por boletim para indicador e ano de referência."""

    colunas = ["Data", "Mediana"]
    if df is None or df.empty:
        return pd.DataFrame(columns=colunas)
    requeridas = {"Indicador", "Data", "DataReferencia", "Mediana"}
    if not requeridas.issubset(df.columns):
        return pd.DataFrame(columns=colunas)

    selected_columns = list(requeridas)
    if "IndicadorDetalhe" in df.columns:
        selected_columns.append("IndicadorDetalhe")
    for extra in ("baseCalculo", "tipoCalculo"):
        if extra in df.columns:
            selected_columns.append(extra)
    out = df[selected_columns].copy()
    out["indicador_norm"] = out["Indicador"].map(_normalizar)
    out["ano_ref"] = pd.to_numeric(
        out["DataReferencia"].astype(str).str.slice(0, 4), errors="coerce"
    )
    if "baseCalculo" in out.columns:
        # base do boletim semanal (30 dias); baseCalculo=1 é 5 dias úteis
        base_zero = out[pd.to_numeric(out["baseCalculo"], errors="coerce") == 0]
        if not base_zero.empty:
            out = base_zero
    if "tipoCalculo" in out.columns:
        curto = out[out["tipoCalculo"].astype(str).str.strip() == "C"]
        if not curto.empty:
            out = curto
    alvo = _normalizar(indicador)
    out = out[(out["indicador_norm"] == alvo) & (out["ano_ref"] == int(ano))]
    if detalhe:
        if "IndicadorDetalhe" not in out.columns:
            return pd.DataFrame(columns=colunas)
        out["detalhe_norm"] = out["IndicadorDetalhe"].map(_normalizar)
        out = out[out["detalhe_norm"] == _normalizar(detalhe)]
    out["Data"] = pd.to_datetime(out["Data"], errors="coerce")
    out["Mediana"] = pd.to_numeric(out["Mediana"], errors="coerce")
    out = out.dropna(subset=["Data", "Mediana"]).sort_values("Data", kind="stable")  # CSV antigo sem baseCalculo: 1ª ocorrência do dia é a base 0 (coleta anuais)
    if out.empty:
        return pd.DataFrame(columns=colunas)
    return (
        out.groupby("Data", as_index=False)["Mediana"]
        .first()
        .sort_values("Data")
        .reset_index(drop=True)
    )


def focus_summary(
    df: pd.DataFrame,
    indicador: str,
    ano: int,
    detalhe: Optional[str] = None,
) -> dict:
    """Resume o nível atual e as revisões em uma e quatro semanas."""

    history = focus_history(df, indicador, ano, detalhe)
    vazio = {
        "valor": None,
        "data": None,
        "valor_1s": None,
        "valor_4s": None,
        "delta_1s": None,
        "delta_4s": None,
    }
    if history.empty:
        return vazio

    atual = history.iloc[-1]
    data_atual = pd.Timestamp(atual["Data"])
    valor_atual = float(atual["Mediana"])

    def _valor_ate(dias: int) -> Optional[float]:
        candidatos = history[history["Data"] <= data_atual - pd.Timedelta(days=dias)]
        if candidatos.empty:
            return None
        return float(candidatos.iloc[-1]["Mediana"])

    valor_1s = _valor_ate(7)
    valor_4s = _valor_ate(28)
    return {
        "valor": valor_atual,
        "data": data_atual,
        "valor_1s": valor_1s,
        "valor_4s": valor_4s,
        "delta_1s": valor_atual - valor_1s if valor_1s is not None else None,
        "delta_4s": valor_atual - valor_4s if valor_4s is not None else None,
    }


def _impacto_evento(evento: str, importancia: str) -> str:
    texto = _normalizar(evento)
    importancia_norm = _normalizar(importancia)
    termos_altos = (
        r"copom|fomc|ecb|bce|inflacao|ipca|hicp|cpi|pib|payroll|emprego|"
        r"desemprego|ibc-br|politica monetaria"
    )
    termos_medios = r"producao|varejo|servicos|confianca|comercio|pmi|focus|renda"
    if importancia_norm == "alta" or re.search(termos_altos, texto):
        return "Alto"
    if importancia_norm in {"media", "média"} or re.search(termos_medios, texto):
        return "Médio"
    return "Regular"


def _por_que_importa(evento: str, regiao: str) -> str:
    texto = _normalizar(evento)
    if re.search(r"copom|selic", texto):
        return "Pode alterar a trajetória da Selic, a curva de DI e o prêmio dos ativos domésticos."
    if re.search(r"fomc|ecb|bce|politica monetaria", texto):
        return "Mexe com o custo global de capital, o dólar e o apetite por risco em emergentes."
    if re.search(r"inflacao|ipca|hicp|cpi|ppi", texto):
        return "Testa a desinflação e pode mudar as expectativas de juros e as taxas reais."
    if re.search(r"pib|ibc-br|atividade|producao|varejo|servicos|pmi", texto):
        if _normalizar(regiao) == "china":
            return "Ajuda a antecipar demanda por commodities e o ambiente para exportadores brasileiros."
        return "Atualiza a força da atividade, as projeções de lucro e o espaço para mudanças nos juros."
    if re.search(r"emprego|desemprego|payroll|renda", texto):
        return "Afeta renda, consumo, inflação de serviços e a percepção sobre o ciclo econômico."
    if "focus" in texto:
        return "Mostra se o consenso está revisando inflação, crescimento, câmbio e juros."
    return "—"


def clean_agenda_event(event: object) -> str:
    """Remove prefixos redundantes e padroniza nomes para exibição."""

    cleaned = re.sub(r"^(Brasil|EUA|Europa|China):\s*", "", str(event or ""), flags=re.I).strip()
    cleaned = re.sub(r"^ECB:", "BCE:", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*\(dia 2\)", "", cleaned, flags=re.I)
    return cleaned[:1].upper() + cleaned[1:] if cleaned else ""


def format_agenda_date(start: object, end: object, *, compact: bool = True) -> str:
    """Formata uma data ou janela de evento com meses em português."""

    start_date = pd.to_datetime(start, errors="coerce")
    end_date = pd.to_datetime(end, errors="coerce")
    if pd.isna(start_date):
        return "—"
    if pd.isna(end_date):
        end_date = start_date
    months = {
        1: "JAN", 2: "FEV", 3: "MAR", 4: "ABR", 5: "MAI", 6: "JUN",
        7: "JUL", 8: "AGO", 9: "SET", 10: "OUT", 11: "NOV", 12: "DEZ",
    }
    start_date = pd.Timestamp(start_date)
    end_date = pd.Timestamp(end_date)
    if end_date > start_date:
        if end_date.month == start_date.month:
            return f"{start_date.day:02d}–{end_date.day:02d} {months[start_date.month]}"
        return f"{start_date.day:02d} {months[start_date.month]}–{end_date.day:02d} {months[end_date.month]}"
    if compact:
        return f"{start_date.day:02d} {months[start_date.month]}"
    return f"{start_date.day:02d}/{start_date.month:02d}/{start_date.year}"


def prepare_agenda_events(
    df: pd.DataFrame,
    *,
    today: pd.Timestamp,
    days: int = 30,
) -> pd.DataFrame:
    """Filtra eventos futuros, converte horários para Brasília e consolida reuniões."""

    colunas = [
        "data_inicio", "data_fim", "regiao", "evento", "hora_local",
        "fonte", "url", "impacto", "por_que_importa",
    ]
    if df is None or df.empty or not {"data", "evento"}.issubset(df.columns):
        return pd.DataFrame(columns=colunas)

    out = df.copy()
    now = pd.Timestamp(today)
    if now.tzinfo is not None:
        now = now.tz_convert("America/Sao_Paulo").tz_localize(None)
    out["data"] = pd.to_datetime(out["data"], errors="coerce").dt.normalize()
    inicio = now.normalize()
    fim = inicio + pd.Timedelta(days=days)
    out = out[out["data"].between(inicio, fim)].dropna(subset=["data", "evento"])
    if out.empty:
        return pd.DataFrame(columns=colunas)

    for coluna in ["regiao", "hora_local", "timezone", "fonte", "url", "importancia"]:
        if coluna not in out.columns:
            out[coluna] = ""
        out[coluna] = out[coluna].fillna("").astype(str)

    def _to_brasilia(row: pd.Series) -> tuple[pd.Timestamp, str, pd.Timestamp | None]:
        official_date = pd.Timestamp(row["data"]).normalize()
        time_text = str(row.get("hora_local") or "").strip()
        if not time_text or time_text in {"00:00", "0:00"}:
            return official_date, "", None
        match = re.fullmatch(r"(\d{1,2}):(\d{2})", time_text)
        if not match:
            return official_date, time_text, None
        hour, minute = int(match.group(1)), int(match.group(2))
        naive = official_date + pd.Timedelta(hours=hour, minutes=minute)
        source_timezone = str(row.get("timezone") or "America/Sao_Paulo").strip()
        try:
            brasilia = naive.tz_localize(source_timezone).tz_convert("America/Sao_Paulo").tz_localize(None)
        except Exception:
            brasilia = naive
        return brasilia.normalize(), brasilia.strftime("%H:%M"), brasilia

    converted = out.apply(_to_brasilia, axis=1)
    out["_data_exibicao"] = [item[0] for item in converted]
    out["_hora_exibicao"] = [item[1] for item in converted]
    out["_data_hora_brasilia"] = [item[2] for item in converted]
    timed = out["_data_hora_brasilia"].notna()
    out = out[~timed | (out["_data_hora_brasilia"] >= now)].copy()
    if out.empty:
        return pd.DataFrame(columns=colunas)
    out["evento"] = out["evento"].fillna("").astype(str).str.strip()
    out = out.drop_duplicates(subset=["data", "evento", "regiao"]).sort_values(
        ["data", "regiao", "evento"]
    )

    regioes = {"BR": "Brasil", "US": "EUA", "EU": "Europa", "CN": "China"}
    out["regiao_nome"] = out["regiao"].map(regioes).fillna(out["regiao"])
    out["evento_key"] = out["evento"].map(_normalizar)

    grupos: list[dict] = []
    for (_evento_key, _regiao), eventos_iguais in out.groupby(
        ["evento_key", "regiao_nome"], sort=False
    ):
        atual: Optional[dict] = None
        for _, row in eventos_iguais.sort_values("data").iterrows():
            if atual is not None and row["data"] <= atual["_data_oficial_fim"] + pd.Timedelta(days=1):
                atual["_data_oficial_fim"] = row["data"]
                atual["data_fim"] = row["_data_exibicao"]
                if not atual["hora_local"] and row["_hora_exibicao"]:
                    atual["hora_local"] = row["_hora_exibicao"]
                continue
            impacto = _impacto_evento(row["evento"], row["importancia"])
            atual = {
                "data_inicio": row["_data_exibicao"],
                "data_fim": row["_data_exibicao"],
                "_data_oficial_fim": row["data"],
                "regiao": row["regiao_nome"],
                "evento": row["evento"],
                "evento_key": row["evento_key"],
                "hora_local": row["_hora_exibicao"],
                "fonte": row["fonte"],
                "url": row["url"],
                "impacto": impacto,
                "por_que_importa": _por_que_importa(row["evento"], row["regiao_nome"]),
            }
            grupos.append(atual)

    result = pd.DataFrame(grupos).drop(columns=["evento_key", "_data_oficial_fim"])
    prioridade = {"Alto": 0, "Médio": 1, "Regular": 2}
    result["_prioridade"] = result["impacto"].map(prioridade).fillna(3)
    return result.sort_values(["data_inicio", "_prioridade", "evento"]).drop(
        columns=["_prioridade"]
    ).reset_index(drop=True)
