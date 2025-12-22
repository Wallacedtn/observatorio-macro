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
from typing import Optional
import xml.etree.ElementTree as ET

import pandas as pd
import requests
from PIL import Image
try:
    import feedparser  # type: ignore
except Exception:  # pragma: no cover
    feedparser = None

from config import ALLOW_NETWORK, DATA_NOTICIAS_IMG_DIR, NOTICIAS_CSV
from utils import _get_with_retry


RSS_AGENCIA_BRASIL_ULTIMAS = "https://agenciabrasil.ebc.com.br/rss/ultimasnoticias/feed.xml"
RSS_AGENCIA_BRASIL_ECONOMIA = "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml"
RSS_AGENCIA_BRASIL_POLITICA = "https://agenciabrasil.ebc.com.br/rss/politica/feed.xml"

AGENCIA_BRASIL_BASE = "https://agenciabrasil.ebc.com.br"
AGENCIA_BRASIL_ECONOMIA_URL = f"{AGENCIA_BRASIL_BASE}/economia"


# Fontes globais (institucionais) – focadas em macro/política econômica.
# Observação: RSS/Atom dessas entidades costuma ser estável; ainda assim, o updater
# deve ser resiliente a feeds fora do ar.
RSS_OECD_NEWSROOM = "https://www.oecd.org/newsroom/rss.xml"
RSS_WORLD_BANK_ALL_NEWS = "https://www.worldbank.org/en/news/all?format=rss"
RSS_BIS_PRESSRELS = "https://www.bis.org/doclist/all_pressrels.rss"
RSS_ECB_PRESS = "https://www.ecb.europa.eu/rss/press.html"
RSS_IMF_NEWS = "https://www.imf.org/en/News/rss"

RSS_FED_PRESS_ALL = "https://www.federalreserve.gov/feeds/press_all.xml"
RSS_BOE_NEWS = "https://www.bankofengland.co.uk/rss/news"


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _first_nonempty(*vals: str) -> str:
    for v in vals:
        v = str(v or "").strip()
        if v:
            return v
    return ""


_DEFAULT_FEED_HEADERS = {
    # Alguns sites bloqueiam requests sem UA.
    "User-Agent": "Mozilla/5.0 (compatible; TesouroMacroDashboard/1.0)",
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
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
            r = requests.get(url, headers=_DEFAULT_FEED_HEADERS, timeout=timeout)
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
            r = requests.get(url, headers=_DEFAULT_FEED_HEADERS, timeout=timeout)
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
    img = _first_nonempty(_meta("og:image"), "")
    desc = _first_nonempty(_meta("og:description"), _meta("description"), "")

    # Data: article:published_time costuma existir.
    published = _first_nonempty(_meta("article:published_time"), "")
    if not published:
        # fallback: <time datetime="...">
        m = re.search(r'<time[^>]+datetime="([^"]+)"', html_text, flags=re.IGNORECASE)
        if m:
            published = (m.group(1) or "").strip()

    data_ts = None
    try:
        data_ts = pd.to_datetime(published, errors="coerce")
    except Exception:
        data_ts = None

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

    # 1) RFC822/RFC2822 (RSS padrão)
    try:
        dt = parsedate_to_datetime(s)
        # normaliza para timestamp tz-naive (pandas/Streamlit tendem a preferir)
        if getattr(dt, "tzinfo", None) is not None:
            dt = dt.astimezone(tz=None).replace(tzinfo=None)
        return pd.Timestamp(dt)
    except Exception:
        pass

    # 2) fallback genérico
    try:
        ts = pd.to_datetime(s, errors="coerce")
        if pd.isna(ts):
            return None
        return ts
    except Exception:
        return None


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
        with requests.get(url, timeout=20, stream=True) as r:
            r.raise_for_status()
            content = bytearray()
            for chunk in r.iter_content(chunk_size=64 * 1024):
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
    """

    t = str(text or "").lower()
    if not t:
        return 0

    veto = [
        "futebol",
        "campeonato",
        "copa",
        "olimp",
        "nba",
        "tenis",
        "show",
        "festival",
        "cinema",
        "filme",
        "série",
        "serie",
        "celebr",
        "música",
        "musica",
        "novela",
        "teatro",
        "arte",
        "cultura",
        "religião",
        "religiao",
    ]
    if any(v in t for v in veto):
        return 0

    # Keywords PT/EN (macro, política econômica, mercado, fiscal/monetário, trabalho etc.)
    kw = [
        "econom",
        "fiscal",
        "orçamento",
        "orcamento",
        "tribut",
        "imposto",
        "taxa",
        "juros",
        "selic",
        "copom",
        "banco central",
        "infl",
        "ipca",
        "cpi",
        "gdp",
        "pib",
        "crescimento",
        "growth",
        "recess",
        "desemp",
        "unemploy",
        "jobs",
        "emprego",
        "salário",
        "salario",
        "renda",
        "crédito",
        "credito",
        "câmbio",
        "cambio",
        "dólar",
        "dolar",
        "trade",
        "comércio",
        "comercio",
        "balança",
        "balanca",
        "export",
        "import",
        "tariff",
        "tarifa",
        "commodit",
        "oil",
        "petroleo",
        "petróleo",
        "energia",
        "gas",
        "bonds",
        "yield",
        "treasury",
        "market",
        "bolsa",
        "ações",
        "acoes",
        "invest",
        "financ",
        "loan",
        "financing",
        "debt",
        "dívida",
        "divida",
        "deficit",
        "superavit",
        "primary balance",
        "governo",
        "congresso",
        "senado",
        "parlament",
        "minist",
        "decreto",
        "regula",
    ]

    score = 0
    for k in kw:
        if k in t:
            score += 1

    return score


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
                        return pd.Timestamp(datetime(*stt[:6]))
                except Exception:
                    pass
                try:
                    s = e.get("published") or e.get("updated") or ""
                    ts = pd.to_datetime(s, errors="coerce")
                    if pd.isna(ts):
                        return None
                    return ts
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
            data_ts = None
            try:
                data_ts = pd.to_datetime(published or updated, errors="coerce")
            except Exception:
                data_ts = None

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
    max_total: int = 200,
    baixar_imagens: bool = True,
    max_imagens: int = 40,
    somente_economia: bool = True,
    min_score_economia: int = 1,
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
        {
            "fonte": "BIS",
            "rss_url": RSS_BIS_PRESSRELS,
            "escopo": "Global",
        },
        {
            "fonte": "ECB",
            "rss_url": RSS_ECB_PRESS,
            "escopo": "Global",
        },
        {
            "fonte": "Fed",
            "rss_url": RSS_FED_PRESS_ALL,
            "escopo": "Global",
        },
        {
            "fonte": "Bank of England",
            "rss_url": RSS_BOE_NEWS,
            "escopo": "Global",
        },
    ]

    rows: list[dict] = []

    # Extra Brasil: raspa a listagem de Economia para coletar mais itens do mês.
    # (RSS da Agência Brasil pode vir curto; a listagem costuma ter bem mais.)
    try:
        links = _scrape_agencia_brasil_listagem_economia(max_pages=10, max_links=160)
        n = 0
        for link in links:
            if n >= int(max_items_por_fonte):
                break
            it = _parse_agencia_brasil_artigo(link)
            if not it:
                continue

            titulo = str(it.get("titulo") or "").strip()
            resumo = str(it.get("resumo") or "").strip()
            if not titulo:
                continue

            if somente_economia and not _is_economia_related(titulo, resumo, min_score=min_score_economia):
                continue

            rows.append(
                {
                    "data": it.get("data"),
                    "titulo": titulo,
                    "resumo": resumo,
                    "link": str(it.get("link") or "").strip(),
                    "imagem_url": str(it.get("imagem_url") or "").strip(),
                    "imagem_local": "",
                    "fonte": "Agência Brasil",
                    "escopo": "Brasil",
                    "rss_url": AGENCIA_BRASIL_ECONOMIA_URL,
                    "atualizado_em": pd.Timestamp(datetime.now()),
                }
            )
            n += 1
    except Exception:
        pass

    for src in fontes:
        rss_url = src.get("rss_url")
        fonte = src.get("fonte")
        escopo = src.get("escopo")

        try:
            xml_text = _fetch_feed_text(str(rss_url), timeout=30, max_attempts=2)
            parsed = _parse_feed_items(xml_text, str(rss_url))
        except Exception as e:
            print(f"[NOTICIAS] Falha ao ler feed {fonte} ({rss_url}): {e}")
            continue

        n = 0
        for it in parsed:
            if n >= int(max_items_por_fonte):
                break
            titulo = str(it.get("titulo") or "").strip()
            resumo = str(it.get("resumo") or "").strip()
            link = str(it.get("link") or "").strip()
            if not titulo or not link:
                continue

            if somente_economia and not _is_economia_related(titulo, resumo, min_score=min_score_economia):
                continue

            rows.append(
                {
                    "data": it.get("data"),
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

    df = pd.DataFrame(rows)
    if df.empty:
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

    # normaliza, ordena e dedup
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df = df.sort_values(["data", "titulo"], ascending=[False, True], na_position="last")
    df = df.drop_duplicates(subset=["link"], keep="first").reset_index(drop=True)
    if len(df) > int(max_total):
        df = df.head(int(max_total)).copy()

    # Baixa thumbnails localmente (offline-first no runtime)
    if baixar_imagens and (not df.empty):
        if "imagem_local" not in df.columns:
            df["imagem_local"] = ""

        n = 0
        for i in range(len(df)):
            if n >= int(max_imagens):
                break
            url = str(df.loc[i, "imagem_url"] or "").strip()
            if not url:
                continue
            try:
                fname = _download_thumbnail_webp(url, DATA_NOTICIAS_IMG_DIR)
            except Exception:
                fname = None

            if fname:
                df.loc[i, "imagem_local"] = fname
                n += 1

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
    df.to_csv(NOTICIAS_CSV, index=False)
    print(f"[NOTICIAS] CSV multi-fonte atualizado com {len(df)} itens em {NOTICIAS_CSV}")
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
        if "imagem_local" not in df.columns:
            df["imagem_local"] = ""

        n = 0
        for i in range(len(df)):
            if n >= int(max_imagens):
                break
            url = str(df.loc[i, "imagem_url"] or "").strip()
            if not url:
                continue
            try:
                fname = _download_thumbnail_webp(url, DATA_NOTICIAS_IMG_DIR)
            except Exception:
                fname = None
            if fname:
                df.loc[i, "imagem_local"] = fname
                n += 1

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
        "imagem_local",
        "fonte",
        "escopo",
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
