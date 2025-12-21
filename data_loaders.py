# data_loaders.py
# -*- coding: utf-8 -*-

"""
Funções para carregamento de dados específicos do dashboard.
"""

import pandas as pd
from functools import lru_cache

from config import (
    NUCI_CSV, IPCA_MENSAL_CSV, BALANCA_COMERCIAL_CSV,
    FOCUS_CACHE_FILE, FOCUS_TOP5_CACHE_FILE, FOCUS_MENSAIS_CACHE_FILE,
    FOCUS_BASE_URL, FOCUS_TOP5_ANUAIS_URL, FOCUS_MENSAIS_URL,
    FOCUS_DIFF_TOL, DATA_PRECOS_DIR
)
from utils import (
    _parse_mes_pt_abrev, _formata_mes, _get_with_retry,
    _parse_periodo, _delta_serie_pct, _carregar_csv_ibge_atividade
)


# =============================================================================
# NUCI (CAPACIDADE)
# =============================================================================

def carregar_nuci_csv() -> pd.DataFrame:
    """
    Espera um CSV com colunas: periodo ; valor
    Ex.: jan/2011 ; 84,6
    """
    if not NUCI_CSV.exists() or NUCI_CSV.stat().st_size == 0:
        return pd.DataFrame(columns=["data", "valor"])

    df = pd.read_csv(NUCI_CSV, sep=";", encoding="latin1")
    # normaliza nomes
    cols = {c.strip().lower(): c for c in df.columns}
    col_periodo = cols.get("periodo") or cols.get("mês") or cols.get("mes") or list(df.columns)[0]
    col_valor = cols.get("valor") or list(df.columns)[1]

    df = df[[col_periodo, col_valor]].copy()
    df.columns = ["periodo", "valor"]

    df["data"] = df["periodo"].apply(_parse_mes_pt_abrev)
    df["valor"] = pd.to_numeric(df["valor"].astype(str).str.replace(",", "."), errors="coerce")
    df = df.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
    return df[["data", "valor"]]


def resumo_nuci() -> dict:
    """
    Retorna último NUCI (%), e delta m/m em p.p.
    """
    df = carregar_nuci_csv()
    if df.empty or len(df) < 2:
        return {"referencia": None, "nivel": None, "delta_pp": None}

    last = df.iloc[-1]
    prev = df.iloc[-2]

    nivel = float(last["valor"])
    delta_pp = float(last["valor"]) - float(prev["valor"])

    return {
        "referencia": _formata_mes(pd.to_datetime(last["data"])),
        "nivel": nivel,
        "delta_pp": delta_pp,
    }


# =============================================================================
# FOCUS (EXPECTATIVAS)
# =============================================================================

@lru_cache(maxsize=1)
def get_tabela_focus() -> pd.DataFrame:
    """
    Carrega expectativas anuais do Focus (estatísticas).
    """
    if FOCUS_CACHE_FILE.exists():
        try:
            df_cache = pd.read_csv(FOCUS_CACHE_FILE)
            if "Data" in df_cache.columns:
                df_cache["Data"] = pd.to_datetime(
                    df_cache["Data"], errors="coerce"
                )
            return df_cache
        except Exception:
            pass

    # Baixa da API
    url = f"{FOCUS_BASE_URL}?$format=json&$top=50000"
    try:
        resp = _get_with_retry(url)
        data = resp.json()
        df = pd.DataFrame(data["value"])
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
        df.to_csv(FOCUS_CACHE_FILE, index=False)
        return df
    except Exception:
        return pd.DataFrame()


@lru_cache(maxsize=1)
def get_tabela_focus_top5() -> pd.DataFrame:
    """
    Carrega Top5 expectativas anuais do Focus.
    """
    if FOCUS_TOP5_CACHE_FILE.exists():
        try:
            df_cache = pd.read_csv(FOCUS_TOP5_CACHE_FILE)
            if "Data" in df_cache.columns:
                df_cache["Data"] = pd.to_datetime(
                    df_cache["Data"], errors="coerce"
                )
            return df_cache
        except Exception:
            pass

    # Baixa da API
    url = f"{FOCUS_TOP5_ANUAIS_URL}?$format=json&$top=50000"
    try:
        resp = _get_with_retry(url)
        data = resp.json()
        df = pd.DataFrame(data["value"])
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
        df.to_csv(FOCUS_TOP5_CACHE_FILE, index=False)
        return df
    except Exception:
        return pd.DataFrame()


@lru_cache(maxsize=1)
def get_tabela_focus_mensais() -> pd.DataFrame:
    """
    Carrega expectativas mensais do Focus.
    """
    if FOCUS_MENSAIS_CACHE_FILE.exists():
        try:
            df_cache = pd.read_csv(FOCUS_MENSAIS_CACHE_FILE)
            if "Data" in df_cache.columns:
                df_cache["Data"] = pd.to_datetime(
                    df_cache["Data"], errors="coerce"
                )
            return df_cache
        except Exception:
            pass

    # Baixa da API
    url = f"{FOCUS_MENSAIS_URL}?$format=json&$top=50000"
    try:
        resp = _get_with_retry(url)
        data = resp.json()
        df = pd.DataFrame(data["value"])
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
        df.to_csv(FOCUS_MENSAIS_CACHE_FILE, index=False)
        return df
    except Exception:
        return pd.DataFrame()


# =============================================================================
# IPCA
# =============================================================================

@lru_cache(maxsize=128)
def get_tabela_inflacao() -> pd.DataFrame:
    """
    Carrega tabela de inflação (IPCA mensal).
    """
    if not IPCA_MENSAL_CSV.exists():
        return pd.DataFrame(columns=["data", "valor"])

    df = pd.read_csv(IPCA_MENSAL_CSV)
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df = df.dropna(subset=["data"]).sort_values("data")
    return df


# =============================================================================
# BALANÇA COMERCIAL
# =============================================================================

@lru_cache(maxsize=1)
def get_tabela_balanca_comercial() -> pd.DataFrame:
    """
    Carrega balança comercial mensal.
    """
    if not BALANCA_COMERCIAL_CSV.exists():
        return pd.DataFrame()

    df = pd.read_csv(BALANCA_COMERCIAL_CSV)
    df.columns = [c.strip().lower() for c in df.columns]

    # Identifica colunas
    col_data = None
    for cand in ("mes", "competencia"):
        if cand in df.columns:
            col_data = cand
            break

    col_valor = None
    for cand in ("saldo", "valor"):
        if cand in df.columns:
            col_valor = cand
            break

    if not col_data or not col_valor:
        return pd.DataFrame()

    df = df[[col_data, col_valor]].copy()
    df.columns = ["periodo", "valor"]

    df["data"] = df["periodo"].apply(_parse_mes_pt_abrev)
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    df = df.dropna().sort_values("data")
    return df