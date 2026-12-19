## 1. Contratos (0.10.0)

- [x] 1.1 `magistrate_contracts/trajectory.py`: `TrajectoryStep` e `Trajectory` (`WireModel`, `schema_version` 1); `recorded.py`: `RecordedExecution`; exportar em `__init__`; testes dos cenários "Trajetória mínima", "Passo sem kind", "Execução mínima", "Input que não é objeto" e round trip
- [x] 1.2 `magistrate_contracts/plugins.py`: `PluginContext` (dataclass congelado), `PluginParamError(param, message)`, protocolos `TraceResolver`, `TraceResolverPlugin`, `RunImporter`, `RunImporterPlugin` (D1); exportar; teste de que um objeto que implementa os protocolos passa no mypy (uso tipado num teste) e de que o módulo só importa biblioteca padrão e pydantic (o teste de fronteira já cobre)
- [x] 1.3 `config.py`: `TraceResolverConfig` (`kind`, `params`) e `SuiteConfig.trace_resolvers` (D2); `rubric.py`: `include_trajectory`; testes "Resolver configurado", campo desconhecido na entrada, rubrica de trajetória
- [x] 1.4 `schemas.py`: gerar `trajectory.v1` e `recorded-execution.v1`; `make schemas`; exemplos válidos e inválidos em `schemas/examples/` (se o teste de exemplos usar essa pasta) para os dois contratos novos; versão `0.10.0` no `pyproject.toml` e no `uv.lock`; teste de versão

## 2. Hashes estáveis (D7)

- [x] 2.1 `runner/artifact.py`: `config_data` remove `trace_resolvers` vazio; `judge/rubric.py`: `rubric_hash` remove `include_trajectory` falso; testes fixando o hash de uma config e de uma rubrica gravadas (valores calculados antes da mudança dos modelos)

## 3. Registro de plugins e resolvers (RSC-03)

- [x] 3.1 `magistrate/plugins.py`: `EntryPointRegistry` genérico (prefixo reservado, conflito, carga sob demanda com erro memorizado, sugestão, checagem de `build` chamável) (D3); testes com `EntryPoint`s construídos à mão (desconhecido com sugestão, conflito, falha de import, classe em vez de instância, `builtin.` reservado)
- [x] 3.2 `magistrate/traces.py`: resolver `builtin.directory` (`path` obrigatório e dentro da raiz, id sem separadores, erro nomeando o arquivo); testes dos cenários de "Resolver de diretório"
- [x] 3.3 `magistrate/traces.py`: `TraceResolvers` composto (escolha por `system`, task memorizada por `(system, id)`, validação do retorno, `resolve` síncrono ou assíncrono, `aclose` que junta falhas) e `build_trace_resolvers` devolvendo `Issue`s com `trace_resolvers.<sistema>...` (D4, D5); testes "Sistema sem resolver", "Uma busca por referência" (concorrente), "Trajetória de outra execução", "Parâmetro recusado", plugin que falha no `build`
- [x] 3.4 `metrics/base.py`: `BuildContext.trace_resolver`; `metrics/resolve.py`: parâmetros `trace_resolvers` e `extra_issues`; testes "Problemas listados juntos" e "Métrica de plugin usa a trajetória" (métrica de teste que lê a trajetória pelo contexto)
- [x] 3.5 `runner/execute.py` e `rescore.py`: montar os resolvers, passá-los a `resolve_metrics` e fechá-los num `finally`; testes de run e de rescore com `builtin.directory` e de resolver mal configurado (rescore → código 1, sem run derivada)

## 4. Juiz de trajetória

- [x] 4.1 `judge/prompt.py`: `build_request(..., trajectory=...)`, bloco `<trajectory>` entre input e output, frase das instruções só com trajetória (D6); testes: hash fixado da variante sem trajetória inalterado, hash fixado novo da variante com trajetória, `</` escapado dentro dos passos, `trace_ref` fora do bloco
- [x] 4.2 `judge/metric.py`: `MetricParamError("rubric")` sem resolvers; no score, `MissingTraceRef` sem `trace_ref` e busca pelo composto antes do cliente; testes com cliente injetado (request capturado tem os passos), "Outcome sem trace_ref" (cliente não chamado), "Suíte sem resolvers", "Replay estável" (live gravando com provider fake injetado, depois replay)

## 5. Importação (DS-07)

- [x] 5.1 `magistrate/importing.py`: registro `magistrate.importers` e importador `builtin.jsonl` (linha inválida com arquivo, linha e campo); testes
- [x] 5.2 `magistrate/importing.py`: conversão execução → caso (id sugerido ou slug, tags, `imported_from`, `--expected-from-output`, ids repetidos no lote) (D8); testes dos cenários de "Execução vira caso de regressão"
- [x] 5.3 `magistrate/importing.py`: escrita JSONL por anexação atômica (só `.jsonl`, leitura estrita do existente, ids pulados, diretórios criados); testes "Importação repetida", "Destino YAML", "Dataset carregável", arquivo existente inválido não é alterado
- [x] 5.4 `cli_dataset.py`: `magistrate dataset import <kind> --out [--param]... [--tag]... [--expected-from-output] [--dry-run]`, códigos 0/1/2; testes com `CliRunner` (`builtin.jsonl`, dry-run, `--param` malformado → 2, chave repetida → 2, importador desconhecido → 1)

## 6. Referência do Chronicle

- [x] 6.1 `examples/chronicle/fake_chronicle/store.py` e gravação em `evaluate`/`__main__` com `FAKE_CHRONICLE_STORE` (D9); testes "Eventos gravados" e "Outcome inalterado"; as gravações de `contract/` continuam batendo
- [x] 6.2 `examples/chronicle/fake_chronicle/plugins.py`: `RESOLVER` e `IMPORTER` `example.chronicle` (`store`, `status`), só contratos; `examples/chronicle/pyproject.toml` com os entry points; dependência `dev` na raiz e `uv.lock`; `.gitignore` de `.fake-chronicle/`; testes unitários dos plugins e do teste de imports permitidos
- [x] 6.3 `examples/chronicle/magistrate.trajectory.yaml`, `rubrics/trajectory.yaml` (`include_trajectory: true`) e o juiz em `fake`; teste de critério de pronto em `tests/examples/` (cópia do exemplo para `tmp_path`): `run`, `rescore` sem executar o target, `dataset import --param status=failed`, re-importação sem mudança, suíte com o dataset importado carrega

## 7. Documentação

- [x] 7.1 ADR-0018 e índice em `docs/adr/README.md`
- [x] 7.2 `docs/judge.md` (juiz de trajetória), `docs/rescoring.md` (resolvers, EV-3), `docs/datasets.md` (importação), `docs/chronicle-integration.md` (o que o Chronicle implementa: resolver e importador com `contracts-v0.10.0`, ids estáveis nos passos), `docs/target-protocol.md` ou equivalente com os schemas novos, PRD §9 (`magistrate dataset import`), README, `examples/chronicle/README.md`
- [x] 7.3 `make check` verde
