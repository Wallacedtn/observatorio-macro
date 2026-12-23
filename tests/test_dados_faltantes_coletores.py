"""Coletores dos dados faltantes (minério/DXY/IFIX/DI) — sem rede."""
from pathlib import Path

import pandas as pd
import pytest

import abertura_assessor as abertura
import dados_faltantes_coletores as dfc


def _payload_b3():
    return {
        "BizSts": {"cd": "OK"},
        "Msg": {"dtTm": "2026-12-23 10:18:26"},
        "Scty": [
            {"symb": "DI1F28",
             "SctyQtn": {"curPrc": 13.56, "prvsDayAdjstmntPric": 13.528},
             "asset": {"AsstSummry": {"mtrtyCode": "2028-01-03",
                                      "traddCtrctsQty": 87133,
                                      "opnCtrcts": 5203663}}},
            {"symb": "DI1F40",  # sem negócio: taxa não pode virar o ajuste
             "SctyQtn": {"curPrc": None, "prvsDayAdjstmntPric": 13.65},
             "asset": {"AsstSummry": {"mtrtyCode": "2040-01-02",
                                      "traddCtrctsQty": None,
                                      "opnCtrcts": 48747}}},
            {"symb": "DI1J27",  # não é janeiro: fora
             "SctyQtn": {"curPrc": 13.675, "prvsDayAdjstmntPric": 13.675},
             "asset": {"AsstSummry": {"mtrtyCode": "2027-04-01"}}},
        ],
    }


def test_snapshot_b3_data_da_fonte_e_sem_negocio_sem_taxa():
    df = dfc._parse_snapshot_b3(_payload_b3())
    assert list(df["ticker"]) == ["DI1F28", "DI1F40"]
    jan28 = df[df["ticker"] == "DI1F28"].iloc[0]
    assert jan28["data"] == "2026-12-23"
    assert jan28["taxa_pct_aa"] == 13.56
    assert jan28["var_dia_bp"] == pytest.approx(3.2)
    jan40 = df[df["ticker"] == "DI1F40"].iloc[0]
    assert pd.isna(jan40["taxa_pct_aa"]) and pd.isna(jan40["var_dia_bp"])
    assert jan40["ajuste_anterior_pct_aa"] == 13.65


def test_snapshot_b3_bizsts_nok_confessa():
    payload = _payload_b3()
    payload["BizSts"] = {"cd": "NOK", "desc": "Index not available."}
    with pytest.raises(RuntimeError, match="BizSts"):
        dfc._parse_snapshot_b3(payload)


def test_fechamentos_yahoo_ignora_meta_congelado_e_faixa():
    # Meta do TIO=F medido em 23/12/2026: regularMarketPrice de 2021.
    result = {
        "meta": {"exchangeTimezoneName": "America/New_York",
                 "regularMarketPrice": 161.91,
                 "regularMarketTime": 1628647552},
        "timestamp": [1797840000, 1797926400, 1798012800],
        "indicators": {"quote": [{"close": [89.51, 89.16, 9999.0]}]},
    }
    df = dfc._fechamentos_yahoo(result, "minerio")
    assert list(df["valor"]) == [89.51, 89.16]  # 9999 fora da faixa


def test_mesclar_serie_preserva_historico_anterior(tmp_path: Path):
    destino = tmp_path / "serie.csv"
    pd.DataFrame({"data": ["2024-01-02"], "valor": [100.0],
                  "fonte": ["x"], "simbolo": ["TIO=F"],
                  "coletado_em": ["2024-01-02T10:00:00-03:00"]}
                 ).to_csv(destino, index=False)
    novo = pd.DataFrame({"data": [pd.Timestamp("2026-12-22")],
                         "valor": [89.0], "fonte": ["x"],
                         "simbolo": ["TIO=F"],
                         "coletado_em": ["2026-12-23T10:00:00-03:00"]})
    df = dfc._mesclar_serie(
        destino, novo, ["data", "valor", "fonte", "simbolo", "coletado_em"])
    assert list(df["valor"]) == [100.0, 89.0]


def _gravar_serie(root: Path, relative: str, datas, valores, **extra):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame({"data": datas, "valor": valores, **extra})
    frame.to_csv(path, index=False)


def test_overnight_expoe_minerio_e_dxy_com_horizontes(tmp_path: Path):
    datas = pd.bdate_range("2025-12-01", "2026-12-22").strftime("%Y-%m-%d")
    valores = [100.0 + (i % 7) for i in range(len(datas) - 1)] + [89.0]
    _gravar_serie(tmp_path, "data/mundo/minerio_ferro_diario.csv",
                  datas, valores)
    _gravar_serie(tmp_path, "data/mundo/dxy_diario.csv",
                  datas, [106.0] * len(datas))
    rows = {r["label"]: r for r in abertura.overnight_rows(
        tmp_path, today=pd.Timestamp("2026-12-23 10:30"))}
    minerio = rows["Minério de ferro 62% Fe"]
    assert minerio["value"] == "US$ 89,00"
    assert minerio["ref"] == "22/12/2026" and minerio["parcial"] is False
    assert minerio["horizontes"]["semana"] is not None
    assert minerio["horizontes"]["mes"] is not None
    assert minerio["faixa_12m"]["min"] == 89.0
    assert "TIO=F" in minerio["fonte"]
    assert rows["DXY (dólar global)"]["value"] == "106,00"


def test_overnight_minerio_stale_sai(tmp_path: Path):
    _gravar_serie(tmp_path, "data/mundo/minerio_ferro_diario.csv",
                  ["2026-12-10", "2026-12-11"], [90.0, 89.0])
    labels = {r["label"] for r in abertura.overnight_rows(
        tmp_path, today=pd.Timestamp("2026-12-23 10:30"))}
    assert "Minério de ferro 62% Fe" not in labels


def test_fechamento_br_expoe_di_janeiro_e_ifix(tmp_path: Path):
    hoje = pd.Timestamp.now(tz="America/Sao_Paulo").normalize()
    path = tmp_path / "data/curto_prazo/di_futuro_janeiro.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([
        {"data": hoje.strftime("%Y-%m-%d"), "ticker": "DI1F28",
         "vencimento": (hoje + pd.DateOffset(years=1)).strftime("%Y-%m-%d"),
         "taxa_pct_aa": 13.56, "ajuste_anterior_pct_aa": 13.528,
         "var_dia_bp": 3.2,
         "coletado_em": hoje.strftime("%Y-%m-%dT10:00:00-03:00")},
        {"data": hoje.strftime("%Y-%m-%d"), "ticker": "DI1F29",
         "vencimento": (hoje + pd.DateOffset(years=2)).strftime("%Y-%m-%d"),
         "taxa_pct_aa": 13.415, "ajuste_anterior_pct_aa": 13.37,
         "var_dia_bp": 4.5,
         "coletado_em": hoje.strftime("%Y-%m-%dT10:00:00-03:00")},
    ]).to_csv(path, index=False)
    _gravar_serie(tmp_path, "data/curto_prazo/ifix_diario.csv",
                  [hoje.strftime("%Y-%m-%d")], [3565.52],
                  var_dia_pct=[0.122],
                  coletado_em=[hoje.strftime("%Y-%m-%dT10:00:00-03:00")])
    rows = {r["label"]: r for r in
            abertura._linhas_dados_faltantes_brasil(tmp_path)}
    di = next(r for r in rows.values() if r["label"].startswith("DI futuro"))
    assert di["value"] == "13,56% a.a."
    assert di["change"] == "+3 bp vs ajuste anterior"
    assert di["horizontes"]["dia"] == pytest.approx(0.032)
    assert di["parcial"] is True
    ifix = rows["IFIX (fundos imobiliários)"]
    assert ifix["value"] == "3.566"
    assert ifix["raw_delta_pct"] == pytest.approx(0.122)
    # Sem série acumulada, semana/mês/faixa não são inventados.
    assert ifix["horizontes"]["semana"] is None
    assert ifix["faixa_12m"] is None


def test_motivo_overnight_minerio_e_dxy():
    from exportar_front import motivo_overnight
    noticias = [{"titulo": "Minério sobe com demanda da China",
                 "resumo": "", "fonte": "Agência Brasil",
                 "data": "23/12/2026"}]
    assert "Agência Brasil" in motivo_overnight(
        "Minério de ferro 62% Fe", noticias)
    assert "sem motivo" in motivo_overnight("DXY (dólar global)", noticias)
