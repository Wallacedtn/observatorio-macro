"""Monitoramento leve da publicação do Observatório Macro.

O script usa apenas a biblioteca padrão do Python. Ele confirma que o último
relatório de dados continua válido e que o aplicativo público responde. A
rotina é executada pelo GitHub Actions e pode ser usada localmente.
"""

from __future__ import annotations

import argparse
import json
import time
from http.cookiejar import CookieJar
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.request import HTTPCookieProcessor, Request, build_opener
from zoneinfo import ZoneInfo


BASE_DIR = Path(__file__).resolve().parent
DATA_STATUS_PATH = BASE_DIR / "data" / "status_painel.json"
DEFAULT_OUTPUT_PATH = BASE_DIR / "artifacts" / "status_publicacao.json"
DEFAULT_APP_URL = "https://observatorio-macro.streamlit.app/"
LOCAL_TZ = ZoneInfo("America/Sao_Paulo")


@dataclass(frozen=True)
class CheckResult:
    nome: str
    estado: str
    mensagem: str
    detalhes: dict[str, object]


def _result(nome: str, estado: str, mensagem: str, **detalhes: object) -> CheckResult:
    return CheckResult(nome=nome, estado=estado, mensagem=mensagem, detalhes=detalhes)


def _parse_datetime(value: object) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=LOCAL_TZ)
    return parsed.astimezone(LOCAL_TZ)


def _default_http_opener() -> Callable[..., object]:
    """Cria uma sessão HTTP que preserva cookies entre redirecionamentos."""

    return build_opener(HTTPCookieProcessor(CookieJar())).open


def check_data_status(
    path: Path = DATA_STATUS_PATH,
    *,
    now: datetime | None = None,
    max_age_hours: float = 120.0,
    minimum_sources: int = 20,
) -> CheckResult:
    """Valida o relatório produzido por ``verificar_dados.py``."""

    path = Path(path)
    if not path.exists():
        return _result("Relatório dos dados", "erro", "status_painel.json não foi encontrado")

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        generated = _parse_datetime(payload["gerado_em"])
    except Exception as exc:
        return _result("Relatório dos dados", "erro", f"relatório inválido: {exc}")

    reference = (now or datetime.now(LOCAL_TZ)).astimezone(LOCAL_TZ)
    age_hours = (reference - generated).total_seconds() / 3600.0
    if age_hours < -3:
        return _result(
            "Relatório dos dados",
            "erro",
            "o horário da auditoria está no futuro",
            gerado_em=generated.isoformat(timespec="seconds"),
        )
    if age_hours > max_age_hours:
        return _result(
            "Relatório dos dados",
            "erro",
            f"auditoria sem renovação há {age_hours / 24:.1f} dias",
            gerado_em=generated.isoformat(timespec="seconds"),
            idade_horas=round(age_hours, 1),
        )

    sources = list(payload.get("fontes") or [])
    summary = payload.get("resumo") or {}
    critical_errors = int(summary.get("erro") or 0)
    if len(sources) < minimum_sources:
        return _result(
            "Relatório dos dados",
            "erro",
            f"cobertura insuficiente: {len(sources)} fontes auditadas",
            fontes=len(sources),
        )
    if payload.get("ok") is not True or critical_errors:
        return _result(
            "Relatório dos dados",
            "erro",
            f"a auditoria registrou {critical_errors} erro(s) bloqueante(s)",
            resumo=summary,
        )

    attention = int(summary.get("atencao") or 0)
    state = "atencao" if attention else "ok"
    message = (
        f"dados aprovados; {attention} fonte(s) opcional(is) fora da leitura"
        if attention
        else "dados aprovados e dentro das cadências esperadas"
    )
    return _result(
        "Relatório dos dados",
        state,
        message,
        gerado_em=generated.isoformat(timespec="seconds"),
        idade_horas=round(max(age_hours, 0.0), 1),
        fontes=len(sources),
        resumo=summary,
    )


def check_http_endpoint(
    nome: str,
    url: str,
    *,
    expected_text: str | None = None,
    attempts: int = 5,
    timeout_seconds: int = 20,
    wait_seconds: float = 8.0,
    opener: Callable[..., object] | None = None,
    sleeper: Callable[[float], None] = time.sleep,
) -> CheckResult:
    """Consulta um endpoint com repetição para tolerar o despertar do Streamlit."""

    # O Streamlit Community Cloud pode definir um cookie de afinidade antes de
    # redirecionar para a instância do aplicativo. Sem um cookie jar, urllib
    # repete o redirecionamento 303 até interromper por loop infinito.
    open_url = opener or _default_http_opener()
    errors: list[str] = []
    for attempt in range(1, max(1, attempts) + 1):
        try:
            request = Request(
                url,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/126.0.0.0 Safari/537.36 "
                        "Observatorio-Macro-Monitor/1.0"
                    ),
                    "Accept": "text/html,application/json,text/plain;q=0.9,*/*;q=0.8",
                    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.7",
                },
            )
            with open_url(request, timeout=timeout_seconds) as response:
                status = int(getattr(response, "status", response.getcode()))
                body = response.read(64_000).decode("utf-8", errors="replace")
            if status != 200:
                raise RuntimeError(f"HTTP {status}")
            if expected_text and expected_text.casefold() not in body.casefold():
                raise RuntimeError("resposta não contém o marcador esperado")
            return _result(
                nome,
                "ok",
                "endpoint respondeu corretamente",
                url=url,
                tentativas=attempt,
                http_status=status,
            )
        except Exception as exc:
            errors.append(str(exc))
            if attempt < max(1, attempts):
                sleeper(wait_seconds)

    return _result(
        nome,
        "erro",
        f"endpoint indisponível após {max(1, attempts)} tentativa(s)",
        url=url,
        erros=errors[-3:],
    )


def audit_publication(
    *,
    status_path: Path = DATA_STATUS_PATH,
    app_url: str = DEFAULT_APP_URL,
    health_url: str | None = None,
    upstream_conclusion: str | None = None,
    now: datetime | None = None,
    opener: Callable[..., object] | None = None,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict[str, object]:
    checks: list[CheckResult] = []
    conclusion = str(upstream_conclusion or "").strip().lower()
    if conclusion and conclusion != "success":
        checks.append(
            _result(
                "Automação de origem",
                "erro",
                f"a rotina anterior terminou como {conclusion}",
                conclusao=conclusion,
            )
        )

    checks.append(check_data_status(status_path, now=now))
    health = health_url or app_url.rstrip("/") + "/_stcore/health"
    checks.append(
        check_http_endpoint(
            "Saúde do Streamlit",
            health,
            expected_text="ok",
            opener=opener,
            sleeper=sleeper,
        )
    )
    checks.append(
        check_http_endpoint(
            "Página pública",
            app_url,
            opener=opener,
            sleeper=sleeper,
        )
    )

    states = [check.estado for check in checks]
    status = "erro" if "erro" in states else "atencao" if "atencao" in states else "ok"
    generated_at = (now or datetime.now(LOCAL_TZ)).astimezone(LOCAL_TZ)
    return {
        "ok": status != "erro",
        "status": status,
        "gerado_em": generated_at.isoformat(timespec="seconds"),
        "aplicativo": app_url,
        "verificacoes": [asdict(check) for check in checks],
    }


def write_report(payload: dict[str, object], path: Path = DEFAULT_OUTPUT_PATH) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Monitora os dados e a publicação do Observatório Macro.")
    parser.add_argument("--status-path", type=Path, default=DATA_STATUS_PATH)
    parser.add_argument("--app-url", default=DEFAULT_APP_URL)
    parser.add_argument("--health-url")
    parser.add_argument("--upstream-conclusion", default="")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--strict", action="store_true", help="retorna erro quando a publicação não estiver saudável")
    args = parser.parse_args()

    payload = audit_publication(
        status_path=args.status_path,
        app_url=args.app_url,
        health_url=args.health_url,
        upstream_conclusion=args.upstream_conclusion,
    )
    output = write_report(payload, args.output)

    print("Monitoramento do Observatório Macro")
    for check in payload["verificacoes"]:
        marker = {"ok": "OK", "atencao": "ATENÇÃO", "erro": "ERRO"}[check["estado"]]
        print(f"[{marker}] {check['nome']}: {check['mensagem']}")
        errors = (check.get("detalhes") or {}).get("erros") or []
        if errors:
            print(f"  Último erro: {errors[-1]}")
    print(f"Resultado: {payload['status']}")
    print(f"Relatório: {output}")
    return 1 if args.strict and not payload["ok"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

