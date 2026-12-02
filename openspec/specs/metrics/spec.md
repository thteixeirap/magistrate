# metrics Specification

## Purpose

Transformar o resultado de cada caso de uma run em scores numéricos comparáveis, com métricas determinísticas embutidas, leitura de medições reportadas pelo target e métricas externas registradas por plugin, cada uma com tipo, direção e criticidade declarados.
## Requirements
### Requirement: Definição resolvida de cada métrica
Cada métrica da suíte SHALL ter uma definição resolvida com `kind`, `type` (`binary`, `continuous` ou `ordinal`), `direction` (`higher_is_better` ou `lower_is_better`) e `critical` (MET-04). Cada `kind` MUST declarar os tipos que aceita, o seu tipo padrão e a sua direção padrão. `type` e `direction` declarados na config MUST prevalecer sobre os padrões do `kind`; ausentes, MUST valer os padrões. Um `type` da config que o `kind` não aceita MUST ser um erro de configuração. `critical` MUST ser falso por padrão.

#### Scenario: Padrões do kind
- **WHEN** a config declara `{"name": "cost", "kind": "builtin.cost"}`
- **THEN** a definição resolvida tem `type` `continuous`, `direction` `lower_is_better` e `critical` falso

#### Scenario: Tipo sobrescrito
- **WHEN** a config declara `{"name": "success", "kind": "builtin.field", "field": "tests_passed", "type": "binary"}`
- **THEN** a definição resolvida tem `type` `binary` e `direction` `higher_is_better`

#### Scenario: Tipo não aceito
- **WHEN** a config declara `{"name": "match", "kind": "builtin.exact_match", "type": "ordinal"}`
- **THEN** a suíte é recusada com um erro que nomeia a métrica `match`, o tipo `ordinal` e os tipos aceitos por `builtin.exact_match`

### Requirement: Validação das métricas da suíte
Antes de executar o primeiro caso, o sistema SHALL resolver todas as métricas da suíte e MUST recusar a suíte, listando todos os problemas encontrados de uma vez, quando houver: `kind` não registrado, `kind` cujo plugin não pode ser carregado, `kind` registrado por mais de um pacote, parâmetro desconhecido, ausente ou de tipo errado, ou parâmetro que não pode ser usado (regex que não compila, JSON Schema inválido, arquivo inexistente). Cada problema MUST nomear a métrica (posição e `name`) e, quando houver, o parâmetro.

#### Scenario: Kind desconhecido
- **WHEN** a config declara uma métrica com `kind` igual a `builtin.exact_macth`
- **THEN** a suíte é recusada antes do primeiro caso, e o erro nomeia a métrica e o `kind` `builtin.exact_macth`

#### Scenario: Vários problemas
- **WHEN** uma métrica tem `kind` `builtin.regex` com `pattern` igual a `([a-z]` e outra tem `kind` `builtin.field` sem `field`
- **THEN** a suíte é recusada, e o erro lista os dois problemas, cada um com a sua métrica e o parâmetro

#### Scenario: Parâmetro desconhecido
- **WHEN** uma métrica `builtin.contains` declara `ignorecase: true`
- **THEN** a suíte é recusada, e o erro nomeia o parâmetro `ignorecase`

### Requirement: Seleção do valor avaliado
As métricas que avaliam o output SHALL selecionar o valor com o parâmetro opcional `output_path`, um caminho dentro de `outcome.output`; sem `output_path`, o valor é o output inteiro. As métricas que comparam com uma referência SHALL obtê-la do parâmetro `value` (um valor literal) ou de `expected_path` (um caminho dentro do `expected` do caso), nunca dos dois ao mesmo tempo; sem nenhum dos dois, a referência é o `expected` inteiro. Um caminho MUST ser uma sequência não vazia de segmentos separados por `.`; um segmento só com dígitos MUST indexar uma lista, e qualquer outro MUST ser uma chave de objeto. Um caminho que não existe no output MUST tornar o valor ausente, avaliado como incorreto (score 0). Quando a referência vem do `expected` e o caso não tem `expected` ou o caminho não existe nele, o score MUST ser nulo: a métrica não se aplica ao caso.

#### Scenario: Campo do output
- **WHEN** o output é `{"tool": "create_refund", "args": {"order_id": "123"}}` e a métrica usa `output_path: args.order_id` e `expected_path: args.order_id` com `expected` igual a `{"tool": "create_refund", "args": {"order_id": "123"}}`
- **THEN** os valores comparados são `"123"` e `"123"`

#### Scenario: Índice de lista
- **WHEN** o output é `{"steps": ["search", "answer"]}` e `output_path` é `steps.1`
- **THEN** o valor avaliado é `"answer"`

#### Scenario: Campo ausente no output
- **WHEN** o output é `{"tool": "create_refund"}` e a métrica `builtin.exact_match` usa `output_path: args.order_id` com `value: "123"`
- **THEN** o score é 0

#### Scenario: Caso sem expected
- **WHEN** o caso não tem `expected` e a métrica `builtin.exact_match` não declara `value`
- **THEN** o score do par é nulo e nenhum erro de scoring é registrado

#### Scenario: Referência duplicada
- **WHEN** uma métrica declara `value` e `expected_path` ao mesmo tempo
- **THEN** a suíte é recusada, e o erro nomeia os dois parâmetros

### Requirement: Exact match
A métrica `builtin.exact_match` SHALL devolver 1 quando o valor selecionado é igual à referência e 0 caso contrário, com tipo `binary` (o único aceito) e direção `higher_is_better`. A igualdade MUST ser a de valores JSON: a ordem das chaves de um objeto não importa, números são comparados por valor (`1` é igual a `1.0`), e booleanos nunca são iguais a números. Com `ignore_case: true` (falso por padrão), duas strings MUST ser comparadas sem diferenciar maiúsculas e minúsculas.

#### Scenario: Output inteiro igual
- **WHEN** o output é `{"args": {"order_id": "123"}, "tool": "create_refund"}` e o `expected` é `{"tool": "create_refund", "args": {"order_id": "123"}}`
- **THEN** o score é 1

#### Scenario: Número e booleano
- **WHEN** o valor selecionado é `true` e a referência é `1`
- **THEN** o score é 0

#### Scenario: Sem diferenciar caixa
- **WHEN** o valor selecionado é `"Create_Refund"`, a referência é `"create_refund"` e `ignore_case` é verdadeiro
- **THEN** o score é 1

### Requirement: Contains
A métrica `builtin.contains` SHALL devolver 1 quando a referência, uma string, aparece dentro do valor selecionado, também uma string, e 0 caso contrário, com tipo `binary` e direção `higher_is_better`. `ignore_case` (falso por padrão) MUST comparar sem diferenciar maiúsculas e minúsculas. Um valor selecionado que não é string MUST dar 0. Uma referência que não é string MUST ser um erro de scoring do par quando vem do `expected`, e um erro de configuração quando vem de `value`.

#### Scenario: Trecho presente
- **WHEN** o output é `"Seu reembolso do pedido 123 foi aprovado"` e `value` é `"pedido 123"`
- **THEN** o score é 1

#### Scenario: Output não textual
- **WHEN** o output é `{"tool": "create_refund"}` sem `output_path` e `value` é `"create_refund"`
- **THEN** o score é 0

### Requirement: Regex
A métrica `builtin.regex` SHALL devolver 1 quando a expressão regular do parâmetro obrigatório `pattern`, na sintaxe do módulo `re` do Python, casa com o valor selecionado, e 0 caso contrário, com tipo `binary` e direção `higher_is_better`. Por padrão, o casamento MUST valer em qualquer posição da string; com `full_match: true`, MUST cobrir a string inteira. `ignore_case` (falso por padrão) MUST ligar o casamento sem diferenciar maiúsculas e minúsculas. Um valor selecionado que não é string MUST dar 0. Um `pattern` que não compila MUST ser um erro de configuração.

#### Scenario: Casamento parcial
- **WHEN** o output é `"Protocolo ABC-1234 aberto"` e `pattern` é `[A-Z]{3}-\d{4}`
- **THEN** o score é 1

#### Scenario: Casamento completo
- **WHEN** o output é `"Protocolo ABC-1234 aberto"`, `pattern` é `[A-Z]{3}-\d{4}` e `full_match` é verdadeiro
- **THEN** o score é 0

### Requirement: Validação por JSON Schema
A métrica `builtin.json_schema` SHALL devolver 1 quando o valor selecionado é válido pelo JSON Schema (draft 2020-12) e 0 caso contrário, com tipo `binary` e direção `higher_is_better`. O schema MUST vir de exatamente um entre `schema` (o schema inline) e `schema_file` (caminho de um arquivo JSON ou YAML, relativo ao diretório da config e dentro dele). Com `parse_json: true` (falso por padrão), um valor selecionado que é string MUST ser lido como JSON antes da validação, e uma string que não é JSON válido MUST dar 0. Um schema inválido, ausente ou duplicado, ou um `schema_file` inexistente ou fora do diretório da config, MUST ser um erro de configuração. A validação MUST NOT acessar a rede.

#### Scenario: Output conforme o schema
- **WHEN** o schema exige um objeto com `tool` string obrigatório e o output é `{"tool": "create_refund", "args": {}}`
- **THEN** o score é 1

#### Scenario: JSON dentro de texto
- **WHEN** o output é a string `"{\"tool\": \"create_refund\"}"`, o schema é o mesmo e `parse_json` é verdadeiro
- **THEN** o score é 1

#### Scenario: Schema malformado
- **WHEN** `schema` é `{"type": "objeto"}`
- **THEN** a suíte é recusada antes do primeiro caso, e o erro nomeia a métrica e o parâmetro `schema`

### Requirement: Similaridade textual
A métrica `builtin.similarity` SHALL devolver a similaridade entre o valor selecionado e a referência, ambos strings, como o F1 do ROUGE-L, um número entre 0 e 1, com tipo `continuous` e direção `higher_is_better`. `method` MUST aceitar só `rouge_l`, o padrão. Os tokens MUST ser as sequências de letras e dígitos do texto depois da normalização Unicode NFKC e sem diferenciar maiúsculas e minúsculas. Dois textos sem tokens MUST dar 1; só um deles sem tokens MUST dar 0. Um valor selecionado que não é string MUST dar 0.

#### Scenario: Textos iguais a menos de caixa e pontuação
- **WHEN** o output é `"Reembolso aprovado!"` e a referência é `"reembolso aprovado"`
- **THEN** o score é 1

#### Scenario: Sobreposição parcial
- **WHEN** o output é `"o pedido foi cancelado hoje"` e a referência é `"o pedido foi entregue"`
- **THEN** o score é o F1 do ROUGE-L com LCS de 3 tokens, precisão 3/5 e revocação 3/4, isto é, 2/3

### Requirement: Medição reportada pelo target
A métrica `builtin.field` SHALL devolver o valor da medição de nome igual ao parâmetro obrigatório `field` em `outcome.measurements` (MET-02), com tipo padrão `continuous` (aceita `binary`, `continuous` e `ordinal`) e direção padrão `higher_is_better`. Uma medição ausente MUST dar score nulo, nunca zero.

#### Scenario: Medição do Chronicle
- **WHEN** a métrica é `{"name": "reviewer_score", "kind": "builtin.field", "field": "reviewer_score", "critical": true}` e o outcome tem `measurements` igual a `{"reviewer_score": 0.82, "iterations": 3}`
- **THEN** o score do par é 0,82

#### Scenario: Medição não reportada
- **WHEN** o outcome não tem a medição `iterations`
- **THEN** o score da métrica sobre `iterations` é nulo e nenhum erro de scoring é registrado

### Requirement: Métricas de execução
O sistema SHALL oferecer `builtin.cost`, com o `usage.cost_usd` reportado pelo target (nulo quando não reportado), tipo `continuous` e direção padrão `lower_is_better`; `builtin.latency`, com a latência do par em milissegundos registrada pelo runner, tipo `continuous` e direção padrão `lower_is_better`; e `builtin.no_error`, que devolve 1 quando o outcome não tem `error` e 0 quando tem, tipo `binary` e direção `higher_is_better`. Nenhuma das três aceita parâmetros.

#### Scenario: Custo não reportado
- **WHEN** o outcome não reporta `usage.cost_usd`
- **THEN** o score de `builtin.cost` é nulo

#### Scenario: Agente falhou
- **WHEN** o outcome tem `error` igual a `{"type": "max_iterations", "message": "..."}`
- **THEN** o score de `builtin.no_error` é 0

### Requirement: Score conforme o tipo
Todo score calculado SHALL ser um número finito compatível com o tipo resolvido da métrica: `binary` só 0 ou 1, `ordinal` só inteiros, `continuous` qualquer número finito. Um booleano devolvido por um plugin MUST valer 1 ou 0. Um valor fora do tipo, `NaN`, infinito ou que não é número MUST ser tratado como erro de scoring do par.

#### Scenario: Binária com valor contínuo
- **WHEN** a métrica `builtin.field` com `type: binary` lê a medição `tests_passed` igual a 0,5
- **THEN** o score do par é nulo e o par registra um erro de scoring para essa métrica dizendo que 0,5 não é binário

#### Scenario: Ordinal inteira
- **WHEN** a métrica tem `type: ordinal` e o valor é 4,0
- **THEN** o score é 4

### Requirement: Scores de cada par
Depois de executar todos os pares, o sistema SHALL calcular o score de cada métrica em cada par, sem chamar o target de novo. Os pares MUST ser avaliados em paralelo, com no máximo `run.concurrency` pares sendo avaliados ao mesmo tempo, e as métricas de um par MUST ser avaliadas na ordem da config. O resultado MUST ser o mesmo, e na mesma ordem (`case_id`, `repetition`), qualquer que seja a ordem em que as avaliações terminem. Um par com `infra_error` MUST ter score nulo em todas as métricas, sem erro de scoring. Um par cujo agente falhou (`outcome.error` presente) MUST ser avaliado normalmente com o output que tiver. Os scores de um par MUST NOT depender da ordem de execução nem dos outros pares.

#### Scenario: Erro de infraestrutura
- **WHEN** um par terminou com `infra_error`
- **THEN** o par tem score nulo em cada métrica da suíte e nenhum erro de scoring

#### Scenario: Output nulo do agente que falhou
- **WHEN** o agente falhou com `output` nulo e a métrica é `builtin.exact_match` contra um `expected` presente
- **THEN** o score do par é 0

#### Scenario: Avaliação concorrente limitada
- **WHEN** a suíte tem `run.concurrency` igual a 4, 20 pares e uma métrica assíncrona que demora para responder
- **THEN** nunca mais de 4 pares são avaliados ao mesmo tempo, e os resultados saem ordenados por (`case_id`, `repetition`)

#### Scenario: Ordem de término não muda o resultado
- **WHEN** a mesma suíte é avaliada duas vezes com uma métrica assíncrona cujas respostas terminam em ordens diferentes
- **THEN** os dois conjuntos de resultados são iguais

### Requirement: Falha de um scorer não interrompe a run
Uma exceção levantada por uma métrica num par SHALL deixar o score daquela métrica nulo naquele par e registrar no par o erro de scoring da métrica, com o tipo da exceção e uma mensagem de no máximo 200 caracteres. As outras métricas do par e os outros pares MUST ser avaliados normalmente.

#### Scenario: Plugin com exceção
- **WHEN** uma métrica de plugin levanta `KeyError` em 2 de 50 pares
- **THEN** a run termina, esses 2 pares têm score nulo e um erro de scoring começando por `KeyError` nessa métrica, e os outros 48 têm score

### Requirement: Agregados por métrica
O sistema SHALL calcular, para cada métrica da suíte, `n` como o número de casos com pelo menos um score não nulo, `mean` como a média, entre esses casos, da média dos scores não nulos das repetições de cada caso, e `ci` como o intervalo de confiança dessa média no nível `stats.confidence` da suíte, calculado pela spec `stats` sobre os mesmos valores por caso (Wilson para `binary` com casos 0 ou 1, BCa bootstrap por caso para o resto, seed `stats.seed`). Uma métrica sem nenhum score não nulo MUST ter `n` igual a 0, `mean` nulo e `ci` nulo; uma métrica não binária com um único caso MUST ter `ci` nulo.

#### Scenario: Repetições
- **WHEN** a métrica tem, com 2 repetições, os scores `[1, 0]` no caso A, `[1, 1]` no caso B e `[nulo, nulo]` no caso C
- **THEN** o agregado tem `n` igual a 2 e `mean` igual a 0,75

#### Scenario: Nenhum score
- **WHEN** todos os pares da run tiveram `infra_error`
- **THEN** cada métrica tem `n` igual a 0, `mean` nulo e `ci` nulo

#### Scenario: Intervalo no run.json
- **WHEN** a suíte `examples/simple-agent/magistrate.python.yaml` roda
- **THEN** cada agregado com pelo menos 2 casos tem `ci` com `level` 0,95 e `low` ≤ `mean` ≤ `high`, e rodar de novo dá os mesmos intervalos

### Requirement: Métricas externas por entry points
O sistema SHALL descobrir métricas externas pelos entry points Python do grupo `magistrate.metrics`, em que o nome do entry point é o `kind` usado na config (MET-03). Os `kind`s com o prefixo `builtin.` MUST ser reservados às métricas do próprio Magistrate: um entry point de outro pacote com esse prefixo MUST ser ignorado e apontado como conflito. Um plugin MUST ser carregado só quando o seu `kind` é usado na suíte, de modo que um plugin quebrado ou um `kind` registrado por dois pacotes só impede as suítes que o usam. Um plugin MUST declarar os tipos aceitos, o tipo e a direção padrão e os seus parâmetros, que MUST ser validados como os das métricas embutidas, e MUST poder devolver o score de forma síncrona ou assíncrona.

#### Scenario: Plugin instalado
- **WHEN** um pacote instalado registra o entry point `acme.no_pii` no grupo `magistrate.metrics` e a config usa `kind: acme.no_pii`
- **THEN** a suíte é aceita e os pares recebem os scores calculados pelo plugin

#### Scenario: Plugin quebrado não usado
- **WHEN** um pacote instalado registra `acme.broken`, cujo módulo falha ao importar, e a config não usa esse `kind`
- **THEN** a suíte é aceita e executada normalmente

#### Scenario: Kind registrado duas vezes
- **WHEN** dois pacotes registram `acme.no_pii` e a config usa esse `kind`
- **THEN** a suíte é recusada antes do primeiro caso, e o erro nomeia o `kind` e os dois pacotes

#### Scenario: Prefixo reservado
- **WHEN** um pacote de terceiros registra `builtin.exact_match`
- **THEN** a métrica embutida continua sendo a usada, e o registro do terceiro aparece como conflito

### Requirement: Decorador de métrica no SDK
O pacote `magistrate` SHALL oferecer o decorador `metric(type=..., direction=...)`, que transforma uma função que recebe o resultado de um par (o caso, o outcome e a latência) e devolve um número ou nulo numa métrica registrável por entry point, sem parâmetros, com o tipo declarado como único tipo aceito e a direção como padrão (`higher_is_better` quando omitida).

#### Scenario: Função decorada
- **WHEN** um pacote registra como entry point `acme.no_pii` uma função decorada com `metric(type="binary")` que devolve 0 quando o output contém um CPF
- **THEN** a métrica resolvida tem `type` `binary` e direção `higher_is_better`, e um output com CPF recebe score 0

### Requirement: Plugin de exemplo
O repositório SHALL ter em `examples/metric-plugin/` um pacote Python separado do core, instalado no ambiente de desenvolvimento, que registra por entry point pelo menos uma métrica feita com o decorador e uma métrica com parâmetros, e que o core nunca importa.

#### Scenario: Critério de pronto
- **WHEN** a suíte do `simple-agent` é executada com uma config que usa as métricas do plugin de exemplo
- **THEN** `magistrate metrics list` mostra essas métricas com o pacote do plugin como origem, e o `run.json` tem os scores e os agregados calculados por elas

### Requirement: Score com detalhe
Um scorer SHALL poder devolver, além de um número, um booleano ou nulo, um score acompanhado de uma justificativa e de metadados de chamada de juiz. O valor MUST passar pela mesma verificação por tipo dos outros scores; a justificativa e os metadados MUST ser gravados nos detalhes do par para aquela métrica. Um score sem detalhe MUST NOT criar entrada nos detalhes do par. Quando o valor é rejeitado pela verificação por tipo, o score MUST ser nulo, o erro de scoring MUST ser registrado e nenhum detalhe é gravado.

#### Scenario: Plugin com justificativa
- **WHEN** um plugin devolve o score 1 com a justificativa `sem PII`
- **THEN** o par tem score 1 nessa métrica e os detalhes do par têm a justificativa `sem PII`

#### Scenario: Métrica embutida sem detalhe
- **WHEN** a suíte só tem métricas determinísticas embutidas
- **THEN** cada par tem os detalhes de score vazios

### Requirement: Chamadas de tool no output
As métricas de tool calling (MET-05) SHALL ler as chamadas de tool do valor selecionado por `output_path` (sem ele, o output inteiro) e as chamadas esperadas de `expected_path` (sem ele, o `expected` inteiro). Uma chamada MUST ser um objeto com a chave do nome da tool (parâmetro `tool_key`, padrão `tool`) e, opcionalmente, a dos argumentos (parâmetro `args_key`, padrão `args`; ausente, os argumentos valem `{}`). O valor selecionado MUST ser lido como uma lista de chamadas: um objeto de chamada é uma lista de uma chamada, `null` ou um caminho inexistente é uma lista vazia, e uma lista é lida item a item. Um output com outra forma MUST valer score 0 em `builtin.tool_name` e `builtin.tool_args`; um `expected` com outra forma MUST ser um erro de scoring; um caso sem `expected` MUST ter score nulo nas duas, como nas outras métricas com referência.

#### Scenario: Chamada única
- **WHEN** o output é `{"tool": "create_refund", "args": {"order_id": "1000"}}`
- **THEN** as chamadas lidas são uma, de `create_refund` com `{"order_id": "1000"}`

#### Scenario: Chaves configuradas
- **WHEN** a métrica declara `output_path: calls`, `tool_key: name` e `args_key: arguments`, e o output é `{"calls": [{"name": "search", "arguments": {"q": "x"}}]}`
- **THEN** as chamadas lidas são uma, de `search` com `{"q": "x"}`

#### Scenario: Output sem chamada
- **WHEN** o output é o texto `"não sei"` e o `expected` é uma chamada
- **THEN** o score de `builtin.tool_name` e de `builtin.tool_args` é 0

### Requirement: Tool correta
A métrica `builtin.tool_name` SHALL ser binária, com direção `higher_is_better`, e valer 1 quando a sequência dos nomes das tools chamadas é igual à sequência esperada, e 0 caso contrário. Com `order: any`, a comparação MUST ignorar a ordem e considerar as repetições (mesmo multiconjunto de nomes); o padrão é `order: strict`.

#### Scenario: Tool errada
- **WHEN** o output chama `cancel_order` e o `expected` é uma chamada de `create_refund`
- **THEN** o score é 0

#### Scenario: Ordem ignorada
- **WHEN** o output chama `search` e depois `answer`, o `expected` lista `answer` e depois `search`, e a métrica declara `order: any`
- **THEN** o score é 1

### Requirement: Argumentos corretos
A métrica `builtin.tool_args` SHALL ser binária, com direção `higher_is_better`, e valer 1 quando o output tem o mesmo número de chamadas que o `expected` e cada chamada, na mesma posição, tem o mesmo nome e argumentos iguais aos esperados, com a igualdade de valores JSON de `builtin.exact_match`. Com `args_match: subset`, os argumentos de cada chamada MUST conter os esperados (cada chave esperada presente e com valor igual), podendo ter outros; o padrão é `args_match: exact`.

#### Scenario: Argumento errado
- **WHEN** o output é `{"tool": "create_refund", "args": {"order_id": "1001"}}` e o `expected` é `{"tool": "create_refund", "args": {"order_id": "1000"}}`
- **THEN** o score é 0

#### Scenario: Argumento extra com subset
- **WHEN** o output tem `{"order_id": "1000", "reason": "quebrado"}` nos argumentos, o `expected` tem `{"order_id": "1000"}`, ambos com a mesma tool, e a métrica declara `args_match: subset`
- **THEN** o score é 1

### Requirement: Número de passos
A métrica `builtin.tool_steps` SHALL ser ordinal, com direção `lower_is_better`, e valer o número de chamadas de tool lidas do output, sem precisar de `expected`. Um output com forma que não é chamada, lista nem `null` MUST ser um erro de scoring.

#### Scenario: Três chamadas
- **WHEN** o output é `{"calls": [{"tool": "a"}, {"tool": "b"}, {"tool": "c"}]}` e a métrica declara `output_path: calls`
- **THEN** o score é 3

#### Scenario: Nenhuma chamada
- **WHEN** o output é `null`
- **THEN** o score é 0
