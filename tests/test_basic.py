# tests/test_basic.py
# -*- coding: utf-8 -*-

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import pytest
import pandas as pd
from pathlib import Path

def test_imports():
    """Test that all main modules can be imported without errors."""
    try:
        import tesouro_direto
        import ipca_ibge
        import curvas_anbima
        import dados_curto_prazo_br
        import weekly_call
        assert True
    except ImportError as e:
        pytest.fail(f"Import failed: {e}")


def test_weekly_call_generation_smoke():
    from weekly_call import coletar_dados_weekly_call, gerar_weekly_call

    dados = coletar_dados_weekly_call()
    txt = gerar_weekly_call(dados)
    assert isinstance(txt, str)
    assert len(txt.strip()) > 0

def test_csv_loading():
    """Test that CSV files can be loaded."""
    # Test a small CSV
    csv_path = Path(__file__).parent.parent / "data" / "curto_prazo" / "selic_meta_aa.csv"
    if csv_path.exists():
        df = pd.read_csv(csv_path)
        assert not df.empty
        assert "data" in df.columns
        assert "valor" in df.columns

def test_tesouro_direto_carregar():
    """Test tesouro_direto carregar function."""
    from tesouro_direto import carregar_tesouro_bruto
    df = carregar_tesouro_bruto()
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert "Data Vencimento" in df.columns

if __name__ == "__main__":
    test_imports()
    test_csv_loading()
    test_tesouro_direto_carregar()
    print("All basic tests passed!")