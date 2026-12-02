# Dashboard

O `apps/dashboard` é um app Next.js (React 19, TypeScript) que mostra no navegador o que a
[API](api.md) serve: o histórico de cada suíte (DSH-01) e a comparação de duas runs quaisquer, até o
caso individual e o seu `trace_ref` (DSH-02). É só leitura: faz apenas `GET` na API e não lê arquivos
nem o banco. Decisões na [ADR-0015](adr/0015-dashboard.md).

## Subir a API e o dashboard

Pré-requisitos: Node 22 e uma API no ar com runs projetadas (veja [api.md](api.md)).

```bash
uv run magistrate-api serve                  # a API em http://127.0.0.1:8000
cd apps/dashboard
npm ci
npm run dev                                  # http://localhost:3100  (ou: make dashboard)
```

Para servir o build de produção: `npm run build && npm run start` (também na porta 3100).

## Variáveis

| Variável | Padrão | Para quê |
|---|---|---|
| `NEXT_PUBLIC_MAGISTRATE_API` | `http://127.0.0.1:8000` | Endereço da API, lido pelo navegador. É embutido no build: mude-a antes de `npm run build`. |

## CORS

O navegador, em `:3100`, chama a API em outra origem; por isso a API libera só as origens de
`--cors-origin` (padrão `http://localhost:3100` e `http://127.0.0.1:3100`), só para leitura. Se o
dashboard rodar em outro endereço, passe a origem dele ao `serve`:

```bash
uv run magistrate-api serve --cors-origin http://localhost:4000
```

Sem isso, as páginas mostram a API como fora do ar.

## Rotas

| Rota | Mostra | Chama |
|---|---|---|
| `/` | As suítes, com o número de runs e a data da última. | `GET /suites` |
| `/suites/{nome}` | Séries no tempo de qualidade (média e intervalo por métrica, críticas identificadas), custo e latência (mediana e p95 por caso); tabela das runs; escolha de base e head. | `GET /suites/{nome}/history`, `GET /runs/{id}` (da mais recente, para saber as métricas críticas) |
| `/compare?base=&head=` | Vereditos, médias, delta, intervalo, MDE e criticidade por métrica, com as regressões críticas destacadas, e os casos que mais regrediram com o diff. | `GET /compare` |
| `/runs/{id}` | Resumo da run e tabela dos casos. | `GET /runs/{id}` |
| `/runs/{id}/cases/{caso}` | Cada repetição do caso: status, output, scores, latência, custo, cache e `trace_ref`. | `GET /runs/{id}` |

Cada ponto dos gráficos é rotulado pela versão do target da run ou, sem versão, pelos 7 primeiros
caracteres do commit; uma métrica sem média numa run aparece como lacuna, nunca como zero. Na
página da suíte, as duas runs mais recentes vêm escolhidas como base e head; o botão "Comparar"
fica desabilitado enquanto as duas escolhas forem a mesma run.

## `trace_ref`

Um `trace_ref` com `url` vira link que abre a execução no sistema de origem; para o Chronicle, a
tarefa na time-travel UI (por exemplo `http://localhost:3000/tasks/task_1`). Sem `url`, a página
mostra o sistema e o id, sem link. O `baseline_trace_ref` de uma run `hybrid` é mostrado do mesmo
jeito.

## Desenvolvimento

```bash
make dashboard-check     # npm ci, lint, tsc, testes (Vitest + MSW) e build
```

Os testes nunca tocam a rede: a API é simulada com MSW. O `tests/contract.test.ts` atribui os
snapshots de `tests/api/contract/*.json` aos tipos de `src/lib/api-types.ts`; quando a API muda o
formato de uma resposta e os snapshots são regravados, o `tsc` falha até os tipos acompanharem.
