"""Casca terminal: só número real de fonte aprovada; ausência é declarada."""
import pandas as pd
import pytest

import terminal_shell as term


def write_csv(root, relative, rows):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


@pytest.fixture()
def root(tmp_path):
    write_csv(tmp_path, "data/curto_prazo/selic_meta_aa.csv",
              {"data": ["2026-12-19", "2026-12-20"], "valor": [13.75, 13.75]})
    write_csv(tmp_path, "data/curto_prazo/ptax_venda.csv",
              {"data": ["2026-12-17", "2026-12-18"], "valor": [5.7250, 5.6801]})
    return tmp_path


def test_ticker_only_approved_sources(root):
    items = term.ticker_items(root, {"Selic"})
    assert [item["label"] for item in items] == ["SELIC"]
    assert items[0]["value"] == "13,75%"


def test_ticker_missing_file_is_omitted_not_invented(root):
    items = term.ticker_items(root, {"Selic", "Ibovespa", "Diferencial de juros BR–EUA"})
    assert [item["label"] for item in items] == ["SELIC"]


def test_ticker_arrow_is_direction_color_is_judgment(root):
    # PTAX caiu (seta para baixo) e isso é "bom" no tom (verde/up).
    items = term.ticker_items(root, {"PTAX"})
    assert items[0]["delta"].startswith("▼")
    assert items[0]["tone"] == "up"


def test_approved_sources_requires_ok_state():
    report = {"items": [{"name": "Selic", "state": "ok"},
                        {"name": "Focus", "state": "atencao"},
                        {"name": "Curvas ANBIMA", "state": "erro"}]}
    assert term.approved_sources(report) == {"Selic"}
    assert term.approved_sources(None) == set()


def test_sparkline_needs_two_real_points():
    assert term.sparkline_svg([]) == ""
    assert term.sparkline_svg([1.0]) == ""
    assert term.sparkline_svg([1.0, float("nan")]) == ""
    assert "<polyline" in term.sparkline_svg([1.0, 1.0, 2.0])


def test_fmt_br_absence_is_dash_never_zero():
    assert term.fmt_br(None) == "—"
    assert term.fmt_br(float("nan")) == "—"
    assert term.fmt_br(1234.5, 1) == "1.234,5"
    assert term.fmt_br(-0.19, 2, " p.p.", signed=True) == "-0,19 p.p."


def test_curve_without_previous_month_declares_no_comparison(tmp_path):
    write_csv(tmp_path, "data/curvas_tesouro/curvas_anbima/curvas_anbima_full.csv", {
        "data_curva": ["2026-12-18"] * 4,
        "PRAZO_DU": [252, 504, 1260, 2394],
        "TAXA_PREF": [13.45, 13.51, 13.97, 14.15],
        "TAXA_IPCA": [5.53, 6.94, 7.41, 7.35],
    })
    curve = term.curve_data(tmp_path)
    assert curve["previous_date"] is None
    assert all(v["delta_bp"] is None for v in curve["vertices"])
    assert curve["vertices"][-1]["rate"] == pytest.approx(14.15)


def test_focus_uses_last_row_of_day_and_labels_revision(tmp_path):
    write_csv(tmp_path, "data/expectativas/focus_expectativas_anuais.csv", {
        "Indicador": ["IPCA"] * 4,
        "IndicadorDetalhe": [None] * 4,
        "Data": ["2026-11-13", "2026-12-11", "2026-12-11", "2026-12-11"],
        "DataReferencia": ["2026", "2026", "2026", "2027"],
        "Mediana": [5.10, 5.20, 5.2342, 5.4039],
    })
    focus = term.focus_rows(tmp_path)
    row = focus["rows"][0]
    assert row["current"] == pytest.approx(5.2342)
    assert row["next"] == pytest.approx(5.4039)
    assert row["revision"] == pytest.approx(0.1342)


def test_spread_absent_file_is_empty(tmp_path):
    assert term.spread_series(tmp_path).empty


def test_ipca_12m_requires_twelve_consecutive_months(tmp_path):
    dates = pd.date_range("2026-01-01", periods=11, freq="MS")
    write_csv(tmp_path, "data/precos/ipca_mensal_ibge.csv",
              {"data": dates.strftime("%Y-%m-%d"), "valor": [0.3] * 11})
    assert term.ipca_12m_series(tmp_path).empty
