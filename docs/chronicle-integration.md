# Integração com o Chronicle

Guia para quem implementa, no repositório do Chronicle, os evals usando o Magistrate como motor
(PRD §7). A regra de ouro: **o Chronicle depende só de `magistrate-contracts` e da CLI
`magistrate`**. Ele nunca importa o core do Magistrate, e o Magistrate nunca conhece eventos,
sagas ou workspaces do Chronicle.

A implementação de referência está em [`examples/chronicle/`](../examples/chronicle/): uma suíte
no formato do Chronicle e o `fake_chronicle`, um target que fala o protocolo shell exatamente como
o `chronicle eval-case` vai falar, só com a biblioteca padrão e `magistrate-contracts`. Copie dali.

```text
magistrate run ──stdin: CaseRequest, env TRACEPARENT──▶ chronicle eval-case ──▶ agentes + event store
               ◀──stdout: CaseOutcome (uso, medições, trace_ref)──
```

O protocolo completo, com a tabela de classificação das respostas, está em
[`target-protocol.md`](target-protocol.md).

## Dependência

Enquanto os repositórios forem privados, o Chronicle depende dos contratos pela fonte git do uv,
fixada em tag:

```toml
[project]
dependencies = ["magistrate-contracts"]

[tool.uv.sources]
magistrate-contracts = { git = "https://github.com/thteixeirap/magistrate", subdirectory = "packages/contracts", tag = "contracts-v0.10.0" }
```

`contracts-v0.10.0` acrescenta `Trajectory`, `RecordedExecution`, os protocolos de plugin
(`TraceResolverPlugin`, `RunImporterPlugin`) e os campos opcionais `trace_resolvers` (config) e
`include_trajectory` (rubrica); `contracts-v0.9.0` acrescentou o contrato `CalibrationSet`
(rótulos humanos do juiz);
`contracts-v0.8.0` acrescentou ao `run.json` `cached` por resultado (cache de respostas, opcional);
`contracts-v0.7.0` acrescentou `baseline_run_id` e `baseline_trace_ref` (replay híbrido);
`target.modes` existe desde a `contracts-v0.6.0`. `CaseRequest` e `CaseOutcome` continuam
no `schema_version` 1 desde a `contracts-v0.1.0`; uma tag mais nova da mesma versão maior nunca
quebra o adapter (campos desconhecidos são descartados). A CLI entra só no CI e em
desenvolvimento, como ferramenta (`uv tool install` a partir do repositório, ou pela Action).

## CH-1: `chronicle eval-case`

Um comando que roda **um caso** e termina. Ele:

1. lê do stdin um `CaseRequest` em JSON e o valida com `CaseRequest.model_validate_json`;
2. roda a tarefa de `case.input` (no Chronicle, `input.fixture` é o diretório da fixture,
   relativo ao `magistrate.yaml`, que é o diretório de trabalho do processo por padrão);
3. extrai as medições dos eventos da tarefa e escreve no stdout **um** `CaseOutcome`
   (`outcome.model_dump_json()`), e nada mais: logs vão para o stderr;
4. termina com o código de saída certo.

| Situação | Código | No `CaseOutcome` |
|---|---|---|
| Tarefa concluída | 0 | `measurements`, `usage`, `trace_ref` |
| Tarefa falhou (testes não passam, agente desistiu) | 0 | `error` com `type` e `message`, mais as medições que houver |
| stdin inválido, fixture ausente, provedor fora do ar, qualquer falha de infraestrutura | ≠ 0 | nada no stdout |

Código diferente de 0 é repetido pelo runner (`run.retries`); `error` no outcome nunca é, porque
o caso foi executado e a falha é medida pelas métricas. Veja `fake_chronicle/__main__.py`.

Medições que o gate usa (PRD §7.1.1), como números em `measurements`:

| Medição | Métrica na suíte | Observação |
|---|---|---|
| `reviewer_score` | `builtin.field`, contínua, **crítica** | carrega mais informação por caso que um sucesso binário |
| `tests_passed` | `builtin.field`, `type: binary` | reportada; sozinha não bloqueia com n < 50 |
| `iterations` | `builtin.field`, `type: ordinal`, `lower_is_better` | |

`usage` deve vir do gateway (tokens, tokens de cache, `cost_usd`): o runner usa o reportado em vez
de estimar (RUN-04), e campo ausente fica ausente, nunca zero.

### Trace

Cada tentativa recebe um contexto W3C novo (RUN-05): na variável de ambiente `TRACEPARENT` (e
`TRACESTATE`, quando houver) e também em `CaseRequest.trace_context`. Todas as tentativas de uma
run compartilham o `trace_id`; cada uma tem o seu span. Use o `TRACEPARENT` como pai do span raiz
da tarefa no Chronicle, para que o trace dela fique aninhado no caso. Se o CI que chama o
Magistrate já tem um `TRACEPARENT`, a run inteira entra no trace dele.

### Modos

O runner repassa em `CaseRequest.mode` o modo da run (RUN-06). O adapter declara o que suporta na
config da suíte, em `target.modes`; um modo pedido (`magistrate run --mode ...`) que o target não
declarou vira `live`, com aviso, e o `run.json` grava o modo efetivo.

| Modo | O que o Chronicle faz |
|---|---|
| `live` | chama os provedores de verdade |
| `replay` | serve tudo do event store; divergência é erro (sanidade A vs A, NF-1) |
| `hybrid` | serve da baseline o que não mudou e roda ao vivo a partir da primeira divergência (CH-2) |
| `fake` | sem LLM, para testes do próprio adapter |

Em `hybrid`, o request traz `baseline_trace_ref`, o `trace_ref` do mesmo caso e repetição na run
de baseline (ou o da menor repetição do caso, se a baseline teve menos repetições): é dele que o
Chronicle tira os eventos a reaproveitar. Caso sem trace na baseline chega sem
`baseline_trace_ref` e roda ao vivo. Enquanto o gateway não tiver o modo (CH-2), não declare
`hybrid` em `target.modes`: a run segue no modo da config, como a base.

Quem pede `hybrid` é o Magistrate: `magistrate run --baseline <run da base>` (e a Action, na head
do PR) pede `hybrid` sozinho quando há baseline. `hybrid` sem baseline roda em `live`. O
`run.json` da head grava `baseline_run_id` e, por caso, o `baseline_trace_ref` enviado; `compare` e
os relatórios marcam a comparação como híbrida e dizem quantos pares tinham trace da baseline.
Com CH-2 pronto, basta declarar `hybrid` em `target.modes`. A simulação do ganho está em
[`docs/stats.md`](stats.md#ganho-do-replay-híbrido) e a decisão na
[ADR-0011](adr/0011-hybrid-replay-comparison.md).

Para o PR do Chronicle não rodar a base a cada push (CI-04, [ADR-0012](adr/0012-cache-resume-and-budget.md)),
o `evals-harness` precisa de um workflow de `push` na `main`, sem filtro de caminhos, que rode a
mesma Action (ela publica o artefato `magistrate-baseline-<config>-<sha>`) e da permissão
`actions: read` no workflow do PR. O orçamento (`max-cost-usd`) só vale para o que o target reporta
em `usage.cost_usd` (RUN-04), o que o Chronicle já faz.

## CH-2: modo `hybrid` no LLM gateway

Extensão do record/replay do gateway (LG-2): para cada chamada, se o hash do request bate com o
evento correspondente da execução de `baseline_trace_ref`, devolve a resposta gravada; na primeira
divergência, passa a chamar o provedor ao vivo pelo resto da tarefa. Diferente do `replay`,
divergência não é erro. Tools não determinísticas (LG-6) seguem a mesma regra. Se o trace da
baseline não existe para o target (outro ambiente, por exemplo), o caso deve cair para `live`, não
falhar. A marcação de `hybrid` no relatório e a simulação do ganho de variância já estão no
Magistrate (change 10).

## CH-3: `trace_ref` com a URL da time-travel UI

Todo outcome deve trazer:

```json
"trace_ref": {"system": "chronicle", "id": "task_01JD...", "url": "http://localhost:3000/tasks/task_01JD..."}
```

O `id` é o `task_id` (o que o `TraceResolver` do Chronicle usa para buscar os eventos) e a `url`
abre a tarefa na time-travel UI. Os relatórios do Magistrate linkam a `url` em cada caso.

## CH-4: change `evals-harness` reescopada

No Chronicle, a change `evals-harness` vira "datasets + adapter + workflow de CI usando o
Magistrate":

- `evals/datasets/*.yaml`: tarefas sobre fixtures, com `input.fixture` em `dataset.refs` (o
  conteúdo da fixture entra no `dataset_hash`);
- o dataset pode ser versionado com `magistrate dataset add` (DS-05, DVC com remote S3, GCS ou
  local) e um recorte barato roda com `--tag`; nada muda no `evals-harness` nem nos contratos
  (ver [`docs/datasets.md`](datasets.md));
- `evals/magistrate.yaml`: a suíte, como em
  [`examples/chronicle/magistrate.yaml`](../examples/chronicle/magistrate.yaml), com
  `command: ["uv", "run", "chronicle", "eval-case"]`;
- o adapter `chronicle eval-case` (CH-1);
- testes de contrato do adapter (abaixo);
- o workflow de CI:

```yaml
name: Evals
on:
  pull_request:
    paths: ["packages/**", "evals/**"]
permissions:
  contents: read
  pull-requests: write
jobs:
  eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: thteixeirap/magistrate/action@<sha ou tag>
        with:
          config: evals/magistrate.yaml
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

Detalhes dos inputs e das permissões em [`github-action.md`](github-action.md). Com o repositório
do Magistrate privado, libere *Settings → Actions → General → Access* para repositórios do mesmo
dono (PRD §13).

### EV-3: rescore

O Chronicle repontua execuções já gravadas pelo `evals-harness` sem rodar os agentes de novo:
`magistrate rescore <run> --config evals/magistrate.yaml [--metrics ...]` gera uma run derivada
(`derived_from`), sem chamar o `chronicle eval-case`. Nada muda no protocolo do target nem em
`magistrate-contracts`. Detalhes em [`rescoring.md`](rescoring.md).

### RSC-03 e DS-07: resolver e importador

Dois plugins que o Chronicle implementa no próprio `evals/`, só com `magistrate-contracts`
(`contracts-v0.10.0`), registrados por entry point. A referência completa, que roda sem rede, é
[`examples/chronicle/fake_chronicle/plugins.py`](../examples/chronicle/fake_chronicle/plugins.py).

```python
from collections.abc import Mapping

from pydantic import JsonValue

from magistrate_contracts import (
    PluginContext,
    PluginParamError,
    RecordedExecution,
    TraceRef,
    Trajectory,
    TrajectoryStep,
)


class EventResolver:
    def __init__(self, store: str) -> None: ...

    async def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
        events = await self.fetch_events(trace_ref.id)  # o event store do Chronicle
        return Trajectory(trace_ref=trace_ref, steps=[to_step(e) for e in events])


class ResolverPlugin:
    def build(self, params: Mapping[str, JsonValue], context: PluginContext, /) -> EventResolver:
        if not isinstance(params.get("store"), str):
            raise PluginParamError("store", "missing required parameter")
        return EventResolver(params["store"])
```

```toml
[project.entry-points."magistrate.trace_resolvers"]
"chronicle.events" = "chronicle_evals.plugins:RESOLVER"

[project.entry-points."magistrate.importers"]
"chronicle.events" = "chronicle_evals.plugins:IMPORTER"
```

- **Resolver:** `resolve(trace_ref)` devolve a `Trajectory` (síncrono ou assíncrono); o Magistrate
  chama uma vez por `trace_ref` por run e valida que o `system` e o `id` batem. `aclose()`
  opcional. Na suíte: `trace_resolvers: {chronicle: {kind: chronicle.events, params: {...}}}`.
- **Passos estáveis:** o hash do request do juiz é a chave do `replay`. O Magistrate já deixa o
  `trace_ref` fora do prompt, mas ids que mudam a cada execução (`task_id`, timestamps) dentro dos
  passos quebram o `replay` de uma nova run com os mesmos passos: omita ou normalize no resolver.
- **Importador:** `executions()` devolve `RecordedExecution`s (`trace_ref`, `input`, `output` e,
  se souber, um `case_id`); `magistrate dataset import chronicle.events --param status=failed
  --out evals/datasets/regressions.jsonl` as transforma em casos (tag `imported`,
  `metadata.imported_from`). Os `--param` chegam como texto.
- **Juiz de trajetória:** rubrica com `include_trajectory: true` e a suíte com `trace_resolvers`
  (ver [`judge.md`](judge.md)); funciona também no `magistrate rescore` (EV-3).

## CH-5: licença

Apache-2.0, a mesma do Magistrate.

## Testes de contrato

Dos dois lados (PRD §7.4):

- **No Magistrate**, `tests/examples/test_chronicle.py` valida os pares gravados em
  [`examples/chronicle/contract/`](../examples/chronicle/contract/) contra os modelos e contra os
  JSON Schemas de [`schemas/`](../schemas/), e verifica que o `fake_chronicle` reproduz cada
  outcome gravado. `make chronicle-contract` regrava os pares.
- **No Chronicle**, valide o adapter contra o schema publicado, que tem
  `additionalProperties: false` e por isso pega erro de digitação (`mesurements`) que os modelos
  descartariam:

```python
import json
import os
import subprocess
from pathlib import Path

from jsonschema import Draft202012Validator
from magistrate_contracts import CaseRequest

# schemas/case-outcome.v1.schema.json e contract/*.json copiados da tag contracts-v0.10.0
SCHEMA = json.loads(Path("tests/contract/case-outcome.v1.schema.json").read_text())


def test_eval_case_speaks_the_protocol() -> None:
    raw = Path("tests/contract/live.request.json").read_bytes()
    request = CaseRequest.model_validate_json(raw)
    assert request.trace_context is not None
    completed = subprocess.run(
        ["uv", "run", "chronicle", "eval-case"],
        input=raw,
        capture_output=True,
        env={**os.environ, "TRACEPARENT": request.trace_context.traceparent},
        check=False,
    )
    assert completed.returncode == 0
    Draft202012Validator(SCHEMA).validate(json.loads(completed.stdout))
```

Os requests de `examples/chronicle/contract/` servem de entrada também para o Chronicle: são casos
do formato dele, em todos os modos, com e sem `trace_context` e `baseline_trace_ref`.

## Rodando a referência

```bash
cd examples/chronicle
uv run magistrate run --mode replay -o /tmp/base.json
FAKE_CHRONICLE_VARIANT=reviewer-regression uv run magistrate run --mode replay -o /tmp/head.json
uv run magistrate compare /tmp/base.json /tmp/head.json --fail-on-regression   # código 3
```

O juiz de trajetória e a importação (precisam do `uv sync` na raiz, que instala os plugins
`example.chronicle`):

```bash
uv run magistrate run -c magistrate.trajectory.yaml -o /tmp/traj.json   # grava os eventos em .fake-chronicle/
uv run magistrate rescore /tmp/traj.json -c magistrate.trajectory.yaml --metrics trajectory_quality
uv run magistrate dataset import example.chronicle --param store=.fake-chronicle/events \
  --param status=failed --out datasets/regressions.jsonl
```
