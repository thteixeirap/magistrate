## ADDED Requirements

### Requirement: Versionamento do dataset pela CLI
A CLI SHALL oferecer os comandos `magistrate dataset add [PATHS...]`, `magistrate dataset push` e `magistrate dataset pull`, que leem a suíte de `--config` (padrão `magistrate.yaml`) e versionam, enviam e trazem o dataset com o DVC, como descrito na capability `dataset-versioning`. `push` e `pull` MUST aceitar `--remote` (ou `-r`) com o nome de um remote do DVC. A saída do `dvc` MUST ir para a saída de erro; o stdout MUST ter um resumo com o caminho do dataset e o `dataset_hash` (e, no `add`, os arquivos `.dvc` a commitar). Com `--json`, o stdout MUST ser um único objeto JSON com esses campos, e nada mais. O código de saída MUST ser 0 em sucesso; 1 quando a config ou o dataset é inválido, o dataset não está versionado, o `dvc` não está instalado ou termina com erro; 2 em erro de uso.

#### Scenario: Add
- **WHEN** o desenvolvedor executa `magistrate dataset add --config suite/magistrate.yaml` numa suíte válida
- **THEN** o comando termina com código 0, e o stdout mostra o `dataset_hash` e o arquivo `.dvc` do dataset

#### Scenario: Push com remote
- **WHEN** o desenvolvedor executa `magistrate dataset push -r backup`
- **THEN** o `dvc push` é chamado com o remote `backup` e o caminho do dataset, e o comando termina com código 0

#### Scenario: Pull em JSON
- **WHEN** o desenvolvedor executa `magistrate dataset pull --json`
- **THEN** o stdout é um objeto JSON com `dataset_path`, `cases` e `dataset_hash`

#### Scenario: DVC ausente
- **WHEN** o `dvc` não está no `PATH`
- **THEN** `magistrate dataset push` termina com código 1 e a saída de erro diz como instalar o DVC

### Requirement: Diff de datasets pela CLI
A CLI SHALL oferecer o comando `magistrate dataset diff`, em duas formas: `magistrate dataset diff OLD NEW`, que compara dois arquivos de dataset sem usar o DVC, e `magistrate dataset diff --rev REV`, que compara o dataset da suíte de `--config` na revisão `REV` do git com o do workspace. Passar os dois arquivos junto com `--rev`, ou nenhum dos dois, MUST ser erro de uso. O stdout MUST listar os casos adicionados, os removidos e os alterados (com os campos alterados) e o número de casos iguais; com `--json`, um único objeto JSON com `added`, `removed`, `changed` (cada item com `id` e `fields`) e `unchanged`. O código de saída MUST ser 0 quando o diff é calculado, com ou sem diferenças; 1 quando um lado é inválido ou não pode ser obtido; 2 em erro de uso.

#### Scenario: Dois arquivos
- **WHEN** o desenvolvedor executa `magistrate dataset diff old.jsonl new.yaml`, e `new.yaml` altera um caso e acrescenta outro
- **THEN** o comando termina com código 0 e o stdout mostra 1 caso adicionado e 1 alterado, com os campos alterados

#### Scenario: Revisão
- **WHEN** o desenvolvedor executa `magistrate dataset diff --rev main --json`
- **THEN** o stdout é um objeto JSON com `added`, `removed`, `changed` e `unchanged`

#### Scenario: Formas misturadas
- **WHEN** o desenvolvedor executa `magistrate dataset diff a.jsonl b.jsonl --rev main`
- **THEN** o comando termina com código 2

### Requirement: Seleção de casos pela CLI
`magistrate run`, `magistrate rescore` e `magistrate dataset validate` SHALL aceitar `--tag` (repetível) para filtrar os casos por tag antes da amostragem da config, como descrito na capability `datasets`. `magistrate dataset validate` MUST mostrar, além do número de casos selecionados, o número total de casos do dataset (`total_cases` no `--json`). Um filtro que não deixa nenhum caso MUST terminar com código 1. No `rescore`, o recorte MUST ser o mesmo da run de origem para o `dataset_hash` bater.

#### Scenario: Run com tag
- **WHEN** o desenvolvedor executa `magistrate run --tag refund` numa suíte com 12 casos `refund` entre 50
- **THEN** o `run.json` tem só os 12 casos `refund`, e o seu `dataset_hash` é o do recorte

#### Scenario: Validate com amostra
- **WHEN** a config declara `sample: {strategy: random, n: 10}` e o desenvolvedor executa `magistrate dataset validate --json`
- **THEN** o objeto JSON tem `cases` igual a 10 e `total_cases` igual a 50

#### Scenario: Tag sem casos
- **WHEN** o desenvolvedor executa `magistrate run --tag nao-existe`
- **THEN** o comando termina com código 1 sem executar nenhum caso, e a saída de erro nomeia a tag

#### Scenario: Rescore de run recortada
- **WHEN** uma run foi feita com `--tag refund` e o desenvolvedor executa `magistrate rescore <run_id> --tag refund`
- **THEN** o `dataset_hash` bate com o da origem e a run derivada é gravada
