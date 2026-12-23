# ipca_ibge.py
# -*- coding: utf-8 -*-

import logging
from pathlib import Path
from datetime import datetime

import pandas as pd
import requests
from escrita_atomica import salvar_csv_atomico

logger = logging.getLogger(__name__)

# Tabela/variável IPCA no SIDRA
IBGE_TABELA_IPCA = 1737
IBGE_VARIAVEL_IPCA = 63   # variação mensal (%)
IBGE_NIVEL_BRASIL = "n1/all"

# IPCA-15
IBGE_TABELA_IPCA15 = 3065
IBGE_VARIAVEL_IPCA15 = 355

# Caminho do CSV que o painel vai usar
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
DATA_PRECOS_DIR = DATA_DIR / "precos"
IPCA_MENSAL_CSV = DATA_PRECOS_DIR / "ipca_mensal_ibge.csv"
IPCA15_MENSAL_CSV = DATA_PRECOS_DIR / "ipca15_mensal_ibge.csv"


def _parse_periodo(p: str) -> pd.Timestamp:
    """
    Converte período do SIDRA em datetime.
    Exemplos:
    - '202510' -> 2025-10-01
    - '2025-10' ou '2025-10-01' -> parse automático
    """
    p = str(p).strip()
    if len(p) == 6 and p.isdigit():
        ano = int(p[:4])
        mes = int(p[4:])
        return datetime(ano, mes, 1)
    try:
        return pd.to_datetime(p)
    except Exception:
        return pd.NaT


# SGS/BCB republica o mesmo índice (conferido contra o cache em
# 23/12/2026: 433 out/26 0,14 nov/26 0,36; 7478 dez/26 0,67).
SGS_IPCA = 433
SGS_IPCA15 = 7478


def _df_de_linhas(periodos_valores) -> pd.DataFrame:
    df = pd.DataFrame(periodos_valores, columns=["data", "valor"])
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    return (df.dropna().sort_values("data")
            .drop_duplicates("data", keep="last").reset_index(drop=True))


def _baixar_com_fallback(nome, tabela, variavel, codigo_sgs, baixar_sidra):
    """SIDRA -> servicodados (mesmo IBGE) -> SGS/BCB. Falha de todas
    sobe nomeando cada via; fallback usado fica registrado."""
    erros = []
    try:
        return baixar_sidra()
    except Exception as exc:  # noqa: BLE001 - tenta a próxima via oficial
        erros.append(f"SIDRA: {exc}")
    from ibge_fallback import (baixar_agregado_ibge, baixar_serie_sgs,
                               registrar_aviso)
    try:
        linhas = baixar_agregado_ibge(tabela, [variavel], periodos=60)
        df = _df_de_linhas(
            [(_parse_periodo(l["periodo"]), l["valor"])
             for l in linhas[str(variavel)]])
        if len(df) < 24:
            raise ValueError(f"servicodados {nome}: só {len(df)} meses")
        registrar_aviso(
            f"{nome}: SIDRA falhou ({erros[0]}); série veio do "
            f"servicodados.ibge.gov.br (API oficial do IBGE).")
        return df
    except Exception as exc:  # noqa: BLE001
        erros.append(f"servicodados: {exc}")
    try:
        df = baixar_serie_sgs(codigo_sgs, meses=61).tail(60) \
            .reset_index(drop=True)
        if len(df) < 24:
            raise ValueError(f"SGS {codigo_sgs}: só {len(df)} meses")
        registrar_aviso(
            f"{nome}: SIDRA e servicodados falharam; série veio do "
            f"SGS/BCB {codigo_sgs} (republicação oficial do índice).")
        return df
    except Exception as exc:  # noqa: BLE001
        erros.append(f"SGS {codigo_sgs}: {exc}")
    raise RuntimeError(f"{nome}: todas as vias oficiais falharam — "
                       + " | ".join(erros))


def _validar_e_salvar(df, caminho, nome):
    """Anti-vazio/regressão: resposta pior que o cache não substitui
    a última base boa (antes gravava direto)."""
    if df is None or len(df) < 24:
        raise RuntimeError(f"{nome}: série curta/vazia; cache preservado.")
    if caminho.exists() and caminho.stat().st_size > 0:
        try:
            ref_cache = pd.to_datetime(
                pd.read_csv(caminho, usecols=["data"])["data"],
                errors="coerce").max()
        except Exception:
            ref_cache = pd.NaT
        if pd.notna(ref_cache) and df["data"].max() < ref_cache:
            raise RuntimeError(
                f"{nome}: resposta termina em {df['data'].max():%m/%Y}, "
                f"antes do cache ({ref_cache:%m/%Y}); cache preservado.")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(df, caminho, index=False, encoding="utf-8")
    return df


def _baixar_ipca_sidra() -> pd.DataFrame:
    """
    Baixa o IPCA mensal (%), últimos 60 meses, direto do SIDRA.
    Retorna DataFrame com colunas ['data', 'valor'].
    """
    url = (
        f"https://apisidra.ibge.gov.br/values/"
        f"t/{IBGE_TABELA_IPCA}/{IBGE_NIVEL_BRASIL}/v/{IBGE_VARIAVEL_IPCA}/p/last60"
    )

    from http_teto import get_com_teto
    resp = get_com_teto(url, teto_total_s=15.0, tentativas=2)
    resp.raise_for_status()
    dados = resp.json()

    if not dados:
        raise ValueError("SIDRA (IPCA) retornou lista vazia.")

    header = dados[0]
    linhas = dados[1:]
    df = pd.DataFrame(linhas)

    # Descobre coluna de período (mais robusto)
    col_periodo = None
    for col in df.columns:
        titulo = str(header.get(col, "")).lower()
        if any(
            p in titulo
            for p in ["mês (código)", "mes (código)", "mês", "mes", "período", "periodo"]
        ):
            col_periodo = col
            break

    if col_periodo is None:
        if "D3C" in df.columns:
            col_periodo = "D3C"
        elif "D2C" in df.columns:
            col_periodo = "D2C"
        else:
            col_periodo = df.columns[0]

    col_valor = "V"  # coluna padrão de valor no SIDRA

    df["data"] = df[col_periodo].apply(_parse_periodo)
    df["valor"] = pd.to_numeric(
        df[col_valor].astype(str).str.replace(",", "."),
        errors="coerce",
    )

    df = (
        df[["data", "valor"]]
        .dropna()
        .sort_values("data")
        .drop_duplicates(subset=["data"], keep="last")
        .reset_index(drop=True)
    )
    return df


def _baixar_ipca15_sidra() -> pd.DataFrame:
    """Baixa o IPCA-15 mensal (%), últimos 60 meses, direto do SIDRA."""
    url = (
        f"https://apisidra.ibge.gov.br/values/"
        f"t/{IBGE_TABELA_IPCA15}/{IBGE_NIVEL_BRASIL}/v/{IBGE_VARIAVEL_IPCA15}/p/last60"
    )

    from http_teto import get_com_teto
    resp = get_com_teto(url, teto_total_s=15.0, tentativas=2)
    resp.raise_for_status()
    dados = resp.json()

    if not dados:
        raise ValueError("SIDRA (IPCA-15) retornou lista vazia.")

    header = dados[0]
    linhas = dados[1:]
    df = pd.DataFrame(linhas)

    col_periodo = None
    for col in df.columns:
        titulo = str(header.get(col, "")).lower()
        if any(
            p in titulo
            for p in ["mês (código)", "mes (código)", "mês", "mes", "período", "periodo"]
        ):
            col_periodo = col
            break

    if col_periodo is None:
        if "D3C" in df.columns:
            col_periodo = "D3C"
        elif "D2C" in df.columns:
            col_periodo = "D2C"
        else:
            col_periodo = df.columns[0]

    col_valor = "V"

    df["data"] = df[col_periodo].apply(_parse_periodo)
    df["valor"] = pd.to_numeric(
        df[col_valor].astype(str).str.replace(",", "."),
        errors="coerce",
    )

    df = (
        df[["data", "valor"]]
        .dropna()
        .sort_values("data")
        .drop_duplicates(subset=["data"], keep="last")
        .reset_index(drop=True)
    )
    return df


def baixar_ipca_mensal_ultimos_anos() -> pd.DataFrame:
    return _baixar_com_fallback(
        "IPCA", IBGE_TABELA_IPCA, IBGE_VARIAVEL_IPCA, SGS_IPCA,
        _baixar_ipca_sidra)


def baixar_ipca15_mensal_ultimos_anos() -> pd.DataFrame:
    return _baixar_com_fallback(
        "IPCA-15", IBGE_TABELA_IPCA15, IBGE_VARIAVEL_IPCA15, SGS_IPCA15,
        _baixar_ipca15_sidra)


def atualizar_ipca_mensal_csv() -> pd.DataFrame:
    """
    Baixa IPCA mensal do SIDRA e grava em:
      data/precos/ipca_mensal_ibge.csv

    Esse CSV é o que o indicadores_macro_br.py vai ler no modo offline-first.
    """
    df = _validar_e_salvar(baixar_ipca_mensal_ultimos_anos(),
                           IPCA_MENSAL_CSV, "IPCA")

    logger.info(
        "CSV do IPCA mensal atualizado: %d linhas em %s",
        len(df),
        IPCA_MENSAL_CSV,
    )

    # logzinho no console pra sanity check
    ultimo = df.iloc[-1]
    print(
        f"Último mês IPCA: {ultimo['data'].strftime('%m/%Y')} | "
        f"variação: {ultimo['valor']:.2f}%"
    )

    return df


def atualizar_ipca15_mensal_csv() -> pd.DataFrame:
    """Baixa IPCA-15 mensal do SIDRA e grava em data/precos/ipca15_mensal_ibge.csv."""
    df = _validar_e_salvar(baixar_ipca15_mensal_ultimos_anos(),
                           IPCA15_MENSAL_CSV, "IPCA-15")

    logger.info(
        "CSV do IPCA-15 mensal atualizado: %d linhas em %s",
        len(df),
        IPCA15_MENSAL_CSV,
    )

    ultimo = df.iloc[-1]
    print(
        f"Último mês IPCA-15: {ultimo['data'].strftime('%m/%Y')} | "
        f"variação: {ultimo['valor']:.2f}%"
    )

    return df


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    atualizar_ipca_mensal_csv()
