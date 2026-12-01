## ADDED Requirements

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
