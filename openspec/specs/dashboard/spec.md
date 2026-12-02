# dashboard Specification

## Purpose
Mostrar no navegador a evolução de qualidade, custo e latência de cada suíte e comparar duas runs quaisquer, levando até o caso individual e à execução de origem pelo `trace_ref` (PRD §5.10, DSH-01 e DSH-02).
## Requirements
### Requirement: Lista de suítes
O dashboard SHALL abrir com a lista das suítes que a API conhece, cada uma com o número de runs e a data da última, levando à página da suíte. Quando a API não responde, a página MUST dizer que a API está fora do ar e em que endereço ela foi procurada, em vez de uma lista vazia.

#### Scenario: Suítes listadas
- **WHEN** a API tem as suítes `demo` e `chronicle`
- **THEN** a página inicial mostra as duas, com o número de runs e a data da última, e cada uma leva à sua página

#### Scenario: API fora do ar
- **WHEN** a API não está acessível
- **THEN** a página mostra que a API está fora do ar e o endereço configurado

### Requirement: Histórico por versão ao longo do tempo
A página de uma suíte SHALL mostrar, em ordem cronológica, uma série por métrica com a média e o intervalo de cada run (métricas críticas identificadas), uma série de custo total da run em USD e uma série de latência com a mediana e o p95 por caso. Cada ponto MUST ser identificado pela versão do target da run ou, sem versão, pelos 7 primeiros caracteres do commit, e um ponto sem valor (média ausente) MUST aparecer como lacuna, nunca como zero. A página MUST também listar as runs com data, versão, branch, commit, modo, número de casos, taxa de erro, custo e latência.

#### Scenario: Três versões
- **WHEN** a suíte tem 3 runs com `target_version` `1.0`, `1.1` e `1.2`
- **THEN** cada série tem 3 pontos na ordem cronológica, rotulados `1.0`, `1.1` e `1.2`

#### Scenario: Run sem versão
- **WHEN** uma run não tem `target_version` e tem o commit `abc1234def`
- **THEN** o seu ponto é rotulado `abc1234`

#### Scenario: Média ausente
- **WHEN** uma métrica não tem média numa das runs
- **THEN** a série dessa métrica mostra uma lacuna nessa run e não um zero

### Requirement: Comparação de duas runs quaisquer
O dashboard SHALL permitir escolher, na página da suíte, quaisquer duas runs como base e head e abrir a comparação delas. A página de comparação MUST mostrar, por métrica, o veredito, a média da base e do head, o delta, o intervalo, o MDE quando presente e se a métrica é crítica, destacar as regressões críticas, e listar os casos que mais regrediram com os deltas e o diff do output, cada caso com links para a sua página na base e no head. Um erro da API (run inexistente, suítes diferentes) MUST aparecer com a mensagem da API.

#### Scenario: Comparação aberta
- **WHEN** o usuário escolhe a run A como base e a run B como head e pede a comparação
- **THEN** a página de comparação de A contra B mostra os vereditos de cada métrica e os casos que mais regrediram

#### Scenario: Regressão crítica
- **WHEN** uma métrica crítica tem veredito `regressed`
- **THEN** a linha dela aparece destacada como regressão crítica

#### Scenario: Run inexistente
- **WHEN** a comparação pede uma run que a API não tem
- **THEN** a página mostra a mensagem de erro da API

### Requirement: Navegação até o caso e o trace_ref
O dashboard SHALL ter uma página por run com os seus casos e uma página por caso numa run, com cada repetição: status, output, scores (e o erro do scorer, quando houver), latência, custo, se veio do cache e o `trace_ref`. Um `trace_ref` com `url` MUST virar um link que abre a execução no sistema de origem (para o Chronicle, a tarefa na time-travel UI); sem `url`, MUST mostrar o sistema e o id sem link. O `baseline_trace_ref` de uma run `hybrid` MUST aparecer da mesma forma.

#### Scenario: Link para o Chronicle
- **WHEN** o caso tem `trace_ref` `{system: "chronicle", id: "task_1", url: "http://localhost:3000/tasks/task_1"}`
- **THEN** a página do caso tem um link para `http://localhost:3000/tasks/task_1`

#### Scenario: trace_ref sem url
- **WHEN** o caso tem `trace_ref` sem `url`
- **THEN** a página mostra o sistema e o id, sem link

#### Scenario: Caso inexistente na run
- **WHEN** a página pede um caso que a run não tem
- **THEN** a página diz que o caso não existe nessa run

### Requirement: Só leitura e endereço da API configurável
O dashboard SHALL apenas ler a API (nenhuma requisição que altere dados) e MUST obter o endereço da API de uma variável de ambiente, com padrão `http://127.0.0.1:8000`.

#### Scenario: Endereço padrão
- **WHEN** o dashboard é iniciado sem a variável de ambiente
- **THEN** ele consulta a API em `http://127.0.0.1:8000`

### Requirement: Contrato com a API verificado
As respostas da API que o dashboard lê SHALL ter exemplos gravados pelos testes da API e verificados contra os tipos do dashboard, de modo que uma mudança de formato numa resposta faça a verificação do dashboard falhar.

#### Scenario: Campo removido da resposta
- **WHEN** uma resposta da API deixa de ter um campo que o dashboard tipa como obrigatório e os exemplos são regravados
- **THEN** a verificação de tipos do dashboard falha
