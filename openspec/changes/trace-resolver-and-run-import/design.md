## Context

O `run.json` guarda o `trace_ref` de cada par (`CaseOutcome.trace_ref`, `{system, id, url}`), e o relatório só o transforma em link. Métricas entram pela porta `MetricPlugin.build(params, BuildContext) -> Scorer` (ADR-0005), descobertas por entry point em `magistrate.metrics` (`MetricRegistry`, com o prefixo `builtin.` reservado e carga sob demanda). O `builtin.judge` monta o request em `judge/prompt.py` com blocos delimitados `<input>`, `<output>` e `<expected>`; o hash do request é a chave do `replay`, e `PROMPT_VERSION` está fixado por um teste de hash. `resolve_metrics` é chamado em três lugares: `runner/execute.py` (run), `rescore.py` e `judge/select.py` (calibração). O `config_hash` é o SHA-256 do `model_dump` da config (`runner/artifact.py`), e o `rubric_hash` é o do `model_dump` da rubrica: um campo novo com padrão mudaria os dois para todas as configs e rubricas existentes. O `fake_chronicle` não tem estado: o `task_id` é um hash de (`run_id`, caso, repetição). Pela §7.2 do PRD, o resolver e o importador reais ficam no Chronicle, que só depende de `magistrate-contracts` (ADR-0001).

## Goals / Non-Goals

**Goals:**

- O Chronicle implementa resolver e importador só com `magistrate-contracts`, e os registra por entry point (§7.2).
- Um juiz de trajetória funciona em `run` e em `rescore`, em `live`, `replay` e `fake`, com `replay` estável.
- Nenhuma config, rubrica ou request de juiz existente muda de hash.
- Importar a mesma coisa duas vezes não altera o dataset.

**Non-Goals:** ver "Fora de escopo" na proposta. Em particular, nenhum resolver real (rede ou banco) neste repositório.

## Decisions

### D1. Tipos públicos dos plugins no pacote de contratos

O Chronicle precisa construir `Trajectory` e `RecordedExecution` e implementar os dois plugins sem importar o core (ADR-0001). Por isso entram em `magistrate-contracts`: os modelos (`trajectory.py`, `recorded.py`) e os protocolos (`plugins.py`: `PluginContext`, `PluginParamError`, `TraceResolver`, `TraceResolverPlugin`, `RunImporter`, `RunImporterPlugin`). Protocolos são estruturais, então o Chronicle nem precisa importá-los para funcionar; eles existem para o mypy dele. `PluginContext` é um dataclass congelado (`root: Path`, `environ: Mapping[str, str]`), só biblioteca padrão, e a regra CT-01 (só Pydantic) continua valendo.

Alternativa descartada: reusar o `MetricPlugin` do core (modelo Pydantic de parâmetros + `BuildContext`). Isso obrigaria o Chronicle a importar o core. Por isso os plugins novos recebem `params` como mapeamento JSON cru e validam sozinhos, recusando com `PluginParamError(param, message)`. O custo é menos ergonomia do que nas métricas, e o ganho é a fronteira intacta.

Contratos novos ou alterados (todos com `schema_version` 1):

| Contrato | Mudança | Schema |
|---|---|---|
| `Trajectory`, `TrajectoryStep` | novos (`WireModel`: campos desconhecidos descartados) | `trajectory.v1` |
| `RecordedExecution` | novo (`WireModel`) | `recorded-execution.v1` |
| `SuiteConfig` | `trace_resolvers: dict[str, TraceResolverConfig]`, padrão vazio | `suite-config.v1` regenerado |
| `Rubric` | `include_trajectory: StrictBool = False` | `rubric.v1` regenerado |

Versão 0.9.0 → **0.10.0** (adições opcionais e contratos novos = menor), com tag `contracts-v0.10.0` depois do merge.

### D2. Resolver escolhido pelo `system` do `trace_ref`

`trace_resolvers` é um mapa `system -> {kind, params}`. Opções: (a) um resolver por suíte; (b) mapa por sistema; (c) o plugin declara os sistemas que atende. Escolhida **(b)**: um `run.json` pode misturar sistemas (um target que delega a outro), a escolha fica explícita na config, e dois plugins não brigam pelo mesmo sistema. `TraceResolverConfig` é um `ContractModel` (config escrita por pessoas, campos desconhecidos são erro), com `kind: NonEmptyStr` e `params: JsonObject = {}`.

### D3. Registro genérico por entry point, separado do de métricas

`magistrate/plugins.py` ganha um `EntryPointRegistry` pequeno, com as mesmas regras do `MetricRegistry`: prefixo `builtin.` reservado, conflito entre distribuições, carga sob demanda com erro memorizado, sugestão por `difflib` e um `_shape_problem` mínimo (o objeto carregado não pode ser uma classe e precisa ter `build` chamável). Os grupos são `magistrate.trace_resolvers` (embutido `builtin.directory`) e `magistrate.importers` (embutido `builtin.jsonl`). O `MetricRegistry` não é refatorado para usar o registro novo: ele tem regras próprias (tipos, direção, `describe` para `metrics list`), e mexer nele nesta change só traria risco. Fica registrado como possível limpeza.

### D4. Montagem dos resolvers fora de `resolve_metrics`, problemas na mesma listagem

`build_trace_resolvers(config, config_path, root, environ, registry) -> TraceResolvers | None` monta todos os resolvers e devolve um objeto composto (`None` sem `trace_resolvers`). Os problemas viram `Issue`s com campo `trace_resolvers.<sistema>[.kind|.params.<p>]`. `resolve_metrics(..., trace_resolvers=...)` recebe o composto e o põe em `BuildContext.trace_resolver`. Para que a listagem seja única (spec "Problemas listados juntos"), `resolve_metrics` aceita também `extra_issues` e as junta às suas antes de levantar `MetricConfigError`. As duas chamadas da run e do rescore seguem o mesmo padrão: montar os resolvers, resolver as métricas, pontuar e, num `finally`, `await resolvers.aclose()`. A calibração do juiz (`judge/select.py`) não passa resolvers: uma rubrica de trajetória ali vira o problema de config "sem `trace_resolvers`", porque itens de calibração não têm `trace_ref`.

Alternativa descartada: montar os resolvers dentro de `resolve_metrics`. Mudaria o tipo de retorno (alguém precisa fechar os resolvers) nas três chamadas e nos testes, sem ganho.

### D5. Composto com busca única por referência

`TraceResolvers.resolve(ref)` escolhe o resolver por `ref.system` e guarda, por `(system, id)`, a `asyncio.Task` da busca. Pares e métricas concorrentes que pedem a mesma referência esperam a mesma task. Uma falha também fica guardada até o fim da run: é a mesma falha para todos, e tentar de novo a cada métrica multiplicaria chamadas a um sistema externo com problema. O composto valida o retorno: ele precisa ser uma `Trajectory` com o mesmo `system` e `id`. Aceita `resolve` síncrono ou assíncrono (como o `Scorer`) e fecha cada resolver uma vez em `aclose()`, juntando as falhas sem levantar, como `close_scorers`.

### D6. Juiz: bloco `<trajectory>` sem `trace_ref`, `PROMPT_VERSION` mantido

`build_request` ganha `trajectory: Trajectory | None`. Com a rubrica pedindo a trajetória, o bloco `<trajectory>` (os `steps` em JSON canônico, pela mesma função `block`) entra entre `<input>` e `<output>`, na ordem em que as coisas aconteceram. A frase das instruções que lista os blocos ganha `<trajectory> (the steps the system took, in order)` **só** nesse caso. Assim o texto, e portanto o hash, das rubricas sem trajetória fica idêntico, e o teste de hash fixado continua passando sem trocar `PROMPT_VERSION`. A variante com trajetória ganha o seu próprio hash fixado. O `trace_ref` fica fora do bloco porque o `id` muda a cada execução (no `fake_chronicle`, é função do `run_id`) e quebraria o `replay` de uma nova run com os mesmos passos. Quem precisar de ids estáveis nos passos decide isso no resolver.

Na hora do score, um outcome sem `trace_ref` levanta `MissingTraceRef` antes de chamar o cliente. Uma busca que falha propaga a exceção do resolver. As duas viram erro de score pelo motor, que já trata exceções assim. No `build`, uma rubrica com `include_trajectory` sem `context.trace_resolver` é `MetricParamError("rubric", ...)`.

### D7. Hashes estáveis: campos novos omitidos quando vazios

`config_data` remove `trace_resolvers` quando vazio, como já faz com `target.modes`. `rubric_hash` remove `include_trajectory` quando falso. Testes fixam o hash de uma config e de uma rubrica gravadas antes da change.

### D8. Importação: plugin devolve execuções, o Magistrate faz os casos

O plugin só busca e mapeia para `RecordedExecution`; a política de conversão (id, tags, `imported_from`, `expected`) fica no core, igual para todo sistema. Id: `case_id` sugerido pelo plugin ou `slug("<system>-<id>")`. Tag `imported` sempre, para `--tag imported` selecionar o lote. `imported_from` é o `trace_ref` (com `url`, para o relatório linkar a origem). `expected` vem da execução, ou do output com `--expected-from-output`. O padrão não copia o output porque uma execução importada costuma ser uma falha, e transformar a resposta errada em referência seria pior que deixar sem.

Escrita: só JSONL, por anexação. Reescrever um YAML perderia os comentários. O arquivo existente é lido pelo leitor de datasets (estrito) para pegar os ids. Ids já presentes são pulados (idempotência), ids repetidos no lote são erro antes de escrever, e o arquivo é escrito por um temporário seguido de `os.replace` (conteúdo antigo + linhas novas), para que uma falha no meio não deixe uma linha pela metade. `--param chave=valor` passa texto. Um importador que precise de números converte sozinho, e isso fica dito no guia.

### D9. Referência do Chronicle: store de eventos e pacote instalável

O `fake_chronicle` ganha `store.py`: com `FAKE_CHRONICLE_STORE`, `evaluate` grava `<store>/<task_id>.json` com `task_id`, `case_id`, `input`, `output`, `status` e eventos no estilo do Chronicle (`TaskStarted`, um `LlmCallCompleted` e um `ToolCalled` de `run_tests` por iteração, `TaskCompleted` ou `TaskFailed`), todos derivados dos mesmos números do outcome. O outcome não muda, e as gravações de contrato continuam batendo. `plugins.py` tem `RESOLVER` (eventos → passos: `LlmCallCompleted` → `llm_call`, `ToolCalled` → `tool_call`, o resto → `event`) e `IMPORTER` (uma execução por arquivo, filtro `status`, `case_id` sugerido `<caso>-<8 primeiros do task>`).

Para os entry points existirem, `examples/chronicle/pyproject.toml` declara a distribuição `magistrate-example-chronicle` (dependência só de `magistrate-contracts`), instalada editável no grupo `dev` da raiz, como o `magistrate-example-metrics`. O `python -m fake_chronicle` a partir de `examples/chronicle/` continua funcionando igual. A suíte `magistrate.trajectory.yaml` define `target.env.FAKE_CHRONICLE_STORE: .fake-chronicle/events` (relativo ao `cwd` do target, que é o diretório da config) e o resolver com `store: .fake-chronicle/events`. `.fake-chronicle/` vai para o `.gitignore`. Os testes copiam o exemplo para um diretório temporário antes de rodar.

### D10. ADR

A change pede uma ADR nova, a **ADR-0018** ("Trajetórias e importação de execuções por plugins de contrato"), com D1, D2, D5, D6 e D8.

## Risks / Trade-offs

- [Trajetória grande estoura o contexto ou o custo do juiz] → O resolver decide o que devolve, e o `max_cost_usd` da run já conta o custo do juiz. Um limite de passos ou de caracteres na rubrica fica como follow-up (issue).
- [Uma falha guardada pelo composto esconde uma falha transitória do sistema externo] → A falha aparece em `score_errors` de cada par afetado. Um `rescore` depois refaz a busca.
- [Passos com ids voláteis quebram o `replay`] → Documentado no guia: o resolver deve omitir ou normalizar ids que mudam a cada execução. O bloco já exclui o `trace_ref`.
- [O dataset importado referencia fixtures que não existem no repositório de destino] → O `input` é o que o sistema de origem gravou. `magistrate dataset validate` acusa referências quebradas antes da run.
- [Instalar `examples/chronicle` como pacote expõe `fixtures/` e `scripts/` no `sys.path`] → Os nomes não colidem com módulos reais, e o conftest dos exemplos já põe o diretório no `sys.path` hoje.

## Migration Plan

Tudo é aditivo. Configs, rubricas, gravações do juiz e baselines existentes mantêm os hashes. O Chronicle sobe a dependência para `contracts-v0.10.0` quando quiser implementar os plugins; até lá, nada muda para ele.
