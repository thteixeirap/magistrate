# runner Specification

## Purpose

Executar os casos de uma suíte carregada contra o target configurado (função Python, comando shell ou endpoint HTTP), em paralelo, com timeout, retries e rate limit, e registrar o resultado de cada caso e repetição de forma que as etapas seguintes (métricas, estatística, relatórios) possam confiar nele.

## Requirements

### Requirement: Cada caso e repetição é executado
Para uma suíte carregada, o runner SHALL executar o target uma vez por par (caso, repetição), com `repetition` de 0 a `run.repetitions - 1`, e produzir exatamente um resultado por par. Cada execução MUST enviar um `CaseRequest` com o `run_id` da run, o caso como está no dataset (inclusive caminhos referenciados como foram escritos), o `mode` de `target.mode` e o índice da repetição. Todos os pares da mesma run MUST usar o mesmo `run_id`.

#### Scenario: Dataset com repetições
- **WHEN** uma suíte com 3 casos e `run.repetitions: 2` é executada
- **THEN** o target recebe 6 `CaseRequest`s, um para cada par de caso e repetição 0 e 1, todos com o mesmo `run_id`, e a run tem 6 resultados

#### Scenario: Caso chega como está no dataset
- **WHEN** um caso tem `input.fixture` igual a `fixtures/fizzbuzz-py` e a config declara `dataset.refs: ["input.fixture"]`
- **THEN** o `CaseRequest` recebido pelo target tem `case.input.fixture` igual a `fixtures/fizzbuzz-py`

#### Scenario: Modo repassado
- **WHEN** a config tem `target.mode: replay`
- **THEN** todo `CaseRequest` da run tem `mode` igual a `replay`

### Requirement: Target shell
Para `target.kind: shell`, o runner SHALL executar `target.command` como um processo, sem passar por um shell, com o `CaseRequest` em JSON UTF-8 no stdin, que é fechado em seguida. O diretório de trabalho MUST ser `target.cwd` resolvido em relação ao diretório da config, ou o próprio diretório da config quando `cwd` é omitido, e um primeiro elemento relativo do comando que contém `/` MUST ser resolvido em relação a esse diretório. O ambiente do processo MUST ser o ambiente do runner com as variáveis de `target.env` sobrepostas. A resposta MUST ser classificada pelas regras do protocolo do target (`classify_shell`). O stderr do target MUST NOT ser gravado no `run.json`; os últimos trechos dele MUST ser mostrados na saída de erro da CLI quando a tentativa falha. Um stdout maior que 16 MiB MUST ser uma violação de protocolo.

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

### Requirement: Target HTTP
Para `target.kind: http`, o runner SHALL enviar `POST` para `target.url` seguido de `/v1/cases:run`, com o `CaseRequest` em JSON no corpo, `Content-Type: application/json` e os cabeçalhos de `target.headers`, e classificar a resposta pelas regras do protocolo do target (`classify_http`). Uma falha de conexão MUST ser uma falha de infraestrutura.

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
