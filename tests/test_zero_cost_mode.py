from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_AUTOMATION_FILES = (
    ROOT / "atualizar_conteudo.py",
    ROOT / "atualiza_dados_pesados.py",
    ROOT / ".github" / "workflows" / "atualizar-conteudo.yml",
    ROOT / ".github" / "workflows" / "atualizar-dados.yml",
)
FORBIDDEN_MARKERS = (
    "OPENAI_API_KEY",
    "OPENAI_EDITORIAL_MODEL",
    "generate_digest",
    "editorial_ai.py",
)


def test_automacoes_de_producao_nao_ativam_api_paga():
    for path in PRODUCTION_AUTOMATION_FILES:
        content = path.read_text(encoding="utf-8")
        for marker in FORBIDDEN_MARKERS:
            assert marker not in content, f"{marker} encontrado em {path.name}"
