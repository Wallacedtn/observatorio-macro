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

from weekly_call import coletar_dados_weekly_call, gerar_weekly_call
from typing import Optional, Dict, List, Tuple
from functools import lru_cache
from pathlib import Path
from dados_macro_fiscal_br import carregar_dados_macro_fiscal_br
from di_futuro_b3 import carregar_historico_di_futuro
from caged_saldo_brasil import carregar_caged_saldo_csv, atualizar_caged_saldo_brasil_csv
from fgv_confianca import resumo_fgv_indice
import re
import html
import html as _html
import json

from config import (
    ALLOW_NETWORK,
    DATA_STATUS_JSON,
    DATA_NOTICIAS_IMG_DIR,
    AGENDA_RELEASES_CSV,
    AGENDA_RELEASES_STATUS_JSON,
    NOTICIAS_CSV,
    WEEKLY_CALL_STATUS_JSON,
    WEEKLY_CALL_TXT,
    ITAU_BBA_CENARIO_BR_RESUMO_TXT,
    ITAU_BBA_CENARIO_BR_TEXTO_TXT,
    ITAU_BBA_CENARIO_BR_META_JSON,
    ITAU_BBA_MACRO_VISAO_RESUMO_TXT,
    ITAU_BBA_MACRO_VISAO_TEXTO_TXT,
    ITAU_BBA_MACRO_VISAO_META_JSON,
    ITAU_BBA_RESUMO_MERCADO_TXT,
    ITAU_BBA_RESUMO_MERCADO_META_JSON,
)

from agenda_releases import carregar_agenda_releases_csv


from risco_brasil_spread_10y import (
    atualizar_spread_10y,
    carregar_risco_brasil_spread_10y,
    CSV_SPREAD,
)

from bloco_curto_prazo_br import (
    render_bloco_curto_prazo_br,
    metric_card,
    _inject_ion_css_curto_prazo,
    ICON_PERCENT,
    ICON_CHART,
    ICON_DOLLAR,
    _format_delta_br,
)

from dados_curto_prazo_br import carregar_dados_curto_prazo_br

from curvas_anbima import (
    montar_curva_anbima_hoje,
    montar_curva_anbima_variacoes as _montar_curva_anbima_variacoes_raw,
)

from di_futuro_b3 import carregar_historico_di_futuro
from ibovespa_ipea import carregar_historico_ibovespa

from bloco_curto_prazo_br import (
    render_bloco_curto_prazo_br,
    metric_card,
    _inject_ion_css_curto_prazo,
    ICON_PERCENT,
    ICON_CHART,
    ICON_DOLLAR,
)
from analise_tesouro_vs_curva import (
    comparar_tesouro_pre_vs_curva,
    comparar_tesouro_ipca_vs_curva,
)
from tesouro_direto import carregar_tesouro_ultimo_dia
from noticias import carregar_noticias_csv
from credito_bcb import carregar_series_credito, resumir_serie_credito
from expectativas_focus import (
    clean_agenda_event,
    focus_history,
    focus_summary,
    format_agenda_date,
    prepare_agenda_events,
)
from conteudo_curadoria import (
    prepare_editorial_news,
    report_freshness,
    select_editorial_highlights,
)
from content_lens import build_content_briefing
from data_trust_lens import build_data_trust_report
from investment_lens import build_investment_lens
from radar_lens import build_event_lens, summarize_event_lenses
from risk_lens import build_risk_lens
from mercados_globais import carregar_mercados_globais_csv, ultimo_registro_disponivel
import logging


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

@st.cache_data(ttl=60 * 5)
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
        df.to_csv(FOCUS_MENSAIS_CACHE_FILE, index=False)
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
            df_cache = pd.read_csv(FOCUS_CACHE_FILE)
            return _enriquecer_df_focus_anuais(df_cache)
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
        df.to_csv(FOCUS_CACHE_FILE, index=False)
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
            df_cache = pd.read_csv(FOCUS_TOP5_CACHE_FILE)
            return _enriquecer_df_focus_top5(df_cache)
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
        df.to_csv(FOCUS_TOP5_CACHE_FILE, index=False)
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
        df_12m = df[df["data"] >= corte_12m]
        if not df_12m.empty:
            fator_12m = (1 + df_12m["valor"] / 100).prod()
            cdi_12m = (fator_12m - 1) * 100.0
        else:
            cdi_12m = float("nan")

        # ---------- CDI em 24 meses ----------
        corte_24m = data_ult - relativedelta(years=2)
        df_24m = df[df["data"] >= corte_24m]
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

        fonte = "Ipeadata (GM366_IBVSP366)"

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
                "Fonte": "Ipeadata",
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



def render_bloco_termometro_macro_br() -> None:
    """
    Termômetro macro – Brasil com dados reais onde já temos back-end pronto:
      1) Selic Meta (Copom)
      2) DI Futuro ~5 anos
      3) IPCA do mês (m/m vs Focus)
      7) Câmbio BRL/USD (PTAX)
      8) Ibovespa – nível / variação no ano

    Os demais ainda ficam com números de exemplo, só layout.
    """
    _inject_ion_css_curto_prazo()

    # -----------------------------
    # Carrega curto prazo (Selic, PTAX, Ibov, DI)
    # -----------------------------
    try:
        dados = carregar_dados_curto_prazo_br()
    except Exception:
        dados = None

    moeda = getattr(dados, "moeda_juros", None) if dados is not None else None
    ativos = getattr(dados, "ativos_domesticos", None) if dados is not None else None

    # -----------------------------
    # Macro / fiscal (IBC-Br, etc.)
    # -----------------------------
    dados_macro = carregar_dados_macro_fiscal_br()

    ibc_nivel = dados_macro.ibcbr_nivel
    ibc_var_mom = dados_macro.ibcbr_var_mom
    ibc_var_aa = dados_macro.ibcbr_var_aa
    ibc_var_3m = dados_macro.ibcbr_var_3m_dessaz
    ibc_ref = dados_macro.ibcbr_referencia

   
    divida_nivel = dados_macro.divida_bruta_pct_pib
    divida_delta_mom = dados_macro.divida_bruta_delta_pp_12m  # ainda é m/m
    divida_12m_ago = dados_macro.divida_bruta_pct_pib_12m_atras
    divida_24m_ago = dados_macro.divida_bruta_pct_pib_24m_atras
    divida_ref = dados_macro.divida_bruta_referencia

    # Δ a/a em p.p. (nível atual – nível do mesmo mês há 12m)
    divida_delta_aa = None
    if (divida_nivel is not None) and (divida_12m_ago is not None):
        divida_delta_aa = divida_nivel - divida_12m_ago

    # badge com a referência da dívida, se existir (ex.: "10/2025")
    badge_divida = divida_ref or "vs a/a (p.p.)"


    primario_mes_real_bi = dados_macro.primario_mes_real_bi
    primario_mes_delta_real_bi_aa = dados_macro.primario_mes_delta_real_bi_aa
    receita_real_var_aa_pct = dados_macro.receita_real_var_aa_pct
    despesa_real_var_aa_pct = dados_macro.despesa_real_var_aa_pct
    primario_ano_real_bi = dados_macro.primario_ano_real_bi
    primario_ano_real_bi_prev = dados_macro.primario_ano_real_bi_prev


    # -----------------------------
    # IPCA + Focus (já vem do próprio indicadores_macro)
    # -----------------------------
    try:
        resumo_ipca = resumo_ipca_com_focus_mensal()
    except Exception:
        resumo_ipca = {}

    ipca_referencia = resumo_ipca.get("referencia")
    ipca_mensal = resumo_ipca.get("mensal")
    ipca_focus_mensal = resumo_ipca.get("focus_mensal")
    ipca_surpresa_mensal = resumo_ipca.get("surpresa_mensal")

    st.markdown("#### Termômetro Macro – Brasil")

    # =====================================================
    # LINHA 1
    # =====================================================
    col1, col2, col3, col4 = st.columns(4)

    # 1) Selic meta – Δ vs última reunião do Copom
    with col1:
        selic_atual = getattr(moeda, "selic_meta", None) if moeda is not None else None
        selic_ultima = (
            getattr(moeda, "selic_ultima_decisao", None) if moeda is not None else None
        )

        selic_delta = None
        if selic_atual is not None and selic_ultima is not None:
            # seta = Selic atual – Selic na ÚLTIMA reunião
            selic_delta = selic_atual - selic_ultima

        # datas vindas do objeto "moeda"
        data_proxima = getattr(moeda, "selic_referencia", None)           # próxima reunião
        data_ultima = getattr(moeda, "selic_data_ultima_reuniao", None)   # última reunião

        # Canto superior direito → PRÓXIMA reunião do Copom
        badge_selic = f"Próx. Copom {data_proxima}" if data_proxima else "Próx. Copom"

        # Texto de baixo → data da ÚLTIMA reunião + explicação do delta
        if data_ultima:
            selic_subtext = f"Última decisão do Copom: {data_ultima}"
        else:
            selic_subtext = "Δ vs última decisão do Copom"
        
        # Texto do botão "i" (tooltip), explicando a data do canto superior direito
        if data_proxima and data_ultima:
            info_selic = (
                f"A data no canto superior direito ({badge_selic}) indica a "
                f"**próxima reunião do Copom**. O valor do card é a Selic meta "
                f"atual, e a seta compara com a taxa definida na última reunião "
                f"({data_ultima})."
            )
        elif data_proxima:
            info_selic = (
                f"A data no canto superior direito ({badge_selic}) indica a "
                "próxima reunião do Copom. A variação mostra a diferença em "
                "pontos percentuais entre a Selic atual e a última decisão."
            )
        else:
            info_selic = (
                "Quando houver calendário definido, a data no canto superior "
                "direito mostrará a próxima reunião do Copom. O valor do card é "
                "a Selic meta atual e a seta compara com a última decisão disponível."
            )

        metric_card(
            label="Selic meta vs última decisão do Copom",
            value=selic_atual,
            delta=selic_delta,
            fmt_value="{:.2f}",
            value_is_pct=True,   # 15,00 sem símbolo de %
            delta_is_pp=True,     # delta em p.p.
            badge=badge_selic,
            icon_html=ICON_PERCENT,
            subtext=selic_subtext,
            info_text=info_selic,
        )


    # 2) DI Futuro ~5 anos (ex.: DI Jan/31)
    with col2:
        # tenta extrair tudo direto do histórico da B3 (CSV local)
        selecao_di5 = None
        try:
            df_hist_di = carregar_historico_di_futuro()
            selecao_di5 = selecionar_contrato_di_5_anos(df_hist_di)
        except Exception:
            selecao_di5 = None

        if selecao_di5:
            di5_taxa = selecao_di5["taxa_atual"]
            taxa_d_1 = selecao_di5["taxa_d_1"]
            taxa_inicio_ano = selecao_di5["taxa_inicio_ano"]
            di5_ticker = selecao_di5["ticker"]

            di5_delta = None
            if (di5_taxa is not None) and (taxa_d_1 is not None):
                di5_delta = di5_taxa - taxa_d_1

            di5_delta_ano = None
            if (di5_taxa is not None) and (taxa_inicio_ano is not None):
                di5_delta_ano = di5_taxa - taxa_inicio_ano

            di5_fonte = "Curva DI Futuro B3 (CSV local)"
        else:
            # fallback: usa os valores calculados em dados_curto_prazo_br
            di5_taxa = getattr(ativos, "di_5_anos_taxa", None) if ativos is not None else None
            di5_delta = getattr(ativos, "di_5_anos_delta", None) if ativos is not None else None
            di5_fonte = (
                getattr(ativos, "di_5_anos_fonte_delta", None) if ativos is not None else None
            )
            di5_ticker = (
                getattr(ativos, "di_5_anos_ticker", None) if ativos is not None else None
            )
            di5_delta_ano = (
                getattr(ativos, "di_5_anos_delta_ano", None) if ativos is not None else None
            )

        # título no padrão pedido: "DI1N29 (B3) vs d-1"
        if di5_ticker:
            titulo_di5 = f"{di5_ticker} (B3) vs d-1"
        else:
            titulo_di5 = "DI Futuro ~5 anos (B3) vs d-1"

        # badge: última data do contrato escolhido
        di5_referencia = obter_referencia_di_futuro()
        badge_di5 = di5_referencia or "VS D-1"

        # subtexto: resumo desde início do ano
        subtext_di5 = None
        if di5_delta_ano is not None:
            if abs(di5_delta_ano) < 0.01:
                subtext_di5 = "estável vs início do ano"
            elif di5_delta_ano > 0:
                subtext_di5 = (
                    "abriu "
                    + _format_delta_br(abs(di5_delta_ano), 2)
                    + " p.p. desde o início do ano"
                )
            else:
                subtext_di5 = (
                    "fechou "
                    + _format_delta_br(abs(di5_delta_ano), 2)
                    + " p.p. desde o início do ano"
                )

        # texto do botão "i"
        if di5_referencia:
            info_di5 = (
                f"A data no canto superior direito ({badge_di5}) indica o "
                "último pregão com dado disponível para o contrato de DI "
                "mostrado no título do card. "
                "O valor principal é a taxa anualizada desse DI futuro e a seta "
                "mostra a variação, em pontos percentuais, em relação ao "
                "fechamento do dia útil anterior (D-1). "
                "O texto abaixo resume quanto essa taxa abriu ou fechou, em "
                "pontos percentuais, desde o início do ano."
            )
        else:
            info_di5 = (
                "Este card mostra a taxa anualizada de um contrato de DI futuro "
                "(~5 anos). A seta compara a taxa de hoje com o fechamento do "
                "dia útil anterior (D-1). Quando houver dado atualizado, a data "
                "no canto superior direito passará a indicar o último pregão "
                "com informação disponível."
            )

        if di5_taxa is not None:
            metric_card(
                label=titulo_di5,
                value=di5_taxa,
                delta=di5_delta,
                fmt_value="{:.2f}",
                value_is_pct=True,
                delta_is_pp=True,
                badge=badge_di5,
                icon_html=ICON_PERCENT,
                subtext=subtext_di5,
                info_text=info_di5,
            )
        else:
            cdi_mes = getattr(moeda, "cdi_acumulado_mes", None) if moeda is not None else None
            cdi_ano = getattr(moeda, "cdi_no_ano", None) if moeda is not None else None
            cdi_12m = getattr(moeda, "cdi_em_12_meses", None) if moeda is not None else None
            try:
                cdi_df = buscar_cdi_diario().sort_values("data")
                cdi_ref = pd.Timestamp(cdi_df.iloc[-1]["data"]).strftime("%d/%m/%Y") if not cdi_df.empty else ""
            except Exception:
                cdi_ref = ""
            cdi_parts = []
            if cdi_ano is not None:
                cdi_parts.append(f"ano: {_format_delta_br(cdi_ano, 2)}%")
            if cdi_12m is not None:
                cdi_parts.append(f"12m: {_format_delta_br(cdi_12m, 2)}%")
            metric_card(
                label="CDI acumulado no mês",
                value=cdi_mes,
                delta=None,
                fmt_value="{:.2f}",
                value_is_pct=True,
                delta_is_pp=False,
                badge=cdi_ref or "último fechamento",
                icon_html=ICON_PERCENT,
                subtext=" | ".join(cdi_parts) or "Retorno acumulado da taxa DI no período.",
                info_text=(
                    "O CDI acompanha de perto a Selic e funciona como principal referência dos investimentos pós-fixados. "
                    "O card mostra o retorno acumulado no mês e, abaixo, os acumulados do ano e de 12 meses."
                ),
            )


    # 3) IPCA – variação mensal (mesmo padrão do Curto Prazo)
    with col3:
        # badge: referência do mês (ex.: "10/2025")
        badge_ipca = ipca_referencia or "mês ref."

        # texto padrão
        subtext_ipca = "IPCA mensal x mediana Focus."

        focus_str = None
        if ipca_focus_mensal is not None:
            focus_str = f"{_format_delta_br(ipca_focus_mensal, 2)}%"

        # se tiver Focus, mostra: "Mediana Focus para o mês: X,XX%"
        if (ipca_mensal is not None) and (focus_str is not None):
            subtext_ipca = f"Mediana Focus para o mês: {focus_str}"
        
        # Texto do botão "i" (tooltip), explicando a data do canto superior direito
        if badge_ipca and ipca_mensal is not None:
            info_ipca = (
                f"A data no canto superior direito ({badge_ipca}) indica o "
                "mês de referência do último dado de IPCA divulgado pelo IBGE. "
                "O valor do card é a variação percentual do IPCA naquele mês, "
                "e a seta mostra a diferença, em pontos percentuais (p.p.), "
                "entre o IPCA realizado e a mediana das expectativas Focus "
                "para esse mesmo mês."
            )
        elif badge_ipca:
            info_ipca = (
                f"A data no canto superior direito ({badge_ipca}) indica o "
                "mês de referência do IPCA mais recente disponível. Quando o "
                "dado for atualizado, o valor do card mostrará a variação "
                "percentual desse mês e a seta comparará com a mediana Focus."
            )
        else:
            info_ipca = (
                "Este card mostra a variação mensal do IPCA e compara o dado "
                "divulgado pelo IBGE com a mediana das expectativas Focus "
                "para o mesmo mês."
            )


        metric_card(
            "IPCA – variação mensal",
            ipca_mensal,              # valor principal (IBGE)
            ipca_surpresa_mensal,     # Δ vs Focus (em p.p.)
            fmt_value="{:.2f}",
            value_is_pct=True,        # X,XX%
            delta_is_pp=True,         # seta: X,XX p.p.
            badge=badge_ipca,         # "10/2025", por exemplo
            icon_html=ICON_PERCENT,
            subtext=subtext_ipca,
            info_text=info_ipca,
        )


    # 4) IBC-Br – nível / variação (dados reais)
    with col4:
        partes_ibc = []

        if ibc_var_3m is not None:
            partes_ibc.append(f"3m (dessaz.): {_format_delta_br(ibc_var_3m, 2)}%")

        if ibc_var_aa is not None:
            partes_ibc.append(f"a/a (sem ajuste): {_format_delta_br(ibc_var_aa, 2)}%")

        if partes_ibc:
            subtext_ibc = " | ".join(partes_ibc)
        else:
            subtext_ibc = (
                "Variações em 3m e a/a não disponíveis "
                "(erro ao carregar séries)."
            )
        # Texto do botão "i" (tooltip), explicando a data do canto superior direito
        if ibc_ref and ibc_var_mom is not None:
            info_ibc = (
                f"A data no canto superior direito ({ibc_ref}) indica o mês de "
                "referência do IBC-Br mais recente divulgado pelo Banco "
                "Central. O valor do card é o nível do índice de atividade, "
                "e a seta mostra a variação percentual dessazonalizada em "
                "relação ao mês imediatamente anterior (M-1). "
                "O texto abaixo resume as variações em 3 meses "
                "(dessazonalizado) e em 12 meses (sem ajuste sazonal), "
                "quando disponíveis."
            )
        elif ibc_ref:
            info_ibc = (
                f"A data no canto superior direito ({ibc_ref}) indica o mês de "
                "referência do IBC-Br mais recente disponível. Quando a série "
                "está completa, o card mostra a variação dessazonalizada mês "
                "a mês (M-1) e as variações em 3 meses e em 12 meses."
            )
        else:
            info_ibc = (
                "Este card mostra o nível e a variação mensal do IBC-Br, um "
                "indicador de atividade econômica calculado pelo Banco "
                "Central. A seta compara o mês corrente com o mês "
                "imediatamente anterior (M-1) e o texto abaixo resume "
                "variações em 3 meses e em 12 meses."
            )


        metric_card(
            label="IBC-Br – nível / variação M-1",
            value=ibc_nivel,           # nível atual (série SA)
            delta=ibc_var_mom,         # m/m dessaz. → pílula
            fmt_value="{:.2f}",
            value_is_pct=False,
            delta_is_pct=True,         # delta em %
            badge=ibc_ref,             # seta = mês vs mês anterior
            icon_html=ICON_CHART,
            subtext=subtext_ibc,       # "3m (dessaz.): ... | a/a (sem ajuste): ..."
            info_text=info_ibc,
        )



    st.markdown("&nbsp;", unsafe_allow_html=True)

    # =====================================================
    # LINHA 2
    # =====================================================
    col5, col6, col7, col8 = st.columns(4)

    # 5) Emprego formal – saldo (mês vs a/a, com média 5 anos)
    with col5:
        resumo_caged = resumo_caged_saldo_novo()

        saldo_atual = resumo_caged.get("saldo_atual")
        delta_12m = resumo_caged.get("delta_12m")
        media_mes_5anos = resumo_caged.get("media_mes_5anos")
        ref_caged = resumo_caged.get("referencia") or "-"

        if saldo_atual is None:
            info_caged = (
                "Este card mostra o saldo líquido de empregos formais reportado "
                "pelo Novo Caged (admissões menos demissões). Quando os dados "
                "estão indisponíveis, o painel exibe esta mensagem de aviso."
            )

            metric_card(
                label="Emprego formal – saldo (mês vs a/a)",
                value=0.0,
                delta=0.0,
                fmt_value="{:.0f}",
                value_is_pct=False,
                delta_is_pct=False,
                badge="Sem dados CAGED",
                icon_html=ICON_CHART,
                subtext="Não foi possível carregar o Novo Caged (Ipeadata).",
                info_text=info_caged,   # 👈 NOVO
            )

        else:
            # saldo e delta em MIL vagas
            valor_mil = saldo_atual / 1000.0
            delta_mil = (
                round(delta_12m / 1000.0, 0) if delta_12m is not None else 0.0
            )

            media_5anos_mil = (
                media_mes_5anos / 1000.0 if media_mes_5anos is not None else None
            )

            if media_5anos_mil is not None:
                subtext_caged = (
                    f"Média deste mês nos últimos 5 anos: "
                    f"{media_5anos_mil:.0f} mil."
                )
            else:
                subtext_caged = "Saldo mensal de vagas formais. Δ vs mesmo mês há 12m."

            # Texto do botão "i" (tooltip), explicando a data do canto superior direito
            if ref_caged and ref_caged != "-":
                info_caged = (
                    f"A data no canto superior direito ({ref_caged}) indica o "
                    "mês de referência do saldo de empregos formais reportado "
                    "pelo Novo Caged. O valor do card mostra o saldo líquido de "
                    "vagas formais criado no mês (admissões menos demissões), "
                    "em milhares de postos de trabalho. A pílula embaixo indica "
                    "a diferença, também em milhares de vagas, em relação ao "
                    "mesmo mês do ano anterior (variação a/a). O texto abaixo "
                    "compara o saldo do mês com a média dos últimos cinco anos "
                    "para esse mesmo mês."
                )
            else:
                info_caged = (
                    "Este card mostra o saldo líquido de empregos formais "
                    "reportado pelo Novo Caged, em milhares de vagas, e a "
                    "variação em relação ao mesmo mês do ano anterior."
                )

            metric_card(
                label="Emprego formal – saldo (mês vs a/a)",
                value=valor_mil,                 # ex.: 85 -> "85 mil"
                delta=delta_mil,                 # ex.: -48
                fmt_value="{:.0f} mil",
                value_is_pct=False,
                delta_is_pct=False,              # delta não é %, é nível
                badge=ref_caged,                 # "10/2025", etc.
                icon_html=ICON_CHART,
                subtext=subtext_caged,           # texto da média 5 anos
                delta_is_money=True,             # ativa modo dinheiro
                delta_money_prefix="",
                delta_money_suffix=" mil",
                delta_money_decimals=0,
                info_text=info_caged,            # 👈 NOVO
            )




    # 6) Taxa de Desemprego – PNAD Contínua (trimestre móvel, dados reais)
    with col6:
        desemp_atual = getattr(dados_macro, "desemprego_pnad", None)

        # Se por algum motivo não carregou a PNAD, mostra um fallback
        if desemp_atual is None:
            metric_card(
                label="Desemprego – PNAD Contínua (trimestre móvel, %)",
                value=0.0,
                delta=0.0,
                fmt_value="{:.1f}",
                value_is_pct=True,
                delta_is_pp=True,
                badge="Sem dados PNAD",
                icon_html=ICON_PERCENT,
                subtext="Não foi possível carregar a PNAD Contínua do SIDRA.",
            )
        else:
            desemp_delta = dados_macro.desemprego_delta_pp_12m or 0.0
            desemp_12m = dados_macro.desemprego_pnad_12m_atras
            desemp_24m = dados_macro.desemprego_pnad_24m_atras

            partes_subtexto = []
            if desemp_12m is not None:
                partes_subtexto.append(f"há 12m: {_format_delta_br(desemp_12m, 1)}%")
            if desemp_24m is not None:
                partes_subtexto.append(f"há 24m: {_format_delta_br(desemp_24m, 1)}%")
            subtexto = " | ".join(partes_subtexto)

            # badge com o texto do trimestre móvel, ex.: "TRI ATÉ OUT/2025"
            badge_pnad = dados_macro.desemprego_pnad_referencia or "PNAD – tri móvel"

            # Texto do botão "i"
            info_pnad = (
                "Este card mostra a taxa de desemprego medida pela PNAD Contínua "
                "(IBGE), calculada sobre o trimestre móvel mais recente. "
                f"A data '{badge_pnad}' no canto superior direito indica o "
                "trimestre móvel de referência. "
                "O valor principal é a taxa média de desocupação desse período. "
                "A variação (Δ) mostra a diferença, em pontos percentuais, em "
                "relação ao mesmo trimestre móvel de 12 meses atrás. "
                "No texto abaixo, são exibidas as taxas observadas há 12 e 24 "
                "meses, para comparação histórica."
            )

            metric_card(
                label="Desemprego – PNAD Contínua (trimestre móvel, %)",
                value=desemp_atual,
                delta=desemp_delta,
                fmt_value="{:.1f}",
                value_is_pct=True,
                delta_is_pp=True,  # delta é em p.p.
                badge=badge_pnad,
                icon_html=ICON_PERCENT,
                subtext=subtexto,
                info_text=info_pnad,  # 👈 ativa o botão "i" com a explicação
            )


    # 7) Câmbio BRL/USD (PTAX) – mesmo visual do Curto Prazo
    with col7:
        ptax = getattr(moeda, "ptax_fechamento", None) if moeda is not None else None
        ptax_var_dia = (
            getattr(moeda, "ptax_variacao_dia", None) if moeda is not None else None
        )

        # Monta texto: "12m: X,XX% | 24m: Y,YY%"
        ptax_var_12m = (
            getattr(moeda, "ptax_var_12m", None) if moeda is not None else None
        )
        ptax_var_24m = (
            getattr(moeda, "ptax_var_24m", None) if moeda is not None else None
        )

        fx_parts = []
        if ptax_var_12m is not None:
            fx_parts.append("12m: " + _format_delta_br(ptax_var_12m, 2) + "%")
        if ptax_var_24m is not None:
            fx_parts.append("24m: " + _format_delta_br(ptax_var_24m, 2) + "%")
        fx_subtext = " | ".join(fx_parts) if fx_parts else None

        # badge = data de referência da PTAX (dd/mm/aaaa)
        badge_ptax = obter_referencia_ptax() or "-"

        # Texto do botão "i" (tooltip), explicando a data do canto superior direito
        if badge_ptax != "-" and ptax is not None:
            info_ptax = (
                f"A data no canto superior direito ({badge_ptax}) indica o dia "
                "de referência da PTAX de venda divulgada pelo Banco Central. "
                "O valor do card mostra a cotação do dólar em reais (R$/US$) "
                "para esse dia. A variação diária (Δ) exibe, em percentual, "
                "quanto a PTAX se apreciou ou se depreciou em relação ao "
                "fechamento do dia útil anterior. No texto abaixo, são "
                "mostradas as variações acumuladas em 12 meses e em 24 meses."
            )
        else:
            info_ptax = (
                "Este card mostra a cotação do dólar PTAX de venda em R$/US$ "
                "e a variação diária em relação ao fechamento anterior. "
                "O texto abaixo resume as variações acumuladas em 12 e 24 meses."
            )


        metric_card(
            "PTAX – dólar (R$) – intraday",
            ptax,
            ptax_var_dia,
            fmt_value="R$ {:.2f}",
            value_is_pct=False,
            delta_is_pct=True,   # variação em %
            badge=badge_ptax,    # dd/mm/aaaa
            icon_html=ICON_DOLLAR,
            subtext=fx_subtext,
            info_text=info_ptax,
        )


    # 8) Ibovespa – pts – igual ao card de Curto Prazo
    with col8:
        # nível do Ibov
        valor_ibov = (
            getattr(ativos, "ibov_nivel", None) if ativos is not None else None
        )

        # delta diário vs D-1
        delta_ibov = (
            getattr(ativos, "ibov_var_dia", None) if ativos is not None else None
        )

        # monta subtexto: "mês: X,XX% | ano: Y,YY%"
        ibov_var_mes = (
            getattr(ativos, "ibov_var_mes", None) if ativos is not None else None
        )
        ibov_var_ano_val = (
            getattr(ativos, "ibov_var_ano", None) if ativos is not None else None
        )

        ibov_parts = []
        if ibov_var_mes is not None:
            ibov_parts.append("mês: " + _format_delta_br(ibov_var_mes, 2) + "%")
        if ibov_var_ano_val is not None:
            ibov_parts.append("ano: " + _format_delta_br(ibov_var_ano_val, 2) + "%")
        ibov_subtext = " | ".join(ibov_parts) if ibov_parts else None

        # badge = data do último fechamento (dd/mm/aaaa)
        ibov_referencia = obter_referencia_ibovespa() or "-"

        # Texto do botão "i" (tooltip), explicando a data do canto superior direito
        if ibov_referencia != "-" and valor_ibov is not None:
            info_ibov = (
                f"A data no canto superior direito ({ibov_referencia}) indica o "
                "último pregão com fechamento disponível do Ibovespa. "
                "O valor principal do card mostra o nível do índice em pontos, "
                "enquanto a variação diária (Δ) indica, em percentual, quanto o "
                "Ibovespa subiu ou caiu em relação ao fechamento do dia útil "
                "anterior (D-1). No texto abaixo, são exibidas as variações "
                "acumuladas no mês e no ano."
            )
        else:
            info_ibov = (
                "Este card mostra o nível do Ibovespa em pontos, a variação "
                "diária em relação ao fechamento anterior (D-1) e, no texto "
                "inferior, as variações acumuladas no mês e no ano."
            )

        metric_card(
            "Ibovespa – pts – VS D-1",
            valor_ibov,
            delta_ibov,
            fmt_value="{:,.2f}",
            value_is_pct=False,
            delta_is_pct=True,
            badge=ibov_referencia,   # dd/mm/aaaa
            icon_html=ICON_CHART,
            subtext=ibov_subtext,
            info_text=info_ibov,
        )


    st.markdown("&nbsp;", unsafe_allow_html=True)

    # =====================================================
    # LINHA 3 (fiscal & risco país – ainda mock)
    # =====================================================
    col9, col10, col11, col12 = st.columns(4)

    # 9) Risco-Brasil – spread soberano (10Y BR – 10Y US)
    with col9:
        (
            risco_nivel,
            risco_delta_aa,
            risco_ref,
            risco_media_12m,
            risco_delta_d1,
            risco_inicio_mes,
            risco_data_inicio_mes,
        ) = carregar_risco_brasil_spread_10y()

        if risco_nivel is None:
            pre_5y = getattr(ativos, "pre_5_anos", None) if ativos is not None else None
            curva_ref = getattr(ativos, "data_curva_anbima", None) if ativos is not None else None
            try:
                curva_badge = pd.Timestamp(curva_ref).strftime("%d/%m/%Y") if curva_ref is not None else ""
            except Exception:
                curva_badge = ""
            metric_card(
                label="Prefixado ANBIMA ~5 anos",
                value=pre_5y,
                delta=None,
                fmt_value="{:.2f}",
                value_is_pct=True,
                delta_is_pct=False,
                badge=curva_badge or "curva indicativa",
                icon_html=ICON_CHART,
                subtext="Taxa indicativa da curva soberana prefixada.",
                info_text=(
                    "A taxa prefixada de aproximadamente cinco anos resume o prêmio exigido para carregar duração no Brasil. "
                    "Ela ajuda a avaliar o custo de oportunidade entre pós-fixados e títulos prefixados."
                ),
            )

        else:
            # texto enxuto: apenas início do mês em p.b.
            if risco_inicio_mes is not None:
                subtext_spread = f"Início do mês: {risco_inicio_mes:.0f} p.b."
            else:
                subtext_spread = None

            # Texto do botão "i" (tooltip), explicando a data do canto superior direito
            if risco_ref:
                info_risco = (
                    f"A data no canto superior direito ({risco_ref}) indica o "
                    "último dia com dado disponível para o spread de 10 anos "
                    "entre a taxa soberana brasileira e o título do Tesouro "
                    "americano de 10 anos. O valor do card mostra esse spread "
                    "em pontos-base (p.b.). A variação diária (Δ) indica, "
                    "também em p.b., quanto o spread se alargou ou fechou em "
                    "relação ao dia útil anterior (D-1). O texto abaixo resume "
                    f"o nível do spread no início do mês "
                    f"({risco_inicio_mes:.0f} p.b., quando disponível)."
                    if risco_inicio_mes is not None
                    else (
                        f"A data no canto superior direito ({risco_ref}) indica o "
                        "último dia com dado disponível para o spread de 10 anos "
                        "entre Brasil e EUA. O valor do card mostra esse spread "
                        "em pontos-base (p.b.) e a variação diária (Δ) indica a "
                        "mudança em relação ao dia útil anterior."
                    )
                )
            else:
                info_risco = (
                    "Este card mostra o spread, em pontos-base (p.b.), entre a "
                    "taxa de juros soberana brasileira de 10 anos e o título do "
                    "Tesouro americano de 10 anos. A variação diária (Δ) indica "
                    "quanto esse spread se alargou ou fechou em relação ao dia "
                    "anterior, e o texto abaixo destaca o nível observado no "
                    "início do mês."
                )

            metric_card(
                label="Diferencial de juros 10 anos (BR–EUA)",
                value=risco_nivel,
                # setinha: variação D-1 em p.b.
                delta=risco_delta_d1 or 0.0,
                fmt_value="{:.0f}",      # número grande só "917"
                value_is_pct=False,
                value_suffix=" p.b.",
                delta_is_pct=False,
                badge=risco_ref or "",
                icon_html=ICON_CHART,
                subtext=subtext_spread,  # "Início do mês: 928 p.b."
                # força o sufixo " p.b." na pílula do delta
                delta_is_money=True,
                delta_money_prefix="",
                delta_money_suffix=" p.b.",
                delta_money_decimals=2,
                info_text=info_risco,     # 👈 NOVO
            )


    # 10) Dívida Bruta GG (% PIB) – dados reais
    with col10:
        # monta o texto com níveis de 12m e 24m atrás
        if divida_12m_ago is not None and divida_24m_ago is not None:
            subtext_divida = (
                f"há 12m: {_format_delta_br(divida_12m_ago, 1)}% | "
                f"há 24m: {_format_delta_br(divida_24m_ago, 1)}%"
            )
        elif divida_12m_ago is not None:
            subtext_divida = f"há 12m: {_format_delta_br(divida_12m_ago, 1)}%"
        elif divida_24m_ago is not None:
            subtext_divida = f"há 24m: {_format_delta_br(divida_24m_ago, 1)}%"
        else:
            subtext_divida = (
                "Níveis de 12m e 24m não disponíveis "
                "(erro ao carregar série)."
            )
        # Texto do botão "i" (tooltip), explicando a data do canto superior direito
        if badge_divida:
            info_divida = (
                f"A data no canto superior direito ({badge_divida}) indica o "
                "mês de referência da dívida bruta do governo geral. "
                "O valor do card mostra o estoque de dívida bruta como "
                "percentual do PIB naquele mês. A variação (Δ) indica, em "
                "pontos percentuais, quanto esse indicador mudou em relação "
                "ao mesmo mês do ano anterior. O texto abaixo resume os "
                "níveis observados há 12 e 24 meses."
            )
        else:
            info_divida = (
                "Este card mostra a dívida bruta do governo geral como "
                "percentual do PIB e a variação em pontos percentuais em "
                "relação ao mesmo mês do ano anterior."
            )


        metric_card(
            label="Dívida Bruta GG – nível (% PIB, Δ a/a em p.p.)",
            value=divida_nivel,        # ex.: 78,6% do PIB
            delta=divida_delta_aa,     # Δ vs mesmo mês do ano anterior, em p.p.
            fmt_value="{:.1f}",
            value_is_pct=True,         # valor grande em %
            delta_is_pp=True,          # seta em p.p. (não %)
            badge=badge_divida,        # ex.: "10/2025"
            icon_html=ICON_PERCENT,
            subtext=subtext_divida,    # "há 12m: ... | há 24m: ..."
            info_text=info_divida,
        )


    # 11) Resultado Primário GC – mês (R$ bi, vs a/a)
    with col11:
        dm = dados_macro

        # número grande: resultado primário do mês (R$ bi)
        prim_mes = dm.primario_mes_real_bi

        # setinha: diferença em R$ bi vs MESMO mês do ano anterior
        prim_delta_bi_aa = dm.primario_mes_delta_real_bi_aa

        # acumulado no ano (jan → mês de referência)
        prim_acum_ano = dm.primario_ano_real_bi

        # referência do mês (vem como "10/25" e convertemos para "10/2025")
        prim_ref = getattr(dm, "primario_referencia", None)

        badge_prim = "ano fiscal"
        if prim_ref is not None:
            if isinstance(prim_ref, str):
                # tenta converter de MM/YY -> MM/YYYY
                try:
                    dt_prim = datetime.strptime(prim_ref, "%m/%y")
                    badge_prim = dt_prim.strftime("%m/%Y")
                except ValueError:
                    # se não bater o formato, usa do jeito que veio
                    badge_prim = prim_ref
            else:
                badge_prim = str(prim_ref)

        # subtexto bem curto, pra não aumentar a altura do card
        if prim_acum_ano is not None:
            if prim_acum_ano >= 0:
                subtext_prim = f"Acum. no ano: superávit de R$ {prim_acum_ano:,.1f} bi."
            else:
                subtext_prim = f"Acum. no ano: déficit de R$ {abs(prim_acum_ano):,.1f} bi."


        else:
            subtext_prim = "Acum. no ano indisponível."
        
        # Texto do botão "i" (tooltip), explicando a data do canto superior direito
        if badge_prim and prim_mes is not None:
            info_prim = (
                f"A data no canto superior direito ({badge_prim}) indica o "
                "mês de referência do resultado primário do Governo Central. "
                "O valor do card mostra o resultado primário do mês, em "
                "bilhões de reais (já em termos reais). A variação (Δ) mostra "
                "a diferença, também em bilhões de reais, em relação ao "
                "mesmo mês do ano anterior. O texto abaixo resume o resultado "
                "primário acumulado no ano até o mês de referência."
            )
        else:
            info_prim = (
                "Este card mostra o resultado primário mensal do Governo "
                "Central em bilhões de reais, a diferença em relação ao "
                "mesmo mês do ano anterior e o resultado acumulado no ano."
            )


        metric_card(
            label="Resultado Primário Governo – mês vs a/a",
            value=prim_mes,
            delta=prim_delta_bi_aa,        # Δ em R$ bi vs mesmo mês do ano anterior
            fmt_value="R$ {:,.1f} bi",
            value_is_pct=False,
            delta_is_pct=False,
            delta_is_money=True,           # <<--- aqui
            badge=badge_prim,              # ex.: 10/25
            icon_html=ICON_DOLLAR,
            subtext=subtext_prim,          # "Acum. no ano: déficit de R$ 63,7 bi."
            info_text=info_prim,
        )



    # 12) Balança Comercial - mês vs a/a  (US$ bi)
    with col12:
        resumo_balanca = resumo_balanca_comercial_mensal()

        saldo_mes = resumo_balanca.get("saldo_mes_bi")
        var_mes_pct_aa = resumo_balanca.get("var_mes_pct_aa")
        acum_ano_bi = resumo_balanca.get("acum_ano_bi")
        acum_ano_var_pct = resumo_balanca.get("acum_ano_var_pct")
        ref_bal = resumo_balanca.get("referencia") or "-"

        if saldo_mes is None:
            info_bal = (
                "Este card mostra o saldo mensal da balança comercial em "
                "bilhões de dólares e a variação em relação ao mesmo mês do "
                "ano anterior. Quando os dados não estão disponíveis, o "
                "painel exibe esta mensagem de aviso."
            )

            metric_card(
                label="Balança comercial – mês vs a/a (US$ bi)",
                value=0.0,
                delta=0.0,
                fmt_value="US$ {:,.1f} bi",
                value_is_pct=False,
                delta_is_pct=False,
                badge="sem dados",
                icon_html=ICON_DOLLAR,
                subtext="Não foi possível carregar a balança comercial (ver CSV).",
                info_text=info_bal,   # 👈 NOVO
            )

        else:
            # texto pequeno: acumulado no ano + % vs mesmo período do ano anterior
            if acum_ano_bi is not None:
                valor_abs = abs(acum_ano_bi)
                if acum_ano_var_pct is not None:
                    sinal = "+" if acum_ano_var_pct >= 0 else "-"
                    pct_abs = abs(acum_ano_var_pct)
                    # Ex.: "Acum. ano: US$ 45,6 bi (-18,1% a/a)."
                    subtext_bal = (
                        f"Acum. no ano: US$ {_fmt_br_ui(valor_abs, 1)} bi "
                        f"({sinal}{_fmt_br_ui(pct_abs, 1)}% a/a)."
                    )
                else:
                    # Ex.: "Acum. ano: US$ 45,6 bi."
                    subtext_bal = f"Acum. no ano: US$ {_fmt_br_ui(valor_abs, 1)} bi."

            else:
                subtext_bal = "Acum. no ano indisponível."

            delta_val = var_mes_pct_aa if var_mes_pct_aa is not None else 0.0
            delta_is_pct_flag = var_mes_pct_aa is not None

            # Texto do botão "i" (tooltip), explicando a data do canto superior direito
            if ref_bal and ref_bal != "-":
                info_bal = (
                    f"A data no canto superior direito ({ref_bal}) indica o "
                    "mês de referência do saldo da balança comercial. "
                    "O valor do card mostra o saldo do mês em bilhões de "
                    "dólares. A variação (Δ) indica, em percentual, quanto "
                    "esse saldo mudou em relação ao mesmo mês do ano anterior. "
                    "O texto abaixo resume o saldo acumulado no ano e a "
                    "variação desse acumulado em relação ao mesmo período "
                    "do ano anterior."
                )
            else:
                info_bal = (
                    "Este card mostra o saldo mensal da balança comercial em "
                    "bilhões de dólares, a variação percentual em relação ao "
                    "mesmo mês do ano anterior e o saldo acumulado no ano."
                )


            metric_card(
                label="Balança comercial – mês vs a/a (US$ bi)",
                value=saldo_mes,                  # ex.: US$ 5,8 bi
                delta=delta_val,                  # var % vs mesmo mês do ano anterior
                fmt_value="US$ {:,.1f} bi",
                value_is_pct=False,
                delta_is_pct=delta_is_pct_flag,   # seta em %
                badge=ref_bal,                    # badge = mm/aaaa
                icon_html=ICON_DOLLAR,
                subtext=subtext_bal,
                info_text=info_bal,
            )


def _injetar_estilo_graficos_globais() -> None:
    st.markdown(
        """
        <style>
        div[data-testid="stVegaLiteChart"] {
            background: linear-gradient(155deg, rgba(18,29,48,.88), rgba(10,16,29,.94));
            border: 1px solid rgba(149, 167, 196, 0.16);
            border-radius: 18px;
            box-shadow: inset 0 1px 0 rgba(255,255,255,.025), 0 12px 34px rgba(0,0,0,.12);
            padding: 14px 16px 8px 16px;
            box-sizing: border-box;
            overflow: hidden;
        }
        div[data-testid="stVegaLiteChart"]:hover {
            border-color: rgba(124, 156, 255, 0.38);
        }
        .ion-world-table {
            background: rgba(13, 20, 34, 0.72);
            border: 1px solid rgba(149, 167, 196, 0.16);
            border-radius: 18px;
            overflow: hidden;
            margin-top: 0.4rem;
        }
        .ion-world-table table { width: 100%; border-collapse: collapse; }
        .ion-world-table th {
            color: #9aa8bc !important;
            background: rgba(7, 11, 20, 0.65) !important;
            font-weight: 600;
        }
        .ion-world-table td { color: #9aa8bc !important; }
        .ion-world-table th, .ion-world-table td {
            padding: 9px 12px;
            border-bottom: 1px solid rgba(149, 167, 196, 0.10);
            text-align: left;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _configurar_grafico_ion(chart):
    return (
        chart.configure_view(stroke=None, fill="transparent")
        .configure_title(
            anchor="start",
            color="#F9FAFB",
            font="Inter",
            fontSize=16,
            fontWeight=600,
            offset=14,
        )
        .configure_axis(
            domainColor="#28354a",
            gridColor="rgba(149, 167, 196, 0.12)",
            labelColor="#9aa8bc",
            labelFont="Inter",
            labelFontSize=11,
            tickColor="#28354a",
            titleColor="#9aa8bc",
            titleFont="Inter",
            titleFontSize=11,
            titleFontWeight=400,
            titlePadding=10,
        )
        .configure_legend(
            labelColor="#9aa8bc",
            labelFont="Inter",
            labelFontSize=11,
            padding=0,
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


def render_bloco_mundo_painel() -> None:
    """Renderiza o pulso global usando exclusivamente o CSV local."""

    _inject_ion_css_curto_prazo()
    _injetar_estilo_graficos_globais()
    df = carregar_mercados_globais_csv()

    st.markdown("### Leitura dos mercados globais")
    st.caption(
        "Primeiro, a conclusão. Depois, os indicadores que sustentam a leitura — "
        "sempre com a data real de cada mercado."
    )
    if df.empty:
        st.info("Ainda não há dados globais no cache local. Rode o atualizador do projeto.")
        return

    linhas = {
        "sp": ultimo_registro_disponivel(df, "sp500_nivel"),
        "nasdaq": ultimo_registro_disponivel(df, "nasdaq_nivel"),
        "vix": ultimo_registro_disponivel(df, "vix_nivel"),
        "dolar": ultimo_registro_disponivel(df, "usd_index_nivel"),
        "ust10": ultimo_registro_disponivel(df, "ust_10y"),
        "wti": ultimo_registro_disponivel(df, "wti_usd"),
        "ouro": ultimo_registro_disponivel(df, "ouro_usd"),
        "minerio": ultimo_registro_disponivel(df, "minerio_ferro_usd"),
    }

    hoje = pd.Timestamp.now().normalize()
    referencias_diarias = {
        "sp": "sp500_data_ref",
        "vix": "vix_data_ref",
        "ust10": "ust_10y_data_ref",
        "wti": "wti_data_ref",
    }
    fontes_recentes = 0
    for chave, coluna_ref in referencias_diarias.items():
        referencia = _data_referencia_linha(linhas[chave], coluna_ref)
        if referencia is not None and (hoje - referencia.normalize()).days <= 7:
            fontes_recentes += 1

    if fontes_recentes < 3:
        st.info(
            "A leitura diária de mercados globais está temporariamente suspensa: "
            "as fontes disponíveis não atingem o padrão mínimo de atualização. "
            "Os indicadores voltarão automaticamente quando houver dados recentes."
        )
        return

    ust10 = linhas["ust10"]
    inclinacao = None
    if ust10 is not None:
        y10 = _valor_linha(ust10, "ust_10y")
        y2 = _valor_linha(ust10, "ust_2y")
        if y10 is not None and y2 is not None:
            inclinacao = y10 - y2
    inclinacao_txt = (
        f"Curva 10a–2a: {_format_delta_br(inclinacao, 2)} p.p."
        if inclinacao is not None
        else "Inclinação 10a–2a indisponível"
    )
    def _fmt_market_pct(value: Optional[float], digits: int = 2) -> str:
        if value is None or pd.isna(value):
            return "—"
        return f"{float(value):+.{digits}f}%".replace(".", ",")

    def _fmt_market_number(value: Optional[float], digits: int = 2) -> str:
        if value is None or pd.isna(value):
            return "—"
        return f"{float(value):,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")

    def _story_card(kicker: str, title: str, value: str, body: str, reference: str, tone: str) -> str:
        return (
            f'<article class="market-story-card tone-{html.escape(tone)}">'
            f'<div class="market-story-top"><span>{html.escape(kicker)}</span>'
            f'<small>{html.escape(reference)}</small></div>'
            f'<h4>{html.escape(title)}</h4>'
            f'<div class="market-story-value">{html.escape(value)}</div>'
            f'<p>{html.escape(body)}</p></article>'
        )

    sp_var = _valor_linha(linhas["sp"], "sp500_var_pct")
    vix_level = _valor_linha(linhas["vix"], "vix_nivel")
    if sp_var is not None and vix_level is not None and sp_var >= 0 and vix_level < 20:
        risk_title, risk_tone = "Apetite por risco firme", "positive"
        risk_body = "Bolsa em alta e volatilidade baixa indicam menor demanda por proteção no mercado americano."
    elif vix_level is not None and vix_level >= 25:
        risk_title, risk_tone = "Aversão a risco elevada", "negative"
        risk_body = "Volatilidade alta exige mais cautela com ativos de risco e mercados emergentes."
    else:
        risk_title, risk_tone = "Apetite por risco misto", "warning"
        risk_body = "Bolsa e volatilidade não apontam na mesma direção; o ambiente pede leitura mais seletiva."

    y10 = _valor_linha(ust10, "ust_10y")
    y10_var = _valor_linha(ust10, "ust_10y_var_pp")
    y10_bp = y10_var * 100.0 if y10_var is not None else None
    if y10_bp is not None and y10_bp > 0:
        rates_title, rates_tone = "Juros longos pressionam", "warning"
        rates_body = "Treasuries em alta apertam as condições financeiras e elevam a taxa de desconto dos ativos."
    elif y10_bp is not None and y10_bp < 0:
        rates_title, rates_tone = "Juros longos aliviam", "positive"
        rates_body = "A queda dos Treasuries reduz a pressão sobre a taxa de desconto e favorece ativos de risco."
    else:
        rates_title, rates_tone = "Juros longos estáveis", "neutral"
        rates_body = "A curva americana mostra pouca mudança no fechamento mais recente."

    wti_level = _valor_linha(linhas["wti"], "wti_usd")
    wti_var = _valor_linha(linhas["wti"], "wti_var_pct")
    iron_var = _valor_linha(linhas["minerio"], "minerio_ferro_var_pct")
    if wti_var is not None and iron_var is not None and wti_var < 0 and iron_var < 0:
        commodity_title, commodity_tone = "Commodities perdem força", "warning"
        commodity_body = "Petróleo e minério mais fracos aliviam parte da inflação global, mas moderam o impulso externo ao Brasil."
    else:
        commodity_title, commodity_tone = "Commodities em quadro misto", "neutral"
        commodity_body = "Petróleo e minério carregam sinais diferentes para inflação, exportações e termos de troca."

    stories = [
        _story_card(
            "RISCO GLOBAL", risk_title,
            f"S&P {_fmt_market_pct(sp_var)} · VIX {_fmt_market_number(vix_level, 1)}",
            risk_body, _badge_linha(linhas["sp"], "sp500_data_ref"), risk_tone,
        ),
        _story_card(
            "JUROS EUA", rates_title,
            f"10 anos {_fmt_market_number(y10, 2)}% · {_fmt_market_number(y10_bp, 0)} p.b.",
            rates_body, _badge_linha(ust10, "ust_10y_data_ref"), rates_tone,
        ),
        _story_card(
            "COMMODITIES", commodity_title,
            f"WTI US$ {_fmt_market_number(wti_level, 2)} · minério {_fmt_market_pct(iron_var, 1)}",
            commodity_body, _badge_linha(linhas["wti"], "wti_data_ref"), commodity_tone,
        ),
    ]
    st.markdown('<div class="market-story-grid">' + "".join(stories) + "</div>", unsafe_allow_html=True)

    core_refs = [
        _data_referencia_linha(linhas[key], ref_col)
        for key, ref_col in [
            ("sp", "sp500_data_ref"), ("vix", "vix_data_ref"),
            ("dolar", "usd_index_data_ref"), ("ust10", "ust_10y_data_ref"),
            ("wti", "wti_data_ref"),
        ]
    ]
    core_refs = [ref for ref in core_refs if ref is not None]
    core_ref_text = max(core_refs).strftime("%d/%m/%Y") if core_refs else "sem data"
    iron_ref = _data_referencia_linha(linhas["minerio"], "minerio_ferro_data_ref")
    iron_ref_text = iron_ref.strftime("%m/%Y") if iron_ref is not None else "sem data"
    st.markdown(
        '<div class="market-coverage">'
        f'<span class="ok">Diários verificados até {html.escape(core_ref_text)}</span>'
        f'<span>Minério: série mensal de {html.escape(iron_ref_text)}</span>'
        '<span class="attention">Ouro e bolsas regionais suspensos sem fonte recente</span>'
        '</div>',
        unsafe_allow_html=True,
    )

    st.markdown("#### Indicadores principais")

    cards = [
        dict(
            label="S&P 500",
            value=_valor_linha(linhas["sp"], "sp500_nivel"),
            delta=_valor_linha(linhas["sp"], "sp500_var_pct"),
            fmt_value="{:,.0f}",
            delta_is_pct=True,
            badge=_badge_linha(linhas["sp"], "sp500_data_ref"),
            icon_html=ICON_CHART,
            subtext="Variação versus o fechamento anterior",
            info_text="Índice S&P 500 à vista. O número grande é o fechamento e a seta mostra a variação diária.",
        ),
        dict(
            label="VIX – volatilidade",
            value=_valor_linha(linhas["vix"], "vix_nivel"),
            delta=_valor_linha(linhas["vix"], "vix_var_pct"),
            fmt_value="{:.2f}",
            delta_is_pct=True,
            invert_delta_colors=True,
            badge=_badge_linha(linhas["vix"], "vix_data_ref"),
            icon_html=ICON_CHART,
            subtext="Alta indica maior aversão a risco",
            info_text="Índice VIX da CBOE, medida de volatilidade implícita das opções do S&P 500.",
        ),
        dict(
            label="Dólar amplo",
            value=_valor_linha(linhas["dolar"], "usd_index_nivel"),
            delta=_valor_linha(linhas["dolar"], "usd_index_var_pct"),
            fmt_value="{:.2f}",
            delta_is_pct=True,
            invert_delta_colors=True,
            badge=_badge_linha(linhas["dolar"], "usd_index_data_ref"),
            icon_html=ICON_DOLLAR,
            subtext="Índice nominal ponderado por comércio",
            info_text="Índice amplo nominal do dólar calculado pelo Federal Reserve; alta costuma apertar as condições financeiras globais.",
        ),
        dict(
            label="Treasury EUA – 10 anos",
            value=_valor_linha(ust10, "ust_10y"),
            delta=_valor_linha(ust10, "ust_10y_var_pp"),
            fmt_value="{:.2f}",
            value_is_pct=True,
            delta_is_pp=True,
            invert_delta_colors=True,
            badge=_badge_linha(ust10, "ust_10y_data_ref"),
            icon_html=ICON_PERCENT,
            subtext=inclinacao_txt,
            info_text="Rendimento do Treasury americano de 10 anos. A seta mostra a mudança em pontos percentuais no dia.",
        ),
        dict(
            label="Petróleo WTI",
            value=_valor_linha(linhas["wti"], "wti_usd"),
            delta=_valor_linha(linhas["wti"], "wti_var_pct"),
            fmt_value="{:.2f}",
            value_prefix="US$ ",
            delta_is_pct=True,
            badge=_badge_linha(linhas["wti"], "wti_data_ref"),
            icon_html=ICON_DOLLAR,
            subtext="Preço por barril",
            info_text="Preço spot do petróleo WTI em dólares por barril, via FRED.",
        ),
        dict(
            label="Minério de ferro",
            value=_valor_linha(linhas["minerio"], "minerio_ferro_usd"),
            delta=_valor_linha(linhas["minerio"], "minerio_ferro_var_pct"),
            fmt_value="{:.2f}",
            value_prefix="US$ ",
            value_suffix="/t",
            delta_is_pct=True,
            badge=_badge_linha(linhas["minerio"], "minerio_ferro_data_ref"),
            icon_html=ICON_DOLLAR,
            subtext="Série mensal; variação contra leitura anterior",
            info_text="Preço internacional de referência do minério de ferro em dólares por tonelada; série mensal.",
        ),
    ]

    for inicio in (0, 3):
        colunas = st.columns(3, gap="medium")
        for coluna, card in zip(colunas, cards[inicio : inicio + 3]):
            with coluna:
                metric_card(**card)

    st.caption(
        "Fontes: Federal Reserve/FRED para bolsas dos EUA, VIX, dólar, petróleo, "
        "minério de ferro e Treasuries. Indicadores sem observação recente não entram na leitura."
    )


def render_bloco_mundo_historico() -> None:
    """Tendências globais com séries comparáveis e referências recentes."""

    _injetar_estilo_graficos_globais()
    df = carregar_mercados_globais_csv()
    st.markdown("### Tendências globais")
    st.caption("Trajetórias que ajudam a separar um movimento diário de uma mudança persistente de cenário.")
    if df.empty:
        st.info("Ainda não há histórico global disponível.")
        return

    data_max = df["data"].max()
    janela = df[df["data"] >= data_max - pd.DateOffset(years=1)].copy()

    # Treasuries: níveis comparáveis diretamente em porcentagem ao ano.
    cols_treasury = {"ust_2y": "2 anos", "ust_10y": "10 anos", "ust_30y": "30 anos"}
    existentes_t = [c for c in cols_treasury if c in janela.columns]
    tesouro_long = pd.DataFrame()
    if existentes_t:
        tesouro_long = janela[["data", *existentes_t]].melt(
            id_vars="data", var_name="serie", value_name="valor"
        ).dropna(subset=["valor"])
        tesouro_long["Prazo"] = tesouro_long["serie"].map(cols_treasury)

    # Commodities em base 100, todas com a mesma data-base. Ouro fica fora
    # enquanto a fonte não voltar a oferecer observações recentes.
    commodity_sources: dict[str, tuple[str, pd.DataFrame]] = {}
    for coluna, nome in [
        ("wti_usd", "WTI"),
        ("brent_usd", "Brent"),
        ("minerio_ferro_usd", "Minério de ferro"),
    ]:
        if coluna not in janela.columns:
            continue
        parte = janela[["data", coluna]].dropna().sort_values("data").copy()
        if not parte.empty:
            commodity_sources[coluna] = (nome, parte)

    partes_commodities = []
    commodity_base_ref = None
    if commodity_sources:
        commodity_base_ref = max(parte["data"].min() for _, parte in commodity_sources.values())
        for coluna, (nome, parte) in commodity_sources.items():
            parte = parte[parte["data"] >= commodity_base_ref].copy()
            if parte.empty or float(parte.iloc[0][coluna]) == 0:
                continue
            parte["Índice"] = parte[coluna] / float(parte.iloc[0][coluna]) * 100.0
            parte["Ativo"] = nome
            partes_commodities.append(parte[["data", "Índice", "Ativo"]])
    commodities_long = (
        pd.concat(partes_commodities, ignore_index=True)
        if partes_commodities
        else pd.DataFrame()
    )

    col1, col2 = st.columns(2, gap="large")
    with col1:
        if tesouro_long.empty:
            st.info("Histórico de Treasuries indisponível.")
        else:
            chart_t = (
                alt.Chart(tesouro_long)
                .mark_line(strokeWidth=2.4)
                .encode(
                    x=alt.X(
                        "data:T",
                        title=None,
                        axis=alt.Axis(format="%b/%y", grid=False, tickCount=6, labelFlush=False),
                    ),
                    y=alt.Y("valor:Q", title="% a.a.", scale=alt.Scale(zero=False, nice=True)),
                    color=alt.Color(
                        "Prazo:N",
                        title=None,
                        sort=["2 anos", "10 anos", "30 anos"],
                        scale=alt.Scale(range=["#66E3D4", "#8FA5FF", "#F6C76B"]),
                        legend=alt.Legend(orient="top", direction="horizontal", columns=3),
                    ),
                    tooltip=[
                        alt.Tooltip("data:T", title="Data", format="%d/%m/%Y"),
                        alt.Tooltip("Prazo:N", title="Prazo"),
                        alt.Tooltip("valor:Q", title="Yield", format=".2f"),
                    ],
                )
                .properties(title="Juros dos EUA por prazo", height=280, background="transparent")
            )
            st.altair_chart(_configurar_grafico_ion(chart_t), width="stretch", theme=None)

    with col2:
        if commodities_long.empty:
            st.info("Histórico de commodities indisponível.")
        else:
            chart_c = (
                alt.Chart(commodities_long)
                .mark_line(strokeWidth=2.4)
                .encode(
                    x=alt.X(
                        "data:T",
                        title=None,
                        axis=alt.Axis(format="%b/%y", grid=False, tickCount=6, labelFlush=False),
                    ),
                    y=alt.Y("Índice:Q", title="Base 100", scale=alt.Scale(zero=False, nice=True)),
                    color=alt.Color(
                        "Ativo:N",
                        title=None,
                        sort=["WTI", "Brent", "Minério de ferro"],
                        scale=alt.Scale(range=["#8FA5FF", "#66E3D4", "#F6C76B"]),
                        legend=alt.Legend(orient="top", direction="horizontal", columns=3),
                    ),
                    tooltip=[
                        alt.Tooltip("data:T", title="Data", format="%d/%m/%Y"),
                        alt.Tooltip("Ativo:N", title="Ativo"),
                        alt.Tooltip("Índice:Q", title="Índice", format=".1f"),
                    ],
                )
                .properties(
                    title=(
                        "Commodities — base comum em "
                        + (commodity_base_ref.strftime("%d/%m/%Y") if commodity_base_ref is not None else "100")
                    ),
                    height=280,
                    background="transparent",
                )
            )
            st.altair_chart(_configurar_grafico_ion(chart_c), width="stretch", theme=None)

    st.markdown("#### Fechamentos com fonte recente")
    ativos = [
        ("EUA", "S&P 500", "sp500_nivel", "sp500_var_pct", "sp500_data_ref"),
        ("EUA", "Nasdaq Composite", "nasdaq_nivel", "nasdaq_var_pct", "nasdaq_data_ref"),
        ("EUA", "Dow Futuro", "dow_fut_nivel", "dow_fut_var_pct", "dow_fut_data_ref"),
        ("Europa", "Stoxx Europe 600", "stoxx600_nivel", "stoxx600_var_pct", "stoxx600_data_ref"),
        ("Europa", "DAX", None, "dax_var_pct", "dax_data_ref"),
        ("Europa", "FTSE 100", None, "ftse100_var_pct", "ftse100_data_ref"),
        ("Europa", "CAC 40", None, "cac40_var_pct", "cac40_data_ref"),
        ("Ásia", "Nikkei", "nikkei_nivel", "nikkei_var_pct", "nikkei_data_ref"),
        ("Ásia", "Kospi", "kospi_nivel", "kospi_var_pct", "kospi_data_ref"),
        ("Ásia", "Hang Seng", "hang_seng_nivel", "hang_seng_var_pct", "hang_seng_data_ref"),
        ("Ásia", "Xangai", "xangai_nivel", "xangai_var_pct", "xangai_data_ref"),
        ("Ásia", "Taiex", "taiex_nivel", "taiex_var_pct", "taiex_data_ref"),
    ]
    linhas_tabela = []
    linhas_suspensas = []
    today = pd.Timestamp.now().normalize()

    def _fmt_numero_tabela(valor: Optional[float], *, sinal: bool = False) -> str:
        if valor is None:
            return "—"
        base = f"{valor:+,.2f}" if sinal else f"{valor:,.2f}"
        return base.replace(",", "X").replace(".", ",").replace("X", ".")

    for regiao, ativo, nivel_col, var_col, data_ref_col in ativos:
        linha = ultimo_registro_disponivel(df, var_col)
        if linha is None:
            continue
        nivel = _valor_linha(linha, nivel_col) if nivel_col else None
        variacao = _valor_linha(linha, var_col)
        data_ref = _data_referencia_linha(linha, data_ref_col)
        dias_defasagem = (
            max(0, int((today - data_ref.normalize()).days))
            if data_ref is not None
            else None
        )
        row = {
                "Região": regiao,
                "Ativo": ativo,
                "Nível": _fmt_numero_tabela(nivel),
                "Variação diária": f"{_fmt_numero_tabela(variacao, sinal=True)}%" if variacao is not None else "—",
                "Referência": _badge_linha(linha, data_ref_col),
                "Defasagem": (
                    "Atual" if dias_defasagem is not None and dias_defasagem <= 3
                    else f"{dias_defasagem} dias" if dias_defasagem is not None
                    else "—"
                ),
            }
        if dias_defasagem is not None and dias_defasagem <= 7:
            linhas_tabela.append(row)
        else:
            linhas_suspensas.append(row)
    if linhas_tabela:
        tabela = pd.DataFrame(linhas_tabela)
        st.markdown(
            f"<div class='ion-world-table'>{tabela.to_html(index=False, escape=True)}</div>",
            unsafe_allow_html=True,
        )
    else:
        st.info("Nenhum fechamento diário possui referência recente no cache atual.")

    if linhas_suspensas:
        stale_refs = [
            pd.to_datetime(row["Referência"], dayfirst=True, errors="coerce")
            for row in linhas_suspensas
        ]
        stale_refs = [ref for ref in stale_refs if not pd.isna(ref)]
        stale_ref_text = max(stale_refs).strftime("%d/%m/%Y") if stale_refs else "sem data"
        st.markdown(
            '<div class="market-data-note">'
            f'{len(linhas_suspensas)} mercados regionais foram ocultados porque a fonte não atualiza '
            f'desde {html.escape(stale_ref_text)}. Eles permanecem fora da leitura executiva até a normalização.'
            '</div>',
            unsafe_allow_html=True,
        )


def render_bloco1_observatorio_mercado(
    df_focus,
    df_focus_top5,
    df_selic,
    df_cdi,
    df_ptax,
    df_ibov_curto,
    df_di_fut,   # ainda passo, mas não uso mais a tabela diária
    df_hist_di,
):
    """
    Estrutura:
    - Aba "Brasil"
        - Sub-aba "Curto prazo":
            - Selic Meta, CDI acumulado, câmbio PTAX e Ibovespa
        - Sub-aba "Curvas & Tesouro":
            - Curva de juros – ANBIMA (prefixado x IPCA+ x breakeven)
            - Histórico DI Futuro (B3) com tabela resumida (1 contrato por ano)
            - Oportunidades na curva – Tesouro vs ANBIMA
        - Sub-aba "Expectativas":
            - Focus – Mediana (consenso do mercado)
            - Focus – Top 5 (instituições mais assertivas)
    """

    # A leitura global permanece fora da navegação enquanto as fontes diárias
    # não atingirem a cadência mínima. Evita uma aba vazia e reduz níveis de navegação.
    tab_br = st.container()

    # ==========================
    # ABA BRASIL
    # ==========================
    with tab_br:
        subtab_indic_br, subtab_exp_br = st.tabs(
            ["Painel", "Histórico"]
        )


        # -------- Indicadores BR --------
        with subtab_indic_br:
            # Termômetro macro – Brasil (12 cards)
            render_bloco_termometro_macro_br()


            # ---------- Ibovespa: dados para o card ----------
            ibov_nivel_atual = None


            if df_ibov_curto is not None and not df_ibov_curto.empty:
                linha_ibov = df_ibov_curto.iloc[0]

                # Ex.: "155.278,00 pts" -> 155278.00
                nivel_str = str(linha_ibov.get("Nível atual", ""))
                try:
                    # tira o " pts" e converte de BR para float Python
                    nivel_str = nivel_str.split(" ")[0]
                    nivel_str = nivel_str.replace(".", "").replace(",", ".")
                    ibov_nivel_atual = float(nivel_str)
                except Exception:
                    ibov_nivel_atual = None

                # Ex.: "+29,26%" -> 29.26
                var_ano_str = str(linha_ibov.get("Var. ano", ""))
                try:
                    var_ano_str = var_ano_str.replace("%", "").replace(",", ".")
                    ibov_var_ano = float(var_ano_str)
                except Exception:
                    ibov_var_ano = None

            # Bloco de cards / visão rápida (já vem com título próprio)

            # ---------- IPCA: resumo p/ card + Focus mensal ----------
            try:
                resumo_ipca = resumo_ipca_com_focus_mensal()
            except Exception:
                resumo_ipca = {
                    "referencia": "-",
                    "mensal": float("nan"),
                    "acum_ano": float("nan"),
                    "acum_12m": float("nan"),
                    "focus_mensal": None,
                    "surpresa_mensal": None,
                }

            # pega os valores e troca NaN por None
            ipca_referencia = resumo_ipca.get("referencia", "-")

            ipca_mensal = resumo_ipca.get("mensal")
            if isinstance(ipca_mensal, float) and math.isnan(ipca_mensal):
                ipca_mensal = None

            ipca_acum_ano = resumo_ipca.get("acum_ano")
            if isinstance(ipca_acum_ano, float) and math.isnan(ipca_acum_ano):
                ipca_acum_ano = None

            ipca_acum_12m = resumo_ipca.get("acum_12m")
            if isinstance(ipca_acum_12m, float) and math.isnan(ipca_acum_12m):
                ipca_acum_12m = None

            ipca_focus_mensal = resumo_ipca.get("focus_mensal")
            ipca_surpresa_mensal = resumo_ipca.get("surpresa_mensal")

            # Bloco de cards / visão rápida (já vem com título próprio)
            #render_bloco_curto_prazo_br(
                #ibov_nivel_atual=ibov_nivel_atual,
                #ibov_var_ano=ibov_var_ano,
                #ipca_mensal=ipca_mensal,
                #ipca_surpresa_mensal=ipca_surpresa_mensal,
                #ipca_focus_mensal=ipca_focus_mensal,
                #ipca_referencia=ipca_referencia,



        # -------- Expectativas BR --------
        with subtab_exp_br:

            # Título só para os QUADROS abaixo (tabelas)
            st.markdown("### Histórico de Indicadores – Brasil")
            st.caption(
                "Quadros complementares aos indicadores do Painel Brasil."
            )

            # Selic
            st.markdown("**Taxa básica – Selic Meta**")
            st.table(df_selic.set_index("Indicador"))

            # CDI
            st.markdown("**CDI – Retorno acumulado**")
            st.table(df_cdi.set_index("Indicador"))

            # Câmbio
            st.markdown("**Câmbio – Dólar PTAX (venda)**")
            st.table(df_ptax.set_index("Indicador"))

            # Bolsa
            st.markdown("**Bolsa – Ibovespa (fechamento)**")
            st.table(df_ibov_curto.set_index("Indicador"))

            # Inflação
            st.markdown("**Inflação – IPCA**")

            if ipca_mensal is not None:
                valor_mensal_str = f"{ipca_mensal:.2f}%"
                valor_ano_str = (
                    f"{ipca_acum_ano:.2f}%" if ipca_acum_ano is not None else "-"
                )
                valor_12m_str = (
                    f"{ipca_acum_12m:.2f}%" if ipca_acum_12m is not None else "-"
                )
            else:
                valor_mensal_str = "sem dados"
                valor_ano_str = "-"
                valor_12m_str = "-"

            df_ipca_curto = pd.DataFrame(
                [
                    {
                        "Indicador": "IPCA (variação mensal)",
                        "Data ref.": ipca_referencia or "-",
                        "Variação mensal": valor_mensal_str,
                        "Acum. no ano": valor_ano_str,
                        "Acum. 12 meses": valor_12m_str,
                        "Fonte": "IBGE / SIDRA (Tabela 1737)",
                    }
                ]
            )
            st.table(df_ipca_curto.set_index("Indicador"))
            st.caption(
                "Os históricos de atividade, trabalho, crédito e fiscal ficam nas respectivas seções, "
                "evitando repetição e leituras fora de contexto."
            )
            return

            # DI Futuro – contrato ~5 anos (B3)
            st.markdown("**DI Futuro – contrato ~5 anos (B3)**")

            if df_hist_di is None or df_hist_di.empty:
                st.info(
                    "Ainda não há histórico salvo de DI Futuro. "
                    "Rode o app em dias úteis para ir acumulando observações em "
                    "`data/di_futuro/di1_historico.csv`."
                )
            else:
                try:
                    df_di = df_hist_di.copy()
                except Exception:
                    st.info("Não foi possível tratar o histórico de DI Futuro.")
                else:
                    selecao = selecionar_contrato_di_5_anos(df_di)
                    if not selecao:
                        st.info(
                            "Não foi possível encontrar um contrato de DI Futuro "
                            "com vencimento em torno de 5 anos à frente."
                        )
                    else:
                        ticker_alvo = selecao["ticker"]
                        df_di_ticker = selecao["df_ticker"].copy()

                        # garante coluna data como date
                        df_di_ticker["data"] = pd.to_datetime(
                            df_di_ticker["data"], errors="coerce"
                        ).dt.date
                        df_di_ticker = df_di_ticker.dropna(subset=["data", "taxa"])

                        if df_di_ticker.empty:
                            st.info(
                                f"Não encontrei histórico para o contrato {ticker_alvo} "
                                "em `di1_historico.csv`."
                            )
                        else:
                            df_di_ticker = df_di_ticker.sort_values("data")

                            # última data disponível (Data ref.)
                            data_ref = df_di_ticker["data"].max()
                            taxa_atual = float(
                                df_di_ticker.loc[
                                    df_di_ticker["data"] == data_ref, "taxa"
                                ].iloc[-1]
                            )

                            # taxa há 1 semana
                            data_1sem = data_ref - timedelta(days=7)
                            df_sem = df_di_ticker[
                                (df_di_ticker["data"] >= data_1sem)
                                & (df_di_ticker["data"] <= data_ref)
                            ]
                            taxa_1sem = (
                                float(df_sem.sort_values("data").iloc[0]["taxa"])
                                if not df_sem.empty
                                else None
                            )

                            # taxa no início do mês
                            primeiro_dia_mes = data_ref.replace(day=1)
                            df_mes = df_di_ticker[
                                (df_di_ticker["data"] >= primeiro_dia_mes)
                                & (df_di_ticker["data"] <= data_ref)
                            ]
                            taxa_inicio_mes = (
                                float(df_mes.sort_values("data").iloc[0]["taxa"])
                                if not df_mes.empty
                                else None
                            )

                            # variações em p.p.
                            var_sem = (
                                taxa_atual - taxa_1sem
                                if taxa_1sem is not None
                                else None
                            )
                            var_mes = (
                                taxa_atual - taxa_inicio_mes
                                if taxa_inicio_mes is not None
                                else None
                            )

                            def _fmt_pct(v):
                                if v is None or (isinstance(v, float) and pd.isna(v)):
                                    return "-"
                                return f"{v:.2f}% a.a."

                            def _fmt_pp(v):
                                if v is None or (isinstance(v, float) and pd.isna(v)):
                                    return "-"
                                sinal = "+" if v > 0 else ""
                                return f"{sinal}{v:.2f} p.p."

                            linha_di = {
                                "Indicador": f"{ticker_alvo} (B3) – taxa DI Futuro ~5 anos",
                                "Data ref.": data_ref.strftime("%d/%m/%Y"),
                                "Taxa atual": _fmt_pct(taxa_atual),
                                "Taxa há 1 sem": _fmt_pct(taxa_1sem),
                                "Início do mês": _fmt_pct(taxa_inicio_mes),
                                "Var. sem": _fmt_pp(var_sem),
                                "Var. mês": _fmt_pp(var_mes),
                                "Fonte": "Curva DI Futuro B3 (CSV local)",
                            }

                            df_di_curto = pd.DataFrame([linha_di])
                            st.table(df_di_curto.set_index("Indicador"))


            # --- CAGED (saldo de empregos formais) ---
            st.markdown("**Mercado de Trabalho – CAGED (saldo de empregos formais)**")

            resumo_caged = resumo_caged_saldo_novo()

            # se não conseguiu carregar (None em tudo), mostra aviso
            if resumo_caged.get("saldo_atual") is None:
                st.info("Não foi possível carregar o resumo do CAGED.")
            else:
                # helper para deixar tudo em 'mil vagas' com formatação BR
                def _fmt_saldo_mil(v: float | None) -> str:
                    if v is None:
                        return "-"
                    valor_mil = v / 1_000.0
                    return _format_br_number(valor_mil, 1) + " mil"

                linha_caged = {
                    "Indicador": "CAGED – saldo de empregos formais",
                    "Data ref.": resumo_caged.get("referencia") or "-",
                    "Saldo atual": _fmt_saldo_mil(resumo_caged.get("saldo_atual")),
                    "Saldo há 12m": _fmt_saldo_mil(resumo_caged.get("saldo_12m")),
                    "Saldo há 24m": _fmt_saldo_mil(resumo_caged.get("saldo_24m")),
                    "Δ vs 12m": _fmt_saldo_mil(resumo_caged.get("delta_12m")),
                    "Média 5 anos (mesmo mês)": _fmt_saldo_mil(
                        resumo_caged.get("media_mes_5anos")
                    ),
                    "Fonte": "Novo CAGED – Ministério do Trabalho",
                }

                df_caged_curto = pd.DataFrame([linha_caged])
                st.table(df_caged_curto.set_index("Indicador"))
            
            # --- Bloco macro/fiscal: IBC-Br, desemprego, dívida, primário, balança comercial ---

            # Helpers genéricos de formatação
            def _fmt_pct_1(v: float | None) -> str:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return "-"
                return f"{v:.1f}%".replace(".", ",")

            def _fmt_pct_2(v: float | None) -> str:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return "-"
                return f"{v:.2f}%".replace(".", ",")

            def _fmt_pp_1(v: float | None) -> str:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return "-"
                sinal = "+" if v > 0 else ""
                return f"{sinal}{v:.1f} p.p.".replace(".", ",")

            def _fmt_real_bi(v: float | None) -> str:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return "-"
                return "R$ " + _format_br_number(v, 1) + " bi"

            def _fmt_usd_bi(v: float | None) -> str:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return "-"
                return "US$ " + _format_br_number(v, 1) + " bi"

            # Tenta carregar o pacote macro/fiscal completo
            try:
                dados_macro = carregar_dados_macro_fiscal_br()
            except Exception:
                dados_macro = None

            # --- Atividade – IBC-Br ---
            st.markdown("**Atividade – IBC-Br (dessazonalizado)**")
            if (dados_macro is None) or (dados_macro.ibcbr_nivel is None):
                st.info("Não foi possível carregar o IBC-Br dessazonalizado.")
            else:
                ibc_nivel = dados_macro.ibcbr_nivel
                ibc_var_mom = dados_macro.ibcbr_var_mom
                ibc_var_3m = dados_macro.ibcbr_var_3m_dessaz
                ibc_var_aa = dados_macro.ibcbr_var_aa
                ibc_ref = dados_macro.ibcbr_referencia or "-"

                linha_ibc = {
                    "Indicador": "IBC-Br – atividade (SA)",
                    "Data ref.": ibc_ref,
                    "Nível (índice)": _format_br_number(ibc_nivel, 2),
                    "Var. m/m (dessaz.)": _fmt_pct_2(ibc_var_mom),
                    "Var. 3m (dessaz.)": _fmt_pct_2(ibc_var_3m),
                    "Var. a/a (sem ajuste)": _fmt_pct_2(ibc_var_aa),
                    "Fonte": "BCB / SGS (IBC-Br dessazonalizado)",
                }
                df_ibc = pd.DataFrame([linha_ibc])
                st.table(df_ibc.set_index("Indicador"))

            # --- Mercado de Trabalho – Desemprego PNAD ---
            st.markdown("**Mercado de Trabalho – Desemprego (PNAD Contínua)**")
            if (dados_macro is None) or (dados_macro.desemprego_pnad is None):
                st.info("Não foi possível carregar a PNAD Contínua (desemprego).")
            else:
                dm = dados_macro
                desemp_atual = dm.desemprego_pnad
                desemp_12m = dm.desemprego_pnad_12m_atras
                desemp_24m = dm.desemprego_pnad_24m_atras
                desemp_delta_pp_12m = dm.desemprego_delta_pp_12m
                ref_pnad = dm.desemprego_pnad_referencia or "-"

                linha_desemp = {
                    "Indicador": "Desemprego – PNAD Contínua (tri móvel)",
                    "Data ref.": ref_pnad,
                    "Nível atual": _fmt_pct_1(desemp_atual),
                    "Nível há 12m": _fmt_pct_1(desemp_12m),
                    "Nível há 24m": _fmt_pct_1(desemp_24m),
                    "Δ 12m (p.p.)": _fmt_pp_1(desemp_delta_pp_12m),
                    "Fonte": "IBGE – PNAD Contínua (trimestre móvel)",
                }
                df_desemp = pd.DataFrame([linha_desemp])
                st.table(df_desemp.set_index("Indicador"))

            # --- Dívida Bruta do Governo Geral (% PIB) ---
            st.markdown("**Dívida Bruta do Governo Geral (% do PIB)**")
            if (dados_macro is None) or (dados_macro.divida_bruta_pct_pib is None):
                st.info("Não foi possível carregar a série de dívida bruta/PIB.")
            else:
                dm = dados_macro
                div_nivel = dm.divida_bruta_pct_pib
                div_12m = dm.divida_bruta_pct_pib_12m_atras
                div_24m = dm.divida_bruta_pct_pib_24m_atras
                div_ref = dm.divida_bruta_referencia or "-"
                # Δ a/a em p.p. (nível atual – nível de 12m atrás)
                div_delta_aa = None
                if (div_nivel is not None) and (div_12m is not None):
                    div_delta_aa = div_nivel - div_12m

                linha_divida = {
                    "Indicador": "Dívida Bruta Governo Geral (% PIB)",
                    "Data ref.": div_ref,
                    "Nível atual": _fmt_pct_2(div_nivel),
                    "Nível há 12m": _fmt_pct_2(div_12m),
                    "Nível há 24m": _fmt_pct_2(div_24m),
                    "Δ a/a (p.p.)": _fmt_pp_1(div_delta_aa),
                    "Fonte": "BCB / SGS (Dívida Bruta GG)",
                }
                df_divida = pd.DataFrame([linha_divida])
                st.table(df_divida.set_index("Indicador"))

            # --- Resultado Primário – Governo Central (R$ bi) ---
            st.markdown("**Resultado Primário do Governo Central (R$ bi)**")
            if (dados_macro is None) or (dados_macro.primario_mes_real_bi is None):
                st.info("Não foi possível carregar o resultado primário do Governo Central.")
            else:
                dm = dados_macro
                prim_mes = dm.primario_mes_real_bi
                prim_delta_mes_aa = dm.primario_mes_delta_real_bi_aa
                prim_acum_ano = dm.primario_ano_real_bi
                prim_ref = getattr(dm, "primario_referencia", None) or "-"

                linha_prim = {
                    "Indicador": "Resultado primário – mês (nominal)",
                    "Data ref.": prim_ref,
                    "Resultado do mês": _fmt_real_bi(prim_mes),
                    "Δ vs mesmo mês a/a": _fmt_real_bi(prim_delta_mes_aa),
                    "Acum. no ano": _fmt_real_bi(prim_acum_ano),
                    "Fonte": "Tesouro Nacional / STN (resultado primário nominal)",
                }
                df_prim = pd.DataFrame([linha_prim])
                st.table(df_prim.set_index("Indicador"))

            # --- Setor Externo – Balança Comercial (US$) ---
            st.markdown("**Balança Comercial (US$)**")
            try:
                resumo_balanca = resumo_balanca_comercial_mensal()
            except Exception:
                resumo_balanca = None

            if (resumo_balanca is None) or (resumo_balanca.get("saldo_mes_bi") is None):
                st.info("Não foi possível carregar o resumo mensal da balança comercial.")
            else:
                ref_bal = resumo_balanca.get("referencia") or "-"
                saldo_mes_bi = resumo_balanca.get("saldo_mes_bi")
                var_mes_pct_aa = resumo_balanca.get("var_mes_pct_aa")
                acum_ano_bi = resumo_balanca.get("acum_ano_bi")
                acum_ano_var_pct = resumo_balanca.get("acum_ano_var_pct")

                linha_balanca = {
                    "Indicador": "Balança comercial – saldo do mês",
                    "Data ref.": ref_bal,
                    "Saldo do mês": _fmt_usd_bi(saldo_mes_bi),
                    "Var. mês vs a/a": _fmt_pct_2(var_mes_pct_aa),
                    "Acum. no ano": _fmt_usd_bi(acum_ano_bi),
                    "Var. acum. ano vs a/a": _fmt_pct_2(acum_ano_var_pct),
                    "Fonte": "BCB – Balança Comercial (SISBACEN/SGS)",
                }
                df_balanca = pd.DataFrame([linha_balanca])
                st.table(df_balanca.set_index("Indicador"))


            # --- Risco-País – spread 10Y (Brasil/USA) ---
            st.markdown("**Risco-País – spread 10Y (Brasil/USA)**")

            (
                nivel_atual,
                _delta_aa,
                referencia,
                _media_12m,
                _delta_d1,
                inicio_mes,
                data_inicio_mes,
            ) = carregar_risco_brasil_spread_10y()

            if nivel_atual is None:
                st.info("Não foi possível carregar o spread 10Y Brasil/USA para o histórico.")
            else:
                # Lê o CSV completo para calcular o nível há 1 semana
                try:
                    df_risco = pd.read_csv(CSV_SPREAD)
                    df_risco["data"] = pd.to_datetime(
                        df_risco["data"], errors="coerce"
                    ).dt.date
                    df_risco = df_risco.dropna(subset=["data", "spread_pb"]).copy()
                    df_risco = df_risco.sort_values("data").reset_index(drop=True)
                except Exception:
                    df_risco = pd.DataFrame()

                if df_risco.empty:
                    st.info(
                        "Não foi possível carregar o histórico detalhado do spread 10Y."
                    )
                else:
                    data_ult = df_risco.iloc[-1]["data"]

                    # alvo: 1 semana atrás
                    alvo_sem = data_ult - timedelta(days=7)
                    df_sem = df_risco[df_risco["data"] <= alvo_sem]

                    nivel_1sem = (
                        float(df_sem.iloc[-1]["spread_pb"]) if not df_sem.empty else None
                    )

                    # variações
                    var_sem = (
                        float(nivel_atual - nivel_1sem)
                        if (nivel_1sem is not None)
                        else None
                    )
                    var_mes = (
                        float(nivel_atual - inicio_mes)
                        if (inicio_mes is not None)
                        else None
                    )

                    # helpers de formatação
                    def _fmt_nivel_pb(v: float | None) -> str:
                        if v is None:
                            return "-"
                        return f"{int(round(v))} p.b."

                    def _fmt_var_pb(v: float | None) -> str:
                        if v is None:
                            return "-"
                        n = int(round(v))
                        sinal = "+" if n > 0 else ""
                        return f"{sinal}{n} p.b."

                    linha_risco = {
                        "Indicador": "Spread 10Y Brasil/USA",
                        "Data ref.": referencia or data_ult.strftime("%d/%m/%Y"),
                        "Nível atual": _fmt_nivel_pb(nivel_atual),
                        "Nível há 1 sem": _fmt_nivel_pb(nivel_1sem),
                        "Início do mês": _fmt_nivel_pb(inicio_mes),
                        "Var. sem": _fmt_var_pb(var_sem),
                        "Var. mês": _fmt_var_pb(var_mes),  # vs início do mês
                        "Fonte": "Curva soberana BR10Y – US10Y (CSV local)",
                    }

                    df_risco_curto = pd.DataFrame([linha_risco])
                    st.table(df_risco_curto.set_index("Indicador"))


def _render_bloco5_atividade_legacy(df_ativ: pd.DataFrame):
    if df_ativ is None or df_ativ.empty:
        st.info("Ainda não há dados de atividade econômica disponíveis.")
        return

    st.markdown("### Atividade econômica – Indicadores do ciclo")
    st.caption("Indicadores classificados em antecedentes, coincidentes e defasados do ciclo econômico.")

    with st.container(border=True):
        # -----------------------------
        # Helpers locais (não mexe no resto do projeto)
        # -----------------------------
        def _fmt_pts(x, signed=False):
            if x is None:
                return "•"
            try:
                v = float(x)
            except Exception:
                return "•"
            s = f"{v:+.1f}" if signed else f"{v:.1f}"
            return f"{s.replace('.', ',')} pts"

        def _fmt_pp(x, digits=1, signed=False):
            if x is None:
                return "•"
            try:
                v = float(x)
            except Exception:
                return "•"
            s = f"{v:+.{digits}f}" if signed else f"{v:.{digits}f}"
            return f"{s.replace('.', ',')} p.p."
        

        # --- CSS simples do ícone/tooltip (usa o tooltip nativo do browser via title="...") ---
        st.markdown(
            """
        <style>
        /* mantém o look da tabela padrão (classe dataframe já é usada abaixo) */
        table.dataframe { width: 100%; }

        /* títulos das subseções (leve destaque, sem inventar cor nova) */
        .ion-subsection-title {
            font-size: 0.98rem;
            font-weight: 650;
            color: var(--ion-text-muted);
            /* mais respiro entre título e tabela */
            margin: 0.65rem 0 0.45rem 0;
        }
        </style>
        """,
            unsafe_allow_html=True,
        )

        def _fgv_stats_22plus(sigla: str):
            """
            Retorna estatísticas do nível (pontos) na janela >= 2022-01.
            Usa consolidado: data/sondagens_fgv/sondagens_fgv_consolidado.csv
            (mesmo CSV que você já confirmou que existe e tem colunas.)
            """
            try:
                if not sigla:
                    return None
                sig = str(sigla).upper()
                cut = pd.Timestamp("2022-01-01")

                # cache simples para não reler CSV toda hora
                if not hasattr(_fgv_stats_22plus, "_cache"):
                    _fgv_stats_22plus._cache = {}
                cache = _fgv_stats_22plus._cache

                if "dfc" not in cache:
                    arq_c = DATA_DIR / "sondagens_fgv" / "sondagens_fgv_consolidado.csv"
                    if arq_c.exists() and arq_c.stat().st_size > 0:
                        try:
                            cache["dfc"] = pd.read_csv(arq_c)
                        except Exception:
                            cache["dfc"] = None
                    else:
                        cache["dfc"] = None

                dfc = cache.get("dfc")
                if dfc is None or dfc.empty:
                    return None

                df = dfc[dfc["sigla"].astype(str).str.upper() == sig].copy()
                if df.empty:
                    return None

                df["mes_ref"] = pd.to_datetime(df["mes_ref"], errors="coerce")
                df["pontos"] = pd.to_numeric(df["pontos"], errors="coerce")
                df = df.dropna(subset=["mes_ref", "pontos"]).sort_values("mes_ref")
                win = df[df["mes_ref"] >= cut].copy()
                if win.empty:
                    return None

                # min / max com o mês
                i_min = win["pontos"].idxmin()
                i_max = win["pontos"].idxmax()
                r_min = win.loc[i_min]
                r_max = win.loc[i_max]

                out = {
                    "n": int(len(win)),
                    "mean": float(win["pontos"].mean()),
                    "min": float(r_min["pontos"]),
                    "min_mes": pd.to_datetime(r_min["mes_ref"]).strftime("%m/%Y"),
                    "max": float(r_max["pontos"]),
                    "max_mes": pd.to_datetime(r_max["mes_ref"]).strftime("%m/%Y"),
                }
                return out
            except Exception:
                return None


        def _fmt_pct(x, digits=1, signed=False):
            if x is None:
                return "•"
            try:
                v = float(x)
            except Exception:
                return "•"

            s = f"{v:+.{digits}f}" if signed else f"{v:.{digits}f}"
            return f"{s.replace('.', ',')}%"


        def _fgv_percentil_22plus(sigla: str):
            """
            Percentil do nível atual dentro da amostra pós-pandemia (>= 2022-01).
            Usa consolidado: data/sondagens_fgv/sondagens_fgv_consolidado.csv
            Fallback:        data/sondagens_fgv/{sigla}_fgv.csv
            """
            try:
                if not sigla:
                    return None
                sig = str(sigla).upper()
                cut = pd.Timestamp("2022-01-01")

                # cache (reaproveita o mesmo padrão do delta)
                if not hasattr(_fgv_percentil_22plus, "_cache"):
                    _fgv_percentil_22plus._cache = {}
                cache = _fgv_percentil_22plus._cache

                df = None

                # 1) consolidado
                if "dfc" not in cache:
                    arq_c = DATA_DIR / "sondagens_fgv" / "sondagens_fgv_consolidado.csv"
                    if arq_c.exists() and arq_c.stat().st_size > 0:
                        try:
                            cache["dfc"] = pd.read_csv(arq_c)
                        except Exception:
                            cache["dfc"] = None
                    else:
                        cache["dfc"] = None

                dfc = cache.get("dfc")
                if dfc is not None and not dfc.empty and "sigla" in dfc.columns:
                    dfx = dfc[dfc["sigla"].astype(str).str.upper() == sig].copy()
                    if not dfx.empty:
                        df = dfx

                # 2) fallback individual
                if df is None:
                    arq = DATA_DIR / "sondagens_fgv" / f"{sig.lower()}_fgv.csv"
                    if not arq.exists() or arq.stat().st_size == 0:
                        return None
                    df = pd.read_csv(arq)

                if df is None or df.empty or "mes_ref" not in df.columns or "pontos" not in df.columns:
                    return None

                df["mes_ref"] = pd.to_datetime(df["mes_ref"], errors="coerce")
                df["pontos"] = pd.to_numeric(df["pontos"], errors="coerce")
                df = df.dropna(subset=["mes_ref", "pontos"]).sort_values("mes_ref")

                if df.empty:
                    return None

                # nível atual = último mês disponível
                v_atual = float(df.iloc[-1]["pontos"])

                # janela pós-pandemia
                win = df[df["mes_ref"] >= cut]
                if win.empty:
                    return None

                x = win["pontos"].astype(float)
                n = len(x)
                if n < 12:  # evita percentil “mentiroso” com amostra muito curta
                    return None

                pct = 100.0 * (x.le(v_atual).sum() / n)
                return pct
            except Exception:
                return None

        def _quartil_label_from_pct_top(pct: float) -> str:
            """
            Aqui '1º quartil' = TOP 25% (melhor), como você quer na tela.
            pct = percentil (0..100), onde 100 = topo (muito alto), 0 = fundo (muito baixo).
            """
            if pct is None or (isinstance(pct, float) and math.isnan(pct)):
                return "•"
            pct = float(pct)

            if pct >= 75:
                return "1º quartil (muito forte)"
            if pct >= 50:
                return "2º quartil (forte)"
            if pct >= 25:
                return "3º quartil (fraco)"
            return "4º quartil (muito fraco)"

        _FGV_DESC = {
            "ICE": "Índice de Confiança Empresarial (síntese de confiança do setor empresarial).",
            "ICC": "Índice de Confiança do Consumidor (humor das famílias/consumo).",
            "ICI": "Índice de Confiança da Indústria (humor da indústria).",
            "ICS": "Índice de Confiança de Serviços (humor do setor de serviços).",
            "ICOM": "Índice de Confiança do Comércio (humor do varejo/comércio).",
            "ICST": "Índice de Confiança da Construção (humor da construção).",
        }

        def _with_tooltip_indicador(label: str, sigla: str) -> str:
            """
            Retorna HTML com tooltip (title) + ícone ⓘ visível.
            """
            sig = (str(sigla).upper() if sigla else "")
            desc = _FGV_DESC.get(sig, "Índice de confiança (FGV). Valores mais altos indicam maior confiança.")

            stt = _fgv_stats_22plus(sig)  # pode ter min/mean/max (e às vezes mês)
            if stt:
                # tenta pegar mês do min/max se existir
                min_txt = f"{stt['min']:.1f}" + (f" ({stt.get('min_mes')})" if stt.get("min_mes") else "")
                max_txt = f"{stt['max']:.1f}" + (f" ({stt.get('max_mes')})" if stt.get("max_mes") else "")
                tip = (
                    f"{sig} — {desc}\n"
                    f"Janela: 2022+ (n={stt['n']})\n"
                    f"Mín: {min_txt} | Média: {stt['mean']:.1f} | Máx: {max_txt}"
                )
            else:
                tip = f"{sig} — {desc}"

            tip_html = html.escape(tip).replace("\n", "&#10;")
            label_html = html.escape(str(label))

            return (
                f"<span class='fgv-ind' title='{tip_html}'>{label_html}</span>"
                f"<span class='fgv-info' title='{tip_html}'>ⓘ</span>"
            )


        def _render_table_html(df: pd.DataFrame):
            """
            Renderiza tabela HTML (permite tooltip por célula).
            """
            css = """
            <style>
            /* Faz o bloco HTML ficar com o mesmo “card”/contraste do st.table (ex.: Expectativas) */
            .fgv_tbl {
                width: 100%;
                box-sizing: border-box;
                background: linear-gradient(135deg, var(--ion-panel-1), var(--ion-panel-2));
                border-radius: 14px;
                border: 1px solid var(--ion-border-soft);
                overflow: hidden;
                /* evita “colar” no título e na borda do container (principalmente no último bloco) */
                margin: 0.35rem 0 0.85rem 0;
            }
            .fgv_tbl table { width: 100%; border-collapse: collapse; background: transparent; }
                /* Mantém o interior em cinza (como era antes), mas garantindo que spans/ícones
                    dentro das células não “fujam” da cor por CSS global. */
                .fgv_tbl thead th, .fgv_tbl thead th * { color: var(--ion-text-soft) !important; }
                .fgv_tbl tbody td, .fgv_tbl tbody td * { color: var(--ion-text-muted) !important; }

            .fgv_tbl th, .fgv_tbl td { padding: 10px 12px; border-bottom: 1px solid rgba(255,255,255,0.08); }
            .fgv_tbl th { font-weight: 600; text-align: left; }
            .fgv_tbl tr:hover td { background: rgba(255,255,255,0.03); }

            /* tooltip / ícone */
            .fgv-ind { cursor: help; }
            .fgv-info{
                display: inline-block;
                margin-left: 6px;
                font-size: 12px;
                line-height: 1;
                opacity: 0.75;
                cursor: help;
                user-select: none;
            }
            .fgv-info:hover { opacity: 1; }
            </style>
            """
            st.markdown(css, unsafe_allow_html=True)
            st.markdown(
                f"<div class='fgv_tbl'>{df.to_html(index=False, escape=False)}</div>",
                unsafe_allow_html=True,
            )



        def _quartil_forca_from_pct(pct: float) -> str:
            # pct é "percentil por baixo": 0 = muito baixo, 100 = muito alto
            if pct is None:
                return "•"

            # Queremos: TOP 25% = 1º quartil (muito forte)
            if pct >= 75:
                return "1º quartil (muito forte)"
            elif pct >= 50:
                return "2º quartil (forte)"
            elif pct >= 25:
                return "3º quartil (fraco)"
            else:
                return "4º quartil (muito fraco)"
            

        def _extract_sigla(indicador: str):
            # pega (ICC), (ICE), etc dentro do texto "Confiança ... (ICC) – nível"
            m = re.search(r"\((ICC|ICI|ICS|ICOM|ICST|ICE)\)", str(indicador))
            return m.group(1) if m else None

        def _fgv_delta_pts(sigla: str, meses_atras: int):
            """Calcula (pontos do último mês) - (pontos de N meses atrás).

            Preferência: data/sondagens_fgv/sondagens_fgv_consolidado.csv
            Fallback:    data/sondagens_fgv/{sigla_lower}_fgv.csv
            """
            try:
                if not sigla:
                    return None

                sig = str(sigla).upper()

                # cache (evita reler CSV a cada linha)
                if not hasattr(_fgv_delta_pts, "_cache"):
                    _fgv_delta_pts._cache = {}
                cache = _fgv_delta_pts._cache

                df = None

                # 1) consolidado
                if "dfc" not in cache:
                    arq_c = DATA_DIR / "sondagens_fgv" / "sondagens_fgv_consolidado.csv"
                    if arq_c.exists() and arq_c.stat().st_size > 0:
                        try:
                            cache["dfc"] = pd.read_csv(arq_c)
                        except Exception:
                            cache["dfc"] = None
                    else:
                        cache["dfc"] = None

                dfc = cache.get("dfc", None)
                if dfc is not None and not dfc.empty and "sigla" in dfc.columns:
                    dfx = dfc[dfc["sigla"].astype(str).str.upper() == sig].copy()
                    if dfx is not None and not dfx.empty:
                        df = dfx

                # 2) fallback individual
                if df is None:
                    arq = DATA_DIR / "sondagens_fgv" / f"{sig.lower()}_fgv.csv"
                    if not arq.exists() or arq.stat().st_size == 0:
                        return None
                    df = pd.read_csv(arq)

                if df is None or df.empty or "mes_ref" not in df.columns or "pontos" not in df.columns:
                    return None

                df["mes_ref"] = pd.to_datetime(df["mes_ref"], errors="coerce")
                df = df.dropna(subset=["mes_ref"]).sort_values("mes_ref")
                if df.empty:
                    return None
                
                df["pontos"] = pd.to_numeric(df["pontos"], errors="coerce")
                df = df.dropna(subset=["pontos"])
                if df.empty:
                    return None

                df["per"] = df["mes_ref"].dt.to_period("M")
                per_last = df["per"].iloc[-1]
                per_target = per_last - int(meses_atras)

                row_last = df.iloc[-1]
                row_target = df[df["per"] == per_target]
                if row_target.empty:
                    return None

                v_last = float(row_last["pontos"])
                v_prev = float(row_target.iloc[-1]["pontos"])
                return v_last - v_prev
            except Exception:
                return None
        # -----------------------------
        # Base
        # -----------------------------
        df_base = df_ativ.copy()

        # Garante colunas esperadas (evita quebrar se alguma vier faltando)
        for col in ["Indicador", "Classificação", "Mês ref.", "Var. mensal", "Acum. no ano", "Acum. 12 meses", "Fonte"]:
            if col not in df_base.columns:
                df_base[col] = "•"

        # Separa por tipo (sem radios / sem filtros)
        df_ant = df_base[df_base["Classificação"].astype(str).str.contains("Antecedente", na=False)].copy()
        df_coi = df_base[df_base["Classificação"].astype(str).str.contains("Coincidente", na=False)].copy()
        df_def = df_base[df_base["Classificação"].astype(str).str.contains("Defasado", na=False)].copy()

        # -----------------------------
        # 1) ANTECEDENTES (FGV) — colunas “de gestor”
        #    - Nível
        #    - Δ m/m (pts)
        #    - Δ 3m (pts)
        #    - Δ 12m (pts)
        # -----------------------------
        if not df_ant.empty:
            df_ant["sigla"] = df_ant["Indicador"].apply(_extract_sigla)

            df_ant["Δ 3m (Mês ref. vs 3 meses atrás)"] = df_ant["sigla"].apply(lambda s: _fmt_pts(_fgv_delta_pts(s, 3), signed=True) if s else "•")
            df_ant["Δ 12m (Mês ref. vs 12 meses atrás)"] = df_ant["sigla"].apply(lambda s: _fmt_pts(_fgv_delta_pts(s, 12), signed=True) if s else "•")
            
            # percentil numérico (0..100) e quartil (onde 1º = TOP 25%)
            df_ant["_pct22"] = df_ant["sigla"].apply(lambda s: _fgv_percentil_22plus(s) if s else None)
            df_ant["Quartil (2022+)"] = df_ant["_pct22"].apply(_quartil_label_from_pct_top)
            
            # --- FIX: evita duplicar "Nível" quando o df_ativ já vem com essa coluna ---
            if ("Nível" in df_ant.columns) and ("Acum. 12 meses" in df_ant.columns):
                # Para FGV, o "nível" que você está usando é o que está em "Acum. 12 meses"
                # (você renomeia ela para "Nível" logo abaixo). Então removemos o "Nível" pré-existente.
                df_ant = df_ant.drop(columns=["Nível"])

            # Seu dataframe “cru” usa "Acum. 12 meses" para guardar o nível (FGV)
            df_ant_view = df_ant.copy()

            # 1) Renomeia só o que não conflita
            df_ant_view = df_ant_view.rename(
                columns={
                    "Var. mensal": "Δ m/m (Mês ref. vs mês anterior)",
                    "Acum. no ano": "No ano (YTD)",
                }
            )

            # 2) Garante que "Nível" vai existir UMA vez só
            if "Nível" in df_ant_view.columns:
                df_ant_view = df_ant_view.drop(columns=["Nível"])

            df_ant_view["Nível"] = df_ant_view["Acum. 12 meses"]


            # tooltip no nome do indicador (usa sigla da própria linha)
            df_ant_view["Indicador"] = df_ant_view.apply(
                lambda r: _with_tooltip_indicador(r["Indicador"], r.get("sigla")),
                axis=1
            )

            # Mantém só o que faz sentido para antecedente
            df_ant_view = df_ant_view[
                [
                    "Indicador",
                    "Mês ref.",
                    "Δ m/m (Mês ref. vs mês anterior)",
                    "Δ 3m (Mês ref. vs 3 meses atrás)",
                    "Δ 12m (Mês ref. vs 12 meses atrás)",
                    "Quartil (2022+)",
                    "Nível",
                    "Fonte",
                ]
            ].copy()

            # Ordenação simples e estável
            # --- FIX: evita erro pandas "The column label 'Nível' is not unique"
            # 1) normaliza nomes (trim) e 2) remove duplicadas mantendo a última (normalmente a mais "recente/correta")
            df_ant_view.columns = pd.Index(df_ant_view.columns).map(lambda x: str(x).strip())
            if df_ant_view.columns.duplicated().any():
                df_ant_view = df_ant_view.loc[:, ~df_ant_view.columns.duplicated(keep="last")].copy()

            # Ordenação simples e estável (só usa 'Nível' se existir e estiver único)
            sort_cols = ["Mês ref.", "Fonte"]
            ascending = [False, True]
            if "Nível" in df_ant_view.columns and list(df_ant_view.columns).count("Nível") == 1:
                sort_cols.append("Nível")
                ascending.append(False)

            df_ant_view = df_ant_view.sort_values(sort_cols, ascending=ascending)

            st.markdown("<div class='ion-subsection-title'>Antecedentes (Confiança – FGV)</div>", unsafe_allow_html=True)
            try:
                refs_fgv = pd.to_datetime(df_ant["Mês ref."], format="%m/%Y", errors="coerce")
                ref_fgv = refs_fgv.max()
                meses_fgv = (
                    (pd.Timestamp.now().year - ref_fgv.year) * 12
                    + pd.Timestamp.now().month - ref_fgv.month
                ) if pd.notna(ref_fgv) else 999
            except Exception:
                meses_fgv = 999

            if meses_fgv > 3:
                st.warning(
                    "Os indicadores de confiança aguardam atualização da fonte e não entram na leitura executiva."
                )
                with st.expander("Consultar dados antigos da FGV", expanded=False):
                    _render_table_html(df_ant_view)
            else:
                _render_table_html(df_ant_view)


        
        # -----------------------------
        # 2) COINCIDENTES (Atividade – IBGE/BCB/FGV) — “gestor-like”
        #
        # Objetivo para gestão:
        # - Responder rapidamente: o ciclo está acelerando ou desacelerando?
        # - Mostrar o último dado (quando existe um nível interpretável) + momentum em janelas curtas.
        #
        # Regras:
        # - NUCI: tem nível (%). Δ em p.p.; quartil (2022+) usa o nível (padrão Antecedentes).
        # - IBC-Br: tem nível (índice). Curto prazo (m/m, 3m) usa SA; quartil (2022+) usa o nível SA (padrão Antecedentes).
        # - IBGE (PIM/PMS/PMC): CSV offline só tem variações; quartil (2022+) usa Δ 3m.
        #   Δ 3m é acumulado composto dos últimos 3 m/m.
        # -----------------------------
        if not df_coi.empty:

            # Carrega/resume séries offline (quando disponíveis)
            nuci = _resumo_nuci_gestor_like()
            ibc = _resumo_ibcbr_gestor_like()
            pim = _resumo_ibge_gestor_like("PIM", PIM_CSV)
            pms = _resumo_ibge_gestor_like("PMS", PMS_CSV)
            pmc = _resumo_ibge_gestor_like("PMC", PMC_CSV)

            def _with_tooltip(label: str, tip: str) -> str:
                tip_html = html.escape(str(tip)).replace("\n", "&#10;")
                label_html = html.escape(str(label))
                return (
                    f"<span class='fgv-ind' title='{tip_html}'>{label_html}</span>"
                    f"<span class='fgv-info' title='{tip_html}'>ⓘ</span>"
                )

            def _cmp_vs_media(val: float | None, mu: float | None) -> str:
                if val is None or mu is None or pd.isna(val) or pd.isna(mu):
                    return "•"
                if float(val) > float(mu):
                    return "acima"
                if float(val) < float(mu):
                    return "abaixo"
                return "na média"

            def _linha_vs_media(
                rotulo: str,
                val: float | None,
                mu: float | None,
                fmt: callable,
            ) -> str:
                if val is None or mu is None or pd.isna(val) or pd.isna(mu):
                    return f"{rotulo} vs média (2022+): •"
                return f"{rotulo} vs média (2022+): {fmt(val)} | média {fmt(mu)} ({_cmp_vs_media(val, mu)})"

            def _linha_nivel_atual(rotulo: str, nivel: float | None, fmt: callable) -> str:
                if nivel is None or pd.isna(nivel):
                    return f"{rotulo}: •"
                return f"{rotulo}: {fmt(nivel)}"

            def _linha_stats_nivel_22plus(
                n: int | None,
                vmin: float | None,
                vmean: float | None,
                vmax: float | None,
                fmt: callable,
            ) -> str:
                if (
                    n is None
                    or vmin is None
                    or vmean is None
                    or vmax is None
                    or pd.isna(vmin)
                    or pd.isna(vmean)
                    or pd.isna(vmax)
                ):
                    return "Mín (2022+): •\nMédia (2022+): •\nMáx (2022+): •"
                return f"Mín (2022+): {fmt(vmin)}\nMédia (2022+): {fmt(vmean)}\nMáx (2022+): {fmt(vmax)}"

            def _row(
                indicador: str,
                ref: str,
                mm: str,
                d3: str,
                d12: str,
                quartil: str,
                fonte: str,
            ) -> dict:
                return {
                    "Indicador": indicador,
                    "Mês ref.": ref or "•",
                    "Δ m/m (Mês ref. vs mês anterior)": mm,
                    "Δ 3m (Mês ref. vs 3 meses atrás)": d3,
                    "Δ 12m (Mês ref. vs 12 meses atrás)": d12,
                    "Quartil (2022+)": quartil,
                    "Fonte": fonte,
                }

            rows = []

            # IBGE (sem nível oficial no CSV): quartil por 3m
            def _ibge_row(nome: str, r: dict, fonte: str) -> None:
                if not r.get("referencia"):
                    return
                pct22 = r.get("pct22")
                quartil = _quartil_label_from_pct_top(pct22)
                n22 = r.get("n22_3m")
                mu3 = r.get("mu22_3m")
                stats = ""
                if (n22 is not None) and (mu3 is not None):
                    stats = f"\nBase do quartil (2022+): N={int(n22)} | média Δ 3m={mu3:+.2f}%"
                l_mm = _linha_vs_media(
                    "Δ m/m",
                    r.get("mm_pct"),
                    r.get("mu22_mm"),
                    lambda x: _fmt_pct(float(x), digits=1, signed=True),
                )
                l_12 = _linha_vs_media(
                    "Δ 12m",
                    r.get("d12_pct"),
                    r.get("mu22_12m"),
                    lambda x: _fmt_pct(float(x), digits=1, signed=True),
                )
                tip = (
                    "IBGE (volume, %).\n"
                    "Conceito: variação do volume/produção do setor (proxy de atividade setorial).\n"
                    f"{l_mm}\n"
                    f"{l_12}\n"
                    f"{stats}"
                )
                indicador = _with_tooltip(nome, tip)
                rows.append(
                    _row(
                        indicador=indicador,
                        ref=r.get("referencia"),
                        mm=_fmt_pct(r.get("mm_pct"), digits=1, signed=False),
                        d3=_fmt_pct(r.get("d3_pct"), digits=2, signed=False),
                        d12=_fmt_pct(r.get("d12_pct"), digits=1, signed=False),
                        quartil=quartil,
                        fonte=fonte,
                    )
                )

            _ibge_row("Indústria (PIM-PF) – produção física", pim, "IBGE / PIM-PF — SIDRA")
            _ibge_row("Serviços (PMS) – volume", pms, "IBGE / PMS — SIDRA")
            _ibge_row("Varejo (PMC) – volume", pmc, "IBGE / PMC — SIDRA")

            # NUCI (p.p. + nível %): quartil por Δ 3m (p.p.)
            if nuci.get("referencia"):
                pct22 = nuci.get("pct22")
                quartil = _quartil_label_from_pct_top(pct22)
                try:
                    stats_nivel = _linha_stats_nivel_22plus(
                        nuci.get("lvl22_n"),
                        nuci.get("lvl22_min"),
                        nuci.get("lvl22_mean"),
                        nuci.get("lvl22_max"),
                        lambda x: _fmt_pct(float(x), digits=1, signed=False),
                    )
                    nivel_atual = _linha_nivel_atual(
                        "Nível atual",
                        nuci.get("nivel"),
                        lambda x: _fmt_pct(float(x), digits=1, signed=False),
                    )
                    tip = (
                        "Conceito: NUCI = Nível de Utilização da Capacidade Instalada da Indústria (FGV IBRE).\n"
                        "Leitura: % alto = menos folga; % baixo = mais folga.\n"
                        f"{nivel_atual}\n"
                        f"{stats_nivel}"
                    )
                except Exception:
                    tip = (
                        "Conceito: NUCI = Nível de Utilização da Capacidade Instalada da Indústria (FGV IBRE).\n"
                        "Leitura: % alto = menos folga; % baixo = mais folga.\n"
                        "Nível atual: •\n"
                        "Mín (2022+): •\n"
                        "Média (2022+): •\n"
                        "Máx (2022+): •"
                    )
                indicador = _with_tooltip("NUCI – utilização da capacidade", tip)
                rows.append(
                    _row(
                        indicador=indicador,
                        ref=nuci.get("referencia"),
                        mm=_fmt_pp(nuci.get("mm_pp"), digits=1, signed=True),
                        d3=_fmt_pp(nuci.get("d3_pp"), digits=1, signed=True),
                        d12=_fmt_pp(nuci.get("d12_pp"), digits=1, signed=True),
                        quartil=quartil,
                        fonte="FGV IBRE – Sondagem da Indústria",
                    )
                )

            # IBC-Br (nível índice + variações %): quartil por Δ 3m
            if ibc.get("referencia"):
                pct22 = ibc.get("pct22")
                quartil = _quartil_label_from_pct_top(pct22)
                try:
                    stats_nivel = _linha_stats_nivel_22plus(
                        ibc.get("lvl22_n"),
                        ibc.get("lvl22_min"),
                        ibc.get("lvl22_mean"),
                        ibc.get("lvl22_max"),
                        lambda x: _fmt_num(float(x), digits=1),
                    )
                    nivel_atual = _linha_nivel_atual(
                        "Nível atual (SA)",
                        ibc.get("nivel"),
                        lambda x: _fmt_num(float(x), digits=1),
                    )
                    tip = (
                        "Conceito: IBC-Br = índice mensal de atividade (proxy do PIB; BCB).\n"
                        f"{nivel_atual}\n"
                        f"{stats_nivel}"
                    )
                except Exception:
                    tip = (
                        "Conceito: IBC-Br = índice mensal de atividade (proxy do PIB; BCB).\n"
                        "Nível atual (SA): •\n"
                        "Mín (2022+): •\n"
                        "Média (2022+): •\n"
                        "Máx (2022+): •"
                    )
                indicador = _with_tooltip("IBC-Br (BCB) – índice", tip)
                rows.append(
                    _row(
                        indicador=indicador,
                        ref=ibc.get("referencia"),
                        mm=_fmt_pct(ibc.get("mm_pct"), digits=2, signed=False),
                        d3=_fmt_pct(ibc.get("d3_pct"), digits=2, signed=False),
                        d12=_fmt_pct(ibc.get("d12_pct"), digits=2, signed=False),
                        quartil=quartil,
                        fonte="Banco Central — SGS",
                    )
                )

            df_coi_view = pd.DataFrame(rows)

            nuci_hidden = False
            if not df_coi_view.empty:
                try:
                    nuci_state, _ = _freshness_state(nuci.get("referencia"), "mensal")
                    if nuci_state == "defasado":
                        df_coi_view = df_coi_view[
                            ~df_coi_view["Indicador"].astype(str).str.contains("NUCI", case=False, na=False)
                        ].copy()
                        nuci_hidden = True
                except Exception:
                    pass

            if not df_coi_view.empty:
                df_coi_view = df_coi_view[
                    [
                        "Indicador",
                        "Mês ref.",
                        "Δ m/m (Mês ref. vs mês anterior)",
                        "Δ 3m (Mês ref. vs 3 meses atrás)",
                        "Δ 12m (Mês ref. vs 12 meses atrás)",
                        "Quartil (2022+)",
                        "Fonte",
                    ]
                ].copy()

            st.markdown("<div class='ion-subsection-title'>Coincidentes (Atividade – IBGE/BCB/FGV)</div>", unsafe_allow_html=True)
            if nuci_hidden:
                st.caption("NUCI temporariamente oculto porque a fonte local está defasada.")
            if df_coi_view.empty:
                st.info("Sem dados coincidentes disponíveis no momento.")
            else:
                _render_table_html(df_coi_view)
        # -----------------------------
        # 3) DEFASADOS (se você adicionar depois)
        # -----------------------------
        # Lista fixa (5) – Defasados do tipo “confirmadores / consequências”, todos CSV-only.
        try:
            pnad = _resumo_pnad_desemprego_gestor_like()
            caged = _resumo_caged_saldo_gestor_like()
            ipca12 = _resumo_ipca_12m_gestor_like()
            divida = _resumo_divida_bruta_gestor_like()
            prim12 = _resumo_primario_12m_gestor_like()
        except Exception:
            pnad = {}
            caged = {}
            ipca12 = {}
            divida = {}
            prim12 = {}

        def _with_tooltip(label: str, tip: str) -> str:
            tip_html = html.escape(str(tip)).replace("\n", "&#10;")
            label_html = html.escape(str(label))
            return (
                f"<span class='fgv-ind' title='{tip_html}'>{label_html}</span>"
                f"<span class='fgv-info' title='{tip_html}'>ⓘ</span>"
            )

        def _linha_nivel_atual(rotulo: str, nivel: float | None, fmt: callable) -> str:
            if nivel is None or pd.isna(nivel):
                return f"{rotulo}: •"
            return f"{rotulo}: {fmt(nivel)}"

        def _linha_stats_nivel_22plus(
            n: int | None,
            vmin: float | None,
            vmean: float | None,
            vmax: float | None,
            fmt: callable,
        ) -> str:
            if (
                n is None
                or vmin is None
                or vmean is None
                or vmax is None
                or pd.isna(vmin)
                or pd.isna(vmean)
                or pd.isna(vmax)
            ):
                return "Mín (2022+): •\nMédia (2022+): •\nMáx (2022+): •"
            return f"Mín (2022+): {fmt(vmin)}\nMédia (2022+): {fmt(vmean)}\nMáx (2022+): {fmt(vmax)}"

        def _row(
            indicador: str,
            ref: str,
            nivel: str,
            mm: str,
            d3: str,
            d12: str,
            quartil: str,
            fonte: str,
        ) -> dict:
            return {
                "Indicador": indicador,
                "Mês ref.": ref or "•",
                "Nível": nivel,
                "Δ m/m (Mês ref. vs mês anterior)": mm,
                "Δ 3m (Mês ref. vs 3 meses atrás)": d3,
                "Δ 12m (Mês ref. vs 12 meses atrás)": d12,
                "Quartil (2022+)": quartil,
                "Fonte": fonte,
            }

        rows_def = []

        # 1) PNAD desemprego (menor = melhor)
        if pnad.get("referencia"):
            quartil = _quartil_label_from_pct_top(pnad.get("pct22"))
            tip = (
                "Conceito: PNAD Contínua (taxa de desocupação, %, trimestre móvel).\n"
                "Leitura: menor desemprego = melhor (mais apertado).\n"
                + _linha_nivel_atual("Nível atual", pnad.get("nivel"), lambda x: _fmt_pct(float(x), digits=1))
                + "\n"
                + _linha_stats_nivel_22plus(
                    pnad.get("lvl22_n"),
                    pnad.get("lvl22_min"),
                    pnad.get("lvl22_mean"),
                    pnad.get("lvl22_max"),
                    lambda x: _fmt_pct(float(x), digits=1),
                )
            )
            rows_def.append(
                _row(
                    indicador=_with_tooltip("Desemprego (PNAD)", tip),
                    ref=pnad.get("referencia"),
                    nivel=_fmt_pct(pnad.get("nivel"), digits=1),
                    mm=_fmt_pp(pnad.get("mm_pp"), digits=1, signed=True),
                    d3=_fmt_pp(pnad.get("d3_pp"), digits=1, signed=True),
                    d12=_fmt_pp(pnad.get("d12_pp"), digits=1, signed=True),
                    quartil=quartil,
                    fonte="IBGE — SIDRA",
                )
            )

        # 2) CAGED saldo 12m (maior = melhor)
        if caged.get("referencia"):
            quartil = _quartil_label_from_pct_top(caged.get("pct22"))
            tip = (
                "Conceito: Novo CAGED (saldo de empregos formais).\n"
                "Nível: saldo acumulado em 12m (vagas).\n"
                + _linha_nivel_atual("Nível atual (12m)", caged.get("nivel_12m"), lambda x: _fmt_mil(float(x), digits=0))
                + "\n"
                + _linha_stats_nivel_22plus(
                    caged.get("lvl22_n"),
                    caged.get("lvl22_min"),
                    caged.get("lvl22_mean"),
                    caged.get("lvl22_max"),
                    lambda x: _fmt_mil(float(x), digits=0),
                )
            )
            rows_def.append(
                _row(
                    indicador=_with_tooltip("Emprego formal (CAGED)", tip),
                    ref=caged.get("referencia"),
                    nivel=_fmt_mil(caged.get("nivel_12m"), digits=0),
                    mm=_fmt_mil(caged.get("mm"), digits=0, signed=True),
                    d3=_fmt_mil(caged.get("d3"), digits=0, signed=True),
                    d12=_fmt_mil(caged.get("d12"), digits=0, signed=True),
                    quartil=quartil,
                    fonte="Ipeadata",
                )
            )

        # 3) IPCA 12m (menor = melhor)
        if ipca12.get("referencia"):
            quartil = _quartil_label_from_pct_top(ipca12.get("pct22"))
            tip = (
                "Conceito: IPCA (inflação ao consumidor).\n"
                "Nível: inflação em 12m (%), calculada a partir dos meses.\n"
                "Leitura: menor inflação = melhor (menos pressão).\n"
                + _linha_nivel_atual("Nível atual (12m)", ipca12.get("nivel_12m"), lambda x: _fmt_pct(float(x), digits=1))
                + "\n"
                + _linha_stats_nivel_22plus(
                    ipca12.get("lvl22_n"),
                    ipca12.get("lvl22_min"),
                    ipca12.get("lvl22_mean"),
                    ipca12.get("lvl22_max"),
                    lambda x: _fmt_pct(float(x), digits=1),
                )
            )
            rows_def.append(
                _row(
                    indicador=_with_tooltip("Inflação (IPCA 12m)", tip),
                    ref=ipca12.get("referencia"),
                    nivel=_fmt_pct(ipca12.get("nivel_12m"), digits=1),
                    mm=_fmt_pp(ipca12.get("mm_pp"), digits=1, signed=True),
                    d3=_fmt_pp(ipca12.get("d3_pp"), digits=1, signed=True),
                    d12=_fmt_pp(ipca12.get("d12_pp"), digits=1, signed=True),
                    quartil=quartil,
                    fonte="IBGE — SIDRA",
                )
            )

        # 4) Resultado primário 12m (maior = melhor)
        if prim12.get("referencia"):
            quartil = _quartil_label_from_pct_top(prim12.get("pct22"))
            tip = (
                "Conceito: Resultado primário do Governo Central.\n"
                "Nível: soma em 12m (R$ bi).\n"
                + _linha_nivel_atual("Nível atual (12m)", prim12.get("nivel_12m"), lambda x: _fmt_bi(float(x), digits=1))
                + "\n"
                + _linha_stats_nivel_22plus(
                    prim12.get("lvl22_n"),
                    prim12.get("lvl22_min"),
                    prim12.get("lvl22_mean"),
                    prim12.get("lvl22_max"),
                    lambda x: _fmt_bi(float(x), digits=1),
                )
            )
            rows_def.append(
                _row(
                    indicador=_with_tooltip("Primário GC (12m)", tip),
                    ref=prim12.get("referencia"),
                    nivel=_fmt_bi(prim12.get("nivel_12m"), digits=1),
                    mm=_fmt_bi(prim12.get("mm"), digits=1, signed=True),
                    d3=_fmt_bi(prim12.get("d3"), digits=1, signed=True),
                    d12=_fmt_bi(prim12.get("d12"), digits=1, signed=True),
                    quartil=quartil,
                    fonte="Tesouro Nacional — STN",
                )
            )

        # 5) Dívida bruta/PIB (menor = melhor)
        if divida.get("referencia"):
            quartil = _quartil_label_from_pct_top(divida.get("pct22"))
            tip = (
                "Conceito: Dívida Bruta do Governo Geral (% do PIB).\n"
                "Leitura: menor dívida = melhor (menor risco/pressão fiscal).\n"
                + _linha_nivel_atual("Nível atual", divida.get("nivel"), lambda x: _fmt_pct(float(x), digits=1))
                + "\n"
                + _linha_stats_nivel_22plus(
                    divida.get("lvl22_n"),
                    divida.get("lvl22_min"),
                    divida.get("lvl22_mean"),
                    divida.get("lvl22_max"),
                    lambda x: _fmt_pct(float(x), digits=1),
                )
            )
            rows_def.append(
                _row(
                    indicador=_with_tooltip("Dívida bruta/PIB", tip),
                    ref=divida.get("referencia"),
                    nivel=_fmt_pct(divida.get("nivel"), digits=1),
                    mm=_fmt_pp(divida.get("mm_pp"), digits=1, signed=True),
                    d3=_fmt_pp(divida.get("d3_pp"), digits=1, signed=True),
                    d12=_fmt_pp(divida.get("d12_pp"), digits=1, signed=True),
                    quartil=quartil,
                    fonte="Banco Central — SGS",
                )
            )

        df_def_view = pd.DataFrame(rows_def)
        if not df_def_view.empty:
            df_def_view = df_def_view[
                [
                    "Indicador",
                    "Mês ref.",
                    "Nível",
                    "Δ m/m (Mês ref. vs mês anterior)",
                    "Δ 3m (Mês ref. vs 3 meses atrás)",
                    "Δ 12m (Mês ref. vs 12 meses atrás)",
                    "Quartil (2022+)",
                    "Fonte",
                ]
            ].copy()

        st.markdown("<div class='ion-subsection-title'>Defasados (Trabalho, Inflação e Fiscal)</div>", unsafe_allow_html=True)
        if df_def_view.empty:
            st.info("Sem dados defasados disponíveis no momento (verifique os CSVs em data/).");
        else:
            _render_table_html(df_def_view)



def render_bloco5_atividade(df_ativ: pd.DataFrame):
    """Leitura executiva de atividade para clientes e decisão de alocação."""

    _injetar_estilo_graficos_globais()
    st.markdown("### Leitura da atividade brasileira")
    st.caption(
        "O que o crescimento, os setores e o mercado de trabalho dizem sobre juros, "
        "lucros e qualidade do crédito. Só entram dados dentro da cadência normal da fonte."
    )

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

    series = {
        "pib": ("PIB trimestral", pib, "trimestral", pib.get("data")),
        "ibc": ("IBC-Br", ibc, "mensal_lenta", ibc.get("referencia")),
        "pim": ("Indústria", pim, "mensal_lenta", pim.get("referencia")),
        "pms": ("Serviços", pms, "mensal_lenta", pms.get("referencia")),
        "pmc": ("Varejo", pmc, "mensal_lenta", pmc.get("referencia")),
        "nuci": ("Capacidade industrial", nuci, "mensal", nuci.get("referencia")),
        "pnad": ("Desemprego", pnad, "mensal_lenta", pnad.get("referencia")),
        "caged": ("Emprego formal", caged, "mensal_lenta", caged.get("referencia")),
        "fgv": ("Confiança FGV", ice, "mensal", ice.get("referencia")),
    }
    states: dict[str, str] = {}
    hidden: list[str] = []
    for key, (label, _summary, cadence, reference) in series.items():
        state, _ = _freshness_state(reference, cadence)
        states[key] = state
        if state in {"defasado", "indisponivel"}:
            hidden.append(label)

    def available(key: str) -> bool:
        return states.get(key) not in {"defasado", "indisponivel"}

    def fmt(value, digits=1, suffix="", signed=False, empty="—") -> str:
        try:
            number = float(value)
            if pd.isna(number):
                return empty
        except Exception:
            return empty
        if abs(number) < 0.5 * (10 ** (-digits)):
            raw = f"{0:.{digits}f}"
        else:
            raw = f"{number:+.{digits}f}" if signed else f"{number:.{digits}f}"
        return raw.replace(".", ",") + suffix

    def fmt_mil(value, signed=True) -> str:
        try:
            number = float(value) / 1000.0
            if pd.isna(number):
                return "—"
        except Exception:
            return "—"
        raw = f"{number:+.0f}" if signed else f"{number:.0f}"
        return raw.replace(".", ",") + " mil"

    def story(kicker: str, reference: str, title: str, value: str, body: str, tone: str) -> str:
        return (
            f'<article class="market-story-card tone-{html.escape(tone)}">'
            f'<div class="market-story-top"><span>{html.escape(kicker)}</span>'
            f'<small>{html.escape(reference or "SEM DADO")}</small></div>'
            f'<h4>{html.escape(title)}</h4>'
            f'<div class="market-story-value">{html.escape(value)}</div>'
            f'<p>{html.escape(body)}</p></article>'
        )

    stories: list[str] = []
    if available("pib"):
        pib_qoq = pib.get("pib_qoq")
        pib_title = "PIB mantém expansão" if pib_qoq is not None and pib_qoq > 0 else "PIB perde força"
        pib_tone = "positive" if pib_qoq is not None and pib_qoq > 0.5 else "warning" if pib_qoq is not None and pib_qoq >= 0 else "negative"
        pib_body = (
            f"Consumo das famílias {fmt(pib.get('consumo_qoq'), 1, '%', True)} no trimestre e "
            f"investimento {fmt(pib.get('investimento_qoq'), 1, '%', True)}; a composição ajuda a avaliar a qualidade do crescimento."
        )
        stories.append(
            story(
                "CRESCIMENTO",
                pib.get("referencia", ""),
                pib_title,
                f"PIB {fmt(pib_qoq, 1, '% t/t', True)} · {fmt(pib.get('pib_yoy'), 1, '% a/a', True)}",
                pib_body,
                pib_tone,
            )
        )

    monthly = [
        ("IBC", ibc.get("mm_pct"), available("ibc")),
        ("indústria", pim.get("mm_pct"), available("pim")),
        ("serviços", pms.get("mm_pct"), available("pms")),
        ("varejo", pmc.get("mm_pct"), available("pmc")),
    ]
    monthly_valid = [(name, value) for name, value, ok in monthly if ok and value is not None]
    if monthly_valid:
        positives = sum(float(value) > 0 for _, value in monthly_valid)
        if positives >= max(3, len(monthly_valid) - 1):
            month_title, month_tone = "Atividade mensal avança", "positive"
        elif positives <= 1:
            month_title, month_tone = "Atividade perde tração", "negative"
        else:
            month_title, month_tone = "Atividade mensal heterogênea", "warning"
        month_value = " · ".join(
            f"{name} {fmt(value, 1 if name != 'IBC' else 2, '%', True)}"
            for name, value in monthly_valid[:2]
        )
        month_body = (
            f"Serviços {fmt(pms.get('mm_pct'), 1, '% m/m', True)} e varejo "
            f"{fmt(pmc.get('mm_pct'), 1, '% m/m', True)} mostram que a leitura agregada precisa considerar a dispersão setorial."
        )
        month_ref = max(
            (_parse_reference_date(ref) for ref in [ibc.get("referencia"), pim.get("referencia"), pms.get("referencia"), pmc.get("referencia")]),
            default=None,
            key=lambda x: x or pd.Timestamp.min,
        )
        stories.append(
            story(
                "RITMO CORRENTE",
                month_ref.strftime("%m/%Y") if month_ref is not None else "",
                month_title,
                month_value,
                month_body,
                month_tone,
            )
        )

    if available("pnad") or available("caged"):
        desemprego = pnad.get("nivel") if available("pnad") else None
        saldo_mes = caged.get("saldo_mes") if available("caged") else None
        labor_positive = (desemprego is not None and desemprego <= 6.5) and (saldo_mes is None or saldo_mes > 0)
        labor_title = "Emprego ainda sustenta a demanda" if labor_positive else "Trabalho começa a moderar"
        labor_tone = "positive" if labor_positive else "warning"
        labor_body = (
            f"O saldo formal acumula {fmt_mil(caged.get('nivel_12m'), signed=True)} em 12 meses. "
            "Emprego e renda ajudam o consumo, mas um fluxo menor antecipa desaceleração."
        )
        labor_ref = max(
            (_parse_reference_date(ref) for ref in [pnad.get("referencia"), caged.get("referencia")]),
            default=None,
            key=lambda x: x or pd.Timestamp.min,
        )
        stories.append(
            story(
                "MERCADO DE TRABALHO",
                labor_ref.strftime("%m/%Y") if labor_ref is not None else "",
                labor_title,
                f"Desemprego {fmt(desemprego, 1, '%')} · Caged {fmt_mil(saldo_mes)}",
                labor_body,
                labor_tone,
            )
        )

    if stories:
        st.markdown('<div class="market-story-grid">' + "".join(stories[:3]) + "</div>", unsafe_allow_html=True)

    current_count = sum(state == "atualizado" for state in states.values())
    attention_count = sum(state == "atencao" for state in states.values())
    coverage = [f'<span class="ok">{current_count} blocos dentro da cadência oficial</span>']
    if attention_count:
        coverage.append(f'<span class="attention">{attention_count} aguardando a próxima divulgação</span>')
    if hidden:
        coverage.append(f'<span>{len(hidden)} fonte(s) retirada(s) por defasagem</span>')
    else:
        coverage.append('<span>Nenhuma série vencida na leitura</span>')
    st.markdown('<div class="market-coverage">' + "".join(coverage) + "</div>", unsafe_allow_html=True)
    if hidden:
        st.markdown(
            '<div class="market-data-note"><strong>Fora da leitura:</strong> '
            + html.escape(", ".join(hidden))
            + ". Os dados permanecem ocultos até a fonte voltar à cadência aceitável.</div>",
            unsafe_allow_html=True,
        )

    resilient = (
        (pib.get("pib_qoq") or 0) > 0
        and (ibc.get("mm_pct") or 0) > 0
        and (pnad.get("nivel") or 99) < 7
    )
    rates_text = (
        "Crescimento e emprego resilientes reduzem o espaço para cortes rápidos de juros. Surpresas de atividade passam a ter maior impacto na curva de DI."
        if resilient
        else "Perda de tração amplia a sensibilidade da curva de juros a sinais de desinflação e às próximas decisões do Banco Central."
    )
    equities_text = (
        f"Serviços em {fmt(pms.get('d12_pct'), 1, '% em 12m', True)} e varejo em "
        f"{fmt(pmc.get('d12_pct'), 1, '%', True)} sugerem seleção entre setores, em vez de uma leitura única para toda a bolsa."
    )
    credit_text = (
        f"Desemprego em {fmt(pnad.get('nivel'), 1, '%')} sustenta capacidade de pagamento; "
        f"Caged de {fmt_mil(caged.get('nivel_12m'))} em 12 meses sinaliza o ritmo futuro da qualidade do crédito."
    )
    lens = [
        ("01", "Juros e renda fixa", rates_text),
        ("02", "Ações e lucros", equities_text),
        ("03", "Crédito privado", credit_text),
    ]
    st.markdown('<div class="content-heading"><h3>Como a atividade entra na alocação</h3></div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="narrative-grid">'
        + "".join(
            f'<article class="narrative-card"><span>{number}</span><div><h4>{html.escape(title)}</h4><p>{html.escape(text)}</p></div></article>'
            for number, title, text in lens
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    st.markdown('<div class="content-heading compact"><h3>Indicadores essenciais</h3></div>', unsafe_allow_html=True)
    cards: list[str] = []
    technical_rows: list[dict] = []

    def add_card(key: str, label: str, reference: str, value: str, trend: str, why: str, tone: str, source: str) -> None:
        if not available(key):
            return
        cards.append(
            f'<article class="activity-indicator-card tone-{html.escape(tone)}">'
            f'<div class="activity-indicator-top"><span>{html.escape(label)}</span><small>{html.escape(reference or "—")}</small></div>'
            f'<div class="activity-indicator-value">{html.escape(value)}</div>'
            f'<div class="activity-indicator-trend">{html.escape(trend)}</div>'
            f'<p>{html.escape(why)}</p></article>'
        )
        technical_rows.append(
            {"Indicador": label, "Referência": reference, "Último dado": value, "Tendência": trend, "Fonte": source}
        )

    add_card(
        "pib", "PIB real", pib.get("referencia", ""),
        fmt(pib.get("pib_qoq"), 1, "% t/t", True),
        f"{fmt(pib.get('pib_yoy'), 1, '% a/a', True)} · {fmt(pib.get('pib_4t'), 1, '% em 4T', True)}",
        "Âncora oficial do crescimento; altera projeções de lucros, arrecadação e política monetária.",
        "positive" if (pib.get("pib_qoq") or 0) > 0 else "negative", "IBGE — Contas Nacionais Trimestrais",
    )
    add_card(
        "ibc", "IBC-Br", ibc.get("referencia", ""),
        fmt(ibc.get("mm_pct"), 2, "% m/m", True),
        f"{fmt(ibc.get('d3_pct'), 2, '% em 3m', True)} · {fmt(ibc.get('d12_pct'), 2, '% a/a', True)}",
        "Proxy mensal do Banco Central para acompanhar a direção da atividade entre os PIBs trimestrais.",
        "positive" if (ibc.get("mm_pct") or 0) > 0 else "negative", "Banco Central — SGS",
    )
    for key, label, summary, why, source in [
        ("pim", "Produção industrial", pim, "Indica o ciclo de manufatura, estoques, bens de capital e demanda externa.", "IBGE — PIM-PF"),
        ("pms", "Volume de serviços", pms, "Captura o maior setor da economia e a parcela mais persistente da demanda doméstica.", "IBGE — PMS"),
        ("pmc", "Vendas no varejo", pmc, "Mostra a força do consumo das famílias e sua sensibilidade a renda, crédito e juros.", "IBGE — PMC"),
    ]:
        add_card(
            key, label, summary.get("referencia", ""),
            fmt(summary.get("mm_pct"), 1, "% m/m", True),
            f"{fmt(summary.get('d3_pct'), 1, '% em 3m', True)} · {fmt(summary.get('d12_pct'), 1, '% em 12m', True)}",
            why,
            "positive" if (summary.get("d3_pct") or 0) > 0 else "negative", source,
        )
    add_card(
        "pnad", "Taxa de desemprego", pnad.get("referencia", ""),
        fmt(pnad.get("nivel"), 1, "%"),
        f"{fmt(pnad.get('d3_pp'), 1, ' p.p. em 3m', True)} · {fmt(pnad.get('d12_pp'), 1, ' p.p. em 12m', True)}",
        "Mede o grau de folga no trabalho; afeta renda, consumo, salários, inflação de serviços e inadimplência.",
        "positive" if (pnad.get("nivel") or 99) < 7 else "warning", "IBGE — PNAD Contínua",
    )
    add_card(
        "caged", "Emprego formal", caged.get("referencia", ""),
        fmt_mil(caged.get("saldo_mes")),
        f"{fmt_mil(caged.get('nivel_12m'))} em 12m",
        "Fluxo de vagas com carteira; antecipa renda disponível e a qualidade do crédito das famílias.",
        "positive" if (caged.get("saldo_mes") or 0) > 0 else "negative", "Novo Caged — Ipeadata",
    )
    add_card(
        "nuci", "Capacidade industrial", nuci.get("referencia", ""),
        fmt(nuci.get("nivel"), 1, "%"),
        f"{fmt(nuci.get('d3_pp'), 1, ' p.p. em 3m', True)} · {fmt(nuci.get('d12_pp'), 1, ' p.p. em 12m', True)}",
        "Mostra a folga das fábricas; níveis elevados podem pressionar investimento, custos e preços industriais.",
        "warning" if (nuci.get("nivel") or 0) >= 82 else "positive", "FGV IBRE — Sondagem da Indústria",
    )
    if available("fgv"):
        add_card(
            "fgv", "Confiança", ice.get("referencia", ""),
            f"ICE {fmt(ice.get('nivel'), 1)}",
            f"ICC {fmt(icc.get('nivel'), 1)} · ICI {fmt(ici.get('nivel'), 1)}",
            "Sondagens mudam antes da produção e do consumo; ajudam a identificar viradas do ciclo.",
            "positive" if (ice.get("d3_pts") or 0) > 0 else "warning", "FGV IBRE — Sondagens",
        )

    if cards:
        st.markdown('<div class="activity-indicator-grid">' + "".join(cards) + "</div>", unsafe_allow_html=True)

    pib_hist = _carregar_pib_trimestral_csv()
    sector_parts: list[pd.DataFrame] = []
    for key, label, path in [("pim", "Indústria", PIM_CSV), ("pms", "Serviços", PMS_CSV), ("pmc", "Varejo", PMC_CSV)]:
        if not available(key):
            continue
        df = _carregar_csv_ibge_atividade(path)
        if df.empty:
            continue
        part = df[["data", "var_mom"]].dropna().copy().sort_values("data")
        part["momentum_3m"] = (
            (1.0 + part["var_mom"] / 100.0).rolling(3).apply(np.prod, raw=True) - 1.0
        ) * 100.0
        part["Série"] = label
        sector_parts.append(part[["data", "momentum_3m", "Série"]])

    if (not pib_hist.empty and available("pib")) or sector_parts:
        st.markdown("#### Tendências que importam")
        col_gdp, col_sector = st.columns(2, gap="large")
        with col_gdp:
            if not pib_hist.empty and available("pib"):
                chart_data = pib_hist.dropna(subset=["pib_qoq"]).tail(16)
                chart = (
                    alt.Chart(chart_data)
                    .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
                    .encode(
                        x=alt.X("data:T", title=None, axis=alt.Axis(format="%Y", grid=False, tickCount=6)),
                        y=alt.Y("pib_qoq:Q", title="% t/t, com ajuste sazonal", axis=alt.Axis(tickCount=5)),
                        color=alt.condition("datum.pib_qoq >= 0", alt.value("#66e3d4"), alt.value("#ff718b")),
                        tooltip=[
                            alt.Tooltip("data:T", title="Trimestre", format="%m/%Y"),
                            alt.Tooltip("pib_qoq:Q", title="PIB t/t", format="+.1f"),
                            alt.Tooltip("pib_yoy:Q", title="PIB a/a", format="+.1f"),
                        ],
                    )
                    .properties(title="PIB real — variação trimestral", height=270, background="transparent")
                )
                st.altair_chart(_configurar_grafico_ion(chart), width="stretch", theme=None)
        with col_sector:
            if sector_parts:
                momentum = pd.concat(sector_parts, ignore_index=True)
                data_max = momentum["data"].max()
                momentum = momentum[momentum["data"] >= data_max - pd.DateOffset(years=3)]
                domain = ["Indústria", "Serviços", "Varejo"]
                chart = (
                    alt.Chart(momentum)
                    .mark_line(strokeWidth=2.4, interpolate="monotone")
                    .encode(
                        x=alt.X("data:T", title=None, axis=alt.Axis(format="%Y", grid=False, tickCount=6)),
                        y=alt.Y("momentum_3m:Q", title="% acumulado em 3 meses", scale=alt.Scale(zero=False)),
                        color=alt.Color(
                            "Série:N", title=None, sort=domain,
                            scale=alt.Scale(domain=domain, range=["#7c9cff", "#66e3d4", "#f6c76b"]),
                            legend=alt.Legend(orient="top", direction="horizontal"),
                        ),
                        tooltip=[
                            alt.Tooltip("data:T", title="Referência", format="%m/%Y"),
                            alt.Tooltip("Série:N", title="Série"),
                            alt.Tooltip("momentum_3m:Q", title="3 meses", format="+.2f"),
                        ],
                    )
                    .properties(title="Momentum dos setores", height=270, background="transparent")
                )
                st.altair_chart(_configurar_grafico_ion(chart), width="stretch", theme=None)

    if technical_rows:
        with st.expander("Abrir painel técnico e fontes", expanded=False):
            st.dataframe(pd.DataFrame(technical_rows), width="stretch", hide_index=True)
            st.caption(
                "PIB, PIM, PMS, PMC e PNAD: IBGE. IBC-Br: Banco Central. "
                "Confiança e capacidade: FGV IBRE. Emprego formal: Novo Caged via Ipeadata."
            )


def _render_bloco_credito_condicoes_legacy():
    """Painel offline de crédito e condições financeiras do BCB."""

    _inject_ion_css_curto_prazo()
    st.markdown("### Crédito e condições financeiras")
    st.caption(
        "Estoque, custo e qualidade do crédito no Sistema Financeiro Nacional. "
        "Dados mensais oficiais do Banco Central, lidos do cache local."
    )

    series = carregar_series_credito()
    if not any(df is not None and not df.empty for df in series.values()):
        st.info(
            "Os dados de crédito ainda não foram baixados. Rode o atualizador do projeto "
            "uma vez para preencher esta seção."
        )
        return

    resumos = {chave: resumir_serie_credito(df) for chave, df in series.items()}

    def _badge(resumo: dict) -> str:
        data_ref = resumo.get("data")
        return data_ref.strftime("%m/%Y") if data_ref is not None else "SEM DADO"

    def _subtexto(resumo: dict, *, percentual: bool = False) -> str:
        chave = "var_mensal_pct" if percentual else "var_mensal_pp"
        variacao = resumo.get(chave)
        if variacao is None:
            return "Variação mensal indisponível"
        unidade = "%" if percentual else " p.p."
        return f"No mês: {_format_delta_br(variacao, 2)}{unidade}"

    saldo = resumos["saldo_total"]
    credito_pib = resumos["credito_pib"]
    juros = resumos["juros_total"]
    spread = resumos["spread_total"]
    inad_total = resumos["inadimplencia_total"]
    inad_pf = resumos["inadimplencia_pf"]

    cards = [
        {
            "label": "Crédito total",
            "value": saldo["valor"] / 1_000_000 if saldo["valor"] is not None else None,
            "delta": saldo["var_12m_pct"],
            "fmt_value": "{:.2f}",
            "value_prefix": "R$ ",
            "value_suffix": " tri",
            "delta_is_pct": True,
            "badge": _badge(saldo),
            "icon_html": ICON_DOLLAR,
            "subtext": _subtexto(saldo, percentual=True),
            "info_text": "Saldo total da carteira de crédito do SFN. Variação principal em 12 meses.",
        },
        {
            "label": "Crédito / PIB",
            "value": credito_pib["valor"],
            "delta": credito_pib["var_12m_pp"],
            "fmt_value": "{:.1f}",
            "value_is_pct": True,
            "delta_is_pp": True,
            "badge": _badge(credito_pib),
            "icon_html": ICON_CHART,
            "subtext": _subtexto(credito_pib),
            "info_text": "Saldo de crédito do SFN em relação ao PIB acumulado em 12 meses. Variação principal em 12 meses.",
        },
        {
            "label": "Juros médios",
            "value": juros["valor"],
            "delta": juros["var_12m_pp"],
            "fmt_value": "{:.1f}",
            "value_suffix": "% a.a.",
            "delta_is_pp": True,
            "invert_delta_colors": True,
            "badge": _badge(juros),
            "icon_html": ICON_PERCENT,
            "subtext": _subtexto(juros),
            "info_text": "Taxa média anual das novas operações de crédito, com recursos livres e direcionados. Variação principal em 12 meses.",
        },
        {
            "label": "Spread médio",
            "value": spread["valor"],
            "delta": spread["var_12m_pp"],
            "fmt_value": "{:.1f}",
            "value_suffix": " p.p.",
            "delta_is_pp": True,
            "invert_delta_colors": True,
            "badge": _badge(spread),
            "icon_html": ICON_CHART,
            "subtext": _subtexto(spread),
            "info_text": "Diferença entre a taxa média de crédito e o custo de referência de captação. Variação principal em 12 meses.",
        },
        {
            "label": "Inadimplência total",
            "value": inad_total["valor"],
            "delta": inad_total["var_12m_pp"],
            "fmt_value": "{:.1f}",
            "value_is_pct": True,
            "delta_is_pp": True,
            "invert_delta_colors": True,
            "badge": _badge(inad_total),
            "icon_html": ICON_PERCENT,
            "subtext": _subtexto(inad_total),
            "info_text": "Percentual da carteira com pelo menos uma parcela em atraso superior a 90 dias. Variação principal em 12 meses.",
        },
        {
            "label": "Inadimplência PF",
            "value": inad_pf["valor"],
            "delta": inad_pf["var_12m_pp"],
            "fmt_value": "{:.1f}",
            "value_is_pct": True,
            "delta_is_pp": True,
            "invert_delta_colors": True,
            "badge": _badge(inad_pf),
            "icon_html": ICON_PERCENT,
            "subtext": _subtexto(inad_pf),
            "info_text": "Inadimplência da carteira total de pessoas físicas, considerando atrasos superiores a 90 dias. Variação principal em 12 meses.",
        },
    ]

    for inicio in (0, 3):
        colunas = st.columns(3, gap="medium")
        for coluna, card in zip(colunas, cards[inicio : inicio + 3]):
            with coluna:
                metric_card(**card)

    st.caption(
        "Seta e número dos cards: mudança em 12 meses. Em juros, spread e "
        "inadimplência, uma alta aparece em coral por representar aperto das condições."
    )

    # Faz os gráficos seguirem a mesma linguagem visual dos cards do painel.
    st.markdown(
        """
        <style>
        div[data-testid="stVegaLiteChart"] {
            background: linear-gradient(135deg, #071D26, #0F2A36);
            border: 1px solid rgba(148, 163, 184, 0.30);
            border-radius: 16px;
            box-shadow: 0 18px 35px rgba(0, 0, 0, 0.30);
            padding: 12px 14px 6px 14px;
            box-sizing: border-box;
            overflow: hidden;
        }
        div[data-testid="stVegaLiteChart"]:hover {
            border-color: rgba(196, 221, 40, 0.50);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    def _grafico(chaves: list, titulo: str, eixo_y: str, cores: list):
        partes = []
        nomes = {
            "juros_total": "Juros médios",
            "spread_total": "Spread médio",
            "inadimplencia_total": "Total",
            "inadimplencia_pf": "Pessoas físicas",
        }
        for chave in chaves:
            df = series.get(chave)
            if df is None or df.empty:
                continue
            parte = df[["data", "valor"]].copy()
            parte["Indicador"] = nomes[chave]
            partes.append(parte)
        if not partes:
            st.info(f"Sem histórico para {titulo.lower()}.")
            return

        historico = pd.concat(partes, ignore_index=True)
        data_max = historico["data"].max()
        historico = historico[historico["data"] >= data_max - pd.DateOffset(years=5)]
        dominio = [nomes[chave] for chave in chaves if chave in nomes]
        chart = (
            alt.Chart(historico)
            .mark_line(point=False, strokeWidth=2.6, interpolate="monotone")
            .encode(
                x=alt.X(
                    "data:T",
                    title=None,
                    axis=alt.Axis(format="%Y", grid=False, tickCount=6),
                ),
                y=alt.Y(
                    "valor:Q",
                    title=eixo_y,
                    scale=alt.Scale(zero=False, nice=True),
                    axis=alt.Axis(tickCount=5),
                ),
                color=alt.Color(
                    "Indicador:N",
                    title=None,
                    sort=dominio,
                    scale=alt.Scale(domain=dominio, range=cores),
                    legend=alt.Legend(
                        orient="top",
                        direction="horizontal",
                        columns=2,
                        symbolType="stroke",
                        symbolStrokeWidth=4,
                        labelLimit=150,
                        offset=8,
                    ),
                ),
                tooltip=[
                    alt.Tooltip("data:T", title="Referência", format="%m/%Y"),
                    alt.Tooltip("Indicador:N", title="Indicador"),
                    alt.Tooltip("valor:Q", title="Valor", format=".2f"),
                ],
            )
            .properties(title=titulo, height=270, background="transparent")
            .configure_view(stroke=None, fill="transparent")
            .configure_title(
                anchor="start",
                color="#F9FAFB",
                font="Segoe UI",
                fontSize=16,
                fontWeight=600,
                offset=14,
            )
            .configure_axis(
                domainColor="#334155",
                gridColor="rgba(148, 163, 184, 0.15)",
                labelColor="#9CA3AF",
                labelFont="Segoe UI",
                labelFontSize=11,
                tickColor="#334155",
                titleColor="#D0D8D0",
                titleFont="Segoe UI",
                titleFontSize=11,
                titleFontWeight=400,
                titlePadding=10,
            )
            .configure_legend(
                labelColor="#D0D8D0",
                labelFont="Segoe UI",
                labelFontSize=11,
                padding=0,
            )
        )
        st.altair_chart(chart, width="stretch", theme=None)

    st.markdown("#### Evolução nos últimos cinco anos")
    col1, col2 = st.columns(2, gap="large")
    with col1:
        _grafico(
            ["juros_total", "spread_total"],
            "Custo e spread do crédito",
            "% a.a. / p.p.",
            ["#C4DD28", "#D0D8D0"],
        )
    with col2:
        _grafico(
            ["inadimplencia_total", "inadimplencia_pf"],
            "Inadimplência",
            "% da carteira",
            ["#D0D8D0", "#FF7A8A"],
        )

    st.caption(
        "Fonte: Banco Central do Brasil — Sistema Gerenciador de Séries Temporais (SGS)."
    )


def render_bloco_credito_condicoes():
    """Leitura executiva da expansão, do preço e da qualidade do crédito."""

    _injetar_estilo_graficos_globais()
    st.markdown("### Diagnóstico do crédito brasileiro")
    st.caption(
        "Estoque, fluxo novo, custo e risco organizados para distinguir crescimento saudável "
        "de expansão acompanhada por maior pressão financeira. Só entram séries dentro da "
        "cadência normal de publicação do Banco Central."
    )

    series = carregar_series_credito()
    if not any(df is not None and not df.empty for df in series.values()):
        st.info(
            "A base oficial de crédito ainda não está disponível no cache local. "
            "Execute o atualizador do projeto para preencher esta seção."
        )
        return

    resumos = {chave: resumir_serie_credito(df) for chave, df in series.items()}
    labels = {
        "saldo_total": "Crédito total",
        "credito_pib": "Crédito / PIB",
        "saldo_pf": "Saldo das famílias",
        "saldo_pj": "Saldo das empresas",
        "concessoes_pf": "Concessões às famílias",
        "concessoes_pj": "Concessões às empresas",
        "juros_total": "Juros médios",
        "juros_pf": "Juros às famílias",
        "juros_pj": "Juros às empresas",
        "spread_total": "Spread médio",
        "inadimplencia_total": "Inadimplência total",
        "inadimplencia_pf": "Inadimplência das famílias",
        "inadimplencia_pj": "Inadimplência das empresas",
        "comprometimento_renda": "Comprometimento de renda",
    }
    states: dict[str, str] = {}
    hidden: list[str] = []
    for chave, resumo in resumos.items():
        cadence = "mensal_lenta" if chave == "comprometimento_renda" else "mensal"
        state, _ = _freshness_state(resumo.get("data"), cadence)
        states[chave] = state
        if state in {"defasado", "indisponivel"}:
            hidden.append(labels.get(chave, chave))

    def available(chave: str) -> bool:
        return states.get(chave) not in {"defasado", "indisponivel"}

    def fmt(value, digits=1, suffix="", signed=False, empty="—") -> str:
        try:
            number = float(value)
            if pd.isna(number):
                return empty
        except Exception:
            return empty
        if abs(number) < 0.5 * (10 ** (-digits)):
            raw = f"{0:.{digits}f}"
        else:
            raw = f"{number:+.{digits}f}" if signed else f"{number:.{digits}f}"
        return raw.replace(".", ",") + suffix

    def ref(chave: str) -> str:
        value = resumos.get(chave, {}).get("data")
        return value.strftime("%m/%Y") if value is not None else "—"

    def valor(chave: str, campo: str = "valor"):
        return resumos.get(chave, {}).get(campo)

    def story(kicker: str, reference: str, title: str, value_text: str, body: str, tone: str) -> str:
        return (
            f'<article class="market-story-card tone-{html.escape(tone)}">'
            f'<div class="market-story-top"><span>{html.escape(kicker)}</span>'
            f'<small>{html.escape(reference)}</small></div>'
            f'<h4>{html.escape(title)}</h4>'
            f'<div class="market-story-value">{html.escape(value_text)}</div>'
            f'<p>{html.escape(body)}</p></article>'
        )

    stories: list[str] = []
    pf_growth = valor("saldo_pf", "var_12m_pct") if available("saldo_pf") else None
    pj_growth = valor("saldo_pj", "var_12m_pct") if available("saldo_pj") else None
    if pf_growth is not None or pj_growth is not None:
        driver = "famílias" if (pf_growth or -999) >= (pj_growth or -999) else "empresas"
        expansion_title = f"Expansão puxada por {driver}"
        expansion_tone = "positive" if min(v for v in [pf_growth, pj_growth] if v is not None) > 0 else "warning"
        stories.append(
            story(
                "EXPANSÃO",
                max(ref("saldo_pf"), ref("saldo_pj")),
                expansion_title,
                f"PF {fmt(pf_growth, 1, '% a/a', True)} · PJ {fmt(pj_growth, 1, '% a/a', True)}",
                f"O estoque total cresce {fmt(valor('saldo_total', 'var_12m_pct'), 1, '% em 12 meses', True)}. "
                "A composição mostra onde o financiamento sustenta demanda e onde o risco pode estar se acumulando.",
                expansion_tone,
            )
        )

    total_rate = valor("juros_total") if available("juros_total") else None
    rate_change = valor("juros_total", "var_12m_pp") if available("juros_total") else None
    if total_rate is not None:
        cost_tone = "negative" if (rate_change or 0) > 0.5 else "warning" if (rate_change or 0) >= 0 else "positive"
        cost_title = "Custo ainda restringe a demanda" if (rate_change or 0) > 0 else "Custo começa a aliviar"
        stories.append(
            story(
                "PREÇO DO CRÉDITO",
                ref("juros_total"),
                cost_title,
                f"{fmt(total_rate, 1, '% a.a.')} · {fmt(rate_change, 1, ' p.p. em 12m', True)}",
                f"Famílias pagam em média {fmt(valor('juros_pf'), 1, '% a.a.')} e empresas, "
                f"{fmt(valor('juros_pj'), 1, '% a.a.')}; o spread está em {fmt(valor('spread_total'), 1, ' p.p.')}",
                cost_tone,
            )
        )

    npl = valor("inadimplencia_total") if available("inadimplencia_total") else None
    npl_change = valor("inadimplencia_total", "var_12m_pp") if available("inadimplencia_total") else None
    burden = valor("comprometimento_renda") if available("comprometimento_renda") else None
    if npl is not None or burden is not None:
        risk_worse = (npl_change or 0) > 0.2 or (valor("comprometimento_renda", "var_12m_pp") or 0) > 0.5
        stories.append(
            story(
                "QUALIDADE",
                ref("inadimplencia_total") if npl is not None else ref("comprometimento_renda"),
                "Risco de crédito piora" if risk_worse else "Qualidade permanece controlada",
                f"Inadimplência {fmt(npl, 1, '%')} · renda {fmt(burden, 1, '%')}",
                f"Atrasos acima de 90 dias chegam a {fmt(valor('inadimplencia_pf'), 1, '%')} nas famílias e "
                f"{fmt(valor('inadimplencia_pj'), 1, '%')} nas empresas. Crescimento do saldo, sozinho, não indica melhora.",
                "negative" if risk_worse else "positive",
            )
        )

    if stories:
        st.markdown('<div class="market-story-grid">' + "".join(stories[:3]) + "</div>", unsafe_allow_html=True)

    current_count = sum(state == "atualizado" for state in states.values())
    attention_count = sum(state == "atencao" for state in states.values())
    coverage = [f'<span class="ok">{current_count} séries dentro da cadência oficial</span>']
    if attention_count:
        coverage.append(f'<span class="attention">{attention_count} aguardando a próxima divulgação</span>')
    coverage.append(
        f'<span>{len(hidden)} série(s) retirada(s) por defasagem</span>'
        if hidden
        else '<span>Nenhuma série vencida na leitura</span>'
    )
    st.markdown('<div class="market-coverage">' + "".join(coverage) + "</div>", unsafe_allow_html=True)
    if hidden:
        st.markdown(
            '<div class="market-data-note"><strong>Fora da leitura:</strong> '
            + html.escape(", ".join(hidden))
            + ". Os dados voltam automaticamente quando a fonte oficial recuperar a cadência.</div>",
            unsafe_allow_html=True,
        )

    allocation_lens = [
        (
            "01",
            "Bancos e financeiras",
            f"Saldo cresce {fmt(valor('saldo_total', 'var_12m_pct'), 1, '% em 12m', True)} e o spread está em "
            f"{fmt(valor('spread_total'), 1, ' p.p.')} — a inadimplência de {fmt(npl, 1, '%')} define quanto da margem pode virar provisão.",
        ),
        (
            "02",
            "Crédito privado",
            f"Concessões às empresas avançam {fmt(valor('concessoes_pj', 'var_12m_pct'), 1, '% a/a', True)}, "
            f"enquanto a inadimplência PJ está em {fmt(valor('inadimplencia_pj'), 1, '%')}. A combinação ajuda a calibrar prêmio e qualidade dos emissores.",
        ),
        (
            "03",
            "Consumo e setores domésticos",
            f"Juros às famílias de {fmt(valor('juros_pf'), 1, '% a.a.')} e comprometimento de renda de "
            f"{fmt(burden, 1, '%')} limitam renda disponível; concessões PF mostram se o impulso novo compensa esse aperto.",
        ),
    ]
    st.markdown('<div class="content-heading"><h3>Como o crédito entra na alocação</h3></div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="narrative-grid">'
        + "".join(
            f'<article class="narrative-card"><span>{number}</span><div><h4>{html.escape(title)}</h4><p>{html.escape(text)}</p></div></article>'
            for number, title, text in allocation_lens
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    st.markdown('<div class="content-heading compact"><h3>Indicadores essenciais</h3></div>', unsafe_allow_html=True)
    cards: list[str] = []
    technical_rows: list[dict] = []

    def add_card(chave: str, value_text: str, trend: str, why: str, tone: str) -> None:
        if not available(chave):
            return
        label = labels[chave]
        cards.append(
            f'<article class="activity-indicator-card tone-{html.escape(tone)}">'
            f'<div class="activity-indicator-top"><span>{html.escape(label)}</span><small>{html.escape(ref(chave))}</small></div>'
            f'<div class="activity-indicator-value">{html.escape(value_text)}</div>'
            f'<div class="activity-indicator-trend">{html.escape(trend)}</div>'
            f'<p>{html.escape(why)}</p></article>'
        )
        technical_rows.append(
            {
                "Indicador": label,
                "Referência": ref(chave),
                "Último dado": value_text,
                "Tendência": trend,
                "Fonte": "Banco Central — SGS",
            }
        )

    add_card(
        "saldo_total", f"R$ {fmt((valor('saldo_total') or 0) / 1_000_000, 2)} tri",
        f"{fmt(valor('saldo_total', 'var_12m_pct'), 1, '% em 12m', True)} · {fmt(valor('saldo_total', 'var_mensal_pct'), 1, '% no mês', True)}",
        "Tamanho total do financiamento a famílias e empresas; precisa ser lido junto com preço e qualidade.",
        "positive" if (valor("saldo_total", "var_12m_pct") or 0) > 0 else "negative",
    )
    add_card(
        "credito_pib", fmt(valor("credito_pib"), 1, "% do PIB"),
        f"{fmt(valor('credito_pib', 'var_12m_pp'), 1, ' p.p. em 12m', True)}",
        "Compara o estoque de crédito ao tamanho da economia e mostra sua profundidade financeira.",
        "warning" if (valor("credito_pib", "var_12m_pp") or 0) > 0 else "positive",
    )
    for chave, audience in [("saldo_pf", "famílias"), ("saldo_pj", "empresas")]:
        add_card(
            chave, f"R$ {fmt((valor(chave) or 0) / 1_000_000, 2)} tri",
            f"{fmt(valor(chave, 'var_12m_pct'), 1, '% em 12m', True)} · {fmt(valor(chave, 'var_mensal_pct'), 1, '% no mês', True)}",
            f"Identifica quanto do crescimento do crédito está concentrado em {audience}.",
            "positive" if (valor(chave, "var_12m_pct") or 0) > 0 else "negative",
        )
    for chave, audience in [("concessoes_pf", "famílias"), ("concessoes_pj", "empresas")]:
        add_card(
            chave, f"R$ {fmt((valor(chave) or 0) / 1_000, 0)} bi/mês",
            f"{fmt(valor(chave, 'var_12m_pct'), 1, '% ante o mesmo mês', True)}",
            f"Fluxo novo para {audience}; antecipa mudanças do estoque e da demanda por financiamento.",
            "positive" if (valor(chave, "var_12m_pct") or 0) > 0 else "warning",
        )
    for chave, audience in [("juros_pf", "famílias"), ("juros_pj", "empresas")]:
        add_card(
            chave, fmt(valor(chave), 1, "% a.a."),
            f"{fmt(valor(chave, 'var_12m_pp'), 1, ' p.p. em 12m', True)}",
            f"Preço médio do financiamento para {audience}; afeta consumo, investimento e capacidade de pagamento.",
            "negative" if (valor(chave, "var_12m_pp") or 0) > 0 else "positive",
        )
    add_card(
        "spread_total", fmt(valor("spread_total"), 1, " p.p."),
        f"{fmt(valor('spread_total', 'var_12m_pp'), 1, ' p.p. em 12m', True)}",
        "Diferença entre a taxa ao tomador e o custo de referência; afeta margem bancária e acesso ao crédito.",
        "negative" if (valor("spread_total", "var_12m_pp") or 0) > 0 else "positive",
    )
    for chave, audience in [("inadimplencia_pf", "famílias"), ("inadimplencia_pj", "empresas")]:
        add_card(
            chave, fmt(valor(chave), 1, "%"),
            f"{fmt(valor(chave, 'var_12m_pp'), 1, ' p.p. em 12m', True)}",
            f"Parcela da carteira de {audience} com atraso acima de 90 dias; sinaliza provisões e oferta futura.",
            "negative" if (valor(chave, "var_12m_pp") or 0) > 0 else "positive",
        )
    add_card(
        "comprometimento_renda", fmt(burden, 1, "% da renda"),
        f"{fmt(valor('comprometimento_renda', 'var_12m_pp'), 1, ' p.p. em 12m', True)} · {fmt(valor('comprometimento_renda', 'var_mensal_pp'), 1, ' p.p. no mês', True)}",
        "Fatia da renda destinada ao serviço das dívidas; a fonte tem defasagem natural de cerca de dois meses.",
        "negative" if (valor("comprometimento_renda", "var_12m_pp") or 0) > 0 else "positive",
    )
    if cards:
        st.markdown('<div class="activity-indicator-grid">' + "".join(cards) + "</div>", unsafe_allow_html=True)

    def build_history(chaves: list[str], names: list[str], transformation: str) -> pd.DataFrame:
        parts: list[pd.DataFrame] = []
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
        latest = history["data"].max()
        return history[history["data"] >= latest - pd.DateOffset(years=5)]

    def render_line(history: pd.DataFrame, title: str, y_title: str, domain: list[str], colors: list[str]) -> None:
        if history.empty:
            return
        chart = (
            alt.Chart(history)
            .mark_line(strokeWidth=2.5, interpolate="monotone")
            .encode(
                x=alt.X("data:T", title=None, axis=alt.Axis(format="%Y", grid=False, tickCount=6)),
                y=alt.Y("plot_value:Q", title=y_title, scale=alt.Scale(zero=False), axis=alt.Axis(tickCount=5)),
                color=alt.Color(
                    "Série:N", title=None, sort=domain,
                    scale=alt.Scale(domain=domain, range=colors),
                    legend=alt.Legend(orient="top", direction="horizontal"),
                ),
                tooltip=[
                    alt.Tooltip("data:T", title="Referência", format="%m/%Y"),
                    alt.Tooltip("Série:N", title="Série"),
                    alt.Tooltip("plot_value:Q", title="Valor", format="+.2f"),
                ],
            )
            .properties(title=title, height=270, background="transparent")
        )
        st.altair_chart(_configurar_grafico_ion(chart), width="stretch", theme=None)

    stock_history = build_history(["saldo_pf", "saldo_pj"], ["Famílias", "Empresas"], "yoy")
    flow_history = build_history(["concessoes_pf", "concessoes_pj"], ["Famílias", "Empresas"], "flow_yoy")
    rate_history = build_history(["juros_pf", "juros_pj"], ["Famílias", "Empresas"], "level")
    npl_history = build_history(["inadimplencia_pf", "inadimplencia_pj"], ["Famílias", "Empresas"], "level")
    if any(not df.empty for df in [stock_history, flow_history, rate_history, npl_history]):
        st.markdown("#### Tendências que importam")
        col_stock, col_flow = st.columns(2, gap="large")
        with col_stock:
            render_line(stock_history, "Crescimento do estoque", "% em 12 meses", ["Famílias", "Empresas"], ["#66e3d4", "#7c9cff"])
        with col_flow:
            render_line(flow_history, "Novas concessões — média móvel de 3 meses", "% ante o mesmo período", ["Famílias", "Empresas"], ["#66e3d4", "#7c9cff"])
        col_rate, col_npl = st.columns(2, gap="large")
        with col_rate:
            render_line(rate_history, "Custo do crédito", "% a.a.", ["Famílias", "Empresas"], ["#f6c76b", "#7c9cff"])
        with col_npl:
            render_line(npl_history, "Inadimplência acima de 90 dias", "% da carteira", ["Famílias", "Empresas"], ["#ff718b", "#7c9cff"])

    if technical_rows:
        with st.expander("Abrir painel técnico e fontes", expanded=False):
            st.dataframe(pd.DataFrame(technical_rows), width="stretch", hide_index=True)
            st.caption(
                "Fonte: Banco Central do Brasil — Sistema Gerenciador de Séries Temporais (SGS). "
                "As concessões são suavizadas por média móvel de três meses apenas nos gráficos; os cards mostram o dado oficial do mês."
            )


def _render_bloco_expectativas_focus_legacy(
    df_focus: pd.DataFrame,
    df_focus_top5: pd.DataFrame,
):
    """Bloco de expectativas de mercado (Focus) – Brasil."""

    st.markdown("### Expectativas de mercado – Brasil (Focus)")

    # descobre a data mais recente nas bases do Focus (Mediana e Top5)
    try:
        df_raw_focus = _carregar_focus_raw()
        data_mediana = (
            df_raw_focus["Data"].max()
            if not df_raw_focus.empty
            else None
        )
    except Exception:
        data_mediana = None

    try:
        df_raw_top5 = _carregar_focus_top5_raw()
        data_top5 = (
            df_raw_top5["Data"].max()
            if not df_raw_top5.empty
            else None
        )
    except Exception:
        data_top5 = None

    # funçãozinha auxiliar p/ formatar a data em texto
    def _fmt_data(d):
        if d is None or pd.isna(d):
            return "sem data disponível"
        try:
            return pd.to_datetime(d).strftime("%d/%m/%Y")
        except Exception:
            return str(d)

    def _dias_defasagem(d) -> Optional[int]:
        if d is None or pd.isna(d):
            return None
        try:
            dd = pd.to_datetime(d)
            if pd.isna(dd):
                return None
            today = pd.Timestamp.now().normalize()
            return int((today - dd.normalize()).days)
        except Exception:
            return None

    data_mediana_txt = _fmt_data(data_mediana)
    data_top5_txt = _fmt_data(data_top5)
    def_med = _dias_defasagem(data_mediana)
    def_top5 = _dias_defasagem(data_top5)

    # ---------- Focus – expectativas mensais p/ próximo mês ----------
    df_focus_mensal_prox, mes_prox_txt, data_mensal_txt = (
        montar_tabela_focus_mensal_proximo_mes()
    )

    mediana_tab, top5_tab, mensal_tab = st.tabs(["Consenso", "Top 5", "Próximo mês"])
    with mediana_tab:
        st.markdown("**Focus – Mediana do mercado**")
        st.caption(
            "Consenso de todas as instituições participantes. "
            f"Dados de {data_mediana_txt}" + (f" · defasagem de {def_med} dias." if def_med is not None else ".")
        )
        st.dataframe(df_focus.set_index("Indicador"), width="stretch")

    with top5_tab:
        st.markdown("**Focus – Instituições mais assertivas**")
        st.caption(
            "Mediana das cinco instituições com melhor desempenho histórico. "
            f"Dados de {data_top5_txt}" + (f" · defasagem de {def_top5} dias." if def_top5 is not None else ".")
        )
        st.dataframe(df_focus_top5.set_index("Indicador"), width="stretch")

    with mensal_tab:
        st.markdown("**Expectativas para o próximo mês**")
        st.caption(
            f"Mês de referência: {mes_prox_txt} · boletim de {data_mensal_txt}."
        )
        if df_focus_mensal_prox.empty:
            st.info("Ainda não há expectativas mensais disponíveis para o próximo mês.")
        else:
            st.dataframe(df_focus_mensal_prox.set_index("Indicador"), width="stretch")


def render_bloco_expectativas_focus(
    df_focus: pd.DataFrame,
    df_focus_top5: pd.DataFrame,
):
    """Leitura prospectiva do Focus para clientes e decisão de alocação."""

    _ = (df_focus, df_focus_top5)
    _injetar_estilo_graficos_globais()
    st.markdown("### O cenário que o mercado está precificando")
    st.caption(
        "Nível das projeções, direção das revisões e divergência entre consenso e Top 5. "
        "A leitura usa a base oficial do Banco Central e sai automaticamente se o boletim perder a cadência semanal."
    )

    raw = _carregar_focus_raw()
    top5_raw = _carregar_focus_top5_raw()
    if raw is None or raw.empty:
        st.info("As expectativas Focus ainda não estão disponíveis no cache local.")
        return

    focus_ref = pd.to_datetime(raw.get("Data"), errors="coerce").max()
    focus_state, focus_message = _freshness_state(focus_ref, "semanal")
    if focus_state in {"defasado", "indisponivel"}:
        st.warning(
            "O boletim Focus local está fora da cadência semanal aceitável e foi retirado da leitura executiva."
        )
        return

    top5_ref = (
        pd.to_datetime(top5_raw.get("Data"), errors="coerce").max()
        if top5_raw is not None and not top5_raw.empty
        else None
    )
    top5_state, _ = _freshness_state(top5_ref, "semanal")
    top5_available = top5_state not in {"defasado", "indisponivel"}
    current_year = pd.Timestamp.now().year
    next_year = current_year + 1

    def summary(
        indicator: str,
        year: int,
        *,
        top5: bool = False,
        detail: str | None = None,
    ) -> dict:
        source = top5_raw if top5 else raw
        if top5 and not top5_available:
            return {"valor": None, "data": None, "delta_4s": None}
        return focus_summary(source, indicator, year, detail)

    def value(indicator: str, year: int, *, top5: bool = False):
        return summary(indicator, year, top5=top5).get("valor")

    def fmt(number, digits=2, suffix="", signed=False, empty="—") -> str:
        try:
            number = float(number)
            if pd.isna(number):
                return empty
        except Exception:
            return empty
        if abs(number) < 0.5 * (10 ** (-digits)):
            raw_number = f"{0:.{digits}f}"
        else:
            raw_number = f"{number:+.{digits}f}" if signed else f"{number:.{digits}f}"
        return raw_number.replace(".", ",") + suffix

    def story(kicker: str, title: str, value_text: str, body: str, tone: str) -> str:
        return (
            f'<article class="market-story-card tone-{html.escape(tone)}">'
            f'<div class="market-story-top"><span>{html.escape(kicker)}</span>'
            f'<small>{focus_ref.strftime("%d/%m/%Y")}</small></div>'
            f'<h4>{html.escape(title)}</h4>'
            f'<div class="market-story-value">{html.escape(value_text)}</div>'
            f'<p>{html.escape(body)}</p></article>'
        )

    ipca_now = summary("IPCA", current_year)
    ipca_next = summary("IPCA", next_year)
    ipca_top5 = summary("IPCA", current_year, top5=True)
    selic_now = summary("Selic", current_year)
    selic_next = summary("Selic", next_year)
    pib_now = summary("PIB Total", current_year)
    pib_next = summary("PIB Total", next_year)
    fx_now = summary("Câmbio", current_year)
    fx_next = summary("Câmbio", next_year)

    ipca_delta = ipca_now.get("delta_4s")
    if ipca_delta is not None and ipca_delta < -0.05:
        inflation_title = (
            "Inflação recua, mas segue acima da faixa"
            if (ipca_now.get("valor") or 0) > 4.5
            else "Inflação melhora no curto prazo"
        )
    elif ipca_delta is not None and ipca_delta > 0.05:
        inflation_title = "Inflação volta a piorar"
    else:
        inflation_title = "Inflação permanece resistente"
    inflation_tone = "negative" if (ipca_now.get("valor") or 0) > 4.5 else "warning"

    selic_change = selic_now.get("delta_4s")
    rates_title = "Cortes seguem graduais" if (selic_next.get("valor") or 0) < (selic_now.get("valor") or 0) else "Juros permanecem elevados"
    growth_title = (
        "Crescimento perde força em 2027"
        if (pib_next.get("valor") or 0) < (pib_now.get("valor") or 0)
        else "Crescimento ganha tração em 2027"
    )

    stories = [
        story(
            "INFLAÇÃO",
            inflation_title,
            f"{current_year} {fmt(ipca_now.get('valor'), 2, '%')} · {next_year} {fmt(ipca_next.get('valor'), 2, '%')}",
            f"A projeção para {current_year} mudou {fmt(ipca_delta, 2, ' p.p. em 4 semanas', True)}. "
            + (
                f"O Top 5 está em {fmt(ipca_top5.get('valor'), 2, '%')}; a faixa de tolerância da meta termina em 4,50%."
                if ipca_top5.get("valor") is not None
                else "O Top 5 está temporariamente fora da leitura por defasagem."
            ),
            inflation_tone,
        ),
        story(
            "POLÍTICA MONETÁRIA",
            rates_title,
            f"Selic {current_year} {fmt(selic_now.get('valor'), 2, '%')} → {next_year} {fmt(selic_next.get('valor'), 2, '%')}",
            f"A taxa terminal de {current_year} foi revisada em {fmt(selic_change, 2, ' p.p. em 4 semanas', True)}; "
            f"para {current_year + 2}, o consenso indica {fmt(value('Selic', current_year + 2), 2, '%')}.",
            "warning" if (selic_now.get("valor") or 0) >= 12 else "positive",
        ),
        story(
            "ATIVIDADE E CÂMBIO",
            growth_title,
            f"PIB {fmt(pib_now.get('valor'), 2, '%')} → {fmt(pib_next.get('valor'), 2, '%')}",
            f"O câmbio esperado passa de R$ {fmt(fx_now.get('valor'), 2)} em {current_year} para "
            f"R$ {fmt(fx_next.get('valor'), 2)} em {next_year}; crescimento e moeda ajudam a calibrar lucros e inflação.",
            "warning" if (pib_next.get("valor") or 0) < (pib_now.get("valor") or 0) else "positive",
        ),
    ]
    st.markdown('<div class="market-story-grid">' + "".join(stories) + "</div>", unsafe_allow_html=True)

    coverage = [
        f'<span class="ok">Focus atualizado em {focus_ref.strftime("%d/%m/%Y")}</span>',
        f'<span>{html.escape(focus_message)}</span>',
    ]
    if top5_available and top5_ref is not None:
        coverage.append(f'<span class="ok">Top 5 até {top5_ref.strftime("%d/%m/%Y")}</span>')
    else:
        coverage.append('<span class="attention">Top 5 retirado por defasagem</span>')
    st.markdown('<div class="market-coverage">' + "".join(coverage) + "</div>", unsafe_allow_html=True)

    lens = [
        (
            "01",
            "Juros nominais e duração",
            f"Selic de {fmt(selic_now.get('valor'), 2, '%')} no fim de {current_year} e inflação de "
            f"{fmt(ipca_now.get('valor'), 2, '%')} mantêm a curva sensível à velocidade da desinflação.",
        ),
        (
            "02",
            "Inflação e crédito",
            f"IPCA de {fmt(ipca_next.get('valor'), 2, '%')} e Selic de {fmt(selic_next.get('valor'), 2, '%')} em {next_year} "
            "mantêm o juro real esperado como variável central; "
            f"PIB de {fmt(pib_next.get('valor'), 2, '%')} ajuda a avaliar capacidade de pagamento e spreads.",
        ),
        (
            "03",
            "Ações e câmbio",
            f"Crescimento de {fmt(pib_now.get('valor'), 2, '%')} e dólar a R$ {fmt(fx_now.get('valor'), 2)} "
            "afetam receitas, custos e a diferença entre setores domésticos e exportadores.",
        ),
    ]
    st.markdown('<div class="content-heading"><h3>Como as expectativas entram na alocação</h3></div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="narrative-grid">'
        + "".join(
            f'<article class="narrative-card"><span>{number}</span><div><h4>{html.escape(title)}</h4><p>{html.escape(text)}</p></div></article>'
            for number, title, text in lens
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    st.markdown('<div class="content-heading compact"><h3>Indicadores essenciais do consenso</h3></div>', unsafe_allow_html=True)
    cards: list[str] = []
    technical_rows: list[dict] = []
    configs = [
        ("IPCA", "Inflação esperada", "%", "Pressão projetada sobre poder de compra, juros e taxas reais.", None),
        ("Selic", "Selic no fim do ano", "% a.a.", "Sintetiza o caminho esperado para a política monetária.", None),
        ("PIB Total", "Crescimento do PIB", "%", "Base para lucros, arrecadação, emprego e qualidade do crédito.", None),
        ("Câmbio", "Câmbio no fim do ano", "", "Afeta inflação, empresas exportadoras e custo de capital externo.", None),
        ("Resultado primário", "Resultado primário", "% do PIB", "Mostra a expectativa para o esforço fiscal antes dos juros.", None),
        ("Dívida líquida do setor público", "Dívida líquida", "% do PIB", "Ajuda a medir a trajetória fiscal e o prêmio dos juros longos.", None),
        ("Conta corrente", "Conta corrente", "US$ bi", "Mostra a necessidade de financiamento externo da economia.", None),
        ("Balança comercial", "Balança comercial", "US$ bi", "Apoia a leitura de fluxo cambial, exportações e termos de troca.", "Saldo"),
    ]

    def tone_for(indicator: str, current, following) -> str:
        if indicator == "IPCA":
            return "negative" if (current or 0) > 4.5 else "warning"
        if indicator == "Selic":
            return "warning" if (current or 0) >= 12 else "positive"
        if indicator == "PIB Total":
            return "positive" if (current or 0) >= 2 else "warning"
        if indicator in {"Resultado primário", "Conta corrente"}:
            return "negative" if (current or 0) < 0 else "positive"
        if indicator == "Dívida líquida do setor público":
            return "negative" if following is not None and current is not None and following > current else "warning"
        return "warning"

    def display_value(indicator: str, number, suffix: str) -> str:
        if indicator == "Câmbio":
            return f"R$ {fmt(number, 2)}"
        if indicator in {"Conta corrente", "Balança comercial"}:
            try:
                numeric = float(number)
            except Exception:
                return "—"
            sign = "−" if numeric < 0 else ""
            return f"{sign}US$ {fmt(abs(numeric), 2)} bi"
        return fmt(number, 2, suffix)

    for indicator, label, suffix, why, detail in configs:
        current = summary(indicator, current_year, detail=detail)
        following = summary(indicator, next_year, detail=detail)
        if current.get("valor") is None:
            continue
        value_text = display_value(indicator, current.get("valor"), suffix)
        next_text = display_value(indicator, following.get("valor"), suffix)
        if indicator == "Câmbio":
            revision_suffix = " em 4 semanas"
        elif indicator in {"Conta corrente", "Balança comercial"}:
            revision_suffix = " US$ bi em 4 semanas"
        else:
            revision_suffix = " p.p. em 4 semanas"
        trend = f"{next_year}: {next_text} · revisão {fmt(current.get('delta_4s'), 2, revision_suffix, True)}"
        tone = tone_for(indicator, current.get("valor"), following.get("valor"))
        cards.append(
            f'<article class="activity-indicator-card tone-{tone}">'
            f'<div class="activity-indicator-top"><span>{html.escape(label)}</span><small>{current_year}</small></div>'
            f'<div class="activity-indicator-value">{html.escape(value_text)}</div>'
            f'<div class="activity-indicator-trend">{html.escape(trend)}</div>'
            f'<p>{html.escape(why)}</p></article>'
        )
        top5_current = summary(indicator, current_year, top5=True).get("valor") if indicator in {"IPCA", "Selic", "PIB Total", "Câmbio"} else None
        technical_rows.append(
            {
                "Indicador": label,
                str(current_year): value_text,
                "Há 4 semanas": display_value(indicator, current.get("valor_4s"), suffix),
                str(next_year): next_text,
                "Top 5": display_value(indicator, top5_current, suffix) if top5_current is not None else "—",
            }
        )
    st.markdown('<div class="activity-indicator-grid">' + "".join(cards) + "</div>", unsafe_allow_html=True)

    if top5_available:
        differences = []
        for indicator, label in [("IPCA", "IPCA"), ("PIB Total", "PIB"), ("Selic", "Selic"), ("Câmbio", "câmbio")]:
            consensus = value(indicator, current_year)
            elite = value(indicator, current_year, top5=True)
            if consensus is None or elite is None:
                continue
            suffix = "" if indicator == "Câmbio" else " p.p."
            differences.append(f"{label} {fmt(elite - consensus, 2, suffix, True)}")
        if differences:
            st.markdown(
                '<div class="market-data-note"><strong>Onde o Top 5 diverge em '
                + str(current_year)
                + ':</strong> '
                + html.escape(" · ".join(differences))
                + ". Valores positivos indicam projeção Top 5 acima do consenso.</div>",
                unsafe_allow_html=True,
            )

    def history_for_chart(indicator: str) -> pd.DataFrame:
        parts = []
        for year, color_label in [(current_year, str(current_year)), (next_year, str(next_year))]:
            history = focus_history(raw, indicator, year)
            if history.empty:
                continue
            history = history.set_index("Data").resample("W-FRI").last().dropna().reset_index()
            history["Horizonte"] = color_label
            parts.append(history)
        if not parts:
            return pd.DataFrame(columns=["Data", "Mediana", "Horizonte"])
        chart_data = pd.concat(parts, ignore_index=True)
        latest = chart_data["Data"].max()
        return chart_data[chart_data["Data"] >= latest - pd.Timedelta(weeks=26)]

    def render_revision_chart(indicator: str, title: str, y_title: str) -> None:
        chart_data = history_for_chart(indicator)
        if chart_data.empty:
            return
        domain = [str(current_year), str(next_year)]
        chart = (
            alt.Chart(chart_data)
            .mark_line(strokeWidth=2.6, interpolate="monotone")
            .encode(
                x=alt.X("Data:T", title=None, axis=alt.Axis(format="%b/%y", grid=False, tickCount=6)),
                y=alt.Y("Mediana:Q", title=y_title, scale=alt.Scale(zero=False), axis=alt.Axis(tickCount=5)),
                color=alt.Color(
                    "Horizonte:N", title=None, sort=domain,
                    scale=alt.Scale(domain=domain, range=["#66e3d4", "#7c9cff"]),
                    legend=alt.Legend(orient="top", direction="horizontal"),
                ),
                tooltip=[
                    alt.Tooltip("Data:T", title="Boletim", format="%d/%m/%Y"),
                    alt.Tooltip("Horizonte:N", title="Ano"),
                    alt.Tooltip("Mediana:Q", title="Mediana", format=".2f"),
                ],
            )
            .properties(title=title, height=270, background="transparent")
        )
        st.altair_chart(_configurar_grafico_ion(chart), width="stretch", theme=None)

    st.markdown("#### Revisões nos últimos seis meses")
    col_ipca, col_selic = st.columns(2, gap="large")
    with col_ipca:
        render_revision_chart("IPCA", "Inflação esperada", "% no ano")
    with col_selic:
        render_revision_chart("Selic", "Selic esperada no fim do ano", "% a.a.")

    monthly = _carregar_focus_mensais_raw()
    monthly_values: dict[str, float] = {}
    monthly_period = None
    monthly_ref = None
    if monthly is not None and not monthly.empty:
        monthly = monthly.copy()
        monthly["Data"] = pd.to_datetime(monthly["Data"], errors="coerce")
        monthly["DataReferencia"] = pd.to_datetime(monthly["DataReferencia"], errors="coerce")
        monthly["indicador_norm_local"] = monthly["Indicador"].map(_normalizar_str)
        target_period = (pd.Timestamp.now().normalize() + pd.offsets.MonthBegin(1)).to_period("M")
        monthly["periodo"] = monthly["DataReferencia"].dt.to_period("M")
        selected = monthly[monthly["periodo"] == target_period]
        if selected.empty:
            target_period = pd.Timestamp.now().to_period("M")
            selected = monthly[monthly["periodo"] == target_period]
        if not selected.empty:
            if "baseCalculo" in selected.columns:
                base_zero = selected[pd.to_numeric(selected["baseCalculo"], errors="coerce") == 0]
                if not base_zero.empty:
                    selected = base_zero
            monthly_period = target_period
            monthly_ref = selected["Data"].max()
            for indicator in ["IPCA", "IPCA Serviços", "IPCA Alimentação no domicílio", "Câmbio", "Taxa de desocupação"]:
                subset = selected[selected["indicador_norm_local"] == _normalizar_str(indicator)].sort_values("Data")
                if not subset.empty:
                    monthly_values[indicator] = float(subset.iloc[-1]["Mediana"])

    if monthly_values and monthly_ref is not None:
        st.markdown('<div class="content-heading compact"><h3>Próximo mês no radar</h3></div>', unsafe_allow_html=True)
        next_configs = [
            ("IPCA", "IPCA mensal", "%", "Inflação cheia esperada para o mês."),
            ("IPCA Serviços", "Serviços", "%", "Componente mais sensível ao trabalho e à demanda."),
            ("IPCA Alimentação no domicílio", "Alimentação", "%", "Pressão relevante para renda disponível e percepção de inflação."),
            ("Câmbio", "Câmbio", "", "Mediana para o encerramento do mês."),
            ("Taxa de desocupação", "Desemprego", "%", "Expectativa para a folga do mercado de trabalho."),
        ]
        next_cards = []
        for indicator, label, suffix, why in next_configs:
            if indicator not in monthly_values:
                continue
            number = monthly_values[indicator]
            display = f"R$ {fmt(number, 2)}" if indicator == "Câmbio" else fmt(number, 2, suffix)
            tone = "warning" if indicator in {"IPCA", "IPCA Serviços"} and number > 0.3 else "positive"
            next_cards.append(
                f'<article class="expectation-next-card tone-{tone}"><span>{html.escape(label)}</span>'
                f'<strong>{html.escape(display)}</strong><small>{monthly_period.strftime("%m/%Y")}</small>'
                f'<p>{html.escape(why)}</p></article>'
            )
        st.markdown('<div class="expectation-next-grid">' + "".join(next_cards) + "</div>", unsafe_allow_html=True)
        st.caption(
            f"Projeções mensais do boletim de {monthly_ref.strftime('%d/%m/%Y')}; valores podem mudar a cada nova coleta."
        )

    with st.expander("Abrir comparação técnica e metodologia", expanded=False):
        st.dataframe(pd.DataFrame(technical_rows), width="stretch", hide_index=True)
        st.caption(
            "Fonte: Banco Central do Brasil — Sistema Expectativas de Mercado. "
            "A revisão compara o último boletim disponível com a observação de até quatro semanas antes. "
            "Top 5 é a mediana das instituições mais assertivas, não uma projeção oficial do Banco Central. "
            "A meta contínua de inflação é 3,00%, com intervalo de tolerância de 1,50% a 4,50%."
        )


# =============================================================================
# WRAPPERS CACHEADOS (Streamlit) PARA AS TABELAS
# =============================================================================

@st.cache_data(ttl=86400)  # 1 dia
def get_comparacao_tesouro_pre_vs_curva():
    """
    Calcula a comparação Tesouro Prefixado x Curva Pré ANBIMA
    e deixa o resultado em cache por 1 dia.
    """
    return comparar_tesouro_pre_vs_curva()


@st.cache_data(ttl=86400)  # 1 dia
def get_comparacao_tesouro_ipca_vs_curva():
    """
    Calcula a comparação Tesouro IPCA+ x Curva Real ANBIMA
    e deixa o resultado em cache por 1 dia.
    """
    return comparar_tesouro_ipca_vs_curva()


@st.cache_data(ttl=60 * 30)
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


@st.cache_data(ttl=60 * 30)
def get_tabela_focus(_csv_cache_key: tuple[int, int] | None = None):
    return montar_tabela_focus()


@st.cache_data(ttl=60 * 30)
def get_tabela_focus_top5(_csv_cache_key: tuple[int, int] | None = None):
    return montar_tabela_focus_top5()


@st.cache_data(ttl=60 * 30)
def get_tabela_selic():
    return montar_tabela_selic_meta()


@st.cache_data(ttl=60 * 30)
def get_tabela_cdi():
    return montar_tabela_cdi()


@st.cache_data(ttl=60 * 30)
def get_tabela_ptax():
    return montar_tabela_ptax()


@st.cache_data(ttl=60 * 60 * 24)
def get_tabela_ibovespa_curto():
    return montar_tabela_ibovespa()


@st.cache_data(ttl=60 * 10)
def get_tabela_di_futuro():
    return montar_tabela_di_futuro()


@st.cache_data(ttl=60 * 10)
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


@st.cache_data(ttl=60 * 30)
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


def _render_bloco_noticias_legacy(df_noticias: pd.DataFrame) -> None:
    st.markdown("### Radar macro")
    st.caption("Seleção automática por relevância econômica. Conteúdos gerais ficam fora desta visualização.")

    if df_noticias is None or df_noticias.empty:
        st.info("Ainda não há notícias disponíveis no momento.")
        return

    def _fmt_data_pt(ts) -> str:
        try:
            d = pd.to_datetime(ts)
            if pd.isna(d):
                return ""
            meses = [
                "janeiro",
                "fevereiro",
                "março",
                "abril",
                "maio",
                "junho",
                "julho",
                "agosto",
                "setembro",
                "outubro",
                "novembro",
                "dezembro",
            ]
            return f"{d.day} de {meses[int(d.month) - 1]} de {d.year}"
        except Exception:
            return str(ts)

    # garante ordenação
    df_view = df_noticias.copy()
    if "data" in df_view.columns:
        df_view["data"] = pd.to_datetime(df_view["data"], errors="coerce")
        df_view = df_view.sort_values("data", ascending=False, na_position="last")

    macro_terms = (
        r"infla|ipca|igp|selic|copom|juros|câmbio|dólar|bolsa|ibovespa|petróleo|"
        r"pib|atividade|indústria|varejo|serviços|emprego|desemprego|salário|"
        r"crédito|inadimpl|dívida|fiscal|imposto|tarifa|exporta|importa|balança|comerc|"
        r"banco central|fed|fomc|focus|fmi|economia|mercado"
    )
    try:
        searchable = df_view.get("titulo", "").fillna("").astype(str)
        relevant = searchable.str.contains(macro_terms, case=False, regex=True, na=False)
        if relevant.any():
            df_view = df_view[relevant].copy()
    except Exception:
        pass

    # Nota: o filtro de “mês de referência” é aplicado por coluna (Brasil/Global)
    # mais abaixo, para evitar que um mês mais recente no Brasil zere o Global.

    def _render_cascata(df_items: pd.DataFrame) -> None:
        if df_items is None or df_items.empty:
            st.info("Sem itens no momento.")
            return

        def _cell_str(v) -> str:
            try:
                if v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v):
                    return ""
            except Exception:
                pass
            return str(v).strip()

        for _, row in df_items.iterrows():
            titulo = _cell_str(row.get("titulo", ""))
            link = _cell_str(row.get("link", ""))
            resumo = _cell_str(row.get("resumo", ""))
            if len(resumo) > 280:
                resumo = resumo[:277].rstrip() + "…"
            data_txt = _fmt_data_pt(row.get("data"))
            fonte = _cell_str(row.get("fonte", ""))

            if not titulo:
                continue

            meta = " · ".join(part for part in [fonte, data_txt] if part)
            link_html = ""
            if link.lower().startswith(("http://", "https://")):
                link_html = (
                    f"<a href='{html.escape(link, quote=True)}' target='_blank' rel='noopener'>Ler na fonte ↗</a>"
                )
            st.markdown(
                f"<article class='news-card'><span>{html.escape(meta)}</span>"
                f"<h4>{html.escape(titulo)}</h4><p>{html.escape(resumo)}</p>{link_html}</article>",
                unsafe_allow_html=True,
            )

    # -----------------------------
    # Classificação Brasil vs Global
    # - Preferência: coluna 'escopo' (gerada no job).
    # - Fallback: heurística por 'fonte'.
    # -----------------------------
    df_view["_escopo_norm"] = ""
    if "escopo" in df_view.columns:
        df_view["_escopo_norm"] = df_view["escopo"].astype(str).str.strip().str.lower()
    else:
        df_view["_escopo_norm"] = ""

    def _escopo_fallback_from_fonte(fonte: str) -> str:
        f = str(fonte or "").strip().lower()
        if not f:
            return "global"
        if "agência brasil" in f or "agencia brasil" in f:
            return "brasil"
        if "brasil" in f or "br" == f:
            return "brasil"
        return "global"

    if df_view["_escopo_norm"].eq("").all():
        df_view["_escopo_norm"] = df_view.get("fonte", "").apply(_escopo_fallback_from_fonte)

    is_br = df_view["_escopo_norm"].str.contains(r"\b(?:brasil|br)\b", regex=True, na=False)

    df_br = df_view[is_br].drop(columns=["_escopo_norm"], errors="ignore")
    df_gl = df_view[~is_br].drop(columns=["_escopo_norm"], errors="ignore")

    # Ordena cada coluna separadamente (garante mais recente → mais antiga)
    def _sort_by_date_desc(df_items: pd.DataFrame) -> pd.DataFrame:
        if df_items is None or df_items.empty:
            return df_items
        out = df_items.copy()
        if "data" in out.columns:
            out["data"] = pd.to_datetime(out["data"], errors="coerce")
            out = out.sort_values("data", ascending=False, na_position="last")
        return out.reset_index(drop=True)

    df_br = _sort_by_date_desc(df_br)
    df_gl = _sort_by_date_desc(df_gl)

    # Filtro: últimos 7 dias (independente de Brasil/Global)
    # Importante: usamos dias de calendário (00:00) para não excluir itens
    # que vêm como "data" sem horário (00:00:00) exatamente 7 dias atrás.
    now = pd.Timestamp.now()
    today = now.normalize()
    start_7d = today - pd.Timedelta(days=7)
    # Texto curto de referência (ex.: "Últimos 7 dias: 15/12/2025–22/12/2025")
    ref_7d = f"Últimos 7 dias: {start_7d.strftime('%d/%m/%Y')}–{today.strftime('%d/%m/%Y')}"

    def _filter_last_7_days(df_items: pd.DataFrame) -> pd.DataFrame:
        if df_items is None or df_items.empty or ("data" not in df_items.columns):
            return df_items
        out = df_items.copy()
        out["data"] = pd.to_datetime(out["data"], errors="coerce")
        d = out["data"]
        try:
            # Se vier tz-aware, remove tz mantendo o horário local
            if getattr(getattr(d.dt, "tz", None), "zone", None) is not None or getattr(d.dtype, "tz", None) is not None:
                d = d.dt.tz_convert(None)
        except Exception:
            pass
        out = out[(d.notna()) & (d >= start_7d) & (d <= now)].copy()
        return out.reset_index(drop=True)

    df_br = _filter_last_7_days(df_br).head(8)
    df_gl = _filter_last_7_days(df_gl).head(8)

    col_br, col_gl = st.columns(2, gap="large")
    with col_br:
        st.markdown("#### Brasil")
        st.caption(ref_7d)
        _render_cascata(df_br)

    with col_gl:
        st.markdown("#### Global")
        st.caption(ref_7d)
        _render_cascata(df_gl)


def render_bloco_noticias(df_noticias: pd.DataFrame) -> None:
    st.markdown("### Leitura da semana")
    st.caption(
        "Poucas manchetes, escolhidas pela capacidade de confirmar ou alterar o cenário — com o impacto explicado em linguagem direta."
    )

    news = prepare_editorial_news(
        df_noticias,
        today=pd.Timestamp.now(),
        days=7,
    )
    if news.empty:
        st.info("Não há notícias macroeconômicas recentes e verificáveis. A área fica oculta até a próxima atualização.")
        return

    latest = pd.Timestamp(news["data"].max())
    if (pd.Timestamp.now().normalize() - latest.normalize()).days > 3:
        st.info("O radar de notícias está fora da cadência. As manchetes antigas foram retiradas até a próxima atualização.")
        return

    highlights = select_editorial_highlights(news, limit=3)
    tone_by_theme = {
        "Inflação e juros": "warning",
        "Atividade e crédito": "positive",
        "Fiscal e política econômica": "negative",
        "Mercados e cenário global": "warning",
    }

    stories = []
    for _, row in highlights.iterrows():
        tone = tone_by_theme.get(str(row["tema"]), "warning")
        date_text = pd.Timestamp(row["data"]).strftime("%d/%m/%Y")
        stories.append(
            f'<article class="market-story-card content-story-card tone-{tone}">'
            f'<div class="market-story-top"><span>{html.escape(str(row["tema"]).upper())}</span><small>{date_text}</small></div>'
            f'<h4>{html.escape(str(row["titulo"]))}</h4>'
            f'<p><strong>Por que importa:</strong> {html.escape(str(row["por_que_importa"]))}</p>'
            f'<a class="content-story-link" href="{html.escape(str(row["link"]), quote=True)}" target="_blank" rel="noopener">Ler na fonte ↗</a>'
            '</article>'
        )
    st.markdown("<div class='market-story-grid'>" + "".join(stories) + "</div>", unsafe_allow_html=True)

    selected = pd.concat(
        [
            select_editorial_highlights(news[news["escopo"] == "Brasil"], limit=4),
            select_editorial_highlights(news[news["escopo"] == "Global"], limit=4),
        ],
        ignore_index=True,
    ).sort_values(["score", "data"], ascending=[False, False])
    br_count = int((selected["escopo"] == "Brasil").sum())
    global_count = int((selected["escopo"] == "Global").sum())
    theme_count = int(selected["tema"].nunique())
    st.markdown(
        f"""
        <div class="market-coverage">
          <span class="ok">Atualizado em {latest.strftime('%d/%m/%Y')}</span>
          <span>{br_count} sinais do Brasil</span>
          <span>{global_count} sinais globais</span>
          <span>{theme_count} temas macro monitorados</span>
          <span class="attention">Janela editorial: 7 dias</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("### Leituras selecionadas")
    st.caption("Até quatro itens por região. Notícias sem relação macroeconômica clara ficam fora do painel.")
    cards = []
    for _, row in selected.iterrows():
        date_text = pd.Timestamp(row["data"]).strftime("%d/%m/%Y")
        summary = str(row.get("resumo") or "").strip()
        summary_html = f"<p>{html.escape(summary)}</p>" if summary else ""
        cards.append(
            '<article class="editorial-news-card">'
            f'<div class="editorial-news-meta"><span>{html.escape(str(row["tema"]))}</span><small>{html.escape(str(row["escopo"]))} · {date_text}</small></div>'
            f'<h4>{html.escape(str(row["titulo"]))}</h4>'
            f'{summary_html}'
            f'<div class="editorial-impact"><strong>Impacto no cenário</strong>{html.escape(str(row["por_que_importa"]))}</div>'
            f'<div class="editorial-news-footer"><small>{html.escape(str(row["fonte"]))}</small><a href="{html.escape(str(row["link"]), quote=True)}" target="_blank" rel="noopener">Abrir fonte ↗</a></div>'
            '</article>'
        )
    st.markdown("<div class='editorial-news-grid'>" + "".join(cards) + "</div>", unsafe_allow_html=True)

    st.markdown(
        "<div class='editorial-note'><strong>Critério editorial.</strong> A seleção combina recência, relevância macroeconômica e impacto potencial. "
        "Ela ajuda a organizar a leitura, mas não substitui a análise da fonte original.</div>",
        unsafe_allow_html=True,
    )


def render_sources_methodology(report: dict | None = None) -> None:
    report = report or {}
    st.markdown(
        '<section class="methodology-intro">'
        '<div><span>DO DADO À LEITURA</span><h3>Quatro barreiras antes de uma conclusão</h3>'
        '<p>O painel não confunde arquivo atualizado com dado válido. Cada série precisa passar por origem, estrutura, cadência e autorização de uso.</p></div>'
        f'<aside><span>ÚLTIMA AUDITORIA</span><strong>{html.escape(str(report.get("generated") or "não informada"))}</strong>'
        '<small>processo reproduzível e sem edição manual</small></aside></section>',
        unsafe_allow_html=True,
    )
    steps = [
        ("01", "Coleta", "Busca as bases definidas no projeto e preserva a referência original."),
        ("02", "Validação", "Confere existência, volume mínimo, colunas e datas utilizáveis."),
        ("03", "Proteção", "Oculta a fonte quando a defasagem ultrapassa a janela esperada."),
        ("04", "Interpretação", "Somente dados aprovados sustentam textos, sinais e impactos."),
    ]
    cards = "".join(
        f'<article class="methodology-step"><span>{number}</span><div><h4>{html.escape(title)}</h4>'
        f'<p>{html.escape(text)}</p></div></article>'
        for number, title, text in steps
    )
    st.markdown('<div class="methodology-flow">' + cards + '</div>', unsafe_allow_html=True)

    st.markdown(
        '<div class="content-heading source-policy-heading"><h3>Janelas respeitam a natureza da série</h3>'
        '<p>Uma base mensal não é tratada como atrasada só porque não mudou ontem.</p></div>',
        unsafe_allow_html=True,
    )
    policies = [
        ("DIÁRIAS", "Mercados e juros", "Dias úteis e tolerância para fins de semana e feriados."),
        ("SEMANAIS", "Expectativas", "A publicação mais recente permanece válida até o novo ciclo."),
        ("MENSAIS", "Inflação, atividade e crédito", "A referência é o período medido, com a defasagem natural da divulgação."),
        ("TRIMESTRAIS", "PIB", "A leitura respeita o calendário oficial e suas revisões."),
    ]
    policy_cards = "".join(
        f'<article class="cadence-policy"><span>{html.escape(label)}</span><strong>{html.escape(title)}</strong>'
        f'<p>{html.escape(text)}</p></article>'
        for label, title, text in policies
    )
    st.markdown('<div class="cadence-policy-grid">' + policy_cards + '</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="editorial-note"><strong>Independência editorial.</strong> Relatórios opinativos de instituições financeiras '
        'não compõem a área pública nem são incorporados automaticamente ao cenário. Conteúdo e dados mantêm acesso à fonte original.</div>',
        unsafe_allow_html=True,
    )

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


def _parse_reference_date(value):
    if value is None:
        return None
    try:
        if isinstance(value, (pd.Timestamp, datetime, date)):
            parsed = pd.to_datetime(value, errors="coerce")
        else:
            text = str(value).strip()
            if not text or text in {"-", "•", "SEM DADO"}:
                return None
            match = re.search(r"(\d{2})/(\d{4})", text)
            if match:
                parsed = pd.Timestamp(int(match.group(2)), int(match.group(1)), 1)
            else:
                parsed = pd.to_datetime(text, errors="coerce", dayfirst=True)
        return None if pd.isna(parsed) else pd.Timestamp(parsed).normalize()
    except Exception:
        return None


def _freshness_state(reference, cadence: str) -> tuple[str, str]:
    """Avalia frescor respeitando a frequência natural de cada indicador."""
    ref = _parse_reference_date(reference)
    if ref is None:
        return "indisponivel", "Sem referência"

    today = pd.Timestamp.now().normalize()
    days = max(0, int((today - ref).days))

    if cadence == "mensal":
        months = max(0, (today.year - ref.year) * 12 + today.month - ref.month)
        if months <= 2:
            return "atualizado", "Dentro da cadência"
        if months <= 3:
            return "atencao", "Acompanhar próxima divulgação"
        return "defasado", "Fonte defasada"
    if cadence == "mensal_lenta":
        months = max(0, (today.year - ref.year) * 12 + today.month - ref.month)
        if months <= 2 or (months == 3 and today.day <= 20):
            return "atualizado", "Última divulgação oficial"
        if months == 3:
            return "atencao", "Nova divulgação esperada"
        return "defasado", "Fonte defasada"
    if cadence == "trimestral":
        months = max(0, (today.year - ref.year) * 12 + today.month - ref.month)
        if months <= 4:
            return "atualizado", "Último trimestre oficial"
        if months <= 5:
            return "atencao", "Nova divulgação esperada"
        return "defasado", "Fonte trimestral defasada"
    if cadence == "semanal":
        if days <= 10:
            return "atualizado", "Atualizado"
        if days <= 17:
            return "atencao", "Atualização esperada"
        return "defasado", "Fonte defasada"

    if days <= 3:
        return "atualizado", "Dado recente"
    if days <= 7:
        return "atencao", "Atenção ao fechamento"
    return "defasado", "Fonte defasada"


@st.cache_data(ttl=60 * 5, show_spinner=False)
def _overview_data() -> dict:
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


def render_app_header() -> None:
    hoje = pd.Timestamp.now()
    meses = [
        "janeiro", "fevereiro", "março", "abril", "maio", "junho",
        "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
    ]
    data_extenso = f"{hoje.day} de {meses[hoje.month - 1]} de {hoje.year}"
    status_class = "unknown"
    status_label = "Base aguardando auditoria"
    try:
        payload = json.loads(DATA_STATUS_JSON.read_text(encoding="utf-8"))
        status = str(payload.get("status") or "").strip().lower()
        generated = pd.Timestamp(payload.get("gerado_em"))
        checked_at = generated.strftime("%d/%m às %H:%M")
        if status == "ok":
            status_class = "ok"
            status_label = f"Bases verificadas em {checked_at}"
        elif status == "atencao":
            status_class = "attention"
            status_label = f"Bases verificadas com ressalvas em {checked_at}"
        else:
            status_class = "error"
            status_label = "Atualização em verificação"
    except Exception:
        pass
    st.markdown(
        f"""
        <header class="app-topbar">
          <div class="brand-lockup">
            <div class="brand-mark">OM</div>
            <div>
              <div class="brand-name">Observatório Macro</div>
              <div class="brand-tagline">Inteligência econômica</div>
            </div>
          </div>
          <div class="topbar-meta">
            <span class="live-dot {status_class}"></span>
            <span>{html.escape(status_label)}</span>
            <span class="meta-divider"></span>
            <span>{data_extenso}</span>
          </div>
        </header>
        """,
        unsafe_allow_html=True,
    )


def render_section_intro(kicker: str, title: str, description: str) -> None:
    st.markdown(
        f"""
        <section class="section-intro">
          <div class="section-kicker">{html.escape(kicker)}</div>
          <h2>{html.escape(title)}</h2>
          <p>{html.escape(description)}</p>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _signal_card(title: str, value: str, signal: str, reference: str, why: str, tone: str) -> str:
    return (
        f'<article class="signal-card tone-{html.escape(tone)}">'
        f'<div class="signal-card-top"><span class="signal-label">{html.escape(title)}</span>'
        f'<span class="signal-ref">{html.escape(reference or "—")}</span></div>'
        f'<div class="signal-value">{html.escape(value)}</div>'
        f'<div class="signal-status"><span></span>{html.escape(signal)}</div>'
        f'<p>{html.escape(why)}</p></article>'
    )


def render_compact_agenda() -> None:
    try:
        raw = carregar_agenda_releases_csv(AGENDA_RELEASES_CSV)
        agenda = prepare_agenda_events(
            raw,
            today=pd.Timestamp.now(),
            days=30,
        )
    except Exception:
        agenda = pd.DataFrame()

    if agenda.empty:
        st.info("Agenda ainda indisponível.")
        return

    high = agenda[agenda["impacto"] == "Alto"]
    priority = high.head(3) if not high.empty else agenda.head(3)

    rows = []
    for _, row in priority.iterrows():
        event = clean_agenda_event(row.get("evento", ""))
        impact = str(row.get("impacto") or "Médio")
        impact_class = "high" if impact == "Alto" else "medium"
        region = str(row.get("regiao") or "").strip()
        label = format_agenda_date(row.get("data_inicio"), row.get("data_fim"), compact=True)
        label_parts = label.split(" ", 1)
        day_text = label_parts[0]
        month_text = label_parts[1] if len(label_parts) > 1 else ""
        rows.append(
            f'<div class="agenda-row"><div class="agenda-date"><strong>{html.escape(day_text)}</strong>'
            f'<span>{html.escape(month_text)}</span></div><div class="agenda-event">'
            f'<strong>{html.escape(event)}</strong><span>{html.escape(region)}</span></div>'
            f'<span class="impact impact-{impact_class}">{impact}</span></div>'
        )
    st.markdown("<div class='agenda-list'>" + "".join(rows) + "</div>", unsafe_allow_html=True)
    st.caption("Reuniões de mais de um dia aparecem em uma única janela.")


def render_data_quality(data: dict, view: str = "Saúde dos dados") -> dict | None:
    del data  # a tela usa exatamente o mesmo relatório produzido pela auditoria do projeto
    try:
        payload = json.loads(DATA_STATUS_JSON.read_text(encoding="utf-8"))
    except Exception:
        st.info("A auditoria das bases ainda não está disponível.")
        return None

    report = build_data_trust_report(payload)
    if not report["items"]:
        st.info("A auditoria ainda não possui fontes registradas.")
        return report

    if view == "Metodologia":
        render_sources_methodology(report)
        return report

    if view == "Catálogo de fontes":
        st.markdown(
            '<div class="content-heading source-catalog-heading"><h3>O que cada base explica</h3>'
            '<p>Origem, frequência natural, função analítica e áreas do site que utilizam a informação.</p></div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="market-coverage source-catalog-coverage">'
            f'<span class="ok">{report["total"]} fontes catalogadas</span>'
            f'<span>{report["ok_count"]} aptas · {report["attention_count"]} fora da leitura</span>'
            '<span>Referência = último período utilizável</span></div>',
            unsafe_allow_html=True,
        )
        for group in report["groups"]:
            rows = []
            for item in group["items"]:
                rows.append(
                    f'<article class="source-catalog-row tone-{html.escape(str(item["state"]))}">'
                    '<div class="source-catalog-identity">'
                    f'<span class="quality-dot {"atualizado" if item["state"] == "ok" else "defasado"}"></span>'
                    f'<div><strong>{html.escape(str(item["name"]))}</strong><small>{html.escape(str(item["institution"]))}</small></div></div>'
                    f'<p>{html.escape(str(item["purpose"]))}</p>'
                    '<div class="source-catalog-use">'
                    f'<span>{html.escape(str(item["used_in"]))}</span><small>{html.escape(str(item["cadence"]))}</small></div>'
                    '<div class="source-catalog-status">'
                    f'<span>{html.escape(str(item["state_label"]))}</span><small>Ref. {html.escape(str(item["reference"]))}</small></div></article>'
                )
            st.markdown(
                f'<section class="source-catalog-group"><div><h4>{html.escape(str(group["name"]))}</h4>'
                f'<span>{len(group["items"])} bases monitoradas</span></div>'
                f'<div class="source-catalog-list">{"".join(rows)}</div></section>',
                unsafe_allow_html=True,
            )
        st.markdown(
            '<div class="editorial-note"><strong>Como ler.</strong> A data de referência é o período econômico medido. '
            'A auditoria considera a cadência natural de cada série antes de classificá-la como defasada.</div>',
            unsafe_allow_html=True,
        )
        return report

    st.markdown(
        f'<section class="data-trust-hero tone-{html.escape(str(report["tone"]))}">'
        '<div class="data-trust-copy"><span>CONTROLE DE CONFIABILIDADE</span>'
        f'<h3>{html.escape(str(report["title"]))}</h3><p>{html.escape(str(report["summary"]))}</p></div>'
        '<div class="data-trust-metrics">'
        f'<div><span>COBERTURA APTA</span><strong>{report["coverage"]}%</strong><small>{report["ok_count"]} de {report["total"]} bases</small></div>'
        f'<div><span>ÚLTIMA AUDITORIA</span><strong>{html.escape(str(report["generated"]))}</strong><small>horário de Brasília</small></div>'
        f'<div><span>POLÍTICA</span><strong>Bloqueio automático</strong><small>sem dado defasado no cenário</small></div>'
        '</div></section>',
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="quality-overview-grid"><article class="quality-stat-card positive"><span>BASES APTAS</span>'
        f'<strong>{report["ok_count"]}</strong><p>Podem sustentar as leituras publicadas.</p></article>'
        f'<article class="quality-stat-card warning"><span>FORA DA LEITURA</span><strong>{report["attention_count"]}</strong>'
        '<p>Continuam monitoradas, sem contaminar o cenário.</p></article>'
        f'<article class="quality-stat-card {"negative" if report["error_count"] else "neutral"}"><span>ERROS BLOQUEANTES</span>'
        f'<strong>{report["error_count"]}</strong><p>{"Exigem correção antes da publicação." if report["error_count"] else "Nenhum erro impede a publicação."}</p></article></div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="market-coverage"><span class="ok">Auditoria única do painel</span>'
        f'<span>Atualizada em {html.escape(str(report["generated"]))}</span>'
        '<span>Dados defasados são retirados automaticamente</span></div>',
        unsafe_allow_html=True,
    )

    if report["attention_items"]:
        st.markdown(
            '<div class="content-heading quality-attention-heading"><h3>O que está temporariamente suspenso</h3>'
            '<p>A indisponibilidade é localizada: somente as leituras dependentes dessas fontes ficam ocultas.</p></div>',
            unsafe_allow_html=True,
        )
        cards = []
        for item in report["attention_items"]:
            cards.append(
                f'<article class="quality-attention-card {html.escape(str(item["state"]))}">'
                '<div><span>FORA DA LEITURA</span>'
                f'<small>Última referência: {html.escape(str(item["reference"]))}</small></div>'
                f'<h4>{html.escape(str(item["name"]))}</h4><p>{html.escape(str(item["message"]))}</p>'
                '<section><div><strong>Afeta</strong>'
                f'<span>{html.escape(str(item["used_in"]))}</span></div><div><strong>Próximo passo</strong>'
                f'<span>{html.escape(str(item["action"]))}</span></div></section></article>'
            )
        st.markdown('<div class="quality-attention-grid">' + "".join(cards) + '</div>', unsafe_allow_html=True)
    else:
        st.markdown(
            '<div class="editorial-note"><strong>Nenhuma suspensão.</strong> Todas as fontes monitoradas estão aptas para uso público.</div>',
            unsafe_allow_html=True,
        )
    return report

def render_quality_summary(data: dict) -> None:
    world = data.get("world", {})
    credit = data.get("credito", {}).get("saldo_total", {})
    checks = [
        (data.get("focus_ref"), "semanal"),
        (credit.get("data"), "mensal"),
        (data.get("pib", {}).get("data"), "trimestral"),
        (data.get("ibc", {}).get("referencia"), "mensal_lenta"),
        (data.get("fgv_ref"), "mensal"),
        (world.get("sp500_data_ref"), "diario"),
    ]
    states = [_freshness_state(reference, cadence)[0] for reference, cadence in checks]
    approved = sum(state == "atualizado" for state in states)
    attention = sum(state in {"atencao", "defasado", "indisponivel"} for state in states)
    tone = "ok" if attention == 0 else "attention"
    label = "Todas as bases centrais dentro da cadência" if attention == 0 else "Leitura protegida contra fontes defasadas"
    st.markdown(
        f"""
        <div class="quality-summary {tone}">
          <div><span class="quality-summary-dot"></span><strong>{html.escape(label)}</strong></div>
          <span>{approved} verificadas · {attention} sob atenção</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _fallback_allocation_view(data: dict) -> list[dict]:
    selic = data.get("selic", {})
    selic_value = selic.get("valor")
    ipca = data.get("ipca", {}).get("acum_12m")
    ibc = data.get("ibc", {}).get("mm_pct")
    divida = data.get("divida", {}).get("d12_pp")
    credit = data.get("credito", {})
    inad = credit.get("inadimplencia_total", {}).get("valor")
    juros = credit.get("juros_total", {}).get("valor")

    rates_restrictive = selic_value is not None and float(selic_value) >= 10
    inflation_pressure = ipca is not None and float(ipca) > 4.5
    fiscal_pressure = divida is not None and float(divida) > 0
    activity_positive = ibc is not None and float(ibc) > 0
    credit_pressure = (
        (inad is not None and float(inad) >= 4)
        or (juros is not None and float(juros) >= 25)
    )
    selic_text = _fmt_br_ui(selic_value, 2, "%")
    ipca_text = _fmt_br_ui(ipca, 1, "%")
    ibc_text = _fmt_br_ui(ibc, 2, "%")
    debt_text = _fmt_br_ui(divida, 1, " p.p.")
    inad_text = _fmt_br_ui(inad, 1, "%")
    juros_text = _fmt_br_ui(juros, 1, "% a.a.")

    return [
        {
            "asset_class": "Pós-fixados",
            "stance": "favorece" if rates_restrictive else "neutro",
            "rationale": "Juros ainda elevados sustentam a remuneração corrente e reduzem a necessidade de alongar duração.",
            "horizon": "próximos meses",
            "confidence": "alta" if rates_restrictive else "média",
            "evidence": f"Selic {selic_text} · IPCA 12m {ipca_text}",
            "watch": "Perde força se os cortes de juros acelerarem sem nova pressão inflacionária.",
        },
        {
            "asset_class": "Prefixados",
            "stance": "pede cautela" if inflation_pressure or fiscal_pressure else "neutro",
            "rationale": "Inflação e risco fiscal mantêm a curva longa sensível; a direção das revisões importa mais do que o nível isolado.",
            "horizon": "próximos meses",
            "confidence": "média",
            "evidence": f"IPCA 12m {ipca_text} · dívida {debt_text} em 12m",
            "watch": "Melhora com desinflação persistente e estabilização do prêmio fiscal.",
        },
        {
            "asset_class": "Tesouro IPCA+",
            "stance": "neutro",
            "rationale": "A proteção inflacionária continua relevante, mas prazos longos carregam volatilidade quando o prêmio fiscal aumenta.",
            "horizon": "estrutural",
            "confidence": "média",
            "evidence": f"IPCA 12m {ipca_text} · dívida {debt_text} em 12m",
            "watch": "Prazos longos ganham atratividade quando a taxa real compensa a volatilidade fiscal.",
        },
        {
            "asset_class": "Crédito privado",
            "stance": "pede cautela" if credit_pressure else "neutro",
            "rationale": "Spreads precisam compensar juros ao tomador e inadimplência; seleção de emissores permanece central.",
            "horizon": "próximos meses",
            "confidence": "média",
            "evidence": f"Juros ao tomador {juros_text} · inadimplência {inad_text}",
            "watch": "Melhora com estabilização da inadimplência e prêmio adequado por emissor.",
        },
        {
            "asset_class": "Bolsa brasileira",
            "stance": "neutro" if activity_positive else "pede cautela",
            "rationale": "Atividade resiliente ajuda lucros, enquanto juros altos e crédito restritivo limitam setores domésticos alavancados.",
            "horizon": "próximos meses",
            "confidence": "média",
            "evidence": f"IBC-Br {ibc_text} m/m · Selic {selic_text}",
            "watch": "Ganha força com queda do custo de capital sem perda relevante de atividade.",
        },
        {
            "asset_class": "Fundos imobiliários",
            "stance": "pede cautela" if rates_restrictive else "neutro",
            "rationale": "Juros altos elevam a taxa de desconto; qualidade do imóvel, contrato e devedor ganha importância.",
            "horizon": "próximos meses",
            "confidence": "média",
            "evidence": f"Selic {selic_text} · juros ao tomador {juros_text}",
            "watch": "Melhora com fechamento da curva e preservação da renda e ocupação dos imóveis.",
        },
        {
            "asset_class": "Dólar e exterior",
            "stance": "neutro",
            "rationale": "A diversificação externa reduz a concentração doméstica, mas o câmbio permanece sensível ao diferencial de juros e ao fiscal.",
            "horizon": "estrutural",
            "confidence": "média",
            "evidence": "Sinal tático global suspenso; diversificação permanece estrutural.",
            "watch": "A leitura tática volta apenas quando as fontes internacionais recuperarem a cadência.",
        },
    ]


def render_investment_lens(data: dict, allocation: list[dict]) -> None:
    lens = build_investment_lens(data, allocation)
    axes = "".join(
        '<article class="investment-axis">'
        f'<div><span>{html.escape(str(item["label"]))}</span>'
        f'<strong class="{html.escape(str(item["tone"]))}">{html.escape(str(item["state"]))}</strong></div>'
        f'<p>{html.escape(str(item["evidence"]))}</p>'
        '</article>'
        for item in lens["axes"]
    )
    buckets = []
    for bucket in lens["buckets"]:
        assets = bucket["assets"] or ["Sem sinal nesta faixa"]
        chips = "".join(f"<span>{html.escape(str(asset))}</span>" for asset in assets)
        buckets.append(
            f'<article class="allocation-bucket {html.escape(str(bucket["tone"]))}">'
            f'<div><i></i><strong>{html.escape(str(bucket["label"]))}</strong></div>'
            f'<section>{chips}</section></article>'
        )
    playbook = "".join(
        '<article class="investment-playbook-card">'
        f'<span>{index:02d}</span><div><strong>{html.escape(str(item["label"]))}</strong>'
        f'<p>{html.escape(str(item["text"]))}</p></div></article>'
        for index, item in enumerate(lens["playbook"], start=1)
    )
    st.markdown(
        f"""
        <section class="investment-regime">
          <div class="investment-regime-copy">
            <span>REGIME ATUAL · {html.escape(str(lens['regime']))}</span>
            <h3>{html.escape(str(lens['title']))}</h3>
            <p>{html.escape(str(lens['summary']))}</p>
          </div>
          <div class="investment-regime-method">
            <span>LEITURA-BASE</span>
            <strong>Dados → regime → ativos</strong>
            <p>Os sinais mudam quando as bases aprovadas mudam.</p>
          </div>
        </section>
        <div class="investment-axis-grid">{axes}</div>
        <div class="content-heading compact"><span>MAPA RÁPIDO</span><h3>Hierarquia do cenário por classe de ativo</h3></div>
        <div class="allocation-bucket-grid">{''.join(buckets)}</div>
        <div class="investment-playbook">{playbook}</div>
        """,
        unsafe_allow_html=True,
    )


def render_investment_impacts(
    digest: dict | None = None,
    compact: bool = False,
    data: dict | None = None,
) -> None:
    data = data or _overview_data()
    allocation = (digest or {}).get("allocation") or _fallback_allocation_view(data)
    if not compact:
        render_investment_lens(data, allocation)
    if compact:
        allocation = allocation[:4]

    cards = []
    for item in allocation:
        stance = str(item.get("stance") or "neutro")
        stance_class = {
            "favorece": "positive",
            "pede cautela": "warning",
        }.get(stance, "neutral")
        evidence = str(item.get("evidence") or "").strip()
        watch = str(item.get("watch") or "").strip()
        decision_html = ""
        if not compact and (evidence or watch):
            decision_html = (
                '<div class="allocation-evidence">'
                f'<div><strong>Evidência atual</strong><span>{html.escape(evidence or "—")}</span></div>'
                f'<div><strong>O que muda a leitura</strong><span>{html.escape(watch or "—")}</span></div>'
                '</div>'
            )
        cards.append(
            '<article class="allocation-card">'
            f'<div class="allocation-card-top"><span>{html.escape(str(item.get("asset_class") or ""))}</span>'
            f'<strong class="allocation-stance {stance_class}">{html.escape(stance)}</strong></div>'
            f'<p>{html.escape(str(item.get("rationale") or ""))}</p>'
            f'{decision_html}'
            f'<div class="allocation-meta"><span>{html.escape(str(item.get("horizon") or ""))}</span>'
            f'<span>confiança {html.escape(str(item.get("confidence") or "média"))}</span></div>'
            '</article>'
        )
    st.markdown("<div class='allocation-grid'>" + "".join(cards) + "</div>", unsafe_allow_html=True)
    st.caption(
        "Leitura por classe de ativo, não personalizada. Perfil, objetivos e horizonte do cliente continuam indispensáveis."
    )


def _source_links(source_ids: list[str], digest: dict) -> str:
    sources = {str(item.get("id")): item for item in digest.get("sources") or []}
    links = []
    for source_id in source_ids:
        source = sources.get(str(source_id)) or {}
        url = str(source.get("url") or "").strip()
        label = str(source.get("source") or source_id).strip()
        if url.startswith(("http://", "https://")):
            links.append(
                f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{html.escape(label)} ↗</a>'
            )
    return "".join(links)


def render_editorial_digest(
    digest: dict | None,
    fallback_news: pd.DataFrame,
    *,
    fallback_days: int = 3,
    fallback_limit: int = 4,
    fallback_title: str = "Sinais macro em destaque",
) -> None:
    if digest:
        generated = _parse_reference_date(digest.get("generated_at"))
        generated_text = generated.strftime("%d/%m/%Y") if generated is not None else "data não informada"
        st.markdown(
            f"""
            <section class="editorial-lead">
              <span>LEITURA AUTOMÁTICA APROVADA · {html.escape(generated_text)}</span>
              <h3>{html.escape(str(digest.get('title') or 'Leitura do cenário'))}</h3>
              <p>{html.escape(str(digest.get('executive_summary') or ''))}</p>
            </section>
            """,
            unsafe_allow_html=True,
        )
        cards = []
        for item in digest.get("signals") or []:
            links = _source_links(item.get("source_ids") or [], digest)
            cards.append(
                '<article class="editorial-news-card auto-editorial-card">'
                f'<div class="editorial-news-meta"><span>{html.escape(str(item.get("impact_direction") or "neutro"))}</span>'
                f'<small>{html.escape(str(item.get("horizon") or ""))} · confiança {html.escape(str(item.get("confidence") or ""))}</small></div>'
                f'<h4>{html.escape(str(item.get("title") or ""))}</h4>'
                f'<p>{html.escape(str(item.get("summary") or ""))}</p>'
                f'<div class="editorial-impact"><strong>Por que importa</strong>{html.escape(str(item.get("why_it_matters") or ""))}</div>'
                f'<div class="editorial-source-links">{links}</div>'
                '</article>'
            )
        st.markdown("<div class='editorial-news-grid'>" + "".join(cards) + "</div>", unsafe_allow_html=True)
        st.caption(str(digest.get("disclaimer") or "Conteúdo informativo; não constitui recomendação de investimento."))
        return

    curated = prepare_editorial_news(
        fallback_news,
        today=pd.Timestamp.now().normalize(),
        days=fallback_days,
    )
    selected = select_editorial_highlights(curated, limit=fallback_limit)
    briefing = build_content_briefing(selected)
    st.markdown(
        f"""
        <section class="content-briefing-hero">
          <div class="content-briefing-copy">
            <span>BRIEFING AUTOMÁTICO · ÚLTIMOS {fallback_days} DIAS</span>
            <h3>{html.escape(str(briefing['title']))}</h3>
            <p>{html.escape(str(briefing['summary']))}</p>
          </div>
          <div class="content-briefing-metrics">
            <div><span>SINAIS PRIORIZADOS</span><strong>{briefing['signal_count']}</strong><small>após filtros editoriais</small></div>
            <div><span>TEMA DOMINANTE</span><strong>{html.escape(str(briefing['dominant_theme']))}</strong><small>por frequência e relevância</small></div>
            <div><span>MAIS SENSÍVEL</span><strong>{html.escape(str(briefing['top_asset']))}</strong><small>na edição selecionada</small></div>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )
    if selected.empty:
        st.info("Não há notícias macroeconômicas recentes dentro dos critérios de publicação.")
        return
    st.markdown(
        '<div class="content-trust-strip">'
        f'<span class="ok">{briefing["source_count"]} '
        f'{"fonte ativa" if briefing["source_count"] == 1 else "fontes ativas"}</span>'
        f'<span>{briefing["domestic_count"]} Brasil · {briefing["global_count"]} global</span>'
        '<span>Sem IA paga · regras auditáveis</span>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="content-heading content-signal-heading"><h3>{html.escape(fallback_title)}</h3>'
        '<p>Do fato ao impacto: classes sensíveis, canal econômico e sinais que merecem acompanhamento.</p></div>',
        unsafe_allow_html=True,
    )
    cards = []
    for index, item in enumerate(briefing["items"], start=1):
        assets = "".join(
            f'<span>{html.escape(str(asset))}</span>'
            for asset in item["assets"]
        )
        summary = (
            f'<p class="content-source-summary">{html.escape(str(item["summary"]))}</p>'
            if item["summary"]
            else ""
        )
        cards.append(
            '<article class="content-signal-card">'
            '<div class="content-signal-top"><div>'
            f'<span class="content-signal-rank">S{index:02d}</span>'
            f'<span class="content-signal-theme">{html.escape(str(item["theme"]))}</span></div>'
            f'<small>{html.escape(str(item["scope"]))} · {html.escape(str(item["date"]))}</small></div>'
            f'<h4>{html.escape(str(item["title"]))}</h4>{summary}'
            '<div class="content-signal-impact"><strong>Por que importa</strong>'
            f'<p>{html.escape(str(item["why_it_matters"]))}</p></div>'
            '<div class="content-signal-assets"><strong>Classes mais sensíveis</strong>'
            f'<div>{assets}</div></div>'
            '<div class="content-signal-detail-grid">'
            '<div><span>CANAL DE TRANSMISSÃO</span>'
            f'<p>{html.escape(str(item["channel"]))}</p></div>'
            '<div><span>O QUE ACOMPANHAR</span>'
            f'<p>{html.escape(str(item["watch"]))}</p></div></div>'
            f'<div class="content-signal-footer"><small>{html.escape(str(item["source"]))}</small>'
            f'<a href="{html.escape(str(item["link"]), quote=True)}" target="_blank" rel="noopener">Abrir fonte ↗</a></div>'
            '</article>'
        )
    st.markdown("<div class='content-signal-grid'>" + "".join(cards) + "</div>", unsafe_allow_html=True)
    st.markdown(
        '<div class="editorial-note"><strong>Como ler.</strong> O briefing organiza relações macroeconômicas gerais. '
        'Ele não considera perfil, objetivos ou suitability e não constitui recomendação de investimento.</div>',
        unsafe_allow_html=True,
    )

def render_digest_risks(digest: dict | None, data: dict | None = None) -> None:
    """Expõe pressão observada, transmissão, gatilhos e condições de alívio."""

    risk_lens = build_risk_lens(data or _overview_data())
    risks = risk_lens["risks"]
    elevated_label = (
        f"{risk_lens['elevated_count']} de {len(risks)}"
        if risks
        else "—"
    )
    st.markdown(
        f'<section class="risk-overview tone-{html.escape(str(risk_lens["tone"]))}">'
        '<div class="risk-overview-copy"><span>PAINEL DE RISCO</span>'
        '<h3>Pressões atuais, gatilhos e condições de saída</h3>'
        '<p>O nível mede a pressão observada nas séries verificadas. Impacto potencial e probabilidade não são a mesma coisa.</p></div>'
        '<div class="risk-overview-metrics">'
        f'<div><span>REGIME</span><strong>{html.escape(str(risk_lens["regime"]))}</strong>'
        f'<small>{html.escape(elevated_label)} em atenção elevada</small></div>'
        f'<div><span>PRIORIDADE</span><strong>{html.escape(str(risk_lens["priority"]))}</strong>'
        '<small>maior pressão no retrato atual</small></div>'
        f'<div><span>EXPOSIÇÃO RECORRENTE</span><strong>{html.escape(str(risk_lens["top_asset"]))}</strong>'
        '<small>entre riscos em atenção</small></div></div></section>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="market-coverage risk-coverage">'
        f'<span class="attention">{risk_lens["elevated_count"]} riscos elevados</span>'
        f'<span>{risk_lens["attention_count"]} em atenção</span>'
        f'<span class="ok">{risk_lens["covered_count"]} de {len(risks)} com evidência disponível</span>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="content-heading risk-heading"><h3>Mapa de risco para os ativos</h3>'
        '<p>Ordenado pela pressão atual; cada cartão mostra como acompanhar a evolução do risco.</p></div>',
        unsafe_allow_html=True,
    )

    cards = []
    for index, item in enumerate(risks, start=1):
        evidence = "".join(
            f'<span>{html.escape(str(value))}</span>'
            for value in item["evidence"]
        )
        assets = "".join(
            f'<span>{html.escape(str(asset))}</span>'
            for asset in item["assets"]
        )
        cards.append(
            f'<article class="risk-monitor-card tone-{html.escape(str(item["tone"]))}">'
            '<div class="risk-monitor-top"><div>'
            f'<span class="risk-rank">R{index}</span>'
            f'<span class="risk-level">{html.escape(str(item["level"]).upper())}</span></div>'
            f'<small>IMPACTO POTENCIAL · {html.escape(str(item["impact"]).upper())}</small></div>'
            f'<h4>{html.escape(str(item["title"]))}</h4>'
            f'<p class="risk-description">{html.escape(str(item["description"]))}</p>'
            '<div class="risk-evidence"><strong>Evidência observada</strong>'
            f'<div>{evidence}</div></div>'
            '<div class="risk-assets"><strong>Classes mais expostas</strong>'
            f'<div>{assets}</div></div>'
            '<div class="risk-transmission"><strong>Canal de transmissão</strong>'
            f'<p>{html.escape(str(item["transmission"]))}</p></div>'
            '<div class="risk-scenario-grid">'
            '<div class="risk-scenario trigger"><span>GATILHO DE PIORA</span>'
            f'<p>{html.escape(str(item["trigger"]))}</p></div>'
            '<div class="risk-scenario relief"><span>SINAL DE ALÍVIO</span>'
            f'<p>{html.escape(str(item["relief"]))}</p></div></div></article>'
        )
    st.markdown('<div class="risk-monitor-grid">' + "".join(cards) + "</div>", unsafe_allow_html=True)
    st.markdown(
        '<div class="editorial-note"><strong>Como ler.</strong> “Elevado” descreve a pressão presente nas séries; '
        'não é previsão de perda nem recomendação de ajuste de carteira. O monitor usa somente dados aprovados pelo painel.</div>',
        unsafe_allow_html=True,
    )


def render_visao_geral(digest: dict | None = None, data: dict | None = None) -> None:
    data = data or _overview_data()
    ipca = data.get("ipca", {})
    ibc = data.get("ibc", {})
    pnad = data.get("pnad", {})
    divida = data.get("divida", {})
    credito = data.get("credito", {})
    juros = credito.get("juros_total", {})
    inad = credito.get("inadimplencia_total", {})
    world = data.get("world", {})

    st.markdown(
        """
        <section class="macro-hero">
          <div class="hero-copy">
            <span class="hero-eyebrow">VISÃO EXECUTIVA</span>
            <h1>O que mudou.<br><span>E onde isso importa.</span></h1>
            <p>Uma leitura objetiva do cenário macro e de seus efeitos nas principais classes de investimento.</p>
          </div>
          <div class="hero-panel">
            <span class="hero-panel-label">Método do Observatório</span>
            <strong>Dado → cenário → investimentos</strong>
            <p>Fontes defasadas saem da leitura; conclusões sem evidência não são publicadas.</p>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )

    ipca_12m = ipca.get("acum_12m")
    ibc_mm = ibc.get("mm_pct")
    juros_val = juros.get("valor")
    vix = world.get("vix_nivel")
    vix_ref = _parse_reference_date(world.get("vix_data_ref"))
    vix_recente = (
        vix is not None
        and vix_ref is not None
        and (pd.Timestamp.now().normalize() - vix_ref.normalize()).days <= 7
    )

    if vix_recente:
        quarto_card = _signal_card(
            "Volatilidade global",
            _fmt_br_ui(vix, 1),
            "Aversão controlada" if vix < 20 else "Aversão elevada",
            vix_ref.strftime("%d/%m/%Y"),
            "O VIX resume a demanda por proteção e o apetite global por ativos de risco.",
            "positive" if vix < 20 else "warning",
        )
    else:
        divida_nivel_card = divida.get("nivel")
        divida_12m_card = divida.get("d12_pp")
        quarto_card = _signal_card(
            "Dívida bruta",
            _fmt_br_ui(divida_nivel_card, 1, "% do PIB"),
            "Trajetória pressionada"
            if divida_12m_card is not None and divida_12m_card > 0
            else "Trajetória mais estável",
            str(divida.get("referencia") or "—"),
            "A trajetória fiscal influencia juros longos, prêmio de risco e condições de financiamento.",
            "warning" if divida_12m_card is not None and divida_12m_card > 0 else "neutral",
        )

    cards = [
        _signal_card(
            "Inflação em 12 meses",
            _fmt_br_ui(ipca_12m, 1, "%"),
            "Pressão ainda elevada" if ipca_12m is not None and ipca_12m > 4.5 else "Pressão mais contida",
            str(ipca.get("referencia") or "—"),
            "Orienta as expectativas de juros e o poder de compra das famílias.",
            "warning" if ipca_12m is not None and ipca_12m > 4.5 else "positive",
        ),
        _signal_card(
            "Atividade mensal",
            _fmt_br_ui(ibc_mm, 2, "%"),
            "Atividade avançando" if ibc_mm is not None and ibc_mm > 0 else "Atividade perdendo força",
            str(ibc.get("referencia") or "—"),
            "O IBC-Br ajuda a antecipar a direção do PIB entre as divulgações trimestrais.",
            "positive" if ibc_mm is not None and ibc_mm > 0 else "warning",
        ),
        _signal_card(
            "Juros do crédito",
            _fmt_br_ui(juros_val, 1, "% a.a."),
            "Condições restritivas" if juros_val is not None and juros_val > 25 else "Condições moderadas",
            juros.get("data").strftime("%m/%Y") if juros.get("data") is not None else "—",
            "Custo alto de financiamento tende a moderar consumo, investimento e atividade.",
            "warning" if juros_val is not None and juros_val > 25 else "neutral",
        ),
        quarto_card,
    ]
    st.markdown("<div class='signal-grid'>" + "".join(cards) + "</div>", unsafe_allow_html=True)

    desemprego = pnad.get("nivel")
    divida_nivel = divida.get("nivel")
    divida_12m = divida.get("d12_pp")
    inad_val = inad.get("valor")
    activity_text = (
        f"O IBC-Br variou {_fmt_br_ui(ibc_mm, 2, '%')} no mês e o desemprego está em "
        f"{_fmt_br_ui(desemprego, 1, '%')}. O conjunto ainda sugere atividade resiliente."
    )
    credit_text = (
        f"Juros médios de {_fmt_br_ui(juros_val, 1, '% a.a.')} e inadimplência de "
        f"{_fmt_br_ui(inad_val, 1, '%')} mantêm o crédito como freio para a demanda."
    )
    fiscal_text = (
        f"A dívida bruta está em {_fmt_br_ui(divida_nivel, 1, '% do PIB')}, com variação de "
        f"{_fmt_br_ui(divida_12m, 1, ' p.p.')} em 12 meses. A trajetória fiscal segue relevante para juros longos."
    )

    st.markdown("<div class='content-heading'><span>LEITURA DO CENÁRIO</span><h3>O que os dados estão dizendo</h3></div>", unsafe_allow_html=True)
    narratives = [
        ("01", "Ciclo doméstico", activity_text),
        ("02", "Condições financeiras", credit_text),
        ("03", "Risco fiscal", fiscal_text),
    ]
    narrative_html = "".join(
        f"<article class='narrative-card'><span>{num}</span><div><h4>{html.escape(title)}</h4><p>{html.escape(text)}</p></div></article>"
        for num, title, text in narratives
    )
    st.markdown("<div class='narrative-grid'>" + narrative_html + "</div>", unsafe_allow_html=True)

    st.markdown(
        "<div class='content-heading compact'><span>IMPACTO NA ALOCAÇÃO</span><h3>Como o cenário chega aos investimentos</h3></div>",
        unsafe_allow_html=True,
    )
    render_investment_impacts(digest=digest, compact=True, data=data)

    left, right = st.columns([1.2, 0.8], gap="large")
    with left:
        st.markdown("<div class='content-heading compact'><span>PRÓXIMOS CATALISADORES</span><h3>Agenda macro</h3></div>", unsafe_allow_html=True)
        render_compact_agenda()
    with right:
        st.markdown("<div class='content-heading compact'><span>CONFIABILIDADE</span><h3>Controle de qualidade</h3></div>", unsafe_allow_html=True)
        render_quality_summary(data)

    st.caption(
        "A leitura executiva é produzida exclusivamente com os dados exibidos no painel. "
        "Ela é informativa e não constitui recomendação de investimento."
    )


_INDICATOR_GUIDES = {
    "mercados": [
        ("Selic", "Taxa básica da economia; influencia todo o custo de dinheiro no país."),
        ("DI futuro", "Mostra a taxa de juros esperada pelo mercado para os próximos anos."),
        ("IPCA", "Inflação oficial; surpresa frente ao Focus altera a leitura de política monetária."),
        ("IBC-Br", "Indicador mensal do Banco Central usado para antecipar a direção do PIB."),
        ("Caged e PNAD", "Medem criação de vagas e desemprego; trabalho aquecido sustenta renda e consumo."),
        ("PTAX", "Referência cambial do Banco Central; afeta inflação, empresas e ativos locais."),
        ("Ibovespa", "Sintetiza o desempenho das principais ações e o apetite por risco doméstico."),
        ("Diferencial BR–EUA", "Compara juros nominais longos; não equivale a EMBI ou CDS de risco-país."),
        ("Dívida e primário", "Mostram sustentabilidade fiscal e ajudam a explicar o prêmio dos juros longos."),
        ("VIX", "Mede volatilidade implícita nos EUA; alta costuma sinalizar maior aversão global."),
        ("Treasuries", "Juros soberanos dos EUA definem parte importante do custo global de capital."),
        ("Petróleo, ouro e minério", "Afetam inflação, termos de troca, exportações e empresas brasileiras."),
    ],
    "atividade": [
        ("PIB real", "Medida oficial e abrangente da produção. A comparação trimestral mostra impulso; a anual mostra tendência."),
        ("IBC-Br", "Proxy mensal do Banco Central para acompanhar a direção da atividade entre as divulgações do PIB."),
        ("Indústria", "Ajuda a ler estoques, bens de capital, demanda externa e lucros de setores cíclicos."),
        ("Serviços", "Maior parcela da economia; costuma refletir renda, emprego e pressões persistentes de demanda."),
        ("Varejo", "Termômetro do consumo das famílias e da sensibilidade a juros, crédito e renda disponível."),
        ("Trabalho", "Desemprego e Caged afetam consumo, salários, inadimplência e inflação de serviços."),
        ("NUCI", "Mede a folga das fábricas. Capacidade muito utilizada pode exigir investimento e pressionar custos."),
        ("Confiança", "Sondagens de empresas e consumidores podem antecipar mudanças na produção e no consumo."),
        ("Cadência", "Cada série só aparece enquanto estiver dentro do atraso normal de sua publicação oficial."),
    ],
    "credito": [
        ("Estoque PF e PJ", "Separa quem está puxando a expansão do crédito e onde o risco pode estar se acumulando."),
        ("Crédito/PIB", "Compara o financiamento ao tamanho da economia e indica sua profundidade financeira."),
        ("Novas concessões", "Fluxo mensal que costuma antecipar mudanças do estoque, do consumo e do investimento."),
        ("Juros PF e PJ", "Mostram o preço do financiamento para famílias e empresas e sua transmissão à atividade."),
        ("Spread", "Diferença entre a taxa ao tomador e o custo de referência; afeta margem bancária e acesso ao crédito."),
        ("Inadimplência PF e PJ", "Atrasos acima de 90 dias; alta persistente eleva provisões e pode restringir nova oferta."),
        ("Comprometimento de renda", "Fatia da renda das famílias destinada ao serviço das dívidas; tem defasagem natural maior."),
        ("Leitura conjunta", "Crescimento do saldo só é saudável quando o custo e a deterioração da qualidade permanecem compatíveis."),
        ("Cadência", "Qualquer série fora do atraso normal da fonte é retirada automaticamente da leitura executiva."),
    ],
    "expectativas": [
        ("Focus mediana", "Consenso das instituições consultadas; não é uma previsão oficial do Banco Central."),
        ("Revisão em quatro semanas", "Mostra a direção e a intensidade da mudança do cenário, evitando reagir a um único boletim."),
        ("Focus Top 5", "Mediana das instituições mais assertivas; a divergência revela onde há maior incerteza no consenso."),
        ("Inflação e Selic", "A combinação define a percepção de juros reais, desinflação e duração da política monetária."),
        ("PIB e câmbio", "Ajudam a projetar lucros, arrecadação, inflação, fluxos externos e diferenças entre setores."),
        ("Fiscal e setor externo", "Primário, dívida, conta corrente e balança explicam parte do prêmio dos ativos brasileiros."),
        ("Próximo mês", "As projeções mensais antecipam o foco imediato do mercado, mas mudam a cada nova coleta."),
        ("Agenda prioritária", "Destaca eventos com maior capacidade de produzir surpresa e consolidar ou invalidar o cenário."),
        ("Cadência", "Se Focus ou Top 5 perderem sua frequência normal, deixam automaticamente a leitura executiva."),
    ],
}


def render_indicator_guide(area: str) -> None:
    items = _INDICATOR_GUIDES.get(area, [])
    if not items:
        return
    with st.expander("Entenda os indicadores desta seção", expanded=False):
        cards = "".join(
            f"<article class='guide-card'><h4>{html.escape(title)}</h4><p>{html.escape(text)}</p></article>"
            for title, text in items
        )
        st.markdown("<div class='guide-grid'>" + cards + "</div>", unsafe_allow_html=True)


def _render_reference_reports_legacy() -> None:
    st.markdown(
        "<div class='editorial-note'><strong>Relatórios são fontes, não o resumo do site.</strong> "
        "A leitura executiva agora está na Visão Geral e usa os dados do próprio painel.</div>",
        unsafe_allow_html=True,
    )

    reports = [
        ("Cenário Brasil", ITAU_BBA_CENARIO_BR_META_JSON),
        ("Macro Visão", ITAU_BBA_MACRO_VISAO_META_JSON),
    ]
    cols = st.columns(2, gap="large")
    for col, (fallback_title, meta_path) in zip(cols, reports):
        with col:
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
            except Exception:
                meta = {}
            title = str(meta.get("titulo") or fallback_title)
            period = str(meta.get("periodo") or "Período não informado")
            collected = str(meta.get("extraido_em") or "")[:10]
            collected_date = _parse_reference_date(collected)
            collected_text = collected_date.strftime("%d/%m/%Y") if collected_date is not None else "não informado"
            url = str(meta.get("pdf_url") or meta.get("source_page") or "").strip()
            link = (
                f"<a class='report-link' href='{html.escape(url, quote=True)}' target='_blank' rel='noopener'>Abrir na fonte ↗</a>"
                if url else ""
            )
            st.markdown(
                f"""
                <article class="report-card">
                  <span>ITAÚ BBA · REFERÊNCIA EXTERNA</span>
                  <h3>{html.escape(title)}</h3>
                  <p>Período do relatório: <strong>{html.escape(period)}</strong></p>
                  <small>Coletado pelo painel em {collected_text}</small>
                  {link}
                </article>
                """,
                unsafe_allow_html=True,
            )

    with st.expander("Metodologia, fontes e uso responsável", expanded=False):
        st.markdown(
            """
            - **Fontes primárias:** Banco Central, IBGE, Tesouro Nacional, B3 e bases internacionais identificadas em cada seção.
            - **Datas:** o painel distingue data da observação, mês de referência e data de coleta.
            - **Defasagem:** cada série é avaliada conforme sua frequência natural; dados mensais não são tratados como se fossem diários.
            - **Uso:** conteúdo informativo, sujeito a revisões das fontes e sem caráter de recomendação de investimento.
            """
        )


def render_reference_reports() -> None:
    st.markdown(
        "<div class='editorial-note'><strong>Relatórios são contrapontos, não o resumo do site.</strong> "
        "A leitura executiva usa os dados do próprio painel; materiais de casas externas entram apenas como referência recente.</div>",
        unsafe_allow_html=True,
    )

    reports = [
        (
            "Cenário Brasil",
            ITAU_BBA_CENARIO_BR_META_JSON,
            "Contrastar as hipóteses para inflação, atividade, fiscal, câmbio e juros com o cenário do painel.",
        ),
        (
            "Macro Visão",
            ITAU_BBA_MACRO_VISAO_META_JSON,
            "Aprofundar um tema específico que possa alterar a leitura de atividade, renda ou inflação de serviços.",
        ),
    ]
    available_reports = []
    for fallback_title, meta_path, recommended_use in reports:
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        except Exception:
            meta = {}
        title = str(meta.get("titulo") or fallback_title)
        period = str(meta.get("periodo") or "Período não informado")
        state, freshness_label = report_freshness(period, today=pd.Timestamp.now())
        if state == "defasado":
            continue
        available_reports.append((meta, title, period, state, freshness_label, recommended_use))

    if not available_reports:
        st.info("Nenhum relatório externo está dentro da janela editorial. A seção será retomada quando houver material recente.")
        return

    cols = st.columns(len(available_reports), gap="large")
    for col, (meta, title, period, state, freshness_label, recommended_use) in zip(cols, available_reports):
        with col:
            collected = str(meta.get("extraido_em") or "")[:10]
            collected_date = _parse_reference_date(collected)
            collected_text = collected_date.strftime("%d/%m/%Y") if collected_date is not None else "não informado"
            url = str(meta.get("pdf_url") or meta.get("source_page") or "").strip()
            link = (
                f"<a class='report-link' href='{html.escape(url, quote=True)}' target='_blank' rel='noopener'>Abrir na fonte ↗</a>"
                if url else ""
            )
            st.markdown(
                f"""
                <article class="report-card">
                  <div class="report-card-top"><span>ITAÚ BBA · REFERÊNCIA EXTERNA</span><small class="report-status {state}">{freshness_label}</small></div>
                  <h3>{html.escape(title)}</h3>
                  <p>Período do relatório: <strong>{html.escape(period)}</strong></p>
                  <div class="report-use"><strong>Como usar</strong>{html.escape(recommended_use)}</div>
                  <small>Fonte verificada pelo painel em {collected_text}</small>
                  {link}
                </article>
                """,
                unsafe_allow_html=True,
            )

    with st.expander("Metodologia, fontes e uso responsável", expanded=False):
        st.markdown(
            """
            - **Dados do painel:** Banco Central, IBGE, Tesouro Nacional, B3 e bases internacionais identificadas em cada seção.
            - **Notícias:** a seleção é automatizada por recência e relevância macro, com acesso direto à fonte original.
            - **Relatórios externos:** materiais com mais de 120 dias são retirados; entre 61 e 120 dias recebem sinal de atenção.
            - **Independência:** opiniões de terceiros não são incorporadas automaticamente ao cenário executivo.
            - **Uso:** conteúdo informativo, sujeito a revisões das fontes e sem caráter de recomendação de investimento.
            """
        )


def _render_full_agenda_legacy() -> None:
    try:
        df = carregar_agenda_releases_csv(AGENDA_RELEASES_CSV)
        if df is None or df.empty:
            st.info("A agenda ainda não está disponível.")
            return
        df = df.copy()
        df["data"] = pd.to_datetime(df["data"], errors="coerce")
        today = pd.Timestamp.now().normalize()
        df = df[df["data"].between(today, today + pd.Timedelta(days=30))]
        df = df.dropna(subset=["data"]).drop_duplicates(subset=["data", "evento"])
        df = df.sort_values(["data", "regiao", "evento"])
    except Exception:
        st.info("Não foi possível carregar a agenda neste momento.")
        return

    region_map = {"BR": "Brasil", "US": "EUA", "EU": "Europa", "CN": "China"}
    high_terms = r"copom|fomc|infla|ipca|pib|emprego|payroll|ibc-br|política monetária"
    medium_terms = r"produção|varejo|serviços|confiança|comércio|pmi|focus"
    out = pd.DataFrame()
    out["Data"] = df["data"].dt.strftime("%d/%m/%Y")
    out["Região"] = df.get("regiao", "").astype(str).map(region_map).fillna(df.get("regiao", ""))
    out["Evento"] = df.get("evento", "").astype(str)
    out["Hora"] = df.get("hora_local", "").fillna("").astype(str)
    out["Fonte"] = df.get("fonte", "").fillna("").astype(str)

    def _impact(event: str) -> str:
        if re.search(high_terms, event, flags=re.I):
            return "Alto"
        if re.search(medium_terms, event, flags=re.I):
            return "Médio"
        return "Regular"

    out["Impacto potencial"] = out["Evento"].apply(_impact)
    st.dataframe(out, hide_index=True, width="stretch", height=560)
    st.caption("Impacto potencial é uma classificação editorial; não representa previsão de movimento de mercado.")


def render_full_agenda() -> None:
    """Agenda priorizada por impacto, região e conexão com a alocação."""

    try:
        raw = carregar_agenda_releases_csv(AGENDA_RELEASES_CSV)
        agenda = prepare_agenda_events(
            raw,
            today=pd.Timestamp.now(),
            days=30,
        )
    except Exception:
        agenda = pd.DataFrame()

    if agenda.empty:
        st.info("A agenda ainda não está disponível dentro da janela dos próximos 30 dias.")
        return

    def date_label(row: pd.Series, *, compact: bool = False) -> str:
        return format_agenda_date(
            row["data_inicio"],
            row["data_fim"],
            compact=compact,
        )

    def clean_event(event: str) -> str:
        return clean_agenda_event(event)

    high = agenda[agenda["impacto"] == "Alto"].copy()
    candidates = high if not high.empty else agenda
    next_high = candidates.iloc[0]
    priority = high.head(6) if not high.empty else agenda.head(6)
    priority_lenses = [
        build_event_lens(
            clean_event(row["evento"]),
            region=row["regiao"],
            context=row["por_que_importa"],
        )
        for _, row in priority.iterrows()
    ]
    radar_summary = summarize_event_lenses(priority_lenses)
    st.markdown(
        '<section class="agenda-decision-bridge">'
        '<div class="agenda-bridge-copy"><span>MAPA DE TRANSMISSÃO</span>'
        '<h3>Da agenda para as decisões de investimento</h3>'
        '<p>Cada evento mostra as classes mais sensíveis, o canal econômico e os resultados que confirmam ou mudam a leitura atual.</p></div>'
        '<div class="agenda-bridge-metrics">'
        f'<div><span>PRÓXIMO GATILHO</span><strong>{html.escape(date_label(next_high, compact=True))}</strong>'
        f'<small>{html.escape(clean_event(next_high["evento"]))}</small></div>'
        f'<div><span>CONCENTRAÇÃO</span><strong>{html.escape(str(radar_summary["top_theme"]))}</strong>'
        f'<small>{radar_summary["event_count"]} eventos prioritários</small></div>'
        f'<div><span>MAIS SENSÍVEL</span><strong>{html.escape(str(radar_summary["top_asset"]))}</strong>'
        '<small>pela agenda selecionada</small></div></div></section>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="market-coverage">'
        f'<span class="ok">{len(agenda)} eventos verificados nos próximos 30 dias</span>'
        f'<span class="attention">{len(high)} de alto impacto potencial</span>'
        '<span>Reuniões consecutivas aparecem em uma única janela</span>'
        '</div>',
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="content-heading agenda-priority-heading"><h3>Eventos que podem mudar a alocação</h3>'
        '<p>Leitura condicional e informativa: o resultado divulgado importa tanto quanto a direção da surpresa.</p></div>',
        unsafe_allow_html=True,
    )
    cards = []
    for (_, row), event_lens in zip(priority.iterrows(), priority_lenses):
        impact_class = "high" if row["impacto"] == "Alto" else "medium"
        time_text = str(row.get("hora_local") or "").strip()
        meta = f"{row['regiao']} · {row['fonte']}"
        if time_text:
            meta = f"{meta} · {time_text} BRT"
        asset_chips = "".join(
            f'<span>{html.escape(str(asset))}</span>'
            for asset in event_lens["assets"]
        )
        cards.append(
            f'<article class="agenda-priority-card agenda-impact-{impact_class}">'
            f'<div class="agenda-priority-date"><strong>{html.escape(date_label(row, compact=True))}</strong>'
            f'<span>{html.escape(str(row["impacto"]))}</span></div>'
            f'<div class="agenda-priority-body"><div class="agenda-event-meta"><small>{html.escape(meta)}</small>'
            f'<span class="agenda-event-theme">{html.escape(str(event_lens["theme"]))}</span></div>'
            f'<h4>{html.escape(clean_event(row["evento"]))}</h4>'
            f'<p class="agenda-event-why">{html.escape(str(row["por_que_importa"]))}</p>'
            '<div class="agenda-asset-block"><strong>Classes mais sensíveis</strong>'
            f'<div class="agenda-asset-list">{asset_chips}</div></div>'
            '<div class="agenda-transmission"><strong>Canal de transmissão</strong>'
            f'<p>{html.escape(str(event_lens["transmission"]))}</p></div>'
            '<div class="agenda-scenario-grid">'
            '<div class="agenda-scenario confirm"><span>CONFIRMA O CENÁRIO</span>'
            f'<p>{html.escape(str(event_lens["confirms"]))}</p></div>'
            '<div class="agenda-scenario change"><span>MUDA A LEITURA</span>'
            f'<p>{html.escape(str(event_lens["changes"]))}</p></div></div></div></article>'
        )
    st.markdown('<div class="agenda-priority-grid">' + "".join(cards) + "</div>", unsafe_allow_html=True)

    with st.expander("Abrir agenda completa dos próximos 30 dias", expanded=False):
        full = agenda.copy()
        full["Data"] = full.apply(lambda row: date_label(row, compact=True), axis=1)
        full["Evento"] = full["evento"].map(clean_event)
        full["Região"] = full["regiao"]
        full["Hora (Brasília)"] = full["hora_local"].replace("", "—")
        full["Impacto"] = full["impacto"]
        full["Por que importa"] = full["por_que_importa"]
        full["Fonte"] = full["fonte"]
        full_lenses = full.apply(
            lambda row: build_event_lens(
                row["Evento"],
                region=row["Região"],
                context=row["Por que importa"],
            ),
            axis=1,
        )
        full["Tema"] = full_lenses.map(lambda item: item["theme"])
        full["Classes mais sensíveis"] = full_lenses.map(lambda item: " · ".join(item["assets"]))
        st.dataframe(
            full[["Data", "Região", "Evento", "Hora (Brasília)", "Impacto", "Tema", "Classes mais sensíveis", "Por que importa", "Fonte"]],
            hide_index=True,
            width="stretch",
            height=520,
        )
        st.caption(
            "A classificação de impacto é editorial e serve para priorização; não representa previsão de movimento de mercado. "
            "Datas e horários permanecem sujeitos a alteração pelas fontes oficiais."
        )


# =============================================================================
# STREAMLIT - INTERFACE
# =============================================================================


def _legacy_main():
    st.set_page_config(
        page_title="Observatório Macro",
        layout="wide",
    )

    # aplica tema visual global (CSS externo)
    load_theme_css()

       # 🔧 Forçar comportamento “normal” das colunas
    st.markdown(
        """
        <style>
        /* Garante que as colunas não “quebrem” sozinhas para 100% */
        div[data-testid="column"] {
            flex: 1 1 0 !important;
            min-width: 0 !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # 🔌 Modo turbo / offline:
# Não atualizamos mais ANBIMA / DI Futuro B3 em tempo real aqui.
# Os dados vêm do cache salvo em disco, atualizado pelo script
# `atualiza_dados_pesados.py`.
#
# Se em algum momento você quiser voltar a atualizar em tempo real,
# é só restaurar o bloco antigo de `atualizar_dados_externos_cache(chave_dia)`.


    st.title("Observatório Macro")
    st.caption(
        "Painel de conjuntura e inteligência macroeconômica – dados oficiais do IBGE, "
        "BCB e fontes internacionais."
    )

    st.write("---")

    with st.spinner("Buscando dados mais recentes..."):
        df_ativ = get_tabela_atividade(_atividade_cache_key())
        # Cache keys (mtime_ns, size): garante refresh quando CSV muda (job atualiza em disco)
        try:
            st_ = FOCUS_CACHE_FILE.stat()
            _focus_cache_key = (int(getattr(st_, "st_mtime_ns", st_.st_mtime * 1e9)), int(st_.st_size))
        except Exception:
            _focus_cache_key = None

        try:
            st_ = FOCUS_TOP5_CACHE_FILE.stat()
            _focus_top5_cache_key = (int(getattr(st_, "st_mtime_ns", st_.st_mtime * 1e9)), int(st_.st_size))
        except Exception:
            _focus_top5_cache_key = None

        df_focus = get_tabela_focus(_focus_cache_key)
        df_focus_top5 = get_tabela_focus_top5(_focus_top5_cache_key)
        df_selic = get_tabela_selic()
        df_cdi = get_tabela_cdi()
        df_ptax = get_tabela_ptax()
        df_ibov_curto = get_tabela_ibovespa_curto()
        df_di_fut = get_tabela_di_futuro()
        df_hist_di = get_historico_di_futuro()
        try:
            st_ = NOTICIAS_CSV.stat()
            _news_cache_key = (int(getattr(st_, "st_mtime_ns", st_.st_mtime * 1e9)), int(st_.st_size))
        except Exception:
            _news_cache_key = None

        df_noticias = get_noticias(_news_cache_key)


    # ==========
    # LAYOUT PRINCIPAL COM TABS
    # ==========
    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
        [
            "📊 Termômetros de Mercado",
            "🏭 Atividade Real",
            "💳 Crédito",
            "📈 Expectativas",
            "📰 Notícias",
            "📄 Resumo de Mercado",
        ]
    )

    with tab1:
        with st.container():
            render_bloco1_observatorio_mercado(
                df_focus=df_focus,
                df_focus_top5=df_focus_top5,
                df_selic=df_selic,
                df_cdi=df_cdi,
                df_ptax=df_ptax,
                df_ibov_curto=df_ibov_curto,
                df_di_fut=df_di_fut,
                df_hist_di=df_hist_di,
            )

    with tab2:
        with st.container():
            render_bloco5_atividade(df_ativ=df_ativ)

    with tab3:
        with st.container():
            render_bloco_credito_condicoes()

    with tab4:
        with st.container():
            render_bloco_expectativas_focus(
                df_focus=df_focus,
                df_focus_top5=df_focus_top5,
            )

        # -----------------------------
        # Agenda macro (releases) — movido para a aba Expectativas
        # -----------------------------
        with st.container():
            st.markdown("### Agenda macro – releases (próximos 30 dias)")

            # Tabela da agenda (CSV offline; sem "Status (job)")
            try:
                df_ag = carregar_agenda_releases_csv(AGENDA_RELEASES_CSV)
                if df_ag is None or df_ag.empty:
                    st.info("Ainda não há agenda disponível (verifique o job de atualização).")
                else:
                    df_view = df_ag.copy()
                    if "data" in df_view.columns:
                        df_view["data"] = pd.to_datetime(df_view["data"], errors="coerce")

                    today = pd.Timestamp.now().normalize()
                    end = today + pd.Timedelta(days=30)
                    df_view = df_view[df_view["data"].notna()].copy()
                    df_view = df_view[(df_view["data"] >= today) & (df_view["data"] <= end)].copy()

                    if df_view.empty:
                        st.info("Sem eventos nos próximos 30 dias no CSV offline.")
                    else:
                        # Display PT-BR (mantém o CSV como está)
                        reg_map = {
                            "BR": "Brasil",
                            "US": "EUA",
                            "EU": "Europa",
                            "CN": "China",
                        }

                        df_view["Data"] = df_view["data"].dt.strftime("%d/%m/%Y")
                        df_view["Região"] = df_view.get("regiao", "").map(reg_map).fillna(df_view.get("regiao", ""))

                        cols = ["Data", "Região", "evento", "hora_local", "fonte"]
                        cols = [c for c in cols if c in df_view.columns]

                        df_view = df_view.sort_values(["data", "regiao", "evento"], ascending=[True, True, True])

                        # Tabela no estilo Íon (mesmo padrão visual dos outros cards/tabelas)
                        st.markdown(
                            """
                            <style>
                            .ion_tbl {
                                width: 100%;
                                box-sizing: border-box;
                                background: linear-gradient(135deg, var(--ion-panel-1), var(--ion-panel-2));
                                border-radius: 14px;
                                border: 1px solid var(--ion-border-soft);
                                overflow: hidden;
                                margin: 0.35rem 0 0.85rem 0;
                            }
                            .ion_tbl table { width: 100%; border-collapse: collapse; background: transparent; }
                            .ion_tbl thead th, .ion_tbl thead th * { color: var(--ion-text-soft) !important; }
                            .ion_tbl tbody td, .ion_tbl tbody td * { color: var(--ion-text-muted) !important; }
                            .ion_tbl th, .ion_tbl td { padding: 10px 12px; border-bottom: 1px solid rgba(255,255,255,0.08); text-align: left; }
                            .ion_tbl tr:hover td { background: rgba(255,255,255,0.03); }
                            </style>
                            """,
                            unsafe_allow_html=True,
                        )

                        df_out = df_view[cols].rename(
                            columns={"evento": "Evento", "hora_local": "Hora", "fonte": "Fonte"}
                        )

                        # Evita 'NaN' aparecer na tabela (hora pode vir vazia no CSV)
                        try:
                            df_out = df_out.fillna("")
                        except Exception:
                            pass
                        st.markdown(
                            f"<div class='ion_tbl'>{df_out.to_html(index=False, escape=True)}</div>",
                            unsafe_allow_html=True,
                        )
            except Exception:
                st.info("Não foi possível carregar a agenda no momento.")

    with tab5:
        with st.container():
            render_bloco_noticias(df_noticias=df_noticias)

    def _call_to_html(txt: str) -> str:
        lines = str(txt or "").splitlines()

        def _is_title(s: str) -> bool:
            s = (s or "").strip()
            if not s:
                return False
            # Evita que itens de lista (ex.: AGENDA) virem "título" quando estão em caixa alta.
            if s.startswith("-"):
                return False
            return (s == s.upper()) and (len(s) <= 80)

        # Importante: não usar 'white-space: pre-wrap' aqui.
        # O HTML final contém '\n' entre tags e também '<br>' por linha;
        # com pre-wrap isso vira espaçamento duplo (linha em branco entre itens).
        out = ["<div style=\"line-height: 1.35; color: var(--ion-text-muted);\">"]
        for raw in lines:
            line = (raw or "").rstrip()
            if not line.strip():
                out.append("<br>")
                continue
            if _is_title(line.strip()):
                out.append(
                    f"<br><strong style=\"color: var(--ion-text-soft);\">{html.escape(line.strip())}</strong><br>"
                )
            else:
                out.append(f"{html.escape(line)}<br>")
        out.append("</div>")
        return "".join(out)

    with tab6:
        with st.container():
            st.subheader("Resumo de Mercado (PDF)")

            # -----------------------------
            # Resumo de mercado (PDF offline — Itaú BBA)
            # -----------------------------
            try:
                resumo_pdf = ""
                if ITAU_BBA_RESUMO_MERCADO_TXT.exists() and ITAU_BBA_RESUMO_MERCADO_TXT.stat().st_size > 0:
                    resumo_pdf = ITAU_BBA_RESUMO_MERCADO_TXT.read_text(encoding="utf-8")
                elif ITAU_BBA_CENARIO_BR_RESUMO_TXT.exists() and ITAU_BBA_CENARIO_BR_RESUMO_TXT.stat().st_size > 0:
                    resumo_pdf = ITAU_BBA_CENARIO_BR_RESUMO_TXT.read_text(encoding="utf-8")

                if resumo_pdf:
                    st.markdown("### Resumo de mercado (Itaú BBA)")

                    # tenta mostrar a data de extração (se meta existir)
                    try:
                        meta_path = ITAU_BBA_RESUMO_MERCADO_META_JSON if ITAU_BBA_RESUMO_MERCADO_META_JSON.exists() else ITAU_BBA_CENARIO_BR_META_JSON
                        if meta_path.exists() and meta_path.stat().st_size > 0:
                            meta = json.loads(meta_path.read_text(encoding="utf-8"))

                            head_parts = []
                            if isinstance(meta, dict):
                                ge = str(meta.get("gerado_em") or meta.get("extraido_em") or "").strip()
                                if ge:
                                    head_parts.append(f"atualizado em {ge}")

                                # no meta consolidado, mostramos se os dois insumos existem
                                inputs = meta.get("inputs") if isinstance(meta.get("inputs"), dict) else None
                                if inputs:
                                    ok_c = bool(inputs.get("cenario_brasil", {}).get("ok"))
                                    ok_m = bool(inputs.get("macro_visao", {}).get("ok"))
                                    head_parts.append(f"Cenário Brasil={'ok' if ok_c else 'off'}")
                                    head_parts.append(f"Macro Visão={'ok' if ok_m else 'off'}")
                            if head_parts:
                                st.caption(" · ".join(head_parts))
                    except Exception:
                        pass

                    st.markdown(resumo_pdf)

                    try:
                        with st.expander("Ver texto completo extraído dos PDFs", expanded=False):
                            if ITAU_BBA_CENARIO_BR_TEXTO_TXT.exists() and ITAU_BBA_CENARIO_BR_TEXTO_TXT.stat().st_size > 0:
                                st.markdown("**Cenário Brasil**")
                                st.text(ITAU_BBA_CENARIO_BR_TEXTO_TXT.read_text(encoding="utf-8"))
                            if ITAU_BBA_MACRO_VISAO_TEXTO_TXT.exists() and ITAU_BBA_MACRO_VISAO_TEXTO_TXT.stat().st_size > 0:
                                st.markdown("**Macro Visão**")
                                st.text(ITAU_BBA_MACRO_VISAO_TEXTO_TXT.read_text(encoding="utf-8"))
                    except Exception:
                        pass
                else:
                    st.info(
                        "Resumo de mercado (Itaú BBA) ainda não disponível. "
                        "Rode o job de atualização com TESOURO_ALLOW_NETWORK=1 para baixar o PDF e gerar o resumo."
                    )
            except Exception:
                st.info("Não foi possível carregar o resumo de mercado (PDF) no momento.")

            with st.expander("Ver Call Semanal (legado)", expanded=False):
                try:
                    texto_call = None
                    try:
                        if WEEKLY_CALL_TXT.exists() and WEEKLY_CALL_TXT.stat().st_size > 0:
                            texto_call = WEEKLY_CALL_TXT.read_text(encoding="utf-8")
                    except Exception:
                        texto_call = None

                    if not texto_call:
                        dados = coletar_dados_weekly_call()
                        texto_call = gerar_weekly_call(dados)
                except Exception:
                    texto_call = (
                        "Não foi possível gerar o Call Semanal no momento. "
                        "Verifique se os CSVs do projeto estão atualizados e tente novamente."
                    )

                # Renderiza preservando quebras e com espaçamento/títulos legíveis
                st.markdown(_call_to_html(texto_call), unsafe_allow_html=True)

    st.write("---")
    st.caption(
        "Atualize os dados recarregando a página ou rodando novamente "
        "`streamlit run indicadores_macro_br.py`."
    )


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
    """Navega com rerun seletivo para renderizar somente a área aberta."""
    selected = st.segmented_control(
        label,
        options,
        default=options[0],
        selection_mode="single",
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
    render_app_header()

    daily_digest = None
    weekly_digest = None
    primary_page = _segmented_navigation(
        "Navegação principal",
        ["Hoje", "Brasil", "Investimentos", "Radar", "Conteúdo", "Dados & Fontes"],
        key="primary_navigation",
    )

    if primary_page == "Hoje":
        render_visao_geral(digest=daily_digest)

    elif primary_page == "Brasil":
        render_section_intro(
            "CENÁRIO BRASIL",
            "Da economia aos ativos domésticos",
            "Mercados, atividade, crédito e expectativas reunidos em uma leitura única do ciclo brasileiro.",
        )
        brasil_page = _segmented_navigation(
            "Seções do cenário Brasil",
            ["Mercados", "Atividade", "Crédito", "Expectativas"],
            key="brasil_navigation",
        )

        if brasil_page == "Mercados":
            with st.spinner("Carregando mercados e juros..."):
                df_focus, df_focus_top5 = _load_focus_inputs()
                df_selic = get_tabela_selic()
                df_cdi = get_tabela_cdi()
                df_ptax = get_tabela_ptax()
                df_ibov_curto = get_tabela_ibovespa_curto()
                df_di_fut = get_tabela_di_futuro()
                df_hist_di = get_historico_di_futuro()
            render_bloco1_observatorio_mercado(
                df_focus=df_focus,
                df_focus_top5=df_focus_top5,
                df_selic=df_selic,
                df_cdi=df_cdi,
                df_ptax=df_ptax,
                df_ibov_curto=df_ibov_curto,
                df_di_fut=df_di_fut,
                df_hist_di=df_hist_di,
            )
            render_indicator_guide("mercados")

        elif brasil_page == "Atividade":
            with st.spinner("Carregando indicadores de atividade..."):
                df_ativ = get_tabela_atividade(_atividade_cache_key())
            render_bloco5_atividade(df_ativ=df_ativ)
            render_indicator_guide("atividade")

        elif brasil_page == "Crédito":
            render_bloco_credito_condicoes()
            render_indicator_guide("credito")

        else:
            with st.spinner("Carregando expectativas de mercado..."):
                df_focus, df_focus_top5 = _load_focus_inputs()
            render_bloco_expectativas_focus(df_focus=df_focus, df_focus_top5=df_focus_top5)
            render_indicator_guide("expectativas")

    elif primary_page == "Investimentos":
        render_section_intro(
            "CENÁRIO E ALOCAÇÃO",
            "O que o ambiente favorece — e onde pede cautela",
            "Leitura automática por classe de ativo, com horizonte, confiança e os riscos capazes de mudar a tese.",
        )
        overview = _overview_data()
        render_investment_impacts(digest=daily_digest, compact=False, data=overview)
        st.markdown(
            "<div class='editorial-note'><strong>Uso responsável.</strong> Esta matriz organiza relações entre cenário e classes de ativos. "
            "Ela não considera perfil, objetivos, patrimônio ou suitability de nenhum cliente.</div>",
            unsafe_allow_html=True,
        )

    elif primary_page == "Radar":
        render_section_intro(
            "PRÓXIMOS CATALISADORES",
            "O que pode mudar o cenário",
            "Agenda de divulgações, decisões de política monetária e riscos monitorados pela leitura editorial.",
        )
        radar_page = _segmented_navigation(
            "Seções do radar",
            ["Agenda macro", "Riscos monitorados"],
            key="radar_navigation",
        )
        if radar_page == "Agenda macro":
            render_full_agenda()
        else:
            render_digest_risks(daily_digest, _overview_data())

    elif primary_page == "Conteúdo":
        render_section_intro(
            "INTELIGÊNCIA EDITORIAL",
            "Do fato ao impacto nos investimentos",
            "Briefings automáticos que conectam fatos recentes a cenário, classes sensíveis e sinais verificáveis.",
        )
        content_page = _segmented_navigation(
            "Período da leitura editorial",
            ["Briefing atual", "Panorama da semana"],
            key="content_navigation",
        )
        df_noticias = _load_news_input()
        if content_page == "Briefing atual":
            render_editorial_digest(
                daily_digest,
                df_noticias,
                fallback_days=3,
                fallback_limit=4,
                fallback_title="Sinais recentes que importam",
            )
        else:
            render_editorial_digest(
                weekly_digest,
                df_noticias,
                fallback_days=7,
                fallback_limit=6,
                fallback_title="Panorama macro da semana",
            )

    else:
        render_section_intro(
            "CENTRAL DE CONFIANÇA",
            "Transparência que protege a análise",
            "Veja a saúde das bases, entenda a função de cada fonte e acompanhe as regras que autorizam uma informação a entrar no cenário.",
        )
        data_page = _segmented_navigation(
            "Navegação da central de confiança",
            ["Saúde dos dados", "Catálogo de fontes", "Metodologia"],
            key="data_quality_navigation",
        )
        render_data_quality(_overview_data(), data_page)

    st.markdown(
        """
        <footer class="app-footer">
          <div><strong>Observatório Macro</strong><span>Dados oficiais, leitura independente.</span></div>
          <span>Conteúdo informativo · sem recomendação de investimento</span>
        </footer>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
