## MODIFIED Requirements

### Requirement: Cobertura mínima do core
A etapa de testes SHALL medir a cobertura de linhas e ramos dos pacotes `magistrate` e `magistrate_contracts` e MUST falhar quando a cobertura total ficar abaixo de 85% (NFR-07).

#### Scenario: Cobertura abaixo do mínimo
- **WHEN** código novo no core reduz a cobertura total do pacote para menos de 85%
- **THEN** a etapa de testes falha e informa a cobertura medida e o mínimo exigido

#### Scenario: Contratos entram na medição
- **WHEN** a etapa de testes termina
- **THEN** o relatório de cobertura lista os módulos de `magistrate_contracts` junto com os de `magistrate`
