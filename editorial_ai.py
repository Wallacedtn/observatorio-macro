from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from conteudo_curadoria import prepare_editorial_news


ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
NEWS_CSV = DATA_DIR / "noticias" / "noticias.csv"
EDITORIAL_DIR = DATA_DIR / "editorial"
DAILY_DIGEST_JSON = EDITORIAL_DIR / "resumo_diario.json"
WEEKLY_DIGEST_JSON = EDITORIAL_DIR / "carta_semanal.json"
EDITORIAL_STATUS_JSON = EDITORIAL_DIR / "status_editorial.json"

OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-5.6-terra"

ASSET_CLASSES = (
    "Pós-fixados",
    "Prefixados",
    "Tesouro IPCA+",
    "Crédito privado",
    "Bolsa brasileira",
    "Fundos imobiliários",
    "Dólar e exterior",
)

ACTION_WORDS_RE = re.compile(
    r"\b(compre|comprar|venda|vender|aplique|aplicar|invista|investir agora|"
    r"recomendo|recomendamos|garantia de retorno|retorno garantido)\b",
    flags=re.IGNORECASE,
)

MACRO_SIGNAL_RE = re.compile(
    r"\b(ipca|infla[cç][aã]o|selic|copom|juros|focus|pib|atividade|ind[uú]stria|"
    r"varejo|servi[cç]os|emprego|desemprego|cr[eé]dito|inadimpl|fiscal|d[ií]vida|"
    r"d[eé]ficit|super[aá]vit|c[aâ]mbio|d[oó]lar|ibovespa|bolsa|fed|fomc|bce|ecb|"
    r"china|petr[oó]leo|commodit|ouro|balan[cç]a comercial|tarifa)\b",
    flags=re.IGNORECASE,
)

EXCLUSION_RE = re.compile(
    r"\b(loteria|esporte|futebol|celebridade|entretenimento|crime|homic[ií]dio|"
    r"acidente|migrante|migra[cç][aã]o|refugiado|turismo|previs[aã]o do tempo)\b",
    flags=re.IGNORECASE,
)


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def _status(status: str, message: str, **extra: Any) -> dict[str, Any]:
    record = {
        "status": status,
        "message": message,
        "generated_at": _now_utc_iso(),
        **extra,
    }
    mode = str(extra.get("mode") or "general")
    modes: dict[str, Any] = {}
    try:
        previous = json.loads(EDITORIAL_STATUS_JSON.read_text(encoding="utf-8"))
        if isinstance(previous.get("modes"), dict):
            modes.update(previous["modes"])
    except (FileNotFoundError, json.JSONDecodeError, OSError, AttributeError):
        pass
    modes[mode] = record
    _atomic_write_json(
        EDITORIAL_STATUS_JSON,
        {
            "version": 1,
            "updated_at": record["generated_at"],
            "modes": modes,
        },
    )
    return record


def _clean_text(value: Any, max_chars: int) -> str:
    text = re.sub(r"\s+", " ", "" if value is None else str(value)).strip()
    return text[:max_chars].rstrip()


def prepare_ai_candidates(
    news: pd.DataFrame,
    *,
    today: pd.Timestamp,
    days: int,
    limit: int = 10,
) -> list[dict[str, str]]:
    """Reduz o feed a poucas evidências macro antes de qualquer chamada de IA."""
    editorial = prepare_editorial_news(news, today=today, days=days)
    if editorial.empty:
        return []

    if "conteudo" in news.columns:
        content_by_link = (
            news.assign(link=news["link"].fillna("").astype(str).str.strip())
            .drop_duplicates(subset=["link"], keep="first")
            .set_index("link")["conteudo"]
            .to_dict()
        )
    else:
        content_by_link = {}

    rows: list[dict[str, str]] = []
    source_counts: dict[str, int] = {}
    theme_counts: dict[str, int] = {}

    for _, row in editorial.sort_values(["score", "data"], ascending=[False, False]).iterrows():
        title = _clean_text(row.get("titulo"), 240)
        summary = _clean_text(row.get("resumo"), 700)
        combined = f"{title} {summary}"
        if not MACRO_SIGNAL_RE.search(combined):
            continue
        if EXCLUSION_RE.search(title) and not MACRO_SIGNAL_RE.search(title):
            continue

        source = _clean_text(row.get("fonte"), 100) or "Fonte não informada"
        theme = _clean_text(row.get("tema"), 100)
        if source_counts.get(source, 0) >= 3 or theme_counts.get(theme, 0) >= 4:
            continue

        link = _clean_text(row.get("link"), 700)
        date = pd.to_datetime(row.get("data"), errors="coerce")
        if pd.isna(date):
            continue
        content = _clean_text(content_by_link.get(link, ""), 2400)
        source_id = f"N{len(rows) + 1:02d}"
        rows.append(
            {
                "id": source_id,
                "date": pd.Timestamp(date).strftime("%Y-%m-%d"),
                "title": title,
                "summary": summary,
                "content": content,
                "source": source,
                "scope": _clean_text(row.get("escopo"), 40),
                "theme": theme,
                "url": link,
            }
        )
        source_counts[source] = source_counts.get(source, 0) + 1
        theme_counts[theme] = theme_counts.get(theme, 0) + 1
        if len(rows) >= limit:
            break

    return rows


def _response_schema() -> dict[str, Any]:
    source_ids = {"type": "array", "items": {"type": "string"}, "minItems": 1}
    return {
        "type": "json_schema",
        "name": "observatorio_macro_editorial",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "title": {"type": "string"},
                "executive_summary": {"type": "string"},
                "signals": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 5,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "title": {"type": "string"},
                            "summary": {"type": "string"},
                            "why_it_matters": {"type": "string"},
                            "impact_direction": {
                                "type": "string",
                                "enum": ["positivo", "negativo", "misto", "neutro"],
                            },
                            "horizon": {
                                "type": "string",
                                "enum": ["imediato", "próximos meses", "estrutural"],
                            },
                            "confidence": {
                                "type": "string",
                                "enum": ["alta", "média", "baixa"],
                            },
                            "source_ids": source_ids,
                        },
                        "required": [
                            "title", "summary", "why_it_matters", "impact_direction",
                            "horizon", "confidence", "source_ids",
                        ],
                    },
                },
                "allocation": {
                    "type": "array",
                    "minItems": 3,
                    "maxItems": 7,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "asset_class": {"type": "string", "enum": list(ASSET_CLASSES)},
                            "stance": {
                                "type": "string",
                                "enum": ["favorece", "neutro", "pede cautela"],
                            },
                            "rationale": {"type": "string"},
                            "horizon": {
                                "type": "string",
                                "enum": ["imediato", "próximos meses", "estrutural"],
                            },
                            "confidence": {
                                "type": "string",
                                "enum": ["alta", "média", "baixa"],
                            },
                            "source_ids": source_ids,
                        },
                        "required": [
                            "asset_class", "stance", "rationale", "horizon",
                            "confidence", "source_ids",
                        ],
                    },
                },
                "risks": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 4,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "title": {"type": "string"},
                            "description": {"type": "string"},
                            "source_ids": source_ids,
                        },
                        "required": ["title", "description", "source_ids"],
                    },
                },
            },
            "required": ["title", "executive_summary", "signals", "allocation", "risks"],
        },
    }


def _build_prompt(mode: str, candidates: list[dict[str, str]]) -> str:
    period = "últimas 24 horas" if mode == "daily" else "últimos sete dias"
    evidence = json.dumps(candidates, ensure_ascii=False, separators=(",", ":"))
    return f"""Papel: editor macroeconômico de um painel brasileiro para investidores.

Objetivo: produzir uma leitura {mode} sobre {period}, em português do Brasil, usando exclusivamente as evidências fornecidas.

Critérios de sucesso:
- priorize mudanças capazes de alterar inflação, juros, atividade, fiscal, crédito, câmbio ou preços de ativos;
- separe fato da inferência; use confiança baixa quando a transmissão para investimentos for incerta;
- cite em source_ids todas as evidências que sustentam cada item;
- trate impactos por classe de ativo como leitura de cenário, nunca como recomendação individual;
- não invente números, datas, instituições, causas ou relações que não estejam nas evidências;
- não use verbos de ordem como comprar, vender, aplicar ou investir agora;
- omita assuntos sem ligação macro clara; diversidade é preferível a repetição.

Saída: preencha exatamente o schema solicitado. O executive_summary deve ser curto e sem números.

Evidências:
{evidence}
"""


def _extract_output_text(response: dict[str, Any]) -> str:
    direct = response.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    for item in response.get("output", []) or []:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        for content in item.get("content", []) or []:
            if isinstance(content, dict) and content.get("type") == "output_text":
                text = content.get("text")
                if isinstance(text, str) and text.strip():
                    return text.strip()
    raise ValueError("A resposta da API não contém output_text.")


def _call_openai(
    *,
    api_key: str,
    model: str,
    mode: str,
    candidates: list[dict[str, str]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = {
        "model": model,
        "store": False,
        "reasoning": {"effort": "low"},
        "input": [
            {
                "role": "user",
                "content": [{"type": "input_text", "text": _build_prompt(mode, candidates)}],
            }
        ],
        "text": {"verbosity": "low", "format": _response_schema()},
        "max_output_tokens": 4500,
    }
    response = requests.post(
        OPENAI_RESPONSES_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=120,
    )
    response.raise_for_status()
    raw = response.json()
    parsed = json.loads(_extract_output_text(raw))
    return parsed, raw.get("usage") or {}


def _referenced_text(source_ids: list[str], sources: dict[str, dict[str, str]]) -> str:
    parts: list[str] = []
    for source_id in source_ids:
        source = sources.get(source_id) or {}
        parts.extend(
            [
                str(source.get("title") or ""),
                str(source.get("summary") or ""),
                str(source.get("content") or ""),
            ]
        )
    return " ".join(parts)


def _numeric_claims(text: str) -> list[str]:
    pattern = r"(?:R\$|US\$)\s?[\d.,]+(?:\s?(?:bi|mi|tri))?|\b\d+(?:[.,]\d+)?\s?%"
    return re.findall(pattern, text or "", flags=re.IGNORECASE)


def validate_digest(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    sources_list = payload.get("sources") or []
    sources = {str(item.get("id")): item for item in sources_list if isinstance(item, dict)}
    valid_source_ids = set(sources)

    if payload.get("status") not in {None, "approved"}:
        errors.append("status editorial não aprovado")
    if not _clean_text(payload.get("title"), 500):
        errors.append("título ausente")
    executive = _clean_text(payload.get("executive_summary"), 1200)
    if not executive:
        errors.append("resumo executivo ausente")
    if _numeric_claims(executive):
        errors.append("resumo executivo contém números sem vínculo explícito de evidência")

    sections = [
        ("signals", payload.get("signals") or [], (2, 5)),
        ("allocation", payload.get("allocation") or [], (3, 7)),
        ("risks", payload.get("risks") or [], (1, 4)),
    ]
    for section_name, items, bounds in sections:
        if not isinstance(items, list) or not (bounds[0] <= len(items) <= bounds[1]):
            errors.append(f"quantidade inválida em {section_name}")
            continue
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                errors.append(f"item inválido em {section_name}[{index}]")
                continue
            source_ids = item.get("source_ids") or []
            if not source_ids or any(str(source_id) not in valid_source_ids for source_id in source_ids):
                errors.append(f"evidência inválida em {section_name}[{index}]")
                continue
            text = " ".join(str(value) for key, value in item.items() if key != "source_ids")
            if ACTION_WORDS_RE.search(text):
                errors.append(f"linguagem de recomendação em {section_name}[{index}]")
            evidence = _referenced_text([str(v) for v in source_ids], sources).lower()
            for claim in _numeric_claims(text):
                if claim.lower().replace(" ", "") not in evidence.replace(" ", ""):
                    errors.append(f"número sem evidência em {section_name}[{index}]: {claim}")

    asset_classes = [str(item.get("asset_class")) for item in payload.get("allocation") or []]
    if len(asset_classes) != len(set(asset_classes)):
        errors.append("classes de ativos repetidas")
    if any(asset not in ASSET_CLASSES for asset in asset_classes):
        errors.append("classe de ativo fora da taxonomia")
    return errors


def load_digest(path: Path = DAILY_DIGEST_JSON) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if validate_digest(payload):
        return None
    return payload


def generate_digest(
    *,
    mode: str = "daily",
    news_csv: Path = NEWS_CSV,
    output_path: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    if mode not in {"daily", "weekly"}:
        raise ValueError("mode deve ser daily ou weekly")
    output_path = output_path or (DAILY_DIGEST_JSON if mode == "daily" else WEEKLY_DIGEST_JSON)
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return _status("skipped", "OPENAI_API_KEY não configurada; último editorial aprovado foi preservado.", mode=mode)

    local_now = pd.Timestamp.now(tz="America/Sao_Paulo")
    today = local_now.tz_localize(None).normalize()
    if mode == "weekly" and (today.dayofweek != 4 or local_now.hour < 18) and not force:
        return _status(
            "skipped",
            "Carta semanal é gerada às sextas-feiras após as 18h.",
            mode=mode,
        )

    news = pd.read_csv(news_csv)
    candidates = prepare_ai_candidates(
        news,
        today=today,
        days=8 if mode == "weekly" else 3,
        limit=12 if mode == "weekly" else 9,
    )
    if len(candidates) < 3:
        return _status(
            "skipped",
            "Menos de três evidências macro recentes; último editorial aprovado foi preservado.",
            mode=mode,
            candidates=len(candidates),
        )

    model = os.getenv("OPENAI_EDITORIAL_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    try:
        generated, usage = _call_openai(
            api_key=api_key,
            model=model,
            mode=mode,
            candidates=candidates,
        )
        payload = {
            "version": 1,
            "status": "approved",
            "mode": mode,
            "generated_at": _now_utc_iso(),
            "model": model,
            **generated,
            "sources": candidates,
            "usage": usage,
            "disclaimer": "Conteúdo informativo, gerado automaticamente a partir das fontes indicadas; não constitui recomendação de investimento.",
        }
        errors = validate_digest(payload)
        if errors:
            return _status(
                "rejected",
                "A nova versão foi rejeitada pelos validadores; último editorial aprovado foi preservado.",
                mode=mode,
                validation_errors=errors,
            )
        _atomic_write_json(output_path, payload)
        return _status(
            "approved",
            f"Editorial {mode} aprovado e salvo.",
            mode=mode,
            output=str(output_path.relative_to(ROOT_DIR)),
            model=model,
            candidates=len(candidates),
            usage=usage,
        )
    except Exception as exc:
        return _status(
            "error",
            "Falha ao gerar o editorial; último conteúdo aprovado foi preservado.",
            mode=mode,
            error_type=type(exc).__name__,
        )


def verify_saved_editorials() -> dict[str, Any]:
    checked: list[dict[str, Any]] = []
    errors: list[str] = []
    for path in (DAILY_DIGEST_JSON, WEEKLY_DIGEST_JSON):
        if not path.exists():
            checked.append({"file": str(path.relative_to(ROOT_DIR)), "status": "absent"})
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            validation_errors = validate_digest(payload)
        except Exception as exc:
            validation_errors = [f"JSON inválido: {type(exc).__name__}"]
        checked.append(
            {
                "file": str(path.relative_to(ROOT_DIR)),
                "status": "ok" if not validation_errors else "error",
                "errors": validation_errors,
            }
        )
        errors.extend(f"{path.name}: {error}" for error in validation_errors)
    return {"status": "ok" if not errors else "error", "files": checked, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser(description="Gera e valida o conteúdo editorial automático.")
    parser.add_argument("--mode", choices=["daily", "weekly", "both"], default="both")
    parser.add_argument("--force-weekly", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()

    if args.verify:
        result = verify_saved_editorials()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "ok" else 1

    results = []
    if args.mode in {"daily", "both"}:
        results.append(generate_digest(mode="daily"))
    if args.mode in {"weekly", "both"}:
        results.append(generate_digest(mode="weekly", force=args.force_weekly))
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
