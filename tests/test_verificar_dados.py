import json

import pandas as pd

from verificar_dados import (
    DatasetSpec, audit_datasets, check_agenda, check_dataset,
    write_status)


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


def test_check_dataset_nao_bloqueante_oculta_base_defasada(tmp_path):
    path = tmp_path / "data" / "serie.csv"
    path.parent.mkdir(parents=True)
    pd.DataFrame({"data": ["2026-06-01", "2026-06-02"], "valor": [1, 2]}).to_csv(path, index=False)
    spec = DatasetSpec(
        "Série opcional",
        "data/serie.csv",
        ("data",),
        3,
        7,
        2,
        bloqueante=False,
    )

    result = check_dataset(spec, tmp_path, pd.Timestamp("2026-07-14"))

    assert result["estado"] == "atencao"
    assert "indicador ocultado" in result["mensagem"]


def test_check_dataset_usa_referencias_reais_e_ignora_snapshot_vazio(tmp_path):
    path = tmp_path / "data" / "mercados.csv"
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "data": ["2026-07-10", "2026-07-31"],
            "sp500_data_ref": ["2026-07-10", None],
            "vix_data_ref": ["2026-07-11", None],
        }
    ).to_csv(path, index=False)
    spec = DatasetSpec(
        "Mercados globais",
        "data/mercados.csv",
        ("sp500_data_ref", "vix_data_ref"),
        4,
        10,
        2,
        bloqueante=False,
    )

    result = check_dataset(spec, tmp_path, pd.Timestamp("2026-07-31"))

    assert result["estado"] == "atencao"
    assert result["referencia"] == "2026-07-11"
    assert "indicador ocultado" in result["mensagem"]


def test_curva_anbima_usa_data_economica_e_nao_data_do_download(tmp_path):
    path = tmp_path / "data" / "curva.csv"
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "data_curva": ["2026-07-30", "2026-07-31"],
            "data_ref": ["2026-08-01", "2026-08-01"],
            "vertice": [126, 252],
        }
    ).to_csv(path, index=False)
    spec = DatasetSpec("Curvas ANBIMA", "data/curva.csv", ("data_curva",), 4, 10, 2)

    result = check_dataset(spec, tmp_path, pd.Timestamp("2026-08-01"))

    assert result["estado"] == "ok"
    assert result["referencia"] == "2026-07-31"


def test_check_dataset_normaliza_referencias_com_e_sem_fuso(tmp_path):
    path = tmp_path / "data" / "serie.csv"
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "data_ref_a": ["2026-07-12", None],
            "data_ref_b": [None, "2026-07-13T21:00:00+00:00"],
        }
    ).to_csv(path, index=False)
    spec = DatasetSpec("Série teste", "data/serie.csv", ("data_ref_a", "data_ref_b"), 3, 7, 2)

    result = check_dataset(spec, tmp_path, pd.Timestamp("2026-07-14"))

    assert result["estado"] == "ok"
    assert result["referencia"] == "2026-07-13"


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
            "evento": ["Brasil: IPCA (IBGE)", "EUA: CPI", "Brasil: Copom (reunião)",
                       "Europa: HICP", "Brasil: Focus (expectativas)", "EUA: PIB"],
            "fonte": ["IBGE", "BLS", "BCB", "Eurostat", "BCB", "BEA"],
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


def _agenda_tmp(tmp_path, eventos, status=None):
    agenda_dir = tmp_path / "data" / "agenda"
    agenda_dir.mkdir(parents=True)
    pd.DataFrame(eventos).to_csv(
        agenda_dir / "agenda_releases.csv", index=False)
    (agenda_dir / "status_agenda_releases.json").write_text(
        json.dumps(status or {"ok": True,
                              "gerado_em": "2026-07-14T08:00:00"}),
        encoding="utf-8")
    return check_agenda(tmp_path, pd.Timestamp("2026-07-14"))


def test_auditoria_reprova_agenda_parcial_so_estrangeira(tmp_path):
    # 6 eventos em 30d, status ok e fresco — mas nenhum essencial BR.
    resultado = _agenda_tmp(tmp_path, {
        "data": pd.date_range("2026-07-15", periods=6, freq="D"),
        "regiao": ["US"] * 6,
        "evento": ["EUA: CPI"] * 6,
        "fonte": ["BLS"] * 6,
    })
    assert resultado["estado"] == "erro"
    assert "parcial" in resultado["mensagem"]
    assert resultado["faltam_essenciais_br"] == [
        "IBGE: IPCA/IPCA-15", "BCB: Copom"]


def test_auditoria_reprova_br_sem_essencial_e_status_ausente(tmp_path):
    # BR presente mas só PMC/Focus; e status legado ok com ausente.
    resultado = _agenda_tmp(tmp_path, {
        "data": pd.date_range("2026-07-15", periods=6, freq="D"),
        "regiao": ["BR", "BR", "US", "US", "EU", "EU"],
        "evento": ["Brasil: varejo PMC (IBGE)",
                   "Brasil: Focus (expectativas)",
                   "EUA: CPI", "EUA: PIB", "Europa: HICP", "Europa: PIB"],
        "fonte": ["IBGE", "BCB", "BLS", "BEA", "Eurostat", "Eurostat"],
    }, status={"ok": True, "gerado_em": "2026-07-14T08:00:00",
               "fontes": {"IBGE_ausente": 1}})
    assert resultado["estado"] == "erro"
    assert "parcial" in resultado["mensagem"]


def test_dpf_ultimo_rmd_nao_vira_atencao_antes_da_proxima_divulgacao(tmp_path):
    # Estoque de out/2026 divulgado no RMD de 30/11/2026; o de
    # novembro só sai no fim de dezembro. Em 22/12 (82 dias da
    # referência) é a última divulgação oficial: ok, não atenção.
    from verificar_dados import DATASETS

    spec = next(s for s in DATASETS
                if s.nome == "Dívida Pública Federal (estoque)")
    path = tmp_path / spec.arquivo
    path.parent.mkdir(parents=True)
    datas = pd.date_range("2024-11-01", periods=24, freq="MS")
    pd.DataFrame({"data": datas.strftime("%Y-%m-%d"),
                  "valor": [9.5] * 24}).to_csv(path, index=False)

    assert check_dataset(spec, tmp_path,
                         pd.Timestamp("2026-12-22"))["estado"] == "ok"
    # Passou da divulgação seguinte + folga: atenção.
    assert check_dataset(spec, tmp_path,
                         pd.Timestamp("2027-01-10"))["estado"] == "atencao"
    # Ciclo inteiro perdido: oculta (não bloqueante).
    velho = check_dataset(spec, tmp_path, pd.Timestamp("2027-02-05"))
    assert velho["estado"] == "atencao"
    assert "ocultado" in velho["mensagem"]
