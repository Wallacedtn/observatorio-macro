from pathlib import Path

from radar_lens import build_event_lens, summarize_event_lenses


ROOT = Path(__file__).resolve().parents[1]


def test_copom_mapeia_juros_e_ativos_sensiveis():
    lens = build_event_lens("Copom (reunião)", region="Brasil")

    assert lens["theme"] == "Política monetária"
    assert "Pós-fixados" in lens["assets"]
    assert "Prefixados" in lens["assets"]
    assert "Fundos imobiliários" in lens["assets"]
    assert "carrego" in lens["confirms"].casefold()
    assert "cortes" in lens["changes"].casefold()


def test_inflacao_chinesa_prioriza_canal_de_commodities():
    lens = build_event_lens("CPI (inflação ao consumidor)", region="China")

    assert lens["theme"] == "China e commodities"
    assert lens["assets"][:2] == ["Bolsa brasileira", "Dólar e exterior"]
    assert "commodities" in lens["transmission"].casefold()


def test_payroll_mapeia_emprego_e_renda():
    lens = build_event_lens("Payroll (emprego)", region="EUA")

    assert lens["theme"] == "Emprego e renda"
    assert "consumo" in lens["transmission"].casefold()
    assert "Crédito privado" in lens["assets"]


def test_evento_desconhecido_tem_fallback_informativo():
    lens = build_event_lens("Divulgação extraordinária", region="Exterior")

    assert lens["theme"] == "Macro global"
    assert len(lens["assets"]) == 3
    assert lens["transmission"]
    assert lens["confirms"]
    assert lens["changes"]


def test_resumo_identifica_concentracao_da_agenda():
    lenses = [
        build_event_lens("Copom (reunião)", region="Brasil"),
        build_event_lens("Fomc (reunião)", region="EUA"),
        build_event_lens("IPCA", region="Brasil"),
    ]

    summary = summarize_event_lenses(lenses)

    assert summary["event_count"] == 3
    assert summary["top_theme"] == "Política monetária"
    assert summary["top_asset"] == "Pós-fixados"


def test_linguagem_permanece_informativa():
    lens = build_event_lens("IPCA", region="Brasil")
    text = " ".join(
        [lens["transmission"], lens["confirms"], lens["changes"]]
    ).casefold()

    assert "compre" not in text
    assert "venda" not in text
    assert "recomendamos" not in text


def test_cartao_da_agenda_nao_herda_cor_global_do_selo_de_impacto():
    app = (ROOT / "indicadores_macro_br.py").read_text(encoding="utf-8")
    css = (ROOT / "css" / "theme_ion.css").read_text(encoding="utf-8")

    assert 'agenda-priority-card agenda-impact-{impact_class}' in app
    assert 'agenda-priority-card impact-{impact_class}' not in app
    assert ".agenda-priority-card.agenda-impact-high" in css
    assert ".agenda-priority-card.agenda-impact-medium" in css
