# agenda_releases.py
# -*- coding: utf-8 -*-

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from io import StringIO
import json
import re
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin

import pandas as pd
import requests
from bs4 import BeautifulSoup
from icalendar import Calendar

from config import (
    ALLOW_NETWORK,
    AGENDA_RELEASES_CSV,
    AGENDA_RELEASES_STATUS_JSON,
)


BLS_ICS_URL = "https://www.bls.gov/schedule/news_release/bls.ics"
IBGE_CALENDAR_URL = "https://www.ibge.gov.br/calendario-de-divulgacoes-novoportal.html"
ECB_MGCGC_URL = "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html"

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

    resp = requests.get(url, timeout=timeout, headers=headers)
    resp.raise_for_status()

    # Alguns sites retornam HTML em UTF-8 mas com headers inconsistentes.
    # Força UTF-8 para o NBS para evitar mojibake (ex.: "CommuniquÃ©").
    try:
        if "stats.gov.cn" in str(url):
            resp.encoding = "utf-8"
    except Exception:
        pass
    return resp.text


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
        if idx_qry is not None:
            _emit(_day_from_cell(cells[idx_qry]), "China Customs: trade statistics (online query update)", "baixa")
        if idx_ybk is not None:
            _emit(_day_from_cell(cells[idx_ybk]), "China Customs: trade statistics (yearbook)", "baixa")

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

        data_iso, hora = _dt_to_fields(dt)
        if not data_iso:
            continue

        evento_pt = labels_pt.get(match_key or "", summary)
        rows.append(
            {
                "data": data_iso,
                "hora_local": hora or "",
                "timezone": "US/Eastern",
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
                "hora_local": "",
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

    # 2) Brasil — IBGE (página oficial "calendário de divulgações")
    try:
        ibge_html = _fetch_text(IBGE_CALENDAR_URL)
        df_ibge = _parse_ibge_calendar(ibge_html)
        frames.append(df_ibge)
        fontes["IBGE_html"] = int(len(df_ibge))
    except Exception:
        fontes["IBGE_html"] = 0

    # 3) Europa — ECB (calendário oficial; parse HTML)
    try:
        ecb_html = _fetch_text(ECB_MGCGC_URL)
        df_ecb = _parse_ecb_mgcgc(ecb_html)
        frames.append(df_ecb)
        fontes["ECB_html"] = int(len(df_ecb))
    except Exception:
        fontes["ECB_html"] = 0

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

    df = pd.concat([f for f in frames if f is not None and not f.empty], ignore_index=True) if frames else pd.DataFrame()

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

    df.to_csv(out_csv, index=False, encoding="utf-8")

    # Status simples (para auditoria / health-check)
    now = datetime.now()
    try:
        df_tmp = df.copy()
        df_tmp["data"] = pd.to_datetime(df_tmp.get("data"), errors="coerce")
        prox_60d = df_tmp[(df_tmp["data"].notna()) & (df_tmp["data"] <= (now + timedelta(days=60))) & (df_tmp["data"] >= (now - timedelta(days=1)))]
        eventos_prox_60d = int(len(prox_60d))
    except Exception:
        eventos_prox_60d = 0

    ok = bool((not df.empty) and (eventos_prox_60d >= 5))
    status = AgendaStatus(
        ok=ok,
        gerado_em=now.isoformat(timespec="seconds"),
        eventos_total=int(len(df)) if df is not None and not df.empty else 0,
        eventos_proximos_60d=eventos_prox_60d,
        fontes=fontes,
        observacao=(
            "China: calendário via NBS (macro) + GACC (trade). Datas podem ser ajustadas pelos órgãos."
            if fontes.get("CN")
            else "China ainda não está coberta (falha ao obter NBS/GACC)."
        ),
    )

    out_status.parent.mkdir(parents=True, exist_ok=True)
    out_status.write_text(json.dumps(status.__dict__, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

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

    if not bool(payload.get("ok")):
        fontes = payload.get("fontes") or {}
        raise RuntimeError(f"Agenda: atualização insuficiente (fontes={fontes})")
