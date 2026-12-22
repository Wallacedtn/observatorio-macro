"""Wallace 22/12 (auditoria): manchete "dólar caiu 2,13% na semana"
contradizia o pregão de hoje (Ibovespa cai >1%, dólar sobe nas
notícias) e geopolítica China/EUA sem canal macro liderava a lista.
Fato fresco manda: pregão de hoje na manchete, semana só como
contraste declarado; país sozinho não é canal macro."""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import conteudo_curadoria as curadoria
import exportar_front

ROOT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo("America/Sao_Paulo")


def _exp():
    exp = exportar_front.Exportador.__new__(exportar_front.Exportador)
    exp.agora = datetime(2026, 12, 22, 13, 47, tzinfo=TZ)
    exp.m = {"term": type("T", (), {
        "fmt_br": staticmethod(
            lambda v, d=2, suf="": f"{v:.2f}".replace(".", ",") + suf)})()}
    return exp


_AGENDA = [{
    "evento": "IPCA-15 (IBGE)", "regiao": "Brasil", "impacto": "alto",
    "dias": 1, "data": "23/12/2026", "hora": "09:00",
    "anterior_curto": "0,22%", "anterior": "IPCA-15 (%): 0,22 (11/2026)",
    "expectativa_curta": "0,67% · consenso Bloomberg via Exame",
    "expectativa": "consenso da prévia: 0,67% no mês",
    "ano_passado": "0,25% em 12/25", "porque": "",
}]
_MUDOU = [
    {"rotulo": "Dólar PTAX venda", "semana": "-2,13% na semana (vs 15/12)"},
    {"rotulo": "Ibovespa", "semana": "+2,35% na semana (vs 14/12)"},
]
_NOTICIAS_HOJE = [
    {"titulo": "Ibovespa cai mais de 1%: os fatores que fazem índice "
               "ter queda após ânimo da véspera",
     "publicado_em": "2026-12-22T13:20:07-03:00"},
    {"titulo": "Dólar hoje sobe ante real com menor liquidez e dados "
               "no radar",
     "publicado_em": "2026-12-22T12:53:24-03:00"},
    {"titulo": "China adverte EUA para que não prejudiquem relações "
               "com América Latina",
     "publicado_em": "2026-12-22T13:01:00-03:00"},
]


def test_manchete_pregao_hoje_manda_sobre_semana():
    manchete, sub = _exp()._manchete(
        {}, _AGENDA, _MUDOU, None, None, False, noticias=_NOTICIAS_HOJE)
    assert "prévia da inflação (IPCA-15)" in manchete
    assert "bolsa cai mais de 1% hoje" in manchete
    assert "dólar sobe hoje" in manchete
    # Semana não lidera contradizendo o dia; entra como contraste.
    assert "na semana" not in manchete
    assert "direção contrária da semana" in sub
    assert "na semana, dólar caiu 2,13% e bolsa subiu 2,35%" in sub


def test_manchete_sem_fato_fresco_mantem_semana():
    velhas = [dict(n, publicado_em="2026-12-21T13:20:07-03:00")
              for n in _NOTICIAS_HOJE]
    manchete, sub = _exp()._manchete(
        {}, _AGENDA, _MUDOU, None, None, False, noticias=velhas)
    assert "dólar caiu 2,13% na semana" in manchete
    assert "hoje" not in manchete.split(";")[1]


def test_curadoria_geopolitica_sem_canal_nao_lidera():
    linhas = [
        ("2026-12-22 13:01", "Agência Brasil",
         "China adverte EUA para que não prejudiquem relações com "
         "América Latina"),
        ("2026-12-22 13:20", "InfoMoney",
         "Ibovespa cai mais de 1%: os fatores que fazem índice ter "
         "queda após ânimo da véspera"),
        ("2026-12-22 12:53", "InfoMoney",
         "Dólar hoje sobe ante real com menor liquidez e dados no radar"),
        ("2026-12-22 09:35", "CNN Brasil",
         "China ameaça retaliar EUA após aval parlamentar a maior "
         "controle de exportação de chips"),
    ]
    df = pd.DataFrame([
        {"data": d, "titulo": t, "resumo": "", "link": f"https://exemplo/{i}",
         "fonte": f, "escopo": "Brasil"}
        for i, (d, f, t) in enumerate(linhas)])
    out = curadoria.prepare_editorial_news(
        df, today=pd.Timestamp("2026-12-22 13:47"), days=2)
    titulos = list(out["titulo"])
    assert not any("China adverte" in t for t in titulos)
    assert "Ibovespa cai" in titulos[0] or "Dólar hoje sobe" in titulos[0]
    # China com canal (exportação/tarifa) continua entrando.
    assert any("exportação de chips" in t for t in titulos)


def test_front_espelho_sem_canal_nao_lidera():
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert 'n.categoria === "sem_canal_mapeado" ? 14 : 0' in app
    assert 'n.categoria !== "sem_canal_mapeado"' in app
    assert "canalMacro.test(n.titulo" in app
    # Espelho da manchete: pregão de hoje manda sobre a semana.
    assert "Pregão de hoje vai na direção contrária da semana" in app
    assert "hojeMov.slice(0, 2)" in app
