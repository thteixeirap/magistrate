## 1. API: suítes, latência e CORS

- [x] 1.1 `GET /suites` (design D6): modelos `SuiteSummary`/`SuiteList`, consulta agrupada, lista vazia com 200; testes com duas suítes e com banco vazio
- [x] 1.2 Latência no histórico (design D5): `HistoryEntry.latency_ms: {p50, p95} | null`, uma consulta a `case_results` para as runs da página, interpolação linear; testes com 10, 20, 30, 40, 100 → p50 30 e p95 88, e run sem casos → `null`
- [x] 1.3 CORS (design D2): `Settings.cors_origins`, `CORSMiddleware` só GET/OPTIONS sem credenciais, `--cors-origin` repetível no `serve` com o padrão das origens `:3100`; testes de origem permitida e desconhecida
- [x] 1.4 Snapshots de contrato (design D7): fixture determinística (duas runs da mesma suíte, com `trace_ref` com e sem `url`) gravando `tests/api/contract/{suites,history,compare,run}.json` (design D11); teste falha quando divergem, regravação com `MAGISTRATE_UPDATE_CONTRACT=1`
- [x] 1.5 `make check` verde

## 2. Esqueleto do dashboard

- [x] 2.1 `apps/dashboard` com Next.js 15, React 19, TypeScript strict, TanStack Query, ESLint, Vitest + Testing Library + MSW + jsdom (versões alinhadas a `../chronicle/apps/web/package.json`); scripts `dev`/`start` em `:3100`, `lint`, `typecheck`, `test`, `build`, `check`; `package-lock.json`
- [x] 2.2 `.gitignore` (`node_modules/`, `.next/`, `*.tsbuildinfo`), exclusão do lockfile no `check-added-large-files`, `make dashboard-check` e `make dashboard` (dev)
- [x] 2.3 Layout com navegação, `providers.tsx` (QueryClient), `src/lib/config.ts` (`NEXT_PUBLIC_MAGISTRATE_API`, padrão `http://127.0.0.1:8000`) com teste do padrão
- [x] 2.4 `src/lib/api-types.ts` e `src/lib/api.ts` (só GET, `ApiError` com status 0 para API inacessível, mensagem do `detail`); testes com MSW; `tests/contract.test.ts` com `satisfies` sobre os snapshots da tarefa 1.4

## 3. DSH-01: suítes e histórico

- [x] 3.1 Página `/` com a lista de suítes, estados carregando/erro/vazio e "API fora do ar em <endereço>"; testes
- [x] 3.2 `src/lib/series.ts` puro (rótulo versão → commit curto → run_id, lacunas para `null`, escala com intervalo) e `LineChart` em SVG (design D4); testes de rótulos e de lacuna
- [x] 3.3 Página `/suites/[name]`: séries por métrica (críticas identificadas), custo e latência p50/p95; tabela de runs com data, versão, branch, commit, modo, casos, taxa de erro, custo e latência; testes com 3 versões

## 4. DSH-02: comparação, run e caso

- [x] 4.1 Escolha de base e head na tabela da suíte (padrão as duas mais recentes, botão desabilitado com a mesma run) levando a `/compare?base=&head=`; teste da navegação
- [x] 4.2 Página `/compare`: vereditos, médias, delta, intervalo, MDE, crítica, destaque de regressão crítica, casos que mais regrediram com deltas, diff e links para o caso na base e no head; erro da API exibido; testes
- [x] 4.3 Página `/runs/[id]`: resumo e tabela de casos (status, scores, latência, custo, cache, `trace_ref`) com links para o caso; testes
- [x] 4.4 Página `/runs/[id]/cases/[caseId]`: cada repetição com status, output, scores e erros de score, latência, custo, cache, `trace_ref` e `baseline_trace_ref` (link quando há `url`, texto quando não); caso inexistente; testes incluindo o link `http://localhost:3000/tasks/task_1`

## 5. CI, docs e fechamento

- [x] 5.1 Job `dashboard` no `ci.yml` (setup-node 22 com cache npm, `npm ci`, lint, typecheck, test, build)
- [x] 5.2 `docs/adr/0015-dashboard.md` (design D10) e índice de ADRs
- [x] 5.3 `docs/dashboard.md` (subir API e dashboard, variáveis, CORS, rotas), `docs/api.md` (`/suites`, latência, `--cors-origin`) e README
- [x] 5.4 `make check` e `make dashboard-check` verdes
