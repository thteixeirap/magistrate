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
