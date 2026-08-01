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
   …103706 tokens truncated…mpo real,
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
            "TRANSPARÊNCIA",
            "Dados, fontes e metodologia",
            "Acompanhe a cadência das bases e entenda quais informações podem ou não entrar na leitura executiva.",
        )
        render_data_quality(_overview_data())
        render_sources_methodology()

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

