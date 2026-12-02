## MODIFIED Requirements

### Requirement: Workspace instalável com um comando
O repositório SHALL ser um workspace com um único arquivo de lock, cujos membros são `magistrate-contracts` (pacote de import `magistrate_contracts`), `magistrate` (pacote de import `magistrate`) e `magistrate-api` (pacote de import `magistrate_api`, em `apps/api`). Um único comando de sincronização, a partir de um clone limpo e com o lock congelado, MUST instalar todos os membros em modo editável num mesmo ambiente.

#### Scenario: Clone limpo
- **WHEN** o desenvolvedor executa a sincronização do workspace com o lock congelado num clone recém-criado
- **THEN** o comando termina com código de saída 0 e os pacotes `magistrate`, `magistrate_contracts` e `magistrate_api` são importáveis no ambiente criado

#### Scenario: Lock desatualizado
- **WHEN** um `pyproject.toml` de algum membro muda sem que o lock seja regenerado
- **THEN** a sincronização com o lock congelado falha e informa que o lock está desatualizado

## ADDED Requirements

### Requirement: Core independente da API
Os pacotes `magistrate` e `magistrate_contracts` MUST NOT importar `magistrate_api`, e as distribuições `magistrate` e `magistrate-contracts` MUST NOT declarar dependência de banco de dados ou de servidor HTTP (`sqlalchemy`, `alembic`, `psycopg`, `fastapi`, `uvicorn`), para que a CLI e a GitHub Action não as instalem. `magistrate-api` MAY depender do core e dos contratos.

#### Scenario: Core importando a API
- **WHEN** um módulo de `magistrate` passa a importar `magistrate_api`
- **THEN** o teste de fronteiras falha e aponta o arquivo e o import proibido

#### Scenario: Dependência de banco no core
- **WHEN** a distribuição `magistrate` passa a declarar `sqlalchemy`
- **THEN** o teste de fronteiras falha e nomeia a dependência
