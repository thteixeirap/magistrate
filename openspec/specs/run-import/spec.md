# run-import Specification

## Purpose
Transformar execuções gravadas num sistema externo em casos de regressão do dataset (DS-07), por plugins importadores registrados por entry point, preservando a origem de cada caso.
## Requirements
### Requirement: Importadores por entry point
O sistema SHALL descobrir importadores pelos entry points do grupo `magistrate.importers`, com o nome do entry point como `kind`, e SHALL oferecer o importador embutido `builtin.jsonl`. As regras de descoberta MUST ser as mesmas dos resolvers de trajetória: prefixo `builtin.` reservado, carga só quando o `kind` é usado, e erro que nomeia o `kind` quando ele é desconhecido, está em conflito ou não carrega. Um parâmetro recusado pelo plugin MUST ser um erro que nomeia o parâmetro.

#### Scenario: Importador de plugin
- **WHEN** um pacote instalado registra `example.chronicle` no grupo `magistrate.importers`
- **THEN** `magistrate dataset import example.chronicle ...` usa esse importador

#### Scenario: Importador desconhecido
- **WHEN** o desenvolvedor pede o importador `nao.existe`
- **THEN** a importação falha com uma mensagem que nomeia `nao.existe`

### Requirement: Importador JSONL
O importador `builtin.jsonl` SHALL aceitar o parâmetro `path` (obrigatório, relativo ao diretório corrente) e ler um arquivo JSONL com uma `RecordedExecution` por linha, ignorando linhas em branco. Uma linha inválida MUST falhar a importação com o arquivo, o número da linha e o campo.

#### Scenario: Arquivo de execuções
- **WHEN** o arquivo tem duas linhas com `RecordedExecution`s válidas
- **THEN** o importador devolve as duas, na ordem do arquivo

#### Scenario: Linha inválida
- **WHEN** a segunda linha não tem `trace_ref`
- **THEN** a importação falha nomeando o arquivo, a linha 2 e `trace_ref`

### Requirement: Execução vira caso de regressão
Cada `RecordedExecution` SHALL virar um caso de dataset com: `id` igual ao `case_id` da execução, ou, sem ele, derivado de `<system>-<id>` do `trace_ref` (minúsculas, caracteres fora de `[a-z0-9._:-]` trocados por `-`, até 128 caracteres); `input` igual ao da execução; `expected` igual ao da execução ou, com a opção de usar o output e sem `expected` na execução, igual ao `output`; `tags` com as da execução, as pedidas na importação e `imported`, sem repetição e nessa ordem; `metadata` com a da execução e `imported_from` igual ao `trace_ref` de origem, que prevalece sobre um `imported_from` da execução. Duas execuções do mesmo lote que geram o mesmo `id` MUST falhar a importação antes de escrever qualquer coisa. Um caso que não valida pelo contrato `Case` MUST falhar a importação nomeando a execução, e um item devolvido pelo importador que não é uma `RecordedExecution` válida MUST falhar a importação com a posição do item e o campo.

#### Scenario: Id derivado do trace_ref
- **WHEN** a execução sem `case_id` tem `trace_ref` `{"system": "Chronicle", "id": "task_01/ABC"}`
- **THEN** o caso tem `id` `chronicle-task_01-abc`

#### Scenario: Origem registrada
- **WHEN** uma execução com `trace_ref` `{"system": "chronicle", "id": "task_01", "url": "http://localhost:3000/tasks/task_01"}` é importada
- **THEN** o caso tem a tag `imported` e `metadata.imported_from` igual a esse `trace_ref`

#### Scenario: Output como referência
- **WHEN** a execução sem `expected` é importada com a opção de usar o output
- **THEN** o `expected` do caso é o `output` da execução

#### Scenario: Ids repetidos no lote
- **WHEN** duas execuções do lote têm o mesmo `case_id`
- **THEN** a importação falha nomeando o id e o arquivo de destino não muda

### Requirement: Escrita no dataset
Os casos importados SHALL ser anexados ao arquivo JSONL de destino, um por linha, em JSON compacto, criando o arquivo (e os diretórios) quando ele não existe. O destino MUST ter extensão `.jsonl`. Quando o arquivo existe, ele MUST ser lido como dataset antes de qualquer escrita, e um arquivo inválido MUST falhar a importação sem alterá-lo. Um caso cujo `id` já está no arquivo e que foi importado da mesma execução (mesmo `system` e `id` em `metadata.imported_from`) MUST ser pulado e contado, de modo que repetir a mesma importação não altera o arquivo; o mesmo `id` com outra origem (outra execução ou um caso sem `imported_from`) MUST falhar a importação, nomeando o id, sem alterar o arquivo. A escrita MUST manter o modo do arquivo existente (ou o padrão da umask, num arquivo novo). O arquivo resultante MUST carregar como dataset válido.

#### Scenario: Importação repetida
- **WHEN** a mesma importação é executada duas vezes
- **THEN** a segunda não altera o arquivo e informa que todos os casos foram pulados

#### Scenario: Mesmo id de outra execução
- **WHEN** o arquivo já tem o caso `sys-run-1` importado de `{"system": "sys", "id": "run/1"}` e uma nova importação deriva o mesmo id de `{"system": "sys", "id": "run-1"}`
- **THEN** a importação falha nomeando `sys-run-1` e o arquivo não muda

#### Scenario: Destino YAML
- **WHEN** o destino é `datasets/regressoes.yaml`
- **THEN** a importação falha dizendo que só JSONL é aceito

#### Scenario: Dataset carregável
- **WHEN** uma importação anexa casos a um dataset JSONL existente
- **THEN** uma suíte que aponta para esse arquivo carrega com os casos antigos e os novos
