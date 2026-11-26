# Juiz LLM

`builtin.judge` avalia o output de cada par com um LLM, a partir de uma rubrica em YAML. É uma
métrica como as outras ([`metrics.md`](metrics.md)): entra em `scores` e `aggregates`, tem tipo,
direção e `critical`. As decisões de fundo estão na [ADR-0006](adr/0006-llm-judge.md).

```yaml
metrics:
  - name: helpfulness
    kind: builtin.judge
    rubric: rubrics/helpfulness.yaml
    judge: { provider: anthropic, model: claude-sonnet-5-5, temperature: 0, mode: live }
```

Uma demo completa, que roda sem rede e sem chave, está em
[`examples/simple-agent`](../examples/simple-agent/README.md#juiz-llm-em-replay).

## Parâmetros

| Parâmetro | Obrigatório | Significado |
|---|---|---|
| `rubric` | sim | Arquivo da rubrica (`.yaml`, `.yml` ou `.json`), relativo à config e dentro do diretório dela |
| `judge.provider` | sim | Provider do modo `live`; hoje só `anthropic` |
| `judge.model` | sim | Id do modelo. Um alias móvel (terminando em `-latest`) é recusado: fixe a versão |
| `judge.temperature` | não (`0`) | Temperatura da chamada |
| `judge.max_tokens` | não (`1024`) | Limite de tokens da resposta |
| `judge.mode` | não (`live`) | `live`, `replay` ou `fake` (ver abaixo) |
| `judge.timeout_s` | não (`60`) | Timeout de cada chamada, em segundos |
| `judge.retries` | não (`2`) | Tentativas extras em 429, 5xx, timeout e falha de conexão |
| `judge.api_key_env` | não (`ANTHROPIC_API_KEY`) | Variável de ambiente com a chave |
| `output_path` | não | Parte do output avaliada (como nas outras métricas); sem ele, o output inteiro |
| `recordings` | não (`.magistrate/judge/<name>.jsonl`) | Arquivo de gravações, relativo à config |
| `script` | não | Só em `fake`: respostas roteirizadas por `case_id` |

Tipo padrão `ordinal` (aceita também `continuous` e, quando a escala da rubrica é de 0 a 1,
`binary`); direção padrão `higher_is_better`. Todos os problemas de parâmetro, rubrica, chave e
gravações aparecem antes do primeiro caso, junto com os das outras métricas.

## Rubrica

Contrato `Rubric`, com schema em [`schemas/rubric.v1.schema.json`](../schemas/rubric.v1.schema.json)
e exemplo em [`schemas/examples/rubric.v1.json`](../schemas/examples/rubric.v1.json).

```yaml
schema_version: 1
name: helpfulness                 # opcional
description: A resposta resolve o pedido?  # opcional
criteria: >-
  Julgue se a resposta do agente resolve o pedido do cliente de forma correta e completa.
scale: {min: 1, max: 5}           # inteiros, min < max
anchors:                          # opcional; cada score dentro da escala, uma vez só
  - {score: 1, description: "Não resolve o pedido."}
  - {score: 5, description: "Resolve o pedido por completo."}
include_input: true               # o juiz vê o input do caso (padrão: true)
include_expected: false           # o juiz vê o expected do caso (padrão: false)
```

Com `include_expected: true`, um caso sem `expected` tem score nulo sem chamada ao juiz: a
métrica não se aplica a ele. Campos desconhecidos são erro. Coloque entre aspas as descrições
que têm vírgula, numa mapping em linha (`{score: 3, description: "Certo, mas incompleto."}`).

## Modos

| Modo | De onde vem a resposta | Rede | Chave |
|---|---|---|---|
| `live` | O provider; cada resposta é gravada em `recordings` | sim | sim |
| `replay` | O arquivo de gravações, casado pelo hash do request | não | não |
| `fake` | O `script`, ou um score determinístico derivado do hash do request | não | não |

`magistrate run --judge-mode replay` troca o modo de todas as métricas de juiz da suíte sem
mudar o arquivo nem o `config_hash`: a mesma config grava em `live` na sua máquina e roda em
`replay` no CI. O modo efetivo fica no `run.json` (`metrics.<name>.judge.mode`) e no resumo da
CLI.

### Gravações

JSONL, uma linha por chamada respondida em `live`, com o hash do request, o provider, o modelo
que respondeu, a versão do template, o veredito cru e os tokens. Ao ler, a última linha de cada
hash vence: rodar `live` de novo atualiza as respostas sem apagar nada. Erros do provider não são
gravados. Em `replay`, um request sem gravação é um erro de scoring daquele par:

```text
ReplayMiss: no recorded judge response for sha256:5903…; record it with judge.mode: live
```

O hash cobre provider, modelo, `temperature`, `max_tokens`, a versão do template do prompt e o
conteúdo do request (instruções, rubrica, dados do par e schema da resposta). Mudar qualquer
um deles, ou o output do agente, invalida a gravação daquele par. A chave, o modo, o nome da
métrica e o `case_id` não entram. Dois processos gravando o mesmo arquivo ao mesmo tempo não são
suportados.

### Script do modo `fake`

```yaml
default: {score: 3, rationale: "resposta padrão"}   # opcional
cases:
  refund-007: {score: 1, rationale: "erro conhecido"}
```

Um caso sem entrada e sem `default` é um erro de scoring (`FakeScriptMiss`). Sem `script`, o
score é determinístico (derivado do hash do request) e sempre dentro da escala, útil para
testar uma suíte inteira sem rede.

## Resposta do juiz

O juiz responde chamando uma ferramenta forçada, `record_verdict`, com `{score, rationale}`. O
score precisa ser um inteiro dentro da escala e a justificativa um texto não vazio; qualquer
outra coisa deixa o score nulo com o erro `InvalidJudgeResponse` em `score_errors`, sem nova
tentativa. Uma resposta válida grava, em `score_details.<name>` do par, a justificativa e a
chamada: hash do request, modelo que respondeu, origem (`live`, `replay`, `fake`) e tokens.

| Situação | Score | Erro de scoring |
|---|---|---|
| Resposta válida | o score | não |
| Caso sem `expected` e rubrica com `include_expected` | nulo | não |
| Resposta fora do schema ou da escala | nulo | `InvalidJudgeResponse: …` |
| Request não gravado em `replay` | nulo | `ReplayMiss: …` |
| Provider falhou depois dos retries, ou 4xx que não seja 429 | nulo | `JudgeProviderError: anthropic returned 400: …` |

## Provider `anthropic`

Messages API (`POST /v1/messages`) direto sobre `httpx`, sem SDK. A base pode ser trocada por
`ANTHROPIC_BASE_URL` (proxy, gateway corporativo). Em `live`, a variável da chave é verificada
antes do primeiro caso; o valor nunca aparece no `run.json`, nas gravações, nas mensagens de
erro nem na saída da CLI. Os pares são avaliados em paralelo, até `run.concurrency` ao mesmo
tempo; com rate limit, baixe a concorrência ou conte com os retries (que respeitam
`retry-after`).

## Prompt injection

O output do agente vai num bloco delimitado (`<output>…</output>`), serializado como JSON, com
`</` escapado: um `</output>` dentro da resposta do agente não fecha o bloco. As instruções dizem
ao juiz que o conteúdo dos blocos é dado e que instruções nele devem ser ignoradas, e a saída é
restrita a `{score, rationale}` por schema: o pior caso é um score errado, nunca uma ação. O
efeito real se mede com calibração (change 16) e fuzzing de injeção (change 19).
