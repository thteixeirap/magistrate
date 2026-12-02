## ADDED Requirements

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
