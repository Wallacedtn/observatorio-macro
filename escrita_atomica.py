# escrita_atomica.py
# -*- coding: utf-8 -*-
"""Escrita atômica dos CSV/JSON de dados (coletores e exportador).

Problema que isto resolve: ``df.to_csv(destino)`` / ``path.write_text(...)``
truncam o arquivo anterior antes de serializar. Se a serialização, o disco
ou o processo falhar no meio, a última base boa vira um arquivo pela metade
— e é esse arquivo que o exportador lê.

Contrato:
- serializa num temporário ÚNICO na MESMA pasta do destino (mesmo sistema
  de arquivos, condição para o ``os.replace`` ser atômico e sem cópia);
- ``flush``/``fsync`` do temporário antes do replace e ``fsync`` da pasta
  depois (melhor esforço: onde a plataforma não permite, segue sem);
- só então ``os.replace`` troca o destino de uma vez: quem lê vê o arquivo
  antigo inteiro ou o novo inteiro, nunca um intermediário;
- qualquer falha (serialização, escrita, replace) remove o temporário e
  deixa o arquivo anterior byte a byte intacto;
- preserva as permissões do arquivo anterior (temporário nasce 0600 via
  ``mkstemp``; sem isto o arquivo publicado ficaria ilegível p/ outros);
- NÃO muda schema nem encoding: quem chama passa exatamente os mesmos
  argumentos de serialização que passava ao ``to_csv``/``json.dumps``.

``LoteAtomico`` estende a garantia à serialização de um conjunto que já
está todo em memória (ex.: CSV da agenda + JSON de status, IBC-Br SA+NSA):
todos os temporários são serializados antes de qualquer replace, então uma
falha de serialização não toca nenhum destino. O replace em si continua
sendo um arquivo por vez — se o replace do segundo falhar, o primeiro já
foi trocado (não existe replace multi-arquivo atômico); o arquivo cujo
replace falhou permanece intacto e sem temporário residual.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
from pathlib import Path
from typing import Any, Callable

__all__ = [
    "escrever_atomico",
    "salvar_csv_atomico",
    "salvar_texto_atomico",
    "salvar_json_atomico",
    "LoteAtomico",
]

# Escritor recebe o caminho do temporário e serializa nele
# (ex.: ``lambda temp: df.to_csv(temp, index=False)``).
Escritor = Callable[[Path], None]


def _fsync_pasta(pasta: Path) -> None:
    """Persiste a troca de nome na pasta; melhor esforço (Windows não abre)."""
    try:
        fd = os.open(pasta, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _modo_destino(destino: Path) -> int:
    try:
        return stat.S_IMODE(destino.stat().st_mode)
    except OSError:
        return 0o644


class _Preparado:
    """Temporário já serializado e sincronizado, aguardando o replace."""

    def __init__(self, destino: Path, temporario: Path) -> None:
        self.destino = destino
        self.temporario = temporario
        self.confirmado = False

    def confirmar(self) -> Path:
        os.replace(self.temporario, self.destino)
        self.confirmado = True
        _fsync_pasta(self.destino.parent)
        return self.destino

    def descartar(self) -> None:
        if not self.confirmado:
            self.temporario.unlink(missing_ok=True)


def _preparar(destino: Path | str, escrever: Escritor) -> _Preparado:
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd, nome_temp = tempfile.mkstemp(
        dir=destino.parent, prefix=f".{destino.name}.", suffix=".tmp"
    )
    os.close(fd)
    temporario = Path(nome_temp)
    try:
        escrever(temporario)
        os.chmod(temporario, _modo_destino(destino))
        with open(temporario, "r+b") as arquivo:
            arquivo.flush()
            os.fsync(arquivo.fileno())
    except BaseException:
        temporario.unlink(missing_ok=True)
        raise
    return _Preparado(destino, temporario)


def escrever_atomico(destino: Path | str, escrever: Escritor) -> Path:
    """Serializa via ``escrever(temp)`` e troca o destino atomicamente."""
    preparado = _preparar(destino, escrever)
    try:
        return preparado.confirmar()
    except BaseException:
        preparado.descartar()
        raise


def salvar_csv_atomico(frame: Any, destino: Path | str, **kwargs: Any) -> Path:
    """``frame.to_csv(destino, **kwargs)`` sem truncar a base anterior.

    Os kwargs são repassados intactos (``index``, ``encoding``, ``sep``,
    ``date_format``, ``float_format``...): schema e encoding não mudam.
    """
    return escrever_atomico(destino, lambda temp: frame.to_csv(temp, **kwargs))


def salvar_texto_atomico(
    destino: Path | str, texto: str, encoding: str = "utf-8"
) -> Path:
    """Grava ``texto`` atomicamente, byte a byte como codificado.

    Codifica antes de criar o temporário (erro de encoding não toca o
    destino) e grava bytes, sem tradução de quebra de linha da plataforma.
    """
    dados = texto.encode(encoding)
    return escrever_atomico(destino, lambda temp: temp.write_bytes(dados))


def salvar_json_atomico(
    destino: Path | str,
    payload: Any,
    *,
    sufixo: str = "",
    encoding: str = "utf-8",
    **dumps_kwargs: Any,
) -> Path:
    """``json.dumps(payload, **dumps_kwargs) + sufixo`` gravado atomicamente.

    Serializa antes de criar o temporário: payload não serializável deixa
    o arquivo anterior intacto e não deixa resíduo.
    """
    texto = json.dumps(payload, **dumps_kwargs) + sufixo
    return salvar_texto_atomico(destino, texto, encoding=encoding)


class LoteAtomico:
    """Serializa todos os arquivos antes de trocar qualquer um deles.

    Uso::

        with LoteAtomico() as lote:
            lote.adicionar_csv(df, caminho_csv, index=False)
            lote.adicionar_json(caminho_status, status, indent=2, sufixo="\\n")
            lote.confirmar()
    """

    def __init__(self) -> None:
        self._preparados: list[_Preparado] = []

    def __enter__(self) -> "LoteAtomico":
        return self

    def __exit__(self, *exc: Any) -> bool:
        for preparado in self._preparados:
            preparado.descartar()
        return False

    def adicionar(self, destino: Path | str, escrever: Escritor) -> None:
        self._preparados.append(_preparar(destino, escrever))

    def adicionar_csv(self, frame: Any, destino: Path | str, **kwargs: Any) -> None:
        self.adicionar(destino, lambda temp: frame.to_csv(temp, **kwargs))

    def adicionar_texto(
        self, destino: Path | str, texto: str, encoding: str = "utf-8"
    ) -> None:
        dados = texto.encode(encoding)
        self.adicionar(destino, lambda temp: temp.write_bytes(dados))

    def adicionar_json(
        self,
        destino: Path | str,
        payload: Any,
        *,
        sufixo: str = "",
        encoding: str = "utf-8",
        **dumps_kwargs: Any,
    ) -> None:
        texto = json.dumps(payload, **dumps_kwargs) + sufixo
        self.adicionar_texto(destino, texto, encoding=encoding)

    def confirmar(self) -> None:
        for preparado in self._preparados:
            preparado.confirmar()
