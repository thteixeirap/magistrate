# Magistrate

CI de avaliações e regressão para agentes de IA: cada PR que muda um prompt, uma tool ou um modelo roda uma bateria de evals e recebe um comentário com o diff de qualidade, custo e latência, com intervalos de confiança e veredito estatístico.

Projeto irmão do [Chronicle](https://github.com/thteixeirap/chronicle): o Chronicle registra o que os agentes fazem; o Magistrate julga se uma mudança melhorou ou piorou o comportamento deles.

> **Status:** v0.1 em andamento. O desenvolvimento é guiado por specs com [OpenSpec](https://github.com/Fission-AI/OpenSpec).

- PRD: [`docs/PRD.md`](docs/PRD.md)
- Integração com o Chronicle: [`docs/PRD.md` §7](docs/PRD.md#7-integração-com-o-chronicle)
- Roadmap e changes: [`docs/PRD.md` §12](docs/PRD.md#12-roadmap--changes-do-openspec)
- Decisões de arquitetura: [`docs/adr/`](docs/adr/)

## Desenvolvimento

Pré-requisito: [uv](https://docs.astral.sh/uv/) (instala o Python 3.13 sozinho, se faltar). Nada de Docker, rede ou chaves de API para rodar os testes.

```bash
uv sync                       # cria .venv com os dois pacotes do workspace em modo editável
uv run pre-commit install     # hooks de formatação, lint e bloqueio de segredos
uv run magistrate --help      # a CLI
make check                    # formato, lint, mypy strict e testes (cobertura ≥ 85%)
```

`make` sem argumentos lista os alvos (`fmt`, `lint`, `typecheck`, `test`, `schemas`, `build`, `check`). O CI roda os mesmos alvos.

| Diretório | Distribuição | Import |
|---|---|---|
| `packages/contracts` | `magistrate-contracts` | `magistrate_contracts` |
| `packages/core` | `magistrate` | `magistrate` |

`magistrate-contracts` é a fronteira com o Chronicle: não importa o core, nunca importa o Chronicle e só tem dependências leves ([ADR-0001](docs/adr/0001-contracts-package-boundary.md)).

## Contratos

`magistrate-contracts` (0.2.0) define os formatos públicos: `Case` (caso de dataset),
`SuiteConfig` (o `magistrate.yaml`), `CaseRequest` e `CaseOutcome` (o protocolo do target) e
`RunArtifact` (o `run.json`), além de `classify_shell` e `classify_http`, que classificam a
resposta de um target. Só depende de `pydantic`.

- JSON Schemas e o OpenAPI do target HTTP em [`schemas/`](schemas/), gerados a partir dos
  modelos por `make schemas`; o `make check` falha se eles divergirem.
- Exemplos válidos em [`schemas/examples/`](schemas/examples/).
- Protocolo do target (shell e HTTP): [`docs/target-protocol.md`](docs/target-protocol.md).
- Versionamento e compatibilidade: [ADR-0002](docs/adr/0002-contract-versioning.md).

Outro repositório depende só dos contratos por fonte git do uv, fixada por tag:

```toml
[tool.uv.sources]
magistrate-contracts = { git = "https://github.com/thteixeirap/magistrate", subdirectory = "packages/contracts", tag = "contracts-v0.2.0" }
```

## Datasets

`magistrate dataset validate` lê o `magistrate.yaml` (ou o arquivo de `--config`), carrega o
dataset com as mesmas regras do runner e imprime o número de casos e o `dataset_hash`; com
`--json`, imprime só um objeto JSON. Termina com código 1 e lista todos os problemas, cada um com
arquivo, linha, `id` do caso e campo, quando a config ou o dataset é inválido.

```bash
uv run magistrate dataset validate --config tests/datasets/data/reference/magistrate.yaml
```

- **Formatos:** `.jsonl` (um caso por linha, linhas em branco ignoradas) ou `.yaml`/`.yml` (uma
  lista de casos), em UTF-8. Cada caso segue o contrato `Case`, e o `id` é único no dataset.
- **YAML estrito:** só `true`/`false` são booleanos (`no`, `yes`, `on`, `off` continuam strings),
  datas continuam strings, e chaves duplicadas, tags explícitas (`!!binary`), âncoras e aliases
  são erros. Em JSON e YAML, `NaN` e infinito são rejeitados.
- **Arquivos referenciados:** `dataset.refs` lista os campos dos casos que são caminhos, relativos
  ao diretório da config (ex.: `refs: [input.fixture]`, ou `input.attachments[]` para uma lista).
  Os caminhos precisam existir e ficar dentro desse diretório. O caso chega ao target com o
  caminho como foi escrito.
- **`dataset_hash`:** SHA-256 dos casos e do conteúdo dos arquivos referenciados. Não muda com
  formatação, ordem, formato (JSONL ou YAML) ou local do checkout, nem com `__pycache__`,
  `.pytest_cache`, `.git` e afins dentro de um fixture. Muda com qualquer byte de um caso ou de um
  arquivo referenciado. Algoritmo em [ADR-0003](docs/adr/0003-dataset-hash.md). Como o hash é
  dos bytes, marque os fixtures com `-text` no `.gitattributes`.

## Fluxo de trabalho

```text
/opsx:explore            # fechar as questões em aberto do PRD (§13)
/opsx:propose <change>   # uma change por linha do roadmap (§12)
/opsx:apply
/opsx:archive
```
