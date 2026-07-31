from datetime import date, timedelta

import pandas as pd

from di_futuro_b3 import carregar_historico_di_futuro


def test_loader_oculta_di_futuro_defasado(tmp_path):
    path = tmp_path / "di.csv"
    old_date = date.today() - timedelta(days=20)
    pd.DataFrame(
        {"data": [old_date.isoformat()], "ticker": ["DI1F30"], "taxa": [12.5]}
    ).to_csv(path, index=False)

    result = carregar_historico_di_futuro(str(path), max_age_days=10)

    assert result.empty


def test_loader_mantem_di_futuro_recente(tmp_path):
    path = tmp_path / "di.csv"
    recent_date = date.today() - timedelta(days=2)
    pd.DataFrame(
        {"data": [recent_date.isoformat()], "ticker": ["DI1F30"], "taxa": [12.5]}
    ).to_csv(path, index=False)

    result = carregar_historico_di_futuro(str(path), max_age_days=10)

    assert not result.empty
