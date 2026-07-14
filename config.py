# config.py
# -*- coding: utf-8 -*-

"""Configurações globais do projeto Tesouro Macro Dashboard.

Observação importante (offline-first):
- Por padrão, o runtime (Streamlit) deve ler APENAS CSVs locais.
- Chamadas de rede devem acontecer no job/script de atualização.

Para permitir rede explicitamente (ex.: no job), rode com:
  TESOURO_ALLOW_NETWORK=1
"""

import os
from pathlib import Path


def _env_flag(name: str) -> bool:
    v = os.getenv(name, "").strip().lower()
    return v in {"1", "true", "yes", "y", "sim"}


# Se False, qualquer tentativa de rede deve ser evitada no runtime.
ALLOW_NETWORK: bool = _env_flag("TESOURO_ALLOW_NETWORK")

# =============================================================================
# CONFIGURAÇÕES DE SÉRIES SGS
# =============================================================================

SGS_SERIES = {
    "selic_meta_aa": 432,
    "cdi_diario": 12,
    "ptax_venda": 10813,
}

# =============================================================================
# CONFIGURAÇÕES IBGE
# =============================================================================

IBGE_TABELA_IPCA = 1737
IBGE_VARIAVEL_IPCA = 63  # variação mensal (%)

IBGE_TABELA_IPCA15 = 3065
IBGE_VARIAVEL_IPCA15 = 355

IBGE_NIVEL_BRASIL = "n1/all"  # nível Brasil

# =============================================================================
# DIRETÓRIOS DE DADOS
# =============================================================================

# Diretórios principais de dados (iguais às 3 seções do site)
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_STATUS_JSON = DATA_DIR / "status_painel.json"

EMBI_CACHE_PATH = DATA_DIR / "embi_brasil.csv"

DATA_CURTO_PRAZO_DIR = DATA_DIR / "curto_prazo"
DATA_EXPECTATIVAS_DIR = DATA_DIR / "expectativas"
DATA_CURVAS_TESOURO_DIR = DATA_DIR / "curvas_tesouro"

# Mercados Globais (CSV offline, alimentado pelo job de atualização)
DATA_MUNDO_DIR = DATA_DIR / "mundo"
MERCADOS_GLOBAIS_CSV = DATA_MUNDO_DIR / "mercados_globais.csv"

# Morning Call (texto offline, alimentado pelo job de atualização)
DATA_MORNING_CALL_DIR = DATA_DIR / "morning_call"
MORNING_CALL_TXT = DATA_MORNING_CALL_DIR / "morning_call.txt"
MORNING_CALL_COBERTURA_CSV = DATA_MORNING_CALL_DIR / "cobertura_morning_call.csv"
MORNING_CALL_STATUS_JSON = DATA_MORNING_CALL_DIR / "status_morning_call.json"

# Weekly Call (texto offline, alimentado pelo job de atualização — preferencialmente 2ª feira)
DATA_WEEKLY_CALL_DIR = DATA_DIR / "weekly_call"
WEEKLY_CALL_TXT = DATA_WEEKLY_CALL_DIR / "weekly_call.txt"
WEEKLY_CALL_STATUS_JSON = DATA_WEEKLY_CALL_DIR / "status_weekly_call.json"

# Itaú BBA — Cenário Brasil (PDF + resumo offline; alimentado pelo job)
DATA_ITAU_BBA_DIR = DATA_DIR / "itau_bba"
ITAU_BBA_BRASIL_URL = "https://www.itau.com.br/itaubba-pt/analises-economicas/brasil"
ITAU_BBA_CENARIO_BR_DIR = DATA_ITAU_BBA_DIR / "cenario_brasil"
ITAU_BBA_CENARIO_BR_LATEST_PDF = ITAU_BBA_CENARIO_BR_DIR / "cenario_brasil_latest.pdf"
ITAU_BBA_CENARIO_BR_RESUMO_TXT = ITAU_BBA_CENARIO_BR_DIR / "cenario_brasil_resumo.txt"
ITAU_BBA_CENARIO_BR_TEXTO_TXT = ITAU_BBA_CENARIO_BR_DIR / "cenario_brasil_texto_extraido.txt"
ITAU_BBA_CENARIO_BR_META_JSON = ITAU_BBA_CENARIO_BR_DIR / "cenario_brasil_meta.json"

# Itaú BBA — Macro Visão (PDF + resumo offline; alimentado pelo job)
ITAU_BBA_MACRO_VISAO_DIR = DATA_ITAU_BBA_DIR / "macro_visao"
ITAU_BBA_MACRO_VISAO_LATEST_PDF = ITAU_BBA_MACRO_VISAO_DIR / "macro_visao_latest.pdf"
ITAU_BBA_MACRO_VISAO_RESUMO_TXT = ITAU_BBA_MACRO_VISAO_DIR / "macro_visao_resumo.txt"
ITAU_BBA_MACRO_VISAO_TEXTO_TXT = ITAU_BBA_MACRO_VISAO_DIR / "macro_visao_texto_extraido.txt"
ITAU_BBA_MACRO_VISAO_META_JSON = ITAU_BBA_MACRO_VISAO_DIR / "macro_visao_meta.json"

# Itaú BBA — Resumo de Mercado consolidado (Cenário Brasil + Macro Visão)
ITAU_BBA_RESUMO_MERCADO_TXT = DATA_ITAU_BBA_DIR / "resumo_mercado_itau_bba.txt"
ITAU_BBA_RESUMO_MERCADO_META_JSON = DATA_ITAU_BBA_DIR / "resumo_mercado_itau_bba_meta.json"

# Agenda macro (calendário de divulgações / eventos) — CSV offline, alimentado pelo job
DATA_AGENDA_DIR = DATA_DIR / "agenda"
AGENDA_RELEASES_CSV = DATA_AGENDA_DIR / "agenda_releases.csv"
AGENDA_RELEASES_STATUS_JSON = DATA_AGENDA_DIR / "status_agenda_releases.json"

# Notícias (CSV offline, alimentado pelo job de atualização)
DATA_NOTICIAS_DIR = DATA_DIR / "noticias"
DATA_NOTICIAS_IMG_DIR = DATA_NOTICIAS_DIR / "imagens"
NOTICIAS_CSV = DATA_NOTICIAS_DIR / "noticias.csv"

# FOCUS – endpoint definitivo (ExpectativasMercadoAnuais)
FOCUS_BASE_URL = (
    "https://olinda.bcb.gov.br/olinda/servico/"
    "Expectativas/versao/v1/odata/ExpectativasMercadoAnuais"
)

FOCUS_TOP5_ANUAIS_URL = (
    "https://olinda.bcb.gov.br/olinda/servico/"
    "Expectativas/versao/v1/odata/ExpectativasMercadoTop5Anuais"
)

# Endpoint para expectativas MENSais (IPCA, câmbio, etc.)
FOCUS_MENSAIS_URL = (
    "https://olinda.bcb.gov.br/olinda/servico/"
    "Expectativas/versao/v1/odata/ExpectativaMercadoMensais"
)

# Tolerância para considerar variações "nulas" no Focus (em pontos percentuais)
FOCUS_DIFF_TOL = 0.01  # 0,01 = 1 basis point

# Arquivos de cache do Focus (ficam em data/expectativas/)
FOCUS_CACHE_DIR = DATA_EXPECTATIVAS_DIR
FOCUS_CACHE_FILE = FOCUS_CACHE_DIR / "focus_expectativas_anuais.csv"
FOCUS_TOP5_CACHE_FILE = FOCUS_CACHE_DIR / "focus_expectativas_top5_anuais.csv"
FOCUS_MENSAIS_CACHE_FILE = FOCUS_CACHE_DIR / "focus_expectativas_mensais.csv"

# === Balança Comercial (CSV mensal em US$ milhões) ==========================
DATA_SETOR_EXTERNO_DIR = DATA_DIR / "setor_externo"
BALANCA_COMERCIAL_CSV = DATA_SETOR_EXTERNO_DIR / "balanca_comercial_mensal_usd.csv"

# Preços / Inflação
DATA_PRECOS_DIR = DATA_DIR / "precos"
IPCA_MENSAL_CSV = DATA_PRECOS_DIR / "ipca_mensal_ibge.csv"

DATA_ATIVIDADE_DIR = DATA_DIR / "atividade"
NUCI_CSV = DATA_ATIVIDADE_DIR / "nuci_capacidade.csv"
IBC_BR_CSV = DATA_ATIVIDADE_DIR / "ibcbr.csv"

# IBGE (CSV offline) – Coincidentes de atividade
PIM_CSV = DATA_ATIVIDADE_DIR / "pim_pf.csv"
PMS_CSV = DATA_ATIVIDADE_DIR / "pms.csv"
PMC_CSV = DATA_ATIVIDADE_DIR / "pmc.csv"

# =============================================================================
# UI ICONS
# =============================================================================

ICON_PERCENT = """
<div class="ion-icon">
  <svg viewBox="0 0 24 24" width="20" height="20">
    <line x1="5" y1="19" x2="19" y2="5" />
    <circle cx="8" cy="8" r="2.2" />
    <circle cx="16" cy="16" r="2.2" />
  </svg>
</div>
"""

ICON_CHART = """
<div class="ion-icon">
  <svg viewBox="0 0 24 24" width="20" height="20">
    <polyline points="4 16 9 11 13 14 20 7" />
    <polyline points="4 4 4 20 20 20" />
  </svg>
</div>
"""

ICON_DOLLAR = """
<div class="ion-icon">
  <svg viewBox="0 0 24 24" width="20" height="20">
    <path d="M12 2v20" />
    <path d="M17 7c0-2.2-2.2-3-5-3s-5 0.8-5 3 2.2 3 5 3 5 0.8 5 3-2.2 3-5 3-5-0.8-5-3" />
  </svg>
</div>
"""
