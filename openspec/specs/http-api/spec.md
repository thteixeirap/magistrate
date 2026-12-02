# http-api Specification

## Purpose
Servir as runs, as comparações e o histórico por suíte numa API HTTP JSON, consumida pelo dashboard (PRD §9), com os artefatos como fonte da verdade e o banco como projeção.
## Requirements
### Requirement: Envio de uma run
A API SHALL aceitar `POST /runs` com um `run.json` no corpo. Ela MUST validar o corpo como `RunArtifact`, gravar o artefato imutável em `<artefatos>/<run_id>/run.json` e só depois projetá-lo, respondendo 201 com o `run_id`. Reenviar uma run igual MUST responder 200 sem alterar nada; enviar um conteúdo diferente com um `run_id` existente MUST responder 409; um corpo inválido MUST responder 422 com os erros de validação.

#### Scenario: Run nova
- **WHEN** um cliente envia um `run.json` válido que o servidor ainda não tem
- **THEN** a resposta é 201, o arquivo existe no diretório de artefatos e a run aparece no histórico da suíte

#### Scenario: Reenvio idêntico
- **WHEN** o cliente envia a mesma run de novo
- **THEN** a resposta é 200 e o artefato e a projeção não mudam

#### Scenario: Conflito
- **WHEN** o cliente envia outro conteúdo com um `run_id` já gravado
- **THEN** a resposta é 409 e o artefato gravado não muda

#### Scenario: Corpo inválido
- **WHEN** o corpo não é um `RunArtifact` válido
- **THEN** a resposta é 422 e nada é gravado

### Requirement: Leitura de uma run
A API SHALL responder `GET /runs/{run_id}` com o `run.json` completo, lido do diretório de artefatos, e 404 quando a run não existe.

#### Scenario: Run existente
- **WHEN** o cliente pede uma run gravada
- **THEN** a resposta é 200 e o corpo valida como `RunArtifact` com o mesmo `run_id`

#### Scenario: Run inexistente
- **WHEN** o cliente pede um `run_id` que não está gravado
- **THEN** a resposta é 404

### Requirement: Comparação de duas runs
A API SHALL responder `GET /compare?base=<run_id>&head=<run_id>` com o mesmo objeto do `magistrate compare --json` para as duas runs, usando a seção `stats` da config passada ao servidor ou os padrões, acrescido de `top_regressions`: os casos que mais regrediram, na mesma ordem e com os mesmos deltas do relatório (spec `reports`). O resultado MUST ser guardado em `comparisons` e reaproveitado enquanto as runs e a configuração estatística forem as mesmas. A resposta MUST ser 404 quando uma das runs não existe e 422 quando as runs são de suítes diferentes.

#### Scenario: Comparação igual à da CLI
- **WHEN** o cliente compara duas runs da mesma suíte
- **THEN** os vereditos, deltas, intervalos e MDE da resposta são iguais aos de `magistrate compare --json` com a mesma configuração

#### Scenario: Suítes diferentes
- **WHEN** as runs são de suítes diferentes
- **THEN** a resposta é 422 e explica que as suítes diferem

### Requirement: Histórico de uma suíte
A API SHALL responder `GET /suites/{name}/history` com as runs da suíte em ordem crescente de `created_at` (desempate por `run_id`), cada uma com `run_id`, `created_at`, git, modo, `dataset_hash`, `target_version`, `derived_from`, os totais e, por métrica, a média, o intervalo e o `n`. `limit` (padrão 100, máximo 1000) MUST limitar a resposta às runs mais recentes, ainda em ordem crescente. A resposta MUST ser 404 para uma suíte sem runs.

#### Scenario: Histórico em ordem
- **WHEN** a suíte tem 3 runs gravadas em datas diferentes
- **THEN** a resposta lista as 3 da mais antiga para a mais recente, com os agregados de cada uma

#### Scenario: Limite
- **WHEN** a suíte tem 5 runs e o cliente pede `limit=2`
- **THEN** a resposta tem as 2 runs mais recentes, da mais antiga para a mais recente

#### Scenario: Suíte desconhecida
- **WHEN** o cliente pede o histórico de uma suíte sem runs
- **THEN** a resposta é 404

### Requirement: Servidor local por padrão
O comando `magistrate-api serve` SHALL escutar em `127.0.0.1` por padrão, porque a API não tem autenticação nesta versão; outro endereço MUST ser pedido explicitamente com `--host`.

#### Scenario: Endereço padrão
- **WHEN** o servidor é iniciado sem `--host`
- **THEN** ele escuta só em `127.0.0.1`
