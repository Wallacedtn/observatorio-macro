"""Escrita atômica de CSV/JSON: falha nunca trunca a última base boa.

Prova o contrato de ``escrita_atomica`` usado por coletores/exportador:
serialização ou replace falhando => arquivo anterior byte a byte intacto
e nenhum temporário residual na pasta. Também trava a regressão de um
coletor vivo voltar a escrever direto no destino (``to_csv``/``write_text``).
"""

import json
import os
import stat
from pathlib import Path

import pandas as pd
import pytest

import escrita_atomica
from escrita_atomica import (
    LoteAtomico,
    escrever_atomico,
    salvar_csv_atomico,
    salvar_json_atomico,
    salvar_texto_atomico,
)

ROOT = Path(__file__).resolve().parents[1]

# Coletores/exportador do pipeline vivo (atualiza_dados_pesados.py,
# atualizar_conteudo.py, verificar_dados.py, exportar_front.py e o app
# Streamlit que regrava os mesmos CSVs do Focus). Legado morto fora das
# rotinas (indicadores_macro_br_v1_ok, data_loaders, morning/weekly_call,
# itau_bba_*, editorial_ai desligado) fica fora de propósito.
ARQUIVOS_VIVOS = [
    "agenda_releases.py", "atividade_ibge.py", "atualizar_conteudo.py",
    "balanca_comercial_bcb.py", "caged_saldo_brasil.py", "credito_bcb.py",
    "curvas_anbima.py", "dados_curto_prazo_br.py", "dados_focus.py",
    "dados_macro_fiscal_br.py", "di_futuro_b3.py", "divida_dpf_tesouro.py",
    "exportar_front.py", "fgv_confianca.py", "ibcbr_bcb.py",
    "ibovespa_ipea.py", "indicadores_macro_br.py", "ipca_ibge.py",
    "mercados_globais.py", "noticias.py", "nucleos_externo_bcb.py",
    "risco_brasil_spread_10y.py", "tesouro_direto.py", "verificar_dados.py",
]


def _residuos(pasta: Path) -> list[str]:
    return sorted(p.name for p in pasta.iterdir() if ".tmp" in p.name)


class _FrameQueFalhaNoMeio:
    """Serializa metade e explode, como um to_csv interrompido."""

    def to_csv(self, caminho, **kwargs):
        Path(caminho).write_bytes(b"data,valor\n2026-01-01,parcial")
        raise RuntimeError("serialização falhou no meio")


def test_csv_sucesso_preserva_schema_e_encoding(tmp_path):
    destino = tmp_path / "curvas.csv"
    destino.write_bytes(b"anterior\n")
    frame = pd.DataFrame({"data": ["2026-01-01"], "nome": ["ção"]})

    salvar_csv_atomico(frame, destino, index=False, encoding="utf-8-sig")

    esperado = tmp_path / "esperado.csv"
    frame.to_csv(esperado, index=False, encoding="utf-8-sig")
    assert destino.read_bytes() == esperado.read_bytes()  # BOM incluso
    assert _residuos(tmp_path) == []


def test_csv_sep_e_latin1_preservados(tmp_path):
    destino = tmp_path / "nuci.csv"
    frame = pd.DataFrame({"periodo": ["jan/2026"], "valor": ["84,6"]})

    salvar_csv_atomico(frame, destino, sep=";", index=False, encoding="latin1")

    assert destino.read_bytes() == "periodo;valor\njan/2026;84,6\n".encode("latin1")


def test_falha_de_serializacao_csv_preserva_anterior_sem_residuo(tmp_path):
    destino = tmp_path / "base.csv"
    original = b"data,valor\n2025-12-01,1.0\n"
    destino.write_bytes(original)

    with pytest.raises(RuntimeError, match="serialização falhou"):
        salvar_csv_atomico(_FrameQueFalhaNoMeio(), destino, index=False)

    assert destino.read_bytes() == original
    assert [p.name for p in tmp_path.iterdir()] == ["base.csv"]


def test_falha_no_replace_preserva_anterior_sem_residuo(tmp_path, monkeypatch):
    destino = tmp_path / "base.json"
    original = b'{"ok": true}\n'
    destino.write_bytes(original)

    def replace_que_falha(origem, alvo):
        raise OSError("replace falhou (disco/permissão)")

    monkeypatch.setattr(escrita_atomica.os, "replace", replace_que_falha)
    with pytest.raises(OSError, match="replace falhou"):
        salvar_json_atomico(destino, {"ok": False}, indent=2, sufixo="\n")

    assert destino.read_bytes() == original
    assert [p.name for p in tmp_path.iterdir()] == ["base.json"]


def test_json_sucesso_preserva_formato_e_sufixo(tmp_path):
    destino = tmp_path / "status.json"
    payload = {"observacao": "ação", "ok": True}

    salvar_json_atomico(destino, payload, ensure_ascii=False, indent=2, sufixo="\n")

    esperado = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    assert destino.read_bytes() == esperado.encode("utf-8")
    assert _residuos(tmp_path) == []


def test_json_nao_serializavel_preserva_anterior_sem_residuo(tmp_path):
    destino = tmp_path / "status.json"
    original = b'{"ok": true}'
    destino.write_bytes(original)

    with pytest.raises(TypeError):
        salvar_json_atomico(destino, {"x": object()}, ensure_ascii=False, indent=2)

    assert destino.read_bytes() == original
    assert [p.name for p in tmp_path.iterdir()] == ["status.json"]


def test_texto_latin1_byte_a_byte_sem_traducao_de_linha(tmp_path):
    destino = tmp_path / "debug_curva_zero_raw.csv"
    texto = "prazo;taxa\r\n30;0,1\r\n"  # cru da ANBIMA, CRLF incluso

    salvar_texto_atomico(destino, texto, encoding="latin-1")

    assert destino.read_bytes() == texto.encode("latin-1")


def test_cria_pasta_e_preserva_permissoes_do_anterior(tmp_path):
    destino = tmp_path / "nova" / "base.csv"
    salvar_csv_atomico(pd.DataFrame({"a": [1]}), destino, index=False)
    assert destino.exists()

    os.chmod(destino, 0o640)
    salvar_csv_atomico(pd.DataFrame({"a": [2]}), destino, index=False)
    assert stat.S_IMODE(destino.stat().st_mode) == 0o640


def test_temporario_unico_na_mesma_pasta(tmp_path):
    destino = tmp_path / "base.csv"
    destino.write_bytes(b"anterior\n")
    vistos = []

    def escritor(temp):
        vistos.append(Path(temp))
        Path(temp).write_bytes(b"novo\n")

    escrever_atomico(destino, escritor)
    escrever_atomico(destino, escritor)

    assert len(set(vistos)) == 2  # sem nome fixo p/ colidir entre processos
    assert all(v.parent == tmp_path for v in vistos)  # mesmo filesystem
    assert destino.read_bytes() == b"novo\n"
    assert _residuos(tmp_path) == []


def test_lote_falha_de_serializacao_nao_toca_nenhum_destino(tmp_path):
    csv_path = tmp_path / "agenda.csv"
    status_path = tmp_path / "status.json"
    csv_path.write_bytes(b"agenda anterior\n")
    status_path.write_bytes(b'{"ok": true}\n')

    with pytest.raises(RuntimeError, match="serialização falhou"):
        with LoteAtomico() as lote:
            lote.adicionar_json(status_path, {"ok": False}, indent=2, sufixo="\n")
            lote.adicionar_csv(_FrameQueFalhaNoMeio(), csv_path, index=False)
            lote.confirmar()

    assert csv_path.read_bytes() == b"agenda anterior\n"
    assert status_path.read_bytes() == b'{"ok": true}\n'
    assert _residuos(tmp_path) == []


def test_lote_sucesso_troca_todos(tmp_path):
    sa = tmp_path / "ibcbr.csv"
    nsa = tmp_path / "ibcbr_nsa.csv"
    sa.write_bytes(b"velho\n")
    nsa.write_bytes(b"velho\n")

    with LoteAtomico() as lote:
        lote.adicionar_csv(pd.DataFrame({"valor": [1]}), sa, index=False)
        lote.adicionar_csv(pd.DataFrame({"valor": [2]}), nsa, index=False)
        lote.confirmar()

    assert sa.read_bytes() == b"valor\n1\n"
    assert nsa.read_bytes() == b"valor\n2\n"
    assert _residuos(tmp_path) == []


def test_lote_replace_falha_preserva_o_arquivo_que_falhou(tmp_path, monkeypatch):
    primeiro = tmp_path / "a.csv"
    segundo = tmp_path / "b.csv"
    primeiro.write_bytes(b"a anterior\n")
    segundo.write_bytes(b"b anterior\n")
    replace_real = os.replace

    def replace_falha_no_segundo(origem, alvo):
        if Path(alvo) == segundo:
            raise OSError("replace falhou")
        return replace_real(origem, alvo)

    monkeypatch.setattr(escrita_atomica.os, "replace", replace_falha_no_segundo)
    with pytest.raises(OSError, match="replace falhou"):
        with LoteAtomico() as lote:
            lote.adicionar_csv(pd.DataFrame({"v": [1]}), primeiro, index=False)
            lote.adicionar_csv(pd.DataFrame({"v": [2]}), segundo, index=False)
            lote.confirmar()

    # Sem replace multi-arquivo atômico: o primeiro já trocou, mas o arquivo
    # cujo replace falhou está intacto e não sobra temporário.
    assert primeiro.read_bytes() == b"v\n1\n"
    assert segundo.read_bytes() == b"b anterior\n"
    assert _residuos(tmp_path) == []


def test_coletores_vivos_nao_escrevem_direto_no_destino():
    ofensores = []
    for nome in ARQUIVOS_VIVOS:
        fonte = (ROOT / nome).read_text(encoding="utf-8")
        for padrao in (".to_csv(", ".write_text(", 'open(debug_path, "w"'):
            if padrao in fonte:
                ofensores.append(f"{nome}: {padrao}")
    assert ofensores == [], (
        "escrita direta trunca a base anterior; use escrita_atomica: "
        + ", ".join(ofensores)
    )
