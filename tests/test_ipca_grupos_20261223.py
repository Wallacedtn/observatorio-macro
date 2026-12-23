"""IPCA por grupo (23/12/2026): contribuição em p.p. do SIDRA 7060.

Contrato: variação (63) × peso (66)/100 por grupo, soma fechando com
o índice geral; mês incompleto ou soma que não fecha não publica e
não apaga o cache; no front, o bloco integra a seção de preços (sem
card novo repetindo o IPCA do mês).
"""
from pathlib import Path

import pandas as pd
import pytest

import exportar_front
import ibge_fallback
import ipca_ibge
import terminal_shell

ROOT = Path(__file__).resolve().parents[1]

# Nov/2026 real (SIDRA 7060, conferido 23/12/2026): IPCA +0,36%,
# Alimentação +0,37 p.p. sozinha, Transportes -0,07 p.p. segurando.
NOV_2026 = {
    "7169": (0.36, 100.0), "7170": (1.70, 21.7017),
    "7445": (0.31, 15.3857), "7486": (-0.61, 3.4754),
    "7558": (-0.09, 4.6231), "7625": (-0.37, 20.0293),
    "7660": (-0.31, 13.7292), "7712": (0.63, 10.3714),
    "7766": (0.00, 6.1557), "7786": (0.53, 4.5285),
}


def _registros(periodo="202611", dados=NOV_2026):
    return [(periodo, codigo, variavel, valor)
            for codigo, (variacao, peso) in dados.items()
            for variavel, valor in (("63", variacao), ("66", peso))]


def test_montar_calcula_contribuicao_e_descarta_mes_incompleto():
    registros = _registros() + _registros("202612", {"7170": (1.0, 21.7)})
    df = ipca_ibge._montar_grupos(registros)
    assert set(df["data"].dt.strftime("%Y%m")) == {"202611"}
    alimentacao = df[df["codigo"] == "7170"].iloc[0]
    assert alimentacao["grupo"] == "Alimentação e bebidas"
    assert alimentacao["contribuicao_pp"] == pytest.approx(0.3689, abs=1e-4)
    geral = df[df["codigo"] == "7169"].iloc[0]
    assert pd.isna(geral["contribuicao_pp"])  # total não soma com as partes
    grupos = df[df["codigo"] != "7169"]
    assert grupos["contribuicao_pp"].sum() == pytest.approx(0.36, abs=0.02)
    assert grupos["peso_pct"].sum() == pytest.approx(100.0, abs=0.01)


def test_validar_reprova_soma_que_nao_fecha_e_preserva_cache(tmp_path):
    cache = tmp_path / "ipca_grupos_ibge.csv"
    bom = ipca_ibge._montar_grupos(_registros())
    ipca_ibge._validar_e_salvar_grupos(bom, cache)
    antes = cache.read_bytes()
    quebrado = bom.copy()
    quebrado.loc[quebrado["codigo"] == "7170", "contribuicao_pp"] = 0.90
    with pytest.raises(RuntimeError, match="não fecham|contribuições somam"):
        ipca_ibge._validar_e_salvar_grupos(quebrado, cache)
    assert cache.read_bytes() == antes


def test_validar_reprova_regressao_de_mes(tmp_path):
    cache = tmp_path / "ipca_grupos_ibge.csv"
    ipca_ibge._validar_e_salvar_grupos(
        ipca_ibge._montar_grupos(_registros()), cache)
    with pytest.raises(RuntimeError, match="antes do cache"):
        ipca_ibge._validar_e_salvar_grupos(
            ipca_ibge._montar_grupos(_registros("202610")), cache)


def test_fallback_servicodados_confessa_e_falha_dupla_nomeia(monkeypatch):
    df = ipca_ibge._montar_grupos(_registros())
    avisos = []
    monkeypatch.setattr(ibge_fallback, "registrar_aviso", avisos.append)
    monkeypatch.setattr(ipca_ibge, "_baixar_grupos_sidra",
                        lambda: (_ for _ in ()).throw(RuntimeError("403")))
    monkeypatch.setattr(ipca_ibge, "_baixar_grupos_servicodados",
                        lambda: df)
    assert ipca_ibge.baixar_ipca_grupos() is df
    assert avisos and "servicodados" in avisos[0]

    monkeypatch.setattr(ipca_ibge, "_baixar_grupos_servicodados",
                        lambda: (_ for _ in ()).throw(RuntimeError("timeout")))
    with pytest.raises(RuntimeError, match="SIDRA: 403.*servicodados: timeout"):
        ipca_ibge.baixar_ipca_grupos()


def _exportador(tmp_path, df):
    destino = tmp_path / "data" / "precos"
    destino.mkdir(parents=True)
    df.to_csv(destino / "ipca_grupos_ibge.csv", index=False)
    exp = object.__new__(exportar_front.Exportador)
    exp.raiz, exp.pd = tmp_path, pd
    exp.m = {"term": terminal_shell}
    exp.approved, exp.report, exp.ausencias = set(), {"items": []}, []
    return exp


def test_exportador_publica_composicao_do_mesmo_mes(tmp_path):
    exp = _exportador(tmp_path, ipca_ibge._montar_grupos(_registros()))
    bloco = exp._contribuicao_ipca(pd.Timestamp("2026-11-01"))
    assert bloco["referencia"] == "11/2026"
    assert bloco["total_pct"] == 0.36
    assert len(bloco["grupos"]) == 9
    assert bloco["grupos"][0]["nome"] == "Alimentação e bebidas"
    assert bloco["grupos"][0]["contribuicao_pp"] == pytest.approx(0.369)
    assert bloco["grupos"][-1]["nome"] == "Transportes"
    assert "mais que o IPCA inteiro do mês" in bloco["leitura"]
    assert "SIDRA tabela 7060" in bloco["fonte"]


def test_exportador_nao_publica_composicao_de_outro_mes(tmp_path):
    exp = _exportador(tmp_path, ipca_ibge._montar_grupos(_registros()))
    assert exp._contribuicao_ipca(pd.Timestamp("2026-12-01")) is None
    assert any(a["secao"] == "ipca_grupos" for a in exp.ausencias)


def test_base_registrada_sem_bloquear_e_coletor_no_orquestrador():
    import data_freshness
    import verificar_dados
    spec = next(s for s in verificar_dados.DATASETS
                if s.nome == "IPCA por grupo")
    assert spec.arquivo == "data/precos/ipca_grupos_ibge.csv"
    assert spec.bloqueante is False
    assert data_freshness.SOURCE_CADENCES["IPCA por grupo"] == "mensal"
    orquestrador = (ROOT / "atualiza_dados_pesados.py").read_text(
        encoding="utf-8")
    assert "atualizar_ipca_grupos_csv" in orquestrador
    assert 'falhas.append(("IPCA por grupo"' in orquestrador


def test_front_integra_bloco_na_secao_de_precos():
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "front" / "app.css").read_text(encoding="utf-8")
    assert "O que puxou a inflação do mês" in app
    assert "contribuicaoIpcaHTML(sec)" in app
    assert ".contrib-barra.sobe" in css and ".contrib-barra.segura" in css
