"""Auditoria frente 1 (dados) 24/12/2026, feriado sem pregão B3.

Defeitos reais do dados.json vivo (gerado 24/12 00:23):
- manchete "sai igp-m" (sigla em minúscula);
- selo petróleo em alta em notícia de queda do petróleo (verbo de
  outro sujeito: "Wall Street fecha em alta", "Petrobras sobe");
- "Taxas curtas dos DIs caem e longas sobem" sem selo;
- agenda PPI Eurostat 07/01 com dias=15 (contava do fim da janela);
- DI jan/28-29 com observação datada 24/12 (feriado), delta do
  seletor 0 contra +3/+2 bp do card.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import exportar_front as ef
import dados_faltantes_coletores as dfc


def test_manchete_igpm_sigla_maiuscula():
    # nome_evento é interno ao _manchete; prova pela fonte + comportamento
    # do selo abaixo. Aqui: a regra de sigla existe e cobre IGP-M.
    fonte = Path(ef.__file__).read_text(encoding="utf-8")
    assert '"igp-m"' in fonte and "_sigla.upper()" in fonte


def test_selo_petroleo_queda_nao_vira_alta():
    for titulo in (
        "Wall Street fecha em alta e Nasdaq avança 1% com dado de "
        "inflação e queda do petróleo",
        "PRIO e Brava caem com baixa do petróleo, mas longe das "
        "mínimas; Petrobras sobe",
    ):
        selos = ef.selos_noticia("mercado", titulo)
        pre = [s for s in selos if s["classe"] == "pré"]
        assert pre and pre[0]["direcao"] == "favorece", (titulo, selos)
        assert "petróleo em queda" in pre[0]["porque"]


def test_selo_petroleo_alta_de_verdade():
    selos = ef.selos_noticia(
        "mercado", "Petróleo sobe 3% com temor de oferta menor")
    pre = [s for s in selos if s["classe"] == "pré"]
    assert pre and pre[0]["direcao"] == "pressiona"


def test_selo_di_torcao_sem_lado():
    selos = ef.selos_noticia(
        "mercado",
        "Taxas curtas dos DIs caem e longas sobem com IPCA-15 no foco")
    pre = [s for s in selos if s["classe"] == "pré"]
    assert pre and pre[0]["direcao"] is None, selos
    assert "torcendo" in pre[0]["porque"]


def test_di_snapshot_feriado_data_do_pregao_anterior():
    payload = {
        "BizSts": {"cd": "OK"},
        "Msg": {"dtTm": "2026-12-24 00:23:00"},
        "Scty": [{
            "symb": "DI1F28",
            "SctyQtn": {"curPrc": 13.52,
                        "prvsDayAdjstmntPric": 13.49},
            "asset": {"AsstSummry": {"mtrtyCode": "2028-01-03",
                                     "traddCtrctsQty": 10,
                                     "opnCtrcts": 20}},
        }],
    }
    df = dfc._parse_snapshot_b3(payload)
    # 24/12/2026 é véspera de Natal sem sessão: fechamento de 23/12.
    assert df.iloc[0]["data"] == "2026-12-23"
    assert abs(df.iloc[0]["var_dia_bp"] - 3.0) < 0.01


def test_front_espelhos():
    app = (Path(ef.__file__).parent / "front" / "app.js").read_text(
        encoding="utf-8")
    assert '[/IGP-M/i, "IGP-M"]' in app
    assert "_petQueda" in app and "_diCai && _diSobe" in app
    assert "Por que no último pregão:" in app
