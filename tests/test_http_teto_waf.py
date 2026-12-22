"""WAF/rate-limit das APIs gov no CI (coleta #126, 22/12/2026).

17 coletores falharam no GitHub Actions (BCB inválido, IBGE 403,
Tesouro timeout) com os mesmos endpoints respondendo 200 fora do CI:
status transitório não era retentado e o UA era o padrão do requests.
"""
import requests

from http_teto import HEADERS_PADRAO, get_com_teto


class _Resp:
    encoding = "utf-8"
    url = "https://apisidra.ibge.gov.br/fake"

    def __init__(self, status, corpo=b"[]"):
        self.status_code = status
        self._corpo = corpo
        self.headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, chunk_size=16384):
        yield self._corpo


def test_403_transitorio_retenta_e_recupera():
    chamadas = []

    def fake_get(url, **kwargs):
        chamadas.append(kwargs.get("headers") or {})
        return _Resp(403, b"<html>blocked</html>") if len(chamadas) < 3 \
            else _Resp(200, b'[{"ok": 1}]')

    resp = get_com_teto("https://apisidra.ibge.gov.br/fake",
                        teto_total_s=5, tentativas=2, get=fake_get)
    assert resp.status_code == 200
    assert resp.json() == [{"ok": 1}]
    assert len(chamadas) == 3
    # UA identificado vai em toda tentativa, não o padrão do requests.
    assert all("ObservatorioMacro" in h.get("User-Agent", "")
               for h in chamadas)


def test_404_continua_sem_retry():
    chamadas = []

    def fake_get(url, **kwargs):
        chamadas.append(1)
        return _Resp(404, b"nao achei")

    resp = get_com_teto("https://x/fake", teto_total_s=5, tentativas=2,
                        get=fake_get)
    assert resp.status_code == 404
    assert len(chamadas) == 1


def test_erro_http_confessa_trecho_do_corpo():
    resp = get_com_teto(
        "https://api.bcb.gov.br/fake", teto_total_s=5, tentativas=1,
        get=lambda *a, **k: _Resp(503, b"<html>Service Unavailable</html>"))
    try:
        resp.raise_for_status()
        raise AssertionError("devia levantar")
    except requests.HTTPError as erro:
        assert "503" in str(erro)
        assert "Service Unavailable" in str(erro)


def test_headers_padrao_tem_ua_identificado():
    assert "python-requests" not in HEADERS_PADRAO["User-Agent"]
