# examples/chronicle

Referência da integração com o Chronicle (PRD §7, [`docs/chronicle-integration.md`](../../docs/chronicle-integration.md)).

- `magistrate.yaml`: a suíte no formato que o Chronicle vai usar em `evals/`, com
  `target.modes: [live, replay, hybrid, fake]` e `reviewer_score` como métrica crítica.
- `datasets/tasks.yaml` e `fixtures/`: tarefas de código sobre fixtures; `input.fixture` está em
  `dataset.refs`, então o conteúdo das fixtures entra no `dataset_hash`. Um caso é impossível de
  propósito: o outcome dele traz `error`, e o caso conta como executado.
- `fake_chronicle/`: o target, `python -m fake_chronicle eval-case`, no lugar de
  `chronicle eval-case`. Só importa a biblioteca padrão e `magistrate_contracts`. Determinístico:
  em `live` e `hybrid` o `reviewer_score` tem um ruído fixo por (caso, repetição); em `replay` e
  `fake`, nenhum. `FAKE_CHRONICLE_VARIANT=reviewer-regression` derruba o `reviewer_score` em 0,25 (limitado a 0, então pelo menos 0,2 em todo caso).
- `contract/`: pares `CaseRequest`/`CaseOutcome` gravados, validados pelos testes de contrato;
  `make chronicle-contract` regrava.

Replay híbrido: `magistrate run --baseline /tmp/base.json` pede `hybrid` e manda a cada caso o
`trace_ref` da base como `baseline_trace_ref`; o `fake_chronicle` o ecoa em `output.baseline_task`
(sem estado entre runs, ele não reaproveita nada de verdade, que é o CH-2). `magistrate compare`
e `report` marcam a comparação como híbrida.

```bash
cd examples/chronicle
uv run magistrate run --mode replay -o /tmp/base.json
FAKE_CHRONICLE_VARIANT=reviewer-regression uv run magistrate run --mode replay -o /tmp/head.json
uv run magistrate compare /tmp/base.json /tmp/head.json --fail-on-regression   # código 3
uv run magistrate run --baseline /tmp/base.json -o /tmp/hybrid.json              # modo hybrid
```
