# target-protocol Specification

## Purpose

Definir como o runner do Magistrate conversa com um target fora do processo, por shell ou por HTTP, com o mesmo payload nos dois transportes e uma regra única para decidir se o caso foi executado, se houve falha de infraestrutura ou se o target violou o protocolo.

## Requirements

### Requirement: Mesmo payload nos dois transportes
O protocolo do target SHALL ter dois transportes, shell e HTTP, e nos dois a mensagem de ida MUST ser um `CaseRequest` e a de volta MUST ser um `CaseOutcome`, codificados em JSON UTF-8, sem envelope adicional (CT-04).

#### Scenario: Corpo HTTP igual ao stdin
- **WHEN** o schema do corpo da requisição e o da resposta de sucesso no OpenAPI do target HTTP são comparados com `case-request.v1.schema.json` e `case-outcome.v1.schema.json`
- **THEN** são os mesmos schemas

### Requirement: Transporte shell
No transporte shell, o target SHALL receber um único `CaseRequest` em JSON no stdin e MUST escrever um único `CaseOutcome` em JSON no stdout, opcionalmente seguido de espaço em branco; qualquer log do target MUST ir para o stderr. Exit code 0 MUST significar que o caso foi executado, mesmo que o agente tenha falhado, o que é registrado em `error`; exit code diferente de 0 MUST significar falha de infraestrutura, elegível a retry (CT-06).

#### Scenario: Caso executado
- **WHEN** o target termina com exit code 0 e o stdout é um `CaseOutcome` válido
- **THEN** a classificação é "executado" e devolve o `CaseOutcome` validado

#### Scenario: Agente falhou, mas o caso foi executado
- **WHEN** o target termina com exit code 0 e o stdout é um `CaseOutcome` com `error` preenchido
- **THEN** a classificação é "executado", e não falha de infraestrutura

#### Scenario: Falha de infraestrutura
- **WHEN** o target termina com exit code 1, qualquer que seja o stdout
- **THEN** a classificação é "falha de infraestrutura", marcada como elegível a retry, e inclui o exit code

#### Scenario: Log no stdout
- **WHEN** o target termina com exit code 0 e o stdout tem uma linha de log antes do JSON do outcome
- **THEN** a classificação é "violação de protocolo", não elegível a retry, com uma mensagem que diz que o stdout deve conter só o `CaseOutcome`

#### Scenario: Stdout vazio
- **WHEN** o target termina com exit code 0 e não escreve nada no stdout
- **THEN** a classificação é "violação de protocolo", não elegível a retry

### Requirement: Transporte HTTP
No transporte HTTP, o target SHALL expor `POST /v1/cases:run`, recebendo um `CaseRequest` no corpo e devolvendo um `CaseOutcome` com status 200, ambos com `Content-Type: application/json`. O contrato MUST estar descrito num documento OpenAPI 3.1 commitado em `schemas/`, gerado a partir dos modelos junto com os JSON Schemas. Status 200 MUST significar caso executado; 408, 429 e qualquer 5xx MUST significar falha de infraestrutura, elegível a retry; qualquer outro status MUST significar violação de protocolo, não elegível a retry.

#### Scenario: OpenAPI válido
- **WHEN** o documento OpenAPI do target HTTP é verificado contra a especificação OpenAPI 3.1
- **THEN** o documento é válido e declara a operação `POST /v1/cases:run`

#### Scenario: Resposta 200
- **WHEN** o target responde 200 com um `CaseOutcome` válido
- **THEN** a classificação é "executado" e devolve o outcome validado

#### Scenario: Resposta 503
- **WHEN** o target responde 503
- **THEN** a classificação é "falha de infraestrutura", elegível a retry, e inclui o status

#### Scenario: Resposta 400
- **WHEN** o target responde 400
- **THEN** a classificação é "violação de protocolo", não elegível a retry, e inclui o status

### Requirement: Outcome inválido é violação de protocolo
Em qualquer transporte, uma resposta de sucesso (exit code 0 ou status 200) cujo corpo não é JSON, não valida como `CaseOutcome` ou tem `schema_version` não suportado MUST ser classificada como violação de protocolo, não elegível a retry, com os erros de validação na mensagem.

#### Scenario: JSON que não é outcome
- **WHEN** o target responde com sucesso e o corpo é `{"usage": {"cost_usd": -1}}`
- **THEN** a classificação é "violação de protocolo" e a mensagem aponta `usage.cost_usd`

#### Scenario: Versão de schema futura
- **WHEN** o target responde com sucesso e o outcome tem `schema_version` igual a `2`
- **THEN** a classificação é "violação de protocolo" e a mensagem nomeia a versão recebida e as suportadas

### Requirement: Outcome pertence ao caso do request
Quando o `CaseOutcome` trouxer `case_id`, ele MUST ser igual ao `case.id` do `CaseRequest` correspondente; caso contrário, a resposta MUST ser classificada como violação de protocolo. Quando `case_id` estiver ausente, o outcome classificado MUST ter `case_id` igual ao `case.id` do request.

#### Scenario: case_id divergente
- **WHEN** o request é para o caso `fizzbuzz-py-001` e o outcome tem `case_id` igual a `fizzbuzz-py-002`
- **THEN** a classificação é "violação de protocolo" e a mensagem nomeia os dois ids

#### Scenario: case_id omitido
- **WHEN** o request é para o caso `fizzbuzz-py-001` e o outcome não tem `case_id`
- **THEN** a classificação é "executado" e o outcome devolvido tem `case_id` igual a `fizzbuzz-py-001`

### Requirement: Documento do protocolo para implementadores
O repositório SHALL ter um documento do protocolo do target, voltado a quem implementa um target em outro repositório, que descreve os dois transportes, os campos de `CaseRequest` e `CaseOutcome`, a tabela de classificação das respostas, a política de campos desconhecidos e de versão, e aponta para os schemas commitados e para exemplos de request e outcome que validam contra eles.

#### Scenario: Exemplos do documento validam
- **WHEN** os exemplos de `CaseRequest` e `CaseOutcome` referenciados pelo documento do protocolo são validados pelos schemas commitados
- **THEN** todos validam
