from investment_lens import build_global_market_readout, build_investment_lens


def _data():
    return {
        "selic": {"valor": 14.25},
        "ipca": {"acum_12m": 4.6},
        "ibc": {"mm_pct": 0.07},
        "divida": {"d12_pp": 5.6},
        "credito": {
            "juros_total": {"valor": 33.4},
            "inadimplencia_total": {"valor": 4.7},
        },
    }


def _allocation():
    return [
        {"asset_class": "Pós-fixados", "stance": "favorece"},
        {"asset_class": "Tesouro IPCA+", "stance": "neutro"},
        {"asset_class": "Dólar e exterior", "stance": "neutro"},
        {"asset_class": "Prefixados", "stance": "pede cautela"},
    ]


def test_lens_prioriza_carrego_e_duration_seletiva():
    lens = build_investment_lens(_data(), _allocation())

    assert lens["regime"] == "DEFENSIVO COM CARREGO"
    assert lens["title"] == "Carrego forte, duration seletiva"
    assert lens["headline"] == "Carrego continua forte."
    assert lens["headline_accent"] == "Duração pede disciplina."
    assert lens["tone"] == "warning"
    assert lens["axes"][0]["state"] == "forte"
    assert lens["axes"][1]["state"] == "seletiva"
    assert lens["axes"][2]["state"] == "misto"
    assert "Selic 14,25%" in lens["axes"][0]["evidence"]


def test_lens_organiza_classes_por_sinal():
    lens = build_investment_lens(_data(), _allocation())
    buckets = {item["label"]: item["assets"] for item in lens["buckets"]}

    assert buckets["Favorece"] == ["Pós-fixados"]
    assert buckets["Neutro"] == ["Tesouro IPCA+", "Dólar e exterior"]
    assert buckets["Pede cautela"] == ["Prefixados"]


def test_lens_funciona_quando_as_bases_estao_indisponiveis():
    lens = build_investment_lens({}, _allocation())

    assert lens["headline"] == "Proteção e risco equilibrados."
    assert lens["tone"] == "neutral"
    assert len(lens["axes"]) == 4
    assert lens["axes"][0]["state"] == "em observação"
    assert lens["axes"][0]["evidence"] == "Aguardando bases dentro da cadência"


def test_lens_mantem_linguagem_informativa():
    lens = build_investment_lens(_data(), _allocation())
    text = " ".join(
        [lens["title"], lens["summary"]]
        + [item["text"] for item in lens["playbook"]]
    ).casefold()

    assert "compre" not in text
    assert "venda" not in text
    assert "recomendamos" not in text
    assert "não define peso de carteira" in text



def test_global_readout_uses_current_market_evidence_when_available():
    readout = build_global_market_readout(
        {"world": {"vix_nivel": 17.1, "ust_10y": 4.23}}
    )

    assert readout["evidence"] == "VIX 17,1 · Treasury 10 anos 4,23%"
    assert "suspenso" not in readout["evidence"].casefold()
    assert "limiares 20" in readout["watch"] and "distância ao 25" in readout["watch"]


def test_global_readout_is_explicit_when_sources_are_missing():
    readout = build_global_market_readout({})

    assert "aguardando bases" in readout["evidence"].casefold()
    assert "diversificação permanece estrutural" in readout["evidence"].casefold()
