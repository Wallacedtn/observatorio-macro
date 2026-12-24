# agenda_releases.py
# -*- coding: utf-8 -*-

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from io import StringIO
import json
import re
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urljoin
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from bs4 import BeautifulSoup
from icalendar import Calendar

from config import (
    ALLOW_NETWORK,
    AGENDA_RELEASES_CSV,
    AGENDA_RELEASES_STATUS_JSON,
)
from escrita_atomica import LoteAtomico


BLS_ICS_URL = "https://www.bls.gov/schedule/news_release/bls.ics"
BEA_ICS_URL = "https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics"
FED_FOMC_CALENDAR_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
IBGE_CALENDAR_URL = "https://www.ibge.gov.br/calendario-de-divulgacoes-novoportal.html"
# A página HTML do IBGE fica atrás de desafio anti-bot (Cloudflare) e o
# parser devolvia 0 eventos: a agenda saía sem IPCA/PIM/PMC/PMS/PNAD/PIB
# e a grade mostrava "sem divulgação prevista" para o IPCA. A API oficial
# de calendário (servicodados) é a fonte primária; HTML é só fallback.
IBGE_CALENDARIO_API_URL = "https://servicodados.ibge.gov.br/api/v3/calendario/"
ECB_MGCGC_URL = "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html"
EUROSTAT_RELEASE_CALENDAR_URL = "https://ec.europa.eu/eurostat/web/main/news/release-calendar"
EUROSTAT_EVENTS_JSON_URL = "https://ec.europa.eu/eurostat/o/calendars/eventsJson"

# Brasil (BCB) — iCalendar oficial por categoria
# A rota HTML /acessoinformacao/calendariobc_ics é uma SPA (shell). Os links reais são expostos
# no conteúdo retornado por /api/paginasite e apontam para /api/exportarics.
BCB_CALENDAR_PAGE_API_URL = (
    "https://www.bcb.gov.br/api/paginasite/sitebcb/acessoinformacao/calendariobc_ics"
)
BCB_EXPORTARICS_AGENDA_URL = "https://www.bcb.gov.br/api/exportarics/sitebcb/agendaics"

# China (fontes oficiais e relativamente estáveis)
NBS_RELEASE_CALENDAR_INDEX_URL = "https://www.stats.gov.cn/english/PressRelease/ReleaseCalendar/"
GACC_RELEASE_CALENDAR_INDEX_URL = "http://english.customs.gov.cn/Statistics/Statistics?ColumnId=4"


@dataclass
class AgendaStatus:
    ok: bool
    gerado_em: str
    eventos_total: int
    eventos_proximos_60d: int
    fontes: dict
    observacao: str = ""


def carregar_agenda_releases_csv(path: Path = AGENDA_RELEASES_CSV) -> pd.DataFrame:
    """CSV-only loader para o runtime.

    Retorna DataFrame vazio se o arquivo não existir.
    """

    try:
        if not path.exists() or path.stat().st_size == 0:
            return pd.DataFrame()
        # Mantém campos vazios como "" (evita mostrar NaN na UI)
        df = pd.read_csv(path, na_filter=False)
        if df.empty:
            return pd.DataFrame()
        if "data" in df.columns:
            df["data"] = pd.to_datetime(df["data"], errors="coerce")
        return df
    except Exception:
        return pd.DataFrame()


def _fetch_text(url: str, timeout: int = 20) -> str:
    if not ALLOW_NETWORK:
        raise RuntimeError("Rede desabilitada (runtime CSV-only).")

    # Alguns hosts (ex.: BLS) bloqueiam User-Agent não-browser.
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,pt-BR;q=0.8,pt;q=0.7",
        "Connection": "keep-alive",
    }

    # BCB costuma ser sensível a keep-alive/negociação TLS em alguns ambientes.
    if "bcb.gov.br" in str(url):
        headers["Connection"] = "close"
        headers["Accept-Encoding"] = "identity"

    # Teto TOTAL de parede (http_teto): nada de 35s+ de ociosidade x3.
    from http_teto import get_com_teto
    resp = get_com_teto(url, headers=headers,
                        teto_total_s=min(float(timeout), 15.0), tentativas=2)
    resp.raise_for_status()

    # Alguns sites retornam HTML em UTF-8 mas com headers inconsistentes.
    # Força UTF-8 para o NBS para evitar mojibake (ex.: "CommuniquÃ©").
    try:
        if "stats.gov.cn" in str(url):
            resp.encoding = "utf-8"
    except Exception:
        pass
    return resp.text


def _fetch_json(url: str, params: dict, timeout: int = 30) -> object:
    if not ALLOW_NETWORK:
        raise RuntimeError("Rede desabilitada (runtime CSV-only).")

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json,text/plain,*/*",
    }
    # Referer só para o Eurostat: mandar referer de outro domínio para a
    # API do IBGE é ruído que um WAF pode recusar sem explicação.
    if "ec.europa.eu" in str(url):
        headers["Referer"] = EUROSTAT_RELEASE_CALENDAR_URL

    from http_teto import get_com_teto
    resp = get_com_teto(url, params=params, headers=headers,
                        teto_total_s=min(float(timeout), 15.0), tentativas=2)
    resp.raise_for_status()

    # Alguns endpoints retornam JSON sem content-type; faz parse manual.
    txt = (resp.text or "").strip()
    if not txt:
        return []
    try:
        return json.loads(txt)
    except Exception:
        return []


def _abs_url(base: str, href: str) -> str:
    h = str(href or "").strip()
    if not h:
        return ""
    return urljoin(str(base or ""), h)


def _is_time_str(v: object) -> bool:
    s = str(v or "").strip()
    return bool(re.fullmatch(r"\d{1,2}:\d{2}", s))


def _parse_day_list(cell: object) -> list[int]:
    """Extrai uma lista de dias (1..31) de uma célula tipo '9/Thu' ou '1/SatNote5 31/Mon'."""
    s = str(cell or "")
    # Normaliza placeholders como "……"
    if not s or "……" in s or s.strip() in {"-", "—"}:
        return []

    # Captura todos os padrões "DD/".
    days: list[int] = []
    for m in re.finditer(r"(?P<d>\d{1,2})\s*/", s):
        try:
            d = int(m.group("d"))
            if 1 <= d <= 31:
                days.append(d)
        except Exception:
            continue

    # Dedup mantendo ordem
    out: list[int] = []
    for d in days:
        if d not in out:
            out.append(d)
    return out


def _normalize_month_cols(cols: list[str]) -> dict[str, str]:
    """Mapeia colunas do calendário para chaves de mês ('01'..'12')."""
    mm = {
        "jan": "01",
        "feb": "02",
        "mar": "03",
        "apr": "04",
        "may": "05",
        "jun": "06",
        "jul": "07",
        "aug": "08",
        "sep": "09",
        "oct": "10",
        "nov": "11",
        "dec": "12",
    }
    out: dict[str, str] = {}
    for c in cols:
        key = str(c or "").strip().lower()
        if not key:
            continue
        # Ex.: "Jan.", "Jan", "January" -> "jan"
        k3 = re.sub(r"[^a-z]", "", key)[:3]
        if k3 in mm:
            out[c] = mm[k3]
    return out


def _guess_tipo_importancia_cn(evento: str) -> tuple[str, str]:
    e = str(evento or "").lower()
    if "consumer price" in e or "producer price" in e or "cpi" in e or "ppi" in e:
        return "inflação", "alta"
    if "purchasing managers" in e or "pmi" in e:
        return "atividade", "alta"
    if "national economic performance" in e or "national economy" in e:
        return "atividade", "alta"
    if "international" in e and "trade" in e:
        return "setor externo", "alta"
    if "profit" in e:
        return "atividade", "média"
    return "macro", "média"


def _localizar_evento_cn_pt(evento_en: str) -> str:
    s = str(evento_en or "").strip()
    sl = s.lower()
    if "purchasing managers" in sl or "pmi" in sl:
        return "China: PMI (atividade)"
    if "consumer price" in sl or "cpi" in sl:
        return "China: CPI (inflação ao consumidor)"
    if "producer price" in sl or "ppi" in sl:
        return "China: PPI (inflação ao produtor)"
    if "profit" in sl and "industrial" in sl:
        return "China: lucros industriais"
    if "national" in sl and ("economic" in sl or "economy" in sl):
        return "China: atividade (desempenho econômico)"
    if "international" in sl and "trade" in sl:
        return "China: comércio exterior"

    # Cobertura adicional (NBS) — títulos recorrentes
    if "energy production" in sl:
        return "China: produção de energia"
    if "industrial production" in sl:
        return "China: produção industrial"
    if "fixed assets" in sl:
        return "China: investimento em ativos fixos"
    if "real estate development" in sl:
        return "China: investimento imobiliário"
    if "total retail sales" in sl:
        return "China: vendas no varejo"
    if "sales price indexes" in sl and "residential" in sl:
        return "China: preços de imóveis residenciais"
    if "households' income" in sl and "consumption" in sl:
        return "China: renda e consumo das famílias (trimestral)"
    if "capacity utilization" in sl:
        return "China: utilização de capacidade (trimestral)"
    if "value-added" in sl and "quarterly" in sl:
        return "China: valor adicionado setorial (prévia trimestral)"
    if "business revenue" in sl and "culture" in sl:
        return "China: receita do setor cultural (trimestral)"
    if "statistical communiqu" in sl:
        return "China: comunicado estatístico anual"
    return s


def _parse_nbs_release_calendar(html: str, year: int, url: str) -> pd.DataFrame:
    """Parse do calendário anual do NBS (China).

    Estrutura típica:
    - Linha com "No." + "Content" + meses (Jan..Dec) com células tipo "17/Fri".
    - Linha seguinte com horários (frequentemente com a 1ª célula como "10:00" por colspan),
      e os meses repetindo "9:30"/"10:00".
    """

    def _expand_cells(tr) -> list[str]:
        cells = []
        for td in tr.find_all(["th", "td"], recursive=False):
            txt = " ".join(td.get_text(" ", strip=True).split())
            try:
                colspan = int(td.get("colspan") or 1)
            except Exception:
                colspan = 1
            colspan = max(1, colspan)
            cells.extend([txt] * colspan)
        return cells

    soup = BeautifulSoup(html or "", "lxml")
    table = None
    header_cells: list[str] = []

    # Seleciona a tabela que tem "Content" e meses no cabeçalho.
    for tbl in soup.find_all("table"):
        trs = tbl.find_all("tr")
        if not trs:
            continue
        head = _expand_cells(trs[0])
        head_norm = [str(x).strip() for x in head]
        if any(str(x).strip().lower() == "content" for x in head_norm) and any(
            re.sub(r"[^a-z]", "", str(x).strip().lower())[:3]
            in {"jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"}
            for x in head_norm
        ):
            table = tbl
            header_cells = head_norm
            break

    if table is None or not header_cells:
        return pd.DataFrame()

    month_map = _normalize_month_cols(header_cells)
    if not month_map:
        return pd.DataFrame()

    # Índices de colunas
    try:
        idx_content = next(i for i, c in enumerate(header_cells) if str(c).strip().lower() == "content")
    except StopIteration:
        return pd.DataFrame()
    idx_no = None
    for i, c in enumerate(header_cells):
        if str(c).strip().lower().startswith("no"):
            idx_no = i
            break

    # Constrói rows dict
    trs = table.find_all("tr")
    body_rows = []
    for tr in trs[1:]:
        cells = _expand_cells(tr)
        if not cells:
            continue
        # normaliza tamanho
        if len(cells) < len(header_cells):
            cells = cells + ([""] * (len(header_cells) - len(cells)))
        if len(cells) > len(header_cells):
            cells = cells[: len(header_cells)]
        body_rows.append({header_cells[i]: cells[i] for i in range(len(header_cells))})

    rows: list[dict] = []
    pending_evento: Optional[str] = None
    pending_dates_by_month: dict[str, list[str]] = {}

    def _emit_eventos(evento: str, dates_by_month: dict[str, list[str]], hora_map: dict[str, str]) -> None:
        for mm, dates_iso in dates_by_month.items():
            hhmm = str(hora_map.get(mm) or "").strip()
            for d_iso in dates_iso:
                tipo, imp = _guess_tipo_importancia_cn(evento)
                evento_pt = _localizar_evento_cn_pt(evento)
                rows.append(
                    {
                        "data": d_iso,
                        "hora_local": hhmm,
                        "timezone": "Asia/Shanghai",
                        "regiao": "CN",
                        "pais": "China",
                        "evento": evento_pt,
                        "referencia": evento if evento_pt != evento else "",
                        "tipo": tipo,
                        "importancia": imp,
                        "fonte": "NBS",
                        "url": url,
                    }
                )

    for row in body_rows:
        # Se um evento anterior ficou pendente e a linha atual NÃO é uma linha de hora,
        # vamos emitir o pendente sem hora antes de começar um novo evento.
        # (Evita duplicar linhas quando o layout não trouxer linha de hora.)

        # Identifica linha de hora
        time_global = None
        if (idx_no is not None) and _is_time_str(row.get(header_cells[idx_no])):
            time_global = str(row.get(header_cells[idx_no]) or "").strip()
        if _is_time_str(row.get(header_cells[idx_content])):
            time_global = str(row.get(header_cells[idx_content]) or "").strip()

        # Se for linha de hora e houver pendente, aplica e limpa
        if time_global is not None and pending_evento and pending_dates_by_month:
            # hora por mês (se houver), senão usa global
            hora_map = {}
            for month_col, mm in month_map.items():
                tval = row.get(month_col)
                if _is_time_str(tval):
                    hora_map[mm] = str(tval).strip()
                else:
                    hora_map[mm] = time_global
            _emit_eventos(pending_evento, pending_dates_by_month, hora_map)
            pending_evento = None
            pending_dates_by_month = {}
            continue

        content_val = str(row.get(header_cells[idx_content]) or "").strip()
        if not content_val:
            continue
        if content_val.lower().startswith("notes"):
            continue

        if pending_evento and pending_dates_by_month:
            _emit_eventos(pending_evento, pending_dates_by_month, {mm: "" for mm in pending_dates_by_month.keys()})
            pending_evento = None
            pending_dates_by_month = {}

        # começa pendente
        pending_evento = content_val
        pending_dates_by_month = {}
        for month_col, mm in month_map.items():
            days = _parse_day_list(row.get(month_col))
            if not days:
                continue
            for d in days:
                try:
                    dt = date(year, int(mm), int(d))
                except Exception:
                    continue
                pending_dates_by_month.setdefault(mm, []).append(dt.isoformat())

    # Se terminar com um evento pendente sem linha de hora, emite sem hora.
    if pending_evento and pending_dates_by_month:
        _emit_eventos(pending_evento, pending_dates_by_month, {mm: "" for mm in pending_dates_by_month.keys()})

    return pd.DataFrame(rows)


def _find_nbs_calendar_url_for_year(index_html: str, year: int) -> str:
    # Ex.: "Regular Press Release Calendar of NBS in 2025"
    pat = re.compile(
        rf"href=\"(?P<href>[^\"]+)\"[^>]*>\s*\d+\.?\s*Regular\s+Press\s+Release\s+Calendar\s+of\s+NBS\s+in\s+{year}\s*<",
        flags=re.IGNORECASE,
    )
    m = pat.search(index_html or "")
    if not m:
        # fallback: busca por "in {year}" no texto do link
        pat2 = re.compile(
            rf"href=\"(?P<href>[^\"]+)\"[^>]*>[^<]*in\s+{year}[^<]*<",
            flags=re.IGNORECASE,
        )
        m = pat2.search(index_html or "")
    if not m:
        return ""
    href = m.group("href")
    # Links no índice podem vir como relativos ao diretório /english/PressRelease/ReleaseCalendar/
    return _abs_url(NBS_RELEASE_CALENDAR_INDEX_URL, href)


def _find_gacc_calendar_url_for_year(index_html: str, year: int) -> str:
    # Ex.: "Release canlendar of 2025" (typo no site) ou "Release Calendar of 2025"
    pat = re.compile(
        rf"href=\"(?P<href>[^\"]+)\"[^>]*>\s*Release\s+ca(?:n)?lendar\s+of\s+{year}\s*<",
        flags=re.IGNORECASE,
    )
    m = pat.search(index_html or "")
    if not m:
        return ""
    href = m.group("href")
    return _abs_url(GACC_RELEASE_CALENDAR_INDEX_URL, href)


def _parse_gacc_release_calendar(html: str, year: int, url: str) -> pd.DataFrame:
    soup = BeautifulSoup(html or "", "lxml")

    def _expand_cells(tr) -> list[str]:
        cells = []
        for td in tr.find_all(["th", "td"], recursive=False):
            txt = " ".join(td.get_text(" ", strip=True).split())
            try:
                colspan = int(td.get("colspan") or 1)
            except Exception:
                colspan = 1
            colspan = max(1, colspan)
            cells.extend([txt] * colspan)
        return cells

    table = None
    header_cells: list[str] = []
    for tbl in soup.find_all("table"):
        trs = tbl.find_all("tr")
        if not trs:
            continue
        head = _expand_cells(trs[0])
        head_norm = [str(x).strip() for x in head]
        head_l = [str(x).strip().lower() for x in head_norm]
        if ("release date" in head_l) and any("preliminary" in x for x in head_l):
            table = tbl
            header_cells = head_norm
            break

    if table is None or not header_cells:
        return pd.DataFrame()

    head_l = [str(x).strip().lower() for x in header_cells]
    def _idx_contains(substr: str) -> Optional[int]:
        for i, c in enumerate(head_l):
            if substr in c:
                return i
        return None

    idx_month = _idx_contains("release date")
    idx_pre = _idx_contains("preliminary")
    idx_bul = _idx_contains("monthly bulletin")
    idx_qry = _idx_contains("online query")
    idx_ybk = _idx_contains("yearbook")

    if idx_month is None:
        return pd.DataFrame()

    def _day_from_cell(v: object) -> Optional[int]:
        s = str(v or "").strip().lower()
        if not s or s in {"-", "—"}:
            return None
        m = re.search(r"(\d{1,2})", s)
        if not m:
            return None
        try:
            d = int(m.group(1))
            if 1 <= d <= 31:
                return d
        except Exception:
            return None
        return None

    def _month_num(month_name: str) -> Optional[int]:
        s = str(month_name or "").strip()
        if not s:
            return None
        try:
            return datetime.strptime(s, "%B").month
        except Exception:
            # fallback: abreviação
            try:
                return datetime.strptime(s[:3], "%b").month
            except Exception:
                return None

    rows: list[dict] = []
    trs = table.find_all("tr")
    for tr in trs[1:]:
        cells = _expand_cells(tr)
        if not cells:
            continue
        if len(cells) < len(header_cells):
            cells = cells + ([""] * (len(header_cells) - len(cells)))
        if len(cells) > len(header_cells):
            cells = cells[: len(header_cells)]

        mname = cells[idx_month]
        mnum = _month_num(str(mname))
        if not mnum:
            continue

        def _emit(d: Optional[int], evento: str, importancia: str) -> None:
            if d is None:
                return
            try:
                dt = date(int(year), int(mnum), int(d))
            except Exception:
                return

            ev_l = str(evento or "").lower()
            evento_pt = "China: comércio exterior (GACC)"
            if "preliminary" in ev_l:
                evento_pt = "China: comércio exterior — prévia (GACC)"
            elif "monthly bulletin" in ev_l:
                evento_pt = "China: comércio exterior — boletim mensal (GACC)"
            elif "online query" in ev_l:
                evento_pt = "China: comércio exterior — atualização (GACC)"
            elif "yearbook" in ev_l:
                evento_pt = "China: comércio exterior — anuário (GACC)"
            rows.append(
                {
                    "data": dt.isoformat(),
                    "hora_local": "",
                    "timezone": "Asia/Shanghai",
                    "regiao": "CN",
                    "pais": "China",
                    "evento": evento_pt,
                    "referencia": evento,
                    "tipo": "setor externo",
                    "importancia": importancia,
                    "fonte": "GACC",
                    "url": url,
                }
            )

        if idx_pre is not None:
            _emit(_day_from_cell(cells[idx_pre]), "China Customs: trade statistics (preliminary release)", "alta")
        if idx_bul is not None:
            _emit(_day_from_cell(cells[idx_bul]), "China Customs: trade statistics (monthly bulletin)", "média")

        # Perfil moderado (gestor): desconsidera itens de baixa relevância/baixo acompanhamento.
        # Mantém o core (preliminar + boletim mensal).

    return pd.DataFrame(rows)


def _dt_to_fields(dt: object) -> tuple[Optional[str], Optional[str]]:
    """Converte dt (date/datetime) em (YYYY-MM-DD, HH:MM) se possível."""
    if dt is None:
        return None, None
    try:
        if isinstance(dt, datetime):
            return dt.date().isoformat(), dt.strftime("%H:%M")
        if isinstance(dt, date):
            return dt.isoformat(), None
    except Exception:
        return None, None
    return None, None


def _dt_to_fields_tz(dt: object, tz_name: str) -> tuple[Optional[str], Optional[str]]:
    """Converte dt (date/datetime) em (YYYY-MM-DD, HH:MM), tentando ajustar para tz_name."""
    if dt is None:
        return None, None
    try:
        if isinstance(dt, datetime):
            if dt.tzinfo is not None:
                try:
                    dt = dt.astimezone(ZoneInfo(tz_name))
                except Exception:
                    pass
            return dt.date().isoformat(), dt.strftime("%H:%M")
        if isinstance(dt, date):
            return dt.isoformat(), None
    except Exception:
        return None, None
    return None, None


def _parse_bea_ics(text: str) -> pd.DataFrame:
    """Parse do calendário oficial do BEA (EUA).

    Mantém apenas releases macro mais acompanhados (PIB, renda/gastos, trade etc.).
    """

    cal = Calendar.from_ical(text)

    keep = {
        "Gross Domestic Product": ("atividade", "alta", "EUA: PIB (BEA)"),
        "Personal Income and Outlays": ("atividade/inflação", "alta", "EUA: renda e gastos pessoais (BEA)"),
        "U.S. International Trade in Goods and Services": ("setor externo", "média", "EUA: comércio internacional (BEA)"),
        "U.S. International Transactions": ("setor externo", "baixa", "EUA: transações internacionais (BEA)"),
        "U.S. International Investment Position": ("setor externo", "baixa", "EUA: posição de investimento internacional (BEA)"),
    }

    rows: list[dict] = []
    for comp in cal.walk("VEVENT"):
        try:
            summary = " ".join(str(comp.get("SUMMARY") or "").split())
            dtstart = comp.get("DTSTART")
            dt = getattr(dtstart, "dt", None)
        except Exception:
            continue

        if not summary:
            continue

        tipo = None
        importancia = None
        evento_pt = None
        for k, (tp, imp, label) in keep.items():
            if k.lower() in summary.lower():
                tipo, importancia, evento_pt = tp, imp, label
                break
        if tipo is None:
            continue

        data_iso, hora = _dt_to_fields_tz(dt, "America/New_York")
        if not data_iso:
            continue

        rows.append(
            {
                "data": data_iso,
                "hora_local": hora or "",
                "timezone": "America/New_York",
                "regiao": "US",
                "pais": "EUA",
                "evento": evento_pt or summary,
                "referencia": summary if (evento_pt or "") != summary else "",
                "tipo": tipo,
                "importancia": importancia,
                "fonte": "BEA",
                "url": "https://www.bea.gov/news/schedule",
            }
        )

    return pd.DataFrame(rows)


def _parse_fed_fomc_calendar(html: str, years: set[int]) -> pd.DataFrame:
    """Parse do calendário do FOMC (Fed) a partir do HTML.

    Extrai datas de reuniões (faixas) e cria um evento no último dia da reunião.
    """

    month_map = {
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

    soup = BeautifulSoup(html or "", "lxml")

    rows: list[dict] = []
    for panel in soup.select("div.panel.panel-default"):
        heading = panel.select_one(".panel-heading")
        heading_text = " ".join(heading.get_text(" ", strip=True).split()) if heading else ""
        m_year = re.search(r"\b(\d{4})\s+FOMC\s+Meetings\b", heading_text, flags=re.IGNORECASE)
        if not m_year:
            continue
        try:
            y = int(m_year.group(1))
        except Exception:
            continue
        if y not in years:
            continue

        for meet in panel.select("div.row.fomc-meeting"):
            month_txt = meet.select_one(".fomc-meeting__month")
            date_txt = meet.select_one(".fomc-meeting__date")
            month_name = " ".join(month_txt.get_text(" ", strip=True).split()).lower() if month_txt else ""
            date_range = " ".join(date_txt.get_text(" ", strip=True).split()) if date_txt else ""

            if not month_name or not date_range:
                continue
            mm = month_map.get(month_name)
            if not mm:
                continue

            # pega o último dia numérico (ex.: "28-29" -> 29; "17-18*" -> 18)
            nums = re.findall(r"\d{1,2}", date_range)
            if not nums:
                continue
            try:
                d2 = int(nums[-1])
            except Exception:
                continue

            try:
                dt = date(y, mm, d2)
            except Exception:
                continue

            full_txt = " ".join(meet.get_text(" ", strip=True).split())
            full_l = full_txt.lower()
            if "notation vote" in full_l:
                evento = "EUA: FOMC (voto por notação)"
                importancia = "média"
            else:
                evento = "EUA: FOMC (decisão de juros)"
                importancia = "alta"

            rows.append(
                {
                    "data": dt.isoformat(),
                    "hora_local": "14:00",
                    "timezone": "America/New_York",
                    "regiao": "US",
                    "pais": "EUA",
                    "evento": evento,
                    "referencia": "",
                    "tipo": "política monetária",
                    "importancia": importancia,
                    "fonte": "Fed",
                    "url": FED_FOMC_CALENDAR_URL,
                }
            )

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.drop_duplicates(subset=["data", "evento", "fonte"])


def _bcb_agendaics_url(lista: str) -> str:
    """Monta a URL do feed ICS do BCB para uma lista/categoria."""

    return f"{BCB_EXPORTARICS_AGENDA_URL}?lista={quote(str(lista or '').strip())}"


def _parse_bcb_ics(text: str, nome_calendario: str) -> pd.DataFrame:
    """Parse de um feed ICS do BCB (por categoria)."""

    meta = {
        "Reuniões do Copom": ("Brasil: Copom (reunião)", "política monetária", "alta"),
        "Atas e Comunicados do Copom": ("Brasil: Copom (ata/comunicado)", "política monetária", "alta"),
        "Focus": ("Brasil: Focus (expectativas)", "expectativas", "média"),
        "Índice de atividade econômica (IBC-Br)": ("Brasil: IBC-Br (atividade)", "atividade", "média"),
        "Relatório de Política Monetária": ("Brasil: Relatório de Política Monetária (BCB)", "política monetária", "média"),
        "Boletim Regional": ("Brasil: Boletim Regional (BCB)", "atividade", "média"),
        "Relatório de Estabilidade Financeira": ("Brasil: Relatório de Estabilidade Financeira (BCB)", "estabilidade financeira", "média"),
        "Estatísticas macroeconômicas": ("Brasil: estatísticas macroeconômicas (BCB)", "macro", "média"),
        "Estatísticas monetárias e de crédito": ("Brasil: estatísticas monetárias e crédito (BCB)", "crédito", "média"),
        "Estatísticas fiscais": ("Brasil: estatísticas fiscais (BCB)", "fiscal", "média"),
        "Estatísticas do setor externo": ("Brasil: estatísticas do setor externo (BCB)", "setor externo", "média"),
    }

    # Normaliza chaves (há variações de espaço/hífen no HTML)
    def _pick_meta(name: str) -> tuple[str, str, str]:
        for k, v in meta.items():
            if k.lower() == str(name or "").strip().lower():
                return v
        # fallback
        return (f"Brasil: {nome_calendario}", "macro", "baixa")

    evento_label, tipo, importancia = _pick_meta(nome_calendario)

    cal = Calendar.from_ical(text)
    rows: list[dict] = []
    for comp in cal.walk("VEVENT"):
        try:
            summary = " ".join(str(comp.get("SUMMARY") or "").split())
            dtstart = comp.get("DTSTART")
            dt = getattr(dtstart, "dt", None)
            url = str(comp.get("URL") or "").strip()
        except Exception:
            continue

        data_iso, hora = _dt_to_fields_tz(dt, "America/Sao_Paulo")
        if not data_iso:
            continue

        rows.append(
            {
                "data": data_iso,
                "hora_local": hora or "",
                "timezone": "America/Sao_Paulo",
                "regiao": "BR",
                "pais": "Brasil",
                "evento": evento_label,
                "referencia": summary if summary and summary != evento_label else "",
                "tipo": tipo,
                "importancia": importancia,
                "fonte": "BCB",
                "url": url or "https://www.bcb.gov.br/acessoinformacao/calendariobc",
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.drop_duplicates(subset=["data", "evento", "fonte", "referencia"])


def _parse_eurostat_events_json(payload: object) -> pd.DataFrame:
    """Parse do payload do Eurostat /o/calendars/eventsJson."""

    macro_pats = [
        r"\binflation\b",
        r"\bhicp\b",
        r"\bgdp\b",
        r"\bunemployment\b",
        r"\bindustrial production\b",
        r"\bproducer prices\b|\bppi\b",
        r"\bretail trade\b|\bretail\b",
        r"\bbalance of payments\b|\bcurrent account\b",
        r"\binternational trade in goods\b",
    ]
    macro_re = re.compile("|".join(macro_pats), flags=re.IGNORECASE)

    rows: list[dict] = []
    items = payload if isinstance(payload, list) else []
    for ev in items:
        if not isinstance(ev, dict):
            continue

        title = " ".join(str(ev.get("title") or "").split())
        start_s = str(ev.get("start") or "").strip()
        types = ev.get("types") or []
        type_labels = {
            " ".join(str(t.get("label") or "").split())
            for t in types
            if isinstance(t, dict) and str(t.get("label") or "").strip()
        }

        if not title or not start_s:
            continue

        # Mantém apenas releases (evita ruído de "Statistics Explained" etc.)
        if not ("Data release" in type_labels or "Euro indicators release" in type_labels):
            continue

        if not macro_re.search(title):
            continue

        # Parse ISO (ex.: 2027-01-06T11:00Z). O "Z" do Eurostat é
        # a hora de parede de Luxemburgo mal rotulada, não UTC:
        # release sai às 11:00 CET/CEST o ano inteiro (protocolo
        # Eurostat), e o payload traz 11:00Z também no verão —
        # converter como UTC gerava 12:00/13:00 em Luxemburgo e
        # 08:00 em Brasília (certo: 07:00 no inverno, 06:00 no
        # verão). Vale a hora como veio, fuso Europe/Luxembourg.
        try:
            dt_local = datetime.fromisoformat(
                start_s.replace("Z", "+00:00")).replace(tzinfo=None)
        except Exception:
            continue

        data_iso, hora = _dt_to_fields_tz(dt_local, "Europe/Luxembourg")
        if not data_iso:
            continue

        tl = title.lower()
        tipo = "macro"
        importancia = "média"
        evento_pt = title

        if "unemployment" in tl:
            evento_pt = "Europa: desemprego (Eurostat)"
            tipo, importancia = "trabalho", "alta"
        elif "inflation" in tl or "hicp" in tl:
            evento_pt = "Europa: inflação (HICP) (Eurostat)"
            tipo, importancia = "inflação", "alta"
        elif "gdp" in tl:
            evento_pt = "Europa: PIB (Eurostat)"
            tipo, importancia = "atividade", "alta"
        elif "industrial production" in tl:
            evento_pt = "Europa: produção industrial (Eurostat)"
            tipo, importancia = "atividade", "média"
        elif "producer prices" in tl or "ppi" in tl:
            evento_pt = "Europa: preços ao produtor (PPI) (Eurostat)"
            tipo, importancia = "inflação", "média"
        elif "retail" in tl:
            evento_pt = "Europa: vendas no varejo (Eurostat)"
            tipo, importancia = "atividade", "média"
        elif "balance of payments" in tl or "current account" in tl:
            evento_pt = "Europa: balanço de pagamentos / conta corrente (Eurostat)"
            tipo, importancia = "setor externo", "média"
        elif "international trade in goods" in tl:
            evento_pt = "Europa: comércio internacional de bens (Eurostat)"
            tipo, importancia = "setor externo", "média"

        rows.append(
            {
                "data": data_iso,
                "hora_local": hora or "",
                "timezone": "Europe/Luxembourg",
                "regiao": "EU",
                "pais": "Europa",
                "evento": evento_pt,
                "referencia": title if evento_pt != title else "",
                "tipo": tipo,
                "importancia": importancia,
                "fonte": "Eurostat",
                "url": EUROSTAT_RELEASE_CALENDAR_URL,
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.drop_duplicates(subset=["data", "evento", "fonte", "referencia"])


def _parse_bls_ics(text: str) -> pd.DataFrame:
    cal = Calendar.from_ical(text)

    # Foco: releases que tipicamente entram no radar de gestor
    keep = {
        "Consumer Price Index": ("inflação", "alta"),
        "Employment Situation": ("trabalho", "alta"),
        "Producer Price Index": ("inflação", "média"),
        "Job Openings and Labor Turnover": ("trabalho", "média"),
        "Employment Cost Index": ("trabalho", "média"),
        "Import and Export Price Indexes": ("inflação", "média"),
    }

    labels_pt = {
        "Consumer Price Index": "EUA: CPI (inflação ao consumidor)",
        "Employment Situation": "EUA: Relatório de emprego (Payroll)",
        "Producer Price Index": "EUA: PPI (inflação ao produtor)",
        "Job Openings and Labor Turnover": "EUA: JOLTS (vagas e rotatividade)",
        "Employment Cost Index": "EUA: ECI (custo do trabalho)",
        "Import and Export Price Indexes": "EUA: preços de importação e exportação",
    }

    rows: list[dict] = []
    for comp in cal.walk("VEVENT"):
        try:
            summary = str(comp.get("SUMMARY") or "").strip()
            dtstart = comp.get("DTSTART")
            dt = getattr(dtstart, "dt", None)
        except Exception:
            continue

        if not summary:
            continue

        tipo = None
        importancia = None
        match_key = None
        for k, (tp, imp) in keep.items():
            if k.lower() in summary.lower():
                tipo, importancia = tp, imp
                match_key = k
                break
        if tipo is None:
            continue

        # BLS publica o ICS em UTC (13:30Z = 08:30 Eastern no inverno):
        # sem converter, a hora UTC era rotulada US/Eastern e a agenda
        # exibia o dado americano 5h depois do real em Brasília.
        data_iso, hora = _dt_to_fields_tz(dt, "America/New_York")
        if not data_iso:
            continue

        evento_pt = labels_pt.get(match_key or "", summary)
        rows.append(
            {
                "data": data_iso,
                "hora_local": hora or "",
                "timezone": "America/New_York",
                "regiao": "US",
                "pais": "EUA",
                "evento": evento_pt,
                "referencia": summary if evento_pt != summary else "",
                "tipo": tipo,
                "importancia": importancia,
                "fonte": "BLS",
                "url": "https://www.bls.gov/schedule/",
            }
        )

    return pd.DataFrame(rows)


def _parse_ibge_calendar(html: str) -> pd.DataFrame:
    # Extrai pares (data dd/mm/aaaa) + primeiro link (título + url) logo após.
    # O HTML do IBGE tende a conter repetição; a regex abaixo é tolerante.
    pat = re.compile(
        r"(?P<data>\d{2}/\d{2}/\d{4})\s*.*?href=(?:\"|')(?P<href>[^\"']+)(?:\"|')[^>]*>(?P<titulo>[^<]{3,200})</a>",
        flags=re.IGNORECASE | re.DOTALL,
    )

    # Keywords: manter só os releases macro mais acompanhados.
    kw = [
        "ipca",
        "ipca-15",
        "índice nacional de preços ao consumidor",
        "pim",
        "pesquisa industrial mensal",
        "pmc",
        "pesquisa mensal de comércio",
        "pms",
        "pesquisa mensal de serviços",
        "pnad",
        "contas nacionais trimestrais",
        "pib",
    ]

    def _is_macro(t: str) -> bool:
        s = str(t or "").strip().lower()
        return any(k in s for k in kw)

    rows: list[dict] = []
    for m in pat.finditer(html):
        try:
            dt = datetime.strptime(m.group("data"), "%d/%m/%Y").date()
        except Exception:
            continue
        titulo = (m.group("titulo") or "").strip()
        href = (m.group("href") or "").strip()
        url = _abs_url(IBGE_CALENDAR_URL, href)
        if not titulo or not _is_macro(titulo):
            continue

        rows.append(
            {
                "data": dt.isoformat(),
                # Divulgação do IBGE é às 09:00 de Brasília (mesma
                # hora da API v3/calendário conhecido); sem hora, o
                # evento ficava "hoje sai" o dia inteiro pós-dado.
                "hora_local": "09:00",
                "timezone": "America/Sao_Paulo",
                "regiao": "BR",
                "pais": "Brasil",
                "evento": titulo,
                "referencia": "",
                "tipo": "atividade/inflação",
                "importancia": "alta",
                "fonte": "IBGE",
                "url": url,
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    # Dedup básico (mesmo dia + mesmo evento)
    df["_k"] = df["data"].astype(str) + "|" + df["evento"].astype(str)
    df = df.drop_duplicates(subset=["_k"]).drop(columns=["_k"], errors="ignore")
    return df



# alias_produto da API -> nome de evento com a palavra que a grade procura
# (proxima() casa por termo: ipca, ipca-15, pim, pmc, pms, pnad, pib).
# IPCA-E e INPC ficam fora de propósito: não são o IPCA da grade.
_IBGE_EVENTOS = {
    "indice-nacional-de-precos-ao-consumidor-amplo":
        ("Brasil: IPCA (IBGE)", "inflação", "alta"),
    "indice-nacional-de-precos-ao-consumidor-amplo-15":
        ("Brasil: IPCA-15 (IBGE)", "inflação", "alta"),
    "pesquisa-industrial-mensal-producao-fisica-brasil":
        ("Brasil: indústria PIM (IBGE)", "atividade", "média"),
    "pesquisa-mensal-de-comercio":
        ("Brasil: varejo PMC (IBGE)", "atividade", "média"),
    "pesquisa-mensal-de-servicos":
        ("Brasil: serviços PMS (IBGE)", "atividade", "média"),
    "pesquisa-nacional-por-amostra-de-domicilios-continua-mensal":
        ("Brasil: desemprego PNAD Contínua (IBGE)", "trabalho", "alta"),
    "pesquisa-nacional-por-amostra-de-domicilios-continua-trimestral":
        ("Brasil: desemprego PNAD Contínua trimestral (IBGE)",
         "trabalho", "alta"),
    "contas-nacionais-trimestrais":
        ("Brasil: PIB — contas nacionais trimestrais (IBGE)",
         "atividade", "alta"),
}


def _parse_ibge_calendario_api(payload: object) -> pd.DataFrame:
    """API v3 calendário: data_divulgacao vem em UTC (12:00 = 09:00 BRT)."""
    items = payload.get("items") if isinstance(payload, dict) else None
    rows: list[dict] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        meta = _IBGE_EVENTOS.get(str(item.get("alias_produto") or ""))
        if not meta:
            continue
        try:
            dt_utc = datetime.strptime(
                str(item.get("data_divulgacao") or ""),
                "%d/%m/%Y %H:%M:%S").replace(tzinfo=timezone.utc)
        except Exception:
            continue
        dt = dt_utc.astimezone(ZoneInfo("America/Sao_Paulo"))
        evento, tipo, importancia = meta
        mes, ano = item.get("mes_referencia_inicio"), \
            item.get("ano_referencia_inicio")
        rows.append({
            "data": dt.date().isoformat(),
            "hora_local": dt.strftime("%H:%M"),
            "timezone": "America/Sao_Paulo",
            "regiao": "BR",
            "pais": "Brasil",
            "evento": evento,
            "referencia": (f"{int(mes):02d}/{int(ano)}"
                           if mes and ano else ""),
            "tipo": tipo,
            "importancia": importancia,
            "fonte": "IBGE",
            "url": IBGE_CALENDAR_URL,
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.drop_duplicates(subset=["data", "evento"]).reset_index(
        drop=True)


def _fetch_ibge_calendario_api() -> pd.DataFrame:
    """API oficial com retry e janelas alternativas.

    Em 21/12/2026 a coleta do CI voltou IBGE=0 sem nenhum log (a exceção
    era engolida) e a agenda publicada ficou sem IPCA-15/PNAD/IPCA,
    embora a mesma API respondesse 200 fora do CI. Uma tentativa só, sem
    registrar o erro, transforma falha transitória em ausência silenciosa.
    """
    hoje = date.today()
    janelas = [(7, 400), (7, 120), (30, 180)]
    ultimo_erro: Optional[Exception] = None
    for tentativa, (antes, depois) in enumerate(janelas, start=1):
        try:
            frames = []
            pagina = 1
            while pagina <= 10:
                payload = _fetch_json(IBGE_CALENDARIO_API_URL, {
                    "de": (hoje - timedelta(days=antes)).isoformat(),
                    "ate": (hoje + timedelta(days=depois)).isoformat(),
                    "qtd": 1000, "page": pagina})
                frames.append(_parse_ibge_calendario_api(payload))
                total = payload.get("totalPages") \
                    if isinstance(payload, dict) else 1
                if pagina >= int(total or 1):
                    break
                pagina += 1
            frames = [f for f in frames if f is not None and not f.empty]
            if frames:
                return pd.concat(frames, ignore_index=True).drop_duplicates(
                    subset=["data", "evento"]).reset_index(drop=True)
            ultimo_erro = RuntimeError(
                "API IBGE respondeu sem nenhum evento macro conhecido")
        except Exception as e:  # registra e tenta a próxima janela
            ultimo_erro = e
        print(f"⚠️ IBGE API tentativa {tentativa}/{len(janelas)} falhou: "
              f"{ultimo_erro!r}")
    raise RuntimeError(f"IBGE API indisponível: {ultimo_erro!r}")


# Calendário oficial conhecido, conferido ao vivo na API v3 em 21/12/2026.
# Último recurso quando API + HTML voltam 0 E a agenda anterior também já
# estava sem IBGE (a trava de preservação não tem o que preservar).
# Só entram datas futuras; a lista expira sozinha e nunca substitui a API.
# (data, alias, mes_referencia, ano_referencia)
_IBGE_CALENDARIO_CONHECIDO = [
    ("2026-12-23", "indice-nacional-de-precos-ao-consumidor-amplo-15", 12, 2026),
    ("2026-12-29",
     "pesquisa-nacional-por-amostra-de-domicilios-continua-mensal", 11, 2026),
    ("2027-01-07", "pesquisa-industrial-mensal-producao-fisica-brasil", 11, 2026),
    ("2027-01-12", "indice-nacional-de-precos-ao-consumidor-amplo", 12, 2026),
    ("2027-01-13", "pesquisa-mensal-de-servicos", 11, 2026),
    ("2027-01-15", "pesquisa-mensal-de-comercio", 11, 2026),
    ("2027-01-29",
     "pesquisa-nacional-por-amostra-de-domicilios-continua-mensal", 12, 2026),
    ("2027-02-03", "pesquisa-industrial-mensal-producao-fisica-brasil", 12, 2026),
    ("2027-02-16", "pesquisa-mensal-de-servicos", 12, 2026),
    ("2027-02-17", "pesquisa-mensal-de-comercio", 12, 2026),
    ("2027-02-19",
     "pesquisa-nacional-por-amostra-de-domicilios-continua-trimestral", 10, 2026),
    ("2027-03-02", "contas-nacionais-trimestrais", 10, 2026),
]


def _ibge_calendario_conhecido(hoje: Optional[date] = None) -> pd.DataFrame:
    hoje = hoje or date.today()
    rows = []
    for data_iso, alias, mes, ano in _IBGE_CALENDARIO_CONHECIDO:
        if date.fromisoformat(data_iso) < hoje:
            continue
        evento, tipo, importancia = _IBGE_EVENTOS[alias]
        rows.append({
            "data": data_iso, "hora_local": "09:00",
            "timezone": "America/Sao_Paulo", "regiao": "BR",
            "pais": "Brasil", "evento": evento,
            "referencia": f"{mes:02d}/{ano}", "tipo": tipo,
            "importancia": importancia, "fonte": "IBGE",
            "url": IBGE_CALENDAR_URL,
        })
    return pd.DataFrame(rows)


def _parse_ecb_mgcgc(html: str) -> pd.DataFrame:
    # Captura "DD/MM/YYYY" seguido de descrição (mesmo que haja tags entre).
    pat = re.compile(
        r"(?P<data>\d{2}/\d{2}/\d{4}).{0,80}?Governing Council.*?monetary policy meeting.*?(?:Day\s*2|press conference)",
        flags=re.IGNORECASE | re.DOTALL,
    )

    rows: list[dict] = []
    for m in pat.finditer(html):
        try:
            dt = datetime.strptime(m.group("data"), "%d/%m/%Y").date()
        except Exception:
            continue

        rows.append(
            {
                "data": dt.isoformat(),
                "hora_local": "",
                "timezone": "Europe/Frankfurt",
                "regiao": "EU",
                "pais": "Zona do Euro",
                "evento": "ECB: reunião de política monetária (dia 2) + coletiva",
                "referencia": "",
                "tipo": "política monetária",
                "importancia": "alta",
                "fonte": "ECB",
                "url": ECB_MGCGC_URL,
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df.drop_duplicates(subset=["data", "evento"])
    return df


# Evento brasileiro essencial: sem ele a agenda está parcial, mesmo que
# a fonte tenha voltado com outros eventos (ex.: IBGE só com PMC, BCB só
# com Focus) ou que EUA/Europa tenham voltado cheios. IPCA/IPCA-15 sai
# todo mês (janela de 60d sempre tem um numa coleta completa); Copom
# reúne ~8x/ano (90d sempre tem reunião ou ata). Mesma régua em
# verificar_dados.check_agenda e exportar_front.agenda.
_ESSENCIAIS_BR = (
    # (fonte, rótulo, termos no nome do evento, horizonte em dias)
    ("IBGE", "IBGE: IPCA/IPCA-15",
     ("ipca", "preços ao consumidor amplo",
      "precos ao consumidor amplo"), 60),
    ("BCB", "BCB: Copom", ("copom",), 90),
)


def _faltam_essenciais_br(df: pd.DataFrame,
                          hoje: Optional[date] = None) -> list[str]:
    """Rótulos dos essenciais BR ausentes na janela futura de ``df``."""
    hoje = hoje or date.today()
    if df is None or df.empty or not {"data", "evento", "fonte"} \
            <= set(df.columns):
        return [rotulo for _, rotulo, _, _ in _ESSENCIAIS_BR]
    datas = pd.to_datetime(df["data"], errors="coerce").dt.date
    eventos = df["evento"].astype(str).str.lower()
    fontes = df["fonte"].astype(str)
    faltam = []
    for fonte, rotulo, termos, horizonte in _ESSENCIAIS_BR:
        limite = hoje + timedelta(days=horizonte)
        # IPCA-E ("...Amplo Especial") não é o IPCA da grade.
        casa = eventos.str.contains("|".join(map(re.escape, termos)),
                                    regex=True)
        if fonte == "IBGE":
            casa &= ~eventos.str.contains(r"ipca-e|especial", regex=True)
        tem = bool(((fontes == fonte) & casa
                    & (datas >= hoje) & (datas <= limite)).any())
        if not tem:
            faltam.append(rotulo)
    return faltam


def atualizar_agenda_releases_csv(
    out_csv: Path = AGENDA_RELEASES_CSV,
    out_status: Path = AGENDA_RELEASES_STATUS_JSON,
) -> tuple[Path, Path]:
    """Atualiza o CSV offline com uma agenda enxuta de releases.

    Offline-first:
    - ALLOW_NETWORK=False => erro (este código é só para o job de atualização).
    - Runtime Streamlit deve apenas ler o CSV.
    """

    out_csv.parent.mkdir(parents=True, exist_ok=True)

    fontes: dict[str, int] = {}
    frames: list[pd.DataFrame] = []

    # 1) EUA — BLS (iCal oficial)
    try:
        bls_ics = _fetch_text(BLS_ICS_URL)
        df_bls = _parse_bls_ics(bls_ics)
        frames.append(df_bls)
        fontes["BLS_ics"] = int(len(df_bls))
    except Exception:
        fontes["BLS_ics"] = 0

    # 1b) EUA — BEA (iCal oficial)
    try:
        bea_ics = _fetch_text(BEA_ICS_URL)
        df_bea = _parse_bea_ics(bea_ics)
        frames.append(df_bea)
        fontes["BEA_ics"] = int(len(df_bea))
    except Exception:
        fontes["BEA_ics"] = 0

    # 1c) EUA — Fed (FOMC meeting calendar)
    try:
        fed_html = _fetch_text(FED_FOMC_CALENDAR_URL)
        years = {datetime.now().year, datetime.now().year + 1}
        df_fomc = _parse_fed_fomc_calendar(fed_html, years=years)
        frames.append(df_fomc)
        fontes["Fed_fomc_html"] = int(len(df_fomc))
    except Exception:
        fontes["Fed_fomc_html"] = 0

    # 2) Brasil — IBGE: API oficial de calendário (primária; a página
    # HTML fica atrás de anti-bot e devolvia 0) com HTML de fallback.
    df_ibge = pd.DataFrame()
    try:
        df_ibge = _fetch_ibge_calendario_api()
        fontes["IBGE_api"] = int(len(df_ibge))
    except Exception as e:
        fontes["IBGE_api"] = 0
        fontes["IBGE_api_erro"] = repr(e)[:300]
        print(f"⚠️⚠️ FONTE ESSENCIAL ZEROU: IBGE API = 0 ({e!r})")
    if df_ibge.empty:
        try:
            ibge_html = _fetch_text(IBGE_CALENDAR_URL)
            df_ibge = _parse_ibge_calendar(ibge_html)
            fontes["IBGE_html"] = int(len(df_ibge))
        except Exception as e:
            fontes["IBGE_html"] = 0
            fontes["IBGE_html_erro"] = repr(e)[:300]
            print(f"⚠️⚠️ FONTE ESSENCIAL ZEROU: IBGE HTML = 0 ({e!r})")
    # Fallback conhecido entra depois da preservação (abaixo): se a
    # coleta inteira zerou, a guarda de agenda anterior tem prioridade.
    if not df_ibge.empty:
        frames.append(df_ibge)

    # 2b) Brasil — BCB (iCal oficial por calendário temático)
    try:
        wanted = [
            # Política monetária / comunicação
            "Reuniões do Copom",
            "Atas e Comunicados do Copom",
            "Relatório de Política Monetária",
            "Relatório de Estabilidade Financeira",
            # Expectativas / atividade
            "Focus",
            "Índice de atividade econômica (IBC-Br)",
            "Boletim Regional",
        ]

        bcb_frames: list[pd.DataFrame] = []
        bcb_falhas: list[str] = []
        for name in wanted:
            # Falha numa categoria não descarta as demais já coletadas:
            # retorno parcial do BCB é tratado abaixo (preservação do
            # essencial + trava), não virando BCB=0 em silêncio.
            try:
                ics_text = _fetch_text(_bcb_agendaics_url(name), timeout=60)
                df_bcb = _parse_bcb_ics(ics_text, nome_calendario=name)
            except Exception as e:
                bcb_falhas.append(name)
                print(f"⚠️ BCB categoria {name!r} falhou: {e!r}")
                continue
            if df_bcb is not None and not df_bcb.empty:
                bcb_frames.append(df_bcb)
        df_bcb_all = pd.concat(bcb_frames, ignore_index=True) if bcb_frames else pd.DataFrame()
        frames.append(df_bcb_all)
        fontes["BCB_ics"] = int(len(df_bcb_all))
        if bcb_falhas:
            fontes["BCB_categorias_falhas"] = bcb_falhas
    except Exception:
        fontes["BCB_ics"] = 0

    # 3) Europa — ECB (calendário oficial; parse HTML)
    try:
        ecb_html = _fetch_text(ECB_MGCGC_URL)
        df_ecb = _parse_ecb_mgcgc(ecb_html)
        frames.append(df_ecb)
        fontes["ECB_html"] = int(len(df_ecb))
    except Exception:
        fontes["ECB_html"] = 0

    # 3b) Europa — Eurostat (release calendar oficial; HTML semanal)
    try:
        start_day = datetime.now(timezone.utc).date()
        horizon_days = 180
        step_days = 45
        euro_frames: list[pd.DataFrame] = []

        for i in range(0, horizon_days, step_days):
            d0 = start_day + timedelta(days=i)
            d1 = min(start_day + timedelta(days=horizon_days), d0 + timedelta(days=step_days))
            start_iso = datetime(d0.year, d0.month, d0.day, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
            end_iso = datetime(d1.year, d1.month, d1.day, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")

            payload = _fetch_json(
                EUROSTAT_EVENTS_JSON_URL,
                params={"start": start_iso, "end": end_iso, "timeZone": "UTC"},
                timeout=30,
            )
            df_chunk = _parse_eurostat_events_json(payload)
            if df_chunk is not None and not df_chunk.empty:
                euro_frames.append(df_chunk)

        df_eurostat = pd.concat(euro_frames, ignore_index=True) if euro_frames else pd.DataFrame()
        frames.append(df_eurostat)
        fontes["Eurostat_html"] = int(len(df_eurostat))
    except Exception:
        fontes["Eurostat_html"] = 0

    # 4) China — (ainda não há fonte pública estável sem chave). Mantém vazio.
    cn_total = 0

    # 4a) China — NBS (Release Calendar oficial, anual)
    try:
        idx = _fetch_text(NBS_RELEASE_CALENDAR_INDEX_URL)
        years = {datetime.now().year, datetime.now().year + 1}
        nbs_frames: list[pd.DataFrame] = []
        for y in sorted(years):
            url = _find_nbs_calendar_url_for_year(idx, y)
            if not url:
                continue
            html_nbs = _fetch_text(url)
            df_nbs = _parse_nbs_release_calendar(html_nbs, y, url)
            if df_nbs is not None and not df_nbs.empty:
                nbs_frames.append(df_nbs)
        df_nbs_all = pd.concat(nbs_frames, ignore_index=True) if nbs_frames else pd.DataFrame()
        frames.append(df_nbs_all)
        fontes["NBS_html"] = int(len(df_nbs_all))
        cn_total += int(len(df_nbs_all))
    except Exception:
        fontes["NBS_html"] = 0

    # 4b) China — GACC (Customs trade statistics release calendar)
    try:
        idx = _fetch_text(GACC_RELEASE_CALENDAR_INDEX_URL)
        years = {datetime.now().year, datetime.now().year + 1}
        gacc_frames: list[pd.DataFrame] = []
        for y in sorted(years):
            url = _find_gacc_calendar_url_for_year(idx, y)
            if not url:
                continue
            html_gacc = _fetch_text(url)
            df_gacc = _parse_gacc_release_calendar(html_gacc, y, url)
            if df_gacc is not None and not df_gacc.empty:
                gacc_frames.append(df_gacc)
        df_gacc_all = pd.concat(gacc_frames, ignore_index=True) if gacc_frames else pd.DataFrame()
        frames.append(df_gacc_all)
        fontes["GACC_html"] = int(len(df_gacc_all))
        cn_total += int(len(df_gacc_all))
    except Exception:
        fontes["GACC_html"] = 0

    fontes["CN"] = int(cn_total)

    frames_cheios = [f for f in frames if f is not None and not f.empty]
    df = (pd.concat(frames_cheios, ignore_index=True)
          if frames_cheios else pd.DataFrame())

    # Coleta nova totalmente vazia nunca republica a agenda anterior
    # com status fresco: levanta e os dois arquivos ficam como estavam
    # (a auditoria julga a anterior pela idade, sem fingir dado novo).
    coleta_nova_vazia = df.empty

    # Fonte essencial que caiu OU voltou parcial nesta rodada (IBGE sem
    # IPCA/IPCA-15 futuro, BCB sem Copom futuro — mesmo com outros
    # eventos da fonte) não apaga os eventos futuros dela da agenda
    # anterior: em 21/12/2026 a coleta perdeu o IBGE em silêncio, o
    # IPCA-15 de 23/12 sumiu da agenda e a manchete virou um dado dos
    # EUA. Preserva e registra em fontes (status honesto).
    try:
        anterior = pd.read_csv(out_csv, dtype=str).fillna("")
    except Exception:
        anterior = pd.DataFrame()
    if not coleta_nova_vazia:
        hoje_iso = date.today().isoformat()
        faltam = _faltam_essenciais_br(df)
        for fonte_essencial, rotulo, _termos, _horizonte in _ESSENCIAIS_BR:
            if rotulo not in faltam:
                continue
            tinha_algo = (not df.empty and "fonte" in df.columns
                          and bool((df["fonte"] == fonte_essencial).any()))
            if tinha_algo:
                fontes[f"{fonte_essencial}_parcial"] = 1
            velhos = pd.DataFrame()
            if not anterior.empty and {"fonte", "data"} <= set(anterior.columns):
                velhos = anterior[(anterior["fonte"] == fonte_essencial)
                                  & (anterior["data"] >= hoje_iso)]
            if not velhos.empty:
                df = pd.concat([df, velhos], ignore_index=True)
                fontes[f"{fonte_essencial}_preservado"] = int(len(velhos))
                print(f"⚠️⚠️ {rotulo} ausente na coleta nova: "
                      f"{len(velhos)} eventos futuros de {fonte_essencial} "
                      "preservados da agenda anterior.")
            if rotulo in _faltam_essenciais_br(df):
                # Anterior também sem o essencial: preservação não resolve.
                fontes[f"{fonte_essencial}_ausente"] = 1
                print(f"⚠️⚠️ EVENTO ESSENCIAL AUSENTE: {rotulo} não veio "
                      "na coleta nem estava na agenda anterior.")

    # IBGE sem IPCA/IPCA-15 futuro e preservação sem o que preservar,
    # mas o resto da coleta veio: calendário oficial conhecido em vez
    # de agenda sem inflação brasileira. Coleta inteira vazia não
    # passa por aqui — a guarda abaixo preserva a agenda anterior.
    if not coleta_nova_vazia and \
            "IBGE: IPCA/IPCA-15" in _faltam_essenciais_br(df):
        conhecido = _ibge_calendario_conhecido()
        if not conhecido.empty:
            df = pd.concat([df, conhecido], ignore_index=True)
            fontes["IBGE_fallback_conhecido"] = int(len(conhecido))
            if "IBGE: IPCA/IPCA-15" not in _faltam_essenciais_br(df):
                fontes.pop("IBGE_ausente", None)
            print("⚠️⚠️ IBGE sem IPCA/IPCA-15 futuro: usando calendário "
                  f"oficial conhecido ({len(conhecido)} eventos "
                  "futuros). Investigar a coleta, não é o caminho normal.")

    # Normalização e ordenação
    if not df.empty:
        df["data"] = pd.to_datetime(df["data"], errors="coerce")
        df = df.dropna(subset=["data"])
        df["data"] = df["data"].dt.date.astype(str)

        for col in [
            "hora_local",
            "timezone",
            "regiao",
            "pais",
            "evento",
            "referencia",
            "tipo",
            "importancia",
            "fonte",
            "url",
        ]:
            if col not in df.columns:
                df[col] = ""

        df = df[
            [
                "data",
                "hora_local",
                "timezone",
                "regiao",
                "pais",
                "evento",
                "referencia",
                "tipo",
                "importancia",
                "fonte",
                "url",
            ]
        ].copy()

        # Dedup: preferir linha mais "completa" (ex.: com hora preenchida)
        try:
            df["_hora_ok"] = df["hora_local"].astype(str).str.strip().ne("").astype(int)
            df = df.sort_values(["data", "regiao", "evento", "fonte", "_hora_ok"], ascending=[True, True, True, True, False])
            df = df.drop_duplicates(subset=["data", "regiao", "evento", "fonte"], keep="first")
        except Exception:
            pass
        df = df.drop(columns=["_hora_ok"], errors="ignore")

        df = df.sort_values(["data", "regiao", "evento"], ascending=[True, True, True]).reset_index(drop=True)

    # Status simples (para auditoria / health-check)
    now = datetime.now()
    try:
        df_tmp = df.copy()
        df_tmp["data"] = pd.to_datetime(df_tmp.get("data"), errors="coerce")
        prox_60d = df_tmp[(df_tmp["data"].notna()) & (df_tmp["data"] <= (now + timedelta(days=60))) & (df_tmp["data"] >= (now - timedelta(days=1)))]
        eventos_prox_60d = int(len(prox_60d))
    except Exception:
        eventos_prox_60d = 0

    # Trava da agenda parcial: retorno cheio de EUA/Europa (ou BR só com
    # evento não essencial) não aprova nem publica sem IPCA/IPCA-15 e
    # Copom futuros, mesmo depois de preservação e fallback conhecido.
    faltam_essenciais = _faltam_essenciais_br(df)
    ok = bool((not coleta_nova_vazia) and (eventos_prox_60d >= 5)
              and not faltam_essenciais)
    if not ok:
        # Coleta vazia/insuficiente/parcial nunca sobrescreve a última
        # agenda boa (nem o status dela): em 2026-12-20 uma coleta sem
        # rede apagou o CSV válido e a auditoria passou a acusar arquivo
        # inválido; em 21/12 uma parcial sem IBGE foi publicada como ok.
        # O chamador registra o erro; a auditoria julga a agenda preservada
        # pela cobertura e pela idade do status, sem fingir dado novo.
        raise RuntimeError(
            "Agenda: coleta vazia, insuficiente ou parcial sem evento "
            f"brasileiro essencial {faltam_essenciais} "
            f"(eventos={int(len(df))}, próximos 60d={eventos_prox_60d}, fontes={fontes}); "
            "agenda anterior preservada."
        )

    status = AgendaStatus(
        ok=ok,
        gerado_em=now.isoformat(timespec="seconds"),
        eventos_total=int(len(df)) if df is not None and not df.empty else 0,
        eventos_proximos_60d=eventos_prox_60d,
        fontes=fontes,
        observacao=(
            ("⚠️ IBGE via calendário conhecido (coleta sem IPCA/IPCA-15 "
             "futuro). "
             if fontes.get("IBGE_fallback_conhecido") else "")
            + ("⚠️ Retorno parcial preservado da agenda anterior: "
               + ", ".join(
                   f"{f} ({fontes[f'{f}_preservado']} eventos)"
                   for f in ("IBGE", "BCB")
                   if fontes.get(f"{f}_preservado")) + ". "
               if any(fontes.get(f"{f}_preservado")
                      for f in ("IBGE", "BCB")) else "")
            + ("⚠️ Categorias do BCB que falharam: "
               + ", ".join(fontes.get("BCB_categorias_falhas") or [])
               + ". "
               if fontes.get("BCB_categorias_falhas") else "")
            + ("Cobertura: BR (IBGE + BCB), EUA (BLS + BEA + Fed/FOMC), Europa (Eurostat + ECB), China (NBS + GACC)."
               if (fontes.get("CN") or 0) > 0
               else "Cobertura: BR (IBGE + BCB), EUA (BLS + BEA + Fed/FOMC), Europa (Eurostat + ECB). China falhou ao obter NBS/GACC.")
        ),
    )

    # CSV + status serializados antes de qualquer replace: falha de
    # serialização não toca nenhum dos dois arquivos anteriores.
    with LoteAtomico() as lote:
        lote.adicionar_csv(df, out_csv, index=False, encoding="utf-8")
        lote.adicionar_json(out_status, status.__dict__,
                            ensure_ascii=False, indent=2, sufixo="\n")
        lote.confirmar()

    return out_csv, out_status


def validar_status_agenda_releases_ou_erro(
    status_path: Path = AGENDA_RELEASES_STATUS_JSON,
    strict: bool = True,
) -> None:
    if not strict:
        return

    try:
        if not status_path.exists() or status_path.stat().st_size == 0:
            raise RuntimeError("Agenda: status JSON ausente")
        payload = json.loads(status_path.read_text(encoding="utf-8"))
    except Exception as e:
        raise RuntimeError(f"Agenda: não foi possível ler status ({e})")

    fontes = payload.get("fontes") or {}
    # Status legado pode dizer ok com fonte essencial ausente (agenda
    # parcial publicada antes da trava): ok não basta.
    ausentes = [f for f in ("IBGE", "BCB") if fontes.get(f"{f}_ausente")]
    if not bool(payload.get("ok")) or ausentes:
        raise RuntimeError(
            "Agenda: atualização insuficiente ou parcial sem evento "
            f"brasileiro essencial (ausentes={ausentes}, fontes={fontes})")
