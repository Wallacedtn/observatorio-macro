"""Wallace 22/12 09:53: "esperado 0,70% · Focus IPCA cheio (não é
consenso da prévia)" se contradiz — quero o mais informativo, útil,
claro e didático. E notícia de hoje no topo, Agência principal
entre comparáveis."""
from pathlib import Path

import pandas as pd

import conteudo_curadoria as curadoria
import exportar_front

ROOT = Path(__file__).resolve().parents[1]


def test_manchete_ipca15_sem_chamar_focus_de_esperado():
    exp = exportar_front.Exportador.__new__(exportar_front.Exportador)
    exp.m = {"term": type("T", (), {
        "fmt_br": staticmethod(
            lambda v, d=2, suf="": f"{v:.2f}".replace(".", ",") + suf)})()}
    agenda = [{
        "evento": "IPCA-15 (IBGE)", "regiao": "Brasil", "impacto": "alto",
        "dias": 1, "data": "23/12/2026", "hora": "09:00",
        "anterior_curto": "0,22%",
        "anterior": "IPCA-15 (%): 0,22 (11/2026)",
        "expectativa_curta": "referência Focus IPCA cheio de dez/26: 0,70%",
        "expectativa": "Focus IPCA 12/2026: 0,70% (coleta até 18/12/2026)",
        "ano_passado": "0,25% em 12/25", "porque": "",
    }]
    manchete, sub = exp._manchete({}, agenda, [], None, None, False)
    assert "prévia da inflação (IPCA-15)" in manchete
    assert "esperado 0,70" not in sub and "esperado" not in sub.split("—")[0]
    for trecho in ("anterior 0,22% em nov/26", "ano passado 0,25% em 12/25",
                   "sem consenso da prévia na base",
                   "referência Focus IPCA cheio de dez/26: 0,70%",
                   "coleta até 18/12", "mês cheio inteiro",
                   "pré longo perde na marcação"):
        assert trecho in sub, trecho


def test_curadoria_fato_de_hoje_no_topo_agencia_ontem_nao_enterra():
    linhas = [
        ("2026-12-21 13:45", "Agência Brasil",
         "Mercado aumenta expectativa de inflação em 2027 e reduz a de juros"),
        ("2026-12-22 09:27", "InfoMoney",
         "Ibovespa Hoje Ao Vivo: Confira o que movimenta Bolsa, Dólar e Juros"),
        ("2026-12-22 06:54", "Agência Brasil",
         "Receita abre consulta a lote da malha fina do Imposto de renda"),
        ("2026-12-22 09:25", "InfoMoney",
         "Dólar hoje sobe ante real com menor liquidez e dados no radar"),
        ("2026-12-22 08:10", "Agência Brasil",
         "Inflação pelo IPCA-15 sai amanhã, diz IBGE, com Selic no radar"),
    ]
    df = pd.DataFrame([
        {"data": d, "titulo": t, "resumo": "", "link": f"https://exemplo/{i}",
         "fonte": f, "escopo": "Brasil"}
        for i, (d, f, t) in enumerate(linhas)])
    out = curadoria.prepare_editorial_news(
        df, today=pd.Timestamp("2026-12-22 09:47"), days=2)
    titulos = list(out["titulo"])
    # Topo é fato de hoje da Agência (principal entre comparáveis),
    # não Focus de ontem, não liveblog, não malha fina.
    assert "IPCA-15 sai amanhã" in titulos[0]
    assert titulos.index("Mercado aumenta expectativa de inflação em 2027 "
                         "e reduz a de juros") > 2
    assert not titulos[0].startswith("Ibovespa Hoje Ao Vivo")
    assert "malha fina" not in titulos[0]


def test_front_espelho_manchete_agenda_noticias():
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "sem consenso da prévia na base" in app
    assert "mês cheio inteiro: referência, não o mesmo número esperado" in app
    assert '"Referência" : "Esperado"' in app
    assert "Esperado / referência" in app
    assert "malha fina" in app and "ao vivo" in app
    assert "idadeDias(itens[_agIdx]) === idadeDias(itens[0])" in app
    assert "esperado ${String(alto.expectativa_curta)" not in app
