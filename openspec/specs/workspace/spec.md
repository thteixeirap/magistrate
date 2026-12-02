# workspace Specification

## Purpose

Garantir que o repositório do Magistrate seja um workspace único e reprodutível, em que o pacote de contratos é separado do core e as fronteiras de dependência com o core e com o Chronicle são verificadas automaticamente.
## Requirements
### Requirement: Workspace instalável com um comando
O repositório SHALL ser um workspace com um único arquivo de lock, cujos membros são `magistrate-contracts` (pacote de import `magistrate_contracts`), `magistrate` (pacote de import `magistrate`) e `magistrate-api` (pacote de import `magistrate_api`, em `apps/api`). Um único comando de sincronização, a partir de um clone limpo e com o lock congelado, MUST instalar todos os membros em modo editável num mesmo ambiente.

#### Scenario: Clone limpo
- **WHEN** o desenvolvedor executa a sincronização do workspace com o lock congelado num clone recém-criado
- **THEN** o comando termina com código de saída 0 e os pacotes `magistrate`, `magistrate_contracts` e `magistrate_api` são importáveis no ambiente criado

#### Scenario: Lock desatualizado
- **WHEN** um `pyproject.toml` de algum membro muda sem que o lock seja regenerado
- **THEN** a sincronização com o lock congelado falha e informa que o lock está desatualizado

### Requirement: Versão exposta por cada pacote
Cada pacote do workspace SHALL expor a sua versão em tempo de execução, igual à versão declarada nos metadados da sua distribuição.

#### Scenario: Versão consistente
- **WHEN** um teste importa `magistrate` e `magistrate_contracts` e lê a versão de cada um
- **THEN** cada versão é igual à versão registrada nos metadados da distribuição correspondente

### Requirement: Contratos independentes do core
O pacote `magistrate_contracts` MUST NOT importar o pacote `magistrate` nem qualquer outro membro do workspace. A distribuição `magistrate-contracts` MUST declarar apenas dependências da lista permitida, que é exatamente `pydantic` (CT-01). O core MAY depender de `magistrate-contracts`.

#### Scenario: Contratos importando o core
- **WHEN** um módulo de `magistrate_contracts` passa a importar `magistrate`
- **THEN** o teste de fronteiras falha e aponta o arquivo e o import proibido

#### Scenario: Dependência pesada nos contratos
- **WHEN** a distribuição `magistrate-contracts` passa a declarar uma dependência fora da lista permitida
- **THEN** o teste de fronteiras falha e nomeia a dependência

#### Scenario: Pydantic permitido
- **WHEN** a distribuição `magistrate-contracts` declara `pydantic` como dependência
- **THEN** o teste de fronteiras passa

### Requirement: Nenhuma dependência do Chronicle
Nenhum pacote do workspace MUST importar módulos do Chronicle (`chronicle` ou `chronicle_*`) nem declarar uma distribuição do Chronicle como dependência.

#### Scenario: Import do Chronicle
- **WHEN** qualquer módulo do workspace importa um módulo cujo nome começa com `chronicle`
- **THEN** o teste de fronteiras falha e aponta o arquivo e o import proibido

### Requirement: Contratos instaláveis sozinhos
A distribuição `magistrate-contracts` SHALL ser construível e instalável isoladamente, a partir do seu subdiretório, num ambiente que não contém o core, para que outro repositório possa depender só dela por fonte git.

#### Scenario: Instalação isolada
- **WHEN** o wheel de `magistrate-contracts` é construído e instalado num ambiente virtual limpo, sem o core
- **THEN** `magistrate_contracts` é importável e o pacote `magistrate` não está instalado

### Requirement: Core independente da API
Os pacotes `magistrate` e `magistrate_contracts` MUST NOT importar `magistrate_api`, e as distribuições `magistrate` e `magistrate-contracts` MUST NOT declarar dependência de banco de dados ou de servidor HTTP (`sqlalchemy`, `alembic`, `psycopg`, `fastapi`, `uvicorn`), para que a CLI e a GitHub Action não as instalem. `magistrate-api` MAY depender do core e dos contratos.

#### Scenario: Core importando a API
- **WHEN** um módulo de `magistrate` passa a importar `magistrate_api`
- **THEN** o teste de fronteiras falha e aponta o arquivo e o import proibido

#### Scenario: Dependência de banco no core
- **WHEN** a distribuição `magistrate` passa a declarar `sqlalchemy`
- **THEN** o teste de fronteiras falha e nomeia a dependência
