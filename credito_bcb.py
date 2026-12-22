# -*- coding: utf-8 -*-

"""Dados de crédito do Banco Central para uso offline no dashboard.

O job de atualização consulta o SGS/BCB e grava um CSV por série. O app
Streamlit usa somente esses CSVs, preservando a arquitetura offline-first do
projeto.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Dict, Mapping, Optional

import pandas as pd
import requests

from config import ALLOW_NETWORK, DATA_DIR
from escrita_atomica import salvar_csv_atomico
from http_teto import get_com_teto


DATA_CREDITO_DIR = DATA_DIR / "credito"

# Séries mensais oficiais do Sistema Gerenciador de Séries Temporais (SGS/BCB).
SERIES_CREDITO: Mapping[str, dict] = {
    "saldo_total": {
        "codigo": 20539,
        "nome": "Crédito total",
        "arquivo": "saldo_carteira_total.csv",
        "unidade": "R$ milhões",
    },
    "credito_pib": {
        "codigo": 20622,
        "nome": "Crédito / PIB",
        "arquivo": "credito_em_relacao_ao_pib.csv",
        "unidade": "%",
    },
    "saldo_pj": {
        "codigo": 20540,
        "nome": "Crédito para empresas",
        "arquivo": "saldo_carteira_pj.csv",
        "unidade": "R$ milhões",
    },
    "saldo_pf": {
        "codigo": 20541,
        "nome": "Crédito para famílias",
        "arquivo": "saldo_carteira_pf.csv",
        "unidade": "R$ milhões",
    },
    "concessoes_pj": {
        "codigo": 20632,
        "nome": "Novas concessões para empresas",
        "arquivo": "concessoes_credito_pj.csv",
        "unidade": "R$ milhões",
    },
    "concessoes_pf": {
        "codigo": 20633,
        "nome": "Novas concessões para famílias",
        "arquivo": "concessoes_credito_pf.csv",
        "unidade": "R$ milhões",
    },
    "juros_total": {
        "codigo": 20714,
        "nome": "Juros médios",
        "arquivo": "taxa_media_juros_total.csv",
        "unidade": "% a.a.",
    },
    "juros_pj": {
        "codigo": 20715,
        "nome": "Juros médios para empresas",
        "arquivo": "taxa_media_juros_pj.csv",
        "unidade": "% a.a.",
    },
    "juros_pf": {
        "codigo": 20716,
        "nome": "Juros médios para famílias",
        "arquivo": "taxa_media_juros_pf.csv",
        "unidade": "% a.a.",
    },
    "spread_total": {
        "codigo": 20783,
        "nome": "Spread médio",
        "arquivo": "spread_medio_total.csv",
        "unidade": "p.p.",
    },
    "inadimplencia_total": {
        "codigo": 21082,
        "nome": "Inadimplência total",
        "arquivo": "inadimplencia_total.csv",
        "unidade": "%",
    },
    "inadimplencia_pf": {
        "codigo": 21084,
        "nome": "Inadimplência PF",
        "arquivo": "inadimplencia_pessoas_fisicas.csv",
        "unidade": "%",
    },
    "inadimplencia_pj": {
        "codigo": 21083,
        "nome": "Inadimplência PJ",
        "arquivo": "inadimplencia_pessoas_juridicas.csv",
        "unidade": "%",
    },
    "comprometimento_renda": {
        "codigo": 29265,
        "nome": "Comprometimento de renda das famílias",
        "arquivo": "comprometimento_renda_servico_divida.csv",
        "unidade": "%",
    },
}


def caminho_serie_credito(chave: str) -> Path:
    """Retorna o caminho local da série informada."""

    if chave not in SERIES_CREDITO:
        raise KeyError(f"Série de crédito desconhecida: {chave}")
    return DATA_CREDITO_DIR / str(SERIES_CREDITO[chave]["arquivo"])


def _normalizar_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Normaliza data/valor, remove inválidos e mantém uma observação por data."""

    if df is None or df.empty or not {"data", "valor"}.issubset(df.columns):
        return pd.DataFrame(columns=["data", "valor"])

    out = df[["data", "valor"]].copy()
    if pd.api.types.is_datetime64_any_dtype(out["data"]):
        out["data"] = pd.to_datetime(out["data"], errors="coerce")
    else:
        datas_raw = out["data"].astype(str).str.strip()
        datas = pd.Series(pd.NaT, index=out.index, dtype="datetime64[ns]")
        mask_iso = datas_raw.str.match(r"^\d{4}-\d{2}-\d{2}")
        datas.loc[mask_iso] = pd.to_datetime(
            datas_raw.loc[mask_iso].str.slice(0, 10),
            format="%Y-%m-%d",
            errors="coerce",
        )
        datas.loc[~mask_iso] = pd.to_datetime(
            datas_raw.loc[~mask_iso],
            errors="coerce",
            dayfirst=True,
        )
        out["data"] = datas
    out["valor"] = pd.to_numeric(
        out["valor"].astype(str).str.replace(",", ".", regex=False),
        errors="coerce",
    )
    out = out.dropna(subset=["data", "valor"])
    out = out.sort_values("data").drop_duplicates("data", keep="last")
    return out.reset_index(drop=True)


def baixar_serie_credito(
    chave: str,
    *,
    data_inicial: Optional[date] = None,
    data_final: Optional[date] = None,
    timeout: int = 30,
) -> pd.DataFrame:
    """Baixa uma série mensal do SGS/BCB (uso exclusivo do job)."""

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada. Execute o job com TESOURO_ALLOW_NETWORK=1."
        )
    if chave not in SERIES_CREDITO:
        raise KeyError(f"Série de crédito desconhecida: {chave}")

    hoje = pd.Timestamp.today().normalize()
    inicio = pd.Timestamp(data_inicial) if data_inicial else hoje - pd.DateOffset(years=8)
    fim = pd.Timestamp(data_final) if data_final else hoje
    codigo = int(SERIES_CREDITO[chave]["codigo"])
    url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
    params = {
        "formato": "json",
        "dataInicial": inicio.strftime("%d/%m/%Y"),
        "dataFinal": fim.strftime("%d/%m/%Y"),
    }

    # Teto TOTAL de parede por tentativa (http_teto): BCB pingando
    # devagar segurava 14 séries x 3 tentativas por >15 min (22/12/2026).
    resposta = get_com_teto(url, params=params,
                            teto_total_s=min(float(timeout), 12.0),
                            tentativas=2)
    resposta.raise_for_status()
    payload = resposta.json()
    if not isinstance(payload, list):
        raise ValueError(f"Resposta inesperada do SGS para a série {codigo}.")

    df = _normalizar_dataframe(pd.DataFrame(payload))
    if df.empty:
        raise ValueError(f"O SGS não retornou dados para a série {codigo}.")
    return df


def salvar_serie_credito(chave: str, df: pd.DataFrame) -> Path:
    """Salva uma série normalizada sem regredir um cache mais recente."""

    out = _normalizar_dataframe(df)
    if out.empty:
        raise ValueError(f"A série {chave} está vazia e não será salva.")

    path = caminho_serie_credito(chave)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 0:
        try:
            cache = _normalizar_dataframe(pd.read_csv(path))
            referencia_cache = cache["data"].max() if not cache.empty else pd.NaT
        except Exception:
            referencia_cache = pd.NaT
        referencia_nova = out["data"].max()
        if (
            pd.notna(referencia_cache)
            and pd.notna(referencia_nova)
            and referencia_nova < referencia_cache
        ):
            raise RuntimeError(
                f"{chave}: resposta termina em {referencia_nova:%m/%Y}, antes do cache "
                f"({referencia_cache:%m/%Y}); cache preservado."
            )

    serializado = out.copy()
    serializado["data"] = serializado["data"].dt.strftime("%Y-%m-%d")
    salvar_csv_atomico(serializado, path, index=False, encoding="utf-8")
    return path


def atualizar_credito_bcb(prazo_s: float = 100.0) -> Dict[str, pd.DataFrame]:
    """Atualiza as séries de crédito dentro de um prazo total.

    Estourou o prazo: as séries restantes são puladas e confessadas
    (cache preservado), em vez de segurar a coleta inteira.
    """
    import time as _time
    limite = _time.monotonic() + prazo_s
    atualizadas: Dict[str, pd.DataFrame] = {}
    erros = []
    for chave in SERIES_CREDITO:
        if _time.monotonic() > limite:
            erros.append(f"{chave}: prazo do coletor ({prazo_s:.0f}s) "
                         "estourado; série pulada, cache preservado")
            continue
        try:
            df = baixar_serie_credito(chave)
            salvar_serie_credito(chave, df)
            atualizadas[chave] = df
        except Exception as exc:
            erros.append(f"{chave}: {exc}")

    if erros:
        detalhe = " | ".join(erros)
        if not atualizadas:
            raise RuntimeError(f"Nenhuma série de crédito foi atualizada. {detalhe}")
        print(f"    Aviso: algumas séries de crédito falharam: {detalhe}")
    return atualizadas


def carregar_serie_credito(chave: str) -> pd.DataFrame:
    """Lê uma série do cache local sem fazer chamadas de rede."""

    path = caminho_serie_credito(chave)
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame(columns=["data", "valor"])
    try:
        return _normalizar_dataframe(pd.read_csv(path))
    except Exception:
        return pd.DataFrame(columns=["data", "valor"])


def carregar_series_credito() -> Dict[str, pd.DataFrame]:
    """Carrega todas as séries disponíveis no cache local."""

    return {chave: carregar_serie_credito(chave) for chave in SERIES_CREDITO}


def resumir_serie_credito(df: pd.DataFrame) -> dict:
    """Calcula valor atual e comparações mensal e em 12 meses."""

    out = _normalizar_dataframe(df)
    vazio = {
        "valor": None,
        "data": None,
        "valor_anterior": None,
        "valor_12m": None,
        "var_mensal_pp": None,
        "var_12m_pp": None,
        "var_mensal_pct": None,
        "var_12m_pct": None,
    }
    if out.empty:
        return vazio

    atual = out.iloc[-1]
    valor = float(atual["valor"])
    data_atual = pd.Timestamp(atual["data"])

    anterior = out.iloc[-2] if len(out) >= 2 else None
    valor_anterior = float(anterior["valor"]) if anterior is not None else None

    alvo_12m = data_atual - pd.DateOffset(months=12)
    candidatas = out[out["data"] < data_atual].copy()
    valor_12m = None
    if not candidatas.empty:
        distancias = (candidatas["data"] - alvo_12m).abs()
        idx = distancias.idxmin()
        if distancias.loc[idx] <= pd.Timedelta(days=45):
            valor_12m = float(candidatas.loc[idx, "valor"])

    def _pct(novo: float, antigo: Optional[float]) -> Optional[float]:
        if antigo is None or antigo == 0:
            return None
        return (novo / antigo - 1.0) * 100.0

    return {
        "valor": valor,
        "data": data_atual,
        "valor_anterior": valor_anterior,
        "valor_12m": valor_12m,
        "var_mensal_pp": valor - valor_anterior if valor_anterior is not None else None,
        "var_12m_pp": valor - valor_12m if valor_12m is not None else None,
        "var_mensal_pct": _pct(valor, valor_anterior),
        "var_12m_pct": _pct(valor, valor_12m),
    }
