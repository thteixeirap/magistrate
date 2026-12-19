# Architecture Decision Records

Toda decisão relevante do Magistrate fica registrada aqui no formato
[MADR](https://adr.github.io/madr/), com as mesmas convenções do Chronicle. Comece pelo
[`0000-template.md`](0000-template.md), numere os arquivos em sequência e nunca reescreva um
ADR aceito: substitua-o por um novo.

As decisões do explore que ainda vão virar ADR estão no [PRD §14](../PRD.md#14-registro-de-decisões-explore-de-2026-11-25).

| ADR | Título | Status |
|---|---|---|
| [0000](0000-record-architecture-decisions.md) | Registrar decisões de arquitetura | Aceito |
| [0001](0001-contracts-package-boundary.md) | Fronteira entre `magistrate-contracts` e o core | Aceito |
| [0002](0002-contract-versioning.md) | Versionamento e compatibilidade dos contratos | Aceito |
| [0003](0003-dataset-hash.md) | Algoritmo do `dataset_hash` | Aceito |
| [0004](0004-runner-execution-model.md) | Modelo de execução do runner | Aceito |
| [0005](0005-metric-model.md) | Modelo de métricas | Aceito |
| [0006](0006-llm-judge.md) | Modelo do juiz LLM | Aceito |
| [0007](0007-paired-comparison-stats.md) | Método estatístico da comparação e calibração do gate | Aceito |
| [0008](0008-run-artifact-and-reports.md) | Imutabilidade do `run.json` e formato dos relatórios | Aceito |
| [0009](0009-github-action.md) | Forma da GitHub Action, comentário no PR e código do gate | Aceito |
| [0010](0010-trace-context-and-execution-mode.md) | Contexto de trace e modo de execução repassados ao target | Aceito |
| [0011](0011-hybrid-replay-comparison.md) | Replay híbrido: baseline na run, modo efetivo e simulação do ganho | Aceito |
| [0012](0012-cache-resume-and-budget.md) | Cache de respostas, retomada de runs, orçamento de custo e baseline da main | Aceito |
| [0013](0013-dataset-versioning-and-selection.md) | Versionamento do dataset com DVC e seleção determinística de casos | Aceito |
| [0014](0014-postgres-projection-and-api.md) | Projeção em Postgres e API HTTP | Aceito |
| [0015](0015-dashboard.md) | Dashboard web: stack, CORS, gráficos em SVG e contrato por snapshots | Aceito |
| [0016](0016-pairwise-judge-and-calibration.md) | Juiz pareado e calibração | Aceito |
| [0017](0017-multi-variant-ab-and-power.md) | A/B com N variantes (Holm) e planejamento de tamanho | Aceito |
| [0018](0018-trajectories-and-run-import-plugins.md) | Trajetórias e importação de execuções por plugins de contrato | Aceito |
