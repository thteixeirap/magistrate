## Why

Com contratos (change 1) e loader (change 2) prontos, o Magistrate já sabe *o que* avaliar, mas ainda não executa nada: não há como mandar um caso a um agente e receber o `CaseOutcome`. O runner é a etapa central do pipeline (§6) e o pré-requisito de tudo o que vem depois: métricas, juiz e estatística só têm o que pontuar quando existem resultados por caso. É também o ponto em que a integração com o Chronicle começa a ser real, porque o Chronicle entra por um target shell (`chronicle eval-case`, decisão D1 da §14), e um CI de evals que trava ou falha por um timeout transitório do provider é inútil.

Implementa a change 3 do roadmap (`docs/PRD.md` §12): os requisitos RUN-01, RUN-02, RUN-03, RUN-04 e RUN-07 da §5.3, os targets Python, shell e HTTP do protocolo (CT-04 a CT-06, §7.3), e a etapa "Runner" da arquitetura (§6). Fecha também o que a `dataset-loader` deixou para esta change: a interpolação de variáveis de ambiente na config.

## What Changes

- **Execução de targets (RUN-01):** três adapters atrás de uma interface única no core:
  - **shell** (primeiro, por ser o da integração): executa `target.command` com o `CaseRequest` no stdin e lê o `CaseOutcome` do stdout, classificando a resposta com `classify_shell`.
  - **HTTP:** `POST {url}/v1/cases:run`, classificando com `classify_http`.
  - **Python:** função assíncrona em processo, apontada por `target.entrypoint` (`módulo:atributo`), que recebe o `CaseRequest` e devolve um `CaseOutcome`.
- **Paralelismo (RUN-02):** casos executados em paralelo com no máximo `run.concurrency` em andamento, e um limite opcional de inícios por segundo (`run.rate_limit_per_s`) aplicado às chamadas ao target, retries incluídos.
- **Timeout e retries (RUN-07):** cada tentativa tem o timeout `run.timeout_s`; ao estourar, o processo do target shell é encerrado com toda a sua árvore. Falhas de infraestrutura (exit ≠ 0, HTTP 408/429/5xx, timeout, exceção no target Python) são repetidas até `run.retries` vezes, com backoff exponencial e jitter; violações de protocolo não são repetidas.
- **Registro por caso (RUN-03, RUN-04):** output, latência medida pelo runner, uso (tokens, tokens de cache, custo) e medições exatamente como o target reportou, erro do agente (`outcome.error`) ou erro de infraestrutura com o tipo da falha e o número de tentativas. Uso não reportado fica ausente, nunca zero.
- **Repetições:** cada caso roda `run.repetitions` vezes, com o índice em `CaseRequest.repetition`.
- **Interpolação de variáveis de ambiente:** `${VAR}` nos valores de `target.env` e `target.headers`, resolvida antes de executar. Variável ausente é erro antes do primeiro caso, e os valores resolvidos nunca vão para o `run.json` nem para os logs (NFR-05).
- **CLI:** `magistrate run [--config PATH] [--out PATH]` carrega a suíte, executa e grava um `run.json` válido pelo contrato `RunArtifact` (casos, totais de custo, duração e taxa de erro; `scores` e `aggregates` vazios até as changes 4 a 6). Mostra progresso na saída de erro e um resumo no fim. Ctrl-C cancela os casos em andamento, encerra os processos dos targets e não grava `run.json`.
- **Contrato:** `RunConfig` ganha `retries` (padrão 2) e `rate_limit_per_s` (opcional); `InfraError` ganha `kind` (`infra_failure`, `timeout` ou `protocol_violation`). Mudanças compatíveis: `schema_version` continua `1`, `magistrate-contracts` vai para `0.3.0`, tag `contracts-v0.3.0`.
- **`examples/simple-agent`:** agente determinístico mínimo, sem LLM, que fala o protocolo como função Python e como comando shell, com um dataset de 50 casos e um modo de falhas transitórias injetadas para exercitar os retries. É o critério de pronto e a base do quickstart.
- **ADR-0004:** modelo de execução do runner: taxonomia de falhas, o que é repetido, como a latência é medida e o que conta como erro nos totais, porque essas regras ficam gravadas em todo `run.json` e mudam o que a estatística da change 6 compara.

## Capabilities

### New Capabilities
- `runner`: execução dos casos de uma suíte contra um target (Python, shell ou HTTP), com concorrência, rate limit, timeout, retries com backoff e jitter, repetições, interpolação de variáveis de ambiente e o registro do resultado de cada caso.

### Modified Capabilities
- `contracts`: `run` da config da suíte passa a aceitar `retries` e `rate_limit_per_s`; o erro de infraestrutura do `run.json` passa a ter `kind`.
- `cli`: novo comando `magistrate run`, que executa a suíte e grava o `run.json`.

## Fora de escopo

- Cache de respostas (RUN-09), retomada de execução interrompida (RUN-10), orçamento `max_cost_usd` (CI-05, NFR-03) e a análise de não determinismo entre repetições (RUN-08 completo): change 11. Nesta change `max_cost_usd` continua só validado, e o `magistrate run` avisa que ele ainda não é aplicado.
- Estimar custo e tokens quando o target não reporta (tabela de preços por modelo) e `magistrate estimate`: o runner grava só o que foi reportado.
- Contexto W3C de trace para o target (RUN-05) e modo de execução condicionado ao suporte do target (RUN-06): change 9. Aqui `target.mode` é repassado como está em todo `CaseRequest`.
- `baseline_trace_ref` e modo `hybrid` (RUN-11): change 10.
- Rate limit por provider de LLM: o runner só enxerga o target; o limite por provider pertence ao cliente do juiz (change 5) e, dentro do target, ao próprio agente.
- Scorers, agregados e veredito (changes 4 a 6); `run.json` imutável com `git` e `target_version`, e relatórios MD e HTML (change 7).
- Registro de targets por entry points e o decorador `@target` do SDK (§9): os três tipos de target são fixos nesta change.
- Logs estruturados em JSON e spans OpenTelemetry por caso (NFR-06).

## Integração com o Chronicle

Afeta a integração: implementa o lado do Magistrate do target shell que o Chronicle vai expor (CH-1) e RUN-04 (uso reportado pelo gateway do Chronicle tem precedência), marcado **[C]**. O protocolo do target não muda: `CaseRequest` e `CaseOutcome` continuam iguais, e quem fixou `contracts-v0.1.0` ou `contracts-v0.2.0` continua válido. As regras que o `chronicle eval-case` precisa respeitar ficam concretas e testadas: um `CaseOutcome` no stdout e logs no stderr; exit ≠ 0 é repetido; o processo e os filhos são encerrados no timeout (`run.timeout_s: 900` na config de referência). As mudanças de contrato são só na config da suíte e no `run.json`, que o Chronicle não escreve nem lê.

## Impact

- **Código novo:** `packages/core/src/magistrate/runner/` (interface de target, adapters shell, HTTP e Python, política de retry, rate limiter, orquestração, montagem do `run.json`, interpolação de ambiente, geração de ULID), `packages/core/src/magistrate/cli_run.py`, `examples/simple-agent/`, testes em `tests/runner/` com targets falsos e scriptados.
- **Alterado:** `packages/contracts/src/magistrate_contracts/config.py` (`RunConfig`), `run.py` (`InfraError.kind`), `schemas/suite-config.v1.schema.json`, `schemas/run.v1.schema.json` e exemplos, versão de `magistrate-contracts` (0.3.0), `docs/target-protocol.md` (como o runner aplica timeout e retry), `docs/PRD.md` §8 (`run.retries` no exemplo) e §6.1 (retry próprio em vez de tenacity, ver design).
- **Dependências:** runtime do core: `httpx`. Os contratos continuam só com `pydantic`.
- **Documentação:** `docs/adr/0004-runner-execution-model.md`, `README.md` (seção sobre `magistrate run` e o exemplo `simple-agent`).
