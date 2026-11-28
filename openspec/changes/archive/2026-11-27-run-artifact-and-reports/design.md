## Context

O `run.json` guarda por caso e repetição o `CaseOutcome` (com `trace_ref`), os scores, os erros e o rationale do juiz; `magistrate.compare.compare_runs` já devolve a comparação pareada; `cli_run._write_new` já grava sem substituir e `cli_compare` já lê e resolve runs. Falta renderizar. Ver proposal.md.

## Goals / Non-Goals

**Goals:**
- Um só formato intermediário que os dois renderizadores consomem, para que MD e HTML não divirjam.
- Relatório seguro com texto não confiável (o target e o dataset são código de terceiros).
- Sem dependência nova.

**Non-Goals:** diff de output dos casos regredidos (RPT-05), comentário no PR, contrato de `comparison.json`.

## Decisions

### D1. Módulo único de gravação e leitura (`magistrate.runs`)

`write_run`, `load_run` e `resolve_run` saem de `cli_run`/`cli_compare` para `magistrate.runs`. Alternativa: deixar onde está e importar de `cli_compare`; rejeitada porque o relatório e a futura Action não devem depender de módulos de CLI.

### D2. Imutabilidade: sem substituição mais 0444, sem assinatura

Mantém o `os.link` (falha se existe) e acrescenta `chmod 0444`. Alternativa: hash do conteúdo gravado num campo ou arquivo ao lado; rejeitada: o `run.json` é a fonte da verdade e o contrato não tem o campo; um dono mal-intencionado do disco pode refazer o hash. A imutabilidade aqui é proteção contra acidente, e o Postgres (change 14) reconstrói a partir dos arquivos.

### D3. Modelo de visão (`report/model.py`) com strings já formatadas

`build_report(run, comparison, max_cases)` devolve dataclasses (`ReportView`: cabeçalho, linhas de métrica, linhas de comparação, linhas de caso, notas) com números formatados e `TraceLink | None` (texto e URL). Os renderizadores só escapam e montam. Alternativa: um motor de templates (Jinja); rejeitada: uma dependência para duas tabelas, e escapar manualmente em dois pontos é auditável.

### D4. Escape por formato, `url` só http(s)

HTML: `html.escape(quote=True)` em todo texto. Markdown: escapa `|`, `\`, crases, `<`, `>`, `[`, `]`, `*`, `_`, e troca quebra de linha por espaço; texto de várias linhas é truncado em 200 caracteres. `TraceRef.url` já é validado como http(s) pelo contrato, e o renderizador confere de novo antes de linkar (um `run.json` editado à mão não vira `javascript:`). No Markdown a URL tem `)` e espaço codificados em percentual.

### D5. Markdown limitado, HTML completo

Comentário de PR tem limite (65 536 caracteres no GitHub). O Markdown lista no máximo `--max-cases` casos (padrão 50), problemas primeiro e depois por `case_id`; o HTML lista todos. Alternativa: truncar por tamanho em bytes; rejeitada por ser imprevisível para o leitor.

### D6. Comparação opcional via `--base`

Reaproveita `compare_runs` e as mesmas regras de `compare` (mesma suíte, senão erro). O relatório não recalcula nada. A tabela de comparação do Markdown reaproveita os formatadores de número de `cli_compare`, movidos para `report/model.py`.

### D7. Saída

stdout por padrão; `--out` substitui o arquivo (derivado, regenerável). Sem `--out` e com `--format html` o HTML também vai ao stdout.

## Contratos e ADR

Nenhum contrato novo ou alterado (`magistrate-contracts` segue 0.5.0, `schema_version` 1 do `run.json`). Exige o **ADR-0008**: relatório (modelo de visão, escape, limites) e imutabilidade.

## Risks / Trade-offs

- [Markdown de um texto do target ainda pode se comportar de forma inesperada em algum renderizador] → escape agressivo e truncamento; teste com entradas hostis.
- [Run com milhares de casos gera HTML grande] → aceito na v0.1; paginação é do dashboard.
- [`chmod 0444` não protege no Windows] → melhor esforço, sem falhar.
