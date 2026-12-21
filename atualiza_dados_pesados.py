# atualiza_dados_pesados.py
# -*- coding: utf-8 -*-

"""Atualiza as bases que alimentam a versão pública do Observatório Macro.

O site continua offline-first: somente este processo acessa a internet. Depois
da coleta, ``verificar_dados.py`` valida integridade e atualidade antes da
publicação dos arquivos em ``data/``.
"""

from datetime import datetime
from pathlib import Path
import pandas as pd

from curvas_anbima import atualizar_todas_as_curvas
from ibovespa_ipea import atualizar_historico_ibovespa
from dados_curto_prazo_br import atualizar_cache_curto_prazo
from tesouro_direto import atualizar_cache_tesouro_bruto
from dados_focus import atualizar_cache_focus
from balanca_comercial_bcb import atualizar_csv_balanca_comercial
from risco_brasil_spread_10y import atualizar_spread_10y
from dados_macro_fiscal_br import (
    atualizar_divida_bruta_csv,
    atualizar_resultado_primario_csv,
    atualizar_pnad_desemprego_csv,
)
from ipca_ibge import atualizar_ipca_mensal_csv, atualizar_ipca15_mensal_csv
from caged_saldo_brasil import atualizar_caged_saldo_brasil_csv
from fgv_confianca import atualizar_fgv_indice, rebuild_sondagens_fgv_consolidado, importar_sondagens_fgv_csv_wide
from ibcbr_bcb import atualizar_ibcbr_csv
from atividade_ibge import (
    atualizar_pib_trimestral_csv,
    atualizar_pim_csv,
    atualizar_pmc_csv,
    atualizar_pms_csv,
)
from noticias import atualizar_noticias_multifonte_csv
from mercados_globais import atualizar_mercados_globais_csv
from agenda_releases import atualizar_agenda_releases_csv, validar_status_agenda_releases_ou_erro
from credito_bcb import atualizar_credito_bcb
from nucleos_externo_bcb import atualizar_nucleos_externo
from divida_dpf_tesouro import atualizar_divida_dpf





def main() -> None:
    print("=" * 80)
    print(f"[{datetime.now()}] Iniciando atualização de dados pesados...")
    print("=" * 80)

    # 0) Séries SGS (Selic/CDI/PTAX)
    try:
        print("[0/11] Atualizando cache SGS (Selic/CDI/PTAX)...")
        atualizar_cache_curto_prazo()
        print("    ✔ SGS curto prazo ok.")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar SGS curto prazo: {e}")

    # 1) Focus – expectativas anuais, Top5 e Mensais
    try:
        print("[1/11] Atualizando cache do Focus (anuais + Top5 + Mensais)...")
        atualizar_cache_focus()
        print("    ✔ Focus (anuais + Top5 + Mensais) ok.")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Focus: {e}")

    # 2) Curvas ANBIMA
    try:
        print("[2/11] Atualizando curvas ANBIMA...")
        atualizar_todas_as_curvas()
        print("    ✔ Curvas ANBIMA ok.")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar curvas ANBIMA: {e}")

    # 4) Ibovespa IPEA
    try:
        print("[4/11] Atualizando histórico Ibovespa (IPEA)...")
        df_ibov = atualizar_historico_ibovespa()
        print(f"    ✔ Ibovespa ok ({len(df_ibov)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Ibovespa: {e}")

    # 5) Tesouro Direto
    try:
        print("[5/11] Atualizando histórico Tesouro Direto...")
        df_td = atualizar_cache_tesouro_bruto()
        print(f"    ✔ Tesouro Direto ok ({len(df_td)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Tesouro Direto: {e}")
    
    # 7) Balança Comercial – saldo mensal (BCB/SGS)
    try:
        print("[7/11] Atualizando balança comercial mensal (BCB/SGS)...")
        atualizar_csv_balanca_comercial()  # gera data/setor_externo/balanca_comercial_mensal_usd.csv
        print("    ✔ Balança Comercial ok.")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Balança Comercial: {e}")
    
    # 8) Dívida Bruta GG (% PIB)
    try:
        print("[8/11] Atualizando Dívida Bruta GG (% PIB)...")
        df_div = atualizar_divida_bruta_csv()
        print(f"    ✔ Dívida Bruta GG ok ({len(df_div)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Dívida Bruta GG: {e}")
    
    # 9) Resultado Primário GC (R$ bi nominais)
    try:
        print("[9/11] Atualizando Resultado Primário GC (R$ bi)...")
        df_prim = atualizar_resultado_primario_csv()
        print(f"    ✔ Resultado Primário ok ({len(df_prim)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Resultado Primário: {e}")

    # 9c) PNAD – taxa de desocupação (IBGE/SIDRA)
    try:
        print("[9c] Atualizando PNAD – taxa de desocupação (SIDRA)...")
        df_pnad = atualizar_pnad_desemprego_csv()
        print(f"    ✔ PNAD desemprego ok ({len(df_pnad)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar PNAD desemprego: {e}")
    
    # 10) Novo Caged – saldo de empregos formais
    try:
        print("[10/11] Atualizando Novo Caged – saldo de empregos formais...")
        df_caged = atualizar_caged_saldo_brasil_csv()
        print(f"    ✔ Caged saldo ok ({len(df_caged)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Caged saldo: {e}")
    
    # 11) IPCA mensal (IBGE/SIDRA)
    try:
        print("[11/11] Atualizando IPCA mensal (IBGE/SIDRA)...")
        df_ipca = atualizar_ipca_mensal_csv()  # gera data/precos/ipca_mensal_ibge.csv
        print(f"    ✔ IPCA mensal ok ({len(df_ipca)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar IPCA mensal: {e}")

    # 11b) IPCA-15 mensal (IBGE/SIDRA)
    try:
        print("[11b] Atualizando IPCA-15 mensal (IBGE/SIDRA)...")
        df_ipca15 = atualizar_ipca15_mensal_csv()  # gera data/precos/ipca15_mensal_ibge.csv
        print(f"    ✔ IPCA-15 mensal ok ({len(df_ipca15)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar IPCA-15 mensal: {e}")
    
    # 12) FGV – Índices de Confiança (Antecedentes)
    try:
        print("[12/12] Atualizando índices de confiança (ICC/ICI/ICS/ICOM/ICST/ICE)...")

        # O CSV manual serve apenas como histórico-base. As divulgações
        # públicas mais recentes da FGV são sempre tentadas em seguida.
        raw_wide = Path(__file__).resolve().parent / "data" / "sondagens_fgv" / "indicadoresatualizado.csv"
        if raw_wide.exists() and raw_wide.stat().st_size > 0:
            importar_sondagens_fgv_csv_wide(
                raw_wide,
                salvar_individual=True,
                atualizar_consolidado=False,
            )

        # O histórico completo já está nos CSVs. Na rotina diária, consultar
        # apenas os releases recentes evita percorrer centenas de PDFs antigos
        # e mantém a atualização dentro do limite do GitHub Actions.
        for s in ["ICC", "ICI", "ICS", "ICOM", "ICST", "ICE"]:
            atualizar_fgv_indice(
                s,
                max_meses=3,
                max_pages=1,
                sleep_s=0.05,
                update_consolidado=False,
            )
        rebuild_sondagens_fgv_consolidado()

        print("    ✔ FGV ok.")
    except Exception as e:
        print(f"    ❌ Erro FGV confiança: {e}")

    # 13) IBC-Br (BCB/SGS) – atividade (coincidente)
    try:
        print("[13/13] Atualizando IBC-Br (BCB/SGS)...")
        out_path = atualizar_ibcbr_csv()  # gera data/atividade/ibcbr.csv
        df_ibc = pd.read_csv(out_path)
        print(f"    ✔ IBC-Br ok ({len(df_ibc)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar IBC-Br: {e}")

    # 14) IBGE Coincidentes – PIM/PMS/PMC (SIDRA -> CSV)
    try:
        print("[14/14] Atualizando IBGE Coincidentes (PIM/PMS/PMC)...")
        df_pim = atualizar_pim_csv()
        df_pms = atualizar_pms_csv()
        df_pmc = atualizar_pmc_csv()
        print(f"    ✔ PIM ok ({len(df_pim)} linhas) | PMS ok ({len(df_pms)} linhas) | PMC ok ({len(df_pmc)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar IBGE Coincidentes: {e}")

    # 14a) PIB trimestral e componentes da demanda (IBGE/SIDRA)
    try:
        print("[14a] Atualizando PIB trimestral e componentes da demanda...")
        df_pib = atualizar_pib_trimestral_csv()
        print(f"    ✔ PIB trimestral ok ({len(df_pib)} trimestres).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar PIB trimestral: {e}")

    # 14b) Crédito e condições financeiras – BCB/SGS
    try:
        print("[14b] Atualizando crédito e condições financeiras (BCB/SGS)...")
        series_credito = atualizar_credito_bcb()
        total_linhas = sum(len(df) for df in series_credito.values())
        print(f"    ✔ Crédito BCB ok ({len(series_credito)} séries; {total_linhas} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar crédito BCB: {e}")

    # 14c) Núcleos/difusão do IPCA e setor externo realizado – BCB/SGS
    try:
        print("[14c] Atualizando núcleos/difusão IPCA e setor externo (BCB/SGS)...")
        series_ne = atualizar_nucleos_externo()
        total_linhas = sum(len(df) for df in series_ne.values())
        print(f"    ✔ Núcleos/externo ok ({len(series_ne)} séries; {total_linhas} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar núcleos/externo: {e}")

    # 14d) Estoque DPF nominal (mercado) – Tesouro Transparente/CKAN
    try:
        print("[14d] Atualizando estoque da Dívida Pública Federal (Tesouro)...")
        df_dpf = atualizar_divida_dpf()
        print(f"    ✔ DPF ok ({len(df_dpf)} meses; último "
              f"R$ {df_dpf['valor'].iloc[-1]:.2f} tri).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar DPF: {e}")

    # 15) Notícias – multi-fonte (Brasil + Global)
    try:
        print("[15/15] Atualizando notícias (multi-fonte: Brasil + Global)...")
        df_news = atualizar_noticias_multifonte_csv(
            max_total=320,
            max_items_por_fonte=80,
            baixar_imagens=False,
            max_imagens=0,
            baixar_conteudo=True,
            max_conteudo_items=60,
            conteudo_lookback_days=14,
        )
        print(f"    ✔ Notícias ok ({len(df_news)} itens).")
        print("    ✔ Curadoria por regras será calculada pelo site, sem API externa.")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Notícias: {e}")

    # 16) Mercados Globais – histórico usado no painel
    try:
        print("[16/16] Atualizando Mercados Globais...")
        df_mundo = atualizar_mercados_globais_csv()  # gera data/mundo/mercados_globais.csv
        print(f"    ✔ Mercados Globais ok ({len(df_mundo)} dias no CSV).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Mercados Globais: {e}")

    # 16a) Diferencial nominal de juros 10Y (derivado de ANBIMA + Treasury 10y)
    # Deve rodar depois de Mercados Globais, que consolida o ^TNX/Yahoo.
    try:
        print("[16a] Recalculando diferencial de juros 10Y Brasil-EUA...")
        df_spread = atualizar_spread_10y()
        print(f"    ✔ Diferencial 10Y ok ({len(df_spread)} observações).")
    except Exception as e:
        print(f"    ❌ Erro ao recalcular diferencial 10Y: {e}")

    # 16b) Agenda macro – calendário de releases do painel
    try:
        print("[16b] Atualizando agenda macro (releases BR/EUA/Europa)...")
        csv_path, status_path = atualizar_agenda_releases_csv()
        # strict=False aqui para não derrubar o job inteiro caso uma fonte externa mude.
        # A UI mostra o status e o CSV continua sendo a fonte única no runtime.
        validar_status_agenda_releases_ou_erro(status_path, strict=False)
        print(f"    ✔ Agenda ok ({csv_path} | {status_path}).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Agenda: {e}")

    print("=" * 80)
    print(f"[{datetime.now()}] Fim da atualização.")
    print("=" * 80)


if __name__ == "__main__":
    main()
