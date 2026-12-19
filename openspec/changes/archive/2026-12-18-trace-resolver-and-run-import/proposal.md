## Why

Hoje o juiz LLM vê só o `input` do caso e o output final do target. Para um agente como o do Chronicle, o output final ("os testes passaram, patch `a1b2c3`") esconde quase tudo o que importa: quantas vezes o agente rodou os testes, se chamou a tool certa, se andou em círculos. O `run.json` já guarda o `trace_ref` de cada caso (RPT-03), mas nada no Magistrate sabe ir buscar a trajetória que ele aponta. O RSC-03 do PRD (§5.7) pede um plugin `TraceResolver` para isso, e o EV-3 (§7.1) o põe no re-scoring offline do Chronicle: um juiz de trajetória sobre os eventos gravados, sem rodar o agente de novo.

Na outra ponta, o DS-07 (§5.2) pede o caminho inverso: uma execução gravada num sistema externo (uma tarefa do Chronicle que falhou, um incidente de produção) vira um caso de regressão no dataset. Hoje isso é cópia manual de JSON.

É a change 18 do §12, a primeira da v0.3, com o critério de pronto "juiz de trajetória sobre eventos do Chronicle; execução gravada vira caso de regressão". O gate da v0.3 está cumprido: o Chronicle roda os seus evals pelo Magistrate (thteixeirap/chronicle#52, issue #69).

## What Changes

- **Contratos (RSC-03, DS-07):** `magistrate-contracts` 0.10.0 ganha `Trajectory` e `TrajectoryStep` (a trajetória genérica de uma execução: passos com `kind`, `name`, `input`, `output` e `metadata`, sem nenhum conceito do Chronicle), `RecordedExecution` (uma execução gravada a importar: `trace_ref`, `input`, `output`, `expected`, `tags`, `metadata` e um `case_id` sugerido), os protocolos dos plugins (`TraceResolverPlugin`, `TraceResolver`, `RunImporterPlugin`, `RunImporter`, `PluginContext`, `PluginParamError`), o campo `trace_resolvers` na config da suíte (um resolver por `trace_ref.system`) e o campo `include_trajectory` na rubrica. Os JSON Schemas `trajectory.v1` e `recorded-execution.v1` passam a ser publicados. Configs e rubricas que não usam os campos novos mantêm o `config_hash` e o `rubric_hash`.
- **Resolução de trajetórias (RSC-03):** um registro de resolvers por entry point (`magistrate.trace_resolvers`), com o resolver embutido `builtin.directory` (lê `<dir>/<id>.json` no formato `trajectory.v1`). A suíte monta os resolvers antes do primeiro caso, junto com as métricas, e qualquer problema aparece na mesma listagem de erros de config. Cada trajetória é buscada uma vez por run, mesmo com várias métricas pedindo, e os scorers a recebem pelo `BuildContext`, inclusive os de plugins externos.
- **Juiz de trajetória (RSC-03):** com `include_trajectory: true` na rubrica, o `builtin.judge` busca a trajetória pelo `trace_ref` do outcome e a mostra num bloco delimitado `<trajectory>`, entre o input e o output. Um outcome sem `trace_ref`, um sistema sem resolver ou uma falha do resolver viram erro de score daquele par, nunca a run inteira. Funciona igual em `magistrate run` e em `magistrate rescore` (o caso EV-3: juiz de trajetória sobre uma run gravada, sem chamar o target).
- **Importação de execuções (DS-07):** novo comando `magistrate dataset import <kind> --out <arquivo.jsonl> [--param chave=valor]... [--tag t]... [--expected-from-output] [--dry-run]`. O importador (entry point `magistrate.importers`, com o embutido `builtin.jsonl`) devolve `RecordedExecution`s, e o Magistrate as converte em casos: id sugerido ou derivado do `trace_ref`, tag `imported`, `metadata.imported_from` com o `trace_ref` de origem. Os casos novos são anexados ao JSONL; ids que já estão no arquivo são pulados, então importar de novo não duplica nada.
- **Referência do Chronicle (§7.2):** o `fake_chronicle` passa a gravar os eventos de cada tarefa num store local quando `FAKE_CHRONICLE_STORE` está definido, e ganha um resolver e um importador de referência (`example.chronicle`) que só importam `magistrate-contracts`. `examples/chronicle` vira um pacote instalável que registra os dois por entry point, com a suíte `magistrate.trajectory.yaml` e uma rubrica de trajetória. Esse é o modelo do que o Chronicle implementa no seu `evals/`.
- PRD §9: o comando `magistrate dataset import` entra na tabela da CLI. Nova ADR-0018 com as decisões.

## Capabilities

### New Capabilities

- `trace-resolution`: resolvers de trajetória por entry point, o resolver `builtin.directory`, a montagem dos resolvers da suíte e a busca única por run.
- `run-import`: importadores de execuções gravadas por entry point, o importador `builtin.jsonl` e a conversão de execução em caso de regressão.

### Modified Capabilities

- `contracts`: `Trajectory`, `RecordedExecution`, protocolos de plugin, `trace_resolvers` na config, `include_trajectory` na rubrica, schemas novos e versão 0.10.0.
- `judge`: juiz de trajetória (`include_trajectory`).
- `rescoring`: o rescore resolve trajetórias como a run.
- `cli`: comando `magistrate dataset import`.
- `chronicle-integration`: store de eventos do `fake_chronicle` e os plugins de referência.

## Fora de escopo

- O resolver e o importador reais do Chronicle (que leem o event store dele): pela §7.2 ficam no repositório do Chronicle; aqui fica a referência e o contrato.
- Limitar o tamanho da trajetória mostrada ao juiz (truncar ou filtrar passos): o resolver decide o que devolve; um limite configurável fica como follow-up.
- Métricas determinísticas sobre a trajetória (contar passos, checar a ordem das tools): o `BuildContext` já dá acesso à trajetória para plugins; métricas embutidas ficam para depois.
- Resolvers e importadores por shell ou HTTP (só entry points, como pede o PRD), e uma listagem `plugins list` na CLI.
- Importação na GitHub Action, rotulagem automática do `expected` e importação para datasets YAML (só JSONL, que aceita anexar sem reescrever o arquivo).
- Juiz pareado com trajetória (`builtin.pairwise_judge`).

## Integração com o Chronicle

Afeta dois requisitos marcados [C]: RSC-03 e DS-07. A fronteira continua sendo `magistrate-contracts`: o Chronicle implementa `TraceResolverPlugin` e `RunImporterPlugin` com os tipos do pacote de contratos e os registra por entry point, sem importar o core. Muda o pacote de contratos (versão 0.10.0, tag `contracts-v0.10.0` depois do merge), de forma compatível: todos os campos novos são opcionais.

## Impact

- `packages/contracts`: `trajectory.py`, `recorded.py`, `plugins.py`, `config.py` (`trace_resolvers`), `rubric.py` (`include_trajectory`), `schemas.py` e `schemas/` (dois schemas novos, `suite-config` e `rubric` regenerados), versão 0.10.0.
- `packages/core`: `magistrate/plugins.py` (registro genérico por entry point), `magistrate/traces.py` (resolvers e `builtin.directory`), `magistrate/importing.py` (importadores, `builtin.jsonl`, conversão e escrita), `metrics/base.py` e `metrics/resolve.py` (resolvers no `BuildContext`), `judge/prompt.py`, `judge/metric.py` e `judge/rubric.py`, `runner/artifact.py` (`config_hash` estável), `runner/execute.py` e `rescore.py` (montagem e fechamento dos resolvers), `cli_dataset.py` (`dataset import`).
- `examples/chronicle`: `pyproject.toml`, `fake_chronicle/store.py` e `fake_chronicle/plugins.py`, `magistrate.trajectory.yaml`, `rubrics/trajectory.yaml`; o pacote entra no grupo `dev` da raiz.
- Testes sem LLM real nem rede (juiz em `fake` ou cliente injetado). Docs: `docs/judge.md`, `docs/rescoring.md`, `docs/datasets.md`, `docs/chronicle-integration.md`, ADR-0018, PRD §9, README.
