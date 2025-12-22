# Tesouro Macro Dashboard — Copilot Instructions

## Big picture
- Streamlit dashboard (entrypoint: `indicadores_macro_br.py`) + módulos por indicador (`tesouro_direto.py`, `ipca_ibge.py`, `di_futuro_b3.py`, etc.).
- **Offline-first no runtime**: o app deve ler **apenas CSVs em `data/`**; rede é reservada ao job de atualização.
- Atualização offline gera/atualiza CSVs em `data/**` (ver `atualiza_dados_pesados.py`).

## Workflows (Windows)
- Atualizar dados (rede habilitada): `TESOURO_ALLOW_NETWORK=1 python atualiza_dados_pesados.py`
- Alternativa com auto-commit/push: execute `atualiza_dados_pesados.bat` (ativa `.venv`, roda update, faz `git add/commit/push` se houver mudanças).
- Rodar dashboard: `streamlit run indicadores_macro_br.py`
- Testes mínimos: `pytest tests/ -v` (ver `tests/test_basic.py`)
- Benchmark de load: `python benchmarks/benchmark_load.py`

## Conventions & constraints (project-specific)
- **Network gate**: `config.ALLOW_NETWORK` vem da env `TESOURO_ALLOW_NETWORK`.
	- Helpers que fazem rede (ex.: `utils._get_with_retry`, `data_helpers._get_with_retry`) **lançam erro** quando `ALLOW_NETWORK=False`.
	- No runtime, prefira caminho “CSV existe -> lê; senão -> retorna DF vazio” (ex.: `tesouro_direto.carregar_tesouro_bruto`).
- **Paths**: preferir `Path(__file__).resolve().parent` e os paths centralizados em `config.py` (ex.: `DATA_DIR`, `FOCUS_CACHE_FILE`).
	- Há módulos legados com paths string (ex.: `curvas_anbima.py`); evite introduzir novos hardcodes.
- **Caching**: loaders usam `@lru_cache` (ex.: `data_loaders.py`); UI usa `@st.cache_data` quando apropriado.
- **Separação**: UI fica no app Streamlit; módulos fazem leitura/processamento/atualização de CSV.

## Adding/changing an indicator (pattern)
- Crie/edite um módulo `foo.py` com duas APIs:
	- `carregar_*()` que lê CSV de `data/...` e retorna `pd.DataFrame` mesmo quando vazio.
	- `atualizar_*()` que baixa/transforma e grava CSV (deve exigir `ALLOW_NETWORK=True`).
- Registre a atualização no job `atualiza_dados_pesados.py` (ex.: `atualizar_historico_di_futuro`, `atualizar_cache_tesouro_bruto`).

## Deploy note (Render)
- Em produção, manter `TESOURO_ALLOW_NETWORK=0` (ou não definido): o site deve ser **CSV-only**; os CSVs chegam via pushes do job local.
