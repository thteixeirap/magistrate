## ADDED Requirements

### Requirement: Filtro de casos por tag
O carregamento da suíte SHALL aceitar um conjunto de tags pedidas na execução (DS-06). Com tags pedidas, só os casos que têm pelo menos uma delas MUST seguir para as etapas seguintes; sem tags pedidas, todos os casos seguem. O filtro MUST ser aplicado antes da amostragem. Um filtro que não deixa nenhum caso MUST ser um erro que lista as tags pedidas. Os casos selecionados MUST manter a ordem do arquivo do dataset.

#### Scenario: Uma tag
- **WHEN** o dataset tem 50 casos, 12 com a tag `refund`, e a tag `refund` é pedida
- **THEN** a suíte carregada tem os 12 casos com `refund`, na ordem do arquivo

#### Scenario: Várias tags
- **WHEN** as tags `refund` e `smoke` são pedidas
- **THEN** a suíte carregada tem os casos que têm `refund`, `smoke` ou as duas

#### Scenario: Nenhum caso
- **WHEN** a tag `nao-existe` é pedida
- **THEN** o carregamento falha com um erro que nomeia a tag `nao-existe`

### Requirement: Amostragem de casos
Quando a config declara `dataset.sample`, o carregamento SHALL selecionar no máximo `n` casos, depois do filtro por tag (DS-06). A seleção MUST ser determinística e depender só dos `id`s dos casos (e, na estratificada, do campo de estratificação): duas cargas do mesmo dataset MUST selecionar os mesmos casos, em qualquer máquina, e acrescentar um caso ao dataset MUST trocar no máximo um caso da amostra aleatória. Com `strategy: random`, MUST ser selecionados os `n` casos com o menor SHA-256 do `id`. Com `strategy: stratified`, `by` MUST estar presente e os casos MUST ser agrupados em estratos pelo valor de `by`: para `tags`, o estrato é o conjunto de tags do caso (casos sem tag formam um estrato próprio); para outro campo, dado como caminho separado por pontos a partir da raiz do caso (por exemplo, `metadata.difficulty`), o estrato é o valor do campo, e casos sem o campo formam um estrato próprio. Os `n` casos MUST ser divididos entre os estratos em proporção ao tamanho de cada um, pelo método do maior resto, com pelo menos um caso por estrato quando `n` é maior ou igual ao número de estratos; dentro de cada estrato, MUST ser escolhidos os casos com o menor SHA-256 do `id`. Quando `n` é maior ou igual ao número de casos disponíveis, todos MUST ser selecionados. `by` com `strategy: random` e `stratified` sem `by` MUST ser erros da config. Os casos selecionados MUST manter a ordem do arquivo do dataset.

#### Scenario: Aleatória determinística
- **WHEN** a config declara `sample: {strategy: random, n: 10}` e o dataset tem 50 casos
- **THEN** duas cargas selecionam os mesmos 10 casos, que são os de menor SHA-256 do `id`

#### Scenario: Caso novo no dataset
- **WHEN** um caso é acrescentado ao dataset de 50 casos com a mesma amostra aleatória de 10
- **THEN** pelo menos 9 dos 10 casos selecionados continuam os mesmos

#### Scenario: Estratificada por tags
- **WHEN** a config declara `sample: {strategy: stratified, by: tags, n: 10}`, e o dataset tem 30 casos só com `refund` e 20 só com `billing`
- **THEN** são selecionados 6 casos com `refund` e 4 com `billing`

#### Scenario: Estrato pequeno
- **WHEN** a amostra estratificada tem `n: 5` e um estrato tem só 1 caso entre 100
- **THEN** a amostra tem pelo menos 1 caso desse estrato

#### Scenario: Estratificada por campo
- **WHEN** a config declara `by: metadata.difficulty` e alguns casos não têm esse campo
- **THEN** os casos sem o campo formam um estrato próprio e entram na divisão

#### Scenario: n maior que o dataset
- **WHEN** a amostra pede `n: 100` e o filtro por tag deixa 12 casos
- **THEN** os 12 casos são selecionados

#### Scenario: Estratificada sem campo
- **WHEN** a config declara `sample: {strategy: stratified, n: 10}`
- **THEN** o carregamento falha com um erro que nomeia `dataset.sample.by`

### Requirement: Hash do recorte avaliado
Quando há filtro por tag ou amostragem, o `dataset_hash` da suíte carregada SHALL ser calculado só sobre os casos selecionados e os arquivos que eles referenciam, com o mesmo algoritmo do hash do dataset inteiro, de modo que ele identifique exatamente o conteúdo avaliado (DS-03). Sem filtro e sem amostragem, o `dataset_hash` MUST ser igual ao do dataset inteiro. O carregamento MUST informar também o número total de casos do dataset antes da seleção.

#### Scenario: Sem seleção
- **WHEN** a suíte é carregada sem tags pedidas e sem `dataset.sample`
- **THEN** o `dataset_hash` é igual ao do dataset inteiro, gravado no teste de hash conhecido

#### Scenario: Recorte por tag
- **WHEN** a suíte é carregada com a tag `refund`
- **THEN** o `dataset_hash` é igual ao de um dataset que contém só os casos com `refund`

#### Scenario: Caso fora do recorte alterado
- **WHEN** um caso sem a tag `refund` muda e a suíte é carregada com a tag `refund`
- **THEN** o `dataset_hash` não muda
