# ipca_ibge.py
# -*- coding: utf-8 -*-

import logging
from pathlib import Path
from datetime import datetime

import pandas as pd
import requests
from escrita_atomica import salvar_csv_atomico

logger = logging.getLogger(__name__)

# Tabela/variável IPCA no SIDRA
IBGE_TABELA_IPCA = 1737
IBGE_VARIAVEL_IPCA = 63   # variação mensal (%)
IBGE_NIVEL_BRASIL = "n1/all"

# IPCA-15
IBGE_TABELA_IPCA15 = 3065
IBGE_VARIAVEL_IPCA15 = 355

# Caminho do CSV que o painel vai usar
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
DATA_PRECOS_DIR = DATA_DIR / "precos"
IPCA_MENSAL_CSV = DATA_PRECOS_DIR / "ipca_mensal_ibge.csv"
IPCA15_MENSAL_CSV = DATA_PRECOS_DIR / "ipca15_mensal_ibge.csv"
IPCA_GRUPOS_CSV = DATA_PRECOS_DIR / "ipca_grupos_ibge.csv"

# IPCA por grupo (o que puxou o mês): tabela 7060 do SIDRA traz, para
# o índice geral e os 9 grupos, variação mensal (63) e peso mensal
# (66), classificação 315 nível 1. Contribuição do grupo em p.p. =
# variação × peso/100 — a conta que o IBGE publica como impacto.
# Conferido em 23/12/2026 contra o índice geral nos últimos 13 meses:
# soma das contribuições difere do IPCA do mês por no máximo
# 0,005 p.p. (arredondamento da variação a 2 casas) e os pesos somam
# 100. Custo zero, mesma via oficial das séries acima.
IBGE_TABELA_IPCA_GRUPOS = 7060
IBGE_VARIAVEL_PESO = 66
IBGE_CLASSIFICACAO_GRUPOS = 315
IPCA_GERAL_CODIGO = "7169"
IPCA_GRUPOS = {
    "7170": "Alimentação e bebidas",
    "7445": "Habitação",
    "7486": "Artigos de residência",
    "7558": "Vestuário",
    "7625": "Transportes",
    "7660": "Saúde e cuidados pessoais",
    "7712": "Despesas pessoais",
    "7766": "Educação",
    "7786": "Comunicação",
}
# Tolerância da soma: variação publicada com 2 casas gera até
# ~0,005 p.p. de resíduo medido; 0,02 pega grupo trocado/faltante
# sem reprovar arredondamento.
TOLERANCIA_SOMA_PP = 0.02


def _parse_periodo(p: str) -> pd.Timestamp:
    """
    Converte período do SIDRA em datetime.
    Exemplos:
    - '202510' -> 2025-10-01
    - '2025-10' ou '2025-10-01' -> parse automático
    """
    p = str(p).strip()
    if len(p) == 6 and p.isdigit():
        ano = int(p[:4])
        mes = int(p[4:])
        return datetime(ano, mes, 1)
    try:
        return pd.to_datetime(p)
    except Exception:
        return pd.NaT


# SGS/BCB republica o mesmo índice (conferido contra o cache em
# 23/12/2026: 433 out/26 0,14 nov/26 0,36; 7478 dez/26 0,67).
SGS_IPCA = 433
SGS_IPCA15 = 7478


def _df_de_linhas(periodos_valores) -> pd.DataFrame:
    df = pd.DataFrame(periodos_valores, columns=["data", "valor"])
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    return (df.dropna().sort_values("data")
            .drop_duplicates("data", keep="last").reset_index(drop=True))


def _baixar_com_fallback(nome, tabela, variavel, codigo_sgs, baixar_sidra):
    """SIDRA -> servicodados (mesmo IBGE) -> SGS/BCB. Falha de todas
    sobe nomeando cada via; fallback usado fica registrado."""
    erros = []
    try:
        return baixar_sidra()
    except Exception as exc:  # noqa: BLE001 - tenta a próxima via oficial
        erros.append(f"SIDRA: {exc}")
    from ibge_fallback import (baixar_agregado_ibge, baixar_serie_sgs,
                               registrar_aviso)
    try:
        linhas = baixar_agregado_ibge(tabela, [variavel], periodos=60)
        df = _df_de_linhas(
            [(_parse_periodo(l["periodo"]), l["valor"])
             for l in linhas[str(variavel)]])
        if len(df) < 24:
            raise ValueError(f"servicodados {nome}: só {len(df)} meses")
        registrar_aviso(
            f"{nome}: SIDRA falhou ({erros[0]}); série veio do "
            f"servicodados.ibge.gov.br (API oficial do IBGE).")
        return df
    except Exception as exc:  # noqa: BLE001
        erros.append(f"servicodados: {exc}")
    try:
        df = baixar_serie_sgs(codigo_sgs, meses=61).tail(60) \
            .reset_index(drop=True)
        if len(df) < 24:
            raise ValueError(f"SGS {codigo_sgs}: só {len(df)} meses")
        registrar_aviso(
            f"{nome}: SIDRA e servicodados falharam; série veio do "
            f"SGS/BCB {codigo_sgs} (republicação oficial do índice).")
        return df
    except Exception as exc:  # noqa: BLE001
        erros.append(f"SGS {codigo_sgs}: {exc}")
    raise RuntimeError(f"{nome}: todas as vias oficiais falharam — "
                       + " | ".join(erros))


def _validar_e_salvar(df, caminho, nome):
    """Anti-vazio/regressão: resposta pior que o cache não substitui
    a última base boa (antes gravava direto)."""
    if df is None or len(df) < 24:
        raise RuntimeError(f"{nome}: série curta/vazia; cache preservado.")
    if caminho.exists() and caminho.stat().st_size > 0:
        try:
            ref_cache = pd.to_datetime(
                pd.read_csv(caminho, usecols=["data"])["data"],
                errors="coerce").max()
        except Exception:
            ref_cache = pd.NaT
        if pd.notna(ref_cache) and df["data"].max() < ref_cache:
            raise RuntimeError(
                f"{nome}: resposta termina em {df['data'].max():%m/%Y}, "
                f"antes do cache ({ref_cache:%m/%Y}); cache preservado.")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(df, caminho, index=False, encoding="utf-8")
    return df


def _baixar_ipca_sidra() -> pd.DataFrame:
    """
    Baixa o IPCA mensal (%), últimos 60 meses, direto do SIDRA.
    Retorna DataFrame com colunas ['data', 'valor'].
    """
    url = (
        f"https://apisidra.ibge.gov.br/values/"
        f"t/{IBGE_TABELA_IPCA}/{IBGE_NIVEL_BRASIL}/v/{IBGE_VARIAVEL_IPCA}/p/last60"
    )

    from http_teto import get_com_teto
    resp = get_com_teto(url, teto_total_s=15.0, tentativas=2)
    resp.raise_for_status()
    dados = resp.json()

    if not dados:
        raise ValueError("SIDRA (IPCA) retornou lista vazia.")

    header = dados[0]
    linhas = dados[1:]
    df = pd.DataFrame(linhas)

    # Descobre coluna de período (mais robusto)
    col_periodo = None
    for col in df.columns:
        titulo = str(header.get(col, "")).lower()
        if any(
            p in titulo
            for p in ["mês (código)", "mes (código)", "mês", "mes", "período", "periodo"]
        ):
            col_periodo = col
            break

    if col_periodo is None:
        if "D3C" in df.columns:
            col_periodo = "D3C"
        elif "D2C" in df.columns:
            col_periodo = "D2C"
        else:
            col_periodo = df.columns[0]

    col_valor = "V"  # coluna padrão de valor no SIDRA

    df["data"] = df[col_periodo].apply(_parse_periodo)
    df["valor"] = pd.to_numeric(
        df[col_valor].astype(str).str.replace(",", "."),
        errors="coerce",
    )

    df = (
        df[["data", "valor"]]
        .dropna()
        .sort_values("data")
        .drop_duplicates(subset=["data"], keep="last")
        .reset_index(drop=True)
    )
    return df


def _baixar_ipca15_sidra() -> pd.DataFrame:
    """Baixa o IPCA-15 mensal (%), últimos 60 meses, direto do SIDRA."""
    url = (
        f"https://apisidra.ibge.gov.br/values/"
        f"t/{IBGE_TABELA_IPCA15}/{IBGE_NIVEL_BRASIL}/v/{IBGE_VARIAVEL_IPCA15}/p/last60"
    )

    from http_teto import get_com_teto
    resp = get_com_teto(url, teto_total_s=15.0, tentativas=2)
    resp.raise_for_status()
    dados = resp.json()

    if not dados:
        raise ValueError("SIDRA (IPCA-15) retornou lista vazia.")

    header = dados[0]
    linhas = dados[1:]
    df = pd.DataFrame(linhas)

    col_periodo = None
    for col in df.columns:
        titulo = str(header.get(col, "")).lower()
        if any(
            p in titulo
            for p in ["mês (código)", "mes (código)", "mês", "mes", "período", "periodo"]
        ):
            col_periodo = col
            break

    if col_periodo is None:
        if "D3C" in df.columns:
            col_periodo = "D3C"
        elif "D2C" in df.columns:
            col_periodo = "D2C"
        else:
            col_periodo = df.columns[0]

    col_valor = "V"

    df["data"] = df[col_periodo].apply(_parse_periodo)
    df["valor"] = pd.to_numeric(
        df[col_valor].astype(str).str.replace(",", "."),
        errors="coerce",
    )

    df = (
        df[["data", "valor"]]
        .dropna()
        .sort_values("data")
        .drop_duplicates(subset=["data"], keep="last")
        .reset_index(drop=True)
    )
    return df


def baixar_ipca_mensal_ultimos_anos() -> pd.DataFrame:
    return _baixar_com_fallback(
        "IPCA", IBGE_TABELA_IPCA, IBGE_VARIAVEL_IPCA, SGS_IPCA,
        _baixar_ipca_sidra)


def baixar_ipca15_mensal_ultimos_anos() -> pd.DataFrame:
    return _baixar_com_fallback(
        "IPCA-15", IBGE_TABELA_IPCA15, IBGE_VARIAVEL_IPCA15, SGS_IPCA15,
        _baixar_ipca15_sidra)


def atualizar_ipca_mensal_csv() -> pd.DataFrame:
    """
    Baixa IPCA mensal do SIDRA e grava em:
      data/precos/ipca_mensal_ibge.csv

    Esse CSV é o que o indicadores_macro_br.py vai ler no modo offline-first.
    """
    df = _validar_e_salvar(baixar_ipca_mensal_ultimos_anos(),
                           IPCA_MENSAL_CSV, "IPCA")

    logger.info(
        "CSV do IPCA mensal atualizado: %d linhas em %s",
        len(df),
        IPCA_MENSAL_CSV,
    )

    # logzinho no console pra sanity check
    ultimo = df.iloc[-1]
    print(
        f"Último mês IPCA: {ultimo['data'].strftime('%m/%Y')} | "
        f"variação: {ultimo['valor']:.2f}%"
    )

    return df


def atualizar_ipca15_mensal_csv() -> pd.DataFrame:
    """Baixa IPCA-15 mensal do SIDRA e grava em data/precos/ipca15_mensal_ibge.csv."""
    df = _validar_e_salvar(baixar_ipca15_mensal_ultimos_anos(),
                           IPCA15_MENSAL_CSV, "IPCA-15")

    logger.info(
        "CSV do IPCA-15 mensal atualizado: %d linhas em %s",
        len(df),
        IPCA15_MENSAL_CSV,
    )

    ultimo = df.iloc[-1]
    print(
        f"Último mês IPCA-15: {ultimo['data'].strftime('%m/%Y')} | "
        f"variação: {ultimo['valor']:.2f}%"
    )

    return df


def _montar_grupos(registros) -> pd.DataFrame:
    """Registros (periodo, codigo, variavel, valor) -> CSV longo.

    Uma linha por mês × grupo (+ índice geral, contribuição vazia
    para ninguém somar o total junto com as partes). Mês incompleto
    (grupo ou peso faltando) sai inteiro: composição parcial
    publicada como se fosse o mês é pior que mês nenhum.
    """
    valores = {}
    for periodo, codigo, variavel, valor in registros:
        if codigo != IPCA_GERAL_CODIGO and codigo not in IPCA_GRUPOS:
            continue
        valores.setdefault((periodo, codigo), {})[str(variavel)] = valor
    linhas = []
    for (periodo, codigo), par in sorted(valores.items()):
        if "63" not in par or "66" not in par:
            continue
        variacao, peso = float(par["63"]), float(par["66"])
        linhas.append({
            "data": _parse_periodo(periodo),
            "codigo": codigo,
            "grupo": ("Índice geral" if codigo == IPCA_GERAL_CODIGO
                      else IPCA_GRUPOS[codigo]),
            "variacao_pct": variacao,
            "peso_pct": peso,
            "contribuicao_pp": (None if codigo == IPCA_GERAL_CODIGO
                                else variacao * peso / 100.0),
        })
    df = pd.DataFrame(linhas)
    if df.empty:
        raise ValueError("IPCA por grupo: nenhum registro aproveitável.")
    completos = [data for data, bloco in df.groupby("data")
                 if set(bloco["codigo"]) == {IPCA_GERAL_CODIGO, *IPCA_GRUPOS}]
    df = df[df["data"].isin(completos)]
    if df.empty:
        raise ValueError("IPCA por grupo: nenhum mês com os 9 grupos.")
    return (df.sort_values(["data", "codigo"])
              .reset_index(drop=True))


def _baixar_grupos_sidra() -> pd.DataFrame:
    codigos = ",".join([IPCA_GERAL_CODIGO, *IPCA_GRUPOS])
    url = (
        f"https://apisidra.ibge.gov.br/values/"
        f"t/{IBGE_TABELA_IPCA_GRUPOS}/{IBGE_NIVEL_BRASIL}"
        f"/v/{IBGE_VARIAVEL_IPCA},{IBGE_VARIAVEL_PESO}/p/last13"
        f"/c{IBGE_CLASSIFICACAO_GRUPOS}/{codigos}"
    )
    from http_teto import get_com_teto
    resp = get_com_teto(url, teto_total_s=20.0, tentativas=2)
    resp.raise_for_status()
    dados = resp.json()
    if not dados or len(dados) < 2:
        raise ValueError("SIDRA (IPCA por grupo) retornou vazio.")
    header = dados[0]
    coluna = {}
    for col, titulo in header.items():
        titulo = str(titulo).lower()
        if titulo.startswith("variável (código)"):
            coluna["variavel"] = col
        elif titulo.startswith("mês (código)"):
            coluna["periodo"] = col
        elif "geral, grupo" in titulo and "(código)" in titulo:
            coluna["codigo"] = col
    if len(coluna) < 3:
        raise ValueError(f"SIDRA (IPCA por grupo): cabeçalho inesperado {header}")
    registros = []
    for linha in dados[1:]:
        try:
            valor = float(str(linha["V"]).replace(",", "."))
        except (KeyError, TypeError, ValueError):
            continue
        registros.append((str(linha[coluna["periodo"]]),
                          str(linha[coluna["codigo"]]),
                          str(linha[coluna["variavel"]]), valor))
    return _montar_grupos(registros)


def _baixar_grupos_servicodados() -> pd.DataFrame:
    from ibge_fallback import baixar_agregado_ibge
    codigos = ",".join([IPCA_GERAL_CODIGO, *IPCA_GRUPOS])
    linhas = baixar_agregado_ibge(
        IBGE_TABELA_IPCA_GRUPOS,
        [IBGE_VARIAVEL_IPCA, IBGE_VARIAVEL_PESO], periodos=13,
        classificacao=f"{IBGE_CLASSIFICACAO_GRUPOS}[{codigos}]")
    registros = [(l["periodo"], l["categoria"], variavel, l["valor"])
                 for variavel, itens in linhas.items() for l in itens]
    return _montar_grupos(registros)


def baixar_ipca_grupos() -> pd.DataFrame:
    """SIDRA -> servicodados (mesmo IBGE). Sem via BCB: o SGS não
    republica peso por grupo conferido aqui — sem inventar código,
    a falha das duas vias sobe nomeada e o cache fica."""
    erros = []
    try:
        return _baixar_grupos_sidra()
    except Exception as exc:  # noqa: BLE001 - tenta a outra via oficial
        erros.append(f"SIDRA: {exc}")
    try:
        df = _baixar_grupos_servicodados()
    except Exception as exc:  # noqa: BLE001
        erros.append(f"servicodados: {exc}")
        raise RuntimeError(
            "IPCA por grupo: vias oficiais falharam — " + " | ".join(erros))
    from ibge_fallback import registrar_aviso
    registrar_aviso(
        f"IPCA por grupo: SIDRA falhou ({erros[0]}); grupos vieram do "
        f"servicodados.ibge.gov.br (API oficial do IBGE).")
    return df


def _validar_e_salvar_grupos(df, caminho=IPCA_GRUPOS_CSV):
    """Anti-parcial/regressão, no padrão das séries acima: a soma das
    contribuições do último mês tem que fechar com o índice geral e
    os pesos somarem 100; resposta pior que o cache não substitui a
    última base boa."""
    if df is None or df.empty:
        raise RuntimeError("IPCA por grupo: resposta vazia; cache preservado.")
    ultimo = df["data"].max()
    bloco = df[df["data"] == ultimo]
    grupos = bloco[bloco["codigo"] != IPCA_GERAL_CODIGO]
    geral = bloco[bloco["codigo"] == IPCA_GERAL_CODIGO]
    if len(grupos) != len(IPCA_GRUPOS) or len(geral) != 1:
        raise RuntimeError(
            f"IPCA por grupo: {ultimo:%m/%Y} incompleto "
            f"({len(grupos)} grupos); cache preservado.")
    soma_pesos = float(grupos["peso_pct"].sum())
    soma_contrib = float(grupos["contribuicao_pp"].sum())
    total = float(geral.iloc[0]["variacao_pct"])
    if abs(soma_pesos - 100.0) > 0.5:
        raise RuntimeError(
            f"IPCA por grupo: pesos somam {soma_pesos:.2f} em "
            f"{ultimo:%m/%Y}, não 100; cache preservado.")
    if abs(soma_contrib - total) > TOLERANCIA_SOMA_PP:
        raise RuntimeError(
            f"IPCA por grupo: contribuições somam {soma_contrib:+.3f} p.p. "
            f"contra IPCA de {total:+.2f}% em {ultimo:%m/%Y}; "
            f"cache preservado.")
    if caminho.exists() and caminho.stat().st_size > 0:
        try:
            ref_cache = pd.to_datetime(
                pd.read_csv(caminho, usecols=["data"])["data"],
                errors="coerce").max()
        except Exception:
            ref_cache = pd.NaT
        if pd.notna(ref_cache) and ultimo < ref_cache:
            raise RuntimeError(
                f"IPCA por grupo: resposta termina em {ultimo:%m/%Y}, "
                f"antes do cache ({ref_cache:%m/%Y}); cache preservado.")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    salvar_csv_atomico(df, caminho, index=False, encoding="utf-8")
    return df


def atualizar_ipca_grupos_csv() -> pd.DataFrame:
    """Baixa a contribuição por grupo e grava
    data/precos/ipca_grupos_ibge.csv (13 meses × 9 grupos + geral)."""
    df = _validar_e_salvar_grupos(baixar_ipca_grupos())
    ultimo = df["data"].max()
    bloco = df[(df["data"] == ultimo)
               & (df["codigo"] != IPCA_GERAL_CODIGO)]
    maior = bloco.loc[bloco["contribuicao_pp"].abs().idxmax()]
    print(f"IPCA por grupo {ultimo:%m/%Y}: maior contribuição "
          f"{maior['grupo']} {maior['contribuicao_pp']:+.2f} p.p. "
          f"({len(df)} linhas).")
    return df


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    atualizar_ipca_mensal_csv()
