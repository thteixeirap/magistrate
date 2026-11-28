# run-artifact Specification

## Purpose
TBD - created by archiving change run-artifact-and-reports. Update Purpose after archive.
## Requirements
### Requirement: Gravação imutável do run.json
O sistema SHALL gravar o `run.json` uma única vez, de forma atômica e sem substituir um arquivo existente, e MUST deixá-lo somente leitura (permissão 0444) depois de gravado. A gravação e a leitura do `run.json` MUST passar por um único módulo, usado pelos comandos `run`, `compare` e `report`. A leitura MUST validar o arquivo como `RunArtifact` e falhar com uma mensagem que nomeia o arquivo quando ele não existe, não pode ser lido ou é inválido.

#### Scenario: Arquivo somente leitura
- **WHEN** uma run termina e grava o `run.json`
- **THEN** o arquivo existe com permissão 0444 e o seu conteúdo valida como `RunArtifact`

#### Scenario: Sem substituição
- **WHEN** a gravação é pedida para um caminho que já existe
- **THEN** a gravação falha, o arquivo existente continua com o mesmo conteúdo e nenhum arquivo temporário sobra

#### Scenario: Arquivo inválido
- **WHEN** a leitura recebe um arquivo que não é um `RunArtifact` válido
- **THEN** a leitura falha com um erro que nomeia o arquivo e o número de problemas

### Requirement: Segredos fora do run.json
O `run.json` MUST NOT conter o valor de uma variável de ambiente interpolada na config do target (NFR-05).

#### Scenario: Variável interpolada
- **WHEN** a config do target usa `${MAGISTRATE_TEST_SECRET}` e a run roda com essa variável definida
- **THEN** o valor da variável não aparece em nenhum ponto do texto do `run.json`
