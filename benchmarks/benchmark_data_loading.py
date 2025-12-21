#!/usr/bin/env python3
"""
Benchmark script for data loading performance.
Tests the performance of key data loading functions after refactoring.
"""

import time
import sys
import os
from pathlib import Path

# Add current directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from data_loaders import carregar_nuci_csv, get_tabela_focus
from tesouro_direto import carregar_tesouro_bruto
from ipca_ibge import baixar_ipca_mensal_ultimos_anos
from utils import _parse_mes_pt_abrev

def benchmark_function(func, *args, **kwargs):
    """Benchmark a function and return execution time."""
    start_time = time.time()
    result = func(*args, **kwargs)
    end_time = time.time()
    return end_time - start_time, result

def main():
    print("=== Data Loading Benchmarks ===\n")

    # Test NUCI loading
    print("Testing NUCI data loading...")
    nuci_time, nuci_data = benchmark_function(carregar_nuci_csv)
    print(".3f")
    print(f"  Data shape: {nuci_data.shape if hasattr(nuci_data, 'shape') else 'N/A'}")

    # Test Focus expectations loading
    print("\nTesting Focus expectations loading...")
    focus_time, focus_data = benchmark_function(get_tabela_focus)
    print(".3f")
    print(f"  Data shape: {focus_data.shape if hasattr(focus_data, 'shape') else 'N/A'}")

    # Test Tesouro Direto loading
    print("\nTesting Tesouro Direto loading...")
    tesouro_time, tesouro_data = benchmark_function(carregar_tesouro_bruto)
    print(".3f")
    print(f"  Data shape: {tesouro_data.shape if hasattr(tesouro_data, 'shape') else 'N/A'}")

    # Test IPCA loading
    print("\nTesting IPCA loading...")
    ipca_time, ipca_data = benchmark_function(baixar_ipca_mensal_ultimos_anos)
    print(".3f")
    print(f"  Data shape: {ipca_data.shape if hasattr(ipca_data, 'shape') else 'N/A'}")

    # Test utility function
    print("\nTesting utility function (_parse_mes_pt_abrev)...")
    util_time, util_result = benchmark_function(_parse_mes_pt_abrev, "Jan")
    print(".6f")
    print(f"  Result: {util_result}")

    # Summary
    total_time = nuci_time + focus_time + tesouro_time + ipca_time + util_time
    print("\n=== Summary ===")
    print(f"Total time: {total_time:.3f}s")
    print("\nAll benchmarks completed successfully!")

if __name__ == "__main__":
    main()