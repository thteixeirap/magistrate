## Context

Ver `proposal.md` (Why). O estado de partida:

- `magistrate-contracts` 0.2.0 tem `CaseRequest`, `CaseOutcome`, `RunArtifact`, `SuiteConfig` (com `RunConfig(concurrency, repetitions, timeout_s, max_cost_usd)`) e as funções puras `classify_shell` e `classify_http`, que devolvem `Executed | InfraFailure | ProtocolViolation`. Elas não fazem I/O nem aplicam timeout: o timeout é de quem executa (design da `contracts-v1`).
- O core tem `magistrate.datasets.load_suite(config_path) -> Suite(config_path, root, config, dataset)`, com os casos na ordem do arquivo e o `dataset_hash`. `Suite.root` é o diretório da config, a base de todos os caminhos relativos.
- A CLI tem `magistrate dataset validate`. Não há código assíncrono nem dependência de rede no core.
- Os testes nunca chamam LLM real nem rede externa (spec `quality-gates`), e a cobertura mínima é 85%.

## Goals / Non-Goals

**Goals:**

- Um runner cujo comportamento de tempo (concorrência, rate limit, backoff) seja testável de forma determinística, sem `sleep` real nos testes unitários.
- Uma única interface de target, para que cache (change 11), modo `hybrid` (change 10) e targets de plugin entrem como decoradores ou novos adapters, sem tocar na orquestração.
- Nenhum processo órfão depois de timeout ou Ctrl-C, porque um `chronicle eval-case` órfão continua gastando tokens.

**Non-Goals:**

- Desempenho além do NFR-02 (200 casos com concorrência 16): sem pool de processos ou de threads; um evento loop basta, porque o trabalho pesado está no target.
- Suporte a Windows (NFR-08 é macOS e Linux): o encerramento da árvore de processos usa grupos de processos POSIX.

## Decisions

### D1. Módulos do runner

```
magistrate/runner/
├── targets/
│   ├── base.py      # Target (Protocol), Attempt (resultado + latência + stderr_tail), TargetSetupError
│   ├── shell.py     # ShellTarget
│   ├── http.py      # HttpTarget (httpx.AsyncClient compartilhado)
│   └── python.py    # PythonTarget
├── retry.py         # RetryPolicy: delays, decisão de repetir (puro)
├── ratelimit.py     # TokenBucket com relógio injetado
├── env.py           # interpolação de ${VAR} (pura, recebe o mapping do ambiente)
├── ulid.py          # new_ulid(clock, rng)
├── execute.py       # run_suite: orquestração
└── artifact.py      # build_artifact, config_hash
```

`Target` é um `Protocol` com `async def prepare() -> None` (verifica comando, importa módulo, abre o cliente HTTP; levanta `TargetSetupError`), `async def attempt(request, timeout_s) -> Attempt` e `async def aclose()`. `attempt` nunca levanta por falha do target: devolve um `TargetResult` dos contratos dentro do `Attempt`. Timeout vira `InfraFailure` com um marcador de tipo, e a orquestração mapeia para `InfraError.kind`.

Alternativa: uma função por transporte, sem classe. Rejeitada porque o HTTP precisa de estado (o cliente com pool de conexões) e `prepare`/`aclose` são o lugar natural para falhar cedo (spec: "Comando inexistente", "Função síncrona").

### D2. Orquestração com workers e `TaskGroup`

`run_suite` expande os pares (caso, repetição) na ordem do dataset, coloca numa fila e sobe `min(concurrency, n_pares)` workers num `asyncio.TaskGroup`. Cada worker pega um par e executa o laço de tentativas inteiro (tentativa, espera, tentativa), de modo que a espera do backoff ocupa o slot do worker (spec "Concorrência limitada": a espera conta como parte da execução do par). Os resultados vão para um dicionário por par; a ordenação por (`case_id`, `repetition`) é feita na montagem do artefato.

Alternativas: `asyncio.Semaphore` com uma task por par (cria N tasks de uma vez; com 200 casos não pesa, mas workers deixam o cancelamento e o progresso mais simples, e já preparam a retomada da change 11, que só precisa filtrar a fila); liberar o slot durante o backoff (aumenta a vazão, mas um target sobrecarregado receberia mais carga justamente quando pede para esperar).

Ctrl-C: a CLI roda `asyncio.run`, que cancela a task principal no `KeyboardInterrupt`; o `TaskGroup` propaga o cancelamento aos workers, e cada `attempt` encerra o seu processo num `finally` (D4). Só depois do cancelamento completo a CLI sai com 130; nenhum artefato é montado.

### D3. Tempo e aleatoriedade injetados

`run_suite` recebe um objeto `Clock` (`monotonic()`, `now_utc()`, `async sleep(s)`) e um `random.Random`. Em produção, os do sistema; nos testes, um relógio falso cujo `sleep` só avança o tempo, o que torna os cenários de backoff ("Espera entre tentativas") e rate limit exatos e instantâneos. Os adapters reais (shell, HTTP) usam o relógio real só para o timeout (`asyncio.timeout`), e os testes deles usam timeouts curtos.

Alternativa: `freezegun`/`time-machine` com `asyncio`: frágil com o event loop e não controla `asyncio.sleep`.

### D4. Target shell e encerramento da árvore de processos

`asyncio.create_subprocess_exec(*command, stdin=PIPE, stdout=PIPE, stderr=PIPE, cwd=..., env=..., start_new_session=True)`. `start_new_session` coloca o target num grupo de processos próprio, e o encerramento é `os.killpg(pgid, SIGTERM)`, espera de 5 s, `os.killpg(pgid, SIGKILL)`, sempre num `finally` (timeout, cancelamento ou sucesso com filhos ainda vivos). Isso cobre o cenário "Neto do processo" sem depender do target repassar sinais.

- O stdout é lido inteiro até o EOF, com limite de 16 MiB (acima disso, `ProtocolViolation` e encerramento). O stderr é drenado em paralelo para não travar o processo com o pipe cheio, guardando só os últimos 4 KiB, que vão para a CLI e nunca para o `run.json` (NFR-05: o stderr de um agente pode ter prompts e chaves).
- `prepare` resolve o executável: `command[0]` com `/` é resolvido contra o `cwd` e precisa existir e ser executável; sem `/`, `shutil.which` com o `PATH` do ambiente final. Falha vira `TargetSetupError` antes do primeiro caso.
- `env` = `os.environ` sobreposto por `target.env` já interpolado.
- O código de saída negativo (morte por sinal) já é `InfraFailure` em `classify_shell`.

### D5. Target HTTP com httpx

`httpx.AsyncClient` criado em `prepare` com `limits=max_connections=concurrency`, sem retries próprios (`transport retries=0`) e com timeout do httpx desligado, porque o timeout por tentativa é aplicado por `asyncio.timeout(run.timeout_s)` em volta de request e leitura do corpo, igual para todos os transportes. URL final: `url.rstrip("/") + "/v1/cases:run"`. `httpx.TransportError` (conexão recusada, reset, DNS) vira `InfraFailure`. Os testes usam `httpx.MockTransport`, injetado pelo construtor; nenhum teste abre porta de rede externa.

Alternativas: `aiohttp` (API maior, sem transporte mock embutido); `urllib` numa thread (sem async real, e a concorrência viraria threads).

### D6. Target Python

`prepare` insere `Suite.root` no início do `sys.path` (se ainda não estiver), importa o módulo com `importlib.import_module` e valida com `inspect.iscoroutinefunction`. Função síncrona é erro de preparo, não é executada numa thread: uma função síncrona bloquearia o event loop e o timeout não teria como interrompê-la. `attempt` chama `await fn(request)` dentro de `asyncio.timeout`; qualquer `Exception` vira `InfraFailure` com o tipo da exceção no `detail` (sem a mensagem, que pode conter dados do caso; o traceback vai para a saída de erro da CLI). O retorno passa por `classify_python(request, value)`, no core: valida `CaseOutcome` (instância ou `dict`) com `CaseOutcome.model_validate` e aplica a mesma regra de `case_id` dos contratos (preenche quando ausente, violação quando diferente), testada contra as mesmas linhas da tabela de classificação. Os contratos não ganham uma função nova: o target Python não é um transporte do protocolo, e a regra cabe em poucas linhas.

Alternativa: rodar o target Python num subprocesso para isolá-lo. É exatamente o que o target shell já oferece; o Python em processo existe para o caso simples e para testes.

### D7. Retry próprio em vez de tenacity

`RetryPolicy(retries, base=1.0, cap=30.0)` com `delay(n, rng) = rng.uniform(0, min(cap, base * 2**(n-1)))` ("full jitter") e `should_retry(result) = result.retryable` (o `ClassVar` já existe nos três tipos dos contratos). O laço tem uma dúzia de linhas em `execute.py` e usa o `Clock.sleep` injetado.

Alternativa: tenacity (citada na §6.1 do PRD). Rejeitada porque o retry aqui é sobre um *valor* devolvido (não uma exceção), com relógio e RNG injetados e o número de tentativas exposto no resultado; com tenacity isso vira `retry_if_result`, `sleep=` customizado e leitura de `statistics`, mais código que o laço e uma dependência a mais. `base` e `cap` são fixos nesta versão: nenhum caso de uso pede outros valores, e expor só `retries` mantém a config pequena. O PRD §6.1 é atualizado.

### D8. Rate limit por token bucket

`TokenBucket(rate=rate_limit_per_s, burst=max(1, floor(rate)))`, compartilhado pelos workers, com `async acquire()` chamado antes de cada tentativa (retries incluídos: um retry é uma chamada a mais ao provider por trás do target). Implementado com o `Clock` injetado e um `asyncio.Lock`, sem tarefa de reabastecimento: cada `acquire` calcula os tokens pelo tempo decorrido e dorme o que falta.

### D9. Interpolação de `${VAR}`

Função pura `interpolate(value, environ, field) -> str` com o regex `\$\$\{|\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$\{`: `$${` vira `${`; `${NOME}` vira o valor; um `${` que não fecha ou com nome inválido é erro. Aplicada só a `target.env` e `target.headers` (spec), gerando uma cópia "resolvida" da config de target que só os adapters veem; a `SuiteConfig` original, sem segredos, é a que vai para o `config_hash`. Todos os erros de interpolação são acumulados e reportados juntos, no mesmo formato de `Issue` do loader (arquivo e caminho do campo).

Alternativa: interpolar a config inteira no loader (o PRD não pede; estender para outros campos depois é compatível) ou suportar `${VAR:-padrão}` (sem caso de uso).

### D10. `config_hash` e montagem do `RunArtifact`

`config_hash = "sha256:" + sha256(canonical_json(config.model_dump(mode="json")))`, reaproveitando `canonical_json` de `magistrate.datasets.hashing`. Sem prefixo de versão do algoritmo: diferente do `dataset_hash`, ele não é chave de cache nem precisa ser estável entre versões do Magistrate (padrões novos na config mudam o hash, o que é correto: a config efetiva mudou). A change 7 pode refinar o que entra no hash (ex.: excluir `run.concurrency`), registrando numa ADR.

- `run_id` é um ULID gerado no início com o relógio e o RNG injetados (`ulid.py`, ~20 linhas: 48 bits de milissegundos + 80 bits aleatórios em Crockford base32). O mesmo `run_id` vai em todo `CaseRequest`.
- `CaseResult` por par, com `latency_ms` da última tentativa e `scores={}`; `infra_error=InfraError(detail, attempts, kind)` quando o último `TargetResult` não é `Executed`. `aggregates={}`, `git=None`, `target_version=None` (change 7).
- O `run.json` é escrito com `model_dump_json(indent=2)` num arquivo temporário no mesmo diretório e renomeado, para nunca deixar um `run.json` parcial. `--out` existente é recusado antes de executar (spec); a imutabilidade completa (recusar reescrita em qualquer caminho, diretório de runs) é da change 7.

### D11. Contratos alterados (magistrate-contracts 0.3.0)

| Contrato | Mudança | `schema_version` | Pacote |
|---|---|---|---|
| `SuiteConfig` (`RunConfig`) | `retries: NonNegativeInt = 2`, `rate_limit_per_s: PositiveNumber \| None = None` | continua `1` | `0.2.0` → `0.3.0` |
| `RunArtifact` (`InfraError`) | `kind: Literal["infra_failure", "timeout", "protocol_violation"] \| None = None` | continua `1` | idem |

Campos opcionais novos são versão menor (ADR-0002). `kind` é opcional para que um `run.json` gravado pela 0.2.0 continue válido. `CaseRequest` e `CaseOutcome` não mudam, então o protocolo do target e a tag que o Chronicle fixa continuam valendo. Regenerar `schemas/suite-config.v1.schema.json` e `schemas/run.v1.schema.json`, e incluir `kind` num exemplo de `run.json`. Um `magistrate.yaml` com `retries` lido por um Magistrate com contracts 0.2.0 falha com "campo desconhecido", o comportamento desejado para formatos escritos por pessoas.

### D12. `examples/simple-agent`

Pacote Python pequeno, fora do workspace (não é membro do uv workspace e não é instalado): `examples/simple-agent/simple_agent/app.py` com `async def run(request: CaseRequest) -> CaseOutcome` e `simple_agent/__main__.py` que lê o stdin, chama a mesma lógica e escreve no stdout. O agente é uma regra determinística (classifica a intenção de uma mensagem de suporte por palavras-chave e devolve a "tool" escolhida), útil depois como alvo das métricas da change 4. As configs `magistrate.python.yaml` e `magistrate.shell.yaml` (com `command: ["python", "-m", "simple_agent"]`) apontam para o mesmo `datasets/cases.jsonl` de 50 casos.

Falhas transitórias: com `SIMPLE_AGENT_FLAKY_DIR` e `SIMPLE_AGENT_FLAKY_RATE` definidos, a primeira tentativa de um par cujo `sha256(case_id, repetition)` cai abaixo da taxa cria um arquivo marcador no diretório e falha (exit 1 no shell, `RuntimeError` no Python); a tentativa seguinte encontra o marcador e executa. O marcador em disco é o que permite o estado entre processos no transporte shell, e o hash torna a escolha determinística. Os testes do critério de pronto geram a config shell com `sys.executable` no lugar de `python`, para não depender do `PATH`.

### D13. Novo ADR: sim

`docs/adr/0004-runner-execution-model.md`: taxonomia de falhas (`Executed` / `InfraFailure` / `ProtocolViolation` / timeout) e o que é repetido; backoff com full jitter e parâmetros fixos; latência da última tentativa sem esperas; `error_rate` só com erros de infraestrutura (falha do agente é resultado, não erro da run); o slot de concorrência ocupado durante o backoff; encerramento por grupo de processos. Essas regras ficam gravadas em todo `run.json` e mudam o que a estatística da change 6 compara (ex.: se um par com `infra_error` entra ou não na comparação pareada).

## Risks / Trade-offs

- [`error_rate` não mostra quantos casos o agente falhou] → É intencional: `error_rate` mede a saúde da execução (pares sem outcome, que a estatística da change 6 trata como dado faltante), e falha do agente é qualidade, medida pelas métricas (ex.: `builtin.field` sobre `outcome.error`). O resumo da CLI mostra as duas contagens, e o `run.json` mantém `infra_error` e `outcome.error` separados por caso.
- [Custo subestimado quando o target não reporta `cost_usd`] → O resumo diz "custo reportado", e a estimativa por tabela de preços fica explicitamente fora de escopo; o Chronicle reporta o custo pelo gateway (RUN-04).
- [Target Python roda no mesmo processo: um agente que bloqueia o loop (I/O síncrono) trava todos os casos e o timeout] → Documentar que o target Python precisa ser assíncrono de verdade e recomendar o shell para agentes reais; o próprio PRD usa shell para o Chronicle.
- [`sys.path` alterado pelo target Python] → Só o diretório da config é inserido, uma vez, e só quando o target é Python.
- [Grupos de processos não existem no Windows] → Fora do NFR-08; o adapter shell falha no `prepare` com uma mensagem clara em plataformas sem `os.killpg`.
- [Testes de subprocesso e timeout lentos ou instáveis no CI] → Timeouts curtos (≤ 1 s) só nos testes do adapter shell; orquestração, backoff e rate limit testados com relógio falso e targets em memória.
- [Backoff ocupando o slot reduz a vazão quando há muitas falhas] → É intencional (D2) e só afeta runs já degradadas; com `retries: 2` o pior caso por par é ~3 s de espera.

## Migration Plan

Nenhuma migração de dados. Configs existentes continuam válidas (os campos novos têm padrão), e um `run.json` sem `infra_error.kind` continua legível. A tag `contracts-v0.3.0` é criada no commit da mudança de contrato; o Chronicle não precisa atualizar a sua.

## Decisões fechadas para o apply

Revisadas depois da proposta; o apply segue estas, sem reabrir:

| # | Decisão | Escolha | Por quê |
|---|---|---|---|
| 1 | Retry | Laço próprio (D7), sem tenacity; PRD §6.1 atualizado | Retry sobre valor devolvido, com relógio e RNG injetados e `attempts` no resultado: o laço é menor que a configuração do tenacity e testável sem `sleep` real |
| 2 | `run.json` nesta change | Sim, válido pelo `RunArtifact`, com `scores`/`aggregates` vazios e `git`/`target_version` nulos (D10) | Sem artefato o critério de pronto não é verificável pela CLI; a change 7 adiciona imutabilidade, `git` e relatórios sem mudar o formato |
| 3 | `error_rate` | Só pares com `infra_error` | Separa saúde da execução de qualidade do agente; misturar os dois faria uma regressão de qualidade parecer instabilidade de infraestrutura, e a change 6 precisa saber exatamente quais pares não têm outcome |
| 4 | Rate limit | Sobre as tentativas ao target, retries incluídos (D8) | O runner não enxerga os providers por trás do target; o limite por provider é do cliente do juiz (change 5) |
| 5 | Target Python | Só `async def`; função síncrona é erro de preparo (D6) | Uma função síncrona bloquearia o event loop e o timeout não conseguiria interrompê-la; agentes síncronos usam o target shell |
