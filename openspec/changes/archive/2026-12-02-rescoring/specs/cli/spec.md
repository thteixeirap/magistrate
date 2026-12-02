## ADDED Requirements

### Requirement: Rescore pela CLI
A CLI SHALL oferecer o comando `magistrate rescore <run>`, em que `<run>` é o caminho de um `run.json`, um diretório que contém um `run.json` ou um `run_id` em `.magistrate/runs/`. Ele lê a suíte de `--config` (padrão `magistrate.yaml`), repontua a run e grava a run derivada em `--out` (padrão `.magistrate/runs/<run_id>/run.json`). `--metrics` MUST aceitar nomes de métricas da config, separados por vírgula ou com a opção repetida; um nome que não está na config é erro de uso. `--judge-mode` MUST sobrepor o modo dos juízes como no `magistrate run`. Um `--out` que já existe MUST ser recusado antes de pontuar. O stdout MUST ter um resumo com o `run_id`, o caminho do `run.json`, o `derived_from`, o número de resultados, as métricas repontuadas e, por métrica, a média, o `n` e o número de erros de scoring; com `--json`, um único objeto JSON com esses campos (`rescored` com os nomes das métricas repontuadas). A saída de erro MUST avisar as métricas com erros de scoring, como no `magistrate run`.

O código de saída MUST ser 0 quando a run derivada é gravada, mesmo com erros de scoring; 1 quando a run de origem não é encontrada ou é inválida, a config ou o dataset é inválido, uma métrica é inválida, a suíte ou o dataset não batem com a origem, ou o `--out` já existe; 2 em erro de uso.

#### Scenario: Rescore concluído
- **WHEN** o desenvolvedor executa `magistrate rescore <run_id> --metrics exact --out out/rescored.json`
- **THEN** o comando termina com código 0, `out/rescored.json` valida como `RunArtifact` com `derived_from` igual a `<run_id>`, e o stdout mostra o `run_id` novo e a média de `exact`

#### Scenario: Resumo em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json` e outro `--out`
- **THEN** o stdout é um objeto JSON com `run_id`, `run_path`, `derived_from`, `results`, `rescored` e `metrics`

#### Scenario: Métrica desconhecida
- **WHEN** o desenvolvedor passa `--metrics nao_existe`
- **THEN** o comando termina com código 2, a saída de erro lista as métricas da config, e nenhum `run.json` é gravado

#### Scenario: Dataset mudado
- **WHEN** o dataset da config não tem o `dataset_hash` da run de origem
- **THEN** o comando termina com código 1 e nenhum `run.json` é gravado

#### Scenario: Saída já existe
- **WHEN** o arquivo de `--out` já existe
- **THEN** o comando termina com código 1 e o arquivo existente não é alterado
