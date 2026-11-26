## MODIFIED Requirements

### Requirement: Artefato da run
Ao terminar todos os pares, o runner SHALL produzir um `RunArtifact` válido com um `run_id` ULID novo, `created_at` em UTC do início da run, `suite`, `mode` igual a `target.mode`, o `dataset_hash` do loader, um `config_hash` e os resultados em `cases` ordenados por `case_id` (comparação por code point) e `repetition`, independentemente da ordem de término. `config_hash` MUST ser o SHA-256, no formato `sha256:`, do JSON canônico da config validada antes da interpolação, de modo que trocar o valor de uma variável de ambiente não muda o hash. `totals.cost_usd` MUST ser a soma dos `cost_usd` reportados (0 quando nenhum foi reportado), `totals.duration_s` o tempo de parede da run, e `totals.error_rate` a fração de resultados com `infra_error`. Um resultado com `outcome.error` MUST NOT entrar no `error_rate`: o caso foi executado, e a falha do agente é medida pelas métricas. `metrics` MUST ter a definição resolvida de cada métrica da suíte; `scores` e `score_errors` de cada resultado e `aggregates` MUST ser os calculados pela spec `metrics`, com uma entrada em `scores` e em `aggregates` para cada métrica da suíte.

#### Scenario: Ordem estável
- **WHEN** a mesma suíte é executada duas vezes com targets que terminam em ordens diferentes
- **THEN** a sequência de pares (`case_id`, `repetition`) em `cases` é a mesma nas duas runs

#### Scenario: Totais
- **WHEN** de 4 resultados, um tem `infra_error`, um tem `outcome.error`, e os outcomes reportam `cost_usd` 0,10, 0,20 e nada
- **THEN** `totals.error_rate` é 0,25 e `totals.cost_usd` é 0,30

#### Scenario: Hash da config sem segredos
- **WHEN** a mesma suíte, com `target.headers` igual a `{"Authorization": "Bearer ${AGENT_TOKEN}"}`, é executada com dois valores diferentes de `AGENT_TOKEN`
- **THEN** as duas runs têm o mesmo `config_hash`

#### Scenario: Scores no artefato
- **WHEN** uma suíte com as métricas `tool_correct` (`builtin.exact_match`) e `cost` (`builtin.cost`) é executada sobre 3 casos
- **THEN** cada resultado tem as chaves `tool_correct` e `cost` em `scores`, `aggregates` tem as duas métricas, e `metrics` tem as duas definições resolvidas

## ADDED Requirements

### Requirement: Métricas válidas antes do primeiro caso
O runner SHALL resolver as métricas da suíte (spec `metrics`) antes de preparar o target, e MUST terminar a run com erro, sem executar nenhum caso e sem produzir artefato, quando alguma métrica é inválida.

#### Scenario: Métrica inválida
- **WHEN** a suíte declara uma métrica com `kind` não registrado
- **THEN** a run termina com erro, o target não é preparado nem chamado, e nenhum artefato é produzido
