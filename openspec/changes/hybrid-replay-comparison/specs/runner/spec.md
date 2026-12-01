## MODIFIED Requirements

### Requirement: Modo de execução efetivo
O runner SHALL resolver um único modo efetivo por run (RUN-06) a partir do modo pedido, que é o modo passado pela CLI ou, na falta dele, `hybrid` quando a run tem baseline e `target.mode` quando não tem. Os modos suportados pelo target MUST ser `live`, `target.mode` e os de `target.modes`. Quando o modo pedido é `hybrid` e a run não tem baseline, o modo efetivo MUST ser `live` (não há o que reaproveitar). Quando o modo pedido é suportado, ele MUST ser o modo efetivo. Quando não é suportado, o modo efetivo MUST ser `target.mode` se o pedido veio só da baseline (para que base e head rodem no mesmo modo), e `live` nos demais casos. Todo `CaseRequest` da run MUST levar o modo efetivo.

#### Scenario: Modo declarado
- **WHEN** a config tem `target.modes: [replay, hybrid]` e a run pede `hybrid` com baseline
- **THEN** todo `CaseRequest` tem `mode` igual a `hybrid`

#### Scenario: Modo não declarado cai para live
- **WHEN** a config tem `target.mode: replay`, não declara `target.modes`, e a run pede `fake`
- **THEN** todo `CaseRequest` tem `mode` igual a `live`

#### Scenario: Sem pedido, vale a config
- **WHEN** a config tem `target.mode: fake` e a run não pede modo nem tem baseline
- **THEN** todo `CaseRequest` tem `mode` igual a `fake`

#### Scenario: Baseline sem pedido de modo
- **WHEN** a config declara `hybrid` em `target.modes` e a run tem baseline e não pede modo
- **THEN** todo `CaseRequest` tem `mode` igual a `hybrid`

#### Scenario: Baseline com target sem hybrid
- **WHEN** a config tem `target.mode: replay`, não declara `hybrid`, e a run tem baseline e não pede modo
- **THEN** todo `CaseRequest` tem `mode` igual a `replay` e nenhum tem `baseline_trace_ref`

#### Scenario: Hybrid sem baseline
- **WHEN** a config tem `target.mode: hybrid` e a run não tem baseline
- **THEN** todo `CaseRequest` tem `mode` igual a `live`

## ADDED Requirements

### Requirement: Trace da baseline por caso
Quando o modo efetivo da run é `hybrid` (RUN-11, CT-05), o runner SHALL enviar em cada `CaseRequest` o `baseline_trace_ref` do mesmo caso na run de baseline: o `trace_ref` do resultado com o mesmo `case_id` e a mesma `repetition` e, quando esse resultado não existe ou não tem `trace_ref`, o do resultado de menor `repetition` do mesmo caso que tenha `trace_ref`. Um caso sem nenhum `trace_ref` na baseline (caso novo, erro de infraestrutura, target que não reporta trace) MUST ser enviado sem `baseline_trace_ref`. Em qualquer outro modo efetivo, nenhum `CaseRequest` MUST levar `baseline_trace_ref`, e a baseline MUST ser ignorada sem nenhuma verificação. Quando o modo efetivo é `hybrid`, a baseline MUST ser da mesma suíte que a run.

#### Scenario: Trace da mesma repetição
- **WHEN** a run em `hybrid` tem 2 repetições e a baseline tem o caso `a` nas repetições 0 e 1, com `trace_ref` `t0` e `t1`
- **THEN** o `CaseRequest` de (`a`, 1) leva `baseline_trace_ref` igual a `t1`

#### Scenario: Baseline com menos repetições
- **WHEN** a run em `hybrid` tem 3 repetições e a baseline só tem o caso `a` na repetição 0, com `trace_ref` `t0`
- **THEN** os três `CaseRequest`s do caso `a` levam `baseline_trace_ref` igual a `t0`

#### Scenario: Caso sem trace na baseline
- **WHEN** o caso `b` não existe na baseline, ou só existe com erro de infraestrutura
- **THEN** o `CaseRequest` de `b` não tem `baseline_trace_ref`, e a run segue normalmente

#### Scenario: Baseline de outra suíte
- **WHEN** a run em `hybrid` tem como baseline um `run.json` de outra suíte
- **THEN** a run não começa e o erro nomeia as duas suítes

#### Scenario: Baseline ignorada de outra suíte
- **WHEN** a run tem como baseline um `run.json` de outra suíte, mas o modo efetivo não é `hybrid`
- **THEN** a run segue normalmente, sem `baseline_run_id`

### Requirement: Baseline registrada no artefato
Quando o modo efetivo é `hybrid`, o `RunArtifact` SHALL ter `baseline_run_id` igual ao `run_id` da baseline, e cada resultado MUST ter `baseline_trace_ref` igual ao enviado ao target naquele par (ausente quando nenhum foi enviado). Em qualquer outro modo, `baseline_run_id` e todos os `baseline_trace_ref` MUST ficar ausentes. A baseline MUST NOT entrar no `config_hash`.

#### Scenario: Run em hybrid
- **WHEN** uma run em `hybrid` usa como baseline a run `R`, que tem trace para 4 de 5 casos
- **THEN** o `run.json` tem `baseline_run_id` igual a `R`, 4 resultados com `baseline_trace_ref` e 1 sem

#### Scenario: Baseline ignorada
- **WHEN** a run tem baseline, mas o modo efetivo não é `hybrid`
- **THEN** o `run.json` não tem `baseline_run_id` e nenhum resultado tem `baseline_trace_ref`

#### Scenario: Hash inalterado
- **WHEN** a mesma suíte roda com e sem baseline
- **THEN** as duas runs têm o mesmo `config_hash`
