from __future__ import annotations

import json
import os
import signal
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("America/Sao_Paulo")

import pandas as pd

from dados_focus import atualizar_cache_focus
from noticias import atualizar_noticias_multifonte_csv
from escrita_atomica import salvar_json_atomico


ROOT_DIR = Path(__file__).resolve().parent
NEWS_STATUS_FILE = ROOT_DIR / "data" / "noticias" / "status_fontes.json"


class _TetoConteudo(BaseException):
    pass


def main() -> int:
    # Teto total (focus+notícias): cortou, confessa e publica o resto.
    teto = float(os.getenv("CONTEUDO_TETO_S", "") or 600.0)
    if not (hasattr(signal, "SIGALRM")
            and threading.current_thread() is threading.main_thread()):
        return _main_conteudo()
    anterior = signal.signal(
        signal.SIGALRM,
        lambda *_: (_ for _ in ()).throw(
            _TetoConteudo(f"teto do conteúdo ({teto:.0f}s) estourado")))
    signal.setitimer(signal.ITIMER_REAL, teto)
    try:
        return _main_conteudo()
    except _TetoConteudo as erro:
        signal.setitimer(signal.ITIMER_REAL, 0)
        print(f"⏱ {erro}: cortando e publicando o resto (parcial).")
        return 0
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, anterior)


def _main_conteudo() -> int:
    if os.getenv("TESOURO_ALLOW_NETWORK", "").strip() != "1":
        raise RuntimeError("Defina TESOURO_ALLOW_NETWORK=1 para atualizar conteúdo externo.")

    # Focus e notícias são independentes: a falha de um não impede o outro
    # de coletar nem de publicar. Falha parcial confessa no status
    # ("parcial") e retorna 0; retorna 1 só se os dois falharem.
    failures: list[dict[str, str]] = []

    focus_error: str | None = None
    try:
        atualizar_cache_focus()  # Focus sai seg 8h30: não esperar o job da noite
        print("Focus ok.")
    except Exception as exc:  # notícia não pode cair por causa do Focus
        focus_error = str(exc)
        failures.append({"stage": "focus", "error": focus_error})
        print(f"Focus falhou (segue para notícias; status parcial): {exc}")

    news_error: str | None = None
    news = None
    try:
        news = atualizar_noticias_multifonte_csv(
            max_items_por_fonte=50,
            max_total=500,
            baixar_imagens=False,
            max_imagens=0,
            baixar_conteudo=True,
            max_conteudo_items=45,
            conteudo_max_chars=5000,
            conteudo_lookback_days=10,
        )
        if news is None:
            raise RuntimeError("coletor de notícias retornou None")
        if len(news) == 0:
            raise RuntimeError(
                "coletor de notícias retornou vazio; sucesso silencioso "
                "não entra")
    except Exception as exc:
        news_error = str(exc)
        failures.append(
            {"stage": "news_and_rule_based_curation", "error": news_error}
        )
        print(f"Notícias falharam: {exc}")

    if news is None:
        source_counts: dict[str, int] = {}
        dates = pd.Series(dtype="datetime64[ns]")
        items = 0
    else:
        source_counts = {
            str(source): int(count)
            for source, count in news.get("fonte", pd.Series(dtype=str))
            .fillna("")
            .astype(str)
            .str.strip()
            .replace("", "Não informada")
            .value_counts()
            .items()
        }
        dates = pd.to_datetime(news.get("data", pd.Series(dtype="datetime64[ns]")), errors="coerce")
        items = int(len(news))
    agora_sp = pd.Timestamp(datetime.now(LOCAL_TZ)).tz_localize(None)
    recent_cutoff = agora_sp.normalize() - pd.Timedelta(days=7)
    # Fonte principal zerada na rodada (cache de ontem não conta) e
    # falha de feed confessam "parcial": edição de 22/12 noite saiu
    # sem nenhuma Agência Brasil com status "ok".
    agencia_rodada = None
    falhas_fontes: list = []
    if news is not None:
        agencia_rodada = getattr(news, "attrs", {}).get(
            "agencia_brasil_itens_rodada")
        falhas_fontes = getattr(news, "attrs", {}).get(
            "falhas_fontes") or []
    parcial_noticias = bool(falhas_fontes) or agencia_rodada == 0
    status = {
        "generated_at": datetime.now(LOCAL_TZ).isoformat(timespec="seconds"),
        "status": ("error" if len(failures) >= 2 else
                   "parcial" if failures or parcial_noticias else "ok"),
        "agencia_brasil_itens_rodada": agencia_rodada,
        "falhas_fontes": falhas_fontes,
        "focus_status": "error" if focus_error is not None else "ok",
        "focus_error": focus_error,
        "failures": failures,
        "items": items,
        "items_last_7_days": int((dates >= recent_cutoff).sum()),
        "active_sources": int(len(source_counts)),
        "source_counts": source_counts,
        "cost": "zero",
    }
    salvar_json_atomico(NEWS_STATUS_FILE, status, ensure_ascii=False, indent=2)
    focus_result: dict[str, object] = {
        "stage": "focus",
        "status": "error" if focus_error is not None else "ok",
    }
    if focus_error is not None:
        focus_result["error"] = focus_error
    news_result: dict[str, object] = {
        "stage": "news_and_rule_based_curation",
        "status": ("error" if news_error is not None else
                   "parcial" if parcial_noticias else "ok"),
        "items": items,
        "active_sources": int(len(source_counts)),
        "agencia_brasil_itens_rodada": agencia_rodada,
        "falhas_fontes": falhas_fontes,
        "cost": "zero",
    }
    if news_error is not None:
        news_result["error"] = news_error
    results = [focus_result, news_result]
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 1 if len(failures) >= 2 else 0


if __name__ == "__main__":
    raise SystemExit(main())
