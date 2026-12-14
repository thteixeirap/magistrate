# ab-testing Specification

## Purpose
Comparar N variantes (runs gravadas da mesma suíte, no mesmo dataset) métrica a métrica, com a correção de Holm-Bonferroni sobre os pares de cada métrica, e eleger a melhor variante com significância (UC-4, STA-07).
## Requirements
### Requirement: Comparação de todos os pares de variantes
Dadas K ≥ 2 runs da mesma suíte, cada uma uma variante, o sistema SHALL comparar, para cada métrica, todos os K(K-1)/2 pares de variantes com a comparação pareada por caso da spec `stats` (mesmo pareamento por `case_id`, mesma escolha de método, mesma `direction`, mesmo `min_effect`). No par (i, j), com i antes de j na ordem dada, a variante i MUST ser a base e a j a head, e o efeito MUST ser `j - i`. Uma métrica que não pode ser comparada num par (ausente numa das runs, tipo ou direção diferentes, método não aplicável) MUST aparecer nesse par sem veredito, com o motivo, e MUST ficar fora da família de Holm dessa métrica.

#### Scenario: Três variantes
- **WHEN** três runs da mesma suíte, com as variantes `a`, `b` e `c`, são comparadas
- **THEN** cada métrica tem os pares `b vs a`, `c vs a` e `c vs b`, nessa ordem

#### Scenario: Métrica só em algumas variantes
- **WHEN** a métrica `tone` existe nas variantes `a` e `b`, mas não em `c`
- **THEN** o par `b vs a` de `tone` tem veredito, os pares com `c` aparecem sem veredito e com o motivo, e a família de Holm de `tone` tem um só par

### Requirement: Correção de Holm-Bonferroni por métrica
Os pares comparáveis de uma métrica SHALL formar uma família de m comparações corrigida por Holm-Bonferroni no nível `α = 1 - confidence`. Cada par MUST ter um p-valor bilateral bruto: o exato do McNemar quando a comparação usa McNemar, e o do teste de aleatorização pareado da spec `stats` quando usa bootstrap, e um p-valor ajustado de Holm: com os p-valores ordenados do menor para o maior (empates na ordem dos pares), o ajustado do k-ésimo é o máximo, até k, de `min(1, (m - l + 1) × p_(l))`. O intervalo de confiança, o MDE e o n necessário de cada par MUST ser os do nível do seu passo de Holm, `1 - α/(m - k + 1)`. O veredito de um par MUST ser `improved` ou `regressed` só quando o p-valor ajustado é menor que `α` e a comparação no nível do passo daria esse mesmo veredito pelas regras da spec `stats`; senão, MUST ser `inconclusive`. Com m = 1, o p-valor ajustado MUST ser o bruto e o intervalo e o MDE MUST ser os da comparação de duas runs; o veredito MUST ser o da comparação de duas runs ou, no bootstrap quando o teste de aleatorização não rejeita, `inconclusive`.

#### Scenario: Ajuste de Holm
- **WHEN** uma métrica tem três pares com p-valores brutos 0,01, 0,04 e 0,03
- **THEN** os ajustados são 0,03, 0,06 e 0,06, e só o primeiro par pode ter veredito diferente de `inconclusive` com `confidence` 0,95

#### Scenario: Duas variantes
- **WHEN** duas runs são comparadas pelo A/B e pelo `compare`
- **THEN** cada métrica tem o mesmo delta, intervalo e MDE nos dois, e o veredito do A/B é o do `compare` ou `inconclusive`

#### Scenario: Erro de família em A/A/A
- **WHEN** uma simulação com seed fixa compara 3 variantes sem nenhuma diferença real, 1000 vezes, em n=30, na métrica contínua de referência da ADR-0007
- **THEN** a fração de simulações com pelo menos um par `improved` ou `regressed` é no máximo 5% mais duas vezes o erro de Monte Carlo (√(0,05 × 0,95 / 1000)), e menor que a metade da fração sem correção

### Requirement: Eleição da variante vencedora
O A/B SHALL eleger a vencedora na métrica de decisão: a indicada pelo usuário ou, sem indicação, a primeira métrica crítica da primeira variante, ou a primeira métrica da primeira variante. A vencedora MUST ser a variante que é melhor, com veredito corrigido, que cada uma das outras na métrica de decisão (pela `direction` da métrica). Sem vencedora, o resultado MUST dizer que não há vencedora, nomear a variante de melhor média e listar as variantes que não ficam significativamente atrás dela. Uma métrica de decisão inexistente em todas as variantes MUST ser um erro.

#### Scenario: Uma variante melhor que todas
- **WHEN** a variante `c` melhora com veredito corrigido sobre `a` e sobre `b` na métrica de decisão
- **THEN** a vencedora é `c`

#### Scenario: Empate técnico
- **WHEN** `b` tem a maior média, `b vs a` é `improved` e `c vs b` é `inconclusive`
- **THEN** não há vencedora, a melhor média é `b`, e as variantes não significativamente atrás dela são `b` e `c`

### Requirement: Variantes válidas
O A/B SHALL recusar, com um erro que nomeie o problema, menos de duas runs, runs de suítes diferentes, a mesma run passada duas vezes e rótulos repetidos. Uma variante sem rótulo MUST ser rotulada pelo seu `run_id`. Quando o `dataset_hash` difere entre as variantes, o resultado MUST avisar que só os casos em comum de cada par são pareados.

#### Scenario: Suítes diferentes
- **WHEN** uma das runs é de outra suíte
- **THEN** o A/B falha com um erro que nomeia as suítes

#### Scenario: Rótulo repetido
- **WHEN** duas variantes recebem o rótulo `v2`
- **THEN** o A/B falha com um erro que nomeia o rótulo
