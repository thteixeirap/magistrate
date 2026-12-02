## 1. Núcleo do rescore

- [x] 1.1 `runner/artifact.py`: `build_artifact` aceita `derived_from` e `totals` opcionais (sem eles, comportamento atual); testes em `tests/runner/`.
- [x] 1.2 `magistrate/rescore.py`: `RescoreError`, `rescore_run` (design D1 a D4): checagem de suíte, `dataset_hash` e casos; filtro por nomes; `with_judge_mode`; `resolve_metrics`; `score_results` com `run.concurrency`; `close_scorers` sempre; métricas da origem não repontuadas mantidas; proveniência copiada; agregados recalculados.
- [x] 1.3 `tests/test_rescore.py`: métrica nova, métrica substituída e mantida, par com erro de infraestrutura, proveniência (`derived_from`, `git`, `target_version`, `mode`, `totals`, `cached`, `baseline_trace_ref`), rescore de run derivada, dataset mudado, outra suíte, caso ausente, métrica inválida (scorers fechados), juiz em `fake` com `--judge-mode`.

## 2. CLI

- [x] 2.1 `cli_rescore.py` e registro em `cli.py` (design D5): `--config`, `--metrics` (vírgulas e repetição), `--judge-mode`, `--out`, `--json`; resumo em texto e JSON; avisos de erros de scoring; códigos 0, 1 e 2.
- [x] 2.2 `tests/test_cli_rescore.py`: cenários do spec `cli` (concluído, JSON, métrica desconhecida, dataset mudado, `--out` existente, run inexistente) e o critério de pronto: run gravada com target shell, rescore com uma config cujo target grava um marcador, marcador ausente.

## 3. Documentação

- [x] 3.1 `docs/rescoring.md` (uso, o que é copiado e o que é recalculado, limites), link no README e EV-3 em `docs/chronicle-integration.md`.
- [x] 3.2 `make check` verde.
