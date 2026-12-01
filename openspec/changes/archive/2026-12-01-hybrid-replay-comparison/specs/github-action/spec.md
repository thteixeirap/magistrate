## ADDED Requirements

### Requirement: Head em hybrid contra a base
Quando há run da base, a Action SHALL rodar o head com essa run como baseline (`magistrate run --baseline`, RUN-11), de modo que um target que declara `hybrid` reaproveite os traces da base e o relatório marque a comparação como híbrida. Um target que não declara `hybrid` roda o head no modo da config, como antes. O input `hybrid` (padrão `true`) MUST permitir desligar isso: com qualquer valor diferente de `true`, o head roda sem baseline.

#### Scenario: Target com hybrid
- **WHEN** a Action roda num PR cuja suíte declara `hybrid` em `target.modes`
- **THEN** o `run.json` do head tem `mode: hybrid` e `baseline_run_id` igual ao `run_id` da base, e o comentário marca a comparação em hybrid

#### Scenario: Hybrid desligado
- **WHEN** a Action roda com `hybrid: false`
- **THEN** o head roda sem baseline e o `run.json` do head não tem `baseline_run_id`
