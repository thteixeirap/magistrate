## Why

Mudar uma métrica (um juiz novo, uma rubrica ajustada, um campo a mais) hoje exige rodar a suíte inteira de novo, pagando o target outra vez por outputs que já estão gravados no `run.json`. O PRD §5.7 pede o rescore offline (EV-3 na §7): aplicar scorers novos ou alterados a uma run gravada, sem chamar o target. Esta é a change 12 do §12 (v0.2): RSC-01 e RSC-02, com o critério de pronto "rescore de uma run gravada sem nenhuma chamada ao target".

## What Changes

- **RSC-01:** novo comando `magistrate rescore <run> [--metrics a,b] [--config magistrate.yaml] [--judge-mode ...] [--out ...] [--json]` (PRD §9). Ele lê a run de origem (caminho, diretório ou `run_id`), carrega a suíte da config (as métricas e os casos do dataset) e pontua os outputs gravados com a mesma função de scoring do `magistrate run`. O target nunca é criado nem chamado.
- `--metrics` escolhe que métricas da config são repontuadas (por nome, separadas por vírgula ou repetindo a opção); sem ele, todas as métricas da config. As métricas da run de origem que não foram repontuadas são mantidas como estavam (definição, scores, erros e detalhes), para a run derivada continuar comparável com qualquer run da suíte.
- O rescore exige a mesma suíte e o mesmo `dataset_hash` da run de origem: com o dataset mudado, os `expected` dos casos poderiam não ser os que o target viu.
- **RSC-02:** a run derivada é um novo `run.json` imutável, com `run_id` e `created_at` novos, `derived_from` = `run_id` da origem, `config_hash` da config usada no rescore, e o resto da proveniência da execução copiado da origem (`mode`, `git`, `target_version`, `baseline_run_id`, outcomes, latências, erros de infraestrutura, `cached`, `totals`). Os agregados são recalculados.
- O relatório já mostra `derived_from`; nada muda nele.
- `magistrate-contracts` não muda: `RunArtifact.derived_from` existe desde a 0.1.0.

## Capabilities

### New Capabilities

- `rescoring`: run derivada a partir de uma run gravada, com scorers novos ou alterados, sem chamar o target.

### Modified Capabilities

- `cli`: comando `magistrate rescore`.

## Fora de escopo

- RSC-03 (`TraceResolver` que busca a trajetória pelo `trace_ref`, para juízes de trajetória): change 18 (`trace-resolver-and-run-import`).
- Rescore com o dataset mudado (por exemplo, um `expected` corrigido): exige decidir caso a caso o que ainda vale; fica como follow-up.
- Rescore na GitHub Action (repontuar a baseline da `main` com a métrica do PR em vez de reexecutar a base).
- Remover da run derivada uma métrica da origem que saiu da config.
- Contar o custo do juiz LLM no rescore (o `run.json` só registra tokens do juiz, não USD).

## Integração com o Chronicle

RSC-01 e RSC-02 são marcados [C] (EV-3): o Chronicle repontua execuções gravadas pelo `evals-harness` sem rodar os agentes de novo. Nada muda no protocolo do target nem em `magistrate-contracts`; o Chronicle só passa a chamar `magistrate rescore` pela CLI.

## Impact

- `packages/core`: novos `magistrate/rescore.py` e `magistrate/cli_rescore.py`; `runner/artifact.py` (`build_artifact` aceita `derived_from`); `cli.py`.
- `tests/test_rescore.py`, `tests/test_cli_rescore.py`.
- `docs/rescoring.md`, README, `docs/chronicle-integration.md` (EV-3).
