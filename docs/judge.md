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
| `judge.provider` | sim | Provider do modo `live`; `anthropic` / [`openai-compatible`](chat-completions-judge.md) |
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

## Juiz de trajetória

Com `include_trajectory: true` na rubrica, o juiz vê também os passos que o sistema deu, não só
o output final (RSC-03, [ADR-0018](adr/0018-trajectories-and-run-import-plugins.md)):

```yaml
criteria: O agente rodou os testes cedo e parou quando passaram?
scale: {min: 1, max: 5}
include_trajectory: true
```

A suíte precisa dizer de onde vêm as trajetórias, um resolver por `trace_ref.system`:

```yaml
trace_resolvers:
  chronicle:
    kind: builtin.directory      # ou um plugin, ex.: example.chronicle
    params: {path: traces}       # lê traces/<id>.json no formato trajectory.v1
```

- O juiz busca a trajetória pelo `trace_ref` do outcome e a mostra num bloco `<trajectory>` entre
  `<input>` e `<output>`, em JSON canônico como os outros blocos (e tão inerte quanto eles). O
  `trace_ref` não entra no prompt: o `id` muda a cada execução e quebraria o `replay`. Se o
  resolver devolve ids que mudam a cada execução dentro dos passos, o `replay` de uma nova run
  não acha a gravação; omita ou normalize esses ids no resolver.
- Uma rubrica de trajetória numa suíte sem `trace_resolvers` é erro de config no `rubric` da
  métrica. Um outcome sem `trace_ref`, um sistema sem resolver ou uma falha do resolver deixam o
  score do par nulo, com o motivo em `score_errors`, sem chamar o juiz.
- Cada trajetória é buscada uma vez por run, mesmo com várias métricas. Trajetórias grandes
  entram inteiras no prompt (e no custo do juiz): o resolver decide o que devolve.
- `PROMPT_VERSION` continua 1: rubricas sem trajetória geram o mesmo request, e as gravações
  existentes seguem valendo.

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

## Comparação pareada

`magistrate judge pairwise <base> <head> --metric <nome>` pergunta ao juiz qual de dois outputs
atende melhor à rubrica, caso a caso, entre duas runs gravadas da mesma suíte (JDG-05). Não chama
o target e não escreve `run.json`. As decisões estão na [ADR-0016](adr/0016-pairwise-judge-and-calibration.md).

```bash
uv run magistrate judge pairwise base.json head.json -c magistrate.yaml --metric quality
```

`--metric` nomeia uma métrica `builtin.judge` da config; dela vêm a rubrica (só os `criteria`
entram no prompt: escala e âncoras são de nota absoluta), o provider, o modelo, o modo, as
gravações e o `output_path`. `--judge-mode` troca o modo como no `run`. As duas runs precisam ser
da suíte da config e ter o mesmo `dataset_hash`, igual ao do dataset.

- **Troca de posição.** Cada par (caso, repetição) é julgado duas vezes: base em `A` e head em `B`,
  e depois head em `A` e base em `B`. Cada resposta vira a preferência da head (`+1` ela vence,
  `-1` a base vence, `0` empate). Duas preferências iguais dão um par **consistente**; diferentes
  dão um par **inconsistente**, que conta como empate. A taxa de consistência mede o viés de
  posição do juiz: um juiz que responde sempre `A` tem consistência 0.
- **Resultado.** Vitórias, empates e derrotas da head, a consistência, a preferência média por
  caso (a média das repetições de cada caso, depois a média entre os casos) com o intervalo BCa na
  confiança, nas reamostras e na semente da config, e o veredito: `improved` (intervalo todo acima
  de 0), `regressed` (todo abaixo) ou `inconclusive` (inclusive com menos de 2 casos).
- **Pulados e erros.** Um par sem outcome em uma das runs (erro de infraestrutura) e, com
  `include_expected`, um caso sem `expected` são pulados, sem chamar o juiz. Uma resposta inválida
  (`InvalidJudgeResponse`), um `ReplayMiss` ou um erro do provider deixam o par sem preferência,
  com o erro no par; o aviso sai no stderr e o código de saída continua 0.
- **Saída.** Resumo legível no stdout; `--json` imprime o resultado completo (`verdict`, `wins`,
  `ties`, `losses`, `consistency`, `pairs`, provider, modelo, modo, hash da rubrica, versão do
  template pareado e os `run_id`); `--out <arquivo>` grava o mesmo JSON (recusa um arquivo que já
  existe). Código 0 quando termina, qualquer que seja o veredito: quem quiser bloquear usa
  `--json` e confere também `errors`. Com gravações desatualizadas em `replay`, todos os pares
  podem falhar e o veredito ainda é `inconclusive` com código 0: `inconclusive` com `judged` 0
  quer dizer que nada foi julgado, não que não há diferença.

O prompt pareado tem a sua própria versão (`PAIRWISE_PROMPT_VERSION`), e os outputs vão nos blocos
`<output_a>` e `<output_b>`, tratados como dado como no juiz pontual. As respostas são gravadas e
reproduzidas no mesmo arquivo de gravações da métrica, por hash do request. Em `fake`, o vencedor
vem do hash do request (o `script` só vale para notas). Custa 2 chamadas por par.

## Calibração

`magistrate judge calibrate --metric <nome> --labels <arquivo>` mede o quanto o juiz concorda com
rótulos humanos (JDG-06, PRD §9) e verifica a meta da §11: kappa ≥ 0,6.

```bash
uv run magistrate judge calibrate -c magistrate.yaml --metric quality --labels calibration/quality.yaml
```

O arquivo é um `CalibrationSet` (YAML ou JSON), contrato público com schema em
[`schemas/calibration-set.v1.schema.json`](../schemas/calibration-set.v1.schema.json) e exemplo em
[`schemas/examples/calibration-set.v1.json`](../schemas/examples/calibration-set.v1.json):

```yaml
schema_version: 1
rubric: tool-choice               # opcional; só informativo
items:
  - id: cal-001                   # único no conjunto
    input: {message: "Quero o reembolso do pedido 2001"}
    output: {tool: create_refund, args: {order_id: "2001"}}   # qualquer valor JSON, null inclusive
    expected: {tool: create_refund, args: {order_id: "2001"}} # opcional; a rubrica pode exigir
    label: 5                      # a nota humana, inteira, dentro da escala da rubrica
    note: "Tool e pedido certos." # opcional
```

Cada item é autocontido (não aponta para uma run), então os rótulos sobrevivem a runs apagadas.
Campos desconhecidos são erro. Um arquivo inválido, um `label` fora da escala da rubrica ou um item
sem o `expected` que a rubrica pede recusam a calibração antes de qualquer chamada, nomeando o
arquivo e o item. Cada item vira um par sintético e passa pelo mesmo scorer da métrica: o request
de um item com o mesmo `input`, `output` e `expected` de um par de uma run tem o mesmo hash, então
as gravações são compartilhadas.

| Medida | O que é |
|---|---|
| Kappa ponderado | Cohen's kappa com pesos quadráticos: a medida da meta. Em escalas ordinais, 4 contra 5 pesa menos que 1 contra 5 |
| Kappa | Cohen's kappa sem pesos |
| Spearman | Correlação de postos entre rótulo e nota |
| Concordância exata | Fração de itens com a mesma nota |
| Matriz de confusão | Rótulo humano (linhas) por nota do juiz (colunas), sobre todas as notas da escala |

As medidas usam só os itens com nota do juiz; uma medida indefinida (notas constantes, nenhum item)
é nula, nunca 0 nem 1. A calibração **passa** quando o kappa ponderado é pelo menos `--min-kappa`
(padrão 0,6) e nenhum item ficou sem nota (resposta inválida, `ReplayMiss`, erro do provider);
senão o código de saída é 1. `--json` imprime o resultado completo, com a nota, a justificativa e
o erro de cada item.

### A demo, e o aviso sobre os rótulos

`examples/simple-agent/calibration/tool-choice.yaml` tem 36 itens para a rubrica
`rubrics/tool-choice.yaml`, cobrindo as âncoras 1, 3 e 5 e alguns 2 e 4. **São rótulos de
demonstração**, escritos à mão só para exercitar o comando sem rede, e as gravações do juiz vêm de
um provider roteirizado (`scripts/record_judge.py`), não de um modelo. O kappa que a demo mostra
(a verificação padrão exige pelo menos 0,6) prova que a mecânica funciona e que a meta é checada
em todo `make check`; **não** mede a qualidade de nenhum modelo. A calibração real roda em
`--judge-mode live` com rótulos de pessoas (follow-up).

```bash
uv run magistrate judge calibrate -c examples/simple-agent/magistrate.judge.yaml \
  --metric tool_choice --labels examples/simple-agent/calibration/tool-choice.yaml
```
