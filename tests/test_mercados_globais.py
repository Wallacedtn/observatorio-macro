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
