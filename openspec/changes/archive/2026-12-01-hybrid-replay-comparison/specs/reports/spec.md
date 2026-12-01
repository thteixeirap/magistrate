## ADDED Requirements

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
