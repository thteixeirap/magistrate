## 1. Pacote e tooling

- [x] 1.1 Adicionar `pydantic>=2.14,<3` a `magistrate-contracts`, subir a versão para `0.1.0`, atualizar `CONTRACTS_ALLOWED_DEPENDENCIES = {"pydantic"}` em `tests/test_boundaries.py` e acrescentar um caso ao teste de fronteiras que confirma que `pydantic` passa e outra dependência falha
- [x] 1.2 Adicionar `jsonschema`, `openapi-spec-validator` e `hypothesis` ao grupo `dev`, incluir `magistrate_contracts` no `--cov` e no `[tool.coverage.run] source` (D10), regenerar o `uv.lock` e confirmar que `make check` passa e o relatório de cobertura lista os módulos dos contratos
- [x] 1.3 Criar `_base.py` (D2, D3, D4): `ContractModel` e `WireModel`, o validador `before` de `schema_version` com mensagem (contrato, versão recebida, suportadas) e os tipos anotados `CaseId`, `Ulid`, `Sha256`, `UtcDatetime`, `Traceparent`, `HttpUrlStr`, `FiniteNumber`, `NonNegativeInt`; testes unitários de cada tipo (aceita, rejeita, `true` rejeitado como número, `NaN` e infinito rejeitados, URL preservada sem normalização, offset `-03:00` rejeitado e UTC serializado com `Z`)

## 2. Modelos do protocolo e do dataset

- [x] 2.1 Implementar `Case` (`case.py`) com `id`, `input`, `expected`, `tags` sem repetição e `metadata`, estrito, e `RequestCase` (mesmas regras, campos desconhecidos descartados, D3); testes com o caso `refund-007` do PRD, id com espaço, `expcted` rejeitado em `Case` e descartado em `RequestCase`, tag repetida e `schema_version` omitido e igual a 2
- [x] 2.2 Implementar `TraceRef`, `TraceContext`, `Usage`, `CaseError` e `CaseOutcome` (`protocol.py`) como `WireModel`; testes com o outcome da §7.3, uso parcial (ausente ≠ zero), custo negativo, medição booleana e não finita, agente falhou (`output` nulo com `error`), campo desconhecido `ttft_ms` descartado
- [x] 2.3 Implementar `ExecutionMode` e `CaseRequest` (`run_id` ULID, `case`, `mode` padrão `live`, `repetition >= 0`, `trace_context`, `baseline_trace_ref`); testes com o request da §7.3 (com ULID válido), modo `record`, `traceparent` malformado e campo desconhecido descartado no topo e dentro de `case`
- [x] 2.4 Reexportar os contratos públicos em `magistrate_contracts/__init__.py` (`__all__`) e testar o import de topo dos cinco contratos; teste de round trip com Hypothesis para `Case`, `CaseRequest` e `CaseOutcome` (estratégias para `JsonValue`, ULID e `traceparent`)

## 3. Config da suíte e artefato de execução

- [x] 3.1 Implementar os targets de `config.py` (D5): união discriminada `python | shell | http` com `mode`; testes com `command` vazio, `entrypoint` num target shell, `timeout_s` dentro do target rejeitado e URL sem http
- [x] 3.2 Implementar `dataset`, `run`, `MetricConfig` (extras preservados em `model_extra`, nome único), `stats`, `gate` e `SuiteConfig`; `run.timeout_s` com padrão 60; testes com as duas configs da §8 do PRD convertidas para JSON (a do Chronicle já com `run.timeout_s`), `helpfulness` preservando `rubric` e `judge`, métricas com nome repetido, `concurency` em `run` e limites não positivos
- [x] 3.3 Implementar `GitInfo`, `CaseResult`, `Aggregate`, `Totals` e `RunArtifact` (`run.py`, D6) como `WireModel` (D3), com `created_at` em UTC (`UtcDatetime`), hashes `sha256:`, par (`case_id`, `repetition`) único, `ci.low <= ci.high`, `error_rate` em [0, 1] e `contracts_version` padrão lido dos metadados; testes com run mínima válida, timestamp sem fuso, timestamp com offset diferente de zero, caso repetido, hash malformado, campo desconhecido em `totals` descartado, imutabilidade e `contracts_version` igual à versão instalada
- [x] 3.4 Estender o round trip com Hypothesis para `RunArtifact` e `SuiteConfig`

## 4. Protocolo do target

- [x] 4.1 Implementar `transport.py` (D7): `Executed`, `InfraFailure`, `ProtocolViolation`, `classify_shell` e `classify_http` com o caminho de sucesso compartilhado (UTF-8, validação, `case_id` divergente, `case_id` preenchido quando ausente)
- [x] 4.2 Testes de `classify_shell`: exit 0 com outcome válido, exit 0 com `error` preenchido, exit 1, exit negativo, log antes do JSON, stdout vazio, bytes não UTF-8, JSON que não é outcome (mensagem aponta `usage.cost_usd`), `schema_version` 2, `case_id` divergente e omitido; e um `match` exaustivo sobre `TargetResult` que o mypy verifica
- [x] 4.3 Testes de `classify_http`: 200 válido, 200 com corpo inválido, 408, 429, 500, 503, 400, 404 e 422, cada um com a classificação e o `retryable` da spec

## 5. Schemas e exemplos

- [x] 5.1 Implementar `schemas.py` (D8): `build_schemas()` com os cinco JSON Schemas (`$schema`, `$id` URN, `title`, descrição com as regras só do modelo) e o OpenAPI 3.1 com `$ref` relativos; `python -m magistrate_contracts.schemas <dir>` escrevendo os arquivos e removendo órfãos; alvo `make schemas` no Makefile; testes de determinismo (duas gerações idênticas), remoção de órfão em `tmp_path` e `$id` com nome e versão
- [x] 5.2 Gerar e commitar `schemas/`; escrever o teste de divergência que compara `build_schemas()` com o disco e falha nomeando arquivos divergentes, faltando ou sobrando e indicando `make schemas`; verificar à mão que adicionar um campo em `CaseOutcome` e editar `schemas/case.v1.schema.json` fazem `make check` falhar
- [x] 5.3 Testes de validade: cada schema contra o meta-schema do draft 2020-12; o OpenAPI com `openapi-spec-validator` resolvendo os `$ref` a partir de `schemas/`, declarando `POST /v1/cases:run`, com corpo e resposta 200 apontando para os schemas do protocolo
- [x] 5.4 Criar `schemas/examples/` com os exemplos públicos do PRD (D9) e `tests/contracts/fixtures/<contrato>/{invalid,model_only}/`; teste parametrizado que valida cada exemplo e fixture pelo modelo e pelo schema commitado (válidos aceitos pelos dois, inválidos rejeitados pelos dois, `model_only` rejeitados só pelo modelo)

## 6. Documentação

- [x] 6.1 Escrever `docs/adr/0002-contract-versioning.md` (MADR): `schema_version` por contrato como `Literal`, SemVer do pacote, `forbid` nos arquivos e `ignore` nas mensagens, schemas gerados e commitados, ponto de entrada do upcaster (CT-03); atualizar o índice em `docs/adr/README.md`
- [x] 6.2 Escrever `docs/target-protocol.md`: transportes shell e HTTP, campos de `CaseRequest` e `CaseOutcome`, tabela de classificação (exit code e status HTTP), política de versão e de campos desconhecidos, regras só do modelo, links para `schemas/` e `schemas/examples/`, e a recomendação de validar o adapter com `additionalProperties` estrito; teste que confirma que todo exemplo citado no documento existe e valida pelo schema
- [x] 6.3 Atualizar o `README.md` (seção de contratos: o que o pacote expõe, `make schemas`, como outro repositório depende de `contracts-v0.1.0` por fonte git do uv) e atualizar o `docs/PRD.md`: `contracts-v0.1` por `contracts-v0.1.0` (§7.4 e §12) e, no exemplo do Chronicle da §8, `target.timeout_s: 900` movido para `run.timeout_s: 900`

## 7. Verificação final e release

- [x] 7.1 Rodar `make check` e `make build`, e repetir à mão o passo do job `build` do CI: instalar só o wheel de `magistrate-contracts` num venv vazio e confirmar que os cinco contratos importam, `classify_shell` funciona e `magistrate` não existe
- [x] 7.2 Rodar `openspec validate contracts-v1 --strict` e corrigir qualquer apontamento
- [x] 7.3 Depois do merge na `main` com o CI verde, e com confirmação do usuário, criar e publicar a tag `contracts-v0.1.0` no commit de merge
