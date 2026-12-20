"""Cálculos puros da rodada 2 (curva, juro real, Tesouro, IR, fiscal).

Só matemática sobre dados já aprovados em ``data/`` — nenhum número é
inventado: entrada ausente/inválida devolve ``None`` e a UI declara a
ausência. Taxas sempre em % ao ano, salvo indicação contrária.

Separação de planos: breakeven/forward são preços de mercado (observado,
com prêmio de prazo embutido); Focus é expectativa; carry/IR/fiscal
estabilizador são cenários/cálculos próprios rotulados na UI.
"""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


# ---------------------------------------------------------------- curva
def fisher_breakeven(prefixada_pct, real_pct, prazo_du=None) -> float | None:
    """Inflação implícita exata: (1+pré)/(1+real) − 1, em % a.a.

    A subtração simples superestima o breakeven (~43 bp no vértice de
    5 anos com pré ~14% e real ~7,4%). Vértice real curto (<1 ano) é
    anômalo na ETTJ ANBIMA (ex.: 126 DU) — não exibir sem aviso, então
    aqui ele devolve None quando ``prazo_du`` é informado e < 252.
    """
    pref, real = _num(prefixada_pct), _num(real_pct)
    if pref is None or real is None or real <= -100:
        return None
    if prazo_du is not None:
        du = _num(prazo_du)
        if du is None or du < 252:
            return None
    return ((1 + pref / 100) / (1 + real / 100) - 1) * 100


def real_rate_fisher(nominal_pct, inflacao_pct) -> float | None:
    """Juro real exato de Fisher: (1+nominal)/(1+inflação) − 1, em %."""
    nominal, inflacao = _num(nominal_pct), _num(inflacao_pct)
    if nominal is None or inflacao is None or inflacao <= -100:
        return None
    return ((1 + nominal / 100) / (1 + inflacao / 100) - 1) * 100


def compound_monthly(monthly_pct) -> float | None:
    """Compõe variações mensais (%) em acumulado do período (%)."""
    values = [_num(v) for v in monthly_pct]
    if not values or any(v is None for v in values):
        return None
    factor = 1.0
    for value in values:
        factor *= 1 + value / 100
    return (factor - 1) * 100


def slope_bp(rate_long_pct, rate_short_pct) -> float | None:
    """Inclinação entre vértices, em pontos-base."""
    long_rate, short_rate = _num(rate_long_pct), _num(rate_short_pct)
    if long_rate is None or short_rate is None:
        return None
    return (long_rate - short_rate) * 100


def forward_rate(rate_short_pct, years_short, rate_long_pct, years_long) -> float | None:
    """Forward implícito entre vértices zero-cupom, em % a.a.

    f = [(1+rL)^tL / (1+rS)^tS]^(1/(tL−tS)) − 1. Contém prêmio de
    prazo: não é expectativa pura da taxa futura.
    """
    short_rate, long_rate = _num(rate_short_pct), _num(rate_long_pct)
    t_short, t_long = _num(years_short), _num(years_long)
    if None in (short_rate, long_rate, t_short, t_long):
        return None
    if t_long <= t_short or t_short < 0 or short_rate <= -100 or long_rate <= -100:
        return None
    return (((1 + long_rate / 100) ** t_long / (1 + short_rate / 100) ** t_short)
            ** (1 / (t_long - t_short)) - 1) * 100


def interpolate_rate(vertices, years) -> float | None:
    """Interpola linearmente (taxa × prazo em anos) entre vértices.

    ``vertices``: iterável de (anos, taxa_pct). Sem extrapolação:
    fora do intervalo da curva devolve None (ausência declarada).
    """
    target = _num(years)
    points = sorted(
        (float(y), float(r)) for y, r in vertices
        if _num(y) is not None and _num(r) is not None
    )
    if target is None or len(points) < 2:
        return None
    if target < points[0][0] or target > points[-1][0]:
        return None
    for (y0, r0), (y1, r1) in zip(points, points[1:]):
        if y0 <= target <= y1:
            if y1 == y0:
                return r0
            return r0 + (r1 - r0) * (target - y0) / (y1 - y0)
    return points[-1][1]


def cdi_accumulated_12m(frame: pd.DataFrame) -> dict | None:
    """CDI acumulado nos últimos 12 meses a partir da taxa diária (%).

    Exige cobertura de ~12 meses (primeira observação da janela a no
    máximo 10 dias após o corte); sem isso, None — nunca anualiza
    período curto como se fosse 12 meses.
    """
    if frame is None or frame.empty or not {"data", "valor"}.issubset(frame.columns):
        return None
    data = frame[["data", "valor"]].copy()
    data["data"] = pd.to_datetime(data["data"], errors="coerce")
    data["valor"] = pd.to_numeric(data["valor"], errors="coerce")
    data = data.dropna().sort_values("data").drop_duplicates("data", keep="last")
    if len(data) < 200:
        return None
    last = data["data"].iloc[-1]
    cutoff = last - pd.DateOffset(months=12)
    window = data[(data["data"] > cutoff) & (data["data"] <= last)]
    if window.empty or window["data"].iloc[0] > cutoff + pd.Timedelta(days=10):
        return None
    accumulated = float((1 + window["valor"] / 100).prod() - 1) * 100
    return {"valor": accumulated, "referencia": last, "dias": int(len(window))}


# ------------------------------------------------------------- Tesouro
_TESOURO_COLS = ["Tipo Titulo", "Data Vencimento", "Data Base", "Taxa Compra Manha"]


def tesouro_last_day(path) -> pd.DataFrame:
    """Último dia do Tesouro Direto lendo em chunks (só colunas úteis).

    O bruto tem ~180 mil linhas; aqui só as linhas da data-base mais
    recente ficam em memória. A UI cacheia por mtime/tamanho do arquivo.
    """
    path = Path(path)
    if not path.exists():
        return pd.DataFrame(columns=_TESOURO_COLS)
    best_date = None
    best: list[pd.DataFrame] = []
    try:
        chunks = pd.read_csv(path, usecols=_TESOURO_COLS, chunksize=20_000)
        for chunk in chunks:
            chunk["Data Base"] = pd.to_datetime(
                chunk["Data Base"], dayfirst=True, errors="coerce")
            chunk = chunk.dropna(subset=["Data Base"])
            if chunk.empty:
                continue
            chunk_max = chunk["Data Base"].max()
            if best_date is None or chunk_max > best_date:
                best_date = chunk_max
                best = [chunk[chunk["Data Base"] == chunk_max]]
            elif chunk_max == best_date:
                best.append(chunk[chunk["Data Base"] == chunk_max])
    except Exception:
        return pd.DataFrame(columns=_TESOURO_COLS)
    if not best:
        return pd.DataFrame(columns=_TESOURO_COLS)
    out = pd.concat(best, ignore_index=True)
    out["Data Vencimento"] = pd.to_datetime(
        out["Data Vencimento"], dayfirst=True, errors="coerce")
    out["Taxa Compra Manha"] = pd.to_numeric(out["Taxa Compra Manha"], errors="coerce")
    return out.dropna(subset=["Data Vencimento"]).reset_index(drop=True)


def tesouro_kind(tipo: str) -> str:
    """Classifica o título pelo indexador/fluxo declarado no nome."""
    text = str(tipo or "").casefold()
    if "selic" in text:
        return "pos"
    if "ipca" in text or "educa" in text or "renda+" in text:
        return "ipca"
    if "prefixado" in text:
        return "pre"
    if "igpm" in text or "igp-m" in text:
        return "igpm"
    return "outro"


def tesouro_carry_12m(kind: str, taxa_compra_pct, *, prazo_anos=None,
                      selic_focus_pct=None, ipca_focus_pct=None) -> float | None:
    """Carry de 12 meses em cenário rotulado, em % (não é promessa).

    pós = Selic Focus (proxy de fim de ano); pré = taxa travada;
    IPCA+ = (1+IPCA Focus)(1+real) − 1. IGP-M/outros: sem cenário
    Focus comparável na base → None (ausência declarada).
    """
    taxa = _num(taxa_compra_pct)
    prazo = _num(prazo_anos)
    if prazo is not None and prazo < 1:
        return None  # título vence antes de 12m: carry 12m seria ficção
    if kind == "pos":
        selic = _num(selic_focus_pct)
        if selic is None or taxa is None:
            return None
        # ágio/deságio do Tesouro Selic soma à Selic do cenário
        return ((1 + selic / 100) * (1 + taxa / 100) - 1) * 100
    if kind == "pre":
        return taxa
    if kind == "ipca":
        ipca = _num(ipca_focus_pct)
        if ipca is None or taxa is None:
            return None
        return ((1 + ipca / 100) * (1 + taxa / 100) - 1) * 100
    return None


def tesouro_duration_years(tipo: str, prazo_anos, taxa_compra_pct) -> float | None:
    """Duration modificada aproximada só p/ zero-cupom (sem cupons).

    Prefixado/IPCA+ sem juros semestrais: Macaulay ≈ prazo;
    modificada = prazo/(1+taxa). Com cupons/amortização (semestrais,
    Selic, Educa+, Renda+) o fluxo não está na base → None declarado.
    """
    text = str(tipo or "").casefold()
    if "semestrais" in text or tesouro_kind(tipo) not in {"pre", "ipca"}:
        return None
    if "educa" in text or "renda+" in text:
        return None
    prazo, taxa = _num(prazo_anos), _num(taxa_compra_pct)
    if prazo is None or taxa is None or prazo <= 0:
        return None
    return prazo / (1 + taxa / 100)


# ------------------------------------------------------------------ IR
IR_BRACKETS = [(180, 22.5), (360, 20.0), (720, 17.5), (None, 15.0)]


def ir_aliquota(dias: int) -> float:
    """Alíquota regressiva de IR sobre renda fixa (regra geral)."""
    for limite, aliquota in IR_BRACKETS:
        if limite is None or dias <= limite:
            return aliquota
    return 15.0


def cdb_pct_cdi_to_match_lci(lci_pct_cdi: float, dias: int) -> float | None:
    """% do CDI que um CDB tributado precisa pagar p/ empatar a LCI isenta."""
    lci = _num(lci_pct_cdi)
    if lci is None:
        return None
    return lci / (1 - ir_aliquota(dias) / 100)


def lci_pct_cdi_equivalent(cdb_pct_cdi: float, dias: int) -> float | None:
    """% do CDI isento equivalente a um CDB tributado."""
    cdb = _num(cdb_pct_cdi)
    if cdb is None:
        return None
    return cdb * (1 - ir_aliquota(dias) / 100)


# --------------------------------------------------------------- fiscal
def stabilizing_primary_pct_pib(divida_pct_pib, juros_nominal_pct,
                               crescimento_nominal_pct) -> float | None:
    """Primário estabilizador da dívida (% do PIB), modelo simples.

    pb* = d · (r − g)/(1 + g). Cálculo próprio: ``r`` e ``g`` são
    premissas declaradas na UI (Focus); ignora ajustes estoque-fluxo,
    câmbio e a diferença entre custo médio da dívida e Selic.
    """
    debt, rate, growth = (_num(divida_pct_pib), _num(juros_nominal_pct),
                          _num(crescimento_nominal_pct))
    if None in (debt, rate, growth) or growth <= -100:
        return None
    return debt * ((rate - growth) / 100) / (1 + growth / 100)
