"""Auditoria de integridade e atualidade das bases publicadas pelo painel."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

import pandas as pd
from escrita_atomica import salvar_json_atomico


BASE_DIR = Path(__file__).resolve().parent
STATUS_PATH = BASE_DIR / "data" / "status_painel.json"
LOCAL_TZ = ZoneInfo("America/Sao_Paulo")


@dataclass(frozen=True)
class DatasetSpec:
    nome: str
    arquivo: str
    colunas_data: tuple[str, ...]
    aviso_dias: int
    erro_dias: int
    minimo_linhas: int = 2
    formato_data: str | None = None
    bloqueante: bool = True
    dias_uteis: bool = False
    mercado: str | None = None


DATASETS: tuple[DatasetSpec, ...] = (
    DatasetSpec("Selic", "data/curto_prazo/selic_meta_aa.csv", ("data",), 4, 10, 100),
    DatasetSpec("CDI", "data/curto_prazo/cdi_diario.csv", ("data",), 1, 5, 100, dias_uteis=True),
    DatasetSpec("PTAX", "data/curto_prazo/ptax_venda.csv", ("data",), 1, 5, 100, dias_uteis=True),
    DatasetSpec("Ibovespa", "data/curto_prazo/ibovespa_ipea.csv", ("data",), 1, 5, 100, dias_uteis=True),
    DatasetSpec(
        "Curvas ANBIMA",
        "data/curvas_tesouro/curvas_anbima/curvas_anbima_full.csv",
        ("data_curva",),
        1,
        5,
        20,
        dias_uteis=True,
    ),
    DatasetSpec(
        "Diferencial de juros BR–EUA",
        "data/curto_prazo/risco_brasil_spread_10y.csv",
        ("data",),
        1,
        5,
        30,
        bloqueante=False,
        dias_uteis=True,
    ),
    DatasetSpec(
        "Tesouro Direto",
        "data/curvas_tesouro/tesouro_direto/tesouro_direto_bruto.csv",
        ("Data Base",),
        1,
        5,
        100,
        dias_uteis=True,
    ),
    DatasetSpec(
        "Mercados globais",
        "data/mundo/mercados_globais.csv",
        (
            "sp500_data_ref",
            "vix_data_ref",
            "ust_10y_data_ref",
            "wti_data_ref",
            "ouro_data_ref",
        ),
        1,
        5,
        30,
        bloqueante=False,
        dias_uteis=True,
    ),
    DatasetSpec(
        "Focus",
        "data/expectativas/focus_expectativas_anuais.csv",
        ("Data",),
        10,
        17,
        100,
    ),
    DatasetSpec("IPCA", "data/precos/ipca_mensal_ibge.csv", ("data",), 75, 120, 24),
    # Contribuição por grupo (SIDRA 7060): mesma cadência do IPCA,
    # não bloqueante — sem ela a seção de preços perde só a
    # composição, nunca o número do mês. 130 linhas = 13 meses ×
    # (9 grupos + índice geral); mínimo 90 tolera janela menor.
    DatasetSpec(
        "IPCA por grupo",
        "data/precos/ipca_grupos_ibge.csv",
        ("data",),
        75,
        120,
        90,
        bloqueante=False,
    ),
    DatasetSpec("IBC-Br", "data/atividade/ibcbr.csv", ("data",), 115, 155, 24),
    DatasetSpec("PIB trimestral", "data/atividade/pib_trimestral.csv", ("data",), 190, 250, 8),
    DatasetSpec("Indústria", "data/atividade/pim_pf.csv", ("data",), 115, 155, 24),
    DatasetSpec("Serviços", "data/atividade/pms.csv", ("data",), 115, 155, 24),
    DatasetSpec("Varejo", "data/atividade/pmc.csv", ("data",), 115, 155, 24),
    DatasetSpec(
        "Crédito BCB",
        "data/credito/saldo_carteira_total.csv",
        ("data",),
        105,
        145,
        24,
    ),
    DatasetSpec(
        "Emprego formal",
        "data/mercado_trabalho/caged_saldo_brasil.csv",
        ("data", "VALDATA"),
        105,
        145,
        24,
    ),
    DatasetSpec(
        "Desemprego",
        "data/mercado_trabalho/pnad_desemprego.csv",
        ("periodo_codigo",),
        105,
        145,
        24,
        "%Y%m",
    ),
    DatasetSpec(
        "Confiança FGV",
        "data/sondagens_fgv/sondagens_fgv_consolidado.csv",
        ("mes_ref",),
        90,
        135,
        24,
    ),
    DatasetSpec("Notícias", "data/noticias/noticias.csv", ("data",), 3, 8, 20),
    # Bases novas (núcleos/difusão e externo SGS): não bloqueantes — até a
    # primeira coleta do job, o painel declara a ausência em vez de travar
    # o site inteiro; depois, defasagem vira atenção, nunca número velho.
    DatasetSpec(
        "Núcleos e difusão IPCA",
        "data/precos/ipca_difusao.csv",
        ("data",),
        75,
        120,
        24,
        bloqueante=False,
    ),
    # DPF: estoque do mês M só sai no RMD do fim de M+1 (out/2026
    # divulgado em 30/11/2026) e o seguinte no fim de M+2 — da
    # referência (dia 1º de M) até a véspera da próxima divulgação
    # são ~90 dias. Aviso de 75 derrubava a última divulgação
    # oficial pra "atenção" e tirava o estoque da leitura todo mês
    # (82 dias em 22/12/2026, com novembro ainda não divulgado).
    # 95 = próxima divulgação + folga de coleta; 120 = ciclo
    # inteiro perdido, aí oculta.
    DatasetSpec(
        "Dívida Pública Federal (estoque)",
        "data/fiscal/divida_publica_federal_tri.csv",
        ("data",),
        95,
        120,
        24,
        bloqueante=False,
    ),
    DatasetSpec(
        "Setor externo BCB",
        "data/setor_externo/transacoes_correntes_usd.csv",
        ("data",),
        75,
        120,
        24,
        bloqueante=False,
    ),
    # Bases novas de 23/12/2026 (dados_faltantes_coletores.py), cada
    # uma com aprovação própria: minério/DXY não ficam reféns do
    # gate de Mercados globais, DI/IFIX idem. Não bloqueantes:
    # defasagem vira atenção e a linha some da leitura (frescor de
    # 3 dias úteis no overnight/fechamento BR), nunca número velho.
    DatasetSpec(
        "Minério de ferro (futuro CME)",
        "data/mundo/minerio_ferro_diario.csv",
        ("data",),
        1,
        5,
        100,
        bloqueante=False,
        dias_uteis=True,
    ),
    DatasetSpec(
        "DXY (dólar global)",
        "data/mundo/dxy_diario.csv",
        ("data",),
        1,
        5,
        100,
        bloqueante=False,
        dias_uteis=True,
    ),
    DatasetSpec(
        "DI futuro janeiro (B3)",
        "data/curto_prazo/di_futuro_janeiro.csv",
        ("data",),
        1,
        5,
        20,
        bloqueante=False,
        dias_uteis=True,
    ),
    # IFIX acumula snapshot (fonte sem histórico): começa com 1
    # linha e cresce 1/dia; mínimo maior reprovaria a base nova.
    DatasetSpec(
        "IFIX",
        "data/curto_prazo/ifix_diario.csv",
        ("data",),
        1,
        5,
        1,
        bloqueante=False,
        dias_uteis=True,
    ),
)

# Mercado de pregão por base diária (feriados_mercado): idade conta
# pregão confirmado, não dia útil genérico — 23/12 lido em 28/12 é
# 1 pregão na B3, não atraso de 3 dias úteis.
_MERCADO_POR_NOME = {
    "CDI": "BR_B3", "PTAX": "BR_B3", "Ibovespa": "BR_B3",
    "Curvas ANBIMA": "BR_ANBIMA", "Tesouro Direto": "BR_B3",
    "Diferencial de juros BR–EUA": "US_NYSE",
    "Mercados globais": "US_NYSE",
    "Minério de ferro (futuro CME)": "US_NYSE",
    "DXY (dólar global)": "US_NYSE",
    "DI futuro janeiro (B3)": "BR_B3", "IFIX": "BR_B3",
}
DATASETS = tuple(
    DatasetSpec(**{**spec.__dict__,
                   "mercado": spec.mercado or _MERCADO_POR_NOME.get(spec.nome)})
    for spec in DATASETS)


def _read_csv(path: Path) -> pd.DataFrame:
    last_error: Exception | None = None
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(path, encoding=encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    if last_error is not None:
        raise last_error
    return pd.read_csv(path)


def _parse_dates(values: pd.Series, date_format: str | None = None) -> pd.Series:
    cleaned = values.astype("string").str.strip()
    if date_format:
        parsed = pd.to_datetime(cleaned, format=date_format, errors="coerce", utc=True)
    else:
        parsed = pd.to_datetime(cleaned, format="mixed", dayfirst=True, errors="coerce", utc=True)
    return parsed.dt.tz_convert(None)


def _result(nome: str, arquivo: str, estado: str, mensagem: str, **extra: object) -> dict:
    return {
        "nome": nome,
        "arquivo": arquivo,
        "estado": estado,
        "mensagem": mensagem,
        **extra,
    }


def check_dataset(spec: DatasetSpec, base_dir: Path, today: pd.Timestamp) -> dict:
    path = base_dir / spec.arquivo
    ausente_estado = "erro" if spec.bloqueante else "atencao"
    if not path.exists():
        return _result(spec.nome, spec.arquivo, ausente_estado, "arquivo ausente")
    if path.stat().st_size == 0:
        return _result(spec.nome, spec.arquivo, ausente_estado, "arquivo vazio")

    try:
        frame = _read_csv(path)
    except Exception as exc:
        return _result(spec.nome, spec.arquivo, ausente_estado, f"não foi possível ler o arquivo: {exc}")

    if len(frame) < spec.minimo_linhas:
        return _result(
            spec.nome,
            spec.arquivo,
            ausente_estado,
            f"apenas {len(frame)} linhas; mínimo esperado: {spec.minimo_linhas}",
            linhas=len(frame),
        )

    columns = [name for name in spec.colunas_data if name in frame.columns]
    if not columns:
        expected = ", ".join(spec.colunas_data)
        return _result(spec.nome, spec.arquivo, "erro", f"coluna de data ausente ({expected})")

    dates = pd.concat(
        [_parse_dates(frame[column], spec.formato_data) for column in columns],
        ignore_index=True,
    ).dropna()
    if dates.empty:
        return _result(spec.nome, spec.arquivo, "erro", "nenhuma data válida encontrada")

    latest = pd.Timestamp(dates.max()).normalize()
    if spec.dias_uteis and latest <= today:
        # Base diária: idade em pregões do mercado da base (feriado
        # confirmado não é atraso). Sem cobertura do calendário,
        # busday seg–sex como reserva declarada no resultado.
        age_days = None
        if spec.mercado:
            try:
                import feriados_mercado
                age_days = feriados_mercado.dias_pregao_entre(
                    latest.date(), today.date(), spec.mercado,
                    path=base_dir / "data/calendario/feriados_mercado.json")
            except Exception:
                age_days = None
        if age_days is None:
            import numpy as _np
            age_days = int(_np.busday_count(latest.date(), today.date()))
    else:
        age_days = int((today - latest).days)
    if age_days < -2:
        return _result(
            spec.nome,
            spec.arquivo,
            "erro",
            "data mais recente está no futuro",
            referencia=latest.date().isoformat(),
            linhas=len(frame),
        )
    if age_days > spec.erro_dias:
        if spec.bloqueante:
            state = "erro"
            message = f"defasagem crítica: {age_days} dias"
        else:
            state = "atencao"
            message = f"fonte indisponível; indicador ocultado ({age_days} dias)"
    elif age_days > spec.aviso_dias:
        state = "atencao"
        message = f"verificar defasagem: {age_days} dias"
    else:
        state = "ok"
        message = "dentro da janela esperada"

    return _result(
        spec.nome,
        spec.arquivo,
        state,
        message,
        referencia=latest.date().isoformat(),
        idade_dias=age_days,
        linhas=len(frame),
        mercado=spec.mercado,
    )


# Mesma régua de agenda_releases._ESSENCIAIS_BR: agenda parcial (só
# EUA/Europa, ou BR sem IPCA/IPCA-15/Copom futuro) não é aprovada,
# por mais eventos que tenha nos próximos 30 dias.
_ESSENCIAIS_BR = (
    ("IBGE", "IBGE: IPCA/IPCA-15",
     ("ipca", "preços ao consumidor amplo",
      "precos ao consumidor amplo"), 60),
    ("BCB", "BCB: Copom", ("copom",), 90),
)


def _faltam_essenciais_br(frame: pd.DataFrame, dates: pd.Series,
                          today: pd.Timestamp) -> list[str]:
    if not {"evento", "fonte"} <= set(frame.columns):
        return [rotulo for _, rotulo, _, _ in _ESSENCIAIS_BR]
    eventos = frame["evento"].fillna("").astype(str).str.lower()
    fontes = frame["fonte"].fillna("").astype(str)
    faltam = []
    for fonte, rotulo, termos, horizonte in _ESSENCIAIS_BR:
        casa = eventos.str.contains(
            "|".join(termos), regex=True)
        if fonte == "IBGE":  # IPCA-E não é o IPCA da grade
            casa &= ~eventos.str.contains(r"ipca-e|especial", regex=True)
        tem = bool(((fontes == fonte) & casa
                    & dates.between(
                        today, today + pd.Timedelta(days=horizonte),
                        inclusive="both")).any())
        if not tem:
            faltam.append(rotulo)
    return faltam


def check_agenda(base_dir: Path, today: pd.Timestamp) -> dict:
    relative = "data/agenda/agenda_releases.csv"
    path = base_dir / relative
    if not path.exists():
        return _result("Agenda macro", relative, "erro", "arquivo ausente")
    try:
        frame = _read_csv(path)
        dates = _parse_dates(frame["data"])
    except Exception as exc:
        return _result("Agenda macro", relative, "erro", f"agenda inválida: {exc}")

    end = today + pd.Timedelta(days=30)
    upcoming = frame.loc[dates.between(today, end, inclusive="both")].copy()
    if len(upcoming) < 5:
        return _result(
            "Agenda macro",
            relative,
            "erro",
            f"cobertura insuficiente nos próximos 30 dias: {len(upcoming)} eventos",
            eventos_30d=len(upcoming),
        )

    faltam = _faltam_essenciais_br(frame, dates, today)
    if faltam:
        return _result(
            "Agenda macro",
            relative,
            "erro",
            "agenda parcial: sem evento brasileiro essencial futuro ("
            + ", ".join(faltam) + ")",
            eventos_30d=len(upcoming),
            faltam_essenciais_br=faltam,
        )

    status_path = base_dir / "data/agenda/status_agenda_releases.json"
    try:
        payload = json.loads(status_path.read_text(encoding="utf-8"))
        generated = pd.Timestamp(payload["gerado_em"]).normalize()
        # Idade do status em pregões B3: agenda auditada em 23/12 e
        # lida em 28/12 não envelheceu 5 dias de mercado (24/25 sem
        # sessão). Sem cobertura, dias corridos como reserva.
        try:
            import feriados_mercado
            status_age = feriados_mercado.dias_pregao_entre(
                generated.date(), today.date(), "BR_B3",
                path=base_dir / "data/calendario/feriados_mercado.json")
        except Exception:
            status_age = None
        if status_age is None:
            status_age = int((today - generated).days)
    except Exception as exc:
        return _result("Agenda macro", relative, "erro", f"status da agenda inválido: {exc}")

    # Status que confessa parcial/ausente não aprova, mesmo com ok=true
    # legado; status sem "ok" (fixture antiga) segue julgado pela idade.
    fontes_status = payload.get("fontes") or {}
    ausentes = [f for f in ("IBGE", "BCB")
                if fontes_status.get(f"{f}_ausente")]
    if payload.get("ok") is False or ausentes:
        return _result(
            "Agenda macro",
            relative,
            "erro",
            "status da agenda não aprova a coleta "
            f"(ok={payload.get('ok')}, ausentes={ausentes})",
            eventos_30d=len(upcoming),
            auditada_em=generated.date().isoformat(),
        )

    if status_age > 7:
        state = "erro"
        message = f"agenda não auditada há {status_age} pregões"
    elif status_age > 3:
        state = "atencao"
        message = f"agenda não auditada há {status_age} pregões"
    else:
        state = "ok"
        message = "cobertura futura confirmada"

    regions = sorted(set(upcoming.get("regiao", pd.Series(dtype="string")).dropna().astype(str)))
    return _result(
        "Agenda macro",
        relative,
        state,
        message,
        eventos_30d=len(upcoming),
        regioes=regions,
        auditada_em=generated.date().isoformat(),
    )


def audit_datasets(
    base_dir: Path = BASE_DIR,
    today: pd.Timestamp | None = None,
    specs: Iterable[DatasetSpec] = DATASETS,
) -> dict:
    reference = pd.Timestamp(today if today is not None else datetime.now(LOCAL_TZ)).normalize().tz_localize(None)
    results = [check_dataset(spec, base_dir, reference) for spec in specs]
    results.append(check_agenda(base_dir, reference))

    counts = {state: sum(item["estado"] == state for item in results) for state in ("ok", "atencao", "erro")}
    status = "erro" if counts["erro"] else "atencao" if counts["atencao"] else "ok"
    return {
        "ok": counts["erro"] == 0,
        "status": status,
        "gerado_em": datetime.now(LOCAL_TZ).isoformat(timespec="seconds"),
        "resumo": counts,
        "fontes": results,
    }


def write_status(payload: dict, path: Path = STATUS_PATH) -> Path:
    salvar_json_atomico(path, payload, ensure_ascii=False, indent=2, sufixo="\n")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Valida as bases publicadas pelo Observatório Macro.")
    parser.add_argument("--strict", action="store_true", help="retorna erro quando houver qualquer fonte fora de ok (atenção inclusive)")
    parser.add_argument("--today", help="data de referência YYYY-MM-DD (uso em testes e auditorias)")
    args = parser.parse_args()

    today = pd.Timestamp(args.today) if args.today else None
    payload = audit_datasets(today=today)
    output = write_status(payload)

    print("Auditoria das bases do Observatório Macro")
    for item in payload["fontes"]:
        marker = {"ok": "OK", "atencao": "ATENÇÃO", "erro": "ERRO"}[item["estado"]]
        print(f"[{marker}] {item['nome']}: {item['mensagem']}")
    summary = payload["resumo"]
    print(f"Resumo: {summary['ok']} ok, {summary['atencao']} atenção, {summary['erro']} erro(s)")
    print(f"Relatório: {output}")

    # Strict é strict: atenção também falha (sem --strict, só erro
    # bloqueante derruba, via payload["ok"]).
    if args.strict:
        return 0 if payload["status"] == "ok" else 1
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
