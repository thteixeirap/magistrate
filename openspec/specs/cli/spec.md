# cli Specification

## Purpose

Oferecer o ponto de entrada `magistrate` na linha de comando, a única porta de entrada do sistema tanto localmente quanto no CI, sobre a qual os subcomandos das próximas changes são adicionados.

## Requirements

### Requirement: Comando magistrate disponível no ambiente
A instalação do core SHALL disponibilizar um executável `magistrate` no ambiente do workspace.

#### Scenario: Ajuda pela CLI
- **WHEN** o desenvolvedor executa `uv run magistrate --help` depois de sincronizar o workspace
- **THEN** o comando termina com código de saída 0 e imprime o nome do programa, uma descrição de uma linha e a lista de opções globais

#### Scenario: Sem argumentos
- **WHEN** o desenvolvedor executa `magistrate` sem argumentos
- **THEN** a CLI imprime a mesma ajuda de `--help`, sem executar nenhuma ação

### Requirement: Versão pela CLI
A CLI SHALL oferecer a opção `--version`, que imprime a versão do core e a versão de `magistrate-contracts` instaladas e termina com código de saída 0.

#### Scenario: Consulta de versão
- **WHEN** o desenvolvedor executa `magistrate --version`
- **THEN** a saída contém a versão de `magistrate` e a versão de `magistrate-contracts`, iguais às dos metadados das distribuições

### Requirement: Erro de uso com código dedicado
A CLI SHALL terminar com código de saída 2 e uma mensagem de erro na saída de erro quando receber uma opção ou um comando desconhecido, distinguindo erro de uso de falha de execução.

#### Scenario: Opção desconhecida
- **WHEN** o desenvolvedor executa `magistrate --nao-existe`
- **THEN** a CLI termina com código de saída 2 e a saída de erro menciona a opção desconhecida

### Requirement: Validação do dataset pela CLI
A CLI SHALL oferecer o comando `magistrate dataset validate`, que lê a config da suíte (por padrão `magistrate.yaml` no diretório atual, ou o arquivo passado em `--config`), carrega o dataset com as mesmas regras do runner, e imprime o nome da suíte, o caminho do dataset, o número de casos, o número de arquivos referenciados e o `dataset_hash`. Com `--json`, a saída MUST ser um único objeto JSON com esses campos, e nada mais no stdout. Quando a config ou o dataset tem erros, o comando MUST imprimir todos os erros na saída de erro, cada um com a sua localização, e terminar com código de saída 1. Erros de uso continuam terminando com código 2.

#### Scenario: Dataset válido
- **WHEN** o desenvolvedor executa `magistrate dataset validate --config suite/magistrate.yaml`, numa suíte com dataset válido
- **THEN** o comando termina com código 0 e imprime o número de casos e um `dataset_hash` no formato `sha256:`

#### Scenario: Saída em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json`
- **THEN** o stdout é um objeto JSON com `suite`, `dataset_path`, `cases`, `refs` e `dataset_hash`, e o hash é igual ao da saída sem `--json`

#### Scenario: Dataset inválido
- **WHEN** o dataset tem um `id` repetido e uma linha com JSON malformado
- **THEN** o comando termina com código 1, e a saída de erro mostra os dois erros com as suas linhas

#### Scenario: Config ausente
- **WHEN** o desenvolvedor executa `magistrate dataset validate` num diretório sem `magistrate.yaml`
- **THEN** o comando termina com código 1, e a saída de erro mostra o caminho procurado

### Requirement: Execução da suíte pela CLI
A CLI SHALL oferecer o comando `magistrate run`, que lê a config da suíte (por padrão `magistrate.yaml` no diretório atual, ou o arquivo passado em `--config`), carrega o dataset com as mesmas regras de `magistrate dataset validate`, executa todos os casos pelo runner e grava o `run.json` em `--out` (por padrão `.magistrate/runs/<run_id>/run.json`, relativo ao diretório atual), criando os diretórios que faltarem. Um `--out` que já existe MUST ser recusado antes de executar qualquer caso. O progresso e os avisos MUST ir para a saída de erro; ao final, o stdout MUST ter um resumo com o `run_id`, o caminho do `run.json`, o número de resultados, quantos tiveram erro de infraestrutura, quantos tiveram erro do agente, o custo total reportado e a duração. Com `--json`, o stdout MUST ser um único objeto JSON com esses campos, e nada mais. Quando a config declara `run.max_cost_usd`, a CLI MUST avisar na saída de erro que o orçamento ainda não é aplicado.

O código de saída MUST ser 0 quando a run termina e o `run.json` é gravado, mesmo com erros por caso; 1 quando a config ou o dataset é inválido, o target não pode ser preparado (comando, módulo ou função inexistente, variável de ambiente ausente) ou o `--out` já existe, imprimindo todos os erros na saída de erro; 130 quando a execução é interrompida com Ctrl-C, sem gravar `run.json`. Erros de uso continuam terminando com código 2.

#### Scenario: Run concluída
- **WHEN** o desenvolvedor executa `magistrate run --config examples/simple-agent/magistrate.shell.yaml --out out/run.json`
- **THEN** o comando termina com código 0, `out/run.json` valida como `RunArtifact` com 50 casos, e o stdout mostra o `run_id` igual ao do arquivo

#### Scenario: Resumo em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json` e outro `--out`
- **THEN** o stdout é um objeto JSON com `run_id`, `run_path`, `results`, `infra_errors`, `agent_errors`, `cost_usd` e `duration_s`

#### Scenario: Run com casos falhos
- **WHEN** o target falha por infraestrutura em todas as tentativas num dos casos
- **THEN** o comando termina com código 0, o `run.json` é gravado, e o resumo conta 1 erro de infraestrutura

#### Scenario: Target indisponível
- **WHEN** a config aponta `target.entrypoint` para `simple_agent.nao_existe:run`
- **THEN** o comando termina com código 1 antes de executar qualquer caso, a saída de erro nomeia o entrypoint, e nenhum `run.json` é gravado

#### Scenario: Saída já existe
- **WHEN** o arquivo de `--out` já existe
- **THEN** o comando termina com código 1 sem executar nenhum caso, e o arquivo existente não é alterado

#### Scenario: Orçamento declarado
- **WHEN** a config declara `run.max_cost_usd: 5`
- **THEN** a saída de erro avisa que `max_cost_usd` ainda não é aplicado, e a run segue normalmente
