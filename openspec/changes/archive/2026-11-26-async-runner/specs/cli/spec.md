## ADDED Requirements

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
