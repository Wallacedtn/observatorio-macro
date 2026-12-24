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
# 23/12/2026: 403 voltou no CI mesmo com UA/retry/pacing de 22/12 —
# WAF apertou de novo contra o IP do GitHub (fora do CI, 200 em ~1s).
# Pacing por host mais espaçado nas APIs gov (custa segundos na
# rodada, que tem teto de 720s) e IpeaData entra na lista (Caged
# tomou timeout sem pacing nenhum). Quem salva a série quando o
# host principal bloqueia é o fallback oficial (ibge_fallback.py),
# não insistir mais forte no mesmo host.
PACING_POR_HOST = {
    "api.bcb.gov.br": 0.5,
    "olinda.bcb.gov.br": 0.5,
    "apisidra.ibge.gov.br": 1.0,
    "servicodados.ibge.gov.br": 1.0,
    "www.tesourotransparente.gov.br": 0.5,
    "www.ipeadata.gov.br": 1.0,
}
HOSTS_COM_PACING = tuple(PACING_POR_HOST)
PACING_S = 0.35
_ultimo_pedido: dict = {}
_pacing_lock = threading.Lock()


def _pacing(url: str) -> None:
    host = urlparse(url).hostname or ""
    pacing = PACING_POR_HOST.get(host)
    if not pacing:
        return
    with _pacing_lock:
        agora = time.monotonic()
        espera = _ultimo_pedido.get(host, 0.0) + pacing - agora
        _ultimo_pedido[host] = max(agora, _ultimo_pedido.get(host, 0.0) + pacing)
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


def get_com_teto(url: str, **kwargs) -> RespostaTeto:
    """GET com teto total por tentativa; devolve RespostaTeto (sem raise
    de status — quem chama decide, como com requests.get)."""
    return _com_teto("GET", url, **kwargs)


def post_com_teto(url: str, *, data: Optional[dict] = None,
                  **kwargs) -> RespostaTeto:
    """POST (form) com o mesmo teto/retry do GET.

    Existe para o CZ-down.asp da ANBIMA, que só devolve a curva de uma
    data passada via POST ``Dt_Ref`` (24/12/2026: sem isso, semana/mês
    dos vértices ANBIMA não têm backfill e um buraco de coleta vira
    prazo riscado permanente). Retry em 403/429/5xx repete o mesmo
    form — leitura idempotente, sem efeito colateral na fonte.
    """
    return _com_teto("POST", url, data=data, **kwargs)


def _com_teto(
    metodo: str,
    url: str,
    *,
    params: Optional[dict] = None,
    data: Optional[dict] = None,
    headers: Optional[dict] = None,
    teto_total_s: float = TETO_PADRAO_S,
    tentativas: int = TENTATIVAS_PADRAO,
    timeout_conexao_s: float = TIMEOUT_CONEXAO_S,
    timeout_leitura_s: float = TIMEOUT_LEITURA_S,
    verify: bool = True,
    max_bytes: int = MAX_BYTES_PADRAO,
    get=None,
) -> RespostaTeto:
    teto = max(1.0, float(teto_total_s))
    tentativas = max(1, int(tentativas))
    if get is not None:
        fazer_get = get
    elif metodo == "POST":
        fazer_get = requests.post
    else:
        fazer_get = requests.get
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
                data=data,
                headers=headers_finais,
                timeout=(timeout_conexao_s, timeout_leitura_s),
                stream=True,
                verify=verify,
            ) as resp:
                partes = []
                total = 0
                for pedaco in resp.iter_content(chunk_size=16384):
                    if time.monotonic() > prazo:
                        # Bytes recebidos dizem se foi lentidão de
                        # transferência (CSV grande) ou servidor mudo.
                        raise TimeoutError(
                            f"teto total de {teto:.0f}s estourado em {url} "
                            f"após {total} bytes")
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
                        time.sleep(min(max(retry_after, tentativa * 2.0), 8.0))
                        continue
                return resposta
        except (requests.Timeout, requests.ConnectionError,
                TimeoutError) as erro:
            ultimo_erro = erro
            # Teto estourado JÁ transferindo (CSV de 12-15 MB do
            # Tesouro a ~0,6 MB/s fora do CI): recomeçar do zero
            # dentro do mesmo teto raramente salva e dobra o custo
            # do coletor na rodada — falha rápido e nomeado. Retry
            # fica para connect/leitura ociosa, que falham cedo.
            teto_com_progresso = (
                isinstance(erro, TimeoutError)
                and "após " in str(erro)
                and not str(erro).rstrip().endswith("após 0 bytes"))
            if teto_com_progresso:
                break
            if tentativa < tentativas:
                time.sleep(min(tentativa * 0.5, 3.0))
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
            time.sleep(min(tentativa * 2.0, 8.0))
    # Preserva o tipo que os coletores já capturam (Timeout/ConnectionError).
    fase = type(ultimo_erro).__name__ if ultimo_erro else "?"
    msg = (f"GET falhou após {tentativa} tentativa(s) "
           f"(teto {teto:.0f}s cada, connect {timeout_conexao_s:.0f}s, "
           f"fase {fase}) em {url}: {ultimo_erro}")
    if isinstance(ultimo_erro, (TimeoutError, requests.Timeout)):
        raise requests.Timeout(msg)
    if isinstance(ultimo_erro, requests.ConnectionError):
        raise requests.ConnectionError(msg)
    raise RuntimeError(msg)


def get_com_teto_resumivel(
    url: str,
    *,
    teto_total_s: float = 150.0,
    teto_tentativa_s: float = 50.0,
    max_tentativas: int = 4,
    timeout_conexao_s: float = 10.0,
    timeout_leitura_s: float = 30.0,
    max_bytes: int = MAX_BYTES_PADRAO,
    get=None,
) -> RespostaTeto:
    """Download grande com retomada por Range (CSV do Tesouro).

    Medido em 23/12/2026: o CSV do Tesouro Direto (14,8 MB, sem gzip)
    veio a 0,62 MB/s numa vez e a ~75 KB/s noutra — teto fixo ou
    estoura no dia lento ou segura a rodada no dia bom, e retentar
    do zero joga fora o que já chegou. O servidor aceita Range
    (206 + Content-Range conferidos nos dois CSVs do Tesouro
    Transparente): cada tentativa continua de onde parou, dentro de
    um orçamento total do coletor. Duas tentativas sem progresso
    cortam rápido e nomeado; servidor que ignora Range (200)
    recomeça aquela tentativa, sem corromper o acumulado.
    """
    fazer_get = get if get is not None else requests.get
    prazo_total = time.monotonic() + max(1.0, float(teto_total_s))
    acumulado = bytearray()
    total_esperado: Optional[int] = None
    sem_progresso = 0
    ultimo_erro: Optional[Exception] = None
    tentativa = 0
    while tentativa < max(1, int(max_tentativas)):
        restante = prazo_total - time.monotonic()
        if restante <= 0:
            break
        tentativa += 1
        headers = dict(HEADERS_PADRAO)
        if acumulado:
            headers["Range"] = f"bytes={len(acumulado)}-"
        prazo = time.monotonic() + min(float(teto_tentativa_s), restante)
        antes = len(acumulado)
        try:
            _pacing(url)
            with fazer_get(
                url, headers=headers,
                timeout=(timeout_conexao_s, timeout_leitura_s),
                stream=True,
            ) as resp:
                status = int(getattr(resp, "status_code", 200))
                resp_headers = getattr(resp, "headers", {}) or {}
                if status in STATUS_RETENTAVEIS or status >= 500:
                    ultimo_erro = requests.HTTPError(
                        f"{status} para {url}", response=resp)
                    time.sleep(min(tentativa * 2.0, 8.0))
                    continue
                if status == 200 and acumulado:
                    acumulado.clear()  # servidor ignorou o Range
                    antes = 0
                elif status not in (200, 206):
                    return RespostaTeto(status, b"", resp_headers,
                                        getattr(resp, "encoding", None),
                                        str(getattr(resp, "url", url)))
                faixa = str(resp_headers.get("Content-Range", ""))
                if "/" in faixa:
                    try:
                        total_esperado = int(faixa.rsplit("/", 1)[1])
                    except ValueError:
                        pass
                for pedaco in resp.iter_content(chunk_size=65536):
                    if time.monotonic() > prazo:
                        break  # descarta: a retomada busca de novo
                    if pedaco:
                        acumulado.extend(pedaco)
                        if len(acumulado) > max_bytes:
                            raise ValueError(
                                f"resposta maior que {max_bytes} bytes "
                                f"em {url}")
                if total_esperado is not None:
                    if len(acumulado) >= total_esperado:
                        return RespostaTeto(
                            200, bytes(acumulado[:total_esperado]),
                            resp_headers, getattr(resp, "encoding", None),
                            str(getattr(resp, "url", url)))
                elif status == 200 and time.monotonic() <= prazo:
                    # Sem Content-Range e stream terminou dentro do
                    # prazo: download completo.
                    return RespostaTeto(
                        200, bytes(acumulado), resp_headers,
                        getattr(resp, "encoding", None),
                        str(getattr(resp, "url", url)))
        except (requests.Timeout, requests.ConnectionError) as erro:
            ultimo_erro = erro
            time.sleep(min(tentativa * 1.0, 5.0))
        if len(acumulado) <= antes:
            sem_progresso += 1
            if sem_progresso >= 2:
                break
        else:
            sem_progresso = 0
    detalhe = (f"{len(acumulado)}"
               + (f"/{total_esperado}" if total_esperado else "")
               + " bytes")
    raise requests.Timeout(
        f"download resumível falhou após {tentativa} tentativa(s) "
        f"(orçamento {teto_total_s:.0f}s, {detalhe}) em {url}: "
        f"{ultimo_erro or 'sem progresso'}")
