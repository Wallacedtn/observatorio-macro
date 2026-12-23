"""dados_focus.py

Atualiza os arquivos de cache do Boletim Focus em data/expectativas/.

Regra offline-first:
- No runtime (Streamlit), o app deve só ler CSVs locais.
- Aqui é o job de atualização: quando TESOURO_ALLOW_NETWORK=1, baixa da API
  e sobrescreve os CSVs (mesmo que já existam).
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from config import (
    ALLOW_NETWORK,
    FOCUS_BASE_URL,
    FOCUS_TOP5_ANUAIS_URL,
    FOCUS_MENSAIS_URL,
    FOCUS_CACHE_DIR,
    FOCUS_CACHE_FILE,
    FOCUS_TOP5_CACHE_FILE,
    FOCUS_MENSAIS_CACHE_FILE,
)
from utils import _get_with_retry
from escrita_atomica import salvar_csv_atomico


def _fmt_max_date(df: pd.DataFrame) -> str:
    try:
        if df is None or df.empty or "Data" not in df.columns:
            return "sem data"
        d = pd.to_datetime(df["Data"], errors="coerce").max()
        if pd.isna(d):
            return "sem data"
        return pd.to_datetime(d).strftime("%d/%m/%Y")
    except Exception:
        return "sem data"


def _baixar_focus_anuais() -> pd.DataFrame:
    # baseCalculo=0 é a base do boletim semanal (quem respondeu nos
    # últimos 30 dias); baseCalculo=1 é só quem respondeu nos últimos
    # 5 dias úteis. Sem o filtro vinham as duas medianas por dia e o
    # leitor pegava a última linha do arquivo = base de 5 dias, que
    # diverge do boletim oficial (auditoria 21/12/2026).
    url = (
        f"{FOCUS_BASE_URL}"
        "?$top=50000"
        "&$orderby=Data%20desc"
        "&$format=json"
        "&$filter=baseCalculo%20eq%200"
        # DesvioPadrao/numeroRespondentes: dispersão entre os
        # economistas (incerteza da mediana). Mínimo/máximo ficam
        # fora: extremo é uma projeção isolada, não medida de acordo.
        "&$select=Indicador,IndicadorDetalhe,Data,DataReferencia,Mediana,"
        "DesvioPadrao,numeroRespondentes,baseCalculo"
    )
    resp = _get_with_retry(url, timeout=60)
    dados = resp.json().get("value", [])
    df = pd.DataFrame(dados)
    if "Data" in df.columns:
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
    return df


def _baixar_focus_top5() -> pd.DataFrame:
    url = (
        f"{FOCUS_TOP5_ANUAIS_URL}"
        "?$top=50000"
        "&$orderby=Data%20desc"
        "&$format=json"
        # tipoCalculo distingue Top5 curto/médio/longo prazo (C/M/L);
        # sem a coluna vinham 3 medianas por dia sem identificação.
        "&$select=Indicador,Data,DataReferencia,Mediana,tipoCalculo"
    )
    resp = _get_with_retry(url, timeout=60)
    dados = resp.json().get("value", [])
    df = pd.DataFrame(dados)
    if "Data" in df.columns:
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
    return df


def _baixar_focus_mensais() -> pd.DataFrame:
    url = f"{FOCUS_MENSAIS_URL}?$format=json&$top=50000"
    resp = _get_with_retry(url, timeout=60)
    dados = resp.json().get("value", [])
    df = pd.DataFrame(dados)
    if "Data" in df.columns:
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
    if "DataReferencia" in df.columns:
        df["DataReferencia"] = pd.to_datetime(df["DataReferencia"], errors="coerce")
    return df


def _ler_csv_se_existir(path) -> Optional[pd.DataFrame]:
    try:
        if path.exists() and path.stat().st_size > 0:
            df = pd.read_csv(path)
            if "Data" in df.columns:
                df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
            return df
    except Exception:
        return None
    return None


def _salvar_sem_regressao(df: pd.DataFrame, path, rotulo: str) -> None:
    """Resposta vazia/sem data ou que termina antes do cache nunca
    sobrescreve a última base boa do Focus."""
    if df is None or df.empty or "Data" not in df.columns:
        raise RuntimeError(
            f"Focus {rotulo}: resposta vazia/sem coluna Data; "
            "cache preservado.")
    novo_max = pd.to_datetime(df["Data"], errors="coerce").max()
    if pd.isna(novo_max):
        raise RuntimeError(
            f"Focus {rotulo}: resposta sem data válida; cache preservado.")
    cache = _ler_csv_se_existir(path)
    if cache is not None and not cache.empty and "Data" in cache.columns:
        cache_max = pd.to_datetime(cache["Data"], errors="coerce").max()
        if pd.notna(cache_max) and novo_max < cache_max:
            raise RuntimeError(
                f"Focus {rotulo}: resposta termina em "
                f"{novo_max:%d/%m/%Y}, antes do cache "
                f"({cache_max:%d/%m/%Y}); cache preservado.")
    salvar_csv_atomico(df, path, index=False)


def atualizar_cache_focus() -> None:
    """Atualiza (ou reporta) os caches do Focus.

    - Com rede habilitada (TESOURO_ALLOW_NETWORK=1): baixa e sobrescreve CSVs.
    - Sem rede: não tenta baixar; apenas reporta o estado atual dos CSVs.
    """
    FOCUS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    if not ALLOW_NETWORK:
        print("[FOCUS] Rede desabilitada; mantendo CSVs atuais.")
        df_anuais = _ler_csv_se_existir(FOCUS_CACHE_FILE)
        df_top5 = _ler_csv_se_existir(FOCUS_TOP5_CACHE_FILE)
        df_mens = _ler_csv_se_existir(FOCUS_MENSAIS_CACHE_FILE)
        print(f" - Anuais: {FOCUS_CACHE_FILE} | max(Data)={_fmt_max_date(df_anuais) if df_anuais is not None else 'sem arquivo'}")
        print(f" - Top5:   {FOCUS_TOP5_CACHE_FILE} | max(Data)={_fmt_max_date(df_top5) if df_top5 is not None else 'sem arquivo'}")
        print(f" - Mensais:{FOCUS_MENSAIS_CACHE_FILE} | max(Data)={_fmt_max_date(df_mens) if df_mens is not None else 'sem arquivo'}")
        return

    print("[FOCUS] Atualizando cache do Focus (anuais + Top5 + Mensais)...")

    df_anuais = _baixar_focus_anuais()
    _salvar_sem_regressao(df_anuais, FOCUS_CACHE_FILE, "anuais")
    print(f" - Anuais salvos em: {FOCUS_CACHE_FILE} ({len(df_anuais)} linhas | max(Data)={_fmt_max_date(df_anuais)})")

    df_top5 = _baixar_focus_top5()
    _salvar_sem_regressao(df_top5, FOCUS_TOP5_CACHE_FILE, "Top5")
    print(f" - Top5 salvos em:   {FOCUS_TOP5_CACHE_FILE} ({len(df_top5)} linhas | max(Data)={_fmt_max_date(df_top5)})")

    df_mens = _baixar_focus_mensais()
    _salvar_sem_regressao(df_mens, FOCUS_MENSAIS_CACHE_FILE, "mensais")
    print(f" - Mensais salvos em:{FOCUS_MENSAIS_CACHE_FILE} ({len(df_mens)} linhas | max(Data)={_fmt_max_date(df_mens)})")

    print("[FOCUS] Pronto: cache do Focus atualizado em data/expectativas.")


if __name__ == "__main__":
    atualizar_cache_focus()
