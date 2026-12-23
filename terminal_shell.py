"""Casca terminal do Observatório Macro (caminho A — dentro do Streamlit).

Lê somente arquivos já aprovados em ``data/`` (offline-first). Nenhum número é
inventado: cada item só aparece se a fonte correspondente estiver ``ok`` na
auditoria (``status_painel.json`` via ``data_trust_lens``) e o CSV tiver a
observação; caso contrário o item é omitido e a ausência é declarada na UI.

Separação de planos: observado (séries), expectativa (Focus, rotulado) e
interpretação (matriz de investimentos, fora deste módulo) nunca se misturam.
"""
from __future__ import annotations

import html
import math
from functools import lru_cache
from pathlib import Path

import pandas as pd

# Nomes de fonte exatamente como aparecem na auditoria (verificar_dados.py).
SRC_SELIC = "Selic"
SRC_CDI = "CDI"
SRC_PTAX = "PTAX"
SRC_IBOV = "Ibovespa"
SRC_CURVAS = "Curvas ANBIMA"
SRC_DIFERENCIAL = "Diferencial de juros BR–EUA"
SRC_MUNDO = "Mercados globais"
SRC_FOCUS = "Focus"
SRC_IPCA = "IPCA"
SRC_IBC = "IBC-Br"
SRC_NOTICIAS = "Notícias"
SRC_TESOURO = "Tesouro Direto"
SRC_CREDITO = "Crédito BCB"
SRC_AGENDA = "Agenda macro"
SRC_NUCLEOS = "Núcleos e difusão IPCA"
SRC_EXTERNO = "Setor externo BCB"
# Bases novas de 23/12/2026, aprovação própria na auditoria
# (verificar_dados.py): não ficam reféns de Mercados globais.
SRC_MINERIO = "Minério de ferro (futuro CME)"
SRC_DXY = "DXY (dólar global)"
SRC_DI_JANEIRO = "DI futuro janeiro (B3)"
SRC_IFIX = "IFIX"


def fmt_br(value, decimals=2, suffix="", signed=False):
    """Formata número em pt-BR; ausência vira travessão, nunca zero falso."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    if round(number, decimals) == 0:
        number = 0.0  # evita "-0,00" / "+0,00" na tela
    text = f"{number:+,.{decimals}f}" if signed and number != 0 else f"{number:,.{decimals}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".") + suffix


def approved_sources(report: dict | None) -> set[str]:
    """Fontes aptas (estado ok) no relatório de confiança já calculado."""
    if not report:
        return set()
    return {
        str(item.get("name"))
        for item in report.get("items") or []
        if item.get("state") == "ok"
    }


@lru_cache(maxsize=32)
def _read_csv_cached(path: str, modified_ns: int, size: int, columns: tuple) -> pd.DataFrame:
    del modified_ns, size  # fazem parte da chave de cache
    if columns:
        # Coluna opcional nova (ex.: baseCalculo) não pode derrubar a
        # leitura de CSV antigo: lê as que existem.
        header = pd.read_csv(path, nrows=0).columns
        use = [c for c in columns if c in header]
        return pd.read_csv(path, usecols=use or None)
    return pd.read_csv(path)


def read_csv(root: Path, relative: str, columns: tuple = ()) -> pd.DataFrame:
    """Lê CSV de data/ com cache por mtime/tamanho; erro vira frame vazio."""
    path = Path(root) / relative
    try:
        info = path.stat()
        return _read_csv_cached(str(path), info.st_mtime_ns, info.st_size, tuple(columns)).copy()
    except Exception:
        return pd.DataFrame()


def _series(root: Path, relative: str) -> pd.DataFrame:
    frame = read_csv(root, relative, ("data", "valor"))
    if frame.empty or not {"data", "valor"}.issubset(frame.columns):
        return pd.DataFrame(columns=["data", "valor"])
    frame["data"] = pd.to_datetime(frame["data"], errors="coerce")
    frame["valor"] = pd.to_numeric(frame["valor"], errors="coerce")
    return (
        frame.dropna(subset=["data", "valor"])
        .sort_values("data")
        .drop_duplicates("data", keep="last")
        .reset_index(drop=True)
    )


def _last_and_delta(frame: pd.DataFrame):
    if frame.empty:
        return None, None, None
    last = frame.iloc[-1]
    delta = float(last["valor"] - frame.iloc[-2]["valor"]) if len(frame) >= 2 else None
    return float(last["valor"]), delta, last["data"]


def _pct_delta(frame: pd.DataFrame):
    if len(frame) < 2 or float(frame.iloc[-2]["valor"]) == 0:
        return None
    return (float(frame.iloc[-1]["valor"]) / float(frame.iloc[-2]["valor"]) - 1) * 100


def delta_diario(delta, referencia, anterior):
    """Delta de indicador diário só contra pregão anterior de verdade.

    Base com buraco (curva 08/09 -> 18/12/2026): a observação anterior
    é de meses atrás, não do pregão anterior — variação contra ela no
    ticker mente e contradiz o tile, que já declara "sem pregão
    anterior na base" (Wallace 21/12). Buraco > 10 dias entre anterior
    e referência suprime o delta; nível e referência continuam.
    Anterior no MESMO dia da referência também suprime (22/12: UST/
    S&P/VIX com anterior = referência — snapshot repetido não é
    pregão anterior). Série mensal não passa por aqui.
    """
    if delta is None or referencia is None or anterior is None:
        return delta
    try:
        dias = (pd.Timestamp(referencia).normalize()
                - pd.Timestamp(anterior).normalize()).days
    except Exception:
        return delta
    return None if dias > 10 or dias <= 0 else delta


def _anterior_frame(frame: pd.DataFrame):
    return frame.iloc[-2]["data"] if len(frame) >= 2 else None


def _tone(delta, *, up_is_bad=False):
    if delta is None or not math.isfinite(delta) or abs(delta) < 1e-9:
        return ""
    rising = delta > 0
    return "dn" if rising == up_is_bad else "up"


def _arrow(delta) -> str:
    """Seta = direção do valor; a cor (tom) é que carrega bom/ruim."""
    if delta is None or not math.isfinite(delta) or abs(delta) < 1e-9:
        return ""
    return "▲" if delta > 0 else "▼"


def sparkline_svg(values, tone: str = "", width: int = 92, height: int = 28) -> str:
    """Sparkline SVG inline a partir de valores reais; <2 pontos = vazio."""
    points = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if len(points) < 2:
        return ""
    low, high = min(points), max(points)
    span = (high - low) or 1.0
    step = width / (len(points) - 1)
    coords = " ".join(
        f"{i * step:.1f},{height - 3 - (v - low) / span * (height - 6):.1f}"
        for i, v in enumerate(points)
    )
    color = "#e5534b" if tone == "dn" else "#2fbf71" if tone == "up" else "#4cc3d9"
    return (
        f'<svg class="term-spark" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'aria-hidden="true"><polyline fill="none" stroke="{color}" stroke-width="1.8" '
        f'points="{coords}"/></svg>'
    )


def ipca_12m_series(root: Path) -> pd.DataFrame:
    """IPCA acumulado em 12 meses, só com 12 meses completos e consecutivos."""
    frame = _series(root, "data/precos/ipca_mensal_ibge.csv")
    if frame.empty:
        return frame
    frame["data"] = frame["data"].dt.to_period("M").dt.to_timestamp()
    frame = frame.drop_duplicates("data", keep="last").set_index("data").asfreq("MS")
    frame["valor"] = (
        (1 + frame["valor"] / 100)
        .rolling(12, min_periods=12)
        .apply(lambda window: window.prod(), raw=True)
        .sub(1)
        .mul(100)
    )
    return frame.dropna(subset=["valor"]).reset_index(names="data")


def ibc_monthly_series(root: Path) -> pd.DataFrame:
    """Variação mensal do IBC-Br sem preencher lacunas."""
    frame = _series(root, "data/atividade/ibcbr.csv")
    if frame.empty:
        return frame
    frame["data"] = frame["data"].dt.to_period("M").dt.to_timestamp()
    frame = frame.drop_duplicates("data", keep="last").set_index("data").asfreq("MS")
    frame["valor"] = frame["valor"].where(frame["valor"] > 0).pct_change(fill_method=None) * 100
    return frame.dropna(subset=["valor"]).reset_index(names="data")


def _world_frame(root: Path) -> pd.DataFrame:
    frame = read_csv(root, "data/mundo/mercados_globais.csv")
    if frame.empty or "data" not in frame.columns:
        return pd.DataFrame()
    frame["data"] = pd.to_datetime(frame["data"], errors="coerce")
    return frame.dropna(subset=["data"]).sort_values("data").reset_index(drop=True)


def _world_last(frame: pd.DataFrame, column: str):
    """Último valor não nulo e sua data de referência própria, se houver."""
    value, variation, ref, _anterior = _world_last_full(frame, column)
    return value, variation, ref


def _world_last_full(frame: pd.DataFrame, column: str):
    """_world_last + data da observação anterior (defesa do ticker)."""
    if frame.empty or column not in frame.columns:
        return None, None, None, None
    values = pd.to_numeric(frame[column], errors="coerce")
    valid = frame[values.notna()]
    if valid.empty:
        return None, None, None, None
    def _ref_of(r):
        ref = r.get(f"{column.rsplit('_', 1)[0]}_data_ref") if column.endswith(("_nivel", "_usd")) else None
        if ref is None or (isinstance(ref, float) and math.isnan(ref)):
            ref = r.get("ust_10y_data_ref") if column == "ust_10y" else r["data"]
        return ref

    row = valid.iloc[-1]
    ref = _ref_of(row)
    var_column = column.replace("_nivel", "_var_pct").replace("_usd", "_var_pct")
    if column == "ust_10y":
        var_column = "ust_10y_var_pp"
    variation = pd.to_numeric(pd.Series([row.get(var_column)]), errors="coerce").iloc[0]
    variation = None if pd.isna(variation) else float(variation)
    # Variação pré-calculada contra observação de meses atrás (buraco
    # na base) não é variação do pregão: suprime, igual ao ticker.
    # Anterior é a primeira referência DISTINTA e anterior à atual:
    # snapshot repetido da coleta repete o mesmo fechamento e fazia
    # anterior = referência (UST/S&P/VIX em 22/12).
    anterior = None
    ref_ts = pd.to_datetime(ref, errors="coerce")
    for pos in range(len(valid) - 2, -1, -1):
        candidato = _ref_of(valid.iloc[pos])
        cand_ts = pd.to_datetime(candidato, errors="coerce")
        if pd.notna(cand_ts) and pd.notna(ref_ts) \
                and cand_ts.normalize() < ref_ts.normalize():
            anterior = candidato
            break
    if variation is not None:
        variation = delta_diario(variation, ref, anterior)
    return float(row[column]), variation, ref, anterior


def _curve_frame(root: Path) -> pd.DataFrame:
    frame = read_csv(
        root,
        "data/curvas_tesouro/curvas_anbima/curvas_anbima_full.csv",
        ("data_curva", "PRAZO_DU", "TAXA_PREF", "TAXA_IPCA"),
    )
    if frame.empty:
        return frame
    frame["data_curva"] = pd.to_datetime(frame["data_curva"], errors="coerce")
    for column in ("PRAZO_DU", "TAXA_PREF", "TAXA_IPCA"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame.dropna(subset=["data_curva", "PRAZO_DU", "TAXA_PREF"]).sort_values(
        ["data_curva", "PRAZO_DU"]
    )


def anbima_10y(root: Path):
    """Vértice prefixado mais perto de 10 anos na curva mais recente."""
    frame = _curve_frame(root)
    if frame.empty:
        return None, None, None
    latest_date = frame["data_curva"].max()
    latest = frame[frame["data_curva"] == latest_date]
    row = latest.iloc[(latest["PRAZO_DU"] - 2520).abs().argsort().iloc[0]]
    previous_dates = sorted(frame["data_curva"].unique())
    delta = None
    if len(previous_dates) >= 2:
        previous = frame[frame["data_curva"] == previous_dates[-2]]
        if not previous.empty:
            prev_row = previous.iloc[(previous["PRAZO_DU"] - 2520).abs().argsort().iloc[0]]
            delta = (float(row["TAXA_PREF"]) - float(prev_row["TAXA_PREF"])) * 100
            # Curva anterior de meses atrás (08/09 -> 18/12) não é
            # pregão anterior: sem delta, igual à regra do tile.
            delta = delta_diario(delta, latest_date, previous_dates[-2])
    return float(row["TAXA_PREF"]), delta, latest_date


def spread_series(root: Path) -> pd.DataFrame:
    frame = read_csv(
        root,
        "data/curto_prazo/risco_brasil_spread_10y.csv",
        ("data", "br_10y", "us10y", "spread_pb"),
    )
    if frame.empty or not {"data", "spread_pb"}.issubset(frame.columns):
        return pd.DataFrame(columns=["data", "br_10y", "us10y", "spread_pb"])
    frame["data"] = pd.to_datetime(frame["data"], errors="coerce")
    for column in ("br_10y", "us10y", "spread_pb"):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame.dropna(subset=["data", "spread_pb"]).sort_values("data").reset_index(drop=True)


def ticker_items(root: Path, approved: set[str]) -> list[dict]:
    """Itens do ticker com valores reais e fonte aprovada; resto é omitido."""
    items: list[dict] = []

    def add(label, value_text, delta, *, up_is_bad=False, delta_suffix="",
            referencia=None, anterior=None, diario=False):
        # Diário com buraco > 10 dias na base: só nível + referência,
        # sem variação contra observação de meses atrás (regra do tile).
        if diario:
            delta = delta_diario(delta, referencia, anterior)
        tone = _tone(delta, up_is_bad=up_is_bad)
        delta_text = ""
        if delta is not None and math.isfinite(delta) and abs(delta) >= 1e-9:
            delta_text = f"{_arrow(delta)} {fmt_br(abs(delta), 2, delta_suffix)}"
        # Data de referência junto: número velho não se vende como de hoje.
        def _data_txt(data):
            if data is None:
                return ""
            try:
                return pd.Timestamp(data).strftime("%d/%m/%Y")
            except Exception:
                return str(data)
        # "anterior" só em item diário: é a defesa do front contra JSON
        # com delta de buraco; em mensal o gap é a cadência, não buraco.
        items.append({"label": label, "value": value_text, "delta": delta_text,
                      "tone": tone, "referencia": _data_txt(referencia),
                      "anterior": _data_txt(anterior) if diario else ""})

    if SRC_SELIC in approved:
        frame = _series(root, "data/curto_prazo/selic_meta_aa.csv")
        value, delta, ref = _last_and_delta(frame)
        if value is not None:
            add("SELIC", fmt_br(value, 2, "%"), delta, up_is_bad=True, delta_suffix=" p.p.", referencia=ref, anterior=_anterior_frame(frame), diario=True)
    if SRC_CDI in approved:
        frame = _series(root, "data/curto_prazo/cdi_diario.csv")
        value, _, ref = _last_and_delta(frame)
        if value is not None:
            annual = ((1 + value / 100) ** 252 - 1) * 100
            add("CDI a.a.", fmt_br(annual, 2, "%"), None, referencia=ref)
        from paineis_rodada2 import cdi_accumulated_12m
        accumulated = cdi_accumulated_12m(frame)
        if accumulated:
            add("CDI 12m", fmt_br(accumulated["valor"], 2, "%"), None,
                referencia=accumulated.get("referencia"))
    if SRC_IPCA in approved:
        value, delta, ref = _last_and_delta(ipca_12m_series(root))
        if value is not None:
            add("IPCA 12m", fmt_br(value, 2, "%"), delta, up_is_bad=True, delta_suffix=" p.p.", referencia=ref)
    if SRC_IBC in approved:
        value, delta, ref = _last_and_delta(ibc_monthly_series(root))
        if value is not None:
            add("IBC-Br m/m", fmt_br(value, 2, "%"), delta, delta_suffix=" p.p.", referencia=ref)
    if SRC_PTAX in approved:
        frame = _series(root, "data/curto_prazo/ptax_venda.csv")
        value, _, ref = _last_and_delta(frame)
        if value is not None:
            add("PTAX", "R$ " + fmt_br(value, 4), _pct_delta(frame), up_is_bad=True, delta_suffix="%", referencia=ref, anterior=_anterior_frame(frame), diario=True)
    if SRC_IBOV in approved:
        frame = _series(root, "data/curto_prazo/ibovespa_ipea.csv")
        value, _, ref = _last_and_delta(frame)
        if value is not None:
            add("IBOVESPA", fmt_br(value, 0), _pct_delta(frame), delta_suffix="%", referencia=ref, anterior=_anterior_frame(frame), diario=True)
    if SRC_CURVAS in approved:
        value, delta_bp, ref = anbima_10y(root)
        if value is not None:
            datas_curva = sorted(_curve_frame(root)["data_curva"].unique())
            # p.p. na origem (bp é jargão na face; o front converte
            # JSON antigo, mas o ticker novo já sai no padrão).
            add("ANBIMA 10a", fmt_br(value, 2, "%"),
                delta_bp / 100.0 if delta_bp is not None else None,
                up_is_bad=True, delta_suffix=" p.p.", referencia=ref,
                anterior=datas_curva[-2] if len(datas_curva) >= 2 else None, diario=True)
    if SRC_DIFERENCIAL in approved:
        frame = spread_series(root)
        if not frame.empty:
            value = float(frame.iloc[-1]["spread_pb"])
            delta = value - float(frame.iloc[-2]["spread_pb"]) if len(frame) >= 2 else None
            add("DIF. BR–EUA", fmt_br(value / 100.0, 2, " p.p."),
                delta / 100.0 if delta is not None else None,
                up_is_bad=True, delta_suffix=" p.p.", referencia=frame.iloc[-1]["data"],
                anterior=frame.iloc[-2]["data"] if len(frame) >= 2 else None, diario=True)
    if SRC_MUNDO in approved:
        world = _world_frame(root)
        for label, column, decimals, suffix, up_is_bad in (
            ("UST 10a", "ust_10y", 2, "%", True),
            ("S&P 500", "sp500_nivel", 0, "", False),
            ("VIX", "vix_nivel", 1, "", True),
            ("WTI", "wti_usd", 2, "", False),
        ):
            value, variation, ref, anterior = _world_last_full(world, column)
            if value is not None:
                prefix = "US$ " if label == "WTI" else ""
                add(label, prefix + fmt_br(value, decimals, suffix), variation,
                    up_is_bad=up_is_bad, delta_suffix=" p.p." if label == "UST 10a" else "%",
                    referencia=ref, anterior=anterior, diario=True)
    return items


def ticker_html(items: list[dict]) -> str:
    if not items:
        return ""
    tape = " · ".join(
        f'<span class="term-tick">{html.escape(item["label"])} '
        f'<b>{html.escape(item["value"])}</b>'
        + (f' <b class="term-{item["tone"]}">{html.escape(item["delta"])}</b>' if item["delta"] else "")
        + "</span>"
        for item in items
    )
    # Duplicado para o loop da animação CSS ser contínuo.
    return f'<div class="term-ticker" aria-label="Cotações de referência"><div class="term-ticker-track">{tape} · {tape}</div></div>'


def curve_data(root: Path) -> dict | None:
    """Curva ANBIMA mais recente + comparação com ~1 mês antes, se existir."""
    frame = _curve_frame(root)
    if frame.empty:
        return None
    dates = sorted(frame["data_curva"].unique())
    latest_date = pd.Timestamp(dates[-1])
    latest = frame[frame["data_curva"] == latest_date].sort_values("PRAZO_DU")
    if len(latest) < 3:
        return None
    target = latest_date - pd.Timedelta(days=25)
    earlier = [pd.Timestamp(d) for d in dates if pd.Timestamp(d) <= target]
    previous = None
    previous_date = None
    if earlier:
        previous_date = earlier[-1]
        previous = frame[frame["data_curva"] == previous_date].sort_values("PRAZO_DU")
    # Pregão anterior: segunda data mais recente da base acumulada. Sem ela
    # (ex.: cópia com 1 dia de curva), delta_day fica None e a UI declara.
    previous_day = None
    previous_day_date = None
    if len(dates) >= 2:
        previous_day_date = pd.Timestamp(dates[-2])
        previous_day = frame[frame["data_curva"] == previous_day_date].sort_values("PRAZO_DU")

    def _vertex_row(frame_part, years):
        return frame_part.iloc[(frame_part["PRAZO_DU"] - years * 252).abs().argsort().iloc[0]]

    vertices = []
    for years in (1, 2, 3, 5, 10):
        row = _vertex_row(latest, years)
        delta_bp = None
        if previous is not None and not previous.empty:
            prev_row = _vertex_row(previous, years)
            delta_bp = (float(row["TAXA_PREF"]) - float(prev_row["TAXA_PREF"])) * 100
        delta_day_bp = None
        real_delta_day_bp = None
        if previous_day is not None and not previous_day.empty:
            prev_day_row = _vertex_row(previous_day, years)
            delta_day_bp = (float(row["TAXA_PREF"]) - float(prev_day_row["TAXA_PREF"])) * 100
            if pd.notna(row["TAXA_IPCA"]) and pd.notna(prev_day_row["TAXA_IPCA"]):
                real_delta_day_bp = (float(row["TAXA_IPCA"]) - float(prev_day_row["TAXA_IPCA"])) * 100
            # Curva anterior de meses atrás não é pregão anterior:
            # delta do dia suprimido (a data segue declarada p/ defesa).
            delta_day_bp = delta_diario(delta_day_bp, latest_date, previous_day_date)
            real_delta_day_bp = delta_diario(real_delta_day_bp, latest_date, previous_day_date)
        from paineis_rodada2 import fisher_breakeven
        real = float(row["TAXA_IPCA"]) if pd.notna(row["TAXA_IPCA"]) else None
        vertices.append({
            "label": f"{years}a", "years": years, "du": int(row["PRAZO_DU"]),
            "rate": float(row["TAXA_PREF"]), "real": real,
            "breakeven": fisher_breakeven(float(row["TAXA_PREF"]), real, int(row["PRAZO_DU"])),
            "delta_bp": delta_bp,
            "delta_day_bp": delta_day_bp,
            "real_delta_day_bp": real_delta_day_bp,
        })
    return {
        "date": latest_date,
        "previous_date": previous_date,
        "previous_day_date": previous_day_date,
        "years": (latest["PRAZO_DU"] / 252).tolist(),
        "rates": latest["TAXA_PREF"].tolist(),
        "real_rates": [float(v) if pd.notna(v) else None for v in latest["TAXA_IPCA"]],
        "previous_years": (previous["PRAZO_DU"] / 252).tolist() if previous is not None else [],
        "previous_rates": previous["TAXA_PREF"].tolist() if previous is not None else [],
        "vertices": vertices,
    }


def _focus_base_oficial(frame: pd.DataFrame) -> pd.DataFrame:
    """Uma mediana por indicador/data/ano: a da base do boletim.

    O Olinda publica duas medianas por dia nas anuais: baseCalculo=0
    (respondeu nos últimos 30 dias — é a mediana do boletim semanal)
    e baseCalculo=1 (últimos 5 dias úteis). A coleta antiga descartava
    a coluna e o leitor pegava a última linha do arquivo, ou seja, a
    base de 5 dias: em 18/12/2026 o site mostrava IPCA 5,22/5,41 e
    PIB 1,65/0,52 contra 5,20/5,38 e 1,69/0,60 do boletim de 21/12.
    No Top5 a duplicidade é tipoCalculo C/M/L; vale o curto prazo.
    CSV antigo sem a coluna: na coleta anuais ($orderby=Data desc) o
    bloco base 0 vem antes do base 1 — conferido em 11/12/2026 contra
    o boletim de 14/12 — então vale a primeira ocorrência da chave.
    """
    if frame is None or frame.empty:
        return frame
    if "baseCalculo" in frame.columns:
        base_zero = frame[pd.to_numeric(frame["baseCalculo"], errors="coerce") == 0]
        if not base_zero.empty:
            return base_zero
    if "tipoCalculo" in frame.columns:
        curto = frame[frame["tipoCalculo"].astype(str).str.strip() == "C"]
        if not curto.empty:
            return curto
    chaves = [c for c in ("Indicador", "IndicadorDetalhe", "Data", "DataReferencia")
              if c in frame.columns]
    if chaves:
        return frame.drop_duplicates(subset=chaves, keep="first")
    return frame


def focus_rows(root: Path) -> dict | None:
    """Medianas Focus (expectativa) do ano corrente e do próximo + sequência 9 sem.

    Mediana da base do boletim (baseCalculo=0, últimos 30 dias) —
    ver _focus_base_oficial. A data é a da coleta (sexta), não a da
    divulgação do boletim (primeiro dia útil seguinte).
    """
    frame = read_csv(
        root,
        "data/expectativas/focus_expectativas_anuais.csv",
        ("Indicador", "IndicadorDetalhe", "Data", "DataReferencia", "Mediana",
         "DesvioPadrao", "numeroRespondentes", "baseCalculo"),
    )
    if frame.empty:
        return None
    frame["Data"] = pd.to_datetime(frame["Data"], errors="coerce")
    frame["Mediana"] = pd.to_numeric(frame["Mediana"], errors="coerce")
    frame["ano_ref"] = pd.to_numeric(
        frame["DataReferencia"].astype(str).str[:4], errors="coerce"
    )
    frame = frame.dropna(subset=["Data", "Mediana", "ano_ref"])
    frame = _focus_base_oficial(frame)
    if frame.empty:
        return None
    latest_date = frame["Data"].max()
    current_year = int(latest_date.year)
    # up_is_bad: cor da revisão — PIB subindo é bom, IPCA/Selic/câmbio subindo é ruim
    specs = [
        ("IPCA (%)", "IPCA", 2, True),
        ("Selic fim de ano (%)", "Selic", 2, True),
        ("PIB Total (%)", "PIB Total", 2, False),
        ("Câmbio fim de ano (R$)", "Câmbio", 2, True),
    ]
    rows = []
    for label, indicator, decimals, up_is_bad in specs:
        subset = frame[
            (frame["Indicador"] == indicator)
            & frame["IndicadorDetalhe"].isna()
        ].sort_values("Data", kind="stable")
        if subset.empty:
            continue
        values = {}
        revisions = {}
        serie_revisao = {}
        dispersao = {}
        for year in (current_year, current_year + 1):
            year_rows = subset[subset["ano_ref"] == year]
            values[year] = float(year_rows.iloc[-1]["Mediana"]) if not year_rows.empty else None
            # Dispersão da MESMA linha da mediana exibida (a Selic do
            # ano corrente some da coleta no fim do ano: mediana e
            # desvio vêm juntos da última linha daquele ano). Cache
            # antigo sem as colunas -> None, nunca número inventado.
            dispersao[year] = None
            if not year_rows.empty and "DesvioPadrao" in year_rows.columns:
                ultima = year_rows.iloc[-1]
                desvio = pd.to_numeric(
                    pd.Series([ultima.get("DesvioPadrao")]), errors="coerce").iloc[0]
                if pd.notna(desvio):
                    resp = pd.to_numeric(
                        pd.Series([ultima.get("numeroRespondentes")]),
                        errors="coerce").iloc[0]
                    dispersao[year] = {
                        "desvio": float(desvio),
                        "respondentes": int(resp) if pd.notna(resp) else None,
                    }
            # mesma janela de 28 dias do focus_summary (Brasil) — sem divergência home×Brasil
            older = year_rows[year_rows["Data"] <= latest_date - pd.Timedelta(days=28)]
            revisions[year] = (values[year] - float(older.iloc[-1]["Mediana"])
                               if values[year] is not None and not older.empty else None)
            # Gráfico = janela da revisão exibida (combinado Wallace):
            # do ponto-base de 28 dias atrás até a mediana atual, uma
            # observação por data (última do dia). Nada de 16 semanas
            # coloridas ao lado de revisão de 4.
            if revisions[year] is None or revisions[year] == 0:
                serie_revisao[year] = []
            else:
                janela = year_rows[year_rows["Data"] >= older.iloc[-1]["Data"]]
                por_data = {}
                for _, r in janela.iterrows():
                    por_data[r["Data"]] = float(r["Mediana"])
                serie_revisao[year] = [por_data[d] for d in sorted(por_data)]
        # Série semanal da mediana (última observação de cada semana ISO)
        # + sequência de revisões: quantas das últimas 9 revisões semanais
        # foram na mesma direção e quanto acumulou — foto parada não basta.
        serie, sequencia = {}, {}
        for year in (current_year, current_year + 1):
            year_rows = subset[subset["ano_ref"] == year].sort_values("Data", kind="stable")
            semanal = {}
            for _, r in year_rows.iterrows():
                semanal[r["Data"].isocalendar()[:2]] = float(r["Mediana"])
            valores = list(semanal.values())[-16:]
            serie[year] = valores
            diffs = [valores[i] - valores[i - 1] for i in range(1, len(valores))][-9:]
            sobe = sum(1 for x in diffs if x > 0.005)
            cai = sum(1 for x in diffs if x < -0.005)
            sequencia[year] = {
                "semanas": len(diffs), "sobe": sobe, "cai": cai,
                "acumulado": round(sum(diffs), 4) if diffs else None,
            }
        rows.append({
            "serie": serie, "serie_revisao": serie_revisao,
            "sequencia": sequencia, "dispersao": dispersao,
            "label": label,
            "current": values[current_year],
            "next": values[current_year + 1],
            "revision": revisions[current_year],
            "revision_next": revisions[current_year + 1],
            "up_is_bad": up_is_bad,
            "decimals": decimals,
        })
    if not rows:
        return None
    return {"date": latest_date, "current_year": current_year, "rows": rows}


def _focus_annual_last(frame: pd.DataFrame, indicator: str, year: int):
    """Última mediana do boletim mais recente p/ indicador/ano (convenção do painel)."""
    if frame is None or frame.empty:
        return None
    subset = frame[(frame["Indicador"] == indicator)]
    if "IndicadorDetalhe" in subset.columns:
        subset = subset[subset["IndicadorDetalhe"].isna()]
    subset = subset[subset["ano_ref"] == year].sort_values("Data", kind="stable")
    if subset.empty:
        return None
    latest = subset["Data"].max()
    return float(subset[subset["Data"] == latest].iloc[-1]["Mediana"])


def _focus_annual_frame(root: Path, relative: str) -> pd.DataFrame:
    frame = read_csv(root, relative)
    if frame.empty or not {"Indicador", "Data", "DataReferencia", "Mediana"}.issubset(frame.columns):
        return pd.DataFrame()
    frame["Data"] = pd.to_datetime(frame["Data"], errors="coerce")
    frame["Mediana"] = pd.to_numeric(frame["Mediana"], errors="coerce")
    frame["ano_ref"] = pd.to_numeric(frame["DataReferencia"].astype(str).str[:4], errors="coerce")
    return _focus_base_oficial(frame.dropna(subset=["Data", "Mediana", "ano_ref"]))


def focus_extra(root: Path) -> dict:
    """Top5−consenso (ano corrente), IPCA mensal do próximo mês e IPCA 12m à frente.

    Expectativa Focus (BCB), baseCalculo=0 (respondeu nos últimos 30 dias, a base do boletim) quando
    a coluna existe. Ausência vira None — nunca número inventado.
    """
    out = {"date": None, "divergence": [], "ipca_next_month": None,
           "ipca_12m_ahead": None, "ipca_12m_months": []}
    annual = _focus_annual_frame(root, "data/expectativas/focus_expectativas_anuais.csv")
    if annual.empty:
        return out
    latest = annual["Data"].max()
    out["date"] = latest
    year = int(latest.year)
    top5 = _focus_annual_frame(root, "data/expectativas/focus_expectativas_top5_anuais.csv")
    for label, indicator, suffix in (("IPCA", "IPCA", " p.p."), ("Selic", "Selic", " p.p."),
                                     ("PIB", "PIB Total", " p.p."), ("Câmbio", "Câmbio", "")):
        consensus = _focus_annual_last(annual, indicator, year)
        elite = _focus_annual_last(top5, indicator, year) if not top5.empty else None
        if consensus is not None and elite is not None:
            out["divergence"].append({"label": label, "year": year,
                                      "diff": elite - consensus, "suffix": suffix})
    monthly = read_csv(root, "data/expectativas/focus_expectativas_mensais.csv")
    if monthly.empty or "Indicador" not in monthly.columns:
        return out
    monthly["Data"] = pd.to_datetime(monthly.get("Data"), errors="coerce")
    monthly["DataReferencia"] = pd.to_datetime(monthly.get("DataReferencia"), errors="coerce")
    monthly["Mediana"] = pd.to_numeric(monthly.get("Mediana"), errors="coerce")
    monthly = monthly.dropna(subset=["Data", "DataReferencia", "Mediana"])
    if "baseCalculo" in monthly.columns:
        base_zero = monthly[pd.to_numeric(monthly["baseCalculo"], errors="coerce") == 0]
        if not base_zero.empty:
            monthly = base_zero
    ipca_monthly = monthly[monthly["Indicador"] == "IPCA"].copy()
    if ipca_monthly.empty:
        return out
    ipca_monthly["periodo"] = ipca_monthly["DataReferencia"].dt.to_period("M")
    latest_monthly_date = ipca_monthly["Data"].max()
    ipca_monthly = ipca_monthly[ipca_monthly["Data"] == latest_monthly_date]
    # mês corrente primeiro: é a próxima divulgação do IPCA (ex.: dez/2026 em 20/12);
    # pular para o mês seguinte escondia justamente o número que o assessor procura
    today_period = pd.Timestamp.now().to_period("M")
    for target in (today_period, today_period + 1):
        rows = ipca_monthly[ipca_monthly["periodo"] == target]
        if not rows.empty:
            row = rows.iloc[-1]
            out["ipca_next_month"] = {
                "periodo": target, "mediana": float(row["Mediana"]),
                "desvio": float(row["DesvioPadrao"]) if pd.notna(row.get("DesvioPadrao")) else None,
                "minimo": float(row["Minimo"]) if pd.notna(row.get("Minimo")) else None,
                "maximo": float(row["Maximo"]) if pd.notna(row.get("Maximo")) else None,
                "respondentes": int(row["numeroRespondentes"]) if pd.notna(row.get("numeroRespondentes")) else None,
                "data": latest_monthly_date,
            }
            start = target
            break
    else:
        start = None
    if start is not None:
        from paineis_rodada2 import compound_monthly
        months = [start + offset for offset in range(12)]
        values = []
        for period in months:
            rows = ipca_monthly[ipca_monthly["periodo"] == period]
            values.append(float(rows.iloc[-1]["Mediana"]) if not rows.empty else None)
        if all(value is not None for value in values):
            out["ipca_12m_ahead"] = compound_monthly(values)
            out["ipca_12m_months"] = [str(period) for period in months]
    return out


def global_rows(root: Path) -> list[dict]:
    world = _world_frame(root)
    rows = []
    for label, column, decimals, prefix, up_is_bad in (
        ("S&P 500", "sp500_nivel", 0, "", False),
        ("Nasdaq", "nasdaq_nivel", 0, "", False),
        ("VIX", "vix_nivel", 1, "", True),
        ("UST 10a", "ust_10y", 2, "", True),
        ("Petróleo WTI", "wti_usd", 2, "US$ ", False),
        ("Ouro", "ouro_usd", 0, "US$ ", False),
    ):
        value, variation, ref = _world_last(world, column)
        if value is None:
            continue
        suffix = "%" if column == "ust_10y" else ""
        rows.append({
            "label": label,
            "value": prefix + fmt_br(value, decimals, suffix),
            "variation": variation,
            "variation_text": (
                fmt_br(variation, 2, " p.p.", signed=True) if column == "ust_10y"
                else fmt_br(variation, 2, "%", signed=True)
            ) if variation is not None else "—",
            "tone": _tone(variation, up_is_bad=up_is_bad),
            "ref": pd.Timestamp(ref).strftime("%d/%m/%Y") if ref is not None else "—",
        })
    return rows


def panel_html(title: str, subtitle: str, body: str) -> str:
    return (
        f'<section class="term-panel"><div class="term-panel-head">'
        f'<h2><i>▸</i>{html.escape(title)}</h2><small>{html.escape(subtitle)}</small></div>'
        f"{body}</section>"
    )
