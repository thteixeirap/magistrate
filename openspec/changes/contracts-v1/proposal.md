## Why

Todas as changes seguintes da v0.1 trocam dados pelos mesmos formatos: o loader lê casos e a config da suíte, o runner manda `CaseRequest` e recebe `CaseOutcome`, os relatórios escrevem e leem `run.json`. E o Chronicle precisa desses formatos antes de qualquer outra coisa do Magistrate para implementar o `chronicle eval-case` (CH-1). Fixar os contratos agora, num pacote leve, com JSON Schema verificado contra os modelos, evita que cada change invente a sua versão do formato e dá ao Chronicle algo estável para fixar por tag.

Implementa a change 1 do roadmap (`docs/PRD.md` §12): os requisitos CT-01, CT-02, CT-04, CT-05 e CT-06 da §5.1, o contrato do target da §7.3, os quatro formatos públicos da §8 (caso de dataset, config da suíte, `CaseOutcome`, `run.json`) e a parte de contrato de NFR-10 (SemVer). Prepara, sem implementar, CT-03 (upcast entre versões maiores, P1): a v1 rejeita versões desconhecidas com erro explícito, que é o ponto onde o upcaster vai entrar.

## What Changes

- `magistrate-contracts` ganha a dependência `pydantic` (a única permitida, CT-01) e passa a `0.1.0`, seguindo SemVer.
- **Modelos públicos**, todos com `schema_version` (inteiro, `1`):
  - `Case`: caso de dataset (`id` estável, `input`, `expected`, `tags`, `metadata`).
  - `CaseRequest`: o que o runner manda ao target (caso, `run_id`, modo de execução, repetição, contexto de trace W3C, `baseline_trace_ref`).
  - `CaseOutcome`: o que o target devolve (`output`, `usage`, `measurements`, `trace_ref`, `error`).
  - `SuiteConfig`: o `magistrate.yaml` validado (target python/shell/http, dataset, run, métricas, stats, gate).
  - `RunArtifact`: o `run.json` imutável (identidade, git, hashes, resultados por caso e repetição, agregados, totais).
- **JSON Schemas gerados a partir dos modelos** e commitados em `schemas/`, mais o **OpenAPI 3.1** do target HTTP (`POST /v1/cases:run`); `make schemas` regenera, e um teste falha quando o que está commitado diverge dos modelos.
- **Protocolo do target** com dois transportes e o mesmo payload (CT-04): shell (`CaseRequest` no stdin, `CaseOutcome` no stdout, logs no stderr) e HTTP. Funções puras no pacote classificam a resposta do target em "caso executado", "falha de infraestrutura, elegível a retry" ou "violação de protocolo" (CT-06), para que o runner e o adapter do Chronicle usem a mesma regra.
- Política de compatibilidade: versão de schema desconhecida é rejeitada com mensagem que nomeia a versão recebida e as suportadas; o que é escrito por máquina (`CaseRequest`, `CaseOutcome`, `run.json`) descarta campos desconhecidos, e o que é escrito por pessoas (dataset, config) os rejeita.
- Timeout por caso num lugar só (`run.timeout_s`); o exemplo do Chronicle na §8 do PRD é corrigido para usá-lo.
- A cobertura mínima de 85% passa a valer também para `magistrate_contracts`, que agora tem lógica (validação e classificação do protocolo).
- ADR-0002: versionamento e compatibilidade dos contratos.
- Documento do protocolo do target em `docs/target-protocol.md`, a referência para quem implementa um target (o Chronicle, em CH-1).
- Tag `contracts-v0.1.0` ao final, o ponto que o Chronicle fixa via fonte git do uv (D10).

## Capabilities

### New Capabilities
- `contracts`: os modelos públicos e as suas regras de validação, a exportação e a verificação dos JSON Schemas, e a política de versão e compatibilidade.
- `target-protocol`: os transportes shell e HTTP entre o runner e o target, o payload comum e a classificação das respostas (executado, falha de infraestrutura, violação de protocolo).

### Modified Capabilities
- `workspace`: a lista de dependências permitidas de `magistrate-contracts` deixa de ser vazia e passa a ser exatamente `pydantic`.
- `quality-gates`: a cobertura mínima de 85% passa a ser medida também sobre `magistrate_contracts`.

## Fora de escopo

- Carregar arquivos: ler JSONL e YAML, resolver caminhos, calcular `dataset_hash` (change 2, `dataset-loader`). Os contratos validam dados já parseados; o pacote não depende de PyYAML.
- Executar targets: subprocess, cliente HTTP, timeout, retry, concorrência, propagação do `TRACEPARENT` (changes 3 e 9). Esta change define e classifica as mensagens, não as transporta.
- Upcaster entre versões maiores (CT-03, P1): só existe quando houver uma v2.
- Descoberta dos modos suportados pelo target e a semântica de `hybrid` (RUN-06, RUN-11; changes 9 e 10). O campo `mode` já existe no `CaseRequest`.
- Semântica das métricas, do juiz e da estatística: a config valida a forma (nome, tipo, crítica, direção), e os parâmetros de cada tipo são validados pelo plugin nas changes 4 a 6.
- SDK (`@target`, `@metric`) e qualquer subcomando da CLI.
- Publicação no PyPI (D10).

## Integração com o Chronicle

Afeta diretamente a integração: implementa CT-01, CT-02, CT-04, CT-05 e CT-06, todos marcados **[C]**. É o primeiro artefato que o Chronicle consome: depois da tag `contracts-v0.1.0`, o adapter `chronicle eval-case` (CH-1) pode ser escrito e testado contra `magistrate-contracts` e os schemas publicados, sem o core. Os campos que o Chronicle usa já estão no contrato (`measurements` com `tests_passed`, `reviewer_score` e `iterations`; `trace_ref` com `task_id` e URL, CH-3; `baseline_trace_ref` e `mode`, CH-2). Nada muda no repositório do Chronicle por esta change.

## Impact

- **Código novo:** `packages/contracts/src/magistrate_contracts/` (modelos, protocolo, exportação de schemas), `schemas/`, testes de contrato em `tests/contracts/`.
- **Alterado:** `packages/contracts/pyproject.toml` (pydantic, versão 0.1.0), `tests/test_boundaries.py` (lista permitida), `pyproject.toml` da raiz (coverage, dev deps), `Makefile` (alvo `schemas`), `uv.lock`.
- **Dependências:** runtime dos contratos: `pydantic`. Dev: `jsonschema` e `openapi-spec-validator` (validar os artefatos gerados), `hypothesis` (round trip dos modelos).
- **Documentação:** `docs/target-protocol.md`, `docs/adr/0002-contract-versioning.md`, `README.md` (seção de contratos).
- **Chronicle:** nenhuma mudança; ganha um contrato fixável por tag.
