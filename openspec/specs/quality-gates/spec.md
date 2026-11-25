# quality-gates Specification

## Purpose

Garantir desde o primeiro commit que todo código do Magistrate passe por formatação, lint, checagem de tipos estrita, testes, cobertura mínima e empacotamento, localmente e no CI, com as mesmas convenções do Chronicle.

## Requirements

### Requirement: Comando único de verificação local
O repositório SHALL oferecer um comando (`make check`) que executa, em sequência, verificação de formatação, lint, checagem de tipos em modo estrito e testes com cobertura, parando na primeira etapa que falhar e terminando com código de saída diferente de 0. A verificação MUST rodar sem Docker, sem rede e sem chaves de API.

#### Scenario: Código limpo
- **WHEN** o desenvolvedor executa `make check` num repositório sem violações
- **THEN** todas as etapas passam e o comando termina com código de saída 0

#### Scenario: Erro de tipo
- **WHEN** um módulo do workspace contém uma função sem anotação de tipo de retorno
- **THEN** `make check` falha na etapa de checagem de tipos e aponta o arquivo e a linha

#### Scenario: Código fora do formato
- **WHEN** um arquivo Python não segue a formatação padrão do projeto
- **THEN** `make check` falha na etapa de formatação, e `make fmt` corrige o arquivo

### Requirement: Cobertura mínima do core
A etapa de testes SHALL medir a cobertura de linhas e ramos dos pacotes `magistrate` e `magistrate_contracts` e MUST falhar quando a cobertura total ficar abaixo de 85% (NFR-07).

#### Scenario: Cobertura abaixo do mínimo
- **WHEN** código novo no core reduz a cobertura total do pacote para menos de 85%
- **THEN** a etapa de testes falha e informa a cobertura medida e o mínimo exigido

#### Scenario: Contratos entram na medição
- **WHEN** a etapa de testes termina
- **THEN** o relatório de cobertura lista os módulos de `magistrate_contracts` junto com os de `magistrate`

### Requirement: Testes nunca chamam LLM real
A suíte de testes padrão MUST NOT depender de rede nem de chaves de API de providers de LLM, e MUST passar num ambiente sem nenhuma dessas variáveis definida.

#### Scenario: Ambiente sem chaves
- **WHEN** os testes são executados sem nenhuma variável de ambiente de chave de API definida
- **THEN** todos os testes passam

### Requirement: Hooks de pre-commit
O repositório SHALL oferecer hooks de pre-commit que executem formatação e lint nos arquivos alterados e que bloqueiem a inclusão de arquivos `.env` (exceto `.env.example`) e de chaves privadas.

#### Scenario: Tentativa de commitar segredo
- **WHEN** o desenvolvedor tenta commitar um arquivo contendo uma chave privada
- **THEN** o hook de pre-commit bloqueia o commit e informa o motivo

#### Scenario: Tentativa de commitar .env
- **WHEN** o desenvolvedor força a inclusão de um arquivo `.env` no índice e tenta commitar
- **THEN** o hook bloqueia o commit e explica que só `.env.example` pode ser versionado

### Requirement: Pipeline de CI obrigatório
O repositório SHALL ter um pipeline de CI executado em todo push e pull request para a branch principal, com um job que roda a mesma verificação de `make check` e um job que constrói as distribuições e instala `magistrate-contracts` isoladamente. Uma falha em qualquer job MUST marcar o pipeline como falho. O pipeline MUST NOT precisar de secrets.

#### Scenario: Pull request com teste quebrado
- **WHEN** um pull request introduz um teste que falha
- **THEN** o job de verificação falha e o pull request aparece com status de falha

#### Scenario: Contratos que não instalam sozinhos
- **WHEN** um pull request faz `magistrate-contracts` depender do core
- **THEN** o job de empacotamento ou o teste de fronteiras falha

#### Scenario: Pull request saudável
- **WHEN** um pull request passa em todas as verificações
- **THEN** todos os jobs terminam com sucesso
