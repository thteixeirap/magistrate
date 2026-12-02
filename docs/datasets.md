# Datasets: versionamento com DVC e seleção de casos

O dataset de uma suíte pode ser versionado com o [DVC](https://dvc.org) (DS-05) e avaliado só em
parte, por tag ou por amostra (DS-06). Decisões em
[ADR-0013](adr/0013-dataset-versioning-and-selection.md).

## Setup do DVC

O DVC é uma ferramenta externa: precisa estar no `PATH`. Instale com o suporte ao remote que você
vai usar.

```bash
uv tool install "dvc[s3]"   # ou "dvc[gs]"; para um diretório local basta "dvc"
dvc init                    # na raiz do repositório git
dvc remote add -d storage s3://meu-bucket/magistrate    # ou gs://..., ou /caminho/local
```

O remote (URL, credenciais) é do DVC; o Magistrate só repassa `--remote`.

## add, push, pull

```bash
magistrate dataset add [PATHS...]          # valida a suíte e roda `dvc add`
git add evals/cases.jsonl.dvc .gitignore && git commit -m "dataset v1"
magistrate dataset push [-r REMOTE]        # dvc push
magistrate dataset pull [-r REMOTE]        # dvc pull, valida e mostra o dataset_hash
```

- `add` carrega a suíte antes; uma suíte inválida impede o versionamento. `PATHS` extras (por
  exemplo `fixtures`) são versionados junto e precisam ficar dentro do diretório da config.
- `push` e `pull` exigem `<dataset>.dvc`; sem ele, o comando sugere `magistrate dataset add`.
- Todos aceitam `--config` e `--json` (um objeto com `dataset_path`, `cases`, `dataset_hash`; no
  `add`, também `dvc_files`). A saída do `dvc` vai para o stderr.
- Códigos: 0, 1 (suíte inválida, não versionado, DVC ausente ou com erro), 2 (uso).

## diff

```bash
magistrate dataset diff old.jsonl new.yaml     # dois arquivos, sem DVC
magistrate dataset diff --rev main             # dataset da suíte em `main` contra o workspace
```

Compara por `id` o conteúdo parseado: lista casos adicionados, removidos e alterados (com os
campos, como `expected.answer` ou `tags`) e o número de iguais. Formatação, ordem e formato
(JSONL ou YAML) não contam. `--rev` usa `dvc get`, que funciona para datasets no git e no DVC.
`--json` imprime `added`, `removed`, `changed[{id, fields}]` e `unchanged`. Só o conteúdo dos casos
é comparado, não o dos fixtures.

## Seleção de casos

`--tag T` (repetível) em `run`, `rescore` e `dataset validate` mantém os casos que têm qualquer
uma das tags. Depois do filtro, `dataset.sample` da config limita a `n` casos:

```yaml
dataset:
  path: evals/cases.jsonl
  sample: { strategy: stratified, by: tags, n: 20 }   # ou { strategy: random, n: 20 }
```

- `random`: os `n` casos de menor SHA-256 do `id`.
- `stratified`: `by` é `tags` (o estrato é o conjunto de tags) ou um caminho do caso, como
  `metadata.difficulty` (casos sem o campo formam um estrato próprio). `n` é dividido em
  proporção ao tamanho dos estratos, com pelo menos 1 por estrato quando cabe.
- Não há semente: a escolha só depende dos `id`s, então base e head do PR avaliam os mesmos casos
  e acrescentar um caso muda pouco a amostra. `stratified` sem `by`, ou `random` com `by`, é erro
  da config.
- Uma tag que não deixa nenhum caso é erro (código 1).

## O `dataset_hash` do recorte

Com `--tag` ou `sample`, o dataset inteiro é validado, mas o `dataset_hash` cobre só os casos
selecionados e os arquivos que eles referenciam (DS-03: identifica o que foi avaliado). Sem
seleção, o hash é o de sempre. Consequências: mudar `n` ou as tags muda o hash (o compare marca
`dataset_changed`), um caso fora do recorte alterado não muda o hash, e o `rescore` de uma run
recortada precisa das mesmas `--tag`. `dataset validate` mostra `cases` (selecionados) e
`total_cases`.
