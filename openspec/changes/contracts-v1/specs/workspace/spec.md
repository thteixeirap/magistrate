## MODIFIED Requirements

### Requirement: Contratos independentes do core
O pacote `magistrate_contracts` MUST NOT importar o pacote `magistrate` nem qualquer outro membro do workspace. A distribuição `magistrate-contracts` MUST declarar apenas dependências da lista permitida, que é exatamente `pydantic` (CT-01). O core MAY depender de `magistrate-contracts`.

#### Scenario: Contratos importando o core
- **WHEN** um módulo de `magistrate_contracts` passa a importar `magistrate`
- **THEN** o teste de fronteiras falha e aponta o arquivo e o import proibido

#### Scenario: Dependência pesada nos contratos
- **WHEN** a distribuição `magistrate-contracts` passa a declarar uma dependência fora da lista permitida
- **THEN** o teste de fronteiras falha e nomeia a dependência

#### Scenario: Pydantic permitido
- **WHEN** a distribuição `magistrate-contracts` declara `pydantic` como dependência
- **THEN** o teste de fronteiras passa
