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

### Requirement: Store de eventos do fake-chronicle
Quando a variável `FAKE_CHRONICLE_STORE` está definida, o `fake-chronicle` SHALL gravar, para cada caso executado, o arquivo `<store>/<task_id>.json` (caminho relativo ao diretório corrente, criado se não existir) com o `task_id`, o `case_id`, o `input` do caso, o `output`, o status (`completed` ou `failed`) e a lista ordenada dos eventos da tarefa no formato do Chronicle (`seq`, `type` e `payload`), derivados de forma determinística das mesmas grandezas do outcome (iterações, chamadas de LLM, execução dos testes e conclusão ou falha). Sem a variável, nada é gravado, e o outcome MUST ser o mesmo com e sem a variável.

#### Scenario: Eventos gravados
- **WHEN** o `fake-chronicle` executa um caso com `FAKE_CHRONICLE_STORE` definido
- **THEN** existe `<store>/<task_id>.json` com o `task_id` do `trace_ref` do outcome e um evento de chamada de LLM por iteração

#### Scenario: Outcome inalterado
- **WHEN** o mesmo request é executado com e sem `FAKE_CHRONICLE_STORE`
- **THEN** os dois outcomes são iguais

### Requirement: Plugins de referência do Chronicle
O repositório SHALL ter, no pacote `fake_chronicle`, um resolver de trajetória e um importador de referência, registrados por entry point com o `kind` `example.chronicle` por um pacote instalável em `examples/chronicle/`, que só importam a biblioteca padrão, `pydantic` e `magistrate_contracts`. Os dois MUST aceitar o parâmetro `store` (obrigatório, relativo ao diretório raiz). O resolver MUST transformar os eventos gravados de uma tarefa em passos de `Trajectory`. O importador MUST devolver uma `RecordedExecution` por tarefa gravada, com o `trace_ref` da tarefa, o `input` do caso e o `output`, filtrando pelo parâmetro opcional `status` (`completed` ou `failed`). O repositório MUST ter a suíte `examples/chronicle/magistrate.trajectory.yaml`, com o resolver `example.chronicle` para o sistema `chronicle` e um juiz de trajetória em modo `fake`, executável sem rede e sem chave de API.

#### Scenario: Juiz de trajetória sobre eventos do Chronicle
- **WHEN** o desenvolvedor executa `magistrate run -c magistrate.trajectory.yaml` em `examples/chronicle/` e depois `magistrate rescore` da run com a mesma config
- **THEN** as duas runs têm o score do juiz de trajetória em todos os pares, sem erro de score, e o rescore não executa o target

#### Scenario: Tarefa que falhou vira caso de regressão
- **WHEN** o desenvolvedor importa com `example.chronicle` e `status=failed` depois dessa run
- **THEN** o dataset de destino tem um caso para a tarefa impossível, com `metadata.imported_from.system` igual a `chronicle`, e uma suíte que aponta para ele carrega sem erro

#### Scenario: Só contratos nos plugins
- **WHEN** os imports do pacote `fake_chronicle` são inspecionados
- **THEN** nenhum é de `magistrate` (o core)
