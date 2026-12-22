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


def test_focus_usa_base_do_boletim_e_rotula_revisao(tmp_path):
    # Mesmo dia, duas medianas: baseCalculo=0 (30 dias, boletim de
    # 14/12/2026: IPCA 2026 5,20 / 2027 5,32) e baseCalculo=1
    # (5 dias úteis: 5,2342 / 5,4039). Vale a base 0, não a última
    # linha do arquivo (auditoria 21/12/2026).
    write_csv(tmp_path, "data/expectativas/focus_expectativas_anuais.csv", {
        "Indicador": ["IPCA"] * 6,
        "IndicadorDetalhe": [None] * 6,
        "Data": ["2026-11-13", "2026-11-13", "2026-12-11", "2026-12-11",
                 "2026-12-11", "2026-12-11"],
        "DataReferencia": ["2026", "2026", "2026", "2026", "2027", "2027"],
        "Mediana": [5.10, 5.15, 5.20, 5.2342, 5.3188, 5.4039],
        "baseCalculo": [0, 1, 0, 1, 0, 1],
    })
    focus = term.focus_rows(tmp_path)
    row = focus["rows"][0]
    assert row["current"] == pytest.approx(5.20)
    assert row["next"] == pytest.approx(5.3188)
    assert row["revision"] == pytest.approx(0.10)


def test_spread_absent_file_is_empty(tmp_path):
    assert term.spread_series(tmp_path).empty


def test_ipca_12m_requires_twelve_consecutive_months(tmp_path):
    dates = pd.date_range("2026-01-01", periods=11, freq="MS")
    write_csv(tmp_path, "data/precos/ipca_mensal_ibge.csv",
              {"data": dates.strftime("%Y-%m-%d"), "valor": [0.3] * 11})
    assert term.ipca_12m_series(tmp_path).empty


def _curva_csv(root, datas_taxas):
    rows = {"data_curva": [], "PRAZO_DU": [], "TAXA_PREF": [], "TAXA_IPCA": []}
    for data, taxa10 in datas_taxas:
        for du, taxa in ((252, taxa10 - 0.7), (1260, taxa10 - 0.2),
                         (2394, taxa10)):
            rows["data_curva"].append(data)
            rows["PRAZO_DU"].append(du)
            rows["TAXA_PREF"].append(taxa)
            rows["TAXA_IPCA"].append(taxa - 7.0)
    write_csv(root, "data/curvas_tesouro/curvas_anbima/curvas_anbima_full.csv",
              rows)


def test_ticker_buraco_curva_e_diferencial_sem_variacao(tmp_path):
    """Wallace 21/12: curva 08/09 -> 18/12 não é pregão anterior.

    O ticker mostrava "▼ 2,08 bp"/"▼ 19,38 bp" contra setembro,
    contradizendo o tile ("sem pregão anterior na base"). Diário com
    buraco > 10 dias: só nível + referência, sem variação.
    """
    _curva_csv(tmp_path, [("2026-09-08", 14.1808), ("2026-12-18", 14.16)])
    write_csv(tmp_path, "data/curto_prazo/risco_brasil_spread_10y.csv", {
        "data": ["2026-09-08", "2026-12-18"],
        "br_10y": [14.18, 14.16], "us10y": [4.81, 4.98],
        "spread_pb": [937.38, 918.0]})
    items = {i["label"]: i for i in term.ticker_items(
        tmp_path, {"Curvas ANBIMA", "Diferencial de juros BR–EUA"})}
    assert items["ANBIMA 10a"]["value"] == "14,16%"
    assert items["ANBIMA 10a"]["delta"] == ""
    assert items["ANBIMA 10a"]["referencia"] == "18/12/2026"
    assert items["ANBIMA 10a"]["anterior"] == "08/09/2026"
    assert items["DIF. BR–EUA"]["value"] == "9,18 p.p."  # p.p. na origem, não bp
    assert items["DIF. BR–EUA"]["delta"] == ""
    assert items["DIF. BR–EUA"]["anterior"] == "08/09/2026"
    # Origem: anbima_10y e delta do dia da curva também suprimem,
    # mas a data anterior segue declarada (defesa do front).
    assert term.anbima_10y(tmp_path)[1] is None
    curve = term.curve_data(tmp_path)
    assert str(curve["previous_day_date"].date()) == "2026-09-08"
    assert all(v["delta_day_bp"] is None for v in curve["vertices"])


def test_ticker_pregao_anterior_normal_mantem_variacao(tmp_path):
    _curva_csv(tmp_path, [("2026-12-17", 14.1808), ("2026-12-18", 14.16)])
    write_csv(tmp_path, "data/curto_prazo/risco_brasil_spread_10y.csv", {
        "data": ["2026-12-17", "2026-12-18"],
        "br_10y": [14.18, 14.16], "us10y": [4.81, 4.98],
        "spread_pb": [937.38, 918.0]})
    items = {i["label"]: i for i in term.ticker_items(
        tmp_path, {"Curvas ANBIMA", "Diferencial de juros BR–EUA"})}
    assert items["ANBIMA 10a"]["delta"] == "▼ 0,02 p.p."
    assert items["DIF. BR–EUA"]["delta"] == "▼ 0,19 p.p."


def test_ticker_diario_buraco_ptax_e_mundo(tmp_path):
    write_csv(tmp_path, "data/curto_prazo/ptax_venda.csv",
              {"data": ["2026-09-08", "2026-12-18"],
               "valor": [5.80, 5.6753]})
    items = term.ticker_items(tmp_path, {"PTAX"})
    assert items[0]["delta"] == "" and items[0]["anterior"] == "08/09/2026"
    # Variação pré-calculada do mundo contra observação velha: fora.
    frame = pd.DataFrame({
        "data": pd.to_datetime(["2026-09-08", "2026-12-18"]),
        "ust_10y": [4.80, 5.01], "ust_10y_var_pp": [0.01, 0.21],
        "ust_10y_data_ref": ["2026-09-08", "2026-12-18"]})
    assert term._world_last(frame, "ust_10y")[1] is None
    frame.loc[0, "data"] = pd.Timestamp("2026-12-17")
    frame.loc[0, "ust_10y_data_ref"] = "2026-12-17"
    assert term._world_last(frame, "ust_10y")[1] == pytest.approx(0.21)


def test_delta_diario_limite_dez_dias():
    ref = pd.Timestamp("2026-12-18")
    assert term.delta_diario(1.0, ref, pd.Timestamp("2026-12-08")) == 1.0
    assert term.delta_diario(1.0, ref, pd.Timestamp("2026-12-07")) is None
    assert term.delta_diario(None, ref, pd.Timestamp("2026-09-08")) is None
