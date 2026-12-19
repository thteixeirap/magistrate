# Magistrate

CI de avaliações e regressão para agentes de IA: cada PR que muda um prompt, uma tool ou um modelo roda uma bateria de evals e recebe um comentário com o diff de qualidade, custo e latência, com intervalos de confiança e veredito estatístico.

Projeto irmão do [Chronicle](https://github.com/thteixeirap/chronicle): o Chronicle registra o que os agentes fazem; o Magistrate julga se uma mudança melhorou ou piorou o comportamento deles.

> **Status:** v0.1 em andamento. O desenvolvimento é guiado por specs com [OpenSpec](https://github.com/Fission-AI/OpenSpec).

- PRD: [`docs/PRD.md`](docs/PRD.md)
- Integração com o Chronicle: [`docs/PRD.md` §7](docs/PRD.md#7-integração-com-o-chronicle)
- Roadmap e changes: [`docs/PRD.md` §12](docs/PRD.md#12-roadmap--changes-do-openspec)
- Decisões de arquitetura: [`docs/adr/`](docs/adr/)

## Desenvolvimento

Pré-requisito: [uv](https://docs.astral.sh/uv/) (instala o Python 3.13 sozinho, se faltar). Nada de Docker, rede ou chaves de API para rodar os testes.

```bash
uv sync                       # cria .venv com os dois pacotes do workspace em modo editável
uv run pre-commit install     # hooks de formatação, lint e bloqueio de segredos
uv run magistrate --help      # a CLI
make check                    # formato, lint, mypy strict e testes (cobertura ≥ 85%)
```

`make` sem argumentos lista os alvos (`fmt`, `lint`, `typecheck`, `test`, `test-postgres`, `schemas`, `build`, `check`, `dashboard`, `dashboard-check`). O CI roda os mesmos alvos.

| Diretório | Distribuição | Import |
|---|---|---|
| `packages/contracts` | `magistrate-contracts` | `magistrate_contracts` |
| `packages/core` | `magistrate` | `magistrate` |
| `apps/api` | `magistrate-api` | `magistrate_api` |
| `apps/dashboard` | dashboard web (Next.js, fora do workspace uv) | — |

`magistrate-contracts` é a fronteira com o Chronicle: não importa o core, nunca importa o Chronicle e só tem dependências leves ([ADR-0001](docs/adr/0001-contracts-package-boundary.md)). O core e os contratos também não importam `magistrate-api` nem dependem de banco ou de servidor HTTP ([ADR-0014](docs/adr/0014-postgres-projection-and-api.md)).

## Contratos

`magistrate-contracts` (0.9.0) define os formatos públicos: `Case` (caso de dataset),
`SuiteConfig` (o `magistrate.yaml`), `CaseRequest` e `CaseOutcome` (o protocolo do target) e
`RunArtifact` (o `run.json`) e `Rubric` (a rubrica do juiz LLM) e `CalibrationSet` (rótulos humanos para calibrar o juiz), além de `classify_shell` e `classify_http`, que classificam a
resposta de um target. Só depende de `pydantic`.

- JSON Schemas e o OpenAPI do target HTTP em [`schemas/`](schemas/), gerados a partir dos
  modelos por `make schemas`; o `make check` falha se eles divergirem.
- Exemplos válidos em [`schemas/examples/`](schemas/examples/).
- Protocolo do target (shell e HTTP): [`docs/target-protocol.md`](docs/target-protocol.md).
- Integração com o Chronicle (adapter `chronicle eval-case`, modos, trace, CI):
  [`docs/chronicle-integration.md`](docs/chronicle-integration.md), com a referência em
  [`examples/chronicle/`](examples/chronicle/).
- Versionamento e compatibilidade: [ADR-0002](docs/adr/0002-contract-versioning.md).

Outro repositório depende só dos contratos por fonte git do uv, fixada por tag:

```toml
[tool.uv.sources]
magistrate-contracts = { git = "https://github.com/thteixeirap/magistrate", subdirectory = "packages/contracts", tag = "contracts-v0.10.0" }
```

## Datasets

`magistrate dataset validate` lê o `magistrate.yaml` (ou o arquivo de `--config`), carrega o
dataset com as mesmas regras do runner e imprime o número de casos e o `dataset_hash`; com
`--json`, imprime só um objeto JSON. Termina com código 1 e lista todos os problemas, cada um com
arquivo, linha, `id` do caso e campo, quando a config ou o dataset é inválido.

```bash
uv run magistrate dataset validate --config tests/datasets/data/reference/magistrate.yaml
```

- **Formatos:** `.jsonl` (um caso por linha, linhas em branco ignoradas) ou `.yaml`/`.yml` (uma
  lista de casos), em UTF-8. Cada caso segue o contrato `Case`, e o `id` é único no dataset.
- **YAML estrito:** só `true`/`false` são booleanos (`no`, `yes`, `on`, `off` continuam strings),
  datas continuam strings, e chaves duplicadas, tags explícitas (`!!binary`), âncoras e aliases
  são erros. Em JSON e YAML, `NaN` e infinito são rejeitados.
- **Arquivos referenciados:** `dataset.refs` lista os campos dos casos que são caminhos, relativos
  ao diretório da config (ex.: `refs: [input.fixture]`, ou `input.attachments[]` para uma lista).
  Os caminhos precisam existir e ficar dentro desse diretório. O caso chega ao target com o
  caminho como foi escrito.
- **`dataset_hash`:** SHA-256 dos casos e do conteúdo dos arquivos referenciados. Não muda com
  formatação, ordem, formato (JSONL ou YAML) ou local do checkout, nem com `__pycache__`,
  `.pytest_cache`, `.git` e afins dentro de um fixture. Muda com qualquer byte de um caso ou de um
  arquivo referenciado. Algoritmo em [ADR-0003](docs/adr/0003-dataset-hash.md). Como o hash é
  dos bytes, marque os fixtures com `-text` no `.gitattributes`.

## Executando uma suíte

`magistrate run` carrega a suíte, executa cada caso no target (função Python, comando shell ou
endpoint HTTP) e grava o `run.json`, por padrão em `.magistrate/runs/<run_id>/run.json`, ou no
arquivo de `--out`, que nunca é sobrescrito. O progresso e os avisos vão para a saída de erro; no
fim, o stdout mostra o resumo (com `--json`, só um objeto JSON).

O exemplo [`examples/simple-agent`](examples/simple-agent/) é um agente determinístico, sem LLM,
com 50 casos e uma config para cada transporte:

```bash
cd examples/simple-agent
uv run magistrate run -c magistrate.python.yaml    # função async em processo
uv run magistrate run -c magistrate.shell.yaml     # python -m simple_agent, protocolo shell

# Falhas transitórias injetadas na primeira tentativa de 30% dos casos, para ver os retries
mkdir -p /tmp/flaky && SIMPLE_AGENT_FLAKY_DIR=/tmp/flaky SIMPLE_AGENT_FLAKY_RATE=0.3 \
  uv run magistrate run -c magistrate.shell.yaml
```

- **Política de execução** (`run` no `magistrate.yaml`): `concurrency` (padrão 4),
  `repetitions` (1), `timeout_s` por tentativa (60), `retries` após falha de infraestrutura (2) e
  `rate_limit_per_s` opcional e `max_cost_usd` opcional (ver [Cache, retomada e orçamento](#cache-retomada-e-orçamento)).
- **Falhas:** exit diferente de 0, HTTP 408/429/5xx, falha de conexão, timeout ou exceção no
  target Python são repetidos com backoff exponencial e jitter; resposta fora do protocolo não é.
  Um caso que falhou em todas as tentativas fica no `run.json` com `infra_error`, e a run
  continua. Regras completas em [ADR-0004](docs/adr/0004-runner-execution-model.md) e no
  [protocolo do target](docs/target-protocol.md#como-o-runner-executa-o-target).
- **Segredos:** `${NOME}` em `target.env` e `target.headers` vem do ambiente e nunca é gravado.
- **Métricas:** depois de todos os casos, o runner calcula os scores; o resumo mostra média, `n`
  e erros de scoring por métrica (ver [Métricas](#métricas)).
- **Códigos de saída:** 0 com o `run.json` gravado (mesmo com casos falhos), 1 quando a config,
  o dataset, uma métrica, o target ou o journal de `--resume` não podem ser usados, 2 em erro de
  uso, 4 quando o orçamento de custo estoura, 130 no Ctrl-C (os processos do target são
  encerrados e nada é gravado; o journal fica para `--resume`).

### Cache, retomada e orçamento

```bash
# Cache de respostas: a versão do agente é obrigatória (sem ela, mudar o agente reaproveitaria
# respostas velhas). Pares iguais não chamam o target; o run.json marca `cached: true`.
magistrate run --cache --target-version "$(git rev-parse HEAD)"

# Orçamento: o menor entre run.max_cost_usd e --max-cost-usd. Estourou, código 4, sem run.json.
magistrate run --max-cost-usd 1.50

# Retomada (Ctrl-C ou orçamento): o mesmo comando, mais o run_id impresso na saída de erro.
magistrate run --max-cost-usd 3 --resume 01JDX3M4Q8Z5K7N2P9R6T0VWYB
```

Toda run grava `.magistrate/runs/<run_id>/journal.jsonl` e o apaga quando o `run.json` é gravado;
a retomada exige a mesma suíte, o mesmo modo, a mesma baseline e a mesma versão do target. O gasto
conta só o `cost_usd` reportado pelos pares executados (cache e journal não contam) e pode passar
do teto pelo custo dos pares em andamento. O orçamento é por invocação: uma retomada começa com o
teto cheio, sem descontar o que a invocação anterior gastou. O cache fica em `.magistrate/cache/` (`--cache-dir`);
trocar a chave de API não o invalida. Decisões na [ADR-0012](docs/adr/0012-cache-resume-and-budget.md).

## Métricas

Cada métrica da suíte dá um score por caso e repetição; o `run.json` grava os scores, a
definição resolvida de cada métrica (`kind`, `type`, `direction`, `critical`) e os agregados
(`n` e média por caso). As embutidas comparam o output com o `expected` ou com um valor
(`builtin.exact_match`, `contains`, `regex`, `json_schema`, `similarity`), leem medições
reportadas pelo target (`builtin.field`) ou medem a execução (`builtin.cost`, `latency`,
`no_error`). Métricas de terceiros entram por entry points do grupo `magistrate.metrics`, com o
decorador `@metric` ou com parâmetros validados; [`examples/metric-plugin`](examples/metric-plugin/)
é um plugin completo.

```bash
uv run magistrate metrics list          # kinds disponíveis, tipos, padrões e pacote de origem
```

- **Validação antes da run:** `kind` desconhecido, parâmetro inválido, regex ou JSON Schema
  malformado terminam o `magistrate run` com código 1 antes do primeiro caso.
- **Nulo não é zero:** caso sem `expected`, medição não reportada ou erro de infraestrutura dão
  score nulo, que fica fora da comparação; campo ausente no output dá 0.
- **Erros de scoring:** uma exceção num scorer deixa só aquele score nulo, fica em
  `score_errors` do caso e gera um aviso; a run continua.

Referência de cada métrica e guia de plugin em [`docs/metrics.md`](docs/metrics.md); regras em
[ADR-0005](docs/adr/0005-metric-model.md).

### Juiz LLM

`builtin.judge` avalia o output com um LLM a partir de uma rubrica em YAML (contrato `Rubric`).
O juiz responde por uma ferramenta forçada (`{score, rationale}`), validada pela escala; o
`run.json` grava provider, modelo, parâmetros, hash da rubrica e versão do prompt, e a
justificativa de cada par. Três modos: `live` chama o provider (`anthropic`, sobre HTTP, sem SDK)
e grava as respostas; `replay` responde das gravações, por hash do request, sem rede nem chave;
`fake` responde por script ou com um score determinístico. `--judge-mode` troca o modo sem mudar
a config:

```bash
uv run magistrate run -c examples/simple-agent/magistrate.judge.yaml   # replay, offline
uv run magistrate run -c magistrate.yaml --judge-mode fake            # sem rede, sem custo
```

Guia completo em [`docs/judge.md`](docs/judge.md); decisões em
[ADR-0006](docs/adr/0006-llm-judge.md).

Dois comandos reusam uma métrica `builtin.judge` da config. `magistrate judge pairwise` compara
duas runs gravadas com o juiz em A vs B, com troca de posição, e dá vitórias, empates, derrotas,
consistência e um veredito com IC. `magistrate judge calibrate` mede a concordância do juiz com
rótulos humanos (kappa ponderado, kappa, Spearman) e falha abaixo de `--min-kappa` (padrão 0,6, a
meta da §11 do PRD). Os rótulos da demo são de demonstração, não de uma pessoa:

```bash
uv run magistrate judge pairwise base.json head.json -c magistrate.yaml --metric quality
uv run magistrate judge calibrate -c examples/simple-agent/magistrate.judge.yaml \
  --metric tool_choice --labels examples/simple-agent/calibration/tool-choice.yaml
```

Decisões na [ADR-0016](docs/adr/0016-pairwise-judge-and-calibration.md).

## Comparando duas runs

`magistrate compare <base> <head>` compara duas runs caso a caso e dá um veredito por métrica:
`improved`, `regressed` ou `inconclusive`. Métrica binária usa McNemar exato com o IC de
Newcombe; contínua e ordinal, bootstrap BCa pareado que reamostra casos. Todo `inconclusive` vem
com o efeito mínimo detectável (MDE) e o n necessário para o `min_effect`. Cada run é um
`run.json`, o seu diretório ou um `run_id` de `.magistrate/runs/`; a seção `stats` vem de
`--config` (ou dos padrões, com seed 0):

```bash
uv run magistrate run -c examples/simple-agent/magistrate.python.yaml -o base.json
uv run magistrate run -c examples/simple-agent/magistrate.python.yaml -o head.json
uv run magistrate compare base.json head.json            # tabela
uv run magistrate compare base.json head.json --json     # um objeto JSON
```

O `run.json` também passa a ter o IC 95% da média de cada métrica em `aggregates`. Como ler a
comparação em [`docs/stats.md`](docs/stats.md); método e calibração (falso positivo e poder
simulados em n=30 e n=200) na [ADR-0007](docs/adr/0007-paired-comparison-stats.md).

## A/B de variantes e planejamento

`magistrate ab a=<run> b=<run> c=<run>` compara N variantes (uma run gravada por variante, da
mesma suíte) par a par, com correção de Holm-Bonferroni por métrica, e elege a vencedora na
métrica de decisão (`--metric`). `magistrate estimate <run>... --effect 0.05` diz quantos casos
detectam o efeito com o poder pedido (`--power`, `--variants`) e quanto uma run desse tamanho
custa. Os dois têm `--json`. Uso e leitura em [`docs/stats.md`](docs/stats.md); decisões na
[ADR-0017](docs/adr/0017-multi-variant-ab-and-power.md).

## Relatórios

`magistrate report <run> --format md|html` gera o relatório de uma run: métricas com IC, custo,
duração e os casos, cada um com o `trace_ref` linkado (a time-travel UI do Chronicle, quando o
target devolve a `url`). Com `--base <run>` entra a tabela de comparação. O Markdown é feito para
o comentário do PR (`--max-cases` limita a lista, problemas primeiro); com `--base`, ele também
lista os casos que mais regrediram, com o diff do output (`--max-regressions`, padrão 5); o HTML é um arquivo único,
sem script nem recurso externo. O `run.json` é gravado uma vez e fica somente leitura.

```bash
uv run magistrate report head.json -f md --base base.json          # no stdout
uv run magistrate report head.json -f html -o report.html
```

Detalhes em [`docs/reports.md`](docs/reports.md) e na [ADR-0008](docs/adr/0008-run-artifact-and-reports.md).

## Histórico e API (Postgres)

O pacote `magistrate-api` projeta as runs num Postgres (uma projeção que se reconstrói do zero a
partir dos `run.json`) e as serve por uma API HTTP para o dashboard:

```bash
uv run magistrate-api migrate --database-url postgresql://magistrate:magistrate@localhost/magistrate
uv run magistrate-api sync --artifacts .magistrate/runs     # projeta as runs que faltam
uv run magistrate-api serve                                  # http://127.0.0.1:8000
```

Passo a passo, endpoints e `rebuild` em [`docs/api.md`](docs/api.md); decisões na
[ADR-0014](docs/adr/0014-postgres-projection-and-api.md).

## Dashboard

O `apps/dashboard` (Next.js) mostra qualidade, custo e latência de cada suíte por versão ao longo
do tempo, compara duas runs quaisquer e leva do caso ao `trace_ref` (no Chronicle, a tarefa na
time-travel UI):

```bash
uv run magistrate-api serve      # a API em :8000
cd apps/dashboard && npm ci && npm run dev    # http://localhost:3100
```

Rotas, variáveis e CORS em [`docs/dashboard.md`](docs/dashboard.md); decisões na
[ADR-0015](docs/adr/0015-dashboard.md).

## Rescore

`magistrate rescore <run>` pontua de novo os outputs gravados de uma run com métricas novas ou
alteradas, sem chamar o target, e grava uma run derivada (`derived_from` aponta para a origem).
Exige a mesma suíte e o mesmo `dataset_hash`.

```bash
uv run magistrate rescore base.json --metrics quality --judge-mode replay
```

Detalhes em [`docs/rescoring.md`](docs/rescoring.md).

## Trajetórias e importação de execuções

Um juiz pode avaliar o caminho que o agente percorreu, não só o output final: a rubrica ganha
`include_trajectory: true` e a suíte ganha `trace_resolvers` (um resolver por `trace_ref.system`,
o embutido `builtin.directory` lê `<dir>/<id>.json` em `trajectory.v1`, ou um plugin por entry
point). Funciona em `run` e em `rescore`. No outro sentido,
`magistrate dataset import <kind> --out datasets/regressoes.jsonl` transforma execuções gravadas
num sistema externo em casos de regressão, sem duplicar ao repetir. Detalhes em
[`docs/judge.md`](docs/judge.md), [`docs/datasets.md`](docs/datasets.md) e
[ADR-0018](docs/adr/0018-trajectories-and-run-import-plugins.md); a referência do Chronicle está
em [`examples/chronicle/`](examples/chronicle/) (`magistrate.trajectory.yaml`).

## Versionar e recortar o dataset

`magistrate dataset add|push|pull|diff` versiona o dataset com o DVC (instalado à parte, no
`PATH`), e `--tag` e `dataset.sample` rodam só um recorte dos casos, de forma determinística. O
`dataset_hash` passa a cobrir só o recorte avaliado.

```bash
uv run magistrate dataset add && uv run magistrate dataset push
uv run magistrate run --tag smoke
```

Detalhes em [`docs/datasets.md`](docs/datasets.md) e na
[ADR-0013](docs/adr/0013-dataset-versioning-and-selection.md).

## Gate no PR (GitHub Action)

A Action em [`action/`](action/) roda a suíte no commit base e no head do PR, comenta a tabela de
comparação no PR (um comentário por suíte, atualizado a cada push) e falha o check quando uma
métrica crítica tem veredito `regressed`:

```yaml
on:
  pull_request:
    paths: ["prompts/**", "tools/**", "evals/**"]
permissions: { contents: read, pull-requests: write }
jobs:
  eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: thteixeirap/magistrate/action@<sha ou tag>
        with:
          config: evals/magistrate.yaml
```

Um workflow de `push` na `main` com a mesma Action publica a run da `main` como artefato
(`magistrate-baseline-<config>-<sha>`) e os PRs a reaproveitam em vez de rodar a base (precisa de
`actions: read`); o input `max-cost-usd` limita o custo da execução inteira.

Este repositório usa a Action no próprio `examples/simple-agent`
([workflow](.github/workflows/magistrate.yml)). Inputs, outputs, forks e repositórios privados em
[`docs/github-action.md`](docs/github-action.md); decisões na [ADR-0009](docs/adr/0009-github-action.md).

## Fluxo de trabalho

```text
/opsx:explore            # fechar as questões em aberto do PRD (§13)
/opsx:propose <change>   # uma change por linha do roadmap (§12)
/opsx:apply
/opsx:archive
```
