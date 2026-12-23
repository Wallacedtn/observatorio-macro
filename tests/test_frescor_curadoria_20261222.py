"""Regressões de 22/12/2026 (manhã): automação atrasada sem aviso,
notícias intraday velhas contraditórias, Ásia parcial rotulada
fechamento, Stoxx stale, ticker em bp com anterior = referência,
veredito óbvio e trava de frase sóbria incompleta."""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import abertura_assessor as abertura
import conteudo_curadoria as curadoria
import exportar_front
import monitorar_publicacao as monitor
import terminal_shell as term

ROOT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo("America/Sao_Paulo")


def _noticias_publicadas():
    # Manchetes reais da edição publicada de 22/12 01:03.
    linhas = [
        ("2026-12-21 12:22", "CNN Brasil",
         "Ibovespa sobe com reforma tributária e inflação dos EUA no "
         "radar; dólar cai"),
        ("2026-12-21 13:45", "Agência Brasil",
         "Mercado aumenta expectativa de inflação em 2027 e reduz a "
         "de juros"),
        ("2026-12-21 15:39", "Poder360",
         "Dólar sobe com inflação e adiamento da reforma tributária "
         "em foco"),
        ("2026-12-21 21:41", "Agência Brasil",
         "Dino pede destaque, e STF levará reforma tributária ao "
         "plenário físico"),
        ("2026-12-21 21:26", "InfoMoney",
         "Ibovespa engata 4ª alta seguida, em linha com exterior; "
         "dólar vira no final e recua"),
        ("2026-12-21 20:02", "Agência Brasil",
         "Fux acompanha Toffoli, e STF tem 2 votos para adiar reforma "
         "tributária"),
        ("2026-12-21 17:46", "Agência Brasil",
         "Toffoli homologa acordo que adia reforma tributária em "
         "dois meses"),
        ("2026-12-21 21:32", "CNN Brasil",
         "Terra Santa fecha acordo tributário com desconto de 65% "
         "sobre dívida de R$ 63,6 milhões"),
        ("2026-12-20 15:01", "CNN Brasil",
         "Irã amplia ataques para além do Estreito de Ormuz e ameaça "
         "restringir o abastecimento global de petróleo"),
    ]
    return pd.DataFrame([
        {"data": data, "titulo": titulo, "resumo": "",
         "link": f"https://exemplo/{i}", "fonte": fonte,
         "escopo": "Brasil"}
        for i, (data, fonte, titulo) in enumerate(linhas)])


def test_curadoria_agencia_topo_intraday_velho_e_dedup():
    out = curadoria.prepare_editorial_news(
        _noticias_publicadas(),
        today=pd.Timestamp("2026-12-22 09:24"), days=2)
    titulos = list(out["titulo"])
    # Agência Brasil principal abre a lista.
    assert out.iloc[0]["fonte"] == "Agência Brasil"
    assert "expectativa de inflação" in titulos[0]
    # Municipal/corporativo sem canal macro fora.
    assert not any("Terra Santa" in t for t in titulos)
    # STF/reforma em capítulos: um só, o mais recente.
    stf = [t for t in titulos if "STF" in t]
    assert len(stf) == 1 and "Dino" in stf[0]
    # Intraday velho: no máximo um, e no fim (não lidera).
    intraday = [t for t in titulos
                if "dólar cai" in t or "Dólar sobe" in t
                or "dólar vira" in t]
    assert len(intraday) == 1
    assert titulos[-1] == intraday[0]
    # Item de 2 dias não disputa o topo.
    assert "Irã" not in titulos[0]


def _status(tmp_path, gerado, noticias_ref="2026-12-22"):
    fontes = [{"nome": f"Fonte {i}", "estado": "ok"} for i in range(21)]
    fontes.append({"nome": "Notícias", "estado": "ok",
                   "referencia": noticias_ref})
    path = tmp_path / "status_painel.json"
    path.write_text(json.dumps({
        "ok": True, "status": "ok", "gerado_em": gerado,
        "resumo": {"ok": 22, "atencao": 0, "erro": 0},
        "fontes": fontes}), encoding="utf-8")
    return path


def _front_opener(gerado, noticias):
    payload = json.dumps({"gerado_em": gerado,
                          "noticias": [{"data": d} for d in noticias]})

    class FakeResp:
        status = 200
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def getcode(self):
            return 200
        def read(self, n):
            return payload.encode()
    return lambda req, timeout: FakeResp()


def test_monitor_manha_dia_util_leitura_velha_e_erro(tmp_path):
    # Contrato 23/12 (#706): frescor é cobrado no front público.
    # A auditoria local só renova na coleta de dados; cobrá-la de
    # manhã reprovava o monitor com o site fresco.
    path = _status(tmp_path, "2026-12-22T01:03:12-03:00",
                   noticias_ref="2026-12-21")
    local = monitor.check_data_status(
        path, now=datetime(2026, 12, 22, 9, 24, tzinfo=TZ))
    assert local.estado == "ok"
    # Manhã de dia útil com front parado na madrugada: erro.
    result = monitor.check_front_publicado(
        now=datetime(2026, 12, 22, 9, 24, tzinfo=TZ),
        opener=_front_opener("2026-12-22T01:03:12-03:00", ["21/12/2026"]))
    assert result.estado == "erro"
    assert "atrasado" in result.mensagem


def test_monitor_madrugada_e_fim_de_semana_nao_cobra(tmp_path):
    path = _status(tmp_path, "2026-12-22T01:03:12-03:00",
                   noticias_ref="2026-12-21")
    madrugada = monitor.check_data_status(
        path, now=datetime(2026, 12, 22, 3, 35, tzinfo=TZ))
    assert madrugada.estado == "ok"
    # Domingo de manhã com leitura de sexta à noite: sem rodada
    # programada, não é atraso.
    path2 = _status(tmp_path, "2026-12-18T18:00:00-03:00",
                    noticias_ref="2026-12-18")
    domingo = monitor.check_data_status(
        path2, now=datetime(2026, 12, 20, 9, 0, tzinfo=TZ))
    assert domingo.estado == "ok"


def test_monitor_noticias_sem_hoje_apos_9h(tmp_path):
    # Notícia de hoje é cobrada no front público a partir das 9h
    # (contrato 23/12); a referência local envelhece entre coletas.
    result = monitor.check_front_publicado(
        now=datetime(2026, 12, 22, 9, 24, tzinfo=TZ),
        opener=_front_opener("2026-12-22T08:30:00-03:00", ["21/12/2026"]))
    assert result.estado == "erro"
    assert "sem notícia de hoje" in result.mensagem


def test_overnight_parcial_e_stale_fora(monkeypatch):
    datas = pd.bdate_range("2026-12-14", periods=7)  # até 22/12
    frame = pd.DataFrame({"data": datas})
    frame["nikkei_nivel"] = [60000.0 + i for i in range(7)]
    frame["nikkei_var_pct"] = 0.5
    frame["nikkei_data_ref"] = datas  # última ref. 22/12
    frame["stoxx600_nivel"] = [63.0] * 7
    frame["stoxx600_var_pct"] = 0.1
    frame["stoxx600_data_ref"] = [pd.Timestamp("2026-12-17")] * 7
    monkeypatch.setattr(term, "_world_frame", lambda root: frame)
    rows = {r["label"]: r for r in abertura.overnight_rows(
        ROOT, today=pd.Timestamp("2026-12-22 01:03"))}
    # Ásia coletada 01:03 BRT, antes do fechamento de Tóquio.
    assert rows["Nikkei 225"]["parcial"] is True
    assert "parcial" in rows["Nikkei 225"]["group"]
    # Stoxx de 17/12: 3 dias úteis até 22/12 — fora.
    assert "Stoxx 600 (ETF)" not in rows
    # Depois do fechamento, o mesmo número é fechamento.
    rows2 = {r["label"]: r for r in abertura.overnight_rows(
        ROOT, today=pd.Timestamp("2026-12-22 08:00"))}
    assert rows2["Nikkei 225"]["parcial"] is False


def test_ticker_anterior_distinto_e_pp():
    frame = pd.DataFrame({
        "data": pd.to_datetime(
            ["2026-12-18", "2026-12-21", "2026-12-22"]),
        "ust_10y": [4.98, 5.01, 5.01],
        "ust_10y_var_pp": [0.01, 0.03, 0.03],
        "ust_10y_data_ref": ["2026-12-18", "2026-12-21",
                             "2026-12-21"]})
    value, variation, ref, anterior = term._world_last_full(
        frame, "ust_10y")
    assert str(ref)[:10] == "2026-12-21"
    assert str(anterior)[:10] == "2026-12-18"  # distinto, não o mesmo dia
    assert variation == 0.03
    # Sem anterior distinto provável, delta some.
    assert term.delta_diario(0.03, "2026-12-21", "2026-12-21") is None


def test_frase_reprovada_cobre_pra_a_gente_mercado_esperando():
    for texto in ("Topa decidir hoje?", "Tenho {produto} pra te mostrar",
                  "Me sinaliza pra gente olhar", "a gente decide",
                  "mercado esperando 0,70% na prévia"):
        assert exportar_front._frase_reprovada(texto), texto
    assert not exportar_front._frase_reprovada(
        "Hoje é o último dia antes do resultado da inflação. "
        "Tenho {produto} para te mostrar hoje e nós decidimos.")


def test_front_banner_e_defesas():
    app = (ROOT / "front" / "app.js").read_text(encoding="utf-8")
    assert "bannerFrescorHTML" in app
    assert "Automação atrasada nesta manhã" in app
    assert "banner-atraso" in (ROOT / "front" / "app.css").read_text(
        encoding="utf-8")
    # Montador sóbrio no front: sem pra/a gente nas frases ao cliente.
    assert "pra gente" not in app and "pra te mostrar" not in app
    assert "A gente entra" not in app
    assert "Entramos agora e realizamos quando o ciclo virar" in app
