# noticias.py
# -*- coding: utf-8 -*-

from __future__ import annotations

import html
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Optional
import xml.etree.ElementTree as ET

import pandas as pd

from config import ALLOW_NETWORK, NOTICIAS_CSV
from utils import _get_with_retry


RSS_AGENCIA_BRASIL_ULTIMAS = "https://agenciabrasil.ebc.com.br/rss/ultimasnoticias/feed.xml"


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _strip_html(s: str) -> str:
    s = html.unescape(str(s or ""))
    s = _TAG_RE.sub(" ", s)
    s = _WS_RE.sub(" ", s)
    return s.strip()


def _parse_pubdate(s: str) -> Optional[pd.Timestamp]:
    s = str(s or "").strip()
    if not s:
        return None

    try:
        dt = parsedate_to_datetime(s)
        # normaliza para timestamp sem tz (Streamlit/pandas tendem a preferir tz-naive)
        if dt.tzinfo is not None:
            dt = dt.astimezone(tz=None).replace(tzinfo=None)
        return pd.Timestamp(dt)
    except Exception:
        pass

    try:
        return pd.to_datetime(s, errors="coerce")
    except Exception:
        return None


def atualizar_noticias_agencia_brasil_csv(
    max_items: int = 150,
    rss_url: str = RSS_AGENCIA_BRASIL_ULTIMAS,
) -> pd.DataFrame:
    """Atualiza o CSV offline de notícias usando o RSS da Agência Brasil.

    Regras do projeto:
    - Requer `ALLOW_NETWORK=True` (rodar via job com TESOURO_ALLOW_NETWORK=1).
    - No runtime Streamlit, deve-se usar apenas `carregar_noticias_csv()`.

    CSV gerado em `data/noticias/noticias.csv` com colunas:
    - data
    - titulo
    - resumo
    - link
    - imagem_url
    - fonte
    """
    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Rode o job com TESOURO_ALLOW_NETWORK=1 para atualizar o CSV de notícias."
        )

    resp = _get_with_retry(rss_url, timeout=30)
    xml_text = resp.text

    root = ET.fromstring(xml_text)

    # RSS 2.0: <rss><channel><item>...
    channel = root.find("channel")
    if channel is None:
        raise ValueError("RSS inválido: tag <channel> não encontrada.")

    items = channel.findall("item")

    rows: list[dict] = []

    for it in items[:max_items]:
        titulo = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub = it.findtext("pubDate") or ""

        # Campos específicos desse RSS (não é padrão RSS, mas vem no feed)
        imagem_url = (it.findtext("imagem-destaque") or "").strip()

        # Description vem em HTML pesado; a gente guarda um resumo curto
        desc_html = it.findtext("description") or ""
        resumo = _strip_html(desc_html)
        if resumo:
            resumo = resumo[:320].rstrip()
            if len(resumo) == 320:
                resumo = resumo + "…"

        data_ts = _parse_pubdate(pub)

        if not titulo or not link:
            continue

        rows.append(
            {
                "data": data_ts,
                "titulo": titulo,
                "resumo": resumo,
                "link": link,
                "imagem_url": imagem_url,
                "fonte": "Agência Brasil",
                "rss_url": rss_url,
                "atualizado_em": pd.Timestamp(datetime.now()),
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        # garante schema
        df = pd.DataFrame(
            columns=[
                "data",
                "titulo",
                "resumo",
                "link",
                "imagem_url",
                "fonte",
                "rss_url",
                "atualizado_em",
            ]
        )

    # ordena desc e remove duplicados por link
    if "data" in df.columns:
        df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df = df.sort_values(["data", "titulo"], ascending=[False, True], na_position="last")
    df = df.drop_duplicates(subset=["link"], keep="first").reset_index(drop=True)

    NOTICIAS_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(NOTICIAS_CSV, index=False)

    print(f"[NOTICIAS] CSV atualizado com {len(df)} itens em {NOTICIAS_CSV}")
    return df


def carregar_noticias_csv() -> pd.DataFrame:
    """Carrega o CSV offline de notícias.

    Se não existir, retorna DataFrame vazio com schema esperado.
    """
    cols = [
        "data",
        "titulo",
        "resumo",
        "link",
        "imagem_url",
        "fonte",
        "rss_url",
        "atualizado_em",
    ]

    if not NOTICIAS_CSV.exists() or NOTICIAS_CSV.stat().st_size == 0:
        return pd.DataFrame(columns=cols)

    df = pd.read_csv(NOTICIAS_CSV)

    for c in cols:
        if c not in df.columns:
            df[c] = None

    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df["atualizado_em"] = pd.to_datetime(df["atualizado_em"], errors="coerce")

    df = df.sort_values(["data", "titulo"], ascending=[False, True], na_position="last").reset_index(drop=True)
    return df[cols]
