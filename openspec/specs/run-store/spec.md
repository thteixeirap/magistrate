# run-store Specification

## Purpose
Persistir as runs em Postgres como uma projeção consultável e reconstruível a partir dos artefatos `run.json`, que continuam sendo a fonte da verdade (RPT-04).
## Requirements
### Requirement: Projeção das runs no banco
O sistema SHALL projetar cada `run.json` num banco relacional (Postgres em produção) com as tabelas `suites`, `dataset_versions`, `runs`, `case_results` e `comparisons` (PRD §8). Cada run MUST gerar: uma linha em `runs` com `run_id`, suíte, `created_at`, modo, git (commit, branch, PR), `config_hash`, `dataset_hash`, `target_version`, `contracts_version`, `derived_from`, `baseline_run_id`, totais, a definição das métricas, os agregados e o SHA-256 do arquivo do artefato; uma linha em `case_results` por caso e repetição, com status (`ok`, erro do agente ou o tipo do erro de infraestrutura), scores, latência, custo, `cached` e o `trace_ref` (sistema, id e url); e a suíte e o par (suíte, `dataset_hash`) em `suites` e `dataset_versions`. O conteúdo projetado MUST depender só dos artefatos: nenhuma coluna guarda o horário da ingestão.

#### Scenario: Run projetada
- **WHEN** um `run.json` de 3 casos e 2 repetições é projetado
- **THEN** `runs` tem uma linha com o `run_id`, a suíte e os totais da run, e `case_results` tem 6 linhas com os scores e o `trace_ref` de cada par

#### Scenario: Versão de dataset
- **WHEN** duas runs da mesma suíte com `dataset_hash` diferentes são projetadas
- **THEN** `dataset_versions` tem duas linhas para a suíte, e `first_seen_at` de cada uma é o menor `created_at` das runs com aquele hash

### Requirement: Run imutável na projeção
Projetar uma run cujo `run_id` já está no banco com o mesmo conteúdo SHALL ser uma operação sem efeito. Com conteúdo diferente, a projeção MUST recusar a run e informar o conflito, sem alterar a linha existente.

#### Scenario: Mesma run duas vezes
- **WHEN** o mesmo `run.json` é projetado duas vezes
- **THEN** o banco tem uma única linha para o `run_id` e o conteúdo não muda

#### Scenario: Conteúdo diferente
- **WHEN** um artefato com um `run_id` já projetado, mas com outro conteúdo, é projetado
- **THEN** a projeção é recusada com um erro de conflito que nomeia o `run_id`, e a linha existente continua igual

### Requirement: Reconstrução do zero a partir dos artefatos
O sistema SHALL reconstruir a projeção inteira a partir de um diretório de artefatos: apagar todas as linhas da projeção, inclusive o cache de comparações, e projetar cada `run.json` encontrado, em ordem de `run_id`. O resultado MUST ser igual, linha a linha, ao de projetar as mesmas runs incrementalmente, em qualquer ordem. Um arquivo inválido MUST ser informado e pulado, e a reconstrução MUST terminar com falha quando houver arquivos pulados.

#### Scenario: Critério de pronto
- **WHEN** runs são projetadas uma a uma (pela API e pela sincronização), o banco é apagado e reconstruído do diretório de artefatos
- **THEN** o conteúdo de `suites`, `dataset_versions`, `runs` e `case_results` é idêntico ao de antes

#### Scenario: Artefato inválido
- **WHEN** o diretório tem um `run.json` que não é um `RunArtifact` válido
- **THEN** a reconstrução projeta os demais, nomeia o arquivo inválido e termina com código 1

### Requirement: CLI da projeção
O pacote da API SHALL oferecer a CLI `magistrate-api` com os comandos `migrate` (aplica as migrações do schema até a última), `sync` (projeta as runs do diretório de artefatos que ainda não estão no banco), `rebuild` (reconstrução do zero) e `serve` (sobe a API HTTP). A URL do banco MUST vir de `--database-url` ou da variável `MAGISTRATE_DATABASE_URL`, e o diretório de artefatos de `--artifacts` ou de `MAGISTRATE_ARTIFACTS_DIR`, com padrão `.magistrate/runs`. A URL do banco MUST NOT aparecer com a senha em nenhuma saída. `sync` e `rebuild` MUST imprimir quantas runs foram projetadas, puladas e recusadas, e terminar com código 1 quando houver arquivo inválido ou conflito; sem URL do banco, os comandos MUST terminar com código 2.

#### Scenario: Sync incremental
- **WHEN** o banco tem 2 runs e o diretório de artefatos tem 3
- **THEN** `magistrate-api sync` projeta só a run que faltava e informa 1 projetada e 2 já presentes

#### Scenario: Senha mascarada
- **WHEN** a conexão com `postgresql://user:secret@host/db` falha
- **THEN** a mensagem de erro não contém `secret`

#### Scenario: Sem banco configurado
- **WHEN** `magistrate-api sync` roda sem `--database-url` e sem `MAGISTRATE_DATABASE_URL`
- **THEN** o comando termina com código 2 e diz como configurar a URL
