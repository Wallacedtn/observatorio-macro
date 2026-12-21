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
