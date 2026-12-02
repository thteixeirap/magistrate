## 1. Seleção de casos (DS-06)

- [x] 1.1 `magistrate/datasets/selection.py`: `select_cases` pura (design D5): filtro por tag (qualquer uma), amostra `random` (menor `sha256(id)`), `stratified` por `tags` ou por caminho de campo (estrato ausente próprio), quotas pelo maior resto com mínimo 1 por estrato, saída na ordem do arquivo. Testes em `tests/datasets/test_selection.py`, com Hypothesis (determinismo, tamanho `min(n, total)`, estabilidade ao acrescentar um caso, mínimo por estrato) e os cenários do spec `datasets` (6/4 entre 30/20, estrato pequeno, n maior que o dataset).
- [x] 1.2 Validação de `dataset.sample` no carregamento da config (design D6): `stratified` sem `by`, `random` com `by`, `by` com sintaxe inválida, como `Issue`s que nomeiam `dataset.sample.by`. Testes.
- [x] 1.3 `load_suite(config_path, *, tags=())` (design D7): valida o dataset inteiro, aplica filtro e amostra, recalcula o hash só com os casos selecionados e as refs deles, `Dataset.total_cases`; erro quando o filtro não deixa casos, nomeando as tags. Testes: sem seleção o hash conhecido não muda; hash do recorte igual ao de um dataset só com o recorte; caso fora do recorte alterado não muda o hash.

## 2. Diff de datasets

- [x] 2.1 `magistrate/datasets/diff.py`: `diff_cases(old, new) -> DatasetDiff` (design D4): adicionados, removidos, alterados com caminhos de campo, iguais; listas por `id`. Testes: caso alterado (`expected.answer`, `tags`), adicionado/removido, só formatação (JSONL vs YAML em outra ordem), lado inválido com a linha.

## 3. Wrapper do DVC (DS-05)

- [x] 3.1 `magistrate/dvc.py` (design D1): protocolo `DvcRunner`, `SubprocessDvc` (`shutil.which`, `DvcNotInstalled` com dica de `dvc[s3]`/`dvc[gs]`, `DvcFailed` com código e stderr, stdout do dvc repassado ao stderr), e as operações `add`, `push`, `pull` (com `--remote`) e `get_revision` (`dvc get . <path> --rev REV -o <tmp>` na raiz do git). Testes com um `FakeDvc` que grava as chamadas, sem rede e sem dvc.
- [x] 3.2 Teste de integração com remote local em `tmp_path` (repositório git + `dvc init`, `remote add -d` para um diretório, add → push → apagar arquivo e cache → pull → mesmo hash; diff `--rev`), marcado `skipif` sem `dvc` no `PATH`.

## 4. CLI

- [x] 4.1 `cli_dataset.py`: `add [PATHS...]`, `push`, `pull` (design D3, D8) com `--config`, `--remote/-r`, `--json`; extras validados dentro do diretório da config; `<dataset>.dvc` exigido em push/pull com dica de `magistrate dataset add`; códigos 0, 1 e 2. O runner do DVC é injetável para os testes.
- [x] 4.2 `cli_dataset.py`: `diff OLD NEW` e `diff --rev REV` (mutuamente exclusivos; erro de uso 2), saída em texto e `--json` (`added`, `removed`, `changed[{id, fields}]`, `unchanged`).
- [x] 4.3 `--tag` (repetível) em `dataset validate` (com `total_cases`), `run` e `rescore`.
- [x] 4.4 Testes de CLI com `FakeDvc`: cenários do spec `cli` (add, push com remote, pull em JSON, DVC ausente, dataset não versionado, suíte inválida sem chamar o dvc, diff de dois arquivos, diff `--rev`, formas misturadas, run com tag, validate com amostra, tag sem casos, rescore de run recortada).

## 5. Documentação e fechamento

- [x] 5.1 `docs/adr/0013-dataset-versioning-and-selection.md` (DVC como CLI externa, remote só no DVC, seleção determinística por hash do `id`, hash do recorte) e índice em `docs/adr/README.md`.
- [x] 5.2 `docs/datasets.md` (setup do DVC e do remote S3/GCS/local, add/push/pull/diff, `--tag`, `dataset.sample`, efeito no `dataset_hash`), link no README, nota de DS-05 no EV-1 de `docs/chronicle-integration.md`; atualizar a docstring de `cli_dataset.py` e, se necessário, a `description` de `SampleConfig.by` (regenerar schemas com `make schemas`; se o schema mudar, subir `magistrate-contracts` para 0.8.1).
- [x] 5.3 `make check` verde.
