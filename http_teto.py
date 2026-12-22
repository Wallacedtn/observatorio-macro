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
import threading
import time
from typing import Optional
from urllib.parse import urlparse

import requests

# Padrões curtos de propósito: série mensal/API JSON responde em
# segundos ou está fora. Quem precisa de mais (CSV grande) pede maior.
TETO_PADRAO_S = 20
TIMEOUT_CONEXAO_S = 5
# Leitura ociosa generosa: Tesouro Transparente pausa >8s entre
# pedaços do CSV de 14,8 MB (medido 22/12/2026: 17-39s no total).
# Quem limita o total é o teto de parede, não a ociosidade.
TIMEOUT_LEITURA_S = 20
TENTATIVAS_PADRAO = 2
MAX_BYTES_PADRAO = 64 * 1024 * 1024

# 22/12/2026, coleta #126: 17 coletores falharam no CI (BCB resposta
# inválida, IBGE 403, Tesouro timeout) enquanto os mesmos endpoints
# respondiam 200 fora do CI. Causa: WAF/rate-limit das APIs gov contra
# IP de datacenter + User-Agent padrão do requests, e status de erro
# (403/429/5xx) NÃO era retentado — uma resposta transitória matava a
# série. Correção: UA identificado de navegador, retry com backoff em
# 403/408/429/5xx e pacing por host nas APIs gov.
HEADERS_PADRAO = {
    "User-Agent": ("Mozilla/5.0 (compatible; ObservatorioMacro/1.0; "
                   "+https://wallacedtn.github.io/observatorio-macro/)"),
    "Accept": "application/json, text/csv, text/html;q=0.9, */*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9",
}
STATUS_RETENTAVEIS = {403, 408, 429}
HOSTS_COM_PACING = ("api.bcb.gov.br", "olinda.bcb.gov.br",
                    "apisidra.ibge.gov.br", "servicodados.ibge.gov.br",
                    "www.tesourotransparente.gov.br")
PACING_S = 0.35
_ultimo_pedido: dict = {}
_pacing_lock = threading.Lock()


def _pacing(url: str) -> None:
    host = urlparse(url).hostname or ""
    if host not in HOSTS_COM_PACING:
        return
    with _pacing_lock:
        agora = time.monotonic()
        espera = _ultimo_pedido.get(host, 0.0) + PACING_S - agora
        _ultimo_pedido[host] = max(agora, _ultimo_pedido.get(host, 0.0) + PACING_S)
    if espera > 0:
        time.sleep(espera)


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
            trecho = self.text[:160].replace("\n", " ").strip()
            raise requests.HTTPError(
                f"{self.status_code} para {self.url}: {trecho}",
                response=self)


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
    headers_finais = {**HEADERS_PADRAO, **(headers or {})}
    ultimo_erro: Optional[Exception] = None
    tentativa = 0
    # Status transitório (403/429/5xx de WAF) ganha até 3 tentativas
    # mesmo se o coletor pediu 2; timeout/conexão respeita o pedido.
    max_tentativas = tentativas
    while tentativa < max_tentativas:
        tentativa += 1
        prazo = time.monotonic() + teto
        try:
            _pacing(url)
            with fazer_get(
                url,
                params=params,
                headers=headers_finais,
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
                resposta = RespostaTeto(
                    status_code=int(getattr(resp, "status_code", 200)),
                    content=b"".join(partes),
                    headers=getattr(resp, "headers", {}) or {},
                    encoding=getattr(resp, "encoding", None),
                    url=str(getattr(resp, "url", url)),
                )
                if (resposta.status_code in STATUS_RETENTAVEIS
                        or resposta.status_code >= 500):
                    max_tentativas = max(max_tentativas, 3)
                    if tentativa < max_tentativas:
                        retry_after = 0.0
                        try:
                            retry_after = float(
                                resposta.headers.get("Retry-After", 0))
                        except (TypeError, ValueError):
                            pass
                        time.sleep(min(max(retry_after, tentativa * 1.0), 5.0))
                        continue
                return resposta
        except (requests.Timeout, requests.ConnectionError,
                TimeoutError) as erro:
            ultimo_erro = erro
            if tentativa < tentativas:
                time.sleep(0.5)
            else:
                break
        except requests.HTTPError as erro:  # get injetado pode levantar
            ultimo_erro = erro
            status = (erro.response.status_code
                      if getattr(erro, "response", None) is not None else 0)
            if status in STATUS_RETENTAVEIS or status >= 500:
                max_tentativas = max(max_tentativas, 3)
            if (status not in STATUS_RETENTAVEIS and status < 500) \
                    or tentativa >= max_tentativas:
                raise
            time.sleep(min(tentativa * 1.0, 5.0))
    # Preserva o tipo que os coletores já capturam (Timeout/ConnectionError).
    msg = (f"GET falhou após {tentativas} tentativa(s) "
           f"(teto {teto:.0f}s cada) em {url}: {ultimo_erro}")
    if isinstance(ultimo_erro, (TimeoutError, requests.Timeout)):
        raise requests.Timeout(msg)
    if isinstance(ultimo_erro, requests.ConnectionError):
        raise requests.ConnectionError(msg)
    raise RuntimeError(msg)
