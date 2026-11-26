# 0003. Algoritmo do `dataset_hash`

- **Status:** Aceito
- **Data:** 2026-11-25
- **Change:** `openspec/changes/dataset-loader`

## Contexto e problema

Todo `run.json` grava um `dataset_hash` (DS-03), e comparar uma baseline com um PR só faz
sentido se os dois rodaram sobre o mesmo dataset. O mesmo valor vai virar chave do cache de
respostas (RUN-09) e da tabela `dataset_versions` (RPT-04). No Chronicle, os casos apontam para
fixtures (`input.fixture: fixtures/fizzbuzz-py`) cujo conteúdo o target lê (DS-04). Rodar os
testes de um fixture localmente cria `__pycache__/` e `.pytest_cache/` dentro dele. O que
precisa entrar no hash, e em que forma, para que ele mude quando muda o que é avaliado e só
nesse caso?

## Critérios de decisão

- Muda com qualquer mudança num caso, num caso adicionado ou removido, num byte de um arquivo
  referenciado ou num arquivo adicionado, removido ou renomeado num diretório referenciado.
- Não muda com formatação, comentários, ordem de chaves, ordem dos casos, JSONL vs YAML, nome do
  arquivo do dataset, local do checkout, permissões, datas de modificação ou artefatos gerados
  por ferramentas.
- Reproduzível em qualquer sistema operacional e versão suportada do Python.
- Sem dependências novas, nem um algoritmo que só uma ferramenta externa saiba recalcular.

## Opções consideradas

1. SHA-256 dos bytes do arquivo do dataset (mais os bytes dos arquivos referenciados)
2. SHA-256 de um documento canônico: casos validados em JSON canônico, ordenados por `id`,
   mais o digest de cada caminho referenciado, com uma lista fixa de entradas ignoradas
3. O mesmo, com JSON canônico segundo a RFC 8785 (JCS)
4. Árvore Merkle no formato de objetos do git (`git hash-object`/`write-tree`)

## Decisão

Opção escolhida: **opção 2**, porque é a única que atende a todos os critérios sem dependência
nova. A versão 1 do algoritmo é:

```text
sha256(
  "magistrate-dataset-hash:v1\n"
  + para cada caso, em ordem de id (comparação por code point):
      canonical_json(case.model_dump(mode="json")) + "\n"
  + "refs\n"
  + para cada caminho referenciado distinto (relativo ao diretório da config, POSIX),
    em ordem dos bytes UTF-8:
      caminho + "\0" + digest + "\n"
)
```

- `canonical_json`: `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False,
  allow_nan=False)` em UTF-8. O dump do modelo inclui os padrões (`schema_version`, `tags`,
  `metadata`, `expected`), então omitir `tags` ou escrever `tags: []` é o mesmo caso e dá o mesmo
  hash. `1` e `1.0` continuam diferentes, como para o target.
- Digest de um arquivo: `sha256(b"file\0" + conteúdo)`.
- Digest de um diretório: `sha256(b"tree\0" + linhas)`, uma linha `tipo\0caminho\0digest\n` por
  entrada, ordenadas pelo caminho relativo em bytes UTF-8. `tipo` é `file` ou `link`; um link
  simbólico entra pelo destino textual (`sha256(b"link\0" + destino)`) e não é seguido.
  Diretórios entram só pelos arquivos que contêm, então diretório vazio não conta, como no git.
- Ignorados ao percorrer diretórios: `.git`, `.hg`, `.svn`, `__pycache__`, `.pytest_cache`,
  `.mypy_cache`, `.ruff_cache`, `.hypothesis`, `.venv`, `node_modules`, `.DS_Store` e `*.pyc`.
- Formato final: `sha256:` seguido de 64 dígitos hexadecimais minúsculos.

O prefixo `v1`, a canonicalização, a ordem, a lista de ignorados e os formatos dos digests são o
algoritmo. Mudar qualquer um deles é uma `v2`: este ADR é substituído por um novo, e o teste de
hash conhecido (`tests/datasets/test_known_hash.py`) é atualizado no mesmo PR.

### Consequências

- Boa: rodar os testes de um fixture, reformatar o YAML ou trocar JSONL por YAML não invalida a
  baseline da `main`.
- Boa: um teste com valor fixo trava o algoritmo; até um upgrade do Pydantic que mude o
  `model_dump` aparece no PR em que acontece.
- Ruim: o hash é dos bytes dos arquivos referenciados, então um checkout com `autocrlf` no
  Windows produz outro hash. Fixtures devem ter `-text` (ou `eol=lf`) no `.gitattributes`, como
  os do próprio Magistrate em `tests/datasets/data/`.
- Ruim: a lista de ignorados é fixa. Um fixture que versiona `node_modules` de propósito teria
  esse conteúdo fora do hash; `magistrate dataset validate` mostra quantos arquivos entraram, para
  que a surpresa fique visível.
- Neutra: como o hash não depende da ordem dos casos, dois datasets com o mesmo hash podem estar
  em ordens diferentes. A change 7 (`run-artifact-and-reports`) grava `cases[]` ordenado por
  (`case_id`, `repetition`), para que o `run.json` não dependa dela (NFR-01).
- Neutra: não respeitar o `.gitignore` é deliberado; uma lista configurável pode vir como campo
  opcional da config (versão menor dos contratos) quando alguém precisar.

## Prós e contras das opções

### Bytes do arquivo

- Bom: trivial, e `sha256sum` recalcula.
- Ruim: muda com espaços e comentários, JSONL e YAML do mesmo conteúdo divergem, e ainda faltaria
  decidir como entram os fixtures.

### Documento canônico com `json.dumps` (escolhida)

- Bom: estável sob tudo o que não muda o significado, só com a biblioteca padrão.
- Ruim: o formato é específico do Magistrate; outro sistema que quisesse recalcular o hash teria
  de reproduzir as regras (nenhum precisa hoje).

### RFC 8785 (JCS)

- Bom: padrão de canonicalização, com implementações em várias linguagens.
- Ruim: a serialização de números do JCS difere da do Python (`1.0` vira `1`, o que mistura
  inteiro e float), e exigiria dependência ou implementação própria, sem consumidor externo.

### Merkle do git

- Bom: reaproveita uma ferramenta que todo mundo tem.
- Ruim: acopla o hash ao formato de objetos do git e inclui o bit de execução; um dataset fora de
  um repositório git não teria hash.

## Mais informações

- [PRD §5.2 — DS-03 e DS-04](../PRD.md#52-datasets-datasets) e [§8](../PRD.md#8-modelo-de-dados-e-formatos)
- `openspec/changes/dataset-loader/design.md` (D3, D5)
- Implementação: `packages/core/src/magistrate/datasets/hashing.py`
- [ADR-0002](0002-contract-versioning.md): `dataset.refs` como campo opcional (contracts 0.2.0)
