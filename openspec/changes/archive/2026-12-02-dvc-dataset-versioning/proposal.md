## Why

Hoje o dataset de uma suíte vive só no git e é sempre avaliado inteiro. O PRD pede que os datasets sejam versionados com DVC, com remote configurável (DS-05, §4 e §6.3), e que a curadoria possa filtrar casos por tag e amostrar de forma estratificada (DS-06), para rodar um recorte barato no PR sem perder a comparação pareada. É a change 13 do §12 (v0.2), com o critério de pronto "`magistrate dataset push/pull/diff`" e a CLI da §9 (`magistrate dataset add|push|pull|diff`).

## What Changes

- **DS-05:** novos comandos `magistrate dataset add|push|pull|diff`, um wrapper fino sobre a CLI `dvc`, que precisa estar no `PATH` (não vira dependência do pacote). O remote (S3, GCS ou diretório local) é configurado pelo próprio DVC (`dvc remote add`); `push` e `pull` aceitam `--remote`.
  - `add` valida a suíte antes de versionar e roda `dvc add` no arquivo do dataset (e em caminhos extras passados como argumento, como diretórios de fixtures).
  - `push` envia o dataset ao remote; `pull` traz e valida o dataset, imprimindo o `dataset_hash`.
  - `diff` compara dois datasets caso a caso (casos adicionados, removidos e alterados, com os campos alterados): entre o dataset da suíte numa revisão do git (`--rev`, materializada por `dvc get`) e o do workspace, ou entre dois arquivos dados, sem precisar do DVC.
- **DS-06:** seleção de casos antes da execução.
  - `magistrate run --tag T` (repetível; um caso entra se tem qualquer uma das tags), também em `magistrate rescore`.
  - `dataset.sample` da config, que já existe em `magistrate-contracts` mas era ignorado, passa a valer: `random` ou `stratified` (por `tags` ou por um campo do caso), com `n` casos. A escolha é determinística, derivada do `id` de cada caso, sem semente: base e head escolhem os mesmos casos, e acrescentar casos ao dataset muda pouco a amostra.
  - O `dataset_hash` da run passa a cobrir só os casos selecionados (e os arquivos que eles referenciam): ele continua identificando exatamente o conteúdo avaliado (DS-03). Sem seleção, o hash não muda.
  - `magistrate dataset validate` aceita `--tag` e mostra a seleção aplicada.
- ADR-0013 com as decisões (DVC como CLI externa, seleção determinística por hash do `id`, hash do recorte).
- `magistrate-contracts` não muda: `SampleConfig` existe desde a 0.1.0. Só a descrição do campo é esclarecida, sem mudar o schema.

## Capabilities

### New Capabilities

- `dataset-versioning`: versionamento do dataset com DVC (add, push, pull) e diff de datasets caso a caso.

### Modified Capabilities

- `datasets`: seleção de casos por tag e amostragem (aleatória determinística ou estratificada), com o `dataset_hash` calculado sobre o recorte.
- `cli`: `magistrate dataset add|push|pull|diff`, `--tag` em `run`, `rescore` e `dataset validate`.

## Fora de escopo

- Instalar o DVC ou criar o remote pela CLI do Magistrate (`dvc init` e `dvc remote add` ficam no guia).
- Diff do conteúdo de fixtures referenciados entre revisões (o diff é dos casos; o hash de cada lado continua refletindo os fixtures só no lado do workspace).
- Rodar o DVC na GitHub Action (puxar o dataset antes do `run`): fica como follow-up.
- Tabela `dataset_versions` no Postgres: change 14 (`postgres-store-and-api`).
- Amostragem com semente configurável ou por peso.

## Integração com o Chronicle

DS-05 aparece no EV-1 do Chronicle (dataset versionado com DVC), mas não é marcado [C]: nada muda no protocolo do target nem em `magistrate-contracts`. O Chronicle pode passar a versionar `evals/datasets/` com `magistrate dataset add` e a rodar recortes com `--tag`, sem mudar o seu `evals-harness`.

## Impact

- `packages/core`: novos `magistrate/datasets/selection.py`, `magistrate/datasets/diff.py` e `magistrate/dvc.py` (wrapper de subprocess); `datasets/loader.py` (`load_suite` recebe as tags e aplica a seleção); `cli_dataset.py`, `cli_run.py`, `cli_rescore.py`.
- Testes com um executor DVC falso (nenhum teste chama a rede); um teste de integração com remote local roda só quando o `dvc` está instalado.
- `docs/datasets.md` (guia novo), `docs/adr/0013-dataset-versioning-and-selection.md`, README.
