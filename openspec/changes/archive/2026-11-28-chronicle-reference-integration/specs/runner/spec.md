## ADDED Requirements

### Requirement: Contexto de trace por tentativa
O runner SHALL enviar em cada tentativa um `CaseRequest.trace_context` com um `traceparent` W3C (versão `00`) válido (RUN-05). Todas as tentativas da mesma run MUST compartilhar o mesmo `trace_id`, e cada tentativa MUST ter um `parent-id` (span) próprio, diferente de zero e diferente dos das outras tentativas da run, inclusive dos retries do mesmo par. Quando o ambiente do runner tem um `TRACEPARENT` válido, a run MUST herdar dele o `trace_id` e as flags, e o `TRACESTATE` do ambiente, quando presente, MUST ir em `tracestate`; caso contrário, o `trace_id` MUST ser aleatório e diferente de zero, as flags MUST ser `01`, e `tracestate` MUST ficar ausente. Um `TRACEPARENT` inválido no ambiente MUST ser ignorado.

#### Scenario: Mesmo trace, spans distintos
- **WHEN** uma run com 3 casos e um retry é executada
- **THEN** os 4 `CaseRequest`s recebidos têm o mesmo `trace_id` e 4 `parent-id`s distintos

#### Scenario: Trace herdado do CI
- **WHEN** o runner roda com `TRACEPARENT=00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01` no ambiente
- **THEN** todo `trace_context.traceparent` enviado começa com `00-4bf92f3577b34da6a3ce929d0e0e4736-` e termina com `-01`, e nenhum tem `parent-id` igual a `00f067aa0ba902b7`

#### Scenario: TRACEPARENT inválido no ambiente
- **WHEN** o runner roda com `TRACEPARENT=lixo` no ambiente
- **THEN** a run segue com um `trace_id` novo e todo `traceparent` enviado é válido

### Requirement: Modo de execução efetivo
O runner SHALL resolver um único modo efetivo por run (RUN-06) a partir do modo pedido, que é o modo passado pela CLI ou, na falta dele, `target.mode`. Os modos suportados pelo target MUST ser `live`, `target.mode` e os de `target.modes`. Quando o modo pedido é suportado, ele MUST ser o modo efetivo; caso contrário, o modo efetivo MUST ser `live`. Todo `CaseRequest` da run MUST levar o modo efetivo.

#### Scenario: Modo declarado
- **WHEN** a config tem `target.modes: [replay, hybrid]` e a run pede `hybrid`
- **THEN** todo `CaseRequest` tem `mode` igual a `hybrid`

#### Scenario: Modo não declarado cai para live
- **WHEN** a config tem `target.mode: replay`, não declara `target.modes`, e a run pede `fake`
- **THEN** todo `CaseRequest` tem `mode` igual a `live`

#### Scenario: Sem pedido, vale a config
- **WHEN** a config tem `target.mode: fake` e a run não pede modo
- **THEN** todo `CaseRequest` tem `mode` igual a `fake`

## MODIFIED Requirements

### Requirement: Cada caso e repetição é executado
Para uma suíte carregada, o runner SHALL executar o target uma vez por par (caso, repetição), com `repetition` de 0 a `run.repetitions - 1`, e produzir exatamente um resultado por par. Cada execução MUST enviar um `CaseRequest` com o `run_id` da run, o caso como está no dataset (inclusive caminhos referenciados como foram escritos), o modo efetivo da run (requisito "Modo de execução efetivo"), o contexto de trace da tentativa (requisito "Contexto de trace por tentativa") e o índice da repetição. Todos os pares da mesma run MUST usar o mesmo `run_id`.

#### Scenario: Dataset com repetições
- **WHEN** uma suíte com 3 casos e `run.repetitions: 2` é executada
- **THEN** o target recebe 6 `CaseRequest`s, um para cada par de caso e repetição 0 e 1, todos com o mesmo `run_id`, e a run tem 6 resultados

#### Scenario: Caso chega como está no dataset
- **WHEN** um caso tem `input.fixture` igual a `fixtures/fizzbuzz-py` e a config declara `dataset.refs: ["input.fixture"]`
- **THEN** o `CaseRequest` recebido pelo target tem `case.input.fixture` igual a `fixtures/fizzbuzz-py`

#### Scenario: Modo repassado
- **WHEN** a config tem `target.mode: replay` e a run não pede outro modo
- **THEN** todo `CaseRequest` da run tem `mode` igual a `replay`

### Requirement: Target shell
Para `target.kind: shell`, o runner SHALL executar `target.command` como um processo, sem passar por um shell, com o `CaseRequest` em JSON UTF-8 no stdin, que é fechado em seguida. O diretório de trabalho MUST ser `target.cwd` resolvido em relação ao diretório da config, ou o próprio diretório da config quando `cwd` é omitido, e um primeiro elemento relativo do comando que contém `/` MUST ser resolvido em relação a esse diretório. O ambiente do processo MUST ser o ambiente do runner com as variáveis de `target.env` sobrepostas e, por cima de ambos, `TRACEPARENT` (e `TRACESTATE`, quando o contexto tem `tracestate`; ausente caso contrário) com os valores do `trace_context` da tentativa. A resposta MUST ser classificada pelas regras do protocolo do target (`classify_shell`). O stderr do target MUST NOT ser gravado no `run.json`; os últimos trechos dele MUST ser mostrados na saída de erro da CLI quando a tentativa falha. Um stdout maior que 16 MiB MUST ser uma violação de protocolo.

#### Scenario: Caso executado
- **WHEN** o comando lê o `CaseRequest`, escreve um `CaseOutcome` válido no stdout e termina com código 0
- **THEN** o resultado do caso tem o `outcome` com o mesmo conteúdo e nenhum `infra_error`

#### Scenario: Diretório de trabalho padrão
- **WHEN** a config está em `suite/magistrate.yaml`, não declara `cwd`, e o runner é chamado de outro diretório
- **THEN** o processo do target roda com diretório de trabalho `suite/`

#### Scenario: Variáveis de ambiente
- **WHEN** a config declara `target.env: {AGENT_MODE: "eval"}` e o runner roda com `PATH` definido
- **THEN** o processo do target enxerga `AGENT_MODE=eval` e o mesmo `PATH` do runner

#### Scenario: Log no stdout
- **WHEN** o comando escreve uma linha de log antes do `CaseOutcome` no stdout e termina com código 0
- **THEN** o resultado tem `infra_error` com `kind` igual a `protocol_violation`, e o target não é executado de novo para esse par

#### Scenario: Comando inexistente
- **WHEN** `target.command` é `["nao-existe-agent"]`
- **THEN** a run termina com erro antes de executar qualquer caso, nomeando o comando, em vez de registrar uma falha por caso

#### Scenario: TRACEPARENT no ambiente
- **WHEN** o runner executa um caso pelo target shell, inclusive com `target.env: {TRACEPARENT: "x"}`
- **THEN** o processo enxerga `TRACEPARENT` igual ao `trace_context.traceparent` do `CaseRequest` que recebeu no stdin

### Requirement: Target HTTP
Para `target.kind: http`, o runner SHALL enviar `POST` para `target.url` seguido de `/v1/cases:run`, com o `CaseRequest` em JSON no corpo, `Content-Type: application/json` os cabeçalhos de `target.headers` e, sobrepondo qualquer cabeçalho de mesmo nome (sem diferenciar maiúsculas), `traceparent` (e `tracestate`, quando presente) com os valores do `trace_context` da tentativa, e classificar a resposta pelas regras do protocolo do target (`classify_http`). Uma falha de conexão MUST ser uma falha de infraestrutura.

#### Scenario: Caso executado por HTTP
- **WHEN** o servidor responde 200 com um `CaseOutcome` válido
- **THEN** o resultado do caso tem o `outcome` com o mesmo conteúdo

#### Scenario: Barra no fim da URL
- **WHEN** `target.url` é `http://localhost:8080/agent/`
- **THEN** o request vai para `http://localhost:8080/agent/v1/cases:run`

#### Scenario: Servidor sobrecarregado
- **WHEN** o servidor responde 503 na primeira tentativa e 200 com um `CaseOutcome` válido na segunda
- **THEN** o resultado do caso tem o `outcome` da segunda resposta

#### Scenario: Servidor fora do ar
- **WHEN** nenhuma conexão é aceita em `target.url` em nenhuma tentativa
- **THEN** o resultado de cada caso tem `infra_error` com `kind` igual a `infra_failure` e `attempts` igual a `run.retries + 1`

#### Scenario: Header traceparent
- **WHEN** o runner envia um caso pelo target HTTP
- **THEN** o request tem o header `traceparent` igual ao `trace_context.traceparent` do corpo

### Requirement: Artefato da run
Ao terminar todos os pares, o runner SHALL produzir um `RunArtifact` válido com um `run_id` ULID novo, `created_at` em UTC do início da run, `suite`, `mode` igual ao modo efetivo da run, o `dataset_hash` do loader, um `config_hash` e os resultados em `cases` ordenados por `case_id` (comparação por code point) e `repetition`, independentemente da ordem de término. `config_hash` MUST ser o SHA-256, no formato `sha256:`, do JSON canônico da config validada antes da interpolação, de modo que trocar o valor de uma variável de ambiente não muda o hash. `totals.cost_usd` MUST ser a soma dos `cost_usd` reportados (0 quando nenhum foi reportado), `totals.duration_s` o tempo de parede da run, e `totals.error_rate` a fração de resultados com `infra_error`. Um resultado com `outcome.error` MUST NOT entrar no `error_rate`: o caso foi executado, e a falha do agente é medida pelas métricas. `metrics` MUST ter a definição resolvida de cada métrica da suíte; `scores` e `score_errors` de cada resultado e `aggregates` MUST ser os calculados pela spec `metrics`, com uma entrada em `scores` e em `aggregates` para cada métrica da suíte.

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

#### Scenario: Modo efetivo no artefato
- **WHEN** a run pede `hybrid` a um target que não declara esse modo
- **THEN** o `run.json` tem `mode` igual a `live`
