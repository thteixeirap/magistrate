## Context

Ver `proposal.md` (Why). O estado de partida:

- `magistrate-contracts` 0.3.0: `MetricConfig(name, kind, critical, direction="higher_is_better")` com `extra="allow"` (os parâmetros de cada `kind` são do plugin, NFR-04); `CaseResult.scores: dict[str, float | None]` e `RunArtifact.aggregates: dict[str, Aggregate(n, mean, ci)]` existem, mas o runner grava os dois vazios.
- O core tem `load_suite` (config, dataset com os casos em ordem e `Suite.root`), `run_suite` (executa os pares e devolve o `RunArtifact` montado por `build_artifact`) e a CLI `magistrate run`. O `Issue` do loader (`arquivo:linha: campo: mensagem`) é o formato de erro de config da CLI.
- `examples/simple-agent` já declara `builtin.tool_match` na config, que nenhum código interpreta; o output do agente é `{"tool", "args"}` e o `expected` tem o mesmo formato.
- Testes nunca chamam LLM real nem rede (spec `quality-gates`); cobertura mínima 85%. `jsonschema` já está no grupo `dev` (usado nos testes de contrato).

## Goals / Non-Goals

**Goals:**

- Um port de scorer em que as embutidas, os plugins de terceiros e o juiz LLM da change 5 entram do mesmo jeito, sem a orquestração saber qual é qual.
- Scores reprodutíveis: o mesmo `outcome` e o mesmo caso dão sempre o mesmo score, sem rede e sem estado entre pares, para que a change 12 (`rescore`) só precise reaplicar a mesma função a um `run.json` gravado.
- Erros de config descobertos antes do primeiro caso: uma run do Chronicle custa até 900 s por caso, e descobrir um regex inválido depois disso é inaceitável.
- O `run.json` autossuficiente para a change 6: tipo e direção resolvidos gravados no artefato, sem depender de qual versão de plugin está instalada na hora de comparar.

**Non-Goals:**

- Scoring concorrente ou em paralelo com a execução: as métricas desta change são CPU leve (200 casos × poucas métricas em milissegundos). A concorrência do juiz (rate limit por provider) é da change 5.
- Sandbox de plugins: um plugin roda no processo do Magistrate com a mesma confiança do target Python; é código que o dono da suíte instalou.
- Validar métricas em `magistrate dataset validate`: o comando continua só com config e dataset.

## Decisions

### D1. Módulos

```
magistrate/metrics/
├── base.py         # MetricType, Direction, Sample, Scorer (Protocol), MetricPlugin (Protocol), Score
├── registry.py     # MetricRegistry: embutidas + entry points `magistrate.metrics`, carregamento preguiçoso
├── resolve.py      # resolve_metrics(config, root, registry) -> tuple[ResolvedMetric, ...] | MetricConfigError
├── paths.py        # parse/select de caminhos (`args.order_id`, `steps.1`), sentinela MISSING
├── values.py       # igualdade de valores JSON, normalização e verificação do score pelo tipo
├── scoring.py      # score_results: scores e score_errors por resultado (assíncrono)
├── aggregate.py    # aggregates: n e mean por métrica, média por caso (puro)
├── decorator.py    # @metric -> FunctionMetric
└── builtin/
    ├── matching.py # exact_match, contains, regex
    ├── schema.py   # json_schema
    ├── rouge.py    # similarity (ROUGE-L)
    └── execution.py# field, cost, latency, no_error
```

`magistrate/__init__.py` reexporta `metric`, `Sample` e `MetricType`, a superfície do SDK (§9). `magistrate.metrics` exporta os protocolos para quem escreve plugins com parâmetros.

### D2. Protocolo do plugin e do scorer

Duas etapas, porque a validação dos parâmetros acontece uma vez (antes da run) e o score acontece por par:

```python
class MetricPlugin(Protocol):
    types: frozenset[MetricType]          # aceitos; contém `default_type`
    default_type: MetricType
    default_direction: Direction
    params: type[BaseModel] | None        # None = não aceita parâmetros
    def build(self, params: BaseModel | None, context: BuildContext) -> Scorer: ...

class Scorer(Protocol):
    def score(self, sample: Sample) -> float | bool | None | Awaitable[float | bool | None]: ...

@dataclass(frozen=True)
class Sample:
    case: Case            # com expected, tags e metadata
    outcome: CaseOutcome  # nunca None: pares com infra_error não chegam ao scorer
    latency_ms: float
    repetition: int
```

`BuildContext` tem `root` (o diretório da config, para `schema_file`) e o nome da métrica. `build` pode levantar `MetricParamError(param, message)` para problemas que o modelo Pydantic não expressa (regex que não compila, schema inválido). O motor aceita retorno síncrono ou aguardável (`inspect.isawaitable`), o que deixa o juiz da change 5 entrar como `Scorer` assíncrono sem mudar o protocolo.

Alternativas: classe base abstrata (força herança e importação do core em todo plugin; o `Protocol` aceita qualquer objeto com a forma certa); só funções (não há onde validar parâmetros uma vez nem compilar regex/schema antes da run).

### D3. Registro: embutidas em código, plugins por entry points

As embutidas ficam numa tabela no código (`builtin/__init__.py`), não em entry points do próprio core: o prefixo `builtin.` fica reservado por construção, e as embutidas funcionam mesmo num checkout sem metadados instalados. Os plugins vêm de `importlib.metadata.entry_points(group="magistrate.metrics")`.

- O registro lista os entry points sem carregá-los; `ep.load()` só acontece para os `kind`s usados na suíte (ou para todos, em `magistrate metrics list`). Erro de import vira `PluginLoadError` com o tipo da exceção, reportado como problema daquela métrica.
- Mesmo nome em duas distribuições (`ep.dist.name` diferente) → conflito; nome com `builtin.` vindo de entry point → conflito, ignorado. Conflitos só são erro quando o `kind` é usado.
- O objeto carregado precisa satisfazer `MetricPlugin` (verificação dos atributos, não `isinstance` de `Protocol` com dados); senão é erro de carregamento com a mensagem "não é um plugin de métrica".
- `MetricRegistry` recebe os entry points por parâmetro, com o padrão do ambiente; os testes constroem `EntryPoint(name, value, group)` apontando para módulos de teste, sem instalar pacotes (quando precisam da distribuição de origem, escrevem um `.dist-info` mínimo num diretório temporário e o leem com `importlib.metadata.distributions(path=...)`, só com API pública), e o critério de pronto usa um pacote instalado de verdade (D12).

Alternativa: entry points também para as embutidas (dogfooding). Rejeitada: exigiria tratar "a distribuição `magistrate` pode usar `builtin.`" como exceção e quebraria quando o core roda sem metadados.

### D4. Resolução e erros de config

`resolve_metrics(config, root, registry)` percorre todas as métricas e acumula problemas, sem parar no primeiro: busca o plugin, valida `type` contra `plugin.types`, valida `model_extra` da `MetricConfig` com `plugin.params` (o core rejeita todo parâmetro que o modelo não declara, pelo alias ou pelo nome, qualquer que seja o `extra` do modelo; as embutidas usam `MetricParams`, com `extra="forbid"` e `strict=True`; sem `params`, qualquer campo extra é erro) e chama `build`. Cada problema é um `Issue` do loader com `file=config_path` e `field=metrics[<i>].<param>`, e a mensagem começa pelo `name` da métrica, de modo que a CLI imprime no mesmo formato de `magistrate dataset validate`. O conjunto vira `MetricConfigError(issues)`.

`run_suite` resolve as métricas logo no início, antes de `target_factory` e `prepare`: um erro de métrica nunca sobe processo nem abre conexão. A CLI captura `MetricConfigError` como já captura `DatasetError` (código 1).

`ResolvedMetric(name, definition: MetricDefinition, scorer)` carrega a definição que vai para `RunArtifact.metrics`.

### D5. Caminhos e valor ausente

`paths.py` tem um parser próprio de ~30 linhas: segmentos separados por `.`, não vazios; segmento só com dígitos indexa lista, outro é chave de objeto; caminho vazio é erro de config. A seleção devolve o valor ou a sentinela `MISSING` (diferente de `None`, que é o `null` JSON). Chaves com `.` não são endereçáveis, documentado; nenhum caso de uso pede escape.

Regra comum das métricas de comparação (spec "Seleção do valor avaliado"): referência ausente (caso sem `expected` ou `expected_path` inexistente) → score `None` sem erro; valor do output `MISSING` → 0. A assimetria é intencional: faltar no output é erro do agente; faltar no `expected` é o dataset dizendo que a métrica não se aplica ao caso (datasets com expectativas parciais).

Alternativa: JSONPath/JMESPath (dependência e sintaxe grandes para o que é sempre "descer por chaves").

### D6. Igualdade e verificação por tipo

`values.json_equal(a, b, ignore_case)` recursivo: `bool` testado antes de número (em Python `True == 1`), `int`/`float` por valor, objetos por conjunto de chaves e valores, listas por posição; `ignore_case` usa `str.casefold` só quando os dois lados são strings, em qualquer profundidade.

`values.check(score, type)` normaliza o retorno do scorer: `None` passa; `bool` vira 1.0/0.0; número precisa ser finito; `binary` só {0, 1}; `ordinal` só inteiro (`4.0` vira `4`); qualquer outro valor levanta `ScoreTypeError`, tratado como erro de scoring (D9).

### D7. JSON Schema

`jsonschema.Draft202012Validator`, com `check_schema` no `build` (schema inválido = erro de config) e um `referencing.Registry` cujo `retrieve` sempre falha, para que nenhum `$ref` externo acesse a rede; um `$ref` não resolvível vira erro de scoring do par. `format` não é verificado (é anotação no draft 2020-12). `schema_file` é resolvido com `resolve_inside` do loader (`datasets/_paths.py`), as mesmas regras de `dataset.refs`, e lido como JSON estrito ou YAML estrito (`_json.loads_strict`, `_yaml`) pela extensão. `jsonschema` passa do grupo `dev` para as dependências do core.

### D8. ROUGE-L próprio

Tokens: `re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())`. LCS por programação dinâmica com duas linhas (memória O(min(n, m))), P = LCS/len(candidato), R = LCS/len(referência), F1 = 2PR/(P+R), com os casos de borda da spec. Sem dependência: `rouge-score` puxa `nltk` e `absl`, e a fórmula cabe em 30 linhas testáveis contra valores calculados à mão.

### D9. Scoring depois da execução

`run_suite` passa a ser: resolver métricas → preparar target → `run_cases` → `score_results` → `build_artifact`. `score_results(results, cases_by_id, metrics)` é assíncrono e recebe `CaseResult`s ainda sem scores (o formato do `run.json`, não o `PairResult` do runner): é o que o `rescore` (change 12) reaplica a um `run.json` gravado, e evita que `metrics` importe `runner`. Percorre os resultados em ordem (`case_id`, `repetition`) e as métricas na ordem da config, e devolve cada `CaseResult` com `scores` (uma chave por métrica, sempre) e `score_errors`.

- Par sem outcome (`infra_error`): todos os scores `None`, sem erro (spec).
- `Exception` no scorer ou `ScoreTypeError` → score `None` e `score_errors[name] = f"{type(exc).__name__}: {exc}"` truncado em 200 caracteres. `BaseException` (cancelamento, Ctrl-C) propaga.
- `build_artifact` recebe os scores, as definições e os agregados; `aggregate.py` calcula `n` e `mean` (spec "Agregados por métrica") só a partir dos `CaseResult`s, função pura que a change 6 estende com o IC.

Alternativa: scorar cada par assim que ele termina, dentro do worker. Rejeitada: acopla scoring e execução (um juiz lento ocuparia slots de concorrência do target), e a forma "outcomes gravados → scores" é exatamente a que o `rescore` (change 12) precisa reaproveitar.

### D10. Métricas embutidas

| `kind` | Parâmetros | Tipos aceitos (padrão) | Direção padrão |
|---|---|---|---|
| `builtin.exact_match` | `output_path`, `value` \| `expected_path`, `ignore_case` | binary | higher |
| `builtin.contains` | `output_path`, `value` \| `expected_path`, `ignore_case` | binary | higher |
| `builtin.regex` | `output_path`, `pattern` (obrigatório), `full_match`, `ignore_case` | binary | higher |
| `builtin.json_schema` | `output_path`, `schema` \| `schema_file`, `parse_json` | binary | higher |
| `builtin.similarity` | `output_path`, `value` \| `expected_path`, `method: rouge_l` | continuous | higher |
| `builtin.field` | `field` (obrigatório) | continuous, binary, ordinal (continuous) | higher |
| `builtin.cost` | — | continuous | lower |
| `builtin.latency` | — | continuous | lower |
| `builtin.no_error` | — | binary | higher |

Os modelos de parâmetros compartilham um `OutputParams` e um `ReferenceParams` (com o validador "nunca `value` e `expected_path` juntos"). `value` aceita qualquer valor JSON.

### D11. `@metric` no SDK

```python
@metric(type="binary")
def no_pii(sample: Sample) -> float:
    text = json.dumps(sample.outcome.output, ensure_ascii=False)
    return 0.0 if CPF.search(text) else 1.0
```

O decorador devolve um `FunctionMetric` (satisfaz `MetricPlugin`, `params=None`, `types={type}`) que também continua chamável como a função original, para teste unitário do plugin. `name` e `critical` não ficam no decorador: são da suíte (a mesma função pode ser crítica numa suíte e não em outra). A §9 do PRD mostra `@metric(name=..., kind="binary", critical=True)` com `(outcome, expected)`; o exemplo é atualizado para esta assinatura, e `kind` passa a ser só o identificador registrado, para não colidir com `MetricConfig.kind`.

### D12. Plugin de exemplo e critério de pronto

`examples/metric-plugin/` é a distribuição `magistrate-example-metrics` (módulo `example_metrics`), com `[project.entry-points."magistrate.metrics"]`:

- `example.no_pii` — função com `@metric(type="binary")`: 0 quando o output serializado contém CPF ou e-mail. No `simple-agent`, os casos `reset_password` devolvem o e-mail em `args`, então a métrica tem zeros e uns de verdade.
- `example.keyword_coverage` — plugin com parâmetros (`keywords: list[str]`, `output_path`), contínua: fração das palavras-chave presentes no valor selecionado.

Entra no ambiente de desenvolvimento pelo grupo `dev` da raiz, com `magistrate-example-metrics = { path = "examples/metric-plugin", editable = true }` em `[tool.uv.sources]`, sem ser membro do workspace (não é publicado com o Magistrate). O teste de ponta a ponta copia o `simple-agent`, escreve uma config com as duas métricas do plugin e as embutidas, roda `magistrate run` pela CLI e confere scores e agregados; outro teste confere `magistrate metrics list --json`. `tests/test_boundaries.py` ganha a regra "o core nunca importa `example_metrics`". O `mypy` passa a incluir `examples/metric-plugin`.

As configs do `simple-agent` trocam `builtin.tool_match` por: `tool_correct` (`builtin.exact_match`, `output_path: tool`, `expected_path: tool`, `critical: true`), `answer_correct` (`builtin.exact_match` do output inteiro), `no_error`, `cost` e `latency`.

### D13. CLI

- `magistrate metrics list [--json]` em `cli_metrics.py`: uma linha por `kind` (embutidas e entry points, carregando todos), colunas `kind`, `types`, `default_type`, `default_direction`, `distribution`, `status` (`ok`, `load_error: <TipoDaExceção>`, `conflict: <motivo>`). Tabela Rich no stdout; com `--json`, um array.
- `magistrate run`: `MetricConfigError` → código 1 com os `Issue`s; depois da run, um aviso por métrica com erros de scoring (`warning: metric no_pii: 2 pairs failed to score; first: KeyError: 'text'`); o resumo ganha uma tabela `metric / mean / n / score errors`, e o `--json` ganha `metrics: {name: {mean, n, score_errors}}`.

### D14. Contratos alterados (magistrate-contracts 0.4.0)

| Contrato | Mudança | `schema_version` | Pacote |
|---|---|---|---|
| `SuiteConfig` (`MetricConfig`) | `type: Literal["binary", "continuous", "ordinal"] \| None = None` (novo); `direction` passa de `= "higher_is_better"` para `\| None = None` | continua `1` | `0.3.0` → `0.4.0` |
| `RunArtifact` | `metrics: dict[str, MetricDefinition] = {}` (novo), com `MetricDefinition(kind, type, direction, critical)` | idem | idem |
| `RunArtifact` (`CaseResult`) | `score_errors: dict[str, NonEmptyStr] = {}` (novo) | idem | idem |

`MetricType` e `Direction` viram aliases públicos dos contratos, usados pela config, pelo `MetricDefinition` e pelo core. Todos os campos novos são opcionais: versão menor (ADR-0002). `direction` opcional não restringe valores aceitos (toda config válida na 0.3.0 continua válida) e o padrão efetivo continua `higher_is_better` para todo `kind` exceto `builtin.cost` e `builtin.latency`, que não existiam: nenhum consumidor jamais leu `direction` antes desta change, então não há significado anterior a preservar. `CaseRequest` e `CaseOutcome` não mudam. Regenerar `suite-config.v1.schema.json` e `run.v1.schema.json`, atualizar `schemas/examples/run.v1.json` (com `metrics`, scores e um `score_errors`) e adicionar exemplos inválidos (`type: percent`, `metrics.x.type` desconhecido).

### D15. Novo ADR: sim

`docs/adr/0005-metric-model.md`: protocolo em duas etapas (`build` uma vez, `score` por par), embutidas em código e plugins por entry points com `builtin.` reservado e conflitos só quando usados, score nulo vs zero (output ausente = 0, referência ausente = nulo, medição ausente = nulo, `infra_error` = nulo), erro de scorer como nulo registrado, verificação por tipo, e agregação pela média por caso. Essas regras mudam o que a change 6 compara (quais pares entram no teste pareado) e precisam estar escritas antes dela.

## Risks / Trade-offs

- [Score nulo por erro de scorer reduz o n da comparação e pode esconder uma regressão] → O erro fica em `score_errors` por caso e a CLI avisa com a contagem; a change 6 deve reportar o n efetivo por métrica e tratar `score_errors` como dado faltante visível no relatório, registrado na ADR-0005.
- [ROUGE-L é O(n·m) em Python puro: outputs de 10 mil tokens levam segundos por par] → Suficiente para respostas de agente típicas (centenas de tokens); documentado em `docs/metrics.md`, e uma versão otimizada ou por embeddings entra como plugin se houver caso de uso.
- [Mudar o conteúdo de um `schema_file` não muda o `config_hash`] → Fora de escopo explícito (change 7); o `dataset_hash` não cobre, então a documentação recomenda o schema inline quando a comparação entre runs importa.
- [Plugin executa código arbitrário no processo do Magistrate] → Mesmo modelo de confiança do target Python; plugins são instalados pelo dono da suíte. Carregamento preguiçoso evita que um plugin instalado e não usado tenha efeito.
- [`EntryPoint.dist` é `None` em alguns ambientes (entry points construídos à mão, metadados incompletos)] → Distribuição desconhecida é exibida como `?` e dois entry points sem `dist` com o mesmo nome contam como conflito.
- [Mensagem de erro de scorer pode conter trechos do output no `run.json`] → O `run.json` já contém o output inteiro; a mensagem é truncada em 200 caracteres e nunca inclui o stderr do target nem variáveis interpoladas.
- [`builtin.latency` usa a latência da última tentativa, sem as esperas de backoff] → É a regra da ADR-0004; documentada na referência da métrica.

## Migration Plan

Nenhuma migração de dados. Configs existentes continuam válidas; as do `simple-agent` passam a usar `kind`s que existem. Um `run.json` da 0.3.0 continua legível (`metrics` e `score_errors` vazios). A tag `contracts-v0.4.0` é criada no commit da mudança de contrato; o Chronicle não precisa atualizar a sua, porque o protocolo do target não mudou.
