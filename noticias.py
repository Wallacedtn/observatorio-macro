# noticias.py
# -*- coding: utf-8 -*-

from __future__ import annotations

import hashlib
import html
import io
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

import pandas as pd
import requests
from bs4 import BeautifulSoup
from PIL import Image
from escrita_atomica import salvar_csv_atomico
try:
    import feedparser  # type: ignore
except Exception:  # pragma: no cover
    feedparser = None

from config import ALLOW_NETWORK, DATA_NOTICIAS_IMG_DIR, NOTICIAS_CSV
from utils import _get_with_retry


RSS_AGENCIA_BRASIL_ULTIMAS = "https://agenciabrasil.ebc.com.br/rss/ultimasnoticias/feed.xml"
RSS_AGENCIA_BRASIL_ECONOMIA = "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml"
RSS_AGENCIA_BRASIL_POLITICA = "https://agenciabrasil.ebc.com.br/rss/politica/feed.xml"

API_IBGE_NOTICIAS = "https://servicodados.ibge.gov.br/api/v3/noticias/"
IBGE_NEWS_BASE = "https://agenciadenoticias.ibge.gov.br"

# Complementares brasileiras (RSS público, testados ao vivo 2026-12-20):
# só complementam a Agência Brasil (fonte principal) quando trazem fato
# fresco que ela ainda não tem — a preferência é na curadoria.
RSS_INFOMONEY = "https://www.infomoney.com.br/feed/"
RSS_CNN_BRASIL = "https://www.cnnbrasil.com.br/feed/"
RSS_PODER360 = "https://www.poder360.com.br/feed/"
RSS_NEOFEED = "https://neofeed.com.br/feed/"
RSS_BRAZIL_JOURNAL = "https://braziljournal.com/feed/"

RSS_BCB_NOTICIAS = "https://www.bcb.gov.br/api/feed/sitebcb/sitefeeds/noticias"
RSS_BCB_ATAS_COPOM = "https://www.bcb.gov.br/api/feed/sitebcb/sitefeeds/atascopom"

AGENCIA_BRASIL_BASE = "https://agenciabrasil.ebc.com.br"
AGENCIA_BRASIL_ECONOMIA_URL = f"{AGENCIA_BRASIL_BASE}/economia"
AGENCIA_BRASIL_INTERNACIONAL_URL = f"{AGENCIA_BRASIL_BASE}/internacional"


# Fontes globais (institucionais) – focadas em macro/política econômica.
# Observação: RSS/Atom dessas entidades costuma ser estável; ainda assim, o updater
# deve ser resiliente a feeds fora do ar.
RSS_OECD_NEWSROOM = "https://www.oecd.org/newsroom/rss.xml"
RSS_WORLD_BANK_ALL_NEWS = "https://www.worldbank.org/en/news/all?format=rss"
RSS_BIS_PRESSRELS = "https://www.bis.org/doclist/all_pressrels.rss"
RSS_ECB_PRESS = "https://www.ecb.europa.eu/rss/press.html"
RSS_ECB_BLOG = "https://www.ecb.europa.eu/rss/blog.html"
RSS_IMF_NEWS = "https://www.imf.org/en/News/rss"

RSS_BOJ_WHATSNEW = "https://www.boj.or.jp/en/rss/whatsnew.xml"
RSS_BANK_OF_CANADA_NEWS = (
    "https://www.bankofcanada.ca/feed/?utility=news&post_type%5B0%5D=post&post_type%5B1%5D=page"
)

RSS_FED_PRESS_ALL = "https://www.federalreserve.gov/feeds/press_all.xml"
RSS_FED_PRESS_MONETARY = "https://www.federalreserve.gov/feeds/press_monetary.xml"
RSS_FED_SPEECHES = "https://www.federalreserve.gov/feeds/speeches.xml"
RSS_BOE_NEWS = "https://www.bankofengland.co.uk/rss/news"
# Energia oficial EUA (EIA Today in Energy, RSS público verificado
# 23/12/2026): contexto de petróleo/estoques p/ card de Brent; sem
# fonte de commodity, queda forte ficava sem notícia que correlacione.
RSS_EIA_TODAY_IN_ENERGY = "https://www.eia.gov/rss/todayinenergy.xml"

OECD_BASE = "https://www.oecd.org"
OECD_NEWSROOM_URL = f"{OECD_BASE}/en/about/newsroom.html"


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _extract_main_text_from_html(html_text: str) -> str:
    """Extrai texto principal (aprox.) de um HTML.

    Observação: é uma heurística leve (sem dependências pesadas). O objetivo é
    evitar que o call semanal use um 'recorte' incompleto do RSS.
    """

    s = str(html_text or "").strip()
    if not s:
        return ""

    try:
        soup = BeautifulSoup(s, "lxml")
    except Exception:
        try:
            soup = BeautifulSoup(s, "html.parser")
        except Exception:
            return ""

    for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "aside"]):
        try:
            tag.decompose()
        except Exception:
            pass

    container = soup.find("article") or soup.find("main") or soup.body or soup

    paras: list[str] = []
    for p in container.find_all("p"):
        try:
            txt = p.get_text(" ", strip=True)
        except Exception:
            continue

        txt = html.unescape(str(txt or "").strip())
        txt = _WS_RE.sub(" ", txt).strip()

        if len(txt) < 40:
            continue

        # filtros simples de boilerplate
        if re.search(r"\b(cookies?|privacidade|assine|newsletter|compartilhe|siga|publicidade)\b", txt, flags=re.IGNORECASE):
            continue
        if re.search(r"\bleia\s+tamb[eé]m\b", txt, flags=re.IGNORECASE):
            continue

        paras.append(txt)

    # Se não encontrou parágrafos, tenta fallback com texto bruto.
    if not paras:
        try:
            raw = soup.get_text(" ", strip=True)
            raw = html.unescape(str(raw or ""))
            raw = _WS_RE.sub(" ", raw).strip()
            return raw
        except Exception:
            return ""

    return "\n".join(paras).strip()


def _fetch_article_full_text(url: str, timeout: int = 25, max_attempts: int = 2) -> str:
    """Baixa HTML de um link e extrai texto principal.

    Usado apenas no job (ALLOW_NETWORK=True). No runtime Streamlit é CSV-only.
    """

    try:
        html_text = _fetch_html_text(url, timeout=timeout, max_attempts=max_attempts)
    except Exception:
        return ""
    return _extract_main_text_from_html(html_text)


_MONTHS_EN = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


def _coerce_ts(v) -> Optional[pd.Timestamp]:
    """Converte para pd.Timestamp tz-naive em horário de Brasília.

    Feed com offset (GMT, -0300...) é convertido de verdade: guardar o
    relógio da fonte como se fosse Brasília adiantava a notícia em 3h
    (pubDate GMT) e empurrava notícia da noite pro dia seguinte.
    Meia-noite exata na fonte = só data, sem hora: mantém o dia e
    00:00, pra ninguém inventar horário que a fonte não deu.
    """

    if v is None:
        return None
    ts = None
    if isinstance(v, str):
        # RFC822 de feed ("Mon, 21 Dec 2026 17:52:19 GMT"): o pandas
        # ignora o GMT e devolve o relógio da fonte como se fosse local.
        try:
            ts = parsedate_to_datetime(v)
        except Exception:
            ts = None
    if ts is None:
        try:
            ts = pd.to_datetime(v, errors="coerce")
        except Exception:
            return None
    if ts is None or pd.isna(ts):
        return None
    ts = pd.Timestamp(ts)
    if ts.tz is not None:
        if (ts.hour, ts.minute, ts.second) == (0, 0, 0):
            return ts.tz_localize(None)
        ts = ts.tz_convert("America/Sao_Paulo").tz_localize(None)
    return ts


def _infer_date_from_link(fonte: str, link: str) -> Optional[pd.Timestamp]:
    """Fallback de data quando o feed não fornece pubDate/updated.

    Importante: usamos heurísticas por fonte/padrão de URL.
    Isso mantém o filtro de mês funcionando (principal problema do Global vazio).
    """

    f = str(fonte or "").strip().lower()
    u = str(link or "").strip()
    if not u:
        return None

    # 1) Padrão genérico /YYYY/MM/DD/
    m = re.search(r"/(20\d{2})/(0\d|1[0-2])/(0\d|[12]\d|3[01])(/|\b)", u)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return pd.Timestamp(year=y, month=mo, day=d)
        except Exception:
            pass

    # 2) Fed: ...20251215a.htm (8 dígitos)
    if "federalreserve" in u or f == "fed" or " fed" in f:
        m = re.search(r"(20\d{2})(0\d|1[0-2])([0-2]\d|3[01])", u)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            try:
                return pd.Timestamp(year=y, month=mo, day=d)
            except Exception:
                pass

    # 3) ECB: ecb.pr251219_1 / ecb.sp251203_1 (YYMMDD)
    if "ecb.europa.eu" in u or f == "ecb" or "ecb" in f:
        m = re.search(r"\b(?:pr|sp)(\d{2})(\d{2})(\d{2})\b", u, flags=re.IGNORECASE)
        if m:
            yy, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            y = 2000 + yy
            try:
                return pd.Timestamp(year=y, month=mo, day=d)
            except Exception:
                pass
        m = re.search(r"ecb\.(?:pr|sp)(\d{2})(\d{2})(\d{2})", u, flags=re.IGNORECASE)
        if m:
            yy, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            y = 2000 + yy
            try:
                return pd.Timestamp(year=y, month=mo, day=d)
            except Exception:
                pass

    # 4) BIS: /press/p251112.htm (YYMMDD)
    if "bis.org" in u or f == "bis" or "bis" in f:
        m = re.search(r"/p(\d{2})(\d{2})(\d{2})\.htm", u, flags=re.IGNORECASE)
        if m:
            yy, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            y = 2000 + yy
            try:
                return pd.Timestamp(year=y, month=mo, day=d)
            except Exception:
                pass

    # 5) BoE: /2025/december/... ou slug ...-19-december-2025
    if "bankofengland.co.uk" in u or "bank of england" in f:
        m = re.search(
            r"-(\d{1,2})-(january|february|march|april|may|june|july|august|september|october|november|december)-(20\d{2})\b",
            u,
            flags=re.IGNORECASE,
        )
        if m:
            d = int(m.group(1))
            mo = _MONTHS_EN.get(m.group(2).lower())
            y = int(m.group(3))
            if mo:
                try:
                    return pd.Timestamp(year=y, month=mo, day=d)
                except Exception:
                    pass

        m = re.search(
            r"/(20\d{2})/(january|february|march|april|may|june|july|august|september|october|november|december)/",
            u,
            flags=re.IGNORECASE,
        )
        if m:
            y = int(m.group(1))
            mo = _MONTHS_EN.get(m.group(2).lower())
            if mo:
                try:
                    # Sem dia explícito no link: usa dia 1 (suficiente para filtro por mês).
                    return pd.Timestamp(year=y, month=mo, day=1)
                except Exception:
                    pass

    return None


def _normalize_item_date(raw_date, fonte: str, link: str) -> Optional[pd.Timestamp]:
    ts = _coerce_ts(raw_date)
    if ts is not None:
        return ts
    return _infer_date_from_link(fonte=fonte, link=link)


def _first_nonempty(*vals: str) -> str:
    for v in vals:
        v = str(v or "").strip()
        if v:
            return v
    return ""


_DEFAULT_FEED_HEADERS = {
    # UA identificado do Observatório (mesmo do http_teto): o UA
    # antigo "TesouroMacroDashboard" sobrescrevia o cabeçalho do
    # get_com_teto e desfazia a correção de WAF gov de 22/12/2026
    # justamente nos feeds gov (Agência Brasil/EBC, BCB, IBGE).
    "User-Agent": ("Mozilla/5.0 (compatible; ObservatorioMacro/1.0; "
                   "+https://wallacedtn.github.io/observatorio-macro/)"),
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9",
}


def _fetch_feed_text(url: str, timeout: int = 30, max_attempts: int = 2) -> str:
    """GET resiliente para feeds (com headers) – usado apenas no job (ALLOW_NETWORK=True)."""

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Rode o job com TESOURO_ALLOW_NETWORK=1 para atualizar notícias."
        )

    url = str(url or "").strip()
    if not url:
        raise ValueError("URL vazia")

    last_exc: Optional[Exception] = None
    for attempt in range(1, int(max_attempts) + 1):
        try:
            from http_teto import get_com_teto
            r = get_com_teto(url, headers=_DEFAULT_FEED_HEADERS,
                             teto_total_s=min(float(timeout), 15.0), tentativas=1)
            r.raise_for_status()
            return r.text
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            last_exc = e
            if attempt >= int(max_attempts):
                raise
        except requests.exceptions.RequestException as e:
            # 4xx/5xx: não adianta retry aqui
            raise e

    if last_exc:
        raise last_exc
    raise RuntimeError("Falha inesperada ao baixar feed")


def _fetch_json_payload(
    url: str,
    *,
    params: Optional[dict] = None,
    timeout: int = 30,
    max_attempts: int = 2,
) -> Any:
    """GET resiliente para APIs JSON usadas apenas no job de atualização."""

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Rode o job com TESOURO_ALLOW_NETWORK=1 para atualizar notícias."
        )

    last_exc: Optional[Exception] = None
    for attempt in range(1, int(max_attempts) + 1):
        try:
            from http_teto import get_com_teto
            response = get_com_teto(
                str(url),
                params=params or {},
                headers=_DEFAULT_FEED_HEADERS,
                teto_total_s=min(float(timeout), 15.0), tentativas=1,
            )
            response.raise_for_status()
            return response.json()
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            last_exc = exc
            if attempt >= int(max_attempts):
                raise
        except (requests.exceptions.RequestException, ValueError):
            raise

    if last_exc:
        raise last_exc
    raise RuntimeError("Falha inesperada ao baixar JSON")


def _ibge_abs_url(value: object) -> str:
    url = str(value or "").strip()
    if not url:
        return ""
    if url.startswith(("http://", "https://")):
        return url
    if url.startswith("//"):
        return "https:" + url
    return IBGE_NEWS_BASE + "/" + url.lstrip("/")


def _parse_ibge_api_items(payload: Any) -> list[dict]:
    """Normaliza a API pública de notícias do IBGE para o schema editorial."""

    if isinstance(payload, dict):
        items = payload.get("items") or payload.get("conteudo") or []
    elif isinstance(payload, list):
        items = payload
    else:
        items = []

    rows: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = _first_nonempty(item.get("titulo"), item.get("title"))
        link = _ibge_abs_url(_first_nonempty(item.get("link"), item.get("url")))
        if not title or not link:
            continue

        raw_date = _first_nonempty(
            item.get("data_publicacao"),
            item.get("data"),
            item.get("date"),
        )
        try:
            date_value = pd.to_datetime(raw_date, errors="coerce", dayfirst=True)
        except Exception:
            date_value = None

        summary = _strip_html(
            _first_nonempty(
                item.get("introducao"),
                item.get("resumo"),
                item.get("summary"),
            )
        )
        if len(summary) > 520:
            summary = summary[:520].rsplit(" ", 1)[0].rstrip() + "…"

        image = _ibge_abs_url(
            _first_nonempty(
                item.get("imagem_destaque"),
                item.get("imagem_intro"),
                item.get("imagem"),
            )
        )
        rows.append(
            {
                "data": date_value,
                "titulo": title,
                "resumo": summary,
                "link": link,
                "imagem_url": image,
                "rss_url": API_IBGE_NOTICIAS,
            }
        )
    return rows


def _fetch_html_text(url: str, timeout: int = 30, max_attempts: int = 2) -> str:
    """GET resiliente para páginas HTML (com headers) – usado apenas no job (ALLOW_NETWORK=True)."""

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Rode o job com TESOURO_ALLOW_NETWORK=1 para atualizar notícias."
        )

    url = str(url or "").strip()
    if not url:
        raise ValueError("URL vazia")

    last_exc: Optional[Exception] = None
    for attempt in range(1, int(max_attempts) + 1):
        try:
            from http_teto import get_com_teto
            r = get_com_teto(url, headers=_DEFAULT_FEED_HEADERS,
                             teto_total_s=min(float(timeout), 15.0), tentativas=1)
            r.raise_for_status()
            return r.text
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            last_exc = e
            if attempt >= int(max_attempts):
                raise
        except requests.exceptions.RequestException as e:
            raise e

    if last_exc:
        raise last_exc
    raise RuntimeError("Falha inesperada ao baixar HTML")


def _agencia_abs_url(href: str) -> str:
    href = str(href or "").strip()
    if not href:
        return ""
    if href.startswith(("http://", "https://")):
        return href
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return AGENCIA_BRASIL_BASE + href
    return AGENCIA_BRASIL_BASE + "/" + href.lstrip("/")


def _oecd_abs_url(href: str) -> str:
    href = str(href or "").strip()
    if not href:
        return ""
    if href.startswith(("http://", "https://")):
        return href
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return OECD_BASE + href
    return OECD_BASE + "/" + href.lstrip("/")


def _scrape_oecd_newsroom_links(
    max_links: int = 140,
) -> list[str]:
    """Coleta links recentes da OECD (Newsroom) via HTML.

    Motivo: o RSS do OECD frequentemente responde 403 no job.
    """

    links: list[str] = []
    seen: set[str] = set()

    try:
        html_text = _fetch_html_text(OECD_NEWSROOM_URL, timeout=25, max_attempts=2)
    except Exception:
        return links

    patterns = [
        r'href="(/en/about/news/press-releases/\d{4}/\d{2}/[^"]+\.html)"',
        r'href="(/en/data/insights/statistical-releases/\d{4}/\d{2}/[^"]+\.html)"',
        r'href="(/en/about/news/speech-statements/\d{4}/\d{2}/[^"]+\.html)"',
        r'href="(/en/about/news/media-advisories/\d{4}/\d{2}/[^"]+\.html)"',
    ]

    found: list[str] = []
    for pat in patterns:
        try:
            found.extend(re.findall(pat, html_text, flags=re.IGNORECASE))
        except Exception:
            pass

    for href in found:
        u = _oecd_abs_url(href)
        if not u or u in seen:
            continue
        seen.add(u)
        links.append(u)
        if len(links) >= int(max_links):
            break

    return links


def _parse_oecd_artigo(url: str) -> Optional[dict]:
    """Extrai título/data/resumo/imagem de uma página da OECD."""

    url = str(url or "").strip()
    if not url:
        return None

    try:
        html_text = _fetch_html_text(url, timeout=25, max_attempts=2)
    except Exception:
        return None

    def _meta(prop_or_name: str) -> str:
        pat1 = rf'<meta[^>]+property="{re.escape(prop_or_name)}"[^>]+content="([^"]+)"'
        pat2 = rf'<meta[^>]+name="{re.escape(prop_or_name)}"[^>]+content="([^"]+)"'
        m = re.search(pat1, html_text, flags=re.IGNORECASE)
        if not m:
            m = re.search(pat2, html_text, flags=re.IGNORECASE)
        return html.unescape((m.group(1) or "").strip()) if m else ""

    title = _first_nonempty(_meta("og:title"), "")
    img = _first_nonempty(_meta("og:image"), "")
    desc = _first_nonempty(_meta("og:description"), _meta("description"), "")

    if not title:
        m = re.search(r"<h1[^>]*>(.*?)</h1>", html_text, flags=re.IGNORECASE | re.DOTALL)
        if m:
            title = _strip_html(m.group(1))

    # Data costuma aparecer como: "Press release 19 December 2025"
    data_ts = None
    m = re.search(
        r"(?:Press release|Media advisory|Speech|Statement|Statistical(?: news)? release)\s+(\d{1,2}\s+[A-Za-z]+\s+\d{4})",
        html_text,
        flags=re.IGNORECASE,
    )
    if m:
        try:
            data_ts = pd.to_datetime((m.group(1) or "").strip(), errors="coerce")
        except Exception:
            data_ts = None

    resumo = _strip_html(desc)
    if not resumo:
        m = re.search(r"<p[^>]*>(.*?)</p>", html_text, flags=re.IGNORECASE | re.DOTALL)
        if m:
            resumo = _strip_html(m.group(1))

    if resumo:
        resumo = resumo[:520].rstrip()
        if len(resumo) == 520:
            resumo = resumo + "…"

    if not title:
        return None

    return {
        "data": data_ts,
        "titulo": title,
        "resumo": resumo,
        "link": url,
        "imagem_url": img,
        "rss_url": OECD_NEWSROOM_URL,
    }


def _scrape_agencia_brasil_listagem_economia(
    max_pages: int = 10,
    max_links: int = 160,
) -> list[str]:
    """Coleta links da listagem de Economia da Agência Brasil.

    Observação: isso é uma alternativa ao RSS quando o feed vem curto.
    """

    links: list[str] = []
    seen: set[str] = set()

    for page in range(int(max_pages)):
        url = AGENCIA_BRASIL_ECONOMIA_URL
        if page > 0:
            url = f"{AGENCIA_BRASIL_ECONOMIA_URL}?page={page}"

        try:
            html_text = _fetch_html_text(url, timeout=25, max_attempts=2)
        except Exception:
            break

        # Links típicos: /economia/noticia/2025-12/<slug>
        found = re.findall(r'href="(/economia/noticia/[^"]+)"', html_text, flags=re.IGNORECASE)
        if not found:
            # fallback: alguns templates usam links absolutos
            found = re.findall(r'href="(https?://agenciabrasil\.ebc\.com\.br/economia/noticia/[^"]+)"', html_text, flags=re.IGNORECASE)

        new_any = False
        for href in found:
            abs_url = _agencia_abs_url(href)
            if not abs_url or abs_url in seen:
                continue
            seen.add(abs_url)
            links.append(abs_url)
            new_any = True
            if len(links) >= int(max_links):
                return links

        if not new_any:
            break

    return links


def _scrape_agencia_brasil_listagem_internacional(
    max_pages: int = 10,
    max_links: int = 160,
) -> list[str]:
    """Coleta links da listagem Internacional da Agência Brasil.

    Observação: isso complementa fontes globais com itens em PT-BR.
    """

    links: list[str] = []
    seen: set[str] = set()

    for page in range(int(max_pages)):
        url = AGENCIA_BRASIL_INTERNACIONAL_URL
        if page > 0:
            url = f"{AGENCIA_BRASIL_INTERNACIONAL_URL}?page={page}"

        try:
            html_text = _fetch_html_text(url, timeout=25, max_attempts=2)
        except Exception:
            break

        # Links típicos: /internacional/noticia/2025-12/<slug>
        found = re.findall(r'href="(/internacional/noticia/[^"]+)"', html_text, flags=re.IGNORECASE)
        if not found:
            found = re.findall(
                r'href="(https?://agenciabrasil\.ebc\.com\.br/internacional/noticia/[^"]+)"',
                html_text,
                flags=re.IGNORECASE,
            )

        new_any = False
        for href in found:
            abs_url = _agencia_abs_url(href)
            if not abs_url or abs_url in seen:
                continue
            seen.add(abs_url)
            links.append(abs_url)
            new_any = True
            if len(links) >= int(max_links):
                return links

        if not new_any:
            break

    return links


def _parse_agencia_brasil_artigo(url: str) -> Optional[dict]:
    """Extrai título/data/resumo/imagem de uma página de notícia da Agência Brasil."""

    url = str(url or "").strip()
    if not url:
        return None

    try:
        html_text = _fetch_html_text(url, timeout=25, max_attempts=2)
    except Exception:
        return None

    def _meta(prop_or_name: str) -> str:
        # tenta property="og:*" e name="description" etc.
        pat1 = rf'<meta[^>]+property="{re.escape(prop_or_name)}"[^>]+content="([^"]+)"'
        pat2 = rf'<meta[^>]+name="{re.escape(prop_or_name)}"[^>]+content="([^"]+)"'
        m = re.search(pat1, html_text, flags=re.IGNORECASE)
        if not m:
            m = re.search(pat2, html_text, flags=re.IGNORECASE)
        return html.unescape((m.group(1) or "").strip()) if m else ""

    title = _first_nonempty(_meta("og:title"), "")
    img = _first_nonempty(_meta("og:image"), _meta("og:image:secure_url"), "")
    desc = _first_nonempty(_meta("og:description"), _meta("description"), "")

    # Data: article:published_time costuma existir.
    published = _first_nonempty(_meta("article:published_time"), "")
    if not published:
        # fallback: <time datetime="...">
        m = re.search(r'<time[^>]+datetime="([^"]+)"', html_text, flags=re.IGNORECASE)
        if m:
            published = (m.group(1) or "").strip()

    data_ts = _coerce_ts(published)

    # Fallbacks de título/resumo quando meta falhar
    if not title:
        m = re.search(r"<h1[^>]*>(.*?)</h1>", html_text, flags=re.IGNORECASE | re.DOTALL)
        if m:
            title = _strip_html(m.group(1))

    resumo = _strip_html(desc)
    if not resumo:
        # primeira tag <p> do corpo
        m = re.search(r"<p[^>]*>(.*?)</p>", html_text, flags=re.IGNORECASE | re.DOTALL)
        if m:
            resumo = _strip_html(m.group(1))

    # Fallback de imagem quando og:image não vier.
    # Em algumas páginas a imagem está apenas no corpo (<img src="...">).
    if not img:
        try:
            candidates = re.findall(r"<img[^>]+src=\"([^\"]+)\"", html_text, flags=re.IGNORECASE)
            candidates = [html.unescape((c or "").strip()) for c in candidates]
            preferred = [c for c in candidates if "sites/default/files" in c]
            img = _first_nonempty(*(preferred[:1] or candidates[:1] or [""]))
        except Exception:
            img = ""

    if img:
        img = _agencia_abs_url(img)

    if resumo:
        resumo = resumo[:520].rstrip()
        if len(resumo) == 520:
            resumo = resumo + "…"

    if not title:
        return None

    return {
        "data": data_ts,
        "titulo": title,
        "resumo": resumo,
        "link": url,
        "imagem_url": img,
        "rss_url": AGENCIA_BRASIL_ECONOMIA_URL,
    }


def _baixar_thumbnails_balanceado(
    df: pd.DataFrame,
    out_dir: Path,
    max_imagens: int,
) -> pd.DataFrame:
    """Baixa thumbnails priorizando itens mais recentes e evitando que um escopo zere o outro."""

    if df is None or df.empty or int(max_imagens) <= 0:
        return df

    if "imagem_local" not in df.columns:
        df["imagem_local"] = ""

    # Coluna auxiliar de ordenação (mais recentes primeiro)
    try:
        df["__data_sort"] = pd.to_datetime(df.get("data"), errors="coerce")
    except Exception:
        df["__data_sort"] = pd.NaT

    def _iter_idx_sorted(mask: Optional[pd.Series] = None) -> list[int]:
        try:
            work = df
            if mask is not None:
                work = df.loc[mask]
            return (
                work.sort_values(["__data_sort"], ascending=[False], na_position="last")
                .index.astype(int)
                .tolist()
            )
        except Exception:
            return df.index.astype(int).tolist()

    downloaded = 0

    # Se houver escopo, reserva metade para Global e metade para Brasil.
    escopo_vals = set()
    if "escopo" in df.columns:
        try:
            escopo_vals = set(df["escopo"].fillna("").astype(str).str.strip().tolist())
        except Exception:
            escopo_vals = set()

    scopes = [s for s in ["Global", "Brasil"] if s in escopo_vals]
    quotas: dict[Optional[str], int] = {}
    if len(scopes) >= 2:
        q_base = int(max_imagens) // 2
        quotas["Global"] = q_base
        quotas["Brasil"] = int(max_imagens) - q_base
    elif len(scopes) == 1:
        quotas[scopes[0]] = int(max_imagens)
    else:
        quotas[None] = int(max_imagens)

    # 1) Passo com quotas por escopo (quando disponível)
    for scope, quota in quotas.items():
        if downloaded >= int(max_imagens):
            break

        scope_downloaded = 0
        mask = None
        if scope is not None and "escopo" in df.columns:
            mask = df["escopo"].fillna("").astype(str).str.strip().eq(scope)

        for idx in _iter_idx_sorted(mask):
            if downloaded >= int(max_imagens) or scope_downloaded >= int(quota):
                break

            cur_local = str(df.at[idx, "imagem_local"] or "").strip()
            if cur_local:
                continue

            url = str(df.at[idx, "imagem_url"] or "").strip()
            if not url:
                continue

            try:
                fname = _download_thumbnail_webp(url, out_dir)
            except Exception:
                fname = None

            if fname:
                df.at[idx, "imagem_local"] = fname
                downloaded += 1
                scope_downloaded += 1

    # 2) Se sobrar orçamento, preenche com qualquer item mais recente sem imagem
    if downloaded < int(max_imagens):
        for idx in _iter_idx_sorted(None):
            if downloaded >= int(max_imagens):
                break

            cur_local = str(df.at[idx, "imagem_local"] or "").strip()
            if cur_local:
                continue

            url = str(df.at[idx, "imagem_url"] or "").strip()
            if not url:
                continue

            try:
                fname = _download_thumbnail_webp(url, out_dir)
            except Exception:
                fname = None

            if fname:
                df.at[idx, "imagem_local"] = fname
                downloaded += 1

    try:
        df = df.drop(columns=["__data_sort"])
    except Exception:
        pass
    return df


def _extract_image_url_from_item(it: ET.Element) -> str:
    """Tenta extrair URL de imagem de um item RSS com alguns fallbacks comuns."""

    # 1) Tag específica do feed (não padrão RSS)
    imagem_url = (it.findtext("imagem-destaque") or "").strip()
    if imagem_url:
        return imagem_url

    # 2) Media RSS (Yahoo MRSS): <media:content url="..."> / <media:thumbnail url="...">
    ns_mrss = "http://search.yahoo.com/mrss/"
    try:
        m = it.find(f"{{{ns_mrss}}}content")
        if m is not None:
            url = (m.attrib.get("url") or "").strip()
            if url:
                return url
    except Exception:
        pass

    try:
        m = it.find(f"{{{ns_mrss}}}thumbnail")
        if m is not None:
            url = (m.attrib.get("url") or "").strip()
            if url:
                return url
    except Exception:
        pass

    # 3) RSS enclosure: <enclosure url="..." type="image/jpeg" ...>
    try:
        enc = it.find("enclosure")
        if enc is not None:
            url = (enc.attrib.get("url") or "").strip()
            typ = (enc.attrib.get("type") or "").strip().lower()
            if url and ("image" in typ or url.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))):
                return url
    except Exception:
        pass

    # 4) Fallback: procurar <img src="..."> em description
    try:
        desc_html = it.findtext("description") or ""
        m = re.search(r"<img[^>]+src=\"([^\"]+)\"", desc_html, flags=re.IGNORECASE)
        if m:
            return (m.group(1) or "").strip()
    except Exception:
        pass

    return ""


def _strip_html(s: str) -> str:
    s = html.unescape(str(s or ""))
    s = _TAG_RE.sub(" ", s)
    s = _WS_RE.sub(" ", s)
    return s.strip()


def _parse_pubdate(s: str) -> Optional[pd.Timestamp]:
    s = str(s or "").strip()
    if not s:
        return None

    # RFC822/RFC2822 e ISO: _coerce_ts converte pra Brasília
    # (astimezone(tz=None) usava o fuso da máquina: UTC no CI).
    return _coerce_ts(s)


def _safe_url_hash(url: str) -> str:
    url = str(url or "").strip()
    try:
        return hashlib.sha1(url.encode("utf-8"), usedforsecurity=False).hexdigest()
    except TypeError:
        # compat: Python/OpenSSL builds que não suportam usedforsecurity
        return hashlib.sha1(url.encode("utf-8")).hexdigest()


def _download_thumbnail_webp(url: str, out_dir: Path) -> Optional[str]:
    """Baixa a imagem e salva como WEBP comprimido.

    Retorna o nome do arquivo (basename) salvo, ou None se falhar.
    """

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Rode o job com TESOURO_ALLOW_NETWORK=1 para baixar thumbnails."
        )

    url = str(url or "").strip()
    if not url:
        return None

    out_dir.mkdir(parents=True, exist_ok=True)
    out_name = f"{_safe_url_hash(url)}.webp"
    out_path = out_dir / out_name
    if out_path.exists() and out_path.stat().st_size > 0:
        return out_name

    # download com limite de bytes para evitar arquivos muito grandes
    max_bytes = 1_800_000  # ~1.8MB antes de comprimir

    try:
        import time as _time
        _prazo_img = _time.monotonic() + 15.0
        with requests.get(url, headers=_DEFAULT_FEED_HEADERS, timeout=(3, 8), stream=True, allow_redirects=True) as r:
            r.raise_for_status()
            content = bytearray()
            for chunk in r.iter_content(chunk_size=64 * 1024):
                if _time.monotonic() > _prazo_img:
                    return None
                if not chunk:
                    continue
                content.extend(chunk)
                if len(content) > max_bytes:
                    return None
    except Exception:
        return None

    try:
        img = Image.open(io.BytesIO(bytes(content)))
        img.load()
        if img.mode != "RGB":
            img = img.convert("RGB")

        # thumbnail: mantém proporção
        img.thumbnail((900, 900))
        img.save(out_path, format="WEBP", quality=75, method=6)
        if out_path.exists() and out_path.stat().st_size > 0:
            return out_name
        return None
    except Exception:
        try:
            if out_path.exists():
                out_path.unlink()
        except Exception:
            pass
        return None


def _economia_score(text: str) -> int:
    """Score simples para filtrar apenas temas econômicos/política econômica.

    Regras:
    - Score >= 1 => relevante.
    - Palavras de veto derrubam para 0 (esporte, cultura, entretenimento etc.).
    - Casamento com fronteira de palavra sobre texto sem acento:
      substring solta fazia "importância" virar importação (Mpox,
      22/12 noite), "parte" vetar por "arte", "série histórica"
      vetar por "série" e "gás" não pontuar por falta de acento.
    """
    import unicodedata

    bruto = unicodedata.normalize("NFKD", str(text or ""))
    t = "".join(c for c in bruto if not unicodedata.combining(c)).lower()
    if not t.strip():
        return 0

    veto = (
        r"futebol|campeonato|copa\b|olimp\w*|nba|tenis|show\b|festival|"
        r"cinema|filme|serie de tv|celebr\w*|musica|novela|teatro|"
        r"arte\b|cultura|religiao"
    )
    if re.search(r"\b(?:" + veto + r")", t):
        return 0

    # Keywords PT/EN (macro, política econômica, mercado, fiscal/
    # monetário, trabalho etc.), radicais onde a família é econômica.
    kw = (
        r"econom\w*|macro|fiscal|orcamento|tribut\w*|imposto|taxa\b|"
        r"juros|interest rates?|policy rates?|rate (?:cut|hike)|selic|"
        r"copom|banco central|central bank|monetary|policy decision|"
        r"refinancing|liquidity|prudential|supervis\w*|"
        r"financial stability|infl\w*|ipca|cpi|wages?|gdp|pib|"
        r"crescimento|growth|recess\w*|desemp\w*|unemploy\w*|jobs|"
        r"emprego|salario|renda|credito|cambio|dolar|trade|comercio|"
        r"balanca|exporta\w*|importa(?:cao|coes)?\b|importam|importou|"
        r"imports?\b|tariff|tarifa|commodit\w*|oil\b|petroleo|energia|"
        r"gas\b|bonds|yield|treasury|market|bolsa|acoes|invest\w*|"
        r"financ\w*|loan|financing|debt|divida|deficit|superavit|"
        r"primary balance|governo|congresso|senado|parlament\w*|"
        r"minist\w*|decreto|regula\w*"
    )
    return len(re.findall(r"\b(?:" + kw + r")", t))


def _is_economia_related(title: str, summary: str, min_score: int = 1) -> bool:
    text = f"{title}\n{summary}"
    return _economia_score(text) >= int(min_score)


def _atom_find_text(entry: ET.Element, tag_local: str) -> str:
    ns_atom = "http://www.w3.org/2005/Atom"
    try:
        v = entry.findtext(f"{{{ns_atom}}}{tag_local}")
        return (v or "").strip()
    except Exception:
        return ""


def _extract_image_url_from_atom_entry(entry: ET.Element) -> str:
    # tenta MRSS sob Atom entry
    ns_mrss = "http://search.yahoo.com/mrss/"

    try:
        m = entry.find(f"{{{ns_mrss}}}content")
        if m is not None:
            url = (m.attrib.get("url") or "").strip()
            if url:
                return url
    except Exception:
        pass

    try:
        m = entry.find(f"{{{ns_mrss}}}thumbnail")
        if m is not None:
            url = (m.attrib.get("url") or "").strip()
            if url:
                return url
    except Exception:
        pass

    return ""


def _parse_feed_items(xml_text: str, rss_url: str) -> list[dict]:
    """Parseia RSS/Atom em uma lista normalizada de itens.

    Preferência: `feedparser` (suporta RSS 1.0/2.0/Atom e tolera feeds “sujos”).
    Fallback: parser XML simples para RSS 2.0/Atom.
    """

    xml_text = str(xml_text or "")

    # 1) feedparser (robusto, suporta RSS 1.0 do BIS)
    if feedparser is not None:
        try:
            fp = feedparser.parse(xml_text)
            entries = getattr(fp, "entries", None) or []
            rows_fp: list[dict] = []

            def _entry_dt(e: dict) -> Optional[pd.Timestamp]:
                try:
                    stt = e.get("published_parsed") or e.get("updated_parsed")
                    if stt:
                        # *_parsed do feedparser é UTC. Converter pra
                        # Brasília; meia-noite UTC exata = só data.
                        ts = pd.Timestamp(datetime(*stt[:6]), tz="UTC")
                        if (ts.hour, ts.minute, ts.second) == (0, 0, 0):
                            return ts.tz_localize(None)
                        return ts.tz_convert(
                            "America/Sao_Paulo").tz_localize(None)
                except Exception:
                    pass
                try:
                    # Alguns feeds (ex.: RSS 1.0/RDF) usam chaves como "date".
                    # Alguns feeds do Bank of Canada trazem a data em campos "cb:*".
                    s = _first_nonempty(
                        e.get("published"),
                        e.get("updated"),
                        e.get("dc_date"),
                        e.get("date"),
                        e.get("cb_occurrencedate"),
                        e.get("cb_occurrenceDate"),
                    )
                    return _coerce_ts(s)
                except Exception:
                    return None

            def _entry_image(e: dict) -> str:
                try:
                    mt = e.get("media_thumbnail")
                    if mt and isinstance(mt, list) and mt:
                        u = (mt[0].get("url") or "").strip()
                        if u:
                            return u
                except Exception:
                    pass

                # Alguns feeds usam chaves customizadas (ex.: Agência Brasil costuma ter "imagem-destaque").
                try:
                    for k in (
                        "imagem-destaque",
                        "imagem_destaque",
                        "imagemdestaque",
                        "image",
                        "image_url",
                    ):
                        u = str(e.get(k) or "").strip()
                        if u.startswith(("http://", "https://")):
                            return u
                except Exception:
                    pass

                try:
                    mc = e.get("media_content")
                    if mc and isinstance(mc, list) and mc:
                        u = (mc[0].get("url") or "").strip()
                        if u:
                            return u
                except Exception:
                    pass

                try:
                    for ln in (e.get("links") or []):
                        href = (ln.get("href") or "").strip()
                        typ = (ln.get("type") or "").strip().lower()
                        rel = (ln.get("rel") or "").strip().lower()
                        if not href:
                            continue
                        if rel == "enclosure" and (
                            "image" in typ
                            or href.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
                        ):
                            return href
                except Exception:
                    pass

                # Fallback final: procurar <img src="..."> no HTML do summary/description/content.
                try:
                    html_blob = _first_nonempty(
                        e.get("summary"),
                        e.get("description"),
                        (e.get("content") or [{}])[0].get("value") if isinstance(e.get("content"), list) else "",
                    )
                    m = re.search(r"<img[^>]+src=\"([^\"]+)\"", str(html_blob or ""), flags=re.IGNORECASE)
                    if m:
                        u = (m.group(1) or "").strip()
                        if u.startswith(("http://", "https://")):
                            return u
                except Exception:
                    pass

                return ""

            for e in entries:
                title = str(e.get("title") or "").strip()
                link = str(e.get("link") or "").strip()
                summary_html = _first_nonempty(
                    e.get("summary"),
                    e.get("description"),
                    (e.get("content") or [{}])[0].get("value") if isinstance(e.get("content"), list) else "",
                )
                resumo = _strip_html(summary_html)
                if resumo:
                    resumo = resumo[:520].rstrip()
                    if len(resumo) == 520:
                        resumo = resumo + "…"

                if title and link:
                    rows_fp.append(
                        {
                            "data": _entry_dt(e),
                            "titulo": title,
                            "resumo": resumo,
                            "link": link,
                            "imagem_url": _entry_image(e),
                            "rss_url": rss_url,
                        }
                    )

            if rows_fp:
                return rows_fp
        except Exception:
            pass

    # 2) fallback XML (RSS 2.0 / Atom)
    rows: list[dict] = []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return rows

    tag = (root.tag or "").lower()

    # Atom
    if tag.endswith("feed"):
        ns_atom = "http://www.w3.org/2005/Atom"
        entries = root.findall(f"{{{ns_atom}}}entry")
        for e in entries:
            title = _atom_find_text(e, "title")
            summary_html = _atom_find_text(e, "summary")
            if not summary_html:
                summary_html = _atom_find_text(e, "content")

            # link: prefere rel="alternate"
            link = ""
            try:
                for ln in e.findall(f"{{{ns_atom}}}link"):
                    rel = (ln.attrib.get("rel") or "").strip().lower()
                    href = (ln.attrib.get("href") or "").strip()
                    if not href:
                        continue
                    if rel == "alternate":
                        link = href
                        break
                    if not link:
                        link = href
            except Exception:
                link = ""

            published = _atom_find_text(e, "published")
            updated = _atom_find_text(e, "updated")
            data_ts = _coerce_ts(published or updated)

            imagem_url = _extract_image_url_from_atom_entry(e)

            resumo = _strip_html(summary_html)
            if resumo:
                resumo = resumo[:520].rstrip()
                if len(resumo) == 520:
                    resumo = resumo + "…"

            if title and link:
                rows.append(
                    {
                        "data": data_ts,
                        "titulo": title,
                        "resumo": resumo,
                        "link": link,
                        "imagem_url": imagem_url,
                        "rss_url": rss_url,
                    }
                )

        return rows

    # RSS 2.0
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Feed inválido: tag <channel> não encontrada.")

    items = channel.findall("item")
    for it in items:
        titulo = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub = it.findtext("pubDate") or ""

        imagem_url = _extract_image_url_from_item(it)

        desc_html = it.findtext("description") or ""
        resumo = _strip_html(desc_html)
        if resumo:
            resumo = resumo[:520].rstrip()
            if len(resumo) == 520:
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
                "rss_url": rss_url,
            }
        )

    return rows


def atualizar_noticias_multifonte_csv(
    max_items_por_fonte: int = 80,
    max_total: int = 320,
    baixar_imagens: bool = True,
    max_imagens: int = 40,
    somente_economia: bool = True,
    min_score_economia: int = 1,
    baixar_conteudo: bool = True,
    max_conteudo_items: int = 90,
    conteudo_max_chars: int = 15000,
    conteudo_lookback_days: int = 45,
    preservar_cache_days: int = 60,
) -> pd.DataFrame:
    """Atualiza o CSV offline de notícias com múltiplas fontes (Brasil + Global).

    - Requer `ALLOW_NETWORK=True`.
    - Aplica filtro de relevância econômica/política econômica.
    """

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Rode o job com TESOURO_ALLOW_NETWORK=1 para atualizar o CSV de notícias."
        )

    fontes = [
        # Brasil — fontes primárias para decisões e divulgações oficiais.
        {
            "fonte": "Banco Central do Brasil",
            "rss_url": RSS_BCB_NOTICIAS,
            "escopo": "Brasil",
        },
        {
            "fonte": "Banco Central do Brasil",
            "rss_url": RSS_BCB_ATAS_COPOM,
            "escopo": "Brasil",
        },
        # Brasil (alta qualidade, foco em economia / política econômica)
        {
            "fonte": "Agência Brasil",
            "rss_url": RSS_AGENCIA_BRASIL_ECONOMIA,
            "escopo": "Brasil",
        },
        {
            "fonte": "Agência Brasil",
            "rss_url": RSS_AGENCIA_BRASIL_POLITICA,
            "escopo": "Brasil",
        },
        {
            "fonte": "Agência Brasil",
            "rss_url": RSS_AGENCIA_BRASIL_ULTIMAS,
            "escopo": "Brasil",
        },
        # Brasil complementar — RSS público; curadoria prefere Agência Brasil.
        {"fonte": "InfoMoney", "rss_url": RSS_INFOMONEY, "escopo": "Brasil"},
        {"fonte": "CNN Brasil", "rss_url": RSS_CNN_BRASIL, "escopo": "Brasil"},
        {"fonte": "Poder360", "rss_url": RSS_PODER360, "escopo": "Brasil"},
        {"fonte": "NeoFeed", "rss_url": RSS_NEOFEED, "escopo": "Brasil"},
        {"fonte": "Brazil Journal", "rss_url": RSS_BRAZIL_JOURNAL, "escopo": "Brasil"},
        # Mundo (fontes institucionais primárias; a etapa editorial filtra
        # comunicados sem impacto macroeconômico claro).
        {
            "fonte": "Federal Reserve",
            "rss_url": RSS_FED_PRESS_MONETARY,
            "escopo": "Global",
        },
        {
            "fonte": "Federal Reserve",
            "rss_url": RSS_FED_SPEECHES,
            "escopo": "Global",
        },
        {
            "fonte": "Banco Central Europeu",
            "rss_url": RSS_ECB_PRESS,
            "escopo": "Global",
        },
        {
            "fonte": "Banco Central Europeu",
            "rss_url": RSS_ECB_BLOG,
            "escopo": "Global",
        },
        {
            "fonte": "FMI",
            "rss_url": RSS_IMF_NEWS,
            "escopo": "Global",
        },
        {
            "fonte": "BIS",
            "rss_url": RSS_BIS_PRESSRELS,
            "escopo": "Global",
        },
        {
            "fonte": "OCDE",
            "rss_url": RSS_OECD_NEWSROOM,
            "escopo": "Global",
        },
        {
            "fonte": "Banco Mundial",
            "rss_url": RSS_WORLD_BANK_ALL_NEWS,
            "escopo": "Global",
        },
        {
            "fonte": "Banco da Inglaterra",
            "rss_url": RSS_BOE_NEWS,
            "escopo": "Global",
        },
        {
            "fonte": "Banco do Japão",
            "rss_url": RSS_BOJ_WHATSNEW,
            "escopo": "Global",
        },
        {
            "fonte": "EIA (energia EUA)",
            "rss_url": RSS_EIA_TODAY_IN_ENERGY,
            "escopo": "Global",
        },
        {
            "fonte": "Banco do Canadá",
            "rss_url": RSS_BANK_OF_CANADA_NEWS,
            "escopo": "Global",
        },
    ]

    rows: list[dict] = []
    # Falha de fonte não é silêncio: cada rota que quebra entra aqui
    # e vai pro status (atualizar_conteudo). Agência Brasil zerada
    # com complementar fresco publicava como "ok" (22/12 noite).
    falhas_fontes: list[dict] = []

    def _registra_falha(fonte, url, exc):
        falhas_fontes.append({"fonte": str(fonte), "url": str(url),
                              "erro": str(exc)[:300]})
        print(f"[NOTICIAS] Falha ao ler {fonte} ({url}): {exc}")

    # IBGE: a API pública é mais estável em ambientes automatizados do que
    # raspar a Agência de Notícias, que pode bloquear robôs.
    try:
        ibge_payload = _fetch_json_payload(
            API_IBGE_NOTICIAS,
            params={"qtd": max(int(max_items_por_fonte), 1), "page": 1},
            timeout=30,
            max_attempts=2,
        )
        for item in _parse_ibge_api_items(ibge_payload)[: int(max_items_por_fonte)]:
            titulo = str(item.get("titulo") or "").strip()
            resumo = str(item.get("resumo") or "").strip()
            if somente_economia and not _is_economia_related(
                titulo,
                resumo,
                min_score=min_score_economia,
            ):
                continue
            rows.append(
                {
                    **item,
                    "imagem_local": "",
                    "fonte": "IBGE",
                    "escopo": "Brasil",
                    "atualizado_em": pd.Timestamp(datetime.now()),
                }
            )
    except Exception as exc:
        _registra_falha("IBGE", API_IBGE_NOTICIAS, exc)

    # RSS primeiro (3 pedidos baratos pra Agência Brasil): raspar a
    # listagem ANTES do RSS abria até 20 páginas de listagem + 320
    # páginas de artigo sem pacing no host gov — receita pra WAF
    # bloquear o IP e derrubar também o RSS da fonte principal.
    for src in fontes:
        rss_url = src.get("rss_url")
        fonte = src.get("fonte")
        escopo = src.get("escopo")

        try:
            xml_text = _fetch_feed_text(str(rss_url), timeout=30, max_attempts=2)
            parsed = _parse_feed_items(xml_text, str(rss_url))
        except Exception as e:
            _registra_falha(fonte, rss_url, e)
            continue
        if not parsed:
            _registra_falha(fonte, rss_url, "feed respondeu sem itens")
            continue

        n = 0
        for it in parsed:
            if n >= int(max_items_por_fonte):
                break
            titulo = str(it.get("titulo") or "").strip()
            resumo = str(it.get("resumo") or "").strip()
            link = str(it.get("link") or "").strip()
            if link:
                link = urljoin(str(rss_url or ""), link)
            if not titulo or not link:
                continue

            data_item = _normalize_item_date(it.get("data"), fonte=str(fonte or ""), link=link)

            if somente_economia and not _is_economia_related(titulo, resumo, min_score=min_score_economia):
                continue

            rows.append(
                {
                    "data": data_item,
                    "titulo": titulo,
                    "resumo": resumo,
                    "link": link,
                    "imagem_url": str(it.get("imagem_url") or "").strip(),
                    "imagem_local": "",
                    "fonte": str(fonte or "").strip(),
                    "escopo": str(escopo or "").strip(),
                    "rss_url": str(rss_url or "").strip(),
                    "atualizado_em": pd.Timestamp(datetime.now()),
                }
            )
            n += 1

    # Complemento Agência Brasil por listagem só quando o RSS veio
    # curto/zerado, com teto de artigos e pacing no host gov.
    agencia_rss = sum(1 for r in rows if r.get("fonte") == "Agência Brasil")
    if agencia_rss < 10:
        import time as _time

        teto_artigos = min(int(max_items_por_fonte), 25)
        for rotulo, raspar, escopo, url_listagem, filtrar in (
            ("Agência Brasil (listagem Economia)",
             _scrape_agencia_brasil_listagem_economia, "Brasil",
             AGENCIA_BRASIL_ECONOMIA_URL, True),
            ("Agência Brasil (listagem Internacional)",
             _scrape_agencia_brasil_listagem_internacional, "Global",
             AGENCIA_BRASIL_INTERNACIONAL_URL, False),
        ):
            try:
                links = raspar(max_pages=3, max_links=60)
                if not links:
                    _registra_falha(rotulo, url_listagem,
                                    "listagem sem links (bloqueio ou "
                                    "mudança de template)")
                    continue
                n = 0
                for link in links:
                    if n >= teto_artigos:
                        break
                    _time.sleep(0.35)  # pacing host gov, como no http_teto
                    it = _parse_agencia_brasil_artigo(link)
                    if not it:
                        continue
                    titulo = str(it.get("titulo") or "").strip()
                    resumo = str(it.get("resumo") or "").strip()
                    if not titulo:
                        continue
                    if filtrar and somente_economia and not _is_economia_related(
                            titulo, resumo, min_score=min_score_economia):
                        continue
                    rows.append(
                        {
                            "data": _normalize_item_date(
                                it.get("data"), fonte="Agência Brasil",
                                link=link),
                            "titulo": titulo,
                            "resumo": resumo,
                            "link": str(it.get("link") or "").strip(),
                            "imagem_url": str(it.get("imagem_url") or "").strip(),
                            "imagem_local": "",
                            "fonte": "Agência Brasil",
                            "escopo": escopo,
                            "rss_url": url_listagem,
                            "atualizado_em": pd.Timestamp(datetime.now()),
                        }
                    )
                    n += 1
                if n == 0:
                    _registra_falha(rotulo, url_listagem,
                                    "links coletados, nenhum artigo "
                                    "aproveitável")
            except Exception as exc:
                _registra_falha(rotulo, url_listagem, exc)

    df = pd.DataFrame(rows)
    if df.empty:
        df = pd.DataFrame(
            columns=[
                "data",
                "titulo",
                "resumo",
                "conteudo",
                "link",
                "imagem_url",
                "imagem_local",
                "fonte",
                "escopo",
                "rss_url",
                "atualizado_em",
                "conteudo_atualizado_em",
            ]
        )
    else:
        if "conteudo" not in df.columns:
            df["conteudo"] = ""
        if "conteudo_atualizado_em" not in df.columns:
            df["conteudo_atualizado_em"] = pd.NaT

    # normaliza datas (inclui fallback por link quando o feed não fornece pubDate/updated)
    # Importante: primeiro remove qualquer timezone por item.
    # Caso contrário, pd.to_datetime pode escolher um dtype tz-aware e coagir timestamps tz-naive para NaT.
    df["data"] = df["data"].apply(_coerce_ts)
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    # Se algum item veio com offset (tz-aware), converte pra Brasília
    try:
        if getattr(df["data"].dtype, "tz", None) is not None:
            df["data"] = df["data"].apply(_coerce_ts)
    except Exception:
        pass
    try:
        if (not df.empty) and ("link" in df.columns) and ("fonte" in df.columns):
            mask = df["data"].isna() & df["link"].astype(str).str.strip().ne("")
            if mask.any():
                inferred = df.loc[mask].apply(
                    lambda r: _infer_date_from_link(r.get("fonte"), r.get("link")),
                    axis=1,
                )
                inferred = pd.to_datetime(inferred, errors="coerce")
                df.loc[mask, "data"] = inferred
                df["data"] = pd.to_datetime(df["data"], errors="coerce")
                try:
                    if getattr(df["data"].dtype, "tz", None) is not None:
                        df["data"] = df["data"].apply(_coerce_ts)
                except Exception:
                    pass
    except Exception:
        pass

    # Sucesso falso não: nenhuma fonte respondeu nesta rodada, o
    # cache preserva a base mas a coleta falha (22/12).
    if df.empty:
        raise RuntimeError(
            "Notícias: nenhuma fonte retornou itens nesta rodada; "
            "cache anterior preservado, coleta NÃO é sucesso.")
    # Contagem da rodada ANTES do cache: cache com Agência de ontem
    # não disfarça a fonte principal zerada hoje. Vai em df.attrs
    # pro status confessar "parcial" (atualizar_conteudo).
    agencia_rodada = int((df.get("fonte", pd.Series(dtype=str)).astype(str)
                          == "Agência Brasil").sum())
    if agencia_rodada == 0:
        print("[NOTICIAS] AVISO: Agência Brasil sem itens nesta rodada "
              "(fonte principal ausente).")
        falhas_fontes.append({
            "fonte": "Agência Brasil", "url": RSS_AGENCIA_BRASIL_ECONOMIA,
            "erro": "fonte principal sem itens nesta rodada "
                    "(RSS + listagem)"})

    # Uma fonte indisponível não deve desaparecer do acervo no mesmo dia.
    # Mantemos itens recentes do último CSV e substituímos pelo link quando a
    # fonte volta a responder. O limite temporal evita acumular conteúdo velho.
    df["_cache_order"] = 0
    try:
        if NOTICIAS_CSV.exists() and NOTICIAS_CSV.stat().st_size > 0:
            cached = pd.read_csv(NOTICIAS_CSV)
            if not cached.empty and {"data", "link"}.issubset(cached.columns):
                cached["data"] = pd.to_datetime(cached["data"], errors="coerce")
                cutoff = pd.Timestamp(datetime.now()).normalize() - pd.Timedelta(
                    days=max(int(preservar_cache_days), 1)
                )
                cached = cached[
                    cached["data"].notna()
                    & (cached["data"] >= cutoff)
                    & cached["link"].fillna("").astype(str).str.startswith("http")
                ].copy()
                cached["_cache_order"] = 1
                for column in df.columns:
                    if column not in cached.columns:
                        cached[column] = None
                for column in cached.columns:
                    if column not in df.columns:
                        df[column] = None
                if not cached.empty:
                    df = pd.concat([df, cached[df.columns]], ignore_index=True)
    except Exception:
        pass

    # ordena e dedup
    df = df.sort_values(
        ["data", "titulo", "_cache_order"],
        ascending=[False, True, True],
        na_position="last",
    )
    df = df.drop_duplicates(subset=["link"], keep="first").reset_index(drop=True)
    df = df.drop(columns=["_cache_order"], errors="ignore")
    if len(df) > int(max_total):
        df = df.head(int(max_total)).copy()

    # Grava já: baixar texto completo/imagem é enriquecimento e não
    # pode segurar a edição — teto de parede no meio do download
    # antes perdia a rodada inteira (CSV só era escrito no fim).
    NOTICIAS_CSV.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(df, NOTICIAS_CSV, index=False)

    # Preserva thumbnails já baixadas em execuções anteriores.
    # Isso evita “sumir imagem” quando o usuário roda com baixar_imagens=False.
    try:
        if (not df.empty) and ("link" in df.columns):
            if "imagem_local" not in df.columns:
                df["imagem_local"] = ""

            old_map: dict[str, str] = {}
            if NOTICIAS_CSV.exists() and NOTICIAS_CSV.stat().st_size > 0:
                try:
                    old = pd.read_csv(NOTICIAS_CSV, usecols=["link", "imagem_local"])
                    old["link"] = old["link"].astype(str).str.strip()
                    old["imagem_local"] = old["imagem_local"].fillna("").astype(str).str.strip()
                    for link, fname in old[["link", "imagem_local"]].dropna().itertuples(index=False, name=None):
                        if not link or not fname:
                            continue
                        p = DATA_NOTICIAS_IMG_DIR / fname
                        if p.exists() and p.stat().st_size > 0:
                            old_map[str(link)] = str(fname)
                except Exception:
                    old_map = {}

            if old_map:
                cur_link = df["link"].astype(str).str.strip()
                cur_img = df["imagem_local"].fillna("").astype(str).str.strip()
                mask = cur_img.eq("") & cur_link.ne("")
                if mask.any():
                    filled = cur_link.map(old_map).fillna("")
                    df.loc[mask, "imagem_local"] = filled[mask]
    except Exception:
        pass

    # Preserva texto completo já coletado (por link) e baixa conteúdo faltante.
    # Isso mantém o runtime CSV-only: o Call Semanal nunca precisa abrir link.
    try:
        if (not df.empty) and ("link" in df.columns):
            if "conteudo" not in df.columns:
                df["conteudo"] = ""
            if "conteudo_atualizado_em" not in df.columns:
                df["conteudo_atualizado_em"] = pd.NaT

            # Preserva conteúdo de execuções anteriores
            old_map: dict[str, str] = {}
            old_ts: dict[str, Any] = {}
            if NOTICIAS_CSV.exists() and NOTICIAS_CSV.stat().st_size > 0:
                try:
                    old = pd.read_csv(NOTICIAS_CSV)
                    if "link" in old.columns and "conteudo" in old.columns:
                        old["link"] = old["link"].astype(str).str.strip()
                        old["conteudo"] = old["conteudo"].fillna("").astype(str)
                        if "conteudo_atualizado_em" in old.columns:
                            old["conteudo_atualizado_em"] = pd.to_datetime(old["conteudo_atualizado_em"], errors="coerce")
                        for _, r in old.iterrows():
                            lk = str(r.get("link") or "").strip()
                            ct = str(r.get("conteudo") or "").strip()
                            if not lk or not ct:
                                continue
                            old_map[lk] = ct
                            old_ts[lk] = r.get("conteudo_atualizado_em")
                except Exception:
                    old_map = {}
                    old_ts = {}

            if old_map:
                cur_link = df["link"].astype(str).str.strip()
                cur_cont = df["conteudo"].fillna("").astype(str)
                mask = cur_cont.eq("") & cur_link.ne("")
                if mask.any():
                    filled = cur_link.map(old_map).fillna("")
                    df.loc[mask, "conteudo"] = filled[mask]
                    if old_ts:
                        df.loc[mask, "conteudo_atualizado_em"] = cur_link.map(old_ts)

            # Baixa conteúdo apenas para itens recentes e ainda sem conteúdo
            if baixar_conteudo:
                now = pd.Timestamp(datetime.now())
                lb = now - pd.Timedelta(days=max(int(conteudo_lookback_days), 1))

                df["conteudo"] = df["conteudo"].fillna("").astype(str)
                df["link"] = df["link"].fillna("").astype(str).str.strip()

                cand = df[(df["conteudo"].str.strip() == "") & (df["link"].str.startswith("http"))].copy()
                if "data" in cand.columns:
                    dts = pd.to_datetime(cand["data"], errors="coerce")
                    cand = cand[dts.notna()].copy()
                    cand = cand[dts >= lb].copy()

                cand = cand.sort_values(["data"], ascending=[False]).head(max(int(max_conteudo_items), 0))

                for idx, row in cand.iterrows():
                    url = str(row.get("link") or "").strip()
                    if not url:
                        continue
                    txt = _fetch_article_full_text(url, timeout=25, max_attempts=2)
                    txt = str(txt or "").strip()
                    if not txt:
                        continue
                    if len(txt) > int(conteudo_max_chars):
                        txt = txt[: int(conteudo_max_chars)].rstrip() + "…"
                    df.at[idx, "conteudo"] = txt
                    df.at[idx, "conteudo_atualizado_em"] = now
    except Exception:
        pass

    # Baixa thumbnails localmente (offline-first no runtime)
    if baixar_imagens and (not df.empty):
        df = _baixar_thumbnails_balanceado(df, DATA_NOTICIAS_IMG_DIR, max_imagens=max_imagens)

        # limpa imagens antigas não referenciadas (mantém repositório leve)
        try:
            keep = set(
                str(x).strip()
                for x in df.get("imagem_local", pd.Series([], dtype=str)).astype(str).tolist()
                if str(x).strip()
            )
            if DATA_NOTICIAS_IMG_DIR.exists():
                for p in DATA_NOTICIAS_IMG_DIR.glob("*.webp"):
                    if p.name not in keep:
                        try:
                            p.unlink()
                        except Exception:
                            pass
        except Exception:
            pass

    NOTICIAS_CSV.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(df, NOTICIAS_CSV, index=False)
    print(f"[NOTICIAS] CSV multi-fonte atualizado com {len(df)} itens em {NOTICIAS_CSV}")
    df.attrs["falhas_fontes"] = falhas_fontes
    df.attrs["agencia_brasil_itens_rodada"] = agencia_rodada
    return df


def atualizar_noticias_agencia_brasil_csv(
    max_items: int = 150,
    rss_url: str = RSS_AGENCIA_BRASIL_ULTIMAS,
    baixar_imagens: bool = True,
    max_imagens: int = 40,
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
    - imagem_local
    - fonte
    - escopo (Brasil|Global)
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

        imagem_url = _extract_image_url_from_item(it)

        # Description vem em HTML pesado; a gente guarda um resumo (para o feed)
        desc_html = it.findtext("description") or ""
        resumo = _strip_html(desc_html)
        if resumo:
            resumo = resumo[:520].rstrip()
            if len(resumo) == 520:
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
                "escopo": "Brasil",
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
                "imagem_local",
                "fonte",
                "escopo",
                "rss_url",
                "atualizado_em",
            ]
        )

    # ordena desc e remove duplicados por link
    if "data" in df.columns:
        df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df = df.sort_values(["data", "titulo"], ascending=[False, True], na_position="last")
    df = df.drop_duplicates(subset=["link"], keep="first").reset_index(drop=True)

    # Baixa thumbnails localmente (offline-first no runtime)
    if baixar_imagens and (not df.empty):
        df = _baixar_thumbnails_balanceado(df, DATA_NOTICIAS_IMG_DIR, max_imagens=max_imagens)

        # limpa imagens antigas não referenciadas (mantém repositório leve)
        try:
            keep = set(
                str(x).strip()
                for x in df.get("imagem_local", pd.Series([], dtype=str)).astype(str).tolist()
                if str(x).strip()
            )
            if DATA_NOTICIAS_IMG_DIR.exists():
                for p in DATA_NOTICIAS_IMG_DIR.glob("*.webp"):
                    if p.name not in keep:
                        try:
                            p.unlink()
                        except Exception:
                            pass
        except Exception:
            pass

    NOTICIAS_CSV.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(df, NOTICIAS_CSV, index=False)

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
        "conteudo",
        "link",
        "imagem_url",
        "imagem_local",
        "fonte",
        "escopo",
        "rss_url",
        "atualizado_em",
        "conteudo_atualizado_em",
    ]

    if not NOTICIAS_CSV.exists() or NOTICIAS_CSV.stat().st_size == 0:
        return pd.DataFrame(columns=cols)

    df = pd.read_csv(NOTICIAS_CSV)

    for c in cols:
        if c not in df.columns:
            df[c] = None

    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df["atualizado_em"] = pd.to_datetime(df["atualizado_em"], errors="coerce")
    if "conteudo_atualizado_em" in df.columns:
        df["conteudo_atualizado_em"] = pd.to_datetime(df["conteudo_atualizado_em"], errors="coerce")

    df = df.sort_values(["data", "titulo"], ascending=[False, True], na_position="last").reset_index(drop=True)
    return df[cols]


def enriquecer_conteudo_noticias_para_links(
    links: list[str],
    conteudo_max_chars: int = 15000,
    timeout: int = 25,
    max_attempts: int = 2,
) -> int:
    """Baixa e persiste texto completo (conteudo) para links específicos.

    Uso típico: job que gera o Call Semanal prioriza exatamente as notícias
    selecionadas, garantindo que o resumo seja informativo no modo offline.
    """

    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (runtime CSV-only). Rode com TESOURO_ALLOW_NETWORK=1 para enriquecer conteúdo das notícias."
        )

    lk = [str(x or "").strip() for x in (links or []) if str(x or "").strip()]
    lk = [x for x in lk if x.lower().startswith("http")]
    if not lk:
        return 0

    if not NOTICIAS_CSV.exists() or NOTICIAS_CSV.stat().st_size == 0:
        return 0

    try:
        df = pd.read_csv(NOTICIAS_CSV)
    except Exception:
        return 0
    if df is None or df.empty or "link" not in df.columns:
        return 0

    if "conteudo" not in df.columns:
        df["conteudo"] = ""
    if "conteudo_atualizado_em" not in df.columns:
        df["conteudo_atualizado_em"] = pd.NaT

    df["link"] = df["link"].fillna("").astype(str).str.strip()
    df["conteudo"] = df["conteudo"].fillna("").astype(str)

    now = pd.Timestamp(datetime.now())
    updated = 0

    for url in lk:
        try:
            m = df["link"].eq(url)
            if not m.any():
                continue

            # Só baixa se ainda não há conteúdo
            has = df.loc[m, "conteudo"].astype(str).str.strip().ne("")
            if has.any():
                continue

            txt = _fetch_article_full_text(url, timeout=timeout, max_attempts=max_attempts)
            txt = str(txt or "").strip()
            if not txt:
                continue
            if len(txt) > int(conteudo_max_chars):
                txt = txt[: int(conteudo_max_chars)].rstrip() + "…"

            df.loc[m, "conteudo"] = txt
            df.loc[m, "conteudo_atualizado_em"] = now
            updated += int(m.sum())
        except Exception:
            continue

    if updated > 0:
        try:
            NOTICIAS_CSV.parent.mkdir(parents=True, exist_ok=True)
            salvar_csv_atomico(df, NOTICIAS_CSV, index=False)
        except Exception:
            pass

    return int(updated)
