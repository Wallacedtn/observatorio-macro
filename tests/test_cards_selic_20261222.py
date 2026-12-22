from pathlib import Path
APP = (Path(__file__).resolve().parents[1] / "front" / "app.js").read_text(encoding="utf-8")

def test_card_selic_sem_inflacao_repetida():
    assert "inflação 12m ${ipca.valor}" not in APP
    assert "pós-fixado acompanha a Selic" in APP

def test_escada_selic_neutra_com_pico():
    assert 'const cor = "#c3cede"' in APP
    assert "desde então" in APP

def test_fechamento_declarado_ibov_dolar():
    assert "último fechamento" in APP
    assert "aguardando atualização" in APP
