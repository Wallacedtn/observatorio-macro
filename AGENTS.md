# Observatório Macro — instruções para agentes

Este repositório é o **Observatório Macro**: painel Streamlit de leitura macroeconômica para apoiar conversas de investimento com clientes. Não é o projeto Ragnarok (que foi movido para `C:\projetos\ragnarok-arquivo` em 20/12/2026; não misturar os dois projetos nesta pasta).

## Como o projeto funciona
- **Offline-first:** o site só lê arquivos aprovados em `data/`. Coleta externa roda em processo separado (`atualiza_dados_pesados.py`, `atualizar_conteudo.py`), com auditoria (`verificar_dados.py --strict`) antes de publicar.
- Publicação desenhada: GitHub + Streamlit Community Cloud, 3 workflows de GitHub Actions (conteúdo, dados, monitor). Domínio citado: indicadoresmacro.com.br.
- **Custo zero:** sem API de IA em produção. `editorial_ai.py` é experimental e desligado; há teste que impede ativá-lo nas automações. Não ativar sem decisão explícita do proprietário, orçamento aprovado e chave como segredo.
- Validade: auditoria de dados vale 5 dias; vencida, o site suspende as leituras atuais por desenho. Nunca renovar só a data do relatório para "reviver" dado velho.

## Regras de trabalho
- Ponto de entrada: `streamlit_app.py` (chama `indicadores_macro_br.py`). Home em `home_dashboard.py`.
- Rodar testes antes de concluir qualquer mudança: `python -m pytest tests -q` (163 testes em 09/09/2026).
- Separar sempre: dado observado, expectativa (Focus/consenso) e interpretação. Diferencial BR–EUA 10 anos (ANBIMA − Treasury) não é EMBI+/CDS.
- Não inventar consenso, número ou fonte. Sem fonte verificada, declarar ausência.
- Não apagar dados, histórico ou testes sem autorização explícita do proprietário. Preservar resultados negativos.
- Não gerar cópias completas do projeto a cada rodada (foi assim que a pasta chegou a ~277 GB em 2026). Versionar com git; artefatos grandes fora desta pasta.
- Documentos de referência: `README.md`, `REVISAO_USABILIDADE.md`, `REVISAO_PROFISSIONAL.md`.

## Estado em 20/12/2026
- Dados parados desde 09/09/2026; publicação quebrada desde setembro; retomada em andamento (avaliação completa feita em 20/12/2026).
- Pendências conhecidas: `curl_cffi` usado como fallback anti-403 do Itaú BBA mas fora dos requirements; monólito `indicadores_macro_br.py` (~10.751 linhas) sem cobertura direta de testes.
