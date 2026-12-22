# -*- coding: utf-8 -*-
"""GET com teto TOTAL de parede (wall-clock) para os coletores.

O ``timeout`` do requests é só ociosidade entre bytes: um servidor
pingando devagar (BCB em 22/12/2026) segura a coleta por minutos sem
nunca estourar o timeout de leitura. Aqui o corpo é lido em streaming
com relógio na parede: passou do teto, corta — independente de quantos
bytes já chegaram. Retry limitado, só em timeout/conexão/5xx; 4xx não
retenta. É a única via de rede que coletor novo deve usar.
"""
from __future__ import annotations

import json as _json
import time
from typing import Optional

import requests

# Padrões curtos de propósito: série mensal/API JSON responde em
# segundos ou está fora. Quem precisa de mais (CSV grande) pede maior.
TETO_PADRAO_S = 20
TIMEOUT_CONEXAO_S = 3
TIMEOUT_LEITURA_S = 8
TENTATIVAS_PADRAO = 2
MAX_BYTES_PADRAO = 64 * 1024 * 1024


class RespostaTeto:
    """Resposta já lida por inteiro, com a cara mínima de requests.Response."""

    def __init__(self, status_code: int, content: bytes, headers=None,
                 encoding: Optional[str] = None, url: str = ""):
        self.status_code = status_code
        self.content = content or b""
        self.headers = headers or {}
        self.encoding = encoding
        self.url = url

    @property
    def text(self) -> str:
        enc = self.encoding or "utf-8"
        try:
            return self.content.decode(enc, errors="replace")
        except (LookupError, TypeError):
            return self.content.decode("utf-8", errors="replace")

    def json(self):
        return _json.loads(self.text)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(
                f"{self.status_code} para {self.url}", response=self)


def get_com_teto(
    url: str,
    *,
    params: Optional[dict] = None,
    headers: Optional[dict] = None,
    teto_total_s: float = TETO_PADRAO_S,
    tentativas: int = TENTATIVAS_PADRAO,
    verify: bool = True,
    max_bytes: int = MAX_BYTES_PADRAO,
    get=None,
) -> RespostaTeto:
    """GET com teto total por tentativa; devolve RespostaTeto (sem raise
    de status — quem chama decide, como com requests.get)."""
    teto = max(1.0, float(teto_total_s))
    tentativas = max(1, int(tentativas))
    fazer_get = get if get is not None else requests.get
    ultimo_erro: Optional[Exception] = None
    for tentativa in range(1, tentativas + 1):
        prazo = time.monotonic() + teto
        try:
            with fazer_get(
                url,
                params=params,
                headers=headers,
                timeout=(TIMEOUT_CONEXAO_S, TIMEOUT_LEITURA_S),
                stream=True,
                verify=verify,
            ) as resp:
                partes = []
                total = 0
                for pedaco in resp.iter_content(chunk_size=16384):
                    if time.monotonic() > prazo:
                        raise TimeoutError(
                            f"teto total de {teto:.0f}s estourado em {url}")
                    if not pedaco:
                        continue
                    total += len(pedaco)
                    if total > max_bytes:
                        raise ValueError(
                            f"resposta maior que {max_bytes} bytes em {url}")
                    partes.append(pedaco)
                return RespostaTeto(
                    status_code=int(getattr(resp, "status_code", 200)),
                    content=b"".join(partes),
                    headers=getattr(resp, "headers", {}) or {},
                    encoding=getattr(resp, "encoding", None),
                    url=str(getattr(resp, "url", url)),
                )
        except (requests.Timeout, requests.ConnectionError,
                TimeoutError) as erro:
            ultimo_erro = erro
            if tentativa < tentativas:
                time.sleep(0.5)
        except requests.HTTPError as erro:  # get injetado pode levantar
            ultimo_erro = erro
            status = (erro.response.status_code
                      if getattr(erro, "response", None) is not None else 0)
            if status < 500 or tentativa >= tentativas:
                raise
            time.sleep(0.5)
    # Preserva o tipo que os coletores já capturam (Timeout/ConnectionError).
    msg = (f"GET falhou após {tentativas} tentativa(s) "
           f"(teto {teto:.0f}s cada) em {url}: {ultimo_erro}")
    if isinstance(ultimo_erro, (TimeoutError, requests.Timeout)):
        raise requests.Timeout(msg)
    if isinstance(ultimo_erro, requests.ConnectionError):
        raise requests.ConnectionError(msg)
    raise RuntimeError(msg)
