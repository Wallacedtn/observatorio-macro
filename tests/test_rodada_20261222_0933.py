"""Regressões da rodada 22/12 09:33 (quatro abas)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "front/app.js").read_text(encoding="utf-8")
EXP = (ROOT / "exportar_front.py").read_text(encoding="utf-8")
MON = (ROOT / "monitorar_publicacao.py").read_text(encoding="utf-8")


def test_banner_em_todas_as_telas_e_fetch_sem_cache():
    assert 'bannerFrescorHTML(DADOS) + (r === "brasil"' in APP
    assert 'cache: "no-store"' in APP
    assert "Leitura sem hora declarada" in APP


def test_azul_sem_numero_vira_neutro_e_spark_plano_neutro():
    assert "Sem número projetado nem base comparável" in APP
    assert 'difSpark > 0 ? "#4ade80" : difSpark < 0 ? "#f87171" : "#c3cede"' in APP


def test_brasil_janela_curva_e_selic_completa():
    assert "base com buraco, não é 1 mês" in APP
    assert "conta de Fisher" in APP
    assert "projeção é ${pct(vProx)} no fim de ${focProx.ano}" in APP
    assert 'class="neutro">${m[1] === "+" ? "▲ +"' in APP


def test_alocacao_tesouro_todos_e_montador_credito_isento():
    assert "a.tesouro_todos" in APP
    assert '"credito", "Crédito privado"' in APP
    assert '"isento", "Isento (LCI/LCA)"' in APP
    assert "desempata o cenário bruto" in APP


def test_conversa_morta_e_exportador_reprovado_nao_grava_destino():
    assert '"conversa": self.conversa' not in EXP
    assert ".reprovado.json" in EXP


def test_monitor_vigia_front_publico():
    assert "check_front_publicado" in MON
    assert "wallacedtn.github.io/observatorio-macro" in MON


def test_coletores_sem_sucesso_falso():
    noticias = (ROOT / "noticias.py").read_text(encoding="utf-8")
    curvas = (ROOT / "curvas_anbima.py").read_text(encoding="utf-8")
    assert "nenhuma fonte retornou itens nesta rodada" in noticias
    assert "download vazio; histórico anterior preservado" in curvas
