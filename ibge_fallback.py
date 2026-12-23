# -*- coding: utf-8 -*-
"""Fallbacks oficiais quando o SIDRA (apisidra.ibge.gov.br) bloqueia.

Rodada de 23/12/2026: IPCA, IPCA-15, PIM, PMS, PMC, PIB e PNAD
tomaram 403 no CI (IP de datacenter do GitHub) com os mesmos
endpoints respondendo 200 em ~1s fora do CI — WAF/rate-limit por IP,
não endpoint/UA quebrado. Duas vias oficiais alternativas, nesta
ordem:

1. ``servicodados.ibge.gov.br/api/v3/agregados`` — a outra API do
   próprio IBGE, mesmo dado/tabela/variável/classificação, host
   diferente (pode não cair na mesma regra de WAF) e payload bem
   menor (IPCA 60m: 1,2 KB contra 15 KB do SIDRA). Conferido em
   23/12/2026 contra os caches: PIB 3T2026, PNAD 202610=5,1 e
   PIM/PMS/PMC batem com o SIDRA.
2. SGS/BCB para as séries que o BCB republica idênticas (só onde
   conferido contra o cache): IPCA=433, IPCA-15=7478 (dez/2026
   0,67 já estava lá no dia da divulgação), PNAD desocupação=24369
   (histórico desde 03/2012; data = mês final do trimestre móvel,
   01/10/2026=5,1 = ago-set-out/2026). PIM/PMS/PMC/PIB NÃO têm
   código SGS conferido aqui — sem inventar código, ficam no
   servicodados + cache preservado.

Fallback que salva a série NÃO é sucesso silencioso: cada uso entra
em ``AVISOS_FALLBACK`` e o orquestrador confessa no
``status_coleta.json`` (campo ``avisos``) e no log. Se todas as vias
falham, o erro original do SIDRA sobe nomeando as tentativas — a
falha continua falha, com o cache anterior preservado.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Optional

import pandas as pd

from config import ALLOW_NETWORK

logger = logging.getLogger(__name__)

AVISOS_FALLBACK: list[str] = []


def registrar_aviso(msg: str) -> None:
    AVISOS_FALLBACK.append(msg)
    logger.warning("[fallback] %s", msg)
    print(f"    ⚠ [fallback] {msg}")


def baixar_agregado_ibge(
    tabela: int,
    variaveis: list[int],
    periodos: int = 60,
    classificacao: Optional[str] = None,
) -> dict[str, list[dict]]:
    """servicodados/agregados -> {variavel: [{periodo, valor, categoria}]}.

    ``periodo`` vem como o SIDRA (YYYYMM mensal; YYYY0T trimestral;
    PNAD trimestre móvel YYYYMM do mês final). ``categoria`` é o
    código da classificação (ex.: setor do PIB), '' sem classificação.
    Valor ausente no IBGE vem como '...'/'-' e é descartado.
    """
    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Rode o job com "
            "TESOURO_ALLOW_NETWORK=1.")
    vars_url = "|".join(str(v) for v in variaveis)
    url = (
        f"https://servicodados.ibge.gov.br/api/v3/agregados/{tabela}"
        f"/periodos/-{int(periodos)}/variaveis/{vars_url}"
        f"?localidades=N1[all]"
    )
    if classificacao:
        url += f"&classificacao={classificacao}"

    from http_teto import get_com_teto

    resp = get_com_teto(url, teto_total_s=20.0, tentativas=2)
    resp.raise_for_status()
    dados = resp.json()

    saida: dict[str, list[dict]] = {}
    for bloco in dados or []:
        variavel = str(bloco.get("id", ""))
        linhas: list[dict] = []
        for resultado in bloco.get("resultados", []):
            categoria = ""
            for clas in resultado.get("classificacoes", []):
                cats = clas.get("categoria", {}) or {}
                if cats:
                    categoria = str(next(iter(cats)))
            for serie in resultado.get("series", []):
                for periodo, valor in (serie.get("serie", {}) or {}).items():
                    num = pd.to_numeric(
                        str(valor).replace(",", "."), errors="coerce")
                    if pd.notna(num):
                        linhas.append({
                            "periodo": str(periodo),
                            "valor": float(num),
                            "categoria": categoria,
                        })
        if linhas:
            saida[variavel] = linhas
    if not saida:
        raise ValueError(
            f"servicodados tabela {tabela} vars {variaveis}: sem valores.")
    return saida


def baixar_serie_sgs(codigo: int, meses: int = 61) -> pd.DataFrame:
    """SGS/BCB por intervalo de datas -> DataFrame [data, valor].

    ``/ultimos/60`` o SGS recusa (400, quantidade máxima — medido
    23/12/2026); intervalo de datas não tem esse teto. ``meses``
    grande (ex.: 200) traz o histórico da PNAD desde 2012.
    """
    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Rode o job com "
            "TESOURO_ALLOW_NETWORK=1.")
    fim = date.today()
    inicio = fim - timedelta(days=int(meses * 30.44) + 62)
    url = (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{int(codigo)}"
        f"/dados?formato=json&dataInicial={inicio:%d/%m/%Y}"
        f"&dataFinal={fim:%d/%m/%Y}"
    )
    from http_teto import get_com_teto

    resp = get_com_teto(url, teto_total_s=20.0, tentativas=2)
    resp.raise_for_status()
    dados = resp.json()
    if not dados:
        raise ValueError(f"SGS {codigo}: resposta vazia.")
    df = pd.DataFrame(dados)
    df["data"] = pd.to_datetime(df["data"], format="%d/%m/%Y",
                                errors="coerce")
    df["valor"] = pd.to_numeric(
        df["valor"].astype(str).str.replace(",", ".", regex=False),
        errors="coerce")
    df = (df[["data", "valor"]].dropna().sort_values("data")
          .drop_duplicates("data", keep="last").reset_index(drop=True))
    if df.empty:
        raise ValueError(f"SGS {codigo}: sem linhas válidas.")
    return df
