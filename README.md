# Observatório Macro

Painel Streamlit para leitura profissional do cenário macroeconômico e apoio às conversas de investimento com clientes.

## Como o projeto funciona

O site é **offline-first**: durante a visita do cliente, ele apenas lê os arquivos aprovados da pasta `data/`. O acesso às fontes externas ocorre em um processo separado de atualização. Isso deixa a navegação mais rápida e evita que uma fonte instável derrube o site.

Fluxo de publicação:

1. as fontes públicas são consultadas;
2. `verificar_dados.py` confere presença, integridade, cobertura e defasagem;
3. se não houver erro crítico, os novos arquivos de `data/` são enviados ao GitHub;
4. o Streamlit Community Cloud atualiza o site.

Para juros longos, o painel usa a curva prefixada zero-cupom da ANBIMA. O antigo card de DI Futuro foi retirado porque o endpoint leve da B3 não oferece estabilidade suficiente para uma publicação gratuita e automática. O diferencial Brasil–EUA de dez anos é calculado localmente como curva ANBIMA 10Y menos Treasury 10Y (DGS10/FRED); ele não deve ser interpretado como EMBI+, CDS ou uma medida pura de risco-país.

## Abrir o site localmente

No terminal do projeto:

```powershell
.venv\Scripts\streamlit.exe run streamlit_app.py
```

O ponto de entrada original, `indicadores_macro_br.py`, continua válido.

## Atualizar e conferir os dados

No Windows, execute:

```powershell
.\atualiza_dados_pesados.ps1
```

O comando atualiza as bases e gera `data/status_painel.json`. Por segurança, ele não envia nada para a internet sem a opção explícita `-Publicar`.

Para auditar os arquivos sem consultar fontes externas:

```powershell
.venv\Scripts\python.exe verificar_dados.py --strict
```

## Atualização automática

Existem duas rotinas independentes no GitHub Actions, sempre no horário de São Paulo:

- `.github/workflows/atualizar-conteudo.yml`: atualiza notícias para a curadoria automática às **7h17, 12h37 e 18h17**, de segunda a sexta;
- `.github/workflows/atualizar-dados.yml`: atualiza todas as bases macro e de mercado às **20h17**, de segunda a sexta.

Uma terceira rotina, `.github/workflows/monitorar-publicacao.yml`, funciona como vigia gratuito. Ela roda depois das duas atualizações e também às **9h07 e 21h07**, de segunda a sexta. O monitor confirma que:

- o relatório consolidado dos dados é recente e não contém erro bloqueante;
- fontes opcionais defasadas continuam fora da leitura;
- o endpoint de saúde e a página pública do Streamlit estão respondendo;
- uma falha na rotina anterior não passa despercebida.

Quando encontra um problema, a rotina abre uma ocorrência no GitHub com o link da execução e o relatório técnico. Quando a verificação volta ao normal, a ocorrência é encerrada automaticamente. Esse mecanismo usa apenas recursos do próprio GitHub e não adiciona API paga.

A leitura diária, o panorama semanal, a matriz de investimentos e o monitor de riscos são produzidos por regras locais auditáveis. Os arquivos novos só são publicados depois das validações; se uma fonte falhar, a última base válida continua no site.

A curadoria consulta fontes primárias brasileiras — IBGE, Banco Central do Brasil e Agência Brasil — e fontes institucionais internacionais como Federal Reserve, BCE, FMI, BIS, OCDE e Banco Mundial. A seleção equilibra tema e origem para evitar que uma única agência domine a abertura. O arquivo `data/noticias/status_fontes.json` registra quantos itens e fontes participaram de cada atualização.

### Validade da leitura publicada

O site reavalia a idade da auditoria a cada navegação. Após cinco dias sem uma auditoria válida, ou quando o relatório contém erros bloqueantes, as leituras atuais ficam suspensas; a área Dados & Fontes continua disponível para mostrar a situação. Datas ausentes, inválidas ou mais de três horas no futuro também impedem o uso do relatório.

As telas detalhadas e a síntese compartilham as janelas de recência de cada frequência. A síntese retira séries vencidas e fica suspensa quando faltam os indicadores essenciais. Renovar apenas a data do relatório não torna uma série antiga utilizável. A recuperação exige atualizar as bases pelo processo existente e executar a validação; o site não consulta fontes externas nem reescreve o relatório durante a navegação.

### Política de custo zero

O funcionamento publicado não usa API de IA, não exige cartão, créditos ou segredos e não gera cobrança por modelo. O módulo experimental `editorial_ai.py` permanece desligado e fora das rotinas agendadas, para uma eventual avaliação futura.

Se essa decisão mudar no futuro, a ativação deverá ser feita em uma etapa separada, com orçamento aprovado, chave nova armazenada apenas como segredo e testes de custo antes da publicação.

## Publicar para clientes

Rota recomendada: **GitHub + Streamlit Community Cloud**.

Pré-requisitos que dependem do proprietário do projeto:

1. criar ou escolher um repositório GitHub;
2. enviar este projeto para a branch principal;
3. em [share.streamlit.io](https://share.streamlit.io), criar o aplicativo apontando para `streamlit_app.py` e Python 3.12;
4. na área de compartilhamento, decidir se o acesso será público ou restrito a e-mails;
5. confirmar no GitHub que a automação possui permissão para gravar o conteúdo do repositório.

Não há chave de IA no GitHub Actions, no Streamlit ou no navegador.

Referências oficiais: [publicação no Streamlit](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy), [controle de acesso](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app) e [agendamento no GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).

## Dependências e testes

- `requirements.txt`: somente o necessário para servir o site;
- `requirements-update.txt`: complementos usados na coleta de dados;
- `tests/`: testes automatizados do projeto.

```powershell
.venv\Scripts\python.exe -m pytest tests -q
```
