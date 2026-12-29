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
        r"inflacao|inflation|consumer prices?|ipca|igp|inpc|selic|copom|juros|interest rates?|"
        r"policy rate|monetary policy|politica monetaria|banco central|central bank|focus|hicp|\b(?:fomc|fed|bce|ecb|cpi)\b",
    ),
    (
        "Atividade e crédito",
        r"pib|gdp|atividade|economic activity|growth|industria|industry|producao|production|varejo|retail|"
        r"servicos|services|emprego|employment|jobs|desemprego|desocupacao|unemployment|labor|labour|salario|wages?|"
        r"renda|income|credito|credit|inadimpl|delinquen",
    ),
    (
        "Fiscal e política econômica",
        r"fiscal(?:is)?\b|divida|debt|deficit|superavit|surplus|imposto|\btax(?:es)?\b|tribut(?:aria|ario|acao|os)\b|arrecadacao|receita federal|"
        r"tarifa(?:s)? (?:de importacao|sobre)|tarifaco|tariff|orcamento|budget|arcabouco|exportacao|exporta\b|\bexports?\b|importacao|importa\b|\bimports?\b|balanca|trade|comercio|comercial",
    ),
    (
        "Mercados e cenário global",
        r"cambio|exchange rate|dolar|dollar|ibovespa|petroleo|oil|commodit|ouro|gold|ormuz|risco pais|risco fiscal(?:is)?\b|"
        r"china|europa|europe|sanções|sancoes|sanctions|\bira\b|"
        r"\bbolsa\b.{0,50}\b(?:sobe|cai|fecha|avanca|recua|alta|queda)\b|"
        r"\b(?:sobe|cai|fecha|avanca|recua|alta|queda)\b.{0,50}\bbolsa\b|\bbolsa de valores\b|"
        r"\b(?:stocks?|equities|markets?)\b.{0,50}\b(?:rise|fall|rally|drop|gain|loss)\b|"
        r"\b(?:rise|fall|rally|drop|gain|loss)\b.{0,50}\b(?:stocks?|equities|markets?)\b",
    ),
)


def classify_news(title: object, summary: object = "") -> Optional[str]:
    titulo = _normalizar(title)
    if re.search(r"\b(?:dolar|dollar|cambio|exchange rate|ibovespa|petroleo|oil|commodit|ouro|gold)\b", titulo):
        return "Mercados e cenário global"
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
    # Boilerplate de feed (29/12: "The post ... appeared first on
    # InfoMoney" e crédito de foto do IBGE dentro do resumo).
    texto = re.sub(r"\s*The post .*? appeared first on [^.]+\.?", "",
                   texto, flags=re.I)
    texto = re.sub(r"^.*?Foto:\s*[^/]+/Agência Brasil\s*", "",
                   texto, flags=re.I)
    texto = texto.strip()
    if len(texto) <= max_chars:
        return texto
    corte = texto[: max_chars + 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return corte + "…"


def localize_official_news(title: object, summary: object, source: object) -> tuple[str, str]:
    """Localiza títulos recorrentes de fontes oficiais sem tradução por IA."""

    localized_title = "" if title is None else str(title).strip()
    localized_summary = "" if summary is None else str(summary).strip()
    source_key = _normalizar(source)

    if source_key == "banco central europeu":
        match = re.fullmatch(
            r"ECB wage tracker at ([0-9.,]+%) in Q([1-4]) (\d{4}), indicating stable negotiated wage pressures",
            localized_title,
            flags=re.I,
        )
        if match:
            rate, quarter, year = match.groups()
            localized_title = (
                f"Rastreador salarial do BCE aponta {rate.replace('.', ',')} no {quarter}º tri de {year} "
                "e estabilidade nas pressões salariais negociadas"
            )

    elif source_key == "banco da inglaterra":
        match = re.fullmatch(
            r"Bank Rate maintained at ([0-9.,]+%)\s*-\s*([A-Za-z]+) (\d{4}) Monetary Policy Summary and Minutes",
            localized_title,
            flags=re.I,
        )
        if match:
            rate, month, year = match.groups()
            months = {
                "january": "janeiro", "february": "fevereiro", "march": "março",
                "april": "abril", "may": "maio", "june": "junho", "july": "julho",
                "august": "agosto", "september": "setembro", "october": "outubro",
                "november": "novembro", "december": "dezembro",
            }
            month_pt = months.get(month.casefold(), month)
            localized_title = (
                f"Banco da Inglaterra mantém taxa básica em {rate.replace('.', ',')} — decisão de {month_pt} de {year}"
            )
        if localized_summary.casefold().startswith(
            "the bank of england’s monetary policy committee is responsible for making decisions about bank rate"
        ):
            localized_summary = (
                "O Comitê de Política Monetária do Banco da Inglaterra define a taxa básica de juros do país."
            )

    elif source_key == "banco do japao" and localized_title.casefold() == "statement on monetary policy":
        localized_title = "Banco do Japão divulga comunicado de política monetária"

    foreign_official_sources = {
        "federal reserve", "banco central europeu", "banco da inglaterra",
        "banco do japao", "banco do canada", "fmi", "bis", "ocde",
        "banco mundial",
    }

    def _looks_english(value: str) -> bool:
        normalized = _normalizar(value)
        markers = re.findall(
            r"\b(?:the|and|of|in|on|for|to|with|from|policy|inflation|rate|rates|"
            r"bank|central|keeps|unchanged|decision|reflects|shows|how|view|right|now|"
            r"market|economic|monetary|demand|supply|firms|scheduled|dates|meetings|"
            r"statement|growth|outlook|report|minutes)\b",
            normalized,
        )
        return len(markers) >= 2

    if source_key in foreign_official_sources and _looks_english(localized_title):
        topic = _normalizar(localized_title)
        source_label = str(source).strip() or "fonte oficial"
        if re.search(r"monetary policy|interest rates?|bank rate|meetings?|minutes|statement", topic):
            localized_title = f"Política monetária — {source_label}"
        elif re.search(r"inflation|prices?|wages?|demand|supply", topic):
            localized_title = f"Inflação e preços — {source_label}"
        elif re.search(r"growth|economic|activity|employment|jobs|outlook", topic):
            localized_title = f"Atividade econômica — {source_label}"
        else:
            localized_title = f"Atualização econômica — {source_label}"

    if source_key in foreign_official_sources and _looks_english(localized_summary):
        localized_summary = ""

    return localized_title, localized_summary


def why_news_matters(title: object, summary: object = "", scope: object = "") -> str:
    titulo = _normalizar(title)
    texto = _normalizar(f"{title} {summary}")
    if re.search(r"petroleo|oil|ormuz|ira|commodit", titulo):
        return "Pode pressionar inflação global, câmbio e empresas ligadas a energia e commodities."
    if re.search(r"dolar|dollar|cambio|exchange rate|ibovespa|risco|risk|ouro|gold|bolsa de valores", titulo):
        return "Sinaliza mudanças no apetite por risco, no fluxo estrangeiro e no custo de capital."
    if re.search(r"igp-m|igp-di|\bigp\b", texto):
        return ("Índice da FGV do atacado e dos aluguéis, não o IPCA da "
                "meta: mexe em reajuste indexado e é sinal de atacado "
                "pro Banco Central.")
    if re.search(r"salario minimo", texto):
        return ("Reajusta benefício do INSS e BPC (gasto público) e "
                "sustenta renda e consumo das famílias.")
    if re.search(r"inflacao|inflation|consumer prices?|ipca|inpc|cpi|hicp", texto):
        return "Pode alterar a leitura de juros reais, renda disponível e duração da política monetária."
    if re.search(r"selic|copom|banco central|central bank|juros|interest rates?|monetary policy|politica monetaria|\b(?:fomc|fed|bce|ecb)\b", texto):
        return "Pode mudar a trajetória da política monetária, a curva de juros e a precificação dos ativos."
    if re.search(r"pib|gdp|atividade|economic activity|growth|industria|industry|producao|production|varejo|retail|servicos|services", texto):
        return "Atualiza a força do ciclo econômico e as perspectivas de lucros e qualidade do crédito."
    if re.search(r"emprego|employment|jobs|desemprego|desocupacao|unemployment|labor|labour|salario|wages?|renda|income", texto):
        return "Ajuda a avaliar consumo, inflação de serviços e capacidade de pagamento das famílias."
    if re.search(r"credito|credit|inadimpl|delinquen", texto):
        return "Afeta consumo, investimento, spreads e a percepção de risco das carteiras de crédito."
    if re.search(r"fiscal(?:is)?\b|divida|debt|deficit|superavit|surplus|imposto|\btax(?:es)?\b|tribut(?:aria|ario|acao|os)\b|arrecadacao|receita federal|orcamento|budget|arcabouco", texto):
        return "Pode mudar o prêmio fiscal, os juros longos e a confiança nos ativos brasileiros."
    # importa/exporta com fronteira: "importância" não é comércio
    # exterior (Mpox, 22/12 noite).
    if re.search(r"tarifa(?:s)? (?:de importacao|sobre)|tarifaco|tariff|exportacao|exporta\b|exportam|\bexports?\b|"
                 r"importacao|importa\b|importam|\bimports?\b|balanca|trade|comerc", texto):
        return "Pode afetar crescimento, câmbio, margens empresariais e setores ligados ao comércio exterior."
    if re.search(r"petroleo|oil|ormuz|ira|commodit", texto):
        return "Pode pressionar inflação global, câmbio e empresas ligadas a energia e commodities."
    if re.search(r"dolar|dollar|cambio|exchange rate|ibovespa|risco|risk|ouro|gold|bolsa de valores", texto):
        return "Sinaliza mudanças no apetite por risco, no fluxo estrangeiro e no custo de capital."
    return "—"


_HIGH_SIGNAL = (
    r"focus|ipca|inflacao|inflation|selic|copom|monetary policy|politica monetaria|interest rates?|arrecadacao|"
    r"\b(?:fomc|fed|bce|ecb|cpi|gdp)\b|pib|growth|desemprego|desocupacao|unemployment|emprego|employment|"
    r"credito|credit|fiscal(?:is)?\b|divida|debt|dolar|dollar|cambio|exchange rate|ibovespa|petroleo|oil|"
    r"tribut(?:aria|ario|acao|os)\b|imposto|\btax(?:es)?\b|arcabouco|tesouro nacional|reforma tributaria"
)
_MEDIUM_SIGNAL = (
    r"juros|salario|wages?|renda|income|industria|industry|varejo|retail|servicos|services|"
    r"tarifaco|tarifa de importacao|tariff|commodit|ormuz|trade|"
    r"atividade|producao|exportacao|exporta\b|exportam|importacao|importa\b|importam|balanca comercial|deficit|superavit|orcamento|"
    # "China"/"Europa" sozinhos não são canal macro (22/12: "China
    # adverte EUA..." geopolítica sem impacto direto liderou a lista
    # só pelo nome do país + bônus Agência/frescor). País entra pelo
    # canal: tarifa, exportação, sanção, comércio, PMI, inflação.
    r"sancoes|sanctions|\bira\b|inadimpl|delinquen|igp|inpc|hicp|"
    r"banco central|central bank"
)
# Cultura/esporte/entretenimento: termo econômico acidental no título
# ("tributo a Nara Leão", "renda do show", "mercado da bola") não é macro.
# Só escapa se houver sinal econômico forte no próprio título
# (ex.: "governo anuncia imposto sobre streaming").
_NON_ECONOMIC_TITLE = (
    r"\btv\b|transmit|tributo a\b|homenag|show\b|filme|novela|cinema|teatro|festival|"
    r"cantor|cantora|musica|album|serie de tv|futebol|campeonato|torneio|olimpiad|"
    r"mercado da bola|gol\b|atleta|jogador|esporte|enfeite|natal\b|carnaval|"
    r"triplica em reais|perde forca em dolar|vale us\$.*natal"
)


def _content_relevance(title: str, summary: str, url: str = "") -> float:
    """Relevância macro/mercado do conteúdo, SEM bônus de fonte/frescor.

    É a porta de entrada: bônus de Agência Brasil/frescor só ordena
    entre notícias já relevantes, nunca faz uma irrelevante entrar
    (bug 20/12/2026: tributo cultural da Agência, de hoje, virou nº 1).
    """
    texto_titulo = _normalizar(title)
    texto = _normalizar(f"{title} {summary}")
    # Notícia de serviço/finança pessoal não é macro do assessor,
    # mesmo vindo da Agência Brasil de hoje (22/12: "Receita abre
    # consulta a lote da malha fina" e "Cartão de crédito ou débito
    # nas viagens de férias" na lista). Só escapa com fato macro
    # forte no título — "imposto de renda" sozinho não escapa.
    if re.search(
        r"malha fina|consulta a lote|restituicao do imposto|"
        r"lote da malha|cartao de credito ou debito|"
        r"viagens de ferias|vale mais a pena.*(viagem|ferias)|"
        r"dicas (de|para) (viagem|ferias|economizar)|"
        r"como (declarar|consultar).*imposto de renda|"
        # Finança pessoal/serviço (29/12: "13º salário: veja como
        # dividir..." e "Perdão de dívidas do MEI... quem tem
        # direito" na lista macro, categorizados como fiscal).
        r"13.? salario.*(dividir|como|veja|o que fazer)|"
        r"perdao de dividas.*mei|quem tem direito|"
        r"como (dividir|usar|investir|gastar) (o|seu|a) ",
        texto_titulo,
    ) and not re.search(
        r"selic|copom|ipca|inflacao|focus|fiscal(?:is)?\b|arcabouco|"
        r"arrecadacao|reforma tributaria|pib|divida publica",
        texto_titulo,
    ):
        return 0.0
    # Escape só com fato macro/política econômica forte no título;
    # "prêmio em dólar" em esporte não escapa.
    escape = (
        r"imposto|tribut(?:aria|ario|acao|os)\b|\btax(?:es)?\b|selic|copom|ipca|"
        r"inflacao|inflation|fiscal(?:is)?\b|divida|pib|focus|arrecadacao|credito|"
        r"emprego|desemprego|desocupacao|arcabouco|politica monetaria|monetary policy"
    )
    if re.search(_NON_ECONOMIC_TITLE, texto_titulo) and not re.search(
        escape, texto_titulo
    ):
        return 0.0
    # Branded content e fato corporativo solto sem canal macro no
    # título (leilão de empresa, resultado de companhia) não é
    # notícia macro, mesmo com "petróleo" no nome da empresa.
    # URL também denuncia: /branded-content/ e /esportes/futebol/
    # não viram macro porque o título cita dívida/déficit.
    if re.search(r"/(branded-content|esportes|futebol)/", str(url or "").lower()):
        return 0.0
    if re.search(
        r"branded[- ]content|conteudo patrocinado|publicidade|"
        r"informe publicitario|publieditorial",
        texto,
    ):
        return 0.0
    if re.search(
        r"leilao|vencem cargas|vence cargas|resultado do trimestre|"
        r"resultado da companhia|anuncia compra|anuncia aquisicao|"
        r"anuncia fusao",
        texto_titulo,
    ) and not re.search(
        r"selic|ipca|inflacao|juros|dolar|ibovespa|bolsa|divida|pib|"
        r"focus|fiscal(?:is)?\b|reforma tributaria|cambio",
        texto_titulo,
    ):
        return 0.0
    # Acordo tributário municipal/corporativo sem canal macro não é
    # notícia do assessor (22/12: "Terra Santa fecha acordo
    # tributário com desconto de 65% sobre dívida" na lista). Só
    # escapa com fato nacional no título (reforma, arrecadação
    # federal, arcabouço, fiscal).
    if re.search(
        r"acordo tributario|desconto de \d+% sobre (a )?divida|"
        r"prefeitura|camara municipal|divida municipal|"
        r"parcelamento de (divida|imposto) municipal",
        texto_titulo,
    ) and not re.search(
        r"reforma tributaria|arrecadacao federal|receita federal|"
        r"arcabouco|fiscal(?:is)?\b|selic|ipca|focus",
        texto_titulo,
    ):
        return 0.0
    # Saúde pública e fato corporativo de uma empresa só não têm
    # canal macro pro assessor (22/12 noite: Mpox/vacinação da
    # Agência no topo, Magalu alongando dívida, recuperação
    # judicial, rating de uma companhia, seguro de vida, promoção
    # com carta de crédito). Só escapa com fato macro forte no
    # título — "dívida"/"inflação"/"crédito" soltos não escapam.
    if re.search(
        r"mpox|vacinacao|vacina\b|doenca infecciosa|hospitalizad|"
        r"dengue|surto de|casos de (mpox|dengue|covid)|"
        r"alonga divida|recuperacao judicial|eleva notas|"
        r"avaliacao de credito d[aeo]|seguro de vida|"
        r"como participar da promocao|carta de credito em caso de|"
        r"share no varejo",
        texto_titulo,
    ) and not re.search(
        r"selic|copom|ipca|focus|fiscal(?:is)?\b|arcabouco|arrecadacao|"
        r"reforma tributaria|pib|divida publica|divida bruta",
        texto_titulo,
    ):
        return 0.0
    # Liveblog ("ao vivo") é página que se atualiza, não fato
    # fechado (23/12: "Ibovespa Hoje Ao Vivo: Confira..." na lista
    # do IPCA-15). Só escapa se o título já traz o fechamento.
    if re.search(r"\bao vivo\b|liveblog", texto_titulo) and not re.search(
        r"(fecha|fechou|encerra|encerrou).{0,40}(alta|baixa|queda|positivo|negativo)",
        texto_titulo,
    ):
        return 0.0
    # Fato de uma empresa só sem canal macro (23/12: Light perde na
    # Justiça, ação da CSN, Farmtech vira financeira) não é notícia
    # do assessor, mesmo citando tributo/Ibovespa/crédito. Só escapa
    # com fato nacional no título.
    if re.search(
        r"\bacao d[aeo] [a-z]|(perde|ganha|vence) na justica|"
        r"disputa sobre creditos tributarios|vira financeira|"
        r"vira banco\b|maior (baixa|alta) do ibovespa.{0,60}\bacao\b",
        texto_titulo,
    ) and not re.search(
        r"selic|copom|ipca|focus|fiscal(?:is)?\b|arcabouco|arrecadacao|"
        r"reforma tributaria|pib|divida publica|divida bruta",
        texto_titulo,
    ):
        return 0.0
    score = 4.0 * len(re.findall(_HIGH_SIGNAL, texto_titulo))
    score += 2.0 * len(re.findall(_MEDIUM_SIGNAL, texto_titulo))
    score += 1.0 * len(re.findall(_HIGH_SIGNAL, texto))
    return score


def _relevance_score(
    title: str,
    summary: str,
    date: pd.Timestamp,
    today: pd.Timestamp,
    source: str = "",
    url: str = "",
) -> float:
    # Ordenação entre relevantes: conteúdo + frescor + fonte preferida.
    score = _content_relevance(title, summary, url)
    age = max(0, int((today.normalize() - date.normalize()).days))
    # Frescor é TIER, não tempero (Wallace 22/12: fato de hoje no
    # topo, sempre): relevância de ontem não enterra fato fresco.
    # Bônus de fonte (+6) só desempata dentro do mesmo dia.
    score += {0: 16.0, 1: 2.0, 2: 0.0}.get(age, 0.0)
    # Dentro do dia, hora conta: fato das 9h não perde pra fato das
    # 3h só por relevância parecida.
    horas = max(0.0, (today - date).total_seconds() / 3600.0)
    score -= min(4.0, horas / 6.0)
    titulo_norm = _normalizar(title)
    # Liveblog ("ao vivo") é página que se atualiza, não fato: entra
    # embaixo de fato fechado do dia.
    if re.search(r"\bao vivo\b|liveblog", titulo_norm):
        score -= 8.0
    # Notícia de serviço (malha fina, lote de restituição) é utilidade
    # pro contribuinte, não canal macro do assessor: não lidera.
    if re.search(r"malha fina|lote (da|de) restitui|consulta a lote",
                 titulo_norm):
        score -= 14.0
    # Serviço ao consumidor ("qual vale mais a pena", cartão nas
    # férias) não é macro do assessor, mesmo com "crédito" no título.
    if re.search(r"vale mais a pena|viagens de ferias|cartao de credito ou debito",
                 titulo_norm):
        score -= 14.0
    source_key = _normalizar(source)
    if source_key == "agencia brasil":
        # Fonte principal (preferência do Wallace): complementar só entra
        # quando traz fato fresco/relevante que a Agência ainda não tem.
        score += 6.0
    elif source_key in {"ibge", "banco central do brasil"}:
        score += 2.5
    elif source_key in {
        "federal reserve",
        "banco central europeu",
        "fmi",
        "bis",
        "ocde",
        "banco mundial",
        "banco da inglaterra",
        "banco do japao",
        "banco do canada",
    }:
        score += 1.5
    return score


# Intraday de mercado ("dólar cai/sobe/recua", "Ibovespa sobe",
# "juros futuros oscilam") envelhece em horas: velho, ele contradiz
# o fechamento e não pode liderar nem se repetir na lista (22/12:
# três manchetes de dólar intraday de ontem, em direções opostas).
_INTRADAY_MERCADO = (
    r"(dolar|ibovespa|bolsa|juros futuros|dolar futuro).{0,60}"
    r"(sobe|cai|recua|avanca|fecha|oscila|vira|alta|queda|recuo)|"
    r"(sobe|cai|recua|avanca|fecha|oscila).{0,40}(dolar|ibovespa|bolsa)"
)


def _intraday_velho(titulo: str, data: pd.Timestamp,
                    agora: pd.Timestamp) -> bool:
    if not re.search(_INTRADAY_MERCADO, _normalizar(titulo)):
        return False
    if data.normalize() < agora.normalize():
        return True
    return (agora - data).total_seconds() > 6 * 3600


def _tema_repetido(titulo: str) -> str:
    """Chave de dedup temática: o mesmo fato jurídico em capítulos
    (STF/reforma tributária: destaque, 2 votos, homologação) entra
    uma vez, pelo item mais recente/relevante."""
    texto = _normalizar(titulo)
    if "reforma tributaria" in texto and re.search(
            r"\bstf\b|toffoli|dino|fux|plenario|supremo", texto):
        return "stf_reforma_tributaria"
    # Mesmo fato intraday em duas fontes ("dólar sobe" CNN +
    # InfoMoney no mesmo pregão) entra uma vez.
    if re.search(r"\bdolar\b", texto) and re.search(
            r"sobe|cai|recua|avanca|fecha|oscila", texto):
        return "dolar_intraday"
    if re.search(r"ibovespa (futuro|hoje)", texto):
        return "ibovespa_intraday"
    # Mesmo release em várias fontes (23/12: IPCA-15 de 0,67% em
    # InfoMoney, IBGE x2, CNN e Poder360 = 5 dos 12 itens): o fato
    # entra uma vez. Chave = indicador + número do título; ângulo
    # com outro número ("alimentos sobem 1,34% no IPCA-15") fica.
    # Número sem decimal também é release (29/12: "Desemprego cai
    # para 5%" Agência Brasil e "Desocupação cai para 5,0%" IBGE
    # entraram os dois — o regex exigia vírgula e os nomes do
    # indicador divergiam). Chave canônica: indicador + valor.
    numero = re.search(r"(\d+(?:,\d+)?)\s*%", texto)
    if numero:
        valor = f"{float(numero.group(1).replace(',', '.')):.2f}"
        if "ipca-15" in texto or "previa da inflacao" in texto:
            return f"release_ipca-15_{valor}"
        if "igp-m" in texto or "igp-di" in texto:
            return f"release_igp_{valor}"
        if any(t in texto for t in ("desemprego", "desocupacao",
                                    "pnad")):
            return f"release_desemprego_{valor}"
        for indicador in ("ipca", "pib"):
            if indicador in texto:
                return f"release_{indicador}_{valor}"
    return ""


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
    localized = [
        localize_official_news(title, summary, source)
        for title, summary, source in zip(out["titulo"], out["resumo"], out["fonte"])
    ]
    out["titulo"] = [item[0] for item in localized]
    out["resumo"] = [item[1] for item in localized]
    out["data"] = pd.to_datetime(out["data"], errors="coerce")
    # Base guarda Brasília tz-naive (naive NÃO é UTC: não converter).
    # Linha tz-aware (feed novo/cache) não pode derrubar a edição
    # inteira com TypeError de comparação (exportador capturava e
    # publicava zero notícias): converte só quem tem fuso.
    if getattr(out["data"].dtype, "tz", None) is not None:
        out["data"] = (out["data"].dt.tz_convert("America/Sao_Paulo")
                       .dt.tz_localize(None))
    elif out["data"].dtype == object:
        def _sem_fuso(valor):
            ts = pd.to_datetime(valor, errors="coerce")
            if pd.isna(ts):
                return pd.NaT
            ts = pd.Timestamp(ts)
            if ts.tz is not None:
                ts = ts.tz_convert("America/Sao_Paulo").tz_localize(None)
            return ts
        out["data"] = pd.to_datetime(out["data"].map(_sem_fuso),
                                     errors="coerce")
    inicio = pd.Timestamp(today).normalize() - pd.Timedelta(days=days)
    fim = pd.Timestamp(today).normalize() + pd.Timedelta(days=1)
    out = out[out["data"].notna() & out["data"].between(inicio, fim, inclusive="left")]
    out = out[out["titulo"].ne("")].copy()
    # Prévia vencida fora: título de espera ("o que esperar", "sai
    # hoje/amanhã", "à espera") de dia anterior já foi atropelado
    # pelo fato — republicar como espera é notícia velha disfarçada.
    _hoje_dia = pd.Timestamp(today).normalize()
    _previa = out["titulo"].map(lambda t: bool(re.search(
        r"o que esperar|a espera|aguarda|no radar|quando sair|"
        r"sai hoje|sai amanha|deve sair|antes da divulgacao",
        _normalizar(t))))
    out = out[~(_previa & (out["data"].dt.normalize() < _hoje_dia))].copy()
    if out.empty:
        return pd.DataFrame(columns=columns)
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
        _relevance_score(t, r, d, hoje, f, u)
        for t, r, d, f, u in zip(out["titulo"], out["resumo"], out["data"],
                                 out["fonte"], out["link"])
    ]
    # Porta de entrada é relevância de conteúdo (tema + sinal macro no
    # título/resumo). Bônus de fonte/frescor está no score de ordenação
    # e NÃO conta aqui: Agência Brasil de hoje sem tema econômico fica fora.
    relevancia = [
        _content_relevance(t, r, u)
        for t, r, u in zip(out["titulo"], out["resumo"], out["link"])
    ]
    out = out[[valor >= 2.0 for valor in relevancia]].copy()
    if out.empty:
        return pd.DataFrame(columns=columns)
    # Idade máxima pro topo: item de 2+ dias não lidera fato de
    # ontem/hoje (Irã de 20/12 na edição de 22/12 fica no fim, se
    # ficar). Intraday de mercado velho (>6h ou dia anterior) é
    # rebaixado e limitado a UM item, o mais recente — três
    # manchetes intraday contraditórias de ontem não são leitura.
    agora = hoje if (hoje.hour or hoje.minute) else \
        hoje.normalize() + pd.Timedelta(hours=23, minutes=59)
    idades = [(agora.normalize() - d.normalize()).days
              for d in out["data"]]
    velho_intraday = [_intraday_velho(t, d, agora)
                      for t, d in zip(out["titulo"], out["data"])]
    out["score"] = [
        score - (30.0 if velho else 0.0)
        - (20.0 + 5.0 * (idade - 2) if idade >= 2 else 0.0)
        for score, velho, idade in zip(out["score"], velho_intraday, idades)
    ]
    out["_velho_intraday"] = velho_intraday
    out["_tema_repetido"] = [_tema_repetido(t) for t in out["titulo"]]
    out["_title_key"] = out["titulo"].map(_normalizar)
    out = out.sort_values(["score", "data"], ascending=[False, False])
    out = out.drop_duplicates(subset=["_title_key"], keep="first")
    links_validos = out["link"].str.lower().str.startswith(("http://", "https://"))
    out = out[links_validos].copy()
    out = out.drop_duplicates(subset=["link"], keep="first")
    # Dedup temática POR TEMA (STF/reforma, dólar intraday, Ibovespa
    # intraday): fica um por tema, o mais recente; empate, o de
    # maior score (Agência tem bônus e tende a vencer).
    repetidos = out[out["_tema_repetido"].ne("")]
    if len(repetidos) > 1:
        # Release repetido: fica a fonte principal/oficial (Agência
        # Brasil > IBGE/BCB > complementar), não o título mais
        # "rico" do complementar. Capítulo jurídico/intraday: fica
        # o mais recente, como antes.
        def _prioridade(fonte):
            chave = _normalizar(fonte)
            if chave == "agencia brasil":
                return 3
            if chave in {"ibge", "banco central do brasil"}:
                return 2
            return 1
        repetidos = repetidos.assign(
            _prio=[_prioridade(f) if str(t).startswith("release_") else 0
                   for f, t in zip(repetidos["fonte"],
                                   repetidos["_tema_repetido"])])
        manter = repetidos.sort_values(
            ["_prio", "data", "score"], ascending=[False, False, False]) \
            .drop_duplicates(subset=["_tema_repetido"], keep="first").index
        out = out[(out["_tema_repetido"].eq(""))
                  | out.index.isin(manter)].copy()
    # Fato > expectativa no mesmo release: saiu o dado, a prévia do
    # mesmo indicador sai da lista (não compete com o fato).
    def _grupo_release(titulo):
        texto = _normalizar(titulo)
        for grupo, termos in (("ipca-15", ("ipca-15", "previa da inflacao")),
                              ("ipca", ("ipca",)), ("focus", ("focus",)),
                              ("copom", ("copom",))):
            if any(termo in texto for termo in termos):
                return grupo
        return ""
    def _eh_expectativa(titulo):
        return bool(re.search(
            r"o que esperar|a espera|aguarda|no radar|quando sair|"
            r"sai hoje|sai amanha|deve sair|antes da divulgacao|"
            r"expectativa para|mercado espera",
            _normalizar(titulo)))
    _grupos = out["titulo"].map(_grupo_release)
    _expect = out["titulo"].map(_eh_expectativa)
    _grupos_com_fato = set(_grupos[(_grupos != "") & (~_expect)])
    if _grupos_com_fato:
        out = out[~(_expect & _grupos.isin(_grupos_com_fato))].copy()
    # Intraday velho: no máximo um, o mais recente (o que mais se
    # aproxima do fechamento); os demais contradizem e saem.
    velhos = out[out["_velho_intraday"]]
    if len(velhos) > 1:
        manter = velhos.sort_values(
            ["data", "score"], ascending=[False, False]).index[:1]
        out = out[(~out["_velho_intraday"])
                  | out.index.isin(manter)].copy()
    out = out.sort_values(["score", "data"], ascending=[False, False])
    return out[columns].reset_index(drop=True)


def select_editorial_highlights(news: pd.DataFrame, limit: int = 3) -> pd.DataFrame:
    if news is None or news.empty or limit <= 0:
        return pd.DataFrame(columns=[] if news is None else news.columns)
    ordered = news.sort_values(["score", "data"], ascending=[False, False]).reset_index(drop=True)
    chosen, sources, themes, chosen_tokens = [], set(), set(), []
    remaining = list(ordered.index)
    stop = {"de", "da", "do", "das", "dos", "em", "no", "na", "a", "o", "e", "para", "com", "por", "que", "se", "ao", "as", "os", "um", "uma"}
    def tokens(idx):
        return {t for t in re.findall(r"[a-z0-9]+", _normalizar(ordered.loc[idx].get("titulo", ""))) if t not in stop and len(t) > 2}
    while remaining and len(chosen) < limit:
        def valor(idx):
            row = ordered.loc[idx]
            source = _normalizar(row.get("fonte", ""))
            theme = str(row.get("tema", ""))
            # Score manda; diversidade é só bônus pequeno (antes a
            # diversidade ignorava o score e puxava item fraco/velho).
            return float(row.get("score", 0) or 0) + (2.0 if source and source not in sources else 0.0) + (1.5 if theme not in themes else 0.0)
        picked = max(remaining, key=valor)
        remaining.remove(picked)
        tk = tokens(picked)
        # Mesmo fato de outra fonte: fica a primeira (Agência tem bônus).
        if any(tk and ct and len(tk & ct) / max(1, len(tk | ct)) > 0.5 for ct in chosen_tokens):
            continue
        chosen.append(picked)
        chosen_tokens.append(tk)
        sources.add(_normalizar(ordered.loc[picked].get("fonte", "")))
        themes.add(str(ordered.loc[picked].get("tema", "")))
    # Agência Brasil é a fonte principal ENTRE COMPARÁVEIS: se há
    # item dela no pool curado, do mesmo dia (ou da véspera) do fato
    # mais fresco e a até 6 pontos do último escolhido (o tamanho
    # do bônus dela), ele entra no lugar do último complementar —
    # edição com Agência coletada e zero Agência na tela não se
    # repete por ranking (22/12 noite). Fato fresco de hoje continua
    # vencendo Agência velha: comparável exige frescor parecido.
    def _eh_agencia(idx):
        return _normalizar(ordered.loc[idx].get("fonte", "")) == "agencia brasil"
    if chosen and not any(_eh_agencia(i) for i in chosen):
        datas = pd.to_datetime(ordered["data"], errors="coerce")
        fresco = datas.loc[chosen].max()
        piso = min(float(ordered.loc[i].get("score", 0) or 0)
                   for i in chosen)
        candidatos = [
            i for i in ordered.index
            if i not in chosen and _eh_agencia(i)
            and pd.notna(datas.loc[i]) and pd.notna(fresco)
            and datas.loc[i] >= fresco.normalize() - pd.Timedelta(days=1)
            and float(ordered.loc[i].get("score", 0) or 0) >= piso - 6.0
        ]
        if candidatos:
            melhor = max(candidatos,
                         key=lambda i: float(ordered.loc[i].get("score", 0) or 0))
            ultimo = min(chosen,
                         key=lambda i: float(ordered.loc[i].get("score", 0) or 0))
            chosen[chosen.index(ultimo)] = melhor
            chosen.sort(key=lambda i: -float(ordered.loc[i].get("score", 0) or 0))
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
