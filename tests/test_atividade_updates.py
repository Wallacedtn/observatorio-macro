from pathlib import Path

import pandas as pd
import pytest

import atividade_ibge
import ibcbr_bcb


def _atividade_frame(refs: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "data": pd.to_datetime(refs),
            "var_mom": [0.1] * len(refs),
            "acum_ano": [1.0] * len(refs),
            "acum_12m": [2.0] * len(refs),
        }
    )


def _ibc_frame(refs: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        {"data": pd.to_datetime(refs), "valor": [110.0 + i for i in range(len(refs))]}
    )


def test_ibge_nao_substitui_cache_por_resposta_vazia(tmp_path: Path) -> None:
    path = tmp_path / "pms.csv"
    original = _atividade_frame(["2026-03-01", "2026-04-01"])
    original.to_csv(path, index=False)
    before = path.read_bytes()

    with pytest.raises(RuntimeError, match="série vazia"):
        atividade_ibge._validar_e_salvar(pd.DataFrame(), path, "PMS")

    assert path.read_bytes() == before


def test_ibge_nao_regride_mes_de_referencia(tmp_path: Path) -> None:
    path = tmp_path / "pmc.csv"
    _atividade_frame(["2026-04-01"]).to_csv(path, index=False)

    with pytest.raises(RuntimeError, match="antes do cache"):
        atividade_ibge._validar_e_salvar(
            _atividade_frame(["2026-03-01"]), path, "PMC"
        )

    saved = pd.read_csv(path)
    assert saved["data"].iloc[-1].startswith("2026-04")


def test_ibge_grava_somente_serie_completa(tmp_path: Path) -> None:
    path = tmp_path / "pim.csv"
    result = atividade_ibge._validar_e_salvar(
        _atividade_frame(["2026-04-01", "2026-05-01"]), path, "PIM-PF"
    )

    assert result["data"].max() == pd.Timestamp("2026-05-01")
    assert not Path(str(path) + ".tmp").exists()


def test_ibcbr_grava_sa_e_nsa_em_destinos_customizados(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sa = _ibc_frame(["2026-03-01", "2026-04-01"])
    nsa = _ibc_frame(["2026-03-01", "2026-04-01"])

    def fake_download(code: int, *_args) -> pd.DataFrame:
        return sa.copy() if code == ibcbr_bcb.SERIE_IBCBR_SA else nsa.copy()

    monkeypatch.setattr(ibcbr_bcb, "_baixar_serie_sgs_para_df", fake_download)
    sa_path = tmp_path / "ibc.csv"
    nsa_path = tmp_path / "ibc_nsa.csv"

    result = ibcbr_bcb.atualizar_ibcbr_csv(
        data_final="13/07/2026", out_path=sa_path, out_path_nsa=nsa_path
    )

    assert result == sa_path
    assert pd.to_datetime(pd.read_csv(sa_path)["data"]).max() == pd.Timestamp("2026-04-01")
    assert pd.to_datetime(pd.read_csv(nsa_path)["data"]).max() == pd.Timestamp("2026-04-01")


def test_ibcbr_preserva_caches_quando_referencias_divergem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sa_path = tmp_path / "ibc.csv"
    nsa_path = tmp_path / "ibc_nsa.csv"
    _ibc_frame(["2026-04-01"]).to_csv(sa_path, index=False)
    _ibc_frame(["2026-04-01"]).to_csv(nsa_path, index=False)
    before_sa = sa_path.read_bytes()
    before_nsa = nsa_path.read_bytes()

    def fake_download(code: int, *_args) -> pd.DataFrame:
        if code == ibcbr_bcb.SERIE_IBCBR_SA:
            return _ibc_frame(["2026-05-01"])
        return _ibc_frame(["2026-04-01"])

    monkeypatch.setattr(ibcbr_bcb, "_baixar_serie_sgs_para_df", fake_download)

    with pytest.raises(RuntimeError, match="referências diferentes"):
        ibcbr_bcb.atualizar_ibcbr_csv(
            data_final="13/07/2026", out_path=sa_path, out_path_nsa=nsa_path
        )

    assert sa_path.read_bytes() == before_sa
    assert nsa_path.read_bytes() == before_nsa
