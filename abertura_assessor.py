"""Abertura do assessor: cálculos puros sobre bases aprovadas em ``data/``.

Transforma o que já é coletado (mercados globais com 70 colunas, histórico
integral do Tesouro Direto, Focus completo, séries longas) na rotina
pré-mercado → dia → cliente, sem rede e sem número inventado: entrada
ausente devolve ``None``/lista vazia e a UI declara a ausência.

Separação de planos: fechamento/overnight = observado (com data de
referência e atraso declarados); Focus = expectativa; tradução por
classe/perfil e conversa pronta = interpretação por regras, sem
recomendação de ativo.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import pandas as pd

import terminal_shell as term
from paineis_rodada2 import compound_monthly, real_rate_fisher

DISCLAIMER = (
    "Conteúdo informativo a partir de fontes públicas, sem recomendação de "
    "investimento; a decisão depende do seu perfil, objetivos e prazo."
)


def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def percentile_rank(values, current) -> float | None:
    """Percentil do valor atual na própria história (0–100).

    Régua honesta: diz onde o número está na distribuição observada,
    sem transformar isso em previsão. Exige ≥12 observações.
    """
    clean = [v for v in (_num(v) for v in values) if v is not None]
    cur = _num(current)
    if cur is None or len(clean) < 12:
        return None
    below = sum(1 for v in clean if v < cur)
    equal = sum(1 for v in clean if v == cur)
    return (below + 0.5 * equal) / len(clean) * 100


# ---------------------------------------------------------- overnight
# (grupo, rótulo, coluna de nível, decimais, prefixo, sufixo, alta é ruim,
#  variação em p.p. em vez de %)
_WORLD_SPECS = [
    ("Ásia (fechamento)", "Nikkei 225", "nikkei_nivel", 0, "", "", False, False),
    ("Ásia (fechamento)", "Kospi", "kospi_nivel", 0, "", "", False, False),
    ("Ásia (fechamento)", "Hang Seng", "hang_seng_nivel", 0, "", "", False, False),
    ("Ásia (fechamento)", "Xangai Comp.", "xangai_nivel", 0, "", "", False, False),
    ("Ásia (fechamento)", "Taiex", "taiex_nivel", 0, "", "", False, False),
    ("Ásia (fechamento)", "ASX All Ord.", "asx_nivel", 0, "", "", False, False),
    ("Europa", "Stoxx 600 (ETF)", "stoxx600_nivel", 1, "", "", False, False),
    ("Europa", "DAX", "dax_var_pct", None, "", "", False, False),
    ("Europa", "FTSE 100", "ftse100_var_pct", None, "", "", False, False),
    ("Europa", "CAC 40", "cac40_var_pct", None, "", "", False, False),
    ("Europa", "FTSE MIB", "ftse_mib_var_pct", None, "", "", False, False),
    ("Futuros EUA", "S&P 500 futuro", "sp_fut_nivel", 0, "", "", False, False),
    ("Futuros EUA", "Nasdaq futuro", "nasdaq_fut_nivel", 0, "", "", False, False),
    ("Futuros EUA", "Dow futuro", "dow_fut_nivel", 0, "", "", False, False),
    ("EUA (fechamento anterior)", "S&P 500", "sp500_nivel", 0, "", "", False, False),
    ("EUA (fechamento anterior)", "Nasdaq", "nasdaq_nivel", 0, "", "", False, False),
    ("EUA (fechamento anterior)", "VIX", "vix_nivel", 1, "", "", True, False),
    ("Juros EUA", "UST 5a", "ust_5y", 2, "", "%", True, True),
    ("Juros EUA", "UST 10a", "ust_10y", 2, "", "%", True, True),
    ("Juros EUA", "UST 30a", "ust_30y", 2, "", "%", True, True),
    ("Commodities", "Petróleo Brent", "brent_usd", 2, "US$ ", "", False, False),
    ("Commodities", "Petróleo WTI", "wti_usd", 2, "US$ ", "", False, False),
    ("Commodities", "Ouro", "ouro_usd", 0, "US$ ", "", False, False),
    ("Câmbio global", "EUR/USD", "eurusd", 4, "", "", False, False),
    ("Câmbio global", "GBP/USD", "gbpusd", 4, "", "", False, False),
    ("Câmbio global", "USD/JPY", "usdjpy", 2, "", "", False, False),
    ("Câmbio global", "USD/CNY", "usdcny", 4, "", "", False, False),
]


def _world_cell(frame: pd.DataFrame, column: str):
    """(valor, variação, data_ref) da última observação não nula da coluna."""
    if frame.empty or column not in frame.columns:
        return None, None, None
    values = pd.to_numeric(frame[column], errors="coerce")
    valid = frame[values.notna()]
    if valid.empty:
        return None, None, None
    row = valid.iloc[-1]
    base = column
    for suffix in ("_nivel", "_usd", "_var_pct"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    ref = row.get(f"{base}_data_ref")
    if ref is None or (isinstance(ref, float) and math.isnan(ref)):
        ref = row.get("data")
    if column.endswith("_var_pct"):
        variation = float(row[column])
        return None, variation, ref
    var_column = f"{base}_var_pp" if base.startswith("ust_") else f"{base}_var_pct"
    variation = _num(row.get(var_column)) if var_column in frame.columns else None
    return float(row[column]), variation, ref


def overnight_rows(root: Path, *, today=None) -> list[dict]:
    """Overnight global completo a partir de mercados_globais (70 colunas).

    Cada linha carrega a data de referência própria e a idade em dias:
    snapshot de coleta não é tempo real e a tela precisa dizer isso.
    Linha sem observação não entra (ausência declarada no painel).
    """
    frame = term._world_frame(root)
    if frame.empty:
        return []
    today_ts = pd.Timestamp(today).normalize() if today is not None else pd.Timestamp.now().normalize()
    rows = []
    for group, label, column, decimals, prefix, suffix, up_is_bad, var_pp in _WORLD_SPECS:
        value, variation, ref = _world_cell(frame, column)
        if value is None and variation is None:
            continue
        ref_ts = pd.to_datetime(ref, errors="coerce")
        age = int((today_ts - ref_ts.normalize()).days) if pd.notna(ref_ts) else None
        rows.append({
            "group": group,
            "label": label,
            "value": (prefix + term.fmt_br(value, decimals, suffix)) if value is not None else "— só variação",
            "variation": variation,
            "variation_text": (
                term.fmt_br(variation, 2, " p.p." if var_pp else "%", signed=True)
                if variation is not None else "—"
            ),
            "tone": term._tone(variation, up_is_bad=up_is_bad),
            "ref": ref_ts.strftime("%d/%m/%Y") if pd.notna(ref_ts) else "—",
            "age_days": age,
        })
    return rows


def overnight_reading(rows: list[dict]) -> str | None:
    """Uma frase de leitura do overnight (interpretação por regras).

    Só afirma direção quando há sinal conjunto (futuros EUA + VIX);
    sem isso, devolve None e a tela mostra só os números.
    """
    by_label = {row["label"]: row for row in rows}
    fut = [by_label[k]["variation"] for k in ("S&P 500 futuro", "Nasdaq futuro")
           if k in by_label and by_label[k]["variation"] is not None]
    vix = by_label.get("VIX", {}).get("variation")
    ust = by_label.get("UST 10a", {}).get("variation")
    if not fut:
        return None
    avg = sum(fut) / len(fut)
    if avg >= 0.3 and (vix is None or vix <= 0):
        mood = "vento externo favorável ao risco"
    elif avg <= -0.3 and (vix is None or vix >= 0):
        mood = "vento externo de aversão a risco"
    else:
        mood = "vento externo misto/sem direção clara"
    fut_ref = next((by_label[k]["ref"] for k in ("S&P 500 futuro", "Nasdaq futuro")
                    if k in by_label), None)
    parts = [f"Futuros EUA {term.fmt_br(avg, 2, '%', signed=True)} em média"
             + (f" (ref. {fut_ref})" if fut_ref else "") + f": {mood}"]
    if vix is not None:
        parts.append(f"VIX {term.fmt_br(vix, 2, '%', signed=True)}")
    if ust is not None:
        parts.append(f"UST 10a {term.fmt_br(ust, 2, ' p.p.', signed=True)}")
    return " · ".join(parts) + " (snapshot da coleta, não tempo real)."


# ------------------------------------------------- fechamento anterior BR
def brazil_close_rows(root: Path, approved: set[str]) -> list[dict]:
    """Fechamento anterior do Brasil: o que mudou desde o último pregão."""
    rows = []

    def series_row(label, source, relative, *, decimals=2, suffix="", prefix="",
                   delta_mode="pct", up_is_bad=False):
        if source not in approved:
            rows.append({"label": label, "value": "—", "change": "fora da leitura aprovada",
                         "tone": "", "ref": "—"})
            return
        frame = term._series(root, relative)
        if frame.empty:
            rows.append({"label": label, "value": "—", "change": "sem dado na base",
                         "tone": "", "ref": "—"})
            return
        last, previous = frame.iloc[-1], frame.iloc[-2] if len(frame) >= 2 else None
        value = float(last["valor"])
        delta = None
        if previous is not None and float(previous["valor"]) != 0:
            delta = ((value / float(previous["valor"]) - 1) * 100 if delta_mode == "pct"
                     else value - float(previous["valor"]))
        change = (term.fmt_br(delta, 2, "%" if delta_mode == "pct" else " p.p.", signed=True)
                  + " vs pregão anterior") if delta is not None else "—"
        rows.append({
            "label": label,
            "value": prefix + term.fmt_br(value, decimals, suffix),
            "change": change,
            "tone": term._tone(delta, up_is_bad=up_is_bad),
            "ref": pd.Timestamp(last["data"]).strftime("%d/%m/%Y"),
            "raw_value": value,
            "raw_delta_pct": delta if delta_mode == "pct" else None,
        })

    series_row("Ibovespa", term.SRC_IBOV, "data/curto_prazo/ibovespa_ipea.csv", decimals=0)
    series_row("Dólar PTAX venda", term.SRC_PTAX, "data/curto_prazo/ptax_venda.csv",
               decimals=4, prefix="R$ ", up_is_bad=True)
    # Curva ANBIMA: vértices hoje vs pregão anterior (delta_day_bp)
    curve = term.curve_data(root) if term.SRC_CURVAS in approved else None
    if curve:
        for vertex in curve["vertices"]:
            if vertex["years"] not in (2, 5, 10):
                continue
            delta = vertex.get("delta_day_bp")
            rows.append({
                "label": f"Prefixada {vertex['years']}a (ANBIMA)",
                "value": term.fmt_br(vertex["rate"], 2, "% a.a."),
                "change": (term.fmt_br(delta, 0, " bp", signed=True) + " vs pregão anterior"
                           if delta is not None else "—"),
                "tone": term._tone(delta, up_is_bad=True),
                "ref": curve["date"].strftime("%d/%m/%Y"),
            })
            if vertex["years"] == 5 and vertex.get("real") is not None:
                real_delta = vertex.get("real_delta_day_bp")
                rows.append({
                    "label": "IPCA+ 5a (ANBIMA)",
                    "value": term.fmt_br(vertex["real"], 2, "% a.a. real"),
                    "change": (term.fmt_br(real_delta, 0, " bp", signed=True) + " vs pregão anterior"
                               if real_delta is not None else "—"),
                    "tone": term._tone(real_delta, up_is_bad=True),
                    "ref": curve["date"].strftime("%d/%m/%Y"),
                })
    else:
        rows.append({"label": "Curva ANBIMA", "value": "—",
                     "change": "fora da leitura aprovada", "tone": "", "ref": "—"})
    return rows


# ------------------------------------------------------- régua juro real
def _cdi_real_history(root: Path) -> list[float]:
    """Juro real ex-post (CDI 12m × IPCA 12m) mês a mês, p/ percentil."""
    cdi = term._series(root, "data/curto_prazo/cdi_diario.csv")
    ipca12 = term.ipca_12m_series(root)
    if cdi.empty or ipca12.empty:
        return []
    cdi = cdi.copy()
    cdi["mes"] = cdi["data"].dt.to_period("M")
    monthly_factor = (1 + cdi["valor"] / 100).groupby(cdi["mes"]).prod()
    cdi12 = (monthly_factor.rolling(12, min_periods=12).apply(lambda w: w.prod(), raw=True) - 1) * 100
    ipca12 = ipca12.copy()
    ipca12["mes"] = ipca12["data"].dt.to_period("M")
    merged = pd.DataFrame({"cdi12": cdi12}).join(
        ipca12.set_index("mes")["valor"].rename("ipca12"), how="inner").dropna()
    return [r for r in (real_rate_fisher(c, i) for c, i in zip(merged["cdi12"], merged["ipca12"]))
            if r is not None]


def tesouro_rate_ruler(path, *, kind_label="Tesouro IPCA+", target_years=5) -> dict | None:
    """Taxa atual do título ~5a vs faixa/percentil dos últimos 12 meses.

    Usa o histórico integral já coletado (só tipo/vencimento/data/taxa,
    em chunks). Mesmo título (tipo+vencimento) ao longo do tempo — sem
    misturar vencimentos. Sem histórico suficiente, devolve None.
    """
    path = Path(path)
    if not path.exists():
        return None
    cols = ["Tipo Titulo", "Data Vencimento", "Data Base", "Taxa Compra Manha"]
    frames = []
    try:
        for chunk in pd.read_csv(path, usecols=cols, chunksize=40_000):
            chunk = chunk[chunk["Tipo Titulo"] == kind_label]
            if not chunk.empty:
                frames.append(chunk)
    except Exception:
        return None
    if not frames:
        return None
    frame = pd.concat(frames, ignore_index=True)
    frame["Data Base"] = pd.to_datetime(frame["Data Base"], dayfirst=True, errors="coerce")
    frame["Data Vencimento"] = pd.to_datetime(frame["Data Vencimento"], dayfirst=True, errors="coerce")
    frame["Taxa Compra Manha"] = pd.to_numeric(frame["Taxa Compra Manha"], errors="coerce")
    frame = frame.dropna(subset=["Data Base", "Data Vencimento", "Taxa Compra Manha"])
    if frame.empty:
        return None
    last_date = frame["Data Base"].max()
    last_day = frame[frame["Data Base"] == last_date].copy()
    last_day["prazo"] = (last_day["Data Vencimento"] - last_date).dt.days / 365.25
    last_day = last_day[last_day["prazo"] > 1]
    if last_day.empty:
        return None
    chosen = last_day.iloc[(last_day["prazo"] - target_years).abs().argsort().iloc[0]]
    history = frame[(frame["Data Vencimento"] == chosen["Data Vencimento"])
                    & (frame["Data Base"] > last_date - pd.DateOffset(months=12))]
    history = history.sort_values("Data Base").drop_duplicates("Data Base", keep="last")
    if len(history) < 60:
        return None
    rates = history["Taxa Compra Manha"].tolist()
    current = float(chosen["Taxa Compra Manha"])
    month_ago = history[history["Data Base"] <= last_date - pd.Timedelta(days=25)]
    return {
        "label": f"{kind_label} {chosen['Data Vencimento']:%Y}",
        "vencimento": chosen["Data Vencimento"],
        "prazo_anos": float(chosen["prazo"]),
        "taxa": current,
        "ref": last_date,
        "min_12m": float(min(rates)),
        "max_12m": float(max(rates)),
        "percentil_12m": percentile_rank(rates, current),
        "delta_1m_bp": (current - float(month_ago.iloc[-1]["Taxa Compra Manha"])) * 100
                       if not month_ago.empty else None,
        "obs": len(history),
    }


def real_rate_ruler(root: Path, approved: set[str], data: dict) -> list[dict]:
    """Linhas da régua do juro real: nível + onde está na história."""
    lines = []
    selic = _num((data.get("selic") or {}).get("valor"))
    if term.SRC_FOCUS in approved and selic is not None:
        extra = term.focus_extra(root)
        if extra["ipca_12m_ahead"] is not None:
            ex_ante = real_rate_fisher(selic, extra["ipca_12m_ahead"])
            lines.append({
                "label": "Juro real ex-ante (Selic × Focus IPCA 12m à frente)",
                "value": term.fmt_br(ex_ante, 2, "% a.a."),
                "ruler": (f"Selic {term.fmt_br(selic, 2, '%')} · expectativa Focus "
                          f"{term.fmt_br(extra['ipca_12m_ahead'], 2, '%')} — expectativa, não observado"),
            })
    ipca12 = _num((data.get("ipca") or {}).get("acum_12m"))
    if term.SRC_CDI in approved and ipca12 is not None:
        from paineis_rodada2 import cdi_accumulated_12m
        accumulated = cdi_accumulated_12m(term._series(root, "data/curto_prazo/cdi_diario.csv"))
        if accumulated:
            ex_post = real_rate_fisher(accumulated["valor"], ipca12)
            history = _cdi_real_history(root)
            # percentil com <24 meses é precisão falsa: só exibe com história mínima
            pct = percentile_rank(history, ex_post) if len(history) >= 24 else None
            ruler = f"CDI 12m {term.fmt_br(accumulated['valor'], 2, '%')} × IPCA 12m {term.fmt_br(ipca12, 2, '%')}"
            if pct is not None:
                ruler += (f" · percentil {term.fmt_br(pct, 0)} da história mensal disponível "
                          f"({len(history)} meses) — régua, não previsão")
            lines.append({"label": "Juro real ex-post (CDI 12m × IPCA 12m)",
                          "value": term.fmt_br(ex_post, 2, "% a.a."), "ruler": ruler})
    curve = term.curve_data(root) if term.SRC_CURVAS in approved else None
    if curve:
        vertex5 = next((v for v in curve["vertices"] if v["years"] == 5), None)
        if vertex5 and vertex5.get("real") is not None:
            lines.append({
                "label": "IPCA+ 5a de mercado (curva ANBIMA)",
                "value": term.fmt_br(vertex5["real"], 2, "% a.a. real"),
                "ruler": (f"breakeven Fisher 5a {term.fmt_br(vertex5.get('breakeven'), 2, '%')} "
                          f"· curva de {curve['date']:%d/%m/%Y} · preço de mercado com prêmio de prazo"),
            })
    if term.SRC_TESOURO in approved:
        for kind in ("Tesouro IPCA+", "Tesouro Prefixado"):
            ruler_data = tesouro_rate_ruler(
                root / "data/curvas_tesouro/tesouro_direto/tesouro_direto_bruto.csv",
                kind_label=kind)
            if ruler_data:
                pct_text = (f"percentil {term.fmt_br(ruler_data['percentil_12m'], 0)} em 12m · "
                            if ruler_data["percentil_12m"] is not None else "")
                delta_text = (f" · {term.fmt_br(ruler_data['delta_1m_bp'], 0, ' bp', signed=True)} em ~1 mês"
                              if ruler_data["delta_1m_bp"] is not None else "")
                lines.append({
                    "label": f"{ruler_data['label']} (prazo {term.fmt_br(ruler_data['prazo_anos'], 1)}a)",
                    "value": term.fmt_br(ruler_data["taxa"], 2, "% a.a."),
                    "ruler": (f"faixa 12m {term.fmt_br(ruler_data['min_12m'], 2, '%')}–"
                              f"{term.fmt_br(ruler_data['max_12m'], 2, '%')} · {pct_text}"
                              f"{ruler_data['obs']} pregões{delta_text} · taxa de compra Tesouro Direto "
                              f"de {ruler_data['ref']:%d/%m/%Y}"),
                })
    return lines


# ------------------------------------------------------------ Focus extra
def focus_openings(root: Path) -> list[str]:
    """Aberturas e horizonte longo do Focus já coletados e fora da tela."""
    frame = term._focus_annual_frame(root, "data/expectativas/focus_expectativas_anuais.csv")
    if frame.empty:
        return []
    year = int(frame["Data"].max().year)
    lines = []
    openings = []
    # Aberturas vêm como Indicador próprio no Olinda (detalhe vazio):
    # "IPCA Administrados", "IPCA Livres", "IPCA Serviços".
    for label, indicator in (("administrados", "IPCA Administrados"),
                             ("livres", "IPCA Livres"), ("serviços", "IPCA Serviços")):
        subset = frame[(frame["Indicador"] == indicator)
                       & (frame["ano_ref"] == year)].sort_values("Data", kind="stable")
        if not subset.empty:
            openings.append(f"{label} {term.fmt_br(float(subset.iloc[-1]['Mediana']), 2, '%')}")
    if openings:
        lines.append(f"IPCA {year} por abertura (Focus): " + " · ".join(openings))
    long_horizon = []
    for label, indicator in (("IPCA", "IPCA"), ("Selic", "Selic")):
        values = []
        for target_year in (year + 2, year + 3, year + 4):
            value = term._focus_annual_last(frame, indicator, target_year)
            values.append(f"{target_year} {term.fmt_br(value, 2, '%')}" if value is not None else f"{target_year} —")
        long_horizon.append(f"{label} " + " · ".join(values))
    if long_horizon:
        lines.append("Focus horizonte longo: " + " | ".join(long_horizon))
    return lines


# ---------------------------------------------- tradução por perfil/classe
_PROFILE_CLASSES = {
    "Conservador (renda fixa)": ["Pós-fixados", "Tesouro IPCA+", "Prefixados"],
    "Moderado": ["Pós-fixados", "Tesouro IPCA+", "Crédito privado", "Bolsa brasileira", "Dólar e exterior"],
    "Arrojado / exterior": ["Bolsa brasileira", "Dólar e exterior", "Fundos imobiliários", "Prefixados"],
}


def profile_translation(allocation: list[dict]) -> list[dict]:
    """Tradução por perfil a partir da leitura por classe (sem ativo)."""
    by_class = {str(item.get("asset_class")): item for item in allocation or []}
    out = []
    for profile, classes in _PROFILE_CLASSES.items():
        parts = []
        for name in classes:
            item = by_class.get(name)
            if item:
                parts.append(f"{name}: {item.get('stance')}")
        if parts:
            out.append({"profile": profile, "reading": " · ".join(parts)})
    return out


# ------------------------------------------------------ conversa pronta
# Voz: assessor de alta renda escrevendo para um cliente que ele conhece.
# Curto, uma ideia por mensagem, número com data, tradução para o perfil
# sem recomendar ativo. Nada de jargão interno ("regime", "stance"),
# nada de bullet de relatório, fonte/disclaimer só na última linha.
# O cenário do dia escolhe a abertura: dado novo > semana de Copom/Focus
# > queda > alta/alívio > dia calmo. Sem fato, a frase não entra.


def _signed_pct_from(text) -> float | None:
    """Variação assinada de um fato legado em texto ("+0,87% vs pregão")."""
    if not text:
        return None
    match = re.search(r"([+-]\d+[,.]\d+)\s*%", str(text))
    return float(match.group(1).replace(",", ".")) if match else None


def _fact_num(facts: dict, key: str, legacy_key: str | None = None) -> float | None:
    value = _num(facts.get(key))
    if value is None and legacy_key:
        value = _signed_pct_from(facts.get(legacy_key))
    return value


def client_scenario(facts: dict) -> str:
    """Cenário do dia p/ escolher a abertura (exportador e testes usam).

    ``facts["scenario"]`` força o cenário (exemplo/preview); senão vale a
    leitura: dado novo relevante, evento Copom/Focus próximo, maior
    movimento do fechamento (Ibovespa/dólar), ou dia calmo.
    """
    forced = str(facts.get("scenario") or "").strip().lower()
    if forced in ("dado_novo", "copom_focus", "queda", "alta", "calmo"):
        return forced
    if facts.get("new_data"):
        return "dado_novo"
    # Focus é rotina semanal: só vira cenário se sinalizado (event_kind);
    # Copom na agenda, sim, muda a conversa da semana.
    if "copom" in str(facts.get("agenda") or "").lower() or \
            str(facts.get("event_kind") or "").lower() in ("copom", "focus"):
        return "copom_focus"
    ibov_var = _fact_num(facts, "ibov_var_pct", "ibov")
    ptax_var = _fact_num(facts, "ptax_var_pct", "ptax")
    if (ibov_var is not None and ibov_var <= -0.8) or (ptax_var is not None and ptax_var >= 0.8):
        return "queda"
    if (ibov_var is not None and ibov_var >= 0.8) or (ptax_var is not None and ptax_var <= -0.8):
        return "alta"
    return "calmo"


def _pct(value, decimals=2, signed=False) -> str:
    return term.fmt_br(value, decimals, "%", signed=signed)


def _join_bits(bits: list[str]) -> str:
    bits = [b for b in bits if b]
    if len(bits) <= 1:
        return "".join(bits)
    return ", ".join(bits[:-1]) + " e " + bits[-1]


def conversation_texts(facts: dict) -> dict[str, str]:
    """Textos copiáveis por perfil + reunião + pergunta de abertura.

    ``facts`` só traz números já exibidos na tela (com data/fonte);
    campo ausente simplesmente não entra na frase — nunca é inventado.
    Aceita os fatos legados em texto (``ibov``/``ptax``/``pre5``/
    ``overnight``/``focus``/``real_rate``/``agenda``/``regime``) e os
    estruturados opcionais do front novo: ``selic``, ``ipca12``,
    ``ibov_nivel``/``ibov_var_pct``/``ibov_ref``, ``ptax_nivel``/
    ``ptax_var_pct``/``ptax_ref``, ``diferencial_bp``/``diferencial_ref``,
    ``new_data`` (frase com número+data) e ``event_kind``.
    ``[nome]`` é o espaço do nome do cliente: o assessor troca antes
    de enviar — mensagem sem nome é mensagem de robô.
    """
    date_label = facts.get("date_label") or ""
    agenda = facts.get("agenda")
    scenario = client_scenario(facts)
    selic = _num(facts.get("selic"))
    ipca12 = _num(facts.get("ipca12"))
    ibov_var = _fact_num(facts, "ibov_var_pct", "ibov")
    ptax_var = _fact_num(facts, "ptax_var_pct", "ptax")
    ibov_nivel = _num(facts.get("ibov_nivel"))
    ptax_nivel = _num(facts.get("ptax_nivel"))
    diferencial = _num(facts.get("diferencial_bp"))

    # --- frases de fato (só entram se o número veio) ---
    market_bits = []
    if ibov_var is not None:
        bit = f"Ibovespa {_pct(ibov_var, signed=True)}"
        if ibov_nivel is not None:
            bit += f" ({term.fmt_br(ibov_nivel, 0)} pontos"
            bit += f", {facts['ibov_ref']})" if facts.get("ibov_ref") else ")"
        elif facts.get("ibov_ref"):
            bit += f" ({facts['ibov_ref']})"
        market_bits.append(bit)
    if ptax_var is not None:
        bit = "dólar PTAX "
        bit += f"R$ {term.fmt_br(ptax_nivel, 4)} " if ptax_nivel is not None else ""
        bit += f"({_pct(ptax_var, signed=True)}"
        bit += f", {facts['ptax_ref']})" if facts.get("ptax_ref") else ")"
        market_bits.append(bit)
    if not market_bits:  # legado: usa o texto já formatado pela tela
        market_bits = [b for b in (facts.get("ibov"), facts.get("ptax")) if b]
    market = _join_bits(market_bits)

    carry_bits = []
    if selic is not None:
        carry_bits.append(f"Selic em {_pct(selic)} a.a." + (f" ({date_label})" if date_label else ""))
    if ipca12 is not None:
        carry_bits.append(f"IPCA de {_pct(ipca12)} em 12 meses")
    carry = _join_bits(carry_bits)
    spread_pp = (selic - ipca12) if (selic is not None and ipca12 is not None) else None
    real = facts.get("real_rate")

    agenda_sentence = f"O próximo dado que pode mexer com essa leitura sai em {agenda}." \
        if agenda and re.match(r"^\d{2}/\d{2}", str(agenda)) else \
        (f"O próximo dado que pode mexer com essa leitura é {agenda}." if agenda else "")

    source_line = "Fontes: BCB, IBGE e B3, nos fechamentos citados. Informativo, sem recomendação."

    # --- abertura por cenário (a primeira frase é a do dia, não do template) ---
    def lead(profile: str) -> str:
        if scenario == "dado_novo":
            return f"Bom dia, [nome]. Saiu um dado que vale a sua atenção: {facts['new_data']}"
        if scenario == "copom_focus":
            when = f" — {agenda}" if agenda else ""
            return (f"Bom dia, [nome]. Esta é semana de decisão de juros{when}. "
                    "Vale separar o que é expectativa do mercado do que já aconteceu.")
        if scenario == "queda":
            mood = {"conservador": "foi dia de queda no mercado",
                    "moderado": "o mercado caiu no último fechamento",
                    "arrojado": "foi um fechamento de aversão a risco"}[profile]
            return f"Bom dia, [nome]. {mood.capitalize()}" + (f": {market}." if market else ".")
        if scenario == "alta":
            mood = {"conservador": "o mercado respirou no último fechamento",
                    "moderado": "o último fechamento foi de alívio",
                    "arrojado": "o último fechamento foi favorável a risco"}[profile]
            return f"Bom dia, [nome]. {mood.capitalize()}" + (f": {market}." if market else ".")
        return ("Bom dia, [nome]. Sem manchete nova hoje — e, para a sua carteira, "
                "isso também é informação: nada mudou no essencial desde o último fechamento"
                + (f" ({market})" if market else "") + ".")

    # --- tradução por perfil (o que significa, sem recomendar ativo) ---
    def translation(profile: str) -> str:
        if profile == "conservador":
            if scenario == "queda":
                text = ("Para a sua carteira, queda de bolsa não muda o que a renda fixa "
                        "contratou pagar. O que pode aparecer é oscilação no extrato de "
                        "título mais longo — é marcação a mercado, não perda contratada "
                        "para quem carrega até o vencimento.")
            elif scenario == "copom_focus":
                text = ("Para você, o que importa é o que a decisão faz com o juro que "
                        "a sua renda fixa já está pagando — expectativa de Focus não é "
                        "decisão, e a gente só mexe depois do fato, se fizer sentido.")
            else:
                text = ("Para a sua carteira, o ponto não é o movimento de um dia: é que "
                        "a renda fixa segue pagando um juro alto para quem não precisa "
                        "correr risco.")
            if carry:
                text += f" Hoje: {carry}"
                if spread_pp is not None and spread_pp > 0:
                    text += f" — quase {term.fmt_br(spread_pp, 0)} pontos acima da inflação de 12 meses"
                text += "."
            elif real:
                numero = str(real).split()[-2] + " " + str(real).split()[-1] if len(str(real).split()) >= 2 else str(real)
                text += f" O juro real esperado segue em {numero.rstrip('.')}."
            return text
        if profile == "moderado":
            if scenario == "queda":
                text = ("Numa carteira equilibrada como a sua, um dia assim não pede "
                        "decisão no susto. O que vale conferir é se a queda mexeu nos "
                        "pesos a ponto de a carteira ficar diferente do combinado.")
            elif scenario == "copom_focus":
                text = ("Na sua carteira, que mistura carrego de renda fixa com uma "
                        "parcela de risco, a semana pede paciência: o carrego continua "
                        "trabalhando enquanto a gente espera o dado, sem apostar na decisão.")
            elif scenario == "alta":
                text = ("Para a sua carteira, que mistura carrego de renda fixa com uma "
                        "parcela de risco, um dia de alívio ajuda, mas não muda o desenho: "
                        "quem sustenta o retorno continua sendo o juro, e a parcela de "
                        "risco segue no tamanho combinado.")
            else:
                text = ("Para a sua carteira, que mistura carrego de renda fixa com uma "
                        "parcela de risco, dia sem manchete é dia de deixar o carrego "
                        "trabalhar e não mexer no que está no tamanho combinado.")
            if carry:
                text += f" O pano de fundo segue o mesmo: {carry}."
            return text
        # arrojado / exterior
        if scenario == "queda":
            text = ("Para quem tem bolsa e exterior, como você, queda com dólar em "
                    "alta tem um amortecedor parcial: a parcela lá fora vale mais em "
                    "reais justamente no dia em que a bolsa daqui cai. Não é motivo "
                    "para tentar adivinhar o fundo — é a diversificação fazendo o papel dela.")
        elif scenario == "copom_focus":
            text = ("Para a sua parcela de bolsa e exterior, semana de juros aqui e "
                    "lá fora costuma trazer oscilação antes do fato. A posição é "
                    "estrutural; o que a gente evita é transformar expectativa em aposta.")
        elif scenario == "alta":
            text = ("Para quem tem bolsa e exterior, como você, dia de alívio com "
                    "dólar caindo tem os dois lados: a bolsa daqui ajuda e a parcela "
                    "lá fora devolve um pouco em reais. É o desenho funcionando, não "
                    "sinal para aumentar a mão.")
        else:
            text = ("Para quem tem bolsa e exterior, como você, dia calmo não pede "
                    "movimento: a diversificação é estrutural, não uma aposta no "
                    "próximo fechamento.")
        if diferencial is not None:
            ref = f" ({facts['diferencial_ref']})" if facts.get("diferencial_ref") else ""
            text += (f" O juro longo daqui paga {term.fmt_br(diferencial, 0)} bp acima do "
                     f"americano de 10 anos{ref}: é o prêmio que o mercado cobra pelo risco brasileiro.")
        return text

    closings = {
        ("conservador", "queda"): "Se o extrato te incomodar, me chama que eu te mostro, título a título, o que é oscilação e o que está contratado.",
        ("conservador", "copom_focus"): "Depois da decisão eu te mando o que mudou de fato — sem ruído antes da hora.",
        ("moderado", "queda"): "Quer que eu confira se os pesos saíram do combinado? Leva dois minutos e a gente decide com calma.",
        ("arrojado", "queda"): "Se quiser, a gente olha juntos quanto a parcela de fora amorteceu o dia na sua carteira.",
    }
    default_closing = {
        "conservador": "Se quiser, a gente revisa juntos se os prazos seguem casados com o que você pretende usar nos próximos anos.",
        "moderado": "Se quiser, eu te mostro como esse pano de fundo aparece na sua carteira, sem compromisso de mexer em nada.",
        "arrojado": "Se quiser, a gente revisa o tamanho da parcela de risco com esse pano de fundo — sem pressa e sem apostar no dia.",
    }

    def whatsapp(profile: str) -> str:
        parts = [lead(profile), translation(profile)]
        if agenda_sentence and scenario not in ("copom_focus", "dado_novo"):
            parts.append(agenda_sentence)
        parts.append(closings.get((profile, scenario), default_closing[profile]))
        return "\n\n".join(parts) + "\n" + source_line

    texts = {
        "WhatsApp — conservador": whatsapp("conservador"),
        "WhatsApp — moderado": whatsapp("moderado"),
        "WhatsApp — arrojado/exterior": whatsapp("arrojado"),
    }

    # --- reunião: um parágrafo que se lê em voz alta, sem lista de relatório ---
    meeting_bits = []
    if market:
        meeting_bits.append(f"o último fechamento trouxe {market}")
    if carry:
        meeting_bits.append(f"o pano de fundo é {carry}")
    if facts.get("focus"):
        meeting_bits.append(f"o Focus traz {facts['focus']} — expectativa, não fato")
    if real and not carry:
        meeting_bits.append(f"o juro real está em {real}")
    meeting = f"Para a nossa conversa de {date_label}: " if date_label else "Para a nossa conversa: "
    meeting += ("; ".join(meeting_bits) + ". ") if meeting_bits else ""
    if scenario == "queda":
        meeting += ("Num dia de queda, a minha leitura é não decidir no susto: o que "
                    "vale é conferir se os pesos saíram do combinado. ")
    meeting += ("A leitura que eu faço disso é simples: com esse nível de juro, quem não "
                "precisa correr risco continua sendo bem pago para não correr, e quem tem "
                "parcela de risco deve mantê-la no tamanho que o seu prazo e o seu sono "
                "permitem — sem transformar o movimento de um dia em decisão. ")
    if agenda_sentence:
        meeting += agenda_sentence + " "
    meeting += ("O que eu proponho a gente olhar juntos é se os prazos e os pesos da sua "
                "carteira seguem casados com os seus objetivos; qualquer mudança sai dessa "
                "conversa, não da manchete.")
    texts["Reunião (1 parágrafo + fontes)"] = meeting + "\n" + source_line

    # --- pergunta de abertura: uma só, do cenário, pronta para falar ---
    questions = {
        "queda": ("\u201cNum dia de queda como esse, o que mais te incomoda: ver o extrato "
                  "oscilar ou a sensação de estar perdendo alguma oportunidade? "
                  "A resposta muda o que a gente prioriza.\u201d"),
        "alta": ("\u201cCom o mercado respirando e o juro ainda nesse nível, você prefere "
                 "travar mais retorno com previsibilidade ou manter espaço para a "
                 "parcela de risco trabalhar?\u201d"),
        "copom_focus": ("\u201cAntes da decisão de juros, o que você espera dela — e o que "
                        "faria você mudar de ideia sobre a carteira depois que ela sair?\u201d"),
        "dado_novo": ("\u201cCom esse dado novo na mesa, mudou alguma coisa no seu prazo ou "
                      "nos planos para esse dinheiro? É isso que decide se a gente mexe.\u201d"),
        "calmo": ("\u201cSem manchete nova, a pergunta é outra: esse dinheiro continua com "
                  "o mesmo prazo e o mesmo objetivo de quando a gente montou a carteira?\u201d"),
    }
    texts["Pergunta para abrir a conversa"] = questions[scenario]
    return texts


# ------------------------------------------- núcleos/difusão e externo
_NUCLEOS = [
    ("EX0", "data/precos/nucleo_ex0.csv"),
    ("EX3", "data/precos/nucleo_ex3.csv"),
    ("MS", "data/precos/nucleo_ms.csv"),
    ("DP", "data/precos/nucleo_dp.csv"),
    ("P55", "data/precos/nucleo_p55.csv"),
]


def nucleos_rows(root: Path) -> dict | None:
    """Núcleos do IPCA + difusão (coleta SGS nova); None se ainda sem base."""
    rows = []
    ref = None
    for label, relative in _NUCLEOS:
        frame = term._series(root, relative)
        if len(frame) < 12:
            continue
        last = frame.iloc[-1]
        ref = pd.Timestamp(last["data"])
        annual = compound_monthly(frame["valor"].tail(12).tolist())
        mm3 = compound_monthly(frame["valor"].tail(3).tolist())
        mm3_annualized = ((1 + mm3 / 100) ** 4 - 1) * 100 if mm3 is not None else None
        rows.append({
            "label": label,
            "month": term.fmt_br(float(last["valor"]), 2, "%"),
            "annual": term.fmt_br(annual, 2, "%"),
            "mm3_annualized": term.fmt_br(mm3_annualized, 2, "%"),
        })
    if not rows:
        return None
    difusao = term._series(root, "data/precos/ipca_difusao.csv")
    difusao_text = None
    if not difusao.empty:
        last = difusao.iloc[-1]
        difusao_text = (f"difusão {term.fmt_br(float(last['valor']), 1, '%')} dos subitens em alta "
                        f"({pd.Timestamp(last['data']):%m/%Y})")
    return {"rows": rows, "ref": ref, "difusao": difusao_text}


def externo_rows(root: Path) -> list[dict]:
    """Externo realizado (SGS): TC e IDP 12m, reservas; vazio sem base."""
    out = []
    for label, relative in (
        ("Transações correntes 12m", "data/setor_externo/transacoes_correntes_usd.csv"),
        ("Investimento direto no país 12m", "data/setor_externo/idp_usd.csv"),
    ):
        frame = term._series(root, relative)
        if len(frame) >= 12:
            total_bi = float(frame["valor"].tail(12).sum()) / 1000
            out.append({
                "label": label,
                "value": f"US$ {term.fmt_br(total_bi, 1, ' bi')}",
                "ref": pd.Timestamp(frame.iloc[-1]["data"]).strftime("%m/%Y"),
            })
    reservas = term._series(root, "data/setor_externo/reservas_internacionais_usd.csv")
    if not reservas.empty:
        last = reservas.iloc[-1]
        out.append({
            "label": "Reservas internacionais (liquidez)",
            "value": f"US$ {term.fmt_br(float(last['valor']) / 1000, 1, ' bi')}",
            "ref": pd.Timestamp(last["data"]).strftime("%m/%Y"),
        })
    return out
