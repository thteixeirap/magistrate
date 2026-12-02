## ADDED Requirements

### Requirement: Casos que mais regrediram
Quando o relatório tem comparação, os relatórios Markdown e HTML SHALL listar os casos que mais regrediram (RPT-05), até `max_regressions` casos (padrão 5; 0 omite a seção). Só entram casos presentes nas duas runs (um caso ausente da head é mudança do dataset e fica de fora) com pelo menos uma métrica comparada que piorou no sentido da sua `direction`, usando a média do caso entre as repetições. Uma métrica que o caso tinha na base mas não tem na head (erro de infraestrutura, timeout, erro do agente que zera as notas) MUST contar como a maior piora possível (-1,0 normalizado), mesmo quando a amplitude da métrica é zero, e o valor da head MUST aparecer como `-`. A piora de cada métrica MUST ser normalizada pela amplitude dos valores daquela métrica nas duas runs (métrica sem amplitude não conta), e a ordem MUST ser: maior piora somada nas métricas críticas, depois maior piora somada nas demais, depois `case_id`. Cada caso MUST mostrar, por métrica que mudou, o valor na base, na head e o delta; o `trace_ref` dos dois lados; e o diff unificado do output da primeira repetição com outcome de cada lado (JSON com chaves ordenadas), limitado a 60 linhas com a indicação de quantas foram cortadas. Sem outcome num lado, o diff MUST mostrar o erro de infraestrutura daquele lado. O diff MUST ser escapado de forma que não feche o bloco de código no Markdown nem injete HTML. Quando nenhum caso piorou, a seção MUST dizer isso.

#### Scenario: Ordem pela métrica crítica
- **WHEN** o caso `a` piorou só numa métrica não crítica e o caso `b` piorou na métrica crítica
- **THEN** `b` aparece antes de `a`

#### Scenario: Caso que passou a falhar
- **WHEN** o caso `a` tinha nota na base e na head terminou em erro de infraestrutura, e o caso `b` piorou só parcialmente na mesma métrica crítica
- **THEN** `a` aparece antes de `b`, com a head da métrica como `-` e o erro de infraestrutura no diff

#### Scenario: Direção da métrica
- **WHEN** o custo de um caso (`lower_is_better`) subiu e o resto ficou igual
- **THEN** o caso aparece como regredido no custo

#### Scenario: Diff do output
- **WHEN** o output do caso mudou de `{"answer": "42"}` para `{"answer": "41"}`
- **THEN** o relatório mostra um diff com `-  "answer": "42"` e `+  "answer": "41"`

#### Scenario: Diff com crases e HTML
- **WHEN** o output da head contém ```` ``` ```` e `<script>`
- **THEN** o bloco de código do Markdown continua fechado no lugar certo e o HTML mostra o texto escapado

#### Scenario: Limite padrão
- **WHEN** 8 casos pioraram e o relatório usa o padrão
- **THEN** a seção lista 5 casos e diz que outros 3 pioraram

#### Scenario: Nenhuma piora
- **WHEN** nenhum caso piorou
- **THEN** a seção diz que nenhum caso regrediu
