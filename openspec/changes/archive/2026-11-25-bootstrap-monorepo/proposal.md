## Why

O Magistrate ainda não tem código: só o PRD (`docs/PRD.md`), as decisões do explore (§14) e o OpenSpec inicializado. Todas as changes da v0.1 (contratos, loader, runner, métricas, juiz, estatística, relatórios, Action) dependem do mesmo esqueleto: um workspace uv com a separação entre `magistrate-contracts` e o core já estabelecida, uma CLI que responde e um CI que barra regressões desde o primeiro commit. Fazer isso agora, numa change própria, evita que `contracts-v1` carregue decisões de tooling sem relação com os contratos.

Implementa a change 0 do roadmap (`docs/PRD.md` §12), a estrutura de repositório da §6.2, a stack de qualidade da §6.1 e as regras de convivência da §7.4 (mesmas convenções do Chronicle). Prepara, sem implementar, os requisitos NFR-07 (qualidade de código), NFR-08 (portabilidade) e a parte estrutural de CT-01 (contratos num pacote leve e separado).

## What Changes

- Workspace Python 3.13 com **uv workspaces** e um único `uv.lock`, com dois membros:
  - `packages/contracts` → distribuição `magistrate-contracts`, pacote `magistrate_contracts`, sem dependências por enquanto (Pydantic entra na change 1).
  - `packages/core` → distribuição `magistrate`, pacote `magistrate`, que depende de `magistrate-contracts` e expõe a CLI.
- **CLI mínima** em Typer + Rich: `magistrate --help` e `magistrate --version` (versões do core e dos contratos). Nenhum subcomando da §9 ainda.
- **Fronteiras de pacote verificadas por teste:** `magistrate_contracts` não importa o core; nenhum pacote importa nada do Chronicle; `magistrate-contracts` só pode declarar dependências da lista permitida (CT-01).
- **Quality gates iguais aos do Chronicle:** ruff (lint + format) com a mesma seleção de regras, mypy strict, pytest com `--strict-markers`, cobertura mínima de 85% no core (NFR-07), pre-commit com bloqueio de `.env` e chaves privadas.
- **Makefile** como interface do desenvolvedor: `help`, `fmt`, `lint`, `typecheck`, `test`, `build`, `check`.
- **CI no GitHub Actions** em push e PR para `main`: job `check` (`make check`) e job `build` que gera os wheels e instala `magistrate-contracts` sozinho num ambiente limpo.
- **ADRs:** template MADR em `docs/adr/0000-template.md`, ADR-0000 (registrar decisões) e ADR-0001 (fronteira entre contratos e core).
- `README.md` atualizado (status, pré-requisitos, comandos de desenvolvimento).

## Capabilities

### New Capabilities
- `workspace`: estrutura do workspace uv, membros instaláveis e importáveis, e as fronteiras de dependência entre `magistrate-contracts`, o core e o Chronicle.
- `cli`: ponto de entrada `magistrate` com ajuda e versão; base onde os subcomandos das próximas changes entram.
- `quality-gates`: verificação local (`make check`), hooks de pre-commit e pipeline de CI que bloqueiam formatação, lint, tipos, testes, cobertura e empacotamento quebrados.

### Modified Capabilities
<!-- Nenhuma: não existem specs anteriores. -->

## Fora de escopo

- Qualquer modelo de contrato (`Case`, `CaseRequest`, `CaseOutcome`, `run.json`), JSON Schemas em `schemas/` e a tag `contracts-v0.1` (change 1, `contracts-v1`).
- Subcomandos da CLI (`init`, `run`, `compare`, …) e o SDK (`@target`, `@metric`) (changes 2 a 8).
- `apps/api` e `apps/dashboard` (changes 14 e 15), `action/` (change 8), `examples/` (changes 3 e 9).
- Docker Compose, Postgres, DVC e qualquer infraestrutura local: a v0.1 não precisa de serviços externos.
- Publicação no PyPI (D10: só quando o repositório ficar público), imagem Docker da CLI e Dependabot/Renovate.

## Integração com o Chronicle

Não implementa nenhum requisito marcado **[C]** e não exige nada do Chronicle. Estabelece a fronteira que a §7 depende: `magistrate-contracts` como distribuição separada, instalável sozinha a partir de um subdiretório do repositório (o caminho que o Chronicle vai usar via fonte git do uv, D10), e um teste que impede o Magistrate de importar o Chronicle.

## Impact

- **Código novo:** `pyproject.toml` da raiz, `uv.lock`, `packages/contracts/`, `packages/core/`, `tests/`, `Makefile`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`.
- **Dependências:** uv na máquina do desenvolvedor; runtime do core: typer, rich; dev: ruff, mypy, pytest, pytest-cov, pre-commit.
- **Documentação:** `README.md`, `docs/adr/` (README, template, ADR-0000, ADR-0001).
- **Chronicle:** nenhuma mudança.
