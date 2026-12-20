from copy import deepcopy
import json

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from data_freshness import audit_freshness, filter_overview, freshness_state, parse_reference_date
from data_trust_lens import build_data_trust_report, build_compact_quality_summary


@pytest.mark.parametrize("stamp,valid", [
    ("2026-09-04T12:00:00-03:00", True),
    ("2026-09-04T11:59:59-03:00", False),
    ("2026-09-09T15:00:00Z", True),
    ("2026-09-10", False),
    (None, False), ("invalid", False), ("NaT", False),
])
def test_audit_expiration_and_timezones(stamp, valid):
    assert audit_freshness(stamp, now="2026-09-09T12:00:00-03:00")[0] is valid


@pytest.mark.parametrize("value,expected", [
    ("09/09/2026", "2026-09-09"),
    ("2026-09-01", "2026-09-01"),
    ("06/2026", "2026-06-01"),
    ("2026-09-09T01:00:00Z", "2026-09-08"),
])
def test_reference_parsing_preserves_day_month_and_timezone(value, expected):
    assert parse_reference_date(value) == pd.Timestamp(expected)


def test_freshness_does_not_accept_future_or_missing_dates():
    assert freshness_state("2026-09-20", "mensal", now="2026-09-09")[0] == "indisponivel"
    assert freshness_state(None, "mensal", now="2026-09-09")[0] == "indisponivel"
    assert freshness_state("2026-05-01", "mensal", now="2026-09-09")[0] == "defasado"
    assert freshness_state("2026-06-01", "mensal", now="2026-09-09")[0] == "atencao"


def _report(generated="2026-08-01", state="ok"):
    return {"gerado_em": generated, "fontes": [
        {"nome": "Selic", "estado": state, "referencia": "2026-09-08"},
        {"nome": "IBC-Br", "estado": "ok", "referencia": "2026-05-01"},
    ]}


def test_expired_audit_revokes_old_approval_without_rewriting_history():
    payload = _report()
    before = deepcopy(payload)
    report = build_data_trust_report(payload, now="2026-09-09")
    assert not report["audit_current"]
    assert report["ok_count"] == 0
    assert report["coverage"] == 0
    assert "suspensas" in report["title"]
    assert "suspensas" in build_compact_quality_summary(payload, now="2026-09-09")["label"]
    assert payload == before


def test_renewed_audit_still_checks_series_dates_and_preserves_errors():
    report = build_data_trust_report(_report("2026-09-09"), now="2026-09-09")
    assert report["audit_current"]
    assert report["ok_count"] == 1
    assert report["attention_items"][0]["name"] == "IBC-Br"
    report = build_data_trust_report(_report(state="erro"), now="2026-09-09")
    assert report["error_count"] == 1


def test_overview_filters_each_source_and_market_reference_independently():
    data = {"selic": {"data": "2026-08-01", "valor": 14.25},
            "ibc": {"referencia": "05/2026", "mm_pct": 0.07},
            "ipca": {"referencia": "07/2026", "acum_12m": 4.6},
            "credito": {"juros_total": {"data": "2026-07-01", "valor": 33.4},
                        "inadimplencia_total": {"data": "2026-01-01", "valor": 4.7}},
            "world": {"vix_nivel": 17, "vix_data_ref": "2026-07-31",
                      "ust_10y": 4.2, "ust_10y_data_ref": "2026-09-08"}}
    before = deepcopy(data)
    filtered = filter_overview(data, now="2026-09-09")
    assert filtered["selic"] == filtered["ibc"] == {}
    assert filtered["ipca"]["acum_12m"] == 4.6
    assert list(filtered["credito"]) == ["juros_total"]
    assert "vix_nivel" not in filtered["world"]
    assert filtered["world"]["ust_10y"] == 4.2
    assert data == before


@pytest.mark.parametrize("page", ["Hoje", "Brasil", "Investimentos", "Radar", "Conteúdo", "Dados & Fontes"])
def test_ui_never_reads_economic_values_under_expired_audit(tmp_path, monkeypatch, page):
    import indicadores_macro_br as app
    path = tmp_path / "audit.json"
    path.write_text(json.dumps(_report()), encoding="utf8")
    monkeypatch.setattr(app, "DATA_STATUS_JSON", path)
    def forbidden():
        raise AssertionError("Uma auditoria vencida não pode alimentar o cenário")
    monkeypatch.setattr(app, "_overview_data", forbidden)
    at = AppTest.from_string("import indicadores_macro_br as app\napp.main()", default_timeout=15)
    at.session_state["primary_navigation"] = page
    at.run()
    assert not at.exception
    text = " ".join(str(item.value) for item in at.markdown)
    assert "Leituras suspensas" in text
    assert "Carrego continua forte" not in text
    assert "21 de 21 bases" not in text


def test_ui_resumes_after_report_is_replaced(tmp_path, monkeypatch):
    import indicadores_macro_br as app
    path = tmp_path / "audit.json"
    path.write_text(json.dumps(_report()), encoding="utf8")
    monkeypatch.setattr(app, "DATA_STATUS_JSON", path)
    monkeypatch.setattr(app, "_segmented_navigation", lambda label, options, **kwargs: options[0])
    calls = []
    monkeypatch.setattr(app, "render_visao_geral", lambda **kwargs: calls.append(True))
    at = AppTest.from_string("import indicadores_macro_br as app\napp.main()", default_timeout=15).run()
    assert not calls
    payload = _report(pd.Timestamp.now(tz="America/Sao_Paulo").isoformat())
    path.write_text(json.dumps(payload), encoding="utf8")
    at.run()
    assert not at.exception
    assert calls == [True]


def test_overview_rechecks_audit_even_when_raw_data_is_cached(monkeypatch):
    import indicadores_macro_br as app
    current = {"audit_current": True, "error_count": 0, "items": [{"name": "Selic", "state": "ok"}]}
    monkeypatch.setattr(app, "_current_trust_report", lambda: current)
    monkeypatch.setattr(app, "_raw_overview_data", lambda: {"selic": {"data": pd.Timestamp.now(tz="America/Sao_Paulo"), "valor": 14.25}})
    assert app._overview_data()["selic"]["valor"] == 14.25
    current["audit_current"] = False
    assert app._overview_data() == {}
    current["audit_current"] = True
    current["items"][0]["state"] = "atencao"
    assert app._overview_data()["selic"] == {}
