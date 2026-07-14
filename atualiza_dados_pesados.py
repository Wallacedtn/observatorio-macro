# atualiza_dados_pesados.py
# -*- coding: utf-8 -*-

"""
Roda 1x/dia (via Agendador de Tarefas) para atualizar:
- Curvas ANBIMA
- DI Futuro (B3)
- Ibovespa (IPEA)
- Notícias (multi-fonte: Brasil + Global)

O Streamlit depois só lê os CSVs prontos.
"""

from datetime import datetime
from pathlib import Path
import pandas as pd

from curvas_anbima import atualizar_todas_as_curvas
from di_futuro_b3 import atualizar_historico_di_futuro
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
from morning_call import (
    atualizar_morning_call_cache,
    gerar_relatorio_cobertura_morning_call,
    gerar_status_morning_call,
    validar_status_morning_call_ou_erro,
)

from weekly_call import atualizar_weekly_call_cache
from itau_bba_cenario_brasil import atualizar_itau_bba_cenario_brasil
from itau_bba_macro_visao import atualizar_itau_bba_macro_visao
from itau_bba_resumo_mercado import atualizar_itau_bba_resumo_mercado
from credito_bcb import atualizar_credito_bcb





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

    # 3) DI Futuro B3
    try:
        print("[3/11] Atualizando histórico DI Futuro (B3)...")
        df_di = atualizar_historico_di_futuro()
        print(f"    ✔ DI Futuro ok ({len(df_di)} linhas).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar DI Futuro: {e}")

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
    
    # 6) Risco-País 10Y (Brasil/USA)
    try:
        print("[6/11] Atualizando Risco-País 10Y (Brasil/USA)...")
        atualizar_spread_10y()  # gera data/curto_prazo/risco_brasil_spread_10y.csv
        print("    ✔ Risco-País 10Y ok.")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Risco-País 10Y: {e}")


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

        for s in ["ICC", "ICI", "ICS", "ICOM", "ICST", "ICE"]:
            atualizar_fgv_indice(s, update_consolidado=False)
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

    # 15) Notícias – multi-fonte (Brasil + Global)
    try:
        print("[15/15] Atualizando notícias (multi-fonte: Brasil + Global)...")
        df_news = atualizar_noticias_multifonte_csv(
            max_total=200,
            max_items_por_fonte=80,
            baixar_imagens=True,
            max_imagens=120,
            baixar_conteudo=True,
            max_conteudo_items=150,
            conteudo_lookback_days=45,
        )
        print(f"    ✔ Notícias ok ({len(df_news)} itens).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Notícias: {e}")

    # 16) Mercados Globais – snapshot (para Morning Call)
    try:
        print("[16/16] Atualizando Mercados Globais (snapshot para Morning Call)...")
        df_mundo = atualizar_mercados_globais_csv()  # gera data/mundo/mercados_globais.csv
        print(f"    ✔ Mercados Globais ok ({len(df_mundo)} dias no CSV).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Mercados Globais: {e}")

    # 16b) Agenda macro – calendário de releases (para Morning Call / dashboard)
    try:
        print("[16b] Atualizando agenda macro (releases BR/EUA/Europa)...")
        csv_path, status_path = atualizar_agenda_releases_csv()
        # strict=False aqui para não derrubar o job inteiro caso uma fonte externa mude.
        # A UI mostra o status e o CSV continua sendo a fonte única no runtime.
        validar_status_agenda_releases_ou_erro(status_path, strict=False)
        print(f"    ✔ Agenda ok ({csv_path} | {status_path}).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Agenda: {e}")

    # 17) Morning Call – texto offline (para o Streamlit só ler)
    try:
        print("[17/17] Gerando cache do Morning Call (texto offline)...")
        out_path = atualizar_morning_call_cache()
        print(f"    ✔ Morning Call ok ({out_path}).")
    except Exception as e:
        print(f"    ❌ Erro ao gerar Morning Call: {e}")

    # 17b) Morning Call – relatório de cobertura (auditoria)
    try:
        print("[17b] Gerando relatório de cobertura do Morning Call (CSV)...")
        out_path = gerar_relatorio_cobertura_morning_call()
        print(f"    ✔ Cobertura Morning Call ok ({out_path}).")

        print("[17c] Gerando status do Morning Call (JSON) + validação automática...")
        status_path = gerar_status_morning_call()
        try:
            validar_status_morning_call_ou_erro(status_path, strict=True)
            print(f"    ✔ Status Morning Call ok ({status_path}).")
        except Exception as e:
            # Não aborta o job: o objetivo é manter as outras rotinas (ex.: Itaú BBA) rodando.
            print(f"    ⚠️ Morning Call status inválido (continuando): {e}")

        # Log resumido para observabilidade (sem precisar abrir arquivos)
        try:
            import json

            payload = json.loads(status_path.read_text(encoding="utf-8"))
            ok = bool(payload.get("ok"))
            data_ref = payload.get("data_ref") or "-"
            miss_req = payload.get("missing_required_count")
            miss_opt = payload.get("missing_optional_count")
            print(
                "    ℹ resumo: "
                f"ok={ok} | data_ref={data_ref} | missing_required_count={miss_req} | missing_optional_count={miss_opt}"
            )
        except Exception:
            pass
    except Exception as e:
        print(f"    ❌ Erro ao gerar/validar Morning Call (cobertura/status): {e}")
        # Não aborta o job.
        pass

    # 18) Call Semanal – texto offline (semanal, preferencialmente 2ª feira)
    try:
        print("[18/18] Gerando cache do Call Semanal (texto offline; roda na 2ª feira)...")
        out_path = atualizar_weekly_call_cache(only_if_monday=True)
        if out_path is None:
            print("    ℹ Call Semanal: skip (hoje não é 2ª feira).")
        else:
            print(f"    ✔ Call Semanal ok ({out_path}).")
    except Exception as e:
        print(f"    ❌ Erro ao gerar Call Semanal: {e}")

    # 19) Itaú BBA — Cenário Brasil (PDF + resumo offline)
    try:
        print("[19/21] Atualizando Itaú BBA — Cenário Brasil (PDF + resumo)...")
        out_path = atualizar_itau_bba_cenario_brasil()
        print(f"    ✔ Itaú BBA Cenário Brasil ok ({out_path}).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Itaú BBA Cenário Brasil: {e}")

    # 20) Itaú BBA — Macro Visão (PDF + resumo offline)
    try:
        print("[20/21] Atualizando Itaú BBA — Macro Visão (PDF + resumo)...")
        out_path = atualizar_itau_bba_macro_visao()
        print(f"    ✔ Itaú BBA Macro Visão ok ({out_path}).")
    except Exception as e:
        print(f"    ❌ Erro ao atualizar Itaú BBA Macro Visão: {e}")

    # 21) Itaú BBA — Resumo de Mercado consolidado (sem rede)
    try:
        print("[21/21] Gerando resumo Itaú BBA consolidado (sem rede)...")
        txt = atualizar_itau_bba_resumo_mercado()
        if not txt:
            print("    ℹ Resumo consolidado: sem insumo suficiente.")
        else:
            print("    ✔ Resumo consolidado ok.")
    except Exception as e:
        print(f"    ❌ Erro ao gerar resumo Itaú BBA consolidado: {e}")



    print("=" * 80)
    print(f"[{datetime.now()}] Fim da atualização.")
    print("=" * 80)


if __name__ == "__main__":
    main()
