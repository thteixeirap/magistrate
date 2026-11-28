## ADDED Requirements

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

## MODIFIED Requirements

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
