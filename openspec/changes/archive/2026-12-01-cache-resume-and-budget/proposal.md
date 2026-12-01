## Why

Com a v0.1 e o replay híbrido prontos, o que limita o uso do gate no dia a dia é custo: cada PR roda a suíte duas vezes (base e head), toda reexecução refaz chamadas pagas, uma run interrompida perde tudo o que já gastou, e `run.max_cost_usd` é lido mas não aplicado (a CLI só avisa). O PRD §13 coloca "custo de LLM no CI explode" como risco alto, e a §11 fixa a meta de até US$ 1 por execução no CI da demo. Esta é a change 11 do §12 (v0.2): RUN-08 a RUN-10, CI-04, CI-05 e NFR-03, com o critério de pronto "baseline da `main` reaproveitada; execução abortada ao estourar o orçamento".

## What Changes

- **RUN-08 (repetições):** já existe desde a change 3 (`run.repetitions`); esta change o leva em conta no cache (a repetição é parte da chave), no journal e no orçamento, sem mudar o comportamento.
- **RUN-09 (cache de respostas):** `magistrate run --cache --target-version <versão>` guarda cada `CaseOutcome` num cache local em disco (`.magistrate/cache/`, ou `--cache-dir`), com chave = hash de (config do target como escrita, versão do target, caso com o conteúdo dos arquivos referenciados, modo, repetição, trace da baseline). Um par encontrado no cache não chama o target; o resultado é marcado `cached: true` no `run.json`. Sem `--target-version` o cache é recusado (erro de uso): sem versão, uma mudança no código do agente reaproveitaria respostas velhas. `--target-version` também é gravado em `run.json` (`target_version`, que existia e nunca era preenchido).
- **RUN-10 (retomada):** toda run grava um journal (`.magistrate/runs/<run_id>/journal.jsonl`) com o resultado de cada par assim que ele termina. Interrompida (Ctrl-C) ou abortada pelo orçamento, a run pode ser retomada com o mesmo comando mais `--resume <run_id>`: mesmos `run_id` e `created_at`, só os pares que faltam são executados, e o scoring roda sobre todos. A retomada exige a mesma suíte (config e dataset), o mesmo modo, a mesma baseline e a mesma versão do target.
- **NFR-03 / CI-05 (orçamento):** `run.max_cost_usd` passa a ser aplicado, e `magistrate run --max-cost-usd` permite um teto por execução (vale o menor dos dois). O custo gasto é a soma dos `cost_usd` reportados pelos pares executados de fato (cache não conta). Ao passar do teto, a run para de iniciar pares, cancela os que estão em andamento, não grava `run.json`, mantém o journal para retomada e termina com código **4**. Antes de começar, a CLI estima o custo quando há uma run de referência (`--baseline` ou a parte já feita de uma retomada) e avisa se a estimativa passa do teto. Sem nenhum custo reportado pelo target, avisa que o orçamento não pôde ser aplicado.
- **CI-04 (baseline da `main`):** num `push` (sem PR), a Action roda a suíte só no workspace e publica o `run.json` como artefato `magistrate-baseline-<config>-<sha>`. Num PR, ela procura o artefato do commit base (novo comando `magistrate github fetch-run`) e o usa como run da base, sem reexecutar; sem artefato (ou sem permissão `actions: read`), roda a base como hoje.
- **CI-05 na Action:** input `max-cost-usd`, orçamento da execução inteira da Action (base + head; a base reaproveitada custa zero). Estourado, o step falha com mensagem própria.
- `magistrate-contracts` 0.7.0 → **0.8.0** (`CaseResult.cached`, opcional) e tag `contracts-v0.8.0`. ADR-0012.

## Capabilities

### New Capabilities

(nenhuma)

### Modified Capabilities

- `runner`: cache de respostas, journal e retomada, orçamento de custo, `target_version` no artefato.
- `contracts`: `CaseResult.cached`; versão 0.8.0.
- `cli`: `magistrate run` com `--cache`, `--cache-dir`, `--target-version`, `--max-cost-usd`, `--resume`, código 4 e estimativa de custo; `magistrate github fetch-run`.
- `github-action`: modo baseline no `push`, reaproveitamento da baseline do commit base no PR, input `max-cost-usd`.

## Fora de escopo

- Cache compartilhado entre máquinas (Redis no modo servidor, PRD §6) e persistir o cache entre execuções da Action com `actions/cache`: a baseline por artefato (CI-04) já tira o custo da base no PR.
- Custo do juiz LLM no orçamento: o `run.json` só tem tokens do juiz, não USD; o teto cobre o custo reportado pelo target.
- Reaproveitar uma baseline da `main` de outro commit que não o base do PR (a mais recente "compatível"): exige saber que caminhos afetam a suíte.
- Retomar refazendo pares que falharam por infraestrutura; a retomada só completa os que faltam.
- Rescore (change 12) e projeção em Postgres (change 14).

## Integração com o Chronicle

Afeta pouco e sem quebra: CI-04 é marcado [C] e é o que o `evals-harness` do Chronicle (CH-1) usa no PR: com um workflow de `push` na `main` publicando a baseline, os PRs do Chronicle deixam de rodar a base. O protocolo do target (`CaseRequest`/`CaseOutcome`) não muda; o `run.json` ganha um campo opcional, então o Chronicle pode subir para `contracts-v0.8.0` quando quiser. O orçamento depende de o target reportar `usage.cost_usd` (RUN-04), o que o Chronicle já faz.

## Impact

- `packages/contracts`: `run.py`, `schemas/run-artifact.v1.schema.json`, versão 0.8.0.
- `packages/core`: novos `runner/cache.py`, `runner/journal.py`, `runner/budget.py`; `runner/execute.py`, `runner/artifact.py`, `cli_run.py`, `github.py`, `cli_github.py`, `runs.py`.
- `action/action.yml`, `action/run.sh`, `.github/workflows/magistrate.yml`, `docs/github-action.md`.
- `tests/runner/`, `tests/test_cli_run.py`, `tests/test_github.py`, `tests/test_action.py`, `tests/test_action_yaml.py`, `tests/contracts/`.
- `docs/adr/0012-cache-resume-and-budget.md`, `docs/chronicle-integration.md`, README.
