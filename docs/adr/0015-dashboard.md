# 0015. Dashboard web

- **Status:** Aceito
- **Data:** 2026-12-02
- **Change:** `openspec/changes/dashboard`

## Contexto e problema

A API da [ADR-0014](0014-postgres-projection-and-api.md) deixou as runs consultáveis por HTTP, mas
ainda não havia como ver a evolução de uma suíte nem navegar de uma comparação até o caso e a
execução que o produziu (DSH-01, DSH-02). Que stack usar, como o navegador chega à API e como
garantir que a UI acompanhe o formato das respostas?

## Critérios de decisão

- Mesma stack da time-travel UI do Chronicle (PRD §6.1, D9), para os dois apps se lerem igual.
- Nenhuma mudança em `magistrate-contracts`.
- Testes sem rede e sem navegador real.
- Mudar o formato de uma resposta da API tem que quebrar o CI do dashboard.

## Opções consideradas

1. Next.js com componentes cliente chamando a API direto, com CORS restrito.
2. Next.js com `rewrites` fazendo proxy para a API (sem CORS).
3. Next.js com server components buscando a API no servidor.

## Decisão

Opção escolhida: **1**.

1. **Stack (D1).** `apps/dashboard`, fora do workspace uv: Next.js 15 (App Router), React 19,
   TypeScript strict, TanStack Query, ESLint, Vitest + Testing Library + MSW, npm com
   `package-lock.json`, mesmas versões principais do Chronicle. Escuta em `:3100`, ao lado da UI do
   Chronicle (`:3000`).
2. **CORS em vez de proxy (D2).** As páginas são componentes cliente que chamam a API em
   `NEXT_PUBLIC_MAGISTRATE_API` (padrão `http://127.0.0.1:8000`). A API só libera as origens de
   `--cors-origin` (padrão `http://localhost:3100` e `http://127.0.0.1:3100`), só para `GET` e
   `OPTIONS`, sem credenciais e sem `*`. O dashboard só faz `GET`.
3. **Gráficos em SVG próprio (D4).** Um `LineChart` de poucas dezenas de linhas cobre as séries de
   qualidade, custo e latência, com lacuna (nunca zero) onde falta valor e o rótulo do ponto vindo
   da versão do target, do commit curto ou do fim do `run_id`. Evita uma dependência de ~100 kB e
   é testável no jsdom pelo DOM.
4. **Contrato por snapshots (D7).** Os testes da API gravam as respostas de uma fixture
   determinística em `tests/api/contract/*.json` e falham se divergirem (regravação explícita com
   `MAGISTRATE_UPDATE_CONTRACT=1`). O dashboard atribui esses JSON aos tipos escritos à mão com
   `satisfies`, então o `tsc` falha quando o formato muda.

## Opções descartadas

- **Proxy por `rewrites`:** o destino é resolvido no build e o padrão diverge do Chronicle.
- **Server components:** difíceis de testar com Vitest e MSW e exigiriam o servidor Next para tudo.
- **Recharts ou visx:** dependência nova para três gráficos de linha simples; o Pareto (change 20)
  reavalia.
- **Tipos gerados do `/openapi.json`:** `/compare` e `/runs/{id}` não têm `response_model`.

## Consequências

- Dashboard e API continuam sem autenticação e só locais.
- O CI ganha o job `dashboard` (Node 22); `make check` continua só Python e `make dashboard-check`
  roda o equivalente local.
- `/runs/{id}` traz o artefato inteiro para a página do caso; um endpoint por caso fica como
  follow-up para runs muito grandes.
- `magistrate-contracts` não muda.
