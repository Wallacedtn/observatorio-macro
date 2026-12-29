#!/usr/bin/env python3
"""Exportador do front novo (Caminho B) do Observatório Macro.

Lê somente ``data/`` já aprovado pela auditoria (``data/status_painel.json``)
e gera ``front/dados.json`` para o site estático. Sem rede, sem Streamlit,
determinístico para os mesmos arquivos e o mesmo relógio (``--agora``).

Regra de ouro (a mesma do painel atual): base fora da leitura aprovada
(estado != ``ok`` na auditoria vigente, via ``data_trust_lens``) vira
**ausência declarada** no JSON — seção vazia + entrada em ``ausencias`` —
nunca número velho disfarçado. A diferença para o Streamlit atual é que a
ausência é por base, não do site inteiro: o que está aprovado publica.

Nenhuma regra de negócio é reescrita aqui: regime/matriz/risco vêm de
``investment_lens``/``risk_lens``; abertura/overnight/régua/conversa de
``abertura_assessor``; curva/Focus/ticker de ``terminal_shell``; Tesouro/
CDI/IR de ``paineis_rodada2``; agenda de ``expectativas_focus`` +
``agenda_expectations``; notícias de ``conteudo_curadoria`` +
``content_lens``. Este arquivo só monta o retrato aprovado (``data``) que
essas funções já consomem e traduz a saída para o schema do front.

Uso (raiz do repo):  python exportar_front.py
Uso (cópia local):   python exportar_front.py --raiz fonte --saida front/dados.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from escrita_atomica import salvar_texto_atomico

TZ = ZoneInfo("America/Sao_Paulo")
AUSENTE = "—"
FORA = "fora da leitura aprovada"
# Tolerância de prazo do vértice ANBIMA: a grade anda de 126 em 126 DU e
# o último vértice usual é 2.394 DU (9,5a) para o "~10a". Além de um
# passo (0,5a) o vértice fica fora — renomear 8a/9a para 10a inventa dado.
TOLERANCIA_VERTICE_DU = 126
# Híbrido H (23/12/2026): janela sem sustentação é null, mas a
# chave sempre existe — o front não precisa adivinhar ausência.
JANELAS_NULAS = {"dia": None, "semana": None, "mes": None,
                 "mes_ant": None, "ano": None, "m12": None}


def _vertice_na_tolerancia(vertice) -> bool:
    """Vértice da curva está perto o bastante do prazo que o rótulo diz?"""
    if not vertice:
        return False
    du = _num(vertice.get("du"))
    anos = _num(vertice.get("years"))
    return (du is not None and anos is not None
            and abs(du - anos * 252) <= TOLERANCIA_VERTICE_DU)


def _modulos(raiz: Path):
    """Importa os módulos puros do repo (sem Streamlit, sem rede)."""
    raiz = str(raiz.resolve())
    if raiz not in sys.path:
        sys.path.insert(0, raiz)
    import abertura_assessor as abertura
    import agenda_expectations
    import conteudo_curadoria
    import content_lens
    import data_freshness
    import data_trust_lens
    import expectativas_focus
    import investment_lens
    import paineis_rodada2 as paineis
    import risk_lens
    import terminal_shell as term

    return locals()


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _round(value, casas=4):
    number = _num(value)
    return None if number is None else round(number, casas)


def _direcao(delta):
    number = _num(delta)
    if number is None:
        return "ausente"
    if abs(number) < 1e-9:
        return "estável"
    return "alta" if number > 0 else "queda"


def _sem_acento(texto: str) -> str:
    bruto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in bruto if not unicodedata.combining(c)).lower()


_MESES = ("jan", "fev", "mar", "abr", "mai", "jun",
          "jul", "ago", "set", "out", "nov", "dez")


def _mes_ano(stamp) -> str:
    return f"{_MESES[stamp.month - 1]}/{stamp.year}"


def _moeda(prefixo: str, valor, decimais: int, sufixo: str = "") -> str:
    """Moeda pt-BR com sinal antes do símbolo: "-R$ 35,9 bi".

    Prefixo + número assinado gerava "R$ -35,9 bi" e faixa
    "R$ -260,1 bi a R$ 111,2 bi" na face (21/12 23:57)."""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(numero):
        return "—"
    if round(numero, decimais) == 0:
        numero = 0.0
    texto = (f"{numero:,.{decimais}f}".replace(",", "X")
             .replace(".", ",").replace("X", ".") + sufixo)
    if texto.startswith("-"):
        return f"-{prefixo}{texto[1:]}"
    return f"{prefixo}{texto}"


# Família reprovada por Wallace (21/12 23:35/23:40) como argumento/
# frase pronta: levar até o vencimento e compliance do extrato.
# A varredura antiga só casava a ordem literal "extrato oscila" no
# app.js e no montador; a frase vazava do exportador/dados.json em
# variantes ("oscila no extrato", "extrato cai", "oscila antes do
# vencimento"). Caixa didática de mecanismo (selo "porque", curva,
# explicação de tile) não passa por esta trava — é explicação pro
# assessor, não argumento de venda.
_FRASE_REPROVADA = (
    "até o vencimento", "ate o vencimento", "antes do vencimento",
    "levar até", "ficar até", "carregar até", "extrato oscila",
    "oscila no extrato", "extrato cai", "oscilação do extrato",
    "oscila se a curva abrir", "se virar contra", "ótima operação",
    "sem compromisso", "sem pressa", "rapidinho",
    # Tom íntimo/informal reprovado por Wallace (22/12): cliente de
    # alta renda, abertura sóbria tipo "último dia antes do resultado
    # da inflação", nunca "topa decidir?".
    "topa", "bora", "fechou?", "beleza?", "valeu", "brigado",
    "tranquilo?", "suave", "manda ver", "a gente",
    # Focus do IPCA cheio atribuído à prévia sem ressalva também
    # vaza por esta forma ("mercado esperando 0,70%").
    "mercado esperando",
)

_FRASE_REPROVADA_RE = (
    # "pra" solto no montador ("pra te mostrar", "pra gente"): o
    # registro é "para". Regex com fronteira para não pegar
    # "prata"/"compra".
    r"\bpra\b",
)


def _frase_reprovada(texto: str) -> bool:
    junto = str(texto or "").lower()
    return any(b in junto for b in _FRASE_REPROVADA) or any(
        _re.search(padrao, junto) for padrao in _FRASE_REPROVADA_RE)


def _limpa_argumento(texto: str, fallback: str = "") -> str:
    """Argumento/evidência/gatilho de face com frase reprovada não
    entra: cai pro fallback aprovado, nunca pra compliance."""
    return fallback if _frase_reprovada(texto) else str(texto or "")


def _sem_jargao(texto: str) -> str:
    """Traduz o jargão interno que vaza dos módulos de leitura.

    Campo público não pode falar "carrego", "limiar da regra" ou
    "breakeven" sem explicar na hora — foi o feedback direto do usuário.
    """
    substituicoes = [
        ("limiar de carrego forte da regra: 10,00%", "patamar de dois dígitos"),
        ("limiar de pressão: 4,0%", "patamar de atenção do painel: 4,0%"),
        ("limiar de 10,00% da regra", "patamar de dois dígitos (10,00%)"),
        ("rumo ao limiar de 10,00%", "rumo a um dígito"),
        ("limiar de 10,00%", "patamar de dois dígitos (10,00%)"),
        ("abaixo de 10,00%", "abaixo de dois dígitos (10,00%)"),
        ("Selic ≥10,00%", "Selic em dois dígitos (≥10,00%)"),
        ("Selic <10,00%", "Selic abaixo de dois dígitos (<10,00%)"),
        ("com o inflação", "com a inflação"),
        ("limiares da regra", "patamares de atenção do painel"),
        ("limiares 20 (atenção) e 30 (medo alto)",
         "régua do VIX: 20 (atenção) e 30 (medo alto)"),
        ("com o breakeven da curva",
         "com a inflação que o mercado espera embutida nos preços"),
        ("com o breakeven", "com a inflação que o mercado espera"),
        ("do breakeven", "da inflação que o mercado espera"),
        ("o breakeven", "a inflação que o mercado espera"),
        ("breakeven da curva", "inflação que o mercado espera"),
        ("breakeven Fisher", "inflação que o mercado espera"),
        ("breakeven", "inflação que o mercado espera"),
        ("com o inflação", "com a inflação"),
        ("do inflação", "da inflação"),
        ("Spreads precisam compensar", "O prêmio pago precisa compensar"),
        ("spreads e a percepção", "o prêmio de risco e a percepção"),
        ("taxa de desconto", "taxa usada para trazer o futuro a valor de hoje"),
        ("duration seletiva", "prazo longo com cautela"),
        ("carrego forte", "juro alto por mais tempo"),
        ("Carrego forte", "Juro alto por mais tempo"),
        ("carrego de renda fixa", "rendimento da renda fixa"),
        ("carrego continua trabalhando", "rendimento continua entrando"),
        ("carrego trabalhando", "rendimento entrando"),
        ("o carrego", "o rendimento"),
        ("carrego", "rendimento"),
        ("ex-ante", "esperado"),
        ("ex-post", "já realizado"),
        ("stance", "leitura"),
        ("Elevado se", "Piora se"),
        ("Alivia se", "Melhora se"),
    ]
    out = str(texto or "")
    for antes, depois in substituicoes:
        out = out.replace(antes, depois)
    # Sinal antes da moeda também em texto vindo de outro módulo.
    out = _re.sub(r"\b(R\$|US\$)\s*-\s*", r"-\1 ", out) \
        if "_re" in globals() else out
    return out


# Mesma régua de agenda_releases._ESSENCIAIS_BR / verificar_dados:
# agenda parcial sem IPCA/IPCA-15 e Copom futuros não publica, mesmo
# que a auditoria gravada ainda diga ok (CSV trocado depois dela).
_ESSENCIAIS_BR = (
    ("IBGE", "IBGE: IPCA/IPCA-15",
     ("ipca", "preços ao consumidor amplo",
      "precos ao consumidor amplo"), 60),
    ("BCB", "BCB: Copom", ("copom",), 90),
)


def _faltam_essenciais_br(raw, hoje, pd) -> list:
    if raw is None or raw.empty or not {"data", "evento", "fonte"} \
            <= set(raw.columns):
        return [rotulo for _, rotulo, _, _ in _ESSENCIAIS_BR]
    datas = pd.to_datetime(raw["data"], errors="coerce").dt.normalize()
    eventos = raw["evento"].fillna("").astype(str).str.lower()
    fontes = raw["fonte"].fillna("").astype(str)
    inicio = pd.Timestamp(hoje).normalize()
    faltam = []
    for fonte, rotulo, termos, horizonte in _ESSENCIAIS_BR:
        casa = eventos.str.contains("|".join(termos), regex=True)
        if fonte == "IBGE":  # IPCA-E não é o IPCA da grade
            casa &= ~eventos.str.contains(r"ipca-e|especial", regex=True)
        tem = bool(((fontes == fonte) & casa
                    & datas.between(
                        inicio, inicio + pd.Timedelta(days=horizonte),
                        inclusive="both")).any())
        if not tem:
            faltam.append(rotulo)
    return faltam


def agenda_porque(evento: str, regiao: str = "") -> str:
    """Por que o evento importa, em linguagem simples (regra por tema)."""
    texto = _sem_acento(evento)
    fora = _sem_acento(regiao) not in ("", "br", "brasil")
    if "focus" in texto:
        base = ("Mostra para onde os economistas revisaram IPCA, Selic, "
                "PIB e câmbio; revisão de IPCA/Selic para cima costuma "
                "pressionar taxa longa e dólar.")
    elif "ata" in texto and ("fomc" in texto or "fed" in texto):
        base = ("Não é decisão nova: é o registro da reunião do Fed. O que "
                "mexe no preço é o tom sobre o próximo passo do juro "
                "americano — chega aqui pelo dólar e pelo juro longo.")
    elif "ata" in texto and ("copom" in texto or "banco central" in texto):
        base = ("Não é decisão nova: é o registro da reunião do Copom. O "
                "que mexe no preço é o tom sobre os próximos passos da "
                "Selic — e a curva inteira repricifica.")
    elif "copom" in texto or ("selic" in texto and "focus" not in texto):
        base = ("É a decisão da taxa básica: muda o rendimento do "
                "pós-fixado daqui para frente e a expectativa embutida "
                "nos prefixados, na bolsa e no câmbio.")
    elif "igp" in texto:
        # IGP-M/DI/10 (FGV): atacado pesa mais que o varejo; corrige
        # aluguel e contrato. Não é o IPCA da meta nem corrige IPCA+.
        base = ("É o índice da FGV, puxado pelo preço no atacado e usado "
                "em reajuste de aluguel e contrato. Acima do "
                "esperado, o reajuste "
                "indexado fica maior e o sinal de atacado reforça a "
                "cautela com a Selic; abaixo, alivia esse canal.")
    elif "ipca-15" in texto or "ipca 15" in texto:
        base = ("É a prévia do IPCA do mês, não o número final: acima do "
                "esperado, o Banco Central demora a baixar a Selic; "
                "abaixo, abre espaço para corte mais cedo — e a curva "
                "repricifica antes do IPCA cheio.")
    elif "inpc" in texto:
        base = ("É a inflação da cesta de menor renda (IBGE), que reajusta "
                "benefício e salário. O canal é "
                "renda e gasto público, não a decisão direta da Selic.")
    elif "hicp" in texto or (fora and "inflacao" in texto
                             and "europa" in _sem_acento(regiao)):
        base = ("É a inflação ao consumidor da zona do euro (HICP), a "
                "régua do Banco Central Europeu. "
                "Acima do esperado, o BCE demora a aliviar e o juro "
                "global pressiona dólar e curva aqui.")
    elif "cpi" in texto or (fora and "inflacao" in texto):
        base = ("É a inflação ao consumidor dos EUA (CPI), a régua "
                "do Fed. Acima do esperado, o Fed demora "
                "a cortar e dólar e juro americano pressionam o Brasil.")
    elif "precos ao produtor" in texto or "ppi" in texto:
        base = ("É preço na porta da fábrica, que antecede a inflação ao "
                "consumidor — não é inflação ao consumidor. Subindo, "
                "segura o alívio do juro lá fora; cedendo, reduz a "
                "pressão futura.")
    elif "ipca" in texto or "inflacao" in texto:
        base = ("É o IPCA, a inflação oficial que a meta do Banco Central "
                "persegue e que corrige o IPCA+: acima do esperado, o "
                "Banco Central demora a baixar a Selic; abaixo, abre "
                "espaço para corte mais cedo — e isso precifica "
                "pré-fixado, IPCA+, bolsa e câmbio.")
    elif "renda e gastos" in texto or "pce" in texto:
        base = ("Renda e consumo das famílias nos EUA, com o PCE núcleo: "
                "é a inflação de serviços que o Fed mais acompanha. "
                "Forte, segura o corte lá fora e pressiona dólar e "
                "juro longo aqui.")
    elif "credito" in texto:
        base = ("Crédito caro ou inadimplência subindo pesa no consumo "
                "e no risco de quem emprestou: prêmio de crédito privado "
                "precisa compensar mais.")
    elif any(t in texto for t in ("politica monetaria", "bce", "ecb",
                                  "fomc", "fed", "banco central")):
        base = ("Decisão de juros lá fora muda o custo global do dinheiro "
                "e o fluxo para emergentes: chega aqui pelo dólar e pelo "
                "juro longo.")
    elif any(t in texto for t in ("comercio internacional", "balanca",
                                  "conta corrente", "exporta")):
        base = ("Fluxo de comércio e de dólares: superávit maior tende a "
                "segurar o câmbio; deterioração pressiona.")
    elif "pmi" in texto and "china" in _sem_acento(regiao):
        base = ("Atividade da China: forte, sustenta demanda por minério "
                "e exportação brasileira (Vale, bolsa e real); fraca, "
                "pesa nos três. Acima de 50 expande, abaixo contrai.")
    elif any(t in texto for t in ("pib", "gdp", "ibc", "pmi", "industrial",
                                  "industria", "producao", "atividade")):
        base = (("Mede o ritmo da economia lá fora: forte sustenta "
                 "apetite por risco e exportação brasileira, mas pode "
                 "segurar o juro de lá alto; fraca faz o contrário."
                 if fora else
                 "Mede o ritmo da economia: atividade forte sustenta "
                 "lucro das empresas e pode manter a Selic alta; "
                 "fraqueza prolongada faz o contrário."))
    elif any(t in texto for t in ("desemprego", "emprego", "trabalho", "caged", "pnad")):
        base = (("Emprego lá fora muda a pressa do banco central de lá "
                 "em cortar o juro: mercado de trabalho forte segura "
                 "o juro alto e pressiona dólar e curva aqui."
                 if fora else
                 "Emprego sustenta renda e consumo — e pressiona preço "
                 "de serviços; é peça central para o IPCA e para o "
                 "lucro de varejo e bancos."))
    elif "servicos" in texto or "pms" in texto:
        base = ("Serviços são o maior setor da economia e o que mais "
                "pressiona a inflação persistente: volume forte sustenta "
                "renda e segura a Selic; fraco, o contrário.")
    elif any(t in texto for t in ("varejo", "consumo", "renda", "gastos")):
        base = (("Consumo das famílias lá fora: forte sustenta atividade "
                 "e segura o alívio do juro de lá; fraco alivia o juro "
                 "global e o dólar aqui."
                 if fora else
                 "Mostra a força do consumo das famílias, que puxa "
                 "receita de varejo e serviços e ajuda a ler a "
                 "inflação de serviços."))
    elif "credito" in texto or "inadimpl" in texto:
        base = ("Crédito e atraso mostram se famílias e empresas estão "
                "pagando: piora aperta consumo e lucro de quem empresta.")
    elif any(t in texto for t in ("fiscal", "fiscais", "divida", "primario")):
        base = ("Conta pública mexe com a confiança: dívida subindo rápido "
                "faz o mercado cobrar juro maior pelo prazo longo e "
                "pressiona o câmbio.")
    else:
        base = ("Divulgação oficial acompanhada pelo mercado: o que mexe "
                "no preço é a surpresa em relação ao que já está "
                "precificado, não o número sozinho.")
    # Canal pra cá uma vez: se a frase já diz o canal (dólar/curva
    # aqui, exportação brasileira), o sufixo genérico é redundância.
    if fora and "lá fora" not in base and "aqui" not in base \
            and "brasileir" not in base:
        base += (" É dado de fora: o canal para o Brasil é dólar, fluxo e "
                 "juro global.")
    return base


def agenda_cenario(evento: str, regiao: str = "", impacto: str = "",
                   expectativa_curta: str = "",
                   anterior_curto: str = "") -> dict:
    """Cenário acima/abaixo de evento FUTURO de alto impacto (23/12).

    Curto, condicional e do indicador: mecanismo e consequência para
    o Brasil/cliente, sem prometer direção de preço como certeza e
    sem repetir o fato que manchete/subtítulo já dizem. A base é
    declarada: consenso, projeção de casa (rotulada), referência de
    outra série (rotulada) ou, sem consenso público, o anterior como
    comparável. Espelho no front (cenarioAgenda) para JSON antigo.
    """
    if "alto" not in _sem_acento(impacto):
        return {}
    texto = _sem_acento(evento)
    fora = _sem_acento(regiao) not in ("", "br", "brasil")
    esp = _sem_acento(expectativa_curta)
    if esp.startswith("sem consenso") or esp.startswith("sem numero") \
            or not esp:
        base = "anterior" if anterior_curto else "sem_base"
    elif "projecao" in esp:
        base = "projecao"
    elif esp.startswith("referencia") or "focus" in esp:
        base = "referencia"
    else:
        base = "consenso"
    rotulo_acima, rotulo_abaixo = "", ""

    def par(acima, abaixo):
        return {"acima": acima, "abaixo": abaixo, "base": base,
                "rotulo_acima": rotulo_acima,
                "rotulo_abaixo": rotulo_abaixo}

    # Ata não tem número: o cenário é o tom, não acima/abaixo.
    if "ata do fomc" in texto or ("ata" in texto and "fomc" in texto):
        rotulo_acima, rotulo_abaixo = "Tom duro", "Tom brando"
        return par(
            "Fed sinalizando juro alto por mais tempo tende a manter "
            "dólar e juro americano pressionados; aqui, real e juro "
            "longo sentem primeiro",
            "Fed mais perto de cortar tende a aliviar dólar e juro "
            "americano; aqui, abre espaço para a curva fechar e quem "
            "travou taxa ganhar na marcação")
    if "ata" in texto and ("copom" in texto or "banco central" in texto):
        rotulo_acima, rotulo_abaixo = "Tom duro", "Tom brando"
        return par(
            "Banco Central preocupado com inflação segura a Selic "
            "alta por mais tempo: pós-fixado segue rendendo perto da Selic e a "
            "curva tende a abrir",
            "Banco Central mais confortável abre espaço para corte "
            "mais cedo: a curva tende a fechar e quem travou taxa "
            "ganha na marcação")
    if "copom" in texto or ("selic" in texto and "focus" not in texto):
        return par(
            "Selic maior ou tom mais duro que o esperado mantém o "
            "pós-fixado pagando o juro alto por mais tempo; a curva "
            "tende a abrir e o pré longo perde na marcação",
            "Corte ou tom mais brando que o esperado tende a fechar "
            "a curva: quem travou taxa ganha na marcação, e o "
            "pós-fixado passa a render menos daqui para frente")
    if "focus" in texto:
        return par(
            "Revisão de inflação e Selic para cima segura o corte "
            "esperado e tende a abrir a curva",
            "Revisão para baixo abre espaço para corte mais cedo e "
            "tende a fechar a curva")
    # Inflação: canal é o banco central do dado, não genérico.
    if "igp" in texto:
        return par(
            "Reajuste de aluguel e contrato indexado tende a ficar maior e o "
            "sinal de preço no atacado reforça a cautela do Banco "
            "Central com a Selic",
            "Reajuste indexado menor e menos pressão de atacado "
            "aliviam um canal de inflação que o Banco Central "
            "acompanha")
    if not fora and ("ipca" in texto or "inpc" in texto
                     or "inflacao" in texto):
        return par(
            "O Banco Central demora mais a baixar a Selic: a curva "
            "tende a abrir, o pré longo perde na marcação e o "
            "pós-fixado segue pagando o juro alto",
            "Abre espaço para corte da Selic mais cedo: a curva "
            "tende a fechar e quem travou taxa ganha na marcação; "
            "no mês, o IPCA+ corrige menos")
    if "renda e gastos" in texto or "pce" in texto or "cpi" in texto \
            or (fora and "inflacao" in texto and "eua" in _sem_acento(regiao)):
        return par(
            "Inflação de serviços americana forte faz o Fed demorar "
            "a cortar: juro americano e dólar tendem a subir, "
            "pressionando real e juro longo aqui",
            "Inflação americana mais fraca alivia juro americano e "
            "dólar; aqui, abre espaço para a curva fechar")
    if "hicp" in texto or (fora and "inflacao" in texto):
        return par(
            "O Banco Central Europeu demora a aliviar: euro e juro "
            "global mais pressionados pesam no apetite por risco e "
            "no dólar aqui",
            "Inflação europeia mais fraca alivia o juro global e o "
            "apetite por risco; o canal para cá é dólar e fluxo")
    if "precos ao produtor" in texto or "ppi" in texto:
        return par(
            "Preço na fábrica subindo antecede inflação ao "
            "consumidor e segura o alívio do juro lá fora; aqui, "
            "dólar e juro longo sentem",
            "Preço na fábrica cedendo reduz a pressão futura sobre "
            "a inflação ao consumidor e o juro lá fora")
    # Fiscal: "acima" é pior (déficit maior), rótulo diz isso.
    if "estatisticas fiscais" in texto:
        rotulo_acima = "Pior que o esperado"
        rotulo_abaixo = "Melhor que o esperado"
        return par(
            "Dívida bruta/primário do setor público piores que o "
            "contexto confirmam a trajetória da dívida: prêmio do "
            "prazo longo tende a subir e o pré longo perde na "
            "marcação",
            "Dívida/primário melhores que o contexto aliviam a "
            "trajetória: prêmio do prazo longo tende a cair e quem "
            "travou taxa longa ganha na marcação")
    if any(t in texto for t in ("primario", "fiscal", "fiscais", "divida",
                                "resultado do governo")):
        rotulo_acima = "Pior que o esperado"
        rotulo_abaixo = "Melhor que o esperado"
        return par(
            "Déficit maior ou dívida subindo mais rápido faz o "
            "investidor cobrar prêmio maior pelo prazo longo: a "
            "curva tende a abrir, o dólar fica pressionado e o pré "
            "longo perde na marcação",
            "Conta melhor que o esperado alivia o prêmio fiscal: a "
            "curva tende a fechar e quem travou taxa longa ganha "
            "na marcação")
    # Trabalho no Brasil: desemprego e Caged têm sinais opostos.
    if not fora and ("desemprego" in texto or "pnad" in texto):
        return par(
            "Desemprego maior esfria renda e consumo e alivia a "
            "inflação de serviços, abrindo espaço para a Selic "
            "cair; o outro lado é varejo e banco com cliente mais "
            "apertado",
            "Desemprego menor é emprego forte: sustenta renda, "
            "consumo e inflação de serviços, e segura o corte da "
            "Selic")
    if "caged" in texto or (not fora and "emprego formal" in texto):
        return par(
            "Mais vagas formais sustentam renda e consumo e a "
            "inflação de serviços, segurando o corte da Selic",
            "Menos vagas esfriam renda e consumo e aliviam a "
            "inflação de serviços, abrindo espaço para a Selic "
            "cair")
    if fora and ("desemprego" in texto or "payroll" in texto
                 or "emprego" in texto):
        return par(
            "Mercado de trabalho fraco lá fora aproxima corte de "
            "juro do banco central de lá e tende a aliviar dólar "
            "e juro global aqui",
            "Emprego forte lá fora segura o juro de lá alto por "
            "mais tempo e tende a pressionar dólar e juro longo "
            "aqui")
    if "pmi" in texto and "china" in _sem_acento(regiao + evento):
        return par(
            "Atividade chinesa mais forte sustenta demanda por "
            "minério e exportação brasileira: ajuda Vale, bolsa e "
            "real",
            "Atividade chinesa fraca pesa em minério e exportação: "
            "Vale e real sentem primeiro")
    if "pmi" in texto:
        return par(
            "Atividade expandindo sustenta lucro e apetite por "
            "risco; o canal para cá é dólar e fluxo",
            "Atividade contraindo pesa em lucro e apetite por "
            "risco; o canal para cá é dólar e fluxo")
    if not fora and any(t in texto for t in ("servicos", "pms")):
        return par(
            "Serviço forte é o que mais pressiona a inflação "
            "persistente: segura a Selic alta por mais tempo",
            "Serviço fraco alivia a inflação persistente e abre "
            "espaço para a Selic cair, mas pesa em renda e lucro")
    if not fora and any(t in texto for t in ("varejo", "pmc")):
        return par(
            "Consumo forte sustenta varejo e arrecadação, mas "
            "também a inflação de serviços que segura a Selic",
            "Consumo fraco alivia a pressão de preço e abre "
            "espaço para a Selic cair, mas pesa em varejo e "
            "crédito")
    if not fora and any(t in texto for t in ("industria", "pim")):
        return par(
            "Indústria reagindo sustenta emprego e lucro do setor; "
            "sozinha, não muda a Selic — o conjunto da atividade "
            "muda",
            "Indústria fraca confirma atividade esfriando e "
            "alivia a pressão para manter a Selic alta")
    if not fora and any(t in texto for t in ("ibc", "pib", "atividade")):
        return par(
            "Atividade forte sustenta lucro das empresas e "
            "arrecadação, mas segura o corte da Selic",
            "Atividade fraca abre espaço para a Selic cair e a "
            "curva fechar, mas pesa em lucro e arrecadação")
    if "credito" in texto or "inadimpl" in texto:
        return par(
            "Crédito mais caro ou atraso subindo pesa em consumo "
            "e no risco de quem emprestou: crédito privado precisa "
            "pagar prêmio maior para compensar",
            "Crédito e atraso cedendo aliviam consumo e o risco "
            "de quem emprestou; o prêmio do crédito privado tende "
            "a ficar menos exigente")
    if any(t in texto for t in ("comercio internacional", "balanca",
                                "conta corrente", "exporta")):
        return par(
            "Saldo externo maior é mais dólar entrando e tende a "
            "segurar o câmbio",
            "Saldo externo menor é menos dólar entrando e tende a "
            "pressionar o câmbio")
    if fora and any(t in texto for t in ("pib", "gdp", "industrial",
                                         "producao", "varejo",
                                         "consumo")):
        return par(
            "Atividade forte lá fora sustenta apetite por risco e "
            "exportação brasileira, mas pode segurar o juro de lá "
            "alto; o canal para cá é dólar e fluxo",
            "Atividade fraca lá fora pesa em apetite por risco e "
            "exportação; o canal para cá é dólar e fluxo")
    if any(t in texto for t in ("fomc", "fed", "bce", "ecb",
                                "politica monetaria")):
        return par(
            "Juro lá fora alto por mais tempo tende a manter "
            "dólar e juro global pressionados; aqui, real e juro "
            "longo sentem",
            "Alívio do juro lá fora tende a aliviar dólar e juro "
            "global; aqui, abre espaço para a curva fechar")
    # Alto sem regra própria: declara o canal, sem fingir leitura
    # do indicador que a base não sustenta.
    return par(
        "Surpresa para cima tende a mexer primeiro em juro e "
        "dólar, pelo canal do dado; o tamanho depende da distância "
        "para a base ao lado",
        "Surpresa para baixo tende a mexer primeiro em juro e "
        "dólar, pelo canal do dado; o tamanho depende da distância "
        "para a base ao lado")



# ------------------------------------------------ agenda pós-divulgação
# 23/12/2026: o IPCA-15 saiu às 09:00 e sumiu da agenda (prepare
# filtrava evento com hora passada; o consenso expirava no instante
# da divulgação), sem guardar resultado vs esperado/anterior, e a
# manchete seguia em "hoje sai". Regra: evento divulgado hoje fica
# (com resultado de fonte real ou ausência declarada), divulgado
# com resultado fica até 2 dias depois, e manchete/front migram
# para o enquadramento pós. Resultado só de base coletada ou
# curadoria datada com fonte — nunca inventado.
def _agenda_num(txt):
    import re as _re2
    if txt is None:
        return None
    if isinstance(txt, (int, float)):
        return float(txt)
    m = _re2.search(r"(-?\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\d+(?:,\d+)?)",
                    str(txt))
    if not m:
        return None
    try:
        return float(m.group(1).replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _agenda_surpresa(resultado_num, esperado_num, expectativa_curta=""):
    """(rótulo, diferença) resultado vs esperado comparável.

    Referência de outra série (Focus IPCA cheio na prévia) e "sem
    consenso" não geram surpresa. Tolerância de "em linha": menos de
    0,05 na unidade do dado (p.p. quando é %) — 0,67 vs 0,67 e 5,08
    vs 5,07 são em linha; 0,72 vs 0,67 já é acima.
    """
    esp_txt = _sem_acento(expectativa_curta)
    if resultado_num is None or esperado_num is None:
        return "", None
    if esp_txt.startswith("referencia") or "sem consenso" in esp_txt \
            or "focus ipca cheio" in esp_txt \
            or "focus fim de ano" in esp_txt:
        return "", None
    dif = round(float(resultado_num) - float(esperado_num), 10)
    if abs(dif) < 0.05:
        return "em linha com o esperado", dif
    return ("acima do esperado" if dif > 0 else "abaixo do esperado"), dif


def _agenda_leitura_pos(evento, regiao, surpresa):
    """Consequência curta do fato já divulgado, por tema."""
    texto = _sem_acento(evento)
    fora = _sem_acento(regiao) not in ("", "br", "brasil")
    if "igp" in texto and not fora:
        # Divulgado, o IGP-M não decide a Selic como o IPCA: o efeito
        # direto é reajuste indexado; o resto é sinal de atacado.
        if surpresa == "acima do esperado":
            return ("reajuste de aluguel e contrato indexado tende a "
                    "ficar maior e o sinal de atacado reforça a cautela "
                    "do Banco Central")
        if surpresa == "abaixo do esperado":
            return ("reajuste indexado menor e menos pressão de atacado "
                    "aliviam um canal de inflação — sem mudar sozinho "
                    "a leitura da Selic")
        return ("em linha: reajuste indexado sem surpresa e sem sinal "
                "novo de atacado")
    if "inpc" in texto and not fora:
        return ("reajusta benefício e salário da cesta de menor renda; "
                "sem decidir a Selic sozinho")
    if any(t in texto for t in ("hicp", "cpi")) or (
            fora and "inflacao" in texto):
        return ("inflação de fora já divulgada: o canal para cá é o "
                "juro do banco central de lá, o dólar e o fluxo — "
                "não a Selic diretamente")
    if "ipca" in texto and not fora:
        if surpresa == "acima do esperado":
            return ("segura o corte da Selic e a curva abre: pré "
                    "longo perde na marcação, pós-fixado segue "
                    "rendendo perto da Selic")
        if surpresa == "abaixo do esperado":
            return ("abre espaço para corte da Selic mais cedo: "
                    "quem travou taxa ganha na marcação")
        return ("não muda a leitura: sem alívio novo para a Selic "
                "cair, o pós-fixado segue rendendo perto da Selic")
    if "copom" in texto or ("selic" in texto and "focus" not in texto):
        return ("decisão já na mesa: o que precifica daqui é o tom "
                "sobre os próximos passos, não a taxa de hoje")
    if "pmi" in texto:
        return ("atividade já divulgada: acima de 50 expande, abaixo "
                "contrai — o canal aqui é minério, exportação e dólar"
                if fora else
                "atividade já divulgada: acima de 50 expande, abaixo "
                "contrai")
    if any(t in texto for t in ("desemprego", "pnad", "caged", "emprego")):
        return ("emprego já divulgado sustenta ou alivia a pressão de "
                "renda e serviços sobre a inflação e a Selic")
    if any(t in texto for t in ("renda e gastos", "pce")):
        return ("consumo e inflação de serviços dos EUA já divulgados: "
                "o canal para cá é juro americano e dólar")
    porque = agenda_porque(evento, regiao).split(". ")[0].strip()
    return porque[:1].lower() + porque[1:] if porque else ""


def _agenda_divulgado(data_fim, hora, agora):
    """True se o instante da divulgação (Brasília) já passou.

    Sem hora na fonte, só divulga quando o dia acaba — não se afirma
    "já saiu" de evento sem horário conhecido no próprio dia.
    """
    import pandas as _pd
    fim = _pd.Timestamp(data_fim).normalize()
    agora_ts = _pd.Timestamp(agora)
    if agora_ts.tzinfo is not None:
        agora_ts = agora_ts.tz_convert("America/Sao_Paulo").tz_localize(None)
    texto = str(hora or "").strip()
    if ":" in texto:
        try:
            hh, mm = (int(x) for x in texto.split(":")[:2])
            return fim + _pd.Timedelta(hours=hh, minutes=mm) <= agora_ts
        except ValueError:
            pass
    return fim < agora_ts.normalize()

_MOTIVO_PALAVRAS = [
    (("nikkei",), ("japao", "nikkei", "boj", "toquio")),
    (("kospi",), ("coreia", "kospi", "seul")),
    (("hang seng", "xangai"), ("china", "xangai", "hang seng", "pequim")),
    (("taiex",), ("taiwan", "taiex")),
    (("asx",), ("australia", "asx", "sidney")),
    (("stoxx", "dax", "ftse", "cac", "mib"),
     ("europa", "bce", "ecb", "eurozona", "alemanha", "reino unido",
      "franca", "italia")),
    (("s&p", "nasdaq", "dow"), ("fed", "fomc", "wall street", "eua",
                                "estados unidos", "s&p", "nasdaq")),
    (("vix",), ("volatilidade", "vix", "aversao a risco")),
    (("ust",), ("treasury", "treasuries", "fed", "fomc", "juros americanos",
                "juro americano")),
    (("brent", "wti", "petroleo"), ("petroleo", "oil", "opep", "opec",
                                    "brent", "wti")),
    (("ouro",), ("ouro", "gold")),
    (("eur/usd",), ("euro", "bce", "ecb")),
    (("gbp/usd",), ("libra", "banco da inglaterra", "bank of england")),
    (("usd/jpy",), ("iene", "japao", "boj")),
    (("usd/cny",), ("yuan", "china", "pequim")),
    (("minerio",), ("minerio", "vale", "china", "aco")),
    (("dxy",), ("dxy", "dolar global", "indice do dolar", "fed")),
]


def motivo_overnight(ativo: str, noticias: list[dict]) -> str:
    """Motivo só com notícia coletada citando a fonte; senão, ausência.

    Relação possível, nunca causa afirmada: a notícia é citada como
    contexto das fontes coletadas, não como explicação do movimento.
    """
    nome = _sem_acento(ativo)
    palavras: tuple = ()
    for chaves, termos in _MOTIVO_PALAVRAS:
        if any(chave in nome for chave in chaves):
            palavras = termos
            break
    if palavras:
        import re as _re_motivo

        def _casa(termo, texto):
            # Fronteira de palavra (mesma régua de por_que_hoje):
            # substring casava "fed" em "Receita Federal" (motivo
            # dos futuros/UST/DXY em 24/12), "ouro" em "Tesouro
            # Selic" e "aco" em "acordo" (minério).
            return bool(_re_motivo.search(
                r"(?<![a-z])" + _re_motivo.escape(termo) + r"(?![a-z])",
                texto))

        for noticia in noticias or []:
            texto = _sem_acento(
                f"{noticia.get('titulo', '')} {noticia.get('resumo', '')}")
            if any(_casa(termo, texto) for termo in palavras):
                return (f"Nas fontes coletadas: “{noticia.get('titulo', '')}” "
                        f"({noticia.get('fonte', 'fonte não identificada')}, "
                        f"{noticia.get('data', 'sem data')}) — contexto "
                        "possível, não causa confirmada do movimento.")
    return "sem motivo identificado nas fontes coletadas"


# ------------------------------------------------ "Por que hoje" (23/12)
# Wallace: notícia relevante que correlaciona o número do card com a
# informação — não só movimento forte, que é o caso mais urgente.
# No máximo uma por card, a mais relevante/recente; sem notícia que
# sustente, nada aparece (nunca inventar motivo). Expira em ~48h:
# notícia de anteontem não explica o número de hoje.
_PQ_TERMOS = [
    (("brent", "wti", "petroleo"),
     ("petroleo", "brent", "wti", "opep", "opec", "barril",
      "ira", "ormuz", "eia", "estoques de petroleo",
      "crude oil", "oil prices")),
    (("minerio",), ("minerio de ferro", "minerio", "vale", "aco na china",
                    "demanda da china")),
    (("vix",), ("vix", "aversao a risco", "fuga de risco",
                "volatilidade")),
    (("ust", "juro eua"), ("treasury", "treasuries", "juro americano",
                           "juros americanos", "fed", "fomc",
                           "banco central americano")),
    (("prefixada", "pre 10", "di futuro"),
     ("taxas dos dis", "juros futuros", "curva de juros", "ipca-15",
      "ipca", "previa da inflacao", "inflacao", "selic", "copom",
      "fiscal", "divida", "focus")),
    (("ipca+",), ("ipca-15", "ipca", "previa da inflacao",
                  "inflacao", "tesouro ipca", "juro real")),
    (("dolar", "ptax"), ("dolar", "cambio", "real se", "real cai",
                         "real sobe")),
    (("ibovespa", "ifix"), ("ibovespa", "bolsa", "acoes", "b3")),
    (("ouro",), ("ouro", "gold")),
    (("dxy",), ("dxy", "indice do dolar", "dolar global")),
]
# Limiar de movimento forte do dia (magnitude, não qualquer variação):
# % para preço/índice, p.p. para taxa. Forte exige coerência de
# direção entre notícia e movimento; relevante sem força exige o
# tema do card no título.
_PQ_FORTE = [("brent", 2.5), ("wti", 2.5), ("minerio", 2.5),
             ("vix", 8.0), ("ouro", 1.5), ("ibovespa", 1.2),
             ("ifix", 1.0), ("dolar", 0.8), ("dxy", 0.6),
             ("ust", 0.07), ("prefixada", 0.10), ("ipca+", 0.10),
             ("di futuro", 0.10)]
_PQ_SOBE = ("sobe", "subiu", "alta", "avanca", "avancou", "dispara",
            "disparou", "valoriza", "ganha", "pressiona para cima")
_PQ_CAI = ("cai", "caiu", "queda", "recua", "recuou", "desaba",
           "desabou", "perde", "pressiona para baixo", "alivia")
_PQ_CAUSA = ("apos", "com ", "por ", "diante", "devido", "em meio",
             "preocupa", "temor", "expectativa", "estoque", "oferta",
             "demanda", "dado", "resultado", "decisao", "anuncia",
             "sinaliza", "radar", "foco")


def por_que_hoje(ativo, variacao_dia, noticias, hoje):
    """Uma notícia que correlaciona o número com a informação, ou None.

    Relevância: termo do ativo/tema no título (forte) ou título+resumo
    com marcador de causa/contexto. Movimento forte do dia exige que
    a notícia não contradiga a direção. Resumo de uma linha é o
    próprio título da fonte — fiel, sem reescrita inventada.
    """
    nome = _sem_acento(ativo)
    termos = ()
    for chaves, ts in _PQ_TERMOS:
        if any(c in nome for c in chaves):
            termos = ts
            break
    if not termos or not noticias:
        return None
    # Sem movimento no dia não há "por que hoje" (29/12: DI com
    # 0 bp e a mesma manchete fiscal colada em 5 cards).
    if variacao_dia is not None and variacao_dia == 0:
        return None
    limiar = next((v for c, v in _PQ_FORTE if c in nome), 1.5)
    forte = variacao_dia is not None and abs(variacao_dia) >= limiar
    candidatos = []
    for n in noticias:
        publicado = str(n.get("publicado_em") or "")
        data_txt = str(n.get("data") or "")
        # Expira: só hoje ou ontem (edição regenera a cada rodada).
        datas_ok = {hoje.strftime("%d/%m/%Y")}
        from datetime import timedelta as _td
        datas_ok.add((hoje - _td(days=1)).strftime("%d/%m/%Y"))
        if data_txt not in datas_ok:
            continue
        titulo = _sem_acento(n.get("titulo"))
        texto = _sem_acento(f"{n.get('titulo','')} {n.get('resumo','')}")
        # Fronteira de palavra: "ações" dentro de "importações"
        # casava Ibovespa com notícia de indústria (23/12).
        def _casa(t, txt):
            return bool(_re.search(
                r"(?<![a-z])" + _re.escape(t) + r"(?![a-z])", txt))
        no_titulo = any(_casa(t, titulo) for t in termos)
        no_texto = any(_casa(t, texto) for t in termos)
        causa = any(c in texto for c in _PQ_CAUSA)
        # Termo só no resumo casava errado (soja -> pré via
        # "inflação" no corpo): relevância exige o tema no título.
        if not no_titulo:
            continue
        if forte:
            sobe = any(v in titulo for v in _PQ_SOBE)
            cai = any(v in titulo for v in _PQ_CAI)
            if variacao_dia < 0 and sobe and not cai:
                continue
            if variacao_dia > 0 and cai and not sobe:
                continue
            # Forte sem direção nem causa no título é só menção.
            if not (sobe or cai or causa):
                continue
        score = (3 if no_titulo else 1) + (2 if causa else 0)
        if "agencia brasil" in _sem_acento(n.get("fonte")):
            score += 2  # fonte principal entre comparáveis
        candidatos.append((score, publicado, n))
    if not candidatos:
        return None
    candidatos.sort(key=lambda x: (x[0], x[1]), reverse=True)
    n = candidatos[0][2]
    publicado = str(n.get("publicado_em") or "")
    hora = publicado[11:16] if len(publicado) >= 16 else ""
    return {
        "resumo": str(n.get("titulo") or "").strip(),
        "fonte": str(n.get("fonte") or ""),
        "hora": hora,
        "data": str(n.get("data") or ""),
        "url": str(n.get("url") or ""),
        "movimento_forte": bool(forte),
    }

# ------------------------------------------------ camada simples (protótipo)
# Wallace aprovou o protótipo enxuto (20/12/2026): número + selo curto +
# barrinha histórica. Estes campos são a apresentação; os campos longos
# (contexto/leitura/explicacao) continuam no JSON para detalhe/auditoria,
# mas a tela aberta não os mostra.
import re as _re

_NOME_CURTO = {
    "IPCA 12 meses": "IPCA 12 meses", "IPCA do mês": "IPCA do mês",
    "IPCA-15 do mês": "IPCA-15 do mês", "Meta Selic": "Selic",
    "CDI 12 meses": "CDI 12 meses",
    "Breakeven 5a (Fisher)": "Inflação que o mercado espera (5 anos)",
    "PTAX venda": "Dólar", "Ibovespa": "Ibovespa",
    "ANBIMA 10a": "Juro longo Brasil 10a",
    "Diferencial BR–EUA 10a": "Diferença de juro BR–EUA",
    "UST 10a": "Juro EUA 10a", "VIX": "Medo global (VIX)",
    "IBC-Br mensal": "Atividade mensal", "PIB t/t": "PIB do trimestre",
    "Indústria PIM m/m": "Indústria", "Serviços PMS m/m": "Serviços",
    "Varejo PMC m/m": "Varejo", "Desemprego PNAD": "Desemprego",
    "Dívida bruta": "Dívida bruta",
    "Primário 12m gov. central": "Contas do governo 12m",
    "Balança comercial mês": "Balança comercial",
    "Inadimplência total": "Inadimplência total",
    "Juros às famílias (PF)": "Juros às famílias",
    "Crédito / PIB": "Crédito na economia",
}


def _valor_num(texto):
    """Número de um valor formatado BR ("R$ 5,6801", "918 bp", "17,4")."""
    if texto in (None, AUSENTE, ""):
        return None
    m = _re.search(r"-?\s*(?:R\$|US\$)?\s*\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\s*(?:R\$|US\$)?\s*\d+(?:,\d+)?",
                   str(texto))
    if not m:
        return None
    return _num(_re.sub(r"R\$|US\$|\s", "", m.group(0)).replace(".", "").replace(",", "."))


def _barra_de_contexto(contexto: str):
    """Posição 0–100 na própria história (percentil do contexto).

    Janela padronizada em até 5 anos no cálculo do contexto (ver _tile);
    série curta/ausente devolve None e a tela simplesmente não desenha
    a barrinha — ausência não vira texto repetido.
    """
    m = _re.search(r"[Pp]ercentil\s+(\d+(?:,\d+)?)", str(contexto or ""))
    if m:
        return max(2, min(98, round(float(m.group(1).replace(",", ".")))))
    if "menor leitura da janela" in str(contexto or ""):
        return 2
    if "maior leitura da janela" in str(contexto or ""):
        return 98
    return None


def _selo_tile(nome: str, valor, delta_num, barra, leitura: str) -> str:
    """Selo de 2–5 palavras por regra; sem regra, vazio (não inventa)."""
    if valor is None:
        return ""
    if nome == "IPCA 12 meses":
        return ("acima do teto (4,50%)" if valor > 4.5 else
                "dentro da faixa (1,50–4,50%)" if valor >= 1.5
                else "abaixo do piso (1,50%)")
    if nome == "IPCA do mês":
        return ("acima do ritmo do teto" if valor > 0.37 else
                "ritmo da meta" if valor <= 0.25 else "inflação do mês")
    if nome == "IPCA-15 do mês":
        return "prévia da inflação"
    if nome == "Meta Selic":
        m = _re.search(r"sem mudança desde \d{2}/(\d{2})/(\d{4})", leitura or "")
        if m:
            return f"parada desde {_MESES[int(m.group(1)) - 1]}/{m.group(2)}"
        return "juro em queda" if (delta_num or 0) < 0 else "taxa básica"
    if nome == "CDI 12 meses":
        return "pós-fixado em 12 meses"
    if nome == "Breakeven 5a (Fisher)":
        # Piso e teto: abaixo de 1,50% não é só "abaixo da meta",
        # é fora da faixa pelo piso.
        if valor > 4.5:
            return "acima do teto (4,50%)"
        if valor >= 3:
            return "acima da meta, dentro da faixa"
        if valor >= 1.5:
            return "abaixo da meta, dentro da faixa"
        return "abaixo do piso (1,50%)"
    if nome == "PTAX venda":
        if delta_num is None or delta_num == 0:
            return "dólar oficial"
        return "dólar mais barato" if delta_num < 0 else "dólar mais caro"
    if nome == "Ibovespa":
        m = _re.search(r"máxima de 5 anos \(([\d.]+) em (\d{2}/\d{2}/\d{4})\)",
                       leitura or "")
        if m:
            return f"máxima 5a: {m.group(1)} ({m.group(2)[:5]})"
        return "bolsa brasileira"
    if nome == "ANBIMA 10a":
        return ("perto do topo da faixa" if barra is not None and barra >= 85
                else "perto do fundo da faixa" if barra is not None and barra <= 15
                else "juro de 10 anos")
    if nome == "Diferencial BR–EUA 10a":
        if barra is not None and barra <= 15:
            return "perto do mínimo recente"
        if barra is not None and barra >= 85:
            return "perto do máximo recente"
        return "prêmio pelo risco Brasil"
    if nome == "UST 10a":
        return ("perto do topo da faixa" if barra is not None and barra >= 85
                else "perto do fundo da faixa" if barra is not None and barra <= 15
                else "juro americano")
    if nome == "VIX":
        return ("medo baixo (<20)" if valor < 20 else
                "atenção (20–30)" if valor < 30 else
                "medo alto (30–40)" if valor < 40 else "medo extremo (>40)")
    if nome in ("IBC-Br mensal", "PIB t/t", "Indústria PIM m/m",
                "Serviços PMS m/m", "Varejo PMC m/m"):
        rotulo = {"IBC-Br mensal": "atividade", "PIB t/t": "economia",
                  "Indústria PIM m/m": "indústria",
                  "Serviços PMS m/m": "serviços",
                  "Varejo PMC m/m": "varejo"}[nome]
        if valor < 0:
            return f"{rotulo} encolheu" if nome == "PIB t/t" \
                else f"{rotulo} caiu" if rotulo in ("atividade", "indústria") \
                else f"{rotulo} caíram" if rotulo == "serviços" \
                else f"{rotulo} caiu"
        if valor > 0:
            return f"{rotulo} cresceu" if rotulo in ("atividade", "indústria", "economia") \
                else f"{rotulo} cresceram" if rotulo == "serviços" \
                else f"{rotulo} cresceu"
        return f"{rotulo} quase parada" if rotulo == "atividade" \
            else f"{rotulo} estável" if rotulo in ("varejo", "economia") \
            else f"{rotulo} estáveis" if rotulo == "serviços" \
            else f"{rotulo} estável"
    if nome == "Desemprego PNAD":
        if barra is not None and barra <= 15:
            return "perto do mínimo histórico"
        if barra is not None and barra >= 85:
            return "desemprego alto"
        return "mercado de trabalho"
    if nome == "Dívida bruta":
        if barra is not None and barra >= 85:
            return "perto do recorde"
        return "dívida do governo"
    if nome == "Primário 12m gov. central":
        return "déficit em 12 meses" if valor < 0 else "superávit em 12 meses"
    if nome == "Balança comercial mês":
        return "superávit no mês" if valor >= 0 else "déficit no mês"
    if nome == "Inadimplência total":
        if barra is not None and barra >= 85:
            return "no topo da faixa"
        if barra is not None and barra <= 15:
            return "perto do fundo da faixa"
        return "atraso no crédito"
    if nome == "Juros às famílias (PF)":
        return ("perto do topo da faixa" if barra is not None and barra >= 85
                else "perto do fundo da faixa" if barra is not None and barra <= 15
                else "custo do crédito")
    if nome == "Crédito / PIB":
        return "perto do topo da faixa" if (barra or 0) >= 85 else "tamanho do crédito"
    return ""


def _spark(frame, pontos: int = 36) -> list:
    return _spark_com_janela(frame, pontos)[0]


def _spark_com_janela(frame, pontos: int = 36):
    """Sparkline + janela declarada, pela frequência real da série.

    Wallace 21/12: gráfico com CAMINHO real, não reta de 2 pontos.
    Diária: últimos 30 pregões; mensal: últimos 12 meses; trimestral:
    últimos 8 trimestres. Inclui o ponto-base (31/13/9 pontos) pra
    variação da janela ser exatamente esse período. Último ponto é
    sempre o valor exibido; cor e número da janela saem dele.
    """
    if frame is None:
        return [], ""
    try:
        serie = frame.dropna(subset=["data", "valor"]).sort_values("data")
        serie = serie[serie["data"].notna()]
    except Exception:
        return [], ""
    if len(serie) < 4:
        return [], ""
    gaps = serie["data"].diff().dt.days.dropna()
    gap = float(gaps.median()) if len(gaps) else 30
    if gap <= 10:
        n, rotulo = 31, "últimos 30 pregões"
    elif gap <= 45:
        n, rotulo = 13, "últimos 12 meses"
    else:
        n, rotulo = 9, "últimos 8 trimestres"
    janela = serie.tail(n)
    if gap <= 10 and len(janela) >= 2:
        # Buraco na base (curva 08/09 -> 18/12): desenhar os pontos
        # como 30 pregões contínuos mente o caminho. Trunca depois
        # do último gap > 10 dias; sobrando < 4 pontos, suprime.
        datas = list(janela["data"])
        corte = 0
        for i in range(1, len(datas)):
            if (datas[i] - datas[i - 1]).days > 10:
                corte = i
        if corte:
            janela = janela.iloc[corte:]
            if len(janela) < 4:
                return [], ""
            rotulo = f"últimos {len(janela) - 1} pregões (base com buraco antes)"
    if len(janela) < n and "buraco" not in rotulo:
        rotulo = f"últimas {len(janela)} observações"
    valores = [float(v) for v in janela["valor"]]
    return [_round(v, 4) for v in valores], rotulo


def _serie_limpa(frame):
    if frame is None:
        return None
    try:
        serie = frame.dropna(subset=["data", "valor"]).sort_values("data")
        serie = serie[serie["data"].notna()]
    except Exception:
        return None
    return serie if len(serie) >= 2 else None


def _semana_paren(semana: str) -> str:
    """Semana entre parênteses só quando existe; ausência não vira ruído."""
    return f" ({semana})" if semana and "indisponível" not in semana else ""


def _gap_anterior(frame):
    """Buraco antes da última leitura de série diária.

    Curva ANBIMA 08/09 -> 18/12: a observação anterior não é o pregão
    anterior, é 3 meses atrás. Delta contra ela vendido como variação
    do pregão mente (Wallace 21/12 22:01). Retorna (dias, data_anterior)
    quando a série é diária (gap mediano <= 10d) e o último salto passa
    de 10 dias; série mensal/trimestral não entra (gap é a cadência).
    """
    serie = _serie_limpa(frame)
    if serie is None or len(serie) < 3:
        return None
    gaps = serie["data"].diff().dt.days.dropna()
    if not len(gaps) or float(gaps.median()) > 10:
        return None
    ultimo = int(gaps.iloc[-1])
    if ultimo <= 10:
        return None
    return ultimo, serie.iloc[-2]["data"]


def _spark_delta(frame):
    """Janela exata do delta exibido: observação anterior -> atual.

    Combinado Wallace 21/12: verde subiu, vermelho caiu, gráfico na
    MESMA janela do número ao lado. Histórico longo colorido mentia
    (dólar subindo em 90 pregões ao lado de semana -1,05%); linha
    branca também não é o combinado. Sem variação, sem gráfico.
    """
    if _gap_anterior(frame):
        return []  # anterior de meses atrás não é janela de pregão
    serie = _serie_limpa(frame)
    if serie is None:
        return []
    anterior, atual = float(serie.iloc[-2]["valor"]), float(serie.iloc[-1]["valor"])
    if anterior == atual:
        return []
    return [_round(anterior, 4), _round(atual, 4)]


def _spark_semana(frame, abertura):
    """Pontos da semana exibida, do ponto-base do week_change ao atual."""
    serie = _serie_limpa(frame)
    if serie is None:
        return []
    resultado = abertura.week_change(
        list(zip(serie["data"], serie["valor"])))
    if not resultado:
        return []
    janela = serie[(serie["data"] >= resultado["base_date"])
                   & (serie["data"] <= resultado["last_date"])]
    valores = [_round(float(v), 4) for v in janela["valor"]]
    return valores if len(valores) >= 2 and valores[0] != valores[-1] else []


def _escada(frame, meses: int = 24, desde: str | None = None,
            rotulo: str | None = None):
    """Escada de decisões (Wallace 21/12): série em degrau parada na
    janela curta (Selic 30 pregões reta) ganha gráfico de degraus,
    x proporcional ao tempo. Para a Selic, a janela é o ciclo
    inteiro (desde a mínima de 10,50% em 09/05/2024): 24 meses
    cortavam a mínima e o gráfico começava no meio da alta.
    Sem mudança na janela, sem gráfico (nada de reta disfarçada)."""
    serie = _serie_limpa(frame)
    if serie is None:
        return None
    fim = serie.iloc[-1]["data"]
    if desde:
        inicio = __import__("pandas").Timestamp(desde)
        meses = max(1, round((fim - inicio).days / 30.44))
    else:
        inicio = fim - __import__("pandas").DateOffset(months=meses)
    antes = serie[serie["data"] <= inicio]
    if antes.empty:
        return None
    degraus = [[inicio.strftime("%Y-%m-%d"),
                _round(float(antes.iloc[-1]["valor"]), 4)]]
    janela = serie[(serie["data"] > inicio) & (serie["data"] <= fim)]
    for _, linha in janela.iterrows():
        valor = _round(float(linha["valor"]), 4)
        if valor != degraus[-1][1]:
            degraus.append([linha["data"].strftime("%Y-%m-%d"), valor])
    if len(degraus) < 2:
        return None
    degraus.append([fim.strftime("%Y-%m-%d"), degraus[-1][1]])
    return {"inicio": degraus[0][0], "fim": degraus[-1][0],
            "meses": meses, "degraus": degraus,
            "rotulo": rotulo or ""}


def _referencia_detalhe(nome, frame, valor, leitura=""):
    """Número de referência que dá sentido ao selo (meta, máxima, faixa)."""
    if nome == "IPCA 12 meses":
        return "meta 3,00% · faixa 1,50–4,50%"
    if nome == "Meta Selic":
        m = _re.search(r"sem mudança desde (\d{2}/\d{2}/\d{4})", leitura or "")
        return f"nesse nível desde {m.group(1)}" if m else ""
    if frame is None:
        return ""
    try:
        serie = frame.dropna(subset=["data", "valor"]).sort_values("data")
    except Exception:
        return ""
    if serie.empty or valor is None:
        return ""
    if nome == "Ibovespa":
        janela = serie.tail(1300)  # ~5 anos de pregões
        idx = janela["valor"].idxmax()
        maxima, quando = float(janela.loc[idx, "valor"]), janela.loc[idx, "data"]
        dist = (valor / maxima - 1) * 100 if maxima else 0
        return (f"máxima 5a {maxima:,.0f}".replace(",", ".")
                + f" em {quando:%d/%m/%y} · {dist:+.1f}% dela".replace(".", ","))
    if nome == "PTAX venda":
        # Mesma janela do contexto/tripé (~2 anos): faixa 12m aqui
        # brigava com a faixa de Hoje pra mesma cotação.
        ultimo = serie.iloc[-1]["data"]
        try:
            corte = ultimo.replace(year=ultimo.year - 2)
        except Exception:
            corte = None
        janela = serie[serie["data"] > corte] if corte is not None \
            else serie.tail(501)
        if len(janela) < 12:
            janela = serie
        meses = ["jan", "fev", "mar", "abr", "mai", "jun", "jul",
                 "ago", "set", "out", "nov", "dez"]
        ini = janela.iloc[0]["data"]
        return (f"faixa desde {meses[ini.month - 1]}/{ini.year} "
                f"R$ {float(janela['valor'].min()):.2f}–"
                f"{float(janela['valor'].max()):.2f}").replace(".", ",")
    if nome == "VIX":
        return "abaixo de 20 calmo · 20–30 atenção · acima de 30 medo"
    if nome == "Desemprego PNAD":
        # Mínimo da base coletada (janela declarada), não "da
        # série" histórica inteira sem prova.
        minimo = float(serie["valor"].min())
        ini = serie.iloc[0]["data"]
        return (f"mínimo da base desde {ini.month:02d}/{ini.year}: "
                f"{minimo:.1f}%").replace(".", ",")
    if nome == "Dívida bruta" and len(serie) >= 13:
        d12 = float(serie.iloc[-1]["valor"] - serie.iloc[-13]["valor"])
        return f"{d12:+.1f}".replace(".", ",") + " p.p. em 12 meses"
    return ""



def expectativas_agenda(agenda) -> dict:
    """Marcadores de release p/ selos: futuro E divulgado.

    Divulgado não some: é ele que aposenta a prévia vencida (selo vira
    fato pela surpresa, ou nenhum). ``releases`` lista cada evento da
    agenda com estado; sem marcador aqui, título de prévia não ganha
    selo de projeção nem nota "quando sair".
    """
    out = {"releases": []}
    for a in agenda or []:
        out["releases"].append({
            "evento": a.get("evento") or "",
            "regiao": a.get("regiao") or "",
            "data": a.get("data") or "",
            "hora": a.get("hora") or "",
            "divulgado": bool(a.get("divulgado")),
            "resultado_curto": a.get("resultado_curto") or "",
            "surpresa": a.get("surpresa") or "",
            "expectativa_curta": a.get("expectativa_curta") or "",
            "anterior_curto": a.get("anterior_curto") or "",
        })
        if "ipca-15" in str(a.get("evento", "")).lower() and \
                a.get("expectativa_curta") and a.get("anterior_curto"):
            def num(s):
                import re as _re
                m = _re.search(r"-?\d[\d.]*,\d+|-?\d+", str(s or ""))
                if not m:
                    return None
                try:
                    return float(m.group(0).replace(".", "").replace(",", "."))
                except ValueError:
                    return None
            out["ipca-15"] = {
                "valor": num(a["expectativa_curta"]),
                "anterior": num(a["anterior_curto"]),
                "rotulo": a.get("expectativa") or
                "Focus " + str(a["expectativa_curta"]),
                "divulgado": bool(a.get("divulgado")),
                "data": a.get("data") or "",
                "resultado": num(a.get("resultado_curto")),
                "resultado_curto": a.get("resultado_curto") or "",
                "surpresa": a.get("surpresa") or "",
            }
    return out

def selos_noticia(categoria: str, titulo: str, expectativas=None,
                  publicado_em=None) -> list:
    """Sistema do Wallace (21/12): FATO publicado = seta única verde/
    vermelha. PROJEÇÃO de fato futuro = as duas setas juntas ▲▼
    neutras (pode puxar pra qualquer lado quando virar fato); se há
    expectativa de mercado conhecida (direção projetada no título ou
    Focus/agenda na base, via `expectativas`), a seta do lado
    esperado fica azul no front. Sem mecanismo defensável, sem selo.
    Espelho de selosNoticia no front."""
    t = _sem_acento(titulo)
    selos: list = []
    exp_pre = expectativas or {}
    releases = exp_pre.get("releases") or []

    def _release(termos, divulgado=None):
        for r in releases:
            if divulgado is not None and bool(r.get("divulgado")) != divulgado:
                continue
            if any(termo in _sem_acento(r.get("evento")) for termo in termos):
                return r
        return None

    def _data_release(r):
        import re as _re_d
        m = _re_d.match(r"(\d{2})/(\d{2})/(\d{4})", str(r.get("data") or ""))
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""

    _pub_dia = str(publicado_em or "")[:10]
    # Prévia vencida: título de espera publicado depois da divulgação
    # do release não projeta "quando sair" — vira fato pela surpresa
    # conhecida, ou nenhum selo.
    _previa = any(k in t for k in (
        "o que esperar", "a espera", "aguarda", "aguardando", "no radar",
        "quando sair", "antes da divulgacao", "sai hoje", "sai amanha",
        "deve sair", "pode sair", "expectativa para"))
    # "Prévia da inflação" é o NOME do IPCA-15, não título de
    # espera: só vira espera com marcador de espera junto.
    if ("previa da" in t or "previa do" in t) and any(
            k in t for k in ("deve", "pode", "espera", "aguarda",
                             "sai hoje", "sai amanha", "no radar")):
        _previa = True
    _tema_release = None
    for _termos in (("ipca-15", "ipca 15"), ("ipca",), ("focus",),
                    ("copom",), ("pmi",), ("desemprego", "pnad"),
                    ("renda e gastos", "pce")):
        if any(k in t for k in _termos) or (
                _termos == ("ipca-15", "ipca 15")
                and "previa da inflacao" in t):
            _tema_release = _termos
            break
    if _previa and _tema_release:
        _rel = _release(_tema_release, divulgado=True)
        if _rel is None and _tema_release[0].startswith("ipca-15"):
            _e15 = exp_pre.get("ipca-15") or {}
            if _e15.get("divulgado"):
                _rel = {"data": _e15.get("data") or "",
                        "surpresa": _e15.get("surpresa") or "",
                        "resultado_curto": _e15.get("resultado_curto") or ""}
        if _rel is not None and (not _pub_dia
                                 or _pub_dia >= _data_release(_rel)):
            _surp = _sem_acento(_rel.get("surpresa"))
            if "acima do esperado" in _surp:
                return [{"classe": "pré", "estado": "divulgado",
                         "direcao": "pressiona", "espera": None,
                         "porque": ("Fato: dado já divulgado acima do "
                                    "esperado segura o corte da Selic; "
                                    "a curva tende a abrir e quem tem "
                                    "pré longo perde na marcação.")}]
            if "abaixo do esperado" in _surp:
                return [{"classe": "pré", "estado": "divulgado",
                         "direcao": "favorece", "espera": None,
                         "porque": ("Fato: dado já divulgado abaixo do "
                                    "esperado abre espaço pra Selic "
                                    "cair; o pré travado valoriza na "
                                    "marcação.")}]
            return []

    def selo(classe, direcao, porque):
        for x in selos:
            if x["classe"] == classe:
                if x["estado"] == "projecao":
                    x.update(estado="fato", direcao=direcao, porque=porque)
                elif x["direcao"] != direcao:
                    # Fato com dois lados pra mesma classe não some:
                    # vira ▲▼ com o porquê dos dois lados (espelho
                    # do front; remover escondia o conflito).
                    x.update(
                        estado="projecao", direcao=None, espera=None,
                        porque=("Fato com dois lados pra esta classe: "
                                + x["porque"] + " Ao mesmo tempo: "
                                + porque + " Sem saber qual domina, "
                                "fica ▲▼ sem lado marcado."))
                return
        selos.append({"classe": classe, "estado": "fato",
                      "direcao": direcao, "espera": None, "porque": porque})

    def proj(classe, espera, porque):
        for x in selos:
            if x["classe"] == classe:
                if (x["estado"] == "projecao" and x.get("espera")
                        and espera and x["espera"] != espera):
                    # Projeções opostas pra mesma classe: ▲▼ neutro
                    # com os dois porquês, sem azul de um lado só.
                    x["espera"] = None
                    x["porque"] += (
                        " Ao mesmo tempo, outra projeção no título "
                        "aponta pro lado contrário: " + porque
                        + " Sem saber qual domina, fica ▲▼ sem azul.")
                return
        # Pergunta no título ("Selic vai cair em 2027?") não é
        # direção explícita publicada: ▲▼ sem azul.
        if espera and "?" in (titulo or ""):
            espera = None
            porque += (" É pergunta, não projeção com direção "
                       "publicada — por isso sem azul.")
        # Intenção declarada (governo quer/pretende/planeja/promete)
        # não é projeção de mercado: sem base comparável, ▲▼ neutro.
        if espera and tem("quer ", "pretende", "planeja", "promete",
                          "estuda ") and not tem(
                "projeta", "projetam", "projecao", "espera ", "esperam ",
                "focus", "consenso", "estima", "preve"):
            espera = None
            porque += (" É intenção declarada, não projeção de "
                       "mercado com base comparável — por isso sem "
                       "azul.")
        if espera:
            # Azul só com número projetado+fonte ou base comparável
            # (regra do Wallace; espelho do front). Direção explícita
            # sem número e sem base fica ▲▼ neutro com a nota.
            # "Sem cenário base"/"sem consenso" NÃO é base.
            import re as _re0
            _num_tit = _re0.search(
                r"R\$\s*[\d.,]+\s*(?:trilhões|trilhão|bilhões|bilhão|"
                r"milhões|milhão)?|[\d.,]+\s*%|"
                r"[\d.,]+\s*(?:pontos|p\.p\.)", titulo or "", _re0.I)
            if not _num_tit and not _re0.search(
                    r"focus|(?<!sem )consenso|cenário base: (?!sem\b)",
                    porque or "", _re0.I):
                espera = None
                porque += (" Sem número projetado nem base comparável "
                           "coletados, fica ▲▼ sem lado azul.")
        if espera:
            import re as _re
            m = _re.search(r"R\$\s*[\d.,]+\s*(?:trilhões|trilhão|"
                           r"bilhões|bilhão|milhões|milhão)?|"
                           r"[\d.,]+\s*%|[\d.,]+\s*(?:pontos|p\.p\.)",
                           titulo or "", _re.I)
            if m and m.group(0).strip() not in (porque or ""):
                porque += (" Número projetado no título: "
                           + m.group(0).strip()
                           + " (fonte: título da notícia).")
            elif _re.search(r"(?:projetad[oa]|esperad[oa]|focus|consenso)"
                            r"[^.]{0,60}(?:[\d.,]+\s*%|R\$\s*[\d.,]+)",
                            porque or "", _re.I):
                pass  # número PROJETADO+fonte no porquê; número do
                # cenário base sozinho não autoriza azul.
            elif m:
                porque += (" Número projetado no título: "
                           + m.group(0).strip()
                           + " (fonte: título da notícia; sem consenso "
                           "nesta edição).")
            else:
                # Direção explícita publicada no título autoriza o
                # azul mesmo sem número (número/fonte quando houver;
                # direção comparável explícita também vale). A caixa
                # diz isso sem contradizer o selo.
                porque += (" Direção explícita publicada no título "
                           "(fonte: título da notícia); sem número "
                           "projetado coletado.")
        selos.append({"classe": classe, "estado": "projecao",
                      "direcao": None, "espera": espera, "porque": porque})

    def tem(*ks):
        return any(k in t for k in ks)

    # "aguarda/desafios" genéricos não são projeção de release:
    # sem marcador de dado/consenso/direção, dúvida fica sem selo.
    expectativa = tem("no radar", "a espera",
                      "pode ", "podem ", "deve ", "devem ", "espera ",
                      "esperam ", "aposta", "antecipa", "amanha",
                      "semana que vem", "projeta", "projetam", "projecao",
                      "estima ", "estimam", "estimativa", "preve ",
                      "preveem", "tende a", "sinaliza", "deve fechar",
                      "fechar o ano", "ameaca", "risco de", "quer ",
                      "pretende", "planeja", "promete")
    def _dist_txt(a, verbos):
        # Ativo e verbo com distância ("dólar, com inflação no radar,
        # recua"; "Ibovespa engata 3ª alta seguida"): até 60 chars,
        # sem atravessar "deve/pode" (isso é projeção, não fato).
        import re as _re3
        return bool(_re3.search(
            r"\b" + a + r"\b(?:(?!\bdeve\b|\bpode\b|\bdolar\b|"
            r"\bibovespa\b|\bbolsa\b)[^.;:]){0,60}?"
            r"\b(?:" + verbos + r")\b", t))
    def sobe_txt(a):
        return tem(a + " sobe", a + " subiu", a + " em alta", a + " alta",
                   a + " avanca", a + " avancou", a + " engata alta",
                   a + " fecha em alta", a + " fecha no azul",
                   a + " opera em alta", a + " fecha com alta",
                   a + " fica positivo", a + " fecha positivo",
                   a + " termina em alta", a + " encerra em alta") or \
            _dist_txt(a, r"engata\s+(?:\d+[ªa°]?\s+|primeira\s+|"
                         r"segunda\s+|terceira\s+|quarta\s+|quinta\s+|"
                         r"sexta\s+)?alta|sobe|subiu|avanca|avancou|"
                         r"tem\s+(?:leve\s+|discreta\s+|forte\s+)?alta")
    def cai_txt(a):
        return tem(a + " cai", a + " caiu", a + " recua", a + " recuou",
                   a + " em queda", a + " queda", a + " engata queda",
                   a + " fecha em queda", a + " fecha no vermelho",
                   a + " opera em queda", a + " desaba",
                   a + " fecha com baixa", a + " em baixa",
                   a + " fica negativo", a + " fecha negativo",
                   a + " termina em baixa", a + " encerra em baixa") or \
            _dist_txt(a, r"engata\s+(?:\d+[ªa°]?\s+|primeira\s+|"
                         r"segunda\s+|terceira\s+|quarta\s+|quinta\s+|"
                         r"sexta\s+)?(?:queda|baixa)|cai|caiu|recua|"
                         r"recuou|desaba|"
                         r"tem\s+(?:leve\s+|discreta\s+|forte\s+)?"
                         r"(?:queda|baixa)")
    if not tem("bolsa deve", "ibovespa deve", "bolsa pode",
               "ibovespa pode") and (
            sobe_txt("ibovespa") or sobe_txt("bolsa") or
            (tem("inicio positivo") and tem("ibovespa", "bolsa"))):
        selo("bolsa", "favorece",
             "Fato: bolsa subindo no pregão, quem está em ações ganha.")
    if (cai_txt("ibovespa") or cai_txt("bolsa")) and not tem(
            "bolsa deve", "ibovespa deve", "bolsa pode", "ibovespa pode"):
        selo("bolsa", "pressiona",
             "Fato: bolsa caindo no pregão, quem está em ações perde.")
    if cai_txt("dolar") and not tem("dolar deve", "dolar pode"):
        selo("câmbio", "pressiona",
             "Fato: dólar caindo, quem tem dólar perde na conversão.")
    if sobe_txt("dolar") and not tem("dolar deve", "dolar pode"):
        selo("câmbio", "favorece",
             "Fato: dólar subindo, quem tem dólar ganha na conversão.")
    # Fato divulgado em linha com o esperado (PCE/IPCA): sem
    # surpresa não há direção — ▲▼ neutro com o mecanismo, nunca
    # seta inventada pelo verbo "sobe" do nível.
    _em_linha = tem("em linha com o esperado", "em linha com o consenso",
                    "dentro do esperado", "conforme o esperado",
                    "em linha com as projecoes",
                    "em linha com as estimativas")
    import re as _re_num
    if (_em_linha and tem("ipca", "inflacao", "pce")
            and _re_num.search(r"[\d.,]+\s*%", titulo or "")
            and not (
            sobe_txt("ibovespa") or cai_txt("ibovespa")
            or sobe_txt("dolar") or cai_txt("dolar"))):
        return [{"classe": "pré", "estado": "projecao",
                 "direcao": None, "espera": None,
                 "porque": ("Fato: dado divulgado em linha com o "
                            "esperado não traz surpresa pra curva: "
                            "nem segura nem antecipa o corte da "
                            "Selic. Por isso ▲▼ sem lado.")}]
    # Resultado do IPCA/IPCA-15 no título ("prévia da inflação
    # sobe 0,67", "O IPCA-15 é de 0,67%"): fato com canal sela.
    # Direção só pela surpresa conhecida; sem surpresa, ▲▼ neutro
    # com resultado e consenso quando a agenda os traz.
    import re as _re_res
    if (_re_res.search(r"(ipca-15|previa da inflacao|ipca)\b[^.;:]{0,30}"
                       r"\b(sobe|cai|e de|fecha em|fica em|veio)\b", t)
            and not tem("deve", "pode", "espera", "pressiona",
                        "pressionam", "alivia", "aliviam")):
        _rel15 = _release(("ipca-15", "ipca 15", "ipca"),
                          divulgado=True)
        _surp15 = _sem_acento((_rel15 or {}).get("surpresa"))
        if "acima do esperado" in _surp15:
            selo("pré", "pressiona",
                 "Fato: inflação divulgada acima do esperado segura "
                 "o corte da Selic; a curva tende a abrir e quem tem "
                 "pré longo perde na marcação.")
        elif "abaixo do esperado" in _surp15:
            selo("pré", "favorece",
                 "Fato: inflação divulgada abaixo do esperado abre "
                 "espaço pra Selic cair; o pré travado valoriza na "
                 "marcação.")
        else:
            _res15 = (_rel15 or {}).get("resultado_curto") or ""
            _esp15 = ((_rel15 or {}).get("expectativa_curta")
                      or "").split(" · ")[0]
            _nums = (f" Resultado {_res15} contra esperado "
                     f"{_esp15}." if _res15 and _esp15 else "")
            selos.append({"classe": "pré", "estado": "projecao",
                          "direcao": None, "espera": None,
                          "porque": ("Fato: inflação divulgada sem "
                                     "surpresa que mude a curva — "
                                     "nem segura nem antecipa o "
                                     "corte da Selic, por isso ▲▼ "
                                     "sem lado." + _nums)})
        return selos[:3]
    # Fatos de curva/commodity/crédito publicados (22/12 noite:
    # DI recuando, petróleo fechando em alta e crédito com fôlego
    # saíam sem selo nenhum).
    # DI: "taxas curtas dos DIs caem e longas sobem" (23/12) é
    # torção da curva — dois lados no pré, ▲▼ sem lado; direção
    # única só quando o título só tem um lado.
    _di = tem("taxas dos dis", "taxa dos dis", "dos dis",
              "juros futuros", "taxas de juros futuros")
    _di_cai = _di and tem("recuam", "recua", "caem", "cai", "cedem",
                          "fecham em queda")
    _di_sobe = _di and tem("sobem", "sobe", "avancam", "avanca",
                           "fecham em alta")
    if _di_cai and _di_sobe:
        selos.append({"classe": "pré", "estado": "projecao",
                      "direcao": None, "espera": None,
                      "porque": ("Fato: curva torcendo — taxa curta e "
                                 "longa em direções opostas; o efeito "
                                 "no pré depende do prazo do título, "
                                 "por isso ▲▼ sem lado.")})
    elif _di_cai:
        selo("pré", "favorece",
             "Fato: taxa de juro futuro recuando valoriza o pré "
             "travado na marcação.")
    elif _di_sobe:
        selo("pré", "pressiona",
             "Fato: taxa de juro futuro subindo derruba o preço do "
             "pré travado na marcação.")
    # Petróleo: direção tem que ser do petróleo, não de outro
    # sujeito do título (23/12: "Wall Street fecha em alta ... e
    # queda do petróleo" e "Petrobras sobe" selaram petróleo em
    # alta, o contrário do fato).
    import re as _re_pet
    _pet_alta = bool(_re_pet.search(
        r"petroleo[^.;:]{0,30}\b(sobe|subiu|avanca|avancou|"
        r"fecha em alta|fechou em alta|em alta)\b"
        r"|\balta do petroleo\b", t))
    _pet_queda = bool(_re_pet.search(
        r"petroleo[^.;:]{0,30}\b(cai|caiu|recua|recuou|"
        r"fecha em queda|fechou em queda|em queda|em baixa)\b"
        r"|\b(queda|baixa) do petroleo\b", t))
    if _pet_alta and not _pet_queda:
        selo("pré", "pressiona",
             "Fato: petróleo em alta pressiona combustível e "
             "inflação esperada; a curva tende a abrir e quem tem "
             "pré longo perde na marcação.")
    if _pet_queda and not _pet_alta:
        selo("pré", "favorece",
             "Fato: petróleo em queda alivia combustível e inflação "
             "esperada; a curva tende a fechar e o pré travado "
             "valoriza na marcação.")
    if tem("folego para emprestar", "credito compensavel") and tem(
            "bancos", "credito"):
        selo("bolsa", "favorece",
             "Fato: regra que dá fôlego pros bancos emprestarem "
             "sustenta receita de crédito; quem está em ações de "
             "bancos ganha.")
    # Revisão Focus publicada é fato (o boletim saiu), não projeção:
    # economistas elevaram/reduziram a expectativa no papel.
    if tem("focus") and not tem("deve", "pode") and (
            tem("eleva", "elevou", "aumenta", "aumentou",
                "revisa para cima", "revisou para cima")
            or (tem("projecao", "expectativa")
                and tem("sobe", "subiu"))) and tem(
            "inflacao", "ipca", "selic", "juros"):
        selo("pré", "pressiona",
             "Fato: revisão do Focus publicada para cima segura a "
             "Selic alta; a curva tende a abrir e quem tem pré longo "
             "perde na marcação.")
        return selos[:3]
    if tem("focus") and not tem("deve", "pode") and (
            tem("reduz", "reduziu", "corta", "cortou",
                "revisa para baixo", "revisou para baixo")
            or (tem("projecao", "expectativa")
                and tem("cai", "caiu"))) and tem(
            "inflacao", "ipca", "selic", "juros"):
        selo("pré", "favorece",
             "Fato: revisão do Focus publicada para baixo abre "
             "espaço pra Selic cair; o pré travado valoriza na "
             "marcação.")
        return selos[:3]
    # Fato acima/abaixo do esperado ganha seta (inflação/atividade
    # forte pressiona o pré; desemprego acima é o sinal inverso).
    _surp_acima = tem("acima do esperado", "veio acima",
                      "surpreendeu para cima", "acima das expectativas",
                      "acima do consenso")
    _surp_abaixo = tem("abaixo do esperado", "veio abaixo",
                       "surpreendeu para baixo",
                       "abaixo das expectativas", "abaixo do consenso",
                       "menos que o esperado")
    if (_surp_acima or _surp_abaixo) and tem(
            "ipca", "inflacao", "previa", "pmi", "pib", "industria",
            "varejo", "servicos", "atividade", "desemprego", "pnad",
            "emprego", "caged"):
        _inverso = tem("desemprego", "pnad") and not tem(
            "ipca", "inflacao")
        _pressiona = _surp_acima != _inverso
        selo("pré", "pressiona" if _pressiona else "favorece",
             ("Fato: dado divulgado acima do esperado segura o corte "
              "da Selic; a curva tende a abrir e quem tem pré longo "
              "perde na marcação." if _pressiona else
              "Fato: dado divulgado abaixo do esperado abre espaço "
              "pra Selic cair; o pré travado valoriza na marcação."))
        return selos[:3]
    # Fato com canal macro sem verbo de preço (auditoria 23/12:
    # fiscal/reforma/tarifa/commodity saíam sem selo). Direção só
    # do fato publicado; dois lados defensáveis = ▲▼ sem azul;
    # opinião vaga ("pode comprometer", "desafios") segue sem selo.
    _agro = tem("soja", "milho", "trigo", "cafe", "acucar")
    if _agro and not tem("deve", "pode"):
        if tem("caem", "cai", "caiu", "cairam", "em queda",
               "recuam", "recua"):
            selo("pré", "favorece",
                 "Fato: commodity de alimento em queda alivia o "
                 "preço de comida e a inflação esperada; a curva "
                 "tende a fechar e o pré travado valoriza na "
                 "marcação.")
        elif tem("sobem", "sobe", "subiu", "subiram", "em alta",
                 "avancam", "avanca"):
            selo("pré", "pressiona",
                 "Fato: commodity de alimento em alta pressiona o "
                 "preço de comida e a inflação esperada; a curva "
                 "tende a abrir e quem tem pré longo perde na "
                 "marcação.")
    if tem("minerio de ferro") and not tem("deve", "pode"):
        if tem("sobe", "subiu", "em alta", "avanca", "avancou"):
            selo("bolsa", "favorece",
                 "Fato: minério em alta sustenta receita de "
                 "exportação e de mineradora; quem está em ações "
                 "ganha.")
        elif tem("cai", "caiu", "em queda", "recua", "recuou"):
            selo("bolsa", "pressiona",
                 "Fato: minério em queda derruba receita de "
                 "exportação e de mineradora; quem está em ações "
                 "perde.")
    if not tem("deve", "pode", "quer ", "pretende"):
        if tem("arrecadacao") and tem(
                "sobe", "subiu", "em alta", "recorde", "cresce",
                "cresceu", "aumenta", "aumentou"):
            selo("pré", "favorece",
                 "Fato: arrecadação maior reduz a necessidade de "
                 "o governo se endividar; prêmio do prazo longo "
                 "tende a cair e o pré travado valoriza.")
        elif tem("arrecadacao") and tem(
                "cai", "caiu", "em queda", "recua", "recuou"):
            selo("pré", "pressiona",
                 "Fato: arrecadação menor aumenta a necessidade "
                 "de o governo se endividar; prêmio do prazo longo "
                 "tende a subir e quem tem pré longo perde na "
                 "marcação.")
        if tem("superavit primario", "superavit do governo",
               "superavit fiscal"):
            selo("pré", "favorece",
                 "Fato: superávit primário reduz a trajetória da "
                 "dívida; prêmio do prazo longo tende a cair e o "
                 "pré travado valoriza.")
        if tem("deficit primario") and tem(
                "aumenta", "aumentou", "sobe", "subiu", "maior"):
            selo("pré", "pressiona",
                 "Fato: déficit primário maior acelera a dívida; "
                 "prêmio do prazo longo tende a subir e quem tem "
                 "pré longo perde na marcação.")
        if tem("corte de gastos", "contencao de gastos",
               "congelamento de gastos") and tem(
                "anuncia", "anunciado", "aprovado", "aprova",
                "decide", "decidiu"):
            selo("pré", "favorece",
                 "Fato: contenção de gasto decidida alivia a "
                 "trajetória da dívida; prêmio do prazo longo "
                 "tende a cair e o pré travado valoriza.")
        if tem("inadimplencia", "endividamento") and tem(
                "sobe", "subiu", "em alta", "aumenta", "aumentou"):
            selo("bolsa", "pressiona",
                 "Fato: endividamento/inadimplência subindo aumenta "
                 "a perda de quem emprestou; ação de banco e de "
                 "varejo sofre.")
        elif tem("inadimplencia", "endividamento") and tem(
                "cai", "caiu", "em queda", "recua", "recuou"):
            selo("bolsa", "favorece",
                 "Fato: endividamento/inadimplência caindo reduz a "
                 "perda de quem emprestou; ação de banco e de "
                 "varejo ganha.")
        if tem("concessoes de credito", "credito concedido") and tem(
                "sobem", "sobe", "subiu", "em alta", "cresce"):
            selo("bolsa", "favorece",
                 "Fato: crédito sendo concedido sustenta consumo e "
                 "receita de banco; quem está em ações ganha.")
    # IGP-M divulgado não é IPCA: selo diz o canal certo (reajuste
    # indexado/atacado), sem seta de corte da Selic inventada.
    if tem("igp-m", "igp-di", "igp-10") and not tem(
            "deve", "pode", "espera", "projecao", "projeta"):
        selos.append({"classe": "pré", "estado": "projecao",
                      "direcao": None, "espera": None,
                      "porque": ("Fato: IGP-M é o índice da FGV do "
                                 "atacado e dos aluguéis, não o IPCA da "
                                 "meta — mexe em reajuste indexado e é "
                                 "sinal de atacado pro Banco Central, "
                                 "sem decidir a Selic sozinho. Por "
                                 "isso ▲▼ sem lado.")})
        return selos[:3]
    # Desemprego divulgado (29/12: 5,0%, menor da série, sem selo):
    # emprego forte sustenta renda/lucro (bolsa ▲) e segura o
    # corte da Selic (pré ▼); desemprego subindo inverte os dois.
    if tem("desemprego", "desocupacao") and not tem(
            "deve", "pode", "espera", "projecao", "projeta"):
        if tem("cai", "caiu", "recua", "recuou", "menor taxa",
               "menor da serie", "minima"):
            selo("bolsa", "favorece",
                 "Fato: desemprego caindo sustenta renda e consumo; "
                 "receita de varejo e banco ganha.")
            selo("pré", "pressiona",
                 "Fato: emprego forte pressiona preço de serviços e "
                 "segura o corte da Selic; a curva tende a abrir e "
                 "quem tem pré longo perde na marcação.")
            return selos[:3]
        if tem("sobe", "subiu", "avanca", "avancou", "maior taxa"):
            selo("bolsa", "pressiona",
                 "Fato: desemprego subindo corta renda e consumo; "
                 "receita de varejo e banco sofre.")
            selo("pré", "favorece",
                 "Fato: emprego fraco alivia a inflação de serviços "
                 "e abre espaço pra Selic cair; o pré travado "
                 "valoriza na marcação.")
            return selos[:3]
    # Fechamento misto é fato com dois lados (29/12: "Bolsas da
    # Europa fecham mistas" sem selo): ▲▼ sem lado, não ausência.
    if tem("bolsas", "bolsa") and tem("mistas", "mista", "misto",
                                     "mistos"):
        selos.append({"classe": "bolsa", "estado": "projecao",
                      "direcao": None, "espera": None,
                      "porque": ("Fato: fechamento misto — parte das "
                                 "bolsas subiu, parte caiu; sem um "
                                 "lado dominante, fica ▲▼ sem lado.")})
        return selos[:3]
    # Varejo sob risco publicado por analistas (29/12): projeção
    # com canal, sem número/base comparável — ▲▼ sem azul.
    if tem("varejo") and tem("risco", "alertam", "alerta",
                             "apertam caixa", "recuperacoes"):
        proj("bolsa", None,
             "Projeção: juro alto apertando o caixa do varejo "
             "pressionaria lucro e crédito do setor (▼ na bolsa); "
             "é alerta de analistas, sem número com base "
             "comparável — por isso sem azul.")
        return selos[:3]
    # Salário mínimo decretado com número: gasto indexado (INSS/BPC)
    # pressiona o fiscal; renda sustenta consumo. Dois canais, duas
    # classes — fato de 24/12 saía sem selo.
    if tem("salario minimo") and tem(
            "decreto", "confirma", "reajuste", "alta de", "sobe",
            "subiu", "aumento") and not tem("deve", "pode", "quer "):
        selo("pré", "pressiona",
             "Fato: salário mínimo maior reajusta benefício do INSS e "
             "BPC e pressiona o gasto público; prêmio do prazo longo "
             "tende a subir e quem tem pré longo perde na marcação.")
        selo("bolsa", "favorece",
             "Fato: o mesmo reajuste sustenta renda e consumo das "
             "famílias; varejo e serviços sentem a favor.")
        return selos[:3]
    # Imposto de exportação prorrogado/mantido: custo pra exportadora
    # (bolsa) e receita pro governo (pré) — lados opostos por classe.
    if tem("imposto de exportacao") and tem(
            "prorroga", "prorrogado", "mantem", "mantido", "confirma",
            "publica") and not tem("deve", "pode", "estuda"):
        selo("bolsa", "pressiona",
             "Fato: imposto de exportação mantido é custo pra quem "
             "exporta (petróleo e commodities); ação do setor sente.")
        selo("pré", "favorece",
             "Fato: a mesma prorrogação mantém receita do governo e "
             "alivia a necessidade de se endividar; prêmio do prazo "
             "longo tende a cair.")
        return selos[:3]
    # Tarifa/proteção e reforma tributária: canal existe, direção
    # por classe pode ser oposta — fato decidido ganha seta por
    # classe; intenção/projeção fica ▲▼ sem azul (sem número com
    # base comparável, azul seria invenção).
    if tem("tarifa sobre import", "tarifas sobre import",
           "imposto de importacao", "proteger a industria",
           "proteger industria", "protecao a industria",
           "taxar importac", "taxacao de importac"):
        if tem("prepara", "estuda", "quer ", "pretende", "planeja",
               "pode", "deve", "avalia"):
            proj("pré", None,
                 "Projeção: proteção à indústria encareceria o "
                 "importado e pressionaria preço e inflação (▼ no "
                 "pré); é intenção declarada, sem decisão nem "
                 "número com base comparável — sem azul.")
            proj("bolsa", None,
                 "Projeção: a mesma proteção sustentaria a receita "
                 "da indústria local (▲ na bolsa); intenção "
                 "declarada não é fato, por isso ▲▼ sem azul.")
        else:
            selo("pré", "pressiona",
                 "Fato: tarifa/proteção decidida encarece o "
                 "importado e pressiona preço e inflação; a curva "
                 "tende a abrir e quem tem pré longo perde.")
            selo("bolsa", "favorece",
                 "Fato: tarifa/proteção decidida sustenta a "
                 "receita da indústria local; quem está em ações "
                 "do setor ganha.")
        return selos[:3]
    if tem("reforma tributaria", "tributaria", "cbs", "ibs") and tem(
            "arrecadar", "arrecadacao", "aliquota",
            "carga tributaria"):
        proj("pré", None,
             "Projeção: arrecadação maior aliviaria a dívida e o "
             "prêmio do prazo longo (▲ no pré); sem base comparável "
             "coletada pra dizer se é mais que o esperado, sem "
             "azul.")
        proj("bolsa", None,
             "Projeção: o mesmo aumento é custo pra empresa e pode "
             "comprimir lucro (▼ na bolsa); sem o desenho final, "
             "▲▼ sem azul.")
        return selos[:3]
    # Adiamento só sela como fato/acordo publicado; elogio ou
    # opinião sobre o adiamento ("setor elogia/vê como positivo")
    # é opinião, sem selo.
    if tem("reforma tributaria", "tributaria") and (
            tem("acordo por adiamento", "adiamento segue valido",
                "adiamento aprovado", "adiamento decidido",
                "adia a reforma", "reforma tributaria adiada",
                "tributaria adiada")):
        proj("pré", None,
             "Fato com dois lados: adiamento posterga a "
             "arrecadação nova e mantém a pressão sobre a dívida "
             "(▼ no pré); sem número com base comparável, sem "
             "azul.")
        proj("bolsa", None,
             "Fato com dois lados: adiamento alivia o custo de "
             "adaptação das empresas no curto prazo (▲ na bolsa); "
             "sem saber o desenho final, ▲▼ sem azul.")
        return selos[:3]
    if not expectativa:
        # Componente subindo pressionando a inflação é fato contra o
        # pré (23/12: "Alimentos sobem 1,34% no IPCA-15 e pressionam
        # a inflação" saía sem selo); componente caindo aliviando, a
        # favor. Sem direção do componente, sem selo.
        if tem("pressiona a inflacao", "pressionam a inflacao",
               "pressiona inflacao", "pressionam inflacao") and tem(
                "sobem", "sobe", "subiu", "subiram", "em alta",
                "acelerou", "acelera"):
            selo("pré", "pressiona",
                 "Fato: componente da inflação subindo e pressionando "
                 "o índice segura o corte da Selic; a curva tende a "
                 "abrir e quem tem pré longo perde na marcação.")
        if tem("alivia a inflacao", "aliviam a inflacao",
               "alivia inflacao", "aliviam inflacao") and tem(
                "caem", "cai", "caiu", "cairam", "recua", "recuam",
                "em queda", "desacelerou", "desacelera"):
            selo("pré", "favorece",
                 "Fato: componente da inflação caindo e aliviando o "
                 "índice abre espaço pra Selic cair; o pré travado "
                 "valoriza na marcação.")
        if tem("expectativa de inflacao", "previsao de inflacao",
               "inflacao em 2027") and tem(
                "aumenta", "aumentou", "sobe", "subiu", "eleva", "elevou"):
            selo("pré", "pressiona",
                 "Fato: inflação esperada maior (revisão publicada) "
                 "segura a Selic alta; a curva tende a abrir e quem tem pré longo perde na marcação.")
        if (tem("inflacao nos eua", "inflacao dos eua",
                "inflacao americana") and tem(
                    "subiu", "sobe", "acelerou", "acelera",
                    "acima do esperado", "veio acima", "surpreendeu")
                and not tem("menos que o esperado", "abaixo do esperado",
                            "veio abaixo", "desacelerou")) or tem(
                "juros nos eua sobem", "juros nos eua subiram",
                "juros americanos sobem", "fed elevou",
                "fed eleva os juros", "fed aumentou os juros"):
            selo("pré", "pressiona",
                 "Fato: juro americano maior puxa o juro longo no Brasil pra cima; quem tem pré longo perde na marcação.")
        if tem("ipca acima", "inflacao acima do esperado"):
            selo("pré", "pressiona",
                 "Fato: inflação acima do esperado adia corte de Selic.")
        if tem("ipca abaixo", "inflacao abaixo do esperado"):
            selo("pré", "favorece",
                 "Fato: inflação abaixo do esperado abre espaço pra "
                 "Selic cair.")
        if tem("reduz previsao para juros", "reduz a de juros",
               "previsao de juros cai", "selic cai", "selic caiu",
               "corta a selic", "cortou a selic", "decide cortar"):
            selo("pré", "favorece",
                 "Fato: juro esperado menor, pré travado valoriza.")
            selo("pós", "pressiona",
                 "Fato: Selic esperada menor reduz o carrego do pós.")
        if tem("selic sobe", "selic subiu", "eleva a selic",
               "elevou a selic", "aumenta a selic", "aumentou a selic",
               "anuncia alta da selic"):
            selo("pós", "favorece",
                 "Fato: Selic maior aumenta o carrego do pós-fixado.")
            selo("pré", "pressiona",
                 "Fato: Selic maior puxa a curva, pré perde na marcação.")
        if tem("divida publica", "divida bruta") and not tem(
                "arrecadacao", "reduzir a divida", "quer ", "pretende") and tem(
                "divida sobe", "divida subiu", "federal sobe", "federal subiu", "bruta sobe", "bruta subiu", "atinge recorde", "atingiu recorde", "divida aumenta",
                "divida aumentou", "divida recorde", "divida atinge",
                "divida atingiu"):
            _selic_base = _agenda_num(
                ((expectativas or {}).get("bases") or {}).get("selic"))
            _taxa_alta = (_selic_base is not None and _selic_base >= 10)
            selo("pré", "pressiona",
                 "Fato: dívida maior faz o investidor exigir juro maior "
                 "pra emprestar ao governo por muitos anos. Juro longo "
                 "maior derruba o preço de quem já tem título prefixado "
                 "longo na marcação. "
                 + ("Quem entra agora pega a taxa que só existe porque "
                    "o juro está alto e realiza quando o ciclo virar."
                    if _taxa_alta else
                    "Quem entra agora trava a taxa de hoje e realiza "
                    "se o ciclo virar."))
            selo("IPCA+", "pressiona",
                 "Fato: dívida maior faz o investidor exigir juro real "
                 "maior no IPCA+ longo. Taxa real maior derruba o preço "
                 "de quem já tem IPCA+ longo na marcação. "
                 + ("Quem entra agora trava inflação mais a taxa que "
                    "só existe porque o juro está alto e realiza "
                    "quando o ciclo virar."
                    if _taxa_alta else
                    "Quem entra agora trava inflação mais a taxa real "
                    "de hoje e realiza se o ciclo virar."))
        return selos[:3]
    exp = expectativas or {}
    bases = exp.get("bases") or {}
    def com_base(nota, chave):
        base = bases.get(chave)
        return nota + (f" Cenário base: {base}." if base else
                       " Sem base comparável coletada.")
    _rel_eua_futuro = _release(
        ("renda e gastos", "pce", "fomc", "fed", "pmi"), divulgado=False)
    if tem("inflacao nos eua", "inflacao dos eua", "inflacao americana",
           "juros nos eua", "juros americanos", " fed ",
           "fed eleva", "fed corta") and not (
            tem("no radar", "a espera", "aguarda", "quando sair",
                "o que esperar") and _rel_eua_futuro is None):
        espera, nota = None, (
            "ainda não saiu: quando sair, pode puxar a taxa longa "
            "pra qualquer lado." if _rel_eua_futuro is not None else
            "sem direção esperada coletada, pode puxar a taxa longa "
            "pra qualquer lado.")
        if tem("acima do esperado", "antecipa altas", "alta de juros", "altas de juros",
               "deve subir", "pode subir", "elevar os juros",
               "subir os juros"):
            espera = "pressiona"
            nota = ("a projeção publicada é de juro americano maior, "
                    "que puxaria o juro longo aqui e faria quem tem pré longo perder na marcação.")
        elif tem("corte de juros", "cortar os juros", "deve cair",
                 "pode cair"):
            espera = "favorece"
            nota = ("a projeção publicada é de juro americano menor, "
                    "que alivia a taxa longa aqui.")
        proj("pré", espera, com_base(
            ("Projeção: " + nota) if nota.startswith("a projeção")
            else ("Projeção: inflação/juro dos EUA " + nota), "ust10"))
    if tem("deficit") and not tem("divida publica", "divida bruta"):
        # Déficit é fluxo, não estoque: base é o primário, sem azul.
        base_prim = bases.get("primario")
        proj("pré", None,
             "Projeção: déficit é fluxo (quanto falta no período), não "
             "o estoque da dívida. Maior que o cenário base pressiona "
             "a taxa longa (▼); menor, alivia."
             + (f" Cenário base: {base_prim} (pode ser conceito "
                "diferente do déficit do título)." if base_prim else
                " Sem cenário base coletado."))
    elif tem("divida publica", "divida bruta", "deficit"):
        # Nível projetado sem cenário base comparável NÃO ganha azul.
        # Dívida maior pressiona a taxa longa: pré/IPCA+ perdem (▼).
        import re as _re2
        espera = None
        pct = _re2.search(r"([\d.,]+)\s*%\s*(?:do\s*)?PIB",
                          titulo or "", _re2.I)
        base_div = bases.get("divida")
        base_num = None
        if base_div:
            m = _re2.search(r"([\d.,]+)%", base_div)
            if m:
                base_num = float(m.group(1).replace(".", "")
                                 .replace(",", "."))
        if tem("quer ", "pretende", "planeja", "promete"):
            espera = None
        elif tem("deve subir", "pode subir", "vai subir", "aumentar",
               "crescer"):
            espera = "pressiona"
        elif tem("deve cair", "pode cair", "vai cair", "reduzir",
                 "queda da divida"):
            espera = "favorece"
        elif pct and base_num is not None:
            proj_num = float(pct.group(1).replace(".", "")
                             .replace(",", "."))
            espera = ("pressiona" if proj_num > base_num else
                      "favorece" if proj_num < base_num else None)
        # Cenário base nominal: estoque DPF em mercado (Tesouro).
        base_dpf = bases.get("divida_dpf")
        tri = _re2.search(r"R\$\s*([\d.,]+)\s*(?:trilhões|trilhão)",
                          titulo or "", _re2.I)
        dpf_num = None
        if base_dpf:
            md = _re2.search(r"R\$\s*([\d.,]+)\s*tri", base_dpf)
            if md:
                dpf_num = float(md.group(1).replace(".", "")
                                .replace(",", "."))
        # Nominal futuro > hoje é aritmética, não expectativa: sem azul.
        if tri and dpf_num is not None:
            espera = None
            _h = _re2.search(r"em (20\d\d)", titulo or "")
            _pt = float(tri.group(1).replace(".", "").replace(",", "."))
            _cresc = round((_pt / dpf_num - 1) * 100)
            nota_base = (f" Cenário base: {base_dpf}; projeção de "
                         f"{tri.group(0)}"
                         + (f" em {_h.group(1)}" if _h else "")
                         + f" (+{_cresc}% sobre o estoque de hoje). "
                         "Dívida nominal cresce com inflação e PIB: sem "
                         "a trajetória esperada, maior que hoje não diz "
                         "se é pior que o esperado — por isso sem azul.")
        elif espera and pct:
            nota_base = (f" Cenário base: {base_div}; projeção de "
                         f"{pct.group(0)} difere dela na direção do azul.")
        elif espera and base_div:
            nota_base = (f" Cenário base: {base_div}"
                         "; azul é a direção explícita do título.")
        elif espera:
            nota_base = " Sem base comparável coletada."
        elif base_div:
            nota_base = (f" Cenário base: {base_div} — conceito "
                         "diferente da Dívida Pública Federal nominal "
                         "do título; sem o nível atual dela na base, "
                         "não dá pra dizer se o número projetado é "
                         "maior que o cenário base, por isso sem azul.")
        else:
            nota_base = (" Sem base comparável coletada, por "
                         "isso sem azul.")
        _mnum = _re2.search(r"R\$\s*[\d.,]+\s*(?:trilhões|trilhão|"
                            r"bilhões|bilhão)?", titulo or "", _re2.I)
        if _mnum and not espera:
            nota_base = (f" Número projetado no título: "
                         f"{_mnum.group(0).strip()}." + nota_base)
        porque_pre = ("Projeção: se a dívida vier maior que o cenário "
                      "base, o investidor vai exigir juro maior pra "
                      "emprestar ao governo por muitos anos. Juro longo "
                      "maior derruba o preço de quem já tem título "
                      "prefixado longo na marcação (▼); menor que o base, "
                      "o preço sobe e quem travou a taxa alta realiza "
                      "quando o ciclo virar." + nota_base)
        porque_ipca = ("Projeção: se a dívida vier maior que o cenário "
                       "base, o investidor vai exigir juro real maior "
                       "no IPCA+ longo. Taxa real maior derruba o preço "
                       "de quem já tem IPCA+ longo na marcação (▼); menor "
                       "que o base, o preço sobe e quem travou inflação "
                       "mais a taxa alta realiza quando o ciclo virar."
                       + nota_base)
        proj("pré", espera, porque_pre)
        proj("IPCA+", espera, porque_ipca)
    if tem("selic", "juros") and not tem("eua", "americanos", " fed "):
        if tem("selic sobe", "selic subir", "selic deve subir", "selic pode subir", "alta da selic",
               "elevar a selic", "subir a selic", "juros sobem",
               "alta de juros"):
            proj("pós", "favorece",
                 com_base("Projeção: Selic maior aumentaria o carrego do pós; "
                 "azul é o lado projetado.", "selic"))
            proj("pré", "pressiona",
                 com_base("Projeção: Selic maior puxaria a curva; azul é o lado "
                 "projetado.", "selic"))
        elif tem("selic cai", "selic cair", "selic deve cair", "selic pode cair", "deve cair para", "corte", "cortar a selic",
                 "juros caem", "queda de juros", "reduzir a selic"):
            proj("pré", "favorece",
                 com_base("Projeção: Selic menor valorizaria o pré travado; "
                 "azul é o lado projetado.", "selic"))
            proj("pós", "pressiona",
                 com_base("Projeção: Selic menor reduziria o carrego do pós; "
                 "azul é o lado projetado.", "selic"))
    _rel_infl_futuro = _release(("ipca-15", "ipca 15", "ipca"),
                                divulgado=False)
    # Gate é de prévia de release: inflação temática genérica (sem
    # ipca/prévia/sai/espera no título) segue projeção normal.
    _release_like = tem("ipca", "previa", "sai hoje", "sai amanha",
                        "a espera", "aguarda", "no radar",
                        "divulgacao", "quando sair")
    import re as _re_marc
    _marcador_infl = (_rel_infl_futuro is not None
                      or bool(exp.get("ipca-15"))
                      or bool(_re_marc.search(r"[\d.,]+\s*%", titulo or "")
                              and tem("consenso", "mercado espera",
                                      "economistas esperam", "focus"))
                      or not _release_like)
    if tem("ipca-15", "ipca", "inflacao") and not tem("eua", "americana") \
            and _marcador_infl:
        espera = None
        nota = (("quando sair, acima do esperado abre a curva e quem "
                 "tem pré longo perde na marcação; abaixo, o "
                 "contrário.") if _rel_infl_futuro is not None else
                ("acima do esperado abre a curva e quem tem pré longo "
                 "perde na marcação; abaixo, o contrário."))
        import re as _re_infl
        _azul_infl_ok = bool(
            _re_infl.search(r"[\d.,]+\s*%", titulo or "")
            and tem("focus", "consenso", "bloomberg", "mercado espera",
                    "economistas esperam", "projeta", "projetam")
            and (exp.get("ipca-15") or bases.get("ipca_mensal")))
        if tem("pode acelerar", "deve acelerar", "acelerar"):
            espera = "pressiona" if _azul_infl_ok else None
            nota = ("a projeção publicada é de aceleração, que abriria a "
                    "curva e faria quem tem pré longo perder na marcação.")
        elif tem("pode desacelerar", "deve desacelerar", "desacelerar"):
            espera = "favorece" if _azul_infl_ok else None
            nota = ("a projeção publicada é de desaceleração, que fecharia "
                    "a curva e faria quem tem pré longo ganhar na marcação.")
        elif tem("ipca-15") and exp.get("ipca-15"):
            # Focus do IPCA cheio não é consenso da prévia: comparar
            # com o IPCA-15 anterior inventava direção. Sem azul.
            e = exp["ipca-15"]
            if e.get("valor") is not None:
                nota = ("a referência do Focus é %s%% pro IPCA cheio "
                        "do mês inteiro (%s) — não é consenso da "
                        "prévia, por isso sem lado esperado marcado. "
                        "Prévia forte segura o corte da Selic e a "
                        "curva abre (pré longo perde na marcação); "
                        "prévia fraca faz o contrário." % (
                            str(e["valor"]).replace(".", ","),
                            e.get("rotulo", "Focus")))
        proj("pré", espera, "Projeção: inflação — " + nota if "referência do Focus" in nota else com_base("Projeção: inflação " + nota, "ipca_mensal"))
    if tem("dolar deve cair", "dolar pode cair"):
        proj("câmbio", "pressiona",
             com_base("Projeção: dólar menor reduziria o ganho de quem tem "
             "dólar; azul é o lado projetado.", "ptax"))
    if tem("dolar deve subir", "dolar pode subir"):
        proj("câmbio", "favorece",
             com_base("Projeção: dólar maior aumentaria o ganho de quem tem "
             "dólar; azul é o lado projetado.", "ptax"))
    if tem("bolsa deve subir", "ibovespa deve subir", "bolsa pode subir",
           "ibovespa pode subir"):
        proj("bolsa", "favorece",
             com_base("Projeção: bolsa maior beneficiaria quem está em ações; "
             "azul é o lado projetado.", "ibovespa"))
    if tem("bolsa deve cair", "ibovespa deve cair", "bolsa pode cair",
           "ibovespa pode cair"):
        proj("bolsa", "pressiona",
             com_base("Projeção: bolsa menor prejudicaria quem está em ações; "
             "azul é o lado projetado.", "ibovespa"))
    if tem("ormuz", "petroleo") and tem("ameaca", "restringir", "risco", "pode afetar", "pode beneficiar", "ataque"):
        proj("pré", None,
             "Projeção: choque de petróleo pressionaria a inflação e "
             "a taxa longa; sem choque, o contrário. É risco publicado, "
             "não expectativa de mercado — por isso sem azul.")
    return selos[:3]


def _tile_simples(tile: dict) -> dict:
    """Acrescenta os campos enxutos do protótipo a um tile da grade."""
    nome = tile.get("nome", "")
    valor = _valor_num(tile.get("valor"))
    delta_num = _valor_num(tile.get("delta"))
    if str(tile.get("delta", "")).strip().startswith("-"):
        delta_num = -abs(delta_num) if delta_num is not None else None
    barra = _barra_de_contexto(tile.get("contexto", "")) \
        if valor is not None else None
    delta = str(tile.get("delta") or "")
    delta_curto = (delta.replace(" vs ant.", "").replace(" vs pregão anterior", "")
                   .strip())
    if delta_curto.startswith("sem alteração") or \
            delta_curto.startswith("sem mudança"):
        delta_curto = "sem mudança"
    elif delta_curto == "acumulado 12m":
        delta_curto = "em 12 meses"
    elif delta_curto in (FORA, "sem dado na base", "sem Δ na base"):
        delta_curto = ""
    proxima = str(tile.get("proxima") or "")
    m = _re.search(r"(\d{2})/(\d{2})/\d{4}", proxima)
    valor_curto = str(tile.get("valor") or AUSENTE)
    if nome == "VIX" and valor is not None and "pts" not in valor_curto:
        valor_curto += " pts"
    if nome == "Ibovespa" and valor is not None and "pts" not in valor_curto:
        valor_curto += " pts"
    return {**tile,
            "nome_curto": _NOME_CURTO.get(nome, nome),
            "valor_curto": valor_curto,
            "delta_curto": delta_curto,
            "selo": _selo_tile(nome, valor, delta_num, barra,
                               tile.get("leitura", "")),
            "barra": barra,
            "proxima_curta": f"{m.group(1)}/{m.group(2)}" if m else None}


_CONCEITOS = [
    ("focus", "Pesquisa semanal do Banco Central com economistas de "
              "mercado: o que eles esperam para inflação, Selic, PIB e câmbio."),
    ("ipca-15", "Prévia da inflação do mês, coletada antes do IPCA cheio. "
                "Antecipa a direção; não substitui o número final."),
    ("ipca", "Inflação oficial do mês (IBGE). É o índice que corrige "
             "IPCA+ e que a meta do Banco Central persegue."),
    ("copom", "Comitê do Banco Central que decide a Selic a cada 45 dias. "
              "A decisão e o comunicado movem a curva inteira."),
    ("pnad", "Pesquisa do IBGE sobre emprego: taxa de desocupação média "
             "de três meses."),
    ("desemprego", "Taxa de desocupação (IBGE), média de três meses."),
    ("ibc", "Índice mensal de atividade do Banco Central; antecede o PIB."),
    ("pib", "Produção da economia no trimestre (IBGE)."),
    ("renda e gastos", "Renda e consumo das famílias nos EUA (BEA); "
                       "termômetro da inflação de serviços americana."),
    ("caged", "Saldo de empregos formais no mês (admissões menos demissões)."),
    ("industria", "Produção industrial do mês (IBGE)."),
    ("servicos", "Volume de serviços do mês (IBGE), maior pedaço do PIB."),
    ("varejo", "Vendas do varejo no mês (IBGE): consumo das famílias."),
    ("igp", "Índice da FGV puxado pelo preço no atacado; corrige "
            "aluguel e contrato. Não é o IPCA da meta nem corrige IPCA+."),
    ("inpc", "Inflação da cesta de menor renda (IBGE); reajusta "
             "benefício e salário. Não é o IPCA da meta."),
    ("credito", "Nota do Banco Central sobre crédito: quanto se "
                "empresta, a que taxa e quanto está atrasado."),
    ("fiscais", "Contas do setor público (Banco Central): resultado "
                "primário e dívida bruta do mês."),
    ("primario", "Receita menos despesa do governo central, antes dos "
                 "juros da dívida (Tesouro Nacional)."),
    ("ata", "Registro da reunião de juros: o tom sobre os próximos "
            "passos, sem decisão nova."),
]


def _CONCEITO_AGENDA(evento: str, regiao: str = "") -> str:
    texto = _sem_acento(evento)
    # Conceito pelo dado, não pela fonte: Eurostat genérico não explica
    # HICP, desemprego nem varejo. Conceito brasileiro só em evento do
    # Brasil (indústria da China não herda "(IBGE)").
    fora = _sem_acento(regiao) not in ("", "br", "brasil")
    especificos = (
        ("pmi", "Pesquisa com gerentes de compras: acima de 50, "
                "atividade expandindo; abaixo, contraindo."),
        ("hicp", "Inflação ao consumidor da zona do euro (Eurostat)."),
        ("desemprego", "Taxa de desemprego da zona do euro (Eurostat)."),
        ("precos ao produtor", "Preços na porta da fábrica na zona do "
                               "euro (Eurostat): antecedem a inflação "
                               "ao consumidor."),
        ("varejo", "Vendas do varejo na zona do euro (Eurostat)."),
        ("producao industrial", "Produção industrial da zona do euro "
                                "(Eurostat)."),
        ("comercio internacional", "Exportações menos importações: "
                                   "saldo do comércio com o exterior."),
        ("conta corrente", "Resultado com o exterior: comércio, "
                           "serviços, juros e dividendos."),
        ("pib", "Produção da economia da zona do euro no trimestre "
                "(Eurostat)."),
    )
    if fora:
        for chave, conceito in especificos:
            if chave in texto:
                return conceito
        if "renda e gastos" in texto:
            return ("Renda e consumo das famílias nos EUA; termômetro "
                    "da inflação de serviços americana.")
        return ""
    for chave, conceito in _CONCEITOS:
        if chave in texto:
            return conceito
    return ""


class Exportador:
    def __init__(self, raiz: Path, agora: datetime):
        self.raiz = Path(raiz)
        self.agora = agora
        self.m = _modulos(self.raiz)
        self.pd = self.m["term"].pd
        self.ausencias: list[dict] = []

    # ---------------------------------------------------------- auditoria
    def auditoria(self):
        term, trust = self.m["term"], self.m["data_trust_lens"]
        try:
            payload = json.loads(
                (self.raiz / "data/status_painel.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = None
        report = trust.build_data_trust_report(payload, now=self.agora)
        self.report = report
        self.approved = term.approved_sources(report)
        bases = [{
            "nome": item["name"],
            "estado": item["state"],  # ok | atencao | erro
            "referencia": item["reference"],
            "fonte": item["institution"],
            "usada_em": item["used_in"],
            "mensagem": item["message"],
            "acao": item["action"],
            "cadencia": item["cadence"],
        } for item in report["items"]]
        for base in bases:
            if base["estado"] != "ok":
                self.ausencias.append({
                    "secao": base["nome"],
                    "motivo": f"{base['estado']}: {base['mensagem']} "
                              f"(referência {base['referencia']})",
                })
        return {
            "ok": report["ok_count"],
            "total": report["total"],
            "erros": report["error_count"],
            "atencao": report["attention_count"],
            "bases": bases,
            "gerada_em": report["generated"],
            "vigente": bool(report["audit_current"]),
            "titulo": report["title"],
            "resumo": report["summary"],
            # Coleta parcial confessa no dado publicado (status_coleta.json
            # gravado por atualiza_dados_pesados.py); ausente = None honesto.
            "coleta": self._status_coleta(),
            "observacoes": [
                "Alguns números fiscais e do setor externo (dívida, "
                "resultado do governo, balança comercial e prévia da "
                "inflação) ainda não têm uma linha própria nesta "
                "auditoria. Eles aparecem sempre com fonte e data, e "
                "saem da leitura quando a referência passa de 3 "
                "meses (com 3 meses, entram em atenção).",
            ],
        }

    def _status_coleta(self):
        try:
            payload = json.loads(
                (self.raiz / "data/status_coleta.json").read_text(
                    encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(payload, dict) or "status" not in payload:
            return None
        return {
            "status": payload.get("status"),
            "gerado_em": payload.get("gerado_em"),
            "coletores_ok": payload.get("coletores_ok"),
            "falhas": payload.get("falhas") or [],
        }

    def ok(self, fonte: str) -> bool:
        return fonte in self.approved

    def auditadas(self) -> set:
        """Nomes que a auditoria vigente conhece (ok ou não)."""
        report = getattr(self, "report", None) or {}
        return {str(i.get("name")) for i in report.get("items") or []}

    def ok_base_nova(self, fonte: str) -> bool:
        """Base nova (23/12): aprovada entra; auditoria antiga que
        ainda não a conhece não a apaga (frescor na linha protege);
        conhecida e fora da leitura, sai."""
        return self.ok(fonte) or fonte not in self.auditadas()

    def ausente(self, secao: str, motivo: str):
        if not any(a["secao"] == secao for a in self.ausencias):
            self.ausencias.append({"secao": secao, "motivo": motivo})

    # ------------------------------------------------- retrato aprovado
    def _serie(self, relativa: str):
        return self.m["term"]._series(self.raiz, relativa)

    def _primario12(self):
        """Primário 12m: CSV é data,valor_bi (mensal); _serie lê
        data,valor e nunca traria valor_bi — linha/base sumiam."""
        term = self.m["term"]
        prim = term.read_csv(
            self.raiz, "data/fiscal/resultado_primario_gc_bi.csv")
        if prim.empty or "valor_bi" not in prim.columns:
            return prim
        prim = prim.copy()
        prim["data"] = self.pd.to_datetime(prim["data"], errors="coerce")
        prim["acum12"] = self.pd.to_numeric(
            prim["valor_bi"], errors="coerce").rolling(12).sum()
        return prim.dropna(subset=["data", "acum12"]).sort_values("data")

    def _ultimo(self, frame):
        if frame is None or frame.empty:
            return None, None, None
        last = frame.iloc[-1]
        delta = (float(last["valor"]) - float(frame.iloc[-2]["valor"])
                 if len(frame) >= 2 else None)
        return float(last["valor"]), delta, last["data"]

    def _contexto(self, frame, *, decimais=2, sufixo="%", prefixo="",
                  janela_anos=None, min_obs=12) -> str:
        """Onde o nível está na própria história: percentil + faixa.

        Percentil sem janela declarada é precisão falsa: o texto diz a
        janela, o nº de observações e a faixa. Série curta/ausente vira
        ausência declarada, nunca contexto inventado.
        """
        term = self.m["term"]
        if frame is None or frame.empty or "valor" not in frame.columns:
            return ("sem série histórica na base aprovada para "
                    "contextualizar o nível")
        serie = frame.dropna(subset=["data", "valor"]).sort_values("data")
        if janela_anos:
            corte = serie.iloc[-1]["data"] - self.pd.DateOffset(years=janela_anos)
            janela = serie[serie["data"] > corte]
            if len(janela) >= min_obs:
                serie = janela
        valores = [float(v) for v in serie["valor"]]
        if len(valores) < min_obs:
            return (f"série curta na base ({len(valores)} "
                    f"{'observação' if len(valores) == 1 else 'observações'} desde "
                    f"{_mes_ano(serie.iloc[0]['data'])}): sem percentil "
                    "confiável para contextualizar")
        atual = valores[-1]
        pct = self.m["abertura"].percentile_rank(valores, atual)
        inicio = _mes_ano(serie.iloc[0]["data"])
        # Janela da faixa declarada em duração, mesma régua em todo tile:
        # alvo últimos 5 anos; base curta declara o tamanho real em vez
        # de "desde jan/2026" obrigar o leitor a fazer a conta.
        meses_janela = max(1, round(
            (serie.iloc[-1]["data"] - serie.iloc[0]["data"]).days / 30.44))
        if meses_janela >= 54:
            janela_txt = "janela de 5 anos"
        elif meses_janela >= 24:
            janela_txt = (f"janela de {meses_janela // 12} anos "
                          "(base curta)")
        else:
            janela_txt = (f"janela de {meses_janela} "
                          f"{'mês' if meses_janela == 1 else 'meses'} "
                          "(base curta)")
        faixa = (f"faixa de {_moeda(prefixo, min(valores), decimais, sufixo)} "
                 f"a {_moeda(prefixo, max(valores), decimais, sufixo)}")
        if pct is None:
            return (f"{faixa} desde {inicio} ({janela_txt}, "
                    f"{len(valores)} "
                    f"{'observação' if len(valores) == 1 else 'observações'}).")
        if pct < 1:
            posicao = "é a menor leitura da janela"
        elif pct > 99:
            posicao = "é a maior leitura da janela"
        else:
            posicao = (f"só cerca de {term.fmt_br(pct, 0)}% das leituras "
                       "foram menores")
        ponto = "" if faixa.endswith(".") else "."
        return (f"Percentil {term.fmt_br(pct, 0)} desde {inicio} "
                f"({janela_txt}, {len(valores)} "
                f"{'observação' if len(valores) == 1 else 'observações'}): "
                f"{posicao}; {faixa}{ponto}")

    def _serie_mundo(self, coluna: str):
        """Série (data_ref, valor) de uma coluna de mercados globais."""
        term = self.m["term"]
        if not self.ok(term.SRC_MUNDO):
            return self.pd.DataFrame(columns=["data", "valor"])
        frame = term._world_frame(self.raiz)
        if frame.empty or coluna not in frame.columns:
            return self.pd.DataFrame(columns=["data", "valor"])
        base = coluna
        for ending in ("_nivel", "_usd"):
            if base.endswith(ending):
                base = base[: -len(ending)]
                break
        ref = f"{base}_data_ref"
        if ref not in frame.columns:
            # Sem a coluna de referência própria, a única data disponível
            # seria a da coleta (coluna ``data`` do snapshot), que repete
            # fechamento antigo como se fosse do dia. Série sem data
            # comprovável fica fora, não datada pela coleta.
            return self.pd.DataFrame(columns=["data", "valor"])
        datas = frame[ref]
        serie = self.pd.DataFrame({
            "data": self.pd.to_datetime(datas, errors="coerce"),
            "valor": self.pd.to_numeric(frame[coluna], errors="coerce"),
        }).dropna().sort_values("data").drop_duplicates("data", keep="last")
        return serie.reset_index(drop=True)

    def _serie_curva(self, anos: int, coluna: str):
        """Série do vértice da curva ANBIMA por data (se houver histórico)."""
        term = self.m["term"]
        if not self.ok(term.SRC_CURVAS):
            return self.pd.DataFrame(columns=["data", "valor"])
        frame = term._curve_frame(self.raiz)
        if frame.empty or coluna not in frame.columns:
            return self.pd.DataFrame(columns=["data", "valor"])
        linhas = []
        for data_curva, parte in frame.groupby("data_curva"):
            distancias = (parte["PRAZO_DU"] - anos * 252).abs()
            if distancias.min() > TOLERANCIA_VERTICE_DU:
                # Curva truncada nesta data: sem vértice dentro da
                # tolerância, a data fica fora da série do prazo pedido.
                continue
            nearest = parte.iloc[distancias.argsort().iloc[0]]
            valor = _num(nearest[coluna])
            if valor is not None:
                linhas.append({"data": data_curva, "valor": valor})
        if not linhas:
            return self.pd.DataFrame(columns=["data", "valor"])
        return self.pd.DataFrame(linhas).sort_values("data").reset_index(drop=True)

    def retrato(self) -> dict:
        """Monta o ``data`` que investment_lens/risk_lens/abertura consomem.

        Espelha ``_raw_overview_data`` + ``_overview_data`` do painel, mas
        sem importar o monolito Streamlit e sem o bloqueio total: cada
        chave só entra se a base correspondente estiver aprovada.
        """
        term = self.m["term"]
        data: dict = {"selic": {}, "ipca": {}, "ibc": {}, "pib": {},
                      "atividade": {}, "pnad": {}, "divida": {},
                      "credito": {}, "world": {}}
        if self.ok(term.SRC_SELIC):
            valor, _, ref = self._ultimo(
                self._serie("data/curto_prazo/selic_meta_aa.csv"))
            if valor is not None:
                data["selic"] = {"valor": valor, "data": ref,
                                 "referencia": ref.strftime("%d/%m/%Y")}
        if self.ok(term.SRC_IPCA):
            ipca12 = term.ipca_12m_series(self.raiz)
            valor, _, ref = self._ultimo(ipca12)
            mensal, _, _ = self._ultimo(
                self._serie("data/precos/ipca_mensal_ibge.csv"))
            if valor is not None:
                data["ipca"] = {"acum_12m": valor, "mensal": mensal,
                                "data": ref,
                                "referencia": ref.strftime("%m/%Y")}
        if self.ok(term.SRC_IBC):
            valor, _, ref = self._ultimo(term.ibc_monthly_series(self.raiz))
            if valor is not None:
                data["ibc"] = {"mm_pct": valor, "data": ref,
                               "referencia": ref.strftime("%m/%Y")}
        if self.ok("PIB trimestral"):
            pib = term.read_csv(self.raiz, "data/atividade/pib_trimestral.csv")
            if not pib.empty and "pib_qoq" in pib.columns:
                pib = pib.copy()
                pib["data"] = self.pd.to_datetime(pib["data"], errors="coerce")
                pib = pib.dropna(subset=["data"]).sort_values("data")
                last = pib.iloc[-1]
                data["pib"] = {
                    "pib_qoq": _num(last.get("pib_qoq")),
                    "pib_yoy": _num(last.get("pib_yoy")),
                    "pib_4t": _num(last.get("pib_4t")),
                    "data": last["data"],
                    "referencia": last["data"].strftime("%m/%Y"),
                }
        for chave, fonte, caminho in (
                ("pim", "Indústria", "data/atividade/pim_pf.csv"),
                ("pms", "Serviços", "data/atividade/pms.csv"),
                ("pmc", "Varejo", "data/atividade/pmc.csv")):
            if not self.ok(fonte):
                continue
            frame = term.read_csv(self.raiz, caminho)
            if frame.empty or "var_mom" not in frame.columns:
                continue
            frame = frame.copy()
            frame["data"] = self.pd.to_datetime(frame["data"], errors="coerce")
            frame["valor"] = self.pd.to_numeric(frame["var_mom"], errors="coerce")
            frame = frame.dropna(subset=["data", "valor"]).sort_values("data")
            if not frame.empty:
                last = frame.iloc[-1]
                data["atividade"][chave] = {
                    "mm_pct": float(last["valor"]), "data": last["data"],
                    "referencia": last["data"].strftime("%m/%Y")}
        if self.ok("Desemprego"):
            pnad = term.read_csv(
                self.raiz, "data/mercado_trabalho/pnad_desemprego.csv")
            if not pnad.empty and "valor" in pnad.columns:
                last = pnad.iloc[-1]
                data["pnad"] = {
                    "nivel": _num(last.get("valor")),
                    "referencia": str(last.get("periodo_label") or AUSENTE),
                    # período móvel: mês final do trimestre (periodo_codigo
                    # YYYYMM), nunca outubro fixo do ano da observação.
                    "data": (self.pd.Timestamp(
                        int(str(last.get("periodo_codigo"))[:4]),
                        int(str(last.get("periodo_codigo"))[4:6]), 1)
                        if str(last.get("periodo_codigo") or "").isdigit()
                        and len(str(last.get("periodo_codigo"))) == 6
                        else None),
                }
        # Dívida: sem base própria na auditoria (paridade com o painel);
        # o filtro de recência abaixo ainda pode retirá-la se vencer.
        divida = self._serie("data/fiscal/divida_bruta_pct_pib.csv")
        if len(divida) >= 13:
            last = divida.iloc[-1]
            data["divida"] = {
                "nivel": float(last["valor"]),
                "d12_pp": float(last["valor"] - divida.iloc[-13]["valor"]),
                "data": last["data"],
                "referencia": last["data"].strftime("%m/%Y"),
            }
        if self.ok(term.SRC_CREDITO):
            for chave, arquivo in (
                    ("juros_total", "taxa_media_juros_total.csv"),
                    ("juros_pf", "taxa_media_juros_pf.csv"),
                    ("inadimplencia_total", "inadimplencia_total.csv"),
                    ("credito_pib", "credito_em_relacao_ao_pib.csv")):
                valor, delta, ref = self._ultimo(
                    self._serie(f"data/credito/{arquivo}"))
                if valor is not None:
                    data["credito"][chave] = {
                        "valor": valor, "var_mensal_pp": delta, "data": ref,
                        "referencia": ref.strftime("%m/%Y")}
        if self.ok(term.SRC_MUNDO):
            world = term._world_frame(self.raiz)
            for coluna in ("vix_nivel", "ust_10y", "sp500_nivel",
                           "ouro_usd", "wti_usd"):
                valor, _, ref = term._world_last(world, coluna)
                if valor is not None:
                    data["world"][coluna] = valor
                    # Chave explícita: ust_10y -> ust_10y_data_ref (o
                    # rsplit gerava ust_data_ref e o filtro de recência
                    # nunca enxergava o UST velho).
                    data["world"][coluna + "_data_ref"] = ref
        # Recência por cadência: valor vencido sai antes de qualquer leitura.
        return self.m["data_freshness"].filter_overview(data, now=self.agora)

    # ------------------------------------------------------------ seções
    def _manchete(self, data, agenda, mudou, selic, ipca12, sem_insumo,
                  noticias=None):
        """Manchete que agrega pro assessor: gatilho + movimento, não óbvio.

        Prioridade: dado alto impacto nos próximos 3 dias > movimento
        semanal relevante > próximo gatilho. Sem nada, diz isso e aponta
        o próximo dado. Nunca frase de regime genérica.
        """
        term = self.m["term"]
        if sem_insumo:
            return ("Sem leitura aprovada hoje",
                    "As bases fora da cadência estão declaradas em Dados & Fontes.")
        semana = {}
        for m in mudou or []:
            texto = str(m.get("semana") or "")
            if "na semana" in texto and "indisponível" not in texto:
                semana[m["rotulo"]] = (_valor_num(texto), texto)
        mov = []
        dolar = semana.get("Dólar PTAX venda")
        if dolar and dolar[0] is not None and abs(dolar[0]) >= 0.7:
            mov.append(f"dólar {'caiu' if dolar[0] < 0 else 'subiu'} "
                       f"{term.fmt_br(abs(dolar[0]), 2, '%')} na semana")
        ibov = semana.get("Ibovespa")
        if ibov and ibov[0] is not None and abs(ibov[0]) >= 1.0:
            mov.append(f"bolsa {'caiu' if ibov[0] < 0 else 'subiu'} "
                       f"{term.fmt_br(abs(ibov[0]), 2, '%')} na semana")
        # Pregão de hoje manda sobre a semana (22/12: manchete dizia
        # "dólar caiu 2,13% na semana" com Ibovespa caindo >1% e dólar
        # subindo hoje nas notícias — contradizia o dia). Fato fresco
        # intraday (hoje, até 6h, com hora da fonte) vira a cláusula
        # de movimento; a semana só entra no subtítulo, e só quando
        # vai na direção contrária, pra não parecer contradição.
        hoje_mov, hoje_dir = [], {}
        agora = getattr(self, "agora", None)
        frescas = []
        for n in noticias or []:
            pub = str(n.get("publicado_em") or "")
            if not pub or agora is None:
                continue
            try:
                instante = datetime.fromisoformat(pub)
            except ValueError:
                continue
            if instante.tzinfo is None:
                instante = instante.replace(tzinfo=TZ)
            idade_h = (agora - instante).total_seconds() / 3600.0
            if instante.date() == agora.date() and 0 <= idade_h <= 6:
                frescas.append((instante, _sem_acento(n.get("titulo"))))
        for instante, titulo in sorted(frescas, reverse=True):
            for ativo, rotulo in (("ibovespa", "bolsa"), ("dolar", "dólar")):
                if rotulo in hoje_dir:
                    continue
                m = _re.search(
                    rf"\b{ativo}\b.{{0,40}}?\b(cai|sobe|recua|avanca|"
                    rf"queda|alta|baixa|negativo|positivo)\b\s*(mais de\s*)?"
                    rf"(\d{{1,2}}(?:[.,]\d{{1,2}})?\s*%)?", titulo)
                if not m:
                    continue
                # Movimento do dia só com magnitude relevante
                # (23/12/2026, Wallace: "bolsa sobe hoje e dólar
                # sobe hoje" é cláusula fraca e redundante). Sem
                # número no título da notícia, não entra.
                if not m.group(3):
                    continue
                mag = float(m.group(3).replace("%", "").strip()
                            .replace(",", "."))
                if mag < (0.7 if rotulo == "bolsa" else 0.4):
                    continue
                direcao = -1 if m.group(1) in ("cai", "recua", "queda", "baixa", "negativo") else 1
                verbo = "cai" if direcao < 0 else "sobe"
                numero = f" {m.group(2) or ''}{m.group(3)}"
                hoje_dir[rotulo] = direcao
                hoje_mov.append(f"{rotulo} {verbo}{numero} hoje")
        # Sem pregão no Brasil hoje, movimento "hoje" de bolsa/dólar
        # não entra na manchete (feriado não tem pregão pra subir).
        try:
            import feriados_mercado as _fer
            _br_hoje = _fer.eh_pregao(
                agora.date(), "BR_B3",
                path=self.raiz / "data/calendario/feriados_mercado.json") \
                if agora is not None else None
        except Exception:
            _br_hoje = None
        if _br_hoje is False:
            hoje_mov, hoje_dir = [], {}
        # Bolsa primeiro (é o pregão), dólar depois.
        hoje_mov.sort(key=lambda t: 0 if t.startswith("bolsa") else 1)
        semana_contra = []
        for rotulo, chave in (("dólar", "Dólar PTAX venda"),
                              ("bolsa", "Ibovespa")):
            sem = semana.get(chave)
            if (rotulo in hoje_dir and sem and sem[0] is not None
                    and sem[0] * hoje_dir[rotulo] < 0
                    and abs(sem[0]) >= (0.7 if rotulo == "dólar" else 1.0)):
                semana_contra.append(
                    f"{rotulo} {'caiu' if sem[0] < 0 else 'subiu'} "
                    f"{term.fmt_br(abs(sem[0]), 2, '%')}")
        mov_manchete = hoje_mov or mov
        def junta_mov(itens):
            # "dólar caiu X na semana e bolsa subiu Y na semana" repete
            # a janela: ela entra uma vez, no fim.
            itens = list(itens[:2])
            if len(itens) == 2 and all(t.endswith(" na semana")
                                       for t in itens):
                itens[0] = itens[0][:-len(" na semana")]
            return " e ".join(itens)
        nota_semana = (" Na semana, porém, " + " e ".join(semana_contra)
                       + "." if semana_contra else "")
        # Fato brasileiro primeiro: dado do Brasil de alto impacto em até
        # 5 dias manda na manchete, mesmo se um dado de fora sair antes
        # (23/12/2026: IPCA-15 no mesmo dia do BEA virou "renda e gastos").
        def _dias(e):
            d = e.get("dias")
            return 99 if d is None else d
        # Divulgado não é gatilho futuro: sai do "hoje sai" e do
        # próximo dado (23/12/2026, IPCA-15 das 09:00).
        futuros = [e for e in agenda if not e.get("divulgado")]
        alto_br = [e for e in futuros
                   if "alto" in _sem_acento(e.get("impacto"))
                   and _sem_acento(e.get("regiao")) in ("brasil", "br")
                   and _dias(e) <= 5]
        alto = alto_br or [e for e in futuros
                           if "alto" in _sem_acento(e.get("impacto"))
                           and _dias(e) <= 3]
        alto.sort(key=_dias)
        proximo = futuros[0] if futuros else None
        divulgados_hoje = [e for e in agenda if e.get("divulgado")
                           and _dias(e) == 0
                           and "alto" in _sem_acento(e.get("impacto"))]
        divulgados_hoje.sort(
            key=lambda e: 0 if _sem_acento(e.get("regiao"))
            in ("brasil", "br") else 1)
        def quando(e):
            return ("hoje" if e.get("dias") == 0 else
                    "amanhã" if e.get("dias") == 1 else
                    f"em {e.get('dias')} dias ({str(e.get('data'))[:5]})")
        def nome_evento(e):
            # Nome completo, com país: "renda e gastos pessoais" solto não
            # diz onde nem o que é (Wallace, 21/12/2026).
            texto = _sem_acento(e.get("evento"))
            regiao = _sem_acento(e.get("regiao"))
            if "ipca-15" in texto or "ipca 15" in texto:
                return "prévia da inflação (IPCA-15)"
            if "copom" in texto:
                return "decisão de juros do Copom"
            if "igp" in texto:
                return "IGP-M da FGV, o índice do atacado e dos aluguéis"
            if "inpc" in texto:
                return "INPC, a inflação da cesta de menor renda"
            if "hicp" in texto:
                return "inflação da zona do euro (HICP)"
            if "cpi" in texto:
                return "inflação ao consumidor dos EUA (CPI)"
            if "precos ao produtor" in texto or "ppi" in texto:
                return "preços ao produtor (PPI), na porta da fábrica"
            if "ipca" in texto:
                return "IPCA do mês, a inflação oficial"
            if "focus" in texto:
                return "Focus dos economistas"
            if "renda e gastos" in texto:
                return "renda e gastos das famílias nos EUA"
            if "pmi" in texto and regiao == "china":
                return "PMI da China (atividade da indústria e dos serviços)"
            nome = str(e.get("evento") or "dado").split("(")[0].strip().lower()
            # Sigla não vira minúscula na manchete (24/12: "sai igp-m").
            for _sigla in ("igp-m", "ipca-15", "ipca", "pmi", "pib",
                           "fomc", "hicp", "ppi", "pnad"):
                nome = _re.sub(rf"\b{_sigla}\b", _sigla.upper(), nome)
            nome = _re.sub(r"\bcaged\b", "Caged", nome)
            pais = {"eua": " nos EUA", "china": " na China",
                    "europa": " na Europa"}.get(regiao, "")
            if pais and pais.strip().split()[-1].lower() not in nome:
                nome += pais
            return nome
        def porque_importa(e):
            texto = _sem_acento(e.get("evento"))
            if "ipca-15" in texto or "ipca 15" in texto:
                return ("é a prévia do IPCA: antecipa a inflação do mês e "
                        "mexe na expectativa de quando a Selic cai")
            if "copom" in texto:
                return "decide a Selic e o tom do comunicado move a curva inteira"
            if "igp" in texto:
                return ("acima do esperado, o "
                        "reajuste de aluguel e contrato fica maior e o "
                        "sinal de atacado reforça a cautela com a Selic")
            if "inpc" in texto:
                return ("reajusta benefício e salário, sem decidir a "
                        "Selic sozinho")
            if "hicp" in texto:
                return ("é a régua do Banco Central Europeu: forte, "
                        "segura o alívio do juro global e pressiona "
                        "dólar e curva aqui")
            if "cpi" in texto:
                return ("é a régua do Fed: forte, segura o corte lá "
                        "fora e pressiona dólar e juro longo aqui")
            if "precos ao produtor" in texto or "ppi" in texto:
                return ("preço na fábrica antecede a inflação ao "
                        "consumidor e segura o alívio do juro lá fora")
            if "ipca" in texto:
                return ("é a inflação oficial: acima do esperado, o Banco "
                        "Central demora a baixar a Selic")
            if "focus" in texto:
                return ("mostra se os economistas revisaram inflação e Selic "
                        "pra cima ou pra baixo")
            if "renda e gastos" in texto:
                return ("termômetro do consumo e da inflação de serviços nos "
                        "EUA, que puxa o juro americano e o dólar")
            porque = str(e.get("porque") or "").split(". ")[0].strip()
            return porque[:1].lower() + porque[1:] if porque else ""
        if divulgados_hoje:
            # Manchete pós-divulgação: fato na mesa, resultado vs
            # esperado vs anterior, consequência e próximo gatilho.
            # Nunca "hoje sai"/"antes do dado" depois do dado.
            e = divulgados_hoje[0]
            nome = nome_evento(e)
            nome = nome[:1].upper() + nome[1:]
            resultado = str(e.get("resultado_curto") or "")
            surpresa = str(e.get("surpresa") or "")
            if resultado:
                manchete = f"{nome} veio em {resultado}"
                if surpresa:
                    manchete += f", {surpresa}"
            else:
                manchete = (f"{nome} já saiu hoje; resultado ainda "
                            "não entrou na base")
            # Divulgado: manchete é o fato; movimento só intradiário
            # com magnitude, semana não entra de carona.
            if hoje_mov:
                manchete += "; " + " e ".join(hoje_mov[:2])
            # Subtítulo pós é só consequência: esperado/anterior
            # ficam na linha da agenda, manchete já deu resultado e
            # surpresa — repetir aqui é redundância (23/12).
            leitura = str(e.get("leitura_pos") or "").rstrip(".")
            subtitulo = (f"{leitura[:1].upper() + leitura[1:]}."
                         if leitura else "")
            # Próximo gatilho só se estiver perto; daqui a 5 dias
            # é agenda, não manchete.
            if proximo and _dias(proximo) <= 2:
                subtitulo += (f" Próximo: {nome_evento(proximo)}, "
                              f"{quando(proximo)}.")
            return manchete, subtitulo + nota_semana
        if alto:
            e = alto[0]
            manchete = f"{quando(e).capitalize()} sai {nome_evento(e)}"
            if mov_manchete:
                manchete += "; " + junta_mov(mov_manchete)
            ant = str(e.get("anterior_curto") or "")
            esp = str(e.get("expectativa_curta") or "")
            bits = [f"{e.get('data')} {e.get('hora') or ''}".strip()]
            texto_ev = _sem_acento(e.get("evento"))
            outra_serie = esp.startswith("referência") or \
                "focus ipca cheio" in _sem_acento(esp) or \
                "focus fim de ano" in _sem_acento(esp)
            if outra_serie:
                # Máximo informativo sem chamar Focus de esperado
                # (Wallace 22/12): anterior datado, mesmo mês do ano
                # passado, ausência de consenso declarada, referência
                # com coleta e a diferença de janela que impede
                # comparar os dois números como se fossem um só.
                meses = ("jan", "fev", "mar", "abr", "mai", "jun",
                         "jul", "ago", "set", "out", "nov", "dez")
                mant = _re.search(r"\((\d{1,2})/(\d{4})\)",
                                  str(e.get("anterior") or ""))
                ant_ref = (f" em {meses[int(mant.group(1)) - 1]}/"
                           f"{mant.group(2)[2:]}" if mant else "")
                if ant:
                    bits.append(f"anterior {ant}{ant_ref}")
                ano = str(e.get("ano_passado") or "")
                if ano:
                    bits.append(f"ano passado {ano}")
                if "ipca-15" in texto_ev or "ipca 15" in texto_ev:
                    bits.append("sem consenso da prévia coletado")
                    mcoleta = _re.search(
                        r"coleta até (\d{2}/\d{2})/\d{4}",
                        str(e.get("expectativa") or ""))
                    coleta = (f" (coleta até {mcoleta.group(1)})"
                              if mcoleta else "")
                    ref = esp if esp.startswith("referência") else \
                        f"referência Focus IPCA cheio: {esp.split(' · ')[0]}"
                    bits.append(ref + coleta)
                    subtitulo = " · ".join(bits) + (
                        " — prévia e Focus medem janelas diferentes: "
                        "referência, não o mesmo esperado. Prévia "
                        "forte segura o corte da Selic; fraca abre "
                        "espaço pra ele.") + nota_semana
                    return manchete, subtitulo
                bits.append("sem consenso da decisão na base")
                bits.append(esp if esp.startswith("referência")
                            else f"referência: {esp}")
            else:
                if ant:
                    bits.append(f"anterior {ant}")
                if esp:
                    bits.append(f"esperado {esp}")
                elif "ipca-15" in texto_ev or "ipca 15" in texto_ev:
                    bits.append("sem consenso da prévia coletado")
                ano = str(e.get("ano_passado") or "")
                if ano and "ipca" in texto_ev:
                    bits.append(f"ano passado {ano}")
            importa = porque_importa(e)
            subtitulo = " · ".join(bits) + (f" — {importa.rstrip('.')}." if importa else ".")
            return manchete, subtitulo + nota_semana
        if mov_manchete:
            manchete = junta_mov(mov_manchete).capitalize()
            subtitulo = (f"Próximo gatilho: {nome_evento(proximo)} "
                         f"{quando(proximo)}." if proximo else
                         "Sem dado de alto impacto nos próximos dias.")
            return manchete, subtitulo + nota_semana
        if proximo:
            return (f"Sem gatilho novo hoje; próximo dado é "
                    f"{nome_evento(proximo)}, {quando(proximo)}",
                    "Semana sem movimento relevante em dólar e bolsa — "
                    "nada muda na leitura até esse dado sair.")
        if not agenda:
            # Agenda ausente/fora da leitura não é "sem dado": declarar,
            # pra manchete não contradizer agenda nem frase do montador.
            return ("Agenda indisponível nesta edição",
                    "Sem agenda aprovada nesta edição: não dá pra "
                    "afirmar o próximo gatilho — confira a data antes "
                    "de usar fato datado na mensagem ao cliente.")
        return ("Sem gatilho novo hoje",
                "Nenhum dado de alto impacto na agenda de 30 dias.")

    # --------------------------------------- janelas Selic/IPCA (H)
    def _reunioes_copom(self) -> list:
        """Reuniões do Copom do calendário BCB coletado (agenda).

        Dias consecutivos de "Copom (reunião)" formam uma reunião
        (início, fim=decisão). Sem agenda aprovada ou sem o evento
        na base, lista vazia — decisão/próximo Copom viram null
        declarado, nunca data de memória.
        """
        term = self.m["term"]
        if not self.ok(term.SRC_AGENDA):
            return []
        raw = term.read_csv(self.raiz, "data/agenda/agenda_releases.csv")
        if raw.empty or not {"data", "evento"} <= set(raw.columns):
            return []
        copom = raw[raw["evento"].astype(str)
                    .str.contains("Copom (reunião)", regex=False)]
        datas = sorted({self.pd.Timestamp(d).normalize() for d in
                        self.pd.to_datetime(copom["data"],
                                            errors="coerce").dropna()})
        reunioes = []
        for dia in datas:
            if reunioes and (dia - reunioes[-1][1]).days == 1:
                reunioes[-1] = (reunioes[-1][0], dia)
            else:
                reunioes.append((dia, dia))
        return reunioes

    def _proximo_copom(self):
        """Próxima reunião do Copom (a agenda de 30 dias pode não
        alcançá-la; o calendário coletado alcança)."""
        hoje = self.pd.Timestamp(self.agora.replace(tzinfo=None)).normalize()
        for inicio, fim in self._reunioes_copom():
            if fim >= hoje:
                return {"inicio": inicio.strftime("%d/%m/%Y"),
                        "fim": fim.strftime("%d/%m/%Y"),
                        "decisao": fim.strftime("%d/%m/%Y"),
                        "fonte": "calendário do BCB (agenda coletada)"}
        return None

    def _selic_janelas(self) -> dict:
        """{decisao, ano, m12, ciclo} da Selic meta, delta em p.p.

        decisao: variação da última decisão do Copom (0 se manteve),
        lida da série contra o calendário coletado; faixa = mín–máx
        de toda a série disponível, rotulada pelo que ela sustenta.
        ano: ano-calendário até aqui contra o nível no fechamento
        de dezembro anterior, faixa do ano. m12: vs ~12 meses
        atrás, faixa 12 meses. ciclo: desde a mínima do ciclo de
        alta, faixa do ciclo. Sem base aprovada ou sem observação
        na tolerância, janela null.
        """
        term, abertura = self.m["term"], self.m["abertura"]
        nulas = {"decisao": None, "ano": None, "m12": None,
                 "ciclo": None}
        if not self.ok(term.SRC_SELIC):
            return nulas
        frame = self._serie("data/curto_prazo/selic_meta_aa.csv")
        if frame is None or len(frame) < 2:
            return nulas
        pairs = list(zip(frame["data"], frame["valor"]))
        por_data = abertura._pares_limpos(pairs)
        datas = sorted(por_data)
        ultima, atual = datas[-1], por_data[datas[-1]]
        out = dict(nulas)
        # Decisão: última reunião encerrada antes da última
        # observação (a série já reflete a decisão) e recente o
        # bastante para o calendário não estar defasado.
        hoje = self.pd.Timestamp(self.agora.replace(tzinfo=None)).normalize()
        reunioes = [(i, f) for i, f in self._reunioes_copom()
                    if f < ultima and f <= hoje
                    and (ultima - f).days <= 120]
        if reunioes:
            fim = reunioes[-1][1]
            antes = [d for d in datas if d <= fim]
            depois = [d for d in datas if fim < d
                      <= fim + self.pd.Timedelta(days=7)]
            if antes and depois:
                # Wallace 23/12: prazo/faixa sem data exige
                # adivinhação — decisão diz quando foi e a faixa
                # diz desde quando ela é.
                out["decisao"] = {
                    "delta": round(por_data[depois[0]]
                                   - por_data[antes[-1]], 4),
                    "faixa": abertura.faixa_janela_de(
                        pairs,
                        rotulo=f"faixa desde {_mes_ano(datas[0])}",
                        min_obs=40),
                    "sufixo": f"na decisão de {fim:%d/%m/%Y}"}
        # Ano: base é o nível vigente no fim de dezembro anterior
        # (última obs. de dezembro, perto do fim do mês); faixa
        # mín–máx das observações do ano-calendário.
        dez_ant = [d for d in datas
                   if d.year == ultima.year - 1 and d.month == 12]
        if dez_ant and (self.pd.Timestamp(ultima.year - 1, 12, 31)
                        - dez_ant[-1]).days <= 10:
            out["ano"] = {
                "delta": round(atual - por_data[dez_ant[-1]], 4),
                "faixa": abertura._faixa_periodo(
                    por_data,
                    [d for d in datas if d.year == ultima.year],
                    atual, f"faixa {ultima.year}"),
                "sufixo": f"em {ultima.year} até aqui"}
        delta12 = abertura.horizontes_de(pairs, mode="pp").get("meses12")
        if delta12 is not None:
            base12 = ultima - self.pd.DateOffset(months=12)
            out["m12"] = {
                "delta": delta12,
                "faixa": abertura.faixa_12m_rotulada(pairs),
                "sufixo": f"em 12 meses · desde {_mes_ano(base12)}"}
        inicio_ciclo = self.pd.Timestamp(abertura.CICLO_INICIO)
        minima_desde = self.pd.Timestamp(abertura.SELIC_MINIMA_INICIO)
        alcanca = any(inicio_ciclo - self.pd.Timedelta(days=10)
                      <= d <= inicio_ciclo for d in datas)
        if alcanca and ultima > inicio_ciclo:
            minima = min(v for d, v in por_data.items()
                         if d >= minima_desde)
            pico = max(v for d, v in por_data.items()
                       if d >= minima_desde)
            # Wallace 23/12: "ciclo" sozinho não diz que ciclo é
            # esse — sufixo e faixa declaram mínima, quando e pico,
            # com os números reais da série.
            out["ciclo"] = {
                "delta": round(atual - minima, 4),
                "faixa": abertura.faixa_janela_de(
                    pairs,
                    rotulo=("ciclo de alta · desde "
                            f"{_mes_ano(inicio_ciclo)}"),
                    desde=inicio_ciclo, min_obs=40),
                "sufixo": (
                    "desde a mínima de "
                    f"{minima:.2f}% em {_mes_ano(inicio_ciclo)}"
                    f" · pico de {pico:.2f}%").replace(".", ",")}
        return out

    def _ipca_janelas(self) -> dict:
        """{mes, ano, m12, a4} do IPCA no ritmo da série mensal.

        mes: o mês fechado divulgado (não há mês corrente de
        inflação antes da divulgação), delta em %. ano: acumulado
        composto dos meses divulgados do ano-calendário, em %,
        faixa do caminho do acumulado mês a mês. m12/a4: variação
        do IPCA de 12 meses em p.p. Faixas mín–máx exatas."""
        term = self.m["term"]
        nulas = {"mes": None, "ano": None, "m12": None, "a4": None}
        if not self.ok(term.SRC_IPCA):
            return nulas
        mensal = self._serie("data/precos/ipca_mensal_ibge.csv")
        ipca12 = term.ipca_12m_series(self.raiz)
        out = dict(nulas)

        def faixa_obs(valores, atual, rotulo):
            if len(valores) < 12:
                return None
            lo, hi = min(valores), max(valores)
            if hi == lo:
                return None
            return {"min": round(lo, 4), "max": round(hi, 4),
                    "posicao": round((atual - lo) / (hi - lo) * 100),
                    "rotulo": rotulo}

        if mensal is not None and len(mensal) >= 1:
            valores = [float(v) for v in mensal["valor"]]
            datas_m = [self.pd.Timestamp(d) for d in mensal["data"]]
            ref = datas_m[-1]
            out["mes"] = {
                "delta": round(valores[-1], 4),
                "faixa": faixa_obs(
                    valores[-12:], valores[-1],
                    (f"meses de {_mes_ano(datas_m[-12])} a "
                     f"{_mes_ano(ref)}")
                    if len(datas_m) >= 12
                    else "meses divulgados"),
                "sufixo": (f"em {_mes_ano(ref)} · mês fechado "
                           "divulgado")}
            # Ano: acumulado composto dos meses divulgados do
            # ano-calendário da última referência. Exige janeiro
            # na base — acumulado parcial renomeado de ano, não.
            do_ano = [(d, v) for d, v in zip(datas_m, valores)
                      if d.year == ref.year]
            if do_ano and do_ano[0][0].month == 1:
                caminho, acumulado = [], 1.0
                for _d, v in do_ano:
                    acumulado *= 1 + v / 100
                    caminho.append((acumulado - 1) * 100)
                faixa_ano = None
                if len(caminho) >= 2 and max(caminho) > min(caminho):
                    faixa_ano = {
                        "min": round(min(caminho), 4),
                        "max": round(max(caminho), 4),
                        "posicao": round(
                            (caminho[-1] - min(caminho))
                            / (max(caminho) - min(caminho)) * 100),
                        "rotulo": f"acumulado {ref.year}"}
                out["ano"] = {
                    "delta": round(caminho[-1], 4),
                    "faixa": faixa_ano,
                    "sufixo": (f"acumulado em {ref.year} "
                               f"até {_mes_ano(ref)}")}
        if ipca12 is not None and len(ipca12) >= 13:
            datas = [self.pd.Timestamp(d) for d in ipca12["data"]]
            valores = [float(v) for v in ipca12["valor"]]
            out["m12"] = {
                "delta": round(valores[-1] - valores[-13], 4),
                "faixa": faixa_obs(
                    valores[-12:], valores[-1],
                    f"faixa {_mes_ano(datas[-12])[:-4]}"
                    f"{str(datas[-12].year)[-2:]}–"
                    f"{_mes_ano(datas[-1])[:-4]}"
                    f"{str(datas[-1].year)[-2:]}"),
                "sufixo": (f"em 12 meses · vs "
                           f"{_mes_ano(datas[-13])}")}
            # 4 anos: base ~48 meses atrás (tolerância de 45 dias);
            # sem observação lá, janela null — não renomeia a série
            # mais curta de 4 anos.
            alvo = datas[-1] - self.pd.DateOffset(months=48)
            cand = [i for i, d in enumerate(datas)
                    if alvo - self.pd.Timedelta(days=45) <= d <= alvo]
            if cand:
                janela4 = [v for d, v in zip(datas, valores)
                           if d > alvo]
                faixa4 = (faixa_obs(
                    janela4, valores[-1],
                    f"faixa {_mes_ano(alvo)[:-4]}"
                    f"{str(alvo.year)[-2:]}–"
                    f"{_mes_ano(datas[-1])[:-4]}"
                    f"{str(datas[-1].year)[-2:]}")
                    if len(janela4) >= 40 else None)
                out["a4"] = {
                    "delta": round(valores[-1] - valores[cand[-1]], 4),
                    "faixa": faixa4,
                    "sufixo": (f"em 4 anos · vs "
                               f"{_mes_ano(datas[cand[-1]])}")}
        return out

    def _apoio_big4(self) -> dict:
        """Números de apoio do big4 em forma estruturada, só de
        fonte real aprovada (o resto já vive em focus.linhas,
        curva.vertices e veredito.juro_real_ex_ante)."""
        term = self.m["term"]
        apoio = {"diferencial_br_eua_10a": None,
                 "ibovespa_maxima_5a": None, "breakeven_5a": None}
        if self.ok(term.SRC_DIFERENCIAL):
            spread = term.spread_series(self.raiz)
            if not spread.empty:
                last = spread.iloc[-1]
                apoio["diferencial_br_eua_10a"] = {
                    "valor_bp": round(float(last["spread_pb"]), 1),
                    "referencia": self.pd.Timestamp(
                        last["data"]).strftime("%d/%m/%Y")}
        if self.ok(term.SRC_IBOV):
            frame = self._serie("data/curto_prazo/ibovespa_ipea.csv")
            if frame is not None and len(frame) >= 2:
                ultima = self.pd.Timestamp(frame.iloc[-1]["data"])
                janela = frame[frame["data"]
                               > ultima - self.pd.DateOffset(years=5)]
                # "5 anos" só se a série cobre ~5 anos; base curta
                # não ganha o rótulo.
                if not janela.empty and (
                        ultima - self.pd.Timestamp(
                            janela.iloc[0]["data"])).days >= 1640:
                    maxima = janela.loc[janela["valor"].idxmax()]
                    atual = float(frame.iloc[-1]["valor"])
                    apoio["ibovespa_maxima_5a"] = {
                        "valor": round(float(maxima["valor"])),
                        "data": self.pd.Timestamp(
                            maxima["data"]).strftime("%d/%m/%Y"),
                        "distancia_pct": round(
                            (atual / float(maxima["valor"]) - 1) * 100, 2)}
        if self.ok(term.SRC_CURVAS):
            curve = term.curve_data(self.raiz)
            if curve:
                v5 = next((v for v in curve["vertices"]
                           if v["years"] == 5
                           and _vertice_na_tolerancia(v)
                           and v.get("breakeven") is not None), None)
                if v5 is not None:
                    apoio["breakeven_5a"] = {
                        "valor": _round(v5["breakeven"]),
                        "referencia": curve["date"].strftime("%d/%m/%Y")}
        return apoio

    def veredito(self, data, allocation, agenda=None, mudou=None,
                 overnight=None, noticias=None):
        term, abertura = self.m["term"], self.m["abertura"]
        # VIX exibido no Lá fora não pode sumir do painel de riscos:
        # se a coluna do retrato falhar, usa o mesmo valor publicado.
        if _num((data.get("world") or {}).get("vix_nivel")) is None:
            for linha in overnight or []:
                if linha.get("ativo") == "VIX":
                    vix_txt = str(linha.get("valor") or "").replace(".", "").replace(",", ".")
                    try:
                        data.setdefault("world", {})["vix_nivel"] = float(vix_txt)
                    except ValueError:
                        pass
        lens = self.m["investment_lens"].build_investment_lens(data, allocation)
        risks = self.m["risk_lens"].build_risk_lens(data)
        selic = _num((data.get("selic") or {}).get("valor"))
        ipca12 = _num((data.get("ipca") or {}).get("acum_12m"))
        ibc = _num((data.get("ibc") or {}).get("mm_pct"))
        divida_12m = _num((data.get("divida") or {}).get("d12_pp"))
        inad = _num(((data.get("credito") or {}).get("inadimplencia_total")
                     or {}).get("valor"))
        ex_ante, detalhe = None, AUSENTE
        if self.ok(term.SRC_FOCUS) and selic is not None:
            extra = term.focus_extra(self.raiz)
            if extra["ipca_12m_ahead"] is not None:
                ex_ante = self.m["paineis"].real_rate_fisher(
                    selic, extra["ipca_12m_ahead"])
                detalhe = (
                    f"Juro real esperado de {term.fmt_br(ex_ante, 2, '% a.a.')}: "
                    f"Selic {term.fmt_br(selic, 2, '%')} descontada a inflação "
                    f"que o Focus espera para os próximos 12 meses "
                    f"({term.fmt_br(extra['ipca_12m_ahead'], 2, '%')}, boletim "
                    f"{extra['date']:%d/%m/%Y}) — expectativa, não dado observado")
        if ex_ante is None:
            self.ausente("juro_real_ex_ante",
                         "Selic ou Focus fora da leitura aprovada")
            detalhe = ("sem juro real esperado nesta edição: Selic ou Focus "
                       "fora da leitura aprovada")
        sem_insumo = selic is None and ipca12 is None

        manchete, subtitulo = self._manchete(
            data, agenda or [], mudou or [], selic, ipca12, sem_insumo,
            noticias=noticias)
        # Título = leitura específica do dia (a manchete: próximo
        # dado, Focus, movimento), nunca frase de regime óbvia tipo
        # "juro alto pagando bem quem fica na renda fixa" (reprovada
        # por Wallace; repetia a Selic sem agregar). O regime
        # interno continua existindo em investment_lens, fora da face.
        titulo_simples = ("Sem dados aprovados para resumir o cenário"
                          if sem_insumo else manchete)

        # Resumo comercial (2–3 frases), só com número aprovado.
        if sem_insumo:
            resumo = ("Sem insumos aprovados nesta edição para resumir o "
                      "cenário; as seções abaixo declaram o que falta.")
            leitura = "Sem insumos aprovados para resumir o cenário."
        else:
            frases = []
            if selic is not None and ipca12 is not None:
                relacao = ("acima do teto da meta (4,50%)" if ipca12 > 4.5
                           else "abaixo do piso da meta (1,50%)"
                           if ipca12 < 1.5
                           else "dentro da faixa da meta (1,50–4,50%)")
                frases.append(
                    f"A Selic está em {term.fmt_br(selic, 2, '%')} ao ano e a "
                    f"inflação de 12 meses, em {term.fmt_br(ipca12, 2, '%')}, "
                    f"{relacao}.")
                # "Bem acima da inflação" só comparando Selic x IPCA:
                # juro real (Fisher) >= 3% é bem acima; entre 0 e 3 é
                # acima; <= 0 não é acima coisa nenhuma.
                _real = ((1 + selic / 100) / (1 + ipca12 / 100) - 1) * 100
                _pos = ("segue pagando um juro bem acima da inflação"
                        if _real >= 3 else
                        "segue pagando acima da inflação, sem folga"
                        if _real > 0 else
                        "não está pagando acima da inflação")
                # Sem frase genérica: o risco do título longo só
                # entra com o número que o sustenta (dívida em 12m);
                # sem ele, a frase fica só no fato do pós-fixado.
                _risco_longo = (
                    f"; o título longo segue refém da dívida, que "
                    f"subiu {term.fmt_br(divida_12m, 1, ' p.p.')} em "
                    "12 meses e mantém o prêmio do prazo alto"
                    if divida_12m is not None and divida_12m > 0
                    else "")
                frases.append(
                    f"Na prática, a renda fixa pós-fixada {_pos}"
                    f"{_risco_longo}.")
            elif selic is not None:
                frases.append(
                    f"A Selic está em {term.fmt_br(selic, 2, '%')} ao ano; "
                    "sem inflação aprovada nesta edição, não fecho a conta "
                    "do ganho acima da inflação.")
            # Dívida já entrou com número na frase do pós-fixado
            # (fato uma vez); aqui ela só aparece se aquela frase
            # não existiu (Selic sem IPCA aprovado).
            if (divida_12m is not None and divida_12m > 0
                    and not (selic is not None and ipca12 is not None)):
                frases.append(
                    f"O ponto de atenção é a dívida pública, que subiu "
                    f"{term.fmt_br(divida_12m, 1, ' p.p.')} em 12 meses e "
                    "mantém o juro longo pressionado.")
            elif ibc is not None:
                frases.append(
                    f"A atividade (IBC-Br) variou "
                    f"{term.fmt_br(ibc, 2, '%', signed=True)} no mês, sinal "
                    "antecedente — não é o PIB.")
            resumo = " ".join(frases[:3])
            partes = []
            if selic is not None:
                partes.append(f"Selic {term.fmt_br(selic, 2, '% a.a.')}")
            if ipca12 is not None:
                partes.append(f"IPCA 12 meses {term.fmt_br(ipca12, 2, '%')} "
                              "(teto da meta: 4,50%)")
            if ibc is not None:
                partes.append(f"IBC-Br {term.fmt_br(ibc, 2, '%', signed=True)} no mês")
            if divida_12m is not None:
                partes.append(f"dívida {term.fmt_br(divida_12m, 1, ' p.p.', signed=True)} em 12 meses")
            if inad is not None:
                partes.append(f"inadimplência {term.fmt_br(inad, 1, '%')}")
            leitura = " · ".join(partes) + "."

        # O que o cenário significa por classe (sem recomendar ativo).
        # Limiar documentado: "taxa que só existe porque o juro está
        # alto" e "juro em dois dígitos" só com Selic >= 10% (mesmo
        # limiar do carrego forte em investment_lens). Abaixo disso,
        # frase condicional/neutra — a taxa travada continua valendo
        # se o ciclo virar, sem afirmar juro alto que não há.
        _juro_alto = selic is not None and selic >= 10
        textos_classe = {
            "Pós-fixados": (
                "Rende perto da Selic/CDI: com juro em dois dígitos, é onde "
                "o retorno aparece sem depender de queda de taxa."
                if _juro_alto else
                "Rende perto da Selic/CDI: o retorno acompanha a taxa "
                "básica, sem depender de queda de taxa."),
            "Prefixados": (
                "Taxa que só existe porque o juro está alto; se o "
                "ciclo virar, quem travou ganha na marcação."
                if _juro_alto else
                "Taxa travada na compra; se o ciclo virar e a curva "
                "fechar, quem travou ganha na marcação."),
            "Tesouro IPCA+": (
                "Protege da inflação, com taxa que só existe porque "
                "o juro está alto; se o ciclo virar, quem travou "
                "ganha na marcação."
                if _juro_alto else
                "Protege da inflação com taxa real travada na compra; "
                "se o ciclo virar, quem travou ganha na marcação."),
            "Crédito privado": (
                "O prêmio pago precisa compensar o risco do emissor; com "
                "inadimplência alta, seleção importa mais que taxa."
                if inad is not None and inad >= 4 else
                "O prêmio pago precisa compensar o risco do emissor; "
                "seleção importa mais que taxa."),
            "Bolsa brasileira": (
                "Depende de lucro das empresas e do juro: juro alto por "
                "mais tempo pesa no valor das ações."
                if _juro_alto else
                "Depende de lucro das empresas e do juro: taxa menor "
                "alivia o desconto sobre lucros futuros."),
            "Fundos imobiliários": (
                "Renda de aluguel compete com a renda fixa: juro alto "
                "pressiona a cota, renda e contratos sustentam."
                if _juro_alto else
                "Renda de aluguel compete com a renda fixa: renda, "
                "contratos e vacância sustentam a cota."),
            "Dólar e exterior":
                "Diversifica o risco Brasil; o retorno em reais depende do "
                "ativo lá fora e do câmbio ao mesmo tempo.",
        }
        significado_classes = []
        for item in allocation or []:
            classe = str(item.get("asset_class") or "")
            base = textos_classe.get(classe)
            if base is None:
                base = _sem_jargao(item.get("rationale") or "")
            evidencia = _sem_jargao(item.get("evidence") or "").rstrip(".")
            significado_classes.append({
                "classe": classe,
                "leitura": _limpa_argumento(
                    base + (f" ({evidencia}.)" if evidencia else ""),
                    base),
            })

        return {
            # Manchete uma vez: regime/titulo_simples/titulo eram a
            # mesma frase em quatro campos. Sem insumo, a manchete é
            # a ausência declarada.
            "manchete": titulo_simples,
            "subtitulo": subtitulo,
            "resumo": resumo,
            "significado_classes": significado_classes,
            "risco_prioritario": risks["priority"],
            "juro_real_ex_ante": (term.fmt_br(ex_ante, 2, "% a.a.")
                                  if ex_ante is not None else AUSENTE),
            # Híbrido H: janelas com faixa exata (null sem base),
            # próximo Copom do calendário coletado e apoio do big4
            # estruturado — só fonte real aprovada.
            "selic_janelas": self._selic_janelas(),
            "ipca_janelas": self._ipca_janelas(),
            "proximo_copom": self._proximo_copom(),
            "apoio_big4": self._apoio_big4(),
            "leitura": leitura,
            "risco_elevados": risks["elevated_count"],
            "juro_real_detalhe": detalhe,
            "regua_juro_real": [
                {"rotulo": linha["label"], "valor": linha["value"],
                 "regua": linha["ruler"]}
                for linha in abertura.real_rate_ruler(
                    self.raiz, self.approved, data)],
            "riscos": [{
                "titulo": r["title"], "nivel": r["level"],
                "evidencia": _sem_jargao(" · ".join(r["evidence"])),
                "gatilho": _sem_jargao(r["trigger"]),
                "alivio": _sem_jargao(r["relief"]),
            } for r in risks["risks"]],
        }

    def _por_que_hoje_unico(self, ativo, variacao_dia, noticias):
        """por_que_hoje sem repetir a mesma notícia em vários cards.

        29/12: a manchete fiscal das 19:14 de 28/12 explicava 5
        cards com sinais opostos. A mesma notícia explica um card
        (o primeiro); os demais ficam sem bloco ou com outra.
        """
        usados = getattr(self, "_pq_usados", None)
        if usados is None:
            usados = self._pq_usados = set()
        restantes = [n for n in noticias
                     if str(n.get("titulo") or "") not in usados]
        resultado = por_que_hoje(ativo, variacao_dia, restantes,
                                 self.agora.date())
        if resultado:
            usados.add(resultado["resumo"])
        return resultado

    def mudou(self, noticias=None):
        rows = self.m["abertura"].brazil_close_rows(self.raiz, self.approved, self.auditadas())
        unidades = {"Ibovespa": "pontos", "Dólar PTAX venda": "R$",
                    "IFIX (fundos imobiliários)": "pontos"}
        out = []
        for row in rows:
            # DI futuro varia em bp contra o ajuste; o resto, em %.
            delta_raw = row.get("raw_delta_pct")
            if delta_raw is None:
                delta_raw = row.get("raw_delta_bp")
            semana = row.get("week_text") or (
                "")
            out.append({
                "rotulo": row["label"],
                "valor": row["value"],
                "delta": row["change"],
                "unidade": unidades.get(
                    row["label"],
                    "% a.a." if row["value"] != AUSENTE else ""),
                "referencia": row["ref"],
                "direcao": (_direcao(delta_raw) if delta_raw is not None
                            else "ausente" if row["value"] == AUSENTE
                            else "estável"),
                "semana": semana,
                "horizontes": row.get("horizontes") or {},
                "janelas": row.get("janelas") or dict(JANELAS_NULAS),
                "faixa_12m": row.get("faixa_12m"),
                "faixa_longa": row.get("faixa_longa"),
                "spark_12m": row.get("spark_12m") or [],
                # Coleta intraday (DI/IFIX) é parcial, não fechamento;
                # fonte declarada quando a linha a carrega.
                "parcial": bool(row.get("parcial")),
                "fonte": row.get("fonte") or "",
                "leitura": self._leitura_mudou(row, semana),
                "por_que_hoje": self._por_que_hoje_unico(
                    row["label"],
                    (row.get("horizontes") or {}).get("dia"),
                    noticias or []),
            })
        return out

    @staticmethod
    def _leitura_mudou(row, semana: str) -> str:
        """Uma frase do que o movimento significa, sem juízo de posição."""
        rotulo = row["label"]
        # Ausência de semana não é leitura: não repete em cada linha.
        if "indispon" in semana:
            semana = ""
        trecho_semana = f"; {semana}" if semana else ""
        semana = trecho_semana
        if row["value"] == AUSENTE:
            return ("Sem leitura nesta edição: base fora da leitura "
                    "aprovada, número não exibido.")
        if rotulo == "Ibovespa":
            return (f"Bolsa em {row['value']} pontos ({row['change']}{semana}): é o nível agregado das ações, sem dividendos.")
        if rotulo.startswith("Dólar"):
            return (f"Dólar oficial em {row['value']} ({row['change']}{semana}): câmbio menor barateia importados e reduz o "
                    "valor em reais de ativos no exterior, e vice-versa.")
        if rotulo.startswith("Prefixada"):
            return (f"Taxa prefixada em {row['value']} ({row['change']}{semana}): taxa de mercado menor significa preço maior "
                    "para quem já tem o título, e o contrário quando ela sobe.")
        if rotulo.startswith("IPCA+"):
            return (f"Taxa real do IPCA+ em {row['value']} ({row['change']}{semana}): é o ganho acima da inflação embutido no "
                    "preço de mercado desse prazo.")
        return f"{rotulo} em {row['value']} ({row['change']}{semana})."

    def _focus_value(self, indicador: str, ano: int):
        term = self.m["term"]
        if not self.ok(term.SRC_FOCUS):
            return None
        frame = term._focus_annual_frame(
            self.raiz, "data/expectativas/focus_expectativas_anuais.csv")
        return term._focus_annual_last(frame, indicador, ano)

    def _agenda_curto(self, evento, anterior, expectativa, data_evento=None):
        """Anterior/expectativa em número curto + mesmo mês ano passado.

        Wallace 21/12: número curto não pode apagar o rótulo que diz o
        que ele é. Focus do IPCA cheio não vira "esperado" do IPCA-15,
        Focus de fim de ano não vira consenso do Copom, e "ano passado"
        é o mesmo mês de referência da divulgação que vem (IPCA-15 de
        23/12 refere dez; IPCA de 12/01 refere dez) — não 12 meses
        antes da última observação, que é o mês errado.
        """
        term = self.m["term"]
        texto = _sem_acento(evento)
        def numero(txt):
            if not txt or "sem " in _sem_acento(txt)[:12] or \
                    "propria divulgacao" in _sem_acento(txt):
                return ""
            m = _re.search(r"(-?\d+(?:,\d+)?)\s*%", str(txt))
            if m:
                return f"{m.group(1)}%"
            # "Indústria: variação mensal (%): -0,20 (10/2026)"
            m = _re.search(r"\(%\):\s*(-?\d+(?:,\d+)?)", str(txt))
            return f"{m.group(1)}%" if m else ""
        anterior_curto = numero(anterior)
        expectativa_curta = numero(expectativa)
        if expectativa_curta and "consenso da previa" in _sem_acento(expectativa):
            expectativa_curta = f"{expectativa_curta} · consenso Bloomberg via Exame"
        if expectativa_curta and "focus" in _sem_acento(expectativa):
            # Referência de OUTRA série nunca entra como "esperado":
            # o rótulo vem antes do número (Wallace 22/12: "esperado
            # 0,70% · Focus (não é consenso)" se contradiz na leitura
            # rápida). Front rotula a coluna "Referência".
            meses = ("jan", "fev", "mar", "abr", "mai", "jun", "jul",
                     "ago", "set", "out", "nov", "dez")
            mref = _re.search(r"(\d{1,2})/(\d{4})", str(expectativa))
            ref_mes = (f" de {meses[int(mref.group(1)) - 1]}/"
                       f"{mref.group(2)[2:]}" if mref else "")
            if "ipca-15" in texto or "ipca 15" in texto:
                expectativa_curta = (f"referência Focus IPCA cheio"
                                     f"{ref_mes}: {expectativa_curta}")
            elif "copom" in texto or "selic" in texto:
                # Ano explícito: na coluna do Copom de jan/27, o
                # Focus de fim/2027 sem ano lia como esperado da
                # reunião (29/12).
                mano = _re.search(r"fim de (\d{4})", str(expectativa))
                rotulo_ano = f"fim/{mano.group(1)}" if mano else "fim de ano"
                expectativa_curta = (
                    f"referência Focus Selic {rotulo_ano}: "
                    f"{expectativa_curta}")
            elif "pib" in texto:
                expectativa_curta = (f"referência Focus PIB no ano: "
                                     f"{expectativa_curta}")
            elif "ipca" in texto:
                expectativa_curta = (f"{expectativa_curta} · Focus"
                                     f"{ref_mes}")
        if "focus" in texto and anterior and ":" in str(anterior):
            anterior_curto = str(anterior).split(":", 1)[1].strip()[:44]
        ano_passado = ""
        series = (("ipca-15", "data/precos/ipca15_mensal_ibge.csv"),
                  ("ipca", "data/precos/ipca_mensal_ibge.csv"))
        for chave, caminho in series:
            if chave in texto and not (chave == "ipca" and "ipca-15" in texto):
                frame = self._serie(caminho)
                if frame is not None and len(frame) >= 13:
                    # Mês de referência da divulgação que vem: IPCA-15
                    # sai no próprio mês de referência; IPCA sai no mês
                    # seguinte. Sem data do evento, é o mês seguinte à
                    # última observação.
                    if data_evento is not None:
                        ref_mes = self.pd.Timestamp(
                            data_evento).to_period("M")
                        if chave == "ipca":
                            ref_mes -= 1
                    else:
                        ref_mes = (self.pd.Timestamp(
                            frame.iloc[-1]["data"]).to_period("M") + 1)
                    alvo = ref_mes - 12
                    datas = self.pd.to_datetime(frame["data"])
                    casou = frame[datas.dt.to_period("M") == alvo]
                    if not casou.empty:
                        ref = casou.iloc[-1]
                        ano_passado = (
                            f"{term.fmt_br(float(ref['valor']), 2, '%')} "
                            f"em {self.pd.Timestamp(ref['data']):%m/%y}")
                    if not anterior_curto:
                        ultimo = frame.iloc[-1]
                        anterior_curto = term.fmt_br(
                            float(ultimo["valor"]), 2, "%")
                break
        if ("pnad" in texto or "desemprego" in texto) and \
                "eurostat" not in texto:
            pnad = term.read_csv(
                self.raiz, "data/mercado_trabalho/pnad_desemprego.csv")
            if not pnad.empty and "valor" in pnad.columns:
                valores = self.pd.to_numeric(
                    pnad["valor"], errors="coerce").dropna()
                if len(valores) >= 13:
                    # Front prefixa "ano passado:"; valor puro, sem
                    # repetir a referência temporal na mesma linha.
                    ano_passado = term.fmt_br(
                        float(valores.iloc[-13]), 1, "%")
                if not anterior_curto and len(valores):
                    anterior_curto = term.fmt_br(float(valores.iloc[-1]), 1, "%")
        return anterior_curto, expectativa_curta, ano_passado

    def _resultado_serie(self, evento, data_evento):
        """Resultado da base coletada, se a série já trouxe o mês do evento.

        Só séries mensais com defasagem conhecida: IPCA-15 divulga o
        próprio mês, IPCA o mês anterior, PIM/PMS/PMC dois meses
        antes. Se a última observação é exatamente o mês de
        referência da divulgação, ela é o resultado e a penúltima é
        o anterior — sem isso, pós-coleta o "anterior" virava o
        próprio resultado. Série ainda no mês anterior: sem
        resultado (ausência declarada, nunca número inventado).
        """
        texto = _sem_acento(evento)
        regras = (
            ("ipca-15", "data/precos/ipca15_mensal_ibge.csv", "valor", 0,
             "IPCA-15"),
            ("ipca", "data/precos/ipca_mensal_ibge.csv", "valor", 1, "IPCA"),
            ("industria pim", "data/atividade/pim_pf.csv", "var_mom", 2,
             "Indústria PIM"),
            ("servicos pms", "data/atividade/pms.csv", "var_mom", 2,
             "Serviços PMS"),
            ("varejo pmc", "data/atividade/pmc.csv", "var_mom", 2,
             "Varejo PMC"),
        )
        for chave, caminho, campo, defasagem, rotulo in regras:
            if chave not in texto:
                continue
            if chave == "ipca" and ("ipca-15" in texto
                                    or "regional" in texto):
                continue
            frame = self._serie(caminho)
            if frame is None or len(frame) < 2 or campo not in frame:
                return None
            ref_alvo = (self.pd.Timestamp(data_evento).to_period("M")
                        - defasagem)
            datas = self.pd.to_datetime(frame["data"], errors="coerce")
            casou = frame[datas.dt.to_period("M") == ref_alvo]
            if casou.empty:
                return None
            idx = casou.index[-1]
            pos = frame.index.get_loc(idx)
            if not isinstance(pos, int) or pos < 1:
                return None
            term = self.m["term"]
            valor = float(frame.iloc[pos][campo])
            anterior = float(frame.iloc[pos - 1][campo])
            ref_ant = self.pd.Timestamp(frame.iloc[pos - 1]["data"])
            curto = term.fmt_br(valor, 2, "%")
            texto_res = (f"{rotulo} de {ref_alvo.strftime('%m/%Y')}: "
                         f"{curto} no mês (série IBGE coletada)")
            if chave in ("ipca-15", "ipca") and pos >= 11:
                acum = 1.0
                for v in frame.iloc[pos - 11:pos + 1][campo]:
                    acum *= 1 + float(v) / 100
                acum12 = (acum - 1) * 100
                curto += f" · {term.fmt_br(acum12, 2, '%')} em 12m"
                texto_res = (f"{rotulo} de {ref_alvo.strftime('%m/%Y')}: "
                             f"{term.fmt_br(valor, 2, '%')} no mês · "
                             f"{term.fmt_br(acum12, 2, '%')} em 12 meses "
                             "(série IBGE coletada)")
            return {
                "resultado": valor,
                "resultado_curto": curto,
                "resultado_texto": texto_res,
                "resultado_fonte": "IBGE (série coletada)",
                "anterior_num": anterior,
                "anterior_curto": term.fmt_br(anterior, 2, "%"),
                "anterior_texto": (f"{rotulo} (%): "
                                   f"{term.fmt_br(anterior, 2)} "
                                   f"({ref_ant:%m/%Y})"),
            }
        return None

    def _resultado_noticia(self, evento, data_evento):
        """Resultado do release a partir da notícia coletada.

        29/12/2026: IGP-M (0,43%) e desemprego (5,0%) saíram de
        manhã, estavam nas notícias do site, mas manchete/agenda
        diziam "resultado ainda não entrou na base" porque só série
        IBGE e curadoria manual preenchiam resultado. A notícia
        coletada de fonte principal/oficial, do dia do evento (até
        2 dias depois), com número no título, é o resultado — com
        fonte, hora e link declarados. Sem casamento seguro, None:
        ausência declarada, nunca número inventado.
        """
        texto_ev = _sem_acento(evento)
        # (termos do evento, termos do título, padrão do número)
        regras = (
            (("igp-m", "igp "), ("igp-m",),
             r"igp-m[^.;:]{0,60}?(\d+,\d+)\s*%", "IGP-M", "% no mês"),
            (("desemprego", "pnad"),
             ("desemprego", "desocupacao"),
             r"(?:desemprego|desocupacao)[^.;:]{0,40}?"
             r"(\d+(?:,\d+)?)\s*%", "Desemprego", "%"),
            (("caged",), ("caged", "emprego formal"),
             r"(\d+(?:,\d+)?)\s*mil\s+(?:vagas|empregos|postos)",
             "Caged", " mil vagas"),
            (("resultado primario",), ("primario",),
             r"(superavit|deficit)\s+primario[^.;:]{0,60}?"
             r"R\$\s*(\d+(?:,\d+)?)\s*bi", "Primário", " bi"),
        )
        regra = None
        for termos_ev, termos_tit, padrao, rotulo, sufixo in regras:
            if any(t in texto_ev for t in termos_ev):
                regra = (termos_tit, padrao, rotulo, sufixo)
                break
        if regra is None:
            return None
        termos_tit, padrao, rotulo, sufixo = regra
        term = self.m["term"]
        try:
            raw = term.read_csv(self.raiz, "data/noticias/noticias.csv")
        except Exception:
            return None
        if raw is None or raw.empty or "titulo" not in raw.columns:
            return None
        dia_ev = self.pd.Timestamp(data_evento).normalize()
        datas = self.pd.to_datetime(raw.get("data"), errors="coerce")
        if getattr(datas.dtype, "tz", None) is not None:
            datas = datas.dt.tz_convert("America/Sao_Paulo") \
                .dt.tz_localize(None)
        def _prio(fonte):
            chave = _sem_acento(fonte)
            if chave == "agencia brasil":
                return 3
            if chave in {"ibge", "banco central do brasil", "fgv",
                         "tesouro nacional"}:
                return 2
            return 1
        candidatos = []
        for idx, row in raw.iterrows():
            quando = datas.loc[idx] if idx in datas.index else None
            if quando is None or self.pd.isna(quando):
                continue
            if not (dia_ev <= quando.normalize()
                    <= dia_ev + self.pd.Timedelta(days=2)):
                continue
            titulo = str(row.get("titulo") or "")
            t = _sem_acento(titulo)
            if not any(termo in t for termo in termos_tit):
                continue
            # Título de espera não é resultado.
            if any(k in t for k in ("o que esperar", "a espera",
                                    "aguarda", "sai hoje", "sai amanha",
                                    "deve sair", "no radar")):
                continue
            m = _re.search(padrao, t)
            if not m:
                continue
            candidatos.append((_prio(row.get("fonte")), quando, row, m))
        if not candidatos:
            return None
        candidatos.sort(key=lambda c: (c[0], c[1]), reverse=True)
        _p, quando, row, m = candidatos[0]
        fonte = str(row.get("fonte") or "notícia coletada")
        hora = quando.strftime("%H:%M")
        if rotulo == "Primário":
            valor = float(m.group(2).replace(",", "."))
            if m.group(1) == "deficit":
                valor = -valor
            curto = (f"{'superávit' if valor >= 0 else 'déficit'} de "
                     f"R$ {term.fmt_br(abs(valor), 1)} bi")
        elif rotulo == "Caged":
            valor = float(m.group(1).replace(",", "."))
            # Título de fechamento de vagas é saldo negativo.
            if any(k in _sem_acento(row.get("titulo"))
                   for k in ("fecha", "fechou", "perde", "perdeu",
                             "saldo negativo")):
                valor = -valor
            curto = f"{term.fmt_br(valor, 0)} mil vagas"
        else:
            valor = float(m.group(1).replace(",", "."))
            casas = 2 if rotulo == "IGP-M" else 1
            curto = term.fmt_br(valor, casas, "%")
            if rotulo == "IGP-M":
                curto += " no mês"
                resumo = _sem_acento(row.get("resumo"))
                m12 = _re.search(
                    r"(?:fecha o ano|acumulado)[^.;:]{0,40}?"
                    r"(\d+,\d+)\s*%", _sem_acento(row.get("titulo"))
                    + " " + resumo)
                if m12:
                    curto += (f" · {m12.group(1)}% em 12m")
        return {
            "resultado": valor,
            "resultado_curto": curto,
            "resultado_texto": (
                f"{rotulo}: {curto} ({fonte}, "
                f"{quando.strftime('%d/%m/%Y')} às {hora})"),
            "resultado_fonte": f"{fonte} ({quando.strftime('%d/%m')} "
                               f"às {hora})",
            **({"anterior_curto": _ant.group(1) + "%",
                "anterior_texto": (
                    f"IGP-M anterior: {_ant.group(1)}% "
                    f"({fonte})")}
               if rotulo == "IGP-M" and (_ant := _re.search(
                   r"(\d+,\d+)\s*%\s*apurado em",
                   _sem_acento(row.get("resumo")))) else {}),
        }

    def _finaliza_agenda_item(self, item, divulgado, resultado):
        """Status/surpresa/leitura pós de um item da agenda."""
        item["divulgado"] = bool(divulgado)
        item["status"] = "divulgado" if divulgado else "agendado"
        item.setdefault("resultado_curto", "")
        item.setdefault("resultado", "")
        item.setdefault("resultado_fonte", "")
        item["surpresa"] = ""
        item["leitura_pos"] = ""
        # Célula de esperado vazia na agenda visual (29/12: PPI,
        # balanço, produção industrial Eurostat): ausência
        # declarada, não buraco.
        if not item.get("expectativa_curta") and "sem consenso" in \
                _sem_acento(item.get("expectativa")):
            item["expectativa_curta"] = "sem consenso público ainda"
        # Cenário só de evento futuro de alto impacto; divulgado já
        # tem resultado vs esperado (leitura_pos), cenário seria
        # repetir a espera depois do fato.
        item["cenario"] = {} if divulgado else agenda_cenario(
            item.get("evento", ""), item.get("regiao", ""),
            item.get("impacto", ""),
            item.get("expectativa_curta", ""),
            item.get("anterior_curto", ""))
        if not divulgado:
            return item
        if resultado:
            item["resultado_curto"] = (
                resultado.get("resultado_curto") or "")
            item["resultado"] = resultado.get("resultado_texto") or ""
            item["resultado_fonte"] = (
                resultado.get("resultado_fonte") or "")
            if resultado.get("anterior_curto"):
                item["anterior_curto"] = resultado["anterior_curto"]
            if resultado.get("anterior_texto"):
                item["anterior"] = resultado["anterior_texto"]
            esperado_num = item.pop("_esperado_num", None)
            if esperado_num is None:
                esperado_num = _agenda_num(item.get("expectativa_curta"))
            surpresa, _dif = _agenda_surpresa(
                _agenda_num(resultado.get("resultado")
                            if resultado.get("resultado") is not None
                            else item["resultado_curto"]),
                esperado_num, item.get("expectativa_curta") or "")
            item["surpresa"] = surpresa
            leitura = _agenda_leitura_pos(
                item["evento"], item.get("regiao", ""), surpresa)
            # leitura_pos é só consequência: surpresa já vai no
            # campo próprio, prefixo repetia o fato (23/12).
            item["leitura_pos"] = leitura
        else:
            item.pop("_esperado_num", None)
            item["resultado"] = "divulgado; resultado na próxima edição"
            item["leitura_pos"] = (
                "Já divulgado; o resultado entra na próxima edição. "
                "Até lá, o esperado ao lado é a referência.")
        return item

    def agenda(self, data):
        """Agenda cronológica: divulgado recente + próximos 30 dias.

        Espelha ``_agenda_anterior_consenso`` do painel (dado brasileiro só
        em evento do Brasil; Focus rotulado, nunca consenso inventado).
        Evento já divulgado não some: fica hoje (com resultado de
        fonte real ou ausência declarada) e, com resultado, até 2
        dias depois — resultado vs esperado vs anterior na mesma
        linha. ``prepare_agenda_events`` filtra hora passada, então
        a janela abre 3 dias antes e a retenção é decidida aqui.
        """
        term = self.m["term"]
        if not self.ok(term.SRC_AGENDA):
            self.ausente("agenda", FORA)
            return [], None
        raw = term.read_csv(self.raiz, "data/agenda/agenda_releases.csv")
        agora_naive = self.pd.Timestamp(self.agora.replace(tzinfo=None))
        hoje = agora_naive.normalize()
        faltam = _faltam_essenciais_br(raw, agora_naive, self.pd)
        if faltam:
            self.ausente(
                "agenda",
                "agenda parcial: sem evento brasileiro essencial "
                "futuro (" + ", ".join(faltam) + ")")
            return [], None
        # Base antiga rotula EUA como US/Eastern, alias ausente em
        # parte dos tzdata: a conversão caía em silêncio e a hora
        # americana saía como Brasília (BEA 08:30, real 10:30).
        # Normaliza alias -> IANA canônico antes de converter.
        if "timezone" in raw.columns:
            raw = raw.copy()
            raw["timezone"] = raw["timezone"].replace({
                "US/Eastern": "America/New_York",
                "US/Central": "America/Chicago",
                "US/Mountain": "America/Denver",
                "US/Pacific": "America/Los_Angeles",
                "Brazil/East": "America/Sao_Paulo",
            })
        eventos = self.m["expectativas_focus"].prepare_agenda_events(
            raw, today=agora_naive - self.pd.Timedelta(days=3), days=33)
        if eventos.empty:
            self.ausente("agenda", "sem evento nos próximos 30 dias na base")
            return [], None
        clean = self.m["expectativas_focus"].clean_agenda_event
        out = []
        for _, row in eventos.iterrows():
            evento = clean(row.get("evento", ""))
            if "monthly report" in _sem_acento(evento) or \
                    "economic benefits" in _sem_acento(evento):
                continue  # relatório burocrático da NBS, não é dado de mercado
            regiao = str(row.get("regiao") or "")
            inicio = self.pd.Timestamp(row["data_inicio"])
            fim = self.pd.Timestamp(row.get("data_fim") or inicio)
            hora = str(row.get("hora_local") or "")
            divulgado = _agenda_divulgado(fim, hora, agora_naive)
            # dias conta do início (data exibida), não do fim da
            # janela: PPI Eurostat 07/01 com fim 08/01 saía "15 dias"
            # em 24/12, quando faltam 14 (24/12/2026).
            dias = int((inicio.normalize() - hoje).days)
            if not divulgado and (fim < hoje
                                  or inicio > hoje
                                  + self.pd.Timedelta(days=30)):
                continue
            if divulgado and dias < -2:
                continue
            anterior, expectativa = self._anterior_expectativa(
                evento, fim, data, regiao)
            anterior_curto, expectativa_curta, ano_passado = \
                self._agenda_curto(evento, anterior, expectativa,
                                   data_evento=inicio)
            curto = getattr(self, "_curto_curado", None) or {}
            self._curto_curado = None
            resultado_curado_item = getattr(
                self, "_resultado_curado", None)
            self._resultado_curado = None
            anterior_curto = curto.get("anterior_curto") or anterior_curto
            expectativa_curta = (curto.get("expectativa_curta")
                                 or expectativa_curta)
            resultado = None
            if divulgado:
                resultado = resultado_curado_item
                if resultado is None:
                    resultado = self._resultado_serie(evento, fim)
                if resultado is None:
                    resultado = self._resultado_noticia(evento, fim)
                if dias < 0 and not resultado:
                    continue  # divulgado ontem sem resultado: fora
            item = {
                "anterior_curto": anterior_curto,
                "expectativa_curta": expectativa_curta,
                "ano_passado": ano_passado,
                "conceito": _CONCEITO_AGENDA(evento, regiao),
                "data": inicio.strftime("%d/%m/%Y"),
                "data_fim": fim.strftime("%d/%m/%Y"),
                "hora": hora,
                "evento": evento,
                "regiao": regiao,
                "impacto": str(row.get("impacto") or ""),
                "porque": agenda_porque(evento, regiao),
                "anterior": anterior,
                "expectativa": expectativa,
                "fonte": str(row.get("fonte") or ""),
                "url": str(row.get("url") or ""),
                "dias": dias,
                "_esperado_num": curto.get("esperado_num"),
            }
            out.append(self._finaliza_agenda_item(
                item, divulgado, resultado))
        # Eventos brasileiros que o coletor não traz (IGP-M, Caged,
        # crédito/fiscal BCB, primário, ata FOMC): curadoria datada
        # com validade, sem duplicar o que a agenda já tem. Mesma
        # retenção pós-divulgação dos coletados; hora curada é de
        # Brasília salvo timezone explícito no item.
        try:
            import json as _json
            curado = _json.loads((self.raiz / "data/agenda/"
                                  "consenso_curado.json").read_text(
                                      encoding="utf-8-sig"))
            for ev in curado.get("eventos_curados", []):
                dia = self.pd.Timestamp(ev["data_evento"]).normalize()
                dias = int((dia - hoje).days)
                if dias < -2 or dia > hoje + self.pd.Timedelta(days=30):
                    continue
                hora = str(ev.get("hora") or "")
                fuso = str(ev.get("timezone") or "America/Sao_Paulo")
                if hora and fuso != "America/Sao_Paulo":
                    try:
                        hh, mm = (int(x) for x in hora.split(":")[:2])
                        instante = (dia + self.pd.Timedelta(
                            hours=hh, minutes=mm)).tz_localize(fuso)
                        brasilia = instante.tz_convert(
                            "America/Sao_Paulo").tz_localize(None)
                        dia, hora = brasilia.normalize(), \
                            brasilia.strftime("%H:%M")
                        dias = int((dia - hoje).days)
                    except Exception:
                        pass
                divulgado = _agenda_divulgado(dia, hora, agora_naive)
                resultado = None
                if divulgado:
                    resultado = self.m["agenda_expectations"] \
                        .resultado_curado(ev, now=self.agora)
                    if resultado is None:
                        resultado = self._resultado_noticia(
                            ev["evento"], dia)
                    if dias < 0 and not resultado:
                        continue
                if not divulgado:
                    # valid_until é frescor da curadoria pré; pós, quem
                    # manda é a retenção acima (consenso comparável).
                    try:
                        if self.agora >= self.pd.Timestamp(
                                ev["valid_until"]).to_pydatetime() \
                                and dias > 0:
                            continue
                    except Exception:
                        pass
                chave = _sem_acento(ev["evento"]).split("(")[0].strip()
                if any(chave in _sem_acento(o["evento"])
                       and o["data"] == dia.strftime("%d/%m/%Y")
                       for o in out):
                    continue
                item = {
                    "anterior_curto": ev.get("anterior_curto") or "",
                    "expectativa_curta": ev.get("esperado_curto") or "",
                    "ano_passado": "",
                    "conceito": _CONCEITO_AGENDA(ev["evento"],
                                                 ev.get("regiao", "")),
                    "data": dia.strftime("%d/%m/%Y"),
                    "data_fim": dia.strftime("%d/%m/%Y"),
                    "hora": hora,
                    "evento": ev["evento"],
                    "regiao": ev.get("regiao") or "",
                    "impacto": ev.get("impacto") or "",
                    "porque": agenda_porque(ev["evento"],
                                            ev.get("regiao", "")),
                    "anterior": ev.get("anterior_texto") or
                    "sem dado anterior comparável na base coletada",
                    "expectativa": ev.get("esperado_texto") or
                    ev.get("nota") or "sem consenso coletado nesta base",
                    "fonte": ev.get("fonte") or "",
                    "url": ev.get("url") or "",
                    "dias": dias,
                    "_esperado_num": ev.get("esperado"),
                }
                out.append(self._finaliza_agenda_item(
                    item, divulgado, resultado))
        except Exception as exc:
            self.ausente("agenda_curada", f"eventos curados fora: {exc}")
        if not out:
            self.ausente("agenda", "sem evento nos próximos 30 dias na base")
            return [], None
        prioridade = {"alto": 0, "médio": 1, "medio": 1, "regular": 2}
        out.sort(key=lambda o: (
            self.pd.to_datetime(o["data"], format="%d/%m/%Y"),
            o["hora"] or "99:99",
            prioridade.get(_sem_acento(o.get("impacto")), 3)))
        # Rótulo do próximo gatilho: divulgado nunca é "próximo dado".
        proximos = [o for o in out if not o.get("divulgado")]
        if not proximos:
            return out, None
        primeiro = proximos[0]
        quando = ("hoje" if primeiro["dias"] == 0 else
                  "amanhã" if primeiro["dias"] == 1 else
                  f"em {primeiro['dias']} dias")
        rotulo = (f"{primeiro['evento']} ({primeiro['data']}"
                  + (f", {primeiro['hora']} Brasília" if primeiro["hora"] else "")
                  + f", {quando})")
        return out, rotulo

    def _anterior_expectativa(self, evento, data_fim, data, regiao):
        term = self.m["term"]
        texto = _sem_acento(evento)
        is_br = _sem_acento(regiao) in {"br", "brasil"} or (
            not regiao and any(t in texto for t in
                               ("brasil", "ibge", "bcb", "copom", "focus", "ibc")))
        anterior = AUSENTE
        if is_br and ("ibc-br" in texto or "ibc br" in texto):
            ibc = data.get("ibc") or {}
            if ibc.get("mm_pct") is not None:
                anterior = (f"IBC-Br mensal (%): {term.fmt_br(ibc['mm_pct'], 2)} "
                            f"({ibc.get('referencia') or AUSENTE})")
        elif is_br and "pib" in texto:
            pib = data.get("pib") or {}
            if pib.get("pib_qoq") is not None:
                anterior = (f"PIB t/t (%): {term.fmt_br(pib['pib_qoq'], 1)} "
                            f"({pib.get('referencia') or AUSENTE})")
        if anterior == AUSENTE and is_br and "ipca" in texto:
            caminho = ("data/precos/ipca15_mensal_ibge.csv"
                       if "ipca-15" in texto or "ipca 15" in texto
                       else "data/precos/ipca_mensal_ibge.csv")
            frame = self._serie(caminho)
            valor, _, ref = self._ultimo(frame)
            if valor is not None:
                rotulo = "IPCA-15" if "15" in texto else "IPCA"
                anterior = (f"{rotulo} (%): {term.fmt_br(valor, 2)} "
                            f"({ref:%m/%Y})")
        if anterior == AUSENTE and is_br and ("pnad" in texto
                                              or "desemprego" in texto):
            pnad = term.read_csv(
                self.raiz, "data/mercado_trabalho/pnad_desemprego.csv")
            if not pnad.empty and "valor" in pnad.columns:
                valores = self.pd.to_numeric(
                    pnad["valor"], errors="coerce").dropna()
                if len(valores):
                    anterior = (f"Desemprego (%): "
                                f"{term.fmt_br(float(valores.iloc[-1]), 1)} "
                                f"({pnad.iloc[-1].get('periodo_label') or AUSENTE})")
        if anterior == AUSENTE and is_br:
            ref = self.m["agenda_expectations"].agenda_reference(evento, data)
            if ref:
                anterior = (f"{ref['label']}: {term.fmt_br(ref['value'], 2)} "
                            f"({ref['reference']})")
        expectativa = AUSENTE
        try:
            ano = int(self.pd.Timestamp(data_fim).year)
        except Exception:
            ano = self.agora.year
        if is_br and ("copom" in texto
                      or ("selic" in texto and "focus" not in texto)):
            valor = self._focus_value("Selic", ano)
            if valor is not None:
                expectativa = (f"Focus Selic fim de {ano}: "
                               f"{term.fmt_br(valor, 2, '%')} "
                               "(não é consenso da reunião)")
        elif is_br and "ipca" in texto and "regional" not in texto \
                and "ipca-15" not in texto and "ipca 15" not in texto:
            # IPCA cheio: Focus mensal é a mesma série, esperado válido.
            # IPCA-15: Focus do mês cheio é outra janela — não entra
            # nem como referência; sem consenso curado, sem consenso.
            expectativa = self._focus_ipca_mensal(data_fim) or expectativa
        elif is_br and "pib" in texto:
            valor = self._focus_value("PIB Total", ano)
            if valor is not None:
                expectativa = (f"Focus PIB {ano}: "
                               f"{term.fmt_br(valor, 2, '% no ano')} "
                               "(não é o t/t do trimestre)")
        pontual = self.m["agenda_expectations"].event_expectation(
            evento, data_fim, now=self.agora)
        if pontual and pontual.get("curado"):
            if pontual.get("esperado_texto"):
                expectativa = pontual["esperado_texto"]
            elif pontual.get("esperado") is not None:
                expectativa = (
                    f"consenso da prévia: "
                    f"{term.fmt_br(pontual['esperado'], 2, '%')} no mês"
                    + (f" · {term.fmt_br(pontual['esperado_12m'], 2, '%')} "
                       f"em 12 meses" if pontual.get("esperado_12m") else "")
                    + f" ({pontual['fonte']})")
            if pontual.get("anterior_texto"):
                anterior = pontual["anterior_texto"]
            self._curto_curado = {
                "anterior_curto": pontual.get("anterior_curto") or "",
                "expectativa_curta": pontual.get("esperado_curto") or "",
                "esperado_num": pontual.get("esperado")}
            # Resultado curado datado (fonte+coleta) viaja junto do
            # consenso: agenda() só o exibe se o evento já divulgou.
            self._resultado_curado = self.m["agenda_expectations"] \
                .resultado_curado(pontual, now=self.agora)
        elif pontual:
            expectativa = (
                f"{pontual['measure']}: {term.fmt_br(pontual['current'], 2, '%')} → "
                f"{term.fmt_br(pontual['expected'], 2, '%')} esperado "
                f"({pontual['expectation_label']})")
        # Focus é a própria divulgação de expectativas: o comparável é o
        # boletim anterior, rotulado como tal — não consenso da reunião.
        if is_br and "focus" in texto and anterior == AUSENTE \
                and self.ok(term.SRC_FOCUS):
            focus = term.focus_rows(self.raiz)
            if focus:
                bits = [f"{r['label'].split(' (')[0]} {focus['current_year']} "
                        f"{term.fmt_br(r['current'], r['decimals'])}"
                        for r in focus["rows"]]
                anterior = (f"Focus anterior "
                            f"(coleta até {focus['date']:%d/%m/%Y}): "
                            + " · ".join(bits))
                if expectativa == AUSENTE:
                    expectativa = ("é a própria divulgação das expectativas; "
                                   "sem consenso prévio coletado")
        # Ausência rotulada, nunca vazio disfarçado nem consenso inventado.
        if anterior == AUSENTE:
            anterior = "sem dado anterior comparável na base coletada"
        if expectativa == AUSENTE:
            expectativa = "sem consenso coletado nesta base"
        return anterior, expectativa

    def _focus_ipca_mensal(self, data_fim, previa=False):
        term = self.m["term"]
        if not self.ok(term.SRC_FOCUS):
            return None
        frame = term.read_csv(
            self.raiz, "data/expectativas/focus_expectativas_mensais.csv")
        if frame.empty or "Indicador" not in frame.columns:
            return None
        frame = frame.copy()
        frame["Data"] = self.pd.to_datetime(frame["Data"], errors="coerce")
        frame["DataReferencia"] = self.pd.to_datetime(
            frame["DataReferencia"], errors="coerce")
        frame["Mediana"] = self.pd.to_numeric(frame["Mediana"], errors="coerce")
        frame = frame.dropna(subset=["Data", "DataReferencia", "Mediana"])
        if "baseCalculo" in frame.columns:
            base_zero = frame[self.pd.to_numeric(
                frame["baseCalculo"], errors="coerce") == 0]
            if not base_zero.empty:
                frame = base_zero
        # IPCA cheio sai no mês seguinte ao de referência (12/01 divulga
        # dez): esperado do mês anterior. IPCA-15 sai no próprio mês de
        # referência (23/12 divulga dez): esperado do mês do evento.
        # Trocar os dois punha novembro já realizado como "esperado".
        alvo = self.pd.Timestamp(data_fim).to_period("M") - (0 if previa else 1)
        subset = frame[(frame["Indicador"] == "IPCA")
                       & (frame["DataReferencia"].dt.to_period("M") == alvo)]
        if subset.empty:
            return None
        item = subset.sort_values("Data").iloc[-1]
        return (f"Focus IPCA {alvo.strftime('%m/%Y')}: "
                f"{term.fmt_br(item['Mediana'], 2, '%')} "
                f"(coleta até {self.pd.Timestamp(item['Data']):%d/%m/%Y})")

    def overnight(self, noticias=None):
        term, abertura = self.m["term"], self.m["abertura"]
        rows = abertura.overnight_rows(
            self.raiz, today=self.pd.Timestamp(self.agora.replace(tzinfo=None)))
        # Cada base com aprovação própria: Mercados globais fora não
        # zera minério/DXY (CSV próprio), e vice-versa.
        base_da_linha = {
            "Minério de ferro 62% Fe": term.SRC_MINERIO,
            "DXY (dólar global)": term.SRC_DXY,
        }
        rows = [r for r in rows
                if (self.ok_base_nova(base_da_linha[r["label"]])
                    if r["label"] in base_da_linha
                    else self.ok(term.SRC_MUNDO))]
        if not self.ok(term.SRC_MUNDO):
            self.ausente("overnight", FORA)
        if not rows:
            self.ausente("overnight", "sem observação na base aprovada")
            return [], None
        out = [{
            "grupo": r["group"], "ativo": r["label"], "valor": r["value"],
            "variacao_pct": r["variation_text"], "referencia": r["ref"],
            "idade_dias": r["age_days"],
            # Coleta antes do fechamento da bolsa: parcial, não
            # fechamento (Ásia das 01:03 BRT em 22/12).
            "parcial": bool(r.get("parcial")),
            # Referência anterior à dos vizinhos do grupo (Nikkei
            # atrasado ao lado das outras Ásia): declarada, pra não
            # parecer o mesmo pregão comparável.
            "ref_atrasada": bool(r.get("ref_atrasada")),
            "nota_ref": r.get("nota_ref") or "",
            "fonte": r.get("fonte") or "",
            "semana": r.get("week_text") or
                      "",
            "spark": r.get("spark") or [],
            "spark_semana": r.get("spark_semana") or [],
            # Horizontes (dia/semana/mês/3m/12m/ano/ciclo) sobre a
            # série datada; janela sem base é null, não vira chip e
            # a ausência é declarada na nota única sob a grade.
            "horizontes": r.get("horizontes") or {},
            "janelas": r.get("janelas") or dict(JANELAS_NULAS),
            "faixa_12m": r.get("faixa_12m"),
            "faixa_longa": r.get("faixa_longa"),
            "spark_12m": r.get("spark_12m") or [],
            "motivo": motivo_overnight(r["label"], noticias or []),
            "por_que_hoje": self._por_que_hoje_unico(
                r["label"], (r.get("horizontes") or {}).get("dia"),
                noticias or []),
        } for r in rows]
        return out, abertura.overnight_reading(rows)

    # ---------------------------------------------- grade de 24 tiles
    def _tile(self, grupo, nome, fonte, significado, frame=None, *,
              decimais=2, sufixo="%", delta_sufixo=" p.p.", prefixo="",
              delta_modo="pp", ref_fmt="%m/%Y", valor=None, delta=None,
              referencia=None, delta_decimais=2, delta_texto=None,
              explicacao="", leitura="", contexto="", contexto_frame=None,
              contexto_kwargs=None, delta_rotulo=None, proxima=None,
              cadencia_sem_base="mensal"):
        term = self.m["term"]
        base = {"grupo": grupo, "nome": nome, "fonte": fonte,
                "significado": significado, "explicacao": explicacao,
                "proxima": proxima or
                "sem divulgação prevista na agenda de 30 dias"}
        if fonte is not None and not self.ok(fonte):
            return {**base, "spark": [], "referencia_detalhe": "",
                    "valor": AUSENTE, "delta": FORA,
                    "referencia": AUSENTE,
                    "delta_rotulo": "sem delta: base fora da leitura aprovada",
                    "contexto": "sem contexto histórico nesta edição: "
                                "base fora da leitura aprovada",
                    "leitura": "Sem leitura nesta edição: base fora da "
                               "leitura aprovada, número não exibido."}
        anterior_ref = None
        ref_data = None
        aviso_frescor = ""
        spark_frame = frame if frame is not None else contexto_frame
        if frame is not None:
            valor, delta_pp, ref = self._ultimo(frame)
            if valor is None:
                return {**base, "spark": [], "referencia_detalhe": "",
                        "valor": AUSENTE, "delta": "sem dado na base",
                        "referencia": AUSENTE,
                        "delta_rotulo": "sem delta: sem dado na base",
                        "contexto": "sem série histórica na base aprovada "
                                    "para contextualizar o nível",
                        "leitura": "Sem leitura nesta edição: sem dado na base."}
            if delta_modo == "pct" and len(frame) >= 2:
                anterior = float(frame.iloc[-2]["valor"])
                delta = (valor / anterior - 1) * 100 if anterior else None
            else:
                delta = delta_pp
            referencia = ref.strftime(ref_fmt)
            ref_data = ref
            if len(frame) >= 2:
                anterior_ref = frame.iloc[-2]["data"].strftime(ref_fmt)
        if valor is None:
            return {**base, "spark": [], "referencia_detalhe": "",
                    "valor": AUSENTE, "delta": FORA,
                    "referencia": AUSENTE,
                    "delta_rotulo": "sem delta: base fora da leitura aprovada",
                    "contexto": "sem contexto histórico nesta edição: "
                                "base fora da leitura aprovada",
                    "leitura": "Sem leitura nesta edição: número não "
                               "disponível na base aprovada."}
        if fonte is None:
            # Tile sem base própria na auditoria (IPCA-15, dívida,
            # primário, balança): ninguém vigia o frescor dele, então a
            # cadência é conferida aqui. Defasado/sem referência sai
            # (ausência declarada); em atenção, o atraso é dito na
            # leitura — número velho nunca aparece como se fosse novo.
            freshness = self.m["data_freshness"]
            ref_frescor = ref_data if ref_data is not None else referencia
            estado, _motivo = freshness.freshness_state(
                ref_frescor, cadencia_sem_base, now=self.agora)
            base["frescor"] = estado
            if estado in ("defasado", "indisponivel"):
                detalhe = (f"última referência {referencia}"
                           if referencia and referencia != AUSENTE
                           else "sem referência datada")
                return {**base, "spark": [], "referencia_detalhe": "",
                        "valor": AUSENTE,
                        "delta": "referência defasada",
                        "referencia": referencia or AUSENTE,
                        "delta_rotulo": "sem delta: referência fora da "
                                        "cadência esperada",
                        "contexto": "sem contexto histórico nesta edição: "
                                    "referência defasada",
                        "leitura": "Sem leitura nesta edição: série sem "
                                   "base própria na auditoria e "
                                   f"{detalhe}, fora da cadência "
                                   f"{cadencia_sem_base} esperada — número "
                                   "não exibido."}
            if estado == "atencao":
                aviso_frescor = (
                    f"Referência de {referencia}, aguardando divulgação "
                    "mais recente (série sem base própria na auditoria). ")
        gap = _gap_anterior(frame if frame is not None else contexto_frame)
        if gap and delta_texto != "acumulado 12m":
            # Anterior é buraco da base, não pregão anterior: sem delta
            # de pregão inventado; a data do buraco fica declarada.
            delta = None
            delta_texto = "sem pregão anterior na base"
            delta_rotulo = (f"última leitura anterior em "
                            f"{gap[1]:%d/%m/%Y} — buraco de {gap[0]} dias "
                            "na base, sem variação de pregão")
        if delta_texto is not None:
            pass
        elif delta is None:
            delta_texto = "sem Δ na base"
        elif round(delta, delta_decimais) == 0:
            delta_texto = "sem alteração vs ant."
        else:
            delta_texto = (term.fmt_br(delta, delta_decimais, delta_sufixo,
                                       signed=True) + " vs ant.")
        if delta_rotulo is None:
            if delta is None:
                delta_rotulo = "sem delta comparável na base"
            elif anterior_ref:
                delta_rotulo = f"vs {anterior_ref}"
            else:
                delta_rotulo = "vs leitura anterior"
        if not contexto:
            fonte_contexto = contexto_frame if contexto_frame is not None else frame
            if fonte_contexto is not None:
                kwargs = {"decimais": decimais, "sufixo": sufixo,
                          "prefixo": prefixo, "janela_anos": 5}
                kwargs.update(contexto_kwargs or {})
                contexto = self._contexto(fonte_contexto, **kwargs)
            else:
                contexto = ("sem série histórica na base aprovada para "
                            "contextualizar o nível")
        if callable(leitura):
            leitura = leitura(valor, delta)
        if aviso_frescor:
            leitura = aviso_frescor + (leitura or significado)
        spark, spark_janela = _spark_com_janela(spark_frame)
        # Gráfico de direção = janela do número ao lado (combinado
        # Wallace): grade usa o delta, card grande usa a semana.
        if delta_texto == "acumulado 12m":
            spark_delta = [0, _round(valor, 4)] if valor else []
        else:
            spark_delta = _spark_delta(spark_frame)
            if spark_delta:
                spark_delta[-1] = _round(valor, 4)
                if delta is not None and delta != 0 and (
                        (spark_delta[-1] - spark_delta[0]) * delta < 0):
                    spark_delta = []  # front deriva dos extremos exibidos
        spark_semana = _spark_semana(spark_frame, self.m["abertura"])
        if spark_semana:
            spark_semana[-1] = _round(valor, 4)
        # Série parada na janela curta (Selic): escada de decisões
        # do ciclo inteiro (desde a mínima de 10,50% em 09/05/2024)
        # em vez de card sem gráfico ou reta muda; 24 meses cortavam
        # a mínima e escondiam de onde a alta partiu.
        escada = (_escada(
            spark_frame,
            desde=(self.m["abertura"].SELIC_MINIMA_INICIO
                   if nome == "Meta Selic" else None),
            # Mínima foi platô (mai–set/2024); a alta começa em
            # 19/09/2024, mesma base do prazo "ciclo" do big4 —
            # "desde a mínima (09/05)" brigava com o set/2024 dele.
            rotulo=("Selic: mínima de 10,50% de mai a set/2024 · "
                    "alta desde 19/09/2024" if nome == "Meta Selic"
                    else None))
            if spark and max(spark) == min(spark) else None)
        return {**base, "spark": spark, "spark_janela": spark_janela,
                "escada": escada,
                "spark_delta": spark_delta, "spark_semana": spark_semana,
                "referencia_detalhe": _referencia_detalhe(
                    nome, spark_frame, valor, leitura or ""),
                "valor": _moeda(prefixo, valor, decimais, sufixo),
                "delta": delta_texto, "referencia": referencia or AUSENTE,
                "delta_rotulo": delta_rotulo, "contexto": contexto,
                "leitura": leitura or significado}

    def indicadores(self, agenda=None):
        """Grade fixa de 24 (4 grupos × 6), identidade estável como na home.

        Cada tile carrega delta rotulado (vs quando), próxima divulgação
        da agenda de 30 dias (ou ausência declarada), contexto histórico
        (percentil/faixa da própria série), leitura de 1 frase e
        explicação do indicador para tooltip.
        """
        term = self.m["term"]
        paineis = self.m["paineis"]
        abertura = self.m["abertura"]
        tiles = []

        def proxima(termos, excluir=(), sufixo=""):
            for evento in agenda or []:
                if evento.get("divulgado"):
                    continue
                if _sem_acento(evento.get("regiao")) not in ("brasil", "br", ""):
                    continue
                texto = _sem_acento(evento.get("evento"))
                if any(t in texto for t in excluir):
                    continue
                if any(t in texto for t in termos):
                    quando = evento["data"]
                    if evento.get("hora"):
                        quando += f", {evento['hora']} Brasília"
                    return f"{evento['evento']} em {quando}{sufixo}"
            return "sem divulgação prevista na agenda de 30 dias"

        mercado = "preço de mercado, sem divulgação agendada"
        ipca12_frame = term.ipca_12m_series(self.raiz)
        ipca12_valor, _, _ = self._ultimo(ipca12_frame)

        g = "Preços e juros"
        anterior12 = (f"vs 12 meses até {_mes_ano(ipca12_frame.iloc[-2]['data'])}"
                      if len(ipca12_frame) >= 2 else None)
        tiles.append(self._tile(
            g, "IPCA 12 meses", term.SRC_IPCA,
            "Inflação oficial acumulada; referência do poder de compra e da meta.",
            frame=ipca12_frame, delta_rotulo=anterior12,
            explicacao="Quanto os preços subiram em 12 meses (IBGE). É a "
                       "inflação que corrói o poder de compra e que a meta "
                       "do Banco Central tenta manter perto de 3% (teto de 4,50%).",
            leitura=lambda v, d: (
                f"Inflação de 12 meses em {term.fmt_br(v, 2, '%')}, acima do "
                "teto da meta (4,50%): mantém pressão para juro alto por "
                "mais tempo." if v > 4.5 else
                f"Inflação de 12 meses em {term.fmt_br(v, 2, '%')}, abaixo do "
                "piso da meta (1,50%): inflação fraca demais também é "
                "fora da faixa." if v < 1.5 else
                f"Inflação de 12 meses em {term.fmt_br(v, 2, '%')}, dentro da "
                "faixa da meta (1,50–4,50%): alivia a pressão sobre os juros."),
            proxima=proxima(("ipca",), excluir=("ipca-15", "ipca 15", "ipca-e", "especial",
                         "regional"))))
        tiles.append(self._tile(
            g, "IPCA do mês", term.SRC_IPCA,
            "Inflação do mês; composição e núcleos dizem a persistência.",
            frame=self._serie("data/precos/ipca_mensal_ibge.csv"),
            explicacao="Inflação oficial de um mês (IBGE). Um mês isolado "
                       "oscila com alimento e energia; a tendência aparece "
                       "nos núcleos e no acumulado de 12 meses.",
            leitura=lambda v, d: (
                f"Preços subiram {term.fmt_br(v, 2, '%')} no mês"
                + (f", {term.fmt_br(d, 2, ' p.p.', signed=True)} vs o mês "
                   "anterior" if d is not None else "")
                + ": entra na conta do IPCA de 12 meses e da correção do IPCA+."),
            proxima=proxima(("ipca",), excluir=("ipca-15", "ipca 15", "ipca-e", "especial",
                         "regional"))))
        tiles.append(self._tile(
            g, "IPCA-15 do mês", None,
            "Prévia do IPCA; antecipa a leitura do mês cheio.",
            frame=self._serie("data/precos/ipca15_mensal_ibge.csv"),
            explicacao="Prévia da inflação do mês, coletada antes do IPCA "
                       "cheio (IBGE). Antecipa a direção, não substitui o "
                       "número final.",
            leitura=lambda v, d: (
                f"Prévia de {term.fmt_br(v, 2, '%')} no mês: se o IPCA cheio "
                "confirmar, é esse ritmo que entra na correção do IPCA+."),
            proxima=proxima(("ipca-15", "ipca 15"))))
        selic_frame = self._serie("data/curto_prazo/selic_meta_aa.csv")
        selic_valor, _, _ = self._ultimo(selic_frame)
        parada_desde = None
        if selic_valor is not None and not selic_frame.empty:
            diferentes = selic_frame[selic_frame["valor"] != selic_valor]
            if not diferentes.empty:
                depois = selic_frame[
                    selic_frame["data"] > diferentes.iloc[-1]["data"]]
                if not depois.empty:
                    parada_desde = depois.iloc[0]["data"]
        tiles.append(self._tile(
            g, "Meta Selic", term.SRC_SELIC,
            "Taxa básica de juros; referência do rendimento do pós-fixado.",
            frame=selic_frame, sufixo="% a.a.", ref_fmt="%d/%m/%Y",
            explicacao="Taxa básica definida pelo Copom (Banco Central). "
                       "É a referência do rendimento do pós-fixado (CDI "
                       "anda colado nela) e do custo do dinheiro na economia.",
            leitura=lambda v, d: (
                f"Selic em {term.fmt_br(v, 2, '%')} ao ano"
                + (f", sem mudança desde {parada_desde:%d/%m/%Y}"
                   if parada_desde is not None else "")
                + ": é o rendimento de referência de quem está no pós-fixado."),
            proxima=proxima(("copom", "selic"), excluir=("focus",))))
        acumulado = (paineis.cdi_accumulated_12m(
            self._serie("data/curto_prazo/cdi_diario.csv"))
            if self.ok(term.SRC_CDI) else None)
        cdi_frame = self._serie("data/curto_prazo/cdi_diario.csv")
        cdi12_frame = self.pd.DataFrame(columns=["data", "valor"])
        if len(cdi_frame) >= 200:
            # Mesma janela de calendário do acumulado exibido (12 meses),
            # via produto acumulado: valor[i] = cum[i]/cum[corte] - 1.
            datas = list(cdi_frame["data"])
            cum = (1 + cdi_frame["valor"] / 100).cumprod().tolist()
            linhas_cdi = []
            for i, data_i in enumerate(datas):
                corte = data_i - self.pd.DateOffset(months=12)
                j = cdi_frame["data"].searchsorted(corte, side="right") - 1
                if j >= 0 and datas[j + 1] <= corte + self.pd.Timedelta(days=10):
                    linhas_cdi.append({
                        "data": data_i,
                        "valor": (cum[i] / cum[j] - 1) * 100})
            if linhas_cdi:
                cdi12_frame = self.pd.DataFrame(linhas_cdi)

        def leitura_cdi(v, d):
            texto = (f"Quem ficou no pós-fixado rendeu {term.fmt_br(v, 2, '%')} "
                     "em 12 meses")
            if ipca12_valor is not None:
                real = paineis.real_rate_fisher(v, ipca12_valor)
                texto += (f", ou {term.fmt_br(real, 2, '%')} acima da "
                          f"inflação de 12 meses ({term.fmt_br(ipca12_valor, 2, '%')})")
            return texto + "."
        tiles.append(self._tile(
            g, "CDI 12 meses", term.SRC_CDI,
            "Referência da renda fixa pós-fixada nos últimos 12 meses.",
            valor=acumulado["valor"] if acumulado else None,
            referencia=(acumulado["referencia"].strftime("%d/%m/%Y")
                        if acumulado else None),
            delta_texto="acumulado 12m",
            delta_rotulo=(f"acumulado de 12 meses até "
                          f"{acumulado['referencia']:%d/%m/%Y}"
                          if acumulado else None),
            contexto_frame=cdi12_frame,
            explicacao="Quanto rendeu, em 12 meses, a taxa que remunera a "
                       "maior parte da renda fixa pós-fixada (CDB, LCI/LCA "
                       "e fundos DI acompanham o CDI).",
            leitura=leitura_cdi,
            proxima=proxima(("copom",), excluir=("focus",),
                            sufixo=" (decisão da Selic, que guia o CDI)")))
        curve = term.curve_data(self.raiz) if self.ok(term.SRC_CURVAS) else None
        v5 = next((v for v in (curve or {}).get("vertices", [])
                   if v["years"] == 5 and _vertice_na_tolerancia(v)), None)
        pref5 = self._serie_curva(5, "TAXA_PREF")
        real5 = self._serie_curva(5, "TAXA_IPCA")
        breakeven_frame = self.pd.DataFrame(columns=["data", "valor"])
        if not pref5.empty and not real5.empty:
            juntos = pref5.merge(real5, on="data", suffixes=("_pre", "_real"))
            juntos["valor"] = [paineis.fisher_breakeven(pre, real, 1260)
                               for pre, real in zip(juntos["valor_pre"],
                                                    juntos["valor_real"])]
            breakeven_frame = juntos[["data", "valor"]].dropna().reset_index(drop=True)
        be_delta = None
        be_rotulo = None
        if len(breakeven_frame) >= 2:
            be_delta = float(breakeven_frame.iloc[-1]["valor"]
                             - breakeven_frame.iloc[-2]["valor"]) * 100
            be_rotulo = (f"vs curva anterior "
                         f"({breakeven_frame.iloc[-2]['data']:%d/%m/%Y})")
        tiles.append(self._tile(
            g, "Breakeven 5a (Fisher)", term.SRC_CURVAS,
            "Inflação que o mercado espera em 5 anos: o IPCA médio que empata "
            "prefixado e IPCA+ nesse prazo.",
            valor=v5.get("breakeven") if v5 else None, delta=be_delta,
            delta_sufixo=" bp", delta_decimais=0, delta_rotulo=be_rotulo,
            referencia=curve["date"].strftime("%d/%m/%Y") if curve else None,
            contexto_frame=breakeven_frame,
            explicacao="Não é previsão de inflação: é a inflação média de "
                       "5 anos embutida nos preços, aquela que empata o "
                       "prefixado com o IPCA+. Inflação acima disso favorece "
                       "o IPCA+; abaixo, o prefixado.",
            leitura=lambda v, d: (
                f"O mercado precifica inflação média de {term.fmt_br(v, 2, '%')} "
                "ao ano em 5 anos: acima disso o IPCA+ tende a ganhar do "
                "prefixado, abaixo acontece o contrário."),
            proxima=mercado))

        g = "Mercado"
        ptax_frame = self._serie("data/curto_prazo/ptax_venda.csv")
        ptax_semana, _ = abertura.week_text(
            list(zip(ptax_frame["data"], ptax_frame["valor"]))) \
            if not ptax_frame.empty else ("", None)
        tiles.append(self._tile(
            g, "PTAX venda", term.SRC_PTAX,
            "Câmbio oficial de referência do BCB.",
            frame=ptax_frame, decimais=4, sufixo="", delta_sufixo="%",
            delta_modo="pct", ref_fmt="%d/%m/%Y", prefixo="R$ ",
            explicacao="Cotação oficial do dólar apurada pelo Banco Central "
                       "a cada pregão; referência para contratos e para o "
                       "valor em reais de ativos no exterior.",
            leitura=lambda v, d: (
                f"Dólar oficial em R$ {term.fmt_br(v, 4)}{_semana_paren(ptax_semana)}: "
                "câmbio menor barateia importados e reduz o retorno em "
                "reais de ativos lá fora, e vice-versa."),
            proxima=mercado))
        ibov_frame = self._serie("data/curto_prazo/ibovespa_ipea.csv")
        ibov_semana, _ = abertura.week_text(
            list(zip(ibov_frame["data"], ibov_frame["valor"]))) \
            if not ibov_frame.empty else ("", None)

        def leitura_ibov(v, d):
            texto = f"Ibovespa em {term.fmt_br(v, 0)} pontos{_semana_paren(ibov_semana)}"
            if not ibov_frame.empty:
                janela = ibov_frame[
                    ibov_frame["data"] > ibov_frame.iloc[-1]["data"]
                    - self.pd.DateOffset(years=5)]
                if not janela.empty:
                    maxima = janela.loc[janela["valor"].idxmax()]
                    distancia = (v / float(maxima["valor"]) - 1) * 100
                    texto += (f", {term.fmt_br(abs(distancia), 1, '%')} "
                              f"{'abaixo' if distancia < 0 else 'acima'} da "
                              f"máxima de 5 anos ({term.fmt_br(float(maxima['valor']), 0)} "
                              f"em {maxima['data']:%d/%m/%Y})")
            return texto + "."
        tiles.append(self._tile(
            g, "Ibovespa", term.SRC_IBOV,
            "Termômetro agregado da bolsa brasileira (preço, sem dividendos).",
            frame=ibov_frame, decimais=0, sufixo="", delta_sufixo="%",
            delta_modo="pct", ref_fmt="%d/%m/%Y",
            contexto_kwargs={"janela_anos": 5},
            explicacao="Índice das ações mais negociadas da B3, em pontos. "
                       "Mede preço, sem contar dividendos; nível sozinho "
                       "não diz se está caro ou barato.",
            leitura=leitura_ibov, proxima=mercado))
        anbima, anbima_delta, anbima_ref = (
            term.anbima_10y(self.raiz) if self.ok(term.SRC_CURVAS)
            else (None, None, None))
        anbima10_frame = self._serie_curva(10, "TAXA_PREF")
        if anbima is not None and (
                anbima10_frame.empty
                or anbima_ref is None
                or self.pd.Timestamp(anbima10_frame.iloc[-1]["data"])
                != self.pd.Timestamp(anbima_ref)):
            # Curva mais recente sem vértice de ~10a dentro da tolerância
            # (série tolerada não alcança a data da curva): o tile sai em
            # vez de exibir o vértice distante com rótulo de 10 anos.
            anbima, anbima_delta = None, None
        anbima_semana, _ = abertura.week_text(
            list(zip(anbima10_frame["data"], anbima10_frame["valor"])),
            mode="bp", decimals=0, suffix=" bp") \
            if not anbima10_frame.empty else ("", None)
        tiles.append(self._tile(
            g, "ANBIMA 10a", term.SRC_CURVAS,
            "Juro nominal de mercado para 10 anos; embute prêmio fiscal e de prazo.",
            valor=anbima, delta=anbima_delta, delta_sufixo=" bp",
            delta_decimais=0, sufixo="% a.a.",
            delta_rotulo=(f"vs curva anterior ({anbima10_frame.iloc[-2]['data']:%d/%m/%Y})"
                          if anbima_delta is not None
                          and len(anbima10_frame) >= 2 else None),
            referencia=anbima_ref.strftime("%d/%m/%Y") if anbima_ref else None,
            contexto_frame=anbima10_frame,
            explicacao="Taxa que o mercado cobra para emprestar ao governo "
                       "por 10 anos em taxa fixa. Sobe quando a confiança "
                       "fiscal piora ou a inflação esperada aumenta.",
            leitura=lambda v, d: (
                f"Juro longo em {term.fmt_br(v, 2, '%')} ao ano"
                f"{_semana_paren(anbima_semana)}: é o preço do prazo e do risco fiscal "
                "embutido nos títulos longos."),
            proxima=mercado))
        spread = (term.spread_series(self.raiz)
                  if self.ok(term.SRC_DIFERENCIAL) else self.pd.DataFrame())
        if not spread.empty:
            last = spread.iloc[-1]
            delta = (float(last["spread_pb"] - spread.iloc[-2]["spread_pb"])
                     if len(spread) >= 2 else None)
            spread_frame = self.pd.DataFrame({
                "data": spread["data"], "valor": spread["spread_pb"]})
            spread_semana, _ = abertura.week_text(
                list(zip(spread_frame["data"], spread_frame["valor"])),
                mode="pp", decimals=0, suffix=" bp")
            tiles.append(self._tile(
                g, "Diferencial BR–EUA 10a", term.SRC_DIFERENCIAL,
                "Diferença entre o juro de 10 anos do Brasil e o dos EUA "
                "na mesma data (não é EMBI+/CDS).",
                valor=float(last["spread_pb"]), delta=delta, decimais=0,
                sufixo=" bp", delta_sufixo=" bp", delta_decimais=0,
                delta_rotulo=(f"vs {spread.iloc[-2]['data']:%d/%m/%Y}"
                              if len(spread) >= 2 else None),
                referencia=self.pd.Timestamp(last["data"]).strftime("%d/%m/%Y"),
                contexto_frame=spread_frame,
                contexto_kwargs={"decimais": 0, "sufixo": " bp"},
                explicacao="Quantos pontos percentuais o juro longo daqui "
                           "paga acima do americano (100 bp = 1 p.p.). É o "
                           "prêmio que o mercado cobra pelo risco Brasil; "
                           "não é o EMBI+ nem o CDS.",
                leitura=lambda v, d: (
                    f"Diferença de {term.fmt_br(v, 0, ' bp')} "
                    f"({term.fmt_br(v / 100, 2, ' p.p.')}) entre o juro "
                    f"longo daqui e o dos EUA{_semana_paren(spread_semana)}."),
                proxima=mercado))
        else:
            tiles.append(self._tile(
                g, "Diferencial BR–EUA 10a", term.SRC_DIFERENCIAL,
                "Diferença entre o juro de 10 anos do Brasil e o dos EUA "
                "na mesma data (não é EMBI+/CDS).",
                valor=None,
                explicacao="Quantos pontos percentuais o juro longo daqui "
                           "paga acima do americano (100 bp = 1 p.p.). É o "
                           "prêmio que o mercado cobra pelo risco Brasil.",
                proxima=mercado))
        world = ({r["label"]: r for r in term.global_rows(self.raiz)}
                 if self.ok(term.SRC_MUNDO) else {})
        for nome, significado, coluna, explicacao, leitura_fn in (
                ("UST 10a", "Juro americano de 10 anos; custo global do dinheiro.",
                 "ust_10y",
                 "Taxa do título de 10 anos do governo americano. Quando "
                 "sobe, o dinheiro fica mais caro no mundo e sobra menos "
                 "fluxo para emergentes como o Brasil.",
                 lambda v, semana: (
                     f"Juro americano de 10 anos em {term.fmt_br(v, 2, '%')} "
                     f"({semana}): custo global do dinheiro que compete com "
                     "o Brasil pelo fluxo.")),
                ("VIX", "Medo precificado nas opções do S&P 500; aversão a risco.",
                 "vix_nivel",
                 "Índice do medo: mede a oscilação esperada da bolsa "
                 "americana embutida nas opções. Convenção de mercado: "
                 "abaixo de 20, medo baixo; 20 a 30, atenção; acima de "
                 "30, medo alto. Média histórica perto de 19–20.",
                 lambda v, semana: (
                     f"VIX em {term.fmt_br(v, 1)} ({semana}): "
                     + ("acima de 30, medo alto precificado."
                        if v >= 30 else
                        "entre 20 e 30, patamar de atenção."
                        if v >= 20 else
                        "abaixo de 20, medo precificado baixo — "
                        "não ausência de risco.")))):
            row = world.get(nome)
            serie = self._serie_mundo(coluna)
            valor_mundo, _, _ = self._ultimo(serie)
            semana_mundo, _ = abertura.week_text(
                list(zip(serie["data"], serie["valor"])),
                mode="pp" if nome == "UST 10a" else "pct",
                suffix=" p.p." if nome == "UST 10a" else "%") \
                if not serie.empty else ("", None)
            if row and valor_mundo is not None:
                gap_mundo = _gap_anterior(serie)
                anterior_mundo = (serie.iloc[-2]["data"]
                                  if len(serie) >= 2 else None)
                tiles.append({
                    "grupo": g, "nome": nome, "fonte": term.SRC_MUNDO,
                    "significado": significado, "explicacao": explicacao,
                    "valor": row["value"],
                    "delta": ("sem pregão anterior na base" if gap_mundo
                              else f"{row['variation_text']} vs ant."),
                    "referencia": row["ref"],
                    "delta_rotulo": (
                        f"última leitura anterior em "
                        f"{anterior_mundo:%d/%m/%Y} — buraco de "
                        f"{gap_mundo[0]} dias na base, sem variação de pregão"
                        if gap_mundo and anterior_mundo is not None
                        else f"vs {anterior_mundo:%d/%m/%Y}"
                        if anterior_mundo is not None
                        else "sem delta comparável na base"),
                    "contexto": self._contexto(
                        serie, decimais=2 if nome == "UST 10a" else 1,
                        sufixo="%" if nome == "UST 10a" else "",
                        janela_anos=5),
                    "leitura": leitura_fn(valor_mundo, semana_mundo),
                    "spark": _spark(serie), "spark_janela": _spark_com_janela(serie)[1],
                    "spark_delta": _spark_delta(serie),
                    "spark_semana": _spark_semana(serie, abertura),
                    "referencia_detalhe": _referencia_detalhe(
                        nome, serie, valor_mundo),
                    "proxima": mercado})
            else:
                tiles.append(self._tile(
                    g, nome, term.SRC_MUNDO, significado, valor=None,
                    explicacao=explicacao, proxima=mercado))

        g = "Atividade e trabalho"
        tiles.append(self._tile(
            g, "IBC-Br mensal", term.SRC_IBC,
            "Sinal antecedente da atividade (não é o PIB).",
            frame=term.ibc_monthly_series(self.raiz),
            
            explicacao="Índice mensal de atividade do Banco Central, "
                       "antecede o PIB trimestral. Um mês isolado oscila; "
                       "o trimestre diz a tendência.",
            leitura=lambda v, d: (
                f"Atividade variou {term.fmt_br(v, 2, '%', signed=True)} no "
                "mês: sinal antecedente para lucro das empresas e para a "
                "pressa do Banco Central."),
            proxima=proxima(("ibc",))))
        pib_frame = self.pd.DataFrame(columns=["data", "valor"])
        pib = term.read_csv(self.raiz, "data/atividade/pib_trimestral.csv")
        if not pib.empty and "pib_qoq" in pib.columns:
            pib_frame = self.pd.DataFrame({
                "data": self.pd.to_datetime(pib["data"], errors="coerce"),
                "valor": self.pd.to_numeric(pib["pib_qoq"], errors="coerce"),
            }).dropna().reset_index(drop=True)
        tiles.append(self._tile(
            g, "PIB t/t", "PIB trimestral",
            "Produção da economia no trimestre, com ajuste sazonal.",
            frame=pib_frame, decimais=1, sufixo="% t/t",
            explicacao="Crescimento da economia de um trimestre para o "
                       "outro (IBGE), já descontado o efeito da época do ano.",
            leitura=lambda v, d: (
                f"Economia variou {term.fmt_br(v, 1, '%', signed=True)} no "
                "trimestre: ritmo que sustenta (ou não) lucro, emprego e "
                "arrecadação."),
            proxima=proxima(("pib",))))
        for nome, fonte, caminho, significado, explicacao, termos in (
                ("Indústria PIM m/m", "Indústria", "data/atividade/pim_pf.csv",
                 "Produção industrial; sensível ao ciclo e ao crédito.",
                 "Produção da indústria no mês (IBGE). É o setor que mais "
                 "oscila com juro e crédito.",
                 ("industria", "producao industrial", "pim")),
                ("Serviços PMS m/m", "Serviços", "data/atividade/pms.csv",
                 "Setor de maior peso do PIB; ligado a renda e emprego.",
                 "Volume de serviços no mês (IBGE), maior pedaço do PIB e "
                 "o mais ligado a renda, emprego e inflação de serviços.",
                 ("servicos", "pms")),
                ("Varejo PMC m/m", "Varejo", "data/atividade/pmc.csv",
                 "Força do consumo das famílias.",
                 "Vendas do varejo no mês (IBGE): termômetro do consumo "
                 "das famílias.",
                 ("varejo", "comercio", "pmc"))):
            frame = term.read_csv(self.raiz, caminho)
            serie = self.pd.DataFrame(columns=["data", "valor"])
            if not frame.empty and "var_mom" in frame.columns:
                serie = self.pd.DataFrame({
                    "data": self.pd.to_datetime(frame["data"], errors="coerce"),
                    "valor": self.pd.to_numeric(frame["var_mom"], errors="coerce"),
                }).dropna().reset_index(drop=True)
            tiles.append(self._tile(
                g, nome, fonte, significado, frame=serie, decimais=1,
                explicacao=explicacao,
                leitura=lambda v, d, nome=nome: (
                    f"{nome.split(' ')[0]} variou "
                    f"{term.fmt_br(v, 1, '%', signed=True)} no mês: um mês "
                    "isolado não faz tendência, o trimestre confirma."),
                proxima=proxima(termos)))
        pnad = term.read_csv(self.raiz, "data/mercado_trabalho/pnad_desemprego.csv")
        if self.ok("Desemprego") and not pnad.empty and "valor" in pnad.columns:
            valores = self.pd.to_numeric(pnad["valor"], errors="coerce").dropna()
            delta = (float(valores.iloc[-1] - valores.iloc[-2])
                     if len(valores) >= 2 else None)
            pnad_frame = self.pd.DataFrame(columns=["data", "valor"])
            if "periodo_codigo" in pnad.columns:
                codigos = self.pd.to_numeric(pnad["periodo_codigo"],
                                             errors="coerce")
                pnad_frame = self.pd.DataFrame({
                    "data": self.pd.to_datetime(
                        codigos.dropna().astype(int).astype(str) + "01",
                        format="%Y%m%d", errors="coerce"),
                    "valor": valores.loc[codigos.dropna().index],
                }).dropna().reset_index(drop=True)
            tiles.append(self._tile(
                g, "Desemprego PNAD", "Desemprego",
                "Parcela de quem procura trabalho e não encontra; renda e "
                "pressão sobre serviços.",
                valor=float(valores.iloc[-1]), delta=delta, decimais=1,
                referencia=str(pnad.iloc[-1].get("periodo_label") or AUSENTE),
                delta_rotulo="vs trimestre móvel anterior",
                contexto_frame=pnad_frame,
                contexto_kwargs={"decimais": 1},
                explicacao="Taxa de desocupação da PNAD Contínua (IBGE), "
                           "média de três meses. Desemprego baixo sustenta "
                           "renda e consumo — e pressiona preço de serviços.",
                leitura=lambda v, d: (
                    f"Desemprego em {term.fmt_br(v, 1, '%')}: sustenta renda "
                    "e consumo, e mantém pressão sobre a inflação de serviços."),
                proxima=proxima(("desemprego", "pnad"))))
        else:
            tiles.append(self._tile(
                g, "Desemprego PNAD", "Desemprego",
                "Parcela de quem procura trabalho e não encontra; renda e "
                "pressão sobre serviços.",
                valor=None,
                explicacao="Taxa de desocupação da PNAD Contínua (IBGE), "
                           "média de três meses.",
                proxima=proxima(("desemprego", "pnad"))))

        g = "Fiscal, crédito e externo"
        divida_frame = self._serie("data/fiscal/divida_bruta_pct_pib.csv")
        divida_12m = (float(divida_frame.iloc[-1]["valor"]
                            - divida_frame.iloc[-13]["valor"])
                      if len(divida_frame) >= 13 else None)
        tiles.append(self._tile(
            g, "Dívida bruta", None,
            "Dívida bruta do governo geral; trajetória pressiona o juro longo.",
            frame=divida_frame, decimais=1, sufixo="% do PIB",
            explicacao="Tudo que o governo geral deve, em % do PIB (Banco "
                       "Central). O nível importa menos que a trajetória: "
                       "subindo rápido, o mercado cobra juro maior.",
            leitura=lambda v, d: (
                f"Dívida em {term.fmt_br(v, 1, '%')} do PIB"
                + (f", {term.fmt_br(divida_12m, 1, ' p.p.', signed=True)} em "
                   "12 meses" if divida_12m is not None else "")
                + ": trajetória que mantém o juro longo pressionado."),
            proxima=proxima(("divida", "fiscal"))))
        primario = term.read_csv(
            self.raiz, "data/fiscal/resultado_primario_gc_bi.csv")
        frame = self.pd.DataFrame(columns=["data", "valor"])
        if not primario.empty and "valor_bi" in primario.columns:
            primario = primario.copy()
            primario["data"] = self.pd.to_datetime(primario["data"], errors="coerce")
            primario = primario.dropna(subset=["data"]).sort_values("data")
            primario["acum12"] = self.pd.to_numeric(
                primario["valor_bi"], errors="coerce").rolling(12).sum()
            primario = primario.dropna(subset=["acum12"])
            frame = self.pd.DataFrame({"data": primario["data"],
                                       "valor": primario["acum12"]})
        tiles.append(self._tile(
            g, "Primário 12m gov. central", None,
            "Resultado primário acumulado; esforço fiscal antes dos juros.",
            frame=frame, decimais=1, sufixo=" bi", delta_sufixo=" bi",
            prefixo="R$ ", delta_decimais=1,
            contexto_kwargs={"decimais": 1, "sufixo": " bi", "prefixo": "R$ ",
},
            explicacao="Receitas menos despesas do governo central em 12 "
                       "meses, antes de pagar juros. Negativo é déficit "
                       "primário: nem antes dos juros a conta fecha.",
            leitura=lambda v, d: (
                f"{'Déficit' if v < 0 else 'Superávit'} primário de "
                f"R$ {term.fmt_br(abs(v), 1, ' bi')} em 12 meses: é o esforço "
                "fiscal antes da conta de juros."),
            proxima=proxima(("primario", "fiscal"))))
        balanca = term.read_csv(
            self.raiz, "data/setor_externo/balanca_comercial_mensal_usd.csv")
        frame = self.pd.DataFrame(columns=["data", "valor"])
        if not balanca.empty and "saldo_usd_milhoes" in balanca.columns:
            frame = self.pd.DataFrame({
                "data": self.pd.to_datetime(balanca["data"], errors="coerce"),
                "valor": self.pd.to_numeric(
                    balanca["saldo_usd_milhoes"], errors="coerce") / 1000,
            }).dropna().reset_index(drop=True)
        tiles.append(self._tile(
            g, "Balança comercial mês", None,
            "Exportações menos importações no mês.",
            frame=frame, decimais=1, sufixo=" bi", delta_sufixo=" bi",
            prefixo="US$ ", delta_decimais=1,
            contexto_kwargs={"decimais": 1, "sufixo": " bi", "prefixo": "US$ ",
},
            explicacao="Exportações menos importações de bens no mês. "
                       "Superávit traz dólar ao país e tende a segurar o câmbio.",
            leitura=lambda v, d: (
                f"{'Superávit' if v >= 0 else 'Déficit'} comercial de "
                f"US$ {term.fmt_br(abs(v), 1, ' bi')} no mês: fluxo de dólar "
                "que ajuda (ou pressiona) o câmbio."),
            proxima=proxima(("balanca", "comercio exterior"))))
        for nome, arquivo, sufixo, significado, explicacao, leitura_fn in (
                ("Inadimplência total", "inadimplencia_total.csv", "%",
                 "Atrasos acima de 90 dias; qualidade do crédito.",
                 "Parcela do crédito com atraso acima de 90 dias (Banco "
                 "Central). Subindo, aperta consumo e lucro de quem empresta.",
                 lambda v, d: (
                     f"Inadimplência em {term.fmt_br(v, 1, '%')}: "
                     "qualidade do crédito que bancos e varejo sentem; "
                     "julga-se pela faixa histórica e pela direção.")),
                ("Juros às famílias (PF)", "taxa_media_juros_pf.csv", "% a.a.",
                 "Custo médio do crédito às famílias (série PF, distinta do total).",
                 "Taxa média que as famílias pagam no crédito (Banco "
                 "Central), bem acima da Selic por risco e prazo.",
                 lambda v, d: (
                     f"Família pagando {term.fmt_br(v, 1, '%')} ao ano em "
                     "média no crédito: custo que compete com consumo e "
                     "com a renda disponível.")),
                ("Crédito / PIB", "credito_em_relacao_ao_pib.csv", "% do PIB",
                 "Tamanho do sistema de crédito na economia.",
                 "Estoque de crédito em relação ao PIB (Banco Central): "
                 "tamanho do sistema financeiro na economia.",
                 lambda v, d: (
                     f"Crédito de {term.fmt_br(v, 1, '%')} do PIB: tamanho "
                     "do sistema que financia consumo e investimento."))):
            tiles.append(self._tile(
                g, nome, term.SRC_CREDITO, significado,
                frame=self._serie(f"data/credito/{arquivo}"),
                decimais=1, sufixo=sufixo, explicacao=explicacao,
                leitura=leitura_fn,
                proxima=proxima(("credito", "inadimpl"))))
        return [_tile_simples(tile) for tile in tiles]

    def _curva_comparacao(self, curve):
        """Curva hoje vs 1 semana vs 1 mês, só de série real acumulada.

        Base de cada janela: última observação até a data-alvo,
        dentro da tolerância (semana 7±4 dias, mês 30±7 — as mesmas
        de horizontes_de). Sem observação na janela, a janela volta
        None e o front declara "acumulando desde DD/MM": número de
        outra data não é renomeado de semana/mês. DI de janeiro
        compara o mesmo contrato (ticker), nunca janeiro contra
        outro janeiro.
        """
        term = self.m["term"]
        pd = self.pd
        hoje = pd.Timestamp(curve["date"]).normalize()

        def base_janela(datas, dias, tol):
            alvo = hoje - pd.Timedelta(days=dias)
            cand = [d for d in datas
                    if alvo - pd.Timedelta(days=tol) <= d <= alvo]
            return cand[-1] if cand else None

        def fmt_data(ts):
            return pd.Timestamp(ts).strftime("%d/%m/%Y") if ts is not None else None

        anbima = {"desde": None, "hoje": None, "semana": None,
                  "mes": None}
        frame = term._curve_frame(self.raiz)
        if frame is not None and not frame.empty:
            datas = sorted(pd.Timestamp(d).normalize()
                           for d in frame["data_curva"].unique())
            anbima["desde"] = fmt_data(datas[0])

            def vertices_em(data):
                parte = frame[pd.to_datetime(frame["data_curva"])
                              .dt.normalize() == data]
                if parte.empty:
                    return None
                pre, real5 = {}, None
                for anos in (2, 5, 10):
                    dist = (parte["PRAZO_DU"] - anos * 252).abs()
                    if dist.min() > TOLERANCIA_VERTICE_DU:
                        continue
                    linha = parte.iloc[dist.argsort().iloc[0]]
                    pre[str(anos)] = _round(linha["TAXA_PREF"])
                    if anos == 5 and _num(linha.get("TAXA_IPCA")) is not None:
                        real5 = _round(linha["TAXA_IPCA"])
                if not pre:
                    return None
                return {"data": fmt_data(data), "pre": pre,
                        "ipca_mais_5a": real5}

            atual = vertices_em(hoje) or {
                "data": fmt_data(hoje),
                "pre": {str(v["years"]): _round(v["rate"])
                        for v in curve["vertices"]
                        if v["years"] in (2, 5, 10)},
                "ipca_mais_5a": next(
                    (_round(v["real"]) for v in curve["vertices"]
                     if v["years"] == 5 and v.get("real") is not None),
                    None)}
            anbima["hoje"] = atual
            for nome, dias, tol in (("semana", 7, 4), ("mes", 30, 7)):
                base = base_janela(datas, dias, tol)
                if base is None or base == hoje:
                    continue
                snap = vertices_em(base)
                if not snap:
                    continue
                snap["delta_bp"] = {
                    anos: round((atual["pre"][anos] - taxa) * 100)
                    for anos, taxa in snap["pre"].items()
                    if atual["pre"].get(anos) is not None}
                if atual.get("ipca_mais_5a") is not None and \
                        snap.get("ipca_mais_5a") is not None:
                    snap["delta_ipca_mais_5a_bp"] = round(
                        (atual["ipca_mais_5a"]
                         - snap["ipca_mais_5a"]) * 100)
                anbima[nome] = snap

        di = {"desde": None, "contratos": []}
        caminho = self.raiz / "data/curto_prazo/di_futuro_janeiro.csv"
        if caminho.exists():
            try:
                bruto = pd.read_csv(caminho)
            except Exception:
                bruto = pd.DataFrame()
            if not bruto.empty and {"data", "ticker", "vencimento",
                                    "taxa_pct_aa"} <= set(bruto.columns):
                bruto = bruto.copy()
                bruto["data"] = pd.to_datetime(bruto["data"],
                                               errors="coerce")
                bruto["vencimento"] = pd.to_datetime(
                    bruto["vencimento"], errors="coerce")
                bruto["taxa_pct_aa"] = pd.to_numeric(
                    bruto["taxa_pct_aa"], errors="coerce")
                bruto = bruto.dropna(subset=["data", "ticker",
                                             "vencimento",
                                             "taxa_pct_aa"])
                if not bruto.empty:
                    di["desde"] = fmt_data(bruto["data"].min())
                    candidatos = []
                    for ticker, parte in bruto.groupby("ticker"):
                        venc = parte["vencimento"].max()
                        meses = (venc - hoje).days / 30.44
                        if 6 <= meses <= 36:
                            candidatos.append((venc, str(ticker), parte))
                    for venc, ticker, parte in sorted(candidatos)[:2]:
                        serie = (parte.sort_values("data")
                                 .drop_duplicates("data", keep="last"))
                        # Ponto em dia sem pregão B3 é snapshot do
                        # fechamento anterior datado pelo relógio
                        # (24/12/2026): fora se sobra pregão real.
                        try:
                            import feriados_mercado as _fer_di
                            _mask = serie["data"].map(
                                lambda d: _fer_di.eh_pregao(
                                    d, "BR_B3") is not False)
                            if _mask.any():
                                serie = serie[_mask]
                        except Exception:
                            pass
                        datas = [pd.Timestamp(d).normalize()
                                 for d in serie["data"]]
                        taxas = {pd.Timestamp(d).normalize(): float(t)
                                 for d, t in zip(serie["data"],
                                                 serie["taxa_pct_aa"])}
                        data_hoje = datas[-1]
                        item = {
                            "ticker": ticker,
                            "rotulo": f"DI jan/{venc:%y}",
                            "vencimento": fmt_data(venc),
                            "desde": fmt_data(datas[0]),
                            "data_hoje": fmt_data(data_hoje),
                            "hoje": _round(taxas[data_hoje]),
                            "semana": None, "mes": None}
                        for nome, dias, tol in (("semana", 7, 4),
                                                ("mes", 30, 7)):
                            # Janela conta da última observação do
                            # contrato, não da data da curva ANBIMA.
                            alvo = data_hoje - pd.Timedelta(days=dias)
                            cand = [d for d in datas
                                    if alvo - pd.Timedelta(days=tol)
                                    <= d <= alvo]
                            if cand:
                                base = cand[-1]
                                item[nome] = {
                                    "data": fmt_data(base),
                                    "taxa": _round(taxas[base]),
                                    "delta_bp": round(
                                        (taxas[data_hoje]
                                         - taxas[base]) * 100)}
                        di["contratos"].append(item)
        return {"anbima": anbima, "di_janeiro": di}

    def curva(self):
        term = self.m["term"]
        explicacao_base = (
            "A curva mostra a taxa que o mercado cobra para emprestar ao "
            "governo em cada prazo. Prefixada: taxa fixa travada na compra. "
            "IPCA+: inflação do período mais uma taxa real. A inflação "
            "que o mercado espera é a inflação média que empata pré e IPCA+ — "
            "acima dela o IPCA+ tende a ganhar, abaixo o prefixado. Quando "
            "a curva 'fecha' (taxas caem), o preço de quem já tem o título "
            "sobe na marcação; quando 'abre' (taxas sobem), o preço cai. ")
        # "Taxa que só existe porque o juro está alto" só com Selic
        # >= 10% (limiar documentado); abaixo, frase condicional.
        _selic_curva, _, _ = (self._ultimo(
            self._serie("data/curto_prazo/selic_meta_aa.csv"))
            if self.ok(term.SRC_SELIC) else (None, None, None))
        explicacao_base += (
            "A taxa de entrada é a que só existe porque o juro está "
            "alto: se o ciclo virar e a curva fechar, quem travou "
            "ganha na marcação e realiza."
            if _selic_curva is not None and _selic_curva >= 10 else
            "Se o ciclo virar e a curva fechar, quem travou a taxa "
            "de entrada ganha na marcação e realiza.")
        if not self.ok(term.SRC_CURVAS):
            self.ausente("curva", FORA)
            return {"data": None, "vertices": [], "comparacao": {},
                    "explicacao": explicacao_base + " Nesta edição a curva "
                    "está fora da leitura aprovada, então nenhum vértice é "
                    "exibido."}
        curve = term.curve_data(self.raiz)
        if not curve:
            self.ausente("curva", "sem curva na base aprovada")
            return {"data": None, "vertices": [], "comparacao": {},
                    "explicacao": explicacao_base + " Nesta edição não há "
                    "curva na base aprovada."}
        vertices = [v for v in curve["vertices"]
                    if _vertice_na_tolerancia(v)]
        fora_tolerancia = [v["years"] for v in curve["vertices"]
                           if not _vertice_na_tolerancia(v)]
        v5 = next((v for v in vertices if v["years"] == 5), None)
        explicacao = explicacao_base
        if fora_tolerancia:
            prazos = ", ".join(f"{ano}a" for ano in fora_tolerancia)
            explicacao += (
                f" Vértice(s) de {prazos} fora desta edição: a curva de "
                f"{curve['date']:%d/%m/%Y} não tem ponto dentro da "
                "tolerância de prazo (±126 dias úteis) para esse(s) "
                "prazo(s), e ponto distante não é renomeado.")
        if v5:
            explicacao += (
                f" Em 5 anos ({curve['date']:%d/%m/%Y}): prefixada "
                f"{term.fmt_br(v5['rate'], 2, '%')} ao ano"
                + (f", IPCA+ {term.fmt_br(v5['real'], 2, '%')} acima da "
                   "inflação" if v5.get("real") is not None else "")
                + (f" e inflação que o mercado espera de "
                   f"{term.fmt_br(v5['breakeven'], 2, '%')} ao ano"
                   if v5.get("breakeven") is not None else "")
                + ".")
            if v5.get("delta_bp") is not None:
                movimento = ("fechou" if v5["delta_bp"] < 0 else
                             "abriu" if v5["delta_bp"] > 0 else "ficou estável")
                anterior_curva = curve.get("previous_date")
                dias_curva = ((curve["date"] - anterior_curva).days
                              if anterior_curva is not None else None)
                # "1 mês" só com leitura anterior a 23–37 dias:
                # delta contra 08/09 rotulado de mês era o defeito
                # (auditoria 23/12); fora da janela, a data manda.
                janela_curva = (
                    "em ~1 mês" if dias_curva is not None
                    and 23 <= dias_curva <= 37
                    else f"desde {anterior_curva:%d/%m/%Y} (leitura anterior "
                         "na base, com buraco entre as datas)"
                    if anterior_curva is not None
                    else "contra a leitura anterior na base")
                explicacao += (
                    f" No vértice de 5 anos a curva {movimento} "
                    f"{term.fmt_br(abs(v5['delta_bp']), 0, ' bp')} "
                    f"{janela_curva} "
                    f"({term.fmt_br(v5['delta_bp'] / 100, 2, ' p.p.', signed=True)}): "
                    + ("preço de quem já tinha o título subiu na marcação."
                       if v5["delta_bp"] < 0 else
                       "preço de quem já tinha o título caiu na marcação."
                       if v5["delta_bp"] > 0 else "sem efeito de preço."))
        return {
            "data": curve["date"].strftime("%d/%m/%Y"),
            "comparacao": self._curva_comparacao(curve),
            "explicacao": explicacao,
            "vertices": [{
                "anos": v["years"],
                # numérico: o front desenha o gráfico com estes valores
                # (texto formatado aqui já travou a home em produção)
                "prefixada": _round(v["rate"]),
                "ipca_mais": _round(v["real"]),
                "breakeven": _round(v["breakeven"]),
                "delta_pregao_anterior_bp": (
                    term.fmt_br(v["delta_day_bp"], 0, " bp", signed=True)
                    if v["delta_day_bp"] is not None else AUSENTE),
                # delta_bp é contra a leitura anterior na base,
                # seja ela de quando for: só vira "1 mês" com a
                # anterior a 23–37 dias (08/09 não é mês de 22/12).
                # Fora disso, o delta vai com a data dele.
                "delta_1mes_bp": (
                    term.fmt_br(v["delta_bp"], 0, " bp", signed=True)
                    if v["delta_bp"] is not None
                    and curve.get("previous_date") is not None
                    and 23 <= (curve["date"]
                               - curve["previous_date"]).days <= 37
                    else AUSENTE),
                "delta_anterior_bp": (
                    term.fmt_br(v["delta_bp"], 0, " bp", signed=True)
                    if v["delta_bp"] is not None else AUSENTE),
                "anterior_data": (
                    curve["previous_date"].strftime("%d/%m/%Y")
                    if curve.get("previous_date") is not None
                    else None),
            } for v in vertices],
            "serie": {  # curva completa p/ gráfico do front
                "anos": [_round(a, 3) for a in curve["years"]],
                "prefixada": [_round(r) for r in curve["rates"]],
                "ipca_mais": [_round(r) for r in curve["real_rates"]],
                "pregao_anterior_data": (
                    curve["previous_day_date"].strftime("%d/%m/%Y")
                    if curve["previous_day_date"] is not None else None),
                "mes_anterior_data": (
                    curve["previous_date"].strftime("%d/%m/%Y")
                    if curve["previous_date"] is not None else None),
            },
        }

    def focus(self):
        term, abertura = self.m["term"], self.m["abertura"]
        if not self.ok(term.SRC_FOCUS):
            self.ausente("focus", FORA)
            return {"boletim": None, "linhas": [],
                    "leitura": "Sem leitura do Focus nesta edição: base "
                               "fora da leitura aprovada."}
        focus = term.focus_rows(self.raiz)
        if not focus:
            self.ausente("focus", "sem boletim na base aprovada")
            return {"boletim": None, "linhas": [],
                    "leitura": "Sem leitura do Focus nesta edição: nenhum "
                               "boletim na base aprovada."}
        linhas = []
        for row in focus["rows"]:
            for ano, mediana in (
                    (focus["current_year"], row["current"]),
                    (focus["current_year"] + 1, row["next"])):
                seq = (row.get("sequencia") or {}).get(ano) or {}
                disp = (row.get("dispersao") or {}).get(ano) or {}
                linhas.append({
                    "indicador": row["label"], "ano": ano,
                    "mediana": term.fmt_br(mediana, row["decimals"]),
                    # Dispersão entre economistas (desvio-padrão da
                    # mesma coleta da mediana): incerteza, não outra
                    # projeção. Sem coluna no cache -> None e a tela
                    # não mostra nada (ausência não vira zero).
                    "dispersao": ("±" + term.fmt_br(disp["desvio"], 2)
                                  if disp.get("desvio") is not None else None),
                    "respondentes": disp.get("respondentes"),
                    # Uma janela só (9 semanas): consolidado, bloco Focus
                    # e leitura dizem o mesmo número. A revisão de 4
                    # semanas brigava com a sequência e saiu.
                    "revisao_9sem": term.fmt_br(
                        seq.get("acumulado"), 2, signed=True),
                    "spark": (row.get("serie") or {}).get(ano, []),
                    "sequencia": seq or None,
                })
        # Leitura simples: revisão acumulada das últimas 9 semanas,
        # a mesma janela do gráfico e do consolidado.
        revisoes = []
        for row in focus["rows"]:
            nome = (row["label"].split(" (")[0]
                    .replace(" fim de ano", "").replace(" Total", ""))
            for ano, mediana in (
                    (focus["current_year"], row["current"]),
                    (focus["current_year"] + 1, row["next"])):
                seq = (row.get("sequencia") or {}).get(ano) or {}
                revisao = seq.get("acumulado")
                if revisao is not None and abs(revisao) >= 0.05:
                    revisoes.append((abs(revisao), nome, ano, mediana, revisao,
                                     row["decimals"]))
        revisoes.sort(reverse=True)
        if revisoes:
            partes = []
            for _, nome, ano, mediana, revisao, decimais in revisoes[:3]:
                direcao = "para cima" if revisao > 0 else "para baixo"
                unidade = "R$ " if "Câmbio" in nome else ""
                partes.append(
                    f"{nome} de {ano} {direcao} "
                    f"({term.fmt_br(revisao, 2, signed=True)}, para "
                    f"{unidade}{term.fmt_br(mediana, decimais)})")
            leitura = ("Nas últimas 9 semanas, os economistas do Focus "
                       "revisaram " + "; ".join(partes) + ".")
        else:
            leitura = ("Nas últimas 9 semanas, sem revisão relevante nas "
                       "medianas do Focus (variações abaixo de 0,05).")
        selic_proximo = next(
            (r for r in focus["rows"] if "Selic" in r["label"]), None)
        if selic_proximo and selic_proximo["next"] is not None:
            leitura += (
                f" A Selic esperada para o fim de {focus['current_year'] + 1} "
                f"é {term.fmt_br(selic_proximo['next'], 2, '%')}: é "
                "expectativa de mercado, não decisão do Banco Central.")
        leitura += (f" Coleta até {focus['date']:%d/%m/%Y}; mediana de quem "
                    "respondeu nos últimos 30 dias, a base do boletim semanal.")
        return {"boletim": focus["date"].strftime("%d/%m/%Y"),
                "linhas": linhas,
                "leitura": leitura,
                "aberturas": abertura.focus_openings(self.raiz)}

    def conversa(self, data, agenda_rotulo, overnight_leitura,
                 noticias=None, mudou=None):
        """Conversa pronta: notícia real do dia + semana, por perfil.

        A notícia escolhida é a primeira com canal mapeado para posição
        (Brasil primeiro, como na lista); sem nenhuma, o gerador declara
        a ausência e usa o dado da semana. Nada de relação inventada.
        """
        term, abertura = self.m["term"], self.m["abertura"]
        facts = {"date_label": self.agora.strftime("%d/%m/%Y"),
                 "agenda": agenda_rotulo, "overnight": overnight_leitura}
        facts["selic"] = (data.get("selic") or {}).get("valor")
        facts["ipca12"] = (data.get("ipca") or {}).get("acum_12m")
        semana = []
        for row in (mudou if mudou is not None else self.mudou()):
            if row["rotulo"] == "Ibovespa" and row["valor"] != AUSENTE:
                facts["ibov_nivel"] = _num(
                    row["valor"].replace(".", "").replace(",", "."))
                semana.append(f"Ibovespa {row['semana']}")
            if row["rotulo"].startswith("Dólar") and row["valor"] != AUSENTE:
                semana.append(f"dólar PTAX {row['semana']}")
            if row["rotulo"].startswith("Prefixada 5a") \
                    and row["valor"] != AUSENTE:
                semana.append(f"taxa prefixada de 5 anos {row['semana']}")
        # Números estruturados do fechamento (nível/variação com data).
        for row in abertura.brazil_close_rows(self.raiz, self.approved, self.auditadas()):
            if row["label"] == "Ibovespa" and row["value"] != AUSENTE:
                facts["ibov"] = (f"Ibovespa {row['value']} "
                                 f"({row['change']}, {row['ref']})")
                facts["ibov_nivel"] = row.get("raw_value")
                facts["ibov_var_pct"] = row.get("raw_delta_pct")
                facts["ibov_ref"] = row["ref"][:5]
            if row["label"].startswith("Dólar") and row["value"] != AUSENTE:
                facts["ptax"] = f"dólar PTAX {row['value']} ({row['change']})"
                facts["ptax_nivel"] = row.get("raw_value")
                facts["ptax_var_pct"] = row.get("raw_delta_pct")
                facts["ptax_ref"] = row["ref"][:5]
        if self.ok(term.SRC_DIFERENCIAL):
            spread = term.spread_series(self.raiz)
            if not spread.empty:
                last = spread.iloc[-1]
                facts["diferencial_bp"] = float(last["spread_pb"])
                facts["diferencial_ref"] = self.pd.Timestamp(
                    last["data"]).strftime("%d/%m")
        if self.ok(term.SRC_FOCUS):
            focus = term.focus_rows(self.raiz)
            if focus:
                bits = [f"{r['label'].split(' (')[0].lower()} "
                        f"{focus['current_year']} "
                        f"{term.fmt_br(r['current'], r['decimals'])}"
                        for r in focus["rows"]]
                facts["focus"] = (" · ".join(bits)
                                  + f" (coleta até {focus['date']:%d/%m/%Y})")
        facts["semana"] = semana
        escolhida = next(
            (n for n in (noticias or []) if n.get("impacto_posicoes")), None)
        if escolhida:
            facts["noticia"] = escolhida
        else:
            facts["sem_noticia_relevante"] = True
        textos = abertura.conversation_texts(facts)
        return {
            "conservador": textos["WhatsApp — conservador"],
            "moderado": textos["WhatsApp — moderado"],
            "arrojado": textos["WhatsApp — arrojado/exterior"],
            "reuniao": textos["Reunião (1 parágrafo + fontes)"],
            "pergunta": textos["Pergunta para abrir a conversa"],
        }

    # ------------------------------------------------------------ Brasil
    def _linha(self, rotulo, valor, delta, referencia, fonte):
        return {"rotulo": rotulo, "valor": valor, "delta": delta,
                "referencia": referencia, "fonte": fonte}

    def _contribuicao_ipca(self, ref_ipca_mes):
        """O que puxou o IPCA do mês: contribuição por grupo em p.p.

        Integra a seção de preços em vez de virar card novo — IPCA do
        mês e 12 meses já estão na tabela acima; aqui entra só a
        composição, que é o que faltava pra julgar persistência
        (alimento/energia oscilam; serviço/administrado demora).
        Só publica se o mês dos grupos é o mesmo do IPCA do mês da
        tabela: composição de mês velho ao lado do número novo
        confundiria a leitura. Fora disso, ausência declarada.
        """
        term = self.m["term"]
        if ref_ipca_mes is None or not self.ok_base_nova("IPCA por grupo"):
            self.ausente("ipca_grupos", FORA)
            return None
        frame = term.read_csv(self.raiz, "data/precos/ipca_grupos_ibge.csv")
        if frame.empty or not {"data", "codigo", "grupo", "variacao_pct",
                               "peso_pct", "contribuicao_pp"} <= set(frame.columns):
            self.ausente("ipca_grupos", FORA)
            return None
        frame = frame.copy()
        frame["data"] = self.pd.to_datetime(frame["data"], errors="coerce")
        for col in ("variacao_pct", "peso_pct", "contribuicao_pp"):
            frame[col] = self.pd.to_numeric(frame[col], errors="coerce")
        frame = frame.dropna(subset=["data"])
        if frame.empty or frame["data"].max() != self.pd.Timestamp(ref_ipca_mes):
            self.ausente(
                "ipca_grupos",
                "composição por grupo ainda não é do mês do IPCA da tabela")
            return None
        bloco = frame[frame["data"] == frame["data"].max()]
        geral = bloco[bloco["grupo"] == "Índice geral"]
        grupos = bloco[bloco["grupo"] != "Índice geral"].dropna(
            subset=["variacao_pct", "peso_pct", "contribuicao_pp"])
        if len(grupos) != 9 or len(geral) != 1:
            self.ausente("ipca_grupos", "mês sem os 9 grupos completos")
            return None
        total = float(geral.iloc[0]["variacao_pct"])
        soma = float(grupos["contribuicao_pp"].sum())
        if abs(soma - total) > 0.02:  # mesma tolerância do coletor
            self.ausente("ipca_grupos",
                         "contribuições não fecham com o IPCA do mês")
            return None
        grupos = grupos.sort_values("contribuicao_pp", ascending=False)
        itens = [{
            "nome": str(r["grupo"]),
            "variacao_pct": _round(float(r["variacao_pct"]), 2),
            "peso_pct": _round(float(r["peso_pct"]), 1),
            "contribuicao_pp": _round(float(r["contribuicao_pp"]), 3),
        } for _, r in grupos.iterrows()]
        maior, menor = itens[0], itens[-1]
        pp = lambda v: term.fmt_br(v, 2, " p.p.", signed=True)
        if maior["contribuicao_pp"] > total > 0:
            leitura = (
                f"{maior['nome']} contribuiu {pp(maior['contribuicao_pp'])}, "
                f"mais que o IPCA inteiro do mês "
                f"({term.fmt_br(total, 2, '%', signed=True)}): sem esse "
                f"grupo, o resto somou {pp(total - maior['contribuicao_pp'])}")
        elif menor["contribuicao_pp"] < total < 0:
            leitura = (
                f"{menor['nome']} contribuiu {pp(menor['contribuicao_pp'])}, "
                f"queda maior que a do IPCA do mês "
                f"({term.fmt_br(total, 2, '%', signed=True)}): sem esse "
                f"grupo, o resto somou {pp(total - menor['contribuicao_pp'])}")
        else:
            leitura = (
                f"{maior['nome']} foi a maior contribuição "
                f"({pp(maior['contribuicao_pp'])} de "
                f"{term.fmt_br(total, 2, '%', signed=True)} no mês)")
            leitura += (
                f"; {menor['nome'].lower()} segurou "
                f"{pp(menor['contribuicao_pp'])}"
                if menor["contribuicao_pp"] <= -0.02 else ".")
        return {
            "referencia": frame["data"].max().strftime("%m/%Y"),
            "total_pct": _round(total, 2),
            "soma_pp": _round(soma, 3),
            "leitura": leitura,
            "grupos": itens,
            "fonte": "IBGE · SIDRA tabela 7060 (variação × peso do grupo)",
        }

    def brasil(self, data):
        term, abertura = self.m["term"], self.m["abertura"]
        secoes = []

        linhas = []
        ref_ipca_mes = None
        if self.ok(term.SRC_IPCA):
            valor, delta, ref = self._ultimo(term.ipca_12m_series(self.raiz))
            linhas.append(self._linha(
                "IPCA 12 meses", term.fmt_br(valor, 2, "%"),
                term.fmt_br(delta, 2, " p.p.", signed=True) + " vs mês anterior",
                ref.strftime("%m/%Y"), "IBGE"))
            valor, delta, ref = self._ultimo(
                self._serie("data/precos/ipca_mensal_ibge.csv"))
            ref_ipca_mes = ref
            linhas.append(self._linha(
                "IPCA do mês", term.fmt_br(valor, 2, "%"),
                term.fmt_br(delta, 2, " p.p.", signed=True) + " vs mês anterior",
                ref.strftime("%m/%Y"), "IBGE"))
        else:
            linhas.append(self._linha("IPCA", AUSENTE, FORA, AUSENTE, "IBGE"))
        nucleos = (abertura.nucleos_rows(self.raiz)
                   if self.ok(term.SRC_NUCLEOS) else None)
        if nucleos:
            for r in nucleos["rows"]:
                linhas.append(self._linha(
                    f"Núcleo {r['label']}", r["annual"],
                    f"mês {r['month']} · 3m anualizado {r['mm3_annualized']}",
                    nucleos["ref"].strftime("%m/%Y"), "Banco Central"))
            if nucleos.get("difusao"):
                linhas.append(self._linha(
                    "Difusão", nucleos["difusao"], "",
                    nucleos["ref"].strftime("%m/%Y"),
                    "Banco Central"))
        else:
            self.ausente("nucleos", FORA)
            linhas.append(self._linha(
                "Núcleos e difusão (EX0/EX3/MS/DP/P55)", AUSENTE, FORA,
                AUSENTE, "Banco Central"))
        secoes.append({"titulo": "Preços e inflação subjacente",
                       "linhas": linhas,
                       "contribuicao_ipca":
                           self._contribuicao_ipca(ref_ipca_mes)})

        linhas = []
        ibc = data.get("ibc") or {}
        linhas.append(self._linha(
            "IBC-Br mensal",
            term.fmt_br(ibc.get("mm_pct"), 2, "%", signed=True),
            "variação mensal", ibc.get("referencia") or AUSENTE, "BCB"))
        pib = data.get("pib") or {}
        linhas.append(self._linha(
            "PIB t/t", term.fmt_br(pib.get("pib_qoq"), 1, "%"),
            f"a/a {term.fmt_br(pib.get('pib_yoy'), 1, '%')} · "
            f"4 trimestres {term.fmt_br(pib.get('pib_4t'), 1, '%')}",
            pib.get("referencia") or AUSENTE, "IBGE"))
        for chave, nome in (("pim", "Indústria PIM m/m"),
                            ("pms", "Serviços PMS m/m"),
                            ("pmc", "Varejo PMC m/m")):
            item = (data.get("atividade") or {}).get(chave) or {}
            linhas.append(self._linha(
                nome, term.fmt_br(item.get("mm_pct"), 1, "%", signed=True),
                "variação mensal", item.get("referencia") or AUSENTE, "IBGE"))
        pnad = data.get("pnad") or {}
        linhas.append(self._linha(
            "Desemprego PNAD", term.fmt_br(pnad.get("nivel"), 1, "%"), "",
            pnad.get("referencia") or AUSENTE, "IBGE/PNAD Contínua"))
        if self.ok("Emprego formal"):
            valor, delta, ref = self._ultimo(self._serie(
                "data/mercado_trabalho/caged_saldo_brasil.csv"))
            linhas.append(self._linha(
                "Saldo Caged (mês)", term.fmt_br(valor, 0, " vagas"),
                term.fmt_br(delta, 0, " vagas", signed=True) + " vs mês anterior",
                ref.strftime("%m/%Y"), "Ministério do Trabalho/Caged"))
        else:
            linhas.append(self._linha("Saldo Caged (mês)", AUSENTE, FORA,
                                      AUSENTE, "Ministério do Trabalho/Caged"))
        if self.ok("Confiança FGV"):
            fgv = term.read_csv(
                self.raiz, "data/sondagens_fgv/sondagens_fgv_consolidado.csv")
            # O consolidado é ordenado por (sigla, mes_ref): tail(6)
            # pegaria os últimos 6 meses de UM índice. O certo é a
            # leitura mais recente de cada índice (ICE/ICC/ICI/ICS/
            # ICOM/ICST), nesta ordem de apresentação.
            ordem = {"ICE": 0, "ICC": 1, "ICI": 2, "ICS": 3,
                     "ICOM": 4, "ICST": 5}
            if fgv is not None and not fgv.empty and "sigla" in fgv.columns:
                fgv = (fgv.sort_values("mes_ref")
                          .groupby("sigla", as_index=False).tail(1))
                fgv = fgv.assign(
                    _ordem=fgv["sigla"].map(ordem).fillna(99)
                ).sort_values(["_ordem", "sigla"])
            else:
                fgv = self.pd.DataFrame()
            if fgv.empty:
                linhas.append(self._linha(
                    "Confiança FGV (6 índices)", AUSENTE,
                    "sem leitura na base aprovada", AUSENTE, "FGV IBRE"))
            for _, row in fgv.iterrows():
                # nome no CSV pode vir com mojibake no início
                # ("��� Confiança Empresarial"): limpa até a 1ª letra.
                nome_fgv = _re.sub(r"^[^A-Za-zÀ-ÿ]+", "",
                                   str(row.get("nome") or
                                       row.get("sigla") or ""))
                linhas.append(self._linha(
                    f"Confiança FGV — {nome_fgv}",
                    term.fmt_br(_num(row.get("pontos")), 1, " pts"),
                    term.fmt_br(_num(row.get("delta_pts")), 1, " pts",
                                signed=True) + " vs mês anterior",
                    (lambda m: f"{m[5:7]}/{m[:4]}" if len(m)==7 and m[4]=="-" else m)(str(row.get("mes_ref") or AUSENTE)), "FGV IBRE"))
        else:
            linhas.append(self._linha("Confiança FGV", AUSENTE, FORA,
                                      AUSENTE, "FGV IBRE"))
        secoes.append({"titulo": "Atividade e trabalho", "linhas": linhas})

        # Fiscal e Crédito são seções separadas: a seção única
        # "Fiscal e crédito" duplicava a mesma tabela atrás de duas
        # perguntas diferentes em Respostas pro cliente (23/12).
        linhas_fiscal, linhas_credito = [], []
        divida = data.get("divida") or {}
        linhas_fiscal.append(self._linha(
            "Dívida bruta", term.fmt_br(divida.get("nivel"), 1, "% do PIB"),
            term.fmt_br(divida.get("d12_pp"), 1, " p.p.", signed=True)
            + " em 12m", divida.get("referencia") or AUSENTE, "BCB"))
        credito = data.get("credito") or {}
        for chave, nome, sufixo in (
                ("juros_total", "Juros ao tomador (total)", "% a.a."),
                ("juros_pf", "Juros às famílias", "% a.a."),
                ("inadimplencia_total", "Inadimplência total", "%"),
                ("credito_pib", "Crédito / PIB", "% do PIB")):
            item = credito.get(chave) or {}
            linhas_credito.append(self._linha(
                nome, term.fmt_br(item.get("valor"), 1, sufixo),
                (term.fmt_br(item.get("var_mensal_pp"), 2, " p.p.",
                             signed=True) + " vs mês anterior"
                 if item.get("var_mensal_pp") is not None else FORA),
                item.get("referencia") or AUSENTE, "Banco Central"))
        # Primário 12m existe na base: entra na seção fiscal.
        try:
            prim = self._primario12()
            if prim is not None and not prim.empty:
                if True:
                    valor_p = float(prim.iloc[-1]["acum12"])
                    delta_p = (valor_p - float(prim.iloc[-2]["acum12"])
                               if len(prim) >= 2 else None)
                    linhas_fiscal.append(self._linha(
                        "Primário 12m gov. central",
                        _moeda("R$ ", valor_p, 1, " bi"),
                        (term.fmt_br(delta_p, 1, " bi", signed=True)
                         + " vs mês anterior" if delta_p is not None else ""),
                        self.pd.Timestamp(prim.iloc[-1]["data"]).strftime("%m/%Y"),
                        "Tesouro Nacional"))
        except Exception:
            pass
        secoes.append({"titulo": "Fiscal", "linhas": linhas_fiscal})
        secoes.append({"titulo": "Crédito", "linhas": linhas_credito})

        linhas = []
        externo = (abertura.externo_rows(self.raiz)
                   if self.ok(term.SRC_EXTERNO) else [])
        if externo:
            for r in externo:
                linhas.append(self._linha(r["label"], r["value"], "",
                                          r["ref"], "Banco Central"))
        else:
            self.ausente("setor_externo", FORA)
            linhas.append(self._linha(
                "Transações correntes / IDP / reservas", AUSENTE, FORA,
                AUSENTE, "Banco Central"))
        spread = (term.spread_series(self.raiz)
                  if self.ok(term.SRC_DIFERENCIAL) else self.pd.DataFrame())
        if not spread.empty:
            last = spread.iloc[-1]
            linhas.append(self._linha(
                "Diferencial BR–EUA 10a (diferença de juro longo; não é EMBI+/CDS)",
                term.fmt_br(last["spread_pb"], 0, " bp"), "",
                self.pd.Timestamp(last["data"]).strftime("%d/%m/%Y"),
                "ANBIMA × UST 10a"))
        else:
            linhas.append(self._linha(
                "Diferencial BR–EUA 10a (diferença de juro longo; não é EMBI+/CDS)", AUSENTE, FORA,
                AUSENTE, "ANBIMA × UST 10a"))
        # Balança do mês existe na base: entra no setor externo.
        try:
            bal = term.read_csv(
                self.raiz, "data/setor_externo/balanca_comercial_mensal_usd.csv")
            if not bal.empty and "saldo_usd_milhoes" in bal.columns:
                bal = bal.copy()
                bal["data"] = self.pd.to_datetime(bal["data"], errors="coerce")
                bal["valor"] = self.pd.to_numeric(
                    bal["saldo_usd_milhoes"], errors="coerce") / 1000
                bal = bal.dropna(subset=["data", "valor"]).sort_values("data")
                if not bal.empty:
                    valor_b = float(bal.iloc[-1]["valor"])
                    delta_b = (valor_b - float(bal.iloc[-2]["valor"])
                               if len(bal) >= 2 else None)
                    linhas.append(self._linha(
                        "Balança comercial mês",
                        _moeda("US$ ", valor_b, 1, " bi"),
                        (term.fmt_br(delta_b, 1, " bi", signed=True)
                         + " vs mês anterior" if delta_b is not None else ""),
                        self.pd.Timestamp(bal.iloc[-1]["data"]).strftime("%m/%Y"),
                        "MDIC"))
        except Exception:
            pass
        secoes.append({"titulo": "Setor externo", "linhas": linhas})

        def ref_fonte_juros(label):
            # Ref/fonte reais por linha, nunca "cálculo próprio" solto.
            if "esperado" in label:
                return "", "Selic × Focus (BCB)"
            if "realizado" in label:
                return "12 meses", "CDI × IPCA (BCB/IBGE)"
            if "IPCA+ 5a de mercado" in label:
                curva = term.curve_data(self.raiz) if self.ok(term.SRC_CURVAS) else None
                return (curva["date"].strftime("%d/%m/%Y") if curva else "",
                        "curva ANBIMA")
            if label.startswith("Tesouro"):
                return "", "Tesouro Direto"
            return "", "cálculo próprio"
        linhas = [{
            "rotulo": linha["label"], "valor": linha["value"],
            "delta": linha["ruler"],
            "referencia": ref_fonte_juros(linha["label"])[0],
            "fonte": ref_fonte_juros(linha["label"])[1],
        } for linha in abertura.real_rate_ruler(self.raiz, self.approved, data)]
        if self.ok(term.SRC_FOCUS):
            for texto in abertura.focus_openings(self.raiz):
                rotulo = ("Focus — horizonte longo (2 a 4 anos)"
                          if "horizonte longo" in texto
                          else "Focus — inflação por pedaço")
                boletim = (term.focus_rows(self.raiz) or {}).get("date") \
                    if self.ok(term.SRC_FOCUS) else None
                linhas.append(self._linha(
                    rotulo, texto, "",
                    f"coleta até {boletim:%d/%m}" if boletim else "",
                    "BCB/Focus"))
        secoes.append({"titulo": "Juros reais e expectativas",
                       "linhas": linhas})
        return {"secoes": secoes}

    # ---------------------------------------------------------- Alocação
    def _preco_classe(self, classe, precos, tesouro=()):
        """Quanto a classe paga hoje, com referência. Sem taxa única
        honesta (crédito/FII variam por emissor/fundo), diz como paga —
        célula em branco ou "sem preço" não serve ao card."""
        texto = _sem_acento(classe)
        if "ipca" in texto:
            reais = [t for t in tesouro
                     if t.get("tipo") == "real s/ IPCA" and t.get("taxa")]
            if reais:
                # Título do meio do resumo (~5 anos), preferindo sem
                # cupom (comparável bullet); cupom/sem cupom sempre
                # rotulado — 2032 com juros semestrais e 2032 sem
                # cupom têm taxas diferentes e não são o mesmo papel.
                sem_cupom = [t for t in reais
                             if "semestrais" not in str(
                                 t.get("titulo") or "").casefold()]
                base = sem_cupom or reais
                t = base[len(base) // 2]
                ano = str(t.get("vencimento") or "")[-4:]
                cupom = ("com juros semestrais" if "semestrais" in str(
                    t.get("titulo") or "").casefold() else "sem cupom")
                return f"IPCA + {t['taxa']} (Tesouro {ano}, {cupom})"
            return "IPCA + taxa real do título"
        if "credito" in texto:
            return "CDI/IPCA + prêmio do emissor"
        if "imobili" in texto:
            return "Renda mensal isenta, varia por fundo"
        if "pos" in texto:
            chaves = ["cdi a.a.", "selic"]
        elif "prefix" in texto:
            # Horizonte único 5a é do simulador/front; aqui sem curva
            # 5a no ticker, não vender 10a como se fosse o mesmo prazo.
            return "Pré 5 anos na curva da edição (ver simulador)"
        elif "bolsa" in texto:
            chaves = ["ibovespa"]
        elif "dolar" in texto or "exterior" in texto:
            chaves = ["ptax", "ust 10a", "vix"]
        else:
            return "—"
        for chave in chaves:
            for rotulo, item in precos.items():
                if chave in rotulo:
                    return f"{item['label']} {item['value']}"
        return "—"

    def alocacao(self, data, allocation):
        term, paineis = self.m["term"], self.m["paineis"]
        precos = {str(i["label"]).lower(): i
                  for i in term.ticker_items(self.raiz, self.approved)}
        tesouro, tesouro_todos, tesouro_ref = self._tesouro()
        matriz = [{
            "classe": item["asset_class"],
            "leitura": item["stance"],
            "preco": self._preco_classe(item["asset_class"], precos, tesouro),
            "evidencia": _limpa_argumento(_sem_jargao(
                item.get("evidence") or item.get("rationale") or AUSENTE),
                AUSENTE),
            "gatilho": _limpa_argumento(
                _sem_jargao(item.get("watch") or AUSENTE), ""),
        } for item in allocation]

        def retorno_12m(frame):
            if frame is None or frame.empty or len(frame) < 2:
                return None, None
            last = frame.iloc[-1]
            alvo = self.pd.Timestamp(last["data"]) - self.pd.DateOffset(months=12)
            antigos = frame[frame["data"] <= alvo]
            # Mesma tolerância do chip de 12m (base a até 30 dias do
            # alvo): sem ela, buraco na série virava "retorno de
            # 12 meses" contra base de 14+ meses, divergindo do chip.
            if (antigos.empty
                    or (alvo - self.pd.Timestamp(
                        antigos.iloc[-1]["data"])).days > 30
                    or float(antigos.iloc[-1]["valor"]) == 0):
                return None, None
            return ((float(last["valor"]) / float(antigos.iloc[-1]["valor"]) - 1)
                    * 100, self.pd.Timestamp(last["data"]))

        retornos = []
        acumulado = (paineis.cdi_accumulated_12m(
            self._serie("data/curto_prazo/cdi_diario.csv"))
            if self.ok(term.SRC_CDI) else None)
        if acumulado:
            retornos.append(("CDI (pós-fixado)", acumulado["valor"],
                             "BCB/B3 · CDI diário acumulado"))
        for fonte, caminho, nome, fonte_texto in (
                (term.SRC_IBOV, "data/curto_prazo/ibovespa_ipea.csv",
                 "Ibovespa (preço, sem dividendos)", "B3 via Yahoo (^BVSP)"),
                (term.SRC_PTAX, "data/curto_prazo/ptax_venda.csv",
                 "Dólar PTAX (variação da moeda)", "BCB")):
            valor, ref = (retorno_12m(self._serie(caminho))
                          if self.ok(fonte) else (None, None))
            if valor is not None:
                retornos.append((nome, valor,
                                 f"{fonte_texto} · até {ref:%d/%m/%Y}"))
        ipca12 = (term.ipca_12m_series(self.raiz)
                  if self.ok(term.SRC_IPCA) else self.pd.DataFrame())
        ipca_valor = float(ipca12.iloc[-1]["valor"]) if not ipca12.empty else None
        if ipca_valor is not None:
            retornos.append(("IPCA 12m (inflação, p/ comparar)",
                             ipca_valor, "IBGE"))
        if acumulado and ipca_valor is not None:
            retornos.append(("CDI acima da inflação em 12m (CDI menos IPCA)",
                             paineis.real_rate_fisher(
                                 acumulado["valor"], ipca_valor),
                             "cálculo próprio"))
        retornos.sort(key=lambda item: item[1], reverse=True)

        simulador, simulador_detalhe = self._simulador(data, acumulado,
                                                       ipca_valor)
        equivalencia = []
        for rotulo, dias in (("até 180 dias", 180), ("181–360 dias", 360),
                             ("361–720 dias", 720), ("acima de 720 dias", 721)):
            ir = term.fmt_br(paineis.ir_aliquota(dias), 1, "%")
            for produto, valor in (
                    ("CDB p/ empatar LCI/LCA 100% do CDI",
                     paineis.cdb_pct_cdi_to_match_lci(100, dias)),
                    ("LCI/LCA equivalente a CDB 100% do CDI",
                     paineis.lci_pct_cdi_equivalent(100, dias)),
                    ("CDB p/ empatar LCI/LCA 90% do CDI",
                     paineis.cdb_pct_cdi_to_match_lci(90, dias))):
                equivalencia.append({
                    "produto": f"{produto} ({rotulo})",
                    "percentual_cdi": term.fmt_br(valor, 1, "% do CDI"),
                    "liquido": f"IR {ir} sobre o rendimento (regra geral)",
                })
        return {
            "matriz": matriz,
            "retornos": [{
                "ativo": nome,
                "retorno_12m": term.fmt_br(valor, 2, "%", signed=True),
                "fonte": fonte,
            } for nome, valor, fonte in retornos],
            "tesouro": tesouro,
            "tesouro_todos": tesouro_todos,
            "tesouro_referencia": tesouro_ref,
            "simulador": simulador,
            "simulador_detalhe": simulador_detalhe,
            "cdi_equivalencia": equivalencia,
            "traducao_perfil": [{
                "perfil": p["profile"], "leitura": p["reading"]}
                for p in self.m["abertura"].profile_translation(allocation)],
        }

    def _tesouro(self):
        """Resumo por família (vencimentos-chave) + tabela completa.

        Mesma seleção/cálculos da aba Alocação atual (spread vs curva,
        carry em cenário Focus, breakeven, duration zero-cupom).
        """
        term, paineis = self.m["term"], self.m["paineis"]
        if not self.ok(term.SRC_TESOURO):
            self.ausente("tesouro", FORA)
            return [], [], None
        frame = paineis.tesouro_last_day(
            self.raiz / "data/curvas_tesouro/tesouro_direto/tesouro_direto_bruto.csv")
        if frame.empty:
            self.ausente("tesouro", "arquivo ausente/vazio na base aprovada")
            return [], [], None
        base_date = frame["Data Base"].max()
        ano_alvo = int((base_date + self.pd.DateOffset(months=12)).year)
        selic_focus = self._focus_value("Selic", ano_alvo)
        ipca_focus = self._focus_value("IPCA", ano_alvo)
        curve = term.curve_data(self.raiz) if self.ok(term.SRC_CURVAS) else None
        pref = (list(zip(curve["years"], curve["rates"])) if curve else [])
        real = ([(a, r) for a, r in zip(curve["years"], curve["real_rates"])
                 if r is not None] if curve else [])
        frame = frame.copy()
        frame["prazo_anos"] = (frame["Data Vencimento"] - base_date).dt.days / 365.25
        frame = frame[frame["prazo_anos"] > 0]
        ordem = {"pos": 0, "pre": 1, "ipca": 2, "igpm": 3}
        frame["_kind"] = frame["Tipo Titulo"].map(
            lambda t: ordem.get(paineis.tesouro_kind(str(t)), 4))
        frame["_especial"] = frame["Tipo Titulo"].astype(str).str.contains(
            "Educa|RendA", case=False).astype(int)
        frame = frame.sort_values(["_kind", "_especial", "prazo_anos"])
        linhas = []
        for _, item in frame.iterrows():
            tipo = str(item["Tipo Titulo"])
            kind = paineis.tesouro_kind(tipo)
            taxa = _num(item["Taxa Compra Manha"])
            prazo = float(item["prazo_anos"])
            amortizante = any(t in tipo.casefold() for t in ("educa", "renda+"))
            zero_cupom = not amortizante and "semestrais" not in tipo.casefold()
            spread = None
            if zero_cupom and taxa is not None:
                vertices = pref if kind == "pre" else real if kind == "ipca" else []
                referencia = (paineis.interpolate_rate(vertices, prazo)
                              if vertices else None)
                if referencia is not None:
                    spread = (taxa - referencia) * 100
            carry = (None if amortizante else paineis.tesouro_carry_12m(
                kind, taxa, prazo_anos=prazo, selic_focus_pct=selic_focus,
                ipca_focus_pct=ipca_focus))
            if kind == "ipca":
                breakeven = paineis.fisher_breakeven(selic_focus, taxa)
            elif kind == "pre" and real:
                breakeven = paineis.fisher_breakeven(
                    taxa, paineis.interpolate_rate(real, prazo))
            else:
                breakeven = None
            duration = paineis.tesouro_duration_years(tipo, prazo, taxa)
            linhas.append((kind, bool(amortizante), prazo, {
                "titulo": tipo,
                "cupom": ("renda mensal" if amortizante else
                          "com juros semestrais"
                          if "semestrais" in tipo.casefold()
                          else "sem cupom"),
                "tipo": {"pos": "Selic + ágio", "pre": "prefixada",
                         "ipca": "real s/ IPCA",
                         "igpm": "real s/ IGP-M"}.get(kind, "taxa"),
                "vencimento": self.pd.Timestamp(
                    item["Data Vencimento"]).strftime("%d/%m/%Y"),
                "taxa": term.fmt_br(taxa, 2, "%"),
                "spread_curva": term.fmt_br(spread, 0, " bp", signed=True),
                "carry_12m_cenario": term.fmt_br(carry, 2, "%"),
                "breakeven_ipca": term.fmt_br(breakeven, 2, "%"),
                "duration_anos": term.fmt_br(duration, 1),
            }))
        resumo_idx = set()
        for kind, alvos in (("pos", (2, 5)), ("pre", (2, 5, 10)),
                            ("ipca", (2, 5, 10)), ("igpm", (5,))):
            candidatos = [(i, prazo) for i, (k, esp, prazo, _) in
                          enumerate(linhas) if k == kind and not esp]
            for alvo in alvos:
                if candidatos:
                    resumo_idx.add(min(candidatos,
                                       key=lambda c: abs(c[1] - alvo))[0])
        resumo = [linhas[i][3] for i in sorted(resumo_idx)] or \
            [linha[3] for linha in linhas]
        return resumo, [linha[3] for linha in linhas], \
            base_date.strftime("%d/%m/%Y")

    def _simulador(self, data, acumulado, ipca_valor):
        """Números crus (% a.a.) p/ o front calcular; null = ausência.

        ``cdi_aa`` = CDI diário atual anualizado; ``ipca_mais_5a`` = taxa
        real da curva (front compõe com ``ipca_focus_proximo_ano``);
        ``ipca_12m`` = inflação passada, só p/ comparar.
        """
        term = self.m["term"]
        selic = _num((data.get("selic") or {}).get("valor"))
        cdi_aa = None
        if self.ok(term.SRC_CDI):
            diario, _, _ = self._ultimo(
                self._serie("data/curto_prazo/cdi_diario.csv"))
            if diario is not None:
                cdi_aa = ((1 + diario / 100) ** 252 - 1) * 100
        curve = term.curve_data(self.raiz) if self.ok(term.SRC_CURVAS) else None
        v5 = next((v for v in (curve or {}).get("vertices", [])
                   if v["years"] == 5 and _vertice_na_tolerancia(v)), None)
        ipca_focus = self._focus_value("IPCA", self.agora.year + 1)
        simulador = {
            "selic": _round(selic),
            "cdi_aa": _round(cdi_aa),
            "prefixado_5a": _round(v5["rate"]) if v5 else None,
            "ipca_mais_5a": _round(v5.get("real")) if v5 else None,
            "ipca_12m": _round(ipca_valor),
            "ipca_focus_proximo_ano": _round(ipca_focus),
            "cdi_12m_passado": _round(acumulado["valor"]) if acumulado else None,
        }
        detalhe = {
            "selic": "Meta Selic vigente mantida por 12m (hipótese); "
                     "pós-fixado a 100% do CDI ≈ Selic.",
            "cdi_aa": "CDI diário atual anualizado (252 dias úteis).",
            "prefixado_5a": "Curva ANBIMA 5a; taxa travada na compra, "
                            "cenário de 12 meses sem marcação a mercado."
                            if v5 else FORA,
            "ipca_mais_5a": "Taxa real ANBIMA 5a; compor com o IPCA Focus "
                            "do próximo ano (expectativa)."
                            if v5 and v5.get("real") is not None else FORA,
            "ipca_12m": "Inflação acumulada passada (IBGE), p/ comparar.",
            "bruto": "Bruto, antes de IR regressivo, custódia e taxas; "
                     "cenário, não promessa.",
        }
        return simulador, detalhe

    def _bases_selos(self, data):
        """Cenário base p/ selos de projeção: nível atual comparável."""
        bases = {}
        term = self.m["term"]
        selic = data.get("selic") or {}
        if self.ok(term.SRC_SELIC) and selic.get("valor") is not None:
            bases["selic"] = (
                "Selic hoje "
                + f"{selic['valor']:.2f}".replace(".", ",")
                + f"% a.a. ({selic.get('referencia', '')})")
        divida = data.get("divida") or {}
        # Dívida bruta não tem base própria na auditoria: só entra como
        # cenário base dentro da cadência mensal (até 3 meses).
        _div_ok = False
        try:
            _ref_div = self.pd.to_datetime(divida.get("referencia"),
                                           format="%m/%Y", errors="coerce")
            _div_ok = bool(self.pd.notna(_ref_div) and
                           (self.agora.year - _ref_div.year) * 12
                           + self.agora.month - _ref_div.month <= 3)
        except Exception:
            _div_ok = False
        if _div_ok and divida.get("nivel") is not None:
            bases["divida"] = (
                f"dívida bruta do governo geral hoje "
                f"{divida['nivel']:.1f}% do PIB "
                f"({divida.get('referencia', '')})").replace(".", ",")
        try:
            valor, _, ref = (self._ultimo(self._serie(
                "data/fiscal/divida_publica_federal_tri.csv"))
                if self.ok("Dívida Pública Federal (estoque)")
                else (None, None, None))
        except Exception:
            valor, ref = None, None
        if valor is not None:
            bases["divida_dpf"] = (
                f"estoque da Dívida Pública Federal em mercado hoje "
                f"R$ {valor:.2f} tri ({ref.strftime('%m/%Y')}, "
                "Tesouro Nacional)").replace(".", ",", 1)
        ipca = data.get("ipca") or {}
        if self.ok(term.SRC_IPCA) and ipca.get("mensal") is not None:
            bases["ipca_mensal"] = (
                f"IPCA do mês anterior {ipca['mensal']:.2f}% "
                f"({ipca.get('referencia', '')})").replace(".", ",")
        try:
            _prim = self._primario12()
            _prim_ref = (self.pd.Timestamp(_prim.iloc[-1]["data"])
                         if _prim is not None and not _prim.empty else None)
            _prim_ok = bool(_prim_ref is not None and
                            (self.agora.year - _prim_ref.year) * 12
                            + self.agora.month - _prim_ref.month <= 3)
            if _prim_ok and _prim is not None and not _prim.empty:
                bases["primario"] = (
                    "resultado primário do governo central em 12 meses "
                    + _moeda("R$ ", float(_prim.iloc[-1]["acum12"]), 1, " bi"))
        except Exception:
            pass
        world = data.get("world") or {}
        if self.ok(term.SRC_MUNDO) and world.get("ust_10y") is not None:
            bases["ust10"] = f"juro EUA 10 anos hoje {world['ust_10y']:.2f}%".replace(".", ",")
        for chave, caminho, rotulo, dec, fonte in (
                ("ptax", "data/curto_prazo/ptax_venda.csv", "dólar hoje R$", 4,
                 term.SRC_PTAX),
                ("ibovespa", "data/curto_prazo/ibovespa_ipea.csv", "Ibovespa hoje", 0,
                 term.SRC_IBOV)):
            try:
                valor, _, ref = (self._ultimo(self._serie(caminho))
                                 if self.ok(fonte) else (None, None, None))
            except Exception:
                valor, ref = None, None
            if valor is not None:
                bases[chave] = (f"{rotulo} {valor:,.{dec}f} "
                                f"({ref.strftime('%d/%m/%Y')})"
                                ).replace(",", "X").replace(".", ",").replace("X", ".")
        return bases

    def _divida_dpf(self):
        # DPF em atenção/fora não vaza: sem aprovação, sem estoque no
        # JSON (o selo de dívida fica sem cenário base nominal).
        if not self.ok("Dívida Pública Federal (estoque)"):
            self.ausente("divida_dpf", FORA)
            return None
        try:
            valor, _, ref = self._ultimo(self._serie(
                "data/fiscal/divida_publica_federal_tri.csv"))
        except Exception:
            return None
        if valor is None:
            return None
        return {"valor_tri": round(valor, 3),
                "referencia": ref.strftime("%m/%Y"),
                "fonte": "Tesouro Nacional (Tesouro Transparente)"}

    def noticias(self, agenda=None, data=None):
        term = self.m["term"]
        if not self.ok(term.SRC_NOTICIAS):
            self.ausente("noticias", FORA)
            return []
        try:
            raw = term.read_csv(self.raiz, "data/noticias/noticias.csv")
            curated = self.m["conteudo_curadoria"].prepare_editorial_news(
                raw, today=self.pd.Timestamp(self.agora.replace(tzinfo=None)), days=2)
            # Pool completo p/ "Por que hoje": casar só nas 12 da face
            # perdia a notícia que explica o card (Brent 23/12: queda
            # forte, notícia de petróleo fora do top 12 -> bloco vazio).
            self._pool_noticias = [{
                "titulo": str(r.get("titulo") or ""),
                "resumo": str(r.get("resumo") or ""),
                "fonte": str(r.get("fonte") or ""),
                "url": str(r.get("link") or ""),
                "data": (r["data"].strftime("%d/%m/%Y")
                         if hasattr(r.get("data"), "strftime") else ""),
                "publicado_em": (r["data"].isoformat()
                                 if hasattr(r.get("data"), "isoformat")
                                 else ""),
            } for _, r in curated.iterrows()]
            selected = self.m["conteudo_curadoria"].select_editorial_highlights(
                curated, limit=24)
            items = list(self.m["content_lens"].build_content_briefing(
                selected)["items"])
        except Exception:
            items = []

        def generico(titulo):
            texto = titulo.strip().lower()
            return texto.startswith(("política monetária —",
                                     "politica monetaria —",
                                     "inflação e preços —")) or len(texto) < 25

        items = [i for i in items if not generico(str(i["title"]))]
        # Ordem da curadoria (score: Agência Brasil preferida + frescor).
        # Não reordenar por escopo: isso enterrava fato fresco global e
        # promovia item brasileiro velho.
        if not items:
            self.ausente("noticias",
                         "nenhuma manchete real nos últimos 3 dias na base")
            return []
        # Agência Brasil é a fonte principal ENTRE COMPARÁVEIS:
        # abre a lista só se for do mesmo dia do fato mais fresco
        # (22/12: Focus da Agência de ontem liderava fato de hoje)
        # e não for notícia de serviço (malha fina/lote).
        def _servico(i):
            return bool(_re.search(
                r"malha fina|lote (da|de) restitui|consulta a lote",
                _sem_acento(i.get("title"))))
        def _chave_dia(i):
            d = str(i.get("date") or "")
            return d[6:10] + d[3:5] + d[:2] if len(d) == 10 else ""
        _dia_fresco = max((_chave_dia(i) for i in items), default="")
        # Comparável = canal macro no título. Geopolítica sem impacto
        # direto (22/12: "China adverte EUA...") não abre a lista só
        # por ser Agência Brasil de hoje; fato fresco de mercado manda.
        def _canal_macro(i):
            return bool(_re.search(
                r"selic|copom|ipca|infla|juros|dolar|ibovespa|bolsa|"
                r"divida|pib|focus|fiscal|reforma tributaria|cambio|"
                r"petroleo|arrecadacao|emprego|desemprego|credito|"
                r"atividade|industria|varejo|tarifa|"
                # Fronteira de palavra: "importância" não é
                # importação (regressão Mpox, 23/12).
                r"\bexporta\w*|\bimporta(?:cao|coes|r|ndo|dos?|das?)?\b|"
                r"balanca|comercio exterior",
                _sem_acento(i.get("title"))))
        _ag = [i for i in items
               if "agencia brasil" in _sem_acento(i.get("source"))
               and not _servico(i) and _canal_macro(i)
               and _chave_dia(i) == _dia_fresco]
        if _ag and items[0] is not _ag[0]:
            items = [_ag[0]] + [i for i in items if i is not _ag[0]]
        out = []
        for item in items:
            resumo = str(item.get("summary") or "").strip()
            if len(resumo) > 280:
                resumo = resumo[:277].rstrip() + "…"
            if not resumo:
                # Só título no feed: declarar, nunca completar a história.
                resumo = ("A fonte publicou só o título, sem resumo no "
                          "feed coletado.")
            impacto = self.m["abertura"].news_impact(
                item["title"], item.get("summary") or "",
                item.get("theme") or "", item.get("scope") or "")
            abertura = self.m["abertura"]
            publicado = str(item.get("published_at") or "")
            if publicado:
                # Hora no futuro não é frescor, é relógio errado (cache
                # antigo guardava UTC): sem horário, só a data.
                instante = self.pd.to_datetime(publicado, errors="coerce")
                agora = self.pd.Timestamp(self.agora)
                if self.pd.isna(instante) or instante > agora + \
                        self.pd.Timedelta(minutes=10):
                    publicado = ""
            out.append({
                "titulo_curto": abertura.glossar_texto(str(item["title"])),
                "resumo_curto": abertura.resumo_curto(resumo),
                # selos é o campo vivo (impacto_selos/impacto_curto
                # mortos saíram); publicado_em aposenta prévia vencida.
                "selos": selos_noticia(
                    impacto["categoria"], str(item["title"]),
                    {**expectativas_agenda(agenda),
                     "bases": self._bases_selos(data or {})},
                    publicado_em=publicado),
                "titulo": str(item["title"]), "fonte": str(item["source"]),
                "data": str(item["date"]), "publicado_em": publicado,
                "tema": str(item["theme"]),
                "resumo": resumo, "url": str(item["link"] or ""),
                "escopo": str(item["scope"]),
                # relevancia é o texto; por_que_importa duplicado saiu.
                "relevancia": impacto["relevancia"],
                # Relevância numérica da curadoria p/ o front ordenar
                # (texto de impacto não é número).
                "relevancia_num": item.get("score"),
                "categoria": impacto["categoria"],
                "impacto_posicoes": impacto["impacto_posicoes"],
            })
        # Sem canal mapeado é ruído declarado pelo próprio impacto
        # ("trato como ruído"): fora da lista quando há fato com
        # canal; só fica se for tudo que existe.
        com_canal = [o for o in out
                     if o["categoria"] != "sem_canal_mapeado"]
        return (com_canal or out)[:12]

    # ------------------------------------------------------------- montar
    def _vale_ate_frase(self, data_frase):
        """Último dia em que a frase do dia ainda vale sem pregão.

        Frase escrita num pregão vale até a véspera do próximo pregão
        B3: em feriado/fim de semana ela é a do último pregão e segue
        valendo (24/12/2026: frase de 23/12 caía em "indisponivel"
        porque a validade era só hoje/amanhã). Em dia de pregão o
        vale_ate é a própria data da frase — frase de ontem não
        atravessa pregão novo. Sem calendário/cobertura, None:
        validade não se presume, volta a regra hoje/amanhã.
        """
        from datetime import date, timedelta
        try:
            dia = date.fromisoformat(str(data_frase).strip()[:10])
        except (ValueError, TypeError):
            return None
        try:
            import feriados_mercado
            proximo = feriados_mercado.proximo_pregao(
                dia, "BR_B3",
                path=self.raiz / "data/calendario/feriados_mercado.json")
        except Exception:
            return None
        if proximo is None:
            return None
        return (proximo - timedelta(days=1)).isoformat()

    def montador_dia(self, agenda=None):
        """Frase do dia do montador: textos escritos toda manhã em
        data/montador/frases_dia.json (objetivo x tom, {produto} é o
        genérico do objetivo ou o específico digitado, e
        {argumento_tipo} é o argumento do chip pré/pós/IPCA+ que o
        front insere — sem ele, o chip não mudaria o texto). Arquivo
        ausente ou inválido = estado indisponível declarado com
        motivo (front usa o texto embutido);
        frase velha nunca finge ser de hoje: a data vai junto."""
        caminho = self.raiz / "data/montador/frases_dia.json"

        def _declarado(motivo, data=None):
            return {"data": data, "frases": None, "vale_ate": None,
                    "estado": "indisponivel", "motivo": motivo}

        try:
            bruto = json.loads(caminho.read_text(encoding="utf-8"))
            frases = bruto["frases"]
            objetivos = {"captacao", "saldo_parado", "realocacao",
                         "dinheiro_novo", "liquidez_vencendo", "retencao",
                         "previdencia"}
            if set(frases) != objetivos:
                return _declarado("objetivos do montador incompletos no arquivo de frases do dia")
            for tons in frases.values():
                if set(tons) != {"direto", "consultivo"}:
                    return _declarado("tons do montador incompletos no arquivo de frases do dia")
                for paragrafos in tons.values():
                    if not (isinstance(paragrafos, list) and paragrafos
                            and all(isinstance(t, str) and t.strip()
                                    for t in paragrafos)):
                        return _declarado("frase do dia vazia ou inválida no arquivo do montador")
                    junto = " ".join(paragrafos).lower()
                    if "{produto}" not in junto or \
                            "{argumento_tipo}" not in junto:
                        return _declarado("frase do dia sem {produto}/{argumento_tipo}")
                    # "Levar até o vencimento" é furada como argumento
                    # de venda (Wallace 21/12 23:35) e "extrato oscila"
                    # é frase de compliance, não comercial (23:40):
                    # frase do dia com isso não entra; o argumento do
                    # tipo é título de qualidade, taxa que só existe
                    # porque o juro está alto, realiza quando o ciclo
                    # virar — sem promessa de prazo nem de ganho.
                    if _frase_reprovada(junto) or "breakeven" in junto:
                        return _declarado("frase do dia com enquadramento reprovado")
                    # Focus do IPCA cheio não é esperado da prévia:
                    # frase que atribui o número à prévia sem a
                    # ressalva explícita não entra (10/14 em 22/12).
                    if "focus tem o focus" in junto:
                        return _declarado("frase do dia com Focus mal atribuído à prévia")
                    for paragrafo in paragrafos:
                        baixo = paragrafo.lower()
                        if ("prévia" in baixo or "ipca-15" in baixo) and \
                                _re.search(r"\d+,\d+\s*%", baixo):
                            ressalva = (
                                "não é a expectativa da prévia" in baixo
                                or "não é consenso da prévia" in baixo
                                or "não é a expectativa do ipca-15" in baixo)
                            atribui = _re.search(
                                r"(esperado|esperando|espera|consenso)"
                                r"[^.]{0,40}\d+,\d+\s*%", baixo)
                            if atribui and not ressalva:
                                # Consenso próprio da prévia curado com
                                # fonte (Bloomberg via Exame 22/12) valida
                                # o número; sem curadoria, continua fora.
                                try:
                                    curados = json.loads((self.raiz / "data/agenda/consenso_curado.json").read_text(encoding="utf-8")).get("consensos", [])
                                except Exception:
                                    curados = []
                                nums = [float(n.replace(",", ".")) for n in _re.findall(r"(\d+,\d+)\s*%", baixo)]
                                ok_curado = any(
                                    "IPCA-15" in str(c.get("evento_contem", ""))
                                    and c.get("esperado") is not None
                                    and any(abs(n - float(c["esperado"])) < 0.005 for n in nums)
                                    for c in curados)
                                if not ok_curado:
                                    return _declarado("frase do dia atribui número à prévia sem consenso curado")
                            if "focus" in baixo and not ressalva and \
                                    "ipca cheio" not in baixo:
                                return _declarado("frase do dia atribui Focus à prévia sem ressalva")
            # Frase escrita antes da divulgação não segue no ar
            # depois do dado: "hoje sai"/"antes do dado" citando
            # evento já divulgado hoje reprova o montador do dia
            # (front cai no texto embutido) até a frase ser reescrita
            # em enquadramento pós (23/12/2026, IPCA-15 das 09:00).
            divulgados = [e for e in (agenda or [])
                          if e.get("divulgado") and e.get("dias") == 0]
            if divulgados:
                pre = ("hoje sai", "sai hoje", "antes do dado",
                       "antes da divulgação", "antes da divulgacao",
                       "à espera do", "a espera do",
                       "último dia antes", "ultimo dia antes")
                for tons in frases.values():
                    for paragrafos in tons.values():
                        junto = " ".join(paragrafos).lower()
                        if not any(t in junto for t in pre):
                            continue
                        for e in divulgados:
                            nome = _sem_acento(e.get("evento"))
                            tokens = [t for t in ("ipca-15", "ipca",
                                                  "copom", "pmi", "pnad",
                                                  "igp-m", "focus")
                                      if t in nome]
                            if any(t in junto for t in tokens) or \
                                    ("ipca-15" in nome
                                     and "prévia" in junto):
                                return _declarado("frase do dia em enquadramento pré de dado já divulgado")
            from datetime import timedelta
            hoje = self.agora.date()
            validas = {hoje.isoformat(),
                       (hoje + timedelta(days=1)).isoformat()}
            # Sem pregão hoje (feriado/fim de semana no calendário
            # B3), a frase do último pregão segue valendo até a
            # véspera do próximo pregão — vale_ate declarado pro
            # front não matar a frase ao abrir a página no feriado
            # com JSON gerado no último pregão. Dia de pregão:
            # regra atual, frase de ontem não entra.
            vale_ate = self._vale_ate_frase(bruto.get("data"))
            vale_sem_pregao = bool(
                vale_ate and str(bruto.get("data")) < hoje.isoformat()
                <= vale_ate)
            if bruto.get("data") not in validas and not vale_sem_pregao:
                return _declarado("frase do dia vencida: data fora de hoje/amanhã e sem pregão que a sustente", bruto.get("data"))  # frase vencida não finge ser de hoje
            return {"data": bruto.get("data"), "frases": frases,
                    "vale_ate": vale_ate,
                    "estado": "ok", "motivo": ""}
        except Exception:
            return _declarado("arquivo de frases do dia ausente ou inválido")

    def _calendario(self) -> dict:
        """Hoje + próximos 14 dias de pregão BR/EUA (feriados_mercado).

        Arquivo ausente/inválido ou data sem cobertura vai declarado
        no próprio bloco (br/eua None + atenção), nunca presumido.
        """
        try:
            import feriados_mercado
            return feriados_mercado.resumo_hoje(
                self.agora.date(),
                path=self.raiz / "data/calendario/feriados_mercado.json")
        except Exception as exc:
            return {"hoje": {"data": self.agora.date().isoformat(),
                             "br": None, "br_nome": "", "eua": None,
                             "eua_nome": "", "proximo_pregao_br": None,
                             "proximo_pregao_eua": None,
                             "atencao": f"calendário indisponível: {exc}"},
                    "proximos": []}

    def exportar(self) -> dict:
        auditoria = self.auditoria()
        data = self.retrato()
        allocation = self.m["investment_lens"].build_allocation_view(data)
        agenda, agenda_rotulo = self.agenda(data)
        noticias = self.noticias(agenda, data)
        pool = getattr(self, "_pool_noticias", None) or noticias
        overnight, overnight_leitura = self.overnight(pool)
        mudou = self.mudou(pool)
        term = self.m["term"]
        # Frescor declarado na edição: o front compara com o relógio
        # do leitor e mostra banner honesto se a automação atrasar
        # (leitura da madrugada aberta de manhã, notícias de ontem).
        def _chave_data(txt):
            partes = str(txt or "").split("/")
            return (partes[2], partes[1], partes[0]) \
                if len(partes) == 3 else ("", "", "")
        datas_noticias = [str(n.get("data") or "") for n in noticias]
        mais_recente = max(datas_noticias, key=_chave_data) \
            if datas_noticias else ""
        return {
            "gerado_em": self.agora.isoformat(timespec="seconds"),
            "frescor": {
                "auditoria_em": auditoria.get("gerada_em", ""),
                "leitura_hora": self.agora.strftime("%H:%M"),
                "noticias_mais_recente": mais_recente,
                "tem_noticia_hoje": mais_recente
                    == self.agora.strftime("%d/%m/%Y"),
            },
            "auditoria": auditoria,
            "veredito": self.veredito(data, allocation, agenda, mudou, overnight,
                                      noticias=noticias),
            "mudou": mudou,
            "agenda": agenda,
            "overnight": overnight,
            "overnight_leitura": overnight_leitura,
            "indicadores": self.indicadores(agenda),
            "curva": self.curva(),
            "focus": self.focus(),
            # conversa morta fora do JSON público (22/12): front não
            # renderiza e o texto antigo violava o padrão sóbrio.
            "brasil": self.brasil(data),
            "alocacao": self.alocacao(data, allocation),
            "noticias": noticias,
            "divida_dpf": self._divida_dpf(),
            "montador_dia": self.montador_dia(agenda),
            "calendario": self._calendario(),
            "ticker": [{
                "rotulo": i["label"], "valor": i["value"], "delta": i["delta"],
                "referencia": i.get("referencia", ""),
                # Data da observação anterior (só item diário): o front
                # suprime variação com buraco > 10 dias mesmo se um
                # JSON antigo trouxer o delta quebrado.
                "anterior": i.get("anterior", ""),
            } for i in term.ticker_items(self.raiz, self.approved)],
            "ausencias": self.ausencias,
            "notas": [
                "Foto do fechamento, com data e fonte — não é tempo real.",
                "Expectativa (Focus) e interpretação por regras aparecem "
                "rotuladas e separadas do dado observado.",
                "Conteúdo informativo a partir de fontes públicas, sem "
                "recomendação de investimento; a decisão depende de perfil, "
                "objetivos e prazo.",
            ],
        }


def exportar(raiz: Path, agora: datetime | None = None) -> dict:
    agora = agora or datetime.now(TZ)
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=TZ)
    return Exportador(Path(raiz), agora.astimezone(TZ)).exportar()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raiz", type=Path,
                        default=Path(__file__).resolve().parent,
                        help="raiz do repo (contém data/ e os módulos)")
    parser.add_argument("--saida", type=Path, default=None,
                        help="destino do JSON (padrão: <raiz>/front/dados.json)")
    parser.add_argument("--agora", default=None,
                        help="relógio ISO p/ reprodutibilidade (testes)")
    args = parser.parse_args(argv)
    agora = (datetime.fromisoformat(args.agora) if args.agora
             else datetime.now(TZ))
    dados = exportar(args.raiz, agora)
    saida = args.saida or (args.raiz / "front" / "dados.json")
    texto = json.dumps(dados, ensure_ascii=False, indent=1) + "\n"
    aud = dados["auditoria"]
    aprovado = bool(aud.get("vigente")) and not aud.get("erros") and bool(aud.get("ok"))
    if aprovado:
        salvar_texto_atomico(saida, texto, encoding="utf-8")
    else:
        # Edição reprovada não grava no destino publicado: diagnóstico
        # ao lado, destino anterior preservado.
        salvar_texto_atomico(saida.with_name(saida.name + ".reprovado.json"),
                             texto, encoding="utf-8")
    print(f"{saida}: {len(texto.encode('utf-8'))} bytes · "
          f"auditoria {aud['ok']}/{aud['total']} ok, "
          f"{aud['atencao']} atenção, {aud['erros']} erros · "
          f"{len(dados['ausencias'])} ausência(s) declarada(s)")
    # Sucesso falso não: auditoria vencida, erro bloqueante ou zero
    # base aprovada = exit 1 (JSON sai declarado, automação falha).
    if not aprovado:
        print("Exportação NÃO aprovada: auditoria vencida, erro "
              "bloqueante ou nenhuma base em dia.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
