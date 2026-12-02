## ADDED Requirements

### Requirement: Lista de suítes
A API SHALL responder `GET /suites` com as suítes que têm runs projetadas, em ordem alfabética, cada uma com o nome, o número de runs e o `created_at` da run mais recente. Sem runs, a resposta MUST ser 200 com a lista vazia.

#### Scenario: Duas suítes
- **WHEN** o banco tem 2 runs da suíte `demo` e 1 da suíte `chronicle`
- **THEN** a resposta lista `chronicle` (1 run) e depois `demo` (2 runs), cada uma com a data da sua run mais recente

#### Scenario: Banco vazio
- **WHEN** nenhuma run foi projetada
- **THEN** a resposta é 200 com a lista vazia

### Requirement: CORS para o dashboard
A API SHALL aceitar requisições de navegador só das origens configuradas (`--cors-origin`, repetível; padrão `http://localhost:3100` e `http://127.0.0.1:3100`, as do dashboard local), e apenas para os métodos de leitura. Uma origem fora da lista MUST não receber o cabeçalho que libera a resposta.

#### Scenario: Origem do dashboard
- **WHEN** um `GET` chega com `Origin: http://localhost:3100` e a configuração padrão
- **THEN** a resposta traz `access-control-allow-origin: http://localhost:3100`

#### Scenario: Origem desconhecida
- **WHEN** um `GET` chega com `Origin: http://evil.example`
- **THEN** a resposta não traz `access-control-allow-origin`

## MODIFIED Requirements

### Requirement: Histórico de uma suíte
A API SHALL responder `GET /suites/{name}/history` com as runs da suíte em ordem crescente de `created_at` (desempate por `run_id`), cada uma com `run_id`, `created_at`, git, modo, `dataset_hash`, `target_version`, `derived_from`, os totais, a latência dos casos (mediana e p95 de `latency_ms` sobre todos os resultados da run, inclusive os com erro, ou `null` numa run sem casos) e, por métrica, a média, o intervalo e o `n`. `limit` (padrão 100, máximo 1000) MUST limitar a resposta às runs mais recentes, ainda em ordem crescente. A resposta MUST ser 404 para uma suíte sem runs.

#### Scenario: Histórico em ordem
- **WHEN** a suíte tem 3 runs gravadas em datas diferentes
- **THEN** a resposta lista as 3 da mais antiga para a mais recente, com os agregados de cada uma

#### Scenario: Limite
- **WHEN** a suíte tem 5 runs e o cliente pede `limit=2`
- **THEN** a resposta tem as 2 runs mais recentes, da mais antiga para a mais recente

#### Scenario: Suíte desconhecida
- **WHEN** o cliente pede o histórico de uma suíte sem runs
- **THEN** a resposta é 404

#### Scenario: Latência por run
- **WHEN** uma run tem casos com `latency_ms` 10, 20, 30, 40 e 100
- **THEN** a entrada dela no histórico traz a mediana 30 e o p95 calculado por interpolação linear (88)
