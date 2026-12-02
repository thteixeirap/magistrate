## Context

O `run.json` imutável (RPT-01, ADR-0008) é escrito por `magistrate.runs.write_run` em `.magistrate/runs/<run_id>/run.json` e lido por `load_run`; `magistrate.compare.compare_runs` faz a comparação pareada e `cli_compare.comparison_json` monta o JSON do `compare --json`. O relatório (`report/model.py` → `render_markdown`/`render_html`) é o que a Action publica no PR. Não existe banco, servidor HTTP nem lista de casos regredidos.

Contratos: nenhum contrato novo ou alterado em `magistrate-contracts` (`RunArtifact` continua em `schema_version` 1; versão do pacote inalterada, sem tag). ADR: **sim**, `docs/adr/0014-postgres-projection-and-api.md`, porque a change introduz um pacote novo, um banco e uma API, e fixa a regra de reconstrução.

## Goals / Non-Goals

**Goals:**
- Projeção em Postgres reconstruível do zero, com teste que prova igualdade linha a linha (critério de pronto do §12).
- API com os quatro endpoints do §9, pronta para o dashboard da change 15.
- RPT-05 no relatório e, portanto, no comentário do PR.

**Non-Goals:**
- Autenticação, S3, publicação automática pela Action, OpenAPI exportado, porta `RunStore` no core (ver "Fora de escopo" da proposta).

## Decisions

**D1. Um pacote novo, `magistrate-api` em `apps/api`, com o store e a API juntos.** Módulo `magistrate_api`: `db.py` (engine, sessão, máscara da URL), `models.py` (tabelas SQLAlchemy 2 declarativas), `migrations/` (Alembic, configurado por código, sem `alembic.ini`), `projection.py` (artefato → linhas, `project_run`, `sync`, `rebuild`), `api.py` (FastAPI, `create_app(settings)`), `cli.py` (Typer, script `magistrate-api`). Depende de `magistrate` e `magistrate-contracts`. O core não ganha dependência de banco: a CLI e a imagem da Action continuam enxutas, e o teste de fronteiras passa a verificar isso. Alternativas descartadas: o store dentro do core com extra opcional (imports preguiçosos e mypy com dependência opcional; a Action instalaria o extra por engano com facilidade); dois pacotes (`store` e `api`), sem segundo consumidor que justifique.

**D2. Banco: Postgres em produção, SQLite nos testes, só tipos portáveis.** `sqlalchemy.JSON` com variante `JSONB` no Postgres, `DateTime(timezone=True)` (no SQLite, os valores lidos são normalizados para UTC), `Text`, `Integer`, `Float`, `Boolean`. Driver `psycopg` 3 (`postgresql+psycopg://`). Os testes do store e da API rodam por padrão num SQLite em arquivo temporário; com `MAGISTRATE_TEST_DATABASE_URL` definida, a fixture usa esse banco (um schema limpo por teste). No CI, um job novo `postgres` sobe o serviço `postgres:17` e roda `pytest tests/api` com a variável; o job `check` continua sem rede nem serviços. Alternativa descartada: testcontainers (exige Docker local para rodar os testes).

**D3. Esquema.** Chaves naturais, sem ids sintéticos, para que a reconstrução produza linhas idênticas:
- `suites(name PK)`.
- `dataset_versions(suite FK, dataset_hash, first_seen_at)`, PK `(suite, dataset_hash)`; `first_seen_at` é o menor `created_at` das runs com o hash (recalculado em cada projeção, portanto independente da ordem).
- `runs(run_id PK, suite FK, created_at, mode, git_commit, git_branch, git_pr, config_hash, dataset_hash, target_version, contracts_version, derived_from, baseline_run_id, cost_usd, duration_s, error_rate, case_count, metrics JSON, aggregates JSON, artifact_sha256)`, índice `(suite, created_at, run_id)`. `derived_from` e `baseline_run_id` não são FKs: a origem pode não estar projetada.
- `case_results(run_id FK ON DELETE CASCADE, case_id, repetition, status, scores JSON, latency_ms, cost_usd, cached, trace_system, trace_id, trace_url)`, PK `(run_id, case_id, repetition)`. O `status` usa o mesmo rótulo do relatório (`ok`, `agent error` ou o `kind` do erro de infraestrutura). O output não é copiado: está no artefato, servido por `GET /runs/{id}`.
- `comparisons(base_run_id FK, head_run_id FK, stats_hash, result JSON)`, PK `(base_run_id, head_run_id, stats_hash)`: cache derivado de `GET /compare`; `stats_hash` é o SHA-256 do `StatsConfig` serializado de forma canônica.

**D4. Imutabilidade e identidade do conteúdo.** `artifact_sha256` é o SHA-256 do JSON canônico do `RunArtifact` (`model_dump(mode="json")` com chaves ordenadas, sem espaços), e não dos bytes do arquivo, para que o mesmo artefato reformatado continue igual e o `POST` possa comparar sem reler o arquivo. Projetar um `run_id` presente com o mesmo hash não faz nada; com outro hash levanta `RunConflictError`.

**D5. Artefato primeiro, projeção depois.** `POST /runs` grava com `write_run` (atômico, sem sobrescrever) e só então projeta. Se o arquivo já existe, compara o hash canônico: igual → 200 (e projeta, caso a projeção esteja faltando); diferente → 409. Se a projeção falhar depois da gravação, o artefato continua lá e `sync` a repara: o banco nunca tem algo que os artefatos não têm.

**D6. `sync` e `rebuild`.** Ambos varrem `<artefatos>/**/run.json` (inclui a estrutura `<run_id>/run.json` do core), carregam com `load_run`, e projetam em ordem de `run_id` (ULID: ordem cronológica). `sync` pula os `run_id` já presentes com o mesmo hash. `rebuild` apaga, numa transação, `comparisons`, `case_results`, `runs`, `dataset_versions` e `suites`, e projeta tudo na mesma transação (no Postgres, quem lê durante a reconstrução vê a projeção antiga até o commit). Arquivos inválidos e conflitos são listados no stderr e fazem o comando terminar com 1, mas não abortam as demais runs. O schema não é criado pelo `sync`/`rebuild`: é preciso `migrate` antes (mensagem clara se as tabelas não existem).

**D7. API.** `create_app(Settings)` com `database_url`, `artifacts_dir` e `stats: StatsConfig` (de `--config magistrate.yaml`, seção `stats`, ou os padrões), injetados por dependência do FastAPI. Respostas com modelos Pydantic próprios do `magistrate_api` (`RunCreated`, `HistoryEntry`, `SuiteHistory`); `GET /runs/{id}` devolve o artefato como está no arquivo; `GET /compare` devolve `comparison_json(...)` (reusado do core, movido de `cli_compare` para `magistrate.compare` se o import cruzado com a CLI ficar estranho) mais `top_regressions` serializado de D8. `GET /health` responde `{"status": "ok"}` para o compose do dashboard. Endpoints síncronos (`def`), porque SQLAlchemy síncrono e I/O de arquivo bastam aqui; o FastAPI os roda no threadpool. `serve` chama `uvicorn.run` com `host` padrão `127.0.0.1` e porta 8000.

**D8. RPT-05 num módulo puro do core, `magistrate/regressions.py`.** `top_regressions(base, head, comparison, *, limit=5) -> RegressionList` (casos listados + total que pioraram). Usa `case_means` (média por caso entre repetições) só das métricas com comparação disponível na `RunComparison`. Delta direcional `d = (head - base) * s`, `s = +1` para `higher_is_better` e `-1` para `lower_is_better`; normalizado pela amplitude `max - min` dos valores por caso da métrica nas duas runs (amplitude 0 → métrica ignorada). Piorou se algum `d < 0`. Métrica com nota na base e sem nota na head para um caso que existe na head (erro de infraestrutura, timeout) conta como `d = -1` (pior possível), mesmo com amplitude 0, e mostra a head como `-`; caso ausente da head (dataset mudou) fica fora. Ordem: soma dos `d` normalizados negativos das críticas (crescente), depois a das não críticas, depois `case_id`. Normalizar evita que o custo em USD ou a latência dominem uma nota de 0 a 1; somar só as pioras evita que uma melhora numa métrica esconda a piora noutra. Diff: `difflib.unified_diff` do `json.dumps(output, indent=2, sort_keys=True, ensure_ascii=False)` da menor repetição com outcome de cada lado, rótulos `base/<case_id>` e `head/<case_id>`, 2 linhas de contexto, cortado em 60 linhas. Sem outcome: o texto do erro de infraestrutura. Alternativa descartada: ranquear por uma métrica só (a primeira crítica), que ignora regressões em suítes sem métrica crítica.

**D9. Renderização.** `ReportView` ganha `regressions` (lista de `RegressionRow` com `case_id`, deltas formatados, os dois `TraceLink`, linhas do diff, linhas cortadas) e `regressions_total`. Markdown: seção `### Most regressed cases` depois das notas da comparação, um `<details><summary>` por caso (com `case_id` escapado como HTML), a lista de deltas e o diff num bloco ` ```diff ` cuja cerca usa uma crase a mais que a maior sequência de crases do conteúdo. HTML: `<pre>` com `html.escape`, linhas com classe `add`/`del`. `build_report(..., max_regressions=5)`; `magistrate report --max-regressions N` (Typer `min=0`).

**D10. Fronteiras.** `test_boundaries.py` ganha: `magistrate` e `magistrate_contracts` não importam `magistrate_api`; a distribuição `magistrate` não declara `sqlalchemy`, `alembic`, `psycopg`, `fastapi`, `uvicorn`. `magistrate_api` também não importa nada do Chronicle (regra existente, agora cobrindo o membro novo).

## Risks / Trade-offs

- [SQLite e Postgres divergem (JSON, timezone, ordenação)] → só tipos portáveis, ordenação explícita com desempate, e o job `postgres` do CI roda os mesmos testes no Postgres real.
- [`comparisons` é um cache que pode ficar velho se o código da estatística mudar] → a chave inclui o `stats_hash`; a reconstrução apaga o cache; documentado em `docs/api.md` que `rebuild` o limpa após atualizar o Magistrate.
- [Varrer o diretório de artefatos a cada `sync` não escala para milhares de runs] → aceitável na v0.2 (poucas suítes); a consulta de `run_id`s presentes é uma só.
- [API sem autenticação] → escuta em `127.0.0.1` por padrão; follow-up antes de expor.
- [Seção de regressões aumenta o comentário do PR] → no máximo 5 casos, diffs de até 60 linhas dentro de `<details>`; bem abaixo do limite de 65 536 caracteres do GitHub.
