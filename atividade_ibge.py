# atividade_ibge.py
from __future__ import annotations

from pathlib import Path
from datetime import date
import pandas as pd
from typing import Optional

from config import ALLOW_NETWORK
from data_helpers import _get_with_retry


BASE_DIR = Path(__file__).resolve().parent
DATA_ATIVIDADE_DIR = BASE_DIR / "data" / "atividade"
DATA_ATIVIDADE_DIR.mkdir(parents=True, exist_ok=True)

PIM_CSV = DATA_ATIVIDADE_DIR / "pim_pf.csv"
PMS_CSV = DATA_ATIVIDADE_DIR / "pms.csv"
PMC_CSV = DATA_ATIVIDADE_DIR / "pmc.csv"


def _get_json(url: str) -> list[dict]:
    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada. Rode a atualização com TESOURO_ALLOW_NETWORK=1."
        )
    last_error: Exception | None = None
    for _ in range(3):
        r = _get_with_retry(
            url,
            max_attempts=2,
            timeout=30,
            headers={"Accept": "application/json"},
        )
        try:
            data = r.json() or []
        except ValueError as exc:
            last_error = exc
            continue
        if isinstance(data, list):
            return data
        last_error = RuntimeError("resposta JSON em formato inesperado")
    raise RuntimeError(f"SIDRA: resposta inválida após três tentativas: {last_error}")


def _parse_periodo_sidra(row: dict) -> Optional[pd.Timestamp]:
    # Preferência: D3C vem como YYYYMM
    s = str(row.get("D3C", "")).strip()
    if s.isdigit() and len(s) == 6:
        return pd.to_datetime(s, format="%Y%m", errors="coerce")
    # fallback: tenta D3N tipo "2025 outubro" (pega só o ano e mês se conseguir)
    s2 = str(row.get("D3N", "")).strip()
    # tenta pegar YYYY e o número do mês via map simples
    if len(s2) >= 4 and s2[:4].isdigit():
        ano = int(s2[:4])
        meses = {
            "janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
            "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12
        }
        s2_low = s2.lower()
        for nome, mm in meses.items():
            if nome in s2_low:
                return pd.Timestamp(year=ano, month=mm, day=1)
    return None


def _sidra_to_df(url: str, col_value: str = "V") -> pd.DataFrame:
    dados = _get_json(url)
    if not dados:
        return pd.DataFrame(columns=["data", "valor"])
    df = pd.DataFrame(dados)
    df["data"] = df.apply(lambda r: _parse_periodo_sidra(r) or pd.NaT, axis=1)
    df["valor"] = pd.to_numeric(df[col_value].astype(str).str.replace(",", "."), errors="coerce")
    df = df.dropna(subset=["data", "valor"]).sort_values("data").reset_index(drop=True)
    return df[["data", "valor"]]


def _montar_3_metricas(url_mom: str, url_ytd: str, url_12m: str) -> pd.DataFrame:
    df_m = _sidra_to_df(url_mom).rename(columns={"valor": "var_mom"})
    df_y = _sidra_to_df(url_ytd).rename(columns={"valor": "acum_ano"})
    df_12 = _sidra_to_df(url_12m).rename(columns={"valor": "acum_12m"})

    df = df_m.merge(df_y, on="data", how="outer").merge(df_12, on="data", how="outer")
    df = df.sort_values("data").reset_index(drop=True)
    return df


def _validar_e_salvar(df: pd.DataFrame, out_path: Path, nome: str) -> pd.DataFrame:
    """Valida a resposta antes de substituir um cache local confiável."""
    required = ["data", "var_mom", "acum_ano", "acum_12m"]
    if df is None or df.empty:
        raise RuntimeError(f"{nome}: SIDRA retornou uma série vazia; cache preservado.")
    if any(col not in df.columns for col in required):
        raise RuntimeError(f"{nome}: resposta sem todas as métricas esperadas; cache preservado.")

    valid = df[required].copy()
    valid["data"] = pd.to_datetime(valid["data"], errors="coerce")
    for col in required[1:]:
        valid[col] = pd.to_numeric(valid[col], errors="coerce")
    valid = (
        valid.dropna(subset=["data"])
        .sort_values("data")
        .drop_duplicates(subset=["data"], keep="last")
        .reset_index(drop=True)
    )
    if valid.empty or valid.iloc[-1][required[1:]].isna().any():
        raise RuntimeError(f"{nome}: último mês incompleto na resposta; cache preservado.")

    out_path = Path(out_path)
    if out_path.exists() and out_path.stat().st_size > 0:
        try:
            old = pd.read_csv(out_path, usecols=["data"])
            old_ref = pd.to_datetime(old["data"], errors="coerce").max()
        except Exception:
            old_ref = pd.NaT
        new_ref = valid["data"].max()
        if pd.notna(old_ref) and pd.notna(new_ref) and new_ref < old_ref:
            raise RuntimeError(
                f"{nome}: resposta termina em {new_ref:%m/%Y}, antes do cache "
                f"({old_ref:%m/%Y}); cache preservado."
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = out_path.with_suffix(out_path.suffix + ".tmp")
    valid.to_csv(temp_path, index=False, date_format="%Y-%m-%d")
    temp_path.replace(out_path)
    return valid


def atualizar_pmc_csv(out_path: Path = PMC_CSV) -> pd.DataFrame:
    base = "https://apisidra.ibge.gov.br/values/"
    url_mom = base + "t/8880/n1/all/v/11708/p/last60/c11046/56734/d/v11708%201"
    url_ytd = base + "t/8880/n1/all/v/11710/p/last60/c11046/56734/d/v11710%201"
    url_12m = base + "t/8880/n1/all/v/11711/p/last60/c11046/56734/d/v11711%201"

    df = _validar_e_salvar(_montar_3_metricas(url_mom, url_ytd, url_12m), out_path, "PMC")
    print(f"[PMC] CSV atualizado: {out_path} ({len(df)} linhas). Último mês: {df['data'].iloc[-1].strftime('%m/%Y')}")
    return df



def atualizar_pms_csv(out_path: Path = PMS_CSV) -> pd.DataFrame:
    base = "https://apisidra.ibge.gov.br/values/"
    url_mom = base + "t/5906/n1/all/v/11623/p/last60/c11046/56726/d/v11623%201"
    url_ytd = base + "t/5906/n1/all/v/11625/p/last60/c11046/56726/d/v11625%201"
    url_12m = base + "t/5906/n1/all/v/11626/p/last60/c11046/56726/d/v11626%201"

    df = _validar_e_salvar(_montar_3_metricas(url_mom, url_ytd, url_12m), out_path, "PMS")
    print(f"[PMS] CSV atualizado: {out_path} ({len(df)} linhas). Último mês: {df['data'].iloc[-1].strftime('%m/%Y')}")
    return df



def atualizar_pim_csv(out_path: Path = PIM_CSV) -> pd.DataFrame:
    base = "https://apisidra.ibge.gov.br/values/"
    url_mom = base + "t/8888/n1/all/v/11601/p/last60/c544/129314/d/v11601%201"
    url_ytd = base + "t/8888/n1/all/v/11603/p/last60/c544/129314/d/v11603%201"
    url_12m = base + "t/8888/n1/all/v/11604/p/last60/c544/129314/d/v11604%201"

    df = _validar_e_salvar(_montar_3_metricas(url_mom, url_ytd, url_12m), out_path, "PIM-PF")
    print(f"[PIM-PF] CSV atualizado: {out_path} ({len(df)} linhas). Último mês: {df['data'].iloc[-1].strftime('%m/%Y')}")
    return df



def main() -> None:
    print("=" * 80)
    print(f"[{date.today()}] Atualizando IBGE Coincidentes (PIM/PMS/PMC) via SIDRA...")
    print("=" * 80)
    atualizar_pim_csv()
    atualizar_pms_csv()
    atualizar_pmc_csv()
    print("=" * 80)
    print("Fim.")
    print("=" * 80)


if __name__ == "__main__":
    main()
