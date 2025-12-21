# Instruções Copilot para Tesouro Macro Dashboard

## Visão Geral do Projeto
- **Propósito:** Dashboard Streamlit para indicadores macroeconômicos do Brasil, com dados em CSVs locais atualizados por scripts.
- **Entrypoint principal:** `indicadores_macro_br.py` (app Streamlit)
- **Módulos de dados:** Cada indicador (ex: Tesouro Direto, IPCA, DI Futuro) tem um módulo próprio de carregamento/processamento (ex: `tesouro_direto.py`, `ipca_ibge.py`).
- **Local dos dados:** Todos os CSVs ficam em `data/` (organizados por tema/subpasta).
- **Benchmarks:** Scripts em `benchmarks/` para testes de performance.
- **Testes:** Testes mínimos em `tests/` (foco em carregamento/importação de dados).

## Fluxos de Trabalho
- **Atualizar dados:** `python atualiza_dados_pesados.py` (atualiza todos os CSVs locais)
- **Rodar dashboard:** `streamlit run indicadores_macro_br.py`
- **Rodar testes:** `pytest tests/ -v`
- **Benchmark de carregamento:** `python benchmarks/benchmark_load.py`

## Padrões & Convenções
- **Cache:** Use `@lru_cache` ou `@st.cache_data` para cargas de dados pesadas.
- **Acesso a dados:** Sempre use `Path(__file__).resolve().parent` para caminhos de arquivos (nunca hardcode caminhos relativos).
- **Logging:** Prefira logging ao invés de print para diagnósticos.
- **UI:** Toda lógica de interface está no arquivo principal Streamlit; lógica de dados fica em módulos separados.
- **Sem fetch em tempo real:** Dados são atualizados offline, não no carregamento do dashboard.
- **Tabelas:** Use `st.table` para DataFrames, seguindo o CSS/tema do projeto.

## Integração & Dependências
- **Externo:** Streamlit, pandas, numpy e outros pacotes padrão de data science (veja `requirements.txt`).
- **Sem banco de dados:** Todos os dados são CSVs locais; não há integração com DB ou API.

## Exemplos
- Para adicionar novo indicador: crie um novo módulo (ex: `fgv_confianca.py`), adicione dados em `data/` e atualize o dashboard principal.
- Para novo teste: coloque o arquivo em `tests/` e cubra pelo menos importação e carregamento de dados.

## Arquivos de Referência
- App principal: `indicadores_macro_br.py`
- Loaders de dados: `data_loaders.py`, `data_helpers.py`, mais um módulo por indicador
- Dados: `data/`
- Testes: `tests/`
- Benchmarks: `benchmarks/`

---
Se tiver dúvida sobre algum fluxo ou padrão, consulte o `README.md` ou exemplos no app principal.
