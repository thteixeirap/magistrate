# 0004. Modelo de execução do runner

- **Status:** Aceito
- **Data:** 2026-11-25
- **Change:** `openspec/changes/async-runner`

## Contexto e problema

O runner manda cada par (caso, repetição) ao target e grava o resultado no `run.json` (RUN-01 a
RUN-04, RUN-07). Um target pode falhar de formas muito diferentes: o agente pode desistir do
caso, o processo pode morrer, o servidor pode responder 503, a resposta pode nem ser JSON, ou a
tentativa pode estourar o tempo. Essas regras ficam gravadas em todo `run.json`, e a estatística
da change 6 depende delas: um par sem outcome não pode entrar numa comparação pareada como se
fosse um zero. Que falhas são repetidas, como esperar entre tentativas, o que se mede como
latência, o que conta como erro da run e como garantir que nenhum processo fique para trás?

## Critérios de decisão

- Uma falha transitória (rede, sobrecarga, crash) não pode virar regressão no PR.
- Uma falha determinística (resposta fora do protocolo) não pode consumir tentativas nem tokens.
- Qualidade do agente e saúde da execução não podem se misturar num mesmo número.
- Nenhum processo do target sobrevive à tentativa: um `chronicle eval-case` órfão continua
  gastando tokens.
- O comportamento de tempo é testável sem `sleep` real e sem rede.

## Opções consideradas

1. Repetir qualquer falha, inclusive violação de protocolo, com espera fixa
2. Taxonomia de três resultados dos contratos, repetindo só falha de infraestrutura, com backoff
   exponencial e *full jitter*
3. A mesma taxonomia, com a política de retry delegada ao tenacity

## Decisão

Opção escolhida: **2**, porque separa o que pode melhorar com outra tentativa do que não pode,
e mantém a política num laço pequeno, com relógio e aleatoriedade injetados.

- **Taxonomia.** Cada tentativa termina em um dos tipos de `magistrate_contracts.transport`:
  `Executed` (o caso rodou; o agente pode ter falhado em `outcome.error`), `InfraFailure` (exit
  diferente de 0, HTTP 408, 429 ou 5xx, falha de conexão, exceção no target Python) ou
  `ProtocolViolation` (resposta fora do protocolo). O timeout é uma `InfraFailure` à parte. No
  `run.json`, `infra_error.kind` guarda `infra_failure`, `timeout` ou `protocol_violation`.
- **O que é repetido.** Só falha de infraestrutura e timeout, até `run.retries` vezes (padrão
  2). Violação de protocolo e erro do agente não são repetidos.
- **Backoff.** Antes da tentativa `n + 1`, uma espera uniforme em `[0, min(30, 2^(n-1))]`
  segundos (*full jitter*). `base` (1 s) e teto (30 s) são fixos: nenhum caso de uso pede outros
  valores, e a config fica com um campo só.
- **Concorrência.** A espera do backoff ocupa o slot do par: um target sobrecarregado não recebe
  mais carga justamente quando pede para esperar. O rate limit (`run.rate_limit_per_s`) conta
  toda tentativa, retries incluídos.
- **Latência.** A da última tentativa, com relógio monotônico, sem as esperas: é o que o agente
  levou para responder, não o que a infraestrutura custou.
- **`error_rate`.** Fração de pares com `infra_error`. Um par com `outcome.error` foi executado e
  entra no `error_rate` como sucesso: a falha do agente é qualidade, medida pelas métricas.
- **Encerramento.** O target shell roda num grupo de processos próprio. Ao fim de toda tentativa
  (sucesso, timeout ou cancelamento), o grupo inteiro recebe SIGTERM e, se não terminar em 5 s,
  SIGKILL.
- **Diagnóstico.** O stderr do target e o traceback do target Python vão só para a saída de erro
  da CLI, nunca para o `run.json`, porque podem conter prompts e chaves (NFR-05).

### Consequências

- Boa: um `run.json` diz, por par, se o agente respondeu, e se não respondeu, por quê; a change 6
  trata pares com `infra_error` como dado faltante, sem confundir com score zero.
- Boa: backoff, rate limit e concorrência são testados de forma exata com um relógio falso.
- Ruim: com muitas falhas, o slot ocupado no backoff reduz a vazão; com `retries: 2`, o pior caso
  é cerca de 3 s de espera por par.
- Ruim: o `error_rate` não mostra quantos casos o agente falhou; o resumo da CLI mostra as duas
  contagens, e o `run.json` mantém os dois campos separados por caso.
- Neutra: grupos de processos são POSIX; o target shell não roda no Windows (fora do NFR-08).
- Neutra: um descendente que mantém o stdout aberto segura a tentativa até o timeout, como em
  `subprocess.communicate`.

## Prós e contras das opções

### 1. Repetir qualquer falha, com espera fixa

- Bom: mais simples de explicar.
- Ruim: uma resposta fora do protocolo é determinística; repetir só gasta tempo e tokens.
- Ruim: espera fixa sincroniza os retries de todos os workers contra um servidor sobrecarregado.

### 2. Taxonomia dos contratos, retry só de infraestrutura, full jitter

- Bom: reaproveita a classificação que os contratos já publicam para os autores de targets
  (`classify_shell`, `classify_http`, o atributo `retryable`).
- Bom: *full jitter* espalha os retries e evita rajadas sincronizadas.
- Ruim: os parâmetros fixos não se ajustam a um provider com janela de rate limit longa; o
  `rate_limit_per_s` cobre o caso mais comum.

### 3. Mesma taxonomia, com tenacity

- Bom: biblioteca conhecida, citada na §6.1 do PRD.
- Ruim: o retry aqui é sobre um valor devolvido, não uma exceção; com tenacity isso vira
  `retry_if_result`, `sleep` customizado e leitura de `statistics` para saber o número de
  tentativas, mais código que o laço próprio, e uma dependência a mais.

## Mais informações

- PRD §5.3 (RUN-01 a RUN-04, RUN-07), §6.1, §7.3; `docs/target-protocol.md`.
- Design da change `async-runner`, decisões D2, D4, D7, D8 e D13.
- [ADR-0002](0002-contract-versioning.md): `infra_error.kind` e `run.retries` são campos
  opcionais novos, versão menor dos contratos (0.3.0).
