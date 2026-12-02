# Projeção em Postgres e API HTTP

O `magistrate-api` (`apps/api`) guarda as runs num banco relacional e as serve por HTTP. O
`run.json` continua sendo a fonte da verdade: o banco é uma **projeção** derivada só dos artefatos,
sem nenhuma coluna de horário de ingestão, que pode ser apagada e reconstruída a qualquer momento
([ADR-0014](adr/0014-postgres-projection-and-api.md)).

## Subir o banco

Qualquer Postgres 15 ou mais novo serve. Para desenvolver:

```bash
docker run -d --name magistrate-db -p 5432:5432 \
  -e POSTGRES_USER=magistrate -e POSTGRES_PASSWORD=magistrate -e POSTGRES_DB=magistrate \
  postgres:17
export MAGISTRATE_DATABASE_URL=postgresql://magistrate:magistrate@localhost:5432/magistrate
export MAGISTRATE_ARTIFACTS_DIR=.magistrate/runs     # o padrão
```

A URL vem de `--database-url` ou de `MAGISTRATE_DATABASE_URL`, e o diretório de artefatos de
`--artifacts` ou de `MAGISTRATE_ARTIFACTS_DIR`. A senha nunca aparece na saída dos comandos.

## Comandos

```bash
uv run magistrate-api migrate    # cria ou atualiza as tabelas (Alembic, até a última migração)
uv run magistrate-api sync       # projeta as runs do diretório que ainda não estão no banco
uv run magistrate-api rebuild    # apaga a projeção e a reconstrói do zero a partir dos artefatos
uv run magistrate-api serve      # sobe a API em 127.0.0.1:8000
```

- `sync` e `rebuild` imprimem quantas runs foram projetadas, já presentes, inválidas e em
  conflito. Um arquivo inválido ou um conflito (mesmo `run_id` com outro conteúdo) é listado no
  stderr, não impede as demais runs e faz o comando sair com 1.
- Sem URL do banco, os comandos saem com 2. Sem as tabelas, a mensagem pede o `migrate`.
- O `rebuild` roda numa transação: quem lê durante a reconstrução vê a projeção antiga até o
  commit. Use-o também depois de atualizar o Magistrate, para limpar o cache de comparações.
- `serve` aceita `--host` (padrão `127.0.0.1`), `--port` (padrão 8000), `--config magistrate.yaml`
  (a seção `stats` usada em `/compare`) e `--cors-origin` (repetível; veja abaixo).

## Tabelas

`suites`, `dataset_versions` (a primeira vez que cada `dataset_hash` apareceu), `runs` (metadados,
totais, métricas, agregados e o SHA-256 do artefato), `case_results` (uma linha por caso e
repetição, com status, scores, latência, custo e o `trace_ref`) e `comparisons` (cache de
`GET /compare`, por `base`, `head` e hash da configuração estatística). O output dos casos fica no
artefato, servido por `GET /runs/{id}`.

## Endpoints

Sem autenticação nesta versão: não exponha a porta fora da máquina.

| Método e caminho | Faz |
|---|---|
| `POST /runs` | Recebe um `run.json`, grava o artefato e o projeta. 201 se gravou o artefato ou projetou uma run nova no banco (`created: true`), 200 só se os dois já existiam e são idênticos (`created: false`), 409 se o `run_id` existe com outro conteúdo, 422 se não é um `RunArtifact`. |
| `GET /runs/{id}` | O `run.json` completo. 404 se não existe. |
| `GET /compare?base=&head=` | O mesmo JSON de `magistrate compare --json`, mais `top_regressions`. 404 se uma run não existe, 422 se são de suítes diferentes. |
| `GET /suites` | As suítes com runs, em ordem alfabética: `name`, `run_count` e `last_run_at`. Sem runs, 200 com a lista vazia. |
| `GET /suites/{name}/history?limit=` | As runs da suíte em ordem cronológica (`limit` de 1 a 1000, padrão 100, as mais recentes), cada uma com os totais, `latency_ms` (`p50` e `p95` de todos os resultados da run, inclusive os com erro; `null` sem casos) e os agregados por métrica. 404 se a suíte não tem runs. |
| `GET /health` | `{"status": "ok"}`. |

```bash
curl -X POST http://127.0.0.1:8000/runs -H 'content-type: application/json' \
  --data-binary @.magistrate/runs/01M8EM30PKJ6Q6ADRG6YM7K93F/run.json
# {"run_id": "01M8EM30PKJ6Q6ADRG6YM7K93F", "created": true}

curl 'http://127.0.0.1:8000/compare?base=01M8EM30PKJ6Q6ADRG6YM7K93F&head=01M8EM31Q91XSQ9NGZPGQ48JPX'
# {"suite": "demo", "metrics": [...], "critical_regressions": [], "top_regressions": {"total": 2, "cases": [...]}}

curl 'http://127.0.0.1:8000/suites/demo/history?limit=20'
# {"suite": "demo", "runs": [{"run_id": "...", "created_at": "...", "git": {...}, "metrics": {"m": {"mean": 0.5, "ci": null, "n": 3}}}]}
```

O `POST /runs` grava o artefato primeiro e só depois projeta; se a projeção falhar, o artefato
fica e o `sync` a repara. A documentação interativa da API sai em `/docs` e o esquema em
`/openapi.json`.

### CORS

O navegador só consegue ler a API a partir das origens liberadas: `--cors-origin` (repetível), com
o padrão `http://localhost:3100` e `http://127.0.0.1:3100`, as do [dashboard](dashboard.md) local.
A liberação vale só para `GET` e `OPTIONS`, sem credenciais; uma origem fora da lista não recebe
`access-control-allow-origin`. `--no-cors` não libera nenhuma origem (para servir a API sem
navegador).

```bash
uv run magistrate-api serve --cors-origin http://localhost:3100 --cors-origin https://painel.exemplo
```

### Cache de comparações

O resultado de `/compare` fica em `comparisons`, chaveado por `base`, `head` e um hash da seção
`stats`, da versão instalada do `magistrate` e do limite de regressões, e é reaproveitado enquanto nada disso muda. Só vai para o cache quando as duas runs estão
projetadas. O `rebuild` o limpa.

## Snapshots de contrato

`tests/api/test_contract.py` grava as respostas de `/suites`, `/suites/{name}/history`, `/compare` e
`/runs/{id}` de uma fixture determinística em `tests/api/contract/*.json` e falha se a resposta
divergir do arquivo. O `tsc` do dashboard confere esses JSON contra os seus tipos. Depois de mudar
o formato de uma resposta de propósito, regrave com `MAGISTRATE_UPDATE_CONTRACT=1 uv run pytest
tests/api/test_contract.py --no-cov` e rode `make dashboard-check`.

## Testes

Os testes de `tests/api` usam um SQLite temporário. Para rodá-los num Postgres de verdade (o job
`postgres` do CI faz isso), aponte a variável para um banco descartável, porque cada teste apaga
as tabelas:

```bash
export MAGISTRATE_TEST_DATABASE_URL=postgresql+psycopg://magistrate:magistrate@localhost:5432/magistrate_test
make test-postgres
```
