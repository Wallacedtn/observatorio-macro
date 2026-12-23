"""Frente 1 da rodada 23/12/2026: padrão didático da Home nas abas
Respostas pro cliente e O que vender hoje.

Regressões cobertas: pós-fixado não some quando o CDI sai da
leitura; gatilho com data passada não é gatilho; enquadramento de
carrego/comportamento (bater o CDI todo mês não é meta) em cada
linha; evidência redundante fora da face; frases banidas fora.
"""
import copy
import re

from test_respostas_vender import edicao, render


def test_pos_nao_some_sem_cdi(tmp_path):
    dados = edicao()
    dados["alocacao"]["simulador"]["cdi_aa"] = None
    dados["alocacao"]["retornos"] = [
        r for r in dados["alocacao"]["retornos"]
        if not r["ativo"].startswith("CDI")]
    out = render(tmp_path, dados)
    assert out["ordem"][0] == "pos"  # favorece continua na ordem
    assert "CDI desta edição fora da leitura, sem taxa inventada" \
        in out["alocacao"]
    assert "não é taxa de CDI inventada" in out["alocacao"]
    assert "CDI de 12 meses fora desta edição" in out["alocacao"]


def test_gatilho_com_data_passada_nao_entra(tmp_path):
    dados = edicao()
    dados["gerado_em"] = "2026-12-23T14:00:00-03:00"
    dados["agenda"] = [
        {"evento": "IPCA-15 (IBGE)", "data": "23/12/2026",
         "hora": "09:00", "anterior_curto": "0,22%",
         "expectativa_curta": "0,67% · consenso Bloomberg via Exame"},
        {"evento": "Focus (expectativas)", "data": "28/12/2026",
         "hora": "08:30"},
    ]
    out = render(tmp_path, dados)
    # IPCA-15 das 09:00 já saiu às 14:00: não é mais gatilho.
    assert "IPCA-15 (IBGE) em 23/12/2026" not in out["brasil"]
    assert "próximo Focus em 28/12/2026" in out["brasil"]


def test_carrego_e_erro_a_evitar_em_cada_linha(tmp_path):
    out = render(tmp_path, edicao())
    # Enquadramento: carrego alto, desafio é risco/comportamento.
    assert "o carrego já paga" in out["alocacao"]
    assert "carrego é o rendimento que cai mês a mês" in out["alocacao"]
    assert "controlar risco e comportamento" in out["alocacao"]
    # Erro a evitar: 6 respostas + 4 linhas da ordem + isento.
    assert out["brasil"].count("Erro a evitar") == 6
    assert out["alocacao"].count("Erro a evitar") == 5
    # Sem recomendação disfarçada.
    assert "quem recomenda é você, assessor" in out["alocacao"]
    # Evidência redundante (número arredondado repetido) fora.
    assert "Evidência da edição" not in out["alocacao"]


def test_sem_frase_banida_na_face(tmp_path):
    out = render(tmp_path, edicao())
    for tela in ("brasil", "alocacao"):
        face = re.sub(r"<details.*?</details>", "", out[tela],
                      flags=re.S).lower()
        for banida in ("até o vencimento", "antes do vencimento",
                       "levar até", "ficar até", "carregar até",
                       "extrato oscila", "oscila no extrato",
                       "se virar contra", "sem compromisso",
                       "sem pressa", "rapidinho", "topa", "bora"):
            assert banida not in face, (tela, banida)


def test_atividade_sem_pib_nao_afirma_crescimento(tmp_path):
    dados = copy.deepcopy(edicao())
    dados["indicadores"] = [t for t in dados["indicadores"]
                            if t["nome"] != "PIB t/t"]
    out = render(tmp_path, dados)
    assert "Crescendo com emprego forte" not in out["brasil"]
    assert "Sem PIB nesta edição; emprego segue forte" in out["brasil"]
