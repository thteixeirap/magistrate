## Context

O scoring já roda depois que todos os pares terminam e depende só do par (`score_results`, design D9 da change 4 e ADR-0005); o próprio `run_suite` comenta que é "a mesma função que o rescore usa". O `run.json` guarda o `CaseOutcome` inteiro de cada par, e `RunArtifact.derived_from` existe desde `contracts-v0.1.0`. O que falta é o caminho que parte de um `run.json` em vez do target, e a CLI.

Contratos: nenhum contrato novo ou alterado em `magistrate-contracts`; `RunArtifact` continua em `schema_version` 1 e a versão do pacote não muda (sem tag). ADR: não é preciso um novo; as decisões abaixo aplicam o ADR-0005 (modelo de métricas) e o ADR-0008 (run.json imutável) e ficam registradas aqui.

## Goals / Non-Goals

**Goals:**
- `magistrate rescore <run>` gera uma run derivada sem nenhuma chamada ao target (critério de pronto do §12).
- A run derivada é comparável pelo `magistrate compare` e legível pelo `magistrate report` sem mudança neles.

**Non-Goals:**
- RSC-03 (`TraceResolver`), rescore com dataset mudado, rescore na Action, custo do juiz em USD (ver "Fora de escopo" da proposta).

## Decisions

**D1. Núcleo em `magistrate/rescore.py`, separado do runner.** `async def rescore_run(source, suite, *, metric_names=None, judge_mode=None, registry=None, environ=None, clock=None, rng=None) -> RescoreResult`. Ele valida suíte e dataset, filtra `suite.config.metrics` pelos nomes, aplica `with_judge_mode`, chama `resolve_metrics`, `score_results` (com `run.concurrency`) e `close_scorers` (num `finally`, e em `MetricConfigError.built`), e monta o artefato. Como não recebe `target_factory`, não há caminho de código que crie o target. Alternativa descartada: um modo "sem target" no `run_suite`, que misturaria journal, cache e orçamento (que não se aplicam) com o rescore.

**D2. Exigir o mesmo `dataset_hash` (e a mesma `suite`).** Os scorers leem `case.expected` e o `input`; com o dataset mudado, a nota mediria algo que o target não viu. A recusa mostra os dois hashes. Casos da origem ausentes no dataset também são recusados (só acontece com hash igual se o arquivo foi adulterado, mas evita um `KeyError`). Alternativa descartada: `--allow-dataset-change`, que fica como follow-up.

**D3. Métricas: repontuar as selecionadas, manter as outras da origem.** Sem `--metrics`, todas as da config são repontuadas; com `--metrics`, só as nomeadas (e só elas são resolvidas, para que um juiz sem chave noutra métrica não impeça o rescore). Uma métrica da origem que não foi repontuada continua com definição, scores, `score_errors` e `score_details` da origem, para a run derivada seguir comparável com as demais runs da suíte. Repontuada, a métrica substitui os quatro campos dela. Alternativa descartada: a run derivada só com as métricas repontuadas, que quebraria o `compare` contra o head nas outras.

**D4. Proveniência.** Novos: `run_id` (ULID do `created_at` atual), `created_at`, `derived_from` = `run_id` da origem, `config_hash` da config do rescore (a definição das métricas mudou: é essa config que explica os scores). Copiados da origem: `suite`, `dataset_hash`, `mode`, `git` (o commit que produziu os outputs), `target_version`, `baseline_run_id`, `totals` (custo, duração e taxa de erro são da execução do target; o rescore não chama o target) e, por par, `outcome`, `latency_ms`, `infra_error`, `baseline_trace_ref`, `cached`. `contracts_version` é o instalado (quem escreveu o arquivo). Agregados recalculados com `config.stats`. `build_artifact` ganha `derived_from` e `totals` opcionais e passa a ser usado aqui; `git` é posto depois, como no `run`.

**D5. CLI em `cli_rescore.py`.** Opções: `--config/-c`, `--metrics` (lista; aceita vírgulas), `--judge-mode`, `--out/-o`, `--json`. Reaproveita `_fail`, `_metric_summary`, `_warn_score_errors` e `_print_metrics` do `cli_run` (movidos para um módulo comum se o import cruzado ficar estranho). Códigos: 0, 1 (run, config, dataset, métrica, suíte/dataset divergentes, `--out` existente), 2 (uso, inclusive nome de métrica desconhecido: o erro lista as métricas da config).

**D6. Testes sem target e sem rede.** O teste do critério de pronto grava uma run com um target shell e repontua com uma config cujo comando grava um arquivo marcador e falha; o rescore passa e o marcador não existe. Juízes só em `fake` ou `replay`.

## Risks / Trade-offs

- [Uma run derivada guarda métricas de duas configs (as mantidas são da config da origem) e só o `config_hash` da nova] → `derived_from` leva à origem, e `metrics` traz a definição resolvida de cada métrica, que é o que o `compare` usa.
- [`totals.duration_s` não é o tempo do rescore] → é documentado: `totals` descreve a execução do target; o resumo da CLI não mostra duração.
- [Juiz `live` no rescore gasta dinheiro sem orçamento] → igual ao `run` hoje (o orçamento só cobre o target); documentado, e `--judge-mode replay|fake` funciona.
