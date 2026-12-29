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


# ------------------------------------------------- horizontes (mapa)
# Wallace 23/12: variação só do dia é tela de call (pregão); o site
# precisa dizer se o movimento é ruído ou tendência. Janelas são
# calculadas sobre a série datada real; sem observação-base dentro
# da tolerância, a janela devolve None e não vira chip — a ausência
# é declarada uma vez na nota sob a grade, nunca número estimado.
_JANELAS = (("semana", 7, 4), ("mes", 30, 7),
            ("meses3", 91, 14), ("meses12", 365, 30))

# Ciclo de alta da Selic (auditoria 23/12/2026): mínima de 10,50%
# de 09/05/2024 a 18/09/2024, primeira alta em 19/09/2024, pico de
# 15% de 19/06/2025 a 18/03/2026. A véspera da primeira alta é a
# base do horizonte "ciclo" e da faixa do ciclo — só onde a série
# alcança essa data com observação real; série que começa depois
# (dólar/UST/Brent/VIX/minério/DXY desde dez/2024) não ganha o
# rótulo de ciclo, ganha a própria janela declarada.
CICLO_INICIO = "2024-09-18"
SELIC_MINIMA_INICIO = "2024-05-09"


def _pares_limpos(pairs) -> dict:
    by_date: dict = {}
    for date, value in pairs or []:
        stamp = pd.to_datetime(date, errors="coerce")
        number = _num(value)
        if pd.notna(stamp) and number is not None:
            by_date[pd.Timestamp(stamp).normalize()] = number
    return by_date


def horizontes_de(pairs, *, mode: str = "pct") -> dict:
    """Variação em cada horizonte com base real na série datada.

    ``mode``: "pct" (variação %) ou "pp" (diferença em p.p., juros).
    Base de cada janela: última observação até a data-alvo, dentro
    da tolerância — fora dela, None. ``dia`` é vs observação
    anterior, só se ela estiver a até 10 dias: feriadão (Natal:
    23→29/12) continua sendo o pregão anterior, e é o mesmo corte
    do tile/ticker/big4 — com 5 dias o chip sumia e o big card
    mostrava o dia, dois padrões pro mesmo fato. Buraco maior que
    10 dias não é pregão anterior em nenhum bloco.
    """
    by_date = _pares_limpos(pairs)
    out = {"dia": None, "semana": None, "mes": None,
           "meses3": None, "meses12": None, "ano": None,
           "ciclo": None}
    if len(by_date) < 2:
        return out
    dates = sorted(by_date)
    last_date, last = dates[-1], by_date[dates[-1]]

    def delta(base):
        if mode == "pct":
            return None if base == 0 else (last / base - 1) * 100
        return last - base

    prev_date = dates[-2]
    if (last_date - prev_date).days <= 10:
        out["dia"] = delta(by_date[prev_date])
    for nome, dias, tol in _JANELAS:
        target = last_date - pd.Timedelta(days=dias)
        candidates = [d for d in dates
                      if target - pd.Timedelta(days=tol) <= d <= target]
        if candidates:
            out[nome] = delta(by_date[candidates[-1]])
    # Ano (YTD): base é a última observação de dezembro do ano
    # anterior. Série que só começa em janeiro não tem fechamento
    # do ano anterior — sem base, sem chip (não é "desde janeiro").
    fim_ano_anterior = pd.Timestamp(year=last_date.year - 1,
                                    month=12, day=31)
    if last_date > fim_ano_anterior:
        cand_ano = [d for d in dates
                    if fim_ano_anterior - pd.Timedelta(days=31)
                    <= d <= fim_ano_anterior]
        if cand_ano:
            out["ano"] = delta(by_date[cand_ano[-1]])
    # Ciclo: base é a observação da véspera da primeira alta da
    # Selic (18/09/2024), tolerância de 10 dias para trás. Série
    # que começa depois disso não alcança o ciclo: None declarado,
    # nunca variação desde o início da série renomeada de ciclo.
    inicio_ciclo = pd.Timestamp(CICLO_INICIO)
    if last_date > inicio_ciclo:
        cand_ciclo = [d for d in dates
                      if inicio_ciclo - pd.Timedelta(days=10)
                      <= d <= inicio_ciclo]
        if cand_ciclo:
            out["ciclo"] = delta(by_date[cand_ciclo[-1]])
    return {k: (round(v, 4) if v is not None else None)
            for k, v in out.items()}


_MESES_CURTOS = ("jan", "fev", "mar", "abr", "mai", "jun",
                 "jul", "ago", "set", "out", "nov", "dez")


def faixa_longa_de(pairs) -> dict | None:
    """Faixa da janela mais longa honesta que a série sustenta.

    Série que alcança a véspera da primeira alta da Selic
    (18/09/2024) ganha a faixa do ciclo, rotulada como ciclo.
    Série mais curta ganha a própria janela declarada ("desde
    dez/2024 · ~2 anos", "desde nov/2025") — nunca o rótulo de
    ciclo que ela não alcança. Sem série suficiente (menos de 40
    observações ou menos de ~6 meses de janela: ANBIMA com 1 data
    na cópia, DI com 1 observação por contrato), devolve None e a
    tela declara a ausência em vez de fabricar faixa.

    ``posicao``: 0 = fundo da faixa, 100 = topo. ``percentil``:
    parcela das observações da janela abaixo do nível atual
    (régua declarada, só com série suficiente).
    """
    by_date = _pares_limpos(pairs)
    if len(by_date) < 40:
        return None
    dates = sorted(by_date)
    last_date, last = dates[-1], by_date[dates[-1]]
    inicio_ciclo = pd.Timestamp(CICLO_INICIO)
    if dates[0] <= inicio_ciclo < last_date:
        janela = [d for d in dates if d >= inicio_ciclo]
        rotulo = "ciclo de alta da Selic · desde 18/09/2024"
        janela_nome = "ciclo"
        desde = inicio_ciclo
    else:
        janela = dates
        desde = dates[0]
        janela_nome = "serie"
        rotulo = (f"desde {_MESES_CURTOS[desde.month - 1]}/"
                  f"{desde.year}")
        anos = (last_date - desde).days / 365.25
        if anos >= 1.5:
            rotulo += f" · ~{round(anos)} anos"
    if len(janela) < 40 or (last_date - janela[0]).days < 180:
        return None
    valores = [by_date[d] for d in janela]
    lo, hi = min(valores), max(valores)
    if hi == lo:
        return None
    return {"min": round(lo, 4), "max": round(hi, 4),
            "posicao": round((last - lo) / (hi - lo) * 100),
            "percentil": round(percentile_rank(valores, last)),
            "desde": desde.strftime("%d/%m/%Y"),
            "rotulo": rotulo, "janela": janela_nome,
            "obs": len(valores)}


def faixa_12m_de(pairs) -> dict | None:
    """Onde o nível está na própria faixa de 12 meses.

    Exige série cobrindo ~12 meses (span ≥ 300 dias e ≥ 40 obs.):
    faixa de série curta rotulada como 12 meses seria invenção.
    ``posicao``: 0 = fundo da faixa, 100 = topo.
    """
    by_date = _pares_limpos(pairs)
    if len(by_date) < 40:
        return None
    dates = sorted(by_date)
    last_date, last = dates[-1], by_date[dates[-1]]
    janela = [by_date[d] for d in dates
              if d >= last_date - pd.Timedelta(days=365)]
    if len(janela) < 40 or (dates[-1] - dates[0]).days < 300:
        return None
    lo, hi = min(janela), max(janela)
    if hi == lo:
        return None
    return {"min": round(lo, 4), "max": round(hi, 4),
            "posicao": round((last - lo) / (hi - lo) * 100)}


# ------------------------------------------------- janelas (híbrido H)
# Wallace 23/12/2026: cada janela (dia/semana/mês/12m) carrega o
# delta E a faixa mín–máx EXATA das observações da janela, com a
# posição do nível atual nela — é a régua que diz se o movimento é
# ruído ou tendência. Dia/semana usam a faixa de contexto de 12
# meses, declarada no rótulo (faixa de 1 dia/1 semana não é régua).
# Janela sem base na tolerância de horizontes_de volta None; faixa
# sem série que cubra a janela volta None (delta pode existir) —
# mín–máx de meia janela rotulado de mês/12 meses seria invenção.
def faixa_janela_de(pairs, *, rotulo: str, dias: int | None = None,
                    desde=None, min_obs: int = 5,
                    cobertura_dias: int | None = None) -> dict | None:
    """Mín–máx exato das observações da janela + posição do atual.

    Janela: últimos ``dias`` dias até a última observação, ou desde
    ``desde``. Exige ``min_obs`` observações na janela e, se
    ``cobertura_dias``, que a observação mais antiga da janela
    esteja a pelo menos isso da última (a janela precisa estar
    coberta, não só ter pontos no fim dela).
    """
    by_date = _pares_limpos(pairs)
    if len(by_date) < 2:
        return None
    dates = sorted(by_date)
    last_date, last = dates[-1], by_date[dates[-1]]
    if desde is not None:
        corte = pd.Timestamp(desde).normalize()
        if dates[0] > corte:
            return None  # série começa depois: não cobre a janela
    elif dias is not None:
        corte = last_date - pd.Timedelta(days=dias)
    else:
        corte = dates[0]
    janela = [d for d in dates if corte <= d <= last_date]
    if len(janela) < min_obs:
        return None
    if cobertura_dias is not None and \
            (last_date - janela[0]).days < cobertura_dias:
        return None
    valores = [by_date[d] for d in janela]
    lo, hi = min(valores), max(valores)
    if hi == lo:
        return None
    return {"min": round(lo, 4), "max": round(hi, 4),
            "posicao": round((last - lo) / (hi - lo) * 100),
            "rotulo": rotulo}


def faixa_12m_rotulada(pairs) -> dict | None:
    """Faixa 12m com rótulo datado (Wallace 23/12: "12m de quê?"
    não pode exigir adivinhação), mesmos critérios de
    faixa_12m_de."""
    faixa = faixa_12m_de(pairs)
    if not faixa:
        return None
    by_date = _pares_limpos(pairs)
    dates = sorted(by_date)
    janela = [d for d in dates
              if d >= dates[-1] - pd.Timedelta(days=365)]
    rotulo = (f"faixa {_MESES_CURTOS[janela[0].month - 1]}/"
              f"{janela[0].year % 100:02d}–"
              f"{_MESES_CURTOS[dates[-1].month - 1]}/"
              f"{dates[-1].year % 100:02d}")
    return {**faixa, "rotulo": rotulo}


def _faixa_periodo(by_date, datas_periodo, referencia, rotulo):
    """Mín–máx exato do período; posição do valor de referência
    (no mês passado fechado, o fechamento dele — não o nível de
    hoje, que já é de outro mês)."""
    if len(datas_periodo) < 2:
        return None
    valores = [by_date[d] for d in datas_periodo]
    lo, hi = min(valores), max(valores)
    if hi == lo:
        return None
    return {"min": round(lo, 4), "max": round(hi, 4),
            "posicao": round((referencia - lo) / (hi - lo) * 100),
            "rotulo": rotulo}


def janelas_de(pairs, *, mode: str = "pct",
               horizontes: dict | None = None) -> dict:
    """Janelas do seletor: as perguntas do cliente (Wallace
    23/12/2026) — {dia, semana, mes, mes_ant, ano, m12}.

    ``mes`` é o mês-calendário corrente até aqui contra o
    fechamento do mês anterior; ``mes_ant`` é o mês passado
    fechado inteiro (fechamento dele contra o fechamento do mês
    anterior a ele); ``ano`` é o ano-calendário até aqui contra o
    fechamento de dezembro anterior. Janela móvel de 30 dias não
    é "mês" e não entra com esse nome (horizontes.mes continua
    sendo 30 dias para a tabela de segunda, "1 mês atrás").
    Fechamento de período exige observação a até 10 dias do fim
    do período (feriadão); sem ela, janela None — base de outro
    mês renomeada seria invenção. Cada janela é None ou
    ``{delta, faixa, sufixo}``: faixa mín–máx exata do período
    (dia/semana: faixa de contexto de 12 meses, declarada), ou
    None sem série suficiente. ``horizontes`` permite reusar o
    delta já publicado na linha (dia do coletor no overnight,
    bp do DI) em vez de recalcular outra história.
    """
    h = horizontes if horizontes is not None else horizontes_de(
        pairs, mode=mode)
    faixa_12m = faixa_12m_rotulada(pairs)

    def janela(delta, faixa, sufixo=None):
        if delta is None:
            return None
        out = {"delta": round(float(delta), 4), "faixa": faixa}
        if sufixo:
            out["sufixo"] = sufixo
        return out

    by_date = _pares_limpos(pairs)
    dates = sorted(by_date)
    # Sufixo datado (Wallace 23/12): dia/semana/12m dizem contra
    # quando comparam, não só o nome do prazo.
    def base_em(dias, tol):
        if len(dates) < 2:
            return None
        alvo = dates[-1] - pd.Timedelta(days=dias)
        cand = [d for d in dates
                if alvo - pd.Timedelta(days=tol) <= d <= alvo]
        return cand[-1] if cand else None

    def mes_ano_curto(d):
        return f"{_MESES_CURTOS[d.month - 1]}/{d.year}"

    base_sem = base_em(7, 4)
    base_12 = base_em(365, 30)
    out = {
        "dia": janela(
            h.get("dia"), faixa_12m,
            f"vs pregão anterior · {dates[-2]:%d/%m/%Y}"
            if len(dates) >= 2
            and (dates[-1] - dates[-2]).days <= 10 else None),
        "semana": janela(
            h.get("semana"), faixa_12m,
            f"em 7 dias · desde {base_sem:%d/%m/%Y}"
            if base_sem is not None else None),
        "mes": None, "mes_ant": None, "ano": None,
        "m12": janela(
            h.get("meses12"), faixa_12m,
            f"em 12 meses · desde {mes_ano_curto(base_12)}"
            if base_12 is not None else None),
    }
    if len(by_date) < 2:
        return out
    last_date, last = dates[-1], by_date[dates[-1]]

    def delta(para, de):
        if mode == "pct":
            return None if de == 0 else (para / de - 1) * 100
        return para - de

    def fechamento(ano, mes):
        """Última obs. do mês, só se perto do fim dele."""
        cand = [d for d in dates if d.year == ano and d.month == mes]
        if not cand:
            return None
        fim = (pd.Timestamp(ano, mes, 1)
               + pd.offsets.MonthEnd(0))
        return cand[-1] if (fim - cand[-1]).days <= 10 else None

    def periodo(ano, mes):
        return [d for d in dates if d.year == ano and d.month == mes]

    def mes_ano(ano, mes):
        return f"{_MESES_CURTOS[mes - 1]}/{ano}"

    # Mês corrente: nível atual contra o fechamento do mês
    # anterior; faixa das observações do mês corrente.
    ant = (pd.Timestamp(last_date.year, last_date.month, 1)
           - pd.offsets.MonthBegin(1))
    base_mes = fechamento(ant.year, ant.month)
    if base_mes is not None:
        out["mes"] = janela(
            delta(last, by_date[base_mes]),
            _faixa_periodo(
                by_date, periodo(last_date.year, last_date.month),
                last,
                f"faixa {mes_ano(last_date.year, last_date.month)}"),
            f"em {mes_ano(last_date.year, last_date.month)} até aqui")
    # Mês passado fechado: fechamento dele contra o fechamento
    # do mês anterior a ele; faixa e posição são dele.
    fim_ant = fechamento(ant.year, ant.month)
    ant2 = ant - pd.offsets.MonthBegin(1)
    base_ant = fechamento(ant2.year, ant2.month)
    if fim_ant is not None and base_ant is not None:
        out["mes_ant"] = janela(
            delta(by_date[fim_ant], by_date[base_ant]),
            _faixa_periodo(
                by_date, periodo(ant.year, ant.month),
                by_date[fim_ant],
                f"faixa {mes_ano(ant.year, ant.month)}"),
            f"em {mes_ano(ant.year, ant.month)} · mês fechado")
    # Ano: nível atual contra o fechamento de dezembro anterior;
    # faixa das observações do ano-calendário.
    base_ano = fechamento(last_date.year - 1, 12)
    if base_ano is not None:
        out["ano"] = janela(
            delta(last, by_date[base_ano]),
            _faixa_periodo(
                by_date,
                [d for d in dates if d.year == last_date.year],
                last, f"faixa {last_date.year}"),
            f"em {last_date.year} até aqui")
    return out


def spark_12m_de(pairs, pontos: int = 52) -> list:
    """Caminho de ~12 meses amostrado (1 ponto/semana) p/ o detalhe."""
    by_date = _pares_limpos(pairs)
    if len(by_date) < 40:
        return []
    dates = sorted(by_date)
    if (dates[-1] - dates[0]).days < 300:
        return []
    last_date = dates[-1]
    janela = [d for d in dates if d >= last_date - pd.Timedelta(days=365)]
    if len(janela) <= pontos:
        return [round(by_date[d], 4) for d in janela]
    passo = (len(janela) - 1) / (pontos - 1)
    idx = sorted({round(i * passo) for i in range(pontos)})
    return [round(by_date[janela[i]], 4) for i in idx]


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
    ("igp",
     r"igp-m|igp-di|igp-10|\bigp\b",
     "IGP-M é o índice da FGV do atacado e dos aluguéis, não o IPCA da "
     "meta: mexe em reajuste indexado e é sinal de atacado pro Banco "
     "Central, sem decidir a Selic sozinho.",
     [("pré-fixado", "sinal de atacado forte reforça a cautela com a "
       "Selic e pode abrir a curva; fraco alivia esse canal."),
      ("bolsa", "reajuste indexado maior pesa em custo de aluguel e "
       "contrato das empresas; menor alivia.")]),
    ("inflacao_fora",
     r"\bcpi\b|\bhicp\b|inflacao (?:americana|europeia|nos eua|na europa|da zona do euro)",
     "Inflação de fora é régua do Fed/BCE, não o IPCA daqui: forte, "
     "segura o corte lá fora e pressiona dólar e juro longo aqui.",
     [("pré-fixado", "juro global pressionado tende a abrir a curva "
       "aqui; alívio lá fora tende a fechar."),
      ("câmbio", "canal mais direto: inflação forte lá fora sustenta "
       "o dólar; fraca alivia.")]),
    ("inflacao",
     r"ipca|inpc|inflacao|inflation|consumer prices"
     r"|precos ao consumidor|wage tracker|salarios|nucleos de inflacao",
     "Inflação mexe com a expectativa de juros: acima do esperado, o "
     "banco central demora a aliviar; abaixo, abre espaço para juro menor.",
     [("pós-fixado", "inflação forte tende a manter a Selic alta e o "
       "rendimento perto dela; inflação fraca abre caminho para a Selic cair."),
      ("pré-fixado", "inflação acima do esperado eleva a taxa (preço cai "
       "na marcação); abaixo do esperado, a taxa tende a cair (preço sobe)."),
      ("IPCA+", "a correção pela inflação aumenta, mas a taxa real pode "
       "subir junto e baixar o preço na marcação."),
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
       "(preço cai na marcação); alívio esperado faz o inverso."),
      ("IPCA+", "a taxa real oscila com a expectativa de juro: expectativa "
       "maior eleva a taxa e baixa o preço na marcação."),
      ("bolsa", "juro alto por mais tempo pesa no valor das empresas e no "
       "crédito; sinal de alívio costuma ajudar."),
      ("câmbio", "juro aqui bem acima do lá fora tende a segurar o dólar; "
       "estreitar a diferença pressiona o câmbio.")]),
    ("fiscal",
     r"fiscal(?:is)?\b|\bdivida\b|deficit|superavit|arrecadacao|receita federal|orcamento"
     r"|arcabouco|imposto|tribut(?:aria|ario|acao|os|a)?\b|gasto publico|resultado primario",
     "Conta pública mexe com a confiança: dívida subindo rápido faz o "
     "mercado cobrar juro maior pelo prazo longo.",
     [("pós-fixado", "menos exposto no curto prazo: rende perto da Selic "
       "enquanto ela estiver alta."),
      ("pré-fixado", "piora fiscal eleva a taxa longa (preço cai na "
       "marcação); melhora fiscal faz o contrário."),
      ("IPCA+", "a taxa real longa também sobe com prêmio fiscal maior, "
       "baixando o preço de quem tem prazo longo."),
      ("bolsa", "juro longo maior e incerteza fiscal pesam nas empresas "
       "ligadas ao ciclo doméstico."),
      ("câmbio", "desconfiança fiscal pressiona o dólar; consolidação "
       "das contas tende a aliviar.")]),
    ("credito",
     r"credito|inadimpl|endividamento|endividados|emprestimo|financiamento|spread bancario",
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
     r"tarifa(?:s)? de importacao|tarifaco|tariff|exportacao|exporta\b|importacao|importa\b|balanca comercial|comercio exterior|trade war",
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
       "(preço cai na marcação).")]),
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
    # Tema é rótulo da curadoria ("Fiscal e política econômica"):
    # incluí-lo fazia Mpox virar categoria fiscal (22/12 noite).
    texto = _sem_acento(f"{title} {summary}")
    titulo_txt = _sem_acento(title)
    # Título manda no tema: dívida com "Selic" no resumo continua fiscal;
    # PIB com "BC" no título continua atividade.
    prioridade = None
    if re.search(r"\bdivida\b|fiscal(?:is)?\b|deficit|superavit|orcamento|arcabouco", titulo_txt):
        prioridade = "fiscal"
    elif re.search(r"\bpib\b|crescimento|atividade|emprego|desemprego|industria|varejo", titulo_txt) \
            and not re.search(r"copom|decisao de juros|taxa de juros", titulo_txt):
        prioridade = "atividade_emprego"
    regras = sorted(_NEWS_RULES, key=lambda r: r[0] != prioridade) \
        if prioridade else _NEWS_RULES
    for categoria, padrao, relevancia, impactos in regras:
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
    ("Europa", "DAX", "dax_nivel", 0, "", "", False, False),
    ("Europa", "FTSE 100", "ftse100_nivel", 0, "", "", False, False),
    ("Europa", "CAC 40", "cac40_nivel", 0, "", "", False, False),
    ("Europa", "FTSE MIB", "ftse_mib_nivel", 0, "", "", False, False),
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
    """(valor, variação, data_ref, coletado_em) da última observação."""
    if frame.empty or column not in frame.columns:
        return None, None, None, None
    values = pd.to_numeric(frame[column], errors="coerce")
    valid = frame[values.notna()]
    if valid.empty:
        return None, None, None, None
    row = valid.iloc[-1]
    base = column
    for suffix in ("_nivel", "_usd", "_var_pct"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    ref = row.get(f"{base}_data_ref")
    if ref is None or (isinstance(ref, float) and math.isnan(ref)):
        ref = row.get("data")
    coletado = row.get("coletado_em") if "coletado_em" in frame.columns else None
    if column.endswith("_var_pct"):
        variation = float(row[column])
        return None, variation, ref, coletado
    var_column = f"{base}_var_pp" if base.startswith("ust_") else f"{base}_var_pct"
    variation = _num(row.get(var_column)) if var_column in frame.columns else None
    return float(row[column]), variation, ref, coletado


# Hora de fechamento aproximada em Brasília (sem horário de verão
# no Brasil; EUA/Europa variam ±1h conforme o DST deles — a margem
# serve só para não rotular parcial como fechamento).
_FECHAMENTO_BRT = {
    "Nikkei 225": 3.5, "Kospi": 3.5, "Hang Seng": 5.0,
    "Xangai Comp.": 4.0, "Taiex": 1.5, "ASX All Ord.": 2.0,
    "Stoxx 600 (ETF)": 13.5, "DAX": 13.5, "FTSE 100": 13.5,
    "CAC 40": 13.5, "FTSE MIB": 13.5,
    "S&P 500": 18.0, "Nasdaq": 18.0, "VIX": 18.0,
    "UST 5a": 18.0, "UST 10a": 18.0, "UST 30a": 18.0,
    # CME/ICE/NY fecham ~17h ET = 19h BRT no inverno americano.
    # Brent/WTI/Ouro/FX de hoje coletados de manhã são parciais
    # (23/12: Brent de hoje vinha parcial:false e o front contornava
    # pela data da edição).
    "Minério de ferro 62% Fe": 19.0, "DXY (dólar global)": 19.0,
    "Petróleo Brent": 19.0, "Petróleo WTI": 19.0, "Ouro": 19.0,
    "EUR/USD": 19.0, "GBP/USD": 19.0, "USD/JPY": 19.0,
    "USD/CNY": 19.0,
}


def _parcial_de(ref_ts, label, coletado_em, agora) -> bool:
    """Parcial = referência do dia da coleta, coletada antes do
    fechamento daquela bolsa (BRT). Hora de coleta gravada manda
    (``coletado_em`` do CSV); sem ela (base antiga), a hora da
    exportação é o proxy — e referência anterior ao dia da coleta
    é fechamento, nunca parcial."""
    if label not in _FECHAMENTO_BRT or ref_ts is None or pd.isna(ref_ts):
        return False
    ref_dia = pd.Timestamp(ref_ts).normalize()
    coletado = pd.to_datetime(coletado_em, errors="coerce", utc=True) \
        if coletado_em is not None else None
    if coletado is not None and pd.notna(coletado):
        hora_brt = coletado.tz_convert("America/Sao_Paulo")
        if ref_dia < hora_brt.normalize().tz_localize(None):
            return False
        if ref_dia > hora_brt.normalize().tz_localize(None):
            return True
        return hora_brt.hour + hora_brt.minute / 60.0 < _FECHAMENTO_BRT[label]
    if ref_dia != agora.normalize():
        return False
    hora = agora.hour + agora.minute / 60.0
    return hora < _FECHAMENTO_BRT[label] if (agora.hour or agora.minute) else True


def _dias_uteis_entre(inicio, fim, mercado=None) -> int:
    """Dias de pregão de ``inicio`` (exclusive) a ``fim``.

    Com ``mercado`` (BR_B3/US_NYSE/...), feriado confirmado não conta
    como atraso: fechamento de 23/12 lido em 28/12 tem 1 pregão de
    idade na B3. Sem mercado ou sem cobertura do calendário, seg–sex.
    """
    if mercado:
        try:
            import feriados_mercado
            pregoes = feriados_mercado.dias_pregao_entre(
                pd.Timestamp(inicio).date(), pd.Timestamp(fim).date(),
                mercado)
        except Exception:
            pregoes = None
        if pregoes is not None:
            return pregoes
    dias, cursor = 0, pd.Timestamp(inicio).normalize()
    alvo = pd.Timestamp(fim).normalize()
    while cursor < alvo:
        cursor += pd.Timedelta(days=1)
        if cursor.weekday() < 5:
            dias += 1
    return dias


# ------------------------------------- dados faltantes (23/12/2026)
# Séries novas de dados_faltantes_coletores.py, em CSV próprio
# (data,valor,fonte,simbolo,coletado_em): minério diário e DXY no
# overnight; DI de janeiro e IFIX no fechamento BR. Mesmas defesas do
# resto: stale (3+ dias úteis) fora, parcial rotulado, horizonte só
# com base real na série. Aprovação própria na auditoria
# (verificar_dados/terminal_shell, 23/12); quem exporta filtra pela
# base de cada série, sem refém do gate de Mercados globais.
def _ler_serie_csv(root: Path, relative: str) -> pd.DataFrame:
    path = Path(root) / relative
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame()
    try:
        frame = pd.read_csv(path)
    except Exception:
        return pd.DataFrame()
    if frame.empty or "data" not in frame.columns:
        return pd.DataFrame()
    frame["data"] = pd.to_datetime(frame["data"], errors="coerce")
    return frame.dropna(subset=["data"]).sort_values("data")


def _pares_de(frame: pd.DataFrame, coluna: str = "valor") -> list:
    if frame.empty or coluna not in frame.columns:
        return []
    valores = pd.to_numeric(frame[coluna], errors="coerce")
    return [(d, float(v)) for d, v in zip(frame["data"], valores)
            if pd.notna(v)]


def _linha_overnight_serie(root, agora, *, group, label, relative,
                           decimals, prefix, up_is_bad, fonte):
    frame = _ler_serie_csv(root, relative)
    pairs = _pares_de(frame)
    if not pairs:
        return None
    pairs = sorted(_pares_limpos(pairs).items())
    ref_ts, value = pairs[-1]
    today_ts = agora.normalize()
    if _dias_uteis_entre(ref_ts, today_ts, "US_NYSE") >= 3:
        return None  # stale: fora, igual ao resto do overnight
    horizontes = horizontes_de(pairs, mode="pct")
    variation = horizontes.get("dia")
    week, week_delta = week_text(pairs, mode="pct")
    resultado = week_change(pairs, mode="pct")
    spark_semana = ([round(v, 4) for d, v in pairs
                     if resultado["base_date"] <= d <= resultado["last_date"]]
                    if resultado else [])
    coletado = None
    if "coletado_em" in frame.columns:
        linhas_ref = frame[frame["data"] == ref_ts]
        if not linhas_ref.empty:
            coletado = linhas_ref.iloc[-1].get("coletado_em")
    parcial = _parcial_de(ref_ts, label, coletado, agora)
    return {
        "spark": [round(v, 4) for _d, v in pairs][-24:],
        "spark_semana": spark_semana,
        "horizontes": horizontes,
        "janelas": janelas_de(pairs, horizontes=horizontes),
        "faixa_12m": faixa_12m_de(pairs),
        "faixa_longa": faixa_longa_de(pairs),
        "spark_12m": spark_12m_de(pairs),
        "group": group,
        "parcial": parcial,
        "label": label,
        "value": prefix + term.fmt_br(value, decimals),
        "variation": variation,
        "variation_text": (term.fmt_br(variation, 2, "%", signed=True)
                           if variation is not None else "—"),
        "week_text": week,
        "week_delta": week_delta,
        "tone": term._tone(variation, up_is_bad=up_is_bad),
        "ref": ref_ts.strftime("%d/%m/%Y"),
        "age_days": int((today_ts - ref_ts).days),
        "fonte": fonte,
        "_ref_ts": ref_ts,
    }


def _linhas_dados_faltantes_overnight(root: Path, agora) -> list[dict]:
    specs = [
        ("Commodities", "Minério de ferro 62% Fe",
         "data/mundo/minerio_ferro_diario.csv", 2, "US$ ", False,
         "futuro CME/COMEX 62% Fe CFR China (TSI) via Yahoo TIO=F, "
         "US$/tonelada seca"),
        ("Câmbio global", "DXY (dólar global)",
         "data/mundo/dxy_diario.csv", 2, "", True,
         "ICE U.S. Dollar Index via Yahoo DX-Y.NYB"),
    ]
    rows = []
    for group, label, relative, decimals, prefix, up_is_bad, fonte in specs:
        row = _linha_overnight_serie(
            root, agora, group=group, label=label, relative=relative,
            decimals=decimals, prefix=prefix, up_is_bad=up_is_bad,
            fonte=fonte)
        if row is not None:
            rows.append(row)
    return rows


def _base_nova_ok(fonte, approved, auditadas) -> bool:
    """Base nova entra se aprovada; auditoria antiga que ainda não
    conhece a base não a apaga (frescor na linha protege, próxima
    auditoria julga). auditadas=None = chamador sem auditoria."""
    if approved is None or fonte in approved:
        return True
    return auditadas is not None and fonte not in auditadas


def _linhas_dados_faltantes_brasil(root: Path, approved=None,
                                   auditadas=None) -> list[dict]:
    """DI de janeiro curto + IFIX, no formato de brazil_close_rows."""
    agora = pd.Timestamp.now(tz="America/Sao_Paulo").tz_localize(None)
    today_ts = agora.normalize()
    rows = []

    def parcial_de(frame, ref_ts):
        if ref_ts != today_ts:
            return False
        coletado = pd.to_datetime(
            frame["coletado_em"].iloc[-1], errors="coerce", utc=True) \
            if "coletado_em" in frame.columns and not frame.empty else None
        if coletado is not None and pd.notna(coletado):
            hora = coletado.tz_convert("America/Sao_Paulo")
            return hora.hour + hora.minute / 60.0 < 18.0
        return agora.hour + agora.minute / 60.0 < 18.0

    # DI futuro: os dois janeiros entre 6 meses e 3 anos (jan/28 e
    # jan/29 em dez/2026; jan/27 vence em dias e é quase a Selic spot).
    di = _ler_serie_csv(root, "data/curto_prazo/di_futuro_janeiro.csv")
    if not _base_nova_ok(term.SRC_DI_JANEIRO, approved, auditadas):
        di = pd.DataFrame()
    if not di.empty and "ticker" in di.columns:
        di["vencimento"] = pd.to_datetime(di.get("vencimento"),
                                          errors="coerce")
        candidatos = []
        for ticker, parte in di.groupby("ticker"):
            venc = parte["vencimento"].max()
            if pd.isna(venc):
                continue
            meses = (venc - today_ts).days / 30.44
            if 6 <= meses <= 36:
                candidatos.append((venc, str(ticker), parte))
        for venc, ticker, parte in sorted(candidatos)[:2]:
            pairs = sorted(_pares_limpos(
                _pares_de(parte, "taxa_pct_aa")).items())
            # Ponto datado em dia sem pregão na B3 é snapshot do
            # fechamento anterior com data do relógio (24/12/2026):
            # fora da série, senão o delta do dia vira 0 contra o
            # ajuste e a semana/mês ganham observação falsa.
            try:
                import feriados_mercado as _fer
                _pregao = [(d, v) for d, v in pairs
                           if _fer.eh_pregao(d, "BR_B3") is not False]
                # Só descarta o ponto de feriado se sobra pregão
                # real; base só com ele não some da tela.
                if _pregao:
                    pairs = _pregao
            except Exception:
                pass
            if not pairs:
                continue
            ref_ts, taxa = pairs[-1]
            if _dias_uteis_entre(ref_ts, today_ts, "BR_B3") >= 3:
                continue
            ultima = parte[parte["data"] == ref_ts].iloc[-1]
            var_bp = _num(ultima.get("var_dia_bp"))
            week, week_delta = week_text(pairs, mode="bp", decimals=0,
                                         suffix=" bp")
            horizontes = horizontes_de(pairs, mode="pp")
            if horizontes.get("dia") is None and var_bp is not None:
                # Dia contra o ajuste anterior (pregão anterior da B3),
                # em p.p. como os demais horizontes de juro.
                horizontes = {**horizontes,
                              "dia": round(var_bp / 100, 4)}
                change_bp, change_rotulo = var_bp, " vs ajuste anterior"
            elif horizontes.get("dia") is not None:
                # Com série (backfill SPRD, 24/12/2026), a face do
                # card mostra o MESMO dia do seletor: último negócio
                # contra o pregão anterior. Mostrar +1 bp vs ajuste
                # na face e −4 bp no seletor dia eram duas histórias.
                change_bp = horizontes["dia"] * 100
                change_rotulo = " vs pregão anterior"
            else:
                change_bp, change_rotulo = None, ""
            rows.append({
                "label": f"DI futuro jan/{venc:%y} (B3)",
                "value": term.fmt_br(taxa, 2, "% a.a."),
                "change": (term.fmt_br(change_bp, 0, " bp", signed=True)
                           + change_rotulo
                           if change_bp is not None else "—"),
                "tone": term._tone(change_bp, up_is_bad=True),
                "ref": ref_ts.strftime("%d/%m/%Y"),
                "raw_value": taxa,
                "raw_delta_bp": change_bp,
                "week_text": week,
                "week_delta": week_delta,
                "horizontes": horizontes,
                "janelas": janelas_de(pairs, mode="pp",
                                      horizontes=horizontes),
                "faixa_12m": faixa_12m_de(pairs),
                "faixa_longa": faixa_longa_de(pairs),
                "spark_12m": spark_12m_de(pairs),
                "parcial": parcial_de(parte, ref_ts),
                "fonte": (f"B3 contrato {ticker} (vencimento "
                          f"{venc:%d/%m/%Y}), último negócio; dia do "
                          "snapshot DerivativeQuotation/DI1, histórico "
                          "do arquivo de pregão SPRD/BVBG.187"),
            })

    # IFIX: histórico oficial B3 (ifix_b3_oficial.csv, backfill
    # 23/12/2026 validado contra fechamentos conhecidos) + snapshot
    # Yahoo do dia quando mais novo (intraday parcial). Dia vem da
    # série ou, no primeiro ponto, da variação declarada pela fonte.
    _ifix_ok = _base_nova_ok(term.SRC_IFIX, approved, auditadas)
    ifix = _ler_serie_csv(root, "data/curto_prazo/ifix_diario.csv") \
        if _ifix_ok else pd.DataFrame()
    ifix_oficial = _ler_serie_csv(
        root, "data/curto_prazo/ifix_b3_oficial.csv") \
        if _ifix_ok else pd.DataFrame()
    _pares = _pares_limpos(_pares_de(ifix_oficial))
    for _d, _v in _pares_limpos(_pares_de(ifix)).items():
        if _d not in _pares or _d > max(_pares):
            _pares[_d] = _v
    pairs = sorted(_pares.items())
    if pairs:
        ref_ts, value = pairs[-1]
        if _dias_uteis_entre(ref_ts, today_ts, "BR_B3") < 3:
            horizontes = horizontes_de(pairs, mode="pct")
            delta = horizontes.get("dia")
            if delta is None and "var_dia_pct" in ifix.columns:
                delta = _num(ifix[ifix["data"] == ref_ts]
                             .iloc[-1].get("var_dia_pct"))
                if delta is not None:
                    horizontes = {**horizontes, "dia": round(delta, 4)}
            week, week_delta = week_text(pairs, mode="pct")
            rows.append({
                "label": "IFIX (fundos imobiliários)",
                "value": term.fmt_br(value, 0),
                "change": (term.fmt_br(delta, 2, "%", signed=True)
                           + " vs pregão anterior"
                           if delta is not None else "—"),
                "tone": term._tone(delta, up_is_bad=False),
                "ref": ref_ts.strftime("%d/%m/%Y"),
                "raw_value": value,
                "raw_delta_pct": delta,
                "week_text": week,
                "week_delta": week_delta,
                "horizontes": horizontes,
                "janelas": janelas_de(pairs, horizontes=horizontes),
                "faixa_12m": faixa_12m_de(pairs),
                "faixa_longa": faixa_longa_de(pairs),
                "spark_12m": spark_12m_de(pairs),
                "parcial": parcial_de(ifix, ref_ts),
                "fonte": ("B3 oficial (indexStatisticsProxy) + Yahoo "
                          "IFIX.SA snapshot do dia" if len(pairs) > 2
                          else "Yahoo IFIX.SA (índice B3), snapshot acumulado"),
            })
    return rows


def overnight_rows(root: Path, *, today=None) -> list[dict]:
    """Overnight global completo a partir de mercados_globais (70 colunas).

    Cada linha carrega a data de referência própria e a idade em dias:
    snapshot de coleta não é tempo real e a tela precisa dizer isso.
    Linha sem observação não entra (ausência declarada no painel).
    Referência de hoje coletada antes do fechamento da bolsa é
    PARCIAL, não fechamento (22/12: Ásia coletada 01:03 BRT rotulada
    "fechamento"); referência com 3+ dias úteis de idade sai da
    lista (Stoxx de 17/12 exibido em 22/12 com semana enganosa).
    """
    frame = term._world_frame(root)
    agora = pd.Timestamp(today) if today is not None else pd.Timestamp.now()
    today_ts = agora.normalize()
    rows = []
    # Base global vazia não apaga minério/DXY (CSV próprio, abaixo).
    specs = _WORLD_SPECS if not frame.empty else []
    for group, label, column, decimals, prefix, suffix, up_is_bad, var_pp in specs:
        value, variation, ref, coletado = _world_cell(frame, column)
        if value is None and variation is None and column.endswith("_nivel"):
            # Base anterior ao histórico europeu: só a variação do dia existe.
            value, variation, ref, coletado = _world_cell(
                frame, column[: -len("_nivel")] + "_var_pct")
            if variation is not None:
                column = column[: -len("_nivel")] + "_var_pct"
        if value is None and variation is None:
            continue
        ref_ts = pd.to_datetime(ref, errors="coerce")
        age = int((today_ts - ref_ts.normalize()).days) if pd.notna(ref_ts) else None
        if pd.notna(ref_ts) and _dias_uteis_entre(ref_ts, today_ts, "US_NYSE" if group.startswith(("EUA", "Futuros EUA", "Juros EUA")) else None) >= 3:
            continue  # stale: fora, em vez de semana sobre dado velho
        # Parcial honesto na raiz: hora de coleta gravada no CSV
        # (coletado_em) vs fechamento BRT da bolsa; base antiga sem
        # a coluna cai no proxy da hora de exportação.
        parcial = _parcial_de(ref_ts, label, coletado, agora)
        grupo = group
        if parcial and "fechamento" in grupo:
            grupo = grupo.replace("(fechamento)", "(parcial)") \
                         .replace("(fechamento anterior)", "(parcial)")
        # Semana e gráfico: histórico da própria coluna, datado pela
        # referência de cada observação (snapshot repetido não vira
        # observação nova). Referência inválida/ausente NÃO entra: linhas
        # antigas sem data_ref viravam a chave "NaT", que ordena depois de
        # qualquer data e aparecia como último ponto falso do gráfico
        # (Ouro 4.489 contra fechamento 3.678, Brent 69,56 contra 87,80).
        # O gráfico do Lá fora é a MESMA semana do número ao lado — do
        # ponto-base da variação semanal até o fechamento. Janela de 24
        # pregões pintava vermelho ao lado de semana verde (S&P, 21/12):
        # leitor via contradição, e era contradição visual mesmo.
        spark, spark_semana = [], []
        horizontes, faixa_12m, faixa_longa, spark_12m = {}, None, None, []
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
            por_ref = {}
            if column in frame.columns:
                values = pd.to_numeric(frame[column], errors="coerce")
                refs = (frame[ref_column] if ref_column in frame.columns
                        else frame["data"])
                for _r, _v in zip(refs, values):
                    _stamp = pd.to_datetime(_r, errors="coerce")
                    if pd.notna(_v) and pd.notna(_stamp):
                        por_ref[pd.Timestamp(_stamp).normalize()] = float(_v)
            pairs = sorted(por_ref.items())
            resultado = week_change(pairs, mode="pp" if var_pp else "pct")
            if resultado is None:
                week, week_delta = ("semana indisponível na base "
                                    "(sem observação de ~7 dias atrás)"), None
            else:
                week_delta = resultado["delta"]
                week = (term.fmt_br(week_delta, 2,
                                    " p.p." if var_pp else "%", signed=True)
                        + f" na semana (vs {resultado['base_date']:%d/%m})")
                spark_semana = [round(por_ref[d], 4) for d in sorted(por_ref)
                                if resultado["base_date"] <= d
                                <= resultado["last_date"]]
            spark = [round(por_ref[d], 4) for d in sorted(por_ref)][-24:]
            # Horizontes do mapa: mesma série datada, janelas maiores.
            # Sem base na tolerância a janela é None (sem chip; a
            # ausência é declarada na nota única sob a grade).
            horizontes = horizontes_de(
                pairs, mode="pp" if var_pp else "pct")
            if variation is not None:
                # Dia = variação do coletor (vs fechamento anterior
                # da fonte). A base do par anterior no CSV pode ser
                # snapshot intraday de ontem, e o chip contradizia o
                # ticker (VIX 23/12: horizontes.dia -0,86% vs
                # variacao_pct +1,18%). Chip e ticker, mesma história.
                horizontes = {**horizontes,
                              "dia": round(float(variation), 4)}
            faixa_12m = faixa_12m_de(pairs)
            faixa_longa = faixa_longa_de(pairs)
            spark_12m = spark_12m_de(pairs)
        rows.append({
            "spark": spark,
            "spark_semana": spark_semana,
            "horizontes": horizontes,
            # Só variação do dia coletada (sem nível): dia existe
            # com faixa None; as outras janelas, sem série, None.
            "janelas": (janelas_de(pairs, mode="pp" if var_pp else "pct",
                                   horizontes=horizontes)
                        if not column.endswith("_var_pct") else {
                            "dia": ({"delta": round(float(variation), 4),
                                     "faixa": None}
                                    if variation is not None else None),
                            "semana": None, "mes": None,
                            "mes_ant": None, "ano": None,
                            "m12": None}),
            "faixa_12m": faixa_12m,
            "faixa_longa": faixa_longa,
            "spark_12m": spark_12m,
            "group": grupo,
            "parcial": parcial,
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
            "_ref_ts": ref_ts if pd.notna(ref_ts) else None,
        })
    # Minério diário e DXY (CSV próprio dos coletores novos): entram
    # antes da checagem de referência atrasada, com as mesmas defesas.
    rows.extend(_linhas_dados_faltantes_overnight(root, agora))
    # Referência atrasada ao lado dos vizinhos do mesmo grupo
    # (Nikkei de ontem entre as outras Ásia de hoje): a linha não é
    # do mesmo pregão e não pode parecer comparável ao fechamento
    # dos vizinhos. Declara na linha; não inventa fechamento.
    for row in rows:
        base_grupo = row["group"].split(" (")[0]
        refs_vizinhos = [r["_ref_ts"] for r in rows
                         if r["group"].split(" (")[0] == base_grupo
                         and r["_ref_ts"] is not None]
        ref_max = max(refs_vizinhos) if refs_vizinhos else None
        atrasada = bool(row["_ref_ts"] is not None and ref_max is not None
                        and row["_ref_ts"] < ref_max)
        row["ref_atrasada"] = atrasada
        row["nota_ref"] = (
            f"referência de {row['ref']}, anterior à dos vizinhos "
            f"({ref_max:%d/%m/%Y}) — não é o mesmo pregão"
            if atrasada else "")
    for row in rows:
        del row["_ref_ts"]
    return rows


def overnight_reading(rows: list[dict]) -> str | None:
    """Uma frase de leitura do overnight (interpretação por regras).

    Só afirma direção quando há sinal conjunto (futuros EUA + VIX);
    sem isso, devolve None e a tela mostra só os números.
    """
    by_label = {row["label"]: row for row in rows}
    # Média dos três futuros exibidos (S&P, Nasdaq e Dow): média
    # de dois com o terceiro na tela era número sem dono.
    fut = [by_label[k]["variation"]
           for k in ("S&P 500 futuro", "Nasdaq futuro", "Dow futuro")
           if k in by_label and by_label[k]["variation"] is not None]
    vix = by_label.get("VIX", {}).get("variation")
    ust = by_label.get("UST 10a", {}).get("variation")
    if not fut:
        return None
    avg = sum(fut) / len(fut)
    # Frase genérica sai: a leitura diz o mecanismo pro Brasil com
    # o número ao lado, ou não diz nada além dos números.
    if avg >= 0.3 and (vix is None or vix <= 0):
        mood = ("ambiente externo ajuda bolsa e real aqui "
                "(menos pressão sobre dólar e curva)")
    elif avg <= -0.3 and (vix is None or vix >= 0):
        mood = ("ambiente externo pressiona dólar e bolsa aqui, "
                "mesmo sem notícia brasileira")
    elif avg > 0 and vix is not None and vix < 0:
        # 24/12: futuros +0,30/+0,29/+0,30 e VIX -1,85% saíam
        # como "sem sinal conjunto" por 0,01 do limiar — sinal
        # havia, era pequeno. Magnitude declarada, sem cravar.
        mood = ("sinal leve de apetite por risco lá fora, "
                "movimento pequeno dos futuros")
    elif avg < 0 and vix is not None and vix > 0:
        mood = ("sinal leve de aversão a risco lá fora, "
                "movimento pequeno dos futuros")
    else:
        mood = "sem sinal conjunto dos futuros e do VIX"
    fut_ref = next((by_label[k]["ref"] for k in ("S&P 500 futuro", "Nasdaq futuro")
                    if k in by_label), None)
    parts = [f"Futuros EUA {term.fmt_br(avg, 2, '%', signed=True)} em média"
             + (f" (ref. {fut_ref})" if fut_ref else "") + f": {mood}"]
    if vix is not None:
        parts.append(f"VIX {term.fmt_br(vix, 2, '%', signed=True)}")
    if ust is not None:
        parts.append(f"UST 10a {term.fmt_br(ust, 2, ' p.p.', signed=True)}")
    return " · ".join(parts) + " (foto da coleta, não tempo real)."


# ------------------------------------------------- fechamento anterior BR
def brazil_close_rows(root: Path, approved: set[str],
                      auditadas=None) -> list[dict]:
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
        # Buraco >10 dias: a observação anterior não é o pregão
        # anterior (mesmo corte do chip de dia, do tile e do
        # ticker). Sem isso o big4 mostrava "dia" contra leitura
        # de semanas atrás enquanto o chip declarava ausência.
        if (previous is not None
                and (pd.Timestamp(last["data"])
                     - pd.Timestamp(previous["data"])).days > 10):
            previous = None
        if previous is not None and float(previous["valor"]) != 0:
            delta = ((value / float(previous["valor"]) - 1) * 100 if delta_mode == "pct"
                     else value - float(previous["valor"]))
        change = (term.fmt_br(delta, 2, "%" if delta_mode == "pct" else " p.p.", signed=True)
                  + " vs pregão anterior") if delta is not None else (
                      "sem pregão anterior na base")
        pairs = list(zip(frame["data"], frame["valor"]))
        week, week_delta = week_text(
            pairs,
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
            "horizontes": horizontes_de(
                pairs, mode="pct" if delta_mode == "pct" else "pp"),
            "janelas": janelas_de(
                pairs, mode="pct" if delta_mode == "pct" else "pp"),
            "faixa_12m": faixa_12m_de(pairs),
            "faixa_longa": faixa_longa_de(pairs),
            "spark_12m": spark_12m_de(pairs),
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
            pares_pre = vertex_pairs.get((vertex["years"], "TAXA_PREF"), [])
            week, week_delta = week_text(
                pares_pre, mode="bp", decimals=0, suffix=" bp")
            horizontes_pre = horizontes_de(pares_pre, mode="pp")
            if horizontes_pre.get("dia") is None and delta is not None:
                # Dia do vértice (vs pregão anterior da curva) em
                # p.p.: janela do dia existe mesmo sem série p/ faixa.
                horizontes_pre = {**horizontes_pre,
                                  "dia": round(delta / 100, 4)}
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
                # Horizontes em p.p. (a tela não usa bp na face).
                "horizontes": horizontes_pre,
                "janelas": janelas_de(pares_pre, mode="pp",
                                      horizontes=horizontes_pre),
                "faixa_12m": faixa_12m_de(pares_pre),
                "faixa_longa": faixa_longa_de(pares_pre),
                "spark_12m": spark_12m_de(pares_pre),
            })
            if vertex["years"] == 5 and vertex.get("real") is not None:
                real_delta = vertex.get("real_delta_day_bp")
                pares_real = vertex_pairs.get((5, "TAXA_IPCA"), [])
                week, week_delta = week_text(
                    pares_real, mode="bp", decimals=0, suffix=" bp")
                horizontes_real = horizontes_de(pares_real, mode="pp")
                if horizontes_real.get("dia") is None \
                        and real_delta is not None:
                    horizontes_real = {**horizontes_real,
                                       "dia": round(real_delta / 100, 4)}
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
                    "horizontes": horizontes_real,
                    "janelas": janelas_de(pares_real, mode="pp",
                                          horizontes=horizontes_real),
                    "faixa_12m": faixa_12m_de(pares_real),
                    "faixa_longa": faixa_longa_de(pares_real),
                    "spark_12m": spark_12m_de(pares_real),
                })
    else:
        rows.append({"label": "Curva ANBIMA", "value": "—",
                     "change": "fora da leitura aprovada", "tone": "", "ref": "—",
                     "week_text": "semana indisponível: base fora da leitura aprovada",
                     "week_delta": None})
    # DI futuro de janeiro + IFIX (coletores novos, CSV próprio):
    # só entram com referência fresca; ausência é declarada na tela.
    rows.extend(_linhas_dados_faltantes_brasil(
        root, approved, auditadas))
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
    if not month_ago.empty and month_ago.iloc[-1]["Data Base"] < \
            last_date - pd.Timedelta(days=45):
        month_ago = month_ago.iloc[0:0]  # buraco: não é "~1 mês"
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
                     f"descontada a inflação de 12 meses "
                     f"{term.fmt_br(ipca12, 2, '%')}, em conta composta "
                     "(não é subtração simples): o que sobrou acima "
                     "da inflação no ano que passou")
            if pct is not None:
                ruler += (f" · percentil {term.fmt_br(pct, 0)} (só cerca de "
                          f"{term.fmt_br(pct, 0)}% dos {len(history)} meses da "
                          "história disponível pagaram menos acima da inflação) "
                          "— régua de comparação, não previsão")
            lines.append({"label": "Juro real já realizado (CDI descontada a inflação, 12 meses)",
                          "value": term.fmt_br(ex_post, 2, "% a.a."), "ruler": ruler})
    curve = term.curve_data(root) if term.SRC_CURVAS in approved else None
    if curve:
        vertex5 = next((v for v in curve["vertices"] if v["years"] == 5), None)
        if vertex5 and vertex5.get("real") is not None:
            lines.append({
                "label": "IPCA+ 5a de mercado (curva ANBIMA)",
                "value": term.fmt_br(vertex5["real"], 2, "% a.a. real"),
                "ruler": (f"inflação embutida no preço em 5 anos "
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
# Voz: assessor vendendo com honestidade. Fato curto -> gancho de
# prateleira (CDB terceiros/debênture incentivada/CRI/CRA/captação)
# -> chamada pra comparar opções. Nunca presumir a carteira do cliente,
# nunca recomendar papel específico nem prometer rentabilidade.



def _signed_pct_from(text) -> float | None:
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
    forced = str(facts.get("scenario") or "").strip().lower()
    if forced in ("dado_novo", "copom_focus", "queda", "alta", "calmo"):
        return forced
    if facts.get("new_data"):
        return "dado_novo"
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


# ------------------------------------------------- glossário de siglas
# Notícia/resumo nunca vão pra tela nem pro cliente com sigla sem
# explicação (queixa do Wallace: "PAF, o cliente tem que adivinhar").
# Regra simples e auditável: troca a sigla pela forma por extenso.
_GLOSSARIO = [
    (r"\bPAF\b", "plano de financiamento da dívida do Tesouro"),
    (r"\bBC\b(?=\s+(reduz|eleva|mantém|mantem|corta|decide|anuncia|prevê|preve))",
     "Banco Central"),
    (r"\bCopom\b", "Copom (comitê de juros do Banco Central)"),
    (r"\bIPCA-15\b", "IPCA-15 (prévia da inflação)"),
    (r"\bIPCA\b(?!\s*\+)(?!-)", "inflação oficial (IPCA)"),
    (r"\bPIB\b", "crescimento da economia (PIB)"),
    (r"\bPTAX\b", "dólar oficial (PTAX)"),
    (r"\bIBC-Br\b", "atividade econômica (IBC-Br)"),
    (r"\bPNAD\b", "pesquisa de emprego (PNAD)"),
    (r"\bCaged\b", "emprego formal (Caged)"),
    (r"\bFGV\b", "FGV (pesquisa de confiança)"),
    (r"\bANBIMA\b", "ANBIMA (mercado de títulos)"),
    (r"\bB3\b", "bolsa (B3)"),
    (r"\bBEA\b", "órgão de estatística dos EUA"),
    (r"\bFed\b", "banco central dos EUA (Fed)"),
    (r"\bFOMC\b", "comitê de juros dos EUA"),
    (r"\bHICP\b", "inflação da Europa"),
    (r"\bPMI\b", "pesquisa de atividade (PMI)"),
    (r"\bECB\b", "Banco Central Europeu"),
]


def glossar_texto(texto: str) -> str:
    """Expande siglas conhecidas; o resto fica como a fonte escreveu."""
    saida = str(texto or "")
    for padrao, troca in _GLOSSARIO:
        saida = re.sub(padrao, troca, saida)
    # Não duplicar quando a fonte já explicou ("prévia da inflação
    # (IPCA-15 (prévia da inflação))" não pode nascer).
    saida = saida.replace("(prévia da inflação) (prévia da inflação)",
                          "(prévia da inflação)")
    # Fonte que já pôs a sigla entre parênteses: "(IPCA-15)" expandido
    # virava "(IPCA-15 (prévia da inflação))" — parêntese dentro de
    # parêntese, gloss duplicado na tela.
    saida = saida.replace("(IPCA-15 (prévia da inflação))",
                          "(IPCA-15, prévia da inflação)")
    saida = re.sub(r"inflação oficial \(IPCA\)(\s*\+)", r"IPCA\1", saida)
    for tecnico, simples in (
            ("papéis corrigidos pela Taxa Selic", "papéis atrelados à Selic"),
            ("composição da dívida pública", "mistura de papéis da dívida"),
            ("leve redução do peso", "redução leve da parcela"),
            ("pretende manter estável", "quer manter estável"),
            ("Taxa Selic", "Selic"),
            ("para o inflação", "para a inflação"),
            ("crescimento do crescimento da economia (PIB)",
             "crescimento da economia (PIB)")):
        saida = saida.replace(tecnico, simples)
    return re.sub(r"\s{2,}", " ", saida).strip()


def resumo_curto(texto: str, limite: int = 190) -> str:
    """Resumo de no máximo ~2 linhas, sem sigla, cortado em frase."""
    limpo = glossar_texto(texto)
    limpo = re.sub(r"\s*The post .*?$", "", limpo, flags=re.I)
    limpo = re.sub(r"\s*appeared first on .*?$", "", limpo, flags=re.I)
    limpo = re.sub(r"[,;:]\s*$", ".", limpo)
    if limpo.startswith("A fonte publicou só o título"):
        return ""
    if len(limpo) <= limite:
        return limpo
    corte = limpo[:limite]
    for sep in (". ", "; ", ", "):
        pos = corte.rfind(sep)
        if pos > limite * 0.55:
            return corte[:pos + 1].strip()
    return corte.rstrip() + "…"


_IMPACTO_CURTO = {
    "fiscal": "Dívida alta mantém o juro longo pressionado — taxa de "
              "emissão segue alta.",
    "juros_bc": "Mexe na expectativa de Selic, que é o que define a taxa "
                "das emissões.",
    "inflacao": "Inflação mexe na expectativa de juros — e na taxa que "
                "as emissões pagam.",
    "credito": "Crédito apertando pede mais critério com o emissor.",
    "atividade_emprego": "Atividade e emprego mexem na pressa do Banco "
                         "Central com os juros.",
    "cambio_bolsa": "Dólar e bolsa mexem no apetite por risco.",
    "commodities": "Commodity mexe em inflação e câmbio.",
    "comercio_tarifas": "Comércio exterior mexe em dólar e inflação.",
}


def impacto_curto(categoria: str) -> str:
    """Uma linha de impacto, só quando há canal; senão, nada (sem ruído)."""
    return _IMPACTO_CURTO.get(str(categoria or ""), "")


def conversation_texts(facts: dict) -> dict[str, str]:
    """Mensagem pronta pro cliente: fato curto → gancho comercial → chamada.

    Correção do Wallace (20/12/2026): NÃO presumir a carteira do cliente
    ("o ponto pra sua carteira continua o mesmo" — não sabemos a carteira
    de ninguém). O ângulo é estratégico pra boletar: o cenário cria a
    janela, e a mensagem abre a conversa de prateleira — CDB de
    terceiros, debênture incentivada, CRI/CRA isento, captação — sem
    recomendar papel específico, sem prometer rentabilidade e deixando
    o risco do emissor explícito. As três versões são três ângulos de
    venda (travar taxa / comparar líquido de imposto / prêmio de
    crédito), não três perfis presumidos.

    Fácil de ajustar quando o Wallace mandar o complemento: os ganchos
    vivem em ``_GANCHOS`` e as chamadas em ``_CHAMADAS``, abaixo.
    """
    date_label = facts.get("date_label") or ""
    agenda = facts.get("agenda")
    scenario = client_scenario(facts)
    selic = _num(facts.get("selic"))
    ipca12 = _num(facts.get("ipca12"))
    ibov_var = _fact_num(facts, "ibov_var_pct", "ibov")
    ptax_var = _fact_num(facts, "ptax_var_pct", "ptax")
    ptax_nivel = _num(facts.get("ptax_nivel"))
    semana = [str(i) for i in (facts.get("semana") or []) if i]
    noticia = facts.get("noticia") if isinstance(facts.get("noticia"), dict) else None
    if noticia and not str(noticia.get("titulo") or "").strip():
        noticia = None
    sem_noticia = bool(facts.get("sem_noticia_relevante")) and noticia is None

    # --- fato de abertura: curto, sem rótulo, sem sigla ---
    def fato() -> str:
        if noticia:
            titulo = glossar_texto(noticia.get("titulo_curto")
                                   or noticia["titulo"]).rstrip(".")
            texto = f"Bom dia, [nome]. {titulo}."
            resumo = resumo_curto(noticia.get("resumo_curto")
                                  or noticia.get("resumo") or "")
            if resumo and resumo.lower() not in titulo.lower():
                texto += f" {resumo if resumo.endswith('.') else resumo + '.'}"
            return texto
        if sem_noticia:
            texto = ("Bom dia, [nome]. Sem manchete relevante hoje nas "
                     "fontes que acompanho — então vou direto ao que "
                     "interessa.")
            if semana:
                texto += " Na semana, " + "; ".join(
                    s.replace(" na semana", "") for s in semana[:2]) + "."
            return texto
        if scenario == "queda":
            bits = []
            if ibov_var is not None:
                bits.append(f"a bolsa caiu {_pct(abs(ibov_var))}")
            if ptax_var is not None and ptax_var > 0:
                bits.append(f"o dólar subiu {_pct(ptax_var)}")
            return ("Bom dia, [nome]. Dia de queda no mercado"
                    + (f": {' e '.join(bits)}" if bits else "")
                    + ". É justamente em dia assim que vale olhar o que "
                      "não depende do pregão.")
        if scenario == "copom_focus":
            return ("Bom dia, [nome]. Semana de decisão de juros"
                    + (f" ({agenda})" if agenda else "")
                    + " — e decisão de juros mexe direto na taxa que as "
                      "emissões pagam.")
        bits = []
        if ptax_nivel is not None:
            bits.append(f"dólar a R$ {term.fmt_br(ptax_nivel, 2)}")
        if ibov_var is not None:
            bits.append("bolsa " + ("em alta" if ibov_var > 0 else
                                    "em queda" if ibov_var < 0 else "estável")
                        + f" ({_pct(ibov_var, signed=True)})")
        if bits:
            return (f"Bom dia, [nome]. Mercado sem susto no último "
                    f"fechamento: {' e '.join(bits)}.")
        return "Bom dia, [nome]. Passando com um ponto rápido de mercado."

    # --- gancho comercial: a janela que o cenário abre ---
    juro_alto = selic is not None and selic >= 10
    cenario_txt = ""
    if selic is not None:
        cenario_txt = f"Selic em {_pct(selic)}"
        if ipca12 is not None:
            cenario_txt += f" e inflação de {_pct(ipca12)} em 12 meses"

    # Contexto macro na voz do Wallace (20/12/2026): 3 modelos naturais,
    # número só no terceiro — nunca a mesma frase robótica todo dia.
    def contexto(modelo: int) -> str:
        if selic is None:
            return ["Do jeito que o juro está, ",
                    "Com o juro nesse nível, ",
                    "Aproveitando o cenário de juros, "][modelo]
        if juro_alto:
            teto = (", acima do teto da meta"
                    if ipca12 is not None and ipca12 > 4.5 else "")
            return ["Com a Selic nesses patamares, ",
                    "Com o juro nesse nível, ",
                    f"A Selic segue em {_pct(selic)}"
                    + (f" e a inflação em {_pct(ipca12)} em 12 meses{teto}"
                       if ipca12 is not None else "")
                    + ": é uma janela boa, então "][modelo]
        return [f"Com a Selic em {_pct(selic)}, ",
                "Mesmo com o juro mais baixo, ",
                "O juro já não está nos patamares de antes, então "
                ][modelo]

    def gancho(angulo: str, modelo: int) -> str:
        ctx = contexto(modelo)
        if angulo == "travar_taxa":  # CDB de terceiros / captação
            if juro_alto:
                return (ctx + "dá pra travar CDB de banco de terceiros "
                        "numa taxa que tende a cair quando o juro começar a "
                        "cair, respeitado o prazo e a cobertura do FGC. "
                        "Posso te mandar o que está na prateleira hoje "
                        "pra você comparar?")
            return (ctx + "vale comparar o que os bancos estão pagando "
                    "em CDB de terceiros antes de deixar dinheiro "
                    "parado rendendo pouco. Posso te mandar as opções?")
        if angulo == "liquido_imposto":  # debênture incentivada
            return (ctx + "debênture incentivada, isenta de imposto de "
                    "renda pra pessoa física, costuma ganhar do CDB "
                    "tributado no líquido — a comparação certa é depois "
                    "do imposto, com o risco da empresa que emite na "
                    "conta. Posso montar essa comparação pra você?")
        # premio_credito: CRI/CRA isento
        return (ctx + "CRI e CRA isentos pra pessoa física pagam "
                "prêmio sobre o CDB — taxa maior porque o risco é do "
                "lastro e do emissor, sem cobertura do FGC. Pra quem "
                "aceita esse risco com critério, é o que mais paga "
                "hoje. Posso te passar 2 ou 3 opções com lastro e "
                "risco explicados?")

    _FECHAMENTOS = [
        "Se preferir, me sinaliza melhor horário para contato.",
        "Se preferir, me sinaliza um horário para contato.",
        "Se quiser, te mando as opções por aqui mesmo.",
    ]
    _ANGULOS = {"conservador": ("travar_taxa", 0),
                "moderado": ("liquido_imposto", 1),
                "arrojado": ("premio_credito", 2)}

    if noticia:
        fonte = str(noticia.get("fonte") or "")
        data = str(noticia.get("data") or "")
        source_line = ("Fontes: " + (f"{fonte} ({data}); " if fonte else "")
                       + "BCB, IBGE e B3. Informativo, sem recomendação "
                         "de papel específico.")
    else:
        source_line = ("Fontes: BCB, IBGE e B3. Informativo, sem "
                       "recomendação de papel específico.")

    def whatsapp(profile: str) -> str:
        angulo, modelo = _ANGULOS[profile]
        paragrafos = [fato(), gancho(angulo, modelo)]
        if agenda and scenario != "copom_focus" and not noticia:
            paragrafos.append(f"Próximo dado que pode mexer nisso: {agenda}.")
        paragrafos.append(_FECHAMENTOS[modelo])
        return "\n\n".join(paragrafos) + "\n" + source_line

    texts = {
        "WhatsApp — conservador": whatsapp("conservador"),
        "WhatsApp — moderado": whatsapp("moderado"),
        "WhatsApp — arrojado/exterior": whatsapp("arrojado"),
    }

    # --- reunião: pauta curta, ângulo de prateleira ---
    pauta = (f"Para a nossa conversa de {date_label}: " if date_label
             else "Para a nossa conversa: ")
    if noticia:
        titulo = glossar_texto(noticia.get("titulo_curto")
                               or noticia["titulo"]).rstrip(".")
        pauta += f"{titulo}. "
    if cenario_txt:
        pauta += (f"O pano de fundo é {cenario_txt} — janela em que CDB "
                  "de terceiros, debênture incentivada e CRI/CRA isento "
                  "pagam taxa que tende a cair junto com o juro. ")
    pauta += ("Quero te mostrar a prateleira de hoje com taxa, prazo, "
              "imposto e risco do emissor lado a lado, e a gente decide "
              "se algum papel faz sentido pro seu prazo.")
    texts["Reunião (1 parágrafo + fontes)"] = pauta + "\n" + source_line

    # --- pergunta de abertura: captação, sem presumir nada ---
    texts["Pergunta para abrir a conversa"] = (
        "“Você tem algum vencimento chegando ou dinheiro parado nos "
        "próximos meses? Se tiver, vale comparar com o que está saindo "
        "de emissão agora, enquanto a taxa está nesse nível.”")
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
                "value": (f"-US$ {term.fmt_br(abs(total_bi), 1, ' bi')}"
                          if total_bi < 0 else
                          f"US$ {term.fmt_br(total_bi, 1, ' bi')}"),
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
