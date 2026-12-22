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
DEFAULT_FRONT_URL = "https://wallacedtn.github.io/observatorio-macro/"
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
    # Frescor por horário BRT (22/12/2026): em dia útil, das 7h às
    # 19h, leitura com mais de 3h é automação atrasada — o monitor
    # das 03:35 deu success e o site abriu a manhã com leitura da
    # 01:03 e notícias de ontem, sem alerta. Fora dessa janela
    # (madrugada/fim de semana) vale o teto de max_age_hours, porque
    # não há rodada programada para cobrar.
    if reference.weekday() < 5 and 7 <= reference.hour < 19 \
            and age_hours > 3.0:
        return _result(
            "Relatório dos dados",
            "erro",
            f"automação atrasada em dia útil: leitura das "
            f"{generated:%H:%M} de {generated:%d/%m}, há "
            f"{age_hours:.1f}h sem renovação",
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

    # Notícia sem item de hoje em manhã de dia útil (rodadas das
    # 06:47/07:17/08:17 não rodaram em 22/12): alerta, não success
    # silencioso. Só cobra a partir das 9h, depois das três rodadas
    # da manhã; a referência vem da própria auditoria.
    if reference.weekday() < 5 and reference.hour >= 9:
        for fonte in sources:
            if str(fonte.get("nome") or "") != "Notícias":
                continue
            ref_bruta = str(fonte.get("referencia") or "")[:10]
            try:
                ref_dia = datetime.fromisoformat(ref_bruta).date()
            except ValueError:
                break
            if ref_dia < reference.date():
                return _result(
                    "Relatório dos dados",
                    "erro",
                    f"notícias sem item de hoje: mais recente de "
                    f"{ref_dia:%d/%m} em manhã de dia útil — "
                    f"rodadas de notícias atrasadas",
                    gerado_em=generated.isoformat(timespec="seconds"),
                    noticias_referencia=ref_bruta,
                )
            break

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


def check_front_publicado(
    front_url: str = DEFAULT_FRONT_URL,
    *,
    now: datetime | None = None,
    opener: Callable[..., object] | None = None,
) -> CheckResult:
    """Vigia o artefato público real: dados.json do Pages.

    O monitor antigo só olhava status local + Streamlit e deu sucesso
    com o front servindo leitura da madrugada (22/12). Aqui: busca
    dados.json com cache-bust, confere gerado_em e notícia de hoje
    em manhã de dia útil.
    """
    open_url = opener or _default_http_opener()
    reference = (now or datetime.now(LOCAL_TZ)).astimezone(LOCAL_TZ)
    url = front_url.rstrip("/") + "/dados.json?monitor=" + reference.strftime("%Y%m%d%H%M%S")
    try:
        request = Request(url, headers={"User-Agent": "Observatorio-Macro-Monitor/1.0",
                                        "Accept": "application/json",
                                        "Cache-Control": "no-cache"})
        with open_url(request, timeout=20) as response:
            status = int(getattr(response, "status", response.getcode()))
            body = response.read(2_000_000).decode("utf-8", errors="replace")
        if status != 200:
            raise RuntimeError(f"HTTP {status}")
        payload = json.loads(body)
        generated = _parse_datetime(payload["gerado_em"])
    except Exception as exc:
        return _result("Front público (dados.json)", "erro",
                       f"dados.json público indisponível ou inválido: {exc}", url=url)
    age_hours = (reference - generated).total_seconds() / 3600.0
    if age_hours < -0.25:
        return _result("Front público (dados.json)", "erro",
                       "leitura pública com hora no futuro",
                       gerado_em=generated.isoformat(timespec="seconds"))
    if reference.weekday() < 5 and 7 <= reference.hour < 19 and age_hours > 3.0:
        return _result("Front público (dados.json)", "erro",
                       f"front público atrasado: leitura das {generated:%H:%M} "
                       f"de {generated:%d/%m}, há {age_hours:.1f}h",
                       gerado_em=generated.isoformat(timespec="seconds"),
                       idade_horas=round(age_hours, 1))
    if reference.weekday() < 5 and reference.hour >= 9:
        datas = [str(n.get("data") or "") for n in payload.get("noticias") or []]
        if reference.strftime("%d/%m/%Y") not in datas:
            return _result("Front público (dados.json)", "erro",
                           "front público sem notícia de hoje em manhã de dia útil",
                           gerado_em=generated.isoformat(timespec="seconds"))
    return _result("Front público (dados.json)", "ok",
                   "leitura pública dentro da janela",
                   gerado_em=generated.isoformat(timespec="seconds"),
                   idade_horas=round(max(age_hours, 0.0), 1))


def audit_publication(
    *,
    status_path: Path = DATA_STATUS_PATH,
    app_url: str = DEFAULT_APP_URL,
    health_url: str | None = None,
    front_url: str | None = None,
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
    if front_url:
        checks.append(check_front_publicado(front_url, now=now, opener=opener))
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
    parser.add_argument("--front-url", default=DEFAULT_FRONT_URL)
    parser.add_argument("--sem-front", action="store_true")
    parser.add_argument("--upstream-conclusion", default="")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--strict", action="store_true", help="retorna erro quando a publicação não estiver totalmente ok (atenção inclusive)")
    args = parser.parse_args()

    payload = audit_publication(
        status_path=args.status_path,
        app_url=args.app_url,
        health_url=args.health_url,
        front_url=None if args.sem_front else args.front_url,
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
    if args.strict:
        return 0 if payload["status"] == "ok" else 1
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

