# Revisão do Observatório Macro — 09/09/2026

## Direção do produto

Público prioritário: assessores, clientes e investidores. Tema escuro, sóbrio e legível. O diferencial proposto é facilitar a compreensão do cenário e permitir verificar suas evidências. A página inicial deve servir como síntese; Brasil, Investimentos, Radar, Conteúdo e Dados & Fontes oferecem aprofundamento.

## Melhorias aplicadas

| Área | Problema observado | Alteração |
|---|---|---|
| Legibilidade | Textos de apoio chegavam a aproximadamente 10,6 px e usavam cinza pouco contrastante | Textos centrais dos cartões em 14,4 px, entrelinha ampliada e cores secundárias mais claras |
| Navegação | CSS apontava para um seletor que não correspondia ao Streamlit instalado | Seletores corrigidos, estado ativo destacado, controles de 44 px, seis colunas no desktop e duas no celular |
| Navegação | Segundo clique podia retirar a seleção e voltar à página inicial | Callback preserva a escolha atual |
| Transparência | Metadados de atualização desapareciam em telas pequenas | Faixa de edição com data, bases aptas e ressalvas, também no celular |
| Conteúdo econômico | Texto fixo sugeria resiliência mesmo com IBC-Br negativo | Narrativas condicionais para avanço, recuo, estabilidade e dados ausentes; um mês não é apresentado como tendência |
| Investimentos | Justificativas podiam afirmar juros elevados mesmo com taxas baixas | Condições explícitas para juros, atividade, inflação e dívida; dados não finitos são tratados como indisponíveis |
| Evidência | Rótulo de confiança parecia uma medida quantitativa | Apresentação como avaliação qualitativa baseada em regras |
| Notícias | Frequência temática sugeria impacto comprovado no mercado | Manchetes neutras, distinção entre recorrência e impacto; classe recorrente substitui métrica de sensibilidade não calculada |
| Fontes | Fonte não identificada entrava na contagem de diversidade | Só fontes identificadas entram na contagem |
| Código | Regras de alocação estavam dentro do arquivo de interface | Extraídas para investment_lens.py, com testes independentes da renderização |

## Confiabilidade já corrigida nesta revisão

A atualização dos dados locais foi executada e auditada: 20 bases aptas, uma com ressalva e nenhum erro bloqueante. O spread Brasil–EUA de dez anos continua suspenso por falta de uma referência comum recente. A validade da auditoria e a cadência de cada fonte são verificadas novamente durante o uso, inclusive quando há dados em cache. Bases defasadas deixam de autorizar a síntese.

## Validação

- Suíte completa: 143 testes aprovados, incluindo 12 novos casos de consistência editorial.
- Navegador Edge: seis áreas principais e sete subseções adicionais, nas larguras de 1440 e 390 px; 26 capturas e medições, sem exceções Streamlit nem transbordamento horizontal detectado.
- Inspeção visual de abertura em desktop e celular e da seção editorial; conferência das dimensões reais dos controles.
- Verificação adicional do segundo clique na navegação após o ajuste de preservação da seleção.
- Funcionamento local em http://127.0.0.1:8502/. Nenhuma publicação ou ativação de IA paga nesta etapa.

## Evolução recomendada

1. **Manutenção:** o arquivo principal ainda tem cerca de 11 mil linhas e há uma versão legada extensa. Extrair as páginas gradualmente, preservando testes e removendo código somente após comprovar que não é utilizado.
2. **Conteúdo:** a edição recente ficou concentrada em uma fonte. Ampliar diversidade editorial entre fontes públicas e mostrar essa concentração; quantidade de notícias não substitui pluralidade.
3. **Metodologia:** calibrar e documentar os limiares econômicos com avaliação histórica. As regras atuais organizam leitura; não foram validadas como modelo preditivo ou de retorno.
4. **Experiência com clientes:** considerar um resumo exportável com data, fontes e condições que mudariam a leitura. Validar a utilidade com assessores antes de acrescentar novas telas.
5. **Publicação:** resolver acesso à URL pública configurada, que na consulta desta sessão redirecionou para uma página de aplicativo indisponível/sem acesso. A validação desta entrega é local.

## Limites da revisão

Houve inventário estrutural do repositório, revisão dos fluxos ativos, das regras de síntese, da atualização e dos testes. Isso não equivale a auditoria independente de segurança, conformidade financeira, acessibilidade completa ou leitura manual de cada linha dos arquivos legados. A verificação responsiva não cobre todos os navegadores e dispositivos.
