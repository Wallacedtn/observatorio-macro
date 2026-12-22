from pathlib import Path

import pytest

import agenda_releases


def test_coleta_vazia_preserva_agenda_e_status_anteriores(tmp_path: Path, monkeypatch):
    csv_path = tmp_path / "agenda_releases.csv"
    status_path = tmp_path / "status_agenda_releases.json"
    csv_original = b"data,evento\n2026-12-21,IPCA-15\n"
    status_original = b'{"ok": true, "gerado_em": "2026-12-20T11:06:00"}\n'
    csv_path.write_bytes(csv_original)
    status_path.write_bytes(status_original)

    def sem_rede(*args, **kwargs):
        raise RuntimeError("rede desligada")

    monkeypatch.setattr(agenda_releases, "_fetch_text", sem_rede)
    monkeypatch.setattr(agenda_releases, "_fetch_json", sem_rede)

    with pytest.raises(RuntimeError, match="agenda anterior preservada"):
        agenda_releases.atualizar_agenda_releases_csv(csv_path, status_path)

    assert csv_path.read_bytes() == csv_original
    assert status_path.read_bytes() == status_original


def test_ibge_api_calendario_macro_e_horario_brasilia():
    """Fixture no formato real da API v3 (data_divulgacao em UTC).

    Regressão 2026-12-20: o HTML do IBGE (anti-bot) devolvia 0 eventos,
    a agenda saía sem IPCA e a grade dizia "sem divulgação prevista".
    """
    payload = {"count": 5, "totalPages": 1, "items": [
        {"titulo": "Índice Nacional de Preços ao Consumidor Amplo 15",
         "data_divulgacao": "23/12/2026 12:00:00",
         "alias_produto": "indice-nacional-de-precos-ao-consumidor-amplo-15",
         "mes_referencia_inicio": 12, "ano_referencia_inicio": 2026},
        {"titulo": "Índice Nacional de Preços ao Consumidor Amplo",
         "data_divulgacao": "12/01/2027 12:00:00",
         "alias_produto": "indice-nacional-de-precos-ao-consumidor-amplo",
         "mes_referencia_inicio": 12, "ano_referencia_inicio": 2026},
        {"titulo": "Índice Nacional de Preços ao Consumidor Amplo Especial",
         "data_divulgacao": "23/12/2026 12:00:00",
         "alias_produto":
             "indice-nacional-de-precos-ao-consumidor-amplo-especial",
         "mes_referencia_inicio": 10, "ano_referencia_inicio": 2026},
        {"titulo": "Pesquisa Mensal de Comércio",
         "data_divulgacao": "15/01/2027 12:00:00",
         "alias_produto": "pesquisa-mensal-de-comercio",
         "mes_referencia_inicio": 11, "ano_referencia_inicio": 2026},
        {"titulo": "Prognóstico da Safra",
         "data_divulgacao": "14/01/2027 12:00:00",
         "alias_produto": "prognostico-da-safra",
         "mes_referencia_inicio": 0, "ano_referencia_inicio": 2027},
    ]}
    df = agenda_releases._parse_ibge_calendario_api(payload)
    eventos = dict(zip(df["evento"], df["data"]))
    # IPCA-E e safra fora; IPCA e IPCA-15 distinguíveis pelo nome
    assert eventos == {
        "Brasil: IPCA-15 (IBGE)": "2026-12-23",
        "Brasil: IPCA (IBGE)": "2027-01-12",
        "Brasil: varejo PMC (IBGE)": "2027-01-15",
    }
    # 12:00 UTC = 09:00 em Brasília, horário oficial de divulgação
    assert set(df["hora_local"]) == {"09:00"}
    assert set(df["fonte"]) == {"IBGE"}


def test_ibge_fallback_conhecido_quando_api_e_html_zeram():
    """Regressão 21/12/2026: coleta sucesso, agenda publicada sem IBGE.

    A exceção da API era engolida (fontes=0, sem log) e a trava de
    preservação não tinha o que preservar (anterior já sem IBGE).
    Fallback = calendário oficial conhecido, só datas futuras.
    """
    from datetime import date
    df = agenda_releases._ibge_calendario_conhecido(date(2026, 12, 21))
    eventos = dict(zip(df["evento"], df["data"]))
    assert eventos["Brasil: IPCA-15 (IBGE)"] == "2026-12-23"
    assert eventos["Brasil: IPCA (IBGE)"] == "2027-01-12"
    assert "2026-12-29" in set(df["data"])  # PNAD
    assert set(df["hora_local"]) == {"09:00"}
    # expira sozinho: depois da última data conhecida, nada inventado
    assert agenda_releases._ibge_calendario_conhecido(
        date(2027, 3, 3)).empty


# --- Agenda parcial: retorno sem evento brasileiro essencial ---------
# Essencial = IPCA/IPCA-15 futuro (IBGE) + Copom futuro (BCB). Retorno
# cheio de EUA/Europa, ou BR só com PMC/Focus, não aprova nem publica.

import json
from datetime import date, timedelta

import pandas as pd


def _linha(dias, evento, fonte, regiao="BR"):
    return {
        "data": (date.today() + timedelta(days=dias)).isoformat(),
        "hora_local": "09:00", "timezone": "America/Sao_Paulo",
        "regiao": regiao, "pais": "Brasil" if regiao == "BR" else "EUA",
        "evento": evento, "referencia": "", "tipo": "macro",
        "importancia": "alta", "fonte": fonte, "url": "",
    }


def _estrangeiros():
    return pd.DataFrame([
        _linha(d, f"EUA: evento {d}", "BLS", "US")
        for d in (1, 3, 5, 7, 9, 11)])


def _mock_coleta(monkeypatch, ibge, bcb_por_categoria):
    """BLS estrangeiro cheio; IBGE/BCB conforme o cenário; resto cai."""
    def fake_fetch_text(url, timeout=20):
        if url == agenda_releases.BLS_ICS_URL:
            return "bls"
        if "bcb.gov.br" in str(url):
            return "bcb"
        raise RuntimeError("sem rede no teste")

    def fake_fetch_json(*args, **kwargs):
        raise RuntimeError("sem rede no teste")

    def fake_bcb(texto, nome_calendario):
        resultado = bcb_por_categoria.get(nome_calendario)
        if isinstance(resultado, Exception):
            raise resultado
        return resultado if resultado is not None else pd.DataFrame()

    monkeypatch.setattr(agenda_releases, "_fetch_text", fake_fetch_text)
    monkeypatch.setattr(agenda_releases, "_fetch_json", fake_fetch_json)
    monkeypatch.setattr(agenda_releases, "_parse_bls_ics",
                        lambda texto: _estrangeiros())
    monkeypatch.setattr(agenda_releases, "_parse_bcb_ics", fake_bcb)
    if isinstance(ibge, Exception):
        def ibge_cai():
            raise ibge
        monkeypatch.setattr(agenda_releases,
                            "_fetch_ibge_calendario_api", ibge_cai)
    else:
        monkeypatch.setattr(agenda_releases,
                            "_fetch_ibge_calendario_api", lambda: ibge)


def _anterior(tmp_path, linhas):
    csv_path = tmp_path / "agenda_releases.csv"
    status_path = tmp_path / "status_agenda_releases.json"
    pd.DataFrame(linhas).to_csv(csv_path, index=False)
    status_path.write_text(
        '{"ok": true, "gerado_em": "2026-12-20T11:06:00"}\n',
        encoding="utf-8")
    return csv_path, status_path


def test_faltam_essenciais_br_ipca_e_e_passado_nao_contam():
    hoje = date(2026, 12, 21)
    parcial = pd.DataFrame([
        _linha(2, "Brasil: IPCA-E (IBGE)", "IBGE"),
        _linha(4, "Brasil: varejo PMC (IBGE)", "IBGE"),
        _linha(6, "Brasil: Focus (expectativas)", "BCB"),
    ])
    # datas relativas a hoje real; fixa a janela no helper
    parcial["data"] = ["2026-12-23", "2026-12-25", "2026-12-27"]
    assert agenda_releases._faltam_essenciais_br(parcial, hoje) == [
        "IBGE: IPCA/IPCA-15", "BCB: Copom"]
    completa = pd.DataFrame([
        {**_linha(0, "Brasil: IPCA (IBGE)", "IBGE"),
         "data": "2027-01-12"},
        {**_linha(0, "Brasil: Copom (reunião)", "BCB"),
         "data": "2027-01-27"},
    ])
    assert agenda_releases._faltam_essenciais_br(completa, hoje) == []


def test_parcial_sem_copom_e_sem_anterior_preserva_e_nao_publica(
        tmp_path, monkeypatch):
    # IBGE ok, BCB só Focus, anterior também sem Copom: não publica.
    csv_path, status_path = _anterior(tmp_path, [
        _linha(10, "Brasil: Focus (expectativas)", "BCB")])
    csv_original, status_original = (csv_path.read_bytes(),
                                     status_path.read_bytes())
    _mock_coleta(
        monkeypatch,
        ibge=pd.DataFrame([_linha(5, "Brasil: IPCA (IBGE)", "IBGE")]),
        bcb_por_categoria={
            "Focus": pd.DataFrame(
                [_linha(2, "Brasil: Focus (expectativas)", "BCB")])})
    with pytest.raises(RuntimeError, match="essencial.*BCB: Copom|"
                       "BCB: Copom.*agenda anterior preservada"):
        agenda_releases.atualizar_agenda_releases_csv(csv_path, status_path)
    assert csv_path.read_bytes() == csv_original
    assert status_path.read_bytes() == status_original


def test_parcial_ibge_sem_ipca_preserva_anterior_e_declara(
        tmp_path, monkeypatch):
    # IBGE voltou só com PMC; IPCA da agenda anterior entra preservado
    # e o status confessa parcial + preservação (não finge coleta cheia).
    csv_path, status_path = _anterior(tmp_path, [
        _linha(5, "Brasil: IPCA (IBGE)", "IBGE"),
        _linha(20, "Brasil: Copom (reunião)", "BCB")])
    _mock_coleta(
        monkeypatch,
        ibge=pd.DataFrame([_linha(8, "Brasil: varejo PMC (IBGE)", "IBGE")]),
        bcb_por_categoria={
            "Reuniões do Copom": pd.DataFrame(
                [_linha(20, "Brasil: Copom (reunião)", "BCB")])})
    agenda_releases.atualizar_agenda_releases_csv(csv_path, status_path)
    publicado = pd.read_csv(csv_path, dtype=str)
    assert "Brasil: IPCA (IBGE)" in set(publicado["evento"])
    status = json.loads(status_path.read_text(encoding="utf-8"))
    assert status["ok"] is True
    assert status["fontes"]["IBGE_parcial"] == 1
    assert status["fontes"]["IBGE_preservado"] >= 1
    assert "preservado da agenda anterior" in status["observacao"]


def test_so_estrangeiro_com_anterior_valida_mescla_e_declara(
        tmp_path, monkeypatch):
    csv_path, status_path = _anterior(tmp_path, [
        _linha(5, "Brasil: IPCA-15 (IBGE)", "IBGE"),
        _linha(20, "Brasil: Copom (reunião)", "BCB")])
    _mock_coleta(monkeypatch, ibge=RuntimeError("IBGE fora"),
                 bcb_por_categoria={})
    agenda_releases.atualizar_agenda_releases_csv(csv_path, status_path)
    publicado = pd.read_csv(csv_path, dtype=str)
    assert {"Brasil: IPCA-15 (IBGE)",
            "Brasil: Copom (reunião)"} <= set(publicado["evento"])
    status = json.loads(status_path.read_text(encoding="utf-8"))
    assert status["fontes"]["IBGE_preservado"] >= 1
    assert status["fontes"]["BCB_preservado"] >= 1


def test_coleta_total_vazia_nao_republica_anterior_com_status_novo(
        tmp_path, monkeypatch):
    # Anterior completa e com 5+ eventos próximos: mesmo assim coleta
    # vazia levanta e não carimba gerado_em novo sobre dado velho.
    csv_path, status_path = _anterior(tmp_path, [
        _linha(5, "Brasil: IPCA (IBGE)", "IBGE"),
        _linha(20, "Brasil: Copom (reunião)", "BCB"),
        *[_linha(d, f"EUA: evento {d}", "BLS", "US")
          for d in (1, 3, 7, 9)]])
    csv_original, status_original = (csv_path.read_bytes(),
                                     status_path.read_bytes())

    def sem_rede(*args, **kwargs):
        raise RuntimeError("rede desligada")

    monkeypatch.setattr(agenda_releases, "_fetch_text", sem_rede)
    monkeypatch.setattr(agenda_releases, "_fetch_json", sem_rede)
    with pytest.raises(RuntimeError, match="agenda anterior preservada"):
        agenda_releases.atualizar_agenda_releases_csv(csv_path, status_path)
    assert csv_path.read_bytes() == csv_original
    assert status_path.read_bytes() == status_original


def test_bcb_categoria_falha_nao_descarta_demais(tmp_path, monkeypatch):
    csv_path, status_path = _anterior(tmp_path, [
        _linha(5, "Brasil: IPCA (IBGE)", "IBGE")])
    _mock_coleta(
        monkeypatch,
        ibge=pd.DataFrame([_linha(5, "Brasil: IPCA (IBGE)", "IBGE")]),
        bcb_por_categoria={
            "Reuniões do Copom": pd.DataFrame(
                [_linha(20, "Brasil: Copom (reunião)", "BCB")]),
            "Atas e Comunicados do Copom": RuntimeError("BCB 503"),
            "Focus": pd.DataFrame(
                [_linha(2, "Brasil: Focus (expectativas)", "BCB")])})
    agenda_releases.atualizar_agenda_releases_csv(csv_path, status_path)
    status = json.loads(status_path.read_text(encoding="utf-8"))
    assert status["ok"] is True
    assert status["fontes"]["BCB_categorias_falhas"] == [
        "Atas e Comunicados do Copom"]
    assert "Atas e Comunicados do Copom" in status["observacao"]


def test_status_legado_ok_com_ausente_nao_valida(tmp_path):
    status_path = tmp_path / "status.json"
    status_path.write_text(json.dumps({
        "ok": True, "gerado_em": "2026-12-21T10:00:00",
        "fontes": {"IBGE_ausente": 1}}), encoding="utf-8")
    with pytest.raises(RuntimeError, match="parcial"):
        agenda_releases.validar_status_agenda_releases_ou_erro(status_path)
