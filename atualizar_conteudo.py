from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd

from dados_focus import atualizar_cache_focus
from noticias import atualizar_noticias_multifonte_csv


ROOT_DIR = Path(__file__).resolve().parent
NEWS_STATUS_FILE = ROOT_DIR / "data" / "noticias" / "status_fontes.json"


def main() -> int:
    if os.getenv("TESOURO_ALLOW_NETWORK", "").strip() != "1":
        raise RuntimeError("Defina TESOURO_ALLOW_NETWORK=1 para atualizar conteúdo externo.")

    try:
        atualizar_cache_focus()  # Focus sai seg 8h30: não esperar o job da noite
        print("Focus ok.")
    except Exception as exc:  # notícia não pode cair por causa do Focus
        print(f"Focus falhou (segue sem): {exc}")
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
    recent_cutoff = pd.Timestamp.now().normalize() - pd.Timedelta(days=7)
    status = {
        "generated_at": pd.Timestamp.now().isoformat(),
        "items": int(len(news)),
        "items_last_7_days": int((dates >= recent_cutoff).sum()),
        "active_sources": int(len(source_counts)),
        "source_counts": source_counts,
        "cost": "zero",
    }
    NEWS_STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    NEWS_STATUS_FILE.write_text(
        json.dumps(status, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    results = [
        {
            "stage": "news_and_rule_based_curation",
            "status": "ok",
            "items": int(len(news)),
            "active_sources": int(len(source_counts)),
            "cost": "zero",
        }
    ]
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
