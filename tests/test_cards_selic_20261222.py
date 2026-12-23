from pathlib import Path
APP = (Path(__file__).resolve().parents[1] / "front" / "app.js").read_text(encoding="utf-8")

def test_card_selic_sem_inflacao_repetida():
    assert "inflação 12m ${ipca.valor}" not in APP
    # 23/12 (híbrido H): mecanismo genérico fora do card-número
    # (fica no tripé clicável) e o fato do prazo entra pelo
    # seletor decisão·12m·ciclo, não por chip de dia.
    assert "pós-fixado acompanha a Selic" not in APP
    assert "chipBig" not in APP
    assert "d.veredito?.selic_janelas" in APP
    assert "prazos: PRAZOS_H.selic" in APP
    assert 'inicial: "decisao"' in APP

def test_escada_selic_neutra_com_pico():
    assert 'const cor = "#c3cede"' in APP
    assert "desde então" in APP

def test_fechamento_declarado_ibov_dolar():
    assert "último fechamento" in APP
    assert "aguardando atualização" in APP
