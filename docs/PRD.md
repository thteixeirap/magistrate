# PRD — Magistrate: CI de avaliações e regressão para agentes de IA

> **Status:** rascunho v0.2 (decisões do explore incorporadas — ver §14) · **Data:** 2026-11-25
> **Uso:** este documento é a fonte para gerar as changes do OpenSpec. Cada linha da [seção 12](#12-roadmap--changes-do-openspec) vira um `/opsx:propose`.
> **Projeto irmão:** [Chronicle](https://github.com/thteixeirap/chronicle), o orquestrador multiagente com event sourcing. O Magistrate é o motor dos evals do Chronicle (Chronicle PRD §7.11). Ver [seção 7](#7-integração-com-o-chronicle).

---

## 1. Visão geral

**Magistrate** é um "CI para agentes": cada PR que altera um prompt, uma tool ou um modelo roda uma bateria de avaliações e recebe no próprio PR um comentário com o diff de qualidade, custo e latência, com significância estatística.

O nome conversa com o Chronicle: o **Chronicle registra** tudo o que os agentes fazem; o **Magistrate julga** se uma mudança melhorou ou piorou o comportamento deles.

**Problema.** Mudar um prompt hoje é deploy às cegas. Times testam com 3 ou 4 exemplos manuais, não sabem se a melhora é real ou ruído, e regressões em casos raros só aparecem em produção. Custo e latência mudam junto com a qualidade, mas ninguém mede os três lado a lado.

**Proposta de valor.**

- Datasets versionados e reprodutíveis: a mesma versão de dataset e de sistema sempre gera o mesmo relatório (salvo o não determinismo do LLM, que é medido).
- Métricas determinísticas e LLM-as-judge no mesmo relatório.
- Comparação entre versões com bootstrap pareado e intervalos de confiança: o PR diz se a diferença é estatisticamente real.
- Agnóstico de framework: qualquer sistema que seja `input -> output` pode ser avaliado, via Python, HTTP ou shell.
- Integração de primeira classe com o Chronicle, sem acoplamento: o contrato entre os dois é um pacote de schemas versionado.

### 1.1 Por que o projeto existe

É um projeto de portfólio **propositalmente overengineered**, mas com **cada decisão justificada em ADR**. Complementa o Chronicle (sistemas distribuídos) com outro conjunto de competências:

| Área | Conceitos demonstrados |
|---|---|
| Estatística aplicada | Bootstrap pareado, intervalos de confiança, correção para múltiplas comparações, análise de poder, concordância inter-avaliadores |
| IA aplicada | LLM-as-judge, rubricas, vieses do juiz, evals offline, re-scoring, fuzzing de prompt injection |
| MLOps | Datasets versionados (DVC), artefatos imutáveis, reprodutibilidade, gates de qualidade no CI |
| Engenharia | Ports & adapters, sistema de plugins, contratos versionados, property-based testing, GitHub Actions |

## 2. Objetivos e não-objetivos

**Objetivos**

1. Detectar regressões de qualidade antes do merge, com um sinal confiável (IC 95%) e não só uma média.
2. Dar visibilidade de custo (USD) e latência (p50/p95) por versão, junto com a qualidade.
3. Ser plugável: qualquer agente, qualquer provider de LLM, qualquer métrica customizada via plugin.
4. Rodar localmente (CLI) e no CI (GitHub Action) com a mesma configuração.
5. Ser o motor de evals do Chronicle (EV-1 a EV-4 do PRD do Chronicle).

**Não-objetivos**

- Não é uma plataforma de observabilidade de produção (tracing online, alertas). Foco em avaliação offline, pré-merge.
- Não é um framework de agentes. Não orquestra nem treina nada.
- Não faz fine-tuning nem otimização automática de prompts (pode virar uma fase futura).
- Não é SaaS multi-tenant: um deploy por time ou repositório.
- Não substitui avaliação humana; o LLM-as-judge é calibrado contra ela, não a elimina.
- Não conhece o domínio do Chronicle (eventos, sagas, workspace). Tudo o que é específico do Chronicle vive no adapter, no repositório do Chronicle.

## 3. Personas e casos de uso

| Persona | Quer | Usa |
|---|---|---|
| Engenheiro de IA | Saber se a mudança no prompt melhorou ou piorou, antes do merge | CLI local + comentário no PR |
| Revisor do PR | Aprovar com base em números, não em impressão | Comentário no PR + link para o relatório |
| Tech lead | Acompanhar a evolução de qualidade e custo ao longo das versões | Dashboard |
| Curador de dados | Adicionar casos novos (bugs de produção viram casos de teste) | CLI de dataset + DVC |

**Casos de uso principais**

1. **UC-1 Rodar eval localmente:** `magistrate run` executa a suíte contra a versão atual e mostra o relatório no terminal.
2. **UC-2 Comparar duas versões:** `magistrate compare base..head` gera o diff de métricas com IC e veredito (melhorou, piorou, inconclusivo).
3. **UC-3 Gate no PR:** a GitHub Action roda a suíte, comenta o diff no PR e falha o check se uma métrica crítica regredir.
4. **UC-4 Teste A/B de prompts:** comparar N variantes de prompt no mesmo dataset e eleger a melhor com significância.
5. **UC-5 Versionar dataset:** adicionar casos, publicar uma nova versão e saber exatamente qual versão gerou cada resultado.
6. **UC-6 Re-scoring:** reavaliar outputs já gravados com uma rubrica nova, sem reexecutar o agente.
7. **UC-7 Testes adversariais:** rodar fuzzing de prompt injection e testes baseados em propriedades nas tools.
8. **UC-8 Evals do Chronicle:** o CI do Chronicle roda o dataset de tarefas sobre fixtures e compara com a baseline da `main` (Chronicle EV-4).

## 4. Glossário

| Termo | Significado |
|---|---|
| **Suíte** | Conjunto de dataset, target, métricas e configuração estatística, declarado em `magistrate.yaml`. |
| **Caso** | Uma entrada do dataset: `id` estável, `input`, `expected` opcional, `tags`, `metadata`. |
| **Target** | O sistema sob teste. Recebe o `input` de um caso e devolve um `CaseOutcome`. |
| **CaseOutcome** | Resposta do target: output, uso (tokens, custo), medições brutas e `trace_ref`. Definido em `magistrate-contracts`. |
| **Run** | Uma execução da suíte. Gera um `run.json` imutável. |
| **Scorer** | Métrica determinística ou juiz LLM que transforma um outcome em score. |
| **Veredito** | Resultado da comparação de uma métrica entre duas runs: `improved`, `regressed` ou `inconclusive`. |
| **Rescore** | Nova run derivada de outra, aplicando scorers novos aos outputs gravados, sem chamar o target. |
| **trace_ref** | Ponteiro opcional para a execução no sistema de origem (ex.: o `task_id` do Chronicle e o link da time-travel UI). |

## 5. Requisitos funcionais

Cada módulo vira uma *capability* no OpenSpec (`openspec/specs/<módulo>/spec.md`), e cada ID vira um `### Requirement`. Prioridade: **P0** = MVP, **P1** = versão completa, **P2** = extras de overengineering. Requisitos marcados com **[C]** existem para viabilizar a integração com o Chronicle.

### 5.1 Contratos (`contracts`)

| ID | Requisito | Prioridade |
|---|---|---|
| CT-01 | Os modelos públicos (caso, config, `CaseOutcome`, `run.json`) DEVEM viver no pacote `magistrate-contracts`, só com Pydantic, sem outras dependências pesadas. | P0 **[C]** |
| CT-02 | Cada contrato DEVE exportar JSON Schema versionado (`schema_version`), commitado em `schemas/` e verificado no CI contra os modelos. | P0 **[C]** |
| CT-03 | Mudanças incompatíveis DEVEM incrementar a versão maior do schema; leitores DEVEM aceitar a versão anterior por pelo menos uma versão (upcast). | P1 |
| CT-04 | O protocolo de target DEVE ter dois transportes com o mesmo payload: **shell** (`CaseRequest` em JSON no stdin, `CaseOutcome` em JSON no stdout) e **HTTP** (`POST /v1/cases:run`, especificado em OpenAPI). | P0 **[C]** |
| CT-05 | O `CaseRequest` DEVE conter o caso, o modo de execução, o contexto de trace e, quando houver, o `baseline_trace_ref` do mesmo caso na run de baseline. | P0 **[C]** |
| CT-06 | No transporte shell, exit code 0 significa caso executado (mesmo que o agente tenha falhado, registrado em `error`); exit code diferente de 0 significa falha de infraestrutura, elegível a retry. | P0 **[C]** |

### 5.2 Datasets (`datasets`)

| ID | Requisito | Prioridade |
|---|---|---|
| DS-01 | O sistema DEVE carregar datasets em JSONL (um caso por linha) ou YAML (lista de casos), validados pelo contrato. | P0 **[C]** |
| DS-02 | Cada caso DEVE ter `id` estável, `input`, `expected` opcional, `tags` e `metadata`. | P0 |
| DS-03 | O sistema DEVE calcular um hash de conteúdo do dataset e gravá-lo em todo resultado. | P0 |
| DS-04 | Casos PODEM referenciar arquivos externos (ex.: fixtures) por caminho relativo; o hash do dataset DEVE incluir o conteúdo referenciado. | P0 **[C]** |
| DS-05 | Datasets DEVEM ser versionados com DVC, com remote configurável (S3, GCS ou local). | P1 |
| DS-06 | O sistema DEVE permitir filtrar casos por tag e fazer amostragem estratificada. | P1 |
| DS-07 | O sistema DEVE importar execuções gravadas de um sistema externo (via plugin) como casos de regressão. | P2 **[C]** |

### 5.3 Runner (`runner`)

| ID | Requisito | Prioridade |
|---|---|---|
| RUN-01 | O runner DEVE executar um *target* (função Python, comando shell ou endpoint HTTP) para cada caso. | P0 |
| RUN-02 | O runner DEVE executar casos em paralelo com concorrência configurável e rate limit por provider. | P0 |
| RUN-03 | O runner DEVE registrar por caso: output, latência, tokens de entrada e saída, custo em USD e erros. | P0 |
| RUN-04 | Quando o target reportar o próprio uso (tokens, tokens de cache, custo) e medições brutas (ex.: iterações), o runner DEVE usar os valores reportados em vez de estimar. | P0 **[C]** |
| RUN-05 | O target DEVE receber o contexto W3C de trace (header `traceparent` no HTTP, variável `TRACEPARENT` no shell), para que o trace do sistema avaliado fique aninhado no span do caso. | P1 **[C]** |
| RUN-06 | O runner DEVE repassar ao target um modo de execução (`live`, `replay`, `hybrid`, `fake`) quando o target declarar suporte. Em `hybrid`, o target reaproveita o que não mudou em relação à baseline (ver RUN-11). | P1 **[C]** |
| RUN-07 | O runner DEVE aplicar timeout e retries com backoff exponencial e jitter. | P0 |
| RUN-08 | O runner DEVE suportar N repetições por caso para medir não determinismo. | P1 |
| RUN-09 | O runner DEVE ter cache de respostas por hash de (target, versão, input) para reexecuções baratas. | P1 |
| RUN-10 | O runner DEVE retomar uma execução interrompida sem refazer casos concluídos. | P1 |
| RUN-11 | **Redução de variância por replay:** ao comparar com uma baseline, o runner DEVE enviar em cada `CaseRequest` o `baseline_trace_ref` do caso, para que um target com modo `hybrid` reproduza as partes inalteradas da execução e só reexecute o que a mudança afeta. A run DEVE registrar o modo usado, e o relatório DEVE indicar quando a comparação foi feita em `hybrid`. | P1 **[C]** |

### 5.4 Métricas determinísticas (`metrics`)

| ID | Requisito | Prioridade |
|---|---|---|
| MET-01 | O sistema DEVE oferecer métricas embutidas: exact match, contains, regex, validação de JSON Schema, similaridade (ROUGE ou embeddings). | P0 |
| MET-02 | O sistema DEVE oferecer a métrica `builtin.field`, que lê um valor numérico reportado pelo target (ex.: `tests_passed`, `reviewer_score`, `iterations`). | P0 **[C]** |
| MET-03 | Métricas customizadas DEVEM ser registráveis via plugin (entry points Python). | P0 |
| MET-04 | Cada métrica DEVE declarar tipo (binária, contínua, ordinal), direção (maior é melhor ou pior) e se é crítica para o gate. | P0 |
| MET-05 | O sistema DEVE oferecer métricas de tool calling: tool correta, argumentos corretos, número de passos. | P1 |

### 5.5 LLM-as-judge (`judge`)

| ID | Requisito | Prioridade |
|---|---|---|
| JDG-01 | O sistema DEVE avaliar outputs com um LLM juiz a partir de rubricas declaradas em YAML. | P0 |
| JDG-02 | O juiz DEVE retornar saída estruturada (score + justificativa) validada por schema. | P0 |
| JDG-03 | O provider e o modelo do juiz DEVEM ser fixados e versionados no resultado. | P0 |
| JDG-04 | O cliente do juiz DEVE ter os modos `live`, `replay` (respostas gravadas, casando por hash do request) e `fake` (scriptado para testes), espelhando o LLM gateway do Chronicle. | P0 |
| JDG-05 | O sistema DEVE suportar avaliação pontual (score) e pareada (A vs B), com troca de posição para reduzir viés. | P1 |
| JDG-06 | O sistema DEVE medir a concordância do juiz com rótulos humanos (Cohen's kappa ou Spearman). | P1 |

### 5.6 Estatística (`stats`)

| ID | Requisito | Prioridade |
|---|---|---|
| STA-01 | O sistema DEVE calcular média e IC 95% para cada métrica. | P0 |
| STA-02 | A comparação entre duas runs DEVE ser sempre **pareada por caso** e escolher o método pelo tipo da métrica: binária → teste exato de McNemar com IC de Newcombe para a diferença pareada; contínua ou ordinal → bootstrap pareado BCa. | P0 |
| STA-03 | Com repetições por caso, o bootstrap DEVE reamostrar **casos** (bootstrap por cluster), nunca execuções individuais. | P0 |
| STA-04 | O veredito DEVE ser `improved`, `regressed` ou `inconclusive`: `regressed` só quando o IC inteiro está do lado ruim **e** o efeito passa do `min_effect` configurado. | P0 |
| STA-05 | Toda comparação DEVE reportar o **efeito mínimo detectável** (MDE) para o n atual; um `inconclusive` sempre vem acompanhado do MDE e do n necessário para o `min_effect` configurado. | P0 |
| STA-06 | Toda reamostragem DEVE ter seed fixa para ser reprodutível. | P0 |
| STA-07 | Comparar N variantes DEVE aplicar correção para múltiplas comparações (Holm-Bonferroni). | P1 |
| STA-08 | `magistrate estimate --effect <d>` DEVE planejar o tamanho do dataset a partir da variância observada em runs anteriores (análise de poder completa). | P1 |
| STA-09 | A calibração do próprio gate (taxa de falso positivo em A vs A e poder em regressões injetadas) DEVE ser um teste automatizado por simulação, em n=30 e n=200. | P0 |

### 5.7 Re-scoring (`rescoring`)

| ID | Requisito | Prioridade |
|---|---|---|
| RSC-01 | `magistrate ab <variante> <variante>...` | Compara N variantes (runs gravadas) com Holm-Bonferroni e elege a melhor (UC-4, STA-07) |
| `magistrate rescore <run>` DEVE aplicar scorers novos ou alterados aos outputs gravados, sem chamar o target. | P1 **[C]** |
| RSC-02 | A run derivada DEVE ser um novo `run.json` com `derived_from` apontando para a run de origem. | P1 **[C]** |
| RSC-03 | Um plugin `TraceResolver` PODE buscar a trajetória completa a partir do `trace_ref` (ex.: eventos do Chronicle) para juízes que avaliam a trajetória, não só o output final. | P2 **[C]** |

### 5.8 Relatórios e armazenamento (`reporting`)

| ID | Requisito | Prioridade |
|---|---|---|
| RPT-01 | Cada execução DEVE gerar um artefato `run.json` imutável com config, versões, resultados por caso e agregados. | P0 |
| RPT-02 | O sistema DEVE gerar relatório em Markdown (para o PR) e HTML (standalone). | P0 |
| RPT-03 | Cada resultado de caso DEVE guardar o `trace_ref` do target, e os relatórios DEVEM linká-lo (ex.: abrir a tarefa na time-travel UI do Chronicle). | P0 **[C]** |
| RPT-04 | Os resultados DEVEM ser persistidos em Postgres, como projeção reconstruível a partir dos artefatos. | P1 |
| RPT-05 | O relatório DEVE listar os casos que mais regrediram, com diff de output. | P1 |

### 5.9 Integração com CI (`ci`)

| ID | Requisito | Prioridade |
|---|---|---|
| CI-01 | Uma GitHub Action DEVE rodar a suíte em PRs que alterem caminhos configurados (prompts, tools). | P0 |
| CI-02 | A Action DEVE comentar no PR a tabela de diff base vs head e atualizar o mesmo comentário a cada push. | P0 |
| CI-03 | A Action DEVE falhar o check quando uma métrica crítica tiver veredito `regressed`. | P0 |
| CI-04 | A Action DEVE usar como baseline a última run da branch `main` (artefato por commit) em vez de reexecutá-la. | P1 **[C]** |
| CI-05 | A Action DEVE respeitar um orçamento máximo de custo por execução e abortar ao estourá-lo. | P1 |

### 5.10 Dashboard (`dashboard`)

| ID | Requisito | Prioridade |
|---|---|---|
| DSH-01 | O dashboard DEVE mostrar qualidade, custo e latência por versão ao longo do tempo. | P1 |
| DSH-02 | O dashboard DEVE permitir comparar duas runs quaisquer e navegar até o caso individual e o seu `trace_ref`. | P1 |
| DSH-03 | O dashboard DEVE mostrar a fronteira de Pareto qualidade vs custo entre variantes. | P2 |

### 5.11 Testes adversariais (`adversarial`)

| ID | Requisito | Prioridade |
|---|---|---|
| ADV-01 | O sistema DEVE gerar testes baseados em propriedades (Hypothesis) a partir do schema das tools. | P2 |
| ADV-02 | O sistema DEVE rodar fuzzing de prompt injection com um corpus de ataques e mutações. | P2 |
| ADV-03 | O sistema DEVE reportar taxa de sucesso de ataque por categoria (exfiltração, jailbreak, tool misuse). | P2 |

## 6. Arquitetura e stack

O core é um pipeline linear de cinco etapas; tudo o que fala com o mundo externo (agente, LLM, cache, storage, VCS) entra por um *port* com adapters trocáveis.

```mermaid
flowchart LR
  CLI[CLI Typer<br/>local ou na GitHub Action] --> L
  subgraph core[magistrate core]
    L[Loader<br/>config e casos] --> R[Runner<br/>paralelo, retry, cache]
    R --> S[Scoring<br/>métricas + juiz]
    S --> ST[Estatística<br/>bootstrap pareado]
    ST --> REP[Reporter<br/>run.json, MD, HTML]
  end
  DS[(Dataset + magistrate.yaml<br/>JSONL/YAML, DVC)] --> L
  R <-->|CaseOutcome| T[Target<br/>Python, HTTP, shell]
  R <--> C[(Cache)]
  S -->|juiz| LLM[Providers de LLM]
  REP --> PR[Comentário no PR]
  REP --> DB[(Postgres + artefatos)]
  DASH[Dashboard] --> DB
```

A CLI é a única porta de entrada: a GitHub Action apenas a executa em container, então local e CI produzem o mesmo `run.json`.

**Princípios**

- **Ports & adapters:** `Target`, `LLMProvider`, `Scorer`, `RunStore`, `Cache`, `VcsClient` e `TraceResolver` são interfaces (Protocols); o core não importa nenhum SDK.
- **Artefato como fonte da verdade:** o `run.json` é imutável; o Postgres é uma projeção reconstruível a partir dos artefatos (a mesma ideia do event store do Chronicle).
- **Estatística pura:** o módulo `stats` só recebe arrays e devolve resultados, sem I/O, testado com Hypothesis.
- **Tudo é plugin:** métricas, juízes, targets, providers e resolvers são registrados por entry points.
- **Contratos primeiro:** quem integra (como o Chronicle) depende só de `magistrate-contracts`, nunca do core.

### 6.1 Stack

Alinhada ao Chronicle sempre que possível, para que os dois repositórios tenham as mesmas convenções.

| Camada | Escolha |
|---|---|
| Linguagem e build | Python 3.13, uv workspaces, Pydantic v2 |
| CLI | Typer + Rich |
| Concorrência | asyncio; retry próprio com backoff exponencial e *full jitter* ([ADR-0004](adr/0004-runner-execution-model.md)) |
| Providers de LLM | Adapters sobre os SDKs oficiais (Anthropic, OpenAI) e Ollama |
| Estatística | NumPy + SciPy, bootstrap vetorizado próprio |
| Storage | `run.json` em disco ou S3; Postgres, SQLAlchemy 2, Alembic |
| Cache | diskcache local; Redis no modo servidor |
| Datasets | DVC |
| API e dashboard | FastAPI; dashboard em Next.js + TypeScript (mesma stack da time-travel UI do Chronicle); na v0.1 o relatório HTML standalone cobre a visualização |
| Licença | Apache-2.0 |
| Observabilidade | structlog + OpenTelemetry (convenções GenAI, como no Chronicle) |
| Qualidade | ruff, mypy strict, pytest, Hypothesis, pre-commit (mesma configuração do Chronicle) |
| Plugins | `importlib.metadata` entry points + pluggy |
| CI | Composite GitHub Action rodando a CLI em Docker |

### 6.2 Estrutura do repositório (proposta)

```
magistrate/
├── packages/
│   ├── contracts/        # magistrate-contracts: Pydantic + JSON Schema + OpenAPI do target HTTP
│   └── core/             # magistrate: loader, runner, scoring, stats, reporting, CLI
├── apps/
│   ├── api/              # FastAPI (P1)
│   └── dashboard/        # (P1)
├── action/               # GitHub composite action
├── schemas/              # JSON Schemas exportados (gerados, verificados no CI)
├── examples/
│   ├── simple-agent/     # agente mínimo usado no quickstart e nos testes de gate
│   └── chronicle/        # magistrate.yaml de referência para o Chronicle + CaseOutcomes gravados
├── docs/
│   ├── PRD.md
│   └── adr/
└── openspec/
```

## 7. Integração com o Chronicle

O Chronicle implementa a sua capability `evals` (Chronicle PRD §7.11, change `evals-harness`) **usando o Magistrate como motor**. A fronteira é o pacote `magistrate-contracts`: o Chronicle nunca importa o core do Magistrate em código de produção, e o Magistrate nunca conhece eventos, sagas ou workspaces do Chronicle.

```mermaid
flowchart LR
  subgraph M[repo magistrate]
    MC[magistrate-contracts]
    CORE[magistrate core + CLI]
    ACT[GitHub Action]
  end
  subgraph CH[repo chronicle]
    DSET[evals/datasets/*.yaml<br/>tarefas sobre fixtures]
    ADP[chronicle eval-case<br/>target shell]
    AG[agentes em processo<br/>gateway live/replay/hybrid]
    ES[(event store)]
  end
  CORE -->|lê| DSET
  CORE -->|stdin: CaseRequest<br/>TRACEPARENT| ADP
  ADP --> AG
  AG --- ES
  ADP -->|stdout: CaseOutcome<br/>uso, medições, trace_ref| CORE
  ADP -.depende de.-> MC
  CORE -.depende de.-> MC
  ACT -->|no CI do Chronicle| CORE
```

### 7.1 Mapeamento dos requisitos do Chronicle

| Chronicle | O que pede | Como o Magistrate atende |
|---|---|---|
| EV-1 | Dataset versionado em `evals/datasets/*.yaml` com critérios objetivos | DS-01 (YAML), DS-04 (fixtures por caminho relativo, entram no hash), DS-05 (DVC) |
| EV-2 | Runner com taxa de sucesso, score do Reviewer, custo, latência, iterações | RUN-01 (target shell `chronicle eval-case`), RUN-04 (uso reportado pelo gateway do Chronicle), MET-02 (`builtin.field` para `tests_passed`, `reviewer_score`, `iterations`) |
| EV-3 | Re-scoring offline de execuções gravadas | RSC-01, RSC-02; RSC-03 com um `TraceResolver` do Chronicle que busca os eventos pelo `trace_ref` |
| EV-4 | Relatório de regressão no CI contra a baseline da `main` | CI-01 a CI-04, com STA-02 a STA-05 dimensionados para datasets pequenos |
| NF-1 (determinismo) | Re-execute com checksum idêntico | `mode=replay` na mesma versão = A vs A sem ruído (sanidade do gate); `mode=hybrid` contra a baseline = redução de variância (RUN-11) |

### 7.1.1 O problema do n pequeno

O dataset do Chronicle são tarefas de código sobre fixtures: caras, lentas e, de forma realista, 10 a 30 casos. Com n=20 e métrica binária, o IC da diferença tem cerca de ±25 pp, e um gate ingênuo diria `inconclusive` em toda mudança. O Magistrate ataca isso em quatro frentes, em ordem de impacto:

1. **Replay híbrido (RUN-11):** se o PR muda só o prompt do Reviewer, as chamadas do Planner e do Coder são servidas do event store da baseline e só o trecho afetado roda ao vivo. A variância que sobra é a da mudança, não a do sistema inteiro. Isso só é possível porque o Chronicle é event-sourced, e é o principal argumento de portfólio da dupla.
2. **Teste certo para o dado certo (STA-02):** McNemar exato para sucesso binário pareado; bootstrap BCa pareado para `reviewer_score` e `iterations`, que carregam mais informação por caso.
3. **Métricas contínuas como críticas:** no Chronicle, `reviewer_score` é a métrica crítica do gate; `tests_passed` é reportada, mas não bloqueia sozinha com n < 50.
4. **Honestidade (STA-05):** todo `inconclusive` mostra o MDE e o n necessário, então o comentário no PR diz "precisaria de 64 casos para detectar 5 pp", em vez de um silêncio.

### 7.2 O que fica em cada repositório

| Responsabilidade | Repositório |
|---|---|
| Contratos (`CaseOutcome`, caso, `run.json`, OpenAPI do target) | magistrate (`packages/contracts`) |
| Runner, scorers, estatística, relatórios, Action | magistrate |
| Datasets de tarefas sobre fixtures | chronicle (`evals/datasets/`) |
| Adapter de target `chronicle eval-case` (lê `CaseRequest`, roda a tarefa, extrai métricas dos eventos, escreve `CaseOutcome`) | chronicle (`evals/` + CLI) |
| Modo `hybrid` do LLM gateway | chronicle (`packages/llm_gateway`) |
| `TraceResolver` e importador de execuções gravadas (plugins) | chronicle (`evals/`), registrados por entry points |
| Exemplo de config e `CaseOutcome`s gravados para testes de contrato | magistrate (`examples/chronicle/`) |

### 7.3 Contrato do target (rascunho)

`CaseRequest` (stdin no shell, corpo no HTTP):

```json
{
  "schema_version": 1,
  "run_id": "01JDX...",
  "case": {"id": "fizzbuzz-py-001", "input": {"fixture": "fixtures/fizzbuzz-py", "task": "..."}, "tags": ["py"]},
  "mode": "hybrid",
  "baseline_trace_ref": {"system": "chronicle", "id": "task_01JC..."},
  "repetition": 0
}
```

`CaseOutcome` (stdout no shell, resposta no HTTP):

```json
{
  "schema_version": 1,
  "case_id": "fizzbuzz-py-001",
  "output": {"status": "completed", "patch_sha": "a1b2c3"},
  "usage": {"input_tokens": 18234, "output_tokens": 2210, "cache_read_tokens": 15000, "cost_usd": 0.142},
  "measurements": {"tests_passed": 1, "reviewer_score": 0.82, "iterations": 3},
  "trace_ref": {"system": "chronicle", "id": "task_01JD...", "url": "http://localhost:3000/tasks/task_01JD..."},
  "error": null
}
```

### 7.4 Regras de convivência

- Mesmas convenções nos dois repositórios: Python 3.13, uv, ruff/mypy strict, conventional commits, ADRs em `docs/adr/`, código em inglês, docs e specs em português.
- Testes de contrato nos dois lados: o Magistrate valida os `CaseOutcome`s gravados em `examples/chronicle/`; o Chronicle valida o seu adapter contra o JSON Schema publicado.
- Enquanto os repositórios forem privados, o Chronicle depende de `magistrate-contracts` via fonte git do uv, fixada por tag (`contracts-v0.x.y`, ex.: `contracts-v0.1.0`).
- O Magistrate não pode ficar bloqueado pelo Chronicle: todo o MVP é testado com `examples/simple-agent` e com outcomes gravados. A change 9 usa um script `fake-chronicle` que fala o protocolo shell.

### 7.5 Pedidos ao Chronicle

O que o Chronicle precisa ter para a integração funcionar. Não altera nada no Chronicle por si só: cada item vira uma change lá, quando for a hora.

| # | Pedido | Encaixe no roadmap do Chronicle |
|---|---|---|
| CH-1 | Comando `chronicle eval-case` que fala o protocolo shell (CT-04 a CT-06) | Junto com a change 3 (`single-agent-loop`), que cria o `chronicle run` em processo |
| CH-2 | Modo `hybrid` no LLM gateway (LG-2): serve do event store da baseline quando o hash do request bate e chama o provedor ao vivo a partir da primeira divergência. Diferente do `replay`, divergência não é erro | Extensão da change 2 (`llm-gateway-record-replay`); tools não determinísticas (LG-6) seguem a mesma regra |
| CH-3 | `trace_ref` com o `task_id` e a URL da time-travel UI no `CaseOutcome` | Change 3 (ID) e change 4 (URL do event viewer) |
| CH-4 | Change `evals-harness` reescopada para "datasets + adapter + workflow do CI usando o Magistrate" | Change 15 |
| CH-5 | Licença Apache-2.0, igual ao Magistrate | Qualquer momento |

## 8. Modelo de dados e formatos

Quatro formatos são contrato público e têm JSON Schema publicado e versionado (`schema_version`): o caso de dataset, a config da suíte, o `CaseOutcome` e o artefato de execução.

**Caso de dataset** (`datasets/support-agent/v3.jsonl`, uma linha por caso):

```json
{"id": "refund-007", "input": {"message": "Quero o reembolso do pedido 123"}, "expected": {"tool": "create_refund", "args": {"order_id": "123"}}, "tags": ["refund", "pt-br"], "metadata": {"source": "prod-incident-42"}}
```

**Config da suíte** (`magistrate.yaml`):

```yaml
schema_version: 1
suite: support-agent
target:
  kind: python            # python | http | shell
  entrypoint: my_agent.app:run
  mode: live              # live | replay | hybrid | fake (repassado se o target suportar)
dataset:
  path: datasets/support-agent/v3.jsonl
  sample: { strategy: stratified, by: tags, n: 200 }
run:
  concurrency: 16
  repetitions: 3
  timeout_s: 60
  retries: 2              # tentativas extras após falha de infraestrutura (async-runner)
  max_cost_usd: 5.00
metrics:
  - name: tool_correct
    kind: builtin.tool_match
    critical: true
  - name: helpfulness
    kind: builtin.judge
    rubric: rubrics/helpfulness.yaml          # contrato Rubric (llm-judge)
    recordings: judge/helpfulness.jsonl       # opcional; gravado em live, lido em replay
    judge: { provider: anthropic, model: claude-sonnet-5-5, temperature: 0, mode: live }
  - name: latency_p95
    kind: builtin.latency
    direction: lower_is_better
stats:
  method: paired_bootstrap
  resamples: 10000
  confidence: 0.95
  min_effect: 0.02
  seed: 42
gate:
  fail_on: [regressed_critical]
```

Exemplo para o Chronicle (vive em `examples/chronicle/magistrate.yaml` e, depois, no próprio Chronicle):

```yaml
schema_version: 1
suite: chronicle-coding-tasks
target:
  kind: shell
  command: ["uv", "run", "chronicle", "eval-case"]
  mode: hybrid            # contra a baseline da main; `replay` para A vs A
run:
  timeout_s: 900          # o timeout por caso vive só em `run` (contracts-v1, D5)
dataset:
  path: evals/datasets/coding-tasks.yaml
  refs: [input.fixture]   # fixtures entram no dataset_hash (DS-04, dataset-loader)
metrics:
  - { name: reviewer_score, kind: builtin.field, field: reviewer_score, critical: true }
  - { name: success, kind: builtin.field, field: tests_passed, type: binary }
  - { name: iterations, kind: builtin.field, field: iterations, type: ordinal, direction: lower_is_better }
  - { name: cost, kind: builtin.cost, direction: lower_is_better }
```

Cada métrica aceita `type` (`binary`, `continuous` ou `ordinal`) e `direction` (`higher_is_better` ou `lower_is_better`), opcionais: ausentes, valem os padrões do `kind` (ex.: `builtin.cost` é `continuous` e `lower_is_better`); `type` só pode ser um dos tipos que o `kind` aceita (deterministic-metrics, MET-04).

**Artefato de execução** (`run.json`, imutável):

| Campo | Conteúdo |
|---|---|
| `run_id`, `created_at` | ULID e timestamp UTC |
| `derived_from` | `run_id` de origem, em runs de rescore |
| `git` | commit, branch, PR, se houver |
| `config_hash`, `dataset_hash` | SHA-256 da config resolvida e do dataset (com arquivos referenciados) |
| `target_version` | hash dos prompts e tools monitorados |
| `metrics` | por métrica: definição resolvida (`kind`, `type`, `direction`, `critical`) |
| `cases[]` | por caso e repetição: `CaseOutcome`, scores, erros de scoring, latência, erro |
| `aggregates` | por métrica: média, IC, n |
| `totals` | custo total (USD), duração, taxa de erro |

No Postgres (P1), as tabelas principais são `suites`, `dataset_versions`, `runs`, `case_results` e `comparisons`.

## 9. Interfaces

**CLI** (Typer):

| Comando | Faz |
|---|---|
| `magistrate init` | Gera `magistrate.yaml`, uma rubrica de exemplo e um dataset de 5 casos |
| `magistrate run [--suite X] [--tag T]` | Executa a suíte e grava `run.json` |
| `magistrate compare <base> <head>` | Compara duas runs (IDs, commits ou arquivos) e imprime o veredito |
| `magistrate rescore <run> [--metrics ...]` | Gera uma run derivada com scorers novos, sem chamar o target |
| `magistrate report <run> --format md\|html` | Gera o relatório |
| `magistrate dataset add\|push\|pull\|diff` | Gerencia versões de dataset (wrapper sobre DVC) |
| `magistrate dataset import <kind> --out <arquivo.jsonl>` | Importa execuções gravadas de um sistema externo (plugin) como casos de regressão (DS-07) |
| `magistrate judge calibrate` | Mede a concordância do juiz com rótulos humanos |
| `magistrate estimate <run>... --effect <d>` | Planeja o tamanho do dataset (STA-08) e estima custo e duração antes de rodar |

**SDK Python**, para integrar um agente em poucas linhas:

```python
from magistrate import Sample, metric, target
from magistrate_contracts import CaseOutcome


@target(name="support-agent")
async def run(case_input: dict) -> CaseOutcome:
    reply = await my_agent.handle(case_input["message"])
    return CaseOutcome(output=reply.model_dump(), usage=reply.usage)


@metric(type="binary")  # registrada pelo entry point `acme.no_pii` (grupo `magistrate.metrics`)
def no_pii(sample: Sample) -> float:
    return 0.0 if contains_cpf(sample.outcome.output["text"]) else 1.0
```

O decorador recebe só `type` e `direction` (padrão `higher_is_better`); `name` e `critical` ficam na config da suíte, porque a mesma métrica pode ser crítica numa suíte e não em outra. `Sample` traz o caso (com `expected`), o `outcome`, a latência e a repetição. Métricas com parâmetros implementam o protocolo `MetricPlugin` ([`docs/metrics.md`](metrics.md), ADR-0005).

**GitHub Action** (`thteixeirap/magistrate/action@v1`):

```yaml
on:
  pull_request:
    paths: ["prompts/**", "tools/**", "magistrate.yaml"]
jobs:
  eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: thteixeirap/magistrate/action@v1
        with:
          suite: support-agent
          max-cost-usd: 5
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

O comentário no PR tem: uma tabela por métrica (base, head, delta, IC 95%, veredito), custo e latência, os 5 casos que mais regrediram (com link para o `trace_ref`) e um link para o relatório HTML completo.

**API HTTP** (FastAPI, P1): `POST /runs`, `GET /runs/{id}`, `GET /compare?base=&head=`, `GET /suites/{name}/history`, consumida pelo dashboard.

## 10. Requisitos não funcionais

| ID | Categoria | Requisito |
|---|---|---|
| NFR-01 | Reprodutibilidade | Mesma config + mesmo dataset + cache ou replay ligado = relatório idêntico byte a byte. |
| NFR-02 | Desempenho | Suíte de 200 casos com concorrência 16 roda em menos de 5 min no CI (excluindo a latência do provider). |
| NFR-03 | Custo | Toda execução estima o custo antes de começar e respeita `max_cost_usd`. |
| NFR-04 | Extensibilidade | Novos targets, métricas, juízes, providers e resolvers entram como plugins, sem alterar o core. |
| NFR-05 | Segurança | Chaves de API só via variáveis de ambiente ou secrets do CI; nunca gravadas em `run.json` ou logs. |
| NFR-06 | Observabilidade | Logs estruturados (JSON) e traces OpenTelemetry por caso e por chamada de LLM, propagados ao target. |
| NFR-07 | Qualidade de código | Cobertura de testes ≥ 85% no core, mypy strict, ruff, pre-commit. |
| NFR-08 | Portabilidade | Roda em macOS e Linux; Python 3.13; `docker compose up` sobe a stack completa. |
| NFR-09 | Documentação | README com GIF do comentário no PR, quickstart em menos de 5 min e ADRs para decisões de arquitetura. |
| NFR-10 | Compatibilidade | `magistrate-contracts` segue SemVer; quebra de contrato só com versão maior e upcaster (CT-03). |

## 11. Métricas de sucesso

| Métrica | Meta |
|---|---|
| Falsos positivos (A vs A, mesmo prompt), em n=30 **e** n=200 | ≤ 5% de vereditos `regressed` (STA-09) |
| Regressão injetada de 5 pp detectada, com n=200 | ≥ 95% das vezes |
| Regressão injetada com n=30 | Detectada quando o efeito ≥ MDE reportado; quando não, `inconclusive` com MDE correto (nunca `improved`) |
| Ganho do replay híbrido (simulação com 3 componentes, 1 alterado) | MDE pelo menos 2× menor que em `live` no mesmo n |
| Concordância juiz vs humano | Cohen's kappa ≥ 0,6 nas rubricas padrão |
| Tempo do quickstart (clone até o primeiro relatório) | ≤ 5 min |
| Custo por execução no CI da demo | ≤ US$ 1 com cache ligado |
| Integração com o Chronicle | CI do Chronicle comentando o diff de evals em PR, com link para a time-travel UI |

As quatro primeiras metas são o coração do projeto: elas provam que o gate estatístico funciona também com datasets pequenos e viram testes automatizados do próprio Magistrate.

## 12. Roadmap → changes do OpenSpec

Cada linha é uma change. Rode na ordem, uma por vez: `/opsx:propose <nome>` → revisar artefatos → `/opsx:apply` → `/opsx:archive`. Ao propor, cite as seções deste PRD (ex.: "implementar a seção 5.6 do docs/PRD.md").

O roadmap é organizado em **releases verticais**: cada release termina em algo demonstrável. A **Fase 1 sozinha já é apresentável**: o gate estatístico comentando no PR.

| # | Change | Escopo | Critério de pronto |
|---|---|---|---|
| **v0.1 — "o gate no PR" (P0)** ||||
| 0 | `bootstrap-monorepo` | uv workspace (§6.2), ruff/mypy/pytest/pre-commit iguais ao Chronicle, CI básico, template de ADR | CI verde; `uv run magistrate --help` funciona |
| 1 | `contracts-v1` | §5.1, §7.3, §8: `Case`, `CaseRequest`, `CaseOutcome`, config, `run.json`; JSON Schemas exportados e verificados; protocolos shell e HTTP | Schemas no repo, teste que falha se modelo e schema divergirem; tag `contracts-v0.1.0` |
| 2 | `dataset-loader` | DS-01 a DS-04 | Hash estável inclusive com fixtures referenciadas (Hypothesis) |
| 3 | `async-runner` | RUN-01 a RUN-04, RUN-07; targets Python, shell e HTTP (shell primeiro: é o da integração) | `examples/simple-agent` roda 50 casos em paralelo com retry, via Python e via shell |
| 4 | `deterministic-metrics` | MET-01 a MET-04, plugins por entry point | Métrica de plugin externo registrada e usada num teste |
| 5 | `llm-judge` | JDG-01 a JDG-04 (live, replay, fake) | Testes só com `fake`; demo em `replay` sem rede |
| 6 | `paired-comparison-stats` | STA-01 a STA-06, STA-09: McNemar, bootstrap BCa pareado por cluster, veredito, MDE | Calibração por simulação em n=30 e n=200 passando as metas da seção 11; ADR do método |
| 7 | `run-artifact-and-reports` | RPT-01 a RPT-03 | `run.json` imutável, relatórios MD e HTML com links de `trace_ref` |
| 8 | `github-action` | CI-01 a CI-03 | PR de demo com comentário de diff e check vermelho numa regressão (GIF no README) |
| **v0.2 — "plugado no Chronicle" (P1)** ||||
| 9 | `chronicle-reference-integration` | §7: `examples/chronicle`, script `fake-chronicle` falando o protocolo shell, testes de contrato com outcomes gravados, RUN-05, RUN-06, guia de integração (§7.5) | Chronicle consegue implementar CH-1 e o seu `evals-harness` só com `magistrate-contracts` + CLI |
| 10 | `hybrid-replay-comparison` | RUN-11: `baseline_trace_ref` por caso, modo `hybrid`, marcação no relatório, simulação de ganho de variância | Meta "ganho do replay híbrido" da seção 11 passando |
| 11 | `cache-resume-and-budget` | RUN-08 a RUN-10, CI-04, CI-05, NFR-03 | Baseline da `main` reaproveitada; execução abortada ao estourar o orçamento |
| 12 | `rescoring` | RSC-01, RSC-02 | Rescore de uma run gravada sem nenhuma chamada ao target |
| 13 | `dvc-dataset-versioning` | DS-05, DS-06 | `magistrate dataset push/pull/diff` |
| 14 | `postgres-store-and-api` | RPT-04, RPT-05, API HTTP | Projeção reconstruída do zero a partir dos artefatos |
| 15 | `dashboard` | DSH-01, DSH-02, em Next.js | Histórico por versão e navegação até o caso e, pelo `trace_ref`, até a time-travel UI do Chronicle |
| 16 | `pairwise-judge-and-calibration` | JDG-05, JDG-06, MET-05 | Kappa ≥ 0,6 nas rubricas padrão |
| 17 | `multi-variant-ab-testing-and-power` | STA-07, STA-08 | A/B com N variantes e correção de Holm; `magistrate estimate` |
| **v0.3 — "overengineering" (P2)** ||||
| 18 | `trace-resolver-and-run-import` | RSC-03, DS-07 | Juiz de trajetória sobre eventos do Chronicle; execução gravada vira caso de regressão |
| 19 | `adversarial-testing` | ADV-01 a ADV-03 | Relatório de taxa de ataque por categoria |
| 20 | `pareto-view` | DSH-03 | Fronteira qualidade vs custo entre variantes no dashboard |

**Gates entre releases:** v0.2 só começa com as metas de calibração da seção 11 passando (change 6); v0.3 só começa com o Chronicle rodando os seus evals pelo Magistrate.

## 13. Riscos e questões em aberto

| Risco | Impacto | Mitigação |
|---|---|---|
| Custo de LLM no CI explode (juiz + target, N repetições) | Alto | Cache por hash, `max_cost_usd`, amostragem estratificada, juiz em `replay` nas demos |
| Não determinismo do LLM gera ruído e vereditos instáveis | Alto | Repetições, temperatura 0 no juiz, bootstrap pareado, limiar de efeito mínimo |
| Viés do LLM juiz (posição, verbosidade, auto-preferência) | Médio | Troca de posição, juiz de família diferente do target, calibração contra humanos |
| Overengineering trava a entrega do MVP | Alto | v0.1 entrega valor sozinha antes de Postgres, DVC e dashboard |
| Acoplamento com o Chronicle (um repo quebra o outro) | Alto | Fronteira só em `magistrate-contracts`, SemVer, testes de contrato nos dois lados |
| Action em repo privado não pode ser usada por outro repo | Médio | Na change 8, liberar *Settings → Actions → General → Access* para repositórios do mesmo dono; como a Action só embrulha a CLI, o Chronicle também pode instalar a CLI por git e chamá-la direto |
| Secrets vazam em logs ou artefatos | Alto | Redação automática em logs, testes que verificam ausência de chaves em `run.json` |
| Dataset pequeno demais para detectar efeito (caso do Chronicle) | Alto | §7.1.1: replay híbrido, McNemar e bootstrap BCa pareados, métrica contínua como crítica, MDE em todo `inconclusive` |
| Modo `hybrid` depende de uma mudança no Chronicle (CH-2) | Médio | O Magistrate funciona sem ele (cai para `live`); a simulação da change 10 prova o ganho antes de o Chronicle implementar |
| Bootstrap mal aplicado gera falso positivo (ex.: reamostrar execuções em vez de casos) | Alto | STA-03 + calibração por simulação (STA-09) como teste obrigatório no CI |

Todas as questões em aberto da v0.1 deste PRD foram fechadas no explore; ver §14.

## 14. Registro de decisões (explore de 2026-11-25)

| # | Decisão | Por quê | Onde no PRD |
|---|---|---|---|
| D1 | O Chronicle se integra por um **target shell** (`chronicle eval-case`); HTTP continua suportado, mas não é o caminho do Chronicle na v1; target Python em processo nunca é usado para o Chronicle | Na v0.1 o Chronicle roda os agentes em processo pela CLI e a API só existe depois da change 5; shell funciona nas duas fases sem importar código de um no outro | CT-04 a CT-06, §7, §7.5 CH-1 |
| D2 | **Replay híbrido** como mecanismo de redução de variância: o target reaproveita da baseline tudo o que não mudou e roda ao vivo a partir da primeira divergência | Datasets do Chronicle são pequenos (10 a 30 casos); isolar a variância da mudança é o que torna o gate útil, e só é possível porque o Chronicle é event-sourced | RUN-06, RUN-11, §7.1.1, CH-2 |
| D3 | Estatística escolhida pelo tipo da métrica: **McNemar exato** (binária pareada) e **bootstrap BCa pareado por cluster** (contínua/ordinal); veredito exige IC inteiro do lado ruim e efeito ≥ `min_effect` | Bootstrap é instável para proporções com n pequeno; reamostrar execuções em vez de casos subestima a variância e gera falsos positivos | STA-02 a STA-04 |
| D4 | **MDE em toda comparação** já no MVP; planejamento completo de tamanho de dataset fica na v0.2 | Um `inconclusive` sem contexto é inútil no PR; com MDE ele vira informação acionável | STA-05, STA-08 |
| D5 | Calibração do gate por **simulação automatizada** em n=30 e n=200 | O produto é um teste estatístico; ele mesmo precisa de teste de erro tipo I e de poder | STA-09, §11 |
| D6 | No Chronicle, `reviewer_score` (contínua) é a métrica crítica; `tests_passed` é reportada, mas não bloqueia sozinha com n < 50 | Métricas contínuas carregam mais informação por caso | §7.1.1, §8 |
| D7 | O juiz LLM é **independente** do LLM gateway do Chronicle, mas usa o mesmo vocabulário de modos (live/replay/fake) | Reusar o gateway criaria dependência do Magistrate no Chronicle sem ganho: o `run.json` já registra o juiz | JDG-04 |
| D8 | **Construir o core do zero**, sem depender de Inspect, DeepEval ou promptfoo; o modelo do Inspect (task/solver/scorer) é referência conceitual registrada em ADR | O diferencial (estatística, gate, contrato com o Chronicle) não existe nessas ferramentas, e o runner é pequeno; dependência pesada esconderia exatamente o que o portfólio quer mostrar | §6 |
| D9 | Dashboard em **Next.js + TypeScript** na v0.2; na v0.1, o relatório HTML standalone basta | Mesma stack da time-travel UI do Chronicle; o `trace_ref` vira um link direto entre as duas UIs | §6.1, change 15 |
| D10 | `magistrate-contracts` distribuído por **fonte git do uv fixada por tag** enquanto os repositórios forem privados; publicação no PyPI quando o Magistrate ficar público (nome livre em 2026-11-25) | Evita publicar algo instável cedo, sem bloquear o Chronicle | §7.4 |
| D11 | Licença **Apache-2.0** (recomendada também para o Chronicle) | Concessão explícita de patentes, padrão em ferramentas de ML | §6.1, CH-5 |
| D12 | O que o Chronicle precisa fazer fica listado como **pedidos** (CH-1 a CH-5), não como mudanças no repositório do Chronicle | Cada repositório decide o seu roadmap; o Magistrate não fica bloqueado (fallback para `live`, `fake-chronicle` nos testes) | §7.5 |
