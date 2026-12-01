## Why

Os datasets do Chronicle têm 10 a 30 casos (PRD §7.1.1), e com esse n um gate que roda base e head ao vivo diz `inconclusive` em quase toda mudança: a variância do sistema inteiro (Planner, Coder, Reviewer) cobre o efeito da parte que o PR mudou. O replay híbrido (RUN-11, decisão D2 do §14) é a primeira e mais forte das quatro frentes do §7.1.1: a head reaproveita da baseline tudo o que não mudou e só reexecuta o que a mudança afeta. A change 9 deixou o protocolo pronto (`CaseRequest.baseline_trace_ref`, `target.modes`, modo efetivo); falta o Magistrate preencher a baseline por caso, registrar e mostrar que a comparação foi híbrida, e provar o ganho por simulação (meta da §11). É a change 10 do §12, primeira da v0.2 depois da integração de referência.

## What Changes

- **RUN-11 / CT-05:** `magistrate run --baseline <run>` (caminho, diretório ou `run_id`) lê o `run.json` da baseline e envia, em cada `CaseRequest`, o `baseline_trace_ref` do mesmo caso e repetição na baseline (ou, sem essa repetição, da primeira repetição do caso que tenha `trace_ref`). Casos sem trace na baseline seguem sem `baseline_trace_ref` (o target roda esse caso ao vivo).
- **RUN-06 refinado:** com `--baseline` e sem `--mode`, a run pede `hybrid`; se o target não declara `hybrid`, ela roda no modo da config (como a base, para a comparação continuar justa) com um aviso, e a baseline é ignorada. `hybrid` sem baseline roda em `live` (não há o que reaproveitar). `--baseline` com `--mode` diferente de `hybrid` é erro de uso. A baseline de outra suíte é erro.
- **Registro (RUN-11):** `run.json` ganha `baseline_run_id` (só em runs `hybrid` com baseline) e, por resultado, `baseline_trace_ref` (o que foi enviado ao target).
- **Comparação e relatório (RUN-11):** `magistrate compare` e `magistrate report --base` reconhecem a head que foi rodada em `hybrid` contra a própria base: a nota "comparação em hybrid" (com quantos pares tinham trace da baseline) aparece na tabela, no JSON (`hybrid`, `head_baseline_run_id`) e nos relatórios MD e HTML, e o aviso de modos diferentes deixa de aparecer nesse caso. Se a head foi rodada contra outra baseline, o aviso diz isso.
- **Action (CI-01):** a head do PR roda com `--baseline` apontando para a run da base; input `hybrid` (padrão `true`) para desligar.
- **§11, "ganho do replay híbrido":** simulação com 3 componentes (Planner, Coder, Reviewer), 1 alterado, mostra MDE pelo menos 2× menor em `hybrid` que em `live` no mesmo n, sem piorar o erro tipo I; e, por honestidade, que mudar o primeiro componente não ganha nada.
- `magistrate-contracts` 0.6.0 → **0.7.0** (campos opcionais novos no `run.json`) e tag `contracts-v0.7.0`. ADR-0011.

## Capabilities

### New Capabilities

(nenhuma)

### Modified Capabilities

- `runner`: resolução do modo efetivo com baseline; `baseline_trace_ref` por caso; baseline registrada no artefato.
- `contracts`: `RunArtifact.baseline_run_id` e `CaseResult.baseline_trace_ref`; versão 0.7.0.
- `cli`: `magistrate run --baseline`; `compare` reconhece e marca a comparação em `hybrid`.
- `reports`: marcação da comparação em `hybrid` no MD e no HTML.
- `github-action`: head do PR em `hybrid` contra a run da base.
- `stats`: simulação do ganho de variância do replay híbrido como teste obrigatório.

## Fora de escopo

- O modo `hybrid` de verdade no LLM gateway do Chronicle (CH-2): é pedido ao Chronicle (§7.5). O `fake-chronicle` continua sem estado entre runs e só ecoa a baseline recebida.
- Reaproveitar a run da baseline da `main` entre PRs (cache, CI-04): change 11 (`cache-resume-and-budget`).
- Escolher automaticamente `replay` para A vs A ou detectar em que componente o PR mexeu.
- Rescore e `TraceResolver` (changes 12 e 18).

## Integração com o Chronicle

Afeta diretamente: implementa os requisitos [C] RUN-11 e CT-05 e refina RUN-06. O `CaseRequest` não muda (o campo `baseline_trace_ref` já existe desde a `contracts-v1`); o `run.json` ganha dois campos opcionais, então o Chronicle pode subir para `contracts-v0.7.0` sem quebra. Para o Chronicle, o efeito prático é: com CH-2 pronto, basta declarar `hybrid` em `target.modes` e a Action passa a rodar a head em `hybrid` contra a base.

## Impact

- `packages/contracts`: `run.py`, `schemas/run-artifact.v1.schema.json`, versão 0.7.0.
- `packages/core`: `runner/execute.py`, `runner/artifact.py`, novo `runner/baseline.py`, `cli_run.py`, `compare.py`, `cli_compare.py`, `report/model.py`, `report/markdown.py`, `report/html.py`.
- `action/action.yml`, `action/run.sh`, `docs/github-action.md`.
- `tests/stats/` (simulação híbrida), `tests/runner/`, `tests/test_cli_*.py`, `tests/report/`, `tests/test_action.py`, `tests/examples/test_chronicle.py`.
- `docs/adr/0011-hybrid-replay-comparison.md`, `docs/chronicle-integration.md`, `docs/target-protocol.md`, `docs/stats.md`.
