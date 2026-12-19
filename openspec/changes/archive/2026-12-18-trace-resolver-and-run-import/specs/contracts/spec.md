## ADDED Requirements

### Requirement: Trajetória de uma execução
O pacote de contratos SHALL ter o contrato `Trajectory`, com `schema_version` (único valor suportado `1`, padrão `1`), `trace_ref` (uma referência de trace) e `steps` (lista, possivelmente vazia, de `TrajectoryStep`), e o `TrajectoryStep`, com `kind` (texto não vazio, ex.: `llm_call`, `tool_call`, `message`), e opcionais `name` (texto não vazio), `input` e `output` (qualquer valor JSON, padrão `null`) e `metadata` (objeto, padrão vazio). Como é escrita por máquinas, campos desconhecidos MUST ser descartados. O contrato MUST NOT ter nenhum conceito específico de um sistema de origem.

#### Scenario: Trajetória mínima
- **WHEN** o documento `{"trace_ref": {"system": "chronicle", "id": "task_01"}, "steps": [{"kind": "tool_call", "name": "run_tests"}]}` é validado
- **THEN** a validação passa, `schema_version` é 1 e o passo tem `input` e `output` nulos

#### Scenario: Passo sem kind
- **WHEN** um passo não tem `kind`
- **THEN** a validação falha e aponta `steps.0.kind`

### Requirement: Execução gravada a importar
O pacote de contratos SHALL ter o contrato `RecordedExecution`, com `schema_version` (único valor suportado `1`, padrão `1`), `trace_ref` (obrigatório), `input` (objeto, obrigatório), e opcionais `case_id` (no formato de id de caso), `output` e `expected` (qualquer valor JSON, padrão `null`), `tags` (no formato das tags de caso) e `metadata` (objeto). Campos desconhecidos MUST ser descartados.

#### Scenario: Execução mínima
- **WHEN** `{"trace_ref": {"system": "chronicle", "id": "task_01"}, "input": {"task": "t"}}` é validado
- **THEN** a validação passa, com `case_id`, `output` e `expected` nulos

#### Scenario: Input que não é objeto
- **WHEN** a execução tem `input` igual a `"texto"`
- **THEN** a validação falha e aponta `input`

### Requirement: Protocolos dos plugins de trajetória e importação
O pacote de contratos SHALL definir, sem depender do core, os protocolos que um sistema externo implementa: um plugin de resolver, com `build(params, context)` que devolve um resolver, cujo `resolve(trace_ref)` devolve uma `Trajectory` (ou um awaitable dela) e que MAY ter um `aclose()` assíncrono; um plugin de importador, com `build(params, context)` que devolve um importador, cujo `executions()` devolve um iterável de `RecordedExecution`; o contexto, com o diretório raiz e o ambiente; e um erro de parâmetro que carrega o nome do parâmetro (ou nenhum) e a mensagem. Os `params` MUST ser um mapeamento de texto para valores JSON.

#### Scenario: Plugin só com contratos
- **WHEN** um pacote que só depende de `magistrate-contracts` implementa os dois plugins e os registra por entry point
- **THEN** o Magistrate os usa, e os imports do pacote não incluem `magistrate`

### Requirement: Resolvers na config da suíte
A config da suíte SHALL aceitar `trace_resolvers`, um objeto (vazio por padrão) cujas chaves são nomes de sistema (o `system` de um `trace_ref`, texto não vazio) e cujos valores têm `kind` (texto não vazio) e `params` (objeto, padrão vazio). Campos desconhecidos numa entrada MUST ser erro. Uma config sem `trace_resolvers`, ou com ele vazio, MUST ter o mesmo `config_hash` que tinha antes deste campo existir.

#### Scenario: Resolver configurado
- **WHEN** a config tem `trace_resolvers: {chronicle: {kind: builtin.directory, params: {path: traces}}}`
- **THEN** a validação passa e o resolver do sistema `chronicle` é `builtin.directory`

#### Scenario: Hash mantido
- **WHEN** o `config_hash` de uma config sem `trace_resolvers` é calculado
- **THEN** ele é igual ao calculado pela versão 0.9.0 dos contratos para a mesma config

### Requirement: Trajetória na rubrica
A `Rubric` SHALL aceitar `include_trajectory`, booleano estrito com padrão falso, que diz se o juiz vê a trajetória da execução. Uma rubrica com `include_trajectory` falso MUST ter o mesmo `rubric_hash` que tinha antes deste campo existir.

#### Scenario: Rubrica de trajetória
- **WHEN** a rubrica tem `include_trajectory: true`
- **THEN** a validação passa e o juiz que a usa pede a trajetória

#### Scenario: Hash da rubrica mantido
- **WHEN** o `rubric_hash` de uma rubrica sem `include_trajectory` é calculado
- **THEN** ele é igual ao calculado antes deste campo existir

### Requirement: Schemas da trajetória e da execução gravada
O comando `make schemas` SHALL gerar também `schemas/trajectory.v1.schema.json` (`$id` `urn:magistrate:schema:trajectory:v1`) e `schemas/recorded-execution.v1.schema.json` (`$id` `urn:magistrate:schema:recorded-execution:v1`), com as mesmas regras de determinismo e de verificação de divergência dos demais schemas.

#### Scenario: Schemas novos
- **WHEN** `make schemas` é executado
- **THEN** os dois arquivos existem com os `$id` acima e validam contra o meta-schema do draft 2020-12

### Requirement: Versão dos contratos com trajetórias
Os campos e contratos desta change MUST ser adições compatíveis: a distribuição `magistrate-contracts` passa a ter a versão `0.10.0`, com tag `contracts-v0.10.0`, e `CaseRequest`, `CaseOutcome` e `RunArtifact` continuam com `schema_version` 1 e os mesmos campos da 0.9.0.

#### Scenario: Versão com trajetórias
- **WHEN** esta change é concluída
- **THEN** a distribuição `magistrate-contracts` tem versão `0.10.0` e existe a tag `contracts-v0.10.0` apontando para o commit que a contém
