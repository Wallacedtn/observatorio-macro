# ibcbr_bcb.py
from __future__ import annotations

from pathlib import Path
from datetime import date
import pandas as pd

from config import ALLOW_NETWORK
from data_helpers import _get_with_retry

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
    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada. Rode a atualização com TESOURO_ALLOW_NETWORK=1."
        )
    url = (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
        f"?formato=json&dataInicial={data_inicial}&dataFinal={data_final}"
    )

    dados = None
    last_error: Exception | None = None
    for _ in range(3):
        r = _get_with_retry(
            url,
            max_attempts=2,
            timeout=30,
            headers={"Accept": "application/json"},
        )
        try:
            candidate = r.json() or []
        except ValueError as exc:
            last_error = exc
            continue
        if isinstance(candidate, list):
            dados = candidate
            break
        last_error = RuntimeError("resposta JSON em formato inesperado")
    if dados is None:
        raise RuntimeError(
            f"IBC-Br: resposta inválida para SGS {codigo} após três tentativas: {last_error}"
        )

    df = pd.DataFrame(dados)
    if df.empty:
        raise RuntimeError(f"IBC-Br: API retornou vazio para SGS {codigo}.")

    df["data"] = pd.to_datetime(df["data"], format="%d/%m/%Y", errors="coerce")
    df["valor"] = pd.to_numeric(df["valor"].astype(str).str.replace(",", "."), errors="coerce")
    df = df.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
    if df.empty:
        raise RuntimeError(f"IBC-Br: resposta inválida para SGS {codigo}.")
    return df


def _validar_contra_cache(df: pd.DataFrame, path: Path, nome: str) -> None:
    if df is None or df.empty:
        raise RuntimeError(f"IBC-Br {nome}: série vazia; cache preservado.")
    if not path.exists() or path.stat().st_size == 0:
        return
    try:
        old = pd.read_csv(path, usecols=["data"])
        old_ref = pd.to_datetime(old["data"], errors="coerce").max()
    except Exception:
        return
    new_ref = pd.to_datetime(df["data"], errors="coerce").max()
    if pd.notna(old_ref) and pd.notna(new_ref) and new_ref < old_ref:
        raise RuntimeError(
            f"IBC-Br {nome}: resposta termina em {new_ref:%m/%Y}, antes do cache "
            f"({old_ref:%m/%Y}); cache preservado."
        )

def atualizar_ibcbr_csv(
    data_inicial: str = "01/01/2003",
    data_final: str | None = None,
    out_path: Path = IBC_BR_CSV,
    out_path_nsa: Path | None = None,
) -> Path:
    """
    Baixa IBC-Br do SGS e salva em CSV offline.

    - SA (dessazonalizado, SGS 24364) -> data/atividade/ibcbr.csv
    - NSA (sem ajuste, SGS 24363)     -> data/atividade/ibcbr_nsa.csv

    Mantém compatibilidade: retorna o caminho do CSV SA (out_path).
    """
    out_path = Path(out_path)
    if out_path_nsa is None:
        out_path_nsa = (
            IBC_BR_NSA_CSV
            if out_path.resolve() == IBC_BR_CSV.resolve()
            else out_path.with_name(f"{out_path.stem}_nsa{out_path.suffix}")
        )
    out_path_nsa = Path(out_path_nsa)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path_nsa.parent.mkdir(parents=True, exist_ok=True)
    if data_final is None:
        data_final = date.today().strftime("%d/%m/%Y")

    df_sa = _baixar_serie_sgs_para_df(SERIE_IBCBR_SA, data_inicial, data_final)
    df_nsa = _baixar_serie_sgs_para_df(SERIE_IBCBR_NSA, data_inicial, data_final)

    sa_ref = pd.to_datetime(df_sa["data"], errors="coerce").max()
    nsa_ref = pd.to_datetime(df_nsa["data"], errors="coerce").max()
    if pd.isna(sa_ref) or pd.isna(nsa_ref) or sa_ref != nsa_ref:
        raise RuntimeError("IBC-Br: séries SA e NSA vieram com referências diferentes; caches preservados.")

    _validar_contra_cache(df_sa, out_path, "SA")
    _validar_contra_cache(df_nsa, out_path_nsa, "NSA")

    temp_sa = out_path.with_suffix(out_path.suffix + ".tmp")
    temp_nsa = out_path_nsa.with_suffix(out_path_nsa.suffix + ".tmp")
    df_sa.to_csv(temp_sa, index=False)
    df_nsa.to_csv(temp_nsa, index=False)
    temp_sa.replace(out_path)
    temp_nsa.replace(out_path_nsa)

    print(
        f"[IBC-Br] CSV SA atualizado: {out_path} ({len(df_sa)} linhas). "
        f"Último mês: {df_sa['data'].iloc[-1].strftime('%m/%Y')}"
    )
    print(
        f"[IBC-Br] CSV NSA atualizado: {out_path_nsa} ({len(df_nsa)} linhas). "
        f"Último mês: {df_nsa['data'].iloc[-1].strftime('%m/%Y')}"
    )
    return out_path
