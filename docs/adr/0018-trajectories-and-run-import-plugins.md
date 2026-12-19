# 0018. Trajetórias e importação de execuções por plugins de contrato

- **Status:** Aceito
- **Data:** 2026-12-18
- **Change:** `openspec/changes/trace-resolver-and-run-import`

## Contexto e problema

O juiz LLM vê só o `input` e o output final. Para um agente como o do Chronicle, o output ("os
testes passaram") esconde o que importa: quantas vezes rodou os testes, se andou em círculos. O
`run.json` já guarda o `trace_ref` de cada par, mas nada no Magistrate sabe buscar a trajetória
que ele aponta (RSC-03). No outro sentido, uma execução gravada num sistema externo (uma tarefa
que falhou) deveria virar um caso de regressão sem cópia manual (DS-07). Pela §7.2 do PRD, o
código que lê o event store do Chronicle fica no repositório dele, que só depende de
`magistrate-contracts` ([ADR-0001](0001-contracts-package-boundary.md)). Como definir os dois
plugins, escolher o resolver, mostrar a trajetória ao juiz sem quebrar o `replay` e importar sem
duplicar?

## Critérios de decisão

- O Chronicle implementa resolver e importador só com `magistrate-contracts`.
- Nenhum hash existente muda: `config_hash`, `rubric_hash` e hash do request do juiz.
- `replay` do juiz de trajetória estável entre runs.
- Testes sem LLM real e sem rede.

## Decisão

1. **Tipos e protocolos no pacote de contratos (D1).** `Trajectory`, `TrajectoryStep` e
   `RecordedExecution` são `WireModel`s genéricos (sem conceito do Chronicle); os protocolos
   `TraceResolverPlugin`/`TraceResolver` e `RunImporterPlugin`/`RunImporter`, o `PluginContext`
   (`root`, `environ`) e o `PluginParamError(param, message)` também. Os plugins recebem `params`
   como mapeamento JSON cru e validam sozinhos: reusar o `MetricPlugin` do core obrigaria o
   Chronicle a importar o core. Contratos 0.9.0 → **0.10.0**, só adições opcionais.
2. **Resolver por `system` (D2).** `trace_resolvers: {sistema: {kind, params}}` na config. Um
   `run.json` pode misturar sistemas, a escolha fica explícita e dois plugins não disputam o
   mesmo sistema. Descartados: um resolver por suíte e o plugin declarar os sistemas que atende.
3. **Registro genérico por entry point (D3).** Grupos `magistrate.trace_resolvers` e
   `magistrate.importers`, com as regras do registro de métricas (prefixo `builtin.` reservado,
   carga sob demanda, conflito, sugestão). O `MetricRegistry` não foi refatorado.
4. **Resolvers montados antes do primeiro caso, na mesma listagem de erros (D4).** Problemas
   viram `Issue`s `trace_resolvers.<sistema>[.kind|.params.<p>]`, juntos com os das métricas.
   Os resolvers chegam aos scorers por `BuildContext.trace_resolver`, inclusive aos de plugins
   externos, e são fechados num `finally`. A calibração do juiz não passa resolvers.
5. **Uma busca por referência por run (D5).** O composto guarda a task de cada `(system, id)`;
   pares e métricas concorrentes esperam a mesma, e uma falha também é guardada (repetir
   multiplicaria chamadas a um sistema com problema). Valida que a trajetória devolvida é a do
   `system` e `id` pedidos.
6. **Bloco `<trajectory>` sem `trace_ref`, `PROMPT_VERSION` mantido (D6).** Com
   `include_trajectory: true` na rubrica, os passos entram num bloco entre `<input>` e
   `<output>`, e a frase das instruções que lista os blocos só os menciona nesse caso: o texto,
   e o hash, das rubricas sem trajetória fica idêntico. O `trace_ref` fica fora porque o `id`
   muda a cada execução e invalidaria o `replay`; ids voláteis dentro dos passos são
   responsabilidade do resolver. Um outcome sem `trace_ref`, um sistema sem resolver ou uma falha
   do resolver viram erro de score do par, sem chamar o juiz.
7. **Hashes estáveis (D7).** `config_data` omite `trace_resolvers` vazio e `rubric_hash` omite
   `include_trajectory` falso, como já é feito com `target.modes`. Testes fixam os hashes de uma
   config e de uma rubrica gravadas antes da change.
8. **Importação: o plugin devolve execuções, o core faz os casos (D8).** Id sugerido ou
   `slug("<system>-<id>")`, tag `imported`, `metadata.imported_from` com o `trace_ref`. O
   `expected` só vem do output com `--expected-from-output`: uma execução importada costuma ser
   uma falha, e a resposta errada não deve virar referência. A escrita é só JSONL, por anexação
   atômica (temporário + `os.replace`); ids já presentes são pulados, então importar de novo não
   muda o arquivo; ids repetidos no lote falham antes de escrever. Reescrever YAML perderia
   comentários.
9. **Referência do Chronicle (D9).** O `fake_chronicle` grava os eventos de cada tarefa quando
   `FAKE_CHRONICLE_STORE` está definido (o outcome não muda) e traz `RESOLVER` e `IMPORTER`
   `example.chronicle`; `examples/chronicle` vira o pacote `magistrate-example-chronicle`, que só
   depende de `magistrate-contracts`.

## Opções descartadas

- **Reusar `MetricPlugin`/`BuildContext` para os plugins novos:** acopla o Chronicle ao core.
- **Resolver e importador por shell ou HTTP:** o PRD pede entry points; fica como follow-up.
- **Truncar a trajetória no juiz:** o resolver decide o que devolve; um limite na rubrica é
  follow-up.
- **Importar para YAML:** perde comentários e ordem ao reescrever.

## Consequências

- Boas: o juiz de trajetória funciona em `run` e `rescore` (EV-3), em `live`, `replay` e `fake`;
  o Chronicle implementa os dois plugins com os tipos do pacote de contratos; nada que existia
  muda de hash.
- Custo: trajetórias grandes entram inteiras no prompt (custo do juiz), e uma falha guardada do
  resolver aparece em todos os pares afetados até o fim da run (um `rescore` refaz a busca).
- Contratos: `magistrate-contracts` 0.10.0 (tag `contracts-v0.10.0` depois do merge); campos
  novos opcionais; schemas `trajectory.v1` e `recorded-execution.v1`.
