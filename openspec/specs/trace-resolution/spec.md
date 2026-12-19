# trace-resolution Specification

## Purpose
Buscar a trajetória completa de uma execução a partir do `trace_ref` gravado (RSC-03), por plugins registrados por entry point, para que juízes e outras métricas avaliem o caminho percorrido pelo agente e não só o output final.
## Requirements
### Requirement: Resolvers de trajetória por entry point
O sistema SHALL descobrir resolvers de trajetória pelos entry points do grupo `magistrate.trace_resolvers`, com o nome do entry point como `kind`, e SHALL oferecer o resolver embutido `builtin.directory`. O prefixo `builtin.` MUST ser reservado: um entry point com esse prefixo é ignorado. Um entry point MUST ser carregado só quando o seu `kind` é usado por uma suíte, e um `kind` desconhecido, registrado por mais de um pacote, que não carrega ou cujo objeto não tem um `build` chamável MUST ser um problema de config que nomeia o `kind`.

#### Scenario: Resolver de plugin
- **WHEN** um pacote instalado registra `example.chronicle` no grupo `magistrate.trace_resolvers` e a suíte o usa
- **THEN** a suíte monta esse resolver e as métricas recebem as trajetórias que ele devolve

#### Scenario: Kind desconhecido
- **WHEN** a suíte usa o resolver `example.chronicl`, que nenhum pacote registra
- **THEN** a run não começa e o problema aponta `trace_resolvers.<sistema>.kind` e nomeia `example.chronicl`

#### Scenario: Plugin quebrado não afeta quem não o usa
- **WHEN** um pacote registra um resolver cujo import falha e a suíte não o usa
- **THEN** a suíte roda normalmente

### Requirement: Montagem dos resolvers da suíte
Os resolvers SHALL ser montados antes do primeiro caso, um por entrada de `trace_resolvers` da config, com os `params` da entrada, o diretório da config como raiz e o ambiente da run. Um parâmetro que o plugin recusa MUST ser um problema de config que aponta `trace_resolvers.<sistema>.params.<parâmetro>` (ou `trace_resolvers.<sistema>` quando o plugin não nomeia o parâmetro), listado junto com os problemas das métricas; com qualquer problema, nenhum caso é executado. Os resolvers MUST ser fechados ao fim da run, mesmo quando ela falha.

#### Scenario: Parâmetro recusado
- **WHEN** a suíte configura `builtin.directory` sem o parâmetro `path`
- **THEN** a run não começa e o problema aponta `trace_resolvers.<sistema>.params.path`

#### Scenario: Problemas listados juntos
- **WHEN** a suíte tem um resolver com parâmetro inválido e uma métrica com `kind` desconhecido
- **THEN** a mensagem de erro lista os dois problemas

### Requirement: Busca da trajetória pelo trace_ref
Dada uma referência de trace, o sistema SHALL escolher o resolver pelo `system` da referência e devolver a `Trajectory`. Uma referência cujo `system` não tem resolver configurado MUST falhar com uma mensagem que nomeia o sistema e os sistemas configurados. Uma trajetória cujo `trace_ref` tem `system` ou `id` diferente do pedido MUST ser recusada. Na mesma run, cada referência (`system`, `id`) MUST ser resolvida no máximo uma vez, mesmo que várias métricas ou pares peçam a mesma trajetória ao mesmo tempo.

#### Scenario: Sistema sem resolver
- **WHEN** uma métrica pede a trajetória de `{"system": "langsmith", "id": "r1"}` e só `chronicle` tem resolver
- **THEN** a busca falha com uma mensagem que nomeia `langsmith` e `chronicle`

#### Scenario: Uma busca por referência
- **WHEN** duas métricas de trajetória avaliam o mesmo par
- **THEN** o resolver é chamado uma vez para aquele `trace_ref`

#### Scenario: Trajetória de outra execução
- **WHEN** o resolver devolve uma trajetória com `trace_ref.id` diferente do pedido
- **THEN** a busca falha e nomeia os dois ids

### Requirement: Trajetória para qualquer scorer
O contexto de construção das métricas SHALL dar acesso à busca de trajetórias da suíte, para que métricas de plugins externos também avaliem trajetórias; sem `trace_resolvers` na config, o acesso MUST ser ausente.

#### Scenario: Métrica de plugin usa a trajetória
- **WHEN** uma métrica de plugin, numa suíte com `trace_resolvers`, pede a trajetória do `trace_ref` do outcome
- **THEN** ela recebe a `Trajectory` devolvida pelo resolver

### Requirement: Resolver de diretório
O resolver `builtin.directory` SHALL aceitar o parâmetro `path` (obrigatório, relativo ao diretório da config, que MUST NOT sair dele) e resolver a referência lendo `<path>/<id>.json`, um documento no formato `trajectory.v1`. Um `id` com separador de caminho ou igual a `.` ou `..` MUST ser recusado. Um arquivo ausente ou inválido MUST falhar com uma mensagem que nomeia o arquivo.

#### Scenario: Trajetória gravada em arquivo
- **WHEN** a suíte configura `builtin.directory` com `path: traces` e existe `traces/task_01.json` válido com `trace_ref.id` `task_01`
- **THEN** a busca de `{"system": "chronicle", "id": "task_01"}` devolve essa trajetória

#### Scenario: Id que sai do diretório
- **WHEN** a referência tem `id` igual a `../segredo`
- **THEN** a busca falha sem ler nenhum arquivo

#### Scenario: Arquivo ausente
- **WHEN** não existe `traces/task_02.json`
- **THEN** a busca falha com uma mensagem que nomeia `traces/task_02.json`
