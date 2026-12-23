# -*- coding: utf-8 -*-
"""Consolidação rodada IPCA/Focus 23/12/2026 (frente 3 declarada).

Selos: fato do dia sela sem inventar direção; régua de faixa única;
frase falsa fora. Espelho front/exportador conferido por texto.
"""
import json
from pathlib import Path

import exportar_front as ef

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "front/app.js").read_text(encoding="utf-8")
EXP = (ROOT / "exportar_front.py").read_text(encoding="utf-8")


def test_resultado_ipca15_sela_neutro_sem_surpresa():
    for titulo in ("IBGE: prévia da inflação sobe 0,67 em dezembro",
                   "O IPCA-15 é de 0,67% em dezembro"):
        selos = ef.selos_noticia("", titulo)
        assert len(selos) == 1, titulo
        assert selos[0]["classe"] == "pré"
        assert selos[0]["espera"] is None
        assert selos[0]["direcao"] is None


def test_resultado_ipca15_com_consenso_cita_numero():
    exp = ef.expectativas_agenda([{
        "evento": "IPCA-15 (IBGE)", "data": "23/12/2026",
        "divulgado": True, "resultado_curto": "0,67% no mês",
        "surpresa": "em linha com o esperado",
        "expectativa_curta": "0,67% · consenso Bloomberg",
        "anterior_curto": "0,22%"}])
    selos = ef.selos_noticia(
        "", "IBGE: prévia da inflação sobe 0,67 em dezembro", exp)
    assert "0,67% no mês" in selos[0]["porque"]
    assert "esperado 0,67%" in selos[0]["porque"]


def test_tem_queda_e_tem_alta_selam_fato():
    queda = ef.selos_noticia(
        "", "Ibovespa tem queda discreta pressionado por Petrobras")
    assert any(s["classe"] == "bolsa" and s["direcao"] == "pressiona"
               for s in queda)
    alta = ef.selos_noticia(
        "", "Dólar hoje tem leve alta com dados de inflação")
    assert any(s["classe"] == "câmbio" and s["direcao"] == "favorece"
               for s in alta)


def test_pce_em_linha_sem_direcao_inventada():
    selos = ef.selos_noticia(
        "", "Inflação nos EUA: núcleo do PCE sobe 0,2% em novembro, "
            "em linha com o esperado")
    assert len(selos) == 1
    assert selos[0]["direcao"] is None and selos[0]["espera"] is None


def test_pergunta_selic_sem_azul():
    selos = ef.selos_noticia(
        "", "Selic vai cair em 2027? Veja o que pode antecipar ou "
            "adiar o corte de juros")
    assert selos
    assert all(s["espera"] is None for s in selos)


def test_espelho_front_selos_e_legenda():
    for trecho in ("tem\\\\s+(?:leve", "em linha com o esperado não traz",
                   "previa da inflacao", "É pergunta, não projeção",
                   "a favor da posição"):
        assert trecho in JS, trecho
    assert "▲</span> ganha" not in JS


def test_regua_faixa_unica_sem_percentil_na_face():
    assert "percentil ${f.percentil}" not in JS
    assert "percentil ${fl.percentil}" not in JS
    # Híbrido H: marcador rotulado da barrinha G (no piso/no topo/
    # parte baixa/meio/parte alta), pontas mín–máx declaradas.
    assert '"no piso"' in JS and '"no topo"' in JS
    assert '"parte baixa"' in JS and '"parte alta"' in JS
    assert "hh-marcador" in JS and "hh-pontas" in JS


def test_feriado_sabado_e_fechamento_cedo():
    assert "fimDeSemana" in JS
    assert "EUA fecha cedo" in JS
    assert "feriado no Brasil${h.br_nome" not in JS


def test_frases_falsas_fora():
    assert "bases em dia" not in JS
    assert "fontes em dia" in JS
    assert "Chip ou faixa que falta" not in JS
    assert "melhor cenário" not in JS
    assert "CDI menos IPCA" not in JS
    assert "mínimo da série:" not in JS
    assert "faixa 12m R$" not in EXP


def test_consenso_pce_rotulo_e_resultado():
    dados = json.loads(
        (ROOT / "data/agenda/consenso_curado.json").read_text(
            encoding="utf-8"))
    pce = next(i for i in dados["consensos"]
               if i["evento_contem"] == "Renda e gastos pessoais")
    assert "3,3% em 12m" in pce["esperado_curto"]
    assert "3,3% em 12m" in pce["anterior_curto"]
    assert pce["resultado_curto"] == "PCE núcleo +0,2% no mês"


def test_app_js_txt_sincronizado():
    assert (ROOT / "front/app.js").read_bytes() == \
        (ROOT / "front/app-js.txt").read_bytes()
