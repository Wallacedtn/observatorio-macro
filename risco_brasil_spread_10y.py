"""Diferencial nominal de juros de 10 anos entre Brasil e Estados Unidos.

O indicador e derivado exclusivamente de bases ja atualizadas pelo projeto:

* curva prefixada zero-cupom da ANBIMA para o Brasil;
* Treasury de 10 anos (^TNX/Yahoo Finance; antes DGS10/FRED) consolidado
  em mercados_globais.csv.

Ele nao e uma medida de risco-pais como EMBI+ ou CDS.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from escrita_atomica import salvar_csv_atomico


BASE_DIR = Path(__file__).resolve().parent
CURVAS_ANBIMA_FULL = (
    BASE_DIR / "data" / "curvas_tesouro" / "curvas_anbima" / "curvas_anbima_full.csv"
)
MERCADOS_GLOBAIS = BASE_DIR / "data" / "mundo" / "mercados_globais.csv"
CSV_SPREAD = BASE_DIR / "data" / "curto_prazo" / "risco_brasil_spread_10y.csv"

DI_DIAS_ANO = 252
TARGET_ANOS = 10.0
TARGET_DU = int(DI_DIAS_ANO * TARGET_ANOS)
# Tolerância do vértice: a grade ANBIMA anda de 126 em 126 DU e o último
# vértice usual é 2.394 DU (9,5a). Aceitar até um passo (0,5a) é o "~10a"
# declarado; além disso a data fica fora — vértice de 8a/9a vendido como
# 10a seria número inventado, não aproximação.
TOLERANCIA_VERTICE_DU = 126
TZ = ZoneInfo("America/Sao_Paulo")


def carregar_serie_10y_brasil_historica(
    caminho: Path | str = CURVAS_ANBIMA_FULL,
) -> pd.DataFrame:
    """Extrai, por data, o vertice prefixado mais proximo de dez anos."""

    path = Path(caminho)
    if not path.exists():
        raise FileNotFoundError(f"[10Y BR] Arquivo nao encontrado: {path}")

    frame = pd.read_csv(path)
    required = {"data_curva", "PRAZO_DU", "TAXA_PREF"}
    if not required.issubset(frame.columns):
        missing = ", ".join(sorted(required.difference(frame.columns)))
        raise ValueError(f"[10Y BR] Colunas ausentes: {missing}")

    frame["data_curva"] = pd.to_datetime(frame["data_curva"], errors="coerce")
    frame["PRAZO_DU"] = pd.to_numeric(frame["PRAZO_DU"], errors="coerce")
    frame["TAXA_PREF"] = pd.to_numeric(frame["TAXA_PREF"], errors="coerce")
    frame = frame.dropna(subset=["data_curva", "PRAZO_DU", "TAXA_PREF"]).copy()
    if frame.empty:
        return pd.DataFrame(columns=["data", "br_10y"])

    frame["dist"] = (frame["PRAZO_DU"] - TARGET_DU).abs()
    # Sem vértice dentro da tolerância, a data não entra (ausência, não
    # o vértice distante renomeado para 10 anos).
    frame = frame[frame["dist"] <= TOLERANCIA_VERTICE_DU]
    if frame.empty:
        return pd.DataFrame(columns=["data", "br_10y"])
    idx_min = frame.groupby("data_curva")["dist"].idxmin()
    result = frame.loc[idx_min, ["data_curva", "TAXA_PREF"]].copy()
    result.rename(columns={"data_curva": "data", "TAXA_PREF": "br_10y"}, inplace=True)
    result["data"] = pd.to_datetime(result["data"], errors="coerce").dt.normalize()
    return result.dropna().sort_values("data").reset_index(drop=True)


def carregar_serie_10y_eua_historica(
    caminho: Path | str = MERCADOS_GLOBAIS,
) -> pd.DataFrame:
    """Le o Treasury 10 anos ja consolidado pelo pipeline de mercados globais.

    A data da observacao e ``ust_10y_data_ref``, nunca a coluna ``data``
    do snapshot: ``data`` e o dia da coleta e a linha de snapshot repete
    o ultimo fechamento conhecido (ex.: coleta de domingo carregando o
    fechamento de sexta). Parear pela coleta casava a curva ANBIMA de um
    dia com o Treasury de outro e datava o spread no dia errado. Linha
    sem ``data_ref`` nao tem data comprovavel e fica fora.
    """

    path = Path(caminho)
    if not path.exists():
        raise FileNotFoundError(f"[10Y EUA] Arquivo nao encontrado: {path}")

    frame = pd.read_csv(path)
    required = {"ust_10y", "ust_10y_data_ref"}
    if not required.issubset(frame.columns):
        missing = ", ".join(sorted(required.difference(frame.columns)))
        raise ValueError(f"[10Y EUA] Colunas ausentes: {missing}")

    frame["data"] = pd.to_datetime(
        frame["ust_10y_data_ref"], errors="coerce").dt.normalize()
    frame["ust_10y"] = pd.to_numeric(frame["ust_10y"], errors="coerce")
    result = frame[["data", "ust_10y"]].dropna().copy()
    result.rename(columns={"ust_10y": "us10y"}, inplace=True)
    return (
        result.drop_duplicates(subset=["data"], keep="last")
        .sort_values("data")
        .reset_index(drop=True)
    )


def atualizar_spread_10y(
    curvas_path: Path | str = CURVAS_ANBIMA_FULL,
    mercados_path: Path | str = MERCADOS_GLOBAIS,
    output_path: Path | str = CSV_SPREAD,
) -> pd.DataFrame:
    """Recalcula todo o historico comum e salva o diferencial em pontos-base."""

    brasil = carregar_serie_10y_brasil_historica(curvas_path)
    eua = carregar_serie_10y_eua_historica(mercados_path)
    frame = pd.merge(brasil, eua, on="data", how="inner").dropna()
    if frame.empty:
        raise RuntimeError("[diferencial 10Y] Nao ha datas em comum entre ANBIMA e Treasury 10 anos.")

    frame["spread_pb"] = (frame["br_10y"] - frame["us10y"]) * 100.0
    frame = frame.sort_values("data").drop_duplicates(subset=["data"], keep="last")
    frame["data"] = frame["data"].dt.strftime("%Y-%m-%d")
    frame = frame[["data", "br_10y", "us10y", "spread_pb"]].reset_index(drop=True)

    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(frame, destination, index=False, float_format="%.4f", encoding="utf-8")

    latest = frame.iloc[-1]
    print(
        f"[diferencial 10Y] Atualizado ate {latest['data']}: "
        f"{latest['spread_pb']:.1f} p.b. "
        f"(ANBIMA 10Y={latest['br_10y']:.2f}%; US10Y={latest['us10y']:.2f}%)."
    )
    return frame


def carregar_risco_brasil_spread_10y(
    caminho: Path | str = CSV_SPREAD,
    max_age_days: int = 10,
    hoje: date | None = None,
):
    """Retorna resumo do diferencial nominal para compatibilidade com a UI."""

    path = Path(caminho)
    if not path.exists():
        return (None, None, None, None, None, None, None)

    frame = pd.read_csv(path)
    if frame.empty or not {"data", "spread_pb"}.issubset(frame.columns):
        return (None, None, None, None, None, None, None)

    frame["data"] = pd.to_datetime(frame["data"], errors="coerce").dt.date
    frame["spread_pb"] = pd.to_numeric(frame["spread_pb"], errors="coerce")
    frame = frame.dropna(subset=["data", "spread_pb"]).sort_values("data").reset_index(drop=True)
    if frame.empty:
        return (None, None, None, None, None, None, None)

    latest = frame.iloc[-1]
    latest_date = latest["data"]
    # "Hoje" em Brasilia: no servidor em UTC a data vira 3h antes e um
    # spread ainda dentro do prazo sumia (ou o vencido durava um dia a mais).
    referencia_hoje = hoje or datetime.now(TZ).date()
    idade = (referencia_hoje - latest_date).days
    if idade < 0 or idade > int(max_age_days):
        return (None, None, None, None, None, None, None)

    level = float(latest["spread_pb"])
    delta_d1 = level - float(frame.iloc[-2]["spread_pb"]) if len(frame) >= 2 else None

    month = frame[
        frame["data"].map(lambda value: (value.year, value.month))
        == (latest_date.year, latest_date.month)
    ]
    month_start = float(month.iloc[0]["spread_pb"]) if not month.empty else None
    month_start_date = month.iloc[0]["data"] if not month.empty else None

    one_year_ago = latest_date - timedelta(days=365)
    trailing = frame[frame["data"] >= one_year_ago]
    average_12m = float(trailing["spread_pb"].mean()) if not trailing.empty else None
    previous = frame[frame["data"] <= one_year_ago]
    delta_12m = level - float(previous.iloc[-1]["spread_pb"]) if not previous.empty else None

    return (
        level,
        delta_12m,
        latest_date.strftime("%d/%m/%Y"),
        average_12m,
        delta_d1,
        month_start,
        month_start_date,
    )


if __name__ == "__main__":
    atualizar_spread_10y()
