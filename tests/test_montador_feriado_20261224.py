"""Montador em dia sem pregão (24/12/2026): frase do último pregão vale.

Defeito da rotina de feriado: em 24/12 (sem sessão B3) o
montador_dia ficava "indisponivel" porque a validade era só
hoje/amanhã — a frase de 23/12, último pregão, tem que seguir
valendo até a véspera do próximo pregão (28/12). Em dia de pregão
a regra não muda: frase de ontem não atravessa pregão novo.
"""
import json
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "front/app.js").read_text(encoding="utf-8")
TZ = ZoneInfo("America/Sao_Paulo")
OBJETIVOS = ("captacao", "saldo_parado", "realocacao", "dinheiro_novo",
             "liquidez_vencendo", "retencao", "previdencia")


def _montador(tmp_path, data_frase, agora, com_calendario=True):
    import exportar_front as ef
    frases = {o: {tom: ["Texto do dia com {produto}.",
                        "{argumento_tipo}", "Me sinaliza."]
                  for tom in ("direto", "consultivo")}
              for o in OBJETIVOS}
    alvo = tmp_path / "data/montador"
    alvo.mkdir(parents=True, exist_ok=True)
    (alvo / "frases_dia.json").write_text(
        json.dumps({"data": data_frase, "frases": frases}),
        encoding="utf-8")
    if com_calendario:
        cal = tmp_path / "data/calendario"
        cal.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / "data/calendario/feriados_mercado.json",
                    cal / "feriados_mercado.json")
    exp = ef.Exportador.__new__(ef.Exportador)
    exp.raiz = tmp_path
    exp.agora = agora
    return exp.montador_dia()


def _dia(ano, mes, dia):
    return datetime(ano, mes, dia, 8, 0, tzinfo=TZ)


def test_feriado_aceita_frase_do_ultimo_pregao(tmp_path):
    # 24 e 25/12 sem sessão B3, 26-27 fim de semana, próximo
    # pregão 28/12: frase de 23/12 vale até 27/12.
    for dia in (24, 25, 26, 27):
        m = _montador(tmp_path, "2026-12-23", _dia(2026, 12, dia))
        assert m["estado"] == "ok", (dia, m)
        assert m["data"] == "2026-12-23"
        assert m["vale_ate"] == "2026-12-27"
        assert m["frases"]


def test_pregao_novo_nao_aceita_frase_velha(tmp_path):
    # 28/12 é pregão: frase de 23/12 venceu.
    m = _montador(tmp_path, "2026-12-23", _dia(2026, 12, 28))
    assert m["estado"] == "indisponivel" and m["frases"] is None
    # Dia de pregão comum: frase de ontem não entra.
    m = _montador(tmp_path, "2026-12-22", _dia(2026, 12, 23))
    assert m["estado"] == "indisponivel" and m["frases"] is None


def test_feriado_nao_aceita_frase_anterior_ao_ultimo_pregao(tmp_path):
    # 22/12 não é o último pregão antes do feriado (23/12 é):
    # frase mais velha que o último pregão continua fora.
    m = _montador(tmp_path, "2026-12-22", _dia(2026, 12, 24))
    assert m["estado"] == "indisponivel" and m["frases"] is None


def test_fim_de_semana_comum_e_hoje_amanha(tmp_path):
    # Sexta 18/12 -> sábado/domingo vale, segunda 21/12 não.
    for dia in (19, 20):
        m = _montador(tmp_path, "2026-12-18", _dia(2026, 12, dia))
        assert m["estado"] == "ok" and m["vale_ate"] == "2026-12-20"
    m = _montador(tmp_path, "2026-12-18", _dia(2026, 12, 21))
    assert m["estado"] == "indisponivel"
    # Regra atual preservada: hoje e amanhã (pré-escrita) entram.
    assert _montador(tmp_path, "2026-12-23",
                     _dia(2026, 12, 23))["estado"] == "ok"
    assert _montador(tmp_path, "2026-12-24",
                     _dia(2026, 12, 23))["estado"] == "ok"


def test_sem_calendario_nao_presume_feriado(tmp_path):
    # Calendário ausente: validade não se inventa, volta hoje/amanhã.
    m = _montador(tmp_path, "2026-12-23", _dia(2026, 12, 24),
                  com_calendario=False)
    assert m["estado"] == "indisponivel" and m["vale_ate"] is None


def test_front_respeita_vale_ate():
    # JSON gerado no último pregão e aberto no feriado: o front
    # não pode matar a frase que o exportador declarou válida.
    assert "vale_ate" in JS
    assert "Frase do último pregão" in JS
    assert (ROOT / "front/app.js").read_bytes() == \
        (ROOT / "front/app-js.txt").read_bytes()
