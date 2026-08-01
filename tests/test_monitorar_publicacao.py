import json
from datetime import datetime
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import URLError
from urllib.request import HTTPCookieProcessor
from zoneinfo import ZoneInfo

import monitorar_publicacao as monitor
from monitorar_publicacao import audit_publication, check_data_status, check_http_endpoint, write_report


LOCAL_TZ = ZoneInfo("America/Sao_Paulo")


class FakeResponse:
    def __init__(self, body: str = "ok", status: int = 200):
        self.body = body.encode("utf-8")
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def getcode(self):
        return self.status

    def read(self, _limit: int):
        return self.body


def _status_file(tmp_path: Path, *, generated_at: str, attention: int = 0, errors: int = 0) -> Path:
    path = tmp_path / "status_painel.json"
    sources = [{"nome": f"Fonte {index}", "estado": "ok"} for index in range(22)]
    payload = {
        "ok": errors == 0,
        "status": "erro" if errors else "atencao" if attention else "ok",
        "gerado_em": generated_at,
        "resumo": {"ok": 22 - attention - errors, "atencao": attention, "erro": errors},
        "fontes": sources,
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_status_recente_aceita_fontes_opcionais_fora_da_leitura(tmp_path):
    path = _status_file(tmp_path, generated_at="2026-07-31T19:00:00-03:00", attention=3)

    result = check_data_status(
        path,
        now=datetime(2026, 7, 31, 20, 0, tzinfo=LOCAL_TZ),
    )

    assert result.estado == "atencao"
    assert "3 fonte(s)" in result.mensagem


def test_status_envelhecido_bloqueia_monitoramento(tmp_path):
    path = _status_file(tmp_path, generated_at="2026-07-20T19:00:00-03:00")

    result = check_data_status(
        path,
        now=datetime(2026, 7, 31, 20, 0, tzinfo=LOCAL_TZ),
    )

    assert result.estado == "erro"
    assert "sem renovação" in result.mensagem


def test_endpoint_repete_apos_falha_temporaria():
    calls = []
    user_agents = []

    def opener(request, timeout):
        calls.append(timeout)
        user_agents.append(request.get_header("User-agent"))
        if len(calls) == 1:
            raise URLError("aplicativo despertando")
        return FakeResponse("ok")

    result = check_http_endpoint(
        "Saúde",
        "https://exemplo.test/health",
        expected_text="ok",
        attempts=3,
        opener=opener,
        sleeper=lambda _seconds: None,
    )

    assert result.estado == "ok"
    assert result.detalhes["tentativas"] == 2
    assert all("Mozilla/5.0" in value for value in user_agents)


def test_endpoint_padrao_preserva_cookies_em_redirecionamentos(monkeypatch):
    processors = []

    class FakeClient:
        def open(self, _request, timeout):
            assert timeout == 20
            return FakeResponse("ok")

    def fake_build_opener(processor):
        processors.append(processor)
        return FakeClient()

    monkeypatch.setattr(monitor, "build_opener", fake_build_opener)

    result = monitor.check_http_endpoint(
        "Saúde",
        "https://exemplo.test/health",
        expected_text="ok",
        attempts=1,
    )

    assert result.estado == "ok"
    assert len(processors) == 1
    assert isinstance(processors[0], HTTPCookieProcessor)
    assert isinstance(processors[0].cookiejar, CookieJar)


def test_falha_da_rotina_anterior_reprova_publicacao(tmp_path):
    path = _status_file(tmp_path, generated_at="2026-07-31T19:00:00-03:00")

    payload = audit_publication(
        status_path=path,
        app_url="https://exemplo.test/",
        health_url="https://exemplo.test/health",
        upstream_conclusion="failure",
        now=datetime(2026, 7, 31, 20, 0, tzinfo=LOCAL_TZ),
        opener=lambda _request, timeout: FakeResponse("ok"),
        sleeper=lambda _seconds: None,
    )

    assert payload["ok"] is False
    assert payload["status"] == "erro"
    assert payload["verificacoes"][0]["nome"] == "Automação de origem"


def test_relatorio_e_gravado_em_portugues(tmp_path):
    path = write_report({"status": "atenção"}, tmp_path / "relatorio.json")

    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "atenção"


def test_workflow_monitora_mudancas_do_site():
    workflow = (
        Path(__file__).parents[1] / ".github" / "workflows" / "monitorar-publicacao.yml"
    ).read_text(encoding="utf-8")

    assert '- "*.py"' in workflow
    assert '- "css/**"' in workflow
    assert '- ".streamlit/**"' in workflow
    assert '- "requirements*.txt"' in workflow

