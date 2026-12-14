# power-planning Specification

## Purpose
Planejar, antes de rodar, quantos casos uma comparação pareada precisa para detectar um efeito com o poder pedido, a partir da variância observada em runs gravadas, e quanto uma run desse tamanho custa e demora (STA-08).
## Requirements
### Requirement: Fonte da variância
O planejamento SHALL estimar, por métrica, o ruído que a comparação pareada vai enfrentar, a partir de uma ou mais runs gravadas da mesma suíte, e MUST reportar qual fonte usou:
- `paired`, com duas ou mais runs: as diferenças por caso entre cada run e a primeira, como o `compare` as calcula. Numa métrica binária com casos 0/1 nas runs, o ruído é a fração de pares discordantes simétricos `2 × min(b, c) / n` somada sobre os pares; nas demais, a variância das diferenças agrupada pelos graus de liberdade.
- `repetitions`, com uma run em que algum caso tem duas ou mais repetições com score: a variância dentro do caso agrupada `s²`, e o desvio das diferenças `√(2 s² / r)`, com `r` o número de repetições mais comum da run.
- `unpaired_bound`, com uma run sem repetições: `√2` vezes o desvio padrão dos valores por caso (numa binária 0/1, o ruído `2 p̄ (1 - p̄)`), um limite superior que ignora o ganho do pareamento; o resultado MUST avisar que é um limite superior.
Uma métrica sem casos suficientes para estimar a variância (menos de 2 casos, ou de 2 pares) MUST aparecer sem plano, com o motivo.

#### Scenario: Duas runs
- **WHEN** o planejamento recebe duas runs com uma métrica contínua em 30 casos pareados
- **THEN** a fonte é `paired` e o desvio usado é o desvio padrão das 30 diferenças

#### Scenario: Uma run com repetições
- **WHEN** o planejamento recebe uma run com 3 repetições por caso
- **THEN** a fonte é `repetitions` e o desvio usado é `√(2 s² / 3)`

#### Scenario: Uma run sem repetições
- **WHEN** o planejamento recebe uma run com uma execução por caso
- **THEN** a fonte é `unpaired_bound` e o resultado avisa que o plano é um limite superior

### Requirement: Tamanho necessário, poder e curva
Para um efeito `d > 0` nas unidades da métrica, um poder alvo entre 0 e 1 (padrão 0,8) e o nível bilateral `1 - confidence`, o planejamento SHALL reportar por métrica: o n necessário para detectar `d` com o poder alvo, o n das runs de referência, o poder para `d` nesse n, o MDE nesse n com o poder alvo, e uma curva de poder para `d` em n = 10, 20, 30, 50, 100, 200, 500, no n de referência e no n necessário. Os cálculos MUST usar os mesmos modelos de poder do MDE da spec `stats` (poder exato do McNemar na binária 0/1, aproximação t pareada nas demais), de modo que, com o poder de 0,8 e o n de referência, o MDE seja o que a comparação reportaria. Um efeito que não pode ser detectado (maior que a proporção que sobra além do ruído na binária) MUST deixar o n necessário nulo, com o motivo. Com K variantes planejadas (K ≥ 2, padrão 2), o nível MUST ser `1 - α / (K(K-1)/2)`, o do passo mais exigente de Holm.

#### Scenario: Plano contínuo
- **WHEN** o desvio das diferenças é 0,1, `d` é 0,05, o poder é 0,8 e `confidence` é 0,95
- **THEN** o n necessário é o menor n cujo MDE da spec `stats` é no máximo 0,05, e o poder nesse n é pelo menos 0,8

#### Scenario: Mais variantes pedem mais casos
- **WHEN** o mesmo plano é feito para 2 e para 4 variantes
- **THEN** o n necessário com 4 variantes é maior

#### Scenario: Poder planejado se confirma
- **WHEN** uma simulação com seed fixa roda, no n necessário planejado para a métrica contínua de referência da ADR-0007, comparações com uma regressão injetada de tamanho `d`
- **THEN** pelo menos 70% delas são `regressed`

### Requirement: Custo e duração projetados
O planejamento SHALL projetar o custo (USD) e a duração de uma run com o n necessário, escalando linearmente, por caso distinto, os totais `cost_usd` e `duration_s` das runs de referência (média entre elas), e o total para K runs. A projeção MUST ser nula quando o n necessário é nulo e MUST dizer que supõe as mesmas repetições e a mesma concorrência das runs de referência.

#### Scenario: Projeção linear
- **WHEN** a run de referência tem 20 casos, custou US$ 0,40 e durou 60 s, e o n necessário é 50
- **THEN** a projeção de uma run é US$ 1,00 e 150 s
