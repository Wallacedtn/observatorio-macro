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


# ------------------------------------------------------- variação semanal
def week_change(pairs, *, mode: str = "pct") -> dict | None:
    """Variação vs observação de ~7 dias atrás (última até a data-alvo).

    ``pairs``: [(data, valor)] em qualquer ordem; duplicatas de data
    (snapshot repetido da coleta) valem pela última. A base precisa
    estar entre 7 e 11 dias antes da última observação — fora disso,
    devolve None e quem exibe declara a ausência, sem estimar semana
    com observação velha demais.
    """
    by_date: dict = {}
    for date, value in pairs or []:
        stamp = pd.to_datetime(date, errors="coerce")
        number = _num(value)
        if pd.notna(stamp) and number is not None:
            by_date[pd.Timestamp(stamp).normalize()] = number
    if len(by_date) < 2:
        return None
    dates = sorted(by_date)
    last_date, last = dates[-1], by_date[dates[-1]]
    target = last_date - pd.Timedelta(days=7)
    candidates = [d for d in dates
                  if target - pd.Timedelta(days=4) <= d <= target]
    if not candidates:
        return None
    base_date = candidates[-1]
    base = by_date[base_date]
    if mode == "pct":
        if base == 0:
            return None
        delta = (last / base - 1) * 100
    elif mode == "bp":
        delta = (last - base) * 100
    else:  # pp
        delta = last - base
    return {"delta": delta, "base_date": base_date, "last_date": last_date,
            "base": base, "last": last}


def week_text(pairs, *, mode: str = "pct", decimals: int = 2,
              suffix: str = "%") -> tuple[str, float | None]:
    """Texto rotulado da semana; ausência declarada quando não há base."""
    result = week_change(pairs, mode=mode)
    if result is None:
        return ("semana indisponível na base "
                "(sem observação de ~7 dias atrás)"), None
    text = (term.fmt_br(result["delta"], decimals, suffix, signed=True)
            + f" na semana (vs {result['base_date']:%d/%m})")
    return text, result["delta"]


# ------------------------------------------- notícia: relevância e impacto
# Regras transparentes por tema (palavra-chave no título/resumo). A leitura
# por posição descreve o canal ("se vier mais forte, tende a..."), nunca
# afirma a direção do fato nem recomenda ativo: a direção só entra quando
# o próprio título/resumo da fonte a traz.
_NEWS_RULES = [
    ("inflacao",
     r"ipca|inpc|igp|inflacao|inflation|consumer prices|\bcpi\b|\bhicp\b"
     r"|precos ao consumidor|wage tracker|salarios|nucleos de inflacao",
     "Inflação mexe com a expectativa de juros: acima do esperado, o "
     "banco central demora a aliviar; abaixo, abre espaço para juro menor.",
     [("pós-fixado", "inflação forte tende a manter a Selic alta e o "
       "rendimento perto dela; inflação fraca abre caminho para a Selic cair."),
      ("pré-fixado", "inflação acima do esperado eleva a taxa (preço cai "
       "no extrato); abaixo do esperado, a taxa tende a cair (preço sobe)."),
      ("IPCA+", "a correção pela inflação aumenta, mas a taxa real pode "
       "subir junto e baixar o preço antes do vencimento."),
      ("bolsa", "inflação forte aperta margem e mantém o juro alto; "
       "inflação em queda alivia os dois canais."),
      ("câmbio", "inflação persistente corrói o real e costuma "
       "pressionar o dólar no médio prazo.")]),
    ("juros_bc",
     r"copom|selic|banco central|central bank|politica monetaria|monetary policy"
     r"|\bfed\b|fomc|\bbce\b|\becb\b|bank rate|interest rate|taxa de juros|decisao de juros",
     "Banco central muda a expectativa de juros, e é o juro que precifica "
     "renda fixa, bolsa e câmbio ao mesmo tempo.",
     [("pós-fixado", "segue a Selic/CDI: juro alto por mais tempo mantém "
       "o rendimento alto; juro caindo reduz o rendimento daqui para frente."),
      ("pré-fixado", "expectativa de juro alto por mais tempo eleva a taxa "
       "(preço cai no extrato); alívio esperado faz o inverso."),
      ("IPCA+", "a taxa real oscila com a expectativa de juro: expectativa "
       "maior eleva a taxa e baixa o preço no extrato."),
      ("bolsa", "juro alto por mais tempo pesa no valor das empresas e no "
       "crédito; sinal de alívio costuma ajudar."),
      ("câmbio", "juro aqui bem acima do lá fora tende a segurar o dólar; "
       "estreitar a diferença pressiona o câmbio.")]),
    ("fiscal",
     r"fiscal|divida|deficit|superavit|arrecadacao|receita federal|orcamento"
     r"|arcabouco|imposto|tribut|gasto publico|resultado primario",
     "Conta pública mexe com a confiança: dívida subindo rápido faz o "
     "mercado cobrar juro maior pelo prazo longo.",
     [("pós-fixado", "menos exposto no curto prazo: rende perto da Selic "
       "enquanto ela estiver alta."),
      ("pré-fixado", "piora fiscal eleva a taxa longa (preço cai no "
       "extrato); melhora fiscal faz o contrário."),
      ("IPCA+", "a taxa real longa também sobe com prêmio fiscal maior, "
       "baixando o preço de quem tem prazo longo."),
      ("bolsa", "juro longo maior e incerteza fiscal pesam nas empresas "
       "ligadas ao ciclo doméstico."),
      ("câmbio", "desconfiança fiscal pressiona o dólar; consolidação "
       "das contas tende a aliviar.")]),
    ("credito",
     r"credito|inadimpl|emprestimo|financiamento|spread bancario",
     "Crédito mostra se famílias e empresas estão pagando: atraso subindo "
     "aperta consumo e lucro de quem empresta.",
     [("bolsa", "bancos e varejo sentem primeiro: atraso maior vira "
       "provisão e venda menor."),
      ("pré-fixado", "crédito piorando pode antecipar alívio de juros lá "
       "na frente, mas eleva o prêmio de risco agora."),
      ("pós-fixado", "o rendimento segue a Selic; o cuidado é o emissor "
       "do título, não a taxa.")]),
    ("atividade_emprego",
     r"\bpib\b|\bgdp\b|atividade|industria|producao industrial|varejo|servicos"
     r"|emprego|desemprego|desocupacao|unemployment|jobs|ibc-br|pmi|consumo",
     "Atividade e emprego dizem se a economia acelera ou freia, o que muda "
     "lucro das empresas e a pressa do banco central.",
     [("bolsa", "atividade mais forte sustenta receita e lucro; fraqueza "
       "prolongada faz o contrário."),
      ("pré-fixado", "economia aquecida demais mantém o juro alto (taxa "
       "sobe, preço cai); freio forte abre espaço para queda."),
      ("câmbio", "crescimento consistente atrai fluxo e segura o dólar; "
       "recessão costuma pressionar.")]),
    ("comercio_tarifas",
     r"tarifa|tariff|exporta|importa|balanca comercial|comercio exterior|trade war",
     "Comércio exterior mexe com dólar, preço de importados e lucro de "
     "quem exporta ou depende de insumo de fora.",
     [("câmbio", "canal mais direto: tarifa e fluxo comercial mudam "
       "oferta e demanda por dólar."),
      ("bolsa", "exportadoras e quem tem custo em dólar sentem em "
       "direções opostas; depende do setor."),
      ("pré-fixado", "se o choque virar inflação, a taxa longa sobe; se "
       "frear a atividade, pode cair.")]),
    ("commodities",
     r"petroleo|\boil\b|brent|\bwti\b|ouro|\bgold\b|commodit|minerio|soja|opep|opec",
     "Commodity mexe com inflação (combustível e alimento), com o dólar e "
     "com o lucro de energia e materiais.",
     [("câmbio", "petróleo e minério mais caros trazem dólar ao Brasil; "
       "queda forte faz o contrário."),
      ("bolsa", "energia e materiais pesam no Ibovespa: alta da commodity "
       "ajuda o índice, mesmo apertando o consumidor."),
      ("IPCA+", "combustível mais caro pressiona a inflação e a correção "
       "do título, mas a taxa real pode subir junto."),
      ("pré-fixado", "choque de commodity que vira inflação eleva a taxa "
       "(preço cai no extrato).")]),
    ("cambio_bolsa",
     r"dolar|dollar|cambio|exchange rate|ibovespa|bolsa de valores|fluxo estrangeiro",
     "Dólar e bolsa resumem o apetite por risco Brasil: fluxo entrando "
     "melhora os dois; fluxo saindo piora os dois.",
     [("câmbio", "dólar em alta encarece importado e viagem, e aumenta o "
       "valor em reais de ativos no exterior."),
      ("bolsa", "fluxo estrangeiro é comprador relevante do Ibovespa: "
       "entrada sustenta, saída pressiona."),
      ("pré-fixado", "dólar subindo rápido pode virar inflação esperada e "
       "elevar a taxa longa.")]),
]


def _sem_acento(texto: str) -> str:
    import unicodedata
    bruto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in bruto if not unicodedata.combining(c)).lower()


def news_impact(title, summary="", theme="", scope="") -> dict:
    """Relevância + impacto por posição de uma notícia, por regra de tema.

    Sem tema identificado, declara a ausência de canal mapeado e devolve
    impacto vazio — relevância genérica não entra.
    """
    texto = _sem_acento(f"{title} {summary} {theme}")
    for categoria, padrao, relevancia, impactos in _NEWS_RULES:
        if re.search(padrao, texto):
            if _sem_acento(scope) == "global":
                relevancia += (" É fato de fora: chega ao Brasil pelo dólar "
                               "e pelo juro global.")
            return {
                "categoria": categoria,
                "relevancia": relevancia,
                "impacto_posicoes": [
                    {"posicao": posicao, "leitura": leitura}
                    for posicao, leitura in impactos],
            }
    return {
        "categoria": "sem_canal_mapeado",
        "relevancia": ("Não identifiquei canal direto para juros, câmbio ou "
                       "bolsa nas regras de tema; trato como ruído até "
                       "aparecer confirmação em dado oficial."),
        "impacto_posicoes": [],
    }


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
        # Semana: histórico da própria coluna, datado pela referência de
        # cada observação (snapshot repetido não vira observação nova).
        if column.endswith("_var_pct"):
            week, week_delta = ("semana indisponível: só a variação do dia "
                                "é coletada, sem nível"), None
        else:
            base = column
            for ending in ("_nivel", "_usd"):
                if base.endswith(ending):
                    base = base[: -len(ending)]
                    break
            ref_column = f"{base}_data_ref"
            pairs = []
            if column in frame.columns:
                values = pd.to_numeric(frame[column], errors="coerce")
                refs = (frame[ref_column] if ref_column in frame.columns
                        else frame["data"])
                pairs = [(r, v) for r, v in zip(refs, values)
                         if pd.notna(v)]
            week, week_delta = week_text(
                pairs, mode="pp" if var_pp else "pct",
                suffix=" p.p." if var_pp else "%")
        rows.append({
            "group": group,
            "label": label,
            "value": (prefix + term.fmt_br(value, decimals, suffix)) if value is not None else "— só variação",
            "variation": variation,
            "variation_text": (
                term.fmt_br(variation, 2, " p.p." if var_pp else "%", signed=True)
                if variation is not None else "—"
            ),
            "week_text": week,
            "week_delta": week_delta,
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
                         "tone": "", "ref": "—",
                         "week_text": "semana indisponível: base fora da leitura aprovada",
                         "week_delta": None})
            return
        frame = term._series(root, relative)
        if frame.empty:
            rows.append({"label": label, "value": "—", "change": "sem dado na base",
                         "tone": "", "ref": "—",
                         "week_text": "semana indisponível: sem dado na base",
                         "week_delta": None})
            return
        last, previous = frame.iloc[-1], frame.iloc[-2] if len(frame) >= 2 else None
        value = float(last["valor"])
        delta = None
        if previous is not None and float(previous["valor"]) != 0:
            delta = ((value / float(previous["valor"]) - 1) * 100 if delta_mode == "pct"
                     else value - float(previous["valor"]))
        change = (term.fmt_br(delta, 2, "%" if delta_mode == "pct" else " p.p.", signed=True)
                  + " vs pregão anterior") if delta is not None else "—"
        week, week_delta = week_text(
            list(zip(frame["data"], frame["valor"])),
            mode="pct" if delta_mode == "pct" else "pp",
            suffix="%" if delta_mode == "pct" else " p.p.")
        rows.append({
            "label": label,
            "value": prefix + term.fmt_br(value, decimals, suffix),
            "change": change,
            "tone": term._tone(delta, up_is_bad=up_is_bad),
            "ref": pd.Timestamp(last["data"]).strftime("%d/%m/%Y"),
            "raw_value": value,
            "raw_delta_pct": delta if delta_mode == "pct" else None,
            "week_text": week,
            "week_delta": week_delta,
        })

    series_row("Ibovespa", term.SRC_IBOV, "data/curto_prazo/ibovespa_ipea.csv", decimals=0)
    series_row("Dólar PTAX venda", term.SRC_PTAX, "data/curto_prazo/ptax_venda.csv",
               decimals=4, prefix="R$ ", up_is_bad=True)
    # Curva ANBIMA: vértices hoje vs pregão anterior (delta_day_bp)
    curve = term.curve_data(root) if term.SRC_CURVAS in approved else None
    if curve:
        # Semana da curva: mesmo vértice em cada data da base acumulada.
        curve_frame = term._curve_frame(root)
        vertex_pairs: dict = {}
        if not curve_frame.empty:
            for curve_date, part in curve_frame.groupby("data_curva"):
                for years in (2, 5, 10):
                    nearest = part.iloc[
                        (part["PRAZO_DU"] - years * 252).abs().argsort().iloc[0]]
                    vertex_pairs.setdefault((years, "TAXA_PREF"), []).append(
                        (curve_date, nearest["TAXA_PREF"]))
                    if years == 5 and pd.notna(nearest["TAXA_IPCA"]):
                        vertex_pairs.setdefault((years, "TAXA_IPCA"), []).append(
                            (curve_date, nearest["TAXA_IPCA"]))
        for vertex in curve["vertices"]:
            if vertex["years"] not in (2, 5, 10):
                continue
            delta = vertex.get("delta_day_bp")
            week, week_delta = week_text(
                vertex_pairs.get((vertex["years"], "TAXA_PREF"), []),
                mode="bp", decimals=0, suffix=" bp")
            rows.append({
                "label": f"Prefixada {vertex['years']}a (ANBIMA)",
                "value": term.fmt_br(vertex["rate"], 2, "% a.a."),
                "change": (term.fmt_br(delta, 0, " bp", signed=True) + " vs pregão anterior"
                           if delta is not None else "—"),
                "tone": term._tone(delta, up_is_bad=True),
                "ref": curve["date"].strftime("%d/%m/%Y"),
                "raw_value": vertex["rate"],
                "raw_delta_bp": delta,
                "week_text": week,
                "week_delta": week_delta,
            })
            if vertex["years"] == 5 and vertex.get("real") is not None:
                real_delta = vertex.get("real_delta_day_bp")
                week, week_delta = week_text(
                    vertex_pairs.get((5, "TAXA_IPCA"), []),
                    mode="bp", decimals=0, suffix=" bp")
                rows.append({
                    "label": "IPCA+ 5a (ANBIMA)",
                    "value": term.fmt_br(vertex["real"], 2, "% a.a. real"),
                    "change": (term.fmt_br(real_delta, 0, " bp", signed=True) + " vs pregão anterior"
                               if real_delta is not None else "—"),
                    "tone": term._tone(real_delta, up_is_bad=True),
                    "ref": curve["date"].strftime("%d/%m/%Y"),
                    "raw_value": vertex["real"],
                    "raw_delta_bp": real_delta,
                    "week_text": week,
                    "week_delta": week_delta,
                })
    else:
        rows.append({"label": "Curva ANBIMA", "value": "—",
                     "change": "fora da leitura aprovada", "tone": "", "ref": "—",
                     "week_text": "semana indisponível: base fora da leitura aprovada",
                     "week_delta": None})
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
                "label": "Juro real esperado (Selic menos inflação esperada)",
                "value": term.fmt_br(ex_ante, 2, "% a.a."),
                "ruler": (f"Selic {term.fmt_br(selic, 2, '%')} descontada a inflação "
                          f"que o Focus espera para os próximos 12 meses "
                          f"({term.fmt_br(extra['ipca_12m_ahead'], 2, '%')}) — é o ganho "
                          "acima da inflação se a expectativa se confirmar; "
                          "expectativa, não dado observado"),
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
            ruler = (f"CDI de 12 meses {term.fmt_br(accumulated['valor'], 2, '%')} "
                     f"menos IPCA de 12 meses {term.fmt_br(ipca12, 2, '%')}: "
                     "o que sobrou acima da inflação no ano que passou")
            if pct is not None:
                ruler += (f" · percentil {term.fmt_br(pct, 0)} (só cerca de "
                          f"{term.fmt_br(pct, 0)}% dos {len(history)} meses da "
                          "história disponível pagaram menos acima da inflação) "
                          "— régua de comparação, não previsão")
            lines.append({"label": "Juro real já realizado (CDI menos IPCA, 12 meses)",
                          "value": term.fmt_br(ex_post, 2, "% a.a."), "ruler": ruler})
    curve = term.curve_data(root) if term.SRC_CURVAS in approved else None
    if curve:
        vertex5 = next((v for v in curve["vertices"] if v["years"] == 5), None)
        if vertex5 and vertex5.get("real") is not None:
            lines.append({
                "label": "IPCA+ 5a de mercado (curva ANBIMA)",
                "value": term.fmt_br(vertex5["real"], 2, "% a.a. real"),
                "ruler": (f"inflação de equilíbrio em 5 anos (breakeven) "
                          f"{term.fmt_br(vertex5.get('breakeven'), 2, '%')}: é a inflação "
                          "média que empata o prefixado com o IPCA+ nesse prazo · "
                          f"curva de {curve['date']:%d/%m/%Y}"),
            })
    if term.SRC_TESOURO in approved:
        for kind in ("Tesouro IPCA+", "Tesouro Prefixado"):
            ruler_data = tesouro_rate_ruler(
                root / "data/curvas_tesouro/tesouro_direto/tesouro_direto_bruto.csv",
                kind_label=kind)
            if ruler_data:
                pct_text = (f"percentil {term.fmt_br(ruler_data['percentil_12m'], 0)} em 12 meses "
                            f"(só cerca de {term.fmt_br(ruler_data['percentil_12m'], 0)}% dos "
                            "pregões do ano pagaram taxa menor) · "
                            if ruler_data["percentil_12m"] is not None else "")
                delta_text = (f" · {term.fmt_br(ruler_data['delta_1m_bp'], 0, ' bp', signed=True)} "
                              f"({term.fmt_br(ruler_data['delta_1m_bp'] / 100, 2, ' p.p.', signed=True)}) em ~1 mês"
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
# Voz: assessor de alta renda escrevendo para um cliente. Formato:
# notícia importante -> resumo -> por que importa -> impacto por posição.
# Perfil muda só a ênfase. Sem notícia relevante, declara e usa a semana.
# Nada de jargão interno, nada de relação inventada com o cliente,
# fonte/disclaimer só na última linha. Sem fato, a frase não entra.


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

    Formato: notícia importante → resumo → por que importa → impacto por
    posição (pós-fixado, pré-fixado, IPCA+, bolsa, câmbio). As versões por
    perfil mudam só a ênfase (quais posições vêm primeiro); o fato é o
    mesmo nas três. Sem notícia relevante nas fontes coletadas, o texto
    diz isso e usa o dado da semana — nunca inventa manchete, relação
    prévia com o cliente nem posição que ele tenha.

    ``facts`` estruturados (exportador): ``noticia`` {titulo, fonte,
    data, resumo, relevancia, impacto_posicoes, categoria} ou
    ``sem_noticia_relevante=True``; ``semana`` [textos rotulados];
    ``selic``/``ipca12``; ``ibov_nivel``/``ibov_var_pct``/``ibov_ref``;
    ``ptax_nivel``/``ptax_var_pct``/``ptax_ref``; ``diferencial_bp``/
    ``diferencial_ref``; ``agenda``; ``focus``; ``date_label``. Fatos
    legados em texto (``ibov``/``ptax``) continuam aceitos.
    ``[nome]`` é o espaço do nome do cliente, para o assessor trocar.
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
    semana = [str(item) for item in (facts.get("semana") or []) if item]
    noticia = facts.get("noticia") if isinstance(facts.get("noticia"), dict) else None
    if noticia and not str(noticia.get("titulo") or "").strip():
        noticia = None
    sem_noticia = bool(facts.get("sem_noticia_relevante")) and noticia is None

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
    if not market_bits:  # legado: texto já formatado pela tela
        market_bits = [b for b in (facts.get("ibov"), facts.get("ptax")) if b]
    market = _join_bits(market_bits)

    carry_bits = []
    if selic is not None:
        carry_bits.append(f"Selic em {_pct(selic)} ao ano")
    if ipca12 is not None:
        carry_bits.append(f"inflação de {_pct(ipca12)} em 12 meses")
    carry = _join_bits(carry_bits)

    semana_texto = ""
    if semana:
        semana_texto = "Na semana: " + "; ".join(semana[:3]) + "."

    if noticia:
        fonte_noticia = str(noticia.get("fonte") or "fonte não identificada")
        data_noticia = str(noticia.get("data") or "")
        source_line = (f"Fontes: {fonte_noticia}"
                       + (f" ({data_noticia})" if data_noticia else "")
                       + "; números citados de BCB, IBGE e B3. "
                       "Informativo, sem recomendação.")
    else:
        source_line = ("Fontes: BCB, IBGE e B3, nos fechamentos citados. "
                       "Informativo, sem recomendação.")

    # --- núcleo: notícia → resumo → relevância (igual nos 3 perfis) ---
    def noticia_paragrafos() -> list[str]:
        titulo = str(noticia["titulo"]).strip()
        fonte = str(noticia.get("fonte") or "fonte não identificada")
        data = str(noticia.get("data") or "")
        lead = (f"Bom dia, [nome]. A notícia que importa hoje: {titulo} "
                f"({fonte}" + (f", {data}" if data else "") + ").")
        resumo = str(noticia.get("resumo") or "").strip()
        if resumo.startswith("A fonte publicou só o título"):
            resumo = ""
        if resumo:
            if len(resumo) > 260:
                resumo = resumo[:257].rstrip() + "…"
            resumo_texto = f"Em resumo: {resumo}"
        else:
            resumo_texto = ("A fonte publicou só o título, sem resumo — "
                            "fico no fato do título, sem completar a história.")
        relevancia = str(noticia.get("relevancia") or "").strip()
        paragrafos = [lead, resumo_texto]
        if relevancia:
            paragrafos.append(f"Por que importa: {relevancia}")
        return paragrafos

    # --- impacto por posição, com ênfase do perfil ---
    _ORDEM_PERFIL = {
        "conservador": ["pós-fixado", "pré-fixado", "IPCA+"],
        "moderado": ["pós-fixado", "pré-fixado", "bolsa"],
        "arrojado": ["bolsa", "câmbio", "pré-fixado"],
    }

    def impacto_texto(profile: str) -> str:
        impactos = noticia.get("impacto_posicoes") or []
        por_posicao = {str(i.get("posicao")): str(i.get("leitura") or "")
                       for i in impactos if isinstance(i, dict)}
        escolhidas = [p for p in _ORDEM_PERFIL[profile] if p in por_posicao]
        if len(escolhidas) < 3:  # completa com as demais, na ordem da regra
            for item in impactos:
                posicao = str(item.get("posicao"))
                if posicao not in escolhidas:
                    escolhidas.append(posicao)
                if len(escolhidas) >= 3:
                    break
        if not escolhidas:
            return ""
        partes = [f"{posicao}: {por_posicao[posicao]}"
                  for posicao in escolhidas[:3]]
        return "Por posição — " + " ".join(
            parte[0].upper() + parte[1:] for parte in partes)

    # --- sem notícia: semana/dia + leitura por posição com número real ---
    def lead_sem_noticia() -> str:
        if sem_noticia:
            texto = ("Bom dia, [nome]. Hoje não apareceu notícia relevante "
                     "nas fontes que acompanho, então não vou inventar "
                     "manchete. O que vale olhar é o dado da semana.")
            if semana_texto:
                texto += " " + semana_texto
            elif market:
                texto += f" Último fechamento: {market}."
            return texto
        if scenario == "dado_novo" and facts.get("new_data"):
            return (f"Bom dia, [nome]. Saiu um dado que vale a sua atenção: "
                    f"{facts['new_data']}")
        if scenario == "copom_focus":
            when = f" — {agenda}" if agenda else ""
            return (f"Bom dia, [nome]. Esta é semana de decisão de juros{when}. "
                    "Vale separar o que é expectativa do mercado do que já "
                    "aconteceu.")
        if scenario == "queda":
            return ("Bom dia, [nome]. Foi dia de queda no mercado"
                    + (f": {market}." if market else ".")
                    + (f" {semana_texto}" if semana_texto else ""))
        if scenario == "alta":
            return ("Bom dia, [nome]. O último fechamento foi de alívio"
                    + (f": {market}." if market else ".")
                    + (f" {semana_texto}" if semana_texto else ""))
        if market or semana_texto:
            texto = "Bom dia, [nome]. Sem movimento grande no último fechamento"
            texto += f" ({market})." if market else "."
            if semana_texto:
                texto += " " + semana_texto
            return texto
        return ("Bom dia, [nome]. Hoje eu não tenho um fato novo aprovado "
                "para te mandar — prefiro dizer isso a encher a mensagem.")

    def posicao_sem_noticia(profile: str) -> str:
        if profile == "conservador":
            partes = []
            if carry:
                partes.append(
                    f"Para a renda fixa, o pano de fundo é {carry}: o "
                    "pós-fixado segue rendendo perto da Selic, e título "
                    "prefixado ou IPCA+ mais longo oscila no extrato "
                    "quando a taxa de mercado mexe — marcação a mercado, "
                    "não perda contratada para quem carrega até o vencimento.")
            elif scenario == "queda":
                partes.append(
                    "Queda de bolsa não muda o que a renda fixa contratou "
                    "pagar; o que pode aparecer é oscilação no extrato de "
                    "título mais longo, que é marcação a mercado.")
            return " ".join(partes)
        if profile == "moderado":
            partes = []
            if carry:
                partes.append(
                    f"O pano de fundo segue {carry}: quem sustenta o retorno "
                    "da renda fixa é esse juro, e a parcela de bolsa pede "
                    "tamanho combinado, não decisão no movimento de um dia.")
            if scenario == "queda":
                partes.append(
                    "Num dia de queda, o que vale conferir é se os pesos da "
                    "carteira saíram do combinado — sem decidir no susto.")
            return " ".join(partes)
        partes = []
        if scenario == "queda" and ptax_var is not None and ptax_var > 0:
            partes.append(
                "Para quem tem bolsa e exterior, queda com dólar em alta "
                "tem um amortecedor parcial: a parcela lá fora vale mais "
                "em reais justamente no dia em que a bolsa daqui cai.")
        if diferencial is not None:
            ref = (f" ({facts['diferencial_ref']})"
                   if facts.get("diferencial_ref") else "")
            partes.append(
                f"O juro longo daqui paga {term.fmt_br(diferencial, 0)} bp "
                f"acima do americano de 10 anos{ref} — é o prêmio que o "
                "mercado cobra pelo risco Brasil, e o que segura parte do "
                "fluxo para a renda fixa.")
        return " ".join(partes)

    fechos = {
        "conservador": ("Quer que eu traduza isso para os prazos que você "
                        "tem em mente para esse dinheiro?"),
        "moderado": ("Quer que eu mostre como isso aparece numa carteira "
                     "equilibrada, sem compromisso de mexer em nada?"),
        "arrojado": ("Quer que a gente olhe o tamanho da parcela de risco "
                     "com esse pano de fundo, sem apostar no dia?"),
    }

    def whatsapp(profile: str) -> str:
        if noticia:
            paragrafos = noticia_paragrafos()
            impacto = impacto_texto(profile)
            if impacto:
                paragrafos.append(impacto)
            if semana_texto:
                paragrafos.append(semana_texto)
        else:
            paragrafos = [lead_sem_noticia()]
            posicao = posicao_sem_noticia(profile)
            if posicao:
                paragrafos.append(posicao)
        if agenda and scenario != "copom_focus":
            paragrafos.append(f"Próximo dado no radar: {agenda}.")
        paragrafos.append(fechos[profile])
        return "\n\n".join(paragrafos) + "\n" + source_line

    texts = {
        "WhatsApp — conservador": whatsapp("conservador"),
        "WhatsApp — moderado": whatsapp("moderado"),
        "WhatsApp — arrojado/exterior": whatsapp("arrojado"),
    }

    # --- reunião: um parágrafo que se lê em voz alta ---
    if noticia:
        titulo = str(noticia["titulo"]).strip()
        fonte = str(noticia.get("fonte") or "fonte não identificada")
        data = str(noticia.get("data") or "")
        resumo = str(noticia.get("resumo") or "").strip()
        if resumo.startswith("A fonte publicou só o título"):
            resumo = ""
        meeting = (f"Para a nossa conversa de {date_label}: " if date_label
                   else "Para a nossa conversa: ")
        meeting += (f"a notícia que importa é {titulo} ({fonte}"
                    + (f", {data}" if data else "") + "). ")
        meeting += (f"Em resumo, {resumo[0].lower() + resumo[1:]} "
                    if resumo else
                    "A fonte publicou só o título, sem resumo, então "
                    "trabalho só com o fato do título. ")
        relevancia = str(noticia.get("relevancia") or "").strip()
        if relevancia:
            meeting += f"Isso importa porque {relevancia[0].lower() + relevancia[1:]} "
        impactos = noticia.get("impacto_posicoes") or []
        if impactos:
            partes = [f"{i['posicao']}: {i['leitura']}" for i in impactos]
            meeting += "Por posição — " + " ".join(
                parte[0].upper() + parte[1:] for parte in partes) + " "
        if semana_texto:
            meeting += semana_texto + " "
        if agenda:
            meeting += f"Próximo dado no radar: {agenda}. "
        meeting += ("Qualquer mudança sai dessa conversa e do seu prazo, "
                    "não da manchete.")
    else:
        meeting_bits = []
        if sem_noticia:
            meeting_bits.append("não apareceu notícia relevante nas fontes "
                                "coletadas, então a conversa é sobre o dado "
                                "da semana")
        if semana_texto:
            meeting_bits.append(semana_texto.rstrip(".").lower()
                                if semana_texto.startswith("Na semana")
                                else semana_texto.rstrip("."))
        if market:
            meeting_bits.append(f"o último fechamento trouxe {market}")
        if carry:
            meeting_bits.append(f"o pano de fundo é {carry}")
        if facts.get("focus"):
            meeting_bits.append(f"o Focus traz {facts['focus']} — "
                                "expectativa, não fato")
        meeting = (f"Para a nossa conversa de {date_label}: " if date_label
                   else "Para a nossa conversa: ")
        meeting += ("; ".join(meeting_bits) + ". ") if meeting_bits else ""
        if scenario == "queda":
            meeting += ("Num dia de queda, a leitura é não decidir no susto: "
                        "conferir se os pesos saíram do combinado. ")
        if agenda:
            meeting += f"Próximo dado no radar: {agenda}. "
        meeting += ("O que vale olhar juntos é se prazos e pesos seguem "
                    "casados com os seus objetivos; qualquer mudança sai "
                    "dessa conversa, não da manchete.")
    texts["Reunião (1 parágrafo + fontes)"] = meeting + "\n" + source_line

    # --- pergunta de abertura: uma só, do fato do dia ---
    perguntas_noticia = {
        "juros_bc": ("“Com essa sinalização de juros, você prefere travar "
                     "taxa por mais prazo ou manter a flexibilidade do "
                     "pós-fixado?”"),
        "inflacao": ("“Com a inflação nesse ritmo, o que mais te preocupa: "
                     "perder poder de compra ou ficar preso num título "
                     "longo se o juro subir?”"),
        "fiscal": ("“A parte fiscal te deixa mais inclinado a encurtar "
                   "prazo ou a exigir taxa maior para alongar?”"),
        "atividade_emprego": ("“Esse dado de atividade muda alguma coisa "
                              "no seu prazo ou nos planos para esse dinheiro?”"),
        "credito": ("“Com o crédito apertando, faz sentido revisar quanto "
                    "da carteira depende de emissor privado?”"),
        "commodities": ("“Commodity mexendo assim muda sua vontade de ter "
                        "exposição a energia e materiais, ou prefere ficar "
                        "de fora desse ciclo?”"),
        "cambio_bolsa": ("“Com o dólar nesse nível, você vê mais sentido em "
                         "aumentar, manter ou reduzir a parcela no exterior?”"),
        "comercio_tarifas": ("“Esse ruído de comércio exterior muda algo "
                             "nos seus planos de dólar para os próximos meses?”"),
    }
    if noticia and str(noticia.get("categoria") or "") in perguntas_noticia:
        texts["Pergunta para abrir a conversa"] = perguntas_noticia[
            str(noticia["categoria"])]
    else:
        questions = {
            "queda": ("“Num dia de queda como esse, o que mais te incomoda: "
                      "ver o extrato oscilar ou a sensação de estar perdendo "
                      "alguma oportunidade? A resposta muda o que a gente "
                      "prioriza.”"),
            "alta": ("“Com o mercado respirando e o juro ainda nesse nível, "
                     "você prefere travar mais retorno com previsibilidade "
                     "ou manter espaço para a parcela de risco trabalhar?”"),
            "copom_focus": ("“Antes da decisão de juros, o que você espera "
                            "dela — e o que faria você mudar de ideia sobre "
                            "a carteira depois que ela sair?”"),
            "dado_novo": ("“Com esse dado novo na mesa, mudou alguma coisa "
                          "no seu prazo ou nos planos para esse dinheiro? "
                          "É isso que decide se a gente mexe.”"),
            "calmo": ("“Sem manchete nova, a pergunta é outra: esse dinheiro "
                      "continua com o mesmo prazo e o mesmo objetivo?”"),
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
