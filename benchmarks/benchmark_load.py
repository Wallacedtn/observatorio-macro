# benchmarks/benchmark_load.py
# -*- coding: utf-8 -*-

import time
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

def benchmark_csv_loading():
    """Benchmark loading of main CSV files."""
    from tesouro_direto import carregar_tesouro_bruto
    from ipca_ibge import baixar_ipca_mensal_ultimos_anos
    from pathlib import Path

    print("Benchmarking CSV loading...")

    # Tesouro Direto (large file)
    start = time.time()
    df_td = carregar_tesouro_bruto()
    td_time = time.time() - start
    print(".2f")

    # IPCA
    start = time.time()
    df_ipca = baixar_ipca_mensal_ultimos_anos()
    ipca_time = time.time() - start
    print(".2f")

    return {
        'tesouro_direto': td_time,
        'ipca': ipca_time
    }

def benchmark_data_processing():
    """Benchmark data processing operations."""
    from tesouro_direto import carregar_tesouro_bruto
    import pandas as pd

    print("Benchmarking data processing...")

    df = carregar_tesouro_bruto()

    # Filter operation
    start = time.time()
    df_filtered = df[df['Tipo Titulo'].str.contains('IPCA', na=False)]
    filter_time = time.time() - start
    print(".2f")

    # Groupby operation
    start = time.time()
    df_grouped = df.groupby('Tipo Titulo').size()
    groupby_time = time.time() - start
    print(".2f")

    return {
        'filter': filter_time,
        'groupby': groupby_time
    }

if __name__ == "__main__":
    print("Running benchmarks...\n")

    load_times = benchmark_csv_loading()
    print()

    process_times = benchmark_data_processing()
    print()

    print("Summary:")
    print(f"Total load time: {sum(load_times.values()):.2f}s")
    print(f"Total process time: {sum(process_times.values()):.2f}s")