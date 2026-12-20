# Revisão de utilidade e redundância — 09/09/2026

Avaliando como assessor ou investidor, o principal problema era a repetição da síntese em vários formatos, enquanto os dados e a agenda exigiam muita rolagem. Esta revisão reduz essa carga e preserva o aprofundamento nas áreas específicas.

## O que foi simplificado

| Elemento | Avaliação de uso | Tratamento aplicado |
|---|---|---|
| Manchete + regime + síntese | Repetiam a mesma interpretação, com jargão | Abertura curta, linguagem mais direta e sem painel separado de regime |
| Cartões de alocação na inicial | Repetiam a leitura rápida e parte de Investimentos | Retirados da inicial; atalho leva à análise completa |
| Atividade, crédito e fiscal em três blocos longos | Úteis para aprofundar, excessivos para a primeira leitura | Mantidos em seção expansível |
| Verificação das bases | Data e avisos repetidos no topo e no fim | Faixa única de verificação; detalhes permanecem em Dados & Fontes |
| Juros elevados sem Selic na abertura | A principal afirmação não tinha seu indicador junto | Selic incluída entre as evidências; crédito continua nas análises detalhadas |
| Agenda no fim | Informação útil aparecia depois de várias repetições | Antecipada, com atalho para o calendário completo |
| Regime, mapa e leitura rápida em Investimentos | Mesmo argumento em formatos sucessivos | Retirada a repetição da leitura rápida e o bloco explicativo do funcionamento do painel |
| Tema dominante e classe recorrente no briefing | Métricas da classificação, de pouca utilidade ao leitor | Removidos os cartões e o preâmbulo; preservados período, número de notícias, fontes e matérias |
| Avaliação qualitativa em todos os cartões | Etiqueta idêntica e repetitiva | Explicação mantida uma única vez na seção |

## Referências consultadas

- [Bloomberg Markets](https://www.bloomberg.com/markets): referência editorial pública. O terminal profissional não foi acessado nesta revisão.
- [Trading Economics — calendário](https://tradingeconomics.com/calendar): apresenta evento, resultado, anterior e consenso, além de filtros de período. A comparação entre referências torna uma divulgação mais útil do que um número isolado.
- [Banco Central — Focus](https://www.bcb.gov.br/publicacoes/focus): distingue expectativas dos participantes de projeções do Banco Central. No Observatório, separar observado, expectativa e interpretação é essencial para evitar leituras equivocadas.

As decisões de simplificação são julgamento de produto aplicado ao público informado pelo proprietário. Não houve teste com usuários reais nem cópia do design das referências.

## O que ainda oferece maior retorno de melhoria

1. **Mudanças entre divulgações.** Criar uma comparação explícita de valor anterior, atual e variação, respeitando revisões e períodos. Um cenário pode permanecer igual por semanas: o leitor precisa saber se realmente houve novidade. Não preencher consenso sem uma fonte que o forneça.
2. **Concentração de notícias.** A edição examinada tinha uma fonte. A contagem agora fica explícita; o próximo ganho é diversidade efetiva e uma seleção que evite matérias sobre o mesmo fato.
3. **Linguagem técnica sob demanda.** Carrego, duration e prêmio fiscal são naturais para assessores, mas merecem explicação curta para clientes. Na abertura, reduzir jargão é mais útil do que acrescentar um glossário inteiro.
4. **Relevância dos indicadores.** Manter o que responde a uma pergunta: o que aconteceu, como se compara, por que importa, qual é a fonte. Indicadores sem série legível, referência ou aplicação clara não devem ganhar um cartão apenas para preencher espaço.
5. **Calibração da interpretação.** Termos como favorece e pede cautela ainda vêm de regras simples. A interface deve manter evidência e condição de mudança junto de cada conclusão; sofisticação visual não transforma essas regras em previsão validada.

Não acrescentaria agora mais páginas, um feed muito volumoso, cotações decorativas ou animações. Primeiro avaliaria se assessores conseguem encontrar em um minuto os dados para explicar uma mudança de cenário a um cliente.

## Evidências da validação

- 143 testes aprovados após a simplificação inicial.
- Navegador em 1440 e 390 px: abertura, investimentos, agenda e conteúdo; atalhos e seção expansível funcionando.
- Sem exceções na interface ou transbordamento horizontal detectado nas páginas medidas.
- No celular de 390 px, a altura da inicial caiu de 5.160 para 3.079 px, aproximadamente 40%. O início da agenda passou de 4.310 para 2.402 px. Medições locais com a mesma edição de dados; variam com conteúdo e dispositivo.
- Alterações locais; sem publicação.

## Continuação: comparações e diversidade

- Os cartões de IPCA, IBC-Br e Selic agora mostram valor anterior, referência e diferença em pontos percentuais. O IPCA usa acumulados de 12 meses; o IBC-Br compara taxas mensais; a Selic compara observações diárias.
- A comparação usa a versão atual das séries históricas, que pode incorporar revisões. Não representa surpresa frente ao consenso nem mudança entre arquivos publicados em momentos diferentes.
- Lacunas mensais, valores inválidos, histórico insuficiente e divergência em relação ao indicador aprovado impedem a comparação. As autorizações de atualidade continuam sendo respeitadas.
- A seleção de notícias prioriza fontes ainda não representadas entre as matérias elegíveis e depois a variedade temática. Links idênticos são deduplicados mesmo quando o título muda.
- Na edição examinada, a janela de três dias tem uma fonte e informa essa limitação. O panorama de sete dias seleciona quatro fontes: Agência Brasil, Banco Central Europeu, Banco do Japão e IBGE. Nenhuma fonte foi adicionada artificialmente nem a janela curta foi alargada.
- Validação: 152 testes aprovados; comparações e panorama semanal conferidos em navegador a 1440 e 390 px.

## Ajustes a partir das capturas: desempenho e agenda

- Eliminado carregamento de tabelas Focus não consumidas por Mercados. O processamento anual relia e normalizava a mesma base 48 vezes; o cache agora reaproveita a base por caminho, tamanho e data de modificação. As tabelas também respeitam mudanças nos arquivos.
- Medição com cProfile, mesmo método e arquivos: etapa Focus de 53,14 s para 2,59 s. Na navegação local com navegador, a entrada em Brasil após a inicial foi de aproximadamente 1,20 s. Isso não mede latência nem partida a frio da hospedagem pública.
- Histórico de mercados renderizado somente quando selecionado. Mensagens técnicas automáticas de cache desativadas; permanecem mensagens de carregamento compreensíveis.
- Faixa de edição/bases removida conforme preferência do usuário. Controles de validade e a seção Dados & Fontes permanecem operantes.
- Intervalos de datas não quebram mais no meio do dia; títulos dos eventos podem ocupar mais de uma linha.
- Contexto do BCE vinculado à reunião de 10/09/2026: taxa de depósitos 2,25%, pesquisa Reuters de 03/09 indicando 2,50%; cenários para confirmação, acima e abaixo. Fontes estão no cartão. Conteúdo expira antes da decisão e não é reaproveitado automaticamente em outra reunião.
- Eventos sem consenso verificado informam essa ausência. Nenhum cenário é apresentado como retorno garantido.
- Validação: 154 testes; navegador sem exceções, histórico acessível, faixa removida, cenários e layout móvel verificados.

## Edição transversal: informação principal primeiro

Direção adotada após o pedido de maior autonomia: usar exemplos pontuais como critério de produto para o conjunto do site. A abertura deve priorizar o fato; aprofundamento deve ser opcional; não criar cartões apenas para descrever a classificação interna do painel.

- Agenda inteira: removidos cenários de alta/baixa/confirmação e o bloco inicial de concentração temática. Cartões curtos com data, evento, referência disponível, expectativa verificada e fonte.
- Referências locais estendidas para Selic, IPCA mensal, serviços, varejo e indústria nacional. Indicadores regionais e IPCA-15 não herdam indevidamente valores de séries diferentes. Último dado nunca é apresentado como consenso.
- Notícias: manchete, resumo, importância e fonte visíveis; classes relacionadas, transmissão e acompanhamento em detalhes que abrem sem recarregar o aplicativo. Removida numeração decorativa S01/S02.
- Investimentos: retirado o mapa de classes que repetia os cartões; evidência permanece visível e acompanhamento fica recolhido.
- Riscos: situação e evidência à vista; exposições e gatilhos sob demanda.
- Todas as áreas: títulos mais curtos e aberturas menores. Tema escuro e os controles de validade preservados.
- Validação automatizada: 155 testes aprovados, incluindo correspondência correta entre eventos e séries.

## Nova página inicial: mudanças e exploração histórica

A abertura foi reconstruída em home_dashboard.py, com responsabilidades próprias, substituindo a sequência de hero, tese de alocação e cartões repetidos.

- Faixa comparável de inflação, atividade e juros, com período e variação.
- Duas mudanças factuais: inflação em 12 meses e atividade mensal. Cada texto depende da direção dos valores, distingue fato de interpretação e apresenta fonte.
- Agenda ao lado da leitura no desktop; sequência adaptada ao celular.
- Gráfico interativo de IPCA, IBC-Br e Selic, com janelas de 12, 24 e 36 meses, valores ao passar o cursor e download do recorte em CSV.
- O gráfico respeita o limite do snapshot aprovado. Lacunas mensais permanecem ausentes e linhas não são ligadas através delas. IPCA exige 12 meses completos; IBC-Br não calcula variação sobre intervalos faltantes.
- Renda fixa e demais classes continuam na área Investimentos. A inicial prioriza observação e investigação.
- Validação: 163 testes aprovados; navegação e visual em 1440/390 px; troca de indicador e janela, download e atalho da agenda verificados; nenhum erro JavaScript detectado.
- A entrega permanece local. Não mede disponibilidade nem latência do domínio público indicadoresmacro.com.br.
