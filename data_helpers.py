# data_helpers.py
"""Funções auxiliares para acesso a dados e rede.

Nota de arquitetura:
- Runtime (Streamlit) deve ser CSV-only.
- Rede só no job de atualização.

Para habilitar rede explicitamente: TESOURO_ALLOW_NETWORK=1
"""

from config import ALLOW_NETWORK
import requests
from typing import Optional

def _get_with_retry(
    url: str,
    max_attempts: int = 2,
    timeout: int = 10,
    headers: Optional[dict] = None,
) -> requests.Response:
    """
    Faz GET com poucas tentativas e timeout configurável.
    - Retry só em Timeout / ConnectionError.
    - Erros 4xx/5xx não fazem retry (provavelmente problema de URL/servidor).
    """
    if not ALLOW_NETWORK:
        raise RuntimeError(
            "Rede desabilitada (modo offline do runtime). Rode o job de atualização "
            "com TESOURO_ALLOW_NETWORK=1 para atualizar os CSVs."
        )

    # Alguns provedores bloqueiam o User-Agent padrão do requests.
    default_headers = {
        "User-Agent": "Mozilla/5.0 (compatible; TesouroMacroDashboard/1.0; +https://github.com/)",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    req_headers = {**default_headers, **(headers or {})}

    # Teto TOTAL de parede (ver http_teto.py).
    from http_teto import get_com_teto
    resp = get_com_teto(url, headers=req_headers,
                        teto_total_s=min(float(timeout), 20.0),
                        tentativas=max_attempts)
    resp.raise_for_status()
    return resp
