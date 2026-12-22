from pathlib import Path

import pandas as pd

from mercados_globais import (
    _fred_last_two_from_history,
    _overlay_market_history,
    carregar_mercados_globais_csv,
    ultimo_registro_disponivel,
)


def test_loader_global_normaliza_e_ordena_datas(tmp_path: Path):
    csv_path = tmp_path / "mundo.csv"
    pd.DataFrame(
        {
            "data": ["2026-07-11", "2026-07-10"],
            "ust_10y": ["4.50", "4.40"],
            "ust_10y_data_ref": ["2026-07-10", "2026-07-09"],
        }
    ).to_csv(csv_path, index=False)

    df = carregar_mercados_globais_csv(csv_path)

    assert list(df["data"]) == [pd.Timestamp("2026-07-10"), pd.Timestamp("2026-07-11")]
    assert list(df["ust_10y"]) == [4.4, 4.5]
    assert list(df["ust_10y_data_ref"]) == [
        pd.Timestamp("2026-07-09"),
        pd.Timestamp("2026-07-10"),
    ]


def test_ultimo_registro_ignora_linha_recente_sem_dado():
    df = pd.DataFrame(
        {
            "data": pd.to_datetime(["2026-07-10", "2026-07-11"]),
            "sp_fut_var_pct": [0.7, None],
        }
    )

    linha = ultimo_registro_disponivel(df, "sp_fut_var_pct")

    assert linha is not None
    assert linha["data"] == pd.Timestamp("2026-07-10")
    assert linha["sp_fut_var_pct"] == 0.7


def test_ultimo_registro_retorna_none_para_coluna_ausente():
    assert ultimo_registro_disponivel(pd.DataFrame({"data": []}), "vix_nivel") is None


def test_fred_last_two_ignora_ausencias_e_ordena():
    history = pd.DataFrame(
        {
            "data": pd.to_datetime(["2026-07-10", "2026-07-08", "2026-07-09"]),
            "valor": [4.56, 4.48, None],
        }
    )

    ref, last, prev = _fred_last_two_from_history(history)

    assert ref == pd.Timestamp("2026-07-10")
    assert last == 4.56
    assert prev == 4.48


def test_overlay_historico_preserva_colunas_e_prioriza_dado_novo():
    base = pd.DataFrame(
        {
            "data": pd.to_datetime(["2026-07-09", "2026-07-10"]),
            "ust_10y": [4.50, 4.51],
            "campo_local": [1.0, 2.0],
        }
    )
    overlay = pd.DataFrame(
        {
            "data": pd.to_datetime(["2026-07-10", "2026-07-11"]),
            "ust_10y": [4.56, 4.54],
            "ust_10y_data_ref": pd.to_datetime(["2026-07-10", "2026-07-11"]),
        }
    )

    result = _overlay_market_history(base, overlay).set_index("data")

    assert result.loc[pd.Timestamp("2026-07-10"), "ust_10y"] == 4.56
    assert result.loc[pd.Timestamp("2026-07-10"), "campo_local"] == 2.0
    assert result.loc[pd.Timestamp("2026-07-11"), "ust_10y"] == 4.54


class _RespYahoo:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def test_yahoo_history_parseia_fechamentos_e_ignora_nulos(monkeypatch):
    import mercados_globais as mg

    payload = {
        "chart": {
            "result": [
                {
                    "meta": {"exchangeTimezoneName": "America/New_York"},
                    "timestamp": [1783728000, 1783814400, 1783900800],
                    "indicators": {"quote": [{"close": [100.0, None, 102.5]}]},
                }
            ]
        }
    }
    monkeypatch.setattr(mg, "ALLOW_NETWORK", True)
    monkeypatch.setattr(mg, "_get_with_retry", lambda *a, **k: _RespYahoo(payload))

    df = mg._yahoo_history("^GSPC", range_="5d")

    assert list(df["valor"]) == [100.0, 102.5]
    ref, last, prev = mg._last_two_from_history(df)
    assert (last, prev) == (102.5, 100.0)
    assert ref == df["data"].iloc[-1]


def test_yahoo_history_falha_retorna_vazio_sem_levantar(monkeypatch):
    import mercados_globais as mg

    monkeypatch.setattr(mg, "ALLOW_NETWORK", True)

    def _boom(*a, **k):
        raise TimeoutError("sem rede")

    monkeypatch.setattr(mg, "_get_with_retry", _boom)
    df = mg._yahoo_history("^TNX")
    assert df.empty
    assert list(df.columns) == ["data", "valor"]
    assert mg._yahoo_quote("^TNX") is None


def test_yahoo_history_data_no_fuso_da_bolsa(monkeypatch):
    """Meia-noite em Tóquio é o dia anterior em UTC: a data do pregão é
    a do fuso da bolsa, não a do servidor/UTC."""
    import mercados_globais as mg
    from datetime import datetime
    from zoneinfo import ZoneInfo

    # 18/12/2026 00:00 em Tóquio = 17/12 15:00 UTC.
    ts = int(datetime(2026, 12, 18, tzinfo=ZoneInfo("Asia/Tokyo")).timestamp())
    payload = {
        "chart": {"result": [{
            "meta": {"exchangeTimezoneName": "Asia/Tokyo"},
            "timestamp": [ts],
            "indicators": {"quote": [{"close": [50000.0]}]},
        }]}
    }
    monkeypatch.setattr(mg, "ALLOW_NETWORK", True)
    monkeypatch.setattr(mg, "_get_with_retry", lambda *a, **k: _RespYahoo(payload))

    df = mg._yahoo_history("^N225", range_="5d")

    assert list(df["data"]) == [pd.Timestamp("2026-12-18")]


def test_data_snapshot_em_brasilia(monkeypatch):
    import mercados_globais as mg
    from datetime import datetime, timezone

    class _Relogio:
        @staticmethod
        def now(tz=None):
            # 22/12 01:30 UTC ainda é 21/12 22:30 em Brasília.
            instante = datetime(2026, 12, 22, 1, 30, tzinfo=timezone.utc)
            return instante.astimezone(tz) if tz is not None else instante

    monkeypatch.setattr(mg, "datetime", _Relogio)
    assert str(mg._data_snapshot()) == "2026-12-21"


def test_snapshot_nao_apaga_coluna_do_historico_no_mesmo_dia(
        monkeypatch, tmp_path):
    """Ativo que falha na coleta não apaga o valor já gravado naquele
    dia (concat+dedupe da linha inteira apagava a coluna)."""
    import mercados_globais as mg
    from datetime import date

    destino = tmp_path / "mercados_globais.csv"
    pd.DataFrame({
        "data": ["2026-12-21"],
        "dax_nivel": [25000.0],
        "dax_var_pct": [0.5],
        "dax_data_ref": ["2026-12-21"],
        "minerio_ferro_usd": [110.0],
        "minerio_ferro_data_ref": ["2026-11-01"],
        "ust_10y": [4.50],
        "ust_10y_data_ref": ["2026-12-18"],
    }).to_csv(destino, index=False)

    def _hist(ticker, range_="2y"):
        if ticker == "^TNX":
            return pd.DataFrame({
                "data": pd.to_datetime(["2026-12-18", "2026-12-21"]),
                "valor": [4.50, 4.60],
            })
        return pd.DataFrame(columns=["data", "valor"])

    monkeypatch.setattr(mg, "ALLOW_NETWORK", True)
    monkeypatch.setattr(mg, "MERCADOS_GLOBAIS_CSV", destino)
    monkeypatch.setattr(mg, "_data_snapshot", lambda: date(2026, 12, 21))
    monkeypatch.setattr(mg, "_yahoo_history", _hist)
    monkeypatch.setattr(
        mg, "_fred_series_history",
        lambda sid, **k: pd.DataFrame(columns=["data", "valor"]))

    df = mg.atualizar_mercados_globais_csv().set_index("data")
    linha = df.loc[pd.Timestamp("2026-12-21")]

    assert linha["ust_10y"] == 4.60
    assert str(linha["ust_10y_data_ref"])[:10] == "2026-12-21"
    # DAX e minério falharam nesta coleta: histórico do dia preservado.
    assert linha["dax_nivel"] == 25000.0
    assert linha["minerio_ferro_usd"] == 110.0


def test_yahoo_barra_hoje_sem_close_usa_meta(monkeypatch):
    """22/12: Ásia fechada de manhã, close da barra do dia None e site
    mostrava ontem à tarde; preço do dia vem de meta.regularMarketPrice."""
    import mercados_globais as mg
    from datetime import datetime
    from zoneinfo import ZoneInfo

    tokyo = ZoneInfo("Asia/Tokyo")
    ts_ontem = int(datetime(2026, 12, 21, tzinfo=tokyo).timestamp())
    ts_hoje = int(datetime(2026, 12, 22, tzinfo=tokyo).timestamp())
    payload = {"chart": {"result": [{
        "meta": {"exchangeTimezoneName": "Asia/Tokyo",
                 "regularMarketPrice": 61013.6,
                 "regularMarketTime": ts_hoje + 6 * 3600},
        "timestamp": [ts_ontem, ts_hoje],
        "indicators": {"quote": [{"close": [61438.76, None]}]},
    }]}}
    monkeypatch.setattr(mg, "ALLOW_NETWORK", True)
    monkeypatch.setattr(mg, "_get_with_retry", lambda *a, **k: _RespYahoo(payload))
    df = mg._yahoo_history("^N225", range_="5d")
    assert list(df["data"]) == [pd.Timestamp("2026-12-21"),
                                pd.Timestamp("2026-12-22")]
    assert list(df["valor"]) == [61438.76, 61013.6]
