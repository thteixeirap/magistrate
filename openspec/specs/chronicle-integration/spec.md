# chronicle-integration Specification

## Purpose
Dar ao Chronicle (PRD §7) tudo o que ele precisa para usar o Magistrate como motor de evals sem importar o core: uma suíte de referência no formato dele, um target `fake-chronicle` que fala o protocolo shell, mensagens gravadas para testes de contrato e um guia de integração.
## Requirements
### Requirement: Suíte de referência do Chronicle
O repositório SHALL ter em `examples/chronicle/` uma suíte executável por `magistrate run` que reproduz o formato da integração com o Chronicle (PRD §7.1, §8): target shell, dataset de tarefas de código sobre fixtures com `dataset.refs` igual a `["input.fixture"]`, e as métricas `tests_passed` (`builtin.field`, binária), `reviewer_score` (`builtin.field`, contínua, crítica), `iterations` (`builtin.field`, menor é melhor), `cost`, `latency` e `no_error`. A suíte MUST declarar em `target.modes` os modos `live`, `replay`, `hybrid` e `fake`, e MUST rodar sem rede, sem chave de API e sem o Chronicle instalado.

#### Scenario: Run da suíte de referência
- **WHEN** o desenvolvedor executa `magistrate run -c examples/chronicle/magistrate.yaml`
- **THEN** o comando termina com código 0, o `run.json` tem um resultado por caso do dataset, nenhum `infra_error`, e scores de `tests_passed`, `reviewer_score` e `iterations` em todos os casos sem `outcome.error`

#### Scenario: Fixture entra no hash
- **WHEN** um arquivo dentro de uma fixture referenciada por um caso é alterado
- **THEN** o `dataset_hash` da próxima run muda

### Requirement: Target fake-chronicle
O repositório SHALL ter um target shell `fake-chronicle`, invocado como `python -m fake_chronicle eval-case` a partir de `examples/chronicle/`, que se comporta como o `chronicle eval-case` pedido em CH-1: lê um `CaseRequest` do stdin, escreve um `CaseOutcome` no stdout e logs no stderr, e termina com código 0 quando o caso foi executado, mesmo que a tarefa tenha falhado (registrado em `error`), e com código diferente de 0 em falha de infraestrutura, incluindo stdin que não é um `CaseRequest` válido. O código MUST importar apenas a biblioteca padrão e `magistrate_contracts`. O outcome MUST trazer `case_id`, `usage` com tokens e `cost_usd`, `measurements` com `tests_passed`, `reviewer_score` e `iterations`, e `trace_ref` com `system` `chronicle`, um `id` no formato `task_<...>` e uma `url` da time-travel UI. O resultado MUST ser função determinística do caso, da repetição, do modo e da variante: em `live` e `hybrid` o `reviewer_score` tem um ruído determinístico por (caso, repetição); em `replay` e `fake` não há ruído. O `trace_id` do `TRACEPARENT` recebido, quando presente, MUST aparecer em `output.trace_id`. A variável `FAKE_CHRONICLE_VARIANT` MUST selecionar a variante: `baseline` (padrão) ou `reviewer-regression`, em que o `reviewer_score` cai pelo menos 0,2 em todo caso.

#### Scenario: Caso executado
- **WHEN** o `fake-chronicle` recebe no stdin um `CaseRequest` de um caso do dataset de referência
- **THEN** ele termina com código 0, e o stdout é um único `CaseOutcome` válido com o mesmo `case_id`, as três medições e `trace_ref.system` igual a `chronicle`

#### Scenario: Tarefa que falha
- **WHEN** o caso pede uma tarefa marcada no dataset como impossível
- **THEN** o código de saída é 0 e o outcome tem `error` preenchido e `tests_passed` igual a 0

#### Scenario: Entrada inválida
- **WHEN** o stdin não é um `CaseRequest` válido
- **THEN** o código de saída é diferente de 0 e o stdout fica vazio

#### Scenario: Replay sem ruído
- **WHEN** a mesma suíte é executada duas vezes com `--mode replay` e a variante `baseline`
- **THEN** os scores de todos os casos são iguais nas duas runs, a diferença de `reviewer_score` em `magistrate compare` é 0, nenhuma métrica além de `latency` (tempo de parede, que o replay não fixa) tem veredito `regressed`, e `magistrate compare --fail-on-regression` termina com código 0

#### Scenario: Regressão no Reviewer
- **WHEN** uma run com a variante `baseline` é comparada a uma run com a variante `reviewer-regression`, ambas em `replay`
- **THEN** o veredito de `reviewer_score` é `regressed` e `magistrate compare --fail-on-regression` termina com código 3

#### Scenario: Trace recebido
- **WHEN** o runner executa a suíte de referência
- **THEN** o `output.trace_id` de cada resultado é igual ao `trace_id` do `trace_context` enviado no request daquele par

#### Scenario: Só contratos
- **WHEN** os imports do pacote `fake_chronicle` são inspecionados
- **THEN** nenhum é de `magistrate` (o core) nem de outro pacote fora da biblioteca padrão e de `magistrate_contracts`

### Requirement: Mensagens gravadas para testes de contrato
O repositório SHALL ter em `examples/chronicle/contract/` pares gravados de `CaseRequest` e `CaseOutcome` do `fake-chronicle`, cobrindo pelo menos um caso concluído com `trace_context` e `baseline_trace_ref`, um caso com `error` e um caso em cada modo. Cada mensagem MUST validar contra o modelo e contra o JSON Schema commitado em `schemas/`. Executar o `fake-chronicle` com cada request gravado (e o `TRACEPARENT` do request) MUST produzir exatamente o outcome gravado, comparado como JSON. Os arquivos MUST ser regeráveis por um comando do `Makefile`.

#### Scenario: Gravações válidas
- **WHEN** os testes de contrato rodam
- **THEN** todo request e todo outcome em `examples/chronicle/contract/` valida contra o seu modelo e contra o schema de `schemas/`

#### Scenario: Target diverge da gravação
- **WHEN** o `fake-chronicle` passa a devolver um `reviewer_score` diferente para um request gravado
- **THEN** o teste de contrato falha nomeando o arquivo gravado

### Requirement: Guia de integração com o Chronicle
O repositório SHALL ter `docs/chronicle-integration.md`, em português, voltado a quem implementa a integração do lado do Chronicle, que cobre: os pedidos CH-1 a CH-5 do PRD §7.5; como depender de `magistrate-contracts` por fonte git do uv fixada em tag `contracts-v<versão>`; o que o `chronicle eval-case` precisa fazer (stdin, stdout, stderr, códigos de saída, `TRACEPARENT`, modos, `baseline_trace_ref`, `trace_ref` com a URL da time-travel UI); como validar o adapter contra os schemas publicados; e o workflow de CI que chama a Action do Magistrate. O guia MUST apontar `examples/chronicle/` como implementação de referência, e o README MUST linkar o guia.

#### Scenario: Guia cobre os pedidos
- **WHEN** o guia é lido
- **THEN** ele tem uma seção para cada um de CH-1 a CH-5 e cita a tag `contracts-v0.6.0`
