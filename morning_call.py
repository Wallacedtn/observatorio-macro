# morning_call.py
# -*- coding: utf-8 -*-

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
from typing import Any, Optional, Dict

import pandas as pd

from config import IPCA_MENSAL_CSV
from config import MERCADOS_GLOBAIS_CSV
from config import AGENDA_RELEASES_CSV
from config import FOCUS_CACHE_FILE
from config import MORNING_CALL_COBERTURA_CSV
from config import MORNING_CALL_STATUS_JSON
from config import MORNING_CALL_TXT
from dados_curto_prazo_br import carregar_dados_curto_prazo_br
from dados_macro_fiscal_br import carregar_dados_macro_fiscal_br


_PT_WEEKDAYS = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
]


_PT_MONTHS = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]


def _weekday_pt(dt: datetime) -> str:
    try:
        return _PT_WEEKDAYS[int(dt.weekday())]
    except Exception:
        return "hoje"


def _fmt_date_pt_long(dt: datetime) -> str:
    try:
        m = _PT_MONTHS[int(dt.month) - 1]
        return f"{dt.day} de {m} de {dt.year}"
    except Exception:
        try:
            return dt.strftime("%d/%m/%Y")
        except Exception:
            return ""


def _alta_baixa(v: Optional[float]) -> Optional[str]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        v = float(v)
    except Exception:
        return None
    return "subiu" if v >= 0 else "caiu"


def _descricao_direcao(v: Optional[float]) -> Optional[str]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        v = float(v)
    except Exception:
        return None
    if v > 0:
        return "em alta"
    if v < 0:
        return "em queda"
    return "estáveis"


def _frase_indisponivel(nome: str) -> str:
    return f"Os dados para {nome} não estavam disponíveis no momento da atualização deste relatório."


def _fmt_pct_pt(v: Optional[float], digits: int = 2) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "•"
    try:
        s = f"{float(v):.{digits}f}".replace(".", ",")
        return s
    except Exception:
        return "•"


def _fmt_num_pt(v: Optional[float], digits: int = 2) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "•"
    try:
        s = f"{float(v):.{digits}f}".replace(".", ",")
        return s
    except Exception:
        return "•"


def _fmt_fx(v: Optional[float], digits: int = 4) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "•"
    try:
        s = f"{float(v):.{digits}f}".replace(".", ",")
        return s
    except Exception:
        return "•"


def _fmt_points(v: Optional[float], digits: int = 2) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "•"
    try:
        # Sem separador de milhar para manter estilo "wire".
        return f"{float(v):.{digits}f}".replace(".", ",")
    except Exception:
        return "•"


def _try_load_ipca_mensal() -> tuple[Optional[pd.Timestamp], Optional[float]]:
    try:
        if not IPCA_MENSAL_CSV.exists() or IPCA_MENSAL_CSV.stat().st_size == 0:
            return None, None
        df = pd.read_csv(IPCA_MENSAL_CSV)
        if df.empty:
            return None, None
        df["data"] = pd.to_datetime(df.get("data"), errors="coerce")
        df["valor"] = pd.to_numeric(df.get("valor"), errors="coerce")
        df = df.dropna(subset=["data", "valor"]).sort_values("data")
        if df.empty:
            return None, None
        last = df.iloc[-1]
        return last["data"], float(last["valor"])
    except Exception:
        return None, None


def _try_load_mercados_globais_snapshot() -> tuple[dict, Optional[pd.Timestamp]]:
    """Lê `data/mundo/mercados_globais.csv` e retorna o último snapshot (dict) + data."""
    try:
        if not MERCADOS_GLOBAIS_CSV.exists() or MERCADOS_GLOBAIS_CSV.stat().st_size == 0:
            return {}, None
        df = pd.read_csv(MERCADOS_GLOBAIS_CSV)
        if df.empty:
            return {}, None
        df["data"] = pd.to_datetime(df.get("data"), errors="coerce")
        df = df.dropna(subset=["data"]).sort_values("data")
        if df.empty:
            return {}, None
        last_row = df.iloc[-1]
        last_dt = last_row.get("data")
        last = last_row.to_dict()
        return (last if isinstance(last, dict) else {}), (pd.to_datetime(last_dt) if pd.notna(last_dt) else None)
    except Exception:
        return {}, None


def _try_load_agenda_releases() -> pd.DataFrame:
    """Lê `data/agenda/agenda_releases.csv` e devolve DataFrame.

    Offline-first: se não existir, retorna DF vazio.
    """

    try:
        if not AGENDA_RELEASES_CSV.exists() or AGENDA_RELEASES_CSV.stat().st_size == 0:
            return pd.DataFrame()
        df = pd.read_csv(AGENDA_RELEASES_CSV)
        if df.empty:
            return pd.DataFrame()
        if "data" in df.columns:
            df["data"] = pd.to_datetime(df["data"], errors="coerce")
        return df
    except Exception:
        return pd.DataFrame()


def _fmt_int_pt(v: Optional[float]) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "•"
    try:
        n = int(round(float(v)))
        return f"{n:,}".replace(",", ".")
    except Exception:
        return "•"


def _try_load_last_from_series_csv(path: Path) -> tuple[Optional[pd.Timestamp], Optional[float]]:
    try:
        if not path.exists() or path.stat().st_size == 0:
            return None, None
        df = pd.read_csv(path)
        if df is None or df.empty:
            return None, None
        df["data"] = pd.to_datetime(df.get("data"), errors="coerce")
        df["valor"] = pd.to_numeric(df.get("valor"), errors="coerce")
        df = df.dropna(subset=["data", "valor"]).sort_values("data")
        if df.empty:
            return None, None
        last = df.iloc[-1]
        return pd.to_datetime(last["data"]), float(last["valor"])
    except Exception:
        return None, None


def _try_load_value_on_date(path: Path, target: pd.Timestamp) -> Optional[float]:
    try:
        if target is None or pd.isna(target):
            return None
        if not path.exists() or path.stat().st_size == 0:
            return None
        df = pd.read_csv(path)
        if df is None or df.empty:
            return None
        df["data"] = pd.to_datetime(df.get("data"), errors="coerce")
        df["valor"] = pd.to_numeric(df.get("valor"), errors="coerce")
        df = df.dropna(subset=["data", "valor"]).sort_values("data")
        if df.empty:
            return None
        t = pd.to_datetime(target).normalize()
        df["_d"] = pd.to_datetime(df["data"]).dt.normalize()
        sub = df[df["_d"] == t]
        if sub.empty:
            return None
        return float(sub.iloc[-1]["valor"])
    except Exception:
        return None


def _try_load_var_pct_on_date(path: Path, target: pd.Timestamp) -> Optional[float]:
    """Calcula variação % no dia (target vs dia anterior) a partir do CSV (data, valor)."""
    try:
        if target is None or pd.isna(target):
            return None
        if not path.exists() or path.stat().st_size == 0:
            return None
        df = pd.read_csv(path)
        if df is None or df.empty:
            return None
        df["data"] = pd.to_datetime(df.get("data"), errors="coerce")
        df["valor"] = pd.to_numeric(df.get("valor"), errors="coerce")
        df = df.dropna(subset=["data", "valor"]).sort_values("data")
        if len(df) < 2:
            return None

        t = pd.to_datetime(target).normalize()
        df["_d"] = pd.to_datetime(df["data"]).dt.normalize()
        idx = df.index[df["_d"] == t]
        if len(idx) == 0:
            return None
        i = int(idx[-1])
        # pega o imediatamente anterior na série (não necessariamente D-1 calendário, mas o último disponível)
        pos = df.index.get_loc(i)
        if isinstance(pos, slice):
            return None
        if pos <= 0:
            return None
        v0 = float(df.iloc[pos]["valor"])
        v1 = float(df.iloc[pos - 1]["valor"])
        if v1 == 0:
            return None
        return (v0 / v1 - 1.0) * 100.0
    except Exception:
        return None


def _try_load_focus_ipca_2025_2026() -> dict:
    """Extrai do Focus (CSV offline) a mediana de IPCA para 2025/2026 e compara com a edição anterior."""
    out: dict[str, object] = {
        "data": None,
        "data_prev": None,
        "ipca_2025": None,
        "ipca_2026": None,
        "ipca_2025_prev": None,
        "ipca_2026_prev": None,
    }
    try:
        if not FOCUS_CACHE_FILE.exists() or FOCUS_CACHE_FILE.stat().st_size == 0:
            return out
        df = pd.read_csv(FOCUS_CACHE_FILE)
        if df is None or df.empty:
            return out

        d = df.copy()

        # Compatibilidade: o job salva o CSV cru (sem colunas derivadas).
        # Deriva aqui se necessário.
        if "Data" not in d.columns or "Mediana" not in d.columns:
            return out

        if "indicador_norm" not in d.columns:
            if "Indicador" not in d.columns:
                return out
            d["indicador_norm"] = d["Indicador"].astype(str)

        if "ano_ref" not in d.columns:
            if "DataReferencia" not in d.columns:
                return out
            d["ano_ref"] = d["DataReferencia"].astype(str).str[:4]

        d["indicador_norm"] = d["indicador_norm"].astype(str).str.strip().str.lower()
        d["ano_ref"] = pd.to_numeric(d["ano_ref"], errors="coerce")
        d = d[d["indicador_norm"].eq("ipca")].copy()
        if d.empty:
            return out

        d["Data"] = pd.to_datetime(d["Data"], errors="coerce")
        d["Mediana"] = pd.to_numeric(d["Mediana"], errors="coerce")
        d = d.dropna(subset=["Data", "ano_ref", "Mediana"]).copy()
        if d.empty:
            return out

        # colapsa duplicatas (nosso CSV pode vir sem baseCalculo e duplicar linhas)
        g = d.groupby(["Data", "ano_ref"], as_index=False)["Mediana"].median()
        datas = sorted(pd.to_datetime(g["Data"]).dropna().unique())
        if not datas:
            return out

        last = pd.to_datetime(datas[-1])
        prev = pd.to_datetime(datas[-2]) if len(datas) >= 2 else None

        def _val(dt: pd.Timestamp, ano: int) -> Optional[float]:
            sub = g[(g["Data"] == dt) & (g["ano_ref"] == float(ano))]
            if sub.empty:
                return None
            try:
                return float(sub.iloc[0]["Mediana"])
            except Exception:
                return None

        out["data"] = last
        out["data_prev"] = prev
        out["ipca_2025"] = _val(last, 2025)
        out["ipca_2026"] = _val(last, 2026)
        if prev is not None:
            out["ipca_2025_prev"] = _val(prev, 2025)
            out["ipca_2026_prev"] = _val(prev, 2026)
        return out
    except Exception:
        return out


def _fmt_signed(v: Optional[float], digits: int = 2, suffix: str = "") -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "•"
    try:
        s = f"{float(v):+.{digits}f}".replace(".", ",")
        return f"{s}{suffix}"
    except Exception:
        return "•"


def _fmt_unsigned(v: Optional[float], digits: int = 2, suffix: str = "") -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "•"
    try:
        s = f"{float(v):.{digits}f}".replace(".", ",")
        return f"{s}{suffix}"
    except Exception:
        return "•"


def _classificar_direcao(vs: list[Optional[float]]) -> str:
    """Classifica direção agregada a partir de variações (em alta / em baixa / mistas)."""
    vals = []
    for v in vs:
        if v is None:
            continue
        try:
            if isinstance(v, float) and pd.isna(v):
                continue
        except Exception:
            pass
        try:
            vals.append(float(v))
        except Exception:
            continue

    if not vals:
        return "mistas"

    pos = sum(1 for x in vals if x > 0)
    neg = sum(1 for x in vals if x < 0)
    if pos and not neg:
        return "em alta"
    if neg and not pos:
        return "em baixa"
    return "mistas"


def _frase_sentimento(direcao: str) -> str:
    d = (direcao or "").strip().lower()
    if "alta" in d:
        return "O tom lá fora é de apetite a risco, com alta nos principais ativos."
    if "baixa" in d:
        return "O tom lá fora é mais defensivo, com busca por proteção e ajustes em risco."
    return "O tom lá fora segue sem direção única, com mercado alternando entre risco e cautela."


@dataclass
class MorningCallDados:
    # Datas
    dia_semana: str
    data_ref: Optional[datetime] = None

    # Ásia (níveis e variações) — via snapshot offline (mercados_globais.csv)
    var_nikkei: Optional[float] = None
    nivel_nikkei: Optional[float] = None
    var_kospi: Optional[float] = None
    nivel_kospi: Optional[float] = None
    var_hang_seng: Optional[float] = None
    nivel_hang_seng: Optional[float] = None
    var_taiex: Optional[float] = None
    nivel_taiex: Optional[float] = None
    var_xangai: Optional[float] = None
    nivel_xangai: Optional[float] = None
    var_asx: Optional[float] = None
    nivel_asx: Optional[float] = None

    # Europa
    var_stoxx: Optional[float] = None
    nivel_stoxx: Optional[float] = None

    var_dax: Optional[float] = None
    var_ftse100: Optional[float] = None
    var_cac40: Optional[float] = None
    var_ftse_mib: Optional[float] = None

    # Futuros EUA
    var_dow_future: Optional[float] = None
    var_sp_future: Optional[float] = None
    var_nasdaq_future: Optional[float] = None

    # Commodities
    preco_minerio_singapura: Optional[float] = None
    var_minerio_singapura: Optional[float] = None
    preco_minerio_dalian: Optional[float] = None
    var_minerio_dalian: Optional[float] = None
    preco_wti: Optional[float] = None
    var_wti: Optional[float] = None
    preco_brent: Optional[float] = None
    var_brent: Optional[float] = None
    preco_ouro: Optional[float] = None
    var_ouro: Optional[float] = None

    # FX & Treasuries
    var_dxy: Optional[float] = None
    nivel_eur_usd: Optional[float] = None
    nivel_gbp_usd: Optional[float] = None
    nivel_usd_jpy: Optional[float] = None
    nivel_usd_cny: Optional[float] = None
    yield_2y: Optional[float] = None
    yield_5y: Optional[float] = None
    yield_10y: Optional[float] = None
    yield_30y: Optional[float] = None

    # Fed pricing
    prob_corte_proxima_reuniao: Optional[float] = None
    tamanho_corte: Optional[int] = None

    # Brasil (vindos dos módulos existentes — CSV-only)
    selic_meta: Optional[float] = None
    selic_referencia: Optional[str] = None
    selic_data_ultima_reuniao: Optional[str] = None
    ptax_fechamento: Optional[float] = None
    ptax_variacao_dia: Optional[float] = None
    ibov_nivel: Optional[float] = None
    ibov_var_dia: Optional[float] = None

    # Brasil (complementares do bloco curto prazo — CSV-only)
    ibov_var_mes: Optional[float] = None
    ibov_var_ano: Optional[float] = None

    ibov_data: Optional[str] = None
    ptax_data: Optional[str] = None

    di_2_anos_taxa: Optional[float] = None
    di_2_anos_delta: Optional[float] = None  # var em p.p. no dia
    di_2_anos_ticker: Optional[str] = None

    di_5_anos_taxa: Optional[float] = None
    di_5_anos_delta: Optional[float] = None  # var em p.p. no dia
    di_5_anos_ticker: Optional[str] = None

    pre_2_anos: Optional[float] = None
    pre_5_anos: Optional[float] = None
    data_curva_anbima: Optional[str] = None

    # Focus (IPCA 2025/2026) — CSV-only
    focus_data: Optional[str] = None
    focus_data_prev: Optional[str] = None
    focus_ipca_2025: Optional[float] = None
    focus_ipca_2026: Optional[float] = None
    focus_ipca_2025_prev: Optional[float] = None
    focus_ipca_2026_prev: Optional[float] = None
    desemprego_pnad: Optional[float] = None
    desemprego_ref: Optional[str] = None
    divida_bruta_pct_pib: Optional[float] = None
    divida_ref: Optional[str] = None
    primario_mes_real_bi: Optional[float] = None
    primario_mes_delta_real_bi_aa: Optional[float] = None
    primario_ref: Optional[str] = None

    ipca_mensal_valor: Optional[float] = None
    ipca_mensal_ref: Optional[str] = None


def atualizar_morning_call_cache(out_path: Path = MORNING_CALL_TXT) -> Path:
    """Gera o Morning Call e salva em disco (para o runtime Streamlit ler offline)."""

    out_path.parent.mkdir(parents=True, exist_ok=True)
    dados = coletar_dados_morning_call()
    texto = gerar_morning_call(dados)
    out_path.write_text((texto or "").rstrip() + "\n", encoding="utf-8")
    return out_path


def gerar_relatorio_cobertura_morning_call(
    out_path: Path = MORNING_CALL_COBERTURA_CSV,
) -> Path:
    """Gera um CSV de auditoria ("cobertura") do Morning Call.

    Objetivo: garantir que o texto é 100% baseado em dados reais (CSVs offline) e
    deixar explícito:
    - quais colunas existem nas fontes
    - quais valores foram carregados (vs None)
    - quais itens apareceram no texto final (dependem de ter valor)
    """

    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Carrega snapshot global para validar existência de colunas
    try:
        df_snap = pd.read_csv(MERCADOS_GLOBAIS_CSV) if MERCADOS_GLOBAIS_CSV.exists() else pd.DataFrame()
        snap_cols = set([c.strip() for c in df_snap.columns]) if not df_snap.empty else set()
    except Exception:
        df_snap = pd.DataFrame()
        snap_cols = set()

    # Dados: sempre coletados do mesmo pipeline (CSVs offline)
    dados = coletar_dados_morning_call()

    # Texto: preferir o cache gerado no job (alinha com o que o Streamlit lê)
    if MORNING_CALL_TXT.exists() and MORNING_CALL_TXT.stat().st_size > 0:
        txt = MORNING_CALL_TXT.read_text(encoding="utf-8")
    else:
        txt = str(gerar_morning_call(dados) or "")

    def _row(
        fonte: str,
        origem: str,
        campo: str,
        rotulo_busca: str,
        valor: object,
        observacao: str,
        coluna_existe_no_csv: bool | None = None,
    ) -> dict:
        try:
            is_none = (valor is None) or (isinstance(valor, float) and pd.isna(valor))
        except Exception:
            is_none = valor is None

        # Heurística simples: se o valor está vazio, considerar como "não exibido".
        # (o rótulo pode aparecer em texto/headers, mas não representa número real)
        aparece = bool((not is_none) and rotulo_busca and (rotulo_busca in txt))
        return {
            "data_ref": getattr(dados, "data_ref", None) or "",
            "fonte": fonte,
            "origem": origem,
            "campo": campo,
            "rotulo_no_texto": rotulo_busca,
            "valor": "" if is_none else str(valor),
            "valor_vazio": bool(is_none),
            "apareceu_no_texto": bool(aparece),
            "coluna_existe_no_csv": "" if coluna_existe_no_csv is None else bool(coluna_existe_no_csv),
            "observacao": observacao,
        }

    rows: list[dict] = []

    # -----------------------------
    # Mundo (snapshot: mercados_globais.csv)
    # -----------------------------
    mundo_map = [
        ("nikkei_nivel", "nivel_nikkei", "Nikkei", "Aparece se nível+var existirem"),
        ("nikkei_var_pct", "var_nikkei", "Nikkei", "Aparece se nível+var existirem"),
        ("kospi_nivel", "nivel_kospi", "Kospi", "Aparece se nível+var existirem"),
        ("kospi_var_pct", "var_kospi", "Kospi", "Aparece se nível+var existirem"),
        ("hang_seng_nivel", "nivel_hang_seng", "Hang Seng", "Aparece se nível+var existirem"),
        ("hang_seng_var_pct", "var_hang_seng", "Hang Seng", "Aparece se nível+var existirem"),
        ("taiex_nivel", "nivel_taiex", "Taiex", "Aparece se nível+var existirem"),
        ("taiex_var_pct", "var_taiex", "Taiex", "Aparece se nível+var existirem"),
        ("xangai_nivel", "nivel_xangai", "Xangai", "Aparece se nível+var existirem"),
        ("xangai_var_pct", "var_xangai", "Xangai", "Aparece se nível+var existirem"),
        ("asx_nivel", "nivel_asx", "All Ordinaries", "Aparece se nível+var existirem"),
        ("asx_var_pct", "var_asx", "All Ordinaries", "Aparece se nível+var existirem"),
        ("stoxx600_nivel", "nivel_stoxx", "ETF (replica STOXX Europe 600)", "Aparece se nível+var existirem"),
        ("stoxx600_var_pct", "var_stoxx", "ETF (replica STOXX Europe 600)", "Aparece se nível+var existirem"),
        ("dax_var_pct", "var_dax", "DAX", "Aparece se var existir"),
        ("ftse100_var_pct", "var_ftse100", "FTSE 100", "Aparece se var existir"),
        ("cac40_var_pct", "var_cac40", "CAC 40", "Aparece se var existir"),
        ("ftse_mib_var_pct", "var_ftse_mib", "FTSE MIB", "Aparece se var existir"),
        ("dow_fut_var_pct", "var_dow_future", "Dow Jones Futuro", "Aparece se os 3 futuros existirem"),
        ("sp_fut_var_pct", "var_sp_future", "S&P 500 Futuro", "Aparece se os 3 futuros existirem"),
        ("nasdaq_fut_var_pct", "var_nasdaq_future", "Nasdaq Futuro", "Aparece se os 3 futuros existirem"),
        ("wti_usd", "preco_wti", "Petróleo WTI", "Aparece se preço+var (WTI e Brent) existirem"),
        ("wti_var_pct", "var_wti", "Petróleo WTI", "Aparece se preço+var (WTI e Brent) existirem"),
        ("brent_usd", "preco_brent", "Petróleo Brent", "Aparece se preço+var (WTI e Brent) existirem"),
        ("brent_var_pct", "var_brent", "Petróleo Brent", "Aparece se preço+var (WTI e Brent) existirem"),
        ("ouro_usd", "preco_ouro", "Ouro", "Aparece se preço+var existirem"),
        ("ouro_var_pct", "var_ouro", "Ouro", "Aparece se preço+var existirem"),
        ("minerio_ferro_usd", "preco_minerio_singapura", "Minério de ferro", "Aparece se preço+var existirem"),
        ("minerio_ferro_var_pct", "var_minerio_singapura", "Minério de ferro", "Aparece se preço+var existirem"),
        ("eurusd", "nivel_eur_usd", "O euro era negociado", "Aparece se EURUSD/GBPUSD/USDJPY/USDCNY existirem"),
        ("gbpusd", "nivel_gbp_usd", "O euro era negociado", "Aparece se EURUSD/GBPUSD/USDJPY/USDCNY existirem"),
        ("usdjpy", "nivel_usd_jpy", "O euro era negociado", "Aparece se EURUSD/GBPUSD/USDJPY/USDCNY existirem"),
        ("usdcny", "nivel_usd_cny", "O euro era negociado", "Aparece se EURUSD/GBPUSD/USDJPY/USDCNY existirem"),
        ("usd_index_var_pct", "var_dxy", "índice do dólar", "Aparece se var existir"),
        ("ust_2y", "yield_2y", "Nos Treasuries", "Aparece se 2y/5y/10y/30y existirem"),
        ("ust_5y", "yield_5y", "Nos Treasuries", "Aparece se 2y/5y/10y/30y existirem"),
        ("ust_10y", "yield_10y", "Nos Treasuries", "Aparece se 2y/5y/10y/30y existirem"),
        ("ust_30y", "yield_30y", "Nos Treasuries", "Aparece se 2y/5y/10y/30y existirem"),
    ]

    for col, campo, rotulo, obs in mundo_map:
        existe_no_csv = col in snap_cols
        origem = f"mercados_globais.csv:{col}" if existe_no_csv else f"mercados_globais.csv:{col} (coluna ausente)"
        valor = getattr(dados, campo, None)
        rows.append(_row("mundo", origem, campo, rotulo, valor, obs, coluna_existe_no_csv=existe_no_csv))

    # -----------------------------
    # Brasil (loaders existentes)
    # -----------------------------
    rows.append(_row("brasil", "dados_curto_prazo_br", "selic_meta", "Selic", getattr(dados, "selic_meta", None), "Aparece no parágrafo Brasil"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "ptax_fechamento", "câmbio (PTAX)", getattr(dados, "ptax_fechamento", None), "Aparece no parágrafo Brasil"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "ptax_variacao_dia", "câmbio (PTAX)", getattr(dados, "ptax_variacao_dia", None), "Aparece no parágrafo Brasil"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "ibov_nivel", "Ibovespa", getattr(dados, "ibov_nivel", None), "Aparece no parágrafo Brasil"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "ibov_var_dia", "Ibovespa", getattr(dados, "ibov_var_dia", None), "Aparece no parágrafo Brasil"))

    # Complementares (pregão)
    rows.append(_row("brasil", "dados_curto_prazo_br", "ibov_var_mes", "Ibovespa", getattr(dados, "ibov_var_mes", None), "Aparece no bloco 'Como foi o pregão' (se houver)"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "ibov_var_ano", "Ibovespa", getattr(dados, "ibov_var_ano", None), "Aparece no bloco 'Como foi o pregão' (se houver)"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "di_2_anos_taxa", "DI", getattr(dados, "di_2_anos_taxa", None), "Aparece no bloco 'Como foi o pregão' (se houver)"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "di_2_anos_delta", "DI", getattr(dados, "di_2_anos_delta", None), "Aparece no bloco 'Como foi o pregão' (se houver)"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "di_5_anos_taxa", "DI", getattr(dados, "di_5_anos_taxa", None), "Aparece no bloco 'Como foi o pregão' (se houver)"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "di_5_anos_delta", "DI", getattr(dados, "di_5_anos_delta", None), "Aparece no bloco 'Como foi o pregão' (se houver)"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "pre_2_anos", "Anbima", getattr(dados, "pre_2_anos", None), "Aparece no bloco 'Como foi o pregão' (se houver)"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "pre_5_anos", "Anbima", getattr(dados, "pre_5_anos", None), "Aparece no bloco 'Como foi o pregão' (se houver)"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "data_curva_anbima", "Anbima", getattr(dados, "data_curva_anbima", None), "Aparece no bloco 'Como foi o pregão' (se houver)"))

    rows.append(_row("brasil", "dados_curto_prazo_br", "selic_referencia", "Copom", getattr(dados, "selic_referencia", None), "Aparece se houver referência"))
    rows.append(_row("brasil", "dados_curto_prazo_br", "selic_data_ultima_reuniao", "decisão de política monetária", getattr(dados, "selic_data_ultima_reuniao", None), "Aparece se não houver referência da próxima reunião"))

    rows.append(_row("brasil", "ipca_mensal_ibge.csv", "ipca_mensal_valor", "IPCA", getattr(dados, "ipca_mensal_valor", None), "Aparece se houver valor e mês ref."))
    rows.append(_row("brasil", "ipca_mensal_ibge.csv", "ipca_mensal_ref", "IPCA", getattr(dados, "ipca_mensal_ref", None), "Aparece se houver valor e mês ref."))

    rows.append(_row("brasil", "dados_macro_fiscal_br", "desemprego_pnad", "taxa de desocupação", getattr(dados, "desemprego_pnad", None), "Aparece se houver valor e referência"))
    rows.append(_row("brasil", "dados_macro_fiscal_br", "desemprego_ref", "taxa de desocupação", getattr(dados, "desemprego_ref", None), "Aparece se houver valor e referência"))

    rows.append(_row("brasil", "dados_macro_fiscal_br", "divida_bruta_pct_pib", "dívida bruta", getattr(dados, "divida_bruta_pct_pib", None), "Aparece se houver valor e referência"))
    rows.append(_row("brasil", "dados_macro_fiscal_br", "divida_ref", "dívida bruta", getattr(dados, "divida_ref", None), "Aparece se houver valor e referência"))

    rows.append(_row("brasil", "dados_macro_fiscal_br", "primario_mes_real_bi", "resultado primário", getattr(dados, "primario_mes_real_bi", None), "Aparece se não houver dívida"))
    rows.append(_row("brasil", "dados_macro_fiscal_br", "primario_mes_delta_real_bi_aa", "resultado primário", getattr(dados, "primario_mes_delta_real_bi_aa", None), "Aparece se não houver dívida"))
    rows.append(_row("brasil", "dados_macro_fiscal_br", "primario_ref", "resultado primário", getattr(dados, "primario_ref", None), "Aparece se não houver dívida"))

    df = pd.DataFrame(rows)
    # Ordem estável e fácil de ler
    cols = [
        "data_ref",
        "fonte",
        "origem",
        "campo",
        "valor",
        "valor_vazio",
        "apareceu_no_texto",
        "coluna_existe_no_csv",
        "rotulo_no_texto",
        "observacao",
    ]
    df = df[[c for c in cols if c in df.columns]]
    df.to_csv(out_path, index=False, encoding="utf-8")
    return out_path


# =============================================================================
# Health-check automático (sem conferência manual)
# =============================================================================

# Campos mínimos para considerar o Morning Call "saudável".
# Obs: são itens que normalmente aparecem no texto e sustentam a narrativa.
_MORNING_CALL_CAMPOS_ESSENCIAIS: list[tuple[str, str]] = [
    # Mundo
    ("nivel_eur_usd", "EURUSD"),
    ("nivel_usd_jpy", "USDJPY"),
    ("nivel_usd_cny", "USDCNY"),
    ("yield_10y", "Treasury 10y"),
    ("preco_brent", "Brent"),
    ("preco_ouro", "Ouro"),
    ("preco_minerio_singapura", "Minério (Singapura)"),
    # Brasil
    ("selic_meta", "Selic meta"),
    ("ptax_fechamento", "PTAX"),
    ("ibov_nivel", "Ibovespa"),
    ("ipca_mensal_valor", "IPCA mensal"),
]


def _is_truthy(x: object) -> bool:
    try:
        if x is None:
            return False
        if isinstance(x, float) and pd.isna(x):
            return False
        if isinstance(x, str) and not x.strip():
            return False
        return True
    except Exception:
        return bool(x)


def _avaliar_cobertura_df(df: pd.DataFrame) -> dict:
    if df is None or df.empty:
        return {
            "ok": False,
            "erro": "cobertura_vazia",
            "missing_required": [desc for _, desc in _MORNING_CALL_CAMPOS_ESSENCIAIS],
            "missing_required_count": len(_MORNING_CALL_CAMPOS_ESSENCIAIS),
            "missing_optional_count": None,
            "data_ref": "",
        }

    data_ref = ""
    try:
        if "data_ref" in df.columns:
            v = df["data_ref"].dropna().astype(str)
            data_ref = (v.iloc[0] if not v.empty else "")
    except Exception:
        data_ref = ""

    def _row_for_field(field: str) -> Optional[pd.Series]:
        if "campo" not in df.columns:
            return None
        sub = df[df["campo"].astype(str) == field]
        if sub.empty:
            return None
        return sub.iloc[0]

    missing_required: list[str] = []
    for field, desc in _MORNING_CALL_CAMPOS_ESSENCIAIS:
        row = _row_for_field(field)
        if row is None:
            missing_required.append(f"{desc} (campo ausente)")
            continue

        # Regra: se fonte=mundo e coluna_existe_no_csv=False => é erro de pipeline/mapeamento.
        try:
            fonte = str(row.get("fonte", "")).strip().lower()
        except Exception:
            fonte = ""

        if fonte == "mundo":
            existe_col = row.get("coluna_existe_no_csv", True)
            if isinstance(existe_col, str):
                existe_col = existe_col.strip().lower() in {"1", "true", "yes", "y", "sim"}
            if existe_col is False:
                missing_required.append(f"{desc} (coluna ausente no snapshot)")
                continue

        # Regra: valor_vazio=True ou valor em branco => erro
        try:
            vazio = bool(row.get("valor_vazio", False))
        except Exception:
            vazio = False
        val = row.get("valor", None)
        if vazio or not _is_truthy(val):
            missing_required.append(desc)

    # Optional: quantos vazios no geral (para monitorar qualidade)
    missing_optional_count = None
    try:
        if "valor_vazio" in df.columns:
            missing_optional_count = int(pd.to_numeric(df["valor_vazio"], errors="coerce").fillna(0).astype(int).sum())
    except Exception:
        missing_optional_count = None

    ok = (len(missing_required) == 0) and bool(data_ref)
    if not data_ref:
        missing_required = ["data_ref"] + missing_required

    return {
        "ok": bool(ok),
        "data_ref": data_ref,
        "missing_required": missing_required,
        "missing_required_count": int(len(missing_required)),
        "missing_optional_count": missing_optional_count,
    }


def gerar_status_morning_call(
    cobertura_csv: Path = MORNING_CALL_COBERTURA_CSV,
    out_path: Path = MORNING_CALL_STATUS_JSON,
) -> Path:
    """Gera um JSON com o status do Morning Call (OK/erro + campos faltando).

    Isso permite automação no job (falhar/alertar) sem precisar abrir arquivos manualmente.
    """

    out_path.parent.mkdir(parents=True, exist_ok=True)

    df = pd.DataFrame()
    try:
        if cobertura_csv.exists() and cobertura_csv.stat().st_size > 0:
            df = pd.read_csv(cobertura_csv)
    except Exception:
        df = pd.DataFrame()

    status = _avaliar_cobertura_df(df)
    status["gerado_em"] = datetime.now().isoformat(timespec="seconds")
    status["cobertura_csv"] = str(cobertura_csv)
    status["morning_call_txt_existe"] = bool(MORNING_CALL_TXT.exists() and MORNING_CALL_TXT.stat().st_size > 0)

    out_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out_path


def validar_status_morning_call_ou_erro(
    status_path: Path = MORNING_CALL_STATUS_JSON,
    strict: bool = True,
) -> None:
    """Levanta erro se o Morning Call estiver inconsistente.

    - strict=True: falha o job (sem checagem manual).
    - strict=False: só retorna, sem exception.
    """

    if not strict:
        return

    try:
        if not status_path.exists() or status_path.stat().st_size == 0:
            raise RuntimeError("Morning Call: status JSON ausente")
        payload = json.loads(status_path.read_text(encoding="utf-8"))
    except Exception as e:
        raise RuntimeError(f"Morning Call: não foi possível ler status ({e})")

    if not bool(payload.get("ok")):
        missing = payload.get("missing_required") or []
        missing_txt = ", ".join([str(x) for x in missing][:30])
        raise RuntimeError(f"Morning Call: dados essenciais faltando: {missing_txt}")


def coletar_dados_morning_call() -> MorningCallDados:
    """Coleta dados (CSV-only) e devolve um objeto com os campos já tratados.

        Observação:
        - O bloco "Mundo" usa o snapshot offline `data/mundo/mercados_globais.csv`.
        - O bloco "Brasil" reaproveita os loaders existentes (CSV-only).
        - Se algum campo não existir no CSV, fica como None e o texto indica indisponibilidade.
    """

    now = datetime.now()
    dia_semana = _weekday_pt(now)

    dados = MorningCallDados(dia_semana=dia_semana, data_ref=None)

    # Mercados Globais — snapshot offline (atualizado no job)
    snap, snap_dt = _try_load_mercados_globais_snapshot()
    if snap_dt is not None:
        try:
            dados.data_ref = pd.to_datetime(snap_dt).to_pydatetime()
            dados.dia_semana = _weekday_pt(dados.data_ref)
        except Exception:
            pass
    if snap:
        def _num(k: str) -> Optional[float]:
            try:
                v = snap.get(k)
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return None
                return float(v)
            except Exception:
                return None

        # Ásia
        dados.var_nikkei = _num("nikkei_var_pct")
        dados.nivel_nikkei = _num("nikkei_nivel")
        dados.var_kospi = _num("kospi_var_pct")
        dados.nivel_kospi = _num("kospi_nivel")
        dados.var_hang_seng = _num("hang_seng_var_pct")
        dados.nivel_hang_seng = _num("hang_seng_nivel")
        dados.var_taiex = _num("taiex_var_pct")
        dados.nivel_taiex = _num("taiex_nivel")
        dados.var_xangai = _num("xangai_var_pct")
        dados.nivel_xangai = _num("xangai_nivel")
        dados.var_asx = _num("asx_var_pct")
        dados.nivel_asx = _num("asx_nivel")

        # Europa
        dados.nivel_stoxx = _num("stoxx600_nivel")
        dados.var_stoxx = _num("stoxx600_var_pct")
        dados.var_dax = _num("dax_var_pct")
        dados.var_ftse100 = _num("ftse100_var_pct")
        dados.var_cac40 = _num("cac40_var_pct")
        dados.var_ftse_mib = _num("ftse_mib_var_pct")

        # Futuros EUA
        dados.var_dow_future = _num("dow_fut_var_pct")
        dados.var_sp_future = _num("sp_fut_var_pct")
        dados.var_nasdaq_future = _num("nasdaq_fut_var_pct")

        # Commodities
        dados.preco_wti = _num("wti_usd")
        dados.var_wti = _num("wti_var_pct")
        dados.preco_brent = _num("brent_usd")
        dados.var_brent = _num("brent_var_pct")
        dados.preco_ouro = _num("ouro_usd")
        dados.var_ouro = _num("ouro_var_pct")

        # Minério (proxy global em US$ /t) — usa campos já existentes no dataclass (Singapura)
        dados.preco_minerio_singapura = _num("minerio_ferro_usd")
        dados.var_minerio_singapura = _num("minerio_ferro_var_pct")

        # FX
        dados.nivel_eur_usd = _num("eurusd")
        dados.nivel_gbp_usd = _num("gbpusd")
        dados.nivel_usd_jpy = _num("usdjpy")
        dados.nivel_usd_cny = _num("usdcny")
        # Proxy de índice do dólar (broad) — guardamos em var_dxy para manter compatibilidade do texto
        dados.var_dxy = _num("usd_index_var_pct")

        # Treasuries
        dados.yield_2y = _num("ust_2y")
        dados.yield_5y = _num("ust_5y")
        dados.yield_10y = _num("ust_10y")
        dados.yield_30y = _num("ust_30y")

    # Brasil — reaproveita loaders existentes (offline-first)
    try:
        curto = carregar_dados_curto_prazo_br()
        dados.selic_meta = getattr(curto.moeda_juros, "selic_meta", None)
        dados.selic_referencia = getattr(curto.moeda_juros, "selic_referencia", None)
        dados.selic_data_ultima_reuniao = getattr(curto.moeda_juros, "selic_data_ultima_reuniao", None)

        dados.ptax_fechamento = getattr(curto.moeda_juros, "ptax_fechamento", None)
        dados.ptax_variacao_dia = getattr(curto.moeda_juros, "ptax_variacao_dia", None)

        dados.ibov_nivel = getattr(curto.ativos_domesticos, "ibov_nivel", None)
        dados.ibov_var_dia = getattr(curto.ativos_domesticos, "ibov_var_dia", None)

        dados.ibov_var_mes = getattr(curto.ativos_domesticos, "ibov_var_mes", None)
        dados.ibov_var_ano = getattr(curto.ativos_domesticos, "ibov_var_ano", None)

        dados.di_2_anos_taxa = getattr(curto.ativos_domesticos, "di_2_anos_taxa", None)
        dados.di_2_anos_delta = getattr(curto.ativos_domesticos, "di_2_anos_delta", None)
        dados.di_2_anos_ticker = getattr(curto.ativos_domesticos, "di_2_anos_ticker", None)

        dados.di_5_anos_taxa = getattr(curto.ativos_domesticos, "di_5_anos_taxa", None)
        dados.di_5_anos_delta = getattr(curto.ativos_domesticos, "di_5_anos_delta", None)
        dados.di_5_anos_ticker = getattr(curto.ativos_domesticos, "di_5_anos_ticker", None)

        dados.pre_2_anos = getattr(curto.ativos_domesticos, "pre_2_anos", None)
        dados.pre_5_anos = getattr(curto.ativos_domesticos, "pre_5_anos", None)

        try:
            dt_curva = getattr(curto.ativos_domesticos, "data_curva_anbima", None)
            if dt_curva is not None:
                dados.data_curva_anbima = dt_curva.strftime("%d/%m/%Y")
        except Exception:
            dados.data_curva_anbima = None
    except Exception:
        pass

    # Datas explícitas (para escrever no estilo "na segunda-feira (22)")
    try:
        base_dir = Path(__file__).resolve().parent
        ibov_csv = base_dir / "data" / "curto_prazo" / "ibovespa_ipea.csv"
        ptax_csv = base_dir / "data" / "curto_prazo" / "ptax_venda.csv"

        ib_dt, ib_val = _try_load_last_from_series_csv(ibov_csv)
        px_dt, _ = _try_load_last_from_series_csv(ptax_csv)

        if ib_dt is not None:
            dados.ibov_data = pd.to_datetime(ib_dt).strftime("%d/%m/%Y")
            # preferir alinhar PTAX na mesma data do pregão (se houver no CSV)
            px_val_same = _try_load_value_on_date(ptax_csv, ib_dt)
            px_var_same = _try_load_var_pct_on_date(ptax_csv, ib_dt)
            if px_val_same is not None:
                dados.ptax_data = pd.to_datetime(ib_dt).strftime("%d/%m/%Y")
                dados.ptax_fechamento = px_val_same
                if px_var_same is not None:
                    dados.ptax_variacao_dia = px_var_same
            elif px_dt is not None:
                dados.ptax_data = pd.to_datetime(px_dt).strftime("%d/%m/%Y")
        elif px_dt is not None:
            dados.ptax_data = pd.to_datetime(px_dt).strftime("%d/%m/%Y")

        if ib_dt is not None and ib_val is not None:
            # garante consistência do nível com o CSV (sem depender de arredondamento do loader)
            dados.ibov_nivel = ib_val
            v = _try_load_var_pct_on_date(ibov_csv, ib_dt)
            if v is not None:
                dados.ibov_var_dia = v
    except Exception:
        pass

    # Focus (IPCA 2025/2026) — CSV-only
    try:
        f = _try_load_focus_ipca_2025_2026()
        d0 = f.get("data")
        d1 = f.get("data_prev")
        if d0 is not None:
            dados.focus_data = pd.to_datetime(d0).strftime("%d/%m/%Y")
        if d1 is not None:
            dados.focus_data_prev = pd.to_datetime(d1).strftime("%d/%m/%Y")
        dados.focus_ipca_2025 = f.get("ipca_2025")  # type: ignore[assignment]
        dados.focus_ipca_2026 = f.get("ipca_2026")  # type: ignore[assignment]
        dados.focus_ipca_2025_prev = f.get("ipca_2025_prev")  # type: ignore[assignment]
        dados.focus_ipca_2026_prev = f.get("ipca_2026_prev")  # type: ignore[assignment]
    except Exception:
        pass

    try:
        macro = carregar_dados_macro_fiscal_br()
        dados.desemprego_pnad = getattr(macro, "desemprego_pnad", None)
        dados.desemprego_ref = getattr(macro, "desemprego_pnad_referencia", None)

        dados.divida_bruta_pct_pib = getattr(macro, "divida_bruta_pct_pib", None)
        dados.divida_ref = getattr(macro, "divida_bruta_referencia", None)

        dados.primario_mes_real_bi = getattr(macro, "primario_mes_real_bi", None)
        dados.primario_mes_delta_real_bi_aa = getattr(macro, "primario_mes_delta_real_bi_aa", None)
        dados.primario_ref = getattr(macro, "primario_referencia", None)
    except Exception:
        pass

    ipca_dt, ipca_val = _try_load_ipca_mensal()
    if ipca_dt is not None and ipca_val is not None:
        try:
            dados.ipca_mensal_ref = pd.to_datetime(ipca_dt).strftime("%m/%Y")
        except Exception:
            dados.ipca_mensal_ref = None
        dados.ipca_mensal_valor = ipca_val

    return dados


def gerar_morning_call(dados: MorningCallDados | Dict[str, Any]) -> str:
    """Recebe um dicionário/objeto com TODOS os dados numéricos já tratados e devolve o texto formatado."""

    if isinstance(dados, dict):
        d = MorningCallDados(**dados)  # type: ignore[arg-type]
    else:
        d = dados

    # -----------------------------
    # Template (no estilo do exemplo) + fallbacks
    # -----------------------------
    dt_ref = d.data_ref or datetime.now()
    dia_semana = d.dia_semana
    dia_semana_titulo = (dia_semana[:1].upper() + dia_semana[1:]) if dia_semana else "Hoje"
    data_extenso = _fmt_date_pt_long(dt_ref)

    # Contextos (editoriais e neutros; não inferem fatos sem dados)
    frase_contexto_asia = "com atenção à agenda e aos próximos catalisadores"
    frase_contexto_europa = "em meio a reprecificações e ajustes de posicionamento"
    frase_contexto_futuros = "antes da abertura do mercado à vista"

    # Direções agregadas (a partir das variações)
    descricao_direcao_asia = _classificar_direcao(
        [
            d.var_nikkei,
            d.var_kospi,
            d.var_hang_seng,
            d.var_taiex,
            d.var_xangai,
            d.var_asx,
        ]
    )
    descricao_direcao_europa = "mistas" if d.var_stoxx is None else ("em alta" if float(d.var_stoxx) > 0 else "em baixa" if float(d.var_stoxx) < 0 else "estáveis")
    descricao_direcao_futuros = _classificar_direcao([d.var_dow_future, d.var_sp_future, d.var_nasdaq_future])

    def _title_dir(desc: str, default: str) -> str:
        s = str(desc or "").strip().lower()
        if not s:
            return default
        if "alta" in s:
            return "EM ALTA"
        if "queda" in s:
            return "EM BAIXA"
        if "mista" in s:
            return "MISTAS"
        if "est" in s:
            return "ESTÁVEIS"
        return default

    titulo_asia = f"BOLSAS DA ÁSIA FECHAM {_title_dir(descricao_direcao_asia, 'MISTAS')}"
    titulo_europa = f"BOLSAS NA EUROPA OPERAM {_title_dir(descricao_direcao_europa, 'MISTAS')}"
    titulo_futuros = f"FUTUROS NOS EUA {_title_dir(descricao_direcao_futuros, 'MISTOS')}"

    # --- Cabeçalho ---
    l0 = f"Principais Notícias desta {dia_semana_titulo}"
    l0b = data_extenso

    # --- Brasil (como foi o pregão + macro, sem duplicar blocos) ---
    l_p0 = "BRASIL"
    # Parágrafo 1: ações + câmbio (com referência de data quando existir)
    ref_txt = ""
    try:
        if d.ibov_data:
            ref_txt = f" ({d.ibov_data})"
        elif d.ptax_data:
            ref_txt = f" ({d.ptax_data})"
    except Exception:
        ref_txt = ""

    p1_parts: list[str] = []
    if d.ibov_var_dia is not None and d.ibov_nivel is not None:
        p1_parts.append(
            f"O Ibovespa {_alta_baixa(d.ibov_var_dia)} {_fmt_unsigned(abs(float(d.ibov_var_dia)), 2, '%')} e fechou aos {_fmt_int_pt(d.ibov_nivel)} pontos{ref_txt}."
        )
    if d.ptax_fechamento is not None and d.ptax_variacao_dia is not None:
        dt_fx = f" ({d.ptax_data})" if d.ptax_data else ""
        p1_parts.append(
            f"O dólar (PTAX) {_alta_baixa(d.ptax_variacao_dia)} {_fmt_unsigned(abs(float(d.ptax_variacao_dia)), 2, '%')}, cotado a R$ {_fmt_fx(d.ptax_fechamento, 4)}{dt_fx}."
        )
    elif d.ptax_fechamento is not None:
        dt_fx = f" ({d.ptax_data})" if d.ptax_data else ""
        p1_parts.append(f"O dólar (PTAX) ficou em R$ {_fmt_fx(d.ptax_fechamento, 4)}{dt_fx}.")

    # Parágrafo 2: juros/curva (apenas descrição; sem explicação causal)
    p2_parts: list[str] = []
    di_parts: list[str] = []
    if d.di_2_anos_taxa is not None:
        label = d.di_2_anos_ticker or "DI ~2 anos"
        if d.di_2_anos_delta is not None:
            di_parts.append(f"{label} em {_fmt_unsigned(d.di_2_anos_taxa, 2, '%')} ({_fmt_signed(d.di_2_anos_delta, 2, ' p.p.')} no dia)")
        else:
            di_parts.append(f"{label} em {_fmt_unsigned(d.di_2_anos_taxa, 2, '%')}")
    if d.di_5_anos_taxa is not None:
        label = d.di_5_anos_ticker or "DI ~5 anos"
        if d.di_5_anos_delta is not None:
            di_parts.append(f"{label} em {_fmt_unsigned(d.di_5_anos_taxa, 2, '%')} ({_fmt_signed(d.di_5_anos_delta, 2, ' p.p.')} no dia)")
        else:
            di_parts.append(f"{label} em {_fmt_unsigned(d.di_5_anos_taxa, 2, '%')}")

    if di_parts:
        p2_parts.append("Na curva de juros, " + "; ".join(di_parts) + ".")

    if d.pre_2_anos is not None or d.pre_5_anos is not None:
        p2 = f"{_fmt_unsigned(d.pre_2_anos, 2, '%')}" if d.pre_2_anos is not None else "•"
        p5 = f"{_fmt_unsigned(d.pre_5_anos, 2, '%')}" if d.pre_5_anos is not None else "•"
        base = f" (base {d.data_curva_anbima})" if d.data_curva_anbima else ""
        p2_parts.append(f"Na curva pré (ANBIMA), 2 anos em {p2} e 5 anos em {p5}{base}.")

    # Parágrafo 3: Focus (se existir)
    p3 = ""
    if d.focus_data and (d.focus_ipca_2025 is not None or d.focus_ipca_2026 is not None):
        itens: list[str] = []
        if d.focus_ipca_2025 is not None:
            if d.focus_ipca_2025_prev is not None:
                itens.append(
                    f"IPCA 2025 em {_fmt_unsigned(d.focus_ipca_2025, 2, '%')} (vs {_fmt_unsigned(d.focus_ipca_2025_prev, 2, '%')} no relatório anterior)"
                )
            else:
                itens.append(f"IPCA 2025 em {_fmt_unsigned(d.focus_ipca_2025, 2, '%')}")
        if d.focus_ipca_2026 is not None:
            if d.focus_ipca_2026_prev is not None:
                itens.append(
                    f"IPCA 2026 em {_fmt_unsigned(d.focus_ipca_2026, 2, '%')} (vs {_fmt_unsigned(d.focus_ipca_2026_prev, 2, '%')} no relatório anterior)"
                )
            else:
                itens.append(f"IPCA 2026 em {_fmt_unsigned(d.focus_ipca_2026, 2, '%')}")
        if itens:
            p3 = f"No Boletim Focus ({d.focus_data}), a mediana apontou " + " e ".join(itens) + "."

    l_p1 = " ".join([x.strip() for x in p1_parts if x.strip()]) if p1_parts else _frase_indisponivel("mercados no Brasil")
    l_p2 = " ".join([x.strip() for x in p2_parts if x.strip()])
    l_p3 = p3

    # --- Ásia ---
    l1h = titulo_asia
    l1 = f"As bolsas da Ásia fecharam {descricao_direcao_asia} nesta {dia_semana}, {frase_contexto_asia}."

    if d.var_nikkei is not None and d.nivel_nikkei is not None and d.var_kospi is not None and d.nivel_kospi is not None:
        l2 = (
            f"O índice japonês Nikkei {_alta_baixa(d.var_nikkei)} {_fmt_unsigned(abs(float(d.var_nikkei)), 2, '%')}, a {_fmt_unsigned(d.nivel_nikkei, 2)} pontos, "
            f"enquanto o sul-coreano Kospi {_alta_baixa(d.var_kospi)} {_fmt_unsigned(abs(float(d.var_kospi)), 2, '%')}, a {_fmt_unsigned(d.nivel_kospi, 2)} pontos."
        )
    else:
        l2 = _frase_indisponivel("Nikkei e Kospi")

    if d.var_hang_seng is not None and d.nivel_hang_seng is not None and d.var_taiex is not None and d.nivel_taiex is not None:
        l3 = (
            f"Em Hong Kong, o Hang Seng {_alta_baixa(d.var_hang_seng)} {_fmt_unsigned(abs(float(d.var_hang_seng)), 2, '%')}, a {_fmt_unsigned(d.nivel_hang_seng, 2)} pontos, "
            f"e em Taiwan o Taiex {_alta_baixa(d.var_taiex)} {_fmt_unsigned(abs(float(d.var_taiex)), 2, '%')}, a {_fmt_unsigned(d.nivel_taiex, 2)} pontos."
        )
    else:
        l3 = _frase_indisponivel("Hang Seng e Taiex")

    if d.var_xangai is not None and d.nivel_xangai is not None:
        l4 = (
            f"Na China continental, o Xangai Composto {_alta_baixa(d.var_xangai)} {_fmt_unsigned(abs(float(d.var_xangai)), 2, '%')}, a {_fmt_unsigned(d.nivel_xangai, 2)} pontos."
        )
    else:
        l4 = _frase_indisponivel("Xangai")

    if d.var_asx is not None and d.nivel_asx is not None:
        l5 = (
            f"Na Oceania, o All Ordinaries, de Sydney, {_alta_baixa(d.var_asx)} {_fmt_unsigned(abs(float(d.var_asx)), 2, '%')}, a {_fmt_unsigned(d.nivel_asx, 2)} pontos."
        )
    else:
        l5 = _frase_indisponivel("All Ordinaries")

    # --- Europa ---
    l6 = titulo_europa
    l7 = f"Os mercados europeus operam {descricao_direcao_europa} na manhã desta {dia_semana}, {frase_contexto_europa}."
    if d.var_stoxx is not None and d.nivel_stoxx is not None:
        l8 = f"Europa (ETF que replica o STOXX Europe 600): {_fmt_signed(d.var_stoxx, 2, '%')} (a {_fmt_unsigned(d.nivel_stoxx, 2)})"
    else:
        l8 = _frase_indisponivel("Stoxx 600")

    # Lista de índices no estilo do exemplo (se tiver dado; caso contrário, fallback único)
    idx_lines: list[str] = []
    if d.var_dax is not None:
        idx_lines.append(f"DAX (Alemanha): {_fmt_signed(d.var_dax, 2, '%')}")
    if d.var_ftse100 is not None:
        idx_lines.append(f"FTSE 100 (Reino Unido): {_fmt_signed(d.var_ftse100, 2, '%')}")
    if d.var_cac40 is not None:
        idx_lines.append(f"CAC 40 (França): {_fmt_signed(d.var_cac40, 2, '%')}")
    if d.var_ftse_mib is not None:
        idx_lines.append(f"FTSE MIB (Itália): {_fmt_signed(d.var_ftse_mib, 2, '%')}")

    if idx_lines:
        l8b = "\n".join(idx_lines)
    else:
        l8b = _frase_indisponivel("DAX/FTSE 100/CAC 40/FTSE MIB")
    # Sem agenda/macro europeu no snapshot offline → evita frases factuais
    l9 = "No campo macroeconômico, este relatório não inclui (ainda) uma leitura da agenda/dados europeus."

    # --- Futuros EUA ---
    l10 = titulo_futuros
    l11 = f"Os contratos futuros de ações em Nova York operam {descricao_direcao_futuros} nesta {dia_semana}, {frase_contexto_futuros}."
    if d.var_dow_future is not None and d.var_sp_future is not None and d.var_nasdaq_future is not None:
        l12 = "Veja o desempenho dos mercados futuros:"
        l12b = f"Dow Jones Futuro: {_fmt_signed(d.var_dow_future, 2, '%')}"
        l12c = f"S&P 500 Futuro: {_fmt_signed(d.var_sp_future, 2, '%')}"
        l12d = f"Nasdaq Futuro: {_fmt_signed(d.var_nasdaq_future, 2, '%')}"
    else:
        l12 = _frase_indisponivel("futuros (Dow/S&P/Nasdaq)")
        l12b = ""
        l12c = ""
        l12d = ""
    bloco_macro_eua_texto_corrido = _frase_sentimento(descricao_direcao_futuros)

    if d.selic_referencia:
        frase_sobre_bc_ou_copom = f"No radar, a próxima reunião do Copom está marcada para {d.selic_referencia}."
    elif d.selic_data_ultima_reuniao:
        frase_sobre_bc_ou_copom = f"A última decisão de política monetária ocorreu em {d.selic_data_ultima_reuniao}."
    else:
        frase_sobre_bc_ou_copom = "A agenda de política monetária segue no radar."

    if d.ipca_mensal_valor is not None and d.ipca_mensal_ref:
        # Interpretação leve vs média dos últimos 12 meses (quando possível)
        acima_abaixo = ""
        try:
            df_ipca = pd.read_csv(IPCA_MENSAL_CSV)
            df_ipca["data"] = pd.to_datetime(df_ipca.get("data"), errors="coerce")
            df_ipca["valor"] = pd.to_numeric(df_ipca.get("valor"), errors="coerce")
            df_ipca = df_ipca.dropna(subset=["data", "valor"]).sort_values("data")
            if len(df_ipca) >= 12:
                mu12 = float(df_ipca.tail(12)["valor"].mean())
                v = float(d.ipca_mensal_valor)
                if v > mu12 + 0.10:
                    acima_abaixo = " (acima da média recente)"
                elif v < mu12 - 0.10:
                    acima_abaixo = " (abaixo da média recente)"
        except Exception:
            acima_abaixo = ""
        frase_sobre_inflacao_ou_ipca = f"Na inflação, o IPCA de {d.ipca_mensal_ref} foi de {_fmt_unsigned(d.ipca_mensal_valor, 2, '%')}{acima_abaixo}."
    else:
        frase_sobre_inflacao_ou_ipca = _frase_indisponivel("IPCA")

    if d.desemprego_pnad is not None and d.desemprego_ref:
        frase_sobre_atividade_ou_emprego = (
            f"Em atividade e emprego, a taxa de desocupação (PNAD) estava em {_fmt_unsigned(d.desemprego_pnad, 1, '%')} ({d.desemprego_ref})."
        )
    else:
        frase_sobre_atividade_ou_emprego = "Em atividade e emprego, os indicadores mais recentes seguem no radar."

    if d.divida_bruta_pct_pib is not None and d.divida_ref:
        frase_sobre_fiscal_ou_contas_publicas = (
            f"No fiscal, a dívida bruta do governo geral estava em {_fmt_unsigned(d.divida_bruta_pct_pib, 1, '%')} do PIB ({d.divida_ref})."
        )
    elif d.primario_mes_real_bi is not None and d.primario_ref:
        delta_txt = ""
        if d.primario_mes_delta_real_bi_aa is not None:
            delta_txt = f" (Δ a/a de R$ {_fmt_signed(d.primario_mes_delta_real_bi_aa, 1)} bi)"
        frase_sobre_fiscal_ou_contas_publicas = (
            f"No fiscal, o resultado primário do governo central foi de R$ {_fmt_unsigned(d.primario_mes_real_bi, 1)} bi em {d.primario_ref}{delta_txt}."
        )
    else:
        frase_sobre_fiscal_ou_contas_publicas = "No fiscal, o noticiário segue no centro das atenções."

    # --- Commodities ---
    l15 = "COMMODITIES"

    # Minério: no nosso snapshot o proxy é Singapura (USD/t)
    if d.preco_minerio_singapura is not None and d.var_minerio_singapura is not None:
        titulo_minerio = _descricao_direcao(d.var_minerio_singapura) or "sem direção única"
        l16 = f"Minério de ferro {titulo_minerio}"
        l17 = (
            f"Minério de ferro (proxy Singapura), {_fmt_signed(d.var_minerio_singapura, 2, '%')}, "
            f"a US$ {_fmt_unsigned(d.preco_minerio_singapura, 2)} por tonelada"
        )
        l18 = ""
    else:
        l16 = "Minério de ferro"
        l17 = _frase_indisponivel("Minério de ferro")
        l18 = ""

    # Ouro (quando disponível)
    if d.preco_ouro is not None and d.var_ouro is not None:
        l18 = f"Ouro, {_fmt_signed(d.var_ouro, 2, '%')}, a US$ {_fmt_unsigned(d.preco_ouro, 2)} por onça"

    if d.preco_wti is not None and d.var_wti is not None and d.preco_brent is not None and d.var_brent is not None:
        tendencia_petroleo = _descricao_direcao((d.var_wti + d.var_brent) / 2.0) or "sem direção única"
        l19 = f"Petróleo {tendencia_petroleo}"
        l20 = f"Petróleo WTI, {_fmt_signed(d.var_wti, 2, '%')}, a US$ {_fmt_unsigned(d.preco_wti, 2)} o barril"
        l21 = f"Petróleo Brent, {_fmt_signed(d.var_brent, 2, '%')}, a US$ {_fmt_unsigned(d.preco_brent, 2)} o barril"
    else:
        l19 = "Petróleo"
        l20 = _frase_indisponivel("WTI")
        l21 = _frase_indisponivel("Brent")

    # --- FX & Treasuries ---
    l22 = "CÂMBIO E TREASURIES"
    if d.var_dxy is not None:
        l23 = (
            f"No mercado de câmbio, o índice do dólar (proxy), que mede o desempenho do dólar frente a uma cesta de moedas, "
            f"{_alta_baixa(d.var_dxy)} {_fmt_unsigned(d.var_dxy, 2, '%')}."
        )
    else:
        l23 = _frase_indisponivel("índice do dólar")

    if all(x is not None for x in [d.nivel_eur_usd, d.nivel_gbp_usd, d.nivel_usd_jpy, d.nivel_usd_cny]):
        l24 = (
            f"O euro era negociado a {_fmt_unsigned(d.nivel_eur_usd, 4)} dólar(es), a libra a {_fmt_unsigned(d.nivel_gbp_usd, 4)} dólar(es), "
            f"o iene a {_fmt_unsigned(d.nivel_usd_jpy, 2)} ienes por dólar e o yuan a {_fmt_unsigned(d.nivel_usd_cny, 4)} yuans por dólar."
        )
    else:
        l24 = _frase_indisponivel("EURUSD/GBPUSD/USDJPY/USDCNY")

    if all(x is not None for x in [d.yield_2y, d.yield_5y, d.yield_10y, d.yield_30y]):
        l25 = (
            f"Nos Treasuries, os juros dos títulos de 2 anos estavam em {_fmt_unsigned(d.yield_2y, 2, '%')}, os de 5 anos em {_fmt_unsigned(d.yield_5y, 2, '%')}, "
            f"os de 10 anos em {_fmt_unsigned(d.yield_10y, 2, '%')} e os de 30 anos em {_fmt_unsigned(d.yield_30y, 2, '%')}."
        )
    else:
        l25 = _frase_indisponivel("Treasuries (2y/5y/10y/30y)")

    if d.prob_corte_proxima_reuniao is not None and d.tamanho_corte is not None:
        l26 = (
            f"Os mercados de swaps precificam cerca de {float(d.prob_corte_proxima_reuniao):.0f}% de probabilidade de corte de "
            f"{int(d.tamanho_corte)} ponto(s)-base na próxima reunião do Fed."
        )
    else:
        l26 = "Sem dados de precificação do Fed (swaps) no snapshot offline no momento."

    # --- Agenda (CSV offline gerado no job) ---
    agenda_df = _try_load_agenda_releases()
    l27 = "AGENDA (PRÓXIMOS DIAS)"
    agenda_lines: list[str] = []
    try:
        if agenda_df is not None and not agenda_df.empty:
            ref_day = pd.to_datetime(dt_ref).normalize()
            end_day = ref_day + pd.Timedelta(days=7)

            df_a = agenda_df.copy()
            if "data" in df_a.columns:
                df_a["data"] = pd.to_datetime(df_a["data"], errors="coerce")
            df_a = df_a[df_a["data"].notna()].copy()
            df_a = df_a[(df_a["data"] >= ref_day) & (df_a["data"] <= end_day)].copy()

            # Mostra no máximo 12 itens para manter o wire curto
            df_a = df_a.sort_values(["data", "regiao", "evento"], ascending=[True, True, True]).head(12)

            def _fmt_row(r: pd.Series) -> str:
                try:
                    d0 = pd.to_datetime(r.get("data"), errors="coerce")
                    dtxt = d0.strftime("%d/%m") if pd.notna(d0) else "•"
                except Exception:
                    dtxt = "•"
                reg = str(r.get("regiao") or r.get("pais") or "").strip()
                if reg:
                    reg = reg.upper()
                ev = str(r.get("evento") or "").strip()
                href = str(r.get("url") or "").strip()
                if href:
                    return f"{dtxt} [{reg}] {ev} ({href})"
                return f"{dtxt} [{reg}] {ev}"

            for _, row in df_a.iterrows():
                s = _fmt_row(row)
                if s.strip():
                    agenda_lines.append(s)
    except Exception:
        agenda_lines = []

    l27b = "\n".join(agenda_lines) if agenda_lines else "Sem agenda consolidada no CSV offline no momento."

    parts = [
        l0,
        l0b,
        "",
        l_p0,
        l_p1,
        l_p2,
        l_p3,
        "",
        l1h,
        l1,
        l2,
        l3,
        l4,
        l5,
        l6,
        l7,
        l8,
        l8b,
        l9,
        l10,
        l11,
        l12,
        l12b,
        l12c,
        l12d,
        bloco_macro_eua_texto_corrido,
        frase_sobre_bc_ou_copom,
        frase_sobre_inflacao_ou_ipca,
        frase_sobre_atividade_ou_emprego,
        frase_sobre_fiscal_ou_contas_publicas,
        l15,
        l16,
        l17,
        l18,
        l19,
        l20,
        l21,
        l22,
        l23,
        l24,
        l25,
        l26,
        l27,
        l27b,
    ]

    out = "\n".join([str(x).strip() for x in parts if str(x).strip()])
    return out
