# rescoring Specification

## Purpose
Gerar uma run derivada de uma run gravada, aplicando scorers novos ou alterados aos outputs que estão no `run.json`, sem chamar o target (PRD §5.7, RSC-01 e RSC-02).
## Requirements
### Requirement: Rescore sem chamar o target
O sistema SHALL repontuar uma run gravada usando os outcomes do seu `run.json` e os casos do dataset da suíte, com a mesma função de scoring do `magistrate run` (mesma concorrência, mesmo tratamento de erros de scoring e de pares sem outcome). O rescore MUST NOT criar, preparar nem chamar o target. As métricas repontuadas são as métricas da config selecionadas (todas, se nenhuma for selecionada), resolvidas com as mesmas regras do `magistrate run`; só as selecionadas são resolvidas.

#### Scenario: Target não é chamado
- **WHEN** uma run gravada de um target shell é repontuada com uma config cujo comando do target grava um arquivo marcador a cada chamada
- **THEN** a run derivada é gerada com os scores da nova métrica e o arquivo marcador não existe

#### Scenario: Métrica nova
- **WHEN** a config ganha uma métrica `builtin.regex` que a run de origem não tinha e a run é repontuada só com ela
- **THEN** cada par com outcome tem score dessa métrica, calculado sobre o output gravado, e o agregado dela é calculado

#### Scenario: Par sem outcome
- **WHEN** a run de origem tem um par com erro de infraestrutura
- **THEN** na run derivada esse par continua com o mesmo `infra_error` e score `null` em todas as métricas repontuadas, sem erro de scoring

#### Scenario: Métrica inválida
- **WHEN** a métrica selecionada tem um parâmetro inválido
- **THEN** o rescore falha antes de pontuar qualquer par, com um erro que nomeia a métrica, e nenhuma run é gerada

### Requirement: Mesma suíte e mesmo dataset
O rescore MUST recusar uma run de origem cuja `suite` é diferente da suíte da config, ou cujo `dataset_hash` é diferente do hash do dataset carregado, com um erro que mostra os dois valores, sem pontuar nada. Ele MUST recusar também uma run de origem com um caso que não existe no dataset.

#### Scenario: Dataset mudado
- **WHEN** um `expected` do dataset muda depois da run de origem
- **THEN** o rescore falha com um erro que mostra os dois `dataset_hash`, e nenhuma run é gerada

#### Scenario: Outra suíte
- **WHEN** a run de origem é de uma suíte de outro nome
- **THEN** o rescore falha com um erro que nomeia as duas suítes

### Requirement: Run derivada
A run derivada SHALL ser um novo `RunArtifact`, gravado com as mesmas regras de imutabilidade do `run.json`, com `run_id` e `created_at` novos, `derived_from` igual ao `run_id` da origem e `config_hash` da config usada no rescore. `suite`, `dataset_hash`, `mode`, `git`, `target_version`, `baseline_run_id` e `totals` MUST ser os da origem, e cada par MUST manter `outcome`, `latency_ms`, `infra_error`, `baseline_trace_ref` e `cached`. As métricas repontuadas MUST substituir, em definição, scores, erros de scoring e detalhes, as de mesmo nome da origem; as métricas da origem não repontuadas MUST ser mantidas como estavam. Os agregados de todas as métricas MUST ser recalculados com a seção `stats` da config.

#### Scenario: Proveniência
- **WHEN** uma run com `git.commit`, `target_version` e modo `replay` é repontuada
- **THEN** a run derivada tem `derived_from` igual ao `run_id` da origem, `run_id` diferente, e os mesmos `git`, `target_version`, `mode`, `dataset_hash` e `totals` da origem

#### Scenario: Métricas mantidas
- **WHEN** a origem tem as métricas `a` e `b` e só `b` é repontuada com outra definição
- **THEN** a run derivada tem `a` com os mesmos scores e definição da origem, e `b` com a nova definição e os novos scores

#### Scenario: Rescore de uma run derivada
- **WHEN** uma run derivada é repontuada de novo
- **THEN** a nova run tem `derived_from` igual ao `run_id` da run derivada
