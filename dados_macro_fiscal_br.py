from __future__ import annotations

from dataclasses import dataclass

import logging
import datetime as dt
from io import BytesIO
from typing import Optional, Tuple
import pandas as pd
import requests
from pathlib import Path

from config import ALLOW_NETWORK
from escrita_atomica import salvar_csv_atomico

logger = logging.getLogger(__name__)

# Caminho base e CSV da Dívida Bruta
BASE_DIR = Path(__file__).parent
CSV_DIVIDA_BRUTA = BASE_DIR / "data" / "fiscal" / "divida_bruta_pct_pib.csv"

# CSVs do IBC-Br (atividade) – gerados offline por `atualiza_dados_pesados.py`
# - ibcbr.csv     : série COM ajuste sazonal (SA) – usada para nível, m/m e 3m
# - ibcbr_nsa.csv : série SEM ajuste sazonal (NSA) – usada para a/a
CSV_IBCBR = BASE_DIR / "data" / "atividade" / "ibcbr.csv"
CSV_IBCBR_NSA = BASE_DIR / "data" / "atividade" / "ibcbr_nsa.csv"

# CSV do Resultado Primário – Governo Central (R$ bi nominais)
CSV_RESULTADO_PRIMARIO = BASE_DIR / "data" / "fiscal" / "resultado_primario_gc_bi.csv"

# CSV adicional (offline-first) usado no runtime do dashboard
CSV_PNAD_DESEMPREGO = BASE_DIR / "data" / "mercado_trabalho" / "pnad_desemprego.csv"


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

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Atualize os CSVs via job com TESOURO_ALLOW_NETWORK=1."
        )

    from http_teto import get_com_teto
    resp = get_com_teto(url, teto_total_s=10.0, tentativas=2)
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


def _carregar_ibcbr_csv_offline(path_csv: Path, n_ultimos: int = 180) -> pd.DataFrame:
    """Carrega IBC-Br do CSV local (offline-first).

    Espera colunas: `data`, `valor`.
    Os CSVs são atualizados pelo job/script `atualiza_dados_pesados.py`.
    """
    if not path_csv.exists():
        return pd.DataFrame()

    df = pd.read_csv(path_csv)
    if df is None or df.empty:
        return pd.DataFrame()

    if "data" not in df.columns or "valor" not in df.columns:
        raise ValueError(
            f"IBC-Br CSV inválido em {path_csv} (esperado colunas 'data' e 'valor')."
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

    salvar_csv_atomico(df, CSV_DIVIDA_BRUTA, index=False)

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
    salvar_csv_atomico(df, CSV_RESULTADO_PRIMARIO, index=False)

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
    # 1) tenta usar os CSVs locais (evita depender da API do BCB no runtime)
    try:
        df_sa_off = _carregar_ibcbr_csv_offline(CSV_IBCBR, n_ultimos=180)
    except Exception as exc:  # noqa: BLE001
        logger.warning("IBC-Br: falha ao ler CSV local (%s): %s", CSV_IBCBR, exc)
        df_sa_off = pd.DataFrame()

    try:
        df_nsa_off = _carregar_ibcbr_csv_offline(CSV_IBCBR_NSA, n_ultimos=240)
    except Exception as exc:  # noqa: BLE001
        logger.warning("IBC-Br: falha ao ler CSV NSA local (%s): %s", CSV_IBCBR_NSA, exc)
        df_nsa_off = pd.DataFrame()

    if not df_sa_off.empty and len(df_sa_off) >= 2:
        df_sa = df_sa_off.sort_values("data").reset_index(drop=True)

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

        # variação a/a (mesmo mês do ano anterior): preferir NSA se existir
        var_aa = None
        data_aa = data_ref - pd.DateOffset(years=1)
        try:
            if df_nsa_off is not None and (not df_nsa_off.empty):
                df_nsa = df_nsa_off.sort_values("data").reset_index(drop=True)
                mask_aa_nsa = (df_nsa["data"].dt.year == data_aa.year) & (
                    df_nsa["data"].dt.month == data_aa.month
                )
                df_aa_nsa = df_nsa.loc[mask_aa_nsa]
                if not df_aa_nsa.empty:
                    valor_aa = float(df_aa_nsa.iloc[-1]["valor"])
                    var_aa = (float(df_nsa[df_nsa["data"].dt.year == data_ref.year]["valor"].iloc[-1]) / valor_aa - 1.0) * 100.0
        except Exception:
            var_aa = None

        if var_aa is None:
            # fallback: calcula a/a usando a própria série SA
            mask_aa = (df_sa["data"].dt.year == data_aa.year) & (
                df_sa["data"].dt.month == data_aa.month
            )
            df_aa = df_sa.loc[mask_aa]
            if not df_aa.empty:
                valor_aa = float(df_aa.iloc[-1]["valor"])
                var_aa = (nivel_sa / valor_aa - 1.0) * 100.0

        return nivel_sa, var_mom, ref_str, var_aa, var_3m

    # 2) fallback: API SGS (somente no job de atualização)
    if not ALLOW_NETWORK:
        return None, None, None, None, None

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

    # 2) se não deu pra usar o CSV, cai para a API SGS (somente no job)
    if (df is None or df.empty) and ALLOW_NETWORK:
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
            salvar_csv_atomico(df, CSV_DIVIDA_BRUTA, index=False)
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

PNAD_TAXA_DESOCUPACAO_URL = (
    "https://apisidra.ibge.gov.br/values/"
    "t/6381/n1/1/v/4099/p/all/d/v4099%201?formato=json"
)



_MESES_ABREV = ["jan", "fev", "mar", "abr", "mai", "jun",
                "jul", "ago", "set", "out", "nov", "dez"]


def _pnad_df_de_codigos(codigos_valores) -> Optional[pd.DataFrame]:
    """[(periodo_codigo YYYYMM do mês final, valor)] -> formato do CSV."""
    linhas = []
    for codigo, valor in codigos_valores:
        codigo = int(codigo)
        ano, mes = divmod(codigo, 100)
        if not (1 <= mes <= 12) or valor is None:
            continue
        tri = "-".join(_MESES_ABREV[(mes - 1 - k) % 12]
                       for k in (2, 1, 0))
        linhas.append({
            "periodo_label": f"{tri} {ano}",
            "periodo_codigo": codigo,
            "ano": ano,
            "tri_key": tri,
            "valor": float(valor),
        })
    if not linhas:
        return None
    return (pd.DataFrame(linhas)
            .drop_duplicates("periodo_codigo", keep="last")
            .sort_values(["ano", "periodo_codigo"]).reset_index(drop=True))


def _baixar_pnad_fallback(erro_sidra) -> Optional[pd.DataFrame]:
    from ibge_fallback import (baixar_agregado_ibge, baixar_serie_sgs,
                               registrar_aviso)
    try:
        linhas = baixar_agregado_ibge(6381, [4099], periodos=200)
        df = _pnad_df_de_codigos(
            [(l["periodo"], l["valor"]) for l in linhas["4099"]])
        if df is None or len(df) < 24:
            raise ValueError("servicodados PNAD: série curta")
        registrar_aviso(
            f"PNAD: SIDRA falhou ({erro_sidra}); série veio do "
            "servicodados.ibge.gov.br (API oficial do IBGE).")
        return df
    except Exception as exc:  # noqa: BLE001
        logger.error("PNAD servicodados falhou: %s", exc)
    try:
        sgs = baixar_serie_sgs(24369, meses=200)
        df = _pnad_df_de_codigos(
            [(d.year * 100 + d.month, v)
             for d, v in zip(sgs["data"], sgs["valor"])])
        if df is None or len(df) < 24:
            raise ValueError("SGS 24369: série curta")
        registrar_aviso(
            "PNAD: SIDRA e servicodados falharam; série veio do "
            "SGS/BCB 24369 (republicação oficial).")
        return df
    except Exception as exc:  # noqa: BLE001
        logger.error("PNAD SGS 24369 falhou: %s", exc)
    return None


def _baixar_pnad_desemprego_df() -> Optional[pd.DataFrame]:
    """Baixa a PNAD (taxa de desocupação) e normaliza em um DataFrame.

    Retorna colunas:
      - periodo_label
      - periodo_codigo
      - ano
      - tri_key
      - valor
    """
    if not ALLOW_NETWORK:
        return None

    try:
        from http_teto import get_com_teto
        resp = get_com_teto(PNAD_TAXA_DESOCUPACAO_URL, teto_total_s=15.0, tentativas=2)
        resp.raise_for_status()
        dados = resp.json()
    except Exception as exc:  # noqa: BLE001
        # 403 do SIDRA no CI (23/12/2026): mesma tabela no
        # servicodados; depois SGS/BCB 24369 (conferido: 01/10/2026
        # 5,1 = ago-set-out/2026 do cache). Fallback registrado.
        logger.error("Erro ao baixar PNAD (tabela 6381): %s", exc)
        return _baixar_pnad_fallback(exc)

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
    """PNAD no runtime: CSV-only.

    No job (TESOURO_ALLOW_NETWORK=1), se faltar CSV, baixa e atualiza.
    """
    try:
        df = _carregar_pnad_desemprego_csv_offline()
        if not df.empty:
            return df
    except Exception as exc:  # noqa: BLE001
        logger.warning("PNAD: falha ao ler CSV local (%s): %s", CSV_PNAD_DESEMPREGO, exc)

    if not ALLOW_NETWORK:
        return pd.DataFrame()

    df_online = _baixar_pnad_desemprego_df()
    if df_online is None or df_online.empty:
        return pd.DataFrame()

    try:
        CSV_PNAD_DESEMPREGO.parent.mkdir(parents=True, exist_ok=True)
        salvar_csv_atomico(df_online, CSV_PNAD_DESEMPREGO, index=False)
    except Exception as exc:  # noqa: BLE001
        logger.warning("PNAD: não consegui atualizar CSV em %s: %s", CSV_PNAD_DESEMPREGO, exc)

    return df_online


def atualizar_pnad_desemprego_csv() -> pd.DataFrame:
    """Atualiza o CSV offline da taxa de desocupação (PNAD) em data/mercado_trabalho/."""
    df = _baixar_pnad_desemprego_df()
    if df is None or df.empty:
        raise RuntimeError("Não foi possível atualizar o CSV de desemprego (PNAD).")
    if CSV_PNAD_DESEMPREGO.exists() and CSV_PNAD_DESEMPREGO.stat().st_size > 0:
        try:
            ref_cache = pd.to_numeric(
                pd.read_csv(CSV_PNAD_DESEMPREGO,
                            usecols=["periodo_codigo"])["periodo_codigo"],
                errors="coerce").max()
        except Exception:
            ref_cache = None
        if ref_cache is not None and pd.notna(ref_cache) \
                and df["periodo_codigo"].max() < ref_cache:
            raise RuntimeError(
                "PNAD: resposta regrediu a referência; cache preservado.")

    CSV_PNAD_DESEMPREGO.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(df, CSV_PNAD_DESEMPREGO, index=False)
    logger.info("CSV de desemprego (PNAD) atualizado (%d linhas) em %s", len(df), CSV_PNAD_DESEMPREGO)
    return df


def _baixar_serie_tesouro_mensal_bi(url: str) -> Optional[pd.DataFrame]:
    """Baixa uma série mensal do Tesouro e normaliza em colunas ['data', 'valor_bi']."""
    if not ALLOW_NETWORK:
        return None
    try:
        from http_teto import get_com_teto
        resp = get_com_teto(url, teto_total_s=15.0, tentativas=2)
        resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        logger.error("Erro ao baixar série do Tesouro (%s): %s", url, exc)
        return None

    df_raw: Optional[pd.DataFrame] = None
    try:
        df_raw = pd.read_csv(
            BytesIO(resp.content),
            sep=None,
            engine="python",
            encoding="utf-8-sig",
        )
    except Exception:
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

    # Alguns endpoints vêm no formato: Série;Tema;...;Data;Valor
    cols = [str(c).strip() for c in df_raw.columns]
    df_raw.columns = cols

    col_data = next((c for c in cols if c.casefold() == "data"), None)
    col_val = next((c for c in cols if c.casefold() == "valor"), None)

    if col_data is not None and col_val is not None:
        df = df_raw[[col_data, col_val]].copy()
    else:
        # fallback genérico: assume que as 2 primeiras colunas são data e valor
        df = df_raw[[cols[0], cols[1]]].copy()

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


def _baixar_resultado_primario_df() -> Optional[pd.DataFrame]:
    """Baixa Resultado Primário do Governo Central (série 10.04.1 do Tesouro).

    Retorna DataFrame com colunas:
      - data (datetime)
      - valor_bi (float, R$ bi nominais)
    """
    return _baixar_serie_tesouro_mensal_bi(URL_TESOURO_RESULTADO_PRIMARIO)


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

    # 2) Se não deu pra usar o CSV, cai para a API do Tesouro (somente no job)
    if (df is None or df.empty) and ALLOW_NETWORK:
        df = _baixar_resultado_primario_df()
        if df is None or df.empty:
            return (None, None, None, None, None, None, None)
    # Sem rede: runtime CSV-only (não tenta fallback)
    if df is None or df.empty:
        return (None, None, None, None, None, None, None)

    # tenta salvar/atualizar o CSV (apenas no job), mas sem travar se der erro
    if ALLOW_NETWORK:
        try:
            CSV_RESULTADO_PRIMARIO.parent.mkdir(parents=True, exist_ok=True)
            salvar_csv_atomico(df, CSV_RESULTADO_PRIMARIO, index=False)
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
    df = _carregar_pnad_desemprego_offline_first()
    if df.empty:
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
    )


