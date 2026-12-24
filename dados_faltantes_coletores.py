# dados_faltantes_coletores.py
# -*- coding: utf-8 -*-
"""Coletores diários dos dados que faltavam na tela (23/12/2026).

Quatro séries, todas a custo zero, fonte pública e data declarada:

- **Minério de ferro diário** — futuro contínuo ``TIO=F`` (Yahoo Finance,
  chart API pública sem chave): contrato CME/COMEX "Iron Ore 62% Fe,
  CFR China (TSI)", US$ por tonelada seca, liquidação financeira sobre o
  índice 62% Fe CFR China. NÃO é o SGX FEF (mais líquido, sem símbolo
  público no Yahoo: ``FEF=F`` responde vazio) nem o spot Platts IODEX
  (pago); o nível acompanha o mesmo benchmark (prova 23/12/2026:
  fechamento 22/12 US$ 89,00/t, SGX FEF na mesma faixa). Substitui, para
  leitura diária, o mensal do FMI (FRED ``PIORECRUSDM``, que continua em
  ``mercados_globais`` como referência mensal — definições distintas,
  nunca misturadas na mesma série).
- **DXY** — ``DX-Y.NYB`` (Yahoo): ICE U.S. Dollar Index (6 moedas).
  É outro índice que o dólar amplo do Fed (``DTWEXBGS``, já coletado);
  entra com o nome próprio, sem substituir o amplo.
- **IFIX** — snapshot do dia ``IFIX.SA`` (Yahoo) + histórico oficial
  B3 em ``ifix_b3_oficial.csv`` (``indexStatisticsProxy/IndexCall/
  GetMonthlyEvolution``, janela de 1 dia = fechamento do dia;
  backfill 23/12/2026 validado: fechamento 2025 = 3775,31 e
  2026-12-22 = 3561,16). Sem proxy de ETF (XFIX11 é preço de cota,
  não pontos do índice). Licença comercial de uso/redistribuição do
  dado B3: decisão pendente do Wallace — registrada, não decidida.
- **DI futuro de janeiro (curto)** — API pública de cotação da B3
  (``DerivativeQuotation/DI1``, a mesma que ``di_futuro_b3.py`` já
  consultava fora do pipeline). Guarda os contratos de janeiro
  (jan/27 em diante) com taxa do último negócio, ajuste do dia
  anterior e variação do dia em bp contra o ajuste. Contrato sem
  negócio no dia fica SEM taxa (o ajuste anterior nunca é disfarçado
  de taxa do dia, defeito do módulo antigo). O snapshot sozinho só
  acumula daqui pra frente — nasceu em 23/12/2026 e o seletor
  semana/mês/ano do card ficou riscado por falta de passado
  (queixa do Wallace, 24/12/2026). O passado vem do arquivo público
  da B3 "Pesquisa por pregão" (``SPRD{yymmdd}.zip``, BVBG.187,
  resumo de derivativos do pregão): ``LastPric`` é o último negócio
  do pregão — a MESMA definição do ``curPrc`` do snapshot, em versão
  de fechamento — e ``PrvsAdjstdQtTax`` é o ajuste anterior.
  ``AdjstdQtTax`` (taxa de ajuste oficial) vai em coluna própria
  para auditoria, nunca misturada em ``taxa_pct_aa``. Dia sem pregão
  devolve ZIP vazio (22 bytes) e não vira observação.

Padrão da casa: rede só com ``TESOURO_ALLOW_NETWORK=1``, toda chamada
via ``http_teto.get_com_teto`` (teto total de parede + retry limitado),
cada série independente (falha de uma não derruba as outras nem apaga
o histórico anterior), escrita atômica, status honesto por série.

Armadilha medida em 23/12/2026: o ``meta.regularMarketPrice`` do
``TIO=F`` está congelado em 2021 (US$ 161,91, ``regularMarketTime``
de ago/2021) enquanto os fechamentos diários estão atuais. Por isso
este coletor usa SOMENTE os fechamentos das barras diárias e ignora
o preço do meta — barra do dia corrente pode vir parcial (intraday)
ou nula; quem rotula parcial é a abertura, pela hora de coleta.
"""

from __future__ import annotations

import io
import json
import math
import re
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote as _url_quote
from xml.etree import ElementTree as _ET
from zoneinfo import ZoneInfo

import pandas as pd

from config import ALLOW_NETWORK, BASE_DIR
from escrita_atomica import salvar_csv_atomico
from http_teto import get_com_teto

TZ = ZoneInfo("America/Sao_Paulo")

MINERIO_CSV = BASE_DIR / "data" / "mundo" / "minerio_ferro_diario.csv"
DXY_CSV = BASE_DIR / "data" / "mundo" / "dxy_diario.csv"
IFIX_CSV = BASE_DIR / "data" / "curto_prazo" / "ifix_diario.csv"
DI_JANEIRO_CSV = BASE_DIR / "data" / "curto_prazo" / "di_futuro_janeiro.csv"

# Teto por chamada: chart JSON responde em segundos ou está fora.
_TETO_S = 12.0
_TENTATIVAS = 2
_YAHOO_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept": "application/json",
}
_B3_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.b3.com.br",
    "Referer": "https://www.b3.com.br/",
}
API_B3_DI1 = "https://cotacao.b3.com.br/mds/api/v1/DerivativeQuotation/DI1"

# Faixas de sanidade (ordem de grandeza, não régua de mercado): fora
# delas o ponto é descartado e a série confessa, em vez de publicar
# um número quebrado de uma fonte que mudou de escala.
_FAIXAS = {
    "minerio": (20.0, 400.0),    # US$/t seca, 62% Fe CFR China
    "dxy": (50.0, 200.0),        # pontos do ICE Dollar Index
    "ifix": (500.0, 20000.0),    # pontos do IFIX
    "di_taxa": (0.0, 30.0),      # % a.a.
}


def _agora() -> datetime:
    return datetime.now(TZ)


def _exigir_rede() -> None:
    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (modo offline do runtime). Rode o job de "
            "atualização com TESOURO_ALLOW_NETWORK=1.")


def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _dentro_da_faixa(chave: str, valor: float | None) -> bool:
    if valor is None:
        return False
    lo, hi = _FAIXAS[chave]
    return lo <= valor <= hi


# ------------------------------------------------------------------ Yahoo
def _yahoo_chart(simbolo: str, range_: str = "2y") -> dict:
    """Payload cru do chart do Yahoo; levanta em falha de rede/formato."""
    _exigir_rede()
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{_url_quote(simbolo, safe='')}?range={range_}&interval=1d")
    resp = get_com_teto(url, headers=_YAHOO_HEADERS,
                        teto_total_s=_TETO_S, tentativas=_TENTATIVAS)
    resp.raise_for_status()
    result = (resp.json().get("chart", {}).get("result") or [None])[0]
    if not result:
        raise RuntimeError(f"Yahoo sem resultado para {simbolo}")
    return result


def _fechamentos_yahoo(result: dict, chave_faixa: str) -> pd.DataFrame:
    """Fechamentos diários das barras (data no fuso da bolsa, valor).

    O ``meta.regularMarketPrice`` é ignorado de propósito (ver docstring
    do módulo: no TIO=F ele está congelado em 2021).
    """
    timestamps = result.get("timestamp") or []
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    closes = quote.get("close") or []
    meta = result.get("meta") or {}
    tz = meta.get("exchangeTimezoneName") or "UTC"
    n = min(len(timestamps), len(closes))
    if n == 0:
        return pd.DataFrame(columns=["data", "valor"])
    datas = pd.to_datetime(pd.Series(timestamps[:n]), unit="s",
                           utc=True, errors="coerce")
    try:
        datas = datas.dt.tz_convert(tz).dt.tz_localize(None)
    except Exception:
        datas = datas.dt.tz_localize(None)
    df = pd.DataFrame({
        "data": datas.dt.normalize(),
        "valor": pd.to_numeric(pd.Series(closes[:n]), errors="coerce"),
    }).dropna(subset=["data", "valor"])
    lo, hi = _FAIXAS[chave_faixa]
    df = df[(df["valor"] >= lo) & (df["valor"] <= hi)]
    return (df.sort_values("data")
              .drop_duplicates(subset=["data"], keep="last")
              .reset_index(drop=True))


def _mesclar_serie(destino: Path, novo: pd.DataFrame,
                   colunas: list[str]) -> pd.DataFrame:
    """Sobrepõe por data sem apagar o histórico anterior à janela nova."""
    if destino.exists() and destino.stat().st_size > 0:
        try:
            antigo = pd.read_csv(destino)
            antigo["data"] = pd.to_datetime(antigo.get("data"),
                                            errors="coerce")
            antigo = antigo.dropna(subset=["data"])
        except Exception:
            antigo = pd.DataFrame(columns=colunas)
    else:
        antigo = pd.DataFrame(columns=colunas)
    partes = [p for p in (antigo, novo) if p is not None and not p.empty]
    if not partes:
        return pd.DataFrame(columns=colunas)
    df = pd.concat(partes, ignore_index=True)
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df = df.dropna(subset=["data"]).sort_values("data")
    df = df.drop_duplicates(subset=["data"], keep="last").reset_index(drop=True)
    for coluna in colunas:
        if coluna not in df.columns:
            df[coluna] = None
    return df[colunas]


def _atualizar_serie_yahoo(simbolo: str, chave: str, destino: Path,
                           fonte: str) -> pd.DataFrame:
    result = _yahoo_chart(simbolo, range_="2y")
    historico = _fechamentos_yahoo(result, chave)
    if historico.empty:
        raise RuntimeError(f"{simbolo}: nenhum fechamento válido na resposta")
    historico["fonte"] = fonte
    historico["simbolo"] = simbolo
    historico["coletado_em"] = _agora().isoformat(timespec="seconds")
    colunas = ["data", "valor", "fonte", "simbolo", "coletado_em"]
    df = _mesclar_serie(destino, historico, colunas)
    df["data"] = pd.to_datetime(df["data"]).dt.strftime("%Y-%m-%d")
    destino.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(df, destino, index=False)
    return df


def atualizar_minerio_ferro_diario(destino: Path = MINERIO_CSV) -> pd.DataFrame:
    """Minério 62% Fe CFR China (futuro CME TIO=F via Yahoo), US$/t seca."""
    return _atualizar_serie_yahoo(
        "TIO=F", "minerio", Path(destino),
        "Yahoo Finance TIO=F — futuro CME/COMEX Iron Ore 62% Fe CFR China "
        "(TSI), US$/tonelada seca, fechamento diário")


def atualizar_dxy_diario(destino: Path = DXY_CSV) -> pd.DataFrame:
    """DXY (ICE U.S. Dollar Index, DX-Y.NYB via Yahoo), em pontos."""
    return _atualizar_serie_yahoo(
        "DX-Y.NYB", "dxy", Path(destino),
        "Yahoo Finance DX-Y.NYB — ICE U.S. Dollar Index (DXY, 6 moedas), "
        "fechamento diário")


def atualizar_ifix_diario(destino: Path = IFIX_CSV) -> pd.DataFrame:
    """IFIX (IFIX.SA via Yahoo): snapshot do dia acumulado na série local.

    Sem histórico na fonte (só o ponto corrente), cada coleta grava o
    dia corrente; ``var_dia_pct``/``fechamento_anterior`` vêm do meta da
    própria resposta (variação declarada pela fonte, sem datar o
    fechamento anterior por chute de calendário).
    """
    destino = Path(destino)
    result = _yahoo_chart("IFIX.SA", range_="1mo")
    pontos = _fechamentos_yahoo(result, "ifix")
    if pontos.empty:
        raise RuntimeError("IFIX.SA: nenhum ponto válido na resposta")
    meta = result.get("meta") or {}
    ultimo = pontos.iloc[-1]
    linha = pd.DataFrame([{
        "data": ultimo["data"],
        "valor": float(ultimo["valor"]),
        "var_dia_pct": _num(meta.get("regularMarketChangePercent")),
        "fechamento_anterior": _num(meta.get("chartPreviousClose")),
        "fonte": ("Yahoo Finance IFIX.SA — IFIX (índice B3 de fundos "
                  "imobiliários), pontos; snapshot acumulado, fonte sem "
                  "histórico"),
        "simbolo": "IFIX.SA",
        "coletado_em": _agora().isoformat(timespec="seconds"),
    }])
    colunas = ["data", "valor", "var_dia_pct", "fechamento_anterior",
               "fonte", "simbolo", "coletado_em"]
    df = _mesclar_serie(destino, linha, colunas)
    df["data"] = pd.to_datetime(df["data"]).dt.strftime("%Y-%m-%d")
    destino.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(df, destino, index=False)
    return df


# --------------------------------------------------------------------- DI
def _parse_snapshot_b3(payload: dict) -> pd.DataFrame:
    """Contratos DI de janeiro do snapshot da B3, com data declarada.

    A data de referência é o ``Msg.dtTm`` da própria resposta (relógio
    da B3), nunca o relógio do servidor: coleta de fim de semana não
    pode datar o snapshot de sábado. ``BizSts`` diferente de OK é
    falha confessada, não snapshot vazio silencioso.
    """
    biz = (payload.get("BizSts") or {}).get("cd")
    if biz != "OK":
        raise RuntimeError(f"B3 DerivativeQuotation/DI1: BizSts={biz!r}")
    dt_raw = (payload.get("Msg") or {}).get("dtTm")
    try:
        momento = datetime.strptime(str(dt_raw), "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        raise RuntimeError(f"B3 DI1: Msg.dtTm ilegível: {dt_raw!r}")
    # Snapshot datado em dia sem pregão na B3 (feriado/fim de
    # semana, ex. coleta 24/12 00:23) é o fechamento do pregão
    # anterior, não observação do feriado: datar pelo relógio da
    # B3 criava ponto falso em 24/12, delta do seletor 0 contra
    # +3 bp do card e "parcial" em dia sem sessão (24/12/2026).
    dia_ref = momento.date()
    try:
        import feriados_mercado as _fer
        for _ in range(10):
            if _fer.eh_pregao(dia_ref, "BR_B3") is not False:
                break
            dia_ref -= timedelta(days=1)
    except Exception:
        pass
    linhas = []
    for item in payload.get("Scty") or []:
        ticker = str(item.get("symb") or "")
        # Só janeiro (DI1Faa): é o contrato curto da tela (jan/28, jan/29)
        # e o mesmo ticker ao longo do tempo sustenta semana/mês honestos.
        if not re.fullmatch(r"DI1F\d{2}", ticker):
            continue
        qtn = item.get("SctyQtn") or {}
        resumo = ((item.get("asset") or {}).get("AsstSummry") or {})
        taxa = _num(qtn.get("curPrc"))
        ajuste = _num(qtn.get("prvsDayAdjstmntPric"))
        if taxa is not None and not _dentro_da_faixa("di_taxa", taxa):
            taxa = None
        linhas.append({
            "data": dia_ref.isoformat(),
            "ticker": ticker,
            "vencimento": resumo.get("mtrtyCode"),
            # Sem negócio no dia, taxa fica vazia: ajuste anterior é
            # referência de variação, não taxa do dia.
            "taxa_pct_aa": taxa,
            "ajuste_anterior_pct_aa": ajuste,
            "var_dia_bp": (round((taxa - ajuste) * 100, 2)
                           if taxa is not None and ajuste is not None
                           else None),
            "contratos_negociados": resumo.get("traddCtrctsQty"),
            "contratos_abertos": resumo.get("opnCtrcts"),
            "fonte": "B3 cotacao.b3.com.br DerivativeQuotation/DI1",
            "coletado_em": momento.replace(tzinfo=TZ).isoformat(
                timespec="seconds"),
        })
    if not linhas:
        raise RuntimeError("B3 DI1: nenhum contrato de janeiro no snapshot")
    return pd.DataFrame(linhas).sort_values("ticker").reset_index(drop=True)


def atualizar_di_futuro_janeiro(destino: Path = DI_JANEIRO_CSV) -> pd.DataFrame:
    """Snapshot diário dos DI de janeiro, acumulado por (data, ticker).

    Depois do snapshot, completa o passado que faltar (arquivo SPRD
    da B3) com orçamento de tempo por rodada: sem isso o seletor
    semana/mês/ano do card fica riscado até a série acumular um ano
    de coletas (24/12/2026). Falha do backfill não derruba o
    snapshot já gravado — confessa no print e a próxima rodada tenta
    de novo (datas já completadas não são rebaixadas).
    """
    _exigir_rede()
    destino = Path(destino)
    resp = get_com_teto(API_B3_DI1, headers=_B3_HEADERS,
                        teto_total_s=_TETO_S, tentativas=_TENTATIVAS)
    resp.raise_for_status()
    novo = _parse_snapshot_b3(resp.json())
    colunas = list(novo.columns)
    if destino.exists() and destino.stat().st_size > 0:
        try:
            antigo = pd.read_csv(destino)
        except Exception:
            antigo = pd.DataFrame(columns=colunas)
    else:
        antigo = pd.DataFrame(columns=colunas)
    partes = [p for p in (antigo, novo) if p is not None and not p.empty]
    df = pd.concat(partes, ignore_index=True)
    df = (df.sort_values(["data", "ticker"])
            .drop_duplicates(subset=["data", "ticker"], keep="last")
            .reset_index(drop=True))
    destino.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(df, destino, index=False)
    try:
        resumo = atualizar_di_futuro_janeiro_historico(
            destino, dias=400, orcamento_s=60.0)
        print(f"[DADOS FALTANTES] di_futuro_janeiro histórico: "
              f"{resumo['datas_novas']} pregões completados, "
              f"{resumo['restantes']} restantes, "
              f"{resumo['falhas']} falhas")
        df = pd.read_csv(destino)
    except Exception as erro:  # snapshot vale sem o passado
        print(f"[DADOS FALTANTES] di_futuro_janeiro histórico FALHOU "
              f"({erro}); snapshot do dia preservado")
    return df


# ------------------------------------------- DI: passado (SPRD/BVBG.187)
URL_SPRD_B3 = ("https://www.b3.com.br/pesquisapregao/download"
               "?filelist=SPRD{yymmdd}.zip")
_FONTE_SPRD = ("B3 Pesquisa por pregão SPRD (BVBG.187) — LastPric "
               "(último negócio do pregão)")


def _vencimento_di_janeiro(ticker: str) -> str | None:
    """Vencimento do DI1Faa: primeiro dia útil de janeiro do ano aa.

    1º de janeiro é feriado nacional, então é o primeiro dia de
    semana a partir de 02/01 (confere com o mtrtyCode do snapshot:
    DI1F27 2027-01-04, DI1F28 2028-01-03, DI1F29 2029-01-02). O
    BVBG.187 não traz o vencimento; sem ele a abertura descarta o
    contrato (não sabe se está entre 6 e 36 meses).
    """
    m = re.fullmatch(r"DI1F(\d{2})", str(ticker))
    if not m:
        return None
    dia = date(2000 + int(m.group(1)), 1, 2)
    while dia.weekday() >= 5:
        dia += timedelta(days=1)
    return dia.isoformat()


def _parse_sprd_b3(content: bytes, dia: date) -> pd.DataFrame:
    """DI de janeiro de um ``SPRD{yymmdd}.zip`` (BVBG.187).

    ZIP externo -> ZIP interno -> XMLs do pregão (preliminar e
    definitivo; usa o de maior nome, o último publicado). Dia sem
    pregão: ZIP vazio -> DataFrame vazio, sem observação inventada.
    ``TradDt`` diferente do dia pedido descarta o arquivo inteiro:
    datar pelo nome do arquivo sem conferir o conteúdo é como o
    snapshot de feriado virou ponto falso em 24/12/2026.
    """
    colunas = ["data", "ticker", "vencimento", "taxa_pct_aa",
               "ajuste_anterior_pct_aa", "var_dia_bp",
               "contratos_negociados", "contratos_abertos",
               "taxa_ajuste_pct_aa", "fonte", "coletado_em"]
    try:
        externo = zipfile.ZipFile(io.BytesIO(content))
        internos = [n for n in externo.namelist()
                    if n.lower().endswith(".zip")]
        if not internos:
            return pd.DataFrame(columns=colunas)
        interno = zipfile.ZipFile(io.BytesIO(externo.read(internos[0])))
    except zipfile.BadZipFile:
        return pd.DataFrame(columns=colunas)
    xmls = [n for n in interno.namelist() if n.lower().endswith(".xml")]
    if not xmls:
        return pd.DataFrame(columns=colunas)
    coletado = _agora().isoformat(timespec="seconds")
    linhas = []
    with interno.open(max(xmls)) as arquivo:
        for _evento, el in _ET.iterparse(arquivo, events=("end",)):
            if not el.tag.endswith("}PricRpt"):
                continue
            ticker = el.findtext(".//{*}TckrSymb") or ""
            if re.fullmatch(r"DI1F\d{2}", ticker):
                trad_dt = el.findtext(".//{*}TradDt/{*}Dt")
                if trad_dt != dia.isoformat():
                    return pd.DataFrame(columns=colunas)
                taxa = _num(el.findtext(".//{*}LastPric"))
                if taxa is not None and not _dentro_da_faixa(
                        "di_taxa", taxa):
                    taxa = None
                ajuste = _num(el.findtext(".//{*}PrvsAdjstdQtTax"))
                linhas.append({
                    "data": dia.isoformat(),
                    "ticker": ticker,
                    "vencimento": _vencimento_di_janeiro(ticker),
                    # Sem negócio no pregão (sem LastPric), taxa
                    # vazia — mesma regra do snapshot. A taxa de
                    # ajuste oficial vai na coluna própria.
                    "taxa_pct_aa": taxa,
                    "ajuste_anterior_pct_aa": ajuste,
                    "var_dia_bp": (round((taxa - ajuste) * 100, 2)
                                   if taxa is not None
                                   and ajuste is not None else None),
                    # RglrTxsQty é nº de negócios, não de contratos:
                    # não renomear para contratos_negociados.
                    "contratos_negociados": None,
                    "contratos_abertos": _num(
                        el.findtext(".//{*}OpnIntrst")),
                    "taxa_ajuste_pct_aa": _num(
                        el.findtext(".//{*}AdjstdQtTax")),
                    "fonte": _FONTE_SPRD,
                    "coletado_em": coletado,
                })
            el.clear()
    if not linhas:
        return pd.DataFrame(columns=colunas)
    return (pd.DataFrame(linhas, columns=colunas)
              .sort_values("ticker").reset_index(drop=True))


def atualizar_di_futuro_janeiro_historico(
        destino: Path = DI_JANEIRO_CSV, *, dias: int = 400,
        orcamento_s: float | None = None,
        hoje: date | None = None) -> dict:
    """Completa pregões passados do DI de janeiro via SPRD da B3.

    Só datas anteriores a hoje (o pregão corrente é do snapshot).
    Prioridade: últimos 70 dias primeiro (bases de semana/mês/mês
    anterior do seletor), depois o resto do mais antigo para o mais
    novo (base de ano/12m é o fechamento de dezembro anterior).
    Data já completada pelo SPRD não é rebaixada; data que só tem
    snapshot intradiário é refeita uma vez com o fechamento do
    pregão (LastPric), com a fonte declarada na linha. Feriado
    conhecido (calendário B3) nem é pedido; fora da cobertura do
    calendário, ZIP vazio = sem pregão, sem observação gravada.
    ``orcamento_s`` limita o tempo por rodada — o que faltar fica
    para a próxima, contado em ``restantes``.
    """
    _exigir_rede()
    destino = Path(destino)
    hoje = hoje or _agora().date()
    if destino.exists() and destino.stat().st_size > 0:
        try:
            antigo = pd.read_csv(destino)
        except Exception:
            antigo = pd.DataFrame()
    else:
        antigo = pd.DataFrame()
    completadas: set[str] = set()
    if not antigo.empty and "fonte" in antigo.columns:
        completadas = set(antigo.loc[
            antigo["fonte"].astype(str).str.contains("SPRD", na=False),
            "data"].astype(str))
    try:
        import feriados_mercado as _fer
        eh_pregao = lambda d: _fer.eh_pregao(d, "BR_B3")  # noqa: E731
    except Exception:
        eh_pregao = lambda d: None  # noqa: E731
    candidatas = []
    for i in range(1, dias + 1):
        dia = hoje - timedelta(days=i)
        if dia.weekday() >= 5 or dia.isoformat() in completadas:
            continue
        if eh_pregao(dia) is False:
            continue
        candidatas.append(dia)
    recentes = sorted((d for d in candidatas
                       if (hoje - d).days <= 70), reverse=True)
    antigas = sorted(d for d in candidatas if (hoje - d).days > 70)
    fila = recentes + antigas
    inicio = time.monotonic()
    novas, falhas, tentadas, gravadas = [], 0, 0, 0

    def _gravar():
        # Grava em lotes: backfill longo interrompido não perde o
        # que já baixou (a próxima rodada pula datas completadas).
        nonlocal antigo, novas, gravadas
        if not novas:
            return
        partes = [p for p in (antigo, *novas)
                  if p is not None and not p.empty]
        df = pd.concat(partes, ignore_index=True)
        antigo = (df.sort_values(["data", "ticker"])
                    .drop_duplicates(subset=["data", "ticker"],
                                     keep="last")
                    .reset_index(drop=True))
        destino.parent.mkdir(parents=True, exist_ok=True)
        salvar_csv_atomico(antigo, destino, index=False)
        gravadas += len(novas)
        novas = []

    for dia in fila:
        if (orcamento_s is not None and tentadas
                and time.monotonic() - inicio > orcamento_s):
            break
        tentadas += 1
        url = URL_SPRD_B3.format(yymmdd=dia.strftime("%y%m%d"))
        try:
            resp = get_com_teto(url, headers=_B3_HEADERS,
                                teto_total_s=30.0, tentativas=2)
            resp.raise_for_status()
            frame = _parse_sprd_b3(resp.content, dia)
        except Exception:
            falhas += 1
            continue
        if not frame.empty:
            novas.append(frame)
            if len(novas) >= 40:
                _gravar()
    restantes = len(fila) - tentadas
    _gravar()
    if not gravadas and falhas and tentadas == falhas:
        raise RuntimeError(
            f"DI histórico SPRD: {falhas} datas tentadas, todas "
            "falharam; histórico anterior preservado")
    return {"datas_novas": gravadas, "tentadas": tentadas,
            "restantes": restantes, "falhas": falhas}


# -------------------------------------------------------------- orquestra
_COLETORES = (
    ("minerio_ferro_diario", atualizar_minerio_ferro_diario),
    ("dxy_diario", atualizar_dxy_diario),
    ("ifix_diario", atualizar_ifix_diario),
    ("di_futuro_janeiro", atualizar_di_futuro_janeiro),
)


def atualizar_dados_faltantes() -> dict:
    """Roda os quatro coletores; falha parcial confessa e não derruba.

    Retorna ``{nome: {"ok": bool, "linhas": int, "ultimo": {...}|None,
    "erro": str|None}}``. Levanta só se NENHUM coletor teve sucesso
    (aí não há resto para publicar e sucesso seria falso).
    """
    status: dict = {}
    for nome, coletor in _COLETORES:
        try:
            df = coletor()
            ultimo = None
            if df is not None and not df.empty:
                linha = df.iloc[-1]
                ultimo = {str(k): (None if pd.isna(v) else v)
                          for k, v in linha.items()
                          if k in ("data", "valor", "ticker",
                                   "taxa_pct_aa", "var_dia_bp",
                                   "var_dia_pct")}
            status[nome] = {"ok": True, "linhas": int(len(df)),
                            "ultimo": ultimo, "erro": None}
            print(f"[DADOS FALTANTES] {nome}: ok ({len(df)} linhas, "
                  f"último {ultimo})")
        except Exception as erro:  # série isolada não derruba a rodada
            status[nome] = {"ok": False, "linhas": 0, "ultimo": None,
                            "erro": str(erro)}
            print(f"[DADOS FALTANTES] {nome}: FALHOU ({erro}); "
                  "histórico anterior preservado")
    if not any(item["ok"] for item in status.values()):
        raise RuntimeError(
            "Dados faltantes: nenhum coletor teve sucesso; "
            + "; ".join(f"{n}: {i['erro']}" for n, i in status.items()))
    return status


if __name__ == "__main__":
    import json

    print(json.dumps(atualizar_dados_faltantes(),
                     ensure_ascii=False, indent=2, default=str))


def atualizar_ifix_b3_oficial(base_dir: Path, *, dias: int = 400) -> dict:
    """Backfill/atualiza fechamentos diários oficiais do IFIX (B3).

    Endpoint público sistemaswebb3-listados indexStatisticsProxy/
    IndexCall/GetMonthlyEvolution com janela de 1 dia devolve o
    fechamento daquele dia ([] em dia sem pregão). Grava separado do
    snapshot Yahoo em data/curto_prazo/ifix_b3_oficial.csv, merge
    atômico, só dias úteis ainda ausentes. Fonte declarada na linha.
    Licença comercial: decisão do Wallace (registrada, não decidida).
    """
    import base64 as _b64
    if not ALLOW_NETWORK:
        raise RuntimeError("rede desligada (TESOURO_ALLOW_NETWORK != 1)")
    path = Path(base_dir) / "data/curto_prazo/ifix_b3_oficial.csv"
    existentes: dict[str, float] = {}
    if path.exists():
        for linha in path.read_text(encoding="utf-8").splitlines()[1:]:
            partes = linha.split(",")
            if len(partes) >= 2:
                try:
                    existentes[partes[0]] = float(partes[1])
                except ValueError:
                    pass
    hoje = datetime.now(tz=ZoneInfo("America/Sao_Paulo")).date()
    coletado = hoje.isoformat()
    novos = 0
    for i in range(dias, -1, -1):
        dia = hoje - timedelta(days=i)
        if dia.weekday() >= 5 or dia.isoformat() in existentes:
            continue
        payload = _b64.b64encode(json.dumps({
            "language": "pt-br", "index": "IFIX",
            "dateInitial": dia.isoformat(),
            "dateFinal": dia.isoformat()}).encode()).decode()
        url = ("https://sistemaswebb3-listados.b3.com.br/"
               "indexStatisticsProxy/IndexCall/GetMonthlyEvolution/"
               + payload)
        try:
            resp = get_com_teto(url, headers=_B3_HEADERS,
                                teto_total_s=30, tentativas=2)
            resp.raise_for_status()
            dados = resp.json()
        except Exception:
            continue
        if isinstance(dados, list) and dados:
            valor = dados[0].get("indexClosingRate")
            if valor is not None and 500 < float(valor) < 20000:
                existentes[dia.isoformat()] = float(valor)
                novos += 1
    if not existentes:
        raise RuntimeError("IFIX B3 oficial: nenhum fechamento obtido")
    path.parent.mkdir(parents=True, exist_ok=True)
    linhas = ["data,valor,fonte,coletado_em"]
    for dia in sorted(existentes):
        linhas.append(
            f"{dia},{existentes[dia]},"
            "B3 indexStatisticsProxy GetMonthlyEvolution,"
            f"{coletado}")
    tmp = path.with_suffix(".csv.tmp")
    tmp.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    tmp.replace(path)
    return {"path": str(path), "pontos": len(existentes),
            "novos": novos, "ultimo": max(existentes)}
