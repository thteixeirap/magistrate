## 1. RPT-05 no core

- [x] 1.1 `magistrate/regressions.py` (design D8): `RegressedCase`, `RegressionList`, `top_regressions(base, head, comparison, *, limit=5)`; deltas direcionais normalizados pela amplitude, ordem crítica → demais → `case_id`, diff unificado do output cortado em 60 linhas, erro de infraestrutura quando falta outcome. Testes em `tests/test_regressions.py` (ordem pela crítica, `lower_is_better`, amplitude zero, métrica não comparada ignorada, repetições, outcome ausente, corte do diff, limite e total).
- [x] 1.2 `report/model.py`, `markdown.py`, `html.py` (design D9): `regressions` e `regressions_total` em `ReportView`, `build_report(..., max_regressions=5)`, seção em Markdown com `<details>` e cerca de crases adaptativa, seção em HTML com `<pre>` escapado; "nenhum caso regrediu"; "outros N pioraram". Testes em `tests/report/` (cenários do spec `reports`, inclusive crases e `<script>` no output).
- [x] 1.3 `cli_report.py`: `--max-regressions` (padrão 5, `min=0`); testes em `tests/test_cli_report.py` (limite 2 de 4, 0 omite, negativo → código 2).

## 2. Pacote `magistrate-api` e o banco

- [x] 2.1 `apps/api/pyproject.toml` (`magistrate-api`, script `magistrate-api`, deps FastAPI, SQLAlchemy 2, Alembic, psycopg[binary] 3, uvicorn, typer), membro do workspace na raiz, `uv lock`; mypy (`files`, `mypy_path` se preciso), cobertura (`--cov=magistrate_api`, `source`), `testpaths`. `magistrate_api.__version__`; teste de versão em `tests/test_workspace.py`.
- [x] 2.2 `test_boundaries.py` (design D10): core e contratos não importam `magistrate_api`; distribuição `magistrate` sem `sqlalchemy`, `alembic`, `psycopg`, `fastapi`, `uvicorn`; Chronicle proibido também em `magistrate_api`.
- [x] 2.3 `db.py` (engine, sessão, `mask_url`) e `models.py` (design D3); migração inicial do Alembic configurada por código (`upgrade(url)`); fixture de banco em `tests/api/conftest.py` (SQLite temporário, ou `MAGISTRATE_TEST_DATABASE_URL` com schema limpo). Teste: depois de `upgrade`, o autogenerate do Alembic não encontra diferença com os modelos.
- [ ] 2.4 `projection.py`: `artifact_sha256` canônico (D4), `project_run` (linhas de `suites`, `dataset_versions` com `first_seen_at` mínimo, `runs`, `case_results` com status, custo e `trace_ref`), `RunConflictError`, `sync` e `rebuild` (D6) com relatório de projetadas, presentes, inválidas e conflitos. Testes: cenários do spec `run-store` (run projetada, versão de dataset, idempotência, conflito, artefato inválido) e o critério de pronto: projetar incrementalmente em ordem embaralhada, despejar as tabelas ordenadas, `rebuild` num banco novo, despejos iguais.

## 3. API HTTP

- [ ] 3.1 `api.py` (design D5 e D7): `create_app(Settings)`, `POST /runs` (201, 200 idempotente, 409, 422), `GET /runs/{id}` (200, 404), `GET /compare` (resultado de `comparison_json` + `top_regressions`, cache em `comparisons` por `stats_hash`, 404, 422), `GET /suites/{name}/history` (ordem, `limit` 1..1000, 404), `GET /health`. Testes com `fastapi.testclient.TestClient` em `tests/api/test_api.py`, inclusive a igualdade com `magistrate compare --json` e o reaproveitamento do cache.
- [ ] 3.2 `cli.py` (`magistrate-api migrate|sync|rebuild|serve`): `--database-url`/`MAGISTRATE_DATABASE_URL`, `--artifacts`/`MAGISTRATE_ARTIFACTS_DIR`, `--config` (stats) no `serve`, host padrão `127.0.0.1`; URL mascarada em toda saída; códigos 0, 1 e 2; mensagem clara sem tabelas. Testes com `CliRunner` (sync incremental, senha mascarada, sem URL → 2, rebuild com inválido → 1, `serve` com `uvicorn.run` substituído por um falso que registra host e porta).

## 4. CI e documentação

- [ ] 4.1 `.github/workflows/ci.yml`: job `postgres` com serviço `postgres:17` (healthcheck), `uv sync --locked` e `uv run --frozen pytest tests/api --no-cov` com `MAGISTRATE_TEST_DATABASE_URL`; um alvo `make test-postgres` equivalente para uso local.
- [ ] 4.2 `docs/adr/0014-postgres-projection-and-api.md` (D1 a D6, D8) e índice de ADRs; `docs/api.md` (subir Postgres, `migrate`, `sync`, `rebuild`, `serve`, endpoints com exemplos, cache de comparações, sem autenticação); README (RPT-05 no relatório, link para `docs/api.md`, estrutura do repo com `apps/api`).
- [ ] 4.3 `make check` verde.
