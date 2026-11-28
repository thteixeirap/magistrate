## 1. Contratos

- [x] 1.1 `target.modes` (lista opcional, sem repetição) nos três tipos de target em `magistrate_contracts.config`, com testes de validação (modos declarados, desconhecido, repetido)
- [x] 1.2 Regenerar `schemas/` (`make schemas`), conferir o teste de divergência modelo × schema, subir `magistrate-contracts` para 0.6.0 e atualizar `uv.lock`

## 2. Runner: contexto de trace (RUN-05)

- [x] 2.1 Módulo `magistrate.runner.trace`: parse de `TRACEPARENT`/`TRACESTATE` do ambiente, `trace_id` por run, `parent-id` novo por tentativa, gerador de ids injetável; testes de formato, herança, ids zero e `TRACEPARENT` inválido
- [x] 2.2 `run_cases`/`_run_pair`: `trace_context` novo em cada tentativa (retries incluídos); testes de mesmo `trace_id` e spans distintos
- [x] 2.3 Target shell: `TRACEPARENT`/`TRACESTATE` por tentativa sobrepondo ambiente e `target.env`; teste com um comando que ecoa o ambiente
- [x] 2.4 Target HTTP: headers `traceparent`/`tracestate` por tentativa sobrepondo `target.headers` sem diferenciar maiúsculas; teste com transporte mock

## 3. Runner e CLI: modo efetivo (RUN-06)

- [x] 3.1 `resolve_mode(requested, target)` e uso em `execute_suite`; `run.json.mode` com o modo efetivo; testes dos três cenários do runner
- [x] 3.2 `magistrate run --mode` (live/replay/hybrid/fake), aviso de fallback na saída de erro, `mode` no resumo e no `--json`, `config_hash` inalterado; testes da CLI

## 4. Suíte de referência e fake-chronicle

- [x] 4.1 `examples/chronicle/`: `magistrate.yaml`, `datasets/tasks.yaml` com tarefas sobre `fixtures/*` (uma impossível), README
- [x] 4.2 Pacote `fake_chronicle` (`python -m fake_chronicle eval-case`): só stdlib + `magistrate_contracts`, medições determinísticas, ruído em live/hybrid, variante `reviewer-regression`, `trace_id` no output, códigos de saída; incluir no mypy
- [x] 4.3 Testes do fake por subprocess: caso executado, tarefa impossível, entrada inválida, trace ecoado; teste de imports (só stdlib + `magistrate_contracts`)
- [x] 4.4 Teste ponta a ponta pela CLI: run da suíte, fixture entra no hash, replay A vs A sem regressão, `reviewer-regression` regressed com `compare --fail-on-regression` código 3, `trace_id` do output igual ao do request

## 5. Testes de contrato

- [x] 5.1 `examples/chronicle/scripts/record_contract.py` + `make chronicle-contract` gravando pares request/outcome em `examples/chronicle/contract/` (concluído com trace e `baseline_trace_ref`, com erro, um por modo)
- [x] 5.2 Teste: toda gravação valida contra modelo e schema de `schemas/`; o fake reproduz cada outcome gravado como JSON, falhando com o nome do arquivo

## 6. Documentação

- [x] 6.1 `docs/chronicle-integration.md` (CH-1 a CH-5, tag `contracts-v0.6.0`, `eval-case`, validação contra schemas, workflow de CI com a Action) e link no README; teste que confere as seções CH-1 a CH-5 e a tag
- [x] 6.2 `docs/target-protocol.md`: seção de trace (`TRACEPARENT`/`traceparent`) e de modos (`target.modes`, fallback para `live`)
- [x] 6.3 ADR `docs/adr/0010-trace-context-and-execution-mode.md` (D1 a D3) e índice de ADRs
- [x] 6.4 `make check` verde
