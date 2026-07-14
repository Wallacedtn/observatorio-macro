import json

import pandas as pd

from verificar_dados import DatasetSpec, audit_datasets, check_dataset, write_status


def _spec() -> DatasetSpec:
    return DatasetSpec("Série teste", "data/serie.csv", ("data",), 3, 7, 2)


def test_check_dataset_classifica_base_atual(tmp_path):
    path = tmp_path / "data" / "serie.csv"
    path.parent.mkdir(parents=True)
    pd.DataFrame({"data": ["2026-07-12", "2026-07-13"], "valor": [1, 2]}).to_csv(path, index=False)

    result = check_dataset(_spec(), tmp_path, pd.Timestamp("2026-07-14"))

    assert result["estado"] == "ok"
    assert result["referencia"] == "2026-07-13"
    assert result["linhas"] == 2


def test_check_dataset_bloqueia_base_defasada(tmp_path):
    path = tmp_path / "data" / "serie.csv"
    path.parent.mkdir(parents=True)
    pd.DataFrame({"data": ["2026-06-01", "2026-06-02"], "valor": [1, 2]}).to_csv(path, index=False)

    result = check_dataset(_spec(), tmp_path, pd.Timestamp("2026-07-14"))

    assert result["estado"] == "erro"
    assert "defasagem crítica" in result["mensagem"]


def test_auditoria_exige_cobertura_futura_da_agenda(tmp_path):
    data_dir = tmp_path / "data"
    agenda_dir = data_dir / "agenda"
    agenda_dir.mkdir(parents=True)
    series_path = data_dir / "serie.csv"
    pd.DataFrame({"data": ["2026-07-12", "2026-07-13"], "valor": [1, 2]}).to_csv(series_path, index=False)
    pd.DataFrame(
        {
            "data": pd.date_range("2026-07-15", periods=6, freq="D"),
            "regiao": ["BR", "US", "BR", "EU", "BR", "US"],
        }
    ).to_csv(agenda_dir / "agenda_releases.csv", index=False)
    (agenda_dir / "status_agenda_releases.json").write_text(
        json.dumps({"gerado_em": "2026-07-14T08:00:00"}),
        encoding="utf-8",
    )

    payload = audit_datasets(tmp_path, pd.Timestamp("2026-07-14"), specs=(_spec(),))

    assert payload["ok"] is True
    assert payload["status"] == "ok"
    assert payload["resumo"] == {"ok": 2, "atencao": 0, "erro": 0}


def test_write_status_preserva_portugues(tmp_path):
    path = tmp_path / "status.json"
    write_status({"mensagem": "atenção"}, path)

    assert json.loads(path.read_text(encoding="utf-8"))["mensagem"] == "atenção"
