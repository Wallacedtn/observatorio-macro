from pathlib import Path

import pandas as pd

import fgv_confianca as fgv


def test_parser_historico_ici_extrai_confianca_e_nuci():
    texto = """
    jan/26 3,5 4,1 2,7 jan/26 -2,6 -4,4 -0,6
    mai/26 97,1 98,7 95,6 98,5 98,9 98,2 82,8% 82,4%
    jun/26 100,1 102,1 98,3 101,3 101,8 100,7 83,0% 82,9%
    """

    df = fgv._parse_historico_fgv_from_text(texto, "ICI")

    assert list(df["mes_ref"]) == ["2026-05", "2026-06"]
    assert list(df["pontos"]) == [97.1, 100.1]
    assert list(df["nuci"]) == [82.8, 83.0]


def test_links_recentes_aceitam_noticias_do_portal():
    html = """
    <a href="/noticias/confianca-da-industria-avancou-em-junho">Atual</a>
    <a href="/noticias/confianca-do-comercio-voltou-a-subir-em-junho">Outro</a>
    """

    urls = fgv._extract_release_urls_from_taxonomy(html, "ICI", "ici-de-")

    assert urls == ["https://portalibre.fgv.br/noticias/confianca-da-industria-avancou-em-junho"]


def test_pdf_do_release_ignora_aviso_de_cookies():
    html = """
    <a href="/sites/default/files/aviso-de-cookies-fgv-ibre-.pdf">Cookies</a>
    <a href="/sites/default/files/sondagem-da-industria_press-release_jul26.pdf">Release</a>
    """

    url = fgv._extract_pdf_url_from_release_html(html)

    assert url == (
        "https://portalibre.fgv.br/sites/default/files/"
        "sondagem-da-industria_press-release_jul26.pdf"
    )


def test_nuci_mescla_release_sem_perder_historico(tmp_path: Path, monkeypatch):
    nuci_path = tmp_path / "nuci_capacidade.csv"
    nuci_path.write_text(
        "Data;valor\n11/2025;79,70\n",
        encoding="latin1",
    )
    monkeypatch.setattr(fgv, "NUCI_CSV", nuci_path)
    hist = pd.DataFrame(
        {
            "mes_ref": ["2026-05", "2026-06"],
            "pontos": [97.1, 100.1],
            "nuci": [82.8, 83.0],
        }
    )

    merged = fgv._atualizar_nuci_fgv(hist)
    raw = pd.read_csv(nuci_path, sep=";", encoding="latin1")

    assert list(merged["mes_ref"]) == ["2025-11", "2026-05", "2026-06"]
    assert raw.iloc[-1, 0] == "06/2026"
    assert str(raw.iloc[-1, 1]).replace(".", ",") in {"83,0", "83,00"}


def test_csv_manual_e_apenas_base_e_nao_sobrescreve_dado_recente(tmp_path: Path, monkeypatch):
    data_dir = tmp_path / "sondagens"
    data_dir.mkdir()
    monkeypatch.setattr(fgv, "DATA_DIR", data_dir)
    monkeypatch.setattr(fgv, "CONSOLIDADO_PATH", data_dir / "consolidado.csv")

    wide_path = data_dir / "manual.csv"
    wide_path.write_text(
        "Data;ICI Com Ajuste Sazonal - Índice de Confiança da Indústria\n"
        "06/2026;99,0\n",
        encoding="latin1",
    )
    pd.DataFrame(
        {
            "mes_ref": ["2026-06"],
            "data_divulgacao": ["2026-06-26"],
            "pontos": [100.1],
            "delta_pts": [3.0],
            "url": ["https://portalibre.fgv.br/release-oficial"],
            "titulo": ["Release oficial"],
        }
    ).to_csv(data_dir / "ici_fgv.csv", index=False)

    fgv.importar_sondagens_fgv_csv_wide(
        wide_path,
        salvar_individual=True,
        atualizar_consolidado=False,
    )
    atual = pd.read_csv(data_dir / "ici_fgv.csv")

    assert atual.loc[0, "pontos"] == 100.1
    assert atual.loc[0, "titulo"] == "Release oficial"
    assert not (data_dir / "consolidado.csv").exists()
