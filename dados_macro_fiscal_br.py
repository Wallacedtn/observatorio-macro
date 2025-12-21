from __future__ import annotations

from dataclasses import dataclass

import logging
import datetime as dt
from io import BytesIO
from typing import Optional, Tuple
import pandas as pd
import requests
from pathlib import Path

logger = logging.getLogger(__name__)

# Caminho base e CSV da Dívida Bruta
BASE_DIR = Path(__file__).parent
CSV_DIVIDA_BRUTA = BASE_DIR / "data" / "fiscal" / "divida_bruta_pct_pib.csv"

# CSV do IBC-Br (atividade) – gerado offline por `atualiza_dados_pesados.py`
CSV_IBCBR = BASE_DIR / "data" / "atividade" / "ibcbr.csv"

# CSV do Resultado Primário – Governo Central (R$ bi nominais)
CSV_RESULTADO_PRIMARIO = BASE_DIR / "data" / "fiscal" / "resultado_primario_gc_bi.csv"

# CSVs adicionais (offline-first) usados no runtime do dashboard
CSV_PNAD_DESEMPREGO = BASE_DIR / "data" / "mercado_trabalho" / "pnad_desemprego.csv"
CSV_RECEITA_LIQUIDA = BASE_DIR / "data" / "fiscal" / "receita_liquida_gc_bi.csv"
CSV_DESPESA_TOTAL = BASE_DIR / "data" / "fiscal" / "despesa_total_gc_bi.csv"


# =============================================================================
# Dataclass principal – aqui vão morar IBC-Br, desemprego, dívida, etc.
# Por enquanto só vamos preencher IBC-Br.
# =============================================================================
@dataclass
class DadosMacroFiscalBr:
    # ----- Atividade -----
    ibcbr_nivel: Optional[float] = None           # nível atual (série SA)
    ibcbr_var_mom: Optional[float] = None         # var. m/m dessaz. (%)
    ibcbr_var_aa: Optional[float] = None          # var. a/a (%), série sem ajuste
    ibcbr_referencia: Optional[str] = None        # "mm/aaaa"
    ibcbr_var_3m_dessaz: Optional[float] = None   # var. 3m acumulada, série SA (%)

    # ----- Confiança / mercado de trabalho (placeholders por enquanto) -----
    confianca_industria: Optional[float] = None
    confianca_industria_delta: Optional[float] = None
    confianca_industria_referencia: Optional[str] = None

    desemprego_pnad: Optional[float] = None
    desemprego_delta_pp_12m: Optional[float] = None
    desemprego_pnad_12m_atras: Optional[float] = None
    desemprego_pnad_24m_atras: Optional[float] = None
    desemprego_pnad_referencia: Optional[str] = None


    # ----- Risco país -----
    cds_5y: Optional[float] = None               # pontos-base
    cds_5y_delta_pb_12m: Optional[float] = None  # variação em 12m

    # ----- Fiscal / setor externo -----
    divida_bruta_pct_pib: Optional[float] = None           # nível atual (% PIB)
    divida_bruta_delta_pp_12m: Optional[float] = None      # (agora) variação m/m em p.p.
    divida_bruta_pct_pib_12m_atras: Optional[float] = None # nível há 12m
    divida_bruta_pct_pib_24m_atras: Optional[float] = None # nível há 24m
    divida_bruta_referencia: Optional[str] = None          # "mm/aaaa"

    # ----- Resultado Primário – Governo Central (valores nominais) -----
    primario_mes_real_bi: Optional[float] = None            # mês, R$ bi NOMINAIS
    primario_mes_delta_real_bi_aa: Optional[float] = None   # delta vs mesmo mês a/a, R$ bi
    receita_real_var_aa_pct: Optional[float] = None         # var nominal a/a (%) do primário do mês
    despesa_real_var_aa_pct: Optional[float] = None         # reservado p/ futuro
    primario_ano_real_bi: Optional[float] = None            # acumulado no ano até o mês (R$ bi)
    primario_ano_real_bi_prev: Optional[float] = None       # saldo 12m nominal 12m a
    primario_referencia: Optional[str] = None               # ex.: "10/2025"


    # ----- Receita e despesa do Governo Central (nominais) -----
    receita_mes_bi: Optional[float] = None
    receita_mes_delta_bi_aa: Optional[float] = None
    receita_mes_var_aa_pct: Optional[float] = None

    despesa_mes_bi: Optional[float] = None
    despesa_mes_delta_bi_aa: Optional[float] = None
    despesa_mes_var_aa_pct: Optional[float] = None


    balanca_12m_usd_bi: Optional[float] = None
    balanca_delta_usd_bi_12m: Optional[float] = None


# =============================================================================
# Helpers para BCB / SGS
# =============================================================================
def _baixar_serie_sgs_json(codigo: int, n_ultimos: int = 24) -> pd.DataFrame:
    """
    Baixa a série SGS em JSON e devolve apenas os N últimos registros.

    Usa o endpoint padrão:
      https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json
    e faz o "tail" no pandas.
    """
    url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json"

    resp = requests.get(url, timeout=10)
    resp.raise_for_status()
    data = resp.json()

    df = pd.DataFrame(data)
    if df.empty:
        raise ValueError(f"Série SGS {codigo} retornou vazio.")

    # data vem em dd/mm/aaaa, valor vem como string com vírgula
    df["data"] = pd.to_datetime(df["data"], format="%d/%m/%Y")
    df["valor"] = df["valor"].str.replace(",", ".", regex=False).astype(float)

    # ordena cronologicamente e pega só os N últimos
    df = df.sort_values("data").tail(n_ultimos).reset_index(drop=True)
    return df


def _carregar_ibcbr_csv_offline(n_ultimos: int = 180) -> pd.DataFrame:
    """Carrega IBC-Br do CSV local (offline-first).

    Espera colunas: `data`, `valor`.
    O CSV é atualizado pelo job/script `atualiza_dados_pesados.py`.
    """
    if not CSV_IBCBR.exists():
        return pd.DataFrame()

    df = pd.read_csv(CSV_IBCBR)
    if df is None or df.empty:
        return pd.DataFrame()

    if "data" not in df.columns or "valor" not in df.columns:
        raise ValueError(
            f"IBC-Br CSV inválido em {CSV_IBCBR} (esperado colunas 'data' e 'valor')."
        )

    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    df = df.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)

    if n_ultimos and len(df) > n_ultimos:
        df = df.tail(n_ultimos).reset_index(drop=True)

    return df

def atualizar_divida_bruta_csv(n_ultimos: int = 240) -> pd.DataFrame:
    """
    Baixa a série de Dívida Bruta GG (% PIB) do SGS
    e atualiza o CSV usado pelo painel.

    Arquivo gerado:
      data/fiscal/divida_bruta_pct_pib.csv
    """
    codigo_divida = 13762  # DBGG (% PIB)

    df = _baixar_serie_sgs_json(codigo_divida, n_ultimos=n_ultimos)

    # garante diretório
    CSV_DIVIDA_BRUTA.parent.mkdir(parents=True, exist_ok=True)

    df.to_csv(CSV_DIVIDA_BRUTA, index=False)

    logger.info(
        "CSV de Dívida Bruta GG atualizado (%d linhas) em %s",
        len(df),
        CSV_DIVIDA_BRUTA,
    )

    return df

def atualizar_resultado_primario_csv() -> pd.DataFrame:
    """
    Baixa a série de Resultado Primário do Governo Central (10.04.1),
    trata e atualiza o CSV usado pelo painel.

    Arquivo gerado:
      data/fiscal/resultado_primario_gc_bi.csv
    """
    df = _baixar_resultado_primario_df()
    if df is None or df.empty:
        raise RuntimeError("Não foi possível atualizar o CSV de Resultado Primário.")

    CSV_RESULTADO_PRIMARIO.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(CSV_RESULTADO_PRIMARIO, index=False)

    logger.info(
        "CSV de Resultado Primário GC atualizado (%d linhas) em %s",
        len(df),
        CSV_RESULTADO_PRIMARIO,
    )

    return df


def _carregar_ibcbr() -> tuple[
    Optional[float],
    Optional[float],
    Optional[str],
    Optional[float],
    Optional[float],
]:
    """
    IBC-Br:

    - nível atual + m/m  -> série COM ajuste sazonal (SGS 24364)
    - variação 3m (dessaz.) -> também na série SA
    - variação a/a -> série SEM ajuste sazonal (SGS 24363)

    Versão offline-first:
    - 1ª tentativa: ler `data/atividade/ibcbr.csv` (atualizado offline pelo script);
    - Fallback: baixar do SGS via API (quando o CSV não existir).
    """
    # 1) tenta usar o CSV local (evita depender da API do BCB no runtime)
    try:
        df_off = _carregar_ibcbr_csv_offline(n_ultimos=180)
    except Exception as exc:  # noqa: BLE001
        logger.warning("IBC-Br: falha ao ler CSV local (%s): %s", CSV_IBCBR, exc)
        df_off = pd.DataFrame()

    if not df_off.empty and len(df_off) >= 2:
        df_sa = df_off.sort_values("data").reset_index(drop=True)

        ultimo_sa = df_sa.iloc[-1]
        penultimo_sa = df_sa.iloc[-2]

        nivel_sa = float(ultimo_sa["valor"])
        var_mom = (nivel_sa / float(penultimo_sa["valor"]) - 1.0) * 100.0
        data_ref = pd.to_datetime(ultimo_sa["data"])
        ref_str = data_ref.strftime("%m/%Y")

        # variação 3m (acumulada) usando o valor do mesmo mês de 3m atrás
        data_3m = data_ref - pd.DateOffset(months=3)
        mask_3m = (df_sa["data"].dt.year == data_3m.year) & (
            df_sa["data"].dt.month == data_3m.month
        )
        df_3m = df_sa.loc[mask_3m]
        if df_3m.empty:
            var_3m = None
        else:
            valor_3m = float(df_3m.iloc[-1]["valor"])
            var_3m = (nivel_sa / valor_3m - 1.0) * 100.0

        # variação a/a (mesmo mês do ano anterior)
        data_aa = data_ref - pd.DateOffset(years=1)
        mask_aa = (df_sa["data"].dt.year == data_aa.year) & (
            df_sa["data"].dt.month == data_aa.month
        )
        df_aa = df_sa.loc[mask_aa]
        if df_aa.empty:
            var_aa = None
        else:
            valor_aa = float(df_aa.iloc[-1]["valor"])
            var_aa = (nivel_sa / valor_aa - 1.0) * 100.0

        return nivel_sa, var_mom, ref_str, var_aa, var_3m

    # 2) fallback: API SGS (se não existir CSV local)
    codigo_sa = 24364   # IBC-Br dessazonalizado
    codigo_nsa = 24363  # IBC-Br sem ajuste sazonal

    # --- Série dessazonalizada: nível + m/m + 3m ---
    try:
        df_sa = _baixar_serie_sgs_json(codigo_sa, n_ultimos=36)
    except Exception as exc:  # noqa: BLE001
        logger.error("Erro ao baixar IBC-Br SA (24364): %s", exc)
        return None, None, None, None, None

    if len(df_sa) < 2:
        return None, None, None, None, None

    df_sa = df_sa.sort_values("data").reset_index(drop=True)
    ultimo_sa = df_sa.iloc[-1]
    penultimo_sa = df_sa.iloc[-2]

    nivel_sa = float(ultimo_sa["valor"])
    var_mom = (nivel_sa / float(penultimo_sa["valor"]) - 1.0) * 100.0
    data_ref = ultimo_sa["data"]
    ref_str = data_ref.strftime("%m/%Y")

    # variação 3m dessaz. (acumulada nos últimos 3 dados mensais)
    var_3m: Optional[float]
    # tentamos achar o valor da série SA de 3 meses atrás (mesmo mês/ano)
    data_3m = data_ref - pd.DateOffset(months=3)
    mask_3m = (df_sa["data"].dt.year == data_3m.year) & (
        df_sa["data"].dt.month == data_3m.month
    )
    df_3m = df_sa.loc[mask_3m]
    if df_3m.empty:
        var_3m = None
    else:
        valor_3m = float(df_3m.iloc[-1]["valor"])
        var_3m = (nivel_sa / valor_3m - 1.0) * 100.0

    # --- Série sem ajuste: variação a/a ---
    try:
        df_nsa = _baixar_serie_sgs_json(codigo_nsa, n_ultimos=120)
    except Exception as exc:  # noqa: BLE001
        logger.error("Erro ao baixar IBC-Br sem ajuste (24363): %s", exc)
        return nivel_sa, var_mom, ref_str, None, var_3m

    df_nsa = df_nsa.sort_values("data").reset_index(drop=True)

    # valor atual na série sem ajuste (mesmo mês/ano da ref)
    mask_atual = (df_nsa["data"].dt.year == data_ref.year) & (
        df_nsa["data"].dt.month == data_ref.month
    )
    df_atual = df_nsa.loc[mask_atual]

    # valor do mesmo mês do ano anterior
    mask_aa = (df_nsa["data"].dt.year == data_ref.year - 1) & (
        df_nsa["data"].dt.month == data_ref.month
    )
    df_aa = df_nsa.loc[mask_aa]

    if df_atual.empty or df_aa.empty:
        var_aa = None
    else:
        valor_atual = float(df_atual.iloc[-1]["valor"])
        valor_aa = float(df_aa.iloc[-1]["valor"])
        var_aa = (valor_atual / valor_aa - 1.0) * 100.0

    return nivel_sa, var_mom, ref_str, var_aa, var_3m


def _carregar_divida_bruta() -> tuple[
    Optional[float], Optional[float], Optional[float], Optional[float], Optional[str]
]:
    """
    Dívida Bruta do Governo Geral (% do PIB):

    - nível (último dado disponível)
    - variação m/m em p.p.  (mês contra mês anterior)
    - nível há 12 meses
    - nível há 24 meses
    - referência 'mm/aaaa'

    Versão offline-first:
    - 1ª tentativa: ler CSV_DIVIDA_BRUTA (gerado pelo job diário);
    - Fallback: baixar da API SGS e (opcionalmente) regravar o CSV.
    """
    codigo_divida = 13762  # DBGG (% PIB)

    # 1) tenta usar o CSV local
    df: Optional[pd.DataFrame] = None
    try:
        if CSV_DIVIDA_BRUTA.exists():
            df = pd.read_csv(CSV_DIVIDA_BRUTA)

            # normaliza tipos
            if "data" in df.columns:
                df["data"] = pd.to_datetime(df["data"], errors="coerce")
            if "valor" in df.columns:
                df["valor"] = pd.to_numeric(df["valor"], errors="coerce")

            df = (
                df.dropna(subset=["data", "valor"])
                  .sort_values("data")
                  .reset_index(drop=True)
            )
    except Exception as exc:
        logger.warning(
            "Erro ao ler CSV de Dívida Bruta (%s): %s",
            CSV_DIVIDA_BRUTA,
            exc,
        )
        df = None

    # 2) se não deu pra usar o CSV, cai para a API SGS (fallback)
    if df is None or df.empty:
        try:
            df = _baixar_serie_sgs_json(codigo_divida, n_ultimos=240)
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "Erro ao baixar Dívida Bruta GG (SGS %s): %s",
                codigo_divida,
                exc,
            )
            return None, None, None, None, None

        # tenta salvar de volta no CSV, mas sem travar se der erro
        try:
            CSV_DIVIDA_BRUTA.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(CSV_DIVIDA_BRUTA, index=False)
        except Exception as exc:
            logger.warning(
                "Não consegui atualizar CSV de Dívida Bruta em %s: %s",
                CSV_DIVIDA_BRUTA,
                exc,
            )

    # a partir daqui, df deve estar ok
    if df is None or len(df) < 2:
        return None, None, None, None, None

    df = df.sort_values("data").reset_index(drop=True)

    ultimo = df.iloc[-1]
    penultimo = df.iloc[-2]

    data_ult = ultimo["data"]
    nivel = float(ultimo["valor"])
    ref_str = data_ult.strftime("%m/%Y")

    # variação m/m em p.p. (mês contra mês anterior)
    delta_mom = nivel - float(penultimo["valor"])

    ano_ref = data_ult.year
    mes_ref = data_ult.month

    # mesmo mês de 12 meses atrás
    mask_12m = (df["data"].dt.year == ano_ref - 1) & (df["data"].dt.month == mes_ref)
    df_12m = df.loc[mask_12m]

    # mesmo mês de 24 meses atrás
    mask_24m = (df["data"].dt.year == ano_ref - 2) & (df["data"].dt.month == mes_ref)
    df_24m = df.loc[mask_24m]

    nivel_12m = float(df_12m.iloc[-1]["valor"]) if not df_12m.empty else None
    nivel_24m = float(df_24m.iloc[-1]["valor"]) if not df_24m.empty else None

    return nivel, delta_mom, nivel_12m, nivel_24m, ref_str


def _carregar_desemprego_pnad() -> tuple[
    Optional[float],
    Optional[float],
    Optional[float],
    Optional[float],
    Optional[str],
]:
    """
    Desemprego – PNAD Contínua (tabela 6381 / SIDRA).

    Retorna:
    - taxa_atual (%)
    - delta_pp_aa  (atual - mesmo trimestre móvel do ano anterior, em p.p.)
    - taxa_12m     (mesmo trimestre móvel, 1 ano atrás)
    - taxa_24m     (mesmo trimestre móvel, 2 anos atrás)
    - referencia   (string para badge, ex.: 'TRI ATÉ OUT/2025')
    """
    df = _carregar_pnad_desemprego_offline_first()

    if df.empty:
        return None, None, None, None, None

    ultimo = df.iloc[-1]
    taxa_atual = float(ultimo["valor"])
    ano_atual = int(ultimo["ano"])
    tri_atual = str(ultimo["tri_key"])

    # --- buscar o mesmo trimestre móvel 12m atrás (ano-1) ---
    linha_12m = df[(df["ano"] == ano_atual - 1) & (df["tri_key"] == tri_atual)]
    taxa_12m = float(linha_12m.iloc[-1]["valor"]) if not linha_12m.empty else None

    # --- buscar o mesmo trimestre móvel 24m atrás (ano-2) ---
    linha_24m = df[(df["ano"] == ano_atual - 2) & (df["tri_key"] == tri_atual)]
    taxa_24m = float(linha_24m.iloc[-1]["valor"]) if not linha_24m.empty else None

    # delta em p.p. versus mesmo trimestre do ano anterior
    delta_pp_aa: Optional[float] = None
    if taxa_12m is not None:
        delta_pp_aa = round(taxa_atual - taxa_12m, 2)

    # Badge estilo "TRI ATÉ OUT/2025"
    try:
        partes_tri = tri_atual.split("-")  # ex.: ['ago', 'set', 'out']
        ult_mes = partes_tri[-1].lower()
        mapa_mes = {
            "jan": "JAN", "fev": "FEV", "mar": "MAR", "abr": "ABR",
            "mai": "MAI", "jun": "JUN", "jul": "JUL", "ago": "AGO",
            "set": "SET", "out": "OUT", "nov": "NOV", "dez": "DEZ",
        }
        mes_fmt = mapa_mes.get(ult_mes, ult_mes.upper())
        referencia = f"TRI ATÉ {mes_fmt}/{ano_atual}"
    except Exception:  # se der qualquer BO, usa o texto original
        referencia = str(ultimo["periodo_label"])

    return taxa_atual, delta_pp_aa, taxa_12m, taxa_24m, referencia


URL_TESOURO_RESULTADO_PRIMARIO = (
    "https://series-temporais-externo-frontend.tesouro.gov.br/"
    "backend-series-temporais/rest/Public/SerieGrafico/Download/8055"
)

URL_TESOURO_RECEITA_LIQ = (
    "https://series-temporais-externo-frontend.tesouro.gov.br/"
    "backend-series-temporais/rest/Public/SerieGrafico/Download/7960"
)

URL_TESOURO_DESPESA_TOTAL = (
    "https://series-temporais-externo-frontend.tesouro.gov.br/"
    "backend-series-temporais/rest/Public/SerieGrafico/Download/7970"
)

PNAD_TAXA_DESOCUPACAO_URL = (
    "https://apisidra.ibge.gov.br/values/"
    "t/6381/n1/1/v/4099/p/all/d/v4099%201?formato=json"
)


def _baixar_pnad_desemprego_df() -> Optional[pd.DataFrame]:
    """Baixa a PNAD (taxa de desocupação) e normaliza em um DataFrame.

    Retorna colunas:
      - periodo_label
      - periodo_codigo
      - ano
      - tri_key
      - valor
    """
    try:
        resp = requests.get(PNAD_TAXA_DESOCUPACAO_URL, timeout=30)
        resp.raise_for_status()
        dados = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.error("Erro ao baixar PNAD (tabela 6381): %s", exc)
        return None

    if not dados or len(dados) < 2:
        return None

    df = pd.DataFrame(dados[1:])
    if df.empty:
        return None

    # Valor da variável vem na coluna 'V' (string com vírgula)
    df["valor"] = pd.to_numeric(
        df["V"].astype(str).str.replace(",", ".", regex=False),
        errors="coerce",
    )

    df["periodo_label"] = df["D3N"].astype(str)
    df["periodo_codigo"] = pd.to_numeric(df["D3C"], errors="coerce")

    # Ano = últimos 4 caracteres do label
    df["ano"] = pd.to_numeric(df["periodo_label"].str[-4:], errors="coerce")
    # "chave" do trimestre (sem o ano), ex.: 'ago-set-out'
    df["tri_key"] = df["periodo_label"].str[:-5].str.strip()

    df = (
        df[["periodo_label", "periodo_codigo", "ano", "tri_key", "valor"]]
        .dropna(subset=["periodo_label", "periodo_codigo", "ano", "valor"])
        .sort_values(["ano", "periodo_codigo"])
        .reset_index(drop=True)
    )
    return df


def _carregar_pnad_desemprego_csv_offline() -> pd.DataFrame:
    """Carrega PNAD desemprego do CSV local (se existir)."""
    if not CSV_PNAD_DESEMPREGO.exists():
        return pd.DataFrame()

    df = pd.read_csv(CSV_PNAD_DESEMPREGO)
    if df is None or df.empty:
        return pd.DataFrame()

    for col in ["periodo_label", "tri_key"]:
        if col in df.columns:
            df[col] = df[col].astype(str)

    for col in ["periodo_codigo", "ano", "valor"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    obrigatorias = {"periodo_label", "periodo_codigo", "ano", "valor"}
    if not obrigatorias.issubset(set(df.columns)):
        raise ValueError(
            f"PNAD CSV inválido em {CSV_PNAD_DESEMPREGO} (esperado colunas {sorted(obrigatorias)})."
        )

    if "tri_key" not in df.columns:
        df["tri_key"] = df["periodo_label"].str[:-5].str.strip()

    df = (
        df.dropna(subset=["periodo_label", "periodo_codigo", "ano", "valor"])
        .sort_values(["ano", "periodo_codigo"])
        .reset_index(drop=True)
    )
    return df


def _carregar_pnad_desemprego_offline_first() -> pd.DataFrame:
    """Offline-first para PNAD: tenta CSV; se falhar, baixa e atualiza o CSV."""
    try:
        df = _carregar_pnad_desemprego_csv_offline()
        if not df.empty:
            return df
    except Exception as exc:  # noqa: BLE001
        logger.warning("PNAD: falha ao ler CSV local (%s): %s", CSV_PNAD_DESEMPREGO, exc)

    df_online = _baixar_pnad_desemprego_df()
    if df_online is None or df_online.empty:
        return pd.DataFrame()

    try:
        CSV_PNAD_DESEMPREGO.parent.mkdir(parents=True, exist_ok=True)
        df_online.to_csv(CSV_PNAD_DESEMPREGO, index=False)
    except Exception as exc:  # noqa: BLE001
        logger.warning("PNAD: não consegui atualizar CSV em %s: %s", CSV_PNAD_DESEMPREGO, exc)

    return df_online


def atualizar_pnad_desemprego_csv() -> pd.DataFrame:
    """Atualiza o CSV offline da taxa de desocupação (PNAD) em data/mercado_trabalho/."""
    df = _baixar_pnad_desemprego_df()
    if df is None or df.empty:
        raise RuntimeError("Não foi possível atualizar o CSV de desemprego (PNAD).")

    CSV_PNAD_DESEMPREGO.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(CSV_PNAD_DESEMPREGO, index=False)
    logger.info("CSV de desemprego (PNAD) atualizado (%d linhas) em %s", len(df), CSV_PNAD_DESEMPREGO)
    return df


def _baixar_serie_tesouro_mensal_bi(url: str) -> Optional[pd.DataFrame]:
    """Baixa uma série mensal do Tesouro e normaliza em colunas ['data', 'valor_bi']."""
    try:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        logger.error("Erro ao baixar série do Tesouro (%s): %s", url, exc)
        return None

    try:
        df_raw = pd.read_csv(
            BytesIO(resp.content),
            sep=None,
            engine="python",
            encoding="latin-1",
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("Erro ao ler CSV do Tesouro (%s): %s", url, exc)
        return None

    if df_raw.empty or df_raw.shape[1] < 2:
        return None

    col_data = df_raw.columns[0]
    col_val = df_raw.columns[1]

    df = df_raw[[col_data, col_val]].copy()
    df.columns = ["data", "valor_milhoes"]

    df["data"] = pd.to_datetime(
        df["data"].astype(str).str.strip(),
        dayfirst=True,
        errors="coerce",
    )
    df["valor_milhoes"] = pd.to_numeric(
        df["valor_milhoes"].astype(str)
        .str.replace(".", "", regex=False)
        .str.replace(",", ".", regex=False),
        errors="coerce",
    )

    df = df.dropna(subset=["data", "valor_milhoes"]).sort_values("data")
    if df.empty:
        return None

    df["valor_bi"] = df["valor_milhoes"] / 1000.0
    df = df[["data", "valor_bi"]].reset_index(drop=True)
    return df


def _carregar_serie_tesouro_bi_offline_first(url: str, csv_path: Path) -> pd.DataFrame:
    """Offline-first para séries do Tesouro: tenta CSV; se falhar, baixa e atualiza o CSV."""
    if csv_path.exists():
        try:
            df = pd.read_csv(csv_path)
            if df is not None and not df.empty and {"data", "valor_bi"}.issubset(df.columns):
                df["data"] = pd.to_datetime(df["data"], errors="coerce")
                df["valor_bi"] = pd.to_numeric(df["valor_bi"], errors="coerce")
                df = df.dropna(subset=["data", "valor_bi"]).sort_values("data").reset_index(drop=True)
                if not df.empty:
                    return df
        except Exception as exc:  # noqa: BLE001
            logger.warning("Tesouro: falha ao ler CSV local (%s): %s", csv_path, exc)

    df_online = _baixar_serie_tesouro_mensal_bi(url)
    if df_online is None or df_online.empty:
        return pd.DataFrame(columns=["data", "valor_bi"])

    try:
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        df_online.to_csv(csv_path, index=False)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Tesouro: não consegui atualizar CSV em %s: %s", csv_path, exc)

    return df_online


def atualizar_receita_despesa_nominal_csv() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Atualiza os CSVs offline de Receita líquida e Despesa total do Governo Central."""
    df_rec = _baixar_serie_tesouro_mensal_bi(URL_TESOURO_RECEITA_LIQ)
    df_des = _baixar_serie_tesouro_mensal_bi(URL_TESOURO_DESPESA_TOTAL)
    if df_rec is None or df_rec.empty or df_des is None or df_des.empty:
        raise RuntimeError("Não foi possível atualizar Receita/Despesa do Tesouro.")

    CSV_RECEITA_LIQUIDA.parent.mkdir(parents=True, exist_ok=True)
    df_rec.to_csv(CSV_RECEITA_LIQUIDA, index=False)
    df_des.to_csv(CSV_DESPESA_TOTAL, index=False)

    logger.info(
        "CSVs de Receita/Despesa atualizados: %s (%d) | %s (%d)",
        CSV_RECEITA_LIQUIDA,
        len(df_rec),
        CSV_DESPESA_TOTAL,
        len(df_des),
    )
    return df_rec, df_des

def _baixar_resultado_primario_df() -> Optional[pd.DataFrame]:
    """
    Baixa a série 10.04.1 (Resultado Primário GC) do Tesouro,
    faz toda a limpeza e devolve um DataFrame com:

      - data      (datetime64[ns])
      - valor_bi  (R$ bilhões NOMINAIS)

    Esse helper é usado tanto pelo job diário (atualizar CSV)
    quanto pelo loader offline-first.
    """
    try:
        resp = requests.get(URL_TESOURO_RESULTADO_PRIMARIO, timeout=30)
        resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Erro ao baixar série de resultado primário do Tesouro (%s): %s",
            URL_TESOURO_RESULTADO_PRIMARIO,
            exc,
        )
        return None

    try:
        # deixa o pandas descobrir o separador (; , ou tab)
        df_prim = pd.read_csv(
            BytesIO(resp.content),
            sep=None,
            engine="python",
            encoding="latin-1",
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception(
            "Erro ao ler arquivo de resultado primário (CSV Tesouro): %s",
            exc,
        )
        return None

    if df_prim.empty:
        logger.error("CSV do Tesouro veio vazio ou ilegível (resultado primário).")
        return None

    # ---------------------------
    # 2) Seleciona colunas certas (Data / Valor)
    # ---------------------------
    df_prim.columns = [c.strip() for c in df_prim.columns]

    if "Data" not in df_prim.columns or "Valor" not in df_prim.columns:
        logger.error(
            "CSV do Tesouro sem colunas 'Data'/'Valor' (resultado primário): %s",
            list(df_prim.columns),
        )
        return None

    df_prim = df_prim[["Data", "Valor"]].copy()
    df_prim.rename(
        columns={"Data": "data", "Valor": "valor_milhoes"},
        inplace=True,
    )

    # normaliza texto bruto da coluna de valores
    val_raw = df_prim["valor_milhoes"].astype(str).str.strip()

    # trata formato com vírgula/ponto (suporta tanto '36526,68' quanto '36.526,68')
    tem_virgula = val_raw.str.contains(",", regex=False)
    tem_ponto = val_raw.str.contains(r"\.", regex=True)

    # caso 1: tem vírgula e ponto -> típico "36.526,68" (ponto milhar, vírgula decimal)
    mask_milhar = tem_virgula & tem_ponto
    val_norm = val_raw.copy()
    val_norm[mask_milhar] = (
        val_norm[mask_milhar]
        .str.replace(".", "", regex=False)
        .str.replace(",", ".", regex=False)
    )

    # caso 2: só vírgula -> "36526,68" (sem pontuação de milhar)
    mask_so_virgula = tem_virgula & ~tem_ponto
    val_norm[mask_so_virgula] = val_norm[mask_so_virgula].str.replace(
        ",", ".", regex=False
    )

    # demais casos (já com ponto decimal ou número limpo) ficam como estão
    df_prim["valor_milhoes"] = val_norm

    # ---------------------------
    # 3) Converte tipos
    # ---------------------------
    df_prim["data"] = df_prim["data"].astype(str).str.strip()
    df_prim["data"] = pd.to_datetime(
        df_prim["data"],
        format="%d/%m/%Y",
        errors="coerce",
    )

    df_prim["valor_milhoes"] = pd.to_numeric(
        df_prim["valor_milhoes"],
        errors="coerce",
    )

    df_prim = df_prim.dropna(subset=["data", "valor_milhoes"])
    if df_prim.empty:
        logger.error(
            "Após conversão, nenhuma linha válida em data/valor_milhoes (resultado primário)."
        )
        return None

    df_prim = df_prim.sort_values("data").reset_index(drop=True)

    # ---------------------------
    # 4) Converte para R$ bi NOMINAIS
    # ---------------------------
    df_prim["valor_bi"] = df_prim["valor_milhoes"] / 1000.0

    # devolve só o essencial pro resto do código
    return df_prim[["data", "valor_bi"]].copy()


def _carregar_resultado_primario_real_ipea_style() -> Tuple[
    Optional[float],
    Optional[float],
    Optional[float],
    Optional[float],
    Optional[float],
    Optional[float],
    Optional[str],   # 6) mês de referência, ex.: "10/2025"
]:
    """
    Resultado Primário do Governo Central em valores NOMINAIS (R$ bi),
    usando a série 10.04.1 do Tesouro.

    Retorna:
      0) primário do mês em R$ bi (corrente)
      1) delta em R$ bi vs mesmo mês do ano anterior
      2) variação nominal a/a (%) do primário do mês
      3) (reservado para futuro) -> None
      4) acumulado no ano até o mês de ref (R$ bi)  [reuso do campo "12m"]
      5) mesmo acumulado, mas para o ano anterior   [reuso do campo "12m atrás"]
      6) mês de referência (string "mm/aa", ex.: "10/25")
    """

    df: Optional[pd.DataFrame] = None

    # 1) Tenta carregar do CSV local (modo rápido / offline-first)
    try:
        if CSV_RESULTADO_PRIMARIO.exists():
            df = pd.read_csv(CSV_RESULTADO_PRIMARIO)

            # normaliza tipos
            if "data" in df.columns:
                df["data"] = pd.to_datetime(df["data"], errors="coerce")

            if "valor_bi" in df.columns:
                df["valor_bi"] = pd.to_numeric(df["valor_bi"], errors="coerce")

            # compatibilidade: se no futuro o CSV tiver outra coluna de valor
            if "valor_bi" not in df.columns and "valor" in df.columns:
                df["valor_bi"] = pd.to_numeric(df["valor"], errors="coerce")

            df = (
                df.dropna(subset=["data", "valor_bi"])
                  .sort_values("data")
                  .reset_index(drop=True)
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Erro ao ler CSV de Resultado Primário (%s): %s",
            CSV_RESULTADO_PRIMARIO,
            exc,
        )
        df = None

    # 2) Se não deu pra usar o CSV, cai para a API do Tesouro (fallback)
    if df is None or df.empty:
        df = _baixar_resultado_primario_df()
        if df is None or df.empty:
            return (None, None, None, None, None, None, None)

        # tenta salvar/atualizar o CSV, mas sem travar se der erro
        try:
            CSV_RESULTADO_PRIMARIO.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(CSV_RESULTADO_PRIMARIO, index=False)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Não consegui atualizar CSV de Resultado Primário em %s: %s",
                CSV_RESULTADO_PRIMARIO,
                exc,
            )

    # a partir daqui, df deve ter pelo menos 2 linhas válidas
    if df is None or len(df) < 2:
        return (None, None, None, None, None, None, None)

    df = df.sort_values("data").reset_index(drop=True)

    # último mês disponível
    ult = df.iloc[-1]
    data_ult = ult["data"]
    prim_mes_bi = float(ult["valor_bi"])

    # mês de referência para o card (formato curto mm/aa, ex.: "10/25")
    if pd.notna(data_ult):
        prim_ref_str = data_ult.strftime("%m/%y")
    else:
        prim_ref_str = None

    # mesmo mês do ano anterior
    mask_aa = (
        (df["data"].dt.month == data_ult.month)
        & (df["data"].dt.year == data_ult.year - 1)
    )
    df_aa = df.loc[mask_aa]

    if df_aa.empty:
        prim_mes_bi_aa = None
    else:
        prim_mes_bi_aa = float(df_aa["valor_bi"].iloc[-1])

    if prim_mes_bi_aa is not None and prim_mes_bi_aa != 0:
        delta_bi_aa = prim_mes_bi - prim_mes_bi_aa
        var_aa_pct = (prim_mes_bi / prim_mes_bi_aa - 1.0) * 100.0
    else:
        delta_bi_aa = None
        var_aa_pct = None

    # acumulado no ano-calendário (jan até o mês de referência)
    ano_ref = int(data_ult.year)
    mes_ref = int(data_ult.month)

    # ano atual: de janeiro até o mês de referência
    mask_ano_atual = (
        (df["data"].dt.year == ano_ref)
        & (df["data"].dt.month <= mes_ref)
    )
    serie_ano_atual = df.loc[mask_ano_atual, "valor_bi"]

    if serie_ano_atual.empty:
        prim_acum_ano = None
    else:
        prim_acum_ano = float(serie_ano_atual.sum())

    # ano anterior: de janeiro até o MESMO mês do ano anterior
    mask_ano_aa = (
        (df["data"].dt.year == ano_ref - 1)
        & (df["data"].dt.month <= mes_ref)
    )
    serie_ano_aa = df.loc[mask_ano_aa, "valor_bi"]

    if serie_ano_aa.empty:
        prim_acum_ano_prev = None
    else:
        prim_acum_ano_prev = float(serie_ano_aa.sum())

    # 6) Retorno nos 7 campos esperados
    return (
        prim_mes_bi,        # 0) mês, R$ bi NOMINAL
        delta_bi_aa,        # 1) delta R$ bi vs mesmo mês a/a
        var_aa_pct,         # 2) var nominal a/a do mês (%)
        None,               # 3) reservado p/ futuro
        prim_acum_ano,      # 4) "12m" reaproveitado como acumulado no ano
        prim_acum_ano_prev, # 5) "12m atrás" = mesmo acumulado no ano anterior
        prim_ref_str,       # 6) mês de referência, "10/25"
    )



def _carregar_receita_despesa_nominal() -> Tuple[
    Optional[float], Optional[float], Optional[float],
    Optional[float], Optional[float], Optional[float],
]:
    """
    Lê duas séries do Tesouro:
      - Receita líquida (10.01.2, URL_TESOURO_RECEITA_LIQ)
      - Despesa total (10.03.1, URL_TESOURO_DESPESA_TOTAL)

    e devolve, nessa ordem:
      0) receita_mes_bi        -> mês em R$ bi
      1) receita_delta_bi_aa   -> delta em R$ bi vs mesmo mês do ano anterior
      2) receita_var_aa_pct    -> variação a/a em %
      3) despesa_mes_bi        -> mês em R$ bi
      4) despesa_delta_bi_aa   -> delta em R$ bi vs mesmo mês do ano anterior
      5) despesa_var_aa_pct    -> variação a/a em %
    """

    def _processar_serie(url: str) -> Tuple[
        Optional[float], Optional[float], Optional[float]
    ]:
        csv_path = None
        if url == URL_TESOURO_RECEITA_LIQ:
            csv_path = CSV_RECEITA_LIQUIDA
        elif url == URL_TESOURO_DESPESA_TOTAL:
            csv_path = CSV_DESPESA_TOTAL

        if csv_path is None:
            return None, None, None

        df = _carregar_serie_tesouro_bi_offline_first(url, csv_path)
        if df.empty or len(df) < 1:
            return None, None, None

        # último dado (mês mais recente)
        ult = df.iloc[-1]
        val_bi = float(ult["valor_bi"])

        # mesmo mês do ano anterior (assumindo série mensal contínua)
        if len(df) > 12:
            aa = df.iloc[-13]
            val_bi_aa = float(aa["valor_bi"])
            delta_bi_aa = val_bi - val_bi_aa
            var_aa_pct = (
                (val_bi / val_bi_aa - 1.0) * 100.0 if val_bi_aa != 0 else None
            )
        else:
            delta_bi_aa = None
            var_aa_pct = None

        return val_bi, delta_bi_aa, var_aa_pct

    # Receita líquida (10.01.2)
    receita_mes_bi, receita_delta_bi_aa, receita_var_aa = _processar_serie(
        URL_TESOURO_RECEITA_LIQ
    )

    # Despesa total (10.03.1)
    despesa_mes_bi, despesa_delta_bi_aa, despesa_var_aa = _processar_serie(
        URL_TESOURO_DESPESA_TOTAL
    )

    return (
        receita_mes_bi,
        receita_delta_bi_aa,
        receita_var_aa,
        despesa_mes_bi,
        despesa_delta_bi_aa,
        despesa_var_aa,
    )

def carregar_pnad_desemprego_br() -> pd.DataFrame:
    """
    Baixa a taxa de desocupação da PNAD Contínua (Brasil, 14+ anos)
    da tabela 6381 do SIDRA.

    Retorna um DataFrame com:
      - periodo_label: nome do trimestre móvel (ex.: 'ago-set-out 2025')
      - valor: taxa de desocupação em %
      - ano: ano do período
      - periodo_codigo: código do período (para ordenar)
    """
        if True:
        df = _carregar_pnad_desemprego_offline_first()
        if df.empty:
            if True:
                return pd.DataFrame(columns=["periodo_label", "valor", "ano", "periodo_codigo"])

        # Mantém o contrato público (subconjunto de colunas)
        return df[["periodo_label", "valor", "ano", "periodo_codigo"]].copy()


# =============================================================================
# Função pública principal
# =============================================================================
def carregar_dados_macro_fiscal_br() -> DadosMacroFiscalBr:
    """
    Ponto único de acesso aos dados macro/fiscais.
    IBC-Br + Dívida Bruta GG + (futuro) Primário, CDS, etc.
    """
    ibc_nivel, ibc_var_mom, ibc_ref, ibc_var_aa, ibc_var_3m = _carregar_ibcbr()

    (
        div_nivel,
        div_delta_mom,
        div_12m,
        div_24m,
        div_ref,
    ) = _carregar_divida_bruta()

    (
        desemp_atual,
        desemp_delta_pp_aa,
        desemp_12m,
        desemp_24m,
        desemp_ref,
    ) = _carregar_desemprego_pnad()


    # resultado primário
    (
        primario_mes_real_bi,
        primario_mes_delta_real_bi_aa,
        receita_real_var_aa_pct,
        despesa_real_var_aa_pct,
        primario_ano_real_bi,
        primario_ano_real_bi_prev,
        primario_referencia,
    ) = _carregar_resultado_primario_real_ipea_style()


    (
        receita_mes_bi,
        receita_mes_delta_bi_aa,
        receita_mes_var_aa_pct,
        despesa_mes_bi,
        despesa_mes_delta_bi_aa,
        despesa_mes_var_aa_pct,
    ) = _carregar_receita_despesa_nominal()


    return DadosMacroFiscalBr(
        # IBC-Br
        ibcbr_nivel=ibc_nivel,
        ibcbr_var_mom=ibc_var_mom,
        ibcbr_var_aa=ibc_var_aa,
        ibcbr_referencia=ibc_ref,
        ibcbr_var_3m_dessaz=ibc_var_3m,

        # Mercado de trabalho – PNAD Contínua
        desemprego_pnad=desemp_atual,
        desemprego_delta_pp_12m=desemp_delta_pp_aa,
        desemprego_pnad_12m_atras=desemp_12m,
        desemprego_pnad_24m_atras=desemp_24m,
        desemprego_pnad_referencia=desemp_ref,


        # Dívida Bruta GG
        divida_bruta_pct_pib=div_nivel,
        
        # apesar do nome *_12m, AGORA esse campo guarda Δ m/m em p.p.
        divida_bruta_delta_pp_12m=div_delta_mom,
        divida_bruta_pct_pib_12m_atras=div_12m,
        divida_bruta_pct_pib_24m_atras=div_24m,
        divida_bruta_referencia=div_ref,

        # Resultado Primário – Governo Central (mês, valores correntes)
        primario_mes_real_bi=primario_mes_real_bi,
        primario_mes_delta_real_bi_aa=primario_mes_delta_real_bi_aa,
        receita_real_var_aa_pct=receita_real_var_aa_pct,   # var a/a do primário do mês
        despesa_real_var_aa_pct=despesa_real_var_aa_pct,   # (por enquanto fica None)
        primario_ano_real_bi=primario_ano_real_bi,
        primario_ano_real_bi_prev=primario_ano_real_bi_prev,
        primario_referencia=primario_referencia,


        # Receita e despesa (nominais)
        receita_mes_bi=receita_mes_bi,
        receita_mes_delta_bi_aa=receita_mes_delta_bi_aa,
        receita_mes_var_aa_pct=receita_mes_var_aa_pct,
        despesa_mes_bi=despesa_mes_bi,
        despesa_mes_delta_bi_aa=despesa_mes_delta_bi_aa,
        despesa_mes_var_aa_pct=despesa_mes_var_aa_pct,

    )


