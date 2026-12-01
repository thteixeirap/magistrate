## 1. Contratos

- [x] 1.1 `RunArtifact.baseline_run_id` (ULID opcional) e `CaseResult.baseline_trace_ref` (`TraceRef` opcional) em `magistrate_contracts.run`, com testes (run 0.6.0 sem os campos válida, ULID malformado, trace sem `id`)
- [x] 1.2 Regenerar `schemas/` (`make schemas`), conferir o teste modelo × schema, subir `magistrate-contracts` para 0.7.0 e atualizar `uv.lock`

## 2. Runner: baseline por caso (RUN-11)

- [x] 2.1 Módulo `magistrate.runner.baseline`: `Baseline` (run_id, suíte, traces por (caso, repetição)) a partir de um `RunArtifact`, busca com queda para a menor repetição do caso com `trace_ref`; erro para outra suíte; testes dos cenários do spec
- [x] 2.2 Resolução do modo com baseline (design D2) substituindo `effective_mode`: hybrid sem baseline → live; pedido implícito não suportado → `target.mode`; testes dos seis cenários do spec `runner`
- [x] 2.3 `run_cases`/`run_suite` com `baseline` opcional: `baseline_trace_ref` em cada `CaseRequest` só quando o modo efetivo é `hybrid`; `case_result` e `build_artifact` gravando `baseline_trace_ref` por resultado e `baseline_run_id`; `config_hash` inalterado; testes

## 3. CLI

- [ ] 3.1 `magistrate run --baseline` (caminho, diretório ou run_id): erro 2 com `--mode` diferente de hybrid, erro 1 para baseline inexistente ou de outra suíte, avisos (baseline ignorada, hybrid sem baseline), resumo e `--json` com `baseline_run_id` e `baseline_traces`; testes
- [ ] 3.2 `compare_runs`: `hybrid`, `head_baseline_run_id` e `baseline_traces` na `RunComparison`; nota de comparação em hybrid em `comparison_notes`; `compare` sem aviso de modos diferentes no caso híbrido e com aviso de outra baseline; JSON com `hybrid` e `head_baseline_run_id`; testes

## 4. Relatórios

- [ ] 4.1 `ComparisonView` com a marcação de hybrid (run_id da base e pares com trace), renderizada no Markdown e no HTML (escapada); nada quando não é hybrid; testes

## 5. Action

- [ ] 5.1 `action/run.sh`: head com `--baseline "$out_dir/base/run.json"` quando há base e `MAGISTRATE_HYBRID` não é false; input `hybrid` (padrão true) em `action.yml`; testes em `tests/test_action.py` e `tests/test_action_yaml.py`

## 6. Simulação do ganho (§11)

- [ ] 6.1 `tests/stats/simulation.py`: cenário de 3 componentes (Planner 1, Coder 3, Reviewer 1 chamadas, σ=0,04 por chamada) em live e hybrid, com o componente alterado como parâmetro
- [ ] 6.2 `tests/stats/test_hybrid_gain.py`: MDE em hybrid ≤ metade do live em n=20; A vs A em hybrid ≤ 5% em n=20 e n=200; mudança no Planner com razão entre 0,9 e 1,1

## 7. Ponta a ponta e documentação

- [ ] 7.1 Teste ponta a ponta com `examples/chronicle`: base em live, head com `--baseline`, cada `output.baseline_task` igual ao `trace_ref` da base, `compare --json` com `hybrid: true` e relatório marcado
- [ ] 7.2 ADR `docs/adr/0011-hybrid-replay-comparison.md` (D2, D3, D5, D7) e índice; `docs/chronicle-integration.md`, `docs/target-protocol.md`, `docs/stats.md`, `docs/github-action.md`, `examples/chronicle/README.md` e README atualizados (tag `contracts-v0.7.0`)
- [ ] 7.3 `make check` verde
