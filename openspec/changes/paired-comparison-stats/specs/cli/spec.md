## ADDED Requirements

### Requirement: Comparação de runs pela CLI
A CLI SHALL oferecer o comando `magistrate compare <base> <head>`, em que cada run é o caminho de um `run.json`, um diretório que contém um `run.json`, ou um `run_id` com o arquivo em `.magistrate/runs/<run_id>/run.json`. O comando MUST comparar as duas runs pela spec `stats`, usando a seção `stats` da config passada em `--config` ou, sem ela, os valores padrão. O stdout MUST ter a suíte, os dois `run_id`s e, por métrica, a média na base e na head, o delta, o intervalo de confiança, o `n` pareado, o veredito, o MDE e o método, marcando as métricas críticas; depois, uma linha por métrica `inconclusive` com o MDE e o n necessário, e uma por métrica que não pôde ser comparada, com o motivo (só numa das runs, tipo ou direção diferentes, run sem definições de métrica). Quando o `dataset_hash` difere, o comando MUST avisar que só os casos em comum são pareados. Com `--json`, o stdout MUST ser um único objeto JSON com `suite`, `base_run_id`, `head_run_id`, `dataset_changed`, `stats` (com a seed efetiva) e `metrics`, e nada mais.

O código de saída MUST ser 0 sempre que a comparação é impressa, qualquer que seja o veredito; 1 quando uma run não é encontrada ou não é um `run.json` válido, a config é inválida, ou as runs são de suítes diferentes. Erros de uso continuam terminando com código 2.

#### Scenario: Comparação de duas runs
- **WHEN** o desenvolvedor roda a suíte do `examples/simple-agent` duas vezes e executa `magistrate compare` com os dois `run.json`
- **THEN** o comando termina com código 0 e o stdout tem uma linha por métrica da suíte, com veredito e método

#### Scenario: Saída em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json`
- **THEN** o stdout é um objeto JSON em que cada item de `metrics` tem `name`, `verdict`, `method`, `n`, `delta`, `ci`, `mde` e `required_n`

#### Scenario: Run por run_id
- **WHEN** o desenvolvedor passa o `run_id` de uma run gravada em `.magistrate/runs/`
- **THEN** o comando encontra o `run.json` dessa run

#### Scenario: Suítes diferentes
- **WHEN** as duas runs têm `suite` diferentes
- **THEN** o comando termina com código 1 e a saída de erro nomeia as duas suítes

#### Scenario: Métrica nova na head
- **WHEN** a head tem uma métrica que a base não tem
- **THEN** a métrica aparece sem veredito, com o motivo "not in the base run"
