# ibcbr_bcb.py
from __future__ import annotations

from pathlib import Path
from datetime import date
import pandas as pd
import requests

BASE_DIR = Path(__file__).resolve().parent
DATA_ATIVIDADE_DIR = BASE_DIR / "data" / "atividade"
IBC_BR_CSV = DATA_ATIVIDADE_DIR / "ibcbr.csv"
IBC_BR_NSA_CSV = DATA_ATIVIDADE_DIR / "ibcbr_nsa.csv"

# BCB/SGS
# 24364 = IBC-Br COM ajuste sazonal (SA) – nível
# 24363 = IBC-Br SEM ajuste sazonal (NSA) – nível
SERIE_IBCBR_SA = 24364
SERIE_IBCBR_NSA = 24363


def _baixar_serie_sgs_para_df(codigo: int, data_inicial: str, data_final: str) -> pd.DataFrame:
    url = (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
        f"?formato=json&dataInicial={data_inicial}&dataFinal={data_final}"
    )

    r = requests.get(url, timeout=60)
    r.raise_for_status()
    dados = r.json() or []

    df = pd.DataFrame(dados)
    if df.empty:
        raise RuntimeError(f"IBC-Br: API retornou vazio para SGS {codigo}.")

    df["data"] = pd.to_datetime(df["data"], format="%d/%m/%Y", errors="coerce")
    df["valor"] = pd.to_numeric(df["valor"].astype(str).str.replace(",", "."), errors="coerce")
    df = df.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
    return df

def atualizar_ibcbr_csv(
    data_inicial: str = "01/01/2003",
    data_final: str | None = None,
    out_path: Path = IBC_BR_CSV,
) -> Path:
    """
    Baixa IBC-Br do SGS e salva em CSV offline.

    - SA (dessazonalizado, SGS 24364) -> data/atividade/ibcbr.csv
    - NSA (sem ajuste, SGS 24363)     -> data/atividade/ibcbr_nsa.csv

    Mantém compatibilidade: retorna o caminho do CSV SA (out_path).
    """
    DATA_ATIVIDADE_DIR.mkdir(parents=True, exist_ok=True)
    if data_final is None:
        data_final = date.today().strftime("%d/%m/%Y")

    df_sa = _baixar_serie_sgs_para_df(SERIE_IBCBR_SA, data_inicial, data_final)
    df_nsa = _baixar_serie_sgs_para_df(SERIE_IBCBR_NSA, data_inicial, data_final)

    df_sa.to_csv(out_path, index=False)
    df_nsa.to_csv(IBC_BR_NSA_CSV, index=False)

    print(
        f"[IBC-Br] CSV SA atualizado: {out_path} ({len(df_sa)} linhas). "
        f"Último mês: {df_sa['data'].iloc[-1].strftime('%m/%Y')}"
    )
    print(
        f"[IBC-Br] CSV NSA atualizado: {IBC_BR_NSA_CSV} ({len(df_nsa)} linhas). "
        f"Último mês: {df_nsa['data'].iloc[-1].strftime('%m/%Y')}"
    )
    return out_path
