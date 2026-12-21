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


DATASETS: tuple[DatasetSpec, ...] = (
    DatasetSpec("Selic", "data/curto_prazo/selic_meta_aa.csv", ("data",), 4, 10, 100),
    DatasetSpec("CDI", "data/curto_prazo/cdi_diario.csv", ("data",), 4, 10, 100),
    DatasetSpec("PTAX", "data/curto_prazo/ptax_venda.csv", ("data",), 4, 10, 100),
    DatasetSpec("Ibovespa", "data/curto_prazo/ibovespa_ipea.csv", ("data",), 4, 10, 100),
    DatasetSpec(
        "Curvas ANBIMA",
        "data/curvas_tesouro/curvas_anbima/curvas_anbima_full.csv",
        ("data_curva",),
        4,
        10,
        20,
    ),
    DatasetSpec(
        "Diferencial de juros BR–EUA",
        "data/curto_prazo/risco_brasil_spread_10y.csv",
        ("data",),
        4,
        10,
        30,
        bloqueante=False,
    ),
    DatasetSpec(
        "Tesouro Direto",
        "data/curvas_tesouro/tesouro_direto/tesouro_direto_bruto.csv",
        ("Data Base",),
        4,
        10,
        100,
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
        4,
        10,
        30,
        bloqueante=False,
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
    DatasetSpec(
        "Dívida Pública Federal (estoque)",
        "data/fiscal/divida_publica_federal_tri.csv",
        ("data",),
        75,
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
)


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
    )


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

    status_path = base_dir / "data/agenda/status_agenda_releases.json"
    try:
        payload = json.loads(status_path.read_text(encoding="utf-8"))
        generated = pd.Timestamp(payload["gerado_em"]).normalize()
        status_age = int((today - generated).days)
    except Exception as exc:
        return _result("Agenda macro", relative, "erro", f"status da agenda inválido: {exc}")

    if status_age > 10:
        state = "erro"
        message = f"agenda não auditada há {status_age} dias"
    elif status_age > 4:
        state = "atencao"
        message = f"agenda não auditada há {status_age} dias"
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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Valida as bases publicadas pelo Observatório Macro.")
    parser.add_argument("--strict", action="store_true", help="retorna erro quando houver fonte crítica inválida")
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

    return 1 if args.strict and not payload["ok"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
