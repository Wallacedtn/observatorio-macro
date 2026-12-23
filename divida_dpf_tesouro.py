# -*- coding: utf-8 -*-
"""Estoque da Dívida Pública Federal (DPF) nominal — Tesouro Transparente.

Fonte oficial gratuita (CKAN, dados abertos): conjunto "Estoque da
Dívida Pública Federal", recurso CSV com estoque por título/mês.
Conceito do PAF/RMD: DPF = dívida em poder do mercado (interna em
mercado + externa), SEM a carteira do Banco Central — conferido em
2026-12-21: soma "Mercado" de 10/2026 = R$ 9,50 tri, o "acima de
R$ 9,5 trilhões" do PAF 2027; com a carteira do BC daria R$ 12,50 tri.

Offline-first: só o job (TESOURO_ALLOW_NETWORK=1) acessa a rede e
grava data/fiscal/divida_publica_federal_tri.csv (data,valor em
R$ trilhões); o site/exportador só lê o CSV. Anti-vazio/regressão:
resposta vazia, inválida ou que termina antes do cache nunca
substitui a última base boa; gravação atômica.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import requests

from config import ALLOW_NETWORK, DATA_DIR
from escrita_atomica import salvar_csv_atomico

CKAN_PACKAGE = "0998f610-bc25-4ce3-b32c-a873447500c2"
CKAN_API = ("https://www.tesourotransparente.gov.br/ckan/api/3/action/"
            f"package_show?id={CKAN_PACKAGE}")
ARQUIVO = "fiscal/divida_publica_federal_tri.csv"


def caminho(base_dir: Path | None = None) -> Path:
    return (base_dir or DATA_DIR) / ARQUIVO


def agregar(csv_bytes: bytes) -> pd.DataFrame:
    """CSV por título -> série mensal do estoque DPF em mercado (tri)."""
    from io import BytesIO
    bruto = pd.read_csv(BytesIO(csv_bytes), sep=";", decimal=",",
                        thousands=".")
    colunas = {"Valor do Estoque", "Mes do Estoque", "Classe da Carteira"}
    if not colunas.issubset(bruto.columns):
        raise ValueError(f"CSV do Tesouro sem colunas esperadas: "
                         f"{list(bruto.columns)}")
    mercado = bruto[bruto["Classe da Carteira"].astype(str)
                    .str.strip().str.lower() == "mercado"]
    if mercado.empty:
        raise ValueError("CSV do Tesouro sem linhas de mercado; "
                         "cache preservado.")
    serie = (mercado.groupby("Mes do Estoque")["Valor do Estoque"]
             .sum().rename("valor").reset_index()
             .rename(columns={"Mes do Estoque": "data"}))
    serie["data"] = pd.to_datetime(serie["data"], format="%m/%Y",
                                   errors="coerce")
    serie["valor"] = pd.to_numeric(serie["valor"], errors="coerce") / 1e12
    serie = (serie.dropna().sort_values("data")
             .drop_duplicates("data", keep="last").reset_index(drop=True))
    if serie.empty or not (1 < serie["valor"].iloc[-1] < 30):
        raise ValueError("Estoque DPF agregado implausível/vazio; "
                         "cache preservado.")
    return serie


def baixar(timeout: int = 180, session=None) -> pd.DataFrame:
    if not ALLOW_NETWORK:
        raise RuntimeError("Rede desabilitada. Execute o job com "
                           "TESOURO_ALLOW_NETWORK=1.")
    from http_teto import get_com_teto
    get = session.get if session is not None else None
    meta = get_com_teto(CKAN_API, teto_total_s=min(float(timeout), 20.0), tentativas=3, timeout_conexao_s=10.0, get=get)
    meta.raise_for_status()
    recursos = meta.json()["result"]["resources"]
    csv_url = next((r["url"] for r in recursos
                    if str(r.get("format", "")).upper() == "CSV"), None)
    if not csv_url:
        raise ValueError("CKAN do Tesouro sem recurso CSV da DPF.")
    # CSV de 12,3 MB sem gzip: 21,5s fora do CI (23/12/2026) e
    # velocidade instável no mesmo host — teto de 30s estourava no
    # CI. Resumível por Range, orçamento total de 150s.
    from http_teto import get_com_teto_resumivel
    resposta = get_com_teto_resumivel(
        csv_url, teto_total_s=min(float(timeout), 150.0),
        teto_tentativa_s=50.0, get=get)
    resposta.raise_for_status()
    return agregar(resposta.content)


def salvar(df: pd.DataFrame, base_dir: Path | None = None) -> Path:
    if df is None or df.empty:
        raise ValueError("Série DPF vazia não será salva.")
    path = caminho(base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 0:
        try:
            cache = pd.read_csv(path, parse_dates=["data"])
            ref_cache = cache["data"].max()
        except Exception:
            ref_cache = pd.NaT
        if pd.notna(ref_cache) and df["data"].max() < ref_cache:
            raise RuntimeError(
                f"DPF: resposta termina em {df['data'].max():%m/%Y}, "
                f"antes do cache ({ref_cache:%m/%Y}); cache preservado.")
    saida = df.copy()
    saida["data"] = pd.to_datetime(saida["data"]).dt.strftime("%Y-%m-%d")
    salvar_csv_atomico(saida, path, index=False, encoding="utf-8")
    return path


def atualizar_divida_dpf() -> pd.DataFrame:
    df = baixar()
    salvar(df)
    return df
