## 1. Contratos e dependências

- [x] 1.1 Adicionar `MetricType` e `Direction` aos contratos, `MetricConfig.type` opcional e `MetricConfig.direction` opcional sem padrão (D14); testes dos cenários "Tipo e direção da métrica", "Tipo e direção omitidos" e "Tipo de métrica desconhecido" e de que as configs do PRD continuam válidas
- [x] 1.2 Adicionar `MetricDefinition`, `RunArtifact.metrics` e `CaseResult.score_errors` (D14); testes de "Definição das métricas", "Run gravada antes das métricas" (fixture de `run.json` da 0.3.0) e "Erro de scoring registrado"; exemplo válido atualizado em `schemas/examples/run.v1.json` e exemplos inválidos com `type: percent` na config e no `run.json`
- [x] 1.3 Subir `magistrate-contracts` para `0.4.0`, rodar `make schemas`, atualizar README (versão dos contratos) e `docs/PRD.md` §8 (`type` na métrica); confirmar que os testes de divergência, exemplos e fronteiras passam e que `case-request` e `case-outcome` não mudaram
- [x] 1.4 Mover `jsonschema` para as dependências do core e regenerar `uv.lock`; criar `magistrate/metrics/base.py` com `Sample`, `Scorer`, `MetricPlugin`, `BuildContext` e `MetricParamError` (D2); teste de que os contratos continuam só com `pydantic`

## 2. Peças puras

- [x] 2.1 Implementar `metrics/paths.py` (D5): parser de caminhos, índice de lista, `MISSING`, caminho vazio ou com segmento vazio como erro; testes com Hypothesis (selecionar um caminho gerado a partir de um valor devolve o subvalor) e dos cenários "Campo do output", "Índice de lista" e "Campo ausente no output"
- [x] 2.2 Implementar `metrics/values.py` (D6): `json_equal` com `ignore_case` e `check` por tipo; testes de "Número e booleano", ordem de chaves, `1 == 1.0`, "Binária com valor contínuo", "Ordinal inteira", `NaN`, infinito, `bool` → 1/0 e string como valor inválido
- [x] 2.3 Implementar `metrics/aggregate.py` (D9): `n` e `mean` pela média por caso; testes de "Repetições", "Nenhum score", repetições com nulos parciais, e com Hypothesis de que `mean` está entre o menor e o maior score

## 3. Registro e resolução

- [x] 3.1 Implementar `metrics/registry.py` (D3): tabela de embutidas, entry points injetáveis, carregamento preguiçoso, conflito entre distribuições, prefixo `builtin.` reservado, verificação de forma do plugin; testes com `EntryPoint`s construídos para módulos de teste de "Plugin quebrado não usado", "Kind registrado duas vezes", "Prefixo reservado", `dist` ausente e objeto que não é plugin
- [x] 3.2 Implementar `metrics/resolve.py` (D4): busca, verificação de `type`, validação de `model_extra` pelo modelo de parâmetros, `build`, acúmulo de `Issue`s com `metrics[i].param` e o `name`, `MetricConfigError`; testes de "Padrões do kind", "Tipo sobrescrito", "Tipo não aceito", "Kind desconhecido", "Vários problemas", "Parâmetro desconhecido" e "Referência duplicada" (com um plugin falso)
- [x] 3.3 Implementar `@metric` e `FunctionMetric` (D11) e reexportar `metric`, `Sample` e `MetricType` em `magistrate`; testes de "Função decorada", direção padrão, função ainda chamável diretamente e scorer assíncrono aceito pelo motor

## 4. Métricas embutidas

- [x] 4.1 Implementar `builtin.exact_match` e os modelos `OutputParams`/`ReferenceParams` (D10) com a regra de referência ausente → nulo; testes de "Output inteiro igual", "Sem diferenciar caixa", "Caso sem expected" e `expected_path` inexistente
- [x] 4.2 Implementar `builtin.contains` e `builtin.regex`; testes de "Trecho presente", "Output não textual", referência não textual (erro de scoring vindo do `expected`, erro de config vindo de `value`), "Casamento parcial", "Casamento completo", `ignore_case` e `pattern` que não compila como erro de config
- [x] 4.3 Implementar `builtin.json_schema` (D7): `schema` | `schema_file` (JSON ou YAML, dentro do diretório da config), `check_schema` no `build`, registry sem rede, `parse_json`; testes de "Output conforme o schema", "JSON dentro de texto", "Schema malformado", arquivo fora do diretório, os dois parâmetros juntos e `$ref` remoto que vira erro de scoring sem abrir conexão
- [x] 4.4 Implementar `builtin.similarity` com ROUGE-L próprio (D8); testes de "Textos iguais a menos de caixa e pontuação", "Sobreposição parcial" (2/3), textos vazios, `method` desconhecido, e com Hypothesis de que o score está em [0, 1] e é 1 para textos iguais
- [x] 4.5 Implementar `builtin.field`, `builtin.cost`, `builtin.latency` e `builtin.no_error`; testes de "Medição do Chronicle", "Medição não reportada", "Custo não reportado", "Agente falhou", latência do par e `builtin.field` sem `field` como erro de config

## 5. Scoring na run

- [x] 5.1 Implementar `metrics/scoring.py` (D9): ordem determinística, `infra_error` → nulos sem erro, retorno síncrono ou aguardável, `check` por tipo, exceção → nulo e mensagem truncada em 200 caracteres, `BaseException` propagada; testes de "Erro de infraestrutura", "Output nulo do agente que falhou", "Plugin com exceção" (2 de 50) e de que cancelamento não é engolido
- [x] 5.2 Integrar em `run_suite` e `build_artifact`: resolver métricas antes de `target_factory`, `score_results` depois de `run_cases`, `metrics`, `scores`, `score_errors` e `aggregates` no artefato; testes do runner de "Métrica inválida" (target nunca preparado) e "Scores no artefato"; atualizar os testes existentes do runner que esperavam `scores` vazio

## 6. CLI

- [x] 6.1 `magistrate run`: `MetricConfigError` → código 1 com os `Issue`s, aviso por métrica com erros de scoring, tabela de métricas no resumo e `metrics` no `--json` (D13); testes com `CliRunner` de "Métrica inválida", "Erros de scoring", "Resumo em JSON" e "Run concluída" com médias
- [x] 6.2 `magistrate metrics list [--json]` em `cli_metrics.py` (D13); testes de "Embutidas e plugin", "Listagem em JSON" e "Plugin quebrado" (com registro injetado), e de que o código de saída é 0 com conflitos

## 7. Exemplos e critério de pronto

- [x] 7.1 Trocar `builtin.tool_match` nas configs do `simple-agent` por `tool_correct`, `answer_correct`, `no_error`, `cost` e `latency` (D12); atualizar o README do exemplo e o teste do critério de pronto da change 3 para conferir que `tool_correct` tem a mesma média nas duas runs, 0,92 (o agente erra a tool em 4 dos 50 casos de propósito)
- [x] 7.2 Criar `examples/metric-plugin/` (`magistrate-example-metrics`, `example.no_pii` com `@metric` e `example.keyword_coverage` com parâmetros), instalado pelo grupo `dev` com fonte `path` editável, incluído no `mypy`; testes unitários das duas métricas e regra nova em `tests/test_boundaries.py` (o core nunca importa `example_metrics`)
- [x] 7.3 Teste de ponta a ponta do critério de pronto: `magistrate metrics list --json` mostra as duas métricas com a distribuição `magistrate-example-metrics`, e `magistrate run` no `simple-agent` com uma config que usa as métricas do plugin e as embutidas grava scores e agregados delas (`example.no_pii` com 0 nos casos `reset_password` com e-mail)

## 8. Documentação

- [x] 8.1 Escrever `docs/adr/0005-metric-model.md` (D15) e atualizar o índice em `docs/adr/README.md`
- [x] 8.2 Escrever `docs/metrics.md` (referência de cada `kind` embutido com parâmetros, tipo, direção e regras de nulo vs zero; guia de plugin com `@metric` e com parâmetros; entry points e conflitos), a seção "Métricas" do `README.md` e atualizar `docs/PRD.md` §9 (assinatura do `@metric`)
