# -*- coding: utf-8 -*-
"""Núcleos/difusão do IPCA e setor externo realizado — BCB SGS (job).

Coleta separada, offline-first: só o job (``TESOURO_ALLOW_NETWORK=1``)
acessa a rede e grava um CSV por série em ``data/``; o site lê os CSVs.

Códigos SGS conferidos em 2026-12-20 contra o catálogo de dados abertos
do BCB e por sonda de valores recentes:
- Núcleos atuais do BCB: EX0 11427, EX3 27839, MS (médias aparadas com
  suavização) 4466, DP (dupla ponderação) 16122, P55 28750 (% a.m.).
- Difusão do IPCA: 21379 (% dos subitens em alta).
- Transações correntes (saldo mensal): 22701 (US$ mi).
- Investimento direto no país, líquido: 22885 (US$ mi).
- Reservas internacionais, conceito liquidez: 3546 (US$ mi).

Proteção anti-sobrescrita-vazia (padrão agenda/mercados/crédito):
resposta vazia, inválida ou que termina antes do cache nunca substitui
a última base boa; gravação é atômica via arquivo temporário.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Mapping, Optional

import pandas as pd
import requests

from config import ALLOW_NETWORK, DATA_DIR
from escrita_atomica import salvar_csv_atomico
from http_teto import get_com_teto

SERIES: Mapping[str, dict] = {
    "nucleo_ex0": {"codigo": 11427, "nome": "Núcleo EX0", "arquivo": "precos/nucleo_ex0.csv", "unidade": "% a.m."},
    "nucleo_ex3": {"codigo": 27839, "nome": "Núcleo EX3", "arquivo": "precos/nucleo_ex3.csv", "unidade": "% a.m."},
    "nucleo_ms": {"codigo": 4466, "nome": "Núcleo MS (médias aparadas com suavização)", "arquivo": "precos/nucleo_ms.csv", "unidade": "% a.m."},
    "nucleo_dp": {"codigo": 16122, "nome": "Núcleo DP (dupla ponderação)", "arquivo": "precos/nucleo_dp.csv", "unidade": "% a.m."},
    "nucleo_p55": {"codigo": 28750, "nome": "Núcleo P55", "arquivo": "precos/nucleo_p55.csv", "unidade": "% a.m."},
    "difusao": {"codigo": 21379, "nome": "Índice de difusão do IPCA", "arquivo": "precos/ipca_difusao.csv", "unidade": "% dos subitens"},
    "transacoes_correntes": {"codigo": 22701, "nome": "Transações correntes (saldo mensal)", "arquivo": "setor_externo/transacoes_correntes_usd.csv", "unidade": "US$ milhões"},
    "idp": {"codigo": 22885, "nome": "Investimento direto no país (líquido mensal)", "arquivo": "setor_externo/idp_usd.csv", "unidade": "US$ milhões"},
    "reservas": {"codigo": 3546, "nome": "Reservas internacionais (liquidez)", "arquivo": "setor_externo/reservas_internacionais_usd.csv", "unidade": "US$ milhões"},
}


def caminho_serie(chave: str, base_dir: Path | None = None) -> Path:
    if chave not in SERIES:
        raise KeyError(f"Série desconhecida: {chave}")
    return (base_dir or DATA_DIR) / str(SERIES[chave]["arquivo"])


def normalizar(df: pd.DataFrame) -> pd.DataFrame:
    """Normaliza data/valor; inválidos fora, uma observação por data."""
    if df is None or df.empty or not {"data", "valor"}.issubset(df.columns):
        return pd.DataFrame(columns=["data", "valor"])
    out = df[["data", "valor"]].copy()
    raw = out["data"].astype(str).str.strip()
    iso = raw.str.match(r"^\d{4}-\d{2}-\d{2}")
    parsed = pd.Series(pd.NaT, index=out.index, dtype="datetime64[ns]")
    parsed.loc[iso] = pd.to_datetime(raw.loc[iso].str.slice(0, 10), format="%Y-%m-%d", errors="coerce")
    parsed.loc[~iso] = pd.to_datetime(raw.loc[~iso], errors="coerce", dayfirst=True)
    out["data"] = parsed
    out["valor"] = pd.to_numeric(out["valor"].astype(str).str.replace(",", ".", regex=False), errors="coerce")
    out = out.dropna(subset=["data", "valor"]).sort_values("data").drop_duplicates("data", keep="last")
    return out.reset_index(drop=True)


def baixar_serie(chave: str, *, data_inicial: Optional[date] = None,
                 data_final: Optional[date] = None, timeout: int = 30,
                 session=None) -> pd.DataFrame:
    """Baixa uma série mensal do SGS/BCB (uso exclusivo do job)."""
    if not ALLOW_NETWORK:
        raise RuntimeError("Rede desabilitada. Execute o job com TESOURO_ALLOW_NETWORK=1.")
    if chave not in SERIES:
        raise KeyError(f"Série desconhecida: {chave}")
    hoje = pd.Timestamp.today().normalize()
    inicio = pd.Timestamp(data_inicial) if data_inicial else hoje - pd.DateOffset(years=10)
    fim = pd.Timestamp(data_final) if data_final else hoje
    codigo = int(SERIES[chave]["codigo"])
    url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
    params = {"formato": "json", "dataInicial": inicio.strftime("%d/%m/%Y"),
              "dataFinal": fim.strftime("%d/%m/%Y")}
    # Teto TOTAL de parede (http_teto); session injetada (teste) idem.
    resposta = get_com_teto(
        url, params=params, teto_total_s=min(float(timeout), 12.0),
        tentativas=2, get=session.get if session is not None else None)
    resposta.raise_for_status()
    payload = resposta.json()
    if not isinstance(payload, list) or not payload:
        raise ValueError(f"SGS não retornou dados para a série {codigo}; cache preservado.")
    df = normalizar(pd.DataFrame(payload))
    if df.empty:
        raise ValueError(f"SGS retornou série {codigo} vazia/inválida; cache preservado.")
    return df


def salvar_serie(chave: str, df: pd.DataFrame, base_dir: Path | None = None) -> Path:
    """Grava sem regredir: vazio ou mais antigo que o cache é recusado."""
    out = normalizar(df)
    if out.empty:
        raise ValueError(f"A série {chave} está vazia e não será salva.")
    path = caminho_serie(chave, base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 0:
        try:
            cache = normalizar(pd.read_csv(path))
            referencia_cache = cache["data"].max() if not cache.empty else pd.NaT
        except Exception:
            referencia_cache = pd.NaT
        referencia_nova = out["data"].max()
        if pd.notna(referencia_cache) and referencia_nova < referencia_cache:
            raise RuntimeError(
                f"{chave}: resposta termina em {referencia_nova:%m/%Y}, antes do cache "
                f"({referencia_cache:%m/%Y}); cache preservado.")
    serializado = out.copy()
    serializado["data"] = serializado["data"].dt.strftime("%Y-%m-%d")
    salvar_csv_atomico(serializado, path, index=False, encoding="utf-8")
    return path


def atualizar_nucleos_externo(prazo_s: float = 70.0) -> dict[str, pd.DataFrame]:
    """Atualiza as séries dentro de um prazo total; falha de uma não
    derruba as demais, prazo estourado pula e confessa o resto."""
    import time as _time
    limite = _time.monotonic() + prazo_s
    atualizadas: dict[str, pd.DataFrame] = {}
    erros = []
    for chave in SERIES:
        if _time.monotonic() > limite:
            erros.append(f"{chave}: prazo do coletor ({prazo_s:.0f}s) "
                         "estourado; série pulada, cache preservado")
            continue
        try:
            df = baixar_serie(chave)
            salvar_serie(chave, df)
            atualizadas[chave] = df
        except Exception as exc:  # noqa: BLE001 - isolamento por série
            erros.append(f"{chave}: {exc}")
    if erros:
        detalhe = " | ".join(erros)
        if not atualizadas:
            raise RuntimeError(f"Nenhuma série de núcleos/externo foi atualizada. {detalhe}")
        print(f"    Aviso: algumas séries de núcleos/externo falharam: {detalhe}")
    return atualizadas
