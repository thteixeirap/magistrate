# Métricas

Cada métrica da suíte transforma o resultado de um par (caso, repetição) num score. As regras de
fundo — protocolo do plugin, score nulo vs zero, erro de scorer e agregação — estão na
[ADR-0005](adr/0005-metric-model.md). Esta página é a referência de uso.

```yaml
metrics:
  - { name: tool_correct, kind: builtin.exact_match, output_path: tool, expected_path: tool, critical: true }
  - { name: success, kind: builtin.field, field: tests_passed, type: binary }
  - { name: cost, kind: builtin.cost }
```

Campos comuns a toda métrica:

| Campo | Obrigatório | Significado |
|---|---|---|
| `name` | sim | Nome único na suíte; é a chave em `scores` e `aggregates` |
| `kind` | sim | O tipo registrado: `builtin.*` ou o nome do entry point de um plugin |
| `critical` | não (`false`) | Métrica crítica para o gate (aplicado na change 8) |
| `type` | não | `binary`, `continuous` ou `ordinal`; ausente, vale o padrão do `kind`. Só os tipos que o `kind` aceita |
| `direction` | não | `higher_is_better` ou `lower_is_better`; ausente, vale o padrão do `kind` |

Todos os outros campos são parâmetros do `kind`. Parâmetro desconhecido, ausente ou de tipo
errado, `kind` inexistente, regex que não compila ou JSON Schema inválido terminam o
`magistrate run` com código 1 **antes do primeiro caso**, com todos os problemas listados:

```text
error: 2 metric problems found
  magistrate.yaml: metrics[0].pattern: metric 'protocol': invalid regular expression: ...
  magistrate.yaml: metrics[1].field: metric 'success': missing required parameter
```

## Score nulo, zero e erro de scoring

| Situação | Score |
|---|---|
| Par com `infra_error` | nulo em todas as métricas |
| Campo do `output_path` não existe no output | 0 |
| Caso sem `expected`, ou `expected_path` inexistente nele | nulo (a métrica não se aplica) |
| Medição ou custo não reportado pelo target | nulo |
| Agente falhou (`outcome.error`) | avaliado com o output que houver (`null`, em geral 0) |
| Exceção no scorer, ou valor fora do tipo | nulo, com o erro em `score_errors` |

Um score `binary` só pode ser 0 ou 1, um `ordinal` só inteiro, e qualquer score precisa ser um
número finito; booleanos valem 1 e 0. `aggregates` tem `n` (casos com algum score não nulo) e
`mean` (média por caso das repetições, depois média entre os casos).

## Seleção do valor

As métricas que avaliam o output escolhem o valor com `output_path` (sem ele, o output inteiro).
As que comparam com uma referência usam `value` (um valor JSON literal) **ou** `expected_path` (um
caminho no `expected` do caso); sem nenhum dos dois, a referência é o `expected` inteiro.

Um caminho é uma sequência de segmentos separados por `.`: um segmento só com dígitos indexa uma
lista (`steps.1`), qualquer outro é uma chave de objeto (`args.order_id`). Chaves que contêm `.`
não são endereçáveis.

## Métricas embutidas

| `kind` | Parâmetros | Tipos aceitos (padrão) | Direção padrão |
|---|---|---|---|
| `builtin.exact_match` | `output_path`, `value` \| `expected_path`, `ignore_case` | binary | higher |
| `builtin.contains` | `output_path`, `value` \| `expected_path`, `ignore_case` | binary | higher |
| `builtin.regex` | `output_path`, `pattern` (obrigatório), `full_match`, `ignore_case` | binary | higher |
| `builtin.json_schema` | `output_path`, `schema` \| `schema_file`, `parse_json` | binary | higher |
| `builtin.similarity` | `output_path`, `value` \| `expected_path`, `method` | continuous | higher |
| `builtin.tool_name` | `output_path`, `value` \| `expected_path`, `tool_key`, `args_key`, `order` | binary | higher |
| `builtin.tool_args` | `output_path`, `value` \| `expected_path`, `tool_key`, `args_key`, `args_match` | binary | higher |
| `builtin.tool_steps` | `output_path`, `tool_key`, `args_key` | ordinal | lower |
| `builtin.field` | `field` (obrigatório) | continuous, binary, ordinal (continuous) | higher |
| `builtin.cost` | — | continuous | lower |
| `builtin.latency` | — | continuous | lower |
| `builtin.no_error` | — | binary | higher |
| `builtin.judge` | `rubric`, `judge` (obrigatórios), `output_path`, `recordings`, `script` | ordinal, continuous, binary (ordinal) | higher |

`builtin.judge` é o juiz LLM: rubrica, modos `live`/`replay`/`fake` e gravações estão em
[`judge.md`](judge.md).

### `builtin.exact_match`

1 quando o valor é igual à referência, 0 caso contrário. Igualdade de valores JSON: a ordem das
chaves não importa, `1` é igual a `1.0`, `true` nunca é igual a `1`. `ignore_case: true` compara
strings sem diferenciar maiúsculas, em qualquer profundidade.

### `builtin.contains`

1 quando a referência (string) aparece dentro do valor (string). Valor que não é string dá 0. Uma
referência que não é string é erro de config quando vem de `value` e erro de scoring do par quando
vem do `expected`. Aceita `ignore_case`.

### `builtin.regex`

1 quando `pattern` (sintaxe do módulo `re`) casa em qualquer posição do valor; com
`full_match: true`, precisa cobrir a string inteira. Valor que não é string dá 0. Aceita
`ignore_case`.

### `builtin.json_schema`

1 quando o valor é válido pelo JSON Schema (draft 2020-12). O schema vem de exatamente um entre
`schema` (inline) e `schema_file` (arquivo `.json`, `.yaml` ou `.yml`, relativo ao diretório da
config e dentro dele). Com `parse_json: true`, um valor string é lido como JSON antes (JSON
inválido dá 0). A validação nunca acessa a rede: um `$ref` remoto é erro de scoring. `format` não
é verificado. Mudar o conteúdo de um `schema_file` não muda o `config_hash` (change 7): quando a
comparação entre runs importa, prefira o schema inline.

### `builtin.similarity`

F1 do ROUGE-L entre o valor e a referência (strings), entre 0 e 1. Tokens: sequências de letras e
dígitos, depois de normalização Unicode NFKC e sem diferenciar maiúsculas. Dois textos sem tokens
dão 1; só um deles, 0. `method` só aceita `rouge_l` (o padrão). É O(n·m) em Python puro:
adequado a respostas de centenas de tokens; para textos muito longos ou similaridade semântica,
use um plugin.

### `builtin.tool_name`, `builtin.tool_args` e `builtin.tool_steps`

Métricas de tool calling (MET-05). Uma chamada é um objeto `{"tool": ..., "args": {...}}`; as
chaves se configuram com `tool_key` e `args_key` (por exemplo `name` e `arguments`). O valor
selecionado por `output_path` (e a referência, de `expected_path` ou do `expected` inteiro) é lido
como uma lista de chamadas: um objeto é uma lista de uma chamada, `null` e um caminho inexistente
são uma lista vazia. Argumentos que são uma string JSON (como na API da OpenAI) não são
decodificados. Um output que não tem essa forma vale 0 nas duas binárias; um `expected` malformado
é erro de scoring do par, e um caso sem `expected` fica sem score.

- `builtin.tool_name`: 1 quando a sequência de nomes das tools é igual à esperada. Com
  `order: any`, a ordem é ignorada e as repetições contam.
- `builtin.tool_args`: 1 quando há o mesmo número de chamadas e cada uma, na mesma posição, tem o
  mesmo nome e os mesmos argumentos (igualdade JSON do `exact_match`). Com `args_match: subset`, os
  argumentos esperados só precisam estar contidos nos do output.
- `builtin.tool_steps`: o número de chamadas do output, ordinal e menor é melhor; não precisa de
  `expected`. Um output que não é chamada, lista nem `null` é erro de scoring.

### `builtin.field`

O valor da medição `field` em `outcome.measurements` (MET-02), como `reviewer_score`,
`tests_passed` ou `iterations` do Chronicle. Medição ausente é score nulo, nunca zero. Declare
`type: binary` para medições 0/1 (um 0,5 vira erro de scoring) e `type: ordinal` para contagens.

### `builtin.cost`, `builtin.latency` e `builtin.no_error`

`builtin.cost` é o `usage.cost_usd` reportado (nulo quando não reportado); `builtin.latency`, a
latência do par em ms medida pelo runner (só a última tentativa, sem as esperas de backoff,
ADR-0004); `builtin.no_error`, 1 quando o outcome não tem `error`. Nenhuma aceita parâmetros.

## Escrevendo um plugin

Um plugin é um pacote Python que registra objetos no grupo de entry points `magistrate.metrics`;
o nome do entry point é o `kind` usado na config. O exemplo completo está em
[`examples/metric-plugin`](../examples/metric-plugin/).

```toml
[project.entry-points."magistrate.metrics"]
"acme.no_pii" = "acme_metrics:no_pii"
"acme.keyword_coverage" = "acme_metrics:keyword_coverage"
```

### Uma função: `@metric`

```python
import json
import re

from magistrate import Sample, metric

CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")


@metric(type="binary")  # direction="higher_is_better" por padrão
def no_pii(sample: Sample) -> float:
    text = json.dumps(sample.outcome.output, ensure_ascii=False)
    return 0.0 if CPF.search(text) else 1.0
```

`Sample` tem `case` (com `expected`, `tags` e `metadata`), `outcome` (nunca nulo: pares com
`infra_error` não chegam ao scorer), `latency_ms` e `repetition`. A função pode devolver um número,
um booleano ou `None` (sem score), e pode ser `async`. O objeto decorado continua chamável como a
função, para teste unitário. Uma métrica decorada não aceita parâmetros, e o tipo declarado é o
único que ela aceita.

### Com parâmetros: o protocolo `MetricPlugin`

Qualquer objeto com estes atributos é um plugin (não precisa herdar de nada):

```python
from pydantic import BaseModel, Field

from magistrate.metrics import BuildContext, MetricParamError, MetricParams, Sample, Scorer


class KeywordParams(MetricParams):  # extra="forbid", strict=True
    keywords: list[str] = Field(min_length=1)


class KeywordCoverage:
    types = frozenset({"continuous"})
    default_type = "continuous"
    default_direction = "higher_is_better"
    params = KeywordParams

    def build(self, params: BaseModel | None, context: BuildContext) -> Scorer:
        assert isinstance(params, KeywordParams)
        if any(not keyword.strip() for keyword in params.keywords):
            raise MetricParamError("keywords", "keywords must not be blank")
        return KeywordScorer(params.keywords)


keyword_coverage = KeywordCoverage()
```

- `build` roda uma vez, antes da run; `MetricParamError(param, mensagem)` vira erro de config
  apontando o parâmetro. `context.root` é o diretório da config (para ler arquivos) e
  `context.name`, o nome da métrica na suíte.
- `score(sample)` roda por par e pode devolver um aguardável (um juiz que chama uma API).
- Um parâmetro que o modelo não declara é sempre erro de config, qualquer que seja o `extra` do
  modelo. Herde de `MetricParams` (`strict=True`) para que tipos também não sejam convertidos em
  silêncio (`"0.5"` não vira `0.5`).
- Scores devem ser determinísticos e sem estado entre pares: o `rescore` (change 12) reaplica o
  scorer a um `run.json` gravado.

### Carregamento e conflitos

- Um plugin é importado só quando a suíte usa o seu `kind`: um plugin quebrado não afeta outras
  suítes.
- Dois pacotes registrando o mesmo `kind` é conflito: a suíte que o usa é recusada, nomeando os
  dois pacotes.
- O prefixo `builtin.` é reservado: um entry point de terceiros com ele é ignorado e aparece como
  conflito.

`magistrate metrics list` mostra todos os `kind`s do ambiente, com tipos, padrões, pacote de
origem e status (`ok`, `load_error: <Exceção>` ou `conflict: <motivo>`); `--json` imprime um
array.
