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

## Importar execuções gravadas

Uma execução gravada num sistema externo (uma tarefa do Chronicle que falhou, um incidente de
produção) vira um caso de regressão (DS-07,
[ADR-0018](adr/0018-trajectories-and-run-import-plugins.md)):

```bash
magistrate dataset import example.chronicle --param store=.fake-chronicle/events \
  --param status=failed --out datasets/regressions.jsonl
magistrate dataset import builtin.jsonl --param path=incidents.jsonl --out datasets/regressions.jsonl --dry-run
```

O importador (`<kind>`) é um plugin do grupo de entry points `magistrate.importers`, ou o
embutido `builtin.jsonl` (`path`: um JSONL com uma execução por linha, no formato
[`recorded-execution.v1`](../schemas/recorded-execution.v1.schema.json)). `--param chave=valor`
passa texto ao plugin; um que precise de números converte sozinho.

| Opção | Faz |
|---|---|
| `--out <arquivo.jsonl>` | Dataset a que os casos são anexados (criado, com os diretórios, se não existe). Só `.jsonl`. |
| `--param chave=valor` | Parâmetro do importador (repetível; chave repetida é erro de uso). |
| `--tag t` | Tag a mais em todos os casos importados (repetível). |
| `--expected-from-output` | Usa o output gravado como `expected` quando a execução não traz um. |
| `--dry-run` | Imprime os casos que seriam anexados, um JSON por linha, e não escreve nada. |

Cada execução vira um caso com:

- `id`: o `case_id` sugerido pelo importador, ou `<system>-<id>` do `trace_ref` em minúsculas e
  com o que não é `[a-z0-9._:-]` trocado por `-` (até 128 caracteres);
- `input`: o da execução; `expected`: o da execução, ou, com `--expected-from-output`, o output
  (o padrão não copia o output: uma execução importada costuma ser uma falha, e a resposta
  errada não deve virar referência);
- `tags`: as da execução, as de `--tag` e `imported`, que seleciona o lote com `--tag imported`;
- `metadata.imported_from`: o `trace_ref` de origem, com a URL, para o relatório linkar a origem.

Importar a mesma coisa de novo não duplica nada: um caso cujo `id` já está no arquivo, importado
da mesma execução (mesmo `imported_from`), é pulado (o stdout diz quantos), e o arquivo não é
tocado. O mesmo `id` vindo de outra origem (duas execuções cujos ids derivados coincidem, como
`run/1` e `run-1`, ou um caso escrito à mão) é erro, nunca um pulo silencioso: dê um `case_id` às
execuções ou importe para outro arquivo. Ids repetidos no mesmo lote, um arquivo de destino
inválido ou um caso que não valida também terminam com código 1, antes de escrever. A escrita é
atômica (arquivo temporário e `os.replace`) e mantém o modo do arquivo. Um `input` que aponta para fixtures que não existem
no repositório de destino é pego por `magistrate dataset validate`.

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
