from __future__ import annotations

import re
import unicodedata
from typing import Optional

import pandas as pd


def _normalizar(texto: object) -> str:
    bruto = "" if texto is None else str(texto)
    bruto = unicodedata.normalize("NFKD", bruto)
    return "".join(ch for ch in bruto if not unicodedata.combining(ch)).lower().strip()


_THEMES = (
    (
        "Inflação e juros",
        r"inflacao|ipca|igp|inpc|selic|copom|juros|banco central|focus|fomc|fed|bce|ecb|cpi|hicp",
    ),
    (
        "Atividade e crédito",
        r"pib|atividade|industria|producao|varejo|servicos|emprego|desemprego|salario|renda|credito|inadimpl",
    ),
    (
        "Fiscal e política econômica",
        r"fiscal|divida|deficit|superavit|imposto|tribut|tarifa|orcamento|arcabouco|exporta|importa|balanca|comerc",
    ),
    (
        "Mercados e cenário global",
        r"cambio|dolar|bolsa|ibovespa|petroleo|commodit|ouro|risco|ormuz|ira|china|eua|europa|sanções|sancoes",
    ),
)


def classify_news(title: object, summary: object = "") -> Optional[str]:
    titulo = _normalizar(title)
    for tema, padrao in _THEMES:
        if re.search(padrao, titulo):
            return tema
    return None


def clean_news_summary(value: object, max_chars: int = 220) -> str:
    texto = re.sub(r"\s+", " ", "" if value is None else str(value)).strip()
    boilerplate = (
        "A+ A- -->",
        "POR ENG ESP Menu",
        "Início Últimas Notícias",
        "Foto Agência Especial",
    )
    if any(marker.lower() in texto.lower() for marker in boilerplate):
        return ""
    texto = re.sub(r"^(Resumo|Agência Brasil)\s*[:\-]\s*", "", texto, flags=re.I)
    if len(texto) <= max_chars:
        return texto
    corte = texto[: max_chars + 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return corte + "…"


def why_news_matters(title: object, summary: object = "", scope: object = "") -> str:
    titulo = _normalizar(title)
    texto = _normalizar(f"{title} {summary}")
    if re.search(r"petroleo|ormuz|ira|commodit", titulo):
        return "Pode pressionar inflação global, câmbio e empresas ligadas a energia e commodities."
    if re.search(r"dolar|cambio|bolsa|ibovespa|risco|ouro", titulo):
        return "Sinaliza mudanças no apetite por risco, no fluxo estrangeiro e no custo de capital."
    if re.search(r"inflacao|ipca|inpc|igp|cpi|hicp", texto):
        return "Pode alterar a leitura de juros reais, renda disponível e duração da política monetária."
    if re.search(r"selic|copom|fomc|fed|bce|ecb|banco central|juros", texto):
        return "Pode mexer com a curva de juros, o custo de capital e a precificação dos ativos."
    if re.search(r"pib|atividade|industria|producao|varejo|servicos", texto):
        return "Atualiza a força do ciclo econômico e as perspectivas de lucros e qualidade do crédito."
    if re.search(r"emprego|desemprego|salario|renda", texto):
        return "Ajuda a avaliar consumo, inflação de serviços e capacidade de pagamento das famílias."
    if re.search(r"credito|inadimpl", texto):
        return "Afeta consumo, investimento, spreads e a percepção de risco das carteiras de crédito."
    if re.search(r"fiscal|divida|deficit|superavit|imposto|tribut|orcamento|arcabouco", texto):
        return "Pode mudar o prêmio fiscal, os juros longos e a confiança nos ativos brasileiros."
    if re.search(r"tarifa|exporta|importa|balanca|comerc", texto):
        return "Pode afetar crescimento, câmbio, margens empresariais e setores ligados ao comércio exterior."
    if re.search(r"petroleo|ormuz|ira|commodit", texto):
        return "Pode pressionar inflação global, câmbio e empresas ligadas a energia e commodities."
    if re.search(r"dolar|cambio|bolsa|ibovespa|risco|ouro", texto):
        return "Sinaliza mudanças no apetite por risco, no fluxo estrangeiro e no custo de capital."
    if _normalizar(scope) == "global":
        return "Pode alterar o ambiente externo para juros, câmbio e ativos de mercados emergentes."
    return "Ajuda a confirmar ou desafiar o cenário macroeconômico monitorado pelo painel."


def _relevance_score(title: str, summary: str, date: pd.Timestamp, today: pd.Timestamp) -> float:
    texto_titulo = _normalizar(title)
    texto = _normalizar(f"{title} {summary}")
    score = 0.0
    high_signal = (
        r"focus|ipca|inflacao|selic|copom|fomc|fed|bce|ecb|pib|"
        r"desemprego|emprego|credito|fiscal|divida|dolar|cambio|bolsa|ibovespa|petroleo"
    )
    medium_signal = r"juros|salario|renda|industria|varejo|servicos|tarifa|exporta|importa|commodit|ormuz"
    score += 4.0 * len(re.findall(high_signal, texto_titulo))
    score += 2.0 * len(re.findall(medium_signal, texto_titulo))
    score += 1.0 * len(re.findall(high_signal, texto))
    age = max(0, int((today.normalize() - date.normalize()).days))
    score += max(0, 7 - age) * 0.7
    return score


def prepare_editorial_news(
    df: pd.DataFrame,
    *,
    today: pd.Timestamp,
    days: int = 7,
) -> pd.DataFrame:
    columns = [
        "data", "titulo", "resumo", "link", "fonte", "escopo",
        "tema", "por_que_importa", "score",
    ]
    if df is None or df.empty or not {"data", "titulo"}.issubset(df.columns):
        return pd.DataFrame(columns=columns)

    out = df.copy()
    for col in ["resumo", "link", "fonte", "escopo"]:
        if col not in out.columns:
            out[col] = ""
        out[col] = out[col].fillna("").astype(str).str.strip()
    out["titulo"] = out["titulo"].fillna("").astype(str).str.strip()
    out["data"] = pd.to_datetime(out["data"], errors="coerce")
    inicio = pd.Timestamp(today).normalize() - pd.Timedelta(days=days)
    fim = pd.Timestamp(today).normalize() + pd.Timedelta(days=1)
    out = out[out["data"].notna() & out["data"].between(inicio, fim, inclusive="left")]
    out = out[out["titulo"].ne("")].copy()
    if out.empty:
        return pd.DataFrame(columns=columns)

    out["resumo"] = out["resumo"].map(clean_news_summary)
    out["tema"] = [classify_news(t, r) for t, r in zip(out["titulo"], out["resumo"])]
    out = out[out["tema"].notna()].copy()
    if out.empty:
        return pd.DataFrame(columns=columns)

    out["escopo"] = out["escopo"].map(lambda value: "Brasil" if "brasil" in _normalizar(value) else "Global")
    out["por_que_importa"] = [
        why_news_matters(t, r, e)
        for t, r, e in zip(out["titulo"], out["resumo"], out["escopo"])
    ]
    hoje = pd.Timestamp(today)
    out["score"] = [
        _relevance_score(t, r, d, hoje)
        for t, r, d in zip(out["titulo"], out["resumo"], out["data"])
    ]
    out["_title_key"] = out["titulo"].map(_normalizar)
    out = out.sort_values(["score", "data"], ascending=[False, False])
    out = out.drop_duplicates(subset=["_title_key"], keep="first")
    links_validos = out["link"].str.lower().str.startswith(("http://", "https://"))
    out = out[links_validos].copy()
    return out[columns].reset_index(drop=True)


def select_editorial_highlights(news: pd.DataFrame, limit: int = 3) -> pd.DataFrame:
    if news is None or news.empty:
        return pd.DataFrame(columns=[] if news is None else news.columns)
    ordered = news.sort_values(["score", "data"], ascending=[False, False])
    chosen: list[int] = []
    themes: set[str] = set()
    for idx, row in ordered.iterrows():
        theme = str(row.get("tema", ""))
        if theme and theme not in themes:
            chosen.append(idx)
            themes.add(theme)
        if len(chosen) >= limit:
            break
    if len(chosen) < limit:
        remaining = [idx for idx in ordered.index if idx not in chosen]
        chosen.extend(remaining[: limit - len(chosen)])
    return ordered.loc[chosen].reset_index(drop=True)


def parse_report_period(value: object) -> Optional[pd.Timestamp]:
    texto = _normalizar(value)
    if not texto:
        return None
    match = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", texto)
    if match:
        return pd.Timestamp(int(match.group(3)), int(match.group(2)), int(match.group(1)))
    match = re.search(r"(\d{1,2})/(\d{4})", texto)
    if match:
        return pd.Timestamp(int(match.group(2)), int(match.group(1)), 1)
    meses = {
        "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4,
        "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
        "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
    }
    for nome, numero in meses.items():
        match = re.search(rf"\b{nome}\b[^0-9]*(\d{{4}})", texto)
        if match:
            return pd.Timestamp(int(match.group(1)), numero, 1)
    try:
        parsed = pd.to_datetime(str(value), errors="coerce", dayfirst=True)
        return None if pd.isna(parsed) else pd.Timestamp(parsed).normalize()
    except Exception:
        return None


def report_freshness(value: object, *, today: pd.Timestamp) -> tuple[str, str]:
    period = parse_report_period(value)
    if period is None:
        return "indisponivel", "Período não verificado"
    days = max(0, int((pd.Timestamp(today).normalize() - period.normalize()).days))
    if days <= 60:
        return "atualizado", "Referência recente"
    if days <= 120:
        return "atencao", "Acompanhar nova edição"
    return "defasado", "Fora da janela editorial"
