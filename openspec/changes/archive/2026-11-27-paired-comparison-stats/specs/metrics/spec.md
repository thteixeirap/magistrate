## MODIFIED Requirements

### Requirement: Agregados por métrica
O sistema SHALL calcular, para cada métrica da suíte, `n` como o número de casos com pelo menos um score não nulo, `mean` como a média, entre esses casos, da média dos scores não nulos das repetições de cada caso, e `ci` como o intervalo de confiança dessa média no nível `stats.confidence` da suíte, calculado pela spec `stats` sobre os mesmos valores por caso (Wilson para `binary` com casos 0 ou 1, BCa bootstrap por caso para o resto, seed `stats.seed`). Uma métrica sem nenhum score não nulo MUST ter `n` igual a 0, `mean` nulo e `ci` nulo; uma métrica não binária com um único caso MUST ter `ci` nulo.

#### Scenario: Repetições
- **WHEN** a métrica tem, com 2 repetições, os scores `[1, 0]` no caso A, `[1, 1]` no caso B e `[nulo, nulo]` no caso C
- **THEN** o agregado tem `n` igual a 2 e `mean` igual a 0,75

#### Scenario: Nenhum score
- **WHEN** todos os pares da run tiveram `infra_error`
- **THEN** cada métrica tem `n` igual a 0, `mean` nulo e `ci` nulo

#### Scenario: Intervalo no run.json
- **WHEN** a suíte `examples/simple-agent/magistrate.python.yaml` roda
- **THEN** cada agregado com pelo menos 2 casos tem `ci` com `level` 0,95 e `low` ≤ `mean` ≤ `high`, e rodar de novo dá os mesmos intervalos
