## MODIFIED Requirements

### Requirement: Config da suíte
Um `SuiteConfig` SHALL representar o `magistrate.yaml` já parseado, com `suite`, `target`, `dataset`, `run`, `metrics`, `stats` e `gate`, nos formatos da §8 do PRD. `target.kind` MUST ser `python` (com `entrypoint` no formato `módulo:atributo`), `shell` (com `command` como lista não vazia de strings) ou `http` (com `url` http ou https), e cada tipo MUST aceitar só os seus campos. `target.mode` MUST seguir os mesmos valores de `CaseRequest.mode`. O timeout por caso MUST ser declarado só em `run.timeout_s`, com 60 segundos por padrão; `timeout_s` dentro de `target` MUST ser rejeitado como campo desconhecido. Os limites numéricos de `run` MUST ser positivos (`concurrency`, `repetitions` e `timeout_s` maiores que 0; `max_cost_usd` maior que 0 quando presente). `dataset.refs` MUST ser uma lista, vazia por padrão, de caminhos de campo sem repetição, cada um formado por segmentos separados por `.`, em que cada segmento é um nome de campo não vazio, opcionalmente terminado em `[]`, e o primeiro segmento é `input`, `expected` ou `metadata`. Cada métrica MUST ter `name` único na suíte e `kind` não vazio, `critical` falso por padrão e `direction` igual a `higher_is_better` (padrão) ou `lower_is_better`; os demais campos de uma métrica MUST ser preservados para o plugin daquele tipo validar. Fora das métricas, campos desconhecidos MUST ser rejeitados.

#### Scenario: Configs do PRD
- **WHEN** as duas configs de exemplo da §8 do PRD (`support-agent` e `chronicle-coding-tasks`, esta com o timeout em `run.timeout_s` e `dataset.refs` igual a `["input.fixture"]`), já convertidas de YAML para objetos, são validadas
- **THEN** as duas validações passam, a métrica `helpfulness` preserva os campos `rubric` e `judge`, e a config do Chronicle mantém `dataset.refs`

#### Scenario: Target shell sem comando
- **WHEN** uma config tem `target` igual a `{"kind": "shell", "command": []}`
- **THEN** a validação falha e aponta `target.command`

#### Scenario: Campo de outro tipo de target
- **WHEN** uma config tem `target` com `kind` igual a `shell` e o campo `entrypoint`
- **THEN** a validação falha e nomeia o campo `entrypoint`

#### Scenario: Métricas com nome repetido
- **WHEN** duas métricas da config têm `name` igual a `cost`
- **THEN** a validação falha e nomeia a métrica repetida

#### Scenario: Timeout no target
- **WHEN** uma config tem `target` igual a `{"kind": "shell", "command": ["agent"], "timeout_s": 900}`
- **THEN** a validação falha e nomeia o campo `timeout_s`

#### Scenario: Erro de digitação fora das métricas
- **WHEN** a seção `run` traz o campo `concurency`
- **THEN** a validação falha e nomeia o campo `concurency`

#### Scenario: Config sem refs
- **WHEN** uma config tem `dataset` igual a `{"path": "cases.jsonl"}`
- **THEN** a validação passa, e `dataset.refs` é uma lista vazia

#### Scenario: Ref malformada
- **WHEN** `dataset.refs` contém `input..fixture`, `fixture` ou `id`
- **THEN** a validação falha e aponta `dataset.refs`

#### Scenario: Ref repetida
- **WHEN** `dataset.refs` é `["input.fixture", "input.fixture"]`
- **THEN** a validação falha e nomeia `input.fixture`
