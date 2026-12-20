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

TZ = ZoneInfo("America/Sao_Paulo")
AUSENTE = "—"
FORA = "fora da leitura aprovada"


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
            "observacoes": [
                "Séries fiscais/externas exibidas no painel atual sem base "
                "própria na auditoria (dívida, primário, balança, IPCA-15) "
                "seguem exibidas com fonte e referência próprias; criar "
                "bases próprias para elas é pendência registrada.",
            ],
        }

    def ok(self, fonte: str) -> bool:
        return fonte in self.approved

    def ausente(self, secao: str, motivo: str):
        if not any(a["secao"] == secao for a in self.ausencias):
            self.ausencias.append({"secao": secao, "motivo": motivo})

    # ------------------------------------------------- retrato aprovado
    def _serie(self, relativa: str):
        return self.m["term"]._series(self.raiz, relativa)

    def _ultimo(self, frame):
        if frame is None or frame.empty:
            return None, None, None
        last = frame.iloc[-1]
        delta = (float(last["valor"]) - float(frame.iloc[-2]["valor"])
                 if len(frame) >= 2 else None)
        return float(last["valor"]), delta, last["data"]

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
                    # período móvel: data aproximada só p/ filtro de recência
                    "data": self.pd.Timestamp(
                        int(last["ano"]), 10, 1) if _num(last.get("ano")) else None,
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
                    data["world"][coluna.rsplit("_", 1)[0] + "_data_ref"] = ref
        # Recência por cadência: valor vencido sai antes de qualquer leitura.
        return self.m["data_freshness"].filter_overview(data, now=self.agora)

    # ------------------------------------------------------------ seções
    def veredito(self, data, allocation):
        term, abertura = self.m["term"], self.m["abertura"]
        lens = self.m["investment_lens"].build_investment_lens(data, allocation)
        risks = self.m["risk_lens"].build_risk_lens(data)
        selic = _num((data.get("selic") or {}).get("valor"))
        ex_ante, detalhe = None, AUSENTE
        if self.ok(term.SRC_FOCUS) and selic is not None:
            extra = term.focus_extra(self.raiz)
            if extra["ipca_12m_ahead"] is not None:
                ex_ante = self.m["paineis"].real_rate_fisher(
                    selic, extra["ipca_12m_ahead"])
                detalhe = (f"Selic {term.fmt_br(selic, 2, '%')} × Focus IPCA "
                           f"12m à frente {term.fmt_br(extra['ipca_12m_ahead'], 2, '%')} "
                           f"(boletim {extra['date']:%d/%m/%Y}; expectativa, "
                           "não observado)")
        if ex_ante is None:
            self.ausente("juro_real_ex_ante",
                         "Selic ou Focus fora da leitura aprovada")
        sem_insumo = selic is None and _num(
            (data.get("ipca") or {}).get("acum_12m")) is None
        return {
            "regime": AUSENTE if sem_insumo else lens["regime"],
            "risco_prioritario": risks["priority"],
            "juro_real_ex_ante": (term.fmt_br(ex_ante, 2, "% a.a.")
                                  if ex_ante is not None else AUSENTE),
            "leitura": (lens["summary"] if not sem_insumo else
                        "Sem insumos aprovados para resumir o regime."),
            "titulo": lens["title"],
            "risco_elevados": risks["elevated_count"],
            "juro_real_detalhe": detalhe,
            "regua_juro_real": [
                {"rotulo": linha["label"], "valor": linha["value"],
                 "regua": linha["ruler"]}
                for linha in abertura.real_rate_ruler(
                    self.raiz, self.approved, data)],
            "riscos": [{
                "titulo": r["title"], "nivel": r["level"],
                "evidencia": " · ".join(r["evidence"]),
                "gatilho": r["trigger"], "alivio": r["relief"],
            } for r in risks["risks"]],
        }

    def mudou(self):
        rows = self.m["abertura"].brazil_close_rows(self.raiz, self.approved)
        unidades = {"Ibovespa": "pontos", "Dólar PTAX venda": "R$"}
        out = []
        for row in rows:
            delta_raw = row.get("raw_delta_pct")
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
            })
        return out

    def _focus_value(self, indicador: str, ano: int):
        term = self.m["term"]
        if not self.ok(term.SRC_FOCUS):
            return None
        frame = term._focus_annual_frame(
            self.raiz, "data/expectativas/focus_expectativas_anuais.csv")
        return term._focus_annual_last(frame, indicador, ano)

    def agenda(self, data):
        """Agenda 30 dias cronológica; anterior/expectativa só comparáveis.

        Espelha ``_agenda_anterior_consenso`` do painel (dado brasileiro só
        em evento do Brasil; Focus rotulado, nunca consenso inventado).
        """
        term = self.m["term"]
        if not self.ok(term.SRC_AGENDA):
            self.ausente("agenda", FORA)
            return [], None
        raw = term.read_csv(self.raiz, "data/agenda/agenda_releases.csv")
        eventos = self.m["expectativas_focus"].prepare_agenda_events(
            raw, today=self.pd.Timestamp(self.agora.replace(tzinfo=None)), days=30)
        if eventos.empty:
            self.ausente("agenda", "sem evento nos próximos 30 dias na base")
            return [], None
        clean = self.m["expectativas_focus"].clean_agenda_event
        out = []
        for _, row in eventos.iterrows():
            evento = clean(row.get("evento", ""))
            regiao = str(row.get("regiao") or "")
            anterior, expectativa = self._anterior_expectativa(
                evento, row.get("data_fim"), data, regiao)
            inicio = self.pd.Timestamp(row["data_inicio"])
            out.append({
                "data": inicio.strftime("%d/%m/%Y"),
                "hora": str(row.get("hora_local") or ""),
                "evento": evento,
                "regiao": regiao,
                "impacto": str(row.get("impacto") or ""),
                "anterior": anterior,
                "expectativa": expectativa,
                "fonte": str(row.get("fonte") or ""),
                "url": str(row.get("url") or ""),
                "dias": int((inicio.normalize()
                             - self.pd.Timestamp(self.agora.replace(tzinfo=None)).normalize()).days),
            })
        primeiro = out[0]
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
        elif is_br and "ipca" in texto and "ipca-15" not in texto \
                and "ipca15" not in texto and "regional" not in texto:
            expectativa = self._focus_ipca_mensal(data_fim) or expectativa
        elif is_br and "pib" in texto:
            valor = self._focus_value("PIB Total", ano)
            if valor is not None:
                expectativa = (f"Focus PIB {ano}: "
                               f"{term.fmt_br(valor, 2, '% no ano')} "
                               "(não é o t/t do trimestre)")
        pontual = self.m["agenda_expectations"].event_expectation(
            evento, data_fim, now=self.agora)
        if pontual:
            expectativa = (
                f"{pontual['measure']}: {term.fmt_br(pontual['current'], 2, '%')} → "
                f"{term.fmt_br(pontual['expected'], 2, '%')} esperado "
                f"({pontual['expectation_label']})")
        return anterior, expectativa

    def _focus_ipca_mensal(self, data_fim):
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
        alvo = self.pd.Timestamp(data_fim).to_period("M") - 1
        subset = frame[(frame["Indicador"] == "IPCA")
                       & (frame["DataReferencia"].dt.to_period("M") == alvo)]
        if subset.empty:
            return None
        item = subset.sort_values("Data").iloc[-1]
        return (f"Focus IPCA {alvo.strftime('%m/%Y')}: "
                f"{term.fmt_br(item['Mediana'], 2, '%')} "
                f"(boletim {self.pd.Timestamp(item['Data']):%d/%m/%Y})")

    def overnight(self):
        term, abertura = self.m["term"], self.m["abertura"]
        if not self.ok(term.SRC_MUNDO):
            self.ausente("overnight", FORA)
            return [], None
        rows = abertura.overnight_rows(
            self.raiz, today=self.pd.Timestamp(self.agora.replace(tzinfo=None)))
        if not rows:
            self.ausente("overnight", "sem observação na base aprovada")
            return [], None
        out = [{
            "grupo": r["group"], "ativo": r["label"], "valor": r["value"],
            "variacao_pct": r["variation_text"], "referencia": r["ref"],
            "idade_dias": r["age_days"],
        } for r in rows]
        return out, abertura.overnight_reading(rows)

    # ---------------------------------------------- grade de 24 tiles
    def _tile(self, grupo, nome, fonte, significado, frame=None, *,
              decimais=2, sufixo="%", delta_sufixo=" p.p.", prefixo="",
              delta_modo="pp", ref_fmt="%m/%Y", valor=None, delta=None,
              referencia=None, delta_decimais=2, delta_texto=None):
        term = self.m["term"]
        base = {"grupo": grupo, "nome": nome, "fonte": fonte,
                "significado": significado}
        if fonte is not None and not self.ok(fonte):
            return {**base, "valor": AUSENTE, "delta": FORA,
                    "referencia": AUSENTE}
        if frame is not None:
            valor, delta_pp, ref = self._ultimo(frame)
            if valor is None:
                return {**base, "valor": AUSENTE, "delta": "sem dado na base",
                        "referencia": AUSENTE}
            if delta_modo == "pct" and len(frame) >= 2:
                anterior = float(frame.iloc[-2]["valor"])
                delta = (valor / anterior - 1) * 100 if anterior else None
            else:
                delta = delta_pp
            referencia = ref.strftime(ref_fmt)
        if valor is None:
            return {**base, "valor": AUSENTE, "delta": FORA,
                    "referencia": AUSENTE}
        if delta_texto is not None:
            pass
        elif delta is None:
            delta_texto = "sem Δ na base"
        elif round(delta, delta_decimais) == 0:
            delta_texto = "sem alteração vs ant."
        else:
            delta_texto = (term.fmt_br(delta, delta_decimais, delta_sufixo,
                                       signed=True) + " vs ant.")
        return {**base,
                "valor": prefixo + term.fmt_br(valor, decimais, sufixo),
                "delta": delta_texto, "referencia": referencia or AUSENTE}

    def indicadores(self):
        """Grade fixa de 24 (4 grupos × 6), identidade estável como na home."""
        term = self.m["term"]
        paineis = self.m["paineis"]
        tiles = []
        g = "Preços e juros"
        tiles.append(self._tile(
            g, "IPCA 12 meses", term.SRC_IPCA,
            "Inflação oficial acumulada; referência do poder de compra e da meta.",
            frame=term.ipca_12m_series(self.raiz)))
        tiles.append(self._tile(
            g, "IPCA do mês", term.SRC_IPCA,
            "Inflação do mês; composição e núcleos dizem a persistência.",
            frame=self._serie("data/precos/ipca_mensal_ibge.csv")))
        tiles.append(self._tile(
            g, "IPCA-15 do mês", None,
            "Prévia do IPCA; antecipa a leitura do mês cheio.",
            frame=self._serie("data/precos/ipca15_mensal_ibge.csv")))
        tiles.append(self._tile(
            g, "Meta Selic", term.SRC_SELIC,
            "Taxa básica; ponto de partida do custo do dinheiro e do carrego.",
            frame=self._serie("data/curto_prazo/selic_meta_aa.csv"),
            sufixo="% a.a.", ref_fmt="%d/%m/%Y"))
        acumulado = (paineis.cdi_accumulated_12m(
            self._serie("data/curto_prazo/cdi_diario.csv"))
            if self.ok(term.SRC_CDI) else None)
        tiles.append(self._tile(
            g, "CDI 12 meses", term.SRC_CDI,
            "Referência da renda fixa pós-fixada nos últimos 12 meses.",
            valor=acumulado["valor"] if acumulado else None,
            referencia=(acumulado["referencia"].strftime("%d/%m/%Y")
                        if acumulado else None),
            delta_texto="acumulado 12m"))
        curve = term.curve_data(self.raiz) if self.ok(term.SRC_CURVAS) else None
        v5 = next((v for v in (curve or {}).get("vertices", [])
                   if v["years"] == 5), None)
        tiles.append(self._tile(
            g, "Breakeven 5a (Fisher)", term.SRC_CURVAS,
            "Inflação implícita na curva: IPCA médio que empata pré e IPCA+ em 5a.",
            valor=v5.get("breakeven") if v5 else None,
            referencia=curve["date"].strftime("%d/%m/%Y") if curve else None))

        g = "Mercado"
        tiles.append(self._tile(
            g, "PTAX venda", term.SRC_PTAX,
            "Câmbio oficial de referência do BCB.",
            frame=self._serie("data/curto_prazo/ptax_venda.csv"),
            decimais=4, sufixo="", delta_sufixo="%", delta_modo="pct",
            ref_fmt="%d/%m/%Y", prefixo="R$ "))
        tiles.append(self._tile(
            g, "Ibovespa", term.SRC_IBOV,
            "Termômetro agregado da bolsa brasileira (preço, sem dividendos).",
            frame=self._serie("data/curto_prazo/ibovespa_ipea.csv"),
            decimais=0, sufixo="", delta_sufixo="%", delta_modo="pct",
            ref_fmt="%d/%m/%Y"))
        anbima, anbima_delta, anbima_ref = (
            term.anbima_10y(self.raiz) if self.ok(term.SRC_CURVAS)
            else (None, None, None))
        tiles.append(self._tile(
            g, "ANBIMA 10a", term.SRC_CURVAS,
            "Juro nominal longo de mercado; prêmio fiscal e de prazo.",
            valor=anbima, delta=anbima_delta, delta_sufixo=" bp",
            delta_decimais=0,
            referencia=anbima_ref.strftime("%d/%m/%Y") if anbima_ref else None))
        spread = (term.spread_series(self.raiz)
                  if self.ok(term.SRC_DIFERENCIAL) else self.pd.DataFrame())
        if not spread.empty:
            last = spread.iloc[-1]
            delta = (float(last["spread_pb"] - spread.iloc[-2]["spread_pb"])
                     if len(spread) >= 2 else None)
            tiles.append(self._tile(
                g, "Diferencial BR–EUA 10a", term.SRC_DIFERENCIAL,
                "Curvas nominais soberanas de 10a na mesma data; não é EMBI+/CDS.",
                valor=float(last["spread_pb"]), delta=delta, decimais=0,
                sufixo=" bp", delta_sufixo=" bp", delta_decimais=0,
                referencia=self.pd.Timestamp(last["data"]).strftime("%d/%m/%Y")))
        else:
            tiles.append(self._tile(
                g, "Diferencial BR–EUA 10a", term.SRC_DIFERENCIAL,
                "Curvas nominais soberanas de 10a na mesma data; não é EMBI+/CDS.",
                valor=None))
        world = ({r["label"]: r for r in term.global_rows(self.raiz)}
                 if self.ok(term.SRC_MUNDO) else {})
        for nome, significado in (
                ("UST 10a", "Juro americano de 10a; custo global de capital."),
                ("VIX", "Volatilidade implícita do S&P 500; aversão a risco.")):
            row = world.get(nome)
            tiles.append({
                "grupo": g, "nome": nome, "fonte": term.SRC_MUNDO,
                "significado": significado,
                "valor": row["value"] if row else AUSENTE,
                "delta": (f"{row['variation_text']} vs ant." if row else FORA),
                "referencia": row["ref"] if row else AUSENTE})

        g = "Atividade e trabalho"
        tiles.append(self._tile(
            g, "IBC-Br mensal", term.SRC_IBC,
            "Sinal antecedente da atividade (não é o PIB).",
            frame=term.ibc_monthly_series(self.raiz)))
        pib_frame = self.pd.DataFrame()
        pib = term.read_csv(self.raiz, "data/atividade/pib_trimestral.csv")
        if not pib.empty and "pib_qoq" in pib.columns:
            pib_frame = self.pd.DataFrame({
                "data": self.pd.to_datetime(pib["data"], errors="coerce"),
                "valor": self.pd.to_numeric(pib["pib_qoq"], errors="coerce"),
            }).dropna()
        tiles.append(self._tile(
            g, "PIB t/t", "PIB trimestral",
            "Produção da economia no trimestre, com ajuste sazonal.",
            frame=pib_frame, decimais=1, sufixo="% t/t"))
        for nome, fonte, caminho, significado in (
                ("Indústria PIM m/m", "Indústria", "data/atividade/pim_pf.csv",
                 "Produção industrial; sensível ao ciclo e ao crédito."),
                ("Serviços PMS m/m", "Serviços", "data/atividade/pms.csv",
                 "Setor de maior peso do PIB; ligado a renda e emprego."),
                ("Varejo PMC m/m", "Varejo", "data/atividade/pmc.csv",
                 "Força do consumo das famílias.")):
            frame = term.read_csv(self.raiz, caminho)
            serie = self.pd.DataFrame()
            if not frame.empty and "var_mom" in frame.columns:
                serie = self.pd.DataFrame({
                    "data": self.pd.to_datetime(frame["data"], errors="coerce"),
                    "valor": self.pd.to_numeric(frame["var_mom"], errors="coerce"),
                }).dropna()
            tiles.append(self._tile(g, nome, fonte, significado,
                                    frame=serie, decimais=1))
        pnad = term.read_csv(self.raiz, "data/mercado_trabalho/pnad_desemprego.csv")
        if self.ok("Desemprego") and not pnad.empty and "valor" in pnad.columns:
            valores = self.pd.to_numeric(pnad["valor"], errors="coerce").dropna()
            delta = (float(valores.iloc[-1] - valores.iloc[-2])
                     if len(valores) >= 2 else None)
            tiles.append(self._tile(
                g, "Desemprego PNAD", "Desemprego",
                "Ociosidade do trabalho; renda e pressão sobre serviços.",
                valor=float(valores.iloc[-1]), delta=delta, decimais=1,
                referencia=str(pnad.iloc[-1].get("periodo_label") or AUSENTE)))
        else:
            tiles.append(self._tile(
                g, "Desemprego PNAD", "Desemprego",
                "Ociosidade do trabalho; renda e pressão sobre serviços.",
                valor=None))

        g = "Fiscal, crédito e externo"
        tiles.append(self._tile(
            g, "Dívida bruta", None,
            "Dívida bruta do governo geral; trajetória pressiona o juro longo.",
            frame=self._serie("data/fiscal/divida_bruta_pct_pib.csv"),
            decimais=1, sufixo="% do PIB"))
        primario = term.read_csv(
            self.raiz, "data/fiscal/resultado_primario_gc_bi.csv")
        frame = self.pd.DataFrame()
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
            prefixo="R$ ", delta_decimais=1))
        balanca = term.read_csv(
            self.raiz, "data/setor_externo/balanca_comercial_mensal_usd.csv")
        frame = self.pd.DataFrame()
        if not balanca.empty and "saldo_usd_milhoes" in balanca.columns:
            frame = self.pd.DataFrame({
                "data": self.pd.to_datetime(balanca["data"], errors="coerce"),
                "valor": self.pd.to_numeric(
                    balanca["saldo_usd_milhoes"], errors="coerce") / 1000,
            }).dropna()
        tiles.append(self._tile(
            g, "Balança comercial mês", None,
            "Exportações menos importações no mês.",
            frame=frame, decimais=1, sufixo=" bi", delta_sufixo=" bi",
            prefixo="US$ ", delta_decimais=1))
        for nome, arquivo, sufixo, significado in (
                ("Inadimplência total", "inadimplencia_total.csv", "%",
                 "Atrasos acima de 90 dias; qualidade do crédito."),
                ("Juros às famílias (PF)", "taxa_media_juros_pf.csv", "% a.a.",
                 "Custo médio do crédito às famílias (série PF, distinta do total)."),
                ("Crédito / PIB", "credito_em_relacao_ao_pib.csv", "% do PIB",
                 "Tamanho do sistema de crédito na economia.")):
            tiles.append(self._tile(
                g, nome, term.SRC_CREDITO, significado,
                frame=self._serie(f"data/credito/{arquivo}"),
                decimais=1, sufixo=sufixo))
        return tiles

    def curva(self):
        term = self.m["term"]
        if not self.ok(term.SRC_CURVAS):
            self.ausente("curva", FORA)
            return {"data": None, "vertices": []}
        curve = term.curve_data(self.raiz)
        if not curve:
            self.ausente("curva", "sem curva na base aprovada")
            return {"data": None, "vertices": []}
        return {
            "data": curve["date"].strftime("%d/%m/%Y"),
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
                "delta_1mes_bp": (
                    term.fmt_br(v["delta_bp"], 0, " bp", signed=True)
                    if v["delta_bp"] is not None else AUSENTE),
            } for v in curve["vertices"]],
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
            return {"boletim": None, "linhas": []}
        focus = term.focus_rows(self.raiz)
        if not focus:
            self.ausente("focus", "sem boletim na base aprovada")
            return {"boletim": None, "linhas": []}
        linhas = []
        for row in focus["rows"]:
            for ano, mediana, revisao in (
                    (focus["current_year"], row["current"], row["revision"]),
                    (focus["current_year"] + 1, row["next"],
                     row["revision_next"])):
                linhas.append({
                    "indicador": row["label"], "ano": ano,
                    "mediana": term.fmt_br(mediana, row["decimals"]),
                    "revisao_4sem": term.fmt_br(revisao, 2, signed=True),
                })
        return {"boletim": focus["date"].strftime("%d/%m/%Y"),
                "linhas": linhas,
                "aberturas": abertura.focus_openings(self.raiz)}

    def conversa(self, data, agenda_rotulo, overnight_leitura):
        term, abertura = self.m["term"], self.m["abertura"]
        facts = {"date_label": self.agora.strftime("%d/%m/%Y"),
                 "agenda": agenda_rotulo, "overnight": overnight_leitura}
        allocation = self.m["investment_lens"].build_allocation_view(data)
        lens = self.m["investment_lens"].build_investment_lens(data, allocation)
        if (data.get("selic") or {}).get("valor") is not None:
            facts["regime"] = f"{lens['regime']} — {lens['title']}"
        for row in abertura.brazil_close_rows(self.raiz, self.approved):
            if row["label"] == "Ibovespa" and row["value"] != AUSENTE:
                facts["ibov"] = (f"Ibovespa {row['value']} "
                                 f"({row['change']}, {row['ref']})")
            if row["label"].startswith("Dólar") and row["value"] != AUSENTE:
                facts["ptax"] = f"dólar PTAX {row['value']} ({row['change']})"
            if row["label"].startswith("Prefixada 5a") and row["value"] != AUSENTE:
                facts["pre5"] = f"prefixada 5a {row['value']} ({row['change']})"
        if self.ok(term.SRC_FOCUS):
            focus = term.focus_rows(self.raiz)
            if focus:
                bits = [f"{r['label']} {focus['current_year']} "
                        f"{term.fmt_br(r['current'], r['decimals'])}"
                        for r in focus["rows"]]
                facts["focus"] = (" · ".join(bits)
                                  + f" (boletim {focus['date']:%d/%m/%Y})")
        regua = abertura.real_rate_ruler(self.raiz, self.approved, data)
        if regua:
            facts["real_rate"] = (f"{regua[0]['label'].split(' (')[0].lower()} "
                                  f"{regua[0]['value']}")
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

    def brasil(self, data):
        term, abertura = self.m["term"], self.m["abertura"]
        secoes = []

        linhas = []
        if self.ok(term.SRC_IPCA):
            valor, delta, ref = self._ultimo(term.ipca_12m_series(self.raiz))
            linhas.append(self._linha(
                "IPCA 12 meses", term.fmt_br(valor, 2, "%"),
                term.fmt_br(delta, 2, " p.p.", signed=True) + " vs ant.",
                ref.strftime("%m/%Y"), "IBGE"))
            valor, delta, ref = self._ultimo(
                self._serie("data/precos/ipca_mensal_ibge.csv"))
            linhas.append(self._linha(
                "IPCA do mês", term.fmt_br(valor, 2, "%"),
                term.fmt_br(delta, 2, " p.p.", signed=True) + " vs ant.",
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
                    nucleos["ref"].strftime("%m/%Y"), "BCB/SGS"))
            if nucleos.get("difusao"):
                linhas.append(self._linha(
                    "Difusão", nucleos["difusao"], "", "", "BCB/SGS"))
        else:
            self.ausente("nucleos", FORA)
            linhas.append(self._linha(
                "Núcleos e difusão (EX0/EX3/MS/DP/P55)", AUSENTE, FORA,
                AUSENTE, "BCB/SGS"))
        secoes.append({"titulo": "Preços e inflação subjacente",
                       "linhas": linhas})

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
                term.fmt_br(delta, 0, " vagas", signed=True) + " vs ant.",
                ref.strftime("%m/%Y"), "Ministério do Trabalho/Caged"))
        else:
            linhas.append(self._linha("Saldo Caged (mês)", AUSENTE, FORA,
                                      AUSENTE, "Ministério do Trabalho/Caged"))
        if self.ok("Confiança FGV"):
            fgv = term.read_csv(
                self.raiz, "data/sondagens_fgv/sondagens_fgv_consolidado.csv")
            for _, row in fgv.tail(6).iterrows():
                linhas.append(self._linha(
                    f"Confiança FGV — {row.get('nome') or row.get('sigla')}",
                    term.fmt_br(_num(row.get("pontos")), 1, " pts"),
                    term.fmt_br(_num(row.get("delta_pts")), 1, " pts",
                                signed=True) + " vs ant.",
                    str(row.get("mes_ref") or AUSENTE), "FGV IBRE"))
        else:
            linhas.append(self._linha("Confiança FGV", AUSENTE, FORA,
                                      AUSENTE, "FGV IBRE"))
        secoes.append({"titulo": "Atividade e trabalho", "linhas": linhas})

        linhas = []
        divida = data.get("divida") or {}
        linhas.append(self._linha(
            "Dívida bruta", term.fmt_br(divida.get("nivel"), 1, "% do PIB"),
            term.fmt_br(divida.get("d12_pp"), 1, " p.p.", signed=True)
            + " em 12m", divida.get("referencia") or AUSENTE, "BCB"))
        credito = data.get("credito") or {}
        for chave, nome, sufixo in (
                ("juros_total", "Juros ao tomador (total)", "% a.a."),
                ("juros_pf", "Juros às famílias (PF)", "% a.a."),
                ("inadimplencia_total", "Inadimplência total", "%"),
                ("credito_pib", "Crédito / PIB", "% do PIB")):
            item = credito.get(chave) or {}
            linhas.append(self._linha(
                nome, term.fmt_br(item.get("valor"), 1, sufixo),
                (term.fmt_br(item.get("var_mensal_pp"), 2, " p.p.",
                             signed=True) + " vs ant."
                 if item.get("var_mensal_pp") is not None else FORA),
                item.get("referencia") or AUSENTE, "BCB/SGS"))
        secoes.append({"titulo": "Fiscal e crédito", "linhas": linhas})

        linhas = []
        externo = (abertura.externo_rows(self.raiz)
                   if self.ok(term.SRC_EXTERNO) else [])
        if externo:
            for r in externo:
                linhas.append(self._linha(r["label"], r["value"], "",
                                          r["ref"], "BCB/SGS"))
        else:
            self.ausente("setor_externo", FORA)
            linhas.append(self._linha(
                "Transações correntes / IDP / reservas", AUSENTE, FORA,
                AUSENTE, "BCB/SGS"))
        spread = (term.spread_series(self.raiz)
                  if self.ok(term.SRC_DIFERENCIAL) else self.pd.DataFrame())
        if not spread.empty:
            last = spread.iloc[-1]
            linhas.append(self._linha(
                "Diferencial BR–EUA 10a (não é EMBI+/CDS)",
                term.fmt_br(last["spread_pb"], 0, " bp"), "",
                self.pd.Timestamp(last["data"]).strftime("%d/%m/%Y"),
                "ANBIMA × UST 10a"))
        else:
            linhas.append(self._linha(
                "Diferencial BR–EUA 10a (não é EMBI+/CDS)", AUSENTE, FORA,
                AUSENTE, "ANBIMA × UST 10a"))
        secoes.append({"titulo": "Setor externo", "linhas": linhas})

        linhas = [{
            "rotulo": linha["label"], "valor": linha["value"],
            "delta": linha["ruler"], "referencia": "", "fonte": "cálculo próprio",
        } for linha in abertura.real_rate_ruler(self.raiz, self.approved, data)]
        if self.ok(term.SRC_FOCUS):
            for texto in abertura.focus_openings(self.raiz):
                linhas.append(self._linha("Focus — aberturas/horizonte",
                                          texto, "", "", "BCB/Focus"))
        secoes.append({"titulo": "Juros reais e expectativas",
                       "linhas": linhas})
        return {"secoes": secoes}

    # ---------------------------------------------------------- Alocação
    def _preco_classe(self, classe, precos):
        texto = _sem_acento(classe)
        if "pos" in texto:
            chaves = ["cdi a.a.", "selic"]
        elif "prefix" in texto:
            chaves = ["anbima 10a", "pre", "prefix"]
        elif "ipca" in texto:
            return "— sem preço na base (taxas no Tesouro)"
        elif "bolsa" in texto:
            chaves = ["ibovespa"]
        elif "dolar" in texto or "exterior" in texto:
            chaves = ["ptax", "ust 10a", "vix"]
        else:
            return "— sem preço na base"
        for chave in chaves:
            for rotulo, item in precos.items():
                if chave in rotulo:
                    return f"{item['label']} {item['value']}"
        return "— sem preço na base aprovada"

    def alocacao(self, data, allocation):
        term, paineis = self.m["term"], self.m["paineis"]
        precos = {str(i["label"]).lower(): i
                  for i in term.ticker_items(self.raiz, self.approved)}
        matriz = [{
            "classe": item["asset_class"],
            "leitura": item["stance"],
            "preco": self._preco_classe(item["asset_class"], precos),
            "evidencia": item.get("evidence") or item.get("rationale") or AUSENTE,
            "gatilho": item.get("watch") or AUSENTE,
        } for item in allocation]

        def retorno_12m(frame):
            if frame is None or frame.empty or len(frame) < 2:
                return None, None
            last = frame.iloc[-1]
            alvo = self.pd.Timestamp(last["data"]) - self.pd.DateOffset(months=12)
            antigos = frame[frame["data"] <= alvo]
            if antigos.empty or float(antigos.iloc[-1]["valor"]) == 0:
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
                 "Ibovespa (preço, sem dividendos)", "B3/IpeaData"),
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
            retornos.append(("CDI real 12m (CDI × IPCA, Fisher)",
                             paineis.real_rate_fisher(
                                 acumulado["valor"], ipca_valor),
                             "cálculo próprio"))
        retornos.sort(key=lambda item: item[1], reverse=True)

        tesouro, tesouro_todos, tesouro_ref = self._tesouro()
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
                "tipo": {"pos": "ágio s/ Selic", "pre": "prefixada",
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
                   if v["years"] == 5), None)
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
            "prefixado_5a": "Curva ANBIMA 5a; taxa travada se carregar, "
                            "marcação a mercado oscila."
                            if v5 else FORA,
            "ipca_mais_5a": "Taxa real ANBIMA 5a; compor com o IPCA Focus "
                            "do próximo ano (expectativa)."
                            if v5 and v5.get("real") is not None else FORA,
            "ipca_12m": "Inflação acumulada passada (IBGE), p/ comparar.",
            "bruto": "Bruto, antes de IR regressivo, custódia e taxas; "
                     "cenário, não promessa.",
        }
        return simulador, detalhe

    def noticias(self):
        term = self.m["term"]
        if not self.ok(term.SRC_NOTICIAS):
            self.ausente("noticias", FORA)
            return []
        try:
            raw = term.read_csv(self.raiz, "data/noticias/noticias.csv")
            curated = self.m["conteudo_curadoria"].prepare_editorial_news(
                raw, today=self.pd.Timestamp(self.agora.replace(tzinfo=None)), days=7)
            selected = self.m["conteudo_curadoria"].select_editorial_highlights(
                curated, limit=16)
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
        items.sort(key=lambda i: str(i["scope"]).lower() != "brasil")
        if not items:
            self.ausente("noticias",
                         "nenhuma manchete real nos últimos 7 dias na base")
            return []
        out = []
        for item in items[:8]:
            resumo = str(item.get("summary") or "").strip()
            if len(resumo) > 180:
                resumo = resumo[:177].rstrip() + "…"
            why = str(item["why_it_matters"] or "")
            if why.startswith(("Pode mudar a trajetória", "Pode alterar a leitura",
                               "Afeta renda", "Testa a desinflação",
                               "Mexe com o custo")):
                why = ""  # template genérico não é análise
            out.append({
                "titulo": str(item["title"]), "fonte": str(item["source"]),
                "data": str(item["date"]), "tema": str(item["theme"]),
                "resumo": resumo, "url": str(item["link"] or ""),
                "escopo": str(item["scope"]), "por_que_importa": why,
            })
        return out

    # ------------------------------------------------------------- montar
    def exportar(self) -> dict:
        auditoria = self.auditoria()
        data = self.retrato()
        allocation = self.m["investment_lens"].build_allocation_view(data)
        agenda, agenda_rotulo = self.agenda(data)
        overnight, overnight_leitura = self.overnight()
        term = self.m["term"]
        return {
            "gerado_em": self.agora.isoformat(timespec="seconds"),
            "auditoria": auditoria,
            "veredito": self.veredito(data, allocation),
            "mudou": self.mudou(),
            "agenda": agenda,
            "overnight": overnight,
            "overnight_leitura": overnight_leitura,
            "indicadores": self.indicadores(),
            "curva": self.curva(),
            "focus": self.focus(),
            "conversa": self.conversa(data, agenda_rotulo, overnight_leitura),
            "brasil": self.brasil(data),
            "alocacao": self.alocacao(data, allocation),
            "noticias": self.noticias(),
            "ticker": [{
                "rotulo": i["label"], "valor": i["value"], "delta": i["delta"],
            } for i in term.ticker_items(self.raiz, self.approved)],
            "ausencias": self.ausencias,
            "notas": [
                "Fechamento/snapshot com data e fonte; sem tempo real.",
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
    saida.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(dados, ensure_ascii=False, indent=1) + "\n"
    temporario = saida.with_suffix(".json.tmp")
    temporario.write_text(texto, encoding="utf-8")
    temporario.replace(saida)  # escrita atômica: nunca JSON pela metade
    aud = dados["auditoria"]
    print(f"{saida}: {len(texto.encode('utf-8'))} bytes · "
          f"auditoria {aud['ok']}/{aud['total']} ok, "
          f"{aud['atencao']} atenção, {aud['erros']} erros · "
          f"{len(dados['ausencias'])} ausência(s) declarada(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
