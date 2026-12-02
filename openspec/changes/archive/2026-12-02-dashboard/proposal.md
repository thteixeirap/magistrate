## Why

A change 14 deixou as runs consultáveis por HTTP, mas ainda não há como **ver** a evolução de uma suíte nem navegar de uma comparação até o caso e a execução que o produziu. O PRD pede um dashboard que mostre qualidade, custo e latência por versão ao longo do tempo (DSH-01) e que compare duas runs quaisquer, levando até o caso individual e o seu `trace_ref` (DSH-02), em Next.js + TypeScript, a mesma stack da time-travel UI do Chronicle (§6.1, D9). Esta é a change 15 do §12 (v0.2), com o critério de pronto "histórico por versão e navegação até o caso e, pelo `trace_ref`, até a time-travel UI do Chronicle".

## What Changes

- **Novo app `apps/dashboard`** (§6.2), Next.js + React + TypeScript, com as mesmas ferramentas da time-travel UI do Chronicle (npm, ESLint, `tsc`, Vitest + Testing Library + MSW). Ele só fala com a API HTTP do §9; não lê arquivos nem o banco.
- **DSH-01:** página de suíte com séries no tempo de qualidade (média e intervalo de cada métrica, críticas destacadas), custo (`cost_usd` da run) e latência (mediana e p95 por caso), com cada ponto identificado pela versão do target (ou o commit curto, quando a run não tem versão), e a tabela das runs.
- **DSH-02:** escolha de duas runs quaisquer da suíte (base e head) para a página de comparação, que mostra os vereditos, deltas, intervalos e MDE por métrica e os casos que mais regrediram com o diff do output; cada caso leva à página do caso numa run, com o output, os scores, a latência, o custo e o link do `trace_ref` (que, para o Chronicle, abre a tarefa na time-travel UI).
- **API HTTP (§9)**, mudanças pequenas para o dashboard:
  - `GET /suites`: lista as suítes com o número de runs e a data da última.
  - `GET /suites/{name}/history` passa a trazer a latência por run (mediana e p95 dos casos).
  - CORS só para as origens configuradas (`--cors-origin`, padrão as do dashboard local), apenas leitura.
  - Snapshots JSON das respostas gerados pelos testes da API e verificados pelo `tsc` do dashboard (teste de contrato, como no Chronicle).
- CI: job `dashboard` (lint, typecheck, testes e build) e `make dashboard-check`.
- `magistrate-contracts` não muda (sem tag nova).

## Capabilities

### New Capabilities

- `dashboard`: UI web de histórico por suíte, comparação de runs e navegação até o caso e o `trace_ref` (DSH-01, DSH-02).

### Modified Capabilities

- `http-api`: listagem de suítes, latência no histórico e CORS para o dashboard.

## Fora de escopo

- Fronteira de Pareto qualidade vs custo (DSH-03, change 20).
- Autenticação na API e no dashboard; ambos continuam só locais.
- Edição, envio ou reprocessamento de runs pela UI (o dashboard é só leitura).
- Atualização em tempo real (SSE/polling); a página recarrega sob demanda.
- Imagem Docker do dashboard e deploy.
- Teste end-to-end com navegador real (Playwright); os testes são de componente com a API simulada.

## Integração com o Chronicle

Nenhum requisito desta change é marcado [C] e nada muda em `magistrate-contracts`. O dashboard usa o `trace_ref.url` que o Chronicle já envia (CH-3) para abrir a tarefa na time-travel UI; sem `url`, mostra o sistema e o id sem link.

## Impact

- Novo `apps/dashboard` (Node 22, fora do workspace uv).
- `apps/api`: `api.py` (rota `/suites`, latência no histórico, CORS), `cli.py` (`--cors-origin`), testes e snapshots de contrato.
- `Makefile`, `.github/workflows/ci.yml`, `.pre-commit-config.yaml` (lockfile do npm fora do limite de tamanho), `.gitignore`.
- `docs/adr/0015-dashboard.md`, `docs/dashboard.md`, `docs/api.md`, README.
