## ADDED Requirements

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
