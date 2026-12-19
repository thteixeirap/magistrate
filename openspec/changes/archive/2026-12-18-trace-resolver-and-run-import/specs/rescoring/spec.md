## ADDED Requirements

### Requirement: Trajetórias no rescore
O rescore SHALL montar os `trace_resolvers` da config, como a run, e as métricas de trajetória MUST buscar as trajetórias pelos `trace_ref` gravados no `run.json` de origem, sem criar nem chamar o target. Problemas de config dos resolvers MUST impedir o rescore antes de qualquer score, com código de saída 1.

#### Scenario: Juiz de trajetória sobre uma run gravada
- **WHEN** o desenvolvedor executa `magistrate rescore <run> --metric trajectory_quality` com uma config que define um juiz de trajetória e um resolver para o sistema dos `trace_ref` da run
- **THEN** a run derivada tem o score de `trajectory_quality` em todos os pares com `trace_ref`, com os detalhes do juiz, e o target não é executado

#### Scenario: Resolver mal configurado
- **WHEN** o resolver da config tem um parâmetro inválido
- **THEN** o rescore termina com código 1 e nomeia o parâmetro, sem escrever a run derivada
