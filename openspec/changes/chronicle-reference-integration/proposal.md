## Why

A v0.1 entregou o gate no PR, mas só contra `examples/simple-agent`. A v0.2 começa por plugar o Chronicle (PRD §7, change 9 do §12), e o Magistrate não pode ficar bloqueado esperando o `chronicle eval-case` existir (§7.4). Esta change entrega o lado do Magistrate da integração: um target de referência que fala o protocolo shell como o Chronicle vai falar, testes de contrato com outcomes gravados, o contexto de trace e o modo de execução repassados ao target (RUN-05, RUN-06) e um guia que deixa o Chronicle implementar CH-1 e o seu `evals-harness` só com `magistrate-contracts` e a CLI.

## What Changes

- **RUN-05:** o runner gera um contexto W3C de trace por run e um span por tentativa e o envia ao target: em `CaseRequest.trace_context` (todos os transportes), na variável `TRACEPARENT` (e `TRACESTATE`) no shell e no header `traceparent` (e `tracestate`) no HTTP. Quando o próprio runner roda com um `TRACEPARENT` válido no ambiente (ex.: CI instrumentado), a run herda o `trace_id` dele.
- **RUN-06:** o target declara os modos que suporta em `target.modes` (novo campo opcional da config). `magistrate run --mode <modo>` pede um modo para a run; o runner só repassa um modo que o target declarou e, caso contrário, roda em `live` com aviso. O `mode` do `run.json` passa a ser o modo efetivo, não o configurado.
- **`examples/chronicle/`:** suíte de referência no formato do Chronicle (tarefas de código sobre fixtures, `dataset.refs` em `input.fixture`, métricas `tests_passed`, `reviewer_score` crítica, `iterations`, custo e latência por `builtin.field`/`builtin.cost`/`builtin.latency`).
- **`fake-chronicle`:** target shell determinístico (`python -m fake_chronicle eval-case`) que depende só de `magistrate-contracts`, honra `live`/`replay`/`hybrid`/`fake`, lê `TRACEPARENT`, reporta uso, medições e `trace_ref` com a URL da time-travel UI, e tem uma variante com regressão no Reviewer para demonstrar o gate.
- **Testes de contrato:** `CaseRequest`s e `CaseOutcome`s gravados em `examples/chronicle/contract/` validados contra os modelos e contra os JSON Schemas de `schemas/`, e o `fake-chronicle` reproduzindo exatamente os outcomes gravados.
- **Guia de integração** `docs/chronicle-integration.md` (§7.5): CH-1 a CH-5, dependência por tag git do uv, o que o `eval-case` precisa fazer, códigos de saída, modos, trace e o workflow de CI com a Action.
- `magistrate-contracts` 0.5.0 → **0.6.0** (campo opcional novo na config) e tag `contracts-v0.6.0`.

## Capabilities

### New Capabilities

- `chronicle-integration`: a suíte de referência do Chronicle, o target `fake-chronicle`, os testes de contrato com mensagens gravadas e o guia de integração.

### Modified Capabilities

- `runner`: contexto de trace por tentativa nos três transportes (RUN-05); modo efetivo da run resolvido a partir do modo pedido e dos modos declarados pelo target, e gravado no `run.json` (RUN-06).
- `contracts`: `target.modes` na config da suíte; versão 0.6.0 do pacote.
- `cli`: `magistrate run --mode`.

## Fora de escopo

- Modo `hybrid` de verdade (`baseline_trace_ref` por caso, marcação no relatório, simulação de ganho de variância): change 10 (`hybrid-replay-comparison`, RUN-11). Aqui o `fake-chronicle` só aceita `hybrid` e o trata como o Chronicle trataria sem baseline.
- Exportar spans do próprio Magistrate (OpenTelemetry): o runner só propaga o contexto; gravar o `trace_id` no `run.json` e exportar spans ficam para uma change futura.
- Qualquer mudança no repositório do Chronicle (CH-1 a CH-5 são pedidos; cada um vira change lá).
- `TraceResolver` e importador de execuções gravadas (change 18).

## Integração com o Chronicle

Afeta diretamente: implementa os requisitos [C] RUN-05 e RUN-06 e materializa §7.3 a §7.5. O contrato de `CaseRequest`/`CaseOutcome` não muda (`schema_version` 1, mesmos campos); a config ganha um campo opcional, então o Chronicle pode fixar `contracts-v0.6.0` sem quebra.

## Impact

- `packages/contracts`: `config.py` (`modes`), `schemas/suite-config.v1.schema.json`, versão 0.6.0.
- `packages/core`: `runner/execute.py`, `runner/targets/shell.py`, `runner/targets/http.py`, novo módulo de trace context, `runner/artifact.py`, `cli_run.py`.
- `examples/chronicle/` (novo), `tests/examples/`, `tests/runner/`, `pyproject.toml` (mypy).
- `docs/chronicle-integration.md` (novo), `docs/target-protocol.md` (trace e modos), README.
