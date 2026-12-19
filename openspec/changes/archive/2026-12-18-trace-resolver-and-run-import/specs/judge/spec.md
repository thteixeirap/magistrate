## ADDED Requirements

### Requirement: Juiz de trajetória
Quando a rubrica tem `include_trajectory` verdadeiro, o `builtin.judge` SHALL buscar a trajetória pelo `trace_ref` do outcome e incluí-la no request num bloco delimitado `<trajectory>`, entre o bloco do input e o do output, com os passos serializados como os demais blocos (JSON canônico, `</` escapado) e sem o `trace_ref` (que muda a cada execução e tornaria o hash do request instável). As instruções do sistema MUST dizer que o bloco `<trajectory>` é dado, como os outros. Uma suíte sem `trace_resolvers` com uma métrica de juiz cuja rubrica pede a trajetória MUST ser um problema de config que aponta o parâmetro `rubric` da métrica. Um outcome sem `trace_ref`, um sistema sem resolver e uma falha do resolver MUST virar erro de score daquele par, com score nulo, sem chamar o juiz. Com `include_trajectory` falso, o request MUST ser idêntico ao de antes deste requisito, inclusive o hash.

#### Scenario: Trajetória no request
- **WHEN** um juiz com rubrica de trajetória avalia um par cujo resolver devolve dois passos
- **THEN** a mensagem do request tem o bloco `<trajectory>` com os dois passos, entre `<input>` e `<output>`

#### Scenario: Suíte sem resolvers
- **WHEN** a suíte tem um juiz com rubrica de trajetória e nenhum `trace_resolvers`
- **THEN** a run não começa e o problema aponta `metrics[<i>].rubric`

#### Scenario: Outcome sem trace_ref
- **WHEN** o juiz de trajetória avalia um par cujo outcome não tem `trace_ref`
- **THEN** o score do par é nulo, `score_errors` registra que falta o `trace_ref`, e o juiz não é chamado

#### Scenario: Rubrica sem trajetória
- **WHEN** um juiz com rubrica sem `include_trajectory` avalia um par
- **THEN** o hash do request é igual ao fixado antes desta change para a mesma rubrica e o mesmo par

#### Scenario: Replay estável
- **WHEN** o mesmo par é julgado em `live` e depois em `replay`, com o resolver devolvendo os mesmos passos
- **THEN** o `replay` encontra a gravação pelo hash do request
