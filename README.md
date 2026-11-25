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

`make` sem argumentos lista os alvos (`fmt`, `lint`, `typecheck`, `test`, `build`, `check`). O CI roda os mesmos alvos.

| Diretório | Distribuição | Import |
|---|---|---|
| `packages/contracts` | `magistrate-contracts` | `magistrate_contracts` |
| `packages/core` | `magistrate` | `magistrate` |

`magistrate-contracts` é a fronteira com o Chronicle: não importa o core, nunca importa o Chronicle e só tem dependências leves ([ADR-0001](docs/adr/0001-contracts-package-boundary.md)).

## Fluxo de trabalho

```text
/opsx:explore            # fechar as questões em aberto do PRD (§13)
/opsx:propose <change>   # uma change por linha do roadmap (§12)
/opsx:apply
/opsx:archive
```
