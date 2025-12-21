# utils.py
# -*- coding: utf-8 -*-

"""
Funções utilitárias para o Tesouro Macro Dashboard.
"""

import re
import unicodedata
from datetime import date, datetime
from typing import Optional

import numpy as np
import pandas as pd
import requests
from dateutil.relativedelta import relativedelta

from config import ALLOW_NETWORK, ICON_PERCENT


# =============================================================================
# HTTP HELPERS
# =============================================================================

def _get_with_retry(
    url: str,
    max_attempts: int = 3,
    timeout: int = 30,
) -> requests.Response:
    """
    Faz GET com poucas tentativas e timeout configurável.
    - Retry só em Timeout / ConnectionError.
    - Erros 4xx/5xx não fazem retry (provavelmente problema de URL/servidor).
    """
    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (modo offline do runtime). Rode o job de atualização "
            "com TESOURO_ALLOW_NETWORK=1 para atualizar os CSVs."
        )

    last_exc: Optional[Exception] = None

    for attempt in range(1, max_attempts + 1):
        try:
            resp = requests.get(url, timeout=timeout)
            resp.raise_for_status()
            return resp
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            last_exc = e
            if attempt == max_attempts:
                raise
        except requests.exceptions.RequestException:
            # 4xx/5xx ou outros erros: não adianta tentar de novo
            raise

    if last_exc:
        raise last_exc
    raise RuntimeError("Falha inesperada em _get_with_retry")


# =============================================================================
# DATE HELPERS
# =============================================================================

def _hoje_str() -> str:
    """Data de hoje em dd/mm/aaaa (usado no BCB)."""
    return date.today().strftime("%d/%m/%Y")


def _um_ano_atras_str() -> str:
    """Data de 1 ano atrás em dd/mm/aaaa."""
    dt = date.today() - relativedelta(years=1)
    return dt.strftime("%d/%m/%Y")


def _dois_anos_atras_str() -> str:
    """Data de 2 anos atrás em dd/mm/aaaa."""
    dt = date.today() - relativedelta(years=2)
    return dt.strftime("%d/%m/%Y")


def _quatro_anos_atras_str() -> str:
    """Data de 4 anos atrás em dd/mm/aaaa."""
    dt = date.today() - relativedelta(years=4)
    return dt.strftime("%d/%m/%Y")


def _formata_mes(dt: pd.Timestamp) -> str:
    """Formata data mensal como mm/aaaa."""
    if pd.isna(dt):
        return "-"
    return dt.strftime("%m/%Y")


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


def _icon_mes_ref(mes_ref: Optional[str]) -> str:
    """
    Gera o HTML do 'badge' de mês (ex.: 10/25) no lugar do ícone padrão.
    Se não tiver mês, cai no ícone de porcentagem (padrão dos outros cards).
    """
    if not mes_ref:
        return ICON_PERCENT

    mes_ref = mes_ref.strip()
    return f"""
    <div class="metric-icon metric-icon-text">
        <span>{mes_ref}</span>
    </div>
    """


def _parse_mes_pt_abrev(s: str) -> pd.Timestamp:
    """
    Converte datas mensais comuns para Timestamp (dia=1).

    Aceita:
      - 'jan/2011', 'jan-2011'
      - '01/2011', '1/2011'
      - '2011-01', '2011/01'
      - '2011-01-01' (ou qualquer ISO parseável)
    """
    s = str(s).strip().lower()

    # tenta formatos ISO / parseáveis pelo pandas (ex.: 2011-01-01)
    try:
        dt = pd.to_datetime(s, errors="raise", dayfirst=False)
        if pd.notna(dt):
            return pd.Timestamp(year=int(dt.year), month=int(dt.month), day=1)
    except Exception:
        pass

    # normaliza separadores
    s2 = s.replace(".", "/").replace("-", "/")

    # 01/2011
    m1 = re.match(r"^(\d{1,2})\/(\d{4})$", s2)
    if m1:
        mm = int(m1.group(1))
        yy = int(m1.group(2))
        if 1 <= mm <= 12:
            return pd.Timestamp(year=yy, month=mm, day=1)
        return pd.NaT

    # 2011/01
    m2 = re.match(r"^(\d{4})\/(\d{1,2})$", s2)
    if m2:
        yy = int(m2.group(1))
        mm = int(m2.group(2))
        if 1 <= mm <= 12:
            return pd.Timestamp(year=yy, month=mm, day=1)
        return pd.NaT

    # jan/2011
    mm_map = {"jan":1,"fev":2,"mar":3,"abr":4,"mai":5,"jun":6,"jul":7,"ago":8,"set":9,"out":10,"nov":11,"dez":12}
    try:
        m = mm_map.get(s2[:3])
        y = int(s2[-4:])
        if not m:
            return pd.NaT
        return pd.Timestamp(year=y, month=m, day=1)
    except Exception:
        return pd.NaT


# =============================================================================
# FORMATTING HELPERS
# =============================================================================

def _fmt_pct(x: float | None, digits: int = 2, signed: bool = False) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "•"
    s = f"{x:.{digits}f}%"
    return ("+" + s) if signed and (x > 0) else s


def _fmt_pp(x: float | None, digits: int = 1, signed: bool = False) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "•"
    s = f"{x:.{digits}f} p.p."
    return ("+" + s) if signed and (x > 0) else s


def _fmt_num(x: float | None, digits: int = 1) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "•"
    return f"{x:.{digits}f}"


# =============================================================================
# DATA PROCESSING HELPERS
# =============================================================================

def _delta_serie_pct(df: pd.DataFrame, col_val: str, meses: int) -> float | None:
    """Δ % (variação relativa) em 'meses' meses: (v_t / v_{t-m} - 1)*100."""
    if df.empty or col_val not in df.columns:
        return None
    d = df.dropna(subset=[col_val]).copy()
    if len(d) <= meses:
        return None
    v_t = float(d.iloc[-1][col_val])
    v_m = float(d.iloc[-1 - meses][col_val])
    if v_m == 0:
        return None
    return (v_t / v_m - 1.0) * 100.0


def _delta_serie_pp(df: pd.DataFrame, col_val: str, meses: int) -> float | None:
    """Δ em pontos (p.p.) em 'meses' meses: v_t - v_{t-m}."""
    if df.empty or col_val not in df.columns:
        return None
    d = df.dropna(subset=[col_val]).copy()
    if len(d) <= meses:
        return None
    v_t = float(d.iloc[-1][col_val])
    v_m = float(d.iloc[-1 - meses][col_val])
    return v_t - v_m


def _percentil_22plus(val: float, serie_22: pd.Series) -> float | None:
    """Percentil (0..100) do valor vs distribuição 2022+ (maior = mais forte)."""
    try:
        s = pd.to_numeric(serie_22, errors="coerce").dropna()
        if s.empty or val is None or (pd.isna(val)):
            return None
        # rank percentil: fração <= val
        return float((s <= float(val)).mean() * 100.0)
    except Exception:
        return None


def _quartil_label_from_pct_top(pct: float | None) -> str:
    """Converte percentil (0..100) em label onde 1º = TOP 25% (muito forte)."""
    if pct is None or pd.isna(pct):
        return "•"
    if pct >= 75:
        return "1º quartil (muito forte)"
    if pct >= 50:
        return "2º quartil (forte)"
    if pct >= 25:
        return "3º quartil (fraco)"
    return "4º quartil (muito fraco)"


def _indice_sintetico_base_2022(df: pd.DataFrame) -> pd.DataFrame:
    """Gera um índice sintético (base 2022-01 = 100) a partir de var_mom (%)."""
    if df.empty or "var_mom" not in df.columns:
        return pd.DataFrame(columns=["data", "indice", "var_mom", "acum_ano", "acum_12m"])

    d = df.copy()
    d = d.dropna(subset=["data"]).sort_values("data").reset_index(drop=True)

    # corta em 2022+ para ficar alinhado ao seu racional (quartil 2022+)
    d = d[d["data"] >= pd.Timestamp("2022-01-01")].copy()
    if d.empty:
        return pd.DataFrame(columns=["data", "indice", "var_mom", "acum_ano", "acum_12m"])

    d["indice"] = (1.0 + (d["var_mom"].fillna(0.0) / 100.0)).cumprod() * 100.0
    return d


def _carregar_csv_ibge_atividade(path_csv) -> pd.DataFrame:
    """Lê CSV de atividade IBGE no padrão: data,var_mom,acum_ano,acum_12m."""
    from pathlib import Path
    if (not path_csv.exists()) or path_csv.stat().st_size == 0:
        return pd.DataFrame(columns=["data", "var_mom", "acum_ano", "acum_12m"])

    df = pd.read_csv(path_csv)
    # normaliza colunas
    df.columns = [str(c).strip().lower() for c in df.columns]
    # aceita variações de nome
    col_data = "data" if "data" in df.columns else df.columns[0]
    col_mom = "var_mom" if "var_mom" in df.columns else ("var" if "var" in df.columns else None)
    if col_mom is None:
        # tenta achar coluna de variação mensal
        cand = [c for c in df.columns if "mom" in c or "mens" in c]
        col_mom = cand[0] if cand else None

    col_ytd = "acum_ano" if "acum_ano" in df.columns else None
    col_12m = "acum_12m" if "acum_12m" in df.columns else None

    keep = [c for c in [col_data, col_mom, col_ytd, col_12m] if c is not None]
    df = df[keep].copy()
    df.rename(columns={col_data: "data"}, inplace=True)
    if col_mom:
        df.rename(columns={col_mom: "var_mom"}, inplace=True)
    if col_ytd:
        df.rename(columns={col_ytd: "acum_ano"}, inplace=True)
    if col_12m:
        df.rename(columns={col_12m: "acum_12m"}, inplace=True)

    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    for c in ["var_mom", "acum_ano", "acum_12m"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        else:
            df[c] = np.nan

    df = df.dropna(subset=["data"]).sort_values("data").reset_index(drop=True)
    return df