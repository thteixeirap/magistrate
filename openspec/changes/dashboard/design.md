## Context

A API da change 14 (`apps/api`, [ADR-0014](../../../docs/adr/0014-postgres-projection-and-api.md)) já serve `GET /runs/{id}` (o `run.json` inteiro, com os casos e o `trace_ref`), `GET /compare` (vereditos e `top_regressions` com diff) e `GET /suites/{name}/history` (agregados e totais por run). Faltam três coisas para o dashboard: uma lista de suítes para a página inicial, a latência por run no histórico (DSH-01 pede latência e os totais só têm a duração da run inteira) e permissão de CORS, porque o dashboard roda noutra origem.

A time-travel UI do Chronicle (`../chronicle/apps/web`) é a referência de stack (D9): Next.js 15, React 19, TanStack Query, Vitest + Testing Library + MSW, npm com `package-lock.json`, componentes cliente que chamam a API direto (com CORS), e snapshots JSON das respostas gravados pelos testes da API e verificados com `satisfies` pelo `tsc`. Ela escuta em `:3000` e a API do Chronicle em `:8100`.

## Goals / Non-Goals

**Goals:**
- DSH-01 e DSH-02 com o mínimo de mudança na API e nenhuma em `magistrate-contracts`.
- Mesmas convenções e ferramentas da UI do Chronicle, para que os dois apps se leiam igual.
- Testes do dashboard sem rede (MSW) e contrato com a API verificado no CI.

**Non-Goals:**
- DSH-03 (Pareto), autenticação, escrita pela UI, tempo real, imagem Docker, e2e com navegador.

## Decisions

### D1. App em `apps/dashboard`, fora do workspace uv, com a stack da UI do Chronicle
Next.js 15 (App Router) + React 19 + TypeScript strict, TanStack Query para busca e cache, Vitest + Testing Library + MSW para os testes, ESLint (`eslint-config-next`), npm com lockfile. Mesmas versões principais do `package.json` do Chronicle. O app escuta em **`:3100`** (`next dev -p 3100`), para rodar ao lado da UI do Chronicle (`:3000`).
*Alternativas:* pnpm (não está no ambiente, e o Chronicle usa npm); Vite + React Router sem Next (contraria D9).

### D2. Componentes cliente chamando a API direto, com CORS restrito na API
Como na UI do Chronicle, as páginas são componentes cliente que buscam a API em `NEXT_PUBLIC_MAGISTRATE_API` (padrão `http://127.0.0.1:8000`). A API ganha `CORSMiddleware` com allowlist explícita (`--cors-origin`, repetível; padrão `http://localhost:3100` e `http://127.0.0.1:3100`), métodos `GET` e `OPTIONS`, sem credenciais. `Settings` ganha `cors_origins: tuple[str, ...]`.
*Alternativas:* `rewrites` do Next fazendo proxy (sem CORS, mas o destino é resolvido no build e o padrão diverge do Chronicle); server components buscando no servidor (difíceis de testar com Vitest e MSW, e exigiriam o servidor Next para tudo). O CORS restrito a GET e a origens locais não amplia o que já é exposto em `127.0.0.1`.

### D3. Rotas
- `/` – suítes (`GET /suites`).
- `/suites/[name]` – gráficos e tabela de runs (`GET /suites/{name}/history?limit=200`); cada linha tem rádios "base" e "head" e o botão "Comparar" (desabilitado até escolher duas runs diferentes). Padrão: as duas runs mais recentes.
- `/compare?base=&head=` – vereditos e casos que mais regrediram (`GET /compare`).
- `/runs/[id]` – resumo e casos da run (`GET /runs/{id}`).
- `/runs/[id]/cases/[caseId]` – o caso, por repetição (mesmo `GET /runs/{id}`, filtrado no cliente). O `case_id` vai na URL com `encodeURIComponent`.
Parâmetros dinâmicos lidos com `useParams`/`useSearchParams` no cliente; páginas envolvem o componente em `Suspense` onde o Next exige.

### D4. Gráficos em SVG próprio, sem biblioteca
Um componente `LineChart` em SVG (pontos, linha, faixa do intervalo, lacunas para `null`, rótulos do eixo x com a versão, `<title>` em cada ponto para o tooltip nativo) cobre as três séries. São poucas dezenas de linhas, testáveis no jsdom pelo DOM, e evitam uma dependência de ~100 kB e o seu comportamento no jsdom. O rótulo do ponto é `target_version ?? git.commit?.slice(0, 7) ?? run_id.slice(-6)`. A lógica de séries (lacunas, rótulos, escala) fica em `src/lib/series.ts`, pura e testada à parte.
*Alternativas:* Recharts ou visx (dependência nova para três gráficos de linha simples).

### D5. Latência no histórico calculada na consulta, sem migração
`GET /suites/{name}/history` busca `run_id, latency_ms` de `case_results` para as runs selecionadas (uma consulta com `IN`) e calcula a mediana e o p95 por interpolação linear (a mesma do `numpy.percentile` padrão, já dependência do core). O campo novo é `latency_ms: {p50, p95} | null` em `HistoryEntry`. Todas as linhas contam, inclusive as com erro: um timeout é latência real que o usuário quer ver.
*Alternativas:* colunas novas em `runs` com migração 0002 e backfill (mais código e um `rebuild` obrigatório, para um cálculo barato: no máximo 1000 runs por resposta).

### D6. `GET /suites`
`SELECT suite, count(*), max(created_at) FROM runs GROUP BY suite ORDER BY suite`, resposta `{"suites": [{"name", "run_count", "last_run_at"}]}`. Lista vazia quando não há runs (não é 404: a página inicial precisa distinguir "sem runs" de "API fora").

### D7. Contrato por snapshots
Os testes da API gravam em `apps/api/tests/contract/*.json` as respostas de `/suites`, `/suites/{name}/history`, `/compare` e `/runs/{id}` de uma fixture determinística, e falham se o arquivo gravado divergir (regravação explícita com `MAGISTRATE_UPDATE_CONTRACT=1`). O dashboard importa esses JSON em `tests/contract.test.ts` com `satisfies <Tipo>`, então o `tsc` falha quando o formato muda. Os tipos ficam escritos à mão em `src/lib/api-types.ts` (como no Chronicle).
*Alternativa:* gerar tipos do `/openapi.json` (o `/compare` e o `/runs/{id}` não têm `response_model`, então o OpenAPI não os descreve).

### D8. Erros e estados
`ApiError(status, message)`; status 0 = API inacessível. Toda página tem os estados carregando, erro (mensagem da API, ou "API fora do ar em <endereço>") e vazio. Nenhum `fetch` com método diferente de `GET`.

### D9. CI e Makefile
Job `dashboard` no `ci.yml` (setup-node 22 com cache npm, `npm ci`, lint, typecheck, test, build) com `working-directory: apps/dashboard`. Ele roda sempre (o CI é rápido e o repositório é pequeno; o filtro de caminhos do Chronicle fica para depois). `make dashboard-check` roda o mesmo localmente; `make check` continua só Python, para não exigir Node em quem mexe só no core. O `check-added-large-files` do pre-commit exclui `apps/dashboard/package-lock.json`, e `.gitignore` ganha `node_modules/`, `.next/` e `*.tsbuildinfo` (o `next-env.d.ts` é versionado, como no Chronicle).

### D10. ADR
Novo [ADR-0015](../../../docs/adr/0015-dashboard.md) registra D1, D2, D4 e D7: stack, CORS em vez de proxy, gráficos sem biblioteca e contrato por snapshots.

### D11. Desvios registrados na implementação
- **Local dos snapshots (D7):** ficam em `tests/api/contract/*.json` (e o teste em `tests/api/test_contract.py`), junto dos demais testes da API do repositório, e não em `apps/api/tests/contract/`: o pacote `apps/api` não tem diretório de testes. O dashboard os importa por `../../../tests/api/contract/*.json`.
- **Métricas críticas na página da suíte (DSH-01):** `GET /suites/{name}/history` não diz quais métricas são críticas. Em vez de mudar a resposta, a página lê também `GET /runs/{id}` da run mais recente e usa o `metrics[*].critical` dela; sem essa resposta, nenhuma métrica aparece como crítica.
- **Tipo do veredito:** `MetricComparison.verdict` é `string | null` (e não a união literal) porque o `satisfies` do `tsc` alarga os literais dos JSON importados para `string`.
- **Idioma da UI:** os textos das páginas estão em português, como na UI do Chronicle; nomes e código em inglês.
- **Workspace uv:** `apps/dashboard` casava com o glob `apps/*` dos membros do workspace; o `pyproject.toml` da raiz o exclui (`exclude = ["apps/dashboard"]`), sem mudar o `uv.lock`.
- **Sem `output: "standalone"`:** a opção do Chronicle serve à imagem Docker, que está fora de escopo.

### Contratos
Nenhum contrato novo ou alterado em `magistrate-contracts`; `schema_version` do `run.json` continua 1. As mudanças são só na resposta da API (campo novo em `HistoryEntry`, rota nova), que não é contrato publicado.

## Risks / Trade-offs

- [O lockfile do npm passa de 300 kB e os `node_modules` deixam o CI mais lento] → cache do npm no `setup-node`; exclusão do lockfile no limite do pre-commit.
- [Snapshots desatualizados escondem uma mudança de formato] → o teste da API compara com o arquivo gravado e falha; a regravação é explícita.
- [CORS mal configurado expõe a API a outra origem] → allowlist exata (sem `*`), só GET, sem credenciais, teste de origem desconhecida.
- [Gráfico próprio sem eixos ricos] → suficiente para DSH-01; o Pareto (change 20) reavalia uma biblioteca se precisar.
- [`/runs/{id}` traz o artefato inteiro na página do caso] → aceitável para runs de até milhares de casos; endpoint por caso fica como follow-up.

## Migration Plan

Nenhuma migração de banco. Atualizar a API e subir o dashboard (`cd apps/dashboard && npm ci && npm run dev`). Rollback: reverter o PR; a API continua compatível com clientes antigos (só ganhou campo e rota).
