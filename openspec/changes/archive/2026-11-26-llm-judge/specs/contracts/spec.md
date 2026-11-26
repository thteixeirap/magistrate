## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Contratos públicos no pacote de contratos
O pacote `magistrate_contracts` SHALL expor, a partir do seu módulo de topo, os modelos `Case`, `CaseRequest`, `CaseOutcome`, `SuiteConfig`, `RunArtifact` e `Rubric` e os tipos que eles compõem (uso, referência de trace, erro do caso, contexto de trace, definição do juiz, detalhe de score). Cada um desses seis contratos MUST ter um campo `schema_version` inteiro, cujo único valor suportado nesta versão é `1`, e MUST usar `1` quando o campo for omitido na entrada.

#### Scenario: Import a partir do topo do pacote
- **WHEN** um consumidor importa `Case`, `CaseRequest`, `CaseOutcome`, `SuiteConfig`, `RunArtifact` e `Rubric` de `magistrate_contracts`
- **THEN** os seis imports funcionam sem que o pacote `magistrate` esteja instalado

#### Scenario: Versão omitida
- **WHEN** um `CaseOutcome` é validado a partir de um documento JSON sem `schema_version`
- **THEN** a validação passa e o modelo resultante tem `schema_version` igual a `1`

### Requirement: JSON Schemas versionados e commitados
O repositório SHALL ter, em `schemas/`, um JSON Schema (draft 2020-12) por contrato e por versão de schema, com o nome `<contrato>.v<schema_version>.schema.json` (`case`, `case-request`, `case-outcome`, `suite-config`, `run`, `rubric`), cada um com um `$id` estável que inclui o nome do contrato e a versão (CT-02). Os arquivos MUST ser gerados a partir dos modelos por um comando único (`make schemas`), com saída determinística: rodar o comando duas vezes sem mudar os modelos MUST NOT alterar nenhum arquivo.

#### Scenario: Geração determinística
- **WHEN** o desenvolvedor executa `make schemas` duas vezes seguidas sem alterar os modelos
- **THEN** a segunda execução não altera nenhum arquivo em `schemas/`

#### Scenario: Schemas válidos
- **WHEN** cada arquivo de `schemas/` é verificado contra o meta-schema do draft 2020-12
- **THEN** todos são schemas válidos

#### Scenario: Schema da rubrica
- **WHEN** `make schemas` é executado
- **THEN** `schemas/rubric.v1.schema.json` existe com `$id` igual a `urn:magistrate:schema:rubric:v1`

### Requirement: Versão do pacote segue SemVer
A distribuição `magistrate-contracts` SHALL seguir SemVer (NFR-10): remover ou tornar obrigatório um campo, restringir valores aceitos ou mudar o significado de um campo MUST incrementar o `schema_version` do contrato afetado e a versão maior do pacote; adicionar um campo opcional ou um contrato novo MUST incrementar ao menos a versão menor. Cada versão publicada MUST ter uma tag git `contracts-v<versão>`. O `RunArtifact` MUST registrar em `contracts_version` a versão do pacote que o escreveu.

#### Scenario: Versão com as métricas
- **WHEN** esta change é concluída
- **THEN** a distribuição `magistrate-contracts` tem versão `0.4.0`, existe a tag `contracts-v0.4.0` apontando para o commit que a contém, e `CaseRequest` e `CaseOutcome` continuam com `schema_version` 1 e os mesmos campos da 0.3.0

#### Scenario: Versão com o juiz
- **WHEN** esta change é concluída
- **THEN** a distribuição `magistrate-contracts` tem versão `0.5.0`, existe a tag `contracts-v0.5.0` apontando para o commit que a contém, e `CaseRequest` e `CaseOutcome` continuam com `schema_version` 1 e os mesmos campos da 0.4.0

#### Scenario: Versão registrada na run
- **WHEN** um `RunArtifact` é construído pelo código do Magistrate
- **THEN** `contracts_version` é igual à versão instalada de `magistrate-contracts`
