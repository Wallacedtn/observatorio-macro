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
