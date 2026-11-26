## ADDED Requirements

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
