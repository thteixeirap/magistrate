## ADDED Requirements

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
