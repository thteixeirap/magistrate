# 0014. Projeção em Postgres e API HTTP

- **Status:** Aceito
- **Data:** 2026-12-02
- **Change:** `openspec/changes/postgres-store-and-api`

## Contexto e problema

Cada run vivia só como um `run.json` em disco ou num artefato do GitHub: não havia como consultar
o histórico de uma suíte nem servir runs e comparações ao dashboard. O PRD pede a persistência em
Postgres como projeção reconstruível (RPT-04, §6 "artefato como fonte da verdade") e uma API HTTP
(§9). Como persistir sem tirar do `run.json` o papel de fonte da verdade, e sem pesar no core?

## Critérios de decisão

- O `run.json` continua imutável e é a única fonte da verdade (RPT-01).
- Apagar o banco e reconstruí-lo dos artefatos tem que dar as mesmas linhas.
- A CLI e a imagem da Action não instalam banco nem servidor.
- Os testes não exigem Postgres nem rede.

## Opções consideradas

1. Store dentro do core, com extra opcional de dependências.
2. Dois pacotes, `store` e `api`.
3. Um pacote novo, `magistrate-api`, com o store e a API juntos.

## Decisão

Opção escolhida: **3**, porque só a API consome o store e o core não ganha dependências.

1. **Um pacote, `magistrate-api` em `apps/api` (D1).** Depende de `magistrate` e de
   `magistrate-contracts`; o core e os contratos não o importam e não declaram `sqlalchemy`,
   `alembic`, `psycopg`, `fastapi` nem `uvicorn`. O `tests/test_boundaries.py` verifica as duas
   coisas.
2. **Postgres em produção, SQLite nos testes (D2).** Só tipos portáveis (`JSON` com variante
   `JSONB`, `DateTime(timezone=True)`, `Text`, `Integer`, `Float`, `Boolean`). Os testes usam um
   SQLite temporário; com `MAGISTRATE_TEST_DATABASE_URL` usam o banco indicado, e o job `postgres`
   do CI roda `tests/api` num serviço `postgres:17`.
3. **Chaves naturais, sem ids sintéticos (D3).** `suites(name)`, `dataset_versions(suite,
   dataset_hash)`, `runs(run_id)`, `case_results(run_id, case_id, repetition)` e
   `comparisons(base, head, stats_hash)`. Nenhuma coluna guarda o horário da ingestão, e
   `first_seen_at` é o menor `created_at` das runs com o hash, então a ordem de projeção não
   importa. O output dos casos não é copiado: está no artefato.
4. **Imutabilidade pelo hash canônico (D4).** `artifact_sha256` é o SHA-256 do JSON canônico do
   `RunArtifact` (chaves ordenadas, sem espaços), não dos bytes do arquivo. Mesmo `run_id` e mesmo
   hash não faz nada; hash diferente é `RunConflictError`, nunca uma sobrescrita.
5. **Artefato primeiro, projeção depois (D5).** O `POST /runs` grava com `write_run` e só então
   projeta; se a projeção falhar, o artefato fica e o `sync` repara. O banco nunca tem algo que os
   artefatos não têm.
6. **`sync` e `rebuild` (D6).** Varrem `<artefatos>/**/run.json` em ordem de `run_id` (ULID:
   cronológica). O `rebuild` apaga a projeção e o cache de comparações e reprojeta tudo na mesma
   transação. Arquivo inválido ou conflito é listado, não aborta as demais runs e faz o comando
   sair com 1.
7. **Casos que mais regrediram no core, em módulo puro (D8).** `magistrate/regressions.py` ordena
   pela piora direcional normalizada pela amplitude da métrica (críticas, depois as demais, depois
   `case_id`), de modo que o custo em USD não domina uma nota de 0 a 1 e uma melhora não esconde
   uma piora. O relatório e a API usam a mesma função.

## Opções descartadas

- **Extra opcional no core:** imports preguiçosos, mypy com dependência opcional e o risco de a
  Action instalar o extra por engano.
- **Dois pacotes:** sem um segundo consumidor que o justifique.
- **testcontainers:** exigiria Docker para rodar os testes.
- **Ranquear por uma métrica só:** ignora regressões em suítes sem métrica crítica.

## Consequências

- A API não tem autenticação: `serve` escuta em `127.0.0.1` por padrão. É preciso resolver isso
  antes de expô-la fora da máquina.
- `comparisons` é um cache derivado, chaveado pelo `stats_hash`; depois de atualizar o Magistrate,
  `rebuild` o limpa.
- Os artefatos ficam num diretório local; S3 (§6.1) é follow-up.
- `magistrate-contracts` não muda.
