# datasets Specification

## Purpose

Ler do disco a config da suíte e o dataset de casos (JSONL ou YAML), validá-los pelos contratos, resolver os arquivos externos que os casos referenciam e calcular um `dataset_hash` estável, que identifica exatamente o conteúdo avaliado em cada run.
## Requirements
### Requirement: Leitura da config da suíte
O sistema SHALL ler um arquivo `magistrate.yaml` do disco e validá-lo como `SuiteConfig`. O arquivo MUST ser YAML em UTF-8 cujo documento raiz é um mapa. `dataset.path` e os caminhos referenciados pelos casos MUST ser resolvidos em relação ao diretório que contém a config, nunca ao diretório de trabalho do processo. As regras de leitura de YAML deste capability (requisito "Leitura estrita de YAML") MUST valer também para a config.

#### Scenario: Config válida
- **WHEN** a config de exemplo do Chronicle da §8 do PRD é lida de `magistrate.yaml`
- **THEN** a leitura devolve um `SuiteConfig` válido, e o caminho do dataset aponta para `evals/datasets/coding-tasks.yaml` dentro do diretório da config

#### Scenario: Diretório de trabalho diferente
- **WHEN** a mesma config é lida com o processo rodando em outro diretório
- **THEN** o caminho do dataset resolvido é o mesmo do cenário anterior

#### Scenario: Config inválida
- **WHEN** a seção `run` da config traz o campo `concurency`
- **THEN** a leitura falha, e o erro nomeia o arquivo da config e o campo `run.concurency`

#### Scenario: Documento raiz que não é mapa
- **WHEN** `magistrate.yaml` contém uma lista
- **THEN** a leitura falha com um erro que diz que a config deve ser um mapa

### Requirement: Formatos de dataset
O sistema SHALL carregar datasets em dois formatos, escolhidos pela extensão do arquivo (DS-01): `.jsonl`, com um caso por linha, em que linhas vazias ou só com espaços são ignoradas; e `.yaml` ou `.yml`, cujo documento raiz é uma lista de casos. Qualquer outra extensão MUST ser rejeitada com um erro que lista as extensões aceitas. Os arquivos MUST ser lidos como UTF-8; um BOM inicial MUST ser ignorado. Um dataset sem nenhum caso MUST ser rejeitado.

#### Scenario: JSONL
- **WHEN** um arquivo `.jsonl` tem três linhas com casos válidos e uma linha em branco no final
- **THEN** o carregamento devolve os três casos, na ordem do arquivo

#### Scenario: YAML
- **WHEN** um arquivo `.yaml` contém uma lista com os mesmos três casos
- **THEN** o carregamento devolve três casos iguais aos do JSONL

#### Scenario: Extensão desconhecida
- **WHEN** `dataset.path` aponta para `cases.csv`
- **THEN** o carregamento falha, e o erro lista `.jsonl`, `.yaml` e `.yml`

#### Scenario: YAML que não é lista
- **WHEN** o documento raiz do dataset YAML é um mapa com a chave `cases`
- **THEN** o carregamento falha com um erro que diz que o dataset deve ser uma lista de casos

#### Scenario: Dataset vazio
- **WHEN** o arquivo JSONL só tem linhas em branco
- **THEN** o carregamento falha com um erro que diz que o dataset não tem casos

#### Scenario: Arquivo inexistente
- **WHEN** `dataset.path` aponta para um arquivo que não existe
- **THEN** o carregamento falha, e o erro mostra o caminho resolvido

### Requirement: Validação dos casos com localização
Cada caso SHALL ser validado pelo contrato `Case` (DS-02), e o `id` MUST ser único no dataset. Quando um dataset tem erros, o carregamento MUST falhar reportando todos os erros do arquivo de uma vez, e não só o primeiro. Cada erro MUST trazer o arquivo, a localização do caso (número da linha no JSONL; posição do item na lista, a partir de 1, e a linha onde ele começa no YAML), o `id` do caso quando ele for legível e o caminho do campo inválido. Um `id` repetido MUST ser reportado com as localizações de todas as ocorrências.

#### Scenario: Campo com erro de digitação
- **WHEN** a linha 4 de um JSONL traz um caso com o campo `expcted`
- **THEN** o carregamento falha, e o erro aponta a linha 4, o `id` do caso e o campo `expcted`

#### Scenario: Vários erros
- **WHEN** a linha 2 tem JSON malformado e a linha 5 tem um `id` com espaço
- **THEN** o erro reporta as duas linhas, cada uma com o seu problema

#### Scenario: Id repetido
- **WHEN** as linhas 1 e 7 têm casos com `id` igual a `refund-007`
- **THEN** o carregamento falha, e o erro nomeia `refund-007` e as linhas 1 e 7

#### Scenario: Erro no YAML
- **WHEN** o terceiro item de um dataset YAML não tem o campo `input`
- **THEN** o erro aponta o item 3, a linha em que ele começa no arquivo e o campo `input`

### Requirement: Leitura estrita de JSON e YAML
A leitura SHALL aceitar só valores JSON. Chaves duplicadas num mesmo objeto MUST ser rejeitadas nos dois formatos, nomeando a chave. `NaN`, `Infinity` e `-Infinity` MUST ser rejeitados. No YAML, só `true` e `false` (em qualquer caixa) MUST ser lidos como booleanos, e `yes`, `no`, `on`, `off`, `y` e `n` MUST continuar strings; datas e timestamps sem aspas MUST continuar strings; tags explícitas, âncoras com alias, chaves que não são strings e documentos múltiplos num arquivo MUST ser rejeitados.

#### Scenario: Chave duplicada no JSONL
- **WHEN** uma linha é `{"id": "a", "input": {}, "input": {"x": 1}}`
- **THEN** o carregamento falha e nomeia a chave `input` repetida

#### Scenario: Chave duplicada no YAML
- **WHEN** um item YAML declara `tags` duas vezes
- **THEN** o carregamento falha e nomeia a chave `tags` repetida

#### Scenario: Strings que o YAML 1.1 converteria
- **WHEN** um caso YAML tem `input: {answer: no, country: NO, date: 2026-11-25}`
- **THEN** o caso carregado tem `input` igual a `{"answer": "no", "country": "NO", "date": "2026-11-25"}`

#### Scenario: NaN
- **WHEN** uma linha JSONL tem `"expected": NaN`
- **THEN** o carregamento falha e aponta a linha

#### Scenario: Tag explícita
- **WHEN** um caso YAML tem um valor com a tag `!!binary`
- **THEN** o carregamento falha e aponta o item

### Requirement: Referências a arquivos externos
A config SHALL declarar em `dataset.refs` os campos dos casos cujos valores são caminhos para arquivos ou diretórios externos (DS-04). Cada referência é um caminho de campo separado por pontos, a partir da raiz do caso (ex.: `input.fixture`), em que um segmento terminado em `[]` percorre todos os itens de uma lista (ex.: `input.attachments[]`). Para cada caso e cada referência: um campo ausente ou nulo MUST ser ignorado; um valor que não é string MUST ser erro; o valor MUST ser um caminho relativo, resolvido em relação ao diretório da config, que existe e que, depois de resolver links simbólicos, fica dentro desse diretório. Caminhos absolutos e caminhos que escapam do diretório da config MUST ser rejeitados. Os erros de referência MUST seguir as mesmas regras de localização da validação dos casos. O caso entregue às etapas seguintes MUST conter o caminho exatamente como estava no dataset.

#### Scenario: Fixture do Chronicle
- **WHEN** a config tem `dataset.refs: ["input.fixture"]` e um caso tem `input.fixture` igual a `fixtures/fizzbuzz-py`, um diretório existente ao lado da config
- **THEN** o carregamento passa, a referência resolvida aponta para esse diretório, e `input.fixture` do caso continua igual a `fixtures/fizzbuzz-py`

#### Scenario: Lista de arquivos
- **WHEN** a config tem `dataset.refs: ["input.attachments[]"]` e um caso tem `input.attachments` igual a `["docs/a.pdf", "docs/b.pdf"]`
- **THEN** as duas referências são resolvidas

#### Scenario: Campo ausente
- **WHEN** a config declara `input.fixture` e um caso não tem esse campo
- **THEN** o caso carrega sem referências

#### Scenario: Arquivo inexistente
- **WHEN** um caso referencia `fixtures/nao-existe`
- **THEN** o carregamento falha e aponta o caso, o campo `input.fixture` e o caminho resolvido

#### Scenario: Caminho que escapa
- **WHEN** um caso referencia `../segredos/chave.pem`
- **THEN** o carregamento falha com um erro que diz que o caminho está fora do diretório da config

#### Scenario: Valor que não é string
- **WHEN** `input.fixture` de um caso é `42`
- **THEN** o carregamento falha e aponta o caso e o campo

### Requirement: Hash de conteúdo do dataset
O sistema SHALL calcular, para todo dataset carregado, um `dataset_hash` no formato `sha256:` seguido de 64 dígitos hexadecimais minúsculos (DS-03). O hash MUST depender só do conteúdo dos casos, depois de parseados, e do conteúdo dos arquivos referenciados, junto com o caminho de cada um relativo ao diretório da config (DS-04). Em particular, o hash MUST ser o mesmo quando mudam apenas: a formatação do arquivo (espaços, comentários, estilo do YAML), a ordem das chaves, a ordem dos casos, o formato (JSONL ou YAML com os mesmos casos), o nome ou o local do arquivo do dataset, o diretório absoluto do checkout, o diretório de trabalho do processo ou a ordem em que o sistema de arquivos lista os diretórios. O hash MUST mudar quando muda qualquer valor de qualquer caso, quando um caso é adicionado ou removido, quando muda um byte de um arquivo referenciado, ou quando um arquivo dentro de um diretório referenciado é adicionado, removido ou renomeado. Dois carregamentos do mesmo conteúdo MUST produzir o mesmo hash em qualquer sistema operacional e versão de Python suportada.

#### Scenario: Mesmos casos em formatos diferentes
- **WHEN** os mesmos casos são gravados em JSONL e em YAML, com as chaves e os casos em ordens diferentes
- **THEN** os dois `dataset_hash` são iguais

#### Scenario: Caso alterado
- **WHEN** uma tag de um caso muda de `refund` para `refunds`
- **THEN** o `dataset_hash` muda

#### Scenario: Fixture alterado
- **WHEN** um byte de um arquivo dentro de `fixtures/fizzbuzz-py` muda e o dataset não muda
- **THEN** o `dataset_hash` muda

#### Scenario: Arquivo renomeado no fixture
- **WHEN** um arquivo dentro de `fixtures/fizzbuzz-py` é renomeado sem mudar o conteúdo
- **THEN** o `dataset_hash` muda

#### Scenario: Outro checkout
- **WHEN** o diretório da config, com o dataset e os fixtures, é copiado para outro caminho absoluto e carregado de lá
- **THEN** o `dataset_hash` é igual ao do original

#### Scenario: Hash conhecido
- **WHEN** o dataset de referência dos testes, com um fixture, é carregado
- **THEN** o `dataset_hash` é igual ao valor gravado no teste, e qualquer mudança no algoritmo faz o teste falhar

### Requirement: Conteúdo ignorado em diretórios referenciados
Ao incluir um diretório referenciado no hash, o sistema SHALL percorrê-lo recursivamente e ignorar diretórios vazios e as entradas geradas por ferramentas: diretórios `.git`, `.hg`, `.svn`, `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.hypothesis`, `.venv` e `node_modules`, e arquivos `.DS_Store` e `*.pyc`. Essa lista MUST fazer parte da versão do algoritmo do hash. Permissões e datas de modificação dos arquivos MUST NOT afetar o hash. Um link simbólico dentro de um diretório referenciado MUST entrar no hash pelo seu destino textual, sem ser seguido.

#### Scenario: Cache gerado pelos testes do fixture
- **WHEN** os testes de um fixture são executados e criam `__pycache__/` e `.pytest_cache/` dentro dele
- **THEN** o `dataset_hash` não muda

#### Scenario: Permissão alterada
- **WHEN** um arquivo de um fixture passa a ser executável
- **THEN** o `dataset_hash` não muda

#### Scenario: Diretório vazio
- **WHEN** um diretório vazio é criado dentro de um fixture
- **THEN** o `dataset_hash` não muda

### Requirement: Resultado do carregamento
O carregamento SHALL entregar às etapas seguintes a config validada, os casos validados na ordem do arquivo, o `dataset_hash` e a lista de referências resolvidas, com o `id` do caso, o campo, o caminho relativo ao diretório da config e o digest do conteúdo de cada uma. O resultado MUST ser imutável.

#### Scenario: Resultado completo
- **WHEN** um dataset válido com um fixture referenciado é carregado
- **THEN** o resultado contém a config, os casos, um `dataset_hash` válido e uma referência com o `id` do caso, `input.fixture`, `fixtures/fizzbuzz-py` e um digest `sha256:`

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
