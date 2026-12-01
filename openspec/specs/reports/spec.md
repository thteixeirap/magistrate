# reports Specification

## Purpose
TBD - created by archiving change run-artifact-and-reports. Update Purpose after archive.
## Requirements
### Requirement: Relatório em Markdown
O sistema SHALL gerar, a partir de um `RunArtifact`, um relatório em Markdown com: a suíte, o `run_id`, a data, o modo, o commit e o branch quando houver; uma tabela por métrica com a média, o intervalo de confiança e o `n`; o custo total, a duração e a taxa de erro; e a lista de casos. A lista MUST ter no máximo `max_cases` linhas (padrão 50), com primeiro os casos com erro de infraestrutura, erro do agente ou erro de scoring, e MUST dizer quantos casos ficaram de fora. Com uma run de base, o relatório MUST incluir a tabela de comparação (base, head, delta, intervalo, `n`, veredito, MDE e método, com as métricas críticas marcadas) e as notas de métricas não comparáveis. O texto vindo do target MUST ser escapado de modo que não quebre a tabela nem injete Markdown ou HTML.

#### Scenario: Run simples
- **WHEN** o relatório é gerado para uma run de 3 métricas
- **THEN** o Markdown tem o `run_id`, uma linha por métrica com média e `n`, o custo e a duração

#### Scenario: Limite de casos
- **WHEN** a run tem 80 casos e `max_cases` é 50
- **THEN** a lista tem 50 linhas, começa pelos casos com problema, e uma linha informa que 30 casos ficaram de fora

#### Scenario: Texto do target com caracteres especiais
- **WHEN** o erro de um caso contém `|`, quebra de linha e `<script>`
- **THEN** a linha da tabela continua com o mesmo número de colunas e o texto aparece escapado

#### Scenario: Comparação com a base
- **WHEN** o relatório é gerado com uma run de base
- **THEN** ele inclui uma linha de comparação por métrica com o veredito e o MDE, iguais aos de `magistrate compare`

### Requirement: Relatório em HTML standalone
O sistema SHALL gerar o mesmo conteúdo em um único arquivo HTML, com CSS inline, sem JavaScript e sem recurso externo, mostrando todos os casos e repetições com os scores, os erros, o rationale do juiz e a latência. Todo texto vindo do target ou do dataset MUST ser escapado.

#### Scenario: Arquivo autocontido
- **WHEN** o relatório HTML é gerado
- **THEN** o documento não contém `<script`, nem `src=` ou `href=` para um recurso que não seja um `trace_ref`

#### Scenario: Todos os casos
- **WHEN** a run tem 80 casos
- **THEN** o HTML tem uma linha para cada caso e repetição, sem limite

#### Scenario: Escape
- **WHEN** o output de um caso contém `<img src=x onerror=alert(1)>`
- **THEN** o HTML contém o texto escapado e nenhuma tag `img`

### Requirement: Link do trace_ref nos relatórios
Cada resultado de caso com `trace_ref` MUST aparecer nos dois formatos: como link para a `url` quando ela existe e usa o esquema http ou https, com o texto `system:id`; sem `url`, só o texto `system:id`. Resultado sem `trace_ref` MUST mostrar um traço.

#### Scenario: trace_ref com url
- **WHEN** um caso tem `trace_ref` `{system: chronicle, id: task_01, url: http://localhost:3000/tasks/task_01}`
- **THEN** o Markdown tem `[chronicle:task_01](http://localhost:3000/tasks/task_01)` e o HTML tem um `<a href>` com a mesma URL

#### Scenario: trace_ref sem url
- **WHEN** o `trace_ref` não tem `url`
- **THEN** os dois relatórios mostram `chronicle:task_01` sem link

#### Scenario: Sem trace_ref
- **WHEN** o caso não tem `trace_ref`
- **THEN** a célula mostra um traço

### Requirement: Comparação em hybrid nos relatórios
Quando o relatório tem comparação e ela é em `hybrid` (spec `cli`, "Comparação em hybrid pela CLI"), os relatórios Markdown e HTML SHALL indicá-lo junto da tabela de comparação, com o `run_id` da baseline e quantos pares da head receberam trace da baseline (RUN-11). Quando a head foi rodada em `hybrid` contra outra run, os relatórios MUST dizer isso nas notas da comparação. Sem comparação, ou com comparação que não é em `hybrid`, nenhuma marcação de `hybrid` MUST aparecer.

#### Scenario: Markdown em hybrid
- **WHEN** o usuário gera o relatório Markdown de uma head em `hybrid` com `--base` igual à sua baseline
- **THEN** a seção de comparação diz que a comparação foi em hybrid, com o `run_id` da base e a contagem de pares com trace

#### Scenario: HTML em hybrid
- **WHEN** o usuário gera o relatório HTML da mesma comparação
- **THEN** o HTML tem a mesma marcação

#### Scenario: Comparação em live
- **WHEN** o usuário gera o relatório de uma head em `live` com `--base`
- **THEN** o relatório não menciona hybrid
