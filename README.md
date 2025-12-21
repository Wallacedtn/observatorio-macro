# Tesouro Macro Dashboard

Dashboard Streamlit para indicadores macroeconômicos brasileiros.

## Estrutura do Projeto

- `indicadores_macro_br.py`: App principal Streamlit
- `indicadores_macro_br_v1_ok.py`: Versão backup
- Módulos de dados: `tesouro_direto.py`, `ipca_ibge.py`, etc.
- `data/`: CSVs armazenados
- `tests/`: Testes unitários
- `benchmarks/`: Scripts de benchmark

## Instalação

```bash
pip install -r requirements.txt
```

Notas:
- O `requirements.txt` usa versões pinadas (`==`) para deixar o ambiente reprodutível.
- Se você adicionar/atualizar dependências, prefira manter esse padrão (ex.: `icalendar==6.3.2`).

## Execução

```bash
# Atualizar dados
python atualiza_dados_pesados.py

# Alternativa (Windows): roda a atualização e faz auto-commit/push se houver mudanças
atualiza_dados_pesados.bat

# Obs.: o `.bat` é portátil e usa a pasta do próprio arquivo (sem caminho fixo).

# Rodar dashboard
streamlit run indicadores_macro_br.py
```

## Testes

```bash
# Instalar pytest se necessário
pip install pytest

# Rodar testes
pytest tests/ -v
```

## Benchmarks

```bash
# Medir performance de carregamento
python benchmarks/benchmark_load.py
```

## Performance

- Carregamento total dos dados principais: ~0.5s
- Processamento básico: ~0.04s
- Arquivo principal: 6093 linhas (considerar refatoração futura)

## Desenvolvimento

- Use `@lru_cache` para funções que carregam dados
- Padronize logging em vez de print()
- Mantenha caminhos com `Path(__file__).resolve().parent`
- Testes cobrem imports básicos e carregamento de CSVs