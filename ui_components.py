#!/usr/bin/env python3
"""
UI Components Module
Contains all UI rendering functions for the macroeconomic dashboard.
"""

import pandas as pd
import streamlit as st
import plotly.express as px
from typing import Optional, Dict, List, Tuple
from datetime import datetime

# Import dependencies
from config import *
from utils import *

# Importa função de IPCA
from ipca_ibge import baixar_ipca_mensal_ultimos_anos

from data_loaders import *
from indicadores_macro_br import get_tabela_atividade


def render_bloco_termometro_macro_br() -> None:
    """Render the macroeconomic thermometer block."""
    st.header("📊 Termômetro Macroeconômico – Brasil", divider="rainbow")

    # Carregamento dos dados necessários
    df_ipca = get_tabela_inflacao()
    df_nuci = carregar_nuci_csv()
    df_focus = get_tabela_focus()
    df_atividade = get_tabela_atividade()
    # Extrai linha do IBC-Br (pode ser necessário ajustar o nome do indicador)
    df_ibcbr = df_atividade[df_atividade["Indicador"].str.contains("IBC-Br", case=False, na=False)]
    # Se não houver, cria DataFrame vazio compatível
    if df_ibcbr.empty:
        df_ibcbr = pd.DataFrame({"valor": [None]})
    df_caged = carregar_caged_saldo_csv()
    df_ptax = carregar_ptax_csv()
    df_ibov = carregar_ibovespa_csv()
    df_di = carregar_di_futuro_csv()
    df_selic = carregar_selic_csv()
    df_cdi = carregar_cdi_csv()
    df_risco = carregar_risco_brasil_csv()

    # Layout: 4 linhas x 3 colunas
    grid = [st.columns(3) for _ in range(4)]

    # Linha 1: IPCA, NUCI, Focus IPCA
    with grid[0][0]:
        try:
            ipca_val = float(df_ipca.iloc[-1]["valor"])
            st.metric("IPCA (último mês)", f"{ipca_val:.2f}%", help="Inflação mensal do IPCA (IBGE)")
        except Exception:
            st.metric("IPCA (último mês)", "N/A")
    with grid[0][1]:
        try:
            nuci_val = float(df_nuci.iloc[-1]["nuci"])
            st.metric("NUCI", f"{nuci_val:.1f}", help="Nível de Utilização da Capacidade Instalada (FGV)")
        except Exception:
            st.metric("NUCI", "N/A")
    with grid[0][2]:
        try:
            focus_ipca = df_focus[(df_focus["indicador"] == "IPCA") & (df_focus["data_referencia"].str.contains("2024"))].iloc[0]
            st.metric("Focus IPCA 2024", f"{float(focus_ipca['mediana']):.2f}%", help="Expectativa de inflação para 2024 (Focus)")
        except Exception:
            st.metric("Focus IPCA 2024", "N/A")

    # Linha 2: IBC-Br, CAGED, PTAX
    with grid[1][0]:
        try:
            ibcbr_val = float(df_ibcbr.iloc[-1]["valor"])
            st.metric("IBC-Br", f"{ibcbr_val:.2f}", help="Índice de Atividade Econômica do Banco Central")
        except Exception:
            st.metric("IBC-Br", "N/A")
    with grid[1][1]:
        try:
            caged_val = int(df_caged.iloc[-1]["saldo"])
            st.metric("CAGED (saldo)", f"{caged_val:+,}", help="Saldo de empregos formais (CAGED)")
        except Exception:
            st.metric("CAGED (saldo)", "N/A")
    with grid[1][2]:
        try:
            ptax_val = float(df_ptax.iloc[-1]["valor"])
            st.metric("PTAX", f"R$ {ptax_val:.4f}", help="Taxa de câmbio PTAX venda (BCB)")
        except Exception:
            st.metric("PTAX", "N/A")

    # Linha 3: Ibovespa, DI Futuro, Selic
    with grid[2][0]:
        try:
            ibov_val = float(df_ibov.iloc[-1]["valor"])
            st.metric("Ibovespa", f"{ibov_val:,.0f}", help="Principal índice da bolsa brasileira (B3)")
        except Exception:
            st.metric("Ibovespa", "N/A")
    with grid[2][1]:
        try:
            di_val = float(df_di.iloc[-1]["valor"])
            st.metric("DI Futuro 1A", f"{di_val:.2f}%", help="Taxa DI Futuro 1 ano (B3)")
        except Exception:
            st.metric("DI Futuro 1A", "N/A")
    with grid[2][2]:
        try:
            selic_val = float(df_selic.iloc[-1]["valor"])
            st.metric("Selic", f"{selic_val:.2f}%", help="Taxa Selic meta ao ano (BCB)")
        except Exception:
            st.metric("Selic", "N/A")

    # Linha 4: CDI, Risco Brasil, Focus PIB
    with grid[3][0]:
        try:
            cdi_val = float(df_cdi.iloc[-1]["valor"])
            st.metric("CDI", f"{cdi_val:.2f}%", help="Taxa CDI diária (Cetip)")
        except Exception:
            st.metric("CDI", "N/A")
    with grid[3][1]:
        try:
            risco_val = float(df_risco.iloc[-1]["valor"])
            st.metric("Risco Brasil (10Y)", f"{risco_val:.0f} bps", help="Spread EMBI+ Brasil 10 anos (JP Morgan)")
        except Exception:
            st.metric("Risco Brasil (10Y)", "N/A")
    with grid[3][2]:
        try:
            focus_pib = df_focus[(df_focus["indicador"] == "PIB") & (df_focus["data_referencia"].str.contains("2024"))].iloc[0]
            st.metric("Focus PIB 2024", f"{float(focus_pib['mediana']):.2f}%", help="Expectativa de crescimento do PIB 2024 (Focus)")
        except Exception:
            st.metric("Focus PIB 2024", "N/A")


def render_bloco1_observatorio_mercado(
    df_selic: pd.DataFrame,
    df_cdi: pd.DataFrame,
    df_ibov: pd.DataFrame,
    df_ptax: pd.DataFrame,
    df_di: pd.DataFrame,
    df_risco: pd.DataFrame,
) -> None:
    """Render the market observatory block."""
    st.header("🏛️ Observatório do Mercado", divider="blue")

    # Layout
    col1, col2 = st.columns([1, 2])

    with col1:
        st.subheader("Indicadores de Curto Prazo")

        # Selic
        try:
            last_selic = df_selic.iloc[-1]
            selic_val = float(last_selic["valor"])
            selic_meta = float(last_selic.get("meta_selic", selic_val))

            st.metric(
                label="Selic",
                value=f"{selic_val:.2f}%",
                delta=f"{selic_val - selic_meta:.2f} pp vs meta",
                delta_color="normal"
            )
        except Exception:
            st.metric("Selic", "N/A")

        # CDI
        try:
            last_cdi = df_cdi.iloc[-1]
            cdi_val = float(last_cdi["valor"])

            st.metric(
                label="CDI",
                value=f"{cdi_val:.2f}%",
                help="Taxa do CDI diário"
            )
        except Exception:
            st.metric("CDI", "N/A")

        # Ptax
        try:
            last_ptax = df_ptax.iloc[-1]
            ptax_val = float(last_ptax["valor"])

            st.metric(
                label="PTAX",
                value=f"R$ {ptax_val:.4f}",
                help="Taxa de câmbio PTAX venda"
            )
        except Exception:
            st.metric("PTAX", "N/A")

    with col2:
        st.subheader("Gráficos")

        # Ibovespa
        try:
            fig_ibov = px.line(
                df_ibov.tail(60),
                x="data",
                y="valor",
                title="Ibovespa (60 dias)",
                labels={"valor": "Pontos", "data": "Data"}
            )
            st.plotly_chart(fig_ibov, use_container_width=True)
        except Exception as e:
            st.error(f"Erro ao carregar Ibovespa: {e}")

        # DI Futuro
        try:
            fig_di = px.line(
                df_di.tail(60),
                x="data",
                y="valor",
                title="DI Futuro 1 ano (60 dias)",
                labels={"valor": "Taxa (%)", "data": "Data"}
            )
            st.plotly_chart(fig_di, use_container_width=True)
        except Exception as e:
            st.error(f"Erro ao carregar DI Futuro: {e}")


def render_bloco2_fiscal() -> None:
    """Render the fiscal block."""
    st.header("💰 Fiscal", divider="green")

    try:
        df_fiscal = carregar_dados_macro_fiscal_br()

        col1, col2 = st.columns(2)

        with col1:
            # Dívida bruta
            last_divida = df_fiscal[df_fiscal["indicador"] == "divida_bruta_pct_pib"].iloc[-1]
            divida_val = float(last_divida["valor"])

            st.metric(
                label="Dívida Bruta (% PIB)",
                value=f"{divida_val:.1f}%"
            )

        with col2:
            # Resultado primário
            last_primario = df_fiscal[df_fiscal["indicador"] == "resultado_primario_gc_bi"].iloc[-1]
            primario_val = float(last_primario["valor"])

            st.metric(
                label="Resultado Primário (% PIB)",
                value=f"{primario_val:.2f}%",
                delta_color="normal" if primario_val > 0 else "inverse"
            )

    except Exception as e:
        st.error(f"Erro ao carregar dados fiscais: {e}")


def render_bloco3_setor_externo() -> None:
    """Render the external sector block."""
    st.header("🌍 Setor Externo", divider="orange")

    try:
        # Balança comercial
        df_balanca = pd.read_csv(CSV_BALANCA_COMERCIAL, sep=";")
        df_balanca["data"] = pd.to_datetime(df_balanca["data"], format="%d/%m/%Y")

        last_balanca = df_balanca.iloc[-1]
        balanca_val = float(last_balanca["saldo"])

        st.metric(
            label="Balança Comercial (último mês)",
            value=f"US$ {balanca_val:,.0f} milhões",
            delta_color="normal" if balanca_val > 0 else "inverse"
        )

    except Exception as e:
        st.error(f"Erro ao carregar balança comercial: {e}")


def render_bloco4_mercado_trabalho() -> None:
    """Render the labor market block."""
    st.header("👥 Mercado de Trabalho", divider="purple")

    try:
        df_caged = carregar_caged_saldo_csv()

        last_caged = df_caged.iloc[-1]
        caged_val = int(last_caged["saldo"])

        st.metric(
            label="CAGED Saldo (último mês)",
            value=f"{caged_val:+,}",
            delta_color="normal" if caged_val > 0 else "inverse"
        )

    except Exception as e:
        st.error(f"Erro ao carregar CAGED: {e}")


def render_bloco5_atividade(df_ativ: pd.DataFrame) -> None:
    """Render the economic activity block."""
    st.header("🏭 Atividade Econômica", divider="red")

    try:
        # IBC-Br
        df_ibc = pd.read_csv(CSV_IBC_BR, sep=";")
        df_ibc["data"] = pd.to_datetime(df_ibc["data"], format="%d/%m/%Y")

        last_ibc = df_ibc.iloc[-1]
        ibc_val = float(last_ibc["valor"])

        col1, col2 = st.columns(2)

        with col1:
            st.metric(
                label="IBC-Br (último)",
                value=f"{ibc_val:.2f}",
                help="Índice de Atividade Econômica do BC"
            )

        with col2:
            # Variação do IBC-Br
            prev_ibc = df_ibc.iloc[-2]["valor"] if len(df_ibc) > 1 else ibc_val
            var_ibc = ((ibc_val / prev_ibc) - 1) * 100

            st.metric(
                label="Variação IBC-Br (mês anterior)",
                value=f"{var_ibc:+.2f}%",
                delta_color="normal" if var_ibc > 0 else "inverse"
            )

    except Exception as e:
        st.error(f"Erro ao carregar atividade econômica: {e}")


def render_bloco_expectativas_focus(
    df_focus: pd.DataFrame,
    indicador: str,
    titulo: str,
    unidade: str = "%",
    meta: Optional[float] = None
) -> None:
    """Render Focus expectations block."""
    try:
        # Filtrar dados do indicador
        df_ind = df_focus[df_focus["indicador"] == indicador]

        if df_ind.empty:
            st.warning(f"Não há dados para {titulo}")
            return

        # Última expectativa
        last_expect = df_ind.iloc[-1]

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric(
                label=f"{titulo} - Mediana",
                value=f"{float(last_expect['mediana']):.2f}{unidade}"
            )

        with col2:
            st.metric(
                label=f"{titulo} - Mínima",
                value=f"{float(last_expect['minima']):.2f}{unidade}"
            )

        with col3:
            st.metric(
                label=f"{titulo} - Máxima",
                value=f"{float(last_expect['maxima']):.2f}{unidade}"
            )

        if meta is not None:
            st.info(f"Meta: {meta:.2f}{unidade}")

    except Exception as e:
        st.error(f"Erro ao renderizar expectativas {titulo}: {e}")


def render_bloco6_inflacao(df_infla: pd.DataFrame) -> None:
    """Render the inflation block."""
    st.header("💹 Inflação", divider="gray")

    try:
        # IPCA mensal
        last_ipca = df_infla.iloc[-1]
        ipca_val = float(last_ipca["valor"])

        # IPCA acumulado no ano
        ano_atual = datetime.now().year
        df_ano = df_infla[df_infla["data"].dt.year == ano_atual]
        ipca_acum = ((1 + df_ano["valor"]/100).prod() - 1) * 100

        col1, col2 = st.columns(2)

        with col1:
            st.metric(
                label="IPCA Mensal",
                value=f"{ipca_val:.2f}%"
            )

        with col2:
            st.metric(
                label="IPCA Acumulado Ano",
                value=f"{ipca_acum:.2f}%"
            )

    except Exception as e:
        st.error(f"Erro ao carregar inflação: {e}")


def render_bloco7_credito_condicoes() -> None:
    """Render the credit conditions block."""
    st.header("💳 Crédito e Condições Financeiras", divider="blue")

    st.info("Bloco em desenvolvimento - dados de crédito serão implementados em breve")