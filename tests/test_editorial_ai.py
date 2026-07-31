import json

import pandas as pd

import editorial_ai


def _approved_payload():
    return {
        "version": 1,
        "status": "approved",
        "mode": "daily",
        "generated_at": "2026-07-31T20:00:00+00:00",
        "model": "test-model",
        "title": "Cenário exige atenção à inflação",
        "executive_summary": "Inflação e juros continuam no centro da leitura doméstica.",
        "signals": [
            {
                "title": "Inflação segue relevante",
                "summary": "O IPCA avançou 0,16% no mês.",
                "why_it_matters": "A trajetória influencia as expectativas de juros.",
                "impact_direction": "misto",
                "horizon": "próximos meses",
                "confidence": "alta",
                "source_ids": ["N01"],
            },
            {
                "title": "Juros permanecem restritivos",
                "summary": "O Copom manteve a Selic.",
                "why_it_matters": "O custo de capital segue elevado.",
                "impact_direction": "neutro",
                "horizon": "próximos meses",
                "confidence": "média",
                "source_ids": ["N02"],
            },
        ],
        "allocation": [
            {
                "asset_class": "Pós-fixados",
                "stance": "favorece",
                "rationale": "Juros elevados mantêm a remuneração corrente relevante.",
                "horizon": "próximos meses",
                "confidence": "média",
                "source_ids": ["N02"],
            },
            {
                "asset_class": "Prefixados",
                "stance": "pede cautela",
                "rationale": "A inflação mantém sensibilidade na curva de juros.",
                "horizon": "próximos meses",
                "confidence": "média",
                "source_ids": ["N01", "N02"],
            },
            {
                "asset_class": "Tesouro IPCA+",
                "stance": "neutro",
                "rationale": "A proteção inflacionária precisa ser comparada ao risco de duração.",
                "horizon": "estrutural",
                "confidence": "média",
                "source_ids": ["N01"],
            },
        ],
        "risks": [
            {
                "title": "Persistência inflacionária",
                "description": "Novas pressões podem prolongar o aperto monetário.",
                "source_ids": ["N01", "N02"],
            }
        ],
        "sources": [
            {
                "id": "N01",
                "title": "IPCA avança 0,16% no mês",
                "summary": "Inflação oficial avançou 0,16%.",
                "content": "O IPCA avançou 0,16% no mês.",
                "source": "IBGE",
                "url": "https://example.com/ipca",
            },
            {
                "id": "N02",
                "title": "Copom mantém a Selic",
                "summary": "Decisão manteve a taxa básica.",
                "content": "O Copom manteve a Selic.",
                "source": "BCB",
                "url": "https://example.com/copom",
            },
        ],
    }


def test_validate_digest_accepts_grounded_payload():
    assert editorial_ai.validate_digest(_approved_payload()) == []


def test_validate_digest_rejects_ungrounded_number_and_recommendation():
    payload = _approved_payload()
    payload["signals"][0]["summary"] = "O IPCA avançou 9,99% e recomendamos comprar títulos."
    errors = editorial_ai.validate_digest(payload)
    assert any("número sem evidência" in error for error in errors)
    assert any("linguagem de recomendação" in error for error in errors)


def test_prepare_candidates_excludes_non_macro_headline():
    today = pd.Timestamp("2026-07-31")
    news = pd.DataFrame(
        [
            {
                "data": today,
                "titulo": "IPCA altera expectativa para juros",
                "resumo": "Inflação e Selic entram no radar.",
                "link": "https://example.com/macro",
                "fonte": "Fonte A",
                "escopo": "Brasil",
                "conteudo": "IPCA, inflação e juros.",
            },
            {
                "data": today,
                "titulo": "Migrantes cruzam fronteira durante a madrugada",
                "resumo": "Autoridades acompanharam o caso.",
                "link": "https://example.com/migracao",
                "fonte": "Fonte A",
                "escopo": "Global",
                "conteudo": "Notícia sem relação econômica.",
            },
        ]
    )
    candidates = editorial_ai.prepare_ai_candidates(news, today=today, days=3, limit=10)
    assert [item["title"] for item in candidates] == ["IPCA altera expectativa para juros"]


def test_missing_api_key_preserves_existing_digest(tmp_path, monkeypatch):
    digest_path = tmp_path / "resumo_diario.json"
    original = _approved_payload()
    digest_path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(editorial_ai, "EDITORIAL_STATUS_JSON", tmp_path / "status.json")

    result = editorial_ai.generate_digest(output_path=digest_path)

    assert result["status"] == "skipped"
    assert json.loads(digest_path.read_text(encoding="utf-8")) == original


def test_status_file_keeps_daily_and_weekly_records(tmp_path, monkeypatch):
    status_path = tmp_path / "status.json"
    monkeypatch.setattr(editorial_ai, "EDITORIAL_STATUS_JSON", status_path)

    editorial_ai._status("approved", "Diário aprovado.", mode="daily")
    editorial_ai._status("skipped", "Sem carta hoje.", mode="weekly")

    saved = json.loads(status_path.read_text(encoding="utf-8"))
    assert saved["modes"]["daily"]["status"] == "approved"
    assert saved["modes"]["weekly"]["status"] == "skipped"
