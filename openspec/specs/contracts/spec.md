# contracts Specification

## Purpose

Definir os formatos públicos que o Magistrate troca com datasets, targets e consumidores de resultados (caso, config da suíte, `CaseRequest`, `CaseOutcome` e `run.json`), com JSON Schema versionado e verificado contra os modelos, para que outros sistemas, como o Chronicle, dependam só deles.
## Requirements
### Requirement: Contratos públicos no pacote de contratos
O pacote `magistrate_contracts` SHALL expor, a partir do seu módulo de topo, os modelos `Case`, `CaseRequest`, `CaseOutcome`, `SuiteConfig`, `RunArtifact` e `Rubric` e os tipos que eles compõem (uso, referência de trace, erro do caso, contexto de trace, definição do juiz, detalhe de score). Cada um desses seis contratos MUST ter um campo `schema_version` inteiro, cujo único valor suportado nesta versão é `1`, e MUST usar `1` quando o campo for omitido na entrada.

#### Scenario: Import a partir do topo do pacote
- **WHEN** um consumidor importa `Case`, `CaseRequest`, `CaseOutcome`, `SuiteConfig`, `RunArtifact` e `Rubric` de `magistrate_contracts`
- **THEN** os seis imports funcionam sem que o pacote `magistrate` esteja instalado

#### Scenario: Versão omitida
- **WHEN** um `CaseOutcome` é validado a partir de um documento JSON sem `schema_version`
- **THEN** a validação passa e o modelo resultante tem `schema_version` igual a `1`

### Requirement: Versão de schema desconhecida é rejeitada
A validação de qualquer contrato MUST falhar quando `schema_version` tiver um valor diferente das versões suportadas, com uma mensagem que nomeia o contrato, a versão recebida e as versões suportadas.

#### Scenario: Versão futura
- **WHEN** um `RunArtifact` é validado a partir de um documento com `schema_version` igual a `2`
- **THEN** a validação falha e a mensagem contém `RunArtifact`, a versão `2` e a lista de versões suportadas `[1]`

### Requirement: Caso de dataset
Um `Case` SHALL ter `id`, `input`, `expected` opcional, `tags` e `metadata` (DS-02). O `id` MUST ser não vazio, ter no máximo 128 caracteres e conter apenas letras, dígitos e os caracteres `.`, `_`, `:` e `-`, começando por letra ou dígito. `input` MUST ser um objeto JSON; `expected` MUST ser qualquer valor JSON ou nulo; `tags` MUST ser uma lista de strings não vazias sem repetição, vazia por padrão; `metadata` MUST ser um objeto JSON, vazio por padrão. Ao validar um caso de dataset, campos desconhecidos MUST ser rejeitados.

#### Scenario: Caso do PRD
- **WHEN** a linha de exemplo da §8 do PRD (`refund-007`) é validada como `Case`
- **THEN** a validação passa e `expected`, `tags` e `metadata` preservam os valores da linha

#### Scenario: Id inválido
- **WHEN** um caso tem `id` igual a `"refund 007"` (com espaço)
- **THEN** a validação falha e aponta o campo `id`

#### Scenario: Campo desconhecido no caso
- **WHEN** um caso traz o campo `expcted` (erro de digitação)
- **THEN** a validação falha e nomeia o campo `expcted`

#### Scenario: Tag repetida
- **WHEN** um caso tem `tags` igual a `["py", "py"]`
- **THEN** a validação falha e aponta o campo `tags`

### Requirement: CaseRequest
Um `CaseRequest` SHALL conter `run_id`, o `case` completo, o `mode` de execução, o índice `repetition` e, quando houver, `trace_context` e `baseline_trace_ref` (CT-05). `run_id` MUST ser um ULID (26 caracteres em base32 de Crockford). `mode` MUST ser um de `live`, `replay`, `hybrid` ou `fake`, com `live` por padrão. `repetition` MUST ser um inteiro maior ou igual a 0, com 0 por padrão. `trace_context`, quando presente, MUST ter `traceparent` no formato W3C Trace Context e MAY ter `tracestate`. `baseline_trace_ref`, quando presente, MUST ser uma referência de trace válida. O caso dentro do request MUST seguir as mesmas regras de `Case`, exceto que campos desconhecidos são descartados, como no resto do request.

#### Scenario: Request do PRD
- **WHEN** o exemplo de `CaseRequest` da §7.3 do PRD, com `run_id` ULID válido, é validado
- **THEN** a validação passa, com `mode` igual a `hybrid` e `baseline_trace_ref.system` igual a `chronicle`

#### Scenario: Modo inválido
- **WHEN** um request tem `mode` igual a `"record"`
- **THEN** a validação falha e a mensagem lista os modos aceitos

#### Scenario: Caso com campo de versão mais nova
- **WHEN** um request traz, dentro de `case`, um campo `weight` que esta versão não conhece
- **THEN** a validação passa e o caso do request não contém `weight`

#### Scenario: traceparent malformado
- **WHEN** um request tem `trace_context.traceparent` igual a `"abc"`
- **THEN** a validação falha e aponta o campo `trace_context.traceparent`

### Requirement: CaseOutcome
Um `CaseOutcome` SHALL conter `output` (qualquer valor JSON), `usage`, `measurements`, `trace_ref` opcional, `error` opcional e `case_id` opcional. Em `usage`, `input_tokens`, `output_tokens`, `cache_read_tokens` e `cache_write_tokens` MUST ser inteiros não negativos ou ausentes, e `cost_usd` MUST ser um número finito não negativo ou ausente; um campo ausente significa "não reportado", distinto de zero (RUN-04). `measurements` MUST ser um objeto cujos valores são números finitos, vazio por padrão; booleanos MUST ser rejeitados. `error`, quando presente, MUST ter `type` e `message` não vazios e registra que o agente falhou ao executar o caso.

#### Scenario: Outcome do PRD
- **WHEN** o exemplo de `CaseOutcome` da §7.3 do PRD é validado
- **THEN** a validação passa e `measurements` contém `tests_passed`, `reviewer_score` e `iterations` com os valores do exemplo

#### Scenario: Uso não reportado
- **WHEN** um outcome tem `usage` igual a `{"input_tokens": 10}`
- **THEN** a validação passa, `input_tokens` é 10 e `output_tokens` e `cost_usd` ficam como não reportados, e não como zero

#### Scenario: Custo negativo
- **WHEN** um outcome tem `usage.cost_usd` igual a `-0.01`
- **THEN** a validação falha e aponta o campo `usage.cost_usd`

#### Scenario: Medição não numérica
- **WHEN** um outcome tem `measurements` igual a `{"tests_passed": true}`
- **THEN** a validação falha e aponta `measurements.tests_passed`

#### Scenario: Medição não finita
- **WHEN** um outcome tem uma medição igual a `NaN` ou infinito
- **THEN** a validação falha e aponta a medição

#### Scenario: Agente falhou
- **WHEN** um outcome tem `output` nulo e `error` igual a `{"type": "max_iterations", "message": "gave up after 8 iterations"}`
- **THEN** a validação passa e o outcome representa um caso executado em que o agente falhou

### Requirement: Referência de trace
Uma referência de trace SHALL ter `system` e `id` não vazios e `url` opcional. `url`, quando presente, MUST começar com `http://` ou `https://` e MUST ser preservada sem normalização na serialização.

#### Scenario: URL preservada
- **WHEN** um `trace_ref` com `url` igual a `http://localhost:3000/tasks/task_01JD` é validado e serializado de volta para JSON
- **THEN** a `url` serializada é exatamente igual à de entrada

#### Scenario: URL sem esquema http
- **WHEN** um `trace_ref` tem `url` igual a `file:///etc/passwd`
- **THEN** a validação falha e aponta o campo `trace_ref.url`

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

### Requirement: Campos desconhecidos nos formatos escritos por máquina
`CaseRequest`, `CaseOutcome` e `RunArtifact`, e todos os tipos que eles compõem, MUST aceitar e descartar campos desconhecidos, para que um documento escrito por uma versão menor mais nova dos contratos continue legível pela anterior. Os formatos escritos por pessoas (caso de dataset e config da suíte) MUST continuar rejeitando campos desconhecidos.

#### Scenario: Outcome com campo novo
- **WHEN** um `CaseOutcome` traz um campo de topo `ttft_ms` que esta versão não conhece
- **THEN** a validação passa e o modelo resultante não contém `ttft_ms`

#### Scenario: Run gravada por versão mais nova
- **WHEN** um `run.json` traz em `totals` um campo `cache_hit_rate` que esta versão não conhece
- **THEN** a validação passa e o modelo resultante não contém `cache_hit_rate`

### Requirement: Round trip em JSON
Para todo valor válido de qualquer contrato, serializar o modelo em JSON e validar o resultado MUST produzir um modelo igual ao original.

#### Scenario: Outcomes arbitrários
- **WHEN** um teste baseado em propriedades gera `CaseOutcome`s válidos arbitrários e faz o round trip em JSON
- **THEN** todo modelo validado de volta é igual ao gerado

### Requirement: JSON Schemas versionados e commitados
O repositório SHALL ter, em `schemas/`, um JSON Schema (draft 2020-12) por contrato e por versão de schema, com o nome `<contrato>.v<schema_version>.schema.json` (`case`, `case-request`, `case-outcome`, `suite-config`, `run`, `rubric`, `calibration-set`), cada um com um `$id` estável que inclui o nome do contrato e a versão (CT-02). Os arquivos MUST ser gerados a partir dos modelos por um comando único (`make schemas`), com saída determinística: rodar o comando duas vezes sem mudar os modelos MUST NOT alterar nenhum arquivo.

#### Scenario: Geração determinística
- **WHEN** o desenvolvedor executa `make schemas` duas vezes seguidas sem alterar os modelos
- **THEN** a segunda execução não altera nenhum arquivo em `schemas/`

#### Scenario: Schemas válidos
- **WHEN** cada arquivo de `schemas/` é verificado contra o meta-schema do draft 2020-12
- **THEN** todos são schemas válidos

#### Scenario: Schema da rubrica
- **WHEN** `make schemas` é executado
- **THEN** `schemas/rubric.v1.schema.json` existe com `$id` igual a `urn:magistrate:schema:rubric:v1`

#### Scenario: Schema do conjunto de calibração
- **WHEN** `make schemas` é executado
- **THEN** `schemas/calibration-set.v1.schema.json` existe com `$id` igual a `urn:magistrate:schema:calibration-set:v1`

### Requirement: Modelos e schemas não divergem
A verificação padrão de testes MUST falhar quando o conteúdo de `schemas/` for diferente do que os modelos geram, nomeando os arquivos divergentes e o comando que os regenera. Os exemplos de contrato do repositório MUST validar tanto pelos modelos quanto pelos schemas commitados, e os exemplos inválidos do repositório MUST ser rejeitados pelos dois. As únicas exceções permitidas são as regras que JSON Schema não expressa (unicidade entre itens por um campo e comparação entre dois campos), que MUST estar listadas no documento do protocolo e na descrição do schema afetado, e que o modelo rejeita sozinho.

#### Scenario: Modelo alterado sem regenerar
- **WHEN** um campo é adicionado a `CaseOutcome` e `schemas/` não é regenerado
- **THEN** `make check` falha na etapa de testes, nomeia `case-outcome.v1.schema.json` e indica `make schemas`

#### Scenario: Schema editado à mão
- **WHEN** alguém edita `schemas/case.v1.schema.json` à mão
- **THEN** `make check` falha na etapa de testes e nomeia o arquivo

#### Scenario: Exemplos concordam
- **WHEN** os exemplos válidos e inválidos de cada contrato são validados pelos modelos e pelos schemas commitados
- **THEN** os dois validadores aceitam todos os válidos e rejeitam todos os inválidos

#### Scenario: Regra que só o modelo verifica
- **WHEN** uma config com duas métricas de mesmo `name` é validada pelo modelo e pelo schema commitado
- **THEN** o modelo rejeita, o schema aceita, e a regra de nome único aparece na descrição de `suite-config.v1.schema.json`

### Requirement: Versão do pacote segue SemVer
A distribuição `magistrate-contracts` SHALL seguir SemVer (NFR-10): remover ou tornar obrigatório um campo, restringir valores aceitos ou mudar o significado de um campo MUST incrementar o `schema_version` do contrato afetado e a versão maior do pacote; adicionar um campo opcional ou um contrato novo MUST incrementar ao menos a versão menor. Cada versão publicada MUST ter uma tag git `contracts-v<versão>`. O `RunArtifact` MUST registrar em `contracts_version` a versão do pacote que o escreveu.

#### Scenario: Versão com as métricas
- **WHEN** esta change é concluída
- **THEN** a distribuição `magistrate-contracts` tem versão `0.4.0`, existe a tag `contracts-v0.4.0` apontando para o commit que a contém, e `CaseRequest` e `CaseOutcome` continuam com `schema_version` 1 e os mesmos campos da 0.3.0

#### Scenario: Versão com o juiz
- **WHEN** esta change é concluída
- **THEN** a distribuição `magistrate-contracts` tem versão `0.5.0`, existe a tag `contracts-v0.5.0` apontando para o commit que a contém, e `CaseRequest` e `CaseOutcome` continuam com `schema_version` 1 e os mesmos campos da 0.4.0

#### Scenario: Versão com a integração do Chronicle
- **WHEN** esta change é concluída
- **THEN** a distribuição `magistrate-contracts` tem versão `0.6.0`, existe a tag `contracts-v0.6.0` apontando para o commit que a contém, e `CaseRequest` e `CaseOutcome` continuam com `schema_version` 1 e os mesmos campos da 0.5.0

#### Scenario: Versão registrada na run
- **WHEN** um `RunArtifact` é construído pelo código do Magistrate
- **THEN** `contracts_version` é igual à versão instalada de `magistrate-contracts`

### Requirement: Rubrica do juiz
Uma `Rubric` SHALL ter `schema_version` (único valor suportado `1`, padrão `1`), `criteria` (texto não vazio), `scale` com `min` e `max` inteiros, `anchors` (uma lista de `{score, description}`, com `score` inteiro e `description` não vazia; vazia por padrão), `include_input` booleano (padrão verdadeiro) e `include_expected` booleano (padrão falso), e MAY ter `name` e `description`. Como é escrita por pessoas, campos desconhecidos MUST ser erro. `min` MUST ser menor que `max`, e todo `score` de `anchors` MUST estar entre `min` e `max` e aparecer uma vez só; essas regras só o modelo verifica e MUST estar na descrição do schema.

#### Scenario: Rubrica mínima
- **WHEN** a rubrica `{"criteria": "A resposta resolve o pedido do cliente?", "scale": {"min": 1, "max": 5}}` é validada
- **THEN** a validação passa, `anchors` é vazio, `include_input` é verdadeiro e `include_expected` é falso

#### Scenario: Campo desconhecido
- **WHEN** a rubrica tem o campo `criterias`
- **THEN** a validação falha e aponta `criterias`

#### Scenario: Escala vazia
- **WHEN** a rubrica tem `scale: {min: 3, max: 3}`
- **THEN** o modelo rejeita, apontando `scale`

### Requirement: Juiz e detalhes de score no artefato
A definição de uma métrica no `RunArtifact` SHALL ter `judge` opcional (nulo por padrão), com `provider`, `model`, `temperature`, `max_tokens`, `mode` (`live`, `replay` ou `fake`), `rubric_hash` (formato `sha256:` e 64 dígitos hexadecimais minúsculos) e `prompt_version` (inteiro maior que 0). Cada item de `cases` SHALL ter `score_details` (por nome de métrica; vazio por padrão), em que cada detalhe tem `rationale` opcional (texto não vazio) e `judge` opcional, com `request_hash` (mesmo formato de hash), `model` opcional, `source` (`live`, `replay` ou `fake`) e `input_tokens` e `output_tokens` opcionais e não negativos. Um `run.json` gravado antes de `magistrate-contracts` 0.5.0 MUST continuar válido.

#### Scenario: Definição de juiz
- **WHEN** um `run.json` tem `metrics.helpfulness.judge` igual a `{"provider": "anthropic", "model": "claude-sonnet-5-5", "temperature": 0, "max_tokens": 1024, "mode": "replay", "rubric_hash": "sha256:<64 hex>", "prompt_version": 1}`
- **THEN** a validação passa e esses valores são preservados

#### Scenario: Detalhe de score
- **WHEN** um caso tem `score_details` igual a `{"helpfulness": {"rationale": "ok", "judge": {"request_hash": "sha256:<64 hex>", "model": "claude-sonnet-5-5", "source": "replay", "input_tokens": 812, "output_tokens": 64}}}`
- **THEN** a validação passa e o detalhe é preservado

#### Scenario: Run gravada antes do juiz
- **WHEN** um `run.json` gravado por `magistrate-contracts` 0.4.0 é validado
- **THEN** a validação passa, nenhuma métrica tem `judge` e cada caso tem `score_details` vazio

#### Scenario: Origem desconhecida
- **WHEN** um detalhe de score tem `judge.source` igual a `cache`
- **THEN** a validação falha e aponta `source`

### Requirement: Modos declarados pelo target
O `target` da config SHALL aceitar, nos três tipos, o campo opcional `modes`: uma lista sem repetição de valores de `CaseRequest.mode`, que declara os modos de execução que o target suporta além de `live` e de `target.mode` (RUN-06). Omitido, `modes` MUST ser uma lista vazia, e o campo MUST aparecer no JSON Schema da config.

#### Scenario: Modos declarados
- **WHEN** uma config tem `target` igual a `{"kind": "shell", "command": ["agent"], "modes": ["replay", "hybrid"]}`
- **THEN** a validação passa e `target.modes` tem `replay` e `hybrid`

#### Scenario: Modo desconhecido
- **WHEN** uma config tem `target.modes` igual a `["record"]`
- **THEN** a validação falha e aponta `target.modes`

#### Scenario: Modo repetido
- **WHEN** uma config tem `target.modes` igual a `["replay", "replay"]`
- **THEN** a validação falha e aponta `target.modes`

### Requirement: Baseline no artefato de execução
O `RunArtifact` SHALL aceitar `baseline_run_id` opcional (ULID da run usada como baseline de uma run em `hybrid`, RUN-11), e o `CaseResult` SHALL aceitar `baseline_trace_ref` opcional, no formato de referência de trace. Ambos são aditivos: `schema_version` continua 1, um `run.json` sem eles continua válido, e o JSON Schema publicado em `schemas/` MUST descrevê-los. A versão do pacote `magistrate-contracts` MUST ser 0.7.0.

#### Scenario: Run gravada antes da baseline
- **WHEN** um `run.json` escrito pela versão 0.6.0 é lido
- **THEN** ele é válido, com `baseline_run_id` ausente e nenhum `baseline_trace_ref`

#### Scenario: Baseline malformada
- **WHEN** um `run.json` tem `baseline_run_id` que não é um ULID
- **THEN** a validação falha nomeando `baseline_run_id`

#### Scenario: Trace da baseline no resultado
- **WHEN** um resultado tem `baseline_trace_ref` com `system` e `id`
- **THEN** o modelo e o JSON Schema o aceitam, e um `baseline_trace_ref` sem `id` é rejeitado

### Requirement: Resultado do cache no artefato de execução
O `CaseResult` SHALL aceitar `cached` opcional (booleano estrito, padrão `false`), verdadeiro quando o resultado veio do cache de respostas sem chamar o target (RUN-09). O campo é aditivo: `schema_version` continua 1, um `run.json` sem ele continua válido e é lido com `cached` falso, e o JSON Schema publicado em `schemas/` MUST descrevê-lo. A versão do pacote `magistrate-contracts` MUST ser 0.8.0.

#### Scenario: Run gravada antes do cache
- **WHEN** um `run.json` escrito pela versão 0.7.0 é lido
- **THEN** ele é válido, e todo resultado tem `cached` falso

#### Scenario: Valor não booleano
- **WHEN** um resultado tem `cached` igual a `"yes"`
- **THEN** o modelo e o JSON Schema o rejeitam, nomeando `cached`

### Requirement: Conjunto de calibração do juiz
Um `CalibrationSet` SHALL ter `schema_version` (único valor suportado `1`, padrão `1`), `rubric` opcional (texto não vazio, o nome da rubrica a que os rótulos se referem, só informativo) e `items`, uma lista não vazia de itens. Cada item MUST ter `id` (mesmo formato do `id` de um caso), `input` (objeto JSON), `output` (qualquer valor JSON, inclusive `null`), `expected` opcional (qualquer valor JSON; ausente vale `null`) e `label` (inteiro, a nota humana), e MAY ter `note` (texto não vazio, a justificativa de quem rotulou). Como é escrito por pessoas, campos desconhecidos MUST ser erro. Os `id` dos itens MUST ser únicos; essa regra só o modelo verifica e MUST estar na descrição do schema.

#### Scenario: Conjunto mínimo
- **WHEN** o conjunto `{"items": [{"id": "cal-001", "input": {"message": "oi"}, "output": {"tool": "answer"}, "label": 4}]}` é validado
- **THEN** a validação passa, com `schema_version` 1 e `expected` nulo no item

#### Scenario: Id repetido
- **WHEN** dois itens têm `id` `cal-001`
- **THEN** o modelo rejeita o conjunto e o erro cita `cal-001`

#### Scenario: Rótulo não inteiro
- **WHEN** um item tem `label` 3.5
- **THEN** o modelo e o schema rejeitam o conjunto

#### Scenario: Versão do pacote
- **WHEN** esta change é concluída
- **THEN** a distribuição `magistrate-contracts` tem versão `0.9.0`, existe a tag `contracts-v0.9.0`, e `CaseRequest` e `CaseOutcome` continuam com `schema_version` 1 e os mesmos campos da 0.8.0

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
