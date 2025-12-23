# agenda_releases.py
# -*- coding: utf-8 -*-

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
import re
from pathlib import Path
from typing import Optional

import pandas as pd
import requests
from icalendar import Calendar

from config import (
    ALLOW_NETWORK,
    AGENDA_RELEASES_CSV,
    AGENDA_RELEASES_STATUS_JSON,
)


BLS_ICS_URL = "https://www.bls.gov/schedule/news_release/bls.ics"
IBGE_CALENDAR_URL = "https://www.ibge.gov.br/calendario-de-divulgacoes-novoportal.html"
ECB_MGCGC_URL = "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html"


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
        df = pd.read_csv(path)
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
    resp = requests.get(url, timeout=timeout, headers={"User-Agent": "tesouro-macro-dashboard/1.0"})
    resp.raise_for_status()
    return resp.text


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
        for k, (tp, imp) in keep.items():
            if k.lower() in summary.lower():
                tipo, importancia = tp, imp
                break
        if tipo is None:
            continue

        data_iso, hora = _dt_to_fields(dt)
        if not data_iso:
            continue

        rows.append(
            {
                "data": data_iso,
                "hora_local": hora or "",
                "timezone": "US/Eastern",
                "regiao": "US",
                "pais": "EUA",
                "evento": summary,
                "referencia": "",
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
        r"(?P<data>\d{2}/\d{2}/\d{4})\s*.*?href=\"(?P<url>https?://[^\"]+)\"[^>]*>(?P<titulo>[^<]{3,200})</a>",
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
        url = (m.group("url") or "").strip()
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
    fontes["CN"] = 0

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
            "China ainda não está coberta por fonte pública estável sem chave/API."
            if fontes.get("CN") == 0
            else ""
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
