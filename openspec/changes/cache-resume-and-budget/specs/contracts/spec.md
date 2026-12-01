## ADDED Requirements

### Requirement: Resultado do cache no artefato de execução
O `CaseResult` SHALL aceitar `cached` opcional (booleano estrito, padrão `false`), verdadeiro quando o resultado veio do cache de respostas sem chamar o target (RUN-09). O campo é aditivo: `schema_version` continua 1, um `run.json` sem ele continua válido e é lido com `cached` falso, e o JSON Schema publicado em `schemas/` MUST descrevê-lo. A versão do pacote `magistrate-contracts` MUST ser 0.8.0.

#### Scenario: Run gravada antes do cache
- **WHEN** um `run.json` escrito pela versão 0.7.0 é lido
- **THEN** ele é válido, e todo resultado tem `cached` falso

#### Scenario: Valor não booleano
- **WHEN** um resultado tem `cached` igual a `"yes"`
- **THEN** o modelo e o JSON Schema o rejeitam, nomeando `cached`
