## Why

Hoje cada run vive só como um `run.json` em disco ou num artefato do GitHub: não há como consultar o histórico de uma suíte, nem servir runs e comparações para o dashboard da change 15. O PRD pede a persistência em Postgres como **projeção reconstruível** a partir dos artefatos (RPT-04, §6 "artefato como fonte da verdade"), uma API HTTP para o dashboard (§9) e, no relatório, os casos que mais regrediram com o diff do output (RPT-05). Esta é a change 14 do §12 (v0.2), com o critério de pronto "projeção reconstruída do zero a partir dos artefatos".

## What Changes

- **RPT-04:** novo pacote de workspace `magistrate-api` em `apps/api` (§6.2), com a projeção em Postgres (SQLAlchemy 2 + Alembic, §6.1) das tabelas do §8: `suites`, `dataset_versions`, `runs`, `case_results` e `comparisons`.
  - O `run.json` continua sendo a fonte da verdade: a projeção é derivada só dos artefatos, de forma determinística (nenhuma coluna de horário de ingestão), e pode ser apagada e reconstruída a qualquer momento.
  - CLI `magistrate-api`: `migrate` (Alembic até `head`), `sync` (projeta as runs do diretório de artefatos que ainda não estão no banco), `rebuild` (apaga a projeção e reconstrói do zero a partir dos artefatos) e `serve`.
  - Uma run já projetada com o mesmo `run_id` e conteúdo diferente é um conflito, nunca uma sobrescrita (o `run.json` é imutável, RPT-01).
- **API HTTP (§9)**, em FastAPI, consumida pelo dashboard:
  - `POST /runs`: recebe um `run.json`, grava o artefato imutável no diretório de artefatos e depois o projeta; reenviar a mesma run é idempotente, enviar conteúdo diferente com o mesmo `run_id` responde 409.
  - `GET /runs/{id}`: o `run.json` completo.
  - `GET /compare?base=&head=`: a mesma comparação do `magistrate compare --json`, mais os casos que mais regrediram; o resultado fica em `comparisons` como cache derivado.
  - `GET /suites/{name}/history`: runs da suíte em ordem cronológica, com git, modo, dataset, versão do target, agregados e totais (base do DSH-01).
- **RPT-05:** o relatório Markdown e o HTML de uma comparação ganham a seção "casos que mais regrediram": até 5 casos (configurável no `magistrate report`), ordenados pela piora nas métricas críticas, com o delta por métrica, o `trace_ref` dos dois lados e o diff unificado do output. Como o comentário do PR é o relatório Markdown, a Action passa a mostrar esses casos (como o §9 já descreve).
- CI: um job com um serviço Postgres roda os testes do store e da API contra o Postgres real; o job principal roda os mesmos testes em SQLite.
- `magistrate-contracts` não muda (sem tag nova); o core não ganha dependência de banco nem de servidor.

## Capabilities

### New Capabilities

- `run-store`: projeção das runs em Postgres, reconstruível a partir dos artefatos (RPT-04), e a CLI `magistrate-api`.
- `http-api`: API HTTP de runs, comparação e histórico por suíte (§9).

### Modified Capabilities

- `reports`: seção de casos que mais regrediram, com diff de output (RPT-05).
- `cli`: opção do `magistrate report` que limita quantos casos regredidos aparecem.
- `workspace`: novo membro `apps/api` (`magistrate-api`), que o core e os contratos não importam.

## Fora de escopo

- Autenticação e autorização da API (o `serve` escuta em `127.0.0.1` por padrão); fica como follow-up antes de expor a API fora da máquina.
- Artefatos em S3 (§6.1): o diretório de artefatos é local nesta change.
- A Action publicar runs na API automaticamente (`POST /runs` no fim do job).
- Dashboard (change 15), Pareto (change 20) e o planejamento de dataset (change 17).
- Exportar o OpenAPI da API para `schemas/` com teste de drift (o dashboard pode ler o `/openapi.json` servido).
- Uma porta `RunStore` no core: só há um consumidor (a API); entra quando o core precisar.

## Integração com o Chronicle

Nenhum requisito desta change é marcado [C]. Nada muda no protocolo do target nem em `magistrate-contracts`. O `trace_ref` de cada caso passa a ser consultável pela API, que é o que a change 15 usa para levar do dashboard até a time-travel UI do Chronicle.

## Impact

- Novo `apps/api` (`magistrate-api`): `magistrate_api/{db,models,projection,api,cli}.py` e migrações Alembic.
- `packages/core`: novo `magistrate/regressions.py` (RPT-05, puro); `report/{model,markdown,html}.py`; `cli_report.py`.
- `pyproject.toml` da raiz (membro do workspace, cobertura, mypy), `uv.lock`, `.github/workflows/ci.yml` (job com Postgres).
- Dependências novas só em `magistrate-api`: FastAPI, SQLAlchemy 2, Alembic, psycopg 3, uvicorn.
- `docs/adr/0014-postgres-projection-and-api.md`, `docs/api.md`, README.
