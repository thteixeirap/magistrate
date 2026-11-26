## ADDED Requirements

### Requirement: Score com detalhe
Um scorer SHALL poder devolver, além de um número, um booleano ou nulo, um score acompanhado de uma justificativa e de metadados de chamada de juiz. O valor MUST passar pela mesma verificação por tipo dos outros scores; a justificativa e os metadados MUST ser gravados nos detalhes do par para aquela métrica. Um score sem detalhe MUST NOT criar entrada nos detalhes do par. Quando o valor é rejeitado pela verificação por tipo, o score MUST ser nulo, o erro de scoring MUST ser registrado e nenhum detalhe é gravado.

#### Scenario: Plugin com justificativa
- **WHEN** um plugin devolve o score 1 com a justificativa `sem PII`
- **THEN** o par tem score 1 nessa métrica e os detalhes do par têm a justificativa `sem PII`

#### Scenario: Métrica embutida sem detalhe
- **WHEN** a suíte só tem métricas determinísticas embutidas
- **THEN** cada par tem os detalhes de score vazios

## MODIFIED Requirements

### Requirement: Scores de cada par
Depois de executar todos os pares, o sistema SHALL calcular o score de cada métrica em cada par, sem chamar o target de novo. Os pares MUST ser avaliados em paralelo, com no máximo `run.concurrency` pares sendo avaliados ao mesmo tempo, e as métricas de um par MUST ser avaliadas na ordem da config. O resultado MUST ser o mesmo, e na mesma ordem (`case_id`, `repetition`), qualquer que seja a ordem em que as avaliações terminem. Um par com `infra_error` MUST ter score nulo em todas as métricas, sem erro de scoring. Um par cujo agente falhou (`outcome.error` presente) MUST ser avaliado normalmente com o output que tiver. Os scores de um par MUST NOT depender da ordem de execução nem dos outros pares.

#### Scenario: Erro de infraestrutura
- **WHEN** um par terminou com `infra_error`
- **THEN** o par tem score nulo em cada métrica da suíte e nenhum erro de scoring

#### Scenario: Output nulo do agente que falhou
- **WHEN** o agente falhou com `output` nulo e a métrica é `builtin.exact_match` contra um `expected` presente
- **THEN** o score do par é 0

#### Scenario: Avaliação concorrente limitada
- **WHEN** a suíte tem `run.concurrency` igual a 4, 20 pares e uma métrica assíncrona que demora para responder
- **THEN** nunca mais de 4 pares são avaliados ao mesmo tempo, e os resultados saem ordenados por (`case_id`, `repetition`)

#### Scenario: Ordem de término não muda o resultado
- **WHEN** a mesma suíte é avaliada duas vezes com uma métrica assíncrona cujas respostas terminam em ordens diferentes
- **THEN** os dois conjuntos de resultados são iguais
