# runner Specification

## Purpose

Executar os casos de uma suíte carregada contra o target configurado (função Python, comando shell ou endpoint HTTP), em paralelo, com timeout, retries e rate limit, e registrar o resultado de cada caso e repetição de forma que as etapas seguintes (métricas, estatística, relatórios) possam confiar nele.
## Requirements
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

### Requirement: Target Python
Para `target.kind: python`, o runner SHALL importar `target.entrypoint` (`módulo:atributo`), com o diretório da config disponível para importação, e chamar o atributo em processo com o `CaseRequest` validado. O atributo MUST ser uma função assíncrona; caso não seja, ou o módulo ou o atributo não exista, a run MUST terminar com erro antes de executar qualquer caso. O retorno MUST ser um `CaseOutcome` ou um objeto que valide como `CaseOutcome`, e MUST seguir as mesmas regras de classificação dos outros transportes (inclusive a de `case_id`): um retorno inválido é violação de protocolo, e uma exceção levantada pela função é falha de infraestrutura.

#### Scenario: Função válida
- **WHEN** o entrypoint é uma função assíncrona que devolve `CaseOutcome(output={"text": "ok"})`
- **THEN** o resultado do caso tem `outcome.output` igual a `{"text": "ok"}` e `outcome.case_id` igual ao `id` do caso

#### Scenario: Função síncrona
- **WHEN** o entrypoint aponta para uma função `def`, não `async def`
- **THEN** a run termina com erro antes do primeiro caso, dizendo que o target precisa ser assíncrono

#### Scenario: Exceção no target
- **WHEN** a função levanta `RuntimeError` na primeira chamada e devolve um outcome válido na segunda
- **THEN** o resultado do caso tem o outcome da segunda chamada

#### Scenario: Retorno inválido
- **WHEN** a função devolve a string `"ok"`
- **THEN** o resultado tem `infra_error` com `kind` igual a `protocol_violation`, sem nova tentativa

### Requirement: Concorrência limitada
O runner SHALL executar pares em paralelo, com no máximo `run.concurrency` execuções do target em andamento ao mesmo tempo, contando a espera entre tentativas como parte da execução do par. Quando há pelo menos `run.concurrency` pares pendentes, o runner MUST manter `run.concurrency` execuções em andamento.

#### Scenario: Limite respeitado
- **WHEN** 50 casos são executados com `run.concurrency: 8` por um target que demora 50 ms por caso
- **THEN** nunca há mais de 8 execuções simultâneas, o pico observado é 8, e a run leva bem menos que 50 vezes 50 ms

#### Scenario: Concorrência 1
- **WHEN** a config tem `run.concurrency: 1`
- **THEN** as execuções do target nunca se sobrepõem

### Requirement: Rate limit de chamadas ao target
Quando `run.rate_limit_per_s` está definido, o runner SHALL iniciar no máximo esse número de tentativas por segundo em média, contando retries, com rajada de no máximo `max(1, floor(rate_limit_per_s))` inícios. Sem o campo, o único limite é a concorrência.

#### Scenario: Limite por segundo
- **WHEN** 20 casos instantâneos são executados com `run.concurrency: 20` e `run.rate_limit_per_s: 5`
- **THEN** a diferença de tempo entre o primeiro e o último início é de pelo menos 3 segundos

### Requirement: Timeout por tentativa
Cada tentativa SHALL ter o limite de `run.timeout_s` segundos, medido do início da tentativa até a resposta completa. Ao estourar, a tentativa MUST contar como falha de infraestrutura do tipo `timeout`; no target shell, o runner MUST encerrar o processo e todos os seus descendentes, primeiro com um pedido de término e, se eles não terminarem em 5 segundos, à força; no target Python, a chamada MUST ser cancelada.

#### Scenario: Target lento
- **WHEN** o target shell dorme 10 segundos e `run.timeout_s` é 1, em todas as tentativas
- **THEN** o resultado tem `infra_error` com `kind` igual a `timeout`, e nenhum processo iniciado pelo target continua rodando depois da run

#### Scenario: Neto do processo
- **WHEN** o comando do target inicia um subprocesso que ignora o fim do pai e o timeout estoura
- **THEN** o subprocesso também é encerrado

### Requirement: Retries com backoff exponencial e jitter
Uma tentativa classificada como falha de infraestrutura (exit diferente de 0, HTTP 408, 429 ou 5xx, falha de conexão, timeout ou exceção no target Python) SHALL ser repetida até `run.retries` vezes. A espera antes da tentativa de número `n + 1` (a primeira é 1) MUST ser um valor aleatório uniforme entre 0 e `min(30, 2^(n-1))` segundos. Uma violação de protocolo MUST NOT ser repetida. Esgotadas as tentativas, o resultado MUST registrar a última falha.

#### Scenario: Falha transitória
- **WHEN** o target shell termina com código 1 nas duas primeiras tentativas e executa o caso na terceira, com `run.retries: 2`
- **THEN** o resultado tem o outcome da terceira tentativa e nenhum `infra_error`

#### Scenario: Tentativas esgotadas
- **WHEN** o target shell termina com código 1 em todas as tentativas, com `run.retries: 2`
- **THEN** o target é executado 3 vezes para esse par, e o resultado tem `outcome` nulo e `infra_error` com `kind` igual a `infra_failure`, `attempts` igual a 3 e o código de saída no `detail`

#### Scenario: Sem retries
- **WHEN** a config tem `run.retries: 0` e a primeira tentativa falha por infraestrutura
- **THEN** o target é executado uma vez para esse par, e o resultado tem `attempts` igual a 1

#### Scenario: Espera entre tentativas
- **WHEN** o runner executa com um relógio e uma fonte de aleatoriedade controlados, e um par falha por infraestrutura três vezes
- **THEN** as esperas antes da 2ª, 3ª e 4ª tentativas estão em [0, 1], [0, 2] e [0, 4] segundos

### Requirement: Uma falha não interrompe a run
Uma falha de infraestrutura ou violação de protocolo num par SHALL afetar só o resultado daquele par: os demais pares MUST continuar sendo executados, e a run MUST terminar com um resultado para cada par.

#### Scenario: Um caso quebrado
- **WHEN** de 10 casos, o target falha por infraestrutura em todas as tentativas só no caso `c3`
- **THEN** a run tem 10 resultados, 9 com outcome e 1 com `infra_error`

### Requirement: Registro do resultado de cada par
O resultado de cada par SHALL ter o `case_id`, a `repetition`, a latência em milissegundos da última tentativa (medida pelo runner com relógio monotônico, sem as esperas entre tentativas) e, ou o `CaseOutcome` exatamente como o target o devolveu (output, uso, medições, `trace_ref` e `error`), ou o erro de infraestrutura com o tipo da falha, o número de tentativas e uma descrição sem o conteúdo do stderr. Um caso em que o agente falhou (`outcome.error` presente) MUST ser registrado como executado, sem retry. Campos de uso que o target não reportou MUST continuar ausentes no resultado, nunca zero (RUN-04).

#### Scenario: Uso reportado
- **WHEN** o target devolve `usage` com `input_tokens: 18234`, `cache_read_tokens: 15000` e `cost_usd: 0.142`, e `measurements` com `iterations: 3`
- **THEN** o resultado tem exatamente esses valores, e `output_tokens` continua ausente

#### Scenario: Agente falhou
- **WHEN** o target termina com código 0 e um `CaseOutcome` com `error` igual a `{"type": "max_iterations", "message": "..."}`
- **THEN** o resultado tem esse outcome, nenhum `infra_error`, e o target foi executado uma vez

### Requirement: Interpolação de variáveis de ambiente
Antes de executar o primeiro caso, o runner SHALL substituir `${NOME}` nos valores de `target.env` e de `target.headers` pelo valor da variável de ambiente `NOME`, e `$${` por `${` literal. `NOME` MUST seguir `[A-Za-z_][A-Za-z0-9_]*`. Uma variável ausente ou uma referência malformada MUST terminar a run com erro antes do primeiro caso, nomeando a variável e o campo, sem mostrar valores. Nenhum outro campo da config MUST ser interpolado. Os valores resolvidos MUST NOT aparecer no `run.json` nem na saída da CLI.

#### Scenario: Token no cabeçalho
- **WHEN** `target.headers` é `{"Authorization": "Bearer ${AGENT_TOKEN}"}` e `AGENT_TOKEN` vale `s3cr3t`
- **THEN** o target HTTP recebe `Authorization: Bearer s3cr3t`, e nem o `run.json` nem a saída da CLI contêm `s3cr3t`

#### Scenario: Variável ausente
- **WHEN** `target.env` é `{"KEY": "${NAO_DEFINIDA}"}` e a variável não existe
- **THEN** a run termina com erro antes do primeiro caso, nomeando `NAO_DEFINIDA` e `target.env.KEY`

#### Scenario: Escape
- **WHEN** `target.env` é `{"TEMPLATE": "$${HOME}"}`
- **THEN** o processo do target recebe `TEMPLATE` com o valor literal `${HOME}`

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

### Requirement: Cancelamento
Quando a execução é cancelada (Ctrl-C), o runner SHALL cancelar as tentativas em andamento, encerrar os processos de targets shell e os seus descendentes, não iniciar novos pares e não produzir artefato.

#### Scenario: Interrupção
- **WHEN** a run é interrompida com 5 processos de target em andamento
- **THEN** os 5 processos e os seus descendentes são encerrados, e nenhum `run.json` é gravado

### Requirement: Agente de exemplo
O repositório SHALL ter em `examples/simple-agent/` um agente determinístico, sem LLM e sem rede, que fala o protocolo do target como função Python assíncrona e como comando shell, com um dataset de 50 casos e uma config para cada transporte, e um modo de falhas transitórias que faz a primeira tentativa de uma fração configurável dos pares falhar por infraestrutura. O mesmo caso MUST produzir o mesmo `output` nos dois transportes.

#### Scenario: Critério de pronto
- **WHEN** a suíte do `simple-agent` com 50 casos e falhas transitórias ligadas é executada com `run.concurrency: 8` e `run.retries: 2`, uma vez pela config Python e uma vez pela config shell
- **THEN** as duas runs têm 50 resultados sem `infra_error`, os pares que falharam na primeira tentativa foram repetidos, e os `output`s das duas runs são iguais caso a caso

### Requirement: Métricas válidas antes do primeiro caso
O runner SHALL resolver as métricas da suíte (spec `metrics`) antes de preparar o target, e MUST terminar a run com erro, sem executar nenhum caso e sem produzir artefato, quando alguma métrica é inválida.

#### Scenario: Métrica inválida
- **WHEN** a suíte declara uma métrica com `kind` não registrado
- **THEN** a run termina com erro, o target não é preparado nem chamado, e nenhum artefato é produzido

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
O runner SHALL resolver um único modo efetivo por run (RUN-06) a partir do modo pedido, que é o modo passado pela CLI ou, na falta dele, `hybrid` quando a run tem baseline e `target.mode` quando não tem. Os modos suportados pelo target MUST ser `live`, `target.mode` e os de `target.modes`. Quando o modo pedido é `hybrid` e a run não tem baseline, o modo efetivo MUST ser `live` (não há o que reaproveitar). Quando o modo pedido é suportado, ele MUST ser o modo efetivo. Quando não é suportado, o modo efetivo MUST ser `target.mode` se o pedido veio só da baseline (para que base e head rodem no mesmo modo), e `live` nos demais casos. Todo `CaseRequest` da run MUST levar o modo efetivo.

#### Scenario: Modo declarado
- **WHEN** a config tem `target.modes: [replay, hybrid]` e a run pede `hybrid` com baseline
- **THEN** todo `CaseRequest` tem `mode` igual a `hybrid`

#### Scenario: Modo não declarado cai para live
- **WHEN** a config tem `target.mode: replay`, não declara `target.modes`, e a run pede `fake`
- **THEN** todo `CaseRequest` tem `mode` igual a `live`

#### Scenario: Sem pedido, vale a config
- **WHEN** a config tem `target.mode: fake` e a run não pede modo nem tem baseline
- **THEN** todo `CaseRequest` tem `mode` igual a `fake`

#### Scenario: Baseline sem pedido de modo
- **WHEN** a config declara `hybrid` em `target.modes` e a run tem baseline e não pede modo
- **THEN** todo `CaseRequest` tem `mode` igual a `hybrid`

#### Scenario: Baseline com target sem hybrid
- **WHEN** a config tem `target.mode: replay`, não declara `hybrid`, e a run tem baseline e não pede modo
- **THEN** todo `CaseRequest` tem `mode` igual a `replay` e nenhum tem `baseline_trace_ref`

#### Scenario: Hybrid sem baseline
- **WHEN** a config tem `target.mode: hybrid` e a run não tem baseline
- **THEN** todo `CaseRequest` tem `mode` igual a `live`

### Requirement: Trace da baseline por caso
Quando o modo efetivo da run é `hybrid` (RUN-11, CT-05), o runner SHALL enviar em cada `CaseRequest` o `baseline_trace_ref` do mesmo caso na run de baseline: o `trace_ref` do resultado com o mesmo `case_id` e a mesma `repetition` e, quando esse resultado não existe ou não tem `trace_ref`, o do resultado de menor `repetition` do mesmo caso que tenha `trace_ref`. Um caso sem nenhum `trace_ref` na baseline (caso novo, erro de infraestrutura, target que não reporta trace) MUST ser enviado sem `baseline_trace_ref`. Em qualquer outro modo efetivo, nenhum `CaseRequest` MUST levar `baseline_trace_ref`, e a baseline MUST ser ignorada sem nenhuma verificação. Quando o modo efetivo é `hybrid`, a baseline MUST ser da mesma suíte que a run.

#### Scenario: Trace da mesma repetição
- **WHEN** a run em `hybrid` tem 2 repetições e a baseline tem o caso `a` nas repetições 0 e 1, com `trace_ref` `t0` e `t1`
- **THEN** o `CaseRequest` de (`a`, 1) leva `baseline_trace_ref` igual a `t1`

#### Scenario: Baseline com menos repetições
- **WHEN** a run em `hybrid` tem 3 repetições e a baseline só tem o caso `a` na repetição 0, com `trace_ref` `t0`
- **THEN** os três `CaseRequest`s do caso `a` levam `baseline_trace_ref` igual a `t0`

#### Scenario: Caso sem trace na baseline
- **WHEN** o caso `b` não existe na baseline, ou só existe com erro de infraestrutura
- **THEN** o `CaseRequest` de `b` não tem `baseline_trace_ref`, e a run segue normalmente

#### Scenario: Baseline de outra suíte
- **WHEN** a run em `hybrid` tem como baseline um `run.json` de outra suíte
- **THEN** a run não começa e o erro nomeia as duas suítes

#### Scenario: Baseline ignorada de outra suíte
- **WHEN** a run tem como baseline um `run.json` de outra suíte, mas o modo efetivo não é `hybrid`
- **THEN** a run segue normalmente, sem `baseline_run_id`

### Requirement: Baseline registrada no artefato
Quando o modo efetivo é `hybrid`, o `RunArtifact` SHALL ter `baseline_run_id` igual ao `run_id` da baseline, e cada resultado MUST ter `baseline_trace_ref` igual ao enviado ao target naquele par (ausente quando nenhum foi enviado). Em qualquer outro modo, `baseline_run_id` e todos os `baseline_trace_ref` MUST ficar ausentes. A baseline MUST NOT entrar no `config_hash`.

#### Scenario: Run em hybrid
- **WHEN** uma run em `hybrid` usa como baseline a run `R`, que tem trace para 4 de 5 casos
- **THEN** o `run.json` tem `baseline_run_id` igual a `R`, 4 resultados com `baseline_trace_ref` e 1 sem

#### Scenario: Baseline ignorada
- **WHEN** a run tem baseline, mas o modo efetivo não é `hybrid`
- **THEN** o `run.json` não tem `baseline_run_id` e nenhum resultado tem `baseline_trace_ref`

#### Scenario: Hash inalterado
- **WHEN** a mesma suíte roda com e sem baseline
- **THEN** as duas runs têm o mesmo `config_hash`

### Requirement: Cache de respostas do target
Com o cache ligado e uma versão do target informada, o runner SHALL procurar cada par no cache antes de chamar o target, com a chave = SHA-256 do JSON canônico de: versão do formato do cache, `target` da config como escrita (antes da interpolação), versão do target, caso como está no dataset, digest do conteúdo de cada caminho que o caso referencia por `dataset.refs`, modo efetivo, `repetition` e `baseline_trace_ref` enviado. Um par encontrado MUST NOT chamar o target nem consumir rate limit, e o resultado MUST ter o `CaseOutcome` e a latência gravados no cache e `cached: true`. Um par executado que termina com `CaseOutcome` (com ou sem `outcome.error`) MUST ser gravado no cache de forma atômica; um par com falha de infraestrutura MUST NOT ser gravado. Uma entrada ilegível MUST ser tratada como ausente. Valores de variáveis de ambiente interpoladas MUST NOT entrar na chave nem no cache.

#### Scenario: Segunda run igual
- **WHEN** a mesma suíte, com 3 casos e `run.repetitions: 2`, é executada duas vezes com o cache ligado e a mesma versão do target
- **THEN** o target recebe 6 `CaseRequest`s na primeira run e nenhum na segunda, e os 6 resultados da segunda têm `cached: true` e os mesmos outcomes e latências da primeira

#### Scenario: Versão do target diferente
- **WHEN** a segunda run usa outra versão do target
- **THEN** o target recebe os 6 `CaseRequest`s de novo

#### Scenario: Fixture alterada
- **WHEN** entre as duas runs muda o conteúdo de um arquivo dentro do diretório referenciado por `input.fixture` de um caso
- **THEN** só os pares desse caso chamam o target na segunda run

#### Scenario: Falha não é guardada
- **WHEN** um par falha por infraestrutura em todas as tentativas na primeira run
- **THEN** a segunda run chama o target para esse par

### Requirement: Journal e retomada da run
Toda run SHALL gravar um journal em `.magistrate/runs/<run_id>/journal.jsonl` com um cabeçalho (`run_id`, `created_at`, `suite`, `config_hash`, `dataset_hash`, modo efetivo, `baseline_run_id`, versão do target) e uma linha com o resultado de cada par, escrita assim que o par termina, e a duração de cada trecho executado, inclusive quando a run é cancelada ou abortada pelo orçamento. Uma run retomada a partir de um journal MUST usar o `run_id` e o `created_at` do journal, MUST NOT executar os pares que já estão nele (inclusive os que terminaram com erro de infraestrutura), MUST calcular os scores sobre todos os pares e MUST ter `totals.duration_s` igual à soma dos trechos. A retomada MUST ser recusada, antes do primeiro par e nomeando o campo, quando o `config_hash`, o `dataset_hash`, o modo efetivo, o `baseline_run_id` ou a versão do target da run pedida diferem dos do journal. Uma última linha truncada MUST ser ignorada; qualquer outra linha inválida MUST ser erro. O journal MUST ser apagado depois que o `run.json` é gravado.

#### Scenario: Run interrompida e retomada
- **WHEN** uma run de 10 pares é cancelada depois de 4 pares concluídos e é retomada
- **THEN** a retomada chama o target só para os 6 pares que faltam, e o `run.json` tem 10 resultados, o `run_id` da run original e scores em todos

#### Scenario: Suíte alterada entre as duas
- **WHEN** o dataset muda entre a interrupção e a retomada
- **THEN** a retomada é recusada antes de chamar o target, nomeando `dataset_hash`

#### Scenario: Run concluída
- **WHEN** uma run termina e grava o `run.json`
- **THEN** o journal dela não existe mais

### Requirement: Orçamento de custo da run
Com um teto de custo (o menor entre `run.max_cost_usd` e o teto pedido para a execução), o runner SHALL somar o `usage.cost_usd` reportado por cada par executado nesta execução (pares do cache e do journal não contam) e, quando a soma passar do teto, MUST parar de iniciar pares, cancelar os que estão em andamento, manter o journal e terminar com um erro de orçamento que informa o gasto e o teto, sem produzir artefato. Um par sem `cost_usd` reportado MUST contar como zero.

#### Scenario: Orçamento estourado
- **WHEN** uma suíte de 20 pares, com `concurrency: 1`, tem `run.max_cost_usd: 0.5` e cada par reporta `cost_usd: 0.2`
- **THEN** o target recebe 3 `CaseRequest`s, a run termina com erro de orçamento informando gasto 0,6 e teto 0,5, nenhum artefato é produzido, e o journal tem os 3 pares

#### Scenario: Cache não conta
- **WHEN** a mesma suíte roda de novo com todos os pares no cache e o mesmo teto
- **THEN** a run termina normalmente, com gasto 0

#### Scenario: Teto pedido menor que o da config
- **WHEN** a config tem `run.max_cost_usd: 5` e a execução pede teto 0,3
- **THEN** o teto aplicado é 0,3

### Requirement: Versão do target no artefato
Quando a run recebe uma versão do target, o `RunArtifact` SHALL tê-la em `target_version`; sem versão, `target_version` MUST ficar ausente. A versão MUST NOT entrar no `config_hash`.

#### Scenario: Versão informada
- **WHEN** a run é executada com a versão do target `abc123`
- **THEN** o `run.json` tem `target_version` igual a `abc123` e o mesmo `config_hash` de uma run sem versão
