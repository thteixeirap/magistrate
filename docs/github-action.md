# GitHub Action

A Action em [`action/`](../action/) é o gate no PR (UC-3): roda a suíte no commit base do PR e no
head, comenta a comparação no PR (um comentário por suíte, editado a cada push) e falha o check
quando uma métrica crítica tem veredito `regressed`. Ela só chama a CLI: o que ela faz é o mesmo
`magistrate run`, `compare` e `report` que se roda localmente.

```yaml
name: Evals
on:
  pull_request:
    paths: ["prompts/**", "tools/**", "evals/**"]   # CI-01: o que pode mudar o resultado
permissions:
  contents: read
  pull-requests: write                             # o comentário
jobs:
  eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: thteixeirap/magistrate/action@<sha ou tag>
        with:
          config: evals/magistrate.yaml
          judge-mode: replay
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}   # só se a suíte tiver juiz em live
```

O próprio repositório usa a Action no [`examples/simple-agent`](../examples/simple-agent/), em
[`.github/workflows/magistrate.yml`](../.github/workflows/magistrate.yml).

## Inputs

| Input | Padrão | Faz |
|---|---|---|
| `config` | obrigatório | Config da suíte, relativa à raiz do repositório. |
| `base-sha` | base do PR | Commit com que comparar. Fora de `pull_request`, obrigatório. |
| `judge-mode` | (o da config) | `live`, `replay` ou `fake`, repassado a `magistrate run --judge-mode`. |
| `max-cases` | `20` | Casos listados no comentário, problemas primeiro; o HTML lista todos. |
| `comment` | `true` | Comentar no PR. |
| `fail-on-regression` | `true` | Falhar o check quando uma métrica crítica regride. |
| `hybrid` | `true` | Rodar o head com `--baseline` apontando para a run da base: um target que declara `hybrid` reaproveita os traces da base; os demais ignoram a baseline. `false` roda o head sem baseline. |
| `max-cost-usd` | (sem teto) | Orçamento da execução inteira, em USD (base e head; uma base reaproveitada custa zero). Estourado, o step falha com a mensagem do orçamento, sem comparar nem comentar. Vale o menor entre ele e `run.max_cost_usd`. |
| `reuse-baseline` | `true` | Num PR, usar a baseline que a `main` publicou para o commit base em vez de rodar a base. `false` sempre roda a base. |
| `github-token` | `github.token` | Token do comentário e da busca da baseline. |
| `comment-author` | `github-actions[bot]` | Login do token acima; só o comentário dele é editado. Mude junto com `github-token`. |
| `artifact-name` | `magistrate-<job>-<config>` | Nome do artefato; dê um por job numa matriz. |

## Outputs

| Output | Valor |
|---|---|
| `verdict` | `passed`, `regressed` ou `no-base` (a config não existe no commit base e não há baseline); `published` num `push`; `budget-exceeded` quando o orçamento estourou. |
| `report-md` | Caminho do Markdown (o corpo do comentário). |
| `report-html` | Caminho do relatório HTML. |
| `comparison` | Caminho do JSON de `magistrate compare` (vazio com `no-base`). |

## O que acontece

1. Instala a CLI do repositório da Action, com as versões do `uv.lock`, num ambiente fora do
   `PATH` (os targets continuam com o `python` e as ferramentas do runner).
2. Faz checkout do commit base num worktree e roda `magistrate run` nele, com a config do mesmo
   caminho; depois roda no workspace, com `--baseline` apontando para a run da base (input `hybrid`). Cada `run.json` grava o commit e a branch (`git`); o head é o commit do PR, não o merge sintético do checkout.
3. `magistrate compare --fail-on-regression` dá o veredito; `magistrate report` gera o Markdown
   (com `--max-cases`) e o HTML.
4. Escreve o Markdown no resumo do job, cria ou edita o comentário no PR e publica o artefato
   `magistrate-<job>-<config>` (os dois `run.json`, `comparison.json`, o Markdown e o HTML).
5. O último step falha se uma métrica crítica regrediu (código 3 do `compare`) ou se a suíte não
   pôde rodar.

Reprova: `regressed` numa métrica marcada `critical: true` na base **ou** na head (o PR não desliga o gate tirando a flag), ou uma métrica crítica na base que a head não deixa comparar (removida, renomeada, com tipo trocado). `inconclusive` mostra o MDE e o n
necessário no comentário e não bloqueia; métrica não crítica que regride aparece na tabela.

Com `hybrid`, a head roda no modo `hybrid` contra a base quando o target o declara (RUN-11, [ADR-0011](adr/0011-hybrid-replay-comparison.md)), e o comentário marca a comparação como híbrida.

## Baseline da `main` (CI-04)

Sem baseline publicada, a base é reexecutada a cada push do PR e a suíte roda duas vezes. Para
evitar isso, rode a Action também num `push` na `main`:

```yaml
on:
  push:
    branches: [main]        # sem filtro de caminhos: todo commit da main precisa de baseline
  pull_request:
    paths: ["prompts/**", "tools/**", "evals/**"]
permissions: { contents: read, pull-requests: write, actions: read }
```

Num `push` (sem `base-sha`), a Action roda a suíte só no workspace, sem comparar nem comentar, e
publica o `run.json` como artefato `magistrate-baseline-<config>-<sha>` (`<config>` normalizado
como no nome padrão de `artifact-name`; com o input `judge-mode` preenchido o nome vira
`magistrate-baseline-<config>-<judge-mode>-<sha>`, para que uma baseline feita com outro modo de
juiz nunca seja reaproveitada). Num PR, antes de rodar, ela procura o artefato do
**commit base** (`magistrate github fetch-run`, que precisa de `actions: read`): se existe e é
válido, é a run da base e a base não é executada; senão (sem artefato, expirado, sem permissão, de
outro commit) ela avisa no log e roda a base como antes. Só o commit exato conta: a base de um PR é
um commit da `main`, e a baseline de outro compararia contra um agente diferente. Só valem
artefatos de execuções deste repositório (nunca de um fork), do commit base e da branch base do PR
(`fetch-run --branch`). Os artefatos
expiram (90 dias por padrão); depois disso o PR volta a rodar a base.

## Orçamento de custo (CI-05)

`max-cost-usd` limita o custo da execução inteira: a base recebe o teto, o head recebe o teto menos
o que a base gastou (zero com a baseline reaproveitada). O custo é o `usage.cost_usd` que o target
reporta (o juiz LLM não entra). Ao estourar, a run para, o step `Gate` falha com "the cost budget
was exceeded" e nenhum comentário é publicado; os artefatos já produzidos continuam publicados. O
estouro pode passar do teto pelo custo dos pares em andamento (o custo só é conhecido quando o
target responde). O teto vale por invocação: ao retomar uma run parada (`--resume`) o teto recomeça
cheio para aquela invocação. Veja [ADR-0012](adr/0012-cache-resume-and-budget.md).

## Permissões, forks e repositórios privados

- O comentário precisa de `pull-requests: write`. Num PR de fork o `GITHUB_TOKEN` é somente
  leitura: o comentário vira um aviso no log, e o check, o resumo do job e os artefatos continuam.
- Só é editado o comentário que tem o marcador da suíte **e** foi escrito pelo
  `github-actions[bot]`; um comentário de outra pessoa com o marcador não é tocado.
- Action num repositório privado só pode ser usada por outro repositório com acesso liberado em
  *Settings → Actions → General → Access* do repositório do Magistrate. Alternativa: instalar a
  CLI por git e chamar `magistrate run`, `compare` e `report` direto.
- Targets: shell e HTTP funcionam como localmente. Um target Python em processo
  (`kind: python`) precisa que o pacote dele esteja no ambiente da CLI, o que a Action ainda não
  faz; use o target shell.

## A CLI por trás

| Comando | Papel |
|---|---|
| `magistrate run --commit <sha> --branch <nome> --pr <n>` | Grava de onde veio a run no `git` do `run.json`. |
| `magistrate compare <base> <head> --fail-on-regression` | Termina com 3 quando uma métrica crítica regride ou some; o JSON tem `critical_regressions` e `critical_uncompared`. |
| `magistrate github comment --body-file <md> --key <chave>` | Cria ou edita o comentário da chave no PR. Lê `GITHUB_TOKEN`, `GITHUB_REPOSITORY`, `GITHUB_API_URL` e o número do PR de `--pr` ou de `GITHUB_EVENT_PATH`. |

Decisões em [ADR-0009](adr/0009-github-action.md).
