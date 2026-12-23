"""Abertura do assessor + coletor núcleos/externo (sem rede nos testes)."""
from pathlib import Path

import pandas as pd
import pytest

import abertura_assessor as abertura
import nucleos_externo_bcb as nucleos
import terminal_shell as term
from verificar_dados import DatasetSpec, check_dataset

ROOT = Path(__file__).resolve().parents[1]


def test_overnight_usa_colunas_subutilizadas_com_data_ref():
    rows = abertura.overnight_rows(ROOT, today=pd.Timestamp("2026-12-20"))
    labels = {r["label"] for r in rows}
    # Ásia/Europa/futuros/Brent/UST 5a-30a/FX estavam coletados e fora da tela
    assert {"Nikkei 225", "DAX", "S&P 500 futuro", "Petróleo Brent",
            "UST 5a", "UST 30a", "EUR/USD"} <= labels
    nikkei = next(r for r in rows if r["label"] == "Nikkei 225")
    assert nikkei["ref"] == "18/12/2026" and nikkei["age_days"] == 2
    dax = next(r for r in rows if r["label"] == "DAX")
    # base antiga: só variação declarada; base nova: nível do histórico Yahoo
    assert dax["value"] == "— só variação" or dax["spark"]


def test_overnight_reading_declara_snapshot_e_ref():
    rows = [{"label": "S&P 500 futuro", "variation": 1.0, "ref": "18/12/2026"},
            {"label": "Nasdaq futuro", "variation": 1.2, "ref": "18/12/2026"},
            {"label": "VIX", "variation": -5.0, "ref": "18/12/2026"}]
    text = abertura.overnight_reading(rows)
    # Rodada 23/12: frase genérica sai, mecanismo pro Brasil entra.
    assert "ajuda bolsa e real aqui" in text and "não tempo real" in text
    assert abertura.overnight_reading([]) is None


def test_fechamento_anterior_sem_curva_anterior_declara_ausencia():
    rows = abertura.brazil_close_rows(ROOT, {term.SRC_IBOV, term.SRC_PTAX, term.SRC_CURVAS})
    labels = [r["label"] for r in rows]
    assert "Ibovespa" in labels and any("Prefixada 5a" in l for l in labels)
    # cópia local tem 1 dia de curva: Δ do dia não pode ser inventado
    curve = term.curve_data(ROOT)
    if curve and curve.get("previous_day_date") is None:
        pre5 = next(r for r in rows if r["label"].startswith("Prefixada 5a"))
        assert pre5["change"] == "—"  # ausência declarada 1x na nota do painel (unificação)


def test_curve_data_delta_pregao_anterior(tmp_path):
    path = tmp_path / "data/curvas_tesouro/curvas_anbima"
    path.mkdir(parents=True)
    frame = pd.DataFrame({
        "data_curva": ["2026-12-17"] * 3 + ["2026-12-18"] * 3,
        "PRAZO_DU": [252, 1260, 2520] * 2,
        "TAXA_PREF": [13.0, 14.0, 14.5, 13.1, 13.8, 14.2],
        "TAXA_IPCA": [5.0, 7.0, 7.2, 5.1, 6.9, 7.0],
    })
    frame.to_csv(path / "curvas_anbima_full.csv", index=False)
    curve = term.curve_data(tmp_path)
    assert curve["previous_day_date"] == pd.Timestamp("2026-12-17")
    v5 = next(v for v in curve["vertices"] if v["years"] == 5)
    assert v5["delta_day_bp"] == pytest.approx(-20.0)
    assert v5["real_delta_day_bp"] == pytest.approx(-10.0)


def test_percentile_rank_exige_historia():
    assert abertura.percentile_rank([1, 2, 3], 2) is None
    assert abertura.percentile_rank(list(range(101)), 50) == pytest.approx(50.0)


def test_tesouro_rate_ruler_historico_integral():
    ruler = abertura.tesouro_rate_ruler(
        ROOT / "data/curvas_tesouro/tesouro_direto/tesouro_direto_bruto.csv")
    assert ruler is not None
    assert ruler["min_12m"] <= ruler["taxa"] <= ruler["max_12m"]
    assert 0 <= ruler["percentil_12m"] <= 100 and ruler["obs"] >= 60


def test_focus_aberturas_e_horizonte_longo():
    lines = abertura.focus_openings(ROOT)
    assert any("por abertura" in line and "administrados" in line for line in lines)
    assert any("horizonte longo" in line for line in lines)


_FATOS_2012 = {
    "date_label": "20/12/2026", "selic": 13.75, "ipca12": 4.82,
    "ibov_nivel": 165026, "ibov_var_pct": 0.87, "ibov_ref": "17/12",
    "ptax_nivel": 5.6801, "ptax_var_pct": -0.78, "ptax_ref": "18/12",
    "diferencial_bp": 918, "diferencial_ref": "18/12",
    "focus": "IPCA 2026 5,23% e Selic fim de 2026 13,75% (boletim de 11/12/2026)",
    "agenda": "23/12, com o dado do BEA nos EUA",
}


def test_conversa_pronta_por_perfil_com_fonte_e_disclaimer():
    texts = abertura.conversation_texts(_FATOS_2012)
    assert set(texts) == {"WhatsApp — conservador", "WhatsApp — moderado",
                          "WhatsApp — arrojado/exterior",
                          "Reunião (1 parágrafo + fontes)",
                          "Pergunta para abrir a conversa"}
    for key, text in texts.items():
        # voz de assessor, não de relatório: sem jargão interno nem bullet
        for jargao in ("Regime:", "DEFENSIVO", "stance", "•", "prezado",
                       "Para o seu perfil:", "No radar:", "Leitura rápida"):
            assert jargao not in text, (key, jargao)
    for key in ("WhatsApp — conservador", "WhatsApp — moderado",
                "WhatsApp — arrojado/exterior", "Reunião (1 parágrafo + fontes)"):
        linhas = texts[key].splitlines()
        assert linhas[-1].startswith("Fontes:") and "sem recomendação" in linhas[-1]
        # disclaimer só na última linha, nunca colado no meio
        assert "sem recomendação" not in "\n".join(linhas[:-1])
    # ângulo estratégico por versão, sem presumir a carteira do cliente;
    # contexto macro natural em 3 modelos (Wallace 20/12): número só num
    assert "Com a Selic nesses patamares" in texts["WhatsApp — conservador"]
    assert "Com o juro nesse nível" in texts["WhatsApp — moderado"]
    assert "13,75%" in texts["WhatsApp — arrojado/exterior"]
    assert "Se preferir, me sinaliza melhor horário para contato." in \
        texts["WhatsApp — conservador"]
    for text in texts.values():
        assert "aquele saldo" not in text.lower()
    assert "CDB" in texts["WhatsApp — conservador"]
    assert "debênture incentivada" in texts["WhatsApp — moderado"]
    assert "CRI" in texts["WhatsApp — arrojado/exterior"]
    for text in texts.values():
        assert "carteira" not in text.lower()
        assert "continua o mesmo" not in text.lower()
    assert len({texts[k] for k in texts}) == 5
    for key in ("WhatsApp — conservador", "WhatsApp — moderado",
                "WhatsApp — arrojado/exterior"):
        assert len(texts[key]) <= 850  # curto: cabe numa tela de WhatsApp
        assert "[nome]" in texts[key]  # personalização explícita p/ o assessor


def test_conversa_cenario_escolhe_abertura_e_pergunta():
    assert abertura.client_scenario(_FATOS_2012) == "alta"
    queda = dict(_FATOS_2012, ibov_var_pct=-2.14, ptax_var_pct=1.42)
    assert abertura.client_scenario(queda) == "queda"
    textos_queda = abertura.conversation_texts(queda)
    assert "queda" in textos_queda["WhatsApp — conservador"]
    assert "não depende do pregão" in textos_queda["WhatsApp — conservador"]
    # pergunta é de captação: não presume nada do cliente
    assert "vencimento" in textos_queda["Pergunta para abrir a conversa"]
    # semana de Copom/Focus e dado novo têm prioridade sobre o fechamento
    assert abertura.client_scenario(
        dict(queda, agenda="Copom (10/12, em 2 dias)")) == "copom_focus"
    # Focus de rotina na agenda não sequestra a conversa da semana
    assert abertura.client_scenario(
        dict(_FATOS_2012, agenda="Focus (expectativas) (21 DEZ)")) == "alta"
    assert abertura.client_scenario(
        dict(queda, new_data="IPCA de novembro em 0,18% (10/12).")) == "dado_novo"
    calmo = dict(_FATOS_2012, ibov_var_pct=0.1, ptax_var_pct=0.05)
    assert abertura.client_scenario(calmo) == "calmo"
    # legado em texto também escolhe cenário (caller antigo não quebra)
    assert abertura.client_scenario(
        {"ibov": "Ibovespa 160.000 (-1,50% vs pregão anterior, 18/12/2026)"}) == "queda"


def test_conversa_fato_ausente_nao_vira_frase_inventada():
    texts = abertura.conversation_texts({"date_label": "20/12/2026"})
    for text in texts.values():
        assert "Selic" not in text and "Ibovespa" not in text and "918" not in text
    assert "Fontes:" in texts["WhatsApp — moderado"]


def test_traducao_por_perfil_sem_recomendar_ativo():
    allocation = [{"asset_class": "Pós-fixados", "stance": "favorece"},
                  {"asset_class": "Bolsa brasileira", "stance": "neutro"}]
    profiles = abertura.profile_translation(allocation)
    assert profiles[0]["profile"].startswith("Conservador")
    assert "Pós-fixados: favorece" in profiles[0]["reading"]


def test_nucleos_externo_sem_base_devolve_ausencia(tmp_path):
    assert abertura.nucleos_rows(tmp_path) is None
    assert abertura.externo_rows(tmp_path) == []


def test_nucleos_rows_com_base_sintetica(tmp_path):
    dates = pd.date_range("2025-12-01", periods=13, freq="MS")
    for label, relative in abertura._NUCLEOS:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame({"data": dates.strftime("%Y-%m-%d"), "valor": [0.3] * 13}).to_csv(path, index=False)
    dif = tmp_path / "data/precos/ipca_difusao.csv"
    pd.DataFrame({"data": dates.strftime("%Y-%m-%d"), "valor": [55.0] * 13}).to_csv(dif, index=False)
    result = abertura.nucleos_rows(tmp_path)
    assert len(result["rows"]) == 5 and "55,0%" in result["difusao"]


# ------------------------------------------------------------- coletor
def test_coletor_codigos_sgs_conferidos():
    assert nucleos.SERIES["nucleo_ex0"]["codigo"] == 11427
    assert nucleos.SERIES["nucleo_ex3"]["codigo"] == 27839
    assert nucleos.SERIES["nucleo_ms"]["codigo"] == 4466
    assert nucleos.SERIES["nucleo_dp"]["codigo"] == 16122
    assert nucleos.SERIES["nucleo_p55"]["codigo"] == 28750
    assert nucleos.SERIES["difusao"]["codigo"] == 21379
    assert nucleos.SERIES["transacoes_correntes"]["codigo"] == 22701
    assert nucleos.SERIES["idp"]["codigo"] == 22885
    assert nucleos.SERIES["reservas"]["codigo"] == 3546


def test_coletor_anti_sobrescrita_vazia_e_regressao(tmp_path):
    good = pd.DataFrame({"data": ["2026-10-01", "2026-11-01"], "valor": [0.2, 0.3]})
    path = nucleos.salvar_serie("nucleo_ms", good, base_dir=tmp_path)
    original = path.read_bytes()
    with pytest.raises(ValueError):
        nucleos.salvar_serie("nucleo_ms", pd.DataFrame(columns=["data", "valor"]), base_dir=tmp_path)
    older = pd.DataFrame({"data": ["2026-09-01"], "valor": [0.1]})
    with pytest.raises(RuntimeError):
        nucleos.salvar_serie("nucleo_ms", older, base_dir=tmp_path)
    assert path.read_bytes() == original  # cache bom intacto


def test_coletor_sem_rede_no_runtime(monkeypatch):
    monkeypatch.setattr(nucleos, "ALLOW_NETWORK", False)
    with pytest.raises(RuntimeError):
        nucleos.baixar_serie("difusao")


def test_auditoria_base_nova_ausente_nao_bloqueia(tmp_path):
    spec = DatasetSpec("Núcleos e difusão IPCA", "data/precos/ipca_difusao.csv",
                       ("data",), 75, 120, 24, bloqueante=False)
    result = check_dataset(spec, tmp_path, pd.Timestamp("2026-12-20"))
    assert result["estado"] == "atencao"  # ocultada, site não trava
    blocking = DatasetSpec("Selic", "data/x.csv", ("data",), 4, 10, 2)
    assert check_dataset(blocking, tmp_path, pd.Timestamp("2026-12-20"))["estado"] == "erro"


def test_apptest_hoje_abertura_do_assessor(tmp_path):
    import json

    from streamlit.testing.v1 import AppTest

    payload = json.loads((ROOT / "data" / "status_painel.json").read_text(encoding="utf-8"))
    payload["gerado_em"] = pd.Timestamp.now(tz="America/Sao_Paulo").isoformat()
    for fonte in payload["fontes"]:
        fonte["estado"] = "ok"
        fonte["referencia"] = pd.Timestamp.now().strftime("%Y-%m-%d")
    path = tmp_path / "status.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    code = (f"import indicadores_macro_br as app\nfrom pathlib import Path\n"
            f"app.DATA_STATUS_JSON = Path({str(path)!r})\napp.main()")
    at = AppTest.from_string(code, default_timeout=60)
    at.session_state["primary_navigation"] = "Hoje"
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    text = " ".join(str(m.value) for m in at.markdown)
    for marker in ("HOJE EM 3 MINUTOS", "Regime", "O que mudou — fechamento anterior",
                   "Agenda do dia e próximos", "Overnight global — resumo", "Nikkei 225",
                   "Conversa pronta para o cliente", "sem tempo real"):
        assert marker in text, marker
    # unificação: detalhe desceu da home (régua/núcleos → Brasil, perfil → Alocação)
    for moved in ("Régua do juro real", "Tradução por perfil",
                  "Inflação subjacente — núcleos e difusão", "Matriz de investimentos"):
        assert moved not in text, moved
    code_text = " ".join(str(c.value) for c in at.code)
    assert "Bom dia, [nome]." in code_text and "sem recomendação" in code_text


def test_montador_front_na_voz_do_wallace():
    """Montador (app.js): pergunta direta, 3 modelos, sem robô."""
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent
          / "front" / "app.js").read_text(encoding="utf-8")
    # Frase do dia vem do arquivo (montador_dia), não de texto
    # congelado no front; voz: pergunta direta + horário.
    assert "montador_dia" in js and "estadoFraseDia" in js
    assert "Me sinaliza o melhor horário" in (
        Path(__file__).resolve().parent.parent
        / "data/montador/frases_dia.json").read_text(encoding="utf-8")
    # conta só com taxa/prazo digitados; sem produto, sem taxa inventada
    assert "contaProduto" in js and "líquidos de IR" in js
    # parágrafos com linha em branco (tela e cópia) — Wallace 20/12 19:21
    assert '.join("\\n\\n")' in js
    css = (Path(__file__).resolve().parent.parent / "front" / "app.css").read_text(encoding="utf-8")
    assert "white-space:pre-wrap" in css
    assert "aquele saldo" not in js.lower()
    assert "Aquele saldo" not in js
    # Wallace 19:30: "sem compromisso" é fuleiro pra alta renda
    for banido in ("sem compromisso", "sem pressa", "rapidinho"):
        assert banido not in js.lower(), banido
    abertura_py = (Path(__file__).resolve().parent.parent
                   / "abertura_assessor.py").read_text(encoding="utf-8")
    for banido in ("sem compromisso", "sem pressa", "rapidinho"):
        assert banido not in abertura_py.lower(), banido

def test_conta_produto_casos_conferidos():
    js = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    # 115% do CDI NÃO é 115% ao ano: parser exige padrão % CDI e usa CDI da base
    assert "%\\s*(?:do\\s+)?cdi" in js
    assert "achados.length !== 1" in js  # ambíguo -> sem número
    assert "se o CDI ficar em" in js and "se a inflação ficar em" in js
    assert "isentos de IR" in js


def test_overnight_semana_e_spark_com_historico_asia_europa(monkeypatch):
    """Regressão 21/12: Nikkei/Stoxx sem semana/gráfico (snapshot-only)."""
    datas = pd.bdate_range("2026-11-16", periods=24)
    frame = pd.DataFrame({"data": datas})
    for col, base in [("nikkei", 60000.0), ("stoxx600", 63.0), ("dax", 25000.0)]:
        frame[f"{col}_nivel"] = [base * (1 + 0.001 * i) for i in range(24)]
        frame[f"{col}_var_pct"] = 0.1
        frame[f"{col}_data_ref"] = datas
    monkeypatch.setattr(term, "_world_frame", lambda root: frame)
    rows = {r["label"]: r for r in abertura.overnight_rows(ROOT, today=datas[-1] + pd.Timedelta(hours=20))}
    for label in ("Nikkei 225", "Stoxx 600 (ETF)", "DAX"):
        assert "na semana" in rows[label]["week_text"], label
        assert len(rows[label]["spark"]) == 24, label


def test_spark_sem_data_ref_nao_vira_ultimo_ponto(monkeypatch):
    """Regressão 21/12: linha antiga sem data_ref virava chave "NaT", que
    ordena depois de qualquer data e entrava como último ponto falso
    (Ouro 4.489 contra fechamento 3.678; Brent 69,56 contra 87,80)."""
    datas = pd.bdate_range("2026-11-16", periods=24)
    frame = pd.DataFrame({"data": list(datas) + [pd.Timestamp("2026-05-31")]})
    frame["ouro_usd"] = [3600.0 + i for i in range(24)] + [4489.29]
    frame["ouro_var_pct"] = -1.52
    frame["ouro_data_ref"] = list(datas) + [None]
    monkeypatch.setattr(term, "_world_frame", lambda root: frame)
    rows = {r["label"]: r for r in abertura.overnight_rows(ROOT, today=datas[-1] + pd.Timedelta(hours=20))}
    spark = rows["Ouro"]["spark"]
    assert len(spark) == 24
    assert spark[-1] == 3623.0  # último fechamento, não o ponto sem data
    assert 4489.29 not in spark


def test_grafico_la_fora_e_a_semana_do_pill(monkeypatch):
    """Regressão 21/12: S&P gráfico vermelho (24 pregões) ao lado de
    DIA/SEMANA verdes. Gráfico agora é a semana do pill, ponto-base
    idêntico; cor verde subiu / vermelho caiu em tudo, sem âmbar/cinza."""
    datas = pd.bdate_range("2026-11-16", periods=24)
    # 18 pregões caindo de 100 -> 90, depois semana subindo 90 -> 94,33
    valores = [100 - 10 * i / 17 for i in range(18)] + \
              [90, 91, 92, 93, 94, 94.33]
    frame = pd.DataFrame({"data": datas, "sp500_nivel": valores,
                          "sp500_var_pct": 0.27, "sp500_data_ref": datas})
    monkeypatch.setattr(term, "_world_frame", lambda root: frame)
    rows = {r["label"]: r for r in abertura.overnight_rows(ROOT, today=datas[-1] + pd.Timedelta(hours=20))}
    sp = rows["S&P 500"]
    assert sp["week_delta"] > 0
    assert sp["spark"][-1] < sp["spark"][0]  # 24 pregões: caiu
    semana = sp["spark_semana"]
    assert semana[-1] > semana[0]  # gráfico da semana: subiu, igual ao pill
    assert abs((semana[-1] / semana[0] - 1) * 100
               - sp["week_delta"]) < 0.01
    js = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "Verde subiu, vermelho caiu" in js  # cards substituíram o mapa
    assert "ehValor" not in js
    assert "24 pregões — a cor dele" not in js


def test_horizontes_mapa_janela_sem_base_e_none():
    # Wallace 23/12: mapa só com variação do dia é tela de call;
    # horizonte longo só entra com base real na série datada.
    datas = pd.bdate_range("2025-01-01", "2026-12-22")
    pairs = [(d, 100 + i * 0.1) for i, d in enumerate(datas)]
    h = abertura.horizontes_de(pairs)
    assert all(h[k] is not None and h[k] > 0
               for k in ("dia", "semana", "mes", "meses3", "meses12"))
    assert h["meses12"] > h["meses3"] > h["mes"] > h["semana"] > h["dia"]
    faixa = abertura.faixa_12m_de(pairs)
    assert faixa["posicao"] == 100 and faixa["max"] > faixa["min"]
    assert len(abertura.spark_12m_de(pairs)) == 52
    # Série curta: mês/3m/12m não são estimados, faixa não é inventada.
    curto = [(d, 10.0) for d in pd.bdate_range("2026-12-01", "2026-12-22")]
    hc = abertura.horizontes_de(curto, mode="pp")
    assert hc["mes"] is None and hc["meses3"] is None
    assert hc["meses12"] is None
    assert abertura.faixa_12m_de(curto) is None
    assert abertura.spark_12m_de(curto) == []
