"""Automação não pode registrar sucesso falso quando um coletor falha.

Contrato: coletores independentes continuam rodando mesmo após uma falha,
mas o resultado final (retorno/exit code e status) lista as falhas e é erro.
"""

import json
from pathlib import Path

import pandas as pd

import atualiza_dados_pesados
import atualizar_conteudo

ROOT = Path(__file__).resolve().parents[1]


def _mock_pesados(monkeypatch, tmp_path, falhas=None):
    """Mocka todos os coletores de atualiza_dados_pesados (sem rede).

    ``falhas``: dict nome-do-atributo -> exceção (ou callable p/ falha seletiva).
    Retorna a lista de chamadas, na ordem em que aconteceram.
    """
    falhas = falhas or {}
    chamadas = []
    df = pd.DataFrame({"valor": [1.0]})
    ibc_csv = tmp_path / "ibcbr.csv"
    ibc_csv.write_text("data,valor\n2026-12-01,1.0\n", encoding="utf-8")

    retornos = {
        "atualizar_cache_curto_prazo": None,
        "atualizar_cache_focus": None,
        "atualizar_todas_as_curvas": None,
        "atualizar_historico_ibovespa": df,
        "atualizar_cache_tesouro_bruto": df,
        "atualizar_csv_balanca_comercial": None,
        "atualizar_divida_bruta_csv": df,
        "atualizar_resultado_primario_csv": df,
        "atualizar_pnad_desemprego_csv": df,
        "atualizar_caged_saldo_brasil_csv": df,
        "atualizar_ipca_mensal_csv": df,
        "atualizar_ipca15_mensal_csv": df,
        "importar_sondagens_fgv_csv_wide": None,
        "atualizar_fgv_indice": None,
        "rebuild_sondagens_fgv_consolidado": None,
        "atualizar_ibcbr_csv": str(ibc_csv),
        "atualizar_pim_csv": df,
        "atualizar_pms_csv": df,
        "atualizar_pmc_csv": df,
        "atualizar_pib_trimestral_csv": df,
        "atualizar_credito_bcb": {"serie": df},
        "atualizar_nucleos_externo": {"serie": df},
        "atualizar_divida_dpf": df,
        "atualizar_noticias_multifonte_csv": df,
        "atualizar_mercados_globais_csv": df,
        "atualizar_spread_10y": df,
        "atualizar_agenda_releases_csv": (
            tmp_path / "agenda.csv",
            tmp_path / "agenda_status.json",
        ),
        "validar_status_agenda_releases_ou_erro": None,
    }

    for nome, retorno in retornos.items():
        def _fake(*args, _nome=nome, _retorno=retorno, **kwargs):
            chamadas.append((_nome, args, kwargs))
            falha = falhas.get(_nome)
            if callable(falha):
                falha(*args, **kwargs)
            elif falha is not None:
                raise falha
            return _retorno

        monkeypatch.setattr(atualiza_dados_pesados, nome, _fake)
    return chamadas


def _nomes(chamadas):
    return [nome for nome, _args, _kwargs in chamadas]


def test_pesados_todos_ok_retorna_zero(monkeypatch, tmp_path, capsys):
    chamadas = _mock_pesados(monkeypatch, tmp_path)

    assert atualiza_dados_pesados.main() == 0

    saida = capsys.readouterr().out
    assert "Fim da atualização." in saida
    assert "COM FALHAS" not in saida
    # Agenda só é ✔ com status validado em modo strict.
    validar = [c for c in chamadas if c[0] == "validar_status_agenda_releases_ou_erro"]
    assert validar and validar[0][2].get("strict") is True


def test_pesados_falha_continua_independentes_e_retorna_um(
    monkeypatch, tmp_path, capsys
):
    chamadas = _mock_pesados(
        monkeypatch,
        tmp_path,
        falhas={
            "atualizar_cache_focus": RuntimeError("focus fora do ar"),
            "atualizar_historico_ibovespa": ValueError("ipea vazio"),
        },
    )

    assert atualiza_dados_pesados.main() == 1

    nomes = _nomes(chamadas)
    # Coletores posteriores às falhas rodaram mesmo assim, na ordem original.
    assert nomes.index("atualizar_noticias_multifonte_csv") > nomes.index(
        "atualizar_historico_ibovespa"
    )
    assert "atualizar_agenda_releases_csv" in nomes
    saida = capsys.readouterr().out
    assert "COM FALHAS (2 coletor(es))" in saida
    assert "❌ Focus: focus fora do ar" in saida
    assert "❌ Ibovespa: ipea vazio" in saida


def test_pesados_fgv_e_ibge_continuam_por_subcoletor(monkeypatch, tmp_path, capsys):
    def _falha_ici(indice, **_kwargs):
        if indice == "ICI":
            raise RuntimeError("pdf ici mudou")

    chamadas = _mock_pesados(
        monkeypatch,
        tmp_path,
        falhas={
            "atualizar_fgv_indice": _falha_ici,
            "atualizar_pim_csv": RuntimeError("sidra pim fora"),
        },
    )

    assert atualiza_dados_pesados.main() == 1

    indices = [args[0] for nome, args, _ in chamadas if nome == "atualizar_fgv_indice"]
    assert indices == ["ICC", "ICI", "ICS", "ICOM", "ICST", "ICE"]
    nomes = _nomes(chamadas)
    assert "rebuild_sondagens_fgv_consolidado" in nomes
    assert "atualizar_pms_csv" in nomes
    assert "atualizar_pmc_csv" in nomes
    saida = capsys.readouterr().out
    assert "❌ FGV ICI: pdf ici mudou" in saida
    assert "❌ IBGE PIM: sidra pim fora" in saida
    assert "✔ FGV ok." not in saida


def test_pesados_agenda_status_insuficiente_nao_vira_ok(
    monkeypatch, tmp_path, capsys
):
    _mock_pesados(
        monkeypatch,
        tmp_path,
        falhas={
            "validar_status_agenda_releases_ou_erro": RuntimeError(
                "Agenda: atualização insuficiente"
            ),
        },
    )

    assert atualiza_dados_pesados.main() == 1

    saida = capsys.readouterr().out
    assert "✔ Agenda ok" not in saida
    assert "❌ Agenda: Agenda: atualização insuficiente" in saida


def _mock_conteudo(monkeypatch, tmp_path, focus_falha=None, noticias_falha=None):
    chamadas = []
    frame = pd.DataFrame(
        {
            "data": [pd.Timestamp.now(), pd.Timestamp.now()],
            "fonte": ["IBGE", "Agência Brasil"],
        }
    )

    def _focus():
        chamadas.append("focus")
        if focus_falha is not None:
            raise focus_falha

    def _noticias(**_kwargs):
        chamadas.append("noticias")
        if noticias_falha is not None:
            raise noticias_falha
        return frame

    status_file = tmp_path / "status_fontes.json"
    monkeypatch.setenv("TESOURO_ALLOW_NETWORK", "1")
    monkeypatch.setattr(atualizar_conteudo, "atualizar_cache_focus", _focus)
    monkeypatch.setattr(
        atualizar_conteudo, "atualizar_noticias_multifonte_csv", _noticias
    )
    monkeypatch.setattr(atualizar_conteudo, "NEWS_STATUS_FILE", status_file)
    return chamadas, status_file


def test_conteudo_todos_ok_retorna_zero(monkeypatch, tmp_path):
    chamadas, status_file = _mock_conteudo(monkeypatch, tmp_path)

    assert atualizar_conteudo.main() == 0
    assert chamadas == ["focus", "noticias"]
    status = json.loads(status_file.read_text(encoding="utf-8"))
    assert status["status"] == "ok"
    assert status["focus_status"] == "ok"
    assert status["failures"] == []
    assert status["items"] == 2


def test_conteudo_focus_falha_nao_derruba_noticias_mas_retorna_um(
    monkeypatch, tmp_path, capsys
):
    chamadas, status_file = _mock_conteudo(
        monkeypatch, tmp_path, focus_falha=RuntimeError("bcb focus 503")
    )

    assert atualizar_conteudo.main() == 1

    # Notícia foi coletada e registrada apesar da falha do Focus.
    assert chamadas == ["focus", "noticias"]
    status = json.loads(status_file.read_text(encoding="utf-8"))
    assert status["status"] == "error"
    assert status["focus_status"] == "error"
    assert status["focus_error"] == "bcb focus 503"
    assert status["failures"] == [{"stage": "focus", "error": "bcb focus 503"}]
    assert status["items"] == 2
    assert status["active_sources"] == 2
    saida = capsys.readouterr().out
    assert '"stage": "focus"' in saida
    assert '"status": "error"' in saida


def test_conteudo_noticias_falha_registra_status_e_retorna_um(
    monkeypatch, tmp_path
):
    chamadas, status_file = _mock_conteudo(
        monkeypatch, tmp_path, noticias_falha=RuntimeError("feeds fora")
    )

    assert atualizar_conteudo.main() == 1

    assert chamadas == ["focus", "noticias"]
    status = json.loads(status_file.read_text(encoding="utf-8"))
    assert status["status"] == "error"
    assert status["focus_status"] == "ok"
    assert status["failures"] == [
        {"stage": "news_and_rule_based_curation", "error": "feeds fora"}
    ]
    assert status["items"] == 0


def test_chamadores_propagam_exit_code():
    # __main__ dos dois scripts transforma o retorno em exit code.
    for script in ("atualiza_dados_pesados.py", "atualizar_conteudo.py"):
        assert "raise SystemExit(main())" in (ROOT / script).read_text(
            encoding="utf-8"
        )
    # PowerShell aborta (sem verificar/publicar) se o Python falhar...
    ps1 = (ROOT / "atualiza_dados_pesados.ps1").read_text(encoding="utf-8")
    assert "$LASTEXITCODE -ne 0" in ps1
    assert "throw" in ps1
    # ...e o .bat repassa o código ao chamador.
    bat = (ROOT / "atualiza_dados_pesados.bat").read_text(encoding="utf-8")
    assert "exit /b %ERRORLEVEL%" in bat
