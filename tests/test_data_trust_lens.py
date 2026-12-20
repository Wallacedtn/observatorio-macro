from __future__ import annotations

from data_trust_lens import build_compact_quality_summary, build_data_trust_report


def _payload() -> dict:
    return {
        "gerado_em": "2026-07-31T21:21:00-03:00",
        "resumo": {"ok": 99, "atencao": 0, "erro": 0},
        "fontes": [
            {
                "nome": "Selic",
                "estado": "ok",
                "mensagem": "dentro da janela esperada",
                "referencia": "2026-07-31",
            },
            {
                "nome": "Diferencial de juros BR–EUA",
                "estado": "atencao",
                "mensagem": "fonte indisponível; indicador ocultado",
                "referencia": "2026-07-13",
            },
            {
                "nome": "Agenda macro",
                "estado": "ok",
                "mensagem": "cobertura futura confirmada",
                "auditada_em": "2026-07-31",
            },
        ],
    }


def test_report_uses_audited_sources_as_the_source_of_truth() -> None:
    report = build_data_trust_report(_payload(), now="2026-08-01")

    assert report["total"] == 3
    assert report["ok_count"] == 2
    assert report["attention_count"] == 1
    assert report["error_count"] == 0
    assert report["coverage"] == 67
    assert report["tone"] == "warning"
    assert report["generated"] == "31/07/2026 às 21:21"


def test_attention_source_explains_impact_and_recovery() -> None:
    report = build_data_trust_report(_payload(), now="2026-08-01")
    item = report["attention_items"][0]

    assert item["name"] == "Diferencial de juros BR–EUA"
    assert item["institution"] == "ANBIMA / Yahoo Finance (^TNX)"
    assert item["cadence"] == "Diária, em dias úteis"
    assert item["used_in"] == "Hoje"  # diferencial vive na home (unificação)
    assert "automaticamente" in item["action"]


def test_groups_catalog_sources_by_use_case() -> None:
    report = build_data_trust_report(_payload(), now="2026-08-01")
    groups = {group["name"]: [item["name"] for item in group["items"]] for group in report["groups"]}

    assert groups["Mercados e juros"] == ["Selic", "Diferencial de juros BR–EUA"]
    assert groups["Conteúdo e calendário"] == ["Agenda macro"]


def test_unknown_source_receives_safe_metadata() -> None:
    report = build_data_trust_report(
        {"fontes": [{"nome": "Nova base", "estado": "ok", "referencia": None}]}
    )
    item = report["items"][0]

    assert item["institution"] == "Fonte registrada pelo Observatório"
    assert item["reference"] == "não informada"
    assert report["groups"][-1]["name"] == "Outras fontes"


def test_empty_report_is_explicit_and_non_blocking() -> None:
    report = build_data_trust_report(None)

    assert report["total"] == 0
    assert report["coverage"] == 0
    assert report["attention_items"] == []
    assert report["tone"] == "neutral"

def test_compact_summary_uses_the_consolidated_audit_counts() -> None:
    payload = _payload()
    for source in payload["fontes"]:
        source["estado"] = "ok"
        source["referencia"] = "2026-07-31"

    summary = build_compact_quality_summary(payload, now="2026-08-01")

    assert summary["tone"] == "ok"
    assert summary["label"] == "Todas as bases auditadas estão aptas"
    assert summary["detail"] == "3 de 3 bases aptas"


def test_compact_summary_reports_suspended_sources_without_recounting_indicators() -> None:
    summary = build_compact_quality_summary(_payload(), now="2026-08-01")

    assert summary["tone"] == "attention"
    assert summary["detail"] == "2 aptas · 1 suspensa"
