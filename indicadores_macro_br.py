# indicadores_macro_br.py
# -*- coding: utf-8 -*-

import math
import altair as alt
import requests
import pandas as pd
import numpy as np
import unicodedata
from datetime import datetime, date, timedelta
from datetime import timedelta as _td
from dateutil.relativedelta import relativedelta
import streamlit as st

from typing import Optional, Dict, List, Tuple
from functools import lru_cache
from pathlib import Path
from di_futuro_b3 import carregar_historico_di_futuro
from caged_saldo_brasil import carregar_caged_saldo_csv, atualizar_caged_saldo_brasil_csv
from fgv_confianca import resumo_fgv_indice
import re
from agenda_expectations import event_expectation, agenda_reference
import html
import html as _html
import json


from config import ALLOW_NETWORK, DATA_STATUS_JSON, AGENDA_RELEASES_CSV, NOTICIAS_CSV
from risco_brasil_spread_10y import atualizar_spread_10y
from bloco_curto_prazo_br import ICON_PERCENT, _format_delta_br
from curvas_anbima import montar_curva_anbima_variacoes as _montar_curva_anbima_variacoes_raw
from agenda_releases import carregar_agenda_releases_csv
import terminal_shell as term






from ibovespa_ipea import carregar_historico_ibovespa
from noticias import carregar_noticias_csv
from credito_bcb import carregar_series_credito, resumir_serie_credito
from expectativas_focus import (
    clean_agenda_event,
    focus_history,
    focus_summary,
    format_agenda_date,
    prepare_agenda_events,
)
from data_trust_lens import build_compact_quality_summary, build_data_trust_report
from data_freshness import (
    parse_reference_date as _parse_reference_date,
    freshness_state as _freshness_state, filter_overview, missing_overview_inputs,
)
from investment_lens import (build_investment_lens,
    build_allocation_view as _fallback_allocation_view)
from radar_lens import build_event_lens
from risk_lens import build_risk_lens
from mercados_globais import carregar_mercados_globais_csv, ultimo_registro_disponivel
from escrita_atomica import salvar_csv_atomico


# =============================================================================
# TEMA GLOBAL / CSS EXTERNO (theme_ion.css)
# =============================================================================


def load_theme_css() -> None:
    """
    Carrega o arquivo css/theme_ion.css (tema estilo Íon) e injeta no app.

    IMPORTANTE:
    - Não usamos mais session_state aqui.
      O Streamlit reconstrói o DOM a cada rerun, então precisamos
      injetar o <style> em TODA execução do script.
    """
    css_path = Path(__file__).resolve().parent / "css" / "theme_ion.css"
    try:
        css = css_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        st.warning(
            "Arquivo de tema CSS não encontrado em 'css/theme_ion.css'. "
            "Verifique se ele foi criado corretamente."
        )
        return

    # injeta o CSS inteiro dentro de uma tag <style>
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


# =============================================================================
# HELPER DE REDE COM RETRY
# =============================================================================

@st.cache_data(ttl=60 * 5, show_spinner=False)
def montar_curva_anbima_variacoes_cached(anos: int) -> pd.DataFrame:
    """
    Versão cacheada da montar_curva_anbima_variacoes original.

    - anos: vértice da curva (1, 2, 3, ... 9)
    - retorna o mesmo DataFrame da função original
    """
    return _montar_curva_anbima_variacoes_raw(anos)


def _get_with_retry(
    url: str,
    max_attempts: int = 2,
    timeout: int = 10,
) -> requests.Response:
    """
    Faz GET com poucas tentativas e timeout configurável.
    - Retry só em Timeout / ConnectionError.
    - Erros 4xx/5xx não fazem retry (provavelmente problema de URL/servidor).
    """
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
# CONFIGURAÇÕES DE SÉRIES
# =============================================================================

SGS_SERIES = {
    "selic_meta_aa": 432,
    "cdi_diario": 12,
    "ptax_venda": 10813,
}

IBGE_TABELA_IPCA = 1737
IBGE_VARIAVEL_IPCA = 63  # variação mensal (%)

IBGE_TABELA_IPCA15 = 3065
IBGE_VARIAVEL_IPCA15 = 355

IBGE_NIVEL_BRASIL = "n1/all"  # nível Brasil

EMBI_CACHE_PATH = Path("data/embi_brasil.csv")


# FOCUS – endpoint definitivo (ExpectativasMercadoAnuais)
FOCUS_BASE_URL = (
    "https://olinda.bcb.gov.br/olinda/servico/"
    "Expectativas/versao/v1/odata/ExpectativasMercadoAnuais"
)

FOCUS_TOP5_ANUAIS_URL = (
    "https://olinda.bcb.gov.br/olinda/servico/"
    "Expectativas/versao/v1/odata/ExpectativasMercadoTop5Anuais"
)

# Endpoint para expectativas MENSais (IPCA, câmbio, etc.)
FOCUS_MENSAIS_URL = (
    "https://olinda.bcb.gov.br/olinda/servico/"
    "Expectativas/versao/v1/odata/ExpectativaMercadoMensais"
)


# Tolerância para considerar variações "nulas" no Focus (em pontos percentuais)
FOCUS_DIFF_TOL = 0.01  # 0,01 = 1 basis point

# Diretórios principais de dados (iguais às 3 seções do site)
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"

DATA_CURTO_PRAZO_DIR = DATA_DIR / "curto_prazo"
DATA_EXPECTATIVAS_DIR = DATA_DIR / "expectativas"
DATA_CURVAS_TESOURO_DIR = DATA_DIR / "curvas_tesouro"

# Arquivos de cache do Focus (ficam em data/expectativas/)
FOCUS_CACHE_DIR = DATA_EXPECTATIVAS_DIR
FOCUS_CACHE_FILE = FOCUS_CACHE_DIR / "focus_expectativas_anuais.csv"
FOCUS_TOP5_CACHE_FILE = FOCUS_CACHE_DIR / "focus_expectativas_top5_anuais.csv"
FOCUS_MENSAIS_CACHE_FILE = FOCUS_CACHE_DIR / "focus_expectativas_mensais.csv"

DATA_CURVAS_TESOURO_DIR = DATA_DIR / "curvas_tesouro"

# === Balança Comercial (CSV mensal em US$ milhões) ==========================
DATA_SETOR_EXTERNO_DIR = DATA_DIR / "setor_externo"
BALANCA_COMERCIAL_CSV = DATA_SETOR_EXTERNO_DIR / "balanca_comercial_mensal_usd.csv"

# Preços / Inflação
DATA_PRECOS_DIR = DATA_DIR / "precos"
IPCA_MENSAL_CSV = DATA_PRECOS_DIR / "ipca_mensal_ibge.csv"

# Mercado de trabalho (Defasados)
DATA_MERCADO_TRABALHO_DIR = DATA_DIR / "mercado_trabalho"
PNAD_DESEMPREGO_CSV = DATA_MERCADO_TRABALHO_DIR / "pnad_desemprego.csv"
CAGED_SALDO_CSV = DATA_MERCADO_TRABALHO_DIR / "caged_saldo_brasil.csv"

# Fiscal (Defasados)
DATA_FISCAL_DIR = DATA_DIR / "fiscal"
DIVIDA_BRUTA_CSV = DATA_FISCAL_DIR / "divida_bruta_pct_pib.csv"
RESULTADO_PRIMARIO_CSV = DATA_FISCAL_DIR / "resultado_primario_gc_bi.csv"

DATA_ATIVIDADE_DIR = DATA_DIR / "atividade"
NUCI_CSV = DATA_ATIVIDADE_DIR / "nuci_capacidade.csv"
IBC_BR_CSV = DATA_ATIVIDADE_DIR / "ibcbr.csv"
IBC_BR_NSA_CSV = DATA_ATIVIDADE_DIR / "ibcbr_nsa.csv"
PIB_TRIMESTRAL_CSV = DATA_ATIVIDADE_DIR / "pib_trimestral.csv"

# IBGE (CSV offline) – Coincidentes de atividade
PIM_CSV = DATA_ATIVIDADE_DIR / "pim_pf.csv"
PMS_CSV = DATA_ATIVIDADE_DIR / "pms.csv"
PMC_CSV = DATA_ATIVIDADE_DIR / "pmc.csv"

# =============================================================================
# FUNÇÕES AUXILIARES DE DATA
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
        return pd.Timestamp(year=y, month=m, day=1)
    except Exception:
        return pd.NaT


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
# BANCO CENTRAL (SGS) – FUNÇÃO GENÉRICA COM CACHE + RETRY
# =============================================================================


@lru_cache(maxsize=32)
# =============================================================================
# ATIVIDADE (COINCIDENTES) – ENRIQUECIMENTO “GESTOR-LIKE” (CSV OFFLINE)
# =============================================================================

def _carregar_csv_ibge_atividade(path_csv: Path) -> pd.DataFrame:
    """Lê CSV de atividade IBGE no padrão: data,var_mom,acum_ano,acum_12m."""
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


def _fmt_bi(x: float | None, digits: int = 1, signed: bool = False) -> str:
    """Formata em R$ bi (apenas label; o CSV já está em 'bi')."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "•"
    prefix = "+" if signed and (x > 0) else ""
    return f"{prefix}R$ {_format_delta_br(float(x), digits)} bi"


def _fmt_mil(x: float | None, digits: int = 0, signed: bool = False) -> str:
    """Formata em 'mil' unidades (ex.: vagas), usando notação BR."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "•"
    val_mil = float(x) / 1000.0
    prefix = "+" if signed and (val_mil > 0) else ""
    return f"{prefix}{_format_delta_br(val_mil, digits)} mil"


def _rolling_sum(series: pd.Series, window: int) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce")
    return s.rolling(window=window, min_periods=window).sum()


def _ipca_12m_pct_from_mom(df: pd.DataFrame) -> pd.Series:
    """Calcula inflação 12m (%) a partir da variação mensal (%), via produto móvel."""
    if df.empty or "valor" not in df.columns:
        return pd.Series(dtype=float)
    mom = pd.to_numeric(df["valor"], errors="coerce") / 100.0
    # usa log1p para estabilidade numérica
    log1p = np.log1p(mom)
    roll = log1p.rolling(window=12, min_periods=12).sum()
    return (np.expm1(roll) * 100.0).astype(float)


def _carregar_csv_simple(path_csv: Path, col_data: str = "data", col_val: str = "valor") -> pd.DataFrame:
    if (not path_csv.exists()) or path_csv.stat().st_size == 0:
        return pd.DataFrame(columns=["data", "valor"])
    df = pd.read_csv(path_csv)
    df.columns = [str(c).strip().lower() for c in df.columns]
    if col_data.lower() not in df.columns:
        df.rename(columns={df.columns[0]: col_data.lower()}, inplace=True)
    if col_val.lower() not in df.columns:
        # tenta achar uma coluna de valor comum
        cand = None
        for c in df.columns:
            if "valor" in c:
                cand = c
                break
        if cand is None and len(df.columns) >= 2:
            cand = df.columns[1]
        if cand is not None:
            df.rename(columns={cand: col_val.lower()}, inplace=True)

    df["data"] = pd.to_datetime(df[col_data.lower()], errors="coerce")
    df["valor"] = pd.to_numeric(df[col_val.lower()], errors="coerce")
    df = df.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
    return df[["data", "valor"]].copy()


def _carregar_pnad_csv_offline(path_csv: Path = PNAD_DESEMPREGO_CSV) -> pd.DataFrame:
    """PNAD desemprego: CSV tem 'periodo_codigo' (yyyymm) e 'valor' (%)."""
    if (not path_csv.exists()) or path_csv.stat().st_size == 0:
        return pd.DataFrame(columns=["data", "valor"])
    df = pd.read_csv(path_csv)
    df.columns = [str(c).strip().lower() for c in df.columns]

    if "periodo_codigo" not in df.columns or "valor" not in df.columns:
        return pd.DataFrame(columns=["data", "valor"])

    # periodo_codigo vem como 201203 (yyyymm)
    df["data"] = pd.to_datetime(df["periodo_codigo"].astype(str).str.strip(), format="%Y%m", errors="coerce")
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    df = df.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
    return df[["data", "valor"]].copy()


def _resumo_pnad_desemprego_gestor_like() -> dict:
    """PNAD desemprego: nível (%), deltas em p.p.; quartil 2022+ usa nível (menor = melhor)."""
    df = _carregar_pnad_csv_offline(PNAD_DESEMPREGO_CSV)
    if df.empty or len(df) < 2:
        return {"referencia": None, "nivel": None, "mm_pp": None, "d3_pp": None, "d12_pp": None, "pct22": None}

    last = df.iloc[-1]
    nivel = float(last["valor"])
    mm_pp = _delta_serie_pp(df, "valor", 1)
    d3_pp = _delta_serie_pp(df, "valor", 3)
    d12_pp = _delta_serie_pp(df, "valor", 12)

    pct22 = None
    lvl22_n = None
    lvl22_mean = None
    lvl22_min = None
    lvl22_max = None
    try:
        d = df.dropna(subset=["data", "valor"]).sort_values("data").copy()
        s = pd.to_numeric(d.loc[d["data"] >= pd.Timestamp("2022-01-01"), "valor"], errors="coerce").dropna().astype(float)
        if not s.empty:
            lvl22_n = int(s.shape[0])
            lvl22_mean = float(s.mean())
            lvl22_min = float(s.min())
            lvl22_max = float(s.max())
            # menor desemprego = melhor => inverte para manter (maior = mais forte)
            pct22 = _percentil_22plus(float(-nivel), -s)
    except Exception:
        pct22 = None

    return {
        "referencia": _formata_mes(pd.to_datetime(last["data"])),
        "nivel": nivel,
        "mm_pp": mm_pp,
        "d3_pp": d3_pp,
        "d12_pp": d12_pp,
        "pct22": pct22,
        "lvl22_n": lvl22_n,
        "lvl22_mean": lvl22_mean,
        "lvl22_min": lvl22_min,
        "lvl22_max": lvl22_max,
    }


def _resumo_caged_saldo_gestor_like() -> dict:
    """CAGED saldo: define nível como saldo acumulado em 12m (vagas); deltas em vagas; quartil 2022+ usa nível 12m (maior = melhor)."""
    df = _carregar_csv_simple(CAGED_SALDO_CSV)
    if df.empty or len(df) < 13:
        return {"referencia": None, "nivel_12m": None, "mm": None, "d3": None, "d12": None, "pct22": None}

    d = df.dropna(subset=["data", "valor"]).sort_values("data").copy()
    d["nivel_12m"] = _rolling_sum(d["valor"], 12)
    d = d.dropna(subset=["nivel_12m"]).reset_index(drop=True)
    if d.empty or len(d) < 2:
        return {"referencia": None, "nivel_12m": None, "mm": None, "d3": None, "d12": None, "pct22": None}

    last = d.iloc[-1]
    nivel = float(last["nivel_12m"])

    mm = float(last["nivel_12m"]) - float(d.iloc[-2]["nivel_12m"]) if len(d) >= 2 else None
    d3 = float(last["nivel_12m"]) - float(d.iloc[-4]["nivel_12m"]) if len(d) >= 4 else None
    d12 = float(last["nivel_12m"]) - float(d.iloc[-13]["nivel_12m"]) if len(d) >= 13 else None

    pct22 = None
    lvl22_n = None
    lvl22_mean = None
    lvl22_min = None
    lvl22_max = None
    try:
        s = pd.to_numeric(d.loc[d["data"] >= pd.Timestamp("2022-01-01"), "nivel_12m"], errors="coerce").dropna().astype(float)
        if not s.empty:
            lvl22_n = int(s.shape[0])
            lvl22_mean = float(s.mean())
            lvl22_min = float(s.min())
            lvl22_max = float(s.max())
            pct22 = _percentil_22plus(float(nivel), s)
    except Exception:
        pct22 = None

    return {
        "referencia": _formata_mes(pd.to_datetime(last["data"])),
        "saldo_mes": float(last["valor"]),
        "nivel_12m": nivel,
        "mm": mm,
        "d3": d3,
        "d12": d12,
        "pct22": pct22,
        "lvl22_n": lvl22_n,
        "lvl22_mean": lvl22_mean,
        "lvl22_min": lvl22_min,
        "lvl22_max": lvl22_max,
    }


def _resumo_ipca_12m_gestor_like() -> dict:
    """IPCA: nível = inflação 12m (%), deltas em p.p. (12m vs 1m/3m/12m atrás); quartil 2022+ usa nível (menor = melhor)."""
    df = _carregar_csv_simple(IPCA_MENSAL_CSV)
    if df.empty or len(df) < 13:
        return {"referencia": None, "nivel_12m": None, "mm_pp": None, "d3_pp": None, "d12_pp": None, "pct22": None}

    d = df.dropna(subset=["data", "valor"]).sort_values("data").copy()
    d["ipca_12m"] = _ipca_12m_pct_from_mom(d)
    d = d.dropna(subset=["ipca_12m"]).reset_index(drop=True)
    if d.empty or len(d) < 2:
        return {"referencia": None, "nivel_12m": None, "mm_pp": None, "d3_pp": None, "d12_pp": None, "pct22": None}

    last = d.iloc[-1]
    nivel = float(last["ipca_12m"])
    mm_pp = float(last["ipca_12m"]) - float(d.iloc[-2]["ipca_12m"]) if len(d) >= 2 else None
    d3_pp = float(last["ipca_12m"]) - float(d.iloc[-4]["ipca_12m"]) if len(d) >= 4 else None
    d12_pp = float(last["ipca_12m"]) - float(d.iloc[-13]["ipca_12m"]) if len(d) >= 13 else None

    pct22 = None
    lvl22_n = None
    lvl22_mean = None
    lvl22_min = None
    lvl22_max = None
    try:
        s = pd.to_numeric(d.loc[d["data"] >= pd.Timestamp("2022-01-01"), "ipca_12m"], errors="coerce").dropna().astype(float)
        if not s.empty:
            lvl22_n = int(s.shape[0])
            lvl22_mean = float(s.mean())
            lvl22_min = float(s.min())
            lvl22_max = float(s.max())
            pct22 = _percentil_22plus(float(-nivel), -s)
    except Exception:
        pct22 = None

    return {
        "referencia": _formata_mes(pd.to_datetime(last["data"])),
        "nivel_12m": nivel,
        "mm_pp": mm_pp,
        "d3_pp": d3_pp,
        "d12_pp": d12_pp,
        "pct22": pct22,
        "lvl22_n": lvl22_n,
        "lvl22_mean": lvl22_mean,
        "lvl22_min": lvl22_min,
        "lvl22_max": lvl22_max,
    }


def _resumo_divida_bruta_gestor_like() -> dict:
    """Dívida bruta/PIB: nível (%), deltas em p.p.; quartil 2022+ usa nível (menor = melhor)."""
    df = _carregar_csv_simple(DIVIDA_BRUTA_CSV)
    if df.empty or len(df) < 2:
        return {"referencia": None, "nivel": None, "mm_pp": None, "d3_pp": None, "d12_pp": None, "pct22": None}

    last = df.iloc[-1]
    nivel = float(last["valor"])
    mm_pp = _delta_serie_pp(df, "valor", 1)
    d3_pp = _delta_serie_pp(df, "valor", 3)
    d12_pp = _delta_serie_pp(df, "valor", 12)

    pct22 = None
    lvl22_n = None
    lvl22_mean = None
    lvl22_min = None
    lvl22_max = None
    try:
        d = df.dropna(subset=["data", "valor"]).sort_values("data").copy()
        s = pd.to_numeric(d.loc[d["data"] >= pd.Timestamp("2022-01-01"), "valor"], errors="coerce").dropna().astype(float)
        if not s.empty:
            lvl22_n = int(s.shape[0])
            lvl22_mean = float(s.mean())
            lvl22_min = float(s.min())
            lvl22_max = float(s.max())
            pct22 = _percentil_22plus(float(-nivel), -s)
    except Exception:
        pct22 = None

    return {
        "referencia": _formata_mes(pd.to_datetime(last["data"])),
        "nivel": nivel,
        "mm_pp": mm_pp,
        "d3_pp": d3_pp,
        "d12_pp": d12_pp,
        "pct22": pct22,
        "lvl22_n": lvl22_n,
        "lvl22_mean": lvl22_mean,
        "lvl22_min": lvl22_min,
        "lvl22_max": lvl22_max,
    }


def _resumo_primario_12m_gestor_like() -> dict:
    """Resultado primário GC: nível = soma 12m (R$ bi), deltas em R$ bi; quartil 2022+ usa nível 12m (maior = melhor)."""
    df = _carregar_csv_simple(RESULTADO_PRIMARIO_CSV, col_data="data", col_val="valor_bi")
    if df.empty or len(df) < 13:
        return {"referencia": None, "nivel_12m": None, "mm": None, "d3": None, "d12": None, "pct22": None}

    d = df.dropna(subset=["data", "valor"]).sort_values("data").copy()
    d["nivel_12m"] = _rolling_sum(d["valor"], 12)
    d = d.dropna(subset=["nivel_12m"]).reset_index(drop=True)
    if d.empty or len(d) < 2:
        return {"referencia": None, "nivel_12m": None, "mm": None, "d3": None, "d12": None, "pct22": None}

    last = d.iloc[-1]
    nivel = float(last["nivel_12m"])
    mm = float(last["nivel_12m"]) - float(d.iloc[-2]["nivel_12m"]) if len(d) >= 2 else None
    d3 = float(last["nivel_12m"]) - float(d.iloc[-4]["nivel_12m"]) if len(d) >= 4 else None
    d12 = float(last["nivel_12m"]) - float(d.iloc[-13]["nivel_12m"]) if len(d) >= 13 else None

    pct22 = None
    lvl22_n = None
    lvl22_mean = None
    lvl22_min = None
    lvl22_max = None
    try:
        s = pd.to_numeric(d.loc[d["data"] >= pd.Timestamp("2022-01-01"), "nivel_12m"], errors="coerce").dropna().astype(float)
        if not s.empty:
            lvl22_n = int(s.shape[0])
            lvl22_mean = float(s.mean())
            lvl22_min = float(s.min())
            lvl22_max = float(s.max())
            pct22 = _percentil_22plus(float(nivel), s)
    except Exception:
        pct22 = None

    return {
        "referencia": _formata_mes(pd.to_datetime(last["data"])),
        "nivel_12m": nivel,
        "mm": mm,
        "d3": d3,
        "d12": d12,
        "pct22": pct22,
        "lvl22_n": lvl22_n,
        "lvl22_mean": lvl22_mean,
        "lvl22_min": lvl22_min,
        "lvl22_max": lvl22_max,
    }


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
    return (v_t - v_m)


def _carregar_ibcbr_csv_offline(path_csv: Path = IBC_BR_CSV) -> pd.DataFrame:
    if (not path_csv.exists()) or path_csv.stat().st_size == 0:
        return pd.DataFrame(columns=["data", "valor"])
    df = pd.read_csv(path_csv)
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "data" not in df.columns:
        df.rename(columns={df.columns[0]: "data"}, inplace=True)
    if "valor" not in df.columns:
        df.rename(columns={df.columns[1]: "valor"}, inplace=True)
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    df = df.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
    return df


def _resumo_ibcbr_gestor_like() -> dict:
    """IBC-Br: nível (índice), Δ m/m, Δ 3m, YTD, 12m (tudo em % exceto nível).

    Importante: usa a MESMA lógica de 'mês correspondente' (DateOffset)
    usada no Termômetro Macro, para evitar divergências por diferenças de
    indexação (ex.: séries com buracos).
    """
    df_sa = _carregar_ibcbr_csv_offline(IBC_BR_CSV)
    df_nsa = _carregar_ibcbr_csv_offline(IBC_BR_NSA_CSV)
    if df_sa.empty or len(df_sa) < 2:
        return {
            "referencia": None,
            "nivel": None,
            "mm_pct": None,
            "d3_pct": None,
            "ytd_pct": None,
            "d12_pct": None,
            "pct22": None,
        }

    df_sa = df_sa.copy()
    df_sa["data"] = pd.to_datetime(df_sa["data"], errors="coerce")
    df_sa["valor"] = pd.to_numeric(df_sa["valor"], errors="coerce")
    df_sa = df_sa.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
    if len(df_sa) < 2:
        return {
            "referencia": None,
            "nivel": None,
            "mm_pct": None,
            "d3_pct": None,
            "ytd_pct": None,
            "d12_pct": None,
            "pct22": None,
        }

    last = df_sa.iloc[-1]
    prev = df_sa.iloc[-2]

    nivel = float(last["valor"])
    v_prev = float(prev["valor"])
    mm_pct = (nivel / v_prev - 1.0) * 100.0 if v_prev != 0 else None

    data_ref = pd.to_datetime(last["data"])

    # Δ 3m (%): acumulada vs o mesmo mês de 3m atrás
    d3_pct = None
    try:
        data_3m = data_ref - pd.DateOffset(months=3)
        df_3m = df_sa[(df_sa["data"].dt.year == data_3m.year) & (df_sa["data"].dt.month == data_3m.month)]
        if not df_3m.empty:
            v_3m = float(df_3m.iloc[-1]["valor"])
            if v_3m != 0:
                d3_pct = (nivel / v_3m - 1.0) * 100.0
    except Exception:
        d3_pct = None

    # 12m (%): a/a vs o mesmo mês de 1 ano atrás
    # Preferência: série NSA (sem ajuste), se existir offline.
    d12_pct = None
    data_aa = data_ref - pd.DateOffset(years=1)
    try:
        if df_nsa is not None and (not df_nsa.empty):
            df_nsa = df_nsa.copy()
            df_nsa["data"] = pd.to_datetime(df_nsa["data"], errors="coerce")
            df_nsa["valor"] = pd.to_numeric(df_nsa["valor"], errors="coerce")
            df_nsa = df_nsa.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)

            # pega o valor NSA do mesmo mês de referência e do mês a/a
            df_ref_nsa = df_nsa[(df_nsa["data"].dt.year == data_ref.year) & (df_nsa["data"].dt.month == data_ref.month)]
            df_aa_nsa = df_nsa[(df_nsa["data"].dt.year == data_aa.year) & (df_nsa["data"].dt.month == data_aa.month)]
            if (not df_ref_nsa.empty) and (not df_aa_nsa.empty):
                v_ref = float(df_ref_nsa.iloc[-1]["valor"])
                v_aa = float(df_aa_nsa.iloc[-1]["valor"])
                if v_aa != 0:
                    d12_pct = (v_ref / v_aa - 1.0) * 100.0
    except Exception:
        d12_pct = None

    if d12_pct is None:
        try:
            df_aa = df_sa[(df_sa["data"].dt.year == data_aa.year) & (df_sa["data"].dt.month == data_aa.month)]
            if not df_aa.empty:
                v_aa = float(df_aa.iloc[-1]["valor"])
                if v_aa != 0:
                    d12_pct = (nivel / v_aa - 1.0) * 100.0
        except Exception:
            d12_pct = None

    # YTD: compara com último dado de dezembro do ano anterior
    ytd_pct = None
    try:
        ano = int(pd.to_datetime(data_ref).year)
        ref_dec = df_sa[(df_sa["data"].dt.year == (ano - 1)) & (df_sa["data"].dt.month == 12)]
        if not ref_dec.empty:
            v_dec = float(ref_dec.iloc[-1]["valor"])
            if v_dec != 0:
                ytd_pct = (nivel / v_dec - 1.0) * 100.0
    except Exception:
        ytd_pct = None

    # Médias (2022+) para contexto "acima/abaixo da média"
    mu22_mm = None
    mu22_12m = None
    try:
        base_sa = df_sa.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
        if not base_sa.empty:
            v_sa = pd.to_numeric(base_sa["valor"], errors="coerce")
            mm_series = v_sa.pct_change(1) * 100.0
            s_mm = pd.to_numeric(
                mm_series.where(base_sa["data"] >= pd.Timestamp("2022-01-01")),
                errors="coerce",
            ).dropna().astype(float)
            if not s_mm.empty:
                mu22_mm = float(s_mm.mean())

        base_12 = None
        if df_nsa is not None and (not df_nsa.empty):
            base_12 = df_nsa.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
        else:
            base_12 = base_sa

        if base_12 is not None and (not base_12.empty):
            v_12 = pd.to_numeric(base_12["valor"], errors="coerce")
            d12_series = v_12.pct_change(12) * 100.0
            s_12 = pd.to_numeric(
                d12_series.where(base_12["data"] >= pd.Timestamp("2022-01-01")),
                errors="coerce",
            ).dropna().astype(float)
            if not s_12.empty:
                mu22_12m = float(s_12.mean())
    except Exception:
        mu22_mm = None
        mu22_12m = None

    # Quartil (2022+): IBC-Br tem nível interpretável (índice);
    # para ficar no padrão "como Antecedentes", o quartil usa o NÍVEL (não o momentum).
    pct22 = None
    lvl22_n = None
    lvl22_mean = None
    lvl22_min = None
    lvl22_max = None
    try:
        base = df_sa.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
        s = pd.to_numeric(
            base.loc[base["data"] >= pd.Timestamp("2022-01-01"), "valor"],
            errors="coerce",
        ).dropna().astype(float)
        if not s.empty:
            lvl22_n = int(s.shape[0])
            lvl22_mean = float(s.mean())
            lvl22_min = float(s.min())
            lvl22_max = float(s.max())
            pct22 = _percentil_22plus(float(nivel), s)
    except Exception:
        pct22 = None

    return {
        "referencia": _formata_mes(pd.to_datetime(data_ref)),
        "nivel": nivel,
        "mm_pct": mm_pct,
        "d3_pct": d3_pct,
        "ytd_pct": ytd_pct,
        "d12_pct": d12_pct,
        "pct22": pct22,
        "mu22_mm": mu22_mm,
        "mu22_12m": mu22_12m,
        "lvl22_n": lvl22_n,
        "lvl22_mean": lvl22_mean,
        "lvl22_min": lvl22_min,
        "lvl22_max": lvl22_max,
    }


def _resumo_nuci_gestor_like() -> dict:
    """NUCI: nível (%), Δ m/m, Δ 3m, YTD, 12m (em p.p.)."""
    df = carregar_nuci_csv()
    if df.empty or len(df) < 2:
        return {"referencia": None, "nivel": None, "mm_pp": None, "d3_pp": None, "ytd_pp": None, "d12_pp": None, "pct22": None}

    df = df.copy()
    last = df.iloc[-1]
    prev = df.iloc[-2]

    nivel = float(last["valor"])
    mm_pp = float(last["valor"]) - float(prev["valor"])
    d3_pp = _delta_serie_pp(df, "valor", 3)
    d12_pp = _delta_serie_pp(df, "valor", 12)

    ytd_pp = None
    try:
        ano = int(pd.to_datetime(last["data"]).year)
        ref_dec = df[(df["data"].dt.year == (ano - 1)) & (df["data"].dt.month == 12)]
        if not ref_dec.empty:
            v_dec = float(ref_dec.iloc[-1]["valor"])
            ytd_pp = (nivel - v_dec)
    except Exception:
        ytd_pp = None

    # Médias (2022+) para contexto "acima/abaixo da média"
    mu22_mm = None
    mu22_12m = None
    try:
        d = df.dropna(subset=["data", "valor"]).sort_values("data").copy()
        v = pd.to_numeric(d["valor"], errors="coerce")
        mm_series = v - v.shift(1)
        d12_series = v - v.shift(12)
        s_mm = pd.to_numeric(
            mm_series.where(d["data"] >= pd.Timestamp("2022-01-01")),
            errors="coerce",
        ).dropna().astype(float)
        s_12 = pd.to_numeric(
            d12_series.where(d["data"] >= pd.Timestamp("2022-01-01")),
            errors="coerce",
        ).dropna().astype(float)
        if not s_mm.empty:
            mu22_mm = float(s_mm.mean())
        if not s_12.empty:
            mu22_12m = float(s_12.mean())
    except Exception:
        mu22_mm = None
        mu22_12m = None

    # Quartil (2022+): NUCI tem nível interpretável (%);
    # no padrão "como Antecedentes", o quartil usa o NÍVEL (não o momentum).
    pct22 = None
    lvl22_n = None
    lvl22_mean = None
    lvl22_min = None
    lvl22_max = None
    try:
        d = df.dropna(subset=["data", "valor"]).sort_values("data").copy()
        s = pd.to_numeric(
            d.loc[d["data"] >= pd.Timestamp("2022-01-01"), "valor"],
            errors="coerce",
        ).dropna().astype(float)
        if not s.empty:
            lvl22_n = int(s.shape[0])
            lvl22_mean = float(s.mean())
            lvl22_min = float(s.min())
            lvl22_max = float(s.max())
            pct22 = _percentil_22plus(float(nivel), s)
    except Exception:
        pct22 = None

    return {
        "referencia": _formata_mes(pd.to_datetime(last["data"])),
        "nivel": nivel,
        "mm_pp": mm_pp,
        "d3_pp": d3_pp,
        "ytd_pp": ytd_pp,
        "d12_pp": d12_pp,
        "pct22": pct22,
        "mu22_mm": mu22_mm,
        "mu22_12m": mu22_12m,
        "lvl22_n": lvl22_n,
        "lvl22_mean": lvl22_mean,
        "lvl22_min": lvl22_min,
        "lvl22_max": lvl22_max,
    }


def _resumo_ibge_gestor_like(nome: str, csv_path: Path) -> dict:
    """
    IBGE (PIM/PMS/PMC): usa CSV offline para:
      - Δ m/m (%): var_mom
      - No ano (%): acum_ano
            - 12m (%): acum_12m
            - Δ 3m (%): acumulado composto dos últimos 3 meses (a partir de var_mom)
            - Força (2022+): quartil do 12m (acum_12m) dentro da janela 2022+
    """
    df = _carregar_csv_ibge_atividade(csv_path)
    if df.empty:
        return {"referencia": None, "mm_pct": None, "d3_pct": None, "ytd_pct": None, "d12_pct": None, "pct22": None}

    # referência do CSV é a última data disponível
    last_row = df.dropna(subset=["data"]).iloc[-1]
    ref = _formata_mes(pd.to_datetime(last_row["data"]))

    mm_pct = float(last_row["var_mom"]) if pd.notna(last_row["var_mom"]) else None
    ytd_pct = float(last_row["acum_ano"]) if pd.notna(last_row["acum_ano"]) else None
    d12_pct = float(last_row["acum_12m"]) if pd.notna(last_row["acum_12m"]) else None

    # Médias (2022+) para contexto "acima/abaixo da média"
    mu22_mm = None
    mu22_12m = None
    try:
        df22 = df[df["data"] >= pd.Timestamp("2022-01-01")].copy()
        if not df22.empty:
            s_mm = pd.to_numeric(df22.get("var_mom"), errors="coerce").dropna().astype(float)
            s_12 = pd.to_numeric(df22.get("acum_12m"), errors="coerce").dropna().astype(float)
            if not s_mm.empty:
                mu22_mm = float(s_mm.mean())
            if not s_12.empty:
                mu22_12m = float(s_12.mean())
    except Exception:
        mu22_mm = None
        mu22_12m = None

    # Δ 3m composto (não precisa de nível/index)
    d3_pct = None
    try:
        d = df.dropna(subset=["data", "var_mom"]).sort_values("data").copy()
        if len(d) >= 3:
            last3 = pd.to_numeric(d["var_mom"].tail(3), errors="coerce").dropna().astype(float)
            if len(last3) == 3:
                acc = 1.0
                for v in last3:
                    acc *= (1.0 + (v / 100.0))
                d3_pct = (acc - 1.0) * 100.0
    except Exception:
        d3_pct = None

    # Quartil (3m, 2022+): usa 3m como métrica de força para IBGE
    pct22 = None
    n22_3m = None
    mu22_3m = None
    try:
        if d3_pct is not None:
            d = df.dropna(subset=["data", "var_mom"]).sort_values("data").copy()
            mom = pd.to_numeric(d["var_mom"], errors="coerce")
            gf = 1.0 + (mom / 100.0)
            d3_series = gf.rolling(3).apply(np.prod, raw=True)
            d["d3_pct"] = (d3_series - 1.0) * 100.0
            s = pd.to_numeric(
                d.loc[d["data"] >= pd.Timestamp("2022-01-01"), "d3_pct"],
                errors="coerce",
            ).dropna().astype(float)
            if not s.empty:
                n22_3m = int(s.shape[0])
                mu22_3m = float(s.mean())
                pct22 = _percentil_22plus(float(d3_pct), s)
    except Exception:
        pct22 = None

    return {
        "referencia": ref,
        "mm_pct": mm_pct,
        "d3_pct": d3_pct,
        "ytd_pct": ytd_pct,
        "d12_pct": d12_pct,
        "pct22": pct22,
        "mu22_mm": mu22_mm,
        "mu22_12m": mu22_12m,
        "n22_3m": n22_3m,
        "mu22_3m": mu22_3m,
    }


def _carregar_pib_trimestral_csv(path_csv: Path = PIB_TRIMESTRAL_CSV) -> pd.DataFrame:
    if not path_csv.exists() or path_csv.stat().st_size == 0:
        return pd.DataFrame()
    try:
        df = pd.read_csv(path_csv)
    except Exception:
        return pd.DataFrame()
    if "data" not in df.columns:
        return pd.DataFrame()
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    for col in df.columns:
        if col != "data":
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.dropna(subset=["data"]).sort_values("data").reset_index(drop=True)


def _resumo_pib_trimestral() -> dict:
    df = _carregar_pib_trimestral_csv()
    if df.empty:
        return {"referencia": None}
    last = df.iloc[-1]
    data_ref = pd.Timestamp(last["data"])
    periodo = pd.Period(data_ref, freq="Q")

    def valor(col: str) -> Optional[float]:
        try:
            x = float(last[col])
            return None if pd.isna(x) else x
        except Exception:
            return None

    return {
        "referencia": f"{periodo.quarter}T{str(periodo.year)[-2:]}",
        "data": data_ref,
        "pib_qoq": valor("pib_qoq"),
        "pib_yoy": valor("pib_yoy"),
        "pib_4t": valor("pib_4t"),
        "consumo_qoq": valor("consumo_qoq"),
        "consumo_yoy": valor("consumo_yoy"),
        "investimento_qoq": valor("investimento_qoq"),
        "investimento_yoy": valor("investimento_yoy"),
        "exportacoes_qoq": valor("exportacoes_qoq"),
        "importacoes_qoq": valor("importacoes_qoq"),
    }


def _resumo_fgv_confianca(sigla: str) -> dict:
    path = DATA_DIR / "sondagens_fgv" / "sondagens_fgv_consolidado.csv"
    if not path.exists() or path.stat().st_size == 0:
        return {"referencia": None}
    try:
        df = pd.read_csv(path)
        df = df[df["sigla"].astype(str).str.upper() == str(sigla).upper()].copy()
        df["mes_ref"] = pd.to_datetime(df["mes_ref"], errors="coerce")
        df["pontos"] = pd.to_numeric(df["pontos"], errors="coerce")
        df = df.dropna(subset=["mes_ref", "pontos"]).sort_values("mes_ref")
        if df.empty:
            return {"referencia": None}
        last = df.iloc[-1]
        nivel = float(last["pontos"])

        def delta(meses: int) -> Optional[float]:
            alvo = pd.Period(last["mes_ref"], freq="M") - meses
            row = df[df["mes_ref"].dt.to_period("M") == alvo]
            return None if row.empty else nivel - float(row.iloc[-1]["pontos"])

        return {
            "referencia": _formata_mes(pd.Timestamp(last["mes_ref"])),
            "nivel": nivel,
            "mm_pts": delta(1),
            "d3_pts": delta(3),
            "d12_pts": delta(12),
        }
    except Exception:
        return {"referencia": None}

def _buscar_serie_sgs_cached(
    codigo: int,
    data_inicial: Optional[str],
    data_final: Optional[str],
) -> pd.DataFrame:
    """
    Implementação interna com cache. Não chame diretamente;
    use buscar_serie_sgs().
    """
    url = (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
        f"?formato=json&dataInicial={data_inicial}&dataFinal={data_final}"
    )

    resp = _get_with_retry(url)  # usa os defaults: 2 tentativas, 10s
    dados = resp.json()

    if not dados:
        return pd.DataFrame(columns=["data", "valor"])

    df = pd.DataFrame(dados)
    df["data"] = pd.to_datetime(df["data"], format="%d/%m/%Y")
    df["valor"] = pd.to_numeric(
        df["valor"].astype(str).str.replace(",", "."),
        errors="coerce",
    )
    df = df.sort_values("data").reset_index(drop=True)
    return df


def buscar_serie_sgs(
    codigo: int,
    data_inicial: Optional[str] = None,
    data_final: Optional[str] = None,
) -> pd.DataFrame:
    """
    Busca série temporal na API SGS do Banco Central.
    Retorna DataFrame com colunas ['data', 'valor'].
    """
    if data_inicial is None:
        data_inicial = _um_ano_atras_str()
    if data_final is None:
        data_final = _hoje_str()
    return _buscar_serie_sgs_cached(codigo, data_inicial, data_final).copy()


def buscar_selic_meta_aa() -> pd.DataFrame:
    """
    Meta Selic (% a.a.).

    Versão offline-first para o SITE:
    - Se existir o arquivo data/curto_prazo/selic_meta_aa.csv, usa esse CSV;
    - Se não existir ou estiver ruim, cai para a API SGS (como era antes).
    """
    # Caminho do CSV de Selic que o dados_curto_prazo_br.py salva
    base_dir = Path(__file__).parent
    caminho_csv = base_dir / "data" / "curto_prazo" / "selic_meta_aa.csv"

    # 1) Tentar usar o CSV local (modo offline)
    if caminho_csv.exists():
        try:
            df = pd.read_csv(caminho_csv)

            # Garante que a coluna de data está em datetime
            if "data" in df.columns:
                df["data"] = pd.to_datetime(df["data"], errors="coerce")

            # Opcional: ordena por data, só pra garantir
            df = df.sort_values("data").reset_index(drop=True)
            return df
        except Exception:
            # Se der problema para ler o CSV, cai pro modo online
            pass

    # 2) Fallback online (somente no job, nunca no runtime do site)
    if ALLOW_NETWORK:
        return buscar_serie_sgs(
            SGS_SERIES["selic_meta_aa"],
            data_inicial=_quatro_anos_atras_str(),
            data_final=_hoje_str(),
        )

    return pd.DataFrame(columns=["data", "valor"])


def buscar_cdi_diario() -> pd.DataFrame:
    """
    CDI diário (% a.d.).

    Versão offline-first para o SITE:
    - Se existir o arquivo data/curto_prazo/cdi_diario.csv, usa esse CSV;
    - Se não existir ou estiver ruim, cai para a API SGS (janela de 2 anos).
    """

    base_dir = Path(__file__).parent
    caminho_csv = base_dir / "data" / "curto_prazo" / "cdi_diario.csv"

    # 1) Tenta usar o CSV local (modo offline)
    if caminho_csv.exists():
        try:
            df = pd.read_csv(caminho_csv)

            # Garante tipos corretos
            if "data" in df.columns:
                df["data"] = pd.to_datetime(df["data"], errors="coerce")
            if "valor" in df.columns:
                df["valor"] = pd.to_numeric(df["valor"], errors="coerce")

            df = (
                df.dropna(subset=["data", "valor"])
                  .sort_values("data")
                  .reset_index(drop=True)
            )
            return df
        except Exception:
            # Se der problema pra ler o CSV, cai pro modo online
            pass

    # 2) Fallback online (somente no job, nunca no runtime do site)
    if not ALLOW_NETWORK:
        return pd.DataFrame(columns=["data", "valor"])

    df = buscar_serie_sgs(
        SGS_SERIES["cdi_diario"],
        data_inicial=_dois_anos_atras_str(),
        data_final=_hoje_str(),
    )

    # Garante o mesmo tratamento de tipos e ordenação
    if not df.empty:
        df["data"] = pd.to_datetime(df["data"], errors="coerce")
        df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
        df = (
            df.dropna(subset=["data", "valor"])
              .sort_values("data")
              .reset_index(drop=True)
        )

    return df



def buscar_ptax_venda() -> pd.DataFrame:
    """
    Dólar PTAX - venda (R$/US$).

    Versão offline-first para o SITE:
    - Se existir o arquivo data/curto_prazo/ptax_venda.csv, usa esse CSV;
    - Se não existir ou der erro na leitura, cai para a API SGS (comportamento antigo).
    """
    base_dir = Path(__file__).parent
    caminho_csv = base_dir / "data" / "curto_prazo" / "ptax_venda.csv"

    # 1) Tenta usar o CSV salvo pelo dados_curto_prazo_br / atualiza_dados_pesados.py
    if caminho_csv.exists():
        try:
            df = pd.read_csv(caminho_csv)

            # garante tipos
            if "data" in df.columns:
                df["data"] = pd.to_datetime(df["data"], errors="coerce")
            if "valor" in df.columns:
                df["valor"] = pd.to_numeric(df["valor"], errors="coerce")

            df = (
                df.dropna(subset=["data", "valor"])
                  .sort_values("data")
                  .reset_index(drop=True)
            )

            return df

        except Exception:
            # se der problema no CSV, volta pro modo online
            pass

    # 2) Fallback online (somente no job, nunca no runtime do site)
    if ALLOW_NETWORK:
        return buscar_serie_sgs(
            SGS_SERIES["ptax_venda"],
            data_inicial=_dois_anos_atras_str(),
            data_final=_hoje_str(),
        )

    return pd.DataFrame(columns=["data", "valor"])


# =============================================================================
# IBGE / SIDRA GENÉRICO (IPCA, IPCA-15, etc.) COM CACHE + p/last60
# =============================================================================


@lru_cache(maxsize=64)
def _buscar_serie_mensal_ibge_cached(
    tabela: int,
    variavel: int,
    nivel: str,
) -> pd.DataFrame:
    """
    Implementação interna com cache. Não chame diretamente;
    use buscar_serie_mensal_ibge().

    IMPORTANTE:
    - Usa p/last60 (últimos 60 meses), e não p/all,
      para evitar respostas gigantes do SIDRA ao longo do tempo.
    """
    url = (
        f"https://apisidra.ibge.gov.br/values/"
        f"t/{tabela}/{nivel}/v/{variavel}/p/last60"
    )

    resp = _get_with_retry(url)  # usa os defaults: 2 tentativas, 10s
    dados = resp.json()

    if not dados:
        return pd.DataFrame(columns=["data", "valor"])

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

    col_valor = "V"  # coluna padrão SIDRA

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


def buscar_serie_mensal_ibge(
    tabela: int,
    variavel: int,
    nivel: str = IBGE_NIVEL_BRASIL,
) -> pd.DataFrame:
    """
    Busca uma série mensal simples na API SIDRA do IBGE.
    Retorna DataFrame com ['data', 'valor'].
    """
    return _buscar_serie_mensal_ibge_cached(tabela, variavel, nivel).copy()


def buscar_ipca_ibge() -> pd.DataFrame:
    """
    IPCA - variação mensal (%).

    Versão offline-first para o SITE:
    - 1º tenta ler data/precos/ipca_mensal_ibge.csv (gerado pelo ipca_ibge.py);
    - se não existir ou estiver zoado, cai para a API SIDRA (last60), igual antes.
    """
    # 1) Tenta usar o CSV local (modo offline)
    try:
        if IPCA_MENSAL_CSV.exists():
            df = pd.read_csv(IPCA_MENSAL_CSV)

            # garante tipos corretos
            if "data" in df.columns:
                df["data"] = pd.to_datetime(df["data"], errors="coerce")
            if "valor" in df.columns:
                df["valor"] = pd.to_numeric(df["valor"], errors="coerce")

            df = (
                df[["data", "valor"]]
                .dropna(subset=["data", "valor"])
                .sort_values("data")
                .drop_duplicates(subset=["data"], keep="last")
                .reset_index(drop=True)
            )

            if not df.empty:
                return df
    except Exception:
        # se der ruim na leitura do CSV, ignora e vai pro modo online
        pass

    # 2) Fallback online (somente no job, nunca no runtime do site)
    if ALLOW_NETWORK:
        return buscar_serie_mensal_ibge(IBGE_TABELA_IPCA, IBGE_VARIAVEL_IPCA)

    return pd.DataFrame(columns=["data", "valor"])



def buscar_ipca15_ibge() -> pd.DataFrame:
    """IPCA-15 - variação mensal (%).

    Runtime (site) é CSV-only.
    Para atualizar o CSV, rode o job com TESOURO_ALLOW_NETWORK=1.
    """
    base_dir = Path(__file__).parent
    caminho_csv = base_dir / "data" / "precos" / "ipca15_mensal_ibge.csv"

    try:
        if caminho_csv.exists():
            df = pd.read_csv(caminho_csv)

            if "data" in df.columns:
                df["data"] = pd.to_datetime(df["data"], errors="coerce")
            if "valor" in df.columns:
                df["valor"] = pd.to_numeric(df["valor"], errors="coerce")

            df = (
                df[["data", "valor"]]
                .dropna(subset=["data", "valor"])
                .sort_values("data")
                .drop_duplicates(subset=["data"], keep="last")
                .reset_index(drop=True)
            )

            return df
    except Exception:
        pass

    if ALLOW_NETWORK:
        return buscar_serie_mensal_ibge(IBGE_TABELA_IPCA15, IBGE_VARIAVEL_IPCA15)

    return pd.DataFrame(columns=["data", "valor"])


# =============================================================================
# IBGE / SIDRA – HELPER GENÉRICO PARA PMC / PMS / PIM (com retry)
# =============================================================================


@lru_cache(maxsize=128)
def _buscar_serie_sidra_valor_cached(url: str) -> pd.DataFrame:
    """
    Helper genérico: busca uma série na API do SIDRA
    e devolve DataFrame ['data', 'valor'].
    Implementação com cache.
    """
    resp = _get_with_retry(url)  # usa os defaults: 2 tentativas, 10s
    dados = resp.json()

    if not dados:
        return pd.DataFrame(columns=["data", "valor"])

    header = dados[0]
    linhas = dados[1:]
    df = pd.DataFrame(linhas)

    # Detecta coluna de período de forma robusta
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

    df["data"] = df[col_periodo].apply(_parse_periodo)
    df["valor"] = pd.to_numeric(
        df["V"].astype(str).str.replace(",", "."),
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


def _buscar_serie_sidra_valor(url: str) -> pd.DataFrame:
    """Wrapper sem cache mutável (retorna cópia)."""
    return _buscar_serie_sidra_valor_cached(url).copy()


# =============================================================================
# ATIVIDADE ECONÔMICA – PMC / PMS / PIM
# =============================================================================


def buscar_pmc_var_mom_ajustada() -> pd.DataFrame:
    url = (
        "https://apisidra.ibge.gov.br/values/"
        "t/8880/n1/all/v/11708/p/last60/c11046/56734/d/v11708%201"
    )
    return _buscar_serie_sidra_valor(url)


def buscar_pmc_var_acum_ano() -> pd.DataFrame:
    url = (
        "https://apisidra.ibge.gov.br/values/"
        "t/8880/n1/all/v/11710/p/last60/c11046/56734/d/v11710%201"
    )
    return _buscar_serie_sidra_valor(url)


def buscar_pmc_var_acum_12m() -> pd.DataFrame:
    url = (
        "https://apisidra.ibge.gov.br/values/"
        "t/8880/n1/all/v/11711/p/last60/c11046/56734/d/v11711%201"
    )
    return _buscar_serie_sidra_valor(url)


def buscar_pms_var_mom_ajustada() -> pd.DataFrame:
    url = (
        "https://apisidra.ibge.gov.br/values/"
        "t/5906/n1/all/v/11623/p/last60/c11046/56726/d/v11623%201"
    )
    return _buscar_serie_sidra_valor(url)


def buscar_pms_var_acum_ano() -> pd.DataFrame:
    url = (
        "https://apisidra.ibge.gov.br/values/"
        "t/5906/n1/all/v/11625/p/last60/c11046/56726/d/v11625%201"
    )
    return _buscar_serie_sidra_valor(url)


def buscar_pms_var_acum_12m() -> pd.DataFrame:
    url = (
        "https://apisidra.ibge.gov.br/values/"
        "t/5906/n1/all/v/11626/p/last60/c11046/56726/d/v11626%201"
    )
    return _buscar_serie_sidra_valor(url)


def buscar_pim_var_mom_ajustada() -> pd.DataFrame:
    url = (
        "https://apisidra.ibge.gov.br/values/"
        "t/8888/n1/all/v/11601/p/last60/c544/129314/d/v11601%201"
    )
    return _buscar_serie_sidra_valor(url)


def buscar_pim_var_acum_ano() -> pd.DataFrame:
    url = (
        "https://apisidra.ibge.gov.br/values/"
        "t/8888/n1/all/v/11603/p/last60/c544/129314/d/v11603%201"
    )
    return _buscar_serie_sidra_valor(url)


def buscar_pim_var_acum_12m() -> pd.DataFrame:
    url = (
        "https://apisidra.ibge.gov.br/values/"
        "t/8888/n1/all/v/11604/p/last60/c544/129314/d/v11604%201"
    )
    return _buscar_serie_sidra_valor(url)


# =============================================================================
# RESUMOS PMC / PMS / PIM
# =============================================================================


def _resumo_triple_series(
    df_mom: pd.DataFrame,
    df_ano: pd.DataFrame,
    df_12: pd.DataFrame,
) -> Dict[str, float]:
    if df_mom.empty and df_ano.empty and df_12.empty:
        return {
            "referencia": "-",
            "var_mensal": float("nan"),
            "acum_ano": float("nan"),
            "acum_12m": float("nan"),
        }

    if not df_mom.empty:
        data_ref = df_mom["data"].max()
    elif not df_ano.empty:
        data_ref = df_ano["data"].max()
    else:
        data_ref = df_12["data"].max()

    ref_mes = _formata_mes(data_ref)

    def _pega_valor(df: pd.DataFrame) -> float:
        if df.empty:
            return float("nan")
        linha = df[df["data"] == data_ref]
        if linha.empty:
            linha = df.iloc[[-1]]
        return float(linha.iloc[0]["valor"])

    var_mensal = _pega_valor(df_mom)
    acum_ano = _pega_valor(df_ano)
    acum_12m = _pega_valor(df_12)

    return {
        "referencia": ref_mes,
        "var_mensal": var_mensal,
        "acum_ano": acum_ano,
        "acum_12m": acum_12m,
    }


def resumo_pmc_oficial() -> Dict[str, float]:
    df_mom = buscar_pmc_var_mom_ajustada()
    df_ano = buscar_pmc_var_acum_ano()
    df_12 = buscar_pmc_var_acum_12m()
    return _resumo_triple_series(df_mom, df_ano, df_12)


def resumo_pms_oficial() -> Dict[str, float]:
    df_mom = buscar_pms_var_mom_ajustada()
    df_ano = buscar_pms_var_acum_ano()
    df_12 = buscar_pms_var_acum_12m()
    return _resumo_triple_series(df_mom, df_ano, df_12)


def resumo_pim_oficial() -> Dict[str, float]:
    df_mom = buscar_pim_var_mom_ajustada()
    df_ano = buscar_pim_var_acum_ano()
    df_12 = buscar_pim_var_acum_12m()
    return _resumo_triple_series(df_mom, df_ano, df_12)


# =============================================================================
# INFLAÇÃO – CÁLCULOS
# =============================================================================


def _acumula_percentuais(valores: pd.Series) -> float:
    if valores.empty:
        return float("nan")
    fator = (1 + valores / 100).prod()
    return (fator - 1) * 100.0


def resumo_inflacao(df: pd.DataFrame) -> Dict[str, float]:
    if df.empty:
        return {
            "referencia": "-",
            "mensal": float("nan"),
            "acum_ano": float("nan"),
            "acum_12m": float("nan"),
        }

    df = df.sort_values("data").reset_index(drop=True)
    ult = df.iloc[-1]
    ref_mes = _formata_mes(ult["data"])
    ultimo_valor = ult["valor"]

    ano_ref = ult["data"].year
    df_ano = df[df["data"].dt.year == ano_ref]

    if not df_ano.empty:
        acum_ano = _acumula_percentuais(df_ano["valor"])
    else:
        acum_ano = float("nan")

    if len(df) >= 2:
        df_12m = df.tail(12)
        acum_12m = _acumula_percentuais(df_12m["valor"])
    else:
        acum_12m = float("nan")

    return {
        "referencia": ref_mes,
        "mensal": ultimo_valor,
        "acum_ano": acum_ano,
        "acum_12m": acum_12m,
    }

# =============================================================================
# FOCUS – EXPECTATIVAS MENSAIS (para surpresa do IPCA mensal)
# =============================================================================

def _carregar_focus_mensais_raw() -> pd.DataFrame:
    """
    Carrega o dataset de Expectativas de Mercado Mensais do BCB.

    - Se existir CSV em cache e estiver legível, usa o cache.
    - Caso contrário, baixa da API Olinda e salva um CSV novo.
    """
    # 1) Tenta usar o CSV em cache
    if FOCUS_MENSAIS_CACHE_FILE.exists():
        try:
            df_cache = pd.read_csv(FOCUS_MENSAIS_CACHE_FILE)

            if "Data" in df_cache.columns:
                df_cache["Data"] = pd.to_datetime(
                    df_cache["Data"], errors="coerce"
                )
            if "DataReferencia" in df_cache.columns:
                df_cache["DataReferencia"] = pd.to_datetime(
                    df_cache["DataReferencia"], errors="coerce"
                )

            # Compatibilidade com CSV "cru" (job offline): garante colunas derivadas
            # usadas pelos filtros abaixo (ex.: IPCA mensal).
            if "indicador_norm" not in df_cache.columns:
                if "Indicador" in df_cache.columns:
                    df_cache["indicador_norm"] = df_cache["Indicador"].apply(_normalizar_str)
                else:
                    df_cache["indicador_norm"] = ""

            if "detalhe_norm" not in df_cache.columns:
                if "IndicadorDetalhe" in df_cache.columns:
                    df_cache["detalhe_norm"] = df_cache["IndicadorDetalhe"].fillna("").apply(_normalizar_str)
                else:
                    df_cache["detalhe_norm"] = ""

            # Mediana às vezes vem como string; padroniza para numérico quando possível.
            if "Mediana" in df_cache.columns:
                df_cache["Mediana"] = pd.to_numeric(
                    df_cache["Mediana"].astype(str).str.replace(",", "."),
                    errors="coerce",
                )

            return df_cache
        except Exception:
            # Se der erro ao ler o cache, ignora e baixa de novo
            pass

    # 2) Baixa da API OLINDA
    url = (
        f"{FOCUS_MENSAIS_URL}"
        "?$format=json"
        "&$top=50000"
    )

    try:
        resp = _get_with_retry(url)
        dados_json = resp.json()
        dados = dados_json.get("value", [])
    except Exception:
        return pd.DataFrame()

    if not dados:
        return pd.DataFrame()

    df = pd.DataFrame(dados)

    # Garante colunas de data
    if "Data" in df.columns:
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
    else:
        df["Data"] = pd.NaT

    if "DataReferencia" in df.columns:
        df["DataReferencia"] = pd.to_datetime(
            df["DataReferencia"], errors="coerce"
        )
    else:
        df["DataReferencia"] = pd.NaT

    # Normaliza nome do indicador pra facilitar filtro de IPCA
    df["indicador_norm"] = df["Indicador"].apply(_normalizar_str)
    if "IndicadorDetalhe" in df.columns:
        df["detalhe_norm"] = df["IndicadorDetalhe"].fillna("").apply(
            _normalizar_str
        )
    else:
        df["detalhe_norm"] = ""

    # 3) Salva CSV em cache pra próximas execuções
    try:
        FOCUS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        salvar_csv_atomico(df, FOCUS_MENSAIS_CACHE_FILE, index=False)
    except Exception:
        # Se não conseguir salvar, só segue com o DF em memória
        pass

    return df


def buscar_focus_ipca_mensal_para_mes(
    ref_data: pd.Timestamp,
) -> Optional[float]:
    """
    Retorna a mediana MAIS RECENTE do Focus Mensal de IPCA
    para o mesmo mês/ano de `ref_data`.
    """
    if pd.isna(ref_data):
        return None

    df = _carregar_focus_mensais_raw().copy()
    if df.empty:
        return None

    df = df.dropna(subset=["Data", "DataReferencia"])
    if df.empty:
        return None

    # Filtra apenas IPCA "cheio"
    ind_norm = _normalizar_str("IPCA")
    col_ind = df["indicador_norm"]
    mask_ind = col_ind == ind_norm
    if not mask_ind.any():
        mask_ind = col_ind.str.contains(ind_norm, na=False)

    alvo = ref_data.to_period("M")
    df["mes_ref"] = df["DataReferencia"].dt.to_period("M")

    df_mes = df[mask_ind & (df["mes_ref"] == alvo)].copy()
    if df_mes.empty:
        return None

    df_mes = df_mes.sort_values("Data")
    med = df_mes.iloc[-1]["Mediana"]

    try:
        return float(med)
    except Exception:
        return None


def resumo_ipca_com_focus_mensal() -> Dict[str, Optional[float]]:
    """
    Junta:
      - IPCA mensal / acum ano / acum 12m (IBGE)
      - Mediana Focus mensal para esse mês
      - Surpresa: IPCA_real - Focus (em p.p.)
    """
    df_ipca = buscar_ipca_ibge()
    resumo = resumo_inflacao(df_ipca)

    if df_ipca is None or df_ipca.empty:
        return {
            "referencia": resumo.get("referencia"),
            "mensal": resumo.get("mensal"),
            "acum_ano": resumo.get("acum_ano"),
            "acum_12m": resumo.get("acum_12m"),
            "focus_mensal": None,
            "surpresa_mensal": None,
        }

    data_ref = df_ipca["data"].max()
    focus_mensal = buscar_focus_ipca_mensal_para_mes(data_ref)

    ipca_mensal = resumo.get("mensal")
    surpresa = None
    if (
        focus_mensal is not None
        and not pd.isna(focus_mensal)
        and ipca_mensal is not None
        and not pd.isna(ipca_mensal)
    ):
        # diferença em pontos percentuais
        surpresa = ipca_mensal - focus_mensal

    return {
        "referencia": resumo.get("referencia"),
        "mensal": ipca_mensal,
        "acum_ano": resumo.get("acum_ano"),
        "acum_12m": resumo.get("acum_12m"),
        "focus_mensal": focus_mensal,
        "surpresa_mensal": surpresa,
    }

def montar_tabela_focus_mensal_proximo_mes() -> Tuple[pd.DataFrame, str, str]:
    """
    Monta uma tabela com as medianas do Focus MENSAL
    para o próximo mês-calendário.

    Retorna:
      - df_show: DataFrame com colunas [Indicador, Mês de referência, Mediana Focus]
      - mes_txt: texto do mês de referência (ex.: "12/2025")
      - data_base_txt: data da última coleta utilizada (ex.: "21/11/2025")
    """
    df = _carregar_focus_mensais_raw().copy()
    if df.empty:
        return pd.DataFrame(), "sem mês disponível", "sem data disponível"

    # garante que temos as datas principais
    df = df.dropna(subset=["Data", "DataReferencia"])
    if df.empty:
        return pd.DataFrame(), "sem mês disponível", "sem data disponível"

    # -----------------------------
    # descobre o próximo mês calendário
    # -----------------------------
    hoje = date.today()
    primeiro_mes = hoje.replace(day=1)
    prox_mes = primeiro_mes + relativedelta(months=1)
    alvo_period = pd.Period(prox_mes, freq="M")

    df["mes_ref"] = df["DataReferencia"].dt.to_period("M")
    df_mes = df[df["mes_ref"] == alvo_period].copy()

    # se não tiver projeção pro próximo mês, tenta o mês atual
    if df_mes.empty:
        mes_atual_period = pd.Period(primeiro_mes, freq="M")
        df_mes = df[df["mes_ref"] == mes_atual_period].copy()
        alvo_period = mes_atual_period
        if df_mes.empty:
            return pd.DataFrame(), "sem mês disponível", "sem data disponível"

    # pega a mediana mais recente de cada indicador
    df_mes = df_mes.sort_values(["Indicador", "Data"])
    df_ult = df_mes.groupby("Indicador", as_index=False).tail(1)

    # -----------------------------
    # ORDEM E RÓTULOS – seguindo a lógica da tabela grande
    # -----------------------------
    # (substring que vem da API, rótulo exibido, é percentual?)
    configs: List[Tuple[str, str, bool]] = [
        ("IPCA",                         "IPCA (variação %)", True),
        ("Câmbio",                       "Câmbio (R\\$/US\\$)", False),
        ("IGP-M",                        "IGP-M (variação %)", True),
        ("IPCA Administrados",           "IPCA Administrados (variação %)", True),
        ("IPCA Alimentação no domicílio","IPCA Alimentação no domicílio (variação %)", True),
        ("IPCA Bens industrializados",   "IPCA Bens industrializados (variação %)", True),
        ("IPCA Livres",                  "IPCA Livres (variação %)", True),
        ("IPCA Serviços",                "IPCA Serviços (variação %)", True),
        ("Taxa de desocupação",          "Taxa de desocupação (%)", True),
    ]

    # mapa para achar posição na ordem
    ordem_map = {sub: idx for idx, (sub, _, _) in enumerate(configs)}

    def _achar_config(indic_api: str) -> Tuple[int, str, bool]:
        """Retorna (ordem, rótulo bonitinho, se é %) para um indicador da API."""
        for sub, rotulo, eh_pct in configs:
            if indic_api == sub:
                return ordem_map[sub], rotulo, eh_pct
        # se não estiver na lista, joga pro final, assume % e mantém o nome cru
        return len(configs), indic_api, True

    mes_txt = alvo_period.to_timestamp().strftime("%m/%Y")
    data_base = df_ult["Data"].max()
    if pd.notna(data_base):
        data_base_txt = pd.to_datetime(data_base).strftime("%d/%m/%Y")
    else:
        data_base_txt = "sem data disponível"

    linhas: List[Dict[str, str]] = []

    for _, row in df_ult.iterrows():
        indic_api = str(row["Indicador"])
        ordem, nome_exib, eh_percentual = _achar_config(indic_api)

        # formata a mediana com 2 casas
        try:
            mediana_val = float(row["Mediana"])
        except Exception:
            mediana_val = float("nan")

        if math.isnan(mediana_val):
            mediana_str = "-"
        else:
            mediana_str = f"{mediana_val:.2f}%"
            if not eh_percentual:
                mediana_str = f"{mediana_val:.2f}"

        linhas.append(
            {
                "ordem": ordem,
                "Indicador": nome_exib,
                "Mês de referência": mes_txt,
                "Mediana Focus": mediana_str,
            }
        )

    df_show = (
        pd.DataFrame(linhas)
        .sort_values(["ordem", "Indicador"])
        .drop(columns=["ordem"])
        .reset_index(drop=True)
    )

    return df_show, mes_txt, data_base_txt

def carregar_balanca_comercial_mensal_de_csv() -> pd.DataFrame:
    """
    Lê o CSV com saldo mensal da balança comercial em US$ milhões.

    Espera um arquivo em:
      data/setor_externo/balanca_comercial_mensal_usd.csv

    Colunas esperadas (nomes flexíveis):
      - data
      - saldo_usd_milhoes  (ou 'saldo' / 'valor')
    """
    try:
        df = pd.read_csv(BALANCA_COMERCIAL_CSV)
    except FileNotFoundError:
        return pd.DataFrame(columns=["data", "valor"])

    # normaliza nomes
    df.columns = [c.strip().lower() for c in df.columns]

    # coluna de data
    col_data = "data"
    if col_data not in df.columns:
        for cand in ("mes", "competencia"):
            if cand in df.columns:
                col_data = cand
                break

    # coluna de valor
    col_valor = "saldo_usd_milhoes"
    if col_valor not in df.columns:
        for cand in ("saldo", "valor"):
            if cand in df.columns:
                col_valor = cand
                break

    df["data"] = pd.to_datetime(df[col_data], errors="coerce")
    df["valor"] = pd.to_numeric(df[col_valor], errors="coerce")

    df = df[["data", "valor"]].dropna().sort_values("data").reset_index(drop=True)
    return df


def resumo_balanca_comercial_mensal() -> Dict[str, Optional[float]]:
    """
    A partir da série mensal (US$ milhões) devolve:

      - referencia        : 'mm/aaaa'
      - saldo_mes_bi      : saldo do mês (US$ bi)
      - var_mes_pct_aa    : % vs mesmo mês do ano anterior
      - acum_ano_bi       : acumulado no ano (US$ bi)
      - acum_ano_var_pct  : % acima/abaixo do mesmo período do ano anterior
    """
    df = carregar_balanca_comercial_mensal_de_csv()
    if df is None or df.empty:
        return {
            "referencia": None,
            "saldo_mes_bi": None,
            "var_mes_pct_aa": None,
            "acum_ano_bi": None,
            "acum_ano_var_pct": None,
        }

    df = df.sort_values("data").copy()
    df["periodo"] = df["data"].dt.to_period("M")

    # último mês disponível
    ultimo = df.iloc[-1]
    data_ref = ultimo["data"]
    periodo_ref = ultimo["periodo"]
    ref_str = data_ref.strftime("%m/%Y")

    saldo_mes_milhoes = float(ultimo["valor"])
    saldo_mes_bi = saldo_mes_milhoes / 1000.0

    # mesmo mês do ano anterior
    periodo_aa = periodo_ref - 12
    df_aa = df[df["periodo"] == periodo_aa]
    if df_aa.empty:
        var_mes_pct_aa = None
    else:
        valor_aa = float(df_aa.iloc[-1]["valor"])
        if valor_aa == 0:
            var_mes_pct_aa = None
        else:
            var_mes_pct_aa = (saldo_mes_milhoes / valor_aa - 1.0) * 100.0

    # acumulado no ano (até o mês de referência)
    ano_ref = data_ref.year
    mes_ref = data_ref.month

    df_ano = df[(df["data"].dt.year == ano_ref) & (df["data"].dt.month <= mes_ref)]
    acum_ano_milhoes = float(df_ano["valor"].sum()) if not df_ano.empty else None

    ano_aa = ano_ref - 1
    df_ano_aa = df[
        (df["data"].dt.year == ano_aa) & (df["data"].dt.month <= mes_ref)
    ]
    acum_ano_aa_milhoes = float(df_ano_aa["valor"].sum()) if not df_ano_aa.empty else None

    if acum_ano_milhoes is None:
        acum_ano_bi = None
        acum_ano_var_pct = None
    else:
        acum_ano_bi = acum_ano_milhoes / 1000.0
        if not acum_ano_aa_milhoes or acum_ano_aa_milhoes == 0:
            acum_ano_var_pct = None
        else:
            acum_ano_var_pct = (acum_ano_milhoes / acum_ano_aa_milhoes - 1.0) * 100.0

    return {
        "referencia": ref_str,
        "saldo_mes_bi": saldo_mes_bi,
        "var_mes_pct_aa": var_mes_pct_aa,
        "acum_ano_bi": acum_ano_bi,
        "acum_ano_var_pct": acum_ano_var_pct,
    }


# =============================================================================
# CÂMBIO – RESUMO (níveis + variações)
# =============================================================================


def resumo_cambio(df: pd.DataFrame) -> Dict[str, Optional[float]]:
    """
    Calcula resumo do câmbio (ou qualquer série diária):
    - último valor
    - variação no ano
    - variação no mês
    - variação em 12 meses
    - variação em 24 meses
    """
    if df.empty:
        return {
            "ultimo": None,
            "ultima_data": None,
            "valor_12m": None,
            "data_12m": None,
            "valor_24m": None,
            "data_24m": None,
            "var_ano": None,
            "var_mes": None,
            "var_12m": None,
            "var_24m": None,
        }

    df = df.sort_values("data").reset_index(drop=True)

    ult = df.iloc[-1]
    ultima_data = ult["data"]
    ultimo_valor = ult["valor"]

    # ---------- Variação no ano ----------
    ano_ref = ultima_data.year
    df_ano = df[df["data"].dt.year == ano_ref]
    if not df_ano.empty:
        inicio_ano = df_ano.iloc[0]["valor"]
        var_ano = (ultimo_valor / inicio_ano - 1.0) * 100.0
    else:
        var_ano = None

    # ---------- Variação no mês ----------
    mes_ref = ultima_data.month
    df_mes = df[
        (df["data"].dt.year == ano_ref) & (df["data"].dt.month == mes_ref)
    ]
    if not df_mes.empty:
        inicio_mes = df_mes.iloc[0]["valor"]
        var_mes = (ultimo_valor / inicio_mes - 1.0) * 100.0
    else:
        var_mes = None

    # ---------- Variação em 12 meses ----------
    corte_12m = ultima_data - relativedelta(years=1)
    df_12m = df[df["data"] >= corte_12m]
    if not df_12m.empty:
        valor_12m = df_12m.iloc[0]["valor"]
        data_12m = df_12m.iloc[0]["data"]
        var_12m = (ultimo_valor / valor_12m - 1) * 100.0
    else:
        valor_12m = None
        data_12m = None
        var_12m = None

    # ---------- Variação em 24 meses ----------
    corte_24m = ultima_data - relativedelta(years=2)
    df_24m = df[df["data"] >= corte_24m]
    if not df_24m.empty:
        valor_24m = df_24m.iloc[0]["valor"]
        data_24m = df_24m.iloc[0]["data"]
        var_24m = (ultimo_valor / valor_24m - 1) * 100.0
    else:
        valor_24m = None
        data_24m = None
        var_24m = None

    return {
        "ultimo": ultimo_valor,
        "ultima_data": ultima_data,
        "valor_12m": valor_12m,
        "data_12m": data_12m,
        "valor_24m": valor_24m,
        "data_24m": data_24m,
        "var_ano": var_ano,
        "var_mes": var_mes,
        "var_12m": var_12m,
        "var_24m": var_24m,
    }


# =============================================================================
# FOCUS – EXPECTATIVAS DE MERCADO (ANUAIS)
# =============================================================================


def _normalizar_str(s: str) -> str:
    if s is None:
        return ""
    if not isinstance(s, str):
        s = str(s)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.lower()


def _enriquecer_df_focus_anuais(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df

    out = df.copy()

    if "Data" in out.columns:
        out["Data"] = pd.to_datetime(out["Data"], errors="coerce")

    if "ano_ref" not in out.columns:
        if "DataReferencia" in out.columns:
            out["ano_ref"] = out["DataReferencia"].astype(str).str[:4]
            out = out[out["ano_ref"].str.isdigit()].copy()
            out["ano_ref"] = out["ano_ref"].astype(int)
        else:
            out["ano_ref"] = pd.NA

    if "indicador_norm" not in out.columns and "Indicador" in out.columns:
        out["indicador_norm"] = out["Indicador"].apply(_normalizar_str)

    if "detalhe_norm" not in out.columns:
        if "IndicadorDetalhe" in out.columns:
            out["detalhe_norm"] = out["IndicadorDetalhe"].fillna("").apply(_normalizar_str)
        else:
            out["detalhe_norm"] = ""

    return out


def _enriquecer_df_focus_top5(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df

    out = df.copy()

    if "Data" in out.columns:
        out["Data"] = pd.to_datetime(out["Data"], errors="coerce")

    if "ano_ref" not in out.columns:
        if "DataReferencia" in out.columns:
            out["ano_ref"] = out["DataReferencia"].astype(str).str[:4]
            out = out[out["ano_ref"].str.isdigit()].copy()
            out["ano_ref"] = out["ano_ref"].astype(int)
        else:
            out["ano_ref"] = pd.NA

    if "indicador_norm" not in out.columns and "Indicador" in out.columns:
        out["indicador_norm"] = out["Indicador"].apply(_normalizar_str)

    if "detalhe_norm" not in out.columns:
        out["detalhe_norm"] = ""

    return out



@st.cache_data(ttl=1800, show_spinner=False, max_entries=6)
def _focus_local_cached(path: str, modified_ns: int, size: int, kind: str) -> pd.DataFrame:
    frame = pd.read_csv(path)
    return _enriquecer_df_focus_top5(frame) if kind == "top5" else _enriquecer_df_focus_anuais(frame)


def _focus_local(path: Path, kind: str) -> pd.DataFrame:
    info = path.stat()
    return _focus_local_cached(str(path), info.st_mtime_ns, info.st_size, kind)


def _carregar_focus_raw() -> pd.DataFrame:
    """
    Carrega o dataset de Expectativas de Mercado Anuais (estatísticas).

    Primeiro tenta ler de um CSV local em cache
    (data/expectativas/focus_expectativas_anuais.csv).
    Se o arquivo não existir ou estiver ruim, baixa da API do BCB,
    processa e salva o CSV para usos futuros.
    """
    # 1) tentar ler do cache local (modo "offline")
    if FOCUS_CACHE_FILE.exists():
        try:
            return _focus_local(FOCUS_CACHE_FILE, "annual")
        except Exception:
            # se o CSV estiver corrompido, ignora e baixa de novo
            pass

    # 2) se não tiver cache, baixa da API
    url = (
        f"{FOCUS_BASE_URL}"
        "?$top=50000"
        "&$orderby=Data%20desc"
        "&$format=json"
        "&$select=Indicador,IndicadorDetalhe,Data,DataReferencia,Mediana"
    )

    try:
        resp = _get_with_retry(url)  # usa os defaults: 2 tentativas, 10s
        dados = resp.json().get("value", [])
    except Exception:
        return pd.DataFrame()

    if not dados:
        return pd.DataFrame()

    df = pd.DataFrame(dados)

    df["Data"] = pd.to_datetime(df["Data"], errors="coerce")

    df["ano_ref"] = df["DataReferencia"].astype(str).str[:4]
    df = df[df["ano_ref"].str.isdigit()].copy()
    df["ano_ref"] = df["ano_ref"].astype(int)

    df["indicador_norm"] = df["Indicador"].apply(_normalizar_str)
    if "IndicadorDetalhe" in df.columns:
        df["detalhe_norm"] = df["IndicadorDetalhe"].apply(_normalizar_str)
    else:
        df["detalhe_norm"] = ""

    # 3) salvar no cache para os próximos runs ficarem rápidos/offline
    try:
        FOCUS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        salvar_csv_atomico(df, FOCUS_CACHE_FILE, index=False)
    except Exception:
        # erro ao salvar cache não deve quebrar o app
        pass

    return df

# ----------------------------
# Ipeadata – Novo CAGED (saldo Brasil)
# ----------------------------
IPEADATA_BASE_URL = "http://ipeadata.gov.br/api/odata4/ValoresSerie(SERCODIGO='{codigo}')"
SERIE_CAGED_SALDO_BR = "CAGED12_SALDON12"

def _carregar_caged_saldo_df(max_anos: int = 10) -> pd.DataFrame:
    """
    Versão offline-first do CAGED:

    1) Tenta usar o CSV data/mercado_trabalho/caged_saldo_brasil.csv,
       gerado pelo caged_saldo_brasil.py + atualiza_dados_pesados.py.
    2) Se não existir ou der erro, cai para um fallback online
       (atualizar_caged_saldo_brasil_csv), atualiza o CSV e usa o resultado.
    """
    # 1) tenta CSV
    df = carregar_caged_saldo_csv(max_anos=max_anos)
    if df is not None and not df.empty:
        return df

    # 2) fallback: baixa da API e já atualiza o CSV
    df_online = atualizar_caged_saldo_brasil_csv(max_anos=max_anos)

    if "data" in df_online.columns:
        df_online["data"] = pd.to_datetime(df_online["data"], errors="coerce")
    if "valor" in df_online.columns:
        df_online["valor"] = pd.to_numeric(df_online["valor"], errors="coerce")

    df_online = (
        df_online.dropna(subset=["data", "valor"])
        .sort_values("data")
        .reset_index(drop=True)
    )

    if not df_online.empty:
        corte = pd.Timestamp.today() - pd.DateOffset(years=max_anos)
        df_online = df_online[df_online["data"] >= corte].reset_index(drop=True)

    return df_online


def resumo_caged_saldo_novo() -> dict:
    """
    Monta um resumo simples para o card do CAGED:
      - saldo_atual       -> último valor (vagas)
      - saldo_12m         -> valor 12 meses atrás
      - saldo_24m         -> valor 24 meses atrás
      - delta_12m         -> diferença (atual - 12m atrás), em vagas
      - referencia        -> "mm/aaaa" do último dado
      - media_mes_5anos   -> média dos últimos 5 anos do MESMO mês (ex.: todos os outubros)
    """
    try:
        df = _carregar_caged_saldo_df()
    except Exception:
        return {
            "saldo_atual": None,
            "saldo_12m": None,
            "saldo_24m": None,
            "delta_12m": None,
            "referencia": None,
            "media_mes_5anos": None,
        }

    if df.empty:
        return {
            "saldo_atual": None,
            "saldo_12m": None,
            "saldo_24m": None,
            "delta_12m": None,
            "referencia": None,
            "media_mes_5anos": None,
        }

    # último dado disponível na série
    ult = df.iloc[-1]
    data_ref = ult["data"]             # ex.: 2025-10-01
    saldo_atual = float(ult["valor"])  # pessoas

    idx_ult = df.index[-1]

    saldo_12m = float(df.iloc[idx_ult - 12]["valor"]) if idx_ult >= 12 else None
    saldo_24m = float(df.iloc[idx_ult - 24]["valor"]) if idx_ult >= 24 else None

    delta_12m = saldo_atual - saldo_12m if saldo_12m is not None else None

    ref_str = data_ref.strftime("%m/%Y")   # "10/2025"

    # -------- média dos últimos 5 anos do MESMO mês --------
    ano_ref = data_ref.year
    mes_ref = data_ref.month

    mask_5anos = (
        (df["data"].dt.month == mes_ref)
        & (df["data"].dt.year >= ano_ref - 5)
        & (df["data"].dt.year < ano_ref)   # só anos ANTERIORES
    )
    df_5anos = df.loc[mask_5anos]

    media_mes_5anos = float(df_5anos["valor"].mean()) if not df_5anos.empty else None

    return {
        "saldo_atual": saldo_atual,
        "saldo_12m": saldo_12m,
        "saldo_24m": saldo_24m,
        "delta_12m": delta_12m,
        "referencia": ref_str,
        "media_mes_5anos": media_mes_5anos,
    }


def _carregar_focus_top5_raw() -> pd.DataFrame:
    """
    Carrega o dataset de Expectativas Anuais Top5.

    Primeiro tenta ler de um CSV local em cache
    (data/expectativas/focus_expectativas_top5_anuais.csv).
    Se não existir, baixa da API, processa e salva.
    """
    # 1) tentar usar cache local
    if FOCUS_TOP5_CACHE_FILE.exists():
        try:
            return _focus_local(FOCUS_TOP5_CACHE_FILE, "top5")
        except Exception:
            pass

    # 2) baixa da API se não tiver cache
    url = (
        f"{FOCUS_TOP5_ANUAIS_URL}"
        "?$top=50000"
        "&$orderby=Data%20desc"
        "&$format=json"
        "&$select=Indicador,Data,DataReferencia,Mediana"
    )

    try:
        resp = _get_with_retry(url)  # usa os defaults: 2 tentativas, 10s
        dados = resp.json().get("value", [])
    except Exception:
        return pd.DataFrame()

    if not dados:
        return pd.DataFrame()

    df = pd.DataFrame(dados)

    df["Data"] = pd.to_datetime(df["Data"], errors="coerce")

    df["ano_ref"] = df["DataReferencia"].astype(str).str[:4]
    df = df[df["ano_ref"].str.isdigit()].copy()
    df["ano_ref"] = df["ano_ref"].astype(int)

    # nome do indicador normalizado (IPCA, PIB, Balança comercial, etc.)
    df["indicador_norm"] = df["Indicador"].apply(_normalizar_str)

    # se um dia tiver IndicadorDetalhe aqui também, tratamos igual ao outro
    if "IndicadorDetalhe" in df.columns:
        df["detalhe_norm"] = (
            df["IndicadorDetalhe"]
            .fillna("")
            .apply(_normalizar_str)
        )
    else:
        df["detalhe_norm"] = ""

    # 3) salvar no cache local
    try:
        FOCUS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        salvar_csv_atomico(df, FOCUS_TOP5_CACHE_FILE, index=False)
    except Exception:
        pass

    return df


def buscar_focus_expectativa_anual(
    indicador_substr: str,
    ano_desejado: int,
    detalhe_substr: Optional[str] = None,
):
    """
    Busca a mediana MAIS RECENTE do Focus para um dado indicador e ano.

    - Tenta match EXATO do nome do indicador (em vez de só .contains),
      pra não misturar IPCA com IPCA Administrados etc.
    - Agrupa por Data para ficar com um valor por boletim Focus.
    """
    df = _carregar_focus_raw().copy()
    if df.empty:
        return "-"

    # filtra ano de referência
    mask = df["ano_ref"] == ano_desejado

    # -------- filtro do indicador (IPCA, PIB, Selic, Câmbio...) --------
    ind_norm = _normalizar_str(indicador_substr)
    col_ind = df["indicador_norm"]

    # tenta primeiro match EXATO
    mask_ind = col_ind == ind_norm
    if not mask_ind.any():
        # se não achar nada exato, cai pro comportamento antigo (.contains)
        mask_ind = col_ind.str.contains(ind_norm, na=False)

    mask &= mask_ind

    # -------- filtro de detalhe, se usado (em alguns indicadores) --------
    if detalhe_substr:
        det_norm = _normalizar_str(detalhe_substr)
        col_det = df["detalhe_norm"]

        mask_det = col_det == det_norm
        if not mask_det.any():
            mask_det = col_det.str.contains(det_norm, na=False)

        mask &= mask_det

    df_f = df[mask].copy()
    if df_f.empty:
        return "-"

    # garante Data válida e ordena
    df_f["Data"] = pd.to_datetime(df_f["Data"], errors="coerce")
    df_f = df_f.dropna(subset=["Data"])
    if df_f.empty:
        return "-"

    df_f = df_f.sort_values("Data")

    # um valor por boletim (Data): pega a última Mediana de cada Data
    df_grp = df_f.groupby("Data", as_index=False)["Mediana"].last()

    med = df_grp.iloc[-1]["Mediana"]

    try:
        return float(med)
    except Exception:
        return "-"

def _resumo_semanal_expectativa_anual(
    indicador_substr: str,
    ano_desejado: int,
    detalhe_substr: Optional[str] = None,
) -> Dict[str, Optional[float]]:
    """
    Calcula um resumo semanal para a mediana do Focus de um indicador/ano,
    copiando a metodologia do PDF:

    - "hoje":     última mediana (arredondada em 2 casas)
    - "semana_4": valor de 4 semanas atrás
    - "comp":     texto '▲ (3)', '▼ (1)', '= (2)', etc.
    """
    df = _carregar_focus_raw().copy()
    if df.empty:
        return {}

    # 1) filtra pelo ano
    mask = df["ano_ref"] == ano_desejado

    # 2) filtra pelo indicador (IPCA, PIB, Selic, câmbio...)
    ind_norm = _normalizar_str(indicador_substr)
    col_ind = df["indicador_norm"]
    mask_ind = col_ind == ind_norm
    if not mask_ind.any():
        mask_ind = col_ind.str.contains(ind_norm, na=False)
    mask &= mask_ind

    # 3) filtra pelo detalhe, se houver (ex.: "Top 5", etc.)
    if detalhe_substr:
        det_norm = _normalizar_str(detalhe_substr)
        col_det = df["detalhe_norm"]
        mask_det = col_det == det_norm
        if not mask_det.any():
            mask_det = col_det.str.contains(det_norm, na=False)
        mask &= mask_det

    df_f = df[mask].copy()
    if df_f.empty:
        return {}

    # 4) datas válidas
    df_f["Data"] = pd.to_datetime(df_f["Data"], errors="coerce")
    df_f = df_f.dropna(subset=["Data"])
    if df_f.empty:
        return {}

    # 5) semana Focus = semana que termina na sexta (W-FRI)
    df_f["semana_focus"] = df_f["Data"].dt.to_period("W-FRI")

    # 6) dentro de cada semana, pega o ÚLTIMO valor
    df_sem = (
        df_f.sort_values("Data")
        .groupby("semana_focus", as_index=False)
        .last()
    )
    if df_sem.empty:
        return {}

    # 7) valores e diferença na MESMA base do PDF (2 casas decimais)
    df_sem["Mediana_float"] = df_sem["Mediana"].astype(float)
    df_sem["Mediana_round"] = df_sem["Mediana_float"].round(2)
    df_sem["Diff_vs_ant"] = df_sem["Mediana_round"].diff()

    def _classificar_mov(diff: float) -> str:
        """Replica a lógica do Focus:
        - diff > 0  => ▲
        - diff < 0  => ▼
        - diff == 0 => =
        """
        if pd.isna(diff):
            return "="
        if diff > 0:
            return "▲"
        if diff < 0:
            return "▼"
        return "="

    df_sem["Seta"] = df_sem["Diff_vs_ant"].apply(_classificar_mov)

    # 8) calcula o streak (quantas semanas seguidas nesse comportamento)
    setas = df_sem["Seta"].tolist()
    streaks = []
    ultimo = None
    cont = 0
    for s in setas:
        if s == ultimo:
            cont += 1
        else:
            ultimo = s
            cont = 1
        streaks.append(cont)

    df_sem["Streak"] = streaks

    n = len(df_sem)
    if n == 0:
        return {}

    valores = df_sem["Mediana_round"].tolist()
    val_hoje = valores[-1]
    val_4 = valores[-5] if n >= 5 else None

    comp_txt = "-"
    if n >= 2:
        seta_hoje = df_sem["Seta"].iloc[-1]
        streak_hoje = int(df_sem["Streak"].iloc[-1])
        comp_txt = f"{seta_hoje} ({streak_hoje})"

    return {
        "hoje": val_hoje,
        "semana_4": val_4,
        "comp": comp_txt,
    }


def buscar_focus_top5_expectativa_anual(
    indicador_substr: str,
    ano_desejado: int,
    detalhe_substr: Optional[str] = None,
):
    """
    Busca a mediana mais recente das expectativas anuais Top5 para um indicador.

    OBS.: o endpoint Top5 não traz "IndicadorDetalhe", então `detalhe_substr`
    é ignorado (mantido só para compatibilidade de assinatura).
    """
    df = _carregar_focus_top5_raw().copy()
    if df.empty:
        return "-"

    # filtra pelo ano desejado
    mask = df["ano_ref"] == ano_desejado

    # filtra pelo indicador (IPCA, PIB, Selic, câmbio...)
    ind_norm = _normalizar_str(indicador_substr)
    mask &= df["indicador_norm"].str.contains(ind_norm, na=False)

    df_f = df[mask]
    if df_f.empty:
        return "-"

    # pega a mediana mais recente
    df_f = df_f.sort_values("Data", ascending=False)
    med = df_f.iloc[0].get("Mediana", None)

    try:
        return float(med)
    except (TypeError, ValueError):
        return "-"


def montar_tabela_focus() -> pd.DataFrame:
    """
    Monta a tabela consolidada de expectativas Focus por ano,
    no formato:

        ano atual: [Há 4 sem., Hoje, Comp. sem.]
        ano atual + 1: [Há 4 sem., Hoje, Comp. sem.]
        ...

    Ou seja, NÃO teremos mais a coluna "Há 1 semana" para reduzir a largura.
    As colunas usam o resumo semanal calculado em
    _resumo_semanal_expectativa_anual (semana Focus W-FRI).

    """

    ano_atual = datetime.now().year
    anos = [ano_atual + deslocamento for deslocamento in range(4)]

    # (nome exibido, substring indicador, detalhe, é percentual?)
    configs: List[Tuple[str, str, Optional[str], bool]] = [
        ("IPCA (variação %)",                   "IPCA",                         None, True),
        ("PIB Total (variação %)",              "PIB Total",                    None, True),
        ("Câmbio (R\\$/US\\$)",                     "Câmbio",                      None, False),
        ("Selic (% a.a)",                       "Selic",                        None, True),
        ("IGP-M (variação %)",                  "IGP-M",                        None, True),
        ("IPCA Administrados (variação %)",     "IPCA Administrados",           None, True),
        ("Conta corrente (US$ bilhões)",        "Conta corrente",              None, False),
        ("Balança comercial (US$ bilhões)",     "Balança comercial",           "Saldo", False),
        ("Investimento direto no país (US$ bi)","Investimento direto",         None, False),
        ("Dívida líquida do setor público (% do PIB)",
                                              "Dívida líquida do setor público", None, True),
        ("Resultado primário (% do PIB)",       "Resultado primário",            None, True),
        ("Resultado nominal (% do PIB)",        "Resultado nominal",             None, True),
    ]

    # AGORA SÓ 3 subcolunas por ano
    subcolunas = ["Há 4 sem.", "Hoje", "Comp. sem."]

    linhas: List[List[str]] = []

    for nome_exibicao, indicador_sub, detalhe_sub, eh_percentual in configs:
        linha: List[str] = [nome_exibicao]

        for ano in anos:
            resumo = _resumo_semanal_expectativa_anual(
                indicador_sub,
                ano,
                detalhe_sub,
            )

            if not resumo:
                linha.extend(["-"] * len(subcolunas))
                continue

            def _fmt_val(v: Optional[float]) -> str:
                if v is None:
                    return "-"
                if eh_percentual:
                    return f"{v:.2f}%"
                return f"{v:.2f}"

            linha.append(_fmt_val(resumo.get("semana_4")))
            linha.append(_fmt_val(resumo.get("hoje")))
            linha.append(resumo.get("comp", "-") or "-")

        linhas.append(linha)

    # Cabeçalho em dois níveis (Ano x Janela), igual ao que você já está usando
    primeira_coluna = [("Indicador", "")]
    demais_colunas = []
    for ano in anos:
        for label in subcolunas:
            demais_colunas.append((str(ano), label))

    colunas = primeira_coluna + demais_colunas
    multi_cols = pd.MultiIndex.from_tuples(colunas, names=["Ano", "Janela"])

    df_focus = pd.DataFrame(linhas, columns=multi_cols)
    return df_focus


def montar_tabela_focus_top5() -> pd.DataFrame:
    """
    Tabela resumida com as expectativas Top5 (IPCA, PIB, Selic, câmbio)
    para o ano corrente e o próximo.
    """
    ano_atual = datetime.now().year
    anos = [ano_atual, ano_atual + 1]

    configs = [
        ("IPCA (a.a.)",                 "ipca",       None, True),
        ("PIB Total (var.% a.a.)",      "pib total",  None, True),
        ("Selic (a.a.)",                "selic",      None, True),
        ("Câmbio (R\\$/US\\$)",             "cambio",     None, False),
    ]

    linhas: List[Dict[str, str]] = []

    for nome_exibicao, indicador_sub, detalhe_sub, eh_percentual in configs:
        linha: Dict[str, str] = {"Indicador": nome_exibicao}

        for ano in anos:
            valor = buscar_focus_top5_expectativa_anual(
                indicador_sub, ano, detalhe_sub
            )

            if isinstance(valor, (int, float)):
                if eh_percentual:
                    texto = f"{valor:.2f}%"
                else:
                    texto = f"{valor:.2f}"
            else:
                texto = valor

            linha[str(ano)] = texto

        linha["Fonte"] = "BCB / Focus – Anuais Top5 (estatísticas)"
        linhas.append(linha)

    return pd.DataFrame(linhas)


# =============================================================================
# TABELAS RESUMO
# =============================================================================


def montar_tabela_inflacao() -> pd.DataFrame:
    linhas: List[Dict[str, str]] = []

    # IPCA
    try:
        df_ipca = buscar_ipca_ibge()
        if not df_ipca.empty:
            r = resumo_inflacao(df_ipca)
            linhas.append(
                {
                    "Indicador": "IPCA (variação mensal)",
                    "Mês ref.": r["referencia"],
                    "Valor (mensal)": f"{r['mensal']:.2f}%",
                    "Acum. no ano": (
                        f"{r['acum_ano']:.2f}%" if pd.notna(r["acum_ano"]) else "-"
                    ),
                    "Acum. 12 meses": (
                        f"{r['acum_12m']:.2f}%" if pd.notna(r["acum_12m"]) else "-"
                    ),
                    "Fonte": "IBGE / SIDRA (Tabela 1737)",
                }
            )
        else:
            linhas.append(
                {
                    "Indicador": "IPCA (variação mensal)",
                    "Mês ref.": "-",
                    "Valor (mensal)": "sem dados",
                    "Acum. no ano": "-",
                    "Acum. 12 meses": "-",
                    "Fonte": "IBGE / SIDRA (Tabela 1737)",
                }
            )
    except Exception as e:
        linhas.append(
            {
                "Indicador": "IPCA (variação mensal)",
                "Mês ref.": "-",
                "Valor (mensal)": f"Erro: {e}",
                "Acum. no ano": "-",
                "Acum. 12 meses": "-",
                "Fonte": "IBGE / SIDRA",
            }
        )

    # IPCA-15
    try:
        df_ipca15 = buscar_ipca15_ibge()
        if not df_ipca15.empty:
            r = resumo_inflacao(df_ipca15)
            linhas.append(
                {
                    "Indicador": "IPCA-15 (variação mensal)",
                    "Mês ref.": r["referencia"],
                    "Valor (mensal)": f"{r['mensal']:.2f}%",
                    "Acum. no ano": (
                        f"{r['acum_ano']:.2f}%" if pd.notna(r["acum_ano"]) else "-"
                    ),
                    "Acum. 12 meses": (
                        f"{r['acum_12m']:.2f}%" if pd.notna(r["acum_12m"]) else "-"
                    ),
                    "Fonte": "IBGE / SIDRA (Tabela 3065)",
                }
            )
        else:
            linhas.append(
                {
                    "Indicador": "IPCA-15 (variação mensal)",
                    "Mês ref.": "-",
                    "Valor (mensal)": "sem dados",
                    "Acum. no ano": "-",
                    "Acum. 12 meses": "-",
                    "Fonte": "IBGE / SIDRA (Tabela 3065)",
                }
            )
    except Exception as e:
        linhas.append(
            {
                "Indicador": "IPCA-15 (variação mensal)",
                "Mês ref.": "-",
                "Valor (mensal)": f"Erro: {e}",
                "Acum. no ano": "-",
                "Acum. 12 meses": "-",
                "Fonte": "IBGE / SIDRA",
            }
        )

    return pd.DataFrame(linhas)


def montar_tabela_selic_meta() -> pd.DataFrame:
    """
    Tabela da Selic Meta focada em níveis de política monetária:

    - Nível atual
    - Início do ano
    - Há 12 meses
    - Há 24 meses
    - Há 36 meses
    - Há 48 meses
    """
    linhas: List[Dict[str, str]] = []

    try:
        df = buscar_selic_meta_aa()
        if df.empty:
            raise ValueError("Sem dados da Selic Meta.")

        df = df.sort_values("data").reset_index(drop=True)

        # Última observação (nível atual)
        ult = df.iloc[-1]
        data_ult = ult["data"]
        nivel_atual = float(ult["valor"])

        # ---------- Início do ano ----------
        ano_ref = data_ult.year
        df_ano = df[df["data"].dt.year == ano_ref]
        if not df_ano.empty:
            inicio_ano_val = float(df_ano.iloc[0]["valor"])
        else:
            inicio_ano_val = None

        # ---------- função auxiliar p/ pegar nível <= data alvo ----------
        def _nivel_ate(df_local: pd.DataFrame, data_alvo: pd.Timestamp) -> Optional[float]:
            df_aux = df_local[df_local["data"] <= data_alvo]
            if df_aux.empty:
                return None
            return float(df_aux.iloc[-1]["valor"])

        # ---------- níveis há 12, 24, 36 e 48 meses ----------
        nivel_12m = _nivel_ate(df, data_ult - relativedelta(years=1))
        nivel_24m = _nivel_ate(df, data_ult - relativedelta(years=2))
        nivel_36m = _nivel_ate(df, data_ult - relativedelta(years=3))
        nivel_48m = _nivel_ate(df, data_ult - relativedelta(years=4))

        def _fmt(v: Optional[float]) -> str:
            return f"{v:.2f}% a.a." if v is not None else "-"

        linhas.append(
            {
                "Indicador": "Selic Meta",
                "Data ref.": data_ult.strftime("%d/%m/%Y"),
                "Nível atual": _fmt(nivel_atual),
                "Início do ano": _fmt(inicio_ano_val),
                "Há 12 meses": _fmt(nivel_12m),
                "Há 24 meses": _fmt(nivel_24m),
                "Há 36 meses": _fmt(nivel_36m),
                "Há 48 meses": _fmt(nivel_48m),
                "Fonte": f"BCB / SGS ({SGS_SERIES['selic_meta_aa']})",
            }
        )

    except Exception as e:
        linhas.append(
            {
                "Indicador": "Selic Meta",
                "Data ref.": "-",
                "Nível atual": f"Erro: {e}",
                "Início do ano": "-",
                "Há 12 meses": "-",
                "Há 24 meses": "-",
                "Há 36 meses": "-",
                "Há 48 meses": "-",
                "Fonte": "BCB / SGS",
            }
        )

    # Garante ordem das colunas
    df_out = pd.DataFrame(linhas)
    df_out = df_out[
        [
            "Indicador",
            "Data ref.",
            "Nível atual",
            "Início do ano",
            "Há 12 meses",
            "Há 24 meses",
            "Há 36 meses",
            "Há 48 meses",
            "Fonte",
        ]
    ]
    return df_out


def montar_tabela_cdi() -> pd.DataFrame:
    """
    Tabela do CDI (over) diário com retornos acumulados:
    mês, ano, 12m e 24m.
    """
    linhas: List[Dict[str, str]] = []

    try:
        df = buscar_cdi_diario()
        if df.empty:
            raise ValueError("Sem dados do CDI.")

        df = df.sort_values("data").reset_index(drop=True)

        ult = df.iloc[-1]
        data_ult = ult["data"]
        taxa_ult = ult["valor"]  # % a.d.

        ano_ref = data_ult.year
        mes_ref = data_ult.month

        # ---------- CDI no mês ----------
        df_mes = df[
            (df["data"].dt.year == ano_ref) & (df["data"].dt.month == mes_ref)
        ]
        if not df_mes.empty:
            fator_mes = (1 + df_mes["valor"] / 100).prod()
            cdi_mes = (fator_mes - 1) * 100.0
        else:
            cdi_mes = float("nan")

        # ---------- CDI no ano ----------
        df_ano = df[df["data"].dt.year == ano_ref]
        if not df_ano.empty:
            fator_ano = (1 + df_ano["valor"] / 100).prod()
            cdi_ano = (fator_ano - 1) * 100.0
        else:
            cdi_ano = float("nan")

        # ---------- CDI em 12 meses ----------
        corte_12m = data_ult - relativedelta(years=1)
        df_12m = df[df["data"] > corte_12m]  # igual a cdi_accumulated_12m
        if not df_12m.empty:
            fator_12m = (1 + df_12m["valor"] / 100).prod()
            cdi_12m = (fator_12m - 1) * 100.0
        else:
            cdi_12m = float("nan")

        # ---------- CDI em 24 meses ----------
        corte_24m = data_ult - relativedelta(years=2)
        df_24m = df[df["data"] > corte_24m]
        if not df_24m.empty:
            fator_24m = (1 + df_24m["valor"] / 100).prod()
            cdi_24m = (fator_24m - 1) * 100.0
        else:
            cdi_24m = float("nan")

        linhas.append(
            {
                "Indicador": "CDI (over) diário",
                "Data ref.": data_ult.strftime("%d/%m/%Y"),
                "Nível diário": f"{taxa_ult:.4f}% a.d.",
                "CDI no mês": f"{cdi_mes:.2f}%" if pd.notna(cdi_mes) else "-",
                "CDI no ano": f"{cdi_ano:.2f}%" if pd.notna(cdi_ano) else "-",
                "CDI em 12 meses": f"{cdi_12m:.2f}%" if pd.notna(cdi_12m) else "-",
                "CDI em 24 meses": f"{cdi_24m:.2f}%" if pd.notna(cdi_24m) else "-",
                "Fonte": f"BCB / SGS ({SGS_SERIES['cdi_diario']})",
            }
        )

    except Exception as e:
        linhas.append(
            {
                "Indicador": "CDI (over) diário",
                "Data ref.": "-",
                "Nível diário": f"Erro: {e}",
                "CDI no mês": "-",
                "CDI no ano": "-",
                "CDI em 12 meses": "-",
                "CDI em 24 meses": "-",
                "Fonte": "BCB / SGS",
            }
        )

    return pd.DataFrame(linhas)


def montar_tabela_ptax() -> pd.DataFrame:
    """
    Monta a tabela de câmbio – Dólar PTAX (venda) para o bloco de curto prazo.

    - Usa buscar_ptax_venda() (que já está offline-first via CSV).
    - Mostra "Data ref." (última data usada).
    - Nível há 12m / 24m vêm só com valor, sem data entre parênteses.
    """
    linhas: List[Dict[str, str]] = []

    try:
        df = buscar_ptax_venda()
        r = resumo_cambio(df)

        if r["ultimo"] is not None:
            # Data de referência (última observação)
            ultima_data_str = r["ultima_data"].strftime("%d/%m/%Y")
            nivel_atual = f"R$ {r['ultimo']:.4f}"

            # Níveis de 12m e 24m: só valor
            if r["valor_12m"] is not None:
                nivel_12m = f"R$ {r['valor_12m']:.4f}"
            else:
                nivel_12m = "-"

            if r["valor_24m"] is not None:
                nivel_24m = f"R$ {r['valor_24m']:.4f}"
            else:
                nivel_24m = "-"

            # Variações
            var_mes = f"{r['var_mes']:+.2f}%" if r["var_mes"] is not None else "-"
            var_ano = f"{r['var_ano']:+.2f}%" if r["var_ano"] is not None else "-"
            var_12m = f"{r['var_12m']:+.2f}%" if r["var_12m"] is not None else "-"
            var_24m = f"{r['var_24m']:+.2f}%" if r["var_24m"] is not None else "-"
        else:
            ultima_data_str = "-"
            nivel_atual = "sem dados"
            nivel_12m = "-"
            nivel_24m = "-"
            var_mes = "-"
            var_ano = "-"
            var_12m = "-"
            var_24m = "-"

        linhas.append(
            {
                "Indicador": "Dólar PTAX - venda",
                "Data ref.": ultima_data_str,
                "Nível atual": nivel_atual,
                "Nível há 12m": nivel_12m,
                "Nível há 24m": nivel_24m,
                "Var. mês": var_mes,
                "Var. ano": var_ano,
                "Var. 12m": var_12m,
                "Var. 24m": var_24m,
                "Fonte": "BCB / SGS (10813)",
            }
        )

    except Exception as e:
        linhas.append(
            {
                "Indicador": "Dólar PTAX - venda",
                "Data ref.": "-",
                "Nível atual": f"Erro: {e}",
                "Nível há 12m": "-",
                "Nível há 24m": "-",
                "Var. mês": "-",
                "Var. ano": "-",
                "Var. 12m": "-",
                "Var. 24m": "-",
                "Fonte": "BCB / SGS (10813)",
            }
        )

    df = pd.DataFrame(linhas)
    ordem_colunas = [
        "Indicador",
        "Data ref.",
        "Nível atual",
        "Nível há 12m",
        "Nível há 24m",
        "Var. mês",
        "Var. ano",
        "Var. 12m",
        "Var. 24m",
        "Fonte",
    ]
    df = df[ordem_colunas]
    return df



def _format_br_number(valor: float | None, casas: int = 2) -> str:
    """
    Formata número em padrão brasileiro, ex: 155.381,00
    """
    if valor is None:
        return "-"
    s = f"{valor:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")

def obter_historico_ibovespa_inteligente() -> pd.DataFrame:
    """
    Para o SITE:

    - Usa SOMENTE o histórico local salvo em CSV.
    - Quem atualiza esse CSV é o script ibovespa_ipea.py,
      rodando 1x por dia (por exemplo, de madrugada).

    Assim, o app fica leve e não depende do humor do Ipeadata.
    """
    return carregar_historico_ibovespa()



def montar_tabela_ibovespa() -> pd.DataFrame:
    """
    Monta quadro do Ibovespa (fechamento) no padrão dos demais:
    1 linha com ano, mês, 12m e 24m.

    Estratégia:
    - Tenta atualizar o histórico local a partir do Ipeadata.
    - Se der erro (timeout, etc.), cai para a base local em CSV.
    - Só mostra mensagem de erro se não houver nem dado online nem base local.
    """
    linhas: List[Dict[str, str]] = []

    try:
        origem_dados = "online"

        try:
            # 1) Tenta atualizar histórico (API Ipeadata) sempre que o app roda
            #    (sem cache diário).
            df_hist = obter_historico_ibovespa_inteligente()

        except Exception as e_online:
            # 2) Se falhar (timeout, erro de rede, etc.), tenta usar apenas o CSV já salvo
            try:
                df_hist = carregar_historico_ibovespa()
                origem_dados = "offline"
            except Exception:
                # 3) Sem base local → propaga o erro original
                raise e_online

        if df_hist is None or df_hist.empty:
            raise ValueError("Histórico do Ibovespa vazio.")

        # Garante tipos e ordenação
        df = df_hist.copy()
        df["data"] = pd.to_datetime(df["data"])
        df = df.sort_values("data").set_index("data")
        close = df["valor"]

        ultimo = float(close.iloc[-1])
        data_ult = close.index[-1]

        # ---------- variação no ano ----------
        mask_ano = close.index.year == data_ult.year
        serie_ano = close[mask_ano]
        if not serie_ano.empty:
            base_ano = float(serie_ano.iloc[0])
            var_ano_val = (ultimo / base_ano - 1.0) * 100.0
        else:
            var_ano_val = None

        # ---------- variação no mês ----------
        mask_mes = (close.index.year == data_ult.year) & (
            close.index.month == data_ult.month
        )
        serie_mes = close[mask_mes]
        if not serie_mes.empty:
            base_mes = float(serie_mes.iloc[0])
            var_mes_val = (ultimo / base_mes - 1.0) * 100.0
        else:
            var_mes_val = None

        # ---------- 12m e 24m ----------
        def _pega_base_ate(data_limite):
            serie = close[close.index <= data_limite]
            if serie.empty:
                return None, None
            return float(serie.iloc[-1]), serie.index[-1]

        base_12m, data_12m = _pega_base_ate(data_ult - relativedelta(years=1))
        base_24m, data_24m = _pega_base_ate(data_ult - relativedelta(years=2))

        var_12m_val = (
            (ultimo / base_12m - 1.0) * 100.0 if base_12m is not None else None
        )
        var_24m_val = (
            (ultimo / base_24m - 1.0) * 100.0 if base_24m is not None else None
        )

        # ---------- formatações em string ----------
        data_str = data_ult.strftime("%d/%m/%Y")
        nivel_atual = f"{_format_br_number(ultimo, 2)} pts"

        if base_12m is not None and data_12m is not None:
            nivel_12m = f"{_format_br_number(base_12m, 2)} pts"
        else:
            nivel_12m = "-"

        if base_24m is not None and data_24m is not None:
            nivel_24m = f"{_format_br_number(base_24m, 2)} pts"
        else:
            nivel_24m = "-"

        var_ano = f"{var_ano_val:+.2f}%" if var_ano_val is not None else "-"
        var_mes = f"{var_mes_val:+.2f}%" if var_mes_val is not None else "-"
        var_12m = f"{var_12m_val:+.2f}%" if var_12m_val is not None else "-"
        var_24m = f"{var_24m_val:+.2f}%" if var_24m_val is not None else "-"

        fonte = "B3 via Yahoo Finance (^BVSP); reserva IpeaData"

        linhas.append(
            {
                "Indicador": "Ibovespa - fechamento",
                "Data ref.": data_str,
                "Nível atual": nivel_atual,
                "Nível há 12m": nivel_12m,
                "Nível há 24m": nivel_24m,
                "Var. mês": var_mes,
                "Var. ano": var_ano,
                "Var. 12m": var_12m,
                "Var. 24m": var_24m,
                "Fonte": fonte,
            }
        )

    except Exception:
        linhas.append(
            {
                "Indicador": "Ibovespa - fechamento",
                "Data ref.": "-",
                "Nível atual": "Indisponível (falha ao obter dados)",
                "Nível há 12m": "-",
                "Nível há 24m": "-",
                "Var. mês": "-",
                "Var. ano": "-",
                "Var. 12m": "-",
                "Var. 24m": "-",
                "Fonte": "B3 via Yahoo Finance (^BVSP); reserva IpeaData",
            }
        )

    # força a ordem das colunas na tabela
    df_saida = pd.DataFrame(linhas)
    ordem_colunas = [
        "Indicador",
        "Data ref.",
        "Nível atual",
        "Nível há 12m",
        "Nível há 24m",
        "Var. mês",
        "Var. ano",
        "Var. 12m",
        "Var. 24m",
        "Fonte",
    ]
    df_saida = df_saida[ordem_colunas]
    return df_saida


def montar_tabela_di_futuro() -> pd.DataFrame:
    """
    Curva de juros – DI Futuro (contrato DI1 na B3).

    Usa a API pública leve da B3:
        https://cotacao.b3.com.br/mds/api/v1/DerivativeQuotation/DI1

    Retorna uma tabela com os principais vencimentos e as taxas
    (sem a coluna de contratos em aberto).
    """
    linhas: List[Dict[str, str]] = []

    # Em produção, a curva vem exclusivamente do histórico aprovado pelo job.
    # Isso evita que a abertura do site dependa da disponibilidade da API B3.
    if not ALLOW_NETWORK:
        try:
            history = carregar_historico_di_futuro().copy()
            if history.empty:
                raise ValueError("Histórico DI vazio.")
            history["data"] = pd.to_datetime(history["data"], errors="coerce")
            history["vencimento"] = pd.to_datetime(history["vencimento"], errors="coerce")
            history["taxa"] = pd.to_numeric(history["taxa"], errors="coerce")
            history = history.dropna(subset=["data", "ticker", "taxa"])
            available_dates = sorted(history["data"].dropna().unique())
            if not available_dates:
                raise ValueError("Histórico DI sem datas válidas.")

            latest_date = available_dates[-1]
            current = history[history["data"] == latest_date].copy()
            previous = pd.DataFrame(columns=["ticker", "taxa_anterior"])
            if len(available_dates) > 1:
                previous = history[history["data"] == available_dates[-2]][["ticker", "taxa"]].rename(
                    columns={"taxa": "taxa_anterior"}
                )
            current = current.merge(previous, on="ticker", how="left")
            current["variacao_bps"] = (current["taxa"] - current["taxa_anterior"]) * 100
            current = current.sort_values("vencimento", na_position="last")

            for _, row in current.iterrows():
                maturity = row.get("vencimento")
                previous_rate = row.get("taxa_anterior")
                variation = row.get("variacao_bps")
                linhas.append(
                    {
                        "Contrato": str(row.get("ticker") or "—"),
                        "Vencimento": maturity.strftime("%d/%m/%Y") if pd.notna(maturity) else "—",
                        "Taxa (%)": f"{float(row['taxa']):.3f}%",
                        "Taxa dia ant. (%)": (
                            f"{float(previous_rate):.3f}%" if pd.notna(previous_rate) else "—"
                        ),
                        "Variação (bps)": f"{float(variation):+.1f}" if pd.notna(variation) else "—",
                    }
                )
            return pd.DataFrame(linhas)
        except Exception:
            return pd.DataFrame(
                [
                    {
                        "Contrato": "DI1 — curva",
                        "Vencimento": "—",
                        "Taxa (%)": "—",
                        "Taxa dia ant. (%)": "—",
                        "Variação (bps)": "—",
                    }
                ]
            )

    try:
        url = "https://cotacao.b3.com.br/mds/api/v1/DerivativeQuotation/DI1"
        resp = _get_with_retry(url, timeout=30)
        data = resp.json()

        scty_list = data.get("Scty", [])

        if not scty_list:
            raise ValueError("Resposta da B3 sem lista 'Scty'.")

        # -------------------------------------------------------------
        # Montagem das linhas com os principais campos da B3
        # -------------------------------------------------------------
        for item in scty_list:
            # Exemplo de símbolo: DI1Z25, DI1F26 etc.
            symb = (item.get("symb") or "").strip()
            if not symb.startswith("DI1"):
                continue

            asset = item.get("asset") or {}
            asst_summary = asset.get("AsstSummry") or {}
            scty_qtn = item.get("SctyQtn") or {}

            # Vencimento
            mtrty_str = asst_summary.get("mtrtyCode")
            try:
                if mtrty_str:
                    mtrty_dt = datetime.strptime(mtrty_str, "%Y-%m-%d").date()
                    vencimento_fmt = mtrty_dt.strftime("%d/%m/%Y")
                else:
                    vencimento_fmt = "-"
            except Exception:
                vencimento_fmt = "-"

            # Taxas e variação
            taxa_atual = scty_qtn.get("curPrc")
            taxa_ant = scty_qtn.get("prvsDayAdjstmntPric")
            variacao_bps = scty_qtn.get("prcFlcn")

            # Se a B3 não enviar a variação, tenta calcular manualmente
            if variacao_bps is None and taxa_atual is not None and taxa_ant is not None:
                try:
                    variacao_bps = (float(taxa_atual) - float(taxa_ant)) * 100.0
                except Exception:
                    variacao_bps = None

            def fmt_taxa(x) -> str:
                if x is None:
                    return "-"
                try:
                    return f"{float(x):.4f}%"
                except Exception:
                    return "-"

            def fmt_bps(x) -> str:
                if x is None:
                    return "-"
                try:
                    return f"{float(x):+.1f}"
                except Exception:
                    return "-"

            linhas.append(
                {
                    "Contrato": symb,
                    "Vencimento": vencimento_fmt,
                    "Taxa (%)": fmt_taxa(taxa_atual),
                    "Taxa dia ant. (%)": fmt_taxa(taxa_ant),
                    "Variação (bps)": fmt_bps(variacao_bps),
                }
            )

        if not linhas:
            raise ValueError("Nenhum contrato DI1 encontrado na resposta da B3.")

        df = pd.DataFrame(linhas)

        # -------------------------------------------------------------
        # Ordena por vencimento (convertendo a string de volta para data)
        # -------------------------------------------------------------
        def parse_venc(x: str):
            try:
                return datetime.strptime(x, "%d/%m/%Y").date()
            except Exception:
                # empurra valores inválidos para o fim
                return datetime.max.date()

        df = df.sort_values(by="Vencimento", key=lambda s: s.apply(parse_venc)).reset_index(
            drop=True
        )

        return df

    except Exception as e:
        # Fallback amigável se der erro na API da B3
        print(f"Erro ao montar curva DI Futuro (B3): {e}")
        linhas.append(
            {
                "Contrato": "DI1 – curva",
                "Vencimento": "-",
                "Taxa (%)": "-",
                "Taxa dia ant. (%)": "-",
                "Variação (bps)": "-",
            }
        )
        return pd.DataFrame(linhas)


def montar_tabela_atividade_economica() -> pd.DataFrame:
    linhas: List[Dict[str, str]] = []

    def _fmt_pts(x, signed=False):
        if x is None:
            return "•"
        try:
            v = float(x)
        except Exception:
            return "•"
        s = f"{v:+.1f}" if signed else f"{v:.1f}"
        return f"{s.replace('.', ',')} pts"

    # FGV IBRE – Antecedentes (índices de confiança)
    fgv_map = [
        ("ICC",  "Confiança do Consumidor (ICC)"),
        ("ICI",  "Confiança da Indústria (ICI)"),
        ("ICS",  "Confiança de Serviços (ICS)"),
        ("ICOM", "Confiança do Comércio (ICOM)"),
        ("ICST", "Confiança da Construção (ICST)"),
        ("ICE",  "Confiança Empresarial (ICE)"),
    ]

    for sigla, nome in fgv_map:
        r = resumo_fgv_indice(sigla)

        # se não tiver dado, não adiciona linha
        if r.get("referencia", "-") == "-" or r.get("nivel", None) is None:
            continue

        linhas.append(
            {
                "Indicador": f"{nome} – nível",
                "Classificação": "🟢 Antecedente",
                "Mês ref.": r["referencia"],
                "Var. mensal": _fmt_pts(r.get("delta_pts"), signed=True),
                "Acum. no ano": "•",
                "Acum. 12 meses": _fmt_pts(r["nivel"]),
                "Fonte": f"FGV / {sigla} (Portal IBRE – FGV)",
            }
        )

    # Varejo (PMC) – COINCIDENTE
    try:
        r_pmc = resumo_pmc_oficial()
        if r_pmc["referencia"] != "-":
            linhas.append(
                {
                    "Indicador": "Varejo (PMC) – volume",
                    "Classificação": "🟡 Coincidente",
                    "Mês ref.": r_pmc["referencia"],
                    "Var. mensal": (
                        f"{r_pmc['var_mensal']:.1f}%"
                        if pd.notna(r_pmc["var_mensal"])
                        else "-"
                    ),
                    "Acum. no ano": (
                        f"{r_pmc['acum_ano']:.1f}%"
                        if pd.notna(r_pmc["acum_ano"])
                        else "-"
                    ),
                    "Acum. 12 meses": (
                        f"{r_pmc['acum_12m']:.1f}%"
                        if pd.notna(r_pmc["acum_12m"])
                        else "-"
                    ),
                    "Fonte": "IBGE / PMC (SIDRA – Tabela 8880)",
                }
            )
        else:
            linhas.append(
                {
                    "Indicador": "Varejo (PMC) – volume",
                    "Classificação": "🟡 Coincidente",
                    "Mês ref.": "-",
                    "Var. mensal": "sem dados",
                    "Acum. no ano": "-",
                    "Acum. 12 meses": "-",
                    "Fonte": "IBGE / PMC (SIDRA – Tabela 8880)",
                }
            )
    except Exception as e:
        linhas.append(
            {
                "Indicador": "Varejo (PMC) – volume",
                "Classificação": "🟡 Coincidente",
                "Mês ref.": "-",
                "Var. mensal": f"Erro: {e}",
                "Acum. no ano": "-",
                "Acum. 12 meses": "-",
                "Fonte": "IBGE / PMC (SIDRA – Tabela 8880)",    
            }
        )

    # Serviços (PMS) – COINCIDENTE
    try:
        r_pms = resumo_pms_oficial()
        if r_pms["referencia"] != "-":
            linhas.append(
                {
                    "Indicador": "Serviços (PMS) – volume",
                    "Classificação": "🟡 Coincidente",
                    "Mês ref.": r_pms["referencia"],
                    "Var. mensal": (
                        f"{r_pms['var_mensal']:.1f}%"
                        if pd.notna(r_pms["var_mensal"])
                        else "-"
                    ),
                    "Acum. no ano": (
                        f"{r_pms['acum_ano']:.1f}%"
                        if pd.notna(r_pms["acum_ano"])
                        else "-"
                    ),
                    "Acum. 12 meses": (
                        f"{r_pms['acum_12m']:.1f}%"
                        if pd.notna(r_pms["acum_12m"])
                        else "-"
                    ),
                    "Fonte": "IBGE / PMS (SIDRA – Tabela 5906)",
                }
            )
        else:
            linhas.append(
                {
                    "Indicador": "Serviços (PMS) – volume",
                    "Classificação": "🟡 Coincidente",
                    "Mês ref.": "-",
                    "Var. mensal": "sem dados",
                    "Acum. no ano": "-",
                    "Acum. 12 meses": "-",
                    "Fonte": "IBGE / PMS (SIDRA – Tabela 5906)",
                }
            )
    except Exception as e:
        linhas.append(
            {
                "Indicador": "Serviços (PMS) – volume",
                "Classificação": "🟡 Coincidente",
                "Mês ref.": "-",
                "Var. mensal": f"Erro: {e}",
                "Acum. no ano": "-",
                "Acum. 12 meses": "-",
                "Fonte": "IBGE / PMS (SIDRA – Tabela 5906)",
            }
        )

    # Indústria (PIM-PF) – COINCIDENTE
    try:
        r_pim = resumo_pim_oficial()
        if r_pim["referencia"] != "-":
            linhas.append(
                {
                    "Indicador": "Indústria (PIM-PF) – produção física",
                    "Classificação": "🟡 Coincidente",
                    "Mês ref.": r_pim["referencia"],
                    "Var. mensal": (
                        f"{r_pim['var_mensal']:.1f}%"
                        if pd.notna(r_pim["var_mensal"])
                        else "-"
                    ),
                    "Acum. no ano": (
                        f"{r_pim['acum_ano']:.1f}%"
                        if pd.notna(r_pim["acum_ano"])
                        else "-"
                    ),
                    "Acum. 12 meses": (
                        f"{r_pim['acum_12m']:.1f}%"
                        if pd.notna(r_pim["acum_12m"])
                        else "-"
                    ),
                    "Fonte": "IBGE / PIM-PF (SIDRA – Tabela 8888)",
                }
            )
        else:
            linhas.append(
                {
                    "Indicador": "Indústria (PIM-PF) – produção física",
                    "Classificação": "🟡 Coincidente",
                    "Mês ref.": "-",
                    "Var. mensal": "sem dados",
                    "Acum. no ano": "-",
                    "Acum. 12 meses": "-",
                    "Fonte": "IBGE / PIM-PF (SIDRA – Tabela 8888)",
                }
            )
    except Exception as e:
        linhas.append(
            {
                "Indicador": "Indústria (PIM-PF) – produção física",
                "Classificação": "🟡 Coincidente",
                "Mês ref.": "-",
                "Var. mensal": f"Erro: {e}",
                "Acum. no ano": "-",
                "Acum. 12 meses": "-",
                "Fonte": "IBGE / PIM-PF (SIDRA – Tabela 8888)",
            }
        )

# NUCI (Capacidade Instalada) – COINCIDENTE
    try:
        df_nuci = carregar_nuci_csv()  # já existe no seu arquivo
        if df_nuci is not None and not df_nuci.empty:
            df_nuci = df_nuci.sort_values("data")
            v_last = float(df_nuci["valor"].iloc[-1])
            ref = df_nuci["data"].iloc[-1].strftime("%m/%Y")

            # variação m/m em p.p.
            if len(df_nuci) >= 2:
                v_prev = float(df_nuci["valor"].iloc[-2])
                delta_pp = v_last - v_prev
                delta_txt = f"{delta_pp:+.1f} p.p."
            else:
                delta_txt = "•"

            linhas.append({
                "Indicador": "NUCI – utilização da capacidade",
                "Classificação": "🟡 Coincidente",
                "Mês ref.": ref,
                "Var. mensal": delta_txt,     # não é %, é p.p.
                "Acum. no ano": "•",
                "Acum. 12 meses": f"{v_last:.1f}%",
                "Fonte": "FGV IBRE – Sondagem da Indústria",
            })
    except Exception as e:
        linhas.append({
            "Indicador": "NUCI – utilização da capacidade",
            "Classificação": "🟡 Coincidente",
            "Mês ref.": "-",
            "Var. mensal": f"Erro: {e}",
            "Acum. no ano": "-",
            "Acum. 12 meses": "-",
            "Fonte": "FGV IBRE – Sondagem da Indústria",
        })



    # -------------------------------------------------------------------------
    # IBC-Br – COINCIDENTE
    # (1) tenta CSV offline-first em data/atividade/ibcbr.csv
    # (2) se não existir, você pode decidir cair pra SGS ou deixar vazio
    # -------------------------------------------------------------------------
    def _carregar_ibcbr_offline() -> pd.DataFrame:
        if not IBC_BR_CSV.exists() or IBC_BR_CSV.stat().st_size == 0:
            return pd.DataFrame(columns=["data", "valor"])
        df = pd.read_csv(IBC_BR_CSV)
        if "data" not in df.columns or "valor" not in df.columns:
            return pd.DataFrame(columns=["data", "valor"])
        df["data"] = pd.to_datetime(df["data"], errors="coerce")
        df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
        df = df.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
        return df


    try:
        df_ibc = _carregar_ibcbr_offline()
        if len(df_ibc) >= 13:
            last = df_ibc.iloc[-1]
            prev = df_ibc.iloc[-2]

            # m/m (%)
            var_mensal = (float(last["valor"]) / float(prev["valor"]) - 1) * 100.0

            # YTD (%): último / primeiro do ano - 1
            ano = pd.to_datetime(last["data"]).year
            first_year = df_ibc[df_ibc["data"].dt.year == ano].iloc[0]
            acum_ano = (float(last["valor"]) / float(first_year["valor"]) - 1) * 100.0

            # 12m (%): último / 12m atrás - 1
            v_12m = float(df_ibc.iloc[-13]["valor"])
            acum_12m = (float(last["valor"]) / v_12m - 1) * 100.0

            linhas.append(
                {
                    "Indicador": "IBC-Br (BCB) – índice",
                    "Mês ref": _formata_mes(pd.to_datetime(last["data"])),
                    "Nível": round(float(last["valor"]), 2),
                    "Var. mensal": round(var_mensal, 2),
                    "Acum. ano": round(acum_ano, 2),
                    "Acum. 12m": round(acum_12m, 2),
                    "Classificação": "🟡 Coincidente",
                    "Fonte": "BCB (CSV offline)",
                }
            )
    except Exception:
        pass


    return pd.DataFrame(linhas)



@lru_cache(maxsize=1)
def carregar_risco_brasil_embi() -> Tuple[Optional[float], Optional[float], Optional[str], Optional[float]]:
    """
    Agora NÃO usa mais o EMBI do Ipeadata.

    Lê o CSV 'data/curto_prazo/risco_brasil_spread_10y.csv',
    gerado por risco_brasil_spread_10y.atualizar_spread_10y().

    Retorna:
    - risco_nivel: último valor do spread (pontos-base)
    - risco_delta_aa: diferença vs ~12 meses atrás (pontos-base), se houver base
    - referencia: string "MM/AAAA" da última data disponível
    - risco_media_12m: média dos últimos 12 meses (pontos-base), se houver base
    """
    base_dir = Path(__file__).resolve().parent
    csv_path = base_dir / "data" / "curto_prazo" / "risco_brasil_spread_10y.csv"

    if not csv_path.exists():
        print(f"[spread 10y] CSV não encontrado: {csv_path}")
        return None, None, None, None

    try:
        df = pd.read_csv(csv_path)
    except Exception as exc:  # noqa: BLE001
        print(f"[spread 10y] Erro ao ler CSV: {exc}")
        return None, None, None, None

    if "data" not in df.columns or "spread_pb" not in df.columns:
        print(f"[spread 10y] Colunas 'data' e 'spread_pb' não encontradas em {csv_path}")
        return None, None, None, None

    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df["spread_pb"] = pd.to_numeric(df["spread_pb"], errors="coerce")

    df = (
        df.dropna(subset=["data", "spread_pb"])
        .sort_values("data")
        .reset_index(drop=True)
    )

    if df.empty:
        return None, None, None, None

    # Último ponto
    ultimo = df.iloc[-1]
    data_ult = ultimo["data"]
    if (pd.Timestamp.now().normalize() - pd.Timestamp(data_ult).normalize()).days > 10:
        return None, None, None, None
    risco_nivel = float(ultimo["spread_pb"])
    referencia = data_ult.strftime("%m/%Y")

    # Ponto ~12 meses atrás (janela ±7 dias) — se ainda não tiver 12m de dados, fica None
    alvo_aa = data_ult - _td(days=365)
    janela = df[
        (df["data"] >= alvo_aa - _td(days=7))
        & (df["data"] <= alvo_aa + _td(days=7))
    ]

    risco_delta_aa: Optional[float] = None
    if not janela.empty:
        valor_aa = float(janela.iloc[-1]["spread_pb"])
        risco_delta_aa = risco_nivel - valor_aa

    # Média 12m
    risco_media_12m: Optional[float] = None
    ult_12m = df[df["data"] >= (data_ult - _td(days=365))]
    if not ult_12m.empty:
        risco_media_12m = float(ult_12m["spread_pb"].mean())

    return risco_nivel, risco_delta_aa, referencia, risco_media_12m

def selecionar_contrato_di_5_anos(
    df_hist_di: Optional[pd.DataFrame],
    horizonte_anos: float = 5.0,
) -> Optional[Dict[str, object]]:
    """
    A partir do histórico de DI futuro (di1_historico.csv),
    escolhe o contrato cujo vencimento está mais próximo de `horizonte_anos`
    anos à frente da última data disponível.

    Retorna um dicionário com:
      - ticker
      - data_ref (último pregão)
      - vencimento
      - taxa_atual
      - taxa_d_1
      - taxa_inicio_ano
      - df_ticker (histórico só desse contrato, ordenado por data)
    """
    if df_hist_di is None or df_hist_di.empty:
        return None

    df = df_hist_di.copy()

    try:
        df["data"] = pd.to_datetime(df["data"], errors="coerce")
    except Exception:
        return None

    if "vencimento" not in df.columns:
        return None

    try:
        df["vencimento"] = pd.to_datetime(df["vencimento"], errors="coerce")
    except Exception:
        return None

    df = df.dropna(subset=["data", "vencimento", "taxa", "ticker"])
    if df.empty:
        return None

    # última data do histórico
    data_ref = df["data"].max().normalize()

    df_ref = df[df["data"] == data_ref].copy()
    if df_ref.empty:
        return None

    # anos até o vencimento
    dias_ate_venc = (df_ref["vencimento"] - data_ref).dt.days
    df_ref["anos_ate_venc"] = dias_ate_venc / 365.25
    df_ref = df_ref[df_ref["anos_ate_venc"] > 0]
    if df_ref.empty:
        return None

    # escolhe o contrato cujo prazo está mais perto de 5 anos
    idx_sel = (df_ref["anos_ate_venc"] - horizonte_anos).abs().idxmin()
    linha_sel = df_ref.loc[idx_sel]

    ticker = str(linha_sel["ticker"])

    # histórico apenas desse ticker
    df_ticker = df[df["ticker"] == ticker].copy()
    df_ticker = df_ticker.sort_values("data")
    df_ticker = df_ticker.dropna(subset=["taxa"])
    if df_ticker.empty:
        return None

    linha_ult = df_ticker.iloc[-1]
    taxa_atual = float(linha_ult["taxa"])
    data_ult = linha_ult["data"]

    # D-1 (mesmo contrato, pregão anterior)
    taxa_d_1 = None
    if len(df_ticker) >= 2:
        taxa_d_1 = float(df_ticker.iloc[-2]["taxa"])

    # taxa no início do ano
    ano_ref = data_ult.year
    primeiro_dia_ano = datetime(ano_ref, 1, 1)
    df_ano = df_ticker[df_ticker["data"] >= primeiro_dia_ano]
    taxa_inicio_ano = float(df_ano.iloc[0]["taxa"]) if not df_ano.empty else None

    return {
        "ticker": ticker,
        "data_ref": data_ult.date() if hasattr(data_ult, "date") else data_ult,
        "vencimento": (
            linha_sel["vencimento"].date()
            if not pd.isna(linha_sel["vencimento"])
            else None
        ),
        "taxa_atual": taxa_atual,
        "taxa_d_1": taxa_d_1,
        "taxa_inicio_ano": taxa_inicio_ano,
        "df_ticker": df_ticker,
    }


@lru_cache(maxsize=1)
def obter_referencia_di_futuro() -> Optional[str]:
    """
    Data de referência do DI Futuro ~5 anos:
    último pregão do contrato escolhido em selecionar_contrato_di_5_anos.
    """
    try:
        df_di = carregar_historico_di_futuro()
    except Exception:
        return None

    selecao = selecionar_contrato_di_5_anos(df_di)
    if not selecao:
        return None

    data_ref = selecao["data_ref"]
    try:
        return data_ref.strftime("%d/%m/%Y")
    except Exception:
        return None

    
@lru_cache(maxsize=1)
def obter_referencia_ptax() -> Optional[str]:
    """Data de referência da PTAX (último dado), em dd/mm/aaaa."""
    try:
        df_fx = buscar_ptax_venda()
    except Exception:
        return None

    if df_fx is None or df_fx.empty:
        return None

    data_ult = df_fx["data"].max()
    if hasattr(data_ult, "date"):
        data_ult = data_ult.date()

    try:
        return data_ult.strftime("%d/%m/%Y")
    except Exception:
        return None


@lru_cache(maxsize=1)
def obter_referencia_ibovespa() -> Optional[str]:
    """Data de referência do Ibovespa (último fechamento), em dd/mm/aaaa."""
    try:
        df_hist = obter_historico_ibovespa_inteligente()
    except Exception:
        try:
            df_hist = carregar_historico_ibovespa()
        except Exception:
            return None

    if df_hist is None or df_hist.empty:
        return None

    data_ult = df_hist["data"].max()
    if hasattr(data_ult, "date"):
        data_ult = data_ult.date()

    try:
        return data_ult.strftime("%d/%m/%Y")
    except Exception:
        return None



# =============================================================================
# BRASIL — seções enxutas (rodada 2): veredito com números + tabela densa
# =============================================================================


def _term_table(headers: list[str], rows: list[str]) -> None:
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    st.markdown(
        '<div class="term-table-wrap"><table class="term-table"><thead><tr>'
        + head + "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>",
        unsafe_allow_html=True,
    )


def _verdict_line(text: str) -> None:
    st.markdown(f'<div class="term-statusline"><strong>{html.escape(text)}</strong></div>',
                unsafe_allow_html=True)


def _absence_note(text: str) -> None:
    st.markdown(f'<div class="term-note warn">{html.escape(text)}</div>', unsafe_allow_html=True)


def _focus_value(indicator: str, year: int, detail: str | None = None, top5: bool = False):
    """Mediana Focus mais recente (expectativa); ausência = None."""
    try:
        raw = _carregar_focus_top5_raw() if top5 else _carregar_focus_raw()
        if raw is None or raw.empty:
            return None
        return focus_summary(raw, indicator, year, detail).get("valor")
    except Exception:
        return None


def _fresh_or_dash(reference, cadence: str) -> bool:
    state, _ = _freshness_state(reference, cadence)
    return state not in {"defasado", "indisponivel"}


def render_bloco_termometro_macro_br() -> None:
    """Termômetro denso: só o que NÃO está no ticker/KPI da home."""
    ipca = {}
    try:
        ipca = resumo_ipca_com_focus_mensal()
    except Exception:
        ipca = {}
    caged = resumo_caged_saldo_novo()
    pnad = _resumo_pnad_desemprego_gestor_like()
    divida = _resumo_divida_bruta_gestor_like()
    primario = _resumo_primario_12m_gestor_like()
    balanca = resumo_balanca_comercial_mensal()
    approved = term.approved_sources(_current_trust_report())
    curve = term.curve_data(BASE_DIR) if term.SRC_CURVAS in approved else None
    vertex_5 = next((v for v in (curve or {}).get("vertices", []) if v["years"] == 5), None)

    def cell(value, decimals=2, suffix="", signed=False):
        return f"<td class='num'>{term.fmt_br(value, decimals, suffix, signed=signed)}</td>"

    def row(label, value_html, detail, reference, source):
        return (f"<tr><td><strong>{html.escape(label)}</strong></td>{value_html}"
                f"<td>{html.escape(detail)}</td><td class='num'>{html.escape(str(reference or '—'))}</td>"
                f"<td>{html.escape(source)}</td></tr>")

    rows = []
    ipca_ok = _fresh_or_dash(ipca.get("referencia"), "mensal")
    rows.append(row(
        "IPCA do mês vs Focus",
        cell(ipca.get("mensal") if ipca_ok else None, 2, "%"),
        (f"Focus {term.fmt_br(ipca.get('focus_mensal'), 2, '%')} · surpresa "
         f"{term.fmt_br(ipca.get('surpresa_mensal'), 2, ' p.p.', signed=True)}") if ipca_ok else "fora da cadência",
        ipca.get("referencia"), "IBGE · Focus BCB"))
    caged_ok = _fresh_or_dash(caged.get("referencia"), "mensal_lenta")
    rows.append(row(
        "Caged — saldo formal",
        f"<td class='num'>{term.fmt_br((caged.get('saldo_atual') or 0) / 1000, 0, ' mil') if caged_ok and caged.get('saldo_atual') is not None else '—'}</td>",
        (f"média do mês (5 anos) {term.fmt_br((caged.get('media_mes_5anos') or 0) / 1000, 0, ' mil')}"
         if caged_ok and caged.get("media_mes_5anos") is not None else "fora da cadência"),
        caged.get("referencia"), "Novo Caged"))
    pnad_ok = _fresh_or_dash(pnad.get("referencia"), "mensal_lenta")
    rows.append(row(
        "PNAD — desemprego",
        cell(pnad.get("nivel") if pnad_ok else None, 1, "%"),
        (f"{term.fmt_br(pnad.get('d3_pp'), 1, ' p.p. em 3m', signed=True)} · "
         f"{term.fmt_br(pnad.get('d12_pp'), 1, ' p.p. em 12m', signed=True)}") if pnad_ok else "fora da cadência",
        pnad.get("referencia"), "IBGE PNAD"))
    divida_ok = _fresh_or_dash(divida.get("referencia"), "mensal")
    rows.append(row(
        "Dívida bruta",
        cell(divida.get("nivel") if divida_ok else None, 1, "% do PIB"),
        f"{term.fmt_br(divida.get('d12_pp'), 1, ' p.p. em 12m', signed=True)}" if divida_ok else "fora da cadência",
        divida.get("referencia"), "BCB"))
    primario_ok = _fresh_or_dash(primario.get("referencia"), "mensal")
    rows.append(row(
        "Primário 12m (gov. central)",
        f"<td class='num'>R$ {term.fmt_br(primario.get('nivel_12m'), 1, ' bi') if primario_ok else '—'}</td>",
        f"{term.fmt_br(primario.get('d12'), 1, ' bi vs 12m atrás', signed=True)}" if primario_ok else "fora da cadência",
        primario.get("referencia"), "BCB"))
    balanca_ok = _fresh_or_dash(balanca.get("referencia"), "mensal")
    rows.append(row(
        "Balança comercial",
        f"<td class='num'>US$ {term.fmt_br(balanca.get('saldo_mes_bi'), 1, ' bi') if balanca_ok else '—'}</td>",
        (f"acum. ano US$ {term.fmt_br(balanca.get('acum_ano_bi'), 1, ' bi')} · "
         f"{term.fmt_br(balanca.get('acum_ano_var_pct'), 1, '% a/a', signed=True)}") if balanca_ok else "fora da cadência",
        balanca.get("referencia"), "BCB"))
    rows.append(row(
        "Prefixada ANBIMA 5a",
        cell(vertex_5["rate"] if vertex_5 else None, 2, "%"),
        (f"breakeven Fisher {term.fmt_br(vertex_5.get('breakeven'), 2, '%')} · real "
         f"{term.fmt_br(vertex_5.get('real'), 2, '%')}") if vertex_5 else "curva fora da leitura aprovada",
        curve["date"].strftime("%d/%m/%Y") if curve else None, "ANBIMA"))
    _term_table(["Indicador", "Valor", "Comparação", "Ref.", "Fonte"], rows)


def _configurar_grafico_ion(chart):
    """Tema Altair único da unificação: mesma família, escala e cores do CSS.

    Usado com theme=None em todos os gráficos (fundo transparente sobre o
    painel; nenhum gráfico branco no meio da página escura).
    """
    return (
        chart.properties(background="transparent")
        .configure_view(stroke=None, fill="transparent")
        .configure_title(
            anchor="start", color="#d7dee8",
            font="Segoe UI, system-ui, sans-serif",
            fontSize=13, fontWeight=600, offset=8,
        )
        .configure_axis(
            domainColor="#1e2936", gridColor="#1e2936", gridOpacity=0.45,
            labelColor="#8b98a9", labelFont="Segoe UI, system-ui, sans-serif",
            labelFontSize=11, tickColor="#1e2936",
            titleColor="#8b98a9", titleFont="Segoe UI, system-ui, sans-serif",
            titleFontSize=11, titleFontWeight=400, titlePadding=8,
        )
        .configure_legend(
            labelColor="#8b98a9", labelFont="Segoe UI, system-ui, sans-serif",
            labelFontSize=11, padding=0,
        )
    )

def _valor_linha(linha: Optional[pd.Series], coluna: str) -> Optional[float]:
    if linha is None or coluna not in linha.index:
        return None
    try:
        valor = float(linha[coluna])
        return None if pd.isna(valor) else valor
    except Exception:
        return None


def _data_referencia_linha(
    linha: Optional[pd.Series],
    coluna_data_ref: Optional[str] = None,
) -> Optional[pd.Timestamp]:
    if linha is None:
        return None
    candidatas = [coluna_data_ref, "data"] if coluna_data_ref else ["data"]
    for coluna in candidatas:
        if not coluna or coluna not in linha.index:
            continue
        try:
            data_ref = pd.to_datetime(linha[coluna], errors="coerce")
            if not pd.isna(data_ref):
                return pd.Timestamp(data_ref)
        except Exception:
            continue
    return None


def _badge_linha(
    linha: Optional[pd.Series],
    coluna_data_ref: Optional[str] = None,
) -> str:
    data_ref = _data_referencia_linha(linha, coluna_data_ref)
    return data_ref.strftime("%d/%m/%Y") if data_ref is not None else "SEM DATA"






def render_bloco1_observatorio_mercado(df_focus, df_focus_top5, df_selic, df_cdi, df_ptax, df_ibov_curto):
    """Mercados e curva: termômetro + inclinação/forwards + Focus × curva.

    A curva completa (gráfico + vértices) vive na home; aqui só o que é
    novo — sem duplicar gráfico/tabela.
    """
    del df_focus, df_focus_top5, df_selic, df_ptax, df_ibov_curto
    render_section_intro("BRASIL · MERCADOS E CURVA", "Termômetro Macro — Brasil",
                         "IPCA vs Focus, trabalho, fiscal, balança e pré-5a · grade completa de indicadores na aba Hoje")
    render_bloco_termometro_macro_br()

    approved = term.approved_sources(_current_trust_report())
    curve = term.curve_data(BASE_DIR) if term.SRC_CURVAS in approved else None
    render_section_intro("JUROS", "Inclinação e forwards da curva ANBIMA",
                         "curva completa na aba Hoje · forward contém prêmio de prazo, não é expectativa pura")
    if not curve:
        _absence_note("Curva ANBIMA fora da leitura aprovada nesta auditoria; inclinação/forwards omitidos, sem número inventado.")
    else:
        from paineis_rodada2 import forward_rate, slope_bp
        vertices = {v["years"]: v for v in curve["vertices"]}
        rows = []
        for label, short, long in [("Inclinação 1a–5a (prefixada)", 1, 5),
                                   ("Inclinação 2a–10a (prefixada)", 2, 10),
                                   ("Inclinação 1a–5a (real IPCA+)", 1, 5)]:
            key = "real" if "real" in label else "rate"
            value = slope_bp(vertices[long][key], vertices[short][key]) \
                if short in vertices and long in vertices else None
            rows.append(f"<tr><td><strong>{label}</strong></td>"
                        f"<td class='num'>{term.fmt_br(value, 0, ' bp', signed=True)}</td>"
                        f"<td>{term.fmt_br(vertices[short][key], 2, '%')} → {term.fmt_br(vertices[long][key], 2, '%')}</td></tr>"
                        if value is not None else
                        f"<tr><td><strong>{label}</strong></td><td class='num'>—</td><td>vértice ausente</td></tr>")
        for short, long in [(1, 2), (2, 3), (3, 5), (5, 10)]:
            if short not in vertices or long not in vertices:
                continue
            fwd_pref = forward_rate(vertices[short]["rate"], short, vertices[long]["rate"], long)
            fwd_real = forward_rate(vertices[short]["real"], short, vertices[long]["real"], long) \
                if vertices[short]["real"] is not None and vertices[long]["real"] is not None else None
            from paineis_rodada2 import fisher_breakeven
            fwd_be = fisher_breakeven(fwd_pref, fwd_real)
            rows.append(
                f"<tr><td><strong>Forward {short}a→{long}a</strong></td>"
                f"<td class='num'>{term.fmt_br(fwd_pref, 2, '%')}</td>"
                f"<td>real {term.fmt_br(fwd_real, 2, '%')} · breakeven forward {term.fmt_br(fwd_be, 2, '%')}</td></tr>")
        _term_table(["Medida", "Valor", "Detalhe"], rows)
        st.caption(f"Fonte: ANBIMA, curva de {curve['date']:%d/%m/%Y}. Breakeven por Fisher "
                   "(1+pré)/(1+real)−1; vértices <1a omitidos do breakeven (real curto anômalo).")

        # Focus x curva + juro real
        render_section_intro("EXPECTATIVA × MERCADO", "Focus × curva e juro real",
                             "Focus é expectativa (BCB); curva é preço observado com prêmio")
        if term.SRC_FOCUS not in approved:
            _absence_note("Focus fora da leitura aprovada; comparação omitida.")
        else:
            year = pd.Timestamp.now().year
            fwd_1_2 = forward_rate(vertices[1]["rate"], 1, vertices[2]["rate"], 2) \
                if 1 in vertices and 2 in vertices else None
            selic_focus_next = _focus_value("Selic", year + 1)
            ipca_focus_next = _focus_value("IPCA", year + 1)
            ipca_focus_avg = [v for v in (_focus_value("IPCA", y) for y in range(year + 1, year + 5)) if v is not None]
            ipca_focus_avg = sum(ipca_focus_avg) / len(ipca_focus_avg) if len(ipca_focus_avg) == 4 else None
            be_2 = vertices[2].get("breakeven") if 2 in vertices else None
            be_5 = vertices[5].get("breakeven") if 5 in vertices else None

            def comp_row(label, market, focus, focus_label):
                diff = market - focus if market is not None and focus is not None else None
                return (f"<tr><td><strong>{html.escape(label)}</strong></td>"
                        f"<td class='num'>{term.fmt_br(market, 2, '%')}</td>"
                        f"<td class='num'>{term.fmt_br(focus, 2, '%')}</td>"
                        f"<td class='num'>{term.fmt_br(diff, 2, ' p.p.', signed=True)}</td>"
                        f"<td>{html.escape(focus_label)}</td></tr>")

            _term_table(
                ["Comparação", "Mercado (curva)", "Focus", "Diferença", "Base Focus"],
                [comp_row("Forward prefixado 1a→2a vs Selic", fwd_1_2, selic_focus_next, f"Selic fim de {year + 1}"),
                 comp_row("Breakeven 2a vs IPCA", be_2, ipca_focus_next, f"IPCA {year + 1}"),
                 comp_row("Breakeven 5a vs IPCA médio", be_5, ipca_focus_avg, f"média simples IPCA {year + 1}–{year + 4}")],
            )
            from paineis_rodada2 import cdi_accumulated_12m, real_rate_fisher
            overview = _overview_data()
            selic_now = (overview.get("selic") or {}).get("valor")
            extra = term.focus_extra(BASE_DIR)
            ipca_12m = (overview.get("ipca") or {}).get("acum_12m")
            accumulated = cdi_accumulated_12m(term._series(BASE_DIR, "data/curto_prazo/cdi_diario.csv")) \
                if term.SRC_CDI in approved else None
            ex_ante = real_rate_fisher(selic_now, extra["ipca_12m_ahead"]) \
                if selic_now is not None and extra["ipca_12m_ahead"] is not None else None
            ex_post = real_rate_fisher(accumulated["valor"], ipca_12m) \
                if accumulated and ipca_12m is not None else None
            _term_table(
                ["Juro real (Fisher)", "Valor", "Componentes"],
                [f"<tr><td><strong>Ex-ante</strong></td><td class='num'>{term.fmt_br(ex_ante, 2, '%')}</td>"
                 f"<td>Selic {term.fmt_br(selic_now, 2, '%')} × Focus IPCA 12m à frente "
                 f"{term.fmt_br(extra['ipca_12m_ahead'], 2, '%')} (mensais compostos)</td></tr>",
                 f"<tr><td><strong>Ex-post 12m</strong></td><td class='num'>{term.fmt_br(ex_post, 2, '%')}</td>"
                 f"<td>CDI 12m {term.fmt_br(accumulated['valor'] if accumulated else None, 2, '%')} × "
                 f"IPCA 12m {term.fmt_br(ipca_12m, 2, '%')}</td></tr>"],
            )
    if df_cdi is not None and not df_cdi.empty:
        with st.expander("CDI — retorno acumulado (mês / ano / 12m / 24m)", expanded=False):
            st.dataframe(df_cdi, hide_index=True, width="stretch")
            st.caption("Fonte: BCB/SGS via base aprovada do painel; janela de 12m/24m exclui o dia do corte, igual ao CDI 12m do ticker.")







def render_bloco5_atividade(df_ativ: pd.DataFrame):
    """Atividade enxuta: veredito com números + tabela + 2 gráficos."""
    del df_ativ
    pib = _resumo_pib_trimestral()
    ibc = _resumo_ibcbr_gestor_like()
    pim = _resumo_ibge_gestor_like("PIM", PIM_CSV)
    pms = _resumo_ibge_gestor_like("PMS", PMS_CSV)
    pmc = _resumo_ibge_gestor_like("PMC", PMC_CSV)
    nuci = _resumo_nuci_gestor_like()
    pnad = _resumo_pnad_desemprego_gestor_like()
    caged = _resumo_caged_saldo_gestor_like()
    ice = _resumo_fgv_confianca("ICE")
    icc = _resumo_fgv_confianca("ICC")
    ici = _resumo_fgv_confianca("ICI")

    render_section_intro("BRASIL · ATIVIDADE", f"PIB {pib.get('referencia') or '—'} · IBC-Br {ibc.get('referencia') or '—'}",
                         "observado · IBGE/BCB/FGV/Caged")
    _verdict_line(
        f"PIB {term.fmt_br(pib.get('pib_qoq'), 1, '% t/t', signed=True)} · "
        f"{term.fmt_br(pib.get('pib_yoy'), 1, '% a/a', signed=True)} · "
        f"IBC-Br {term.fmt_br(ibc.get('mm_pct'), 2, '% m/m', signed=True)} · "
        f"desemprego {term.fmt_br(pnad.get('nivel'), 1, '%')} · "
        f"Caged 12m {term.fmt_br((caged.get('nivel_12m') or 0) / 1000, 0, ' mil') if caged.get('nivel_12m') is not None else '—'}")

    def fmt(value, digits=1, suffix="", signed=False):
        return term.fmt_br(value, digits, suffix, signed=signed)

    specs = [
        ("PIB real", pib.get("referencia"), fmt(pib.get("pib_qoq"), 1, "% t/t", True),
         f"{fmt(pib.get('pib_yoy'), 1, '% a/a', True)} · {fmt(pib.get('pib_4t'), 1, '% em 4T', True)} · "
         f"consumo {fmt(pib.get('consumo_qoq'), 1, '% t/t', True)} · investimento {fmt(pib.get('investimento_qoq'), 1, '% t/t', True)}",
         "IBGE Contas Nacionais", _fresh_or_dash(pib.get("data"), "trimestral")),
        ("IBC-Br", ibc.get("referencia"), fmt(ibc.get("mm_pct"), 2, "% m/m", True),
         f"{fmt(ibc.get('d3_pct'), 2, '% em 3m', True)} · {fmt(ibc.get('d12_pct'), 2, '% a/a', True)}",
         "BCB", _fresh_or_dash(ibc.get("referencia"), "mensal_lenta")),
    ]
    for label, summary, source in [("Indústria (PIM)", pim, "IBGE PIM-PF"),
                                   ("Serviços (PMS)", pms, "IBGE PMS"),
                                   ("Varejo (PMC)", pmc, "IBGE PMC")]:
        specs.append((label, summary.get("referencia"), fmt(summary.get("mm_pct"), 1, "% m/m", True),
                      f"{fmt(summary.get('d3_pct'), 1, '% em 3m', True)} · {fmt(summary.get('d12_pct'), 1, '% em 12m', True)}",
                      source, _fresh_or_dash(summary.get("referencia"), "mensal_lenta")))
    specs += [
        ("Desemprego (PNAD)", pnad.get("referencia"), fmt(pnad.get("nivel"), 1, "%"),
         f"{fmt(pnad.get('d3_pp'), 1, ' p.p. em 3m', True)} · {fmt(pnad.get('d12_pp'), 1, ' p.p. em 12m', True)}",
         "IBGE PNAD", _fresh_or_dash(pnad.get("referencia"), "mensal_lenta")),
        ("Emprego formal (Caged)", caged.get("referencia"),
         f"{fmt((caged.get('saldo_mes') or 0) / 1000, 0, ' mil') if caged.get('saldo_mes') is not None else '—'} no mês",
         f"{fmt((caged.get('nivel_12m') or 0) / 1000, 0, ' mil') if caged.get('nivel_12m') is not None else '—'} em 12m",
         "Novo Caged", _fresh_or_dash(caged.get("referencia"), "mensal_lenta")),
        ("Capacidade industrial (NUCI)", nuci.get("referencia"), fmt(nuci.get("nivel"), 1, "%"),
         f"{fmt(nuci.get('d3_pp'), 1, ' p.p. em 3m', True)} · {fmt(nuci.get('d12_pp'), 1, ' p.p. em 12m', True)}",
         "FGV IBRE", _fresh_or_dash(nuci.get("referencia"), "mensal")),
        ("Confiança FGV (ICE/ICC/ICI)", ice.get("referencia"),
         f"ICE {fmt(ice.get('nivel'), 1)}",
         f"ICC {fmt(icc.get('nivel'), 1)} · ICI {fmt(ici.get('nivel'), 1)}",
         "FGV IBRE", _fresh_or_dash(ice.get("referencia"), "mensal") and ice.get("nivel") is not None),
    ]
    rows, hidden = [], []
    for label, reference, value, trend, source, ok in specs:
        if not ok:
            hidden.append(label)
            value, trend = "—", "fora da cadência / sem dado na base"
        rows.append(f"<tr><td><strong>{html.escape(label)}</strong></td>"
                    f"<td class='num'>{html.escape(value)}</td><td>{html.escape(trend)}</td>"
                    f"<td class='num'>{html.escape(str(reference or '—'))}</td><td>{html.escape(source)}</td></tr>")
    _term_table(["Indicador", "Valor", "Tendência", "Ref.", "Fonte"], rows)
    if hidden:
        _absence_note("Fora da leitura por cadência/ausência: " + ", ".join(hidden) + ".")

    pib_hist = _carregar_pib_trimestral_csv()
    sector_parts = []
    for label, path, summary in [("Indústria", PIM_CSV, pim), ("Serviços", PMS_CSV, pms), ("Varejo", PMC_CSV, pmc)]:
        if not _fresh_or_dash(summary.get("referencia"), "mensal_lenta"):
            continue
        df = _carregar_csv_ibge_atividade(path)
        if df.empty:
            continue
        part = df[["data", "var_mom"]].dropna().copy().sort_values("data")
        part["momentum_3m"] = ((1.0 + part["var_mom"] / 100.0).rolling(3).apply(np.prod, raw=True) - 1.0) * 100.0
        part["Série"] = label
        sector_parts.append(part[["data", "momentum_3m", "Série"]])
    if (not pib_hist.empty and _fresh_or_dash(pib.get("data"), "trimestral")) or sector_parts:
        col_gdp, col_sector = st.columns(2, gap="medium")
        with col_gdp:
            if not pib_hist.empty and _fresh_or_dash(pib.get("data"), "trimestral"):
                chart_data = pib_hist.dropna(subset=["pib_qoq"]).tail(16)
                chart = (alt.Chart(chart_data).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
                         .encode(x=alt.X("data:T", title=None, axis=alt.Axis(format="%Y", grid=False, tickCount=6)),
                                 y=alt.Y("pib_qoq:Q", title="% t/t, com ajuste sazonal", axis=alt.Axis(tickCount=5)),
                                 color=alt.condition("datum.pib_qoq >= 0", alt.value("#4cc3d9"), alt.value("#e5534b")),
                                 tooltip=[alt.Tooltip("data:T", title="Trimestre", format="%m/%Y"),
                                          alt.Tooltip("pib_qoq:Q", title="PIB t/t", format="+.1f"),
                                          alt.Tooltip("pib_yoy:Q", title="PIB a/a", format="+.1f")])
                         .properties(title=f"PIB real t/t — até {pib.get('referencia') or '—'} (IBGE)", height=260, background="transparent"))
                st.altair_chart(_configurar_grafico_ion(chart), width="stretch", theme=None)
        with col_sector:
            if sector_parts:
                momentum = pd.concat(sector_parts, ignore_index=True)
                momentum = momentum[momentum["data"] >= momentum["data"].max() - pd.DateOffset(years=3)]
                domain = ["Indústria", "Serviços", "Varejo"]
                chart = (alt.Chart(momentum).mark_line(strokeWidth=2.4, interpolate="monotone")
                         .encode(x=alt.X("data:T", title=None, axis=alt.Axis(format="%Y", grid=False, tickCount=6)),
                                 y=alt.Y("momentum_3m:Q", title="% acumulado em 3 meses", scale=alt.Scale(zero=False)),
                                 color=alt.Color("Série:N", title=None, sort=domain,
                                                 scale=alt.Scale(domain=domain, range=["#e8a33d", "#4cc3d9", "#8b98a9"]),
                                                 legend=alt.Legend(orient="top", direction="horizontal")),
                                 tooltip=[alt.Tooltip("data:T", title="Referência", format="%m/%Y"),
                                          alt.Tooltip("Série:N", title="Série"),
                                          alt.Tooltip("momentum_3m:Q", title="3 meses", format="+.2f")])
                         .properties(title="Momentum setorial 3m — PIM/PMS/PMC (IBGE)", height=260, background="transparent"))
                st.altair_chart(_configurar_grafico_ion(chart), width="stretch", theme=None)




def render_bloco_credito_condicoes():
    """Crédito enxuto: veredito com números + tabela + gráficos."""
    series = carregar_series_credito()
    if not any(df is not None and not df.empty for df in series.values()):
        _absence_note("Base de crédito indisponível no cache local; seção omitida.")
        return
    resumos = {chave: resumir_serie_credito(df) for chave, df in series.items()}
    labels = {
        "saldo_total": "Crédito total", "credito_pib": "Crédito / PIB",
        "saldo_pf": "Saldo das famílias", "saldo_pj": "Saldo das empresas",
        "concessoes_pf": "Concessões às famílias", "concessoes_pj": "Concessões às empresas",
        "juros_total": "Juros médios", "juros_pf": "Juros às famílias",
        "juros_pj": "Juros às empresas", "spread_total": "Spread médio",
        "inadimplencia_total": "Inadimplência total",
        "inadimplencia_pf": "Inadimplência das famílias",
        "inadimplencia_pj": "Inadimplência das empresas",
        "comprometimento_renda": "Comprometimento de renda",
    }

    def available(chave):
        cadence = "mensal_lenta" if chave == "comprometimento_renda" else "mensal"
        return _fresh_or_dash(resumos.get(chave, {}).get("data"), cadence)

    def valor(chave, campo="valor"):
        return resumos.get(chave, {}).get(campo) if available(chave) else None

    def ref(chave):
        value = resumos.get(chave, {}).get("data")
        return value.strftime("%m/%Y") if value is not None else "—"

    def fmt(value, digits=1, suffix="", signed=False):
        return term.fmt_br(value, digits, suffix, signed=signed)

    render_section_intro("BRASIL · CRÉDITO", f"Referência {ref('saldo_total')}", "observado · BCB SGS")
    _verdict_line(
        f"Saldo {fmt(valor('saldo_total', 'var_12m_pct'), 1, '% em 12m', True)} · "
        f"juros médios {fmt(valor('juros_total'), 1, '% a.a.')} · "
        f"inadimplência {fmt(valor('inadimplencia_total'), 1, '%')} "
        f"({fmt(valor('inadimplencia_total', 'var_12m_pp'), 1, ' p.p. em 12m', True)}) · "
        f"comprometimento de renda {fmt(valor('comprometimento_renda'), 1, '%')}")

    def money(chave, divisor, suffix):
        value = valor(chave)
        return f"R$ {fmt(value / divisor, 2 if divisor > 1000 else 0, suffix)}" if value is not None else "—"

    specs = [
        ("saldo_total", money("saldo_total", 1_000_000, " tri"),
         f"{fmt(valor('saldo_total', 'var_12m_pct'), 1, '% em 12m', True)} · {fmt(valor('saldo_total', 'var_mensal_pct'), 1, '% no mês', True)}"),
        ("credito_pib", fmt(valor("credito_pib"), 1, "% do PIB"),
         fmt(valor("credito_pib", "var_12m_pp"), 1, " p.p. em 12m", True)),
        ("saldo_pf", money("saldo_pf", 1_000_000, " tri"),
         f"{fmt(valor('saldo_pf', 'var_12m_pct'), 1, '% em 12m', True)}"),
        ("saldo_pj", money("saldo_pj", 1_000_000, " tri"),
         f"{fmt(valor('saldo_pj', 'var_12m_pct'), 1, '% em 12m', True)}"),
        ("concessoes_pf", money("concessoes_pf", 1_000, " bi/mês"),
         fmt(valor("concessoes_pf", "var_12m_pct"), 1, "% a/a", True)),
        ("concessoes_pj", money("concessoes_pj", 1_000, " bi/mês"),
         fmt(valor("concessoes_pj", "var_12m_pct"), 1, "% a/a", True)),
        ("juros_pf", fmt(valor("juros_pf"), 1, "% a.a."),
         fmt(valor("juros_pf", "var_12m_pp"), 1, " p.p. em 12m", True)),
        ("juros_pj", fmt(valor("juros_pj"), 1, "% a.a."),
         fmt(valor("juros_pj", "var_12m_pp"), 1, " p.p. em 12m", True)),
        ("spread_total", fmt(valor("spread_total"), 1, " p.p."),
         fmt(valor("spread_total", "var_12m_pp"), 1, " p.p. em 12m", True)),
        ("inadimplencia_pf", fmt(valor("inadimplencia_pf"), 1, "%"),
         fmt(valor("inadimplencia_pf", "var_12m_pp"), 1, " p.p. em 12m", True)),
        ("inadimplencia_pj", fmt(valor("inadimplencia_pj"), 1, "%"),
         fmt(valor("inadimplencia_pj", "var_12m_pp"), 1, " p.p. em 12m", True)),
        ("comprometimento_renda", fmt(valor("comprometimento_renda"), 1, "% da renda"),
         fmt(valor("comprometimento_renda", "var_12m_pp"), 1, " p.p. em 12m", True)),
    ]
    rows, hidden = [], []
    for chave, value, trend in specs:
        if not available(chave):
            hidden.append(labels[chave])
            value, trend = "—", "fora da cadência"
        rows.append(f"<tr><td><strong>{html.escape(labels[chave])}</strong></td>"
                    f"<td class='num'>{html.escape(value)}</td><td>{html.escape(trend)}</td>"
                    f"<td class='num'>{ref(chave)}</td><td>BCB SGS</td></tr>")
    _term_table(["Indicador", "Valor", "Tendência", "Ref.", "Fonte"], rows)
    if hidden:
        _absence_note("Fora da leitura por cadência: " + ", ".join(hidden) + ".")

    def build_history(chaves, names, transformation):
        parts = []
        for chave, name in zip(chaves, names):
            if not available(chave):
                continue
            df = series.get(chave)
            if df is None or df.empty:
                continue
            part = df[["data", "valor"]].dropna().copy().sort_values("data")
            if transformation == "yoy":
                part["plot_value"] = part["valor"].pct_change(12) * 100.0
            elif transformation == "flow_yoy":
                part["plot_value"] = part["valor"].rolling(3).mean().pct_change(12) * 100.0
            else:
                part["plot_value"] = part["valor"]
            part["Série"] = name
            parts.append(part[["data", "plot_value", "Série"]].dropna())
        if not parts:
            return pd.DataFrame(columns=["data", "plot_value", "Série"])
        history = pd.concat(parts, ignore_index=True)
        return history[history["data"] >= history["data"].max() - pd.DateOffset(years=5)]

    def render_line(history, title, y_title, colors):
        if history.empty:
            return
        domain = ["Famílias", "Empresas"]
        chart = (alt.Chart(history).mark_line(strokeWidth=2.5, interpolate="monotone")
                 .encode(x=alt.X("data:T", title=None, axis=alt.Axis(format="%Y", grid=False, tickCount=6)),
                         y=alt.Y("plot_value:Q", title=y_title, scale=alt.Scale(zero=False), axis=alt.Axis(tickCount=5)),
                         color=alt.Color("Série:N", title=None, sort=domain,
                                         scale=alt.Scale(domain=domain, range=colors),
                                         legend=alt.Legend(orient="top", direction="horizontal")),
                         tooltip=[alt.Tooltip("data:T", title="Referência", format="%m/%Y"),
                                  alt.Tooltip("Série:N", title="Série"),
                                  alt.Tooltip("plot_value:Q", title="Valor", format="+.2f")])
                 .properties(title=title, height=260, background="transparent"))
        st.altair_chart(_configurar_grafico_ion(chart), width="stretch", theme=None)

    stock = build_history(["saldo_pf", "saldo_pj"], ["Famílias", "Empresas"], "yoy")
    flow = build_history(["concessoes_pf", "concessoes_pj"], ["Famílias", "Empresas"], "flow_yoy")
    rate = build_history(["juros_pf", "juros_pj"], ["Famílias", "Empresas"], "level")
    npl = build_history(["inadimplencia_pf", "inadimplencia_pj"], ["Famílias", "Empresas"], "level")
    if any(not df.empty for df in [stock, flow, rate, npl]):
        col1, col2 = st.columns(2, gap="medium")
        with col1:
            render_line(stock, f"Crescimento do estoque até {ref('saldo_total')} (BCB)", "% em 12 meses", ["#4cc3d9", "#e8a33d"])
        with col2:
            render_line(flow, "Novas concessões, média 3m (BCB)", "% ante o mesmo período", ["#4cc3d9", "#e8a33d"])
        col3, col4 = st.columns(2, gap="medium")
        with col3:
            render_line(rate, "Custo do crédito (BCB)", "% a.a.", ["#8b98a9", "#e8a33d"])
        with col4:
            render_line(npl, "Inadimplência >90 dias (BCB)", "% da carteira", ["#e5534b", "#e8a33d"])




def render_bloco_expectativas_focus(df_focus: pd.DataFrame, df_focus_top5: pd.DataFrame):
    """Expectativas enxuta: horizontes Focus, dispersão mensal e fiscal."""
    del df_focus, df_focus_top5
    raw = _carregar_focus_raw()
    top5_raw = _carregar_focus_top5_raw()
    if raw is None or raw.empty:
        _absence_note("Expectativas Focus indisponíveis no cache local; seção omitida.")
        return
    focus_ref = pd.to_datetime(raw.get("Data"), errors="coerce").max()
    focus_state, _ = _freshness_state(focus_ref, "semanal")
    if focus_state in {"defasado", "indisponivel"}:
        _absence_note("Boletim Focus fora da cadência semanal; retirado da leitura.")
        return
    top5_ref = pd.to_datetime(top5_raw.get("Data"), errors="coerce").max() \
        if top5_raw is not None and not top5_raw.empty else None
    top5_available = _freshness_state(top5_ref, "semanal")[0] not in {"defasado", "indisponivel"}
    current_year = pd.Timestamp.now().year
    years = list(range(current_year, current_year + 5))

    def summary(indicator, year, detail=None, top5=False):
        if top5 and not top5_available:
            return {"valor": None, "delta_4s": None}
        return focus_summary(top5_raw if top5 else raw, indicator, year, detail)

    def fmt(value, digits=2, suffix="", signed=False):
        return term.fmt_br(value, digits, suffix, signed=signed)

    ipca_now = summary("IPCA", current_year).get("valor")
    ipca_next = summary("IPCA", current_year + 1).get("valor")
    selic_now = summary("Selic", current_year).get("valor")
    selic_next = summary("Selic", current_year + 1).get("valor")
    pib_now = summary("PIB Total", current_year).get("valor")
    pib_next = summary("PIB Total", current_year + 1).get("valor")
    pib_diff = pib_next - pib_now if pib_now is not None and pib_next is not None else None
    growth_title = (f"PIB Focus {current_year}→{current_year + 1}: {fmt(pib_now, 2, '%')} → "
                    f"{fmt(pib_next, 2, '%')} ({fmt(pib_diff, 2, ' p.p.', True)})")
    focus_age = (pd.Timestamp.now().normalize() - pd.Timestamp(focus_ref).normalize()).days
    stale = " · ⚠ boletim defasado (Focus é semanal)" if focus_age > 7 else ""
    render_section_intro("BRASIL · EXPECTATIVAS", f"Focus completo {focus_ref:%d/%m/%Y}",
                         "expectativa de mercado (BCB), não dado observado · resumo na aba Hoje" + stale)
    _verdict_line(
        f"IPCA {current_year} {fmt(ipca_now, 2, '%')} → {current_year + 1} {fmt(ipca_next, 2, '%')} · "
        f"Selic fim de ano {fmt(selic_now, 2, '%')} → {fmt(selic_next, 2, '%')} · {growth_title}")

    configs = [
        ("IPCA", "IPCA (% ano)", "%", None),
        ("Selic", "Selic fim de ano (%)", "%", None),
        ("PIB Total", "PIB (% ano)", "%", None),
        ("Câmbio", "Câmbio fim de ano (R$)", "", None),
        ("Resultado primário", "Primário (% PIB)", "%", None),
        ("Dívida bruta do governo geral", "DBGG (% PIB)", "%", None),
        ("Dívida líquida do setor público", "DLSP (% PIB)", "%", None),
        ("Conta corrente", "Conta corrente (US$ bi)", "", None),
        ("Balança comercial", "Balança comercial (US$ bi)", "", "Saldo"),
    ]
    rows = []
    for indicator, label, suffix, detail in configs:
        cells = [f"<td><strong>{html.escape(label)}</strong></td>"]
        for year in years:
            value = summary(indicator, year, detail).get("valor")
            cells.append(f"<td class='num'>{fmt(value, 2, suffix)}</td>")
        revision = summary(indicator, current_year, detail).get("delta_4s")
        cells.append(f"<td class='num'>{fmt(revision, 2, '', True)}</td>")
        top5_value = summary(indicator, current_year, top5=True).get("valor") \
            if indicator in {"IPCA", "Selic", "PIB Total", "Câmbio"} else None
        cells.append(f"<td class='num'>{fmt(top5_value, 2, suffix)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    _term_table(["Indicador"] + [str(y) for y in years] + ["Revisão 4 sem.", f"Top5 {current_year}"], rows)
    st.caption(f"Fonte: BCB Focus {focus_ref:%d/%m/%Y}" +
               (f" · Top5 {top5_ref:%d/%m/%Y}" if top5_available and top5_ref is not None
                else " · Top5 fora da cadência") +
               " · meta contínua de inflação 3,00% (faixa 1,50%–4,50%).")

    if top5_available:
        differences = []
        for indicator, label in [("IPCA", "IPCA"), ("PIB Total", "PIB"), ("Selic", "Selic"), ("Câmbio", "câmbio")]:
            consensus = summary(indicator, current_year).get("valor")
            elite = summary(indicator, current_year, top5=True).get("valor")
            if consensus is not None and elite is not None:
                suffix = "" if indicator == "Câmbio" else " p.p."
                differences.append(f"{label} {fmt(elite - consensus, 2, suffix, True)}")
        if differences:
            st.markdown(f'<div class="term-note"><strong>Top5−consenso {current_year}:</strong> '
                        + html.escape(" · ".join(differences)) + "</div>", unsafe_allow_html=True)

    # Dispersão mensal do IPCA (próximos 6 meses)
    monthly = _carregar_focus_mensais_raw()
    if monthly is not None and not monthly.empty:
        monthly = monthly.copy()
        monthly["Data"] = pd.to_datetime(monthly["Data"], errors="coerce")
        monthly["DataReferencia"] = pd.to_datetime(monthly["DataReferencia"], errors="coerce")
        if "baseCalculo" in monthly.columns:
            base_zero = monthly[pd.to_numeric(monthly["baseCalculo"], errors="coerce") == 0]
            if not base_zero.empty:
                monthly = base_zero
        ipca_monthly = monthly[monthly["Indicador"] == "IPCA"].dropna(subset=["Data", "DataReferencia"])
        if not ipca_monthly.empty:
            latest = ipca_monthly["Data"].max()
            ipca_monthly = ipca_monthly[ipca_monthly["Data"] == latest].copy()
            ipca_monthly["periodo"] = ipca_monthly["DataReferencia"].dt.to_period("M")
            start = pd.Timestamp.now().to_period("M")  # mês corrente = próxima divulgação
            rows = []
            for offset in range(6):
                period = start + offset
                subset = ipca_monthly[ipca_monthly["periodo"] == period]
                if subset.empty:
                    rows.append(f"<tr><td><strong>{period.strftime('%m/%Y')}</strong></td>"
                                "<td class='num'>—</td><td class='num'>—</td><td class='num'>—</td>"
                                "<td class='num'>—</td><td class='num'>—</td></tr>")
                    continue
                item = subset.iloc[-1]
                rows.append(
                    f"<tr><td><strong>{period.strftime('%m/%Y')}</strong></td>"
                    f"<td class='num'>{fmt(item.get('Mediana'), 2, '%')}</td>"
                    f"<td class='num'>{fmt(item.get('DesvioPadrao'), 2)}</td>"
                    f"<td class='num'>{fmt(item.get('Minimo'), 2, '%')}</td>"
                    f"<td class='num'>{fmt(item.get('Maximo'), 2, '%')}</td>"
                    f"<td class='num'>{fmt(item.get('numeroRespondentes'), 0)}</td></tr>")
            render_section_intro("DISPERSÃO MENSAL", "IPCA Focus — mês corrente e próximos 5",
                                 f"boletim {latest:%d/%m/%Y} · baseCalculo=0")
            _term_table(["Mês", "Mediana", "Desvio", "Mínimo", "Máximo", "Respondentes"], rows)

    # Fiscal: primário observado + trajetória Focus + estabilizador (cálculo próprio)
    primario = _resumo_primario_12m_gestor_like()
    render_section_intro("FISCAL", "Primário observado e trajetória Focus",
                         "observado (BCB) separado de expectativa (Focus)")
    fiscal_rows = [
        f"<tr><td><strong>Primário 12m observado</strong></td>"
        f"<td class='num'>R$ {fmt(primario.get('nivel_12m'), 1, ' bi')}</td>"
        f"<td>ref. {html.escape(str(primario.get('referencia') or '—'))} · gov. central</td></tr>"
    ]
    for indicator, label in [("Dívida bruta do governo geral", "DBGG Focus (% PIB)"),
                             ("Dívida líquida do setor público", "DLSP Focus (% PIB)"),
                             ("Resultado primário", "Primário Focus (% PIB)")]:
        values = " → ".join(fmt(summary(indicator, y).get("valor"), 1, "%") for y in years[:4])
        fiscal_rows.append(f"<tr><td><strong>{label}</strong></td><td class='num'>{values}</td>"
                           f"<td>{current_year}–{current_year + 3}</td></tr>")
    from paineis_rodada2 import stabilizing_primary_pct_pib
    dbgg = summary("Dívida bruta do governo geral", current_year).get("valor")
    ipca_f = summary("IPCA", current_year + 1).get("valor")
    pib_f = summary("PIB Total", current_year + 1).get("valor")
    selic_f = summary("Selic", current_year + 1).get("valor")
    growth_nominal = ((1 + ipca_f / 100) * (1 + pib_f / 100) - 1) * 100 \
        if ipca_f is not None and pib_f is not None else None
    stabilizing = stabilizing_primary_pct_pib(dbgg, selic_f, growth_nominal)
    fiscal_rows.append(
        f"<tr><td><strong>Primário estabilizador (cálculo próprio)</strong></td>"
        f"<td class='num'>{fmt(stabilizing, 1, '% do PIB')}</td>"
        f"<td>pb*=d(r−g)/(1+g); d=DBGG Focus {fmt(dbgg, 1, '%')}, r=Selic Focus {current_year + 1} "
        f"{fmt(selic_f, 2, '%')} (proxy do custo médio — pode superestimar), "
        f"g nominal Focus {fmt(growth_nominal, 1, '%')} (IPCA×PIB {current_year + 1}); "
        "ignora estoque-fluxo/câmbio</td></tr>")
    _term_table(["Fiscal", "Valor", "Premissas / referência"], fiscal_rows)

    # Gráficos de revisão 6 meses
    def history_for_chart(indicator):
        parts = []
        for year in (current_year, current_year + 1):
            history = focus_history(raw, indicator, year)
            if history.empty:
                continue
            history = history.set_index("Data").resample("W-FRI").last().dropna().reset_index()
            history["Horizonte"] = str(year)
            parts.append(history)
        if not parts:
            return pd.DataFrame(columns=["Data", "Mediana", "Horizonte"])
        chart_data = pd.concat(parts, ignore_index=True)
        return chart_data[chart_data["Data"] >= chart_data["Data"].max() - pd.Timedelta(weeks=26)]

    def revision_chart(indicator, title, y_title):
        chart_data = history_for_chart(indicator)
        if chart_data.empty:
            return
        domain = [str(current_year), str(current_year + 1)]
        chart = (alt.Chart(chart_data).mark_line(strokeWidth=2.6, interpolate="monotone")
                 .encode(x=alt.X("Data:T", title=None, axis=alt.Axis(format="%b/%y", grid=False, tickCount=6)),
                         y=alt.Y("Mediana:Q", title=y_title, scale=alt.Scale(zero=False), axis=alt.Axis(tickCount=5)),
                         color=alt.Color("Horizonte:N", title=None, sort=domain,
                                         scale=alt.Scale(domain=domain, range=["#4cc3d9", "#e8a33d"]),
                                         legend=alt.Legend(orient="top", direction="horizontal")),
                         tooltip=[alt.Tooltip("Data:T", title="Boletim", format="%d/%m/%Y"),
                                  alt.Tooltip("Horizonte:N", title="Ano"),
                                  alt.Tooltip("Mediana:Q", title="Mediana", format=".2f")])
                 .properties(title=title, height=260, background="transparent"))
        st.altair_chart(_configurar_grafico_ion(chart), width="stretch", theme=None)

    col_ipca, col_selic = st.columns(2, gap="medium")
    with col_ipca:
        revision_chart("IPCA", f"IPCA Focus {current_year}/{current_year + 1} — revisões 6m (BCB)", "% no ano")
    with col_selic:
        revision_chart("Selic", f"Selic Focus fim de ano {current_year}/{current_year + 1} — revisões 6m (BCB)", "% a.a.")


# =============================================================================
# WRAPPERS CACHEADOS (Streamlit) PARA AS TABELAS
# =============================================================================





@st.cache_data(ttl=60 * 30, show_spinner=False)
def get_tabela_atividade(_csv_cache_key: tuple | None = None):
    return montar_tabela_atividade_economica()


def _atividade_cache_key() -> tuple:
    """Invalida a tabela de atividade quando qualquer CSV relevante muda."""
    paths = [
        DATA_DIR / "sondagens_fgv" / "sondagens_fgv_consolidado.csv",
        NUCI_CSV,
        IBC_BR_CSV,
        PIB_TRIMESTRAL_CSV,
        PIM_CSV,
        PMS_CSV,
        PMC_CSV,
        PNAD_DESEMPREGO_CSV,
        IPCA_MENSAL_CSV,
        RESULTADO_PRIMARIO_CSV,
        DIVIDA_BRUTA_CSV,
    ]
    key = []
    for path in paths:
        try:
            stat = path.stat()
            key.append((str(path), int(getattr(stat, "st_mtime_ns", stat.st_mtime * 1e9)), int(stat.st_size)))
        except OSError:
            key.append((str(path), 0, 0))
    return tuple(key)


@st.cache_data(ttl=60 * 30, show_spinner=False)
def get_tabela_focus(csv_cache_key: tuple[int, int] | None = None):
    return montar_tabela_focus()


@st.cache_data(ttl=60 * 30, show_spinner=False)
def get_tabela_focus_top5(csv_cache_key: tuple[int, int] | None = None):
    return montar_tabela_focus_top5()


@st.cache_data(ttl=60 * 30, show_spinner=False)
def get_tabela_selic():
    return montar_tabela_selic_meta()


@st.cache_data(ttl=60 * 30, show_spinner=False)
def get_tabela_cdi():
    return montar_tabela_cdi()


@st.cache_data(ttl=60 * 30, show_spinner=False)
def get_tabela_ptax():
    return montar_tabela_ptax()


@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def get_tabela_ibovespa_curto():
    return montar_tabela_ibovespa()


@st.cache_data(ttl=60 * 10, show_spinner=False)
def get_tabela_di_futuro():
    return montar_tabela_di_futuro()


@st.cache_data(ttl=60 * 10, show_spinner=False)
def get_historico_di_futuro():
    """
    Lê o CSV de histórico de DI Futuro (data/di_futuro/di1_historico.csv).
    Se ainda não existir, retorna DataFrame vazio.
    """
    try:
        df = carregar_historico_di_futuro()
        return df
    except FileNotFoundError:
        return pd.DataFrame()


@st.cache_data(ttl=60 * 30, show_spinner=False)
def get_noticias(_csv_cache_key: tuple[int, int] | None = None) -> pd.DataFrame:
    """Lê o CSV offline de notícias (data/noticias/noticias.csv).

    Se ainda não existir, retorna DataFrame vazio.
    """
    try:
        return carregar_noticias_csv()
    except FileNotFoundError:
        return pd.DataFrame()
    except Exception:
        return pd.DataFrame()







# =============================================================================
# CAMADA EDITORIAL / EXPERIÊNCIA V2
# =============================================================================


def _fmt_br_ui(value, decimals: int = 1, suffix: str = "") -> str:
    """Formata números da interface sem expor NaN ou notação americana."""
    try:
        if value is None or pd.isna(value):
            return "—"
        txt = f"{float(value):,.{decimals}f}"
        return txt.replace(",", "X").replace(".", ",").replace("X", ".") + suffix
    except Exception:
        return "—"


@st.cache_data(ttl=60 * 5, show_spinner=False)
def _raw_overview_data() -> dict:
    """Reúne somente dados locais e verificados para a página executiva."""
    out: dict = {}

    try:
        selic_path = Path(__file__).resolve().parent / "data" / "curto_prazo" / "selic_meta_aa.csv"
        selic = pd.read_csv(selic_path)
        selic["data"] = pd.to_datetime(selic.get("data"), errors="coerce")
        selic["valor"] = pd.to_numeric(selic.get("valor"), errors="coerce")
        selic = selic.dropna(subset=["data", "valor"]).sort_values("data")
        out["selic"] = selic.iloc[-1].to_dict() if not selic.empty else {}
    except Exception:
        out["selic"] = {}

    try:
        out["ipca"] = resumo_ipca_com_focus_mensal()
    except Exception:
        out["ipca"] = {}
    try:
        out["ibc"] = _resumo_ibcbr_gestor_like()
    except Exception:
        out["ibc"] = {}
    try:
        out["pib"] = _resumo_pib_trimestral()
    except Exception:
        out["pib"] = {}
    try:
        out["atividade"] = {
            "pim": _resumo_ibge_gestor_like("PIM", PIM_CSV),
            "pms": _resumo_ibge_gestor_like("PMS", PMS_CSV),
            "pmc": _resumo_ibge_gestor_like("PMC", PMC_CSV),
        }
    except Exception:
        out["atividade"] = {}
    try:
        out["pnad"] = _resumo_pnad_desemprego_gestor_like()
    except Exception:
        out["pnad"] = {}
    try:
        out["divida"] = _resumo_divida_bruta_gestor_like()
    except Exception:
        out["divida"] = {}

    try:
        series = carregar_series_credito()
        out["credito"] = {
            chave: resumir_serie_credito(df)
            for chave, df in series.items()
            if df is not None and not df.empty
        }
    except Exception:
        out["credito"] = {}

    try:
        world = carregar_mercados_globais_csv()
        if world is not None and not world.empty:
            world = world.copy()
            world["data"] = pd.to_datetime(world["data"], errors="coerce")
            snapshot = world.sort_values("data").ffill().iloc[-1].to_dict()
            for value_col, ref_col in [
                ("ouro_usd", "ouro_data_ref"),
                ("wti_usd", "wti_data_ref"),
                ("vix_nivel", "vix_data_ref"),
                ("sp500_nivel", "sp500_data_ref"),
            ]:
                last_available = ultimo_registro_disponivel(world, value_col)
                if last_available is not None and pd.isna(snapshot.get(ref_col)):
                    snapshot[ref_col] = last_available.get(ref_col)
                    if pd.isna(snapshot.get(ref_col)):
                        snapshot[ref_col] = last_available.get("data")
            out["world"] = snapshot
        else:
            out["world"] = {}
    except Exception:
        out["world"] = {}

    try:
        focus_raw = _carregar_focus_raw()
        out["focus_ref"] = focus_raw["Data"].max() if not focus_raw.empty else None
    except Exception:
        out["focus_ref"] = None

    try:
        fgv_path = DATA_DIR / "sondagens_fgv" / "sondagens_fgv_consolidado.csv"
        fgv = pd.read_csv(fgv_path)
        out["fgv_ref"] = pd.to_datetime(fgv.get("mes_ref"), errors="coerce").max()
    except Exception:
        out["fgv_ref"] = None

    try:
        nuci = pd.read_csv(NUCI_CSV, sep=";", encoding="latin1")
        out["nuci_ref"] = _parse_reference_date(nuci.iloc[-1, 0]) if not nuci.empty else None
    except Exception:
        out["nuci_ref"] = None

    return out


def _overview_data() -> dict:
    """Reavalia a autorização e a recência mesmo quando os CSVs estão em cache."""
    report = _current_trust_report()
    if not report["audit_current"] or report["error_count"]:
        return {}
    out = filter_overview(_raw_overview_data())
    approved = {item["name"] for item in report["items"] if item["state"] == "ok"}
    for key, source in {"selic": "Selic", "ipca": "IPCA", "ibc": "IBC-Br", "pib": "PIB trimestral", "pnad": "Desemprego", "credito": "Crédito BCB", "world": "Mercados globais"}.items():
        if source not in approved:
            out[key] = {}
    return out


def _current_trust_report() -> dict:
    try:
        payload = json.loads(DATA_STATUS_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        payload = None
    return build_data_trust_report(payload)


def _summary_inputs_available(data: dict) -> bool:
    missing = missing_overview_inputs(data)
    if missing:
        st.info("Síntese temporariamente suspensa. Aguardando bases válidas: " + ", ".join(missing) + ".")
        return False
    return True


def render_app_header(report: dict | None = None) -> None:
    """Barra fina terminal: marca, data e status real da auditoria."""
    hoje = pd.Timestamp.now()
    meses = [
        "janeiro", "fevereiro", "março", "abril", "maio", "junho",
        "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
    ]
    data_extenso = f"{hoje.day} de {meses[hoje.month - 1]} de {hoje.year}"
    if report and report.get("total"):
        ok = report["ok_count"]
        total = report["total"]
        if report["audit_current"] and not report["error_count"]:
            status = f'<span class="term-status term-status-ok">● {ok}/{total} bases aptas</span>'
        elif not report["audit_current"]:
            status = f'<span class="term-status term-status-warn">● auditoria vencida · {ok}/{total} aptas</span>'
        else:
            status = f'<span class="term-status term-status-warn">● {ok}/{total} aptas · {report["error_count"]} erro(s)</span>'
    else:
        status = '<span class="term-status term-status-warn">● auditoria indisponível</span>'
    st.markdown(
        f"""
        <header class="app-topbar term-topbar">
          <div class="brand-lockup">
            <div class="brand-mark">OM</div>
            <div>
              <div class="brand-name">Observatório Macro</div>
              <div class="brand-tagline">Terminal macro · gestores e assessores</div>
            </div>
          </div>
          <div class="topbar-meta">
            <span>{data_extenso}</span>
            {status}
          </div>
        </header>
        """,
        unsafe_allow_html=True,
    )


def render_ticker(report: dict) -> None:
    """Ticker só com auditoria vigente e sem erro bloqueante."""
    if not report["audit_current"] or report["error_count"]:
        return
    items = term.ticker_items(BASE_DIR, term.approved_sources(report))
    tape = term.ticker_html(items)
    if tape:
        st.markdown(tape, unsafe_allow_html=True)


def render_section_intro(kicker: str, title: str, description: str) -> None:
    """Cabeçalho de seção terminal: uma linha, sem manchete de blog."""
    st.markdown(
        f'<div class="term-section"><span class="term-section-kicker">{html.escape(kicker)}</span>'
        f'<strong>{html.escape(title)}</strong>'
        f'<span class="term-section-desc">{html.escape(description)}</span></div>',
        unsafe_allow_html=True,
    )




# =============================================================================
# AGENDA (compacta na home; completa em Alocação) — D-x, anterior, consenso
# =============================================================================


def _agenda_ranked(days: int = 30) -> pd.DataFrame:
    """Agenda priorizada por impacto × Brasil × proximidade (score único)."""
    try:
        raw = carregar_agenda_releases_csv(AGENDA_RELEASES_CSV)
        agenda = prepare_agenda_events(raw, today=pd.Timestamp.now(), days=days)
    except Exception:
        return pd.DataFrame()
    if agenda.empty:
        return agenda
    today = pd.Timestamp.now().normalize()
    agenda = agenda.copy()
    agenda["_dias"] = (pd.to_datetime(agenda["data_inicio"], errors="coerce") - today).dt.days
    agenda["_score"] = (
        agenda["impacto"].map({"Alto": 30, "Médio": 18}).fillna(8)
        + agenda["regiao"].astype(str).str.upper().isin(["BR", "BRASIL"]).astype(int) * 10
        + (30 - agenda["_dias"].clip(0, 30)) * 0.8
    )
    return agenda.sort_values(["_score", "data_inicio"], ascending=[False, True]).reset_index(drop=True)


def _agenda_anterior_consenso(event: str, event_date, overview: dict, region: str = "") -> tuple[str, str]:
    """Anterior (último dado próprio) e consenso Focus quando aplicável.

    Sem consenso comparável = "—" declarado, nunca template genérico.
    IPCA: Focus mensal do mês de referência presumido (mês anterior à
    divulgação). Selic: Focus fim de ano (não é consenso da reunião).
    PIB: Focus do ano (unidade diferente do t/t — rotulado).
    """
    # Dado brasileiro (anterior/Focus) só em evento do Brasil: sem isso,
    # "PIB (Eurostat)" exibia o PIB e o Focus do Brasil (defeito real).
    region_norm = _normalizar_str(str(region or "")).strip().upper()
    is_br = region_norm in {"BR", "BRASIL"} or (
        not region_norm and any(t in _normalizar_str(event) for t in
                                ("brasil", "ibge", "bcb", "copom", "focus", "ibc")))
    reference = agenda_reference(event, overview) if is_br else None
    anterior = "—"
    normalized = _normalizar_str(event)
    if is_br and ("ibc-br" in normalized or "ibc br" in normalized):
        ibc = overview.get("ibc") or {}
        if ibc.get("mm_pct") is not None:
            anterior = (f"IBC-Br mensal (%): {term.fmt_br(ibc['mm_pct'], 2)} "
                        f"({ibc.get('referencia') or '—'})")
    elif is_br and "pib" in normalized:
        pib = overview.get("pib") or {}
        if pib.get("pib_qoq") is not None:
            anterior = (f"PIB t/t (%): {term.fmt_br(pib['pib_qoq'], 1)} "
                        f"({pib.get('referencia') or '—'})")
    if reference and anterior == "—":
        anterior = (f"{reference['label']}: {term.fmt_br(reference['value'], 2)} "
                    f"({reference['reference']})")
    text = _normalizar_str(event)
    consenso = "—"
    try:
        event_ts = pd.Timestamp(event_date)
    except Exception:
        event_ts = pd.Timestamp.now()
    if is_br and ("copom" in text or ("selic" in text and "focus" not in text)):
        value = _focus_value("Selic", int(event_ts.year))
        if value is not None:
            consenso = f"Focus Selic fim de {event_ts.year}: {term.fmt_br(value, 2, '%')} (não é consenso da reunião)"
    elif is_br and "ipca" in text and "ipca-15" not in text and "ipca15" not in text and "regional" not in text:
        monthly = _carregar_focus_mensais_raw()
        if monthly is not None and not monthly.empty:
            monthly = monthly.copy()
            monthly["Data"] = pd.to_datetime(monthly["Data"], errors="coerce")
            monthly["DataReferencia"] = pd.to_datetime(monthly["DataReferencia"], errors="coerce")
            if "baseCalculo" in monthly.columns:
                base_zero = monthly[pd.to_numeric(monthly["baseCalculo"], errors="coerce") == 0]
                if not base_zero.empty:
                    monthly = base_zero
            target = event_ts.to_period("M") - 1
            subset = monthly[(monthly["Indicador"] == "IPCA")
                             & (monthly["DataReferencia"].dt.to_period("M") == target)]
            if not subset.empty:
                item = subset.sort_values("Data").iloc[-1]
                consenso = (f"Focus IPCA {target.strftime('%m/%Y')}: "
                            f"{term.fmt_br(item['Mediana'], 2, '%')} "
                            f"(boletim {pd.Timestamp(item['Data']):%d/%m/%Y})")
    elif is_br and "pib" in text:
        value = _focus_value("PIB Total", int(event_ts.year))
        if value is not None:
            consenso = f"Focus PIB {event_ts.year}: {term.fmt_br(value, 2, '% no ano')} (não é o t/t do trimestre)"
    expectation = event_expectation(event, event_date)
    if expectation and {"measure", "current", "expected"} <= set(expectation):
        consenso = (f"{expectation['measure']}: {term.fmt_br(expectation['current'], 2, '%')} → "
                    f"{term.fmt_br(expectation['expected'], 2, '%')} esperado "
                    f"({expectation.get('expectation_label', '')})")
    elif expectation and expectation.get("esperado_texto"):
        # Consenso curado da agenda (formato próprio, sem measure).
        consenso = str(expectation["esperado_texto"])
    elif expectation and expectation.get("esperado") is not None:
        consenso = (f"{term.fmt_br(expectation['esperado'], 2)} "
                    f"{expectation.get('unidade', '')} "
                    f"({expectation.get('fonte', 'consenso curado')})").strip()
    return anterior, consenso


def _next_agenda_label() -> str | None:
    """Próximo catalisador cronológico (p/ conversa pronta da home)."""
    agenda = _agenda_ranked(30)
    if agenda.empty:
        return None
    agenda = agenda.sort_values(["_dias", "_score"], ascending=[True, False])
    row = agenda.iloc[0]
    dias = int(row["_dias"]) if pd.notna(row["_dias"]) else None
    quando = ("hoje" if dias == 0 else "amanhã" if dias == 1
              else f"em {dias} dias" if dias is not None else "")
    hora = str(row.get("hora_local") or "").strip()
    return (f"{clean_agenda_event(row['evento'])} "
            f"({format_agenda_date(row['data_inicio'], row['data_fim'], compact=True)}"
            + (f", {hora} Brasília" if hora else "")
            + (f", {quando}" if quando else "") + ")")


def _agenda_d_label(dias) -> str:
    """hoje / amanhã / D+N (convenção de mercado; D-1 lia invertido)."""
    if dias is None:
        return "—"
    return "hoje" if dias == 0 else "amanhã" if dias == 1 else f"D+{dias}"


def render_compact_agenda() -> None:
    """Agenda da abertura em tabela densa (mesmo componente da completa).

    Ordem cronológica; horário em Brasília; anterior/consenso Focus só
    quando comparável, resto declarado sem template. Completa (30 dias)
    fica no expander logo abaixo, na própria home.
    """
    agenda = _agenda_ranked(30)
    if not agenda.empty:
        agenda = agenda.sort_values(["_dias", "_score"], ascending=[True, False]).reset_index(drop=True)
    if agenda.empty:
        st.markdown('<p class="term-absence">Agenda indisponível nos próximos 30 dias na base aprovada.</p>',
                    unsafe_allow_html=True)
        return
    overview = _overview_data()
    hoje = agenda[agenda["_dias"] == 0]
    # Hoje inteiro (até 5) + próximos até completar 5 linhas, alinhado ao
    # fechamento ao lado (sem vazio de 350px sob "O que mudou").
    selected = pd.concat([hoje.head(5), agenda[agenda["_dias"] > 0].head(max(0, 5 - min(len(hoje), 5)))])
    rows = []
    if hoje.empty:
        rows.append('<p class="term-note">Sem evento programado para hoje na agenda aprovada; próximos:</p>')
    table_rows = []
    for _, row in selected.iterrows():
        event = clean_agenda_event(row.get("evento", ""))
        dias = int(row["_dias"]) if pd.notna(row["_dias"]) else None
        hora = str(row.get("hora_local") or "").strip()
        anterior, consenso = _agenda_anterior_consenso(event, row.get("data_fim"), overview, region=str(row.get("regiao") or ""))
        detail = " · ".join(part for part in [anterior if anterior != "—" else "",
                                              consenso if consenso != "—" else ""] if part)
        url = str(row.get("url") or "").strip()
        event_html = html.escape(event)
        if url.startswith(("http://", "https://")):
            event_html = f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{event_html} ↗</a>'
        table_rows.append(
            f"<tr><td class='num'><strong>{html.escape(_agenda_d_label(dias))}</strong>"
            f"<small>{html.escape(format_agenda_date(row.get('data_inicio'), row.get('data_fim'), compact=True))}"
            + (f" · {html.escape(hora)}" if hora else "") + "</small></td>"
            f"<td><strong>{event_html}</strong>"
            f"<small>{html.escape(str(row.get('regiao') or ''))} · impacto {html.escape(str(row.get('impacto') or ''))}"
            + (f" · {html.escape(detail)}" if detail else "") + "</small></td></tr>"
        )
    rows.append('<table class="term-table"><thead><tr><th class="num">Quando</th>'
                '<th>Evento</th></tr></thead><tbody>' + "".join(table_rows) + "</tbody></table>")
    rows.append('<p class="term-note">Horários em Brasília. Expectativa = Focus quando '
                'comparável; sem consenso comparável, nada é inventado.</p>')
    st.markdown("".join(rows), unsafe_allow_html=True)

def render_full_agenda(header: bool = True) -> None:
    """Agenda única em ordem cronológica; destaque = 6 maiores scores."""
    agenda = _agenda_ranked(30)
    if header:
        render_section_intro("AGENDA 30 DIAS", "Catalisadores em ordem cronológica",
                             "linhas destacadas = maior impacto × Brasil × proximidade · "
                             "anterior = último dado próprio · consenso só quando comparável")
    if agenda.empty:
        _absence_note("Agenda indisponível nos próximos 30 dias na base aprovada.")
        return
    overview = _overview_data()
    top_scores = set(agenda.nlargest(6, "_score").index)
    agenda = agenda.sort_values(["_dias", "_score"], ascending=[True, False])
    rows = []
    for position, (idx, row) in enumerate(agenda.iterrows()):
        event = clean_agenda_event(row.get("evento", ""))
        dias = int(row["_dias"]) if pd.notna(row["_dias"]) else None
        d_label = _agenda_d_label(dias)
        anterior, consenso = _agenda_anterior_consenso(event, row.get("data_fim"), overview, region=str(row.get("regiao") or ""))
        lens = build_event_lens(event, region=str(row.get("regiao") or ""),
                                context=str(row.get("por_que_importa") or ""))
        assets = " · ".join(lens["assets"])
        why = str(row.get("por_que_importa") or "—")
        # onde há número (anterior/consenso), ele substitui o template
        if anterior != "—" or consenso != "—":
            why = "—"
        highlight = ' class="row-highlight"' if idx in top_scores else ""
        time = str(row.get("hora_local") or "").strip()
        rows.append(
            f"<tr{highlight}><td class='num'><strong>{html.escape(d_label)}</strong>"
            f"<small>{html.escape(format_agenda_date(row.get('data_inicio'), row.get('data_fim'), compact=True))}"
            + (f" · {html.escape(time)}" if time else "") + "</small></td>"
            f"<td><strong>{html.escape(event)}</strong><small>{html.escape(str(row.get('regiao') or ''))} · "
            f"{html.escape(str(row.get('fonte') or ''))} · impacto {html.escape(str(row.get('impacto') or ''))}</small></td>"
            f"<td>{html.escape(anterior)}</td><td>{html.escape(consenso)}</td>"
            f"<td>{html.escape(why)}</td><td>{html.escape(assets)}</td></tr>"
        )
    _term_table(["Quando", "Evento", "Anterior", "Consenso Focus", "Por que importa", "Classes sensíveis"], rows)
    st.caption(f"{len(agenda)} eventos em 30 dias, em ordem cronológica; "
               "linhas destacadas são os 6 de maior score (impacto × Brasil × proximidade). "
               "Impacto é classificação editorial de priorização, não previsão de mercado.")


def render_data_quality(data: dict, view: str = "Saúde dos dados") -> dict | None:
    """Dados & Fontes em uma página: status em 1 linha + tabela das bases.

    Sem hero, sem cards de parabéns, sem sub-aba de metodologia: o assessor
    precisa saber o que está apto, o que está fora e qual a referência.
    """
    del data, view
    try:
        payload = json.loads(DATA_STATUS_JSON.read_text(encoding="utf-8"))
    except Exception:
        st.info("A auditoria das bases ainda não está disponível.")
        return None
    report = build_data_trust_report(payload)
    if not report["items"]:
        st.info("A auditoria ainda não possui fontes registradas.")
        return report
    tone = "ok" if not report["error_count"] and not report["attention_count"] else "warn"
    blocked = bool(report["error_count"]) or not report.get("audit_current", True)
    headline = "Leituras suspensas · " if blocked else ""
    st.markdown(
        f'<div class="term-statusline {tone}"><strong>{headline}Auditoria das bases</strong>'
        f'<span>{report["attention_count"] + report["error_count"]} fora da leitura '
        f'({report["attention_count"]} defasada(s) · {report["error_count"]} erro(s) bloqueante(s))</span>'
        f'<span>auditoria {html.escape(str(report["generated"]))} (Brasília) · validade 5 dias · '
        'base defasada sai da leitura automaticamente</span></div>',
        unsafe_allow_html=True,
    )
    items = sorted(report["items"], key=lambda i: (i["state"] == "ok", str(i["name"])))
    rows = []
    for item in items:
        state = str(item["state"])
        badge = "● apta" if state == "ok" else "● fora da leitura"
        rows.append(
            f'<tr class="{"row-ok" if state == "ok" else "row-warn"}">'
            f'<td><strong>{html.escape(str(item["name"]))}</strong><small>{html.escape(str(item["institution"]))}</small></td>'
            f'<td>{html.escape(str(item["purpose"]))}</td>'
            f'<td>{html.escape(str(item["cadence"]))}</td>'
            f'<td class="num">{html.escape(str(item["reference"]))}</td>'
            f'<td>{html.escape(str(item["used_in"]))}</td>'
            f'<td class="state">{badge}<small>{html.escape(str(item["state_label"]))}</small></td></tr>'
        )
    st.markdown(
        '<div class="term-table-wrap"><table class="term-table"><thead><tr>'
        '<th>Base</th><th>O que explica</th><th>Cadência</th><th>Referência</th>'
        '<th>Usada em</th><th>Estado</th></tr></thead><tbody>'
        + "".join(rows) + '</tbody></table></div>',
        unsafe_allow_html=True,
    )
    if report["attention_items"]:
        render_section_intro("SUSPENSÃO", "O que está suspenso e o próximo passo",
                             "base fora da leitura não entra em nenhum painel")
        for item in report["attention_items"]:
            st.markdown(
                f'<div class="term-note warn"><strong>{html.escape(str(item["name"]))}</strong> — '
                f'{html.escape(str(item["message"]))} Afeta: {html.escape(str(item["used_in"]))}. '
                f'Próximo passo: {html.escape(str(item["action"]))}</div>',
                unsafe_allow_html=True,
            )
    with st.expander("Metodologia em 30 segundos", expanded=False):
        st.markdown(
            "- **Coleta separada do site:** o painel só lê arquivos aprovados em `data/`; nenhuma fonte é consultada ao abrir a página.\n"
            "- **Auditoria antes da leitura:** cada base é classificada pela cadência natural da série; auditoria vencida (>5 dias) ou com erro suspende as leituras atuais.\n"
            "- **Três planos separados:** dado observado, expectativa (Focus, rotulado) e interpretação (matriz/risco, por regras auditáveis).\n"
            "- **Ausência declarada:** fonte fora da leitura vira aviso e some dos painéis — nunca é substituída por número inventado.\n"
            "- **Diferencial BR–EUA** compara juros nominais de 10 anos (ANBIMA × UST); não é EMBI+ nem CDS."
        )
    return report



def render_quality_summary(data: dict) -> None:
    del data
    try:
        payload = json.loads(DATA_STATUS_JSON.read_text(encoding="utf-8"))
    except Exception:
        payload = None
    summary = build_compact_quality_summary(payload)
    st.markdown(
        f"""
        <div class="quality-summary {html.escape(str(summary['tone']))}">
          <div><span class="quality-summary-dot"></span><strong>{html.escape(str(summary['label']))}</strong></div>
          <span>{html.escape(str(summary['detail']))}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


# =============================================================================
# ALOCAÇÃO — regime, classes com preço, riscos, Tesouro, %CDI, resumo cliente
# =============================================================================


def render_investment_lens(data: dict, allocation: list[dict]) -> None:
    """Regime + veredito com números + playbook (sem eixos Carrego/Duration/Risco)."""
    lens = build_investment_lens(data, allocation)
    summary = str(lens.get("summary") or "")
    def _playbook_text(item):
        # A evidência do regime já está no veredito; não repetir verbatim.
        text = str(item["text"]).replace(summary, "").replace("  ", " ").strip() if summary else str(item["text"])
        return text
    playbook = " · ".join(
        f'<span><strong>{html.escape(str(i["label"]))}:</strong> {html.escape(_playbook_text(i))}</span>'
        for i in lens.get("playbook") or []
    )
    st.markdown(
        f'<div class="term-verdict"><span class="term-verdict-kicker">REGIME · {html.escape(str(lens["regime"]))}</span>'
        f'<strong>{html.escape(str(lens["title"]))}</strong>'
        f'<span>{html.escape(str(lens["summary"]))}</span></div>'
        + (f'<div class="term-playbook">{playbook}</div>' if playbook else ""),
        unsafe_allow_html=True,
    )


def render_investment_impacts(digest: dict | None = None, compact: bool = False,
                              data: dict | None = None) -> None:
    """Tabela de classes: leitura | preço de referência | evidência | gatilho."""
    data = data if data is not None else _overview_data()
    allocation = (digest or {}).get("allocation") or _fallback_allocation_view(data)
    if not compact:
        render_investment_lens(data, allocation)
    if compact:
        allocation = allocation[:4]
    prices = {}
    try:
        for item in term.ticker_items(BASE_DIR, term.approved_sources(_current_trust_report())):
            prices[str(item.get("label", "")).lower()] = item
    except Exception:
        prices = {}

    def price_for(asset: str) -> str:
        a = asset.lower()
        keys = []
        if "pós" in a or "pos" in a:
            keys = ["cdi a.a.", "selic"]  # taxa corrente, não retorno passado
        elif "prefix" in a:
            keys = ["anbima 10a", "pré", "prefix"]
        elif "ipca" in a:
            return "— sem preço na base (taxas no Tesouro abaixo)"
        elif "bolsa" in a or "aç" in a:
            keys = ["ibovespa"]
        elif "dólar" in a or "dolar" in a or "exterior" in a:
            keys = ["ptax", "ust 10a", "vix"]
        elif "fii" in a or "imobili" in a or "fundos" in a or "crédito" in a or "credito" in a:
            return "— sem preço na base"
        for key in keys:
            for label, item in prices.items():
                if key in label:
                    return f'{html.escape(str(item.get("label")))} {html.escape(str(item.get("value")))}'
        return "—"

    rows = []
    for item in allocation:
        stance = str(item.get("stance") or "neutro")
        cls = {"favorece": "pos", "pede cautela": "warn"}.get(stance, "neu")
        mark = {"favorece": "▲", "pede cautela": "▼"}.get(stance, "●")
        rows.append(
            "<tr>"
            f'<td><strong>{html.escape(str(item.get("asset_class") or ""))}</strong></td>'
            f'<td class="stance {cls}">{mark} {html.escape(stance.capitalize())}</td>'
            f'<td class="num">{price_for(str(item.get("asset_class") or ""))}</td>'
            f'<td>{html.escape(str(item.get("evidence") or item.get("rationale") or "—"))}</td>'
            f'<td>{html.escape(str(item.get("watch") or "—"))}</td></tr>'
        )
    _term_table(["Classe", "Leitura", "Preço de referência", "Evidência atual", "O que muda a leitura"], rows)
    if not compact:
        st.markdown(
            '<div class="term-note">Interpretação por regras do painel a partir de dados observados — '
            "não é probabilidade de retorno nem recomendação; perfil, objetivos e suitability do cliente são indispensáveis.</div>",
            unsafe_allow_html=True,
        )


def render_digest_risks(digest: dict | None, data: dict | None = None) -> None:
    """Riscos em tabela com gatilho/alívio quantificados (limiar+atual+distância)."""
    del digest
    risk_lens = build_risk_lens(data or _overview_data())
    render_section_intro(
        "RISCOS MONITORADOS", str(risk_lens["regime"]),
        f'{risk_lens["elevated_count"]} elevado(s) · {risk_lens["attention_count"]} em atenção · '
        f'prioridade: {risk_lens["priority"]} · nível = pressão observada, não probabilidade')
    rows = []
    for item in risk_lens["risks"]:
        evidence = " · ".join(str(v) for v in item["evidence"])
        assets = ", ".join(str(a) for a in item["assets"])
        rows.append(
            f'<tr><td><strong>{html.escape(str(item["title"]))}</strong><small>{html.escape(assets)}</small></td>'
            f'<td class="stance {html.escape(str(item["tone"]))}">{html.escape(str(item["level"]).upper())}'
            f'<small>impacto {html.escape(str(item["impact"]))}</small></td>'
            f'<td>{html.escape(evidence)}</td>'
            f'<td>{html.escape(str(item["trigger"]))}</td>'
            f'<td>{html.escape(str(item["relief"]))}</td></tr>'
        )
    _term_table(["Risco / classes expostas", "Nível", "Evidência observada",
                 "Gatilho de piora (limiar · atual · distância)",
                 "Sinal de alívio (limiar · atual · distância)"], rows)


@st.cache_data(ttl=60 * 30, show_spinner=False)
def _tesouro_ultimo_dia_cached(path: str, modified_ns: int, size: int) -> pd.DataFrame:
    del modified_ns, size  # chave de cache por arquivo
    from paineis_rodada2 import tesouro_last_day
    return tesouro_last_day(path)


def render_tesouro_direto(data: dict | None = None) -> None:
    """Tesouro Direto último dia: taxa, spread vs curva, carry cenário, breakeven."""
    del data
    approved = term.approved_sources(_current_trust_report())
    render_section_intro("TESOURO DIRETO", "Títulos do último dia — taxa, spread e carry em cenário",
                         "observado (Tesouro Nacional) · carry é cenário rotulado, não promessa")
    if term.SRC_TESOURO not in approved:
        _absence_note("Tesouro Direto fora da leitura aprovada nesta auditoria; tabela omitida.")
        return
    path = DATA_DIR / "curvas_tesouro" / "tesouro_direto" / "tesouro_direto_bruto.csv"
    try:
        info = path.stat()
        frame = _tesouro_ultimo_dia_cached(str(path), info.st_mtime_ns, info.st_size)
    except OSError:
        frame = pd.DataFrame()
    if frame.empty:
        _absence_note("Arquivo do Tesouro Direto ausente/vazio na base local; tabela omitida.")
        return
    from paineis_rodada2 import (fisher_breakeven, interpolate_rate, tesouro_carry_12m,
                                tesouro_duration_years, tesouro_kind)
    base_date = frame["Data Base"].max()
    target_year = int((base_date + pd.DateOffset(months=12)).year)
    selic_focus = _focus_value("Selic", target_year) if term.SRC_FOCUS in approved else None
    ipca_focus = _focus_value("IPCA", target_year) if term.SRC_FOCUS in approved else None
    curve = term.curve_data(BASE_DIR) if term.SRC_CURVAS in approved else None
    pref_vertices = [(v["du"] / 252, v["rate"]) for v in (curve or {}).get("vertices", [])]
    real_vertices = [(v["du"] / 252, v["real"]) for v in (curve or {}).get("vertices", [])
                     if v["real"] is not None]
    # vértices exibidos são 1/2/3/5/10a; para spread usa a curva completa quando houver
    if curve:
        pref_vertices = list(zip(curve["years"], curve["rates"]))
        real_vertices = [(y, r) for y, r in zip(curve["years"], curve.get("real_rates") or [])
                         if r is not None]
    frame = frame.copy()
    frame["prazo_anos"] = (frame["Data Vencimento"] - base_date).dt.days / 365.25
    frame = frame[frame["prazo_anos"] > 0].copy()
    _kind_order = {"pos": 0, "pre": 1, "ipca": 2, "igpm": 3}
    frame["_kind"] = frame["Tipo Titulo"].map(lambda t: _kind_order.get(tesouro_kind(str(t)), 4))
    frame["_especial"] = frame["Tipo Titulo"].astype(str).str.contains("Educa|RendA", case=False).astype(int)
    frame = frame.sort_values(["_kind", "_especial", "prazo_anos"])
    rows = []  # (kind, especial, prazo_anos, html) p/ resumo + completo
    for _, item in frame.iterrows():
        tipo = str(item["Tipo Titulo"])
        kind = tesouro_kind(tipo)
        taxa = item["Taxa Compra Manha"]
        prazo = float(item["prazo_anos"])
        amortizante = any(t in tipo.casefold() for t in ("educa", "renda+"))
        zero_cupom = not amortizante and "semestrais" not in tipo.casefold()
        spread = None
        if kind == "pre" and zero_cupom and pref_vertices:
            reference = interpolate_rate(pref_vertices, prazo)
            spread = (float(taxa) - reference) * 100 if reference is not None and pd.notna(taxa) else None
        elif kind == "ipca" and zero_cupom and real_vertices:
            reference = interpolate_rate(real_vertices, prazo)
            spread = (float(taxa) - reference) * 100 if reference is not None and pd.notna(taxa) else None
        carry = None if amortizante else tesouro_carry_12m(kind, taxa, prazo_anos=prazo, selic_focus_pct=selic_focus, ipca_focus_pct=ipca_focus)
        if kind == "ipca":
            breakeven = fisher_breakeven(selic_focus, taxa)  # IPCA p/ empatar o pós (Selic Focus)
        elif kind == "pre" and real_vertices:
            reference_real = interpolate_rate(real_vertices, prazo)
            breakeven = fisher_breakeven(taxa, reference_real)  # IPCA p/ empatar IPCA+ da curva
        else:
            breakeven = None
        duration = tesouro_duration_years(tipo, prazo, taxa)
        agio = term.fmt_br(taxa, 2, "%") if kind == "pos" else "—"
        taxa_label = {"pos": "ágio s/ Selic", "pre": "prefixada", "ipca": "real s/ IPCA",
                      "igpm": "real s/ IGP-M"}.get(kind, "taxa")
        rows.append((kind, bool(amortizante) or "educa" in tipo.casefold() or "renda+" in tipo.casefold(), prazo,
            f"<tr><td><strong>{html.escape(tipo)}</strong><small>{html.escape(taxa_label)}</small></td>"
            f"<td class='num'>{pd.Timestamp(item['Data Vencimento']):%d/%m/%Y}<small>"
            f"{f'{int(round(prazo * 365.25))} dias' if prazo < 1 else term.fmt_br(prazo, 1, ' anos')}</small></td>"
            f"<td class='num'>{term.fmt_br(taxa, 2, '%')}</td>"
            f"<td class='num'>{term.fmt_br(spread, 0, ' bp', signed=True)}</td>"
            f"<td class='num'>{agio}</td>"
            f"<td class='num'>{term.fmt_br(carry, 2, '%')}</td>"
            f"<td class='num'>{term.fmt_br(breakeven, 2, '%')}</td>"
            f"<td class='num'>{term.fmt_br(duration, 1, ' anos')}</td></tr>"
        ))
    headers = ["Título", "Vencimento", "Taxa compra", "Spread vs curva ANBIMA",
               "Ágio Selic", "Carry 12m (cenário)", "IPCA breakeven p/ empatar",
               "Duration aprox. (zero-cupom)"]
    # Resumo por família nos vencimentos-chave; tabela completa preservada
    # no expander (Educa+/Renda+ ano a ano não dominam mais a aba).
    summary_idx = set()
    for kind, targets in (("pos", (2, 5)), ("pre", (2, 5, 10)),
                          ("ipca", (2, 5, 10)), ("igpm", (5,))):
        candidates = [(i, prazo) for i, (k, especial, prazo, _h) in enumerate(rows)
                      if k == kind and not especial]
        for target in targets:
            if candidates:
                summary_idx.add(min(candidates, key=lambda c: abs(c[1] - target))[0])
    summary_rows = [rows[i][3] for i in sorted(summary_idx)] or [r[3] for r in rows]
    _term_table(headers, summary_rows)
    with st.expander(f"Todos os títulos do Tesouro Direto ({len(rows)})", expanded=False):
        _term_table(headers, [r[3] for r in rows])
    st.caption(
        f"Fonte: Tesouro Nacional, data-base {base_date:%d/%m/%Y} (último dia do arquivo; leitura em chunks com cache). "
        f"Carry 12m em cenário: pós = Selic Focus fim de {target_year} {term.fmt_br(selic_focus, 2, '%')} + ágio; "
        f"pré = taxa travada; IPCA+ = (1+IPCA Focus {target_year} {term.fmt_br(ipca_focus, 2, '%')})(1+real)−1; "
        "IGP-M sem cenário Focus comparável = —. Breakeven: IPCA+ empata o pós (Selic Focus); "
        "pré empata o IPCA+ da curva interpolada. Spread só p/ zero-cupom dentro do prazo da curva ANBIMA (sem extrapolação); com cupons/amortização = —. "
        "Carry só p/ vencimento ≥12m e título não amortizante (Educa+/Renda+ = —). "
        "Duration só p/ zero-cupom sem cupons; com cupons/amortização = — (fluxo não está na base). "
        "Taxas brutas, antes de IR/taxas de custódia; sair antes do prazo é pelo preço de mercado do dia, que pode ser maior ou menor.")


def _return_12m(frame: pd.DataFrame):
    """Retorno 12m de série diária/mensal data/valor; None sem cobertura."""
    if frame is None or frame.empty or len(frame) < 2:
        return None, None
    last = frame.iloc[-1]
    target = pd.Timestamp(last["data"]) - pd.DateOffset(months=12)
    older = frame[frame["data"] <= target]
    if older.empty or float(older.iloc[-1]["valor"]) == 0:
        return None, None
    return (float(last["valor"]) / float(older.iloc[-1]["valor"]) - 1) * 100, pd.Timestamp(last["data"])


def render_returns_12m() -> None:
    """Ranking de retornos 12m (restaurado: sumiu na rodada 2 sem registro).

    Só séries existentes na base; Tesouro IPCA+ não tem série de preço na
    base, então não entra como retorno inventado.
    """
    approved = term.approved_sources(_current_trust_report())
    render_section_intro("RETORNOS", "Retornos acumulados em 12 meses",
                         "observado · passado não é promessa de retorno futuro")
    from paineis_rodada2 import cdi_accumulated_12m, real_rate_fisher
    rows_data = []
    accumulated = cdi_accumulated_12m(term._series(BASE_DIR, "data/curto_prazo/cdi_diario.csv")) \
        if term.SRC_CDI in approved else None
    if accumulated:
        rows_data.append(("CDI (pós-fixado)", accumulated["valor"], "BCB/B3 · CDI diário acumulado"))
    ibov, ibov_ref = _return_12m(term._series(BASE_DIR, "data/curto_prazo/ibovespa_ipea.csv")) \
        if term.SRC_IBOV in approved else (None, None)
    if ibov is not None:
        rows_data.append(("Ibovespa (preço, sem dividendos)", ibov, f"B3/Yahoo · até {ibov_ref:%d/%m/%Y}"))
    ptax, ptax_ref = _return_12m(term._series(BASE_DIR, "data/curto_prazo/ptax_venda.csv")) \
        if term.SRC_PTAX in approved else (None, None)
    if ptax is not None:
        rows_data.append(("Dólar PTAX (variação da moeda)", ptax, f"BCB · até {ptax_ref:%d/%m/%Y}"))
    ipca12 = term.ipca_12m_series(BASE_DIR) if term.SRC_IPCA in approved else pd.DataFrame()
    ipca_value = float(ipca12.iloc[-1]["valor"]) if not ipca12.empty else None
    if ipca_value is not None:
        rows_data.append(("IPCA 12m (inflação, p/ comparar)", ipca_value, "IBGE"))
    if accumulated and ipca_value is not None:
        rows_data.append(("CDI real 12m (CDI × IPCA, Fisher)",
                          real_rate_fisher(accumulated["valor"], ipca_value), "cálculo próprio"))
    if not rows_data:
        _absence_note("Séries de retorno fora da leitura aprovada nesta auditoria.")
        return
    rows_data.sort(key=lambda item: item[1], reverse=True)
    rows = [f"<tr><td><strong>{html.escape(label)}</strong></td>"
            f"<td class='num term-{term._tone(value)}'>{term.fmt_br(value, 2, '%', signed=True)}</td>"
            f"<td>{html.escape(source)}</td></tr>" for label, value, source in rows_data]
    _term_table(["Classe / referência", "Retorno 12m", "Fonte"], rows)
    st.caption("Tesouro IPCA+/prefixado não entra: a base não tem série de preço dos títulos; "
               "taxa e carry em cenário estão na tabela do Tesouro Direto abaixo.")


def render_amount_simulator(data: dict) -> None:
    """Simulador simples restaurado: quanto rende um valor em 12 meses.

    Cenário rotulado com taxas atuais/Focus, antes de IR e taxas — não é
    projeção nem recomendação. Era a sub-aba Simulador, cortada na rodada 2.
    """
    approved = term.approved_sources(_current_trust_report())
    render_section_intro("SIMULADOR", "Quanto rende em 12 meses — cenário com taxas de hoje",
                         "antes de IR/taxas · cenário, não promessa")
    amount = st.number_input("Valor aplicado (R$)", min_value=0.0, value=100_000.0,
                             step=10_000.0, format="%.2f", key="sim_amount")
    from paineis_rodada2 import cdi_accumulated_12m
    selic = (data.get("selic") or {}).get("valor")
    ipca_focus = _focus_value("IPCA", pd.Timestamp.now().year + 1) if term.SRC_FOCUS in approved else None
    curve = term.curve_data(BASE_DIR) if term.SRC_CURVAS in approved else None
    vertices = {v["years"]: v for v in (curve or {}).get("vertices", [])}
    scenarios = []
    if selic is not None:
        scenarios.append(("Pós-fixado a 100% do CDI ≈ Selic atual", float(selic),
                          f"Selic {term.fmt_br(selic, 2, '% a.a.')} mantida por 12m (hipótese)"))
    if 5 in vertices:
        scenarios.append(("Prefixado 5a (curva ANBIMA)", float(vertices[5]["rate"]),
                          "taxa travada se carregar; marcação a mercado oscila"))
        if vertices[5].get("real") is not None and ipca_focus is not None:
            real = float(vertices[5]["real"])
            scenarios.append(("IPCA+ 5a (curva ANBIMA × Focus)",
                              ((1 + ipca_focus / 100) * (1 + real / 100) - 1) * 100,
                              f"real {term.fmt_br(real, 2, '%')} + IPCA Focus "
                              f"{term.fmt_br(ipca_focus, 2, '%')} (expectativa)"))
    accumulated = cdi_accumulated_12m(term._series(BASE_DIR, "data/curto_prazo/cdi_diario.csv")) \
        if term.SRC_CDI in approved else None
    if accumulated:
        scenarios.append(("CDI dos últimos 12m (passado, p/ referência)", accumulated["valor"],
                          "o que rendeu, não o que vai render"))
    if not scenarios:
        _absence_note("Taxas fora da leitura aprovada; simulador omitido.")
        return
    rows = []
    for label, rate, basis in scenarios:
        gain = amount * rate / 100
        rows.append(f"<tr><td><strong>{html.escape(label)}</strong></td>"
                    f"<td class='num'>{term.fmt_br(rate, 2, '%')}</td>"
                    f"<td class='num'>R$ {term.fmt_br(gain, 2)}</td>"
                    f"<td class='num'>R$ {term.fmt_br(amount + gain, 2)}</td>"
                    f"<td>{html.escape(basis)}</td></tr>")
    _term_table(["Cenário 12m", "Taxa", "Rendimento bruto", "Total bruto", "Base do cenário"], rows)
    st.caption("Bruto, antes de IR regressivo, custódia e taxas. Compare com a equivalência "
               "%CDI líquido ao lado para CDB × LCI/LCA.")


def render_cdi_equivalence() -> None:
    """Equivalência %CDI líquido de IR regressivo: CDB tributado vs LCI/LCA isenta."""
    from paineis_rodada2 import cdb_pct_cdi_to_match_lci, ir_aliquota, lci_pct_cdi_equivalent
    render_section_intro("RESPOSTA RÁPIDA", "Equivalência %CDI líquido de IR — CDB vs LCI/LCA",
                         "cálculo puro rotulado · regra geral do IR regressivo")
    rows = []
    for label, dias in [("até 180 dias", 180), ("181–360 dias", 360),
                        ("361–720 dias", 720), ("acima de 720 dias", 721)]:
        rows.append(
            f"<tr><td><strong>{label}</strong></td>"
            f"<td class='num'>{term.fmt_br(ir_aliquota(dias), 1, '%')}</td>"
            f"<td class='num'>{term.fmt_br(cdb_pct_cdi_to_match_lci(100, dias), 1, '% do CDI')}</td>"
            f"<td class='num'>{term.fmt_br(lci_pct_cdi_equivalent(100, dias), 1, '% do CDI')}</td>"
            f"<td class='num'>{term.fmt_br(cdb_pct_cdi_to_match_lci(90, dias), 1, '% do CDI')}</td></tr>")
    _term_table(["Prazo", "IR sobre o rendimento", "CDB p/ empatar LCI 100% CDI",
                 "LCI equivalente a CDB 100% CDI", "CDB p/ empatar LCI 90% CDI"], rows)
    st.caption("Cálculo próprio, sem dado de mercado: ignora FGC, liquidez, carência, risco do emissor e "
               "IOF (primeiros 30 dias). LCI/LCA isentas para pessoa física na regra geral vigente.")


def build_client_summary(data: dict) -> str:
    """Resumo copiável p/ cliente: prosa curta, número com data, sem jargão.

    Mesma voz da conversa pronta (abertura_assessor.conversation_texts):
    uma ideia, tradução sem recomendar ativo, fonte/disclaimer só na
    última linha. Regime/stance são linguagem interna do painel e não
    vão para o cliente.
    """
    selic = (data.get("selic") or {}).get("valor")
    ipca = (data.get("ipca") or {}).get("acum_12m")
    agenda = _agenda_ranked(30)
    if not agenda.empty:
        agenda = agenda.sort_values(["_dias", "_score"], ascending=[True, False])
    next_event = None
    if not agenda.empty:
        row = agenda.iloc[0]
        next_event = (f"{clean_agenda_event(row['evento'])} "
                      f"({format_agenda_date(row['data_inicio'], row['data_fim'], compact=True)})")
    today = pd.Timestamp.now().strftime("%d/%m/%Y")
    facts = []
    if selic is not None:
        facts.append(f"Selic em {term.fmt_br(selic, 2, '% a.a.')} ({today})")
    if ipca is not None:
        facts.append(f"IPCA de {term.fmt_br(ipca, 2, '%')} em 12 meses")
    body = f"Resumo de {today}, em poucas linhas: "
    body += ("; ".join(facts) + ". ") if facts else ""
    if selic is not None and ipca is not None and float(selic) > float(ipca):
        body += (f"Na prática, o juro segue quase {term.fmt_br(float(selic) - float(ipca), 0)} "
                 "pontos acima da inflação de 12 meses — quem não precisa correr risco "
                 "continua sendo bem pago para não correr, e quem tem parcela de risco "
                 "deve mantê-la no tamanho combinado, sem decidir pela manchete do dia. ")
    if next_event:
        body += f"O próximo dado que pode mexer com essa leitura é {next_event}. "
    body += ("Se quiser, a gente olha juntos o que isso significa para os prazos e "
             "pesos da sua carteira.")
    source = "Fontes: BCB e IBGE, nos fechamentos citados. Informativo, sem recomendação."
    return body + "\n" + source


def render_client_summary(data: dict) -> None:
    """Conversa pronta também em Alocação: mesmo gerador da home, sem divergir."""
    from home_dashboard import _conversation_panel
    _conversation_panel(BASE_DIR, term.approved_sources(_current_trust_report()),
                        data, agenda_label=_next_agenda_label())

def render_visao_geral(digest: dict | None = None, data: dict | None = None) -> None:
    del digest
    from home_dashboard import render_dashboard
    data = data if data is not None else _overview_data()
    if not _summary_inputs_available(data):
        render_quality_summary(data)
        return
    render_dashboard(data, render_agenda=render_compact_agenda,
                     approved=term.approved_sources(_current_trust_report()),
                     agenda_label=_next_agenda_label(),
                     render_full_agenda=lambda: render_full_agenda(header=False))












# =============================================================================
# STREAMLIT - INTERFACE
# =============================================================================




def _file_cache_key(path: Path) -> tuple[int, int] | None:
    """Cria uma chave leve para invalidar caches quando um CSV local muda."""
    try:
        stat = path.stat()
        return (
            int(getattr(stat, "st_mtime_ns", stat.st_mtime * 1e9)),
            int(stat.st_size),
        )
    except Exception:
        return None


def _load_focus_inputs() -> tuple[pd.DataFrame, pd.DataFrame]:
    return (
        get_tabela_focus(_file_cache_key(FOCUS_CACHE_FILE)),
        get_tabela_focus_top5(_file_cache_key(FOCUS_TOP5_CACHE_FILE)),
    )


def _load_news_input() -> pd.DataFrame:
    return get_noticias(_file_cache_key(NOTICIAS_CSV))




def _segmented_navigation(label: str, options: list[str], *, key: str) -> str:
    """Navega sem permitir que um segundo clique desmarque a página atual."""
    def preserve_selection():
        last_key = f"{key}_last_selection"
        current = st.session_state.get(key)
        st.session_state[key] = current or st.session_state.get(last_key, options[0])
        st.session_state[last_key] = st.session_state[key]

    if key not in st.session_state:
        st.session_state[key] = options[0]
    selected = st.segmented_control(
        label,
        options,
        selection_mode="single",
        on_change=preserve_selection,
        key=key,
        label_visibility="collapsed",
        width="stretch",
    )
    return selected or options[0]


def main():
    st.set_page_config(
        page_title="Observatório Macro",
        page_icon="◈",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    load_theme_css()
    report = _current_trust_report()
    render_app_header(report)
    render_ticker(report)

    primary_page = _segmented_navigation(
        "Navegação principal",
        ["Hoje", "Brasil", "Alocação", "Dados & Fontes"],
        key="primary_navigation",
    )

    if (not report["audit_current"] or report["error_count"]) and primary_page != "Dados & Fontes":
        reason = report["audit_message"] if not report["audit_current"] else "A auditoria identificou erros bloqueantes"
        st.warning(reason + ". As leituras atuais ficam suspensas até a atualização e validação das bases.")
        render_data_quality({})
    elif primary_page == "Hoje":
        render_visao_geral()
    elif primary_page == "Brasil":
        # Página única, sem sub-abas: Mercados e curva → régua do juro real →
        # Expectativas → núcleos/externo → Atividade → Crédito. Régua e
        # núcleos/externo desceram da home na unificação (detalhe, não abertura).
        st.markdown(
            '<div class="term-edition"><span><b>BRASIL</b> · aprofundamento — '
            'mercados e curva, expectativas, atividade e crédito nesta página</span></div>',
            unsafe_allow_html=True,
        )
        render_bloco1_observatorio_mercado(
            df_focus=pd.DataFrame(), df_focus_top5=pd.DataFrame(),
            df_selic=pd.DataFrame(), df_cdi=get_tabela_cdi(),
            df_ptax=pd.DataFrame(), df_ibov_curto=pd.DataFrame(),
        )
        from home_dashboard import _nucleos_externo_panel, _real_rate_panel
        _approved = term.approved_sources(report)
        _real_rate_panel(BASE_DIR, _approved, _overview_data())
        df_focus, df_focus_top5 = _load_focus_inputs()
        render_bloco_expectativas_focus(df_focus=df_focus, df_focus_top5=df_focus_top5)
        _nucleos_externo_panel(BASE_DIR, _approved)
        render_bloco5_atividade(df_ativ=pd.DataFrame())
        render_bloco_credito_condicoes()
    elif primary_page == "Alocação":
        # Decisão numa página: veredito → matriz com preço + tradução por
        # perfil (desceu da home) → riscos → retornos → Tesouro resumido →
        # ferramentas → conversa pronta. Agenda completa vive na home.
        st.markdown(
            '<div class="term-edition"><span><b>ALOCAÇÃO</b> · decisão por classe — '
            'preço, evidência, gatilho e conversa com o cliente</span></div>',
            unsafe_allow_html=True,
        )
        overview = _overview_data()
        if _summary_inputs_available(overview):
            render_investment_impacts(compact=False, data=overview)
            from home_dashboard import _profile_panel
            _profile_panel(overview)
            render_digest_risks(None, overview)
            render_returns_12m()
            render_tesouro_direto(overview)
            tool_col, cdi_col = st.columns([1, 1], gap="medium")
            with tool_col:
                render_amount_simulator(overview)
            with cdi_col:
                render_cdi_equivalence()
            render_client_summary(overview)
        else:
            st.info("Leitura de alocação suspensa: faltam insumos aprovados nesta edição.")
    else:
        render_data_quality({})

    st.markdown(
        """
        <footer class="app-footer term-footer">
          <div><strong>Observatório Macro</strong>
          <span>Fontes: BCB · IBGE · ANBIMA · Tesouro · FGV · Yahoo/FRED</span></div>
          <span>observado ≠ expectativa ≠ interpretação ·
          conteúdo informativo, sem recomendação de investimento</span>
        </footer>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
