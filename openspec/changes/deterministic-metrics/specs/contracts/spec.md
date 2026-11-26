## MODIFIED Requirements

### Requirement: Config da suíte
Um `SuiteConfig` SHALL representar o `magistrate.yaml` já parseado, com `suite`, `target`, `dataset`, `run`, `metrics`, `stats` e `gate`, nos formatos da §8 do PRD. `target.kind` MUST ser `python` (com `entrypoint` no formato `módulo:atributo`), `shell` (com `command` como lista não vazia de strings) ou `http` (com `url` http ou https), e cada tipo MUST aceitar só os seus campos. `target.mode` MUST seguir os mesmos valores de `CaseRequest.mode`. O timeout por caso MUST ser declarado só em `run.timeout_s`, com 60 segundos por padrão; `timeout_s` dentro de `target` MUST ser rejeitado como campo desconhecido. Os limites numéricos de `run` MUST ser positivos (`concurrency`, `repetitions` e `timeout_s` maiores que 0; `max_cost_usd` e `rate_limit_per_s` maiores que 0 quando presentes), e `run.retries` MUST ser um inteiro maior ou igual a 0, com 2 por padrão; `rate_limit_per_s` é opcional e ausente por padrão. `dataset.refs` MUST ser uma lista, vazia por padrão, de caminhos de campo sem repetição, cada um formado por segmentos separados por `.`, em que cada segmento é um nome de campo não vazio, opcionalmente terminado em `[]`, e o primeiro segmento é `input`, `expected` ou `metadata`. Cada métrica MUST ter `name` único na suíte e `kind` não vazio, `critical` booleano e falso por padrão, `type` opcional igual a `binary`, `continuous` ou `ordinal`, e `direction` opcional igual a `higher_is_better` ou `lower_is_better`; `type` e `direction` ausentes MUST continuar ausentes no modelo, para que valham os padrões do `kind` (spec `metrics`). Os demais campos de uma métrica MUST ser preservados para o plugin daquele tipo validar. Fora das métricas, campos desconhecidos MUST ser rejeitados.

#### Scenario: Configs do PRD
- **WHEN** as duas configs de exemplo da §8 do PRD (`support-agent` e `chronicle-coding-tasks`, esta com o timeout em `run.timeout_s` e `dataset.refs` igual a `["input.fixture"]`), já convertidas de YAML para objetos, são validadas
- **THEN** as duas validações passam, a métrica `helpfulness` preserva os campos `rubric` e `judge`, e a config do Chronicle mantém `dataset.refs`

#### Scenario: Target shell sem comando
- **WHEN** uma config tem `target` igual a `{"kind": "shell", "command": []}`
- **THEN** a validação falha e aponta `target.command`

#### Scenario: Campo de outro tipo de target
- **WHEN** uma config tem `target` com `kind` igual a `shell` e o campo `entrypoint`
- **THEN** a validação falha e nomeia o campo `entrypoint`

#### Scenario: Métricas com nome repetido
- **WHEN** duas métricas da config têm `name` igual a `cost`
- **THEN** a validação falha e nomeia a métrica repetida

#### Scenario: Timeout no target
- **WHEN** uma config tem `target` igual a `{"kind": "shell", "command": ["agent"], "timeout_s": 900}`
- **THEN** a validação falha e nomeia o campo `timeout_s`

#### Scenario: Erro de digitação fora das métricas
- **WHEN** a seção `run` traz o campo `concurency`
- **THEN** a validação falha e nomeia o campo `concurency`

#### Scenario: Config sem refs
- **WHEN** uma config tem `dataset` igual a `{"path": "cases.jsonl"}`
- **THEN** a validação passa, e `dataset.refs` é uma lista vazia

#### Scenario: Ref malformada
- **WHEN** `dataset.refs` contém `input..fixture`, `fixture` ou `id`
- **THEN** a validação falha e aponta `dataset.refs`

#### Scenario: Ref repetida
- **WHEN** `dataset.refs` é `["input.fixture", "input.fixture"]`
- **THEN** a validação falha e nomeia `input.fixture`

#### Scenario: Política de retry e rate limit
- **WHEN** uma config tem `run` igual a `{"retries": 0, "rate_limit_per_s": 2.5}`
- **THEN** a validação passa, com `retries` igual a 0 e `rate_limit_per_s` igual a 2,5

#### Scenario: Padrões de run
- **WHEN** uma config omite `run`
- **THEN** `run.retries` é 2 e `run.rate_limit_per_s` é ausente

#### Scenario: Retries negativo
- **WHEN** uma config tem `run.retries` igual a `-1` ou `rate_limit_per_s` igual a `0`
- **THEN** a validação falha e aponta o campo

#### Scenario: Tipo e direção da métrica
- **WHEN** uma métrica é `{"name": "success", "kind": "builtin.field", "field": "tests_passed", "type": "binary", "direction": "higher_is_better"}`
- **THEN** a validação passa, com `type` `binary`, `direction` `higher_is_better` e o campo `field` preservado

#### Scenario: Tipo e direção omitidos
- **WHEN** uma métrica é `{"name": "cost", "kind": "builtin.cost"}`
- **THEN** a validação passa, e `type` e `direction` são ausentes no modelo

#### Scenario: Tipo de métrica desconhecido
- **WHEN** uma métrica tem `type` igual a `percent`
- **THEN** a validação falha e aponta o campo `type` da métrica

### Requirement: Artefato de execução
Um `RunArtifact` SHALL ter `run_id` (ULID), `created_at` (timestamp com fuso UTC), `derived_from` opcional (ULID), `git` opcional (commit, branch e número do PR, cada um opcional), `suite`, `mode`, `config_hash`, `dataset_hash`, `target_version` opcional, `contracts_version`, `metrics`, `cases`, `aggregates` e `totals` (§8 do PRD). `config_hash` e `dataset_hash` MUST ter o formato `sha256:` seguido de 64 dígitos hexadecimais minúsculos. `metrics` MUST mapear nome de métrica para a sua definição resolvida, com `kind` não vazio, `type` (`binary`, `continuous` ou `ordinal`), `direction` (`higher_is_better` ou `lower_is_better`) e `critical` booleano, e MUST ser vazio por padrão, para que um `run.json` gravado antes de `magistrate-contracts` 0.4.0 continue válido. Cada item de `cases` MUST ter `case_id`, `repetition`, `outcome` (um `CaseOutcome`, ou nulo quando o target não produziu um), `scores` (por nome de métrica, um número finito ou nulo), `score_errors` (por nome de métrica, uma string não vazia; vazio por padrão), `latency_ms` não negativo e `infra_error` opcional, com `detail`, `attempts` (inteiro maior que 0, 1 por padrão) e `kind` opcional igual a `infra_failure`, `timeout` ou `protocol_violation`; o par (`case_id`, `repetition`) MUST ser único na run. `aggregates` MUST mapear nome de métrica para `n`, `mean` e um intervalo de confiança opcional com `low` menor ou igual a `high`. `totals` MUST ter `cost_usd`, `duration_s` e `error_rate` entre 0 e 1. Um `RunArtifact` MUST ser imutável depois de construído.

#### Scenario: Run mínima válida
- **WHEN** um `run.json` com dois casos, uma métrica definida e agregada e totais válidos é validado
- **THEN** a validação passa e serializar o modelo e validar de novo produz um modelo igual ao original

#### Scenario: Timestamp sem fuso
- **WHEN** `created_at` é `2026-11-25T12:00:00`, sem fuso
- **THEN** a validação falha e aponta `created_at`

#### Scenario: Timestamp fora de UTC
- **WHEN** `created_at` é `2026-11-25T09:00:00-03:00`
- **THEN** a validação falha e aponta `created_at`

#### Scenario: Caso repetido
- **WHEN** `cases` tem dois itens com `case_id` igual a `refund-007` e `repetition` igual a 0
- **THEN** a validação falha e nomeia o caso e a repetição repetidos

#### Scenario: Hash malformado
- **WHEN** `dataset_hash` é `"abc123"`
- **THEN** a validação falha e aponta `dataset_hash`

#### Scenario: Artefato imutável
- **WHEN** o código tenta atribuir um novo valor a `suite` num `RunArtifact` já construído
- **THEN** a atribuição falha com erro

#### Scenario: Tipo do erro de infraestrutura
- **WHEN** um caso do `run.json` tem `infra_error` igual a `{"detail": "target exited with code 1", "attempts": 3, "kind": "infra_failure"}`
- **THEN** a validação passa e `kind` é `infra_failure`

#### Scenario: Erro de infraestrutura sem tipo
- **WHEN** um `run.json` gravado por `magistrate-contracts` 0.2.0 tem `infra_error` sem `kind`
- **THEN** a validação passa e `kind` é ausente

#### Scenario: Tipo desconhecido
- **WHEN** `infra_error.kind` é `crash`
- **THEN** a validação falha e aponta `kind`

#### Scenario: Definição das métricas
- **WHEN** um `run.json` tem `metrics` igual a `{"reviewer_score": {"kind": "builtin.field", "type": "continuous", "direction": "higher_is_better", "critical": true}}`
- **THEN** a validação passa e a definição de `reviewer_score` tem exatamente esses valores

#### Scenario: Run gravada antes das métricas
- **WHEN** um `run.json` gravado por `magistrate-contracts` 0.3.0, sem `metrics` e sem `score_errors` nos casos, é validado
- **THEN** a validação passa, `metrics` é vazio e cada caso tem `score_errors` vazio

#### Scenario: Erro de scoring registrado
- **WHEN** um caso tem `scores` igual a `{"no_pii": null}` e `score_errors` igual a `{"no_pii": "KeyError: 'text'"}`
- **THEN** a validação passa e o erro de `no_pii` é preservado

### Requirement: Versão do pacote segue SemVer
A distribuição `magistrate-contracts` SHALL seguir SemVer (NFR-10): remover ou tornar obrigatório um campo, restringir valores aceitos ou mudar o significado de um campo MUST incrementar o `schema_version` do contrato afetado e a versão maior do pacote; adicionar um campo opcional MUST incrementar ao menos a versão menor. Cada versão publicada MUST ter uma tag git `contracts-v<versão>`. O `RunArtifact` MUST registrar em `contracts_version` a versão do pacote que o escreveu.

#### Scenario: Versão com as métricas
- **WHEN** esta change é concluída
- **THEN** a distribuição `magistrate-contracts` tem versão `0.4.0`, existe a tag `contracts-v0.4.0` apontando para o commit que a contém, e `CaseRequest` e `CaseOutcome` continuam com `schema_version` 1 e os mesmos campos da 0.3.0

#### Scenario: Versão registrada na run
- **WHEN** um `RunArtifact` é construído pelo código do Magistrate
- **THEN** `contracts_version` é igual à versão instalada de `magistrate-contracts`
