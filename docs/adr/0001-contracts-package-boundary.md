# 0001. Fronteira entre `magistrate-contracts` e o core

- **Status:** Aceito
- **Data:** 2026-11-25
- **Change:** `openspec/changes/bootstrap-monorepo`

## Contexto e problema

O Chronicle usa o Magistrate como motor dos seus evals (PRD §7): o adapter `chronicle
eval-case` lê um `CaseRequest` e escreve um `CaseOutcome`. Para isso o Chronicle precisa dos
modelos desses contratos, mas não do runner, dos scorers, da estatística nem das
dependências deles (NumPy, SciPy, Typer, Rich, SDKs de juiz). Na direção oposta, o Magistrate
não pode conhecer eventos, sagas ou workspaces do Chronicle. Onde fica a fronteira entre os
dois repositórios, e como garantir que ela continue existindo?

## Critérios de decisão

- O Chronicle instala só os contratos, com dependências leves (CT-01: só Pydantic).
- O Magistrate nunca importa o Chronicle, nem para tipos.
- A fronteira é verificada por máquina, em todo PR, e não por convenção.
- A instalação dos contratos funciona por fonte git do uv apontando para um subdiretório (PRD §14, D10), antes de qualquer publicação no PyPI.

## Opções consideradas

1. Dois membros no workspace uv: `magistrate-contracts` (`magistrate_contracts`) e `magistrate` (`magistrate`), verificados por um teste de AST e por um job de CI que instala os contratos sozinhos
2. Um único pacote `magistrate` com um subpacote `magistrate.contracts` e dependências opcionais (extras)
3. Namespace package `magistrate.*` dividido entre dois membros (`magistrate.contracts` e `magistrate.core`)
4. Dois membros, com a fronteira verificada por `import-linter` ou `tach`

## Decisão

Opção escolhida: **dois membros no workspace, com a fronteira verificada pelo próprio
repositório** (opção 1), porque é o único arranjo em que o Chronicle instala os contratos sem
puxar o core e em que cada regra tem um teste que falha.

As regras:

| Regra | Verificação |
|---|---|
| `magistrate_contracts` não importa `magistrate` nem outro membro do workspace | `tests/test_boundaries.py`: varre `src/` com `ast`, inclusive imports sob `TYPE_CHECKING` |
| Nenhum pacote importa `chronicle` ou `chronicle_*` | mesmo teste |
| `magistrate-contracts` só declara dependências da lista permitida (vazia hoje; `pydantic` a partir de `contracts-v1`) | mesmo teste, lendo os metadados da distribuição |
| Nenhuma distribuição depende de uma distribuição do Chronicle | mesmo teste |
| `magistrate-contracts` constrói e instala sozinho, sem o core | job `build` do CI: wheel num venv vazio, `import magistrate_contracts` funciona e `magistrate` não existe |

O core se chama `magistrate`, e não `magistrate_core`, porque é a API pública do SDK
(`from magistrate import target, metric`, PRD §9) e o nome da CLI.

### Consequências

- Boa: o Chronicle depende de um pacote pequeno, cujo único motivo para mudar é o contrato.
- Boa: uma violação aparece no PR com arquivo, linha e import, ou com o nome da dependência.
- Ruim: o teste de AST não vê imports dinâmicos (`importlib.import_module("chronicle...")`); aceitamos, porque plugins entram por entry points e o job de build pega dependências declaradas.
- Ruim: dois `pyproject.toml` e duas versões para manter; a dos contratos segue SemVer e tags `contracts-v0.x` a partir da change 1.
- Neutra: se as regras crescerem (ex.: "o módulo `stats` não importa nada de I/O", PRD §6), trocar o teste por `import-linter` ou `tach` vira um ADR novo.

## Prós e contras das opções

### Subpacote `magistrate.contracts` com extras

- Bom: um só pacote e uma só versão.
- Ruim: o Chronicle instalaria o core inteiro; extras controlam dependências, não imports.

### Namespace package dividido

- Bom: nomes de import mais uniformes.
- Ruim: namespace packages implícitos em membros editáveis geram atrito com o mypy (o mesmo motivo do Chronicle) e tornam ambíguo de qual distribuição vem `magistrate`.

### `import-linter` ou `tach`

- Bom: regras declarativas e mais expressivas.
- Ruim: uma dependência e um arquivo de configuração para quatro regras; não verificam dependências declaradas nem a instalação isolada.

## Mais informações

- [PRD §7 — integração com o Chronicle](../PRD.md#7-integração-com-o-chronicle)
- [PRD §5.1 — CT-01](../PRD.md#51-contratos-contracts)
- [PRD §14 — D10, distribuição por fonte git do uv](../PRD.md#14-registro-de-decisões-explore-de-2026-11-25)
- `openspec/changes/bootstrap-monorepo/design.md` (D2, D5, D6)
