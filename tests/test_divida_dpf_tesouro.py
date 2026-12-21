# -*- coding: utf-8 -*-
"""Coletor DPF: conceito mercado (sem carteira BC), anti-regressão."""
import pandas as pd
import pytest

import divida_dpf_tesouro as dpf

CSV = (
    "Titulo/Contrato;Vencimento do Titulo/Contrato;Valor do Estoque;"
    "Quantidade do Estoque;Mes do Estoque;Classe da Carteira;"
    "Tipo de Divida\n"
    "LTN;01/01/2027;8.000.000.000.000,00;1,00;10/2026;Mercado;"
    "Dívida Interna\n"
    "Global;01/01/2030;1.500.000.000.000,00;1,00;10/2026;Mercado;"
    "Dívida Externa\n"
    "LFT;01/01/2027;3.000.000.000.000,00;1,00;10/2026;"
    "Banco Central;Dívida Interna\n"
).encode("utf-8")


def test_agregar_so_mercado():
    serie = dpf.agregar(CSV)
    assert serie["valor"].iloc[-1] == pytest.approx(9.5)
    assert str(serie["data"].iloc[-1].date()) == "2026-10-01"


def test_agregar_vazio_recusa():
    with pytest.raises(ValueError):
        dpf.agregar(b"a;b\n1;2\n")


def test_salvar_nao_regride(tmp_path):
    novo = pd.DataFrame({"data": [pd.Timestamp("2026-10-01")],
                         "valor": [9.5]})
    dpf.salvar(novo, tmp_path)
    velho = pd.DataFrame({"data": [pd.Timestamp("2026-09-01")],
                          "valor": [9.38]})
    with pytest.raises(RuntimeError):
        dpf.salvar(velho, tmp_path)
