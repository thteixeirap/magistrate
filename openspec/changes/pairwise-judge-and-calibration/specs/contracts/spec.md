## ADDED Requirements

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

## MODIFIED Requirements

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
