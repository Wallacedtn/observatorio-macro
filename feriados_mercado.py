"""Calendário de pregão por mercado, só biblioteca padrão.

Fonte curada em ``data/calendario/feriados_mercado.json`` (B3, ANBIMA,
NYSE/ICE e Federal Reserve K.8, cada mercado com fonte/url/coletado_em
e ``cobertura_ate`` próprios). Regras que não se quebram:

- arquivo ausente ou inválido é **declarado** (``calendario_indisponivel``),
  nunca exceção e nunca pregão presumido;
- data fora da cobertura do mercado é ``sem_cobertura`` (``pregao=None``),
  nunca feriado inventado — a B3, por exemplo, só tem cobertura
  confirmada até 2026-12-31 nesta coleta;
- sábado/domingo é sem pregão em qualquer mercado, com ou sem cobertura;
- sessão parcial (Cinzas abre 13h na B3; NYSE fecha cedo) é pregão,
  com o estado ``pregao_parcial`` e o detalhe nomeado.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

CAMINHO_PADRAO = (Path(__file__).resolve().parent
                  / "data" / "calendario" / "feriados_mercado.json")
MERCADOS = ("BR_B3", "BR_ANBIMA", "US_NYSE", "US_FED")
_TIPOS_PARCIAL = {"abertura_tardia", "fechamento_cedo"}
_cache: dict = {}


def _data(valor) -> date | None:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor).strip()[:10])
    except (ValueError, TypeError):
        return None


def carregar(path=None) -> dict:
    """Lê o JSON curado; ausente/inválido vira estado declarado."""
    caminho = Path(path) if path is not None else CAMINHO_PADRAO
    try:
        mtime = caminho.stat().st_mtime_ns
    except OSError:
        return {"ok": False, "mercados": {},
                "atencao": f"calendário de feriados ausente: {caminho.name}"}
    chave = (str(caminho), mtime)
    if chave in _cache:
        return _cache[chave]
    try:
        bruto = json.loads(caminho.read_text(encoding="utf-8-sig"))
        mercados = bruto["mercados"]
        if not isinstance(mercados, dict) or not mercados:
            raise ValueError("sem mercados")
        for mercado, bloco in mercados.items():
            if not isinstance(bloco, dict):
                raise ValueError(f"mercado inválido: {mercado}")
            if _data(bloco.get("cobertura_ate")) is None:
                raise ValueError(f"cobertura_ate inválida: {mercado}")
            for feriado in bloco.get("feriados") or []:
                if _data(feriado.get("data")) is None:
                    raise ValueError(f"feriado inválido: {mercado}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        resultado = {"ok": False, "mercados": {},
                     "atencao": f"calendário de feriados inválido: {exc}"}
    else:
        resultado = {"ok": True, "mercados": mercados,
                     "coletado_em": bruto.get("coletado_em"),
                     "atencao": None}
    _cache.clear()
    _cache[chave] = resultado
    return resultado


def status_dia(data, mercado: str, *, path=None) -> dict:
    """Estado de um dia num mercado, sempre declarado."""
    dia = _data(data)
    base = {"data": dia.isoformat() if dia else str(data),
            "mercado": mercado, "pregao": None, "estado": "sem_cobertura",
            "nome": "", "detalhe": "", "cobertura_ate": None,
            "fonte": "", "atencao": None}
    if dia is None:
        return {**base, "estado": "data_invalida",
                "atencao": "data ilegível para o calendário de pregão"}
    calendario = carregar(path)
    bloco = (calendario.get("mercados") or {}).get(mercado)
    if not calendario.get("ok") or bloco is None:
        atencao = calendario.get("atencao") or (
            f"mercado {mercado} fora do calendário curado")
        if dia.weekday() >= 5:
            return {**base, "pregao": False, "estado": "fim_de_semana",
                    "nome": "sábado" if dia.weekday() == 5 else "domingo",
                    "atencao": atencao}
        return {**base, "estado": "calendario_indisponivel",
                "atencao": atencao}
    cobertura = _data(bloco.get("cobertura_ate"))
    base.update(cobertura_ate=cobertura.isoformat() if cobertura else None,
                fonte=bloco.get("fonte") or "",
                atencao=bloco.get("atencao"))
    if dia.weekday() >= 5:
        return {**base, "pregao": False, "estado": "fim_de_semana",
                "nome": "sábado" if dia.weekday() == 5 else "domingo"}
    if cobertura is None or dia > cobertura:
        return {**base, "estado": "sem_cobertura",
                "atencao": base["atencao"] or (
                    f"sem cobertura confirmada de {mercado} para "
                    f"{dia.isoformat()}")}
    for feriado in bloco.get("feriados") or []:
        if _data(feriado.get("data")) == dia:
            tipo = str(feriado.get("tipo") or "sem_pregao")
            parcial = tipo in _TIPOS_PARCIAL
            return {**base, "pregao": parcial,
                    "estado": "pregao_parcial" if parcial else "sem_pregao",
                    "nome": str(feriado.get("nome") or ""),
                    "detalhe": str(feriado.get("detalhe") or "")}
    return {**base, "pregao": True, "estado": "pregao"}


def eh_pregao(data, mercado: str, *, path=None) -> bool | None:
    """True/False quando se sabe; None sem cobertura/calendário."""
    return status_dia(data, mercado, path=path)["pregao"]


def dias_pregao_entre(inicio, fim, mercado: str, *, path=None) -> int | None:
    """Pregões em (início, fim]; None se algum dia útil sem cobertura.

    Fim antes do início devolve o negativo simétrico. Fim de semana
    nunca conta; feriado confirmado nunca conta; dia útil fora da
    cobertura não é presumido — a conta inteira fica declarada None.
    """
    ini, alvo = _data(inicio), _data(fim)
    if ini is None or alvo is None:
        return None
    if alvo < ini:
        resultado = dias_pregao_entre(alvo, ini, mercado, path=path)
        return None if resultado is None else -resultado
    total, cursor = 0, ini
    while cursor < alvo:
        cursor += timedelta(days=1)
        pregao = eh_pregao(cursor, mercado, path=path)
        if pregao is None:
            return None
        total += 1 if pregao else 0
    return total


def proximo_pregao(data, mercado: str, *, inclusive: bool = False,
                   path=None) -> date | None:
    """Próximo pregão confirmado; None se sair da cobertura antes."""
    dia = _data(data)
    if dia is None:
        return None
    cursor = dia if inclusive else dia + timedelta(days=1)
    for _ in range(370):
        pregao = eh_pregao(cursor, mercado, path=path)
        if pregao is None:
            return None
        if pregao:
            return cursor
        cursor += timedelta(days=1)
    return None


def _linha_dia(dia: date, *, path=None) -> dict:
    br = status_dia(dia, "BR_B3", path=path)
    eua = status_dia(dia, "US_NYSE", path=path)
    anbima = status_dia(dia, "BR_ANBIMA", path=path)
    fed = status_dia(dia, "US_FED", path=path)
    prox_br = proximo_pregao(dia, "BR_B3", path=path)
    prox_eua = proximo_pregao(dia, "US_NYSE", path=path)
    atencoes = [s["atencao"] for s in (br, eua, anbima, fed)
                if s.get("atencao") and s["estado"] in
                ("sem_cobertura", "calendario_indisponivel")]
    return {
        "data": dia.isoformat(),
        "br": br["pregao"],
        "br_nome": (f"{br['nome']} ({br['detalhe']})"
                    if br["nome"] and br["detalhe"] else br["nome"]),
        "eua": eua["pregao"],
        "eua_nome": (f"{eua['nome']} ({eua['detalhe']})"
                     if eua["nome"] and eua["detalhe"] else eua["nome"]),
        "anbima": anbima["pregao"], "anbima_nome": anbima["nome"],
        "fed": fed["pregao"], "fed_nome": fed["nome"],
        "proximo_pregao_br": prox_br.isoformat() if prox_br else None,
        "proximo_pregao_eua": prox_eua.isoformat() if prox_eua else None,
        "atencao": atencoes[0] if atencoes else None,
    }


def resumo_hoje(hoje=None, *, path=None, dias: int = 14) -> dict:
    """Bloco ``calendario`` do exportador: hoje + próximos ``dias``.

    ``br``/``eua`` são pregão na B3/NYSE (True/False, ou None sem
    cobertura confirmada); ``*_nome`` nomeia feriado/fim de semana.
    """
    dia = _data(hoje) if hoje is not None else date.today()
    if dia is None:
        dia = date.today()
    return {
        "hoje": _linha_dia(dia, path=path),
        "proximos": [_linha_dia(dia + timedelta(days=i), path=path)
                     for i in range(1, max(0, dias) + 1)],
    }
