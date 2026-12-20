from pathlib import Path

from risk_lens import build_risk_lens


ROOT = Path(__file__).resolve().parents[1]


def _data():
    return {
        "selic": {"valor": 14.25},
        "ipca": {"acum_12m": 4.6},
        "divida": {"nivel": 81.9, "d12_pp": 5.6},
        "credito": {
            "juros_total": {"valor": 33.4},
            "inadimplencia_total": {"valor": 4.7},
        },
        "world": {"vix_nivel": 17.1},
    }


def test_painel_prioriza_pressoes_observadas():
    lens = build_risk_lens(_data())

    assert lens["regime"] == "PRESSÃO ELEVADA"
    assert lens["elevated_count"] == 3
    assert lens["covered_count"] == 4
    assert lens["risks"][0]["level"] == "elevado"
    assert lens["risks"][-1]["level"] == "controlado"


def test_riscos_exibem_evidencias_e_ativos_expostos():
    lens = build_risk_lens(_data())
    risks = {item["title"]: item for item in lens["risks"]}

    inflation = risks["Inflação e trajetória dos juros"]
    assert inflation["evidence"] == ["IPCA 12m 4,6%", "Selic 14,25% a.a."]
    assert "Prefixados" in inflation["assets"]

    fiscal = risks["Prêmio fiscal e curva longa"]
    assert "Dívida 81,9% do PIB" in fiscal["evidence"]
    assert "Variação 12m 5,6 p.p." in fiscal["evidence"]


def test_vix_alto_eleva_risco_global():
    data = _data()
    data["world"]["vix_nivel"] = 31.0

    lens = build_risk_lens(data)
    global_risk = next(item for item in lens["risks"] if item["title"] == "Volatilidade global e câmbio")

    assert global_risk["level"] == "elevado"
    assert global_risk["evidence"] == ["VIX 31,0"]


def test_dados_ausentes_nao_geram_falsa_certeza():
    lens = build_risk_lens({})

    assert lens["regime"] == "COBERTURA PARCIAL"
    assert lens["covered_count"] == 0
    assert all(item["level"] == "sem leitura" for item in lens["risks"])
    assert all(item["evidence"] == ["Aguardando série dentro da cadência"] for item in lens["risks"])


def test_linguagem_permanece_informativa():
    lens = build_risk_lens(_data())
    text = " ".join(
        value
        for item in lens["risks"]
        for value in (item["trigger"], item["relief"])
    ).casefold()

    assert "compre" not in text
    assert "venda" not in text
    assert "recomendamos" not in text
    assert all("description" not in item and "transmission" not in item for item in lens["risks"])


def test_paineis_do_radar_compartilham_a_mesma_base_visual():
    # Unificação: sem gradiente/paleta legada; risco usa a tabela única e os
    # tons com significado único (verde favorável, vermelho elevado).
    css = (ROOT / "css" / "theme_ion.css").read_text(encoding="utf-8")

    assert "radial-gradient" not in css
    assert ".term-table .stance.critical { color: var(--dn); }" in css
    assert "--dn: #e5534b" in css and "--up: #2fbf71" in css
