## Why

A run já grava o `run.json` e o `magistrate compare` imprime o veredito no terminal, mas ninguém lê isso num PR: falta o relatório em Markdown (para o comentário) e em HTML (para abrir e navegar), e falta o caminho do caso até a execução no sistema de origem pelo `trace_ref`. Sem isso a change 8 (GitHub Action) não tem o que comentar, e a promessa "o gate no PR" da v0.1 fica sem a parte visível.

Implementa a change 7 do roadmap (`docs/PRD.md` §12): RPT-01, RPT-02 e RPT-03 da seção de relatórios, o artefato `run.json` da §8 e o comando `magistrate report` da §9. Critério de pronto: `run.json` imutável, relatórios MD e HTML com links de `trace_ref`.

## What Changes

- **`run.json` imutável (RPT-01):** o arquivo gravado passa a ficar somente leitura (0444) e há um único ponto de gravação e de leitura (`magistrate.runs`), usado por `run`, `compare` e `report`. Já não se sobrescreve (a `run` recusa `--out` existente); agora o sistema operacional também recusa. Teste de que nenhum valor de variável de ambiente interpolada na config entra no `run.json` (NFR-05).
- **`magistrate report <run> --format md|html` (RPT-02):** gera o relatório de uma run. Com `--base <run>`, inclui a comparação pareada com a base (tabela de métricas com base, head, delta, IC, veredito, MDE). Saída no stdout ou em `--out`.
  - **Markdown** (para o comentário do PR): resumo, métricas, comparação, custo e latência, e a lista de casos limitada por `--max-cases` (padrão 50, casos com problema primeiro), para caber no limite de um comentário.
  - **HTML standalone:** um arquivo, CSS inline, sem JavaScript nem recurso externo; todos os casos e repetições, scores, erros e rationale do juiz.
- **`trace_ref` linkado (RPT-03):** cada resultado de caso mostra o `trace_ref` do target; com `url` http(s) vira link nos dois formatos, sem `url` aparece como `system:id`. Todo texto vindo do target é escapado (HTML e Markdown).
- **Contratos:** nenhum contrato muda; `magistrate-contracts` fica em 0.5.0, sem tag.

## Capabilities

### New Capabilities
- `run-artifact`: gravação imutável e leitura única do `run.json`, e a garantia de ausência de segredos.
- `reports`: relatórios Markdown e HTML de uma run (com comparação opcional) e links de `trace_ref`.

### Modified Capabilities
- `cli`: novo comando `magistrate report`.

## Fora de escopo

- Os casos que mais regrediram, com diff de output (RPT-05, P1): change 14. A lista de casos aqui só ordena os com problema primeiro.
- Comentário no PR, check e gate (CI-01 a CI-03): change 8, que consome o Markdown desta change.
- Contrato publicado para o resultado da comparação (`comparison.json`): segue interno; o relatório é o formato legível.
- Persistência em Postgres (RPT-04) e dashboard (DSH): changes 14 e 15.
- Redação automática de segredos no texto devolvido pelo target: o target é quem decide o que devolve; fica como issue.
- Marcação de `hybrid` no relatório (RUN-11): change 10.

## Integração com o Chronicle

Implementa o lado Magistrate do RPT-03 [C]: o `trace_ref.url` que o Chronicle devolve (CH-3) vira link para a time-travel UI. Não muda o protocolo do target nem os contratos.

## Impact

- **Código novo:** `packages/core/src/magistrate/runs.py`, `packages/core/src/magistrate/report/` (`model`, `markdown`, `html`), `packages/core/src/magistrate/cli_report.py`; testes em `tests/`.
- **Alterado:** `cli_run.py` (usa `magistrate.runs`), `cli_compare.py` (idem), `cli.py` (comando `report`).
- **Documentação:** ADR-0008 (formato e imutabilidade), `docs/reports.md`, `docs/adr/README.md`, `README.md`.
