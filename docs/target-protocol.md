# Protocolo do target

Como o runner do Magistrate conversa com o sistema sob teste (o *target*) quando ele roda fora
do processo. É a referência para quem implementa um target em outro repositório, como o
`chronicle eval-case` (PRD §7.5, CH-1).

Os modelos vivem em `magistrate-contracts` (versão 0.10.0, tag `contracts-v0.10.0`; o protocolo do
target é o mesmo desde a 0.1.0, então um target fixado em `contracts-v0.1.0` continua válido), e os schemas
gerados a partir deles estão em [`schemas/`](../schemas/). Os exemplos citados aqui estão em
[`schemas/examples/`](../schemas/examples/) e são validados pelos schemas no CI.

## Mensagens

Os dois transportes trocam as mesmas duas mensagens, em JSON UTF-8, sem envelope:

| Mensagem | Direção | Schema | Exemplo |
|---|---|---|---|
| `CaseRequest` | runner → target | [`case-request.v1.schema.json`](../schemas/case-request.v1.schema.json) | [`case-request.v1.json`](../schemas/examples/case-request.v1.json) |
| `CaseOutcome` | target → runner | [`case-outcome.v1.schema.json`](../schemas/case-outcome.v1.schema.json) | [`case-outcome.v1.json`](../schemas/examples/case-outcome.v1.json) |

### `CaseRequest`

| Campo | Tipo | Significado |
|---|---|---|
| `schema_version` | `1` | Versão do formato. Omitido vale `1`. |
| `run_id` | ULID | Run a que o caso pertence. |
| `case` | objeto | O caso do dataset: `id`, `input`, `expected`, `tags`, `metadata`. |
| `mode` | `live` \| `replay` \| `hybrid` \| `fake` | Como executar (padrão `live`). Um target que não suporta o modo pedido roda em `live`. |
| `repetition` | inteiro ≥ 0 | Índice da repetição do caso (padrão 0). |
| `trace_context` | objeto ou ausente | `traceparent` (W3C) e `tracestate` opcional, para aninhar o trace do target no span do caso. |
| `baseline_trace_ref` | objeto ou ausente | `trace_ref` do mesmo caso e repetição na run de baseline (`magistrate run --baseline`), só no modo `hybrid`; ausente quando a baseline não tem trace do caso, e o target roda esse caso ao vivo. |

### `CaseOutcome`

| Campo | Tipo | Significado |
|---|---|---|
| `schema_version` | `1` | Omitido vale `1`. |
| `case_id` | string ou ausente | Se presente, precisa ser igual a `case.id` do request. |
| `output` | qualquer JSON | A resposta do agente. |
| `usage` | objeto | `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens` (inteiros ≥ 0) e `cost_usd` (≥ 0). Campo ausente significa "não reportado", e não zero; o runner estima o que faltar. |
| `measurements` | objeto de números | Medições brutas finitas, ex.: `tests_passed`, `reviewer_score`, `iterations`. Booleanos não são aceitos: use 0 e 1. |
| `trace_ref` | objeto ou ausente | `system`, `id` e `url` opcional (http ou https), preservada como veio. |
| `error` | objeto ou nulo | `type` e `message`: o agente falhou, mas o caso foi executado. |

### Trajetórias e execuções importadas

Não fazem parte do protocolo do target: são os contratos dos plugins de resolver e de importador
(desde a 0.10.0), que um sistema como o Chronicle implementa e registra por entry point (ver
[`chronicle-integration.md`](chronicle-integration.md)).

| Contrato | Para que serve | Schema |
|---|---|---|
| `Trajectory` | Os passos de uma execução, devolvidos por um `TraceResolver` | [`trajectory.v1.schema.json`](../schemas/trajectory.v1.schema.json) |
| `RecordedExecution` | Uma execução gravada a importar como caso, devolvida por um `RunImporter` | [`recorded-execution.v1.schema.json`](../schemas/recorded-execution.v1.schema.json) |

## Transporte shell

O runner executa o comando da config (`target.command`), escreve um `CaseRequest` no stdin e
fecha o stdin.

- O target escreve **um único** `CaseOutcome` no stdout, opcionalmente seguido de espaço em branco.
- **Todo log vai para o stderr.** Uma linha de log no stdout é violação de protocolo.
- Exit code 0: o caso foi executado, mesmo que o agente tenha falhado (registre em `error`).
- Exit code diferente de 0, inclusive morte por sinal: falha de infraestrutura, e o runner tenta
  de novo.

## Transporte HTTP

O target expõe `POST /v1/cases:run`, com o `CaseRequest` no corpo e o `CaseOutcome` na resposta,
ambos `application/json`. O contrato está em
[`target-http.v1.openapi.json`](../schemas/target-http.v1.openapi.json) (OpenAPI 3.1), que
referencia os mesmos dois schemas do transporte shell.

## Classificação das respostas

O pacote expõe a regra como funções puras, para que o runner e os testes de um target usem a
mesma: `magistrate_contracts.classify_shell(request, exit_code, stdout)` e
`magistrate_contracts.classify_http(request, status, body)`.

| Resposta | Classificação | Retry |
|---|---|---|
| exit 0 / HTTP 200 com `CaseOutcome` válido | `Executed` | não |
| exit 0 / HTTP 200 com corpo vazio, que não é JSON, ou que não valida como `CaseOutcome` | `ProtocolViolation` | não |
| exit 0 / HTTP 200 com `schema_version` não suportado | `ProtocolViolation` | não |
| exit 0 / HTTP 200 com `case_id` diferente do `case.id` do request | `ProtocolViolation` | não |
| exit ≠ 0 | `InfraFailure` | sim |
| HTTP 408, 429 ou 5xx | `InfraFailure` | sim |
| qualquer outro status HTTP | `ProtocolViolation` | não |

Quando o outcome vem sem `case_id`, a classificação preenche com o `case.id` do request. Um
timeout é aplicado por quem executa o target e conta como `InfraFailure`.

## Como o runner executa o target

O que o `magistrate run` faz com cada par (caso, repetição). As regras e o porquê estão na
[ADR-0004](adr/0004-runner-execution-model.md).

- **Diretório e ambiente (shell).** O comando roda sem passar por um shell, no diretório
  `target.cwd` relativo ao `magistrate.yaml` (ou no próprio diretório da config), com o ambiente
  do runner mais as variáveis de `target.env`. Um primeiro elemento com `/` (`./agent`) é
  resolvido contra esse diretório; sem `/`, é procurado no `PATH`. Comando inexistente é erro
  antes do primeiro caso.
- **Segredos.** `${NOME}` em `target.env` e `target.headers` é trocado pela variável de ambiente
  `NOME` antes do primeiro caso (`$${` vira `${` literal). Os valores nunca vão para o
  `run.json` nem para a saída da CLI.
- **Timeout por tentativa.** Cada tentativa tem `run.timeout_s` segundos. No shell, o target roda
  num grupo de processos próprio: ao fim de toda tentativa (sucesso, timeout ou Ctrl-C), o grupo
  inteiro recebe SIGTERM e, se não terminar em 5 segundos, SIGKILL. Processos filhos do seu
  target também são encerrados; não deixe trabalho em segundo plano contando com eles. Como o
  stdout é lido até o fim, um filho que herda o stdout e continua vivo segura a tentativa até o
  timeout.
- **Retries.** Falha de infraestrutura e timeout são repetidos até `run.retries` vezes (padrão
  2), com espera aleatória entre 0 e `min(30, 2^(n-1))` segundos antes da tentativa `n + 1`.
  Violação de protocolo e `error` no outcome não são repetidos. Um target que não é idempotente
  precisa tolerar receber o mesmo `case.id` e `repetition` mais de uma vez.
- **Concorrência.** Até `run.concurrency` tentativas ao mesmo tempo e, com `run.rate_limit_per_s`,
  no máximo esse número de inícios por segundo, retries incluídos.
- **stderr.** Os últimos 4 KiB do stderr de uma tentativa que falhou aparecem na saída de erro da
  CLI e nunca no `run.json`. O stdout é limitado a 16 MiB.
- **Uso.** `usage` e `measurements` vão para o `run.json` como vieram; campo ausente continua
  ausente.
- **Trace (RUN-05).** Cada tentativa leva um `trace_context` W3C novo, também na variável
  `TRACEPARENT` (e `TRACESTATE`) no shell e no header `traceparent` (e `tracestate`) no HTTP. As
  tentativas de uma run compartilham o `trace_id` e têm spans distintos. Esses valores sobrepõem
  o que estiver em `target.env`, `target.headers` ou no ambiente do runner; se o runner roda com
  um `TRACEPARENT` válido, a run herda o `trace_id` e as flags dele. Detalhes na
  [ADR-0010](adr/0010-trace-context-and-execution-mode.md).
- **Modo (RUN-06).** `mode` é o modo efetivo da run: o pedido por `magistrate run --mode` (ou
  `target.mode`) quando o target o declara, ou `live`. Declare em `target.modes` os modos que o
  seu target suporta além de `live` e de `target.mode`; um modo não declarado roda em `live`,
  com aviso, e o `run.json` grava o modo efetivo.

## Versão e compatibilidade

Detalhes em [ADR-0002](adr/0002-contract-versioning.md).

- Cada contrato tem o seu `schema_version`. Uma versão não suportada é rejeitada com uma
  mensagem que diz a versão recebida e as aceitas.
- `magistrate-contracts` segue SemVer: campo opcional novo é versão menor; qualquer mudança
  incompatível sobe o `schema_version` e a versão maior.
- `CaseRequest` e `CaseOutcome` **descartam campos desconhecidos**, para que um lado numa versão
  menor mais nova não quebre o outro. Por isso um erro de digitação no outcome (`mesurements`)
  não falha na leitura: **valide o seu adapter nos testes contra o schema com
  `additionalProperties: false`**, ou com os modelos do pacote mais uma checagem dos campos
  que você escreve.

### Regras que só os modelos verificam

JSON Schema não expressa algumas regras. Elas valem quando se valida com os modelos do pacote e
estão também na descrição do schema afetado:

| Contrato | Regra |
|---|---|
| `SuiteConfig` | nomes de métrica únicos |
| `RunArtifact` | cada par (`case_id`, `repetition`) aparece uma vez em `cases` |
| `RunArtifact` | todo intervalo de confiança tem `low <= high` |
| `CaseOutcome` no protocolo | `case_id`, se presente, igual ao do request (verificado por `classify_*`) |

## Dependendo dos contratos em outro repositório

Enquanto os repositórios forem privados, use a fonte git do uv fixada pela tag:

```toml
[project]
dependencies = ["magistrate-contracts"]

[tool.uv.sources]
magistrate-contracts = { git = "https://github.com/thteixeirap/magistrate", subdirectory = "packages/contracts", tag = "contracts-v0.10.0" }
```

O pacote só depende de `pydantic`. O guia da integração do Chronicle, com o adapter de
referência, está em [`chronicle-integration.md`](chronicle-integration.md).
