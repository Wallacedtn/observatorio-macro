# atividade_ibge.py
from __future__ import annotations

from pathlib import Path
from datetime import date
import pandas as pd
from typing import Optional

from config import ALLOW_NETWORK
from data_helpers import _get_with_retry
from escrita_atomica import salvar_csv_atomico


BASE_DIR = Path(__file__).resolve().parent
DATA_ATIVIDADE_DIR = BASE_DIR / "data" / "atividade"
DATA_ATIVIDADE_DIR.mkdir(parents=True, exist_ok=True)

PIM_CSV = DATA_ATIVIDADE_DIR / "pim_pf.csv"
PMS_CSV = DATA_ATIVIDADE_DIR / "pms.csv"
PMC_CSV = DATA_ATIVIDADE_DIR / "pmc.csv"
PIB_TRIMESTRAL_CSV = DATA_ATIVIDADE_DIR / "pib_trimestral.csv"


_PIB_COLUNAS = {
    ("90707", "6561"): "pib_yoy",
    ("90707", "6562"): "pib_4t",
    ("90707", "6564"): "pib_qoq",
    ("93404", "6561"): "consumo_yoy",
    ("93404", "6564"): "consumo_qoq",
    ("93406", "6561"): "investimento_yoy",
    ("93406", "6564"): "investimento_qoq",
    ("93407", "6561"): "exportacoes_yoy",
    ("93407", "6564"): "exportacoes_qoq",
    ("93408", "6561"): "importacoes_yoy",
    ("93408", "6564"): "importacoes_qoq",
}


def _get_json(url: str) -> list[dict]:
    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada. Rode a atualização com TESOURO_ALLOW_NETWORK=1."
        )
    last_error: Exception | None = None
    for _ in range(2):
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
    raise RuntimeError(f"SIDRA: resposta inválida após duas tentativas: {last_error}")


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


def _parse_trimestre_sidra(row: dict) -> Optional[pd.Timestamp]:
    codigo = str(row.get("D3C", "")).strip()
    if len(codigo) == 6 and codigo.isdigit():
        ano = int(codigo[:4])
        trimestre = int(codigo[-2:])
        if 1 <= trimestre <= 4:
            return pd.Period(year=ano, quarter=trimestre, freq="Q").end_time.normalize()
    return None


def _sidra_pib_to_df(dados: list[dict]) -> pd.DataFrame:
    """Converte a resposta da tabela 5932 em uma linha por trimestre."""
    registros: list[dict] = []
    for row in dados or []:
        coluna = _PIB_COLUNAS.get(
            (str(row.get("D4C", "")).strip(), str(row.get("D2C", "")).strip())
        )
        data = _parse_trimestre_sidra(row)
        valor = pd.to_numeric(str(row.get("V", "")).replace(",", "."), errors="coerce")
        if coluna and data is not None and pd.notna(valor):
            registros.append({"data": data, "coluna": coluna, "valor": float(valor)})

    if not registros:
        return pd.DataFrame(columns=["data", *_PIB_COLUNAS.values()])

    longo = pd.DataFrame(registros)
    return (
        longo.pivot_table(index="data", columns="coluna", values="valor", aggfunc="last")
        .reset_index()
        .rename_axis(columns=None)
        .sort_values("data")
        .reset_index(drop=True)
    )


def _validar_e_salvar_pib(df: pd.DataFrame, out_path: Path = PIB_TRIMESTRAL_CSV) -> pd.DataFrame:
    essenciais = ["data", "pib_qoq", "pib_yoy", "pib_4t"]
    if df is None or df.empty or any(col not in df.columns for col in essenciais):
        raise RuntimeError("PIB: resposta trimestral incompleta; cache preservado.")

    valid = df.copy()
    valid["data"] = pd.to_datetime(valid["data"], errors="coerce")
    for col in valid.columns:
        if col != "data":
            valid[col] = pd.to_numeric(valid[col], errors="coerce")
    valid = (
        valid.dropna(subset=["data"])
        .sort_values("data")
        .drop_duplicates(subset=["data"], keep="last")
        .reset_index(drop=True)
    )
    if valid.empty or valid.iloc[-1][essenciais[1:]].isna().any():
        raise RuntimeError("PIB: último trimestre incompleto; cache preservado.")

    out_path = Path(out_path)
    if out_path.exists() and out_path.stat().st_size > 0:
        try:
            old_ref = pd.to_datetime(pd.read_csv(out_path, usecols=["data"])["data"], errors="coerce").max()
        except Exception:
            old_ref = pd.NaT
        new_ref = valid["data"].max()
        if pd.notna(old_ref) and pd.notna(new_ref) and new_ref < old_ref:
            raise RuntimeError("PIB: resposta oficial regrediu a referência; cache preservado.")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(valid, out_path, index=False, date_format="%Y-%m-%d")
    return valid


def _pib_via_servicodados() -> pd.DataFrame:
    """Mesma tabela 5932 pela outra API do IBGE (host diferente)."""
    from ibge_fallback import baixar_agregado_ibge
    linhas = baixar_agregado_ibge(
        5932, [6561, 6562, 6564], periodos=24,
        classificacao="11255[90707,93404,93406,93407,93408]")
    registros = [
        {"D4C": l["categoria"], "D2C": variavel, "D3C": l["periodo"],
         "V": l["valor"]}
        for variavel, ls in linhas.items() for l in ls
    ]
    return _sidra_pib_to_df(registros)


def atualizar_pib_trimestral_csv(out_path: Path = PIB_TRIMESTRAL_CSV) -> pd.DataFrame:
    setores = "90707,93404,93406,93407,93408"
    url = (
        "https://apisidra.ibge.gov.br/values/t/5932/n1/all/"
        f"v/6561,6562,6564/p/last24/c11255/{setores}?formato=json"
    )
    try:
        bruto = _sidra_pib_to_df(_get_json(url))
    except Exception as exc_sidra:  # noqa: BLE001 - fallback oficial
        from ibge_fallback import registrar_aviso
        try:
            bruto = _pib_via_servicodados()
        except Exception as exc_sd:  # noqa: BLE001
            raise RuntimeError(
                f"PIB: SIDRA falhou ({exc_sidra}) e servicodados "
                f"também ({exc_sd}); cache preservado.") from exc_sd
        registrar_aviso(
            f"PIB: SIDRA falhou ({exc_sidra}); série veio do "
            "servicodados.ibge.gov.br (API oficial do IBGE).")
    df = _validar_e_salvar_pib(bruto, out_path)
    ref = pd.Period(df["data"].iloc[-1], freq="Q")
    print(f"[PIB] CSV atualizado: {out_path} ({len(df)} trimestres). Último: {ref.quarter}T{ref.year}")
    return df


_METRICAS = ("var_mom", "acum_ano", "acum_12m")


def _pivot_3_metricas(registros: list[dict], variaveis: tuple) -> pd.DataFrame:
    """registros: dicts com variavel/periodo(YYYYMM)/valor."""
    por_var = {str(v): nome for v, nome in zip(variaveis, _METRICAS)}
    partes = []
    for variavel, nome in por_var.items():
        linhas = [(pd.to_datetime(r["periodo"], format="%Y%m",
                                  errors="coerce"), r["valor"])
                  for r in registros if str(r["variavel"]) == variavel]
        partes.append(pd.DataFrame(linhas, columns=["data", nome])
                      .dropna(subset=["data"]))
    df = partes[0]
    for parte in partes[1:]:
        df = df.merge(parte, on="data", how="outer")
    return df.sort_values("data").reset_index(drop=True)


def _montar_3_metricas(nome: str, tabela: int, variaveis: tuple,
                       classificacao_sidra: str,
                       classificacao_sd: str) -> pd.DataFrame:
    """Uma requisição SIDRA com as 3 variáveis (antes: 3 por série,
    9 na rodada — rajada que ajuda a disparar o WAF, 403 em
    23/12/2026); se o SIDRA bloquear, mesma tabela no servicodados."""
    vars_url = ",".join(str(v) for v in variaveis)
    url = (f"https://apisidra.ibge.gov.br/values/t/{tabela}/n1/all/"
           f"v/{vars_url}/p/last60/{classificacao_sidra}?formato=json")
    try:
        registros = [
            {"variavel": row.get("D2C"), "periodo": str(row.get("D3C", "")),
             "valor": pd.to_numeric(
                 str(row.get("V", "")).replace(",", "."), errors="coerce")}
            for row in _get_json(url)[1:]
        ]
        registros = [r for r in registros if pd.notna(r["valor"])]
        if not registros:
            raise RuntimeError("SIDRA retornou sem valores")
        return _pivot_3_metricas(registros, variaveis)
    except Exception as exc_sidra:  # noqa: BLE001 - fallback oficial
        from ibge_fallback import baixar_agregado_ibge, registrar_aviso
        try:
            linhas = baixar_agregado_ibge(
                tabela, list(variaveis), periodos=60,
                classificacao=classificacao_sd)
        except Exception as exc_sd:  # noqa: BLE001
            raise RuntimeError(
                f"{nome}: SIDRA falhou ({exc_sidra}) e servicodados "
                f"também ({exc_sd}); cache preservado.") from exc_sd
        registrar_aviso(
            f"{nome}: SIDRA falhou ({exc_sidra}); série veio do "
            "servicodados.ibge.gov.br (API oficial do IBGE).")
        registros = [
            {"variavel": variavel, "periodo": l["periodo"],
             "valor": l["valor"]}
            for variavel, ls in linhas.items() for l in ls
        ]
        return _pivot_3_metricas(registros, variaveis)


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
    salvar_csv_atomico(valid, out_path, index=False, date_format="%Y-%m-%d")
    return valid


def atualizar_pmc_csv(out_path: Path = PMC_CSV) -> pd.DataFrame:
    df = _validar_e_salvar(
        _montar_3_metricas("PMC", 8880, (11708,11710,11711),
                           "c11046/56734", "11046[56734]"),
        out_path, "PMC")
    print(f"[PMC] CSV atualizado: {out_path} ({len(df)} linhas). Último mês: {df['data'].iloc[-1].strftime('%m/%Y')}")
    return df



def atualizar_pms_csv(out_path: Path = PMS_CSV) -> pd.DataFrame:
    df = _validar_e_salvar(
        _montar_3_metricas("PMS", 5906, (11623,11625,11626),
                           "c11046/56726", "11046[56726]"),
        out_path, "PMS")
    print(f"[PMS] CSV atualizado: {out_path} ({len(df)} linhas). Último mês: {df['data'].iloc[-1].strftime('%m/%Y')}")
    return df



def atualizar_pim_csv(out_path: Path = PIM_CSV) -> pd.DataFrame:
    df = _validar_e_salvar(
        _montar_3_metricas("PIM-PF", 8888, (11601,11603,11604),
                           "c544/129314", "544[129314]"),
        out_path, "PIM-PF")
    print(f"[PIM-PF] CSV atualizado: {out_path} ({len(df)} linhas). Último mês: {df['data'].iloc[-1].strftime('%m/%Y')}")
    return df



def main() -> None:
    print("=" * 80)
    print(f"[{date.today()}] Atualizando IBGE Coincidentes (PIM/PMS/PMC) via SIDRA...")
    print("=" * 80)
    atualizar_pim_csv()
    atualizar_pms_csv()
    atualizar_pmc_csv()
    atualizar_pib_trimestral_csv()
    print("=" * 80)
    print("Fim.")
    print("=" * 80)


if __name__ == "__main__":
    main()
