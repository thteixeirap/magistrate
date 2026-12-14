# stats Specification

## Purpose
Dizer, para cada métrica, se a run head é melhor, pior ou indistinguível da run base, com testes pareados por caso escolhidos pelo tipo da métrica, intervalos de confiança reprodutíveis, o efeito mínimo detectável e uma calibração por simulação que prova as taxas de erro do próprio gate.
## Requirements
### Requirement: Intervalo de confiança da média
O sistema SHALL calcular, para cada métrica de uma run, um intervalo de confiança da média sobre os casos no nível `stats.confidence` (STA-01), com cada caso valendo a média das suas repetições. Uma métrica `binary` cujos casos são todos 0 ou 1 MUST usar o intervalo de Wilson; qualquer outra MUST usar o bootstrap BCa que reamostra casos (STA-03). O intervalo MUST conter a média. Sem nenhum caso, ou com um só caso fora do intervalo de Wilson, o intervalo MUST ser nulo.

#### Scenario: Binária
- **WHEN** uma métrica `binary` tem 8 casos com valor 1 e 2 casos com valor 0, com `confidence` 0,95
- **THEN** o intervalo é o de Wilson para 8 em 10, de aproximadamente 0,4902 a 0,9433

#### Scenario: Contínua com um caso
- **WHEN** uma métrica `continuous` tem um único caso
- **THEN** o intervalo é nulo e a média é a do caso

### Requirement: Comparação pareada por caso
A comparação entre duas runs SHALL ser feita por métrica, pareando os casos pelo `case_id` (STA-02). Cada caso MUST valer a média dos scores não nulos das suas repetições, e só entram no pareamento os casos com valor nas duas runs; os demais MUST ser contados por lado. O efeito MUST ser `head - base`, nas unidades da métrica. Com `stats.method` igual a `auto`, uma métrica `binary` cujos casos são todos 0 ou 1 nas duas runs MUST usar o teste exato de McNemar sobre os pares discordantes, com o intervalo de Newcombe (método 10) para a diferença pareada; uma `continuous` ou `ordinal`, ou uma `binary` com repetições que discordam, MUST usar o bootstrap BCa da média das diferenças, reamostrando casos e nunca repetições individuais (STA-03). `paired_bootstrap` MUST usar o bootstrap em todas as métricas; `mcnemar` MUST usar McNemar nas binárias e recusar, com um motivo, uma binária com valores fora de 0 e 1.

#### Scenario: Binária pareada
- **WHEN** a métrica `binary` tem, em 50 casos, 36 com 1 nas duas runs, 12 com 1 só na base, 2 com 1 só na head e 0 com 0 nas duas
- **THEN** o método é `mcnemar`, o delta é -0,2, o p-valor exato é 2 × P(X ≤ 2) para X ~ Binomial(14; 0,5), e o intervalo é o de Newcombe para essa tabela

#### Scenario: Repetições não multiplicam o n
- **WHEN** uma métrica contínua tem 20 casos com 3 repetições em cada run
- **THEN** a comparação tem `n` igual a 20

#### Scenario: Casos só num lado
- **WHEN** a base tem os casos A, B e C e a head tem B, C e D, todos com score
- **THEN** a comparação pareia B e C, e reporta 1 caso só na base e 1 só na head

### Requirement: Veredito
Cada métrica comparada SHALL ter um veredito `improved`, `regressed` ou `inconclusive`, orientado pela direção da métrica (STA-04). O veredito MUST ser `regressed` só quando o intervalo inteiro da diferença está do lado ruim (estritamente) e o valor absoluto do efeito pontual é maior ou igual a `stats.min_effect`; no McNemar, o p-valor exato também MUST ser menor que `1 - confidence`; no bootstrap, o número de pares MUST ser pelo menos o menor n em que um teste do sinal exato com todas as diferenças do mesmo lado rejeitaria nesse nível (6 com `confidence` 0,95). `improved` MUST seguir a regra espelhada; todo o resto MUST ser `inconclusive`. Com menos de 2 pares, o veredito MUST ser `inconclusive`, sem intervalo nem MDE.

#### Scenario: Regressão numa métrica lower_is_better
- **WHEN** a métrica `latency` (`lower_is_better`) sobe em todos os 30 casos, com o intervalo do delta de +0,1 a +0,3 e `min_effect` 0,05
- **THEN** o veredito é `regressed`

#### Scenario: Efeito abaixo do min_effect
- **WHEN** o intervalo inteiro está do lado ruim, mas o efeito pontual é 0,01 e `min_effect` é 0,02
- **THEN** o veredito é `inconclusive`

#### Scenario: Poucos pares no bootstrap
- **WHEN** uma métrica contínua piora igualmente nos 5 casos pareados
- **THEN** o intervalo fica inteiro do lado ruim, mas o veredito é `inconclusive`

#### Scenario: A vs A sem ruído
- **WHEN** base e head têm os mesmos valores em todos os casos
- **THEN** o delta é 0 e o veredito é `inconclusive`

### Requirement: Efeito mínimo detectável e n necessário
Toda comparação com pelo menos 2 pares SHALL reportar o efeito mínimo detectável (MDE): o menor efeito que a comparação detectaria com 80% de poder, no nível `1 - confidence` bilateral, para o n atual e a variância observada (STA-05). Na binária, o MDE MUST vir do poder exato do McNemar, tratando como ruído os pares discordantes simétricos (`2 × min(b, c)`), e MUST ser maior que zero mesmo sem nenhum par discordante. Na contínua e na ordinal, MUST vir da aproximação t pareada sobre o desvio padrão das diferenças. A comparação MUST reportar também o n necessário para detectar `stats.min_effect` com o mesmo poder, ou nulo quando `min_effect` é 0.

#### Scenario: Binária sem discordância
- **WHEN** a métrica binária tem 30 pares sem nenhum discordante
- **THEN** o MDE é maior que 0,2

#### Scenario: Inconclusivo com plano
- **WHEN** a comparação de uma métrica contínua com `min_effect` 0,05 é `inconclusive`
- **THEN** ela reporta o MDE para o n atual e o n necessário para detectar 0,05

### Requirement: Reamostragem reprodutível
Toda reamostragem SHALL usar a seed `stats.seed`, ou 0 quando a config não declara uma (STA-06). A mesma entrada com a mesma config MUST produzir os mesmos intervalos, MDEs e vereditos, independentemente da ordem das métricas.

#### Scenario: Duas comparações iguais
- **WHEN** as mesmas duas runs são comparadas duas vezes com a mesma config
- **THEN** as duas saídas em JSON são idênticas byte a byte

### Requirement: Calibração do gate por simulação
A suíte de testes SHALL incluir uma calibração por simulação do gate (STA-09), com seeds fixas, em n=30 e n=200, sobre os cenários de referência descritos na ADR-0007 (métrica contínua com ruído por execução e métrica binária com 10% de casos instáveis). Ela MUST verificar: em A vs A, no máximo 5% de vereditos `regressed` em cada n e tipo de métrica; com n=200 e a métrica contínua de referência, uma regressão injetada de 5 pp detectada em pelo menos 95% das simulações; com n=30, uma regressão injetada do tamanho do MDE reportado detectada em pelo menos 70% das simulações, e nenhuma regressão injetada, de qualquer tamanho, com veredito `improved` em mais de 1% das simulações.

#### Scenario: Falso positivo em A vs A
- **WHEN** a calibração simula 400 comparações A vs A em n=30 e em n=200
- **THEN** a fração de `regressed` é no máximo 5% em cada uma

#### Scenario: Poder em n=200
- **WHEN** a calibração injeta uma queda de 0,05 na métrica contínua de referência em n=200
- **THEN** pelo menos 95% das comparações são `regressed`

### Requirement: Simulação do ganho do replay híbrido
O repositório SHALL ter um teste automatizado e determinístico (sementes fixas) que simula um sistema de 3 componentes encadeados (Planner, Coder, Reviewer), cada chamada de LLM com ruído independente, e uma mudança só no último componente, e compara pela mesma comparação pareada do gate a head rodada em `live` (todos os componentes ao vivo) e em `hybrid` (os componentes anteriores à mudança reaproveitados da base). No mesmo n, o MDE médio em `hybrid` MUST ser pelo menos 2× menor que em `live` (meta da §11), e a taxa de `regressed` em A vs A em `hybrid` MUST ser no máximo 5%. O teste MUST mostrar também que uma mudança no primeiro componente não reduz o MDE, porque tudo diverge desde o início.

#### Scenario: Mudança no Reviewer
- **WHEN** a simulação roda com n=20 e a mudança no último componente
- **THEN** o MDE médio em `hybrid` é no máximo metade do MDE médio em `live`

#### Scenario: A vs A em hybrid
- **WHEN** a simulação roda sem efeito em `hybrid`, com n=20 e n=200
- **THEN** a taxa de `regressed` é no máximo 5%

#### Scenario: Mudança no Planner
- **WHEN** a simulação roda com a mudança no primeiro componente
- **THEN** a razão entre o MDE em `live` e em `hybrid` fica entre 0,9 e 1,1

### Requirement: Teste de aleatorização pareado
O sistema SHALL oferecer um teste de aleatorização bilateral por troca de sinal para a média das diferenças pareadas por caso: com B = `stats.resamples` trocas de sinal aleatórias e a seed `stats.seed` (ou 0), o p-valor MUST ser `(1 + c) / (B + 1)`, em que `c` conta as trocas cuja média, em valor absoluto, é pelo menos a média observada em valor absoluto. Com todas as diferenças nulas, o p-valor MUST ser 1. O p-valor MUST ser reprodutível com a mesma seed e MUST ter taxa de rejeição no nível `α` de no máximo `α` sob diferenças simétricas em torno de zero. A comparação de duas runs (`compare`) MUST continuar sem p-valor no bootstrap e com os mesmos intervalos, MDEs e vereditos.

#### Scenario: Sem diferença
- **WHEN** base e head têm os mesmos valores em todos os casos
- **THEN** o p-valor é 1

#### Scenario: Diferença clara
- **WHEN** as 30 diferenças pareadas são todas positivas
- **THEN** o p-valor é menor que 0,001

#### Scenario: Reprodutível
- **WHEN** o teste roda duas vezes sobre as mesmas diferenças com a mesma seed
- **THEN** o p-valor é o mesmo

#### Scenario: Válido em A/A
- **WHEN** uma simulação com seed fixa aplica o teste, 1000 vezes, a 30 diferenças A/A da métrica contínua de referência da ADR-0007
- **THEN** a fração com p-valor menor que 0,05 é no máximo 0,05 mais duas vezes o erro de Monte Carlo (√(0,05 × 0,95 / 1000))
