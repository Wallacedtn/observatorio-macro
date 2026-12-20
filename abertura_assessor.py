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
                           if delta is not None else "sem curva do pregão anterior na base"),
                "tone": term._tone(delta, up_is_bad=True),
                "ref": curve["date"].strftime("%d/%m/%Y"),
            })
            if vertex["years"] == 5 and vertex.get("real") is not None:
                real_delta = vertex.get("real_delta_day_bp")
                rows.append({
                    "label": "IPCA+ 5a (ANBIMA)",
                    "value": term.fmt_br(vertex["real"], 2, "% a.a. real"),
                    "change": (term.fmt_br(real_delta, 0, " bp", signed=True) + " vs pregão anterior"
                               if real_delta is not None else "sem curva do pregão anterior na base"),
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
def conversation_texts(facts: dict) -> dict[str, str]:
    """Textos copiáveis por perfil + reunião + pergunta de abertura.

    ``facts`` só traz números já exibidos na tela (com data/fonte);
    campo ausente simplesmente não entra na frase — nunca é inventado.
    """
    date_label = facts.get("date_label") or ""
    regime = facts.get("regime")
    overnight = facts.get("overnight")
    close_bits = [b for b in (facts.get("ibov"), facts.get("ptax"), facts.get("pre5")) if b]
    agenda = facts.get("agenda")
    focus = facts.get("focus")
    real = facts.get("real_rate")

    def base_lines(profile_angle: str) -> list[str]:
        lines = [f"Bom dia! Leitura rápida do cenário ({date_label}):"]
        if regime:
            lines.append(f"• Regime: {regime}.")
        if overnight:
            lines.append(f"• Exterior: {overnight}")
        if close_bits:
            lines.append("• Fechamento anterior: " + " · ".join(close_bits) + ".")
        lines.append(f"• Para o seu perfil: {profile_angle}")
        if agenda:
            lines.append(f"• No radar: {agenda}.")
        lines.append("Quer que eu detalhe o que isso significa para a sua carteira?")
        lines.append(f"Fontes: BCB, IBGE, ANBIMA, Tesouro Nacional e mercados globais (fechamento/snapshot, sem tempo real). {DISCLAIMER}")
        return lines

    texts = {
        "WhatsApp — conservador": "\n".join(base_lines(
            "o carrego da renda fixa segue sendo o centro da conversa"
            + (f" (juro real {real})" if real else "")
            + "; oscilação de preço em título longo é marcação a mercado — quem leva ao vencimento recebe o contratado.")),
        "WhatsApp — moderado": "\n".join(base_lines(
            "equilíbrio entre carrego de renda fixa e risco diversificado; o que muda a leitura é o próximo dado da agenda, não o ruído do dia.")),
        "WhatsApp — arrojado/exterior": "\n".join(base_lines(
            "bolsa e exterior dependem do vento global e do juro americano; diversificação segue estrutural, sem apostar o dia.")),
    }
    meeting = [f"Resumo para reunião — {date_label} (Observatório Macro)"]
    if regime:
        meeting.append(f"Regime: {regime}.")
    if overnight:
        meeting.append(f"Exterior: {overnight}")
    if close_bits:
        meeting.append("Fechamento anterior: " + " · ".join(close_bits) + ".")
    if focus:
        meeting.append(f"Expectativas (Focus/BCB): {focus}.")
    if real:
        meeting.append(f"Juro real: {real}.")
    if agenda:
        meeting.append(f"Próximo catalisador: {agenda}.")
    meeting.append("Leitura por classe é interpretação por regras sobre dados públicos, sem recomendação de ativo; pesos dependem de perfil, objetivos, prazo e liquidez.")
    meeting.append(f"Fontes: BCB, IBGE, ANBIMA, Tesouro Nacional, Yahoo/FRED (mercados globais). {DISCLAIMER}")
    texts["Reunião (1 parágrafo + fontes)"] = "\n".join(meeting)
    texts["Pergunta para abrir a conversa"] = (
        "Pergunta de abertura: \"Com o cenário de hoje"
        + (f" ({regime.lower()})" if regime else "")
        + ", o que mais te preocupa: a oscilação de curto prazo ou o retorno real da carteira no seu prazo? "
        "A resposta muda o que a gente prioriza.\""
    )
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
