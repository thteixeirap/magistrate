## Context

O repositório tem só `docs/PRD.md`, `openspec/`, `.claude/`, `LICENSE`, `README.md`, `.gitignore` e `.python-version` (3.13). A motivação está em `proposal.md`; os requisitos, em `specs/workspace`, `specs/cli` e `specs/quality-gates`. O que molda o design:

- **Mesmas convenções do Chronicle** (§7.4): o Chronicle já fez a sua change `bootstrap-monorepo` (`../chronicle/openspec/changes/bootstrap-monorepo`), com uv workspaces, ruff, mypy strict, pytest, pre-commit, Makefile e CI fixado por SHA. Este design copia essas decisões sempre que não houver motivo para divergir, e diz onde diverge.
- **A fronteira com o Chronicle é um pacote** (§7, D10): o Chronicle vai depender de `magistrate-contracts` por fonte git do uv apontando para `packages/contracts`. Esse pacote precisa construir e instalar sozinho desde o primeiro dia, ou a fronteira só existe no papel.
- **A v0.1 não tem serviços externos:** nada de Postgres, Redis ou Docker até a change 14. Diferente do Chronicle, não há `docker compose`, `make up` nem testes de integração.
- **Os testes nunca chamam LLM real** (regra do `config.yaml`).

**Contratos em `magistrate-contracts`:** nenhum contrato novo ou alterado. O pacote nasce vazio (só `__version__` e `py.typed`); o primeiro `schema_version` aparece na change 1.
**ADR:** exige o ADR-0000 (adotar ADRs no formato MADR) e o ADR-0001 (fronteira entre `magistrate-contracts` e o core, e como ela é verificada).

## Goals / Non-Goals

**Goals:**
- Esqueleto em que cada change futura só adiciona código, sem mexer em tooling.
- Fronteiras de pacote verificadas por máquina, não por convenção.
- Paridade entre local e CI: o CI chama os mesmos alvos do Makefile.

**Non-Goals:**
- Configuração de aplicação (`pydantic-settings`), logging estruturado e OpenTelemetry: cada um entra na change que precisar dele.
- Matriz de sistemas operacionais no CI (ver Riscos).
- Hypothesis e pytest-asyncio: entram nas changes 2 e 3, que são as primeiras a usá-los.

## Decisions

### D1. uv workspace com raiz virtual
O `pyproject.toml` da raiz é um projeto virtual (`[tool.uv] package = false`) que depende dos dois membros e concentra a configuração de ruff, mypy, pytest e coverage e o grupo `dev`. `[tool.uv.workspace] members = ["packages/*"]`; `apps/*` entra quando existir a primeira app (change 14). Um único `uv.lock`.
- *Alternativas:* Poetry (sem workspaces nativos) ou Pants/Bazel (transformariam o build no assunto do projeto). Mesma escolha e mesmo motivo do Chronicle (D1 de lá).

### D2. Nomes de distribuição e de import
| Diretório | Distribuição | Import |
|---|---|---|
| `packages/contracts` | `magistrate-contracts` | `magistrate_contracts` |
| `packages/core` | `magistrate` | `magistrate` |

Layout `src/`, `py.typed` nos dois, build backend hatchling. O core se chama `magistrate` (não `magistrate_core`) porque essa é a API pública do SDK na §9 (`from magistrate import target, metric`) e o nome da CLI. Os contratos ficam num pacote de topo separado, não em `magistrate.contracts`, para que o Chronicle instale só eles.
- *Alternativa:* namespace package `magistrate.*` dividido entre os dois membros. Foi descartada pelo mesmo motivo do Chronicle (D2 de lá): namespace packages implícitos em membros editáveis geram atrito com o mypy, e aqui ainda tornariam ambíguo de qual distribuição vem `magistrate`.

### D3. Versões em tempo de execução
Cada pacote expõe `__version__` lido de `importlib.metadata.version(<distribuição>)`, então a versão só é declarada no `pyproject.toml` do membro. Ambas começam em `0.0.0`; `magistrate-contracts` passa a seguir SemVer e tags `contracts-v0.x` na change 1.
- *Alternativa:* literal `__version__ = "0.0.0"` (como no Chronicle). É mais simples, mas duplica a versão e o teste de consistência da spec existiria só para pegar essa duplicação.

### D4. CLI em Typer com callback de grupo
`magistrate.cli` define um `typer.Typer` com `no_args_is_help=True`, `add_completion=False` e um `@app.callback()` que trata `--version` (opção eager que imprime as duas versões e sai com 0). O callback transforma o app num grupo desde já, então as próximas changes só registram comandos (`app.command()` ou `app.add_typer`) sem mudar o formato da ajuda. Ponto de entrada: `[project.scripts] magistrate = "magistrate.cli:app"`. Erros de uso saem com código 2, o comportamento padrão do Click que a spec torna explícito.
- *Alternativa:* `argparse`. Não precisa de dependência, mas a §6.1 escolheu Typer + Rich e os subcomandos da §9 se beneficiam dela.
- Testes com `typer.testing.CliRunner` em processo, e um teste que executa o binário instalado por subprocess para garantir que o entry point existe.

### D5. Fronteiras verificadas por um teste de AST
`tests/test_boundaries.py` percorre os `.py` de cada `src/`, extrai `import`/`from ... import` com `ast` e aplica as regras da spec `workspace`: `magistrate_contracts` não importa `magistrate`; ninguém importa `chronicle*`. Lê também os metadados das distribuições (`importlib.metadata.requires`) e compara as dependências de `magistrate-contracts` com a lista permitida, declarada no próprio teste (vazia agora; `pydantic` na change 1).
- *Alternativas:* `import-linter` ou `tach`. Fazem isso e mais, mas é uma dependência e um arquivo de configuração para três regras. Se as regras crescerem (ex.: "o módulo `stats` não importa nada de I/O", §6), a troca vira um ADR.
- Imports condicionais dentro de `TYPE_CHECKING` contam como imports: a fronteira vale também para tipos.

### D6. Contratos instaláveis sozinhos, provado no CI
O job `build` roda `uv build --all-packages`, cria um venv vazio com `uv venv`, instala só o wheel de `magistrate-contracts` e verifica que `import magistrate_contracts` funciona e que `import magistrate` falha. É o mesmo caminho que o Chronicle vai usar (fonte git com `subdirectory`), sem depender de tag nem de repositório público.
- *Alternativa:* confiar no teste de fronteiras. Ele pega imports, mas não pega um `pyproject.toml` que só builda dentro do workspace (ex.: dependência declarada como `{ workspace = true }`).

### D7. Qualidade igual ao Chronicle, mais cobertura
- **ruff:** `target-version = "py313"`, `line-length = 100`, mesma seleção (`E, W, F, I, B, UP, SIM, C4, RUF, N, ASYNC, PT, S, ANN`), `ignore = ["S101"]`, `known-first-party = ["magistrate", "magistrate_contracts"]`, `extend-exclude = ["openspec", ".claude"]`.
- **mypy:** `strict = true`, `warn_unreachable = true`, `files = ["packages", "tests"]`.
- **pytest:** `--strict-markers`, `--import-mode=importlib`, `testpaths = ["tests", "packages"]`.
- **coverage (divergência do Chronicle):** `pytest-cov` com `--cov=magistrate --cov-branch --cov-fail-under=85`, aplicando o NFR-07 desde o início. Os contratos ficam fora do mínimo, porque são modelos declarativos e têm o seu próprio teste de schema na change 1.
- **Sem marcador `integration`:** não há serviços externos. Quando surgir um teste que precisa de algo fora do processo, o marcador entra junto.
- **Testes sem rede:** uma fixture `autouse` em `tests/conftest.py` remove do ambiente as variáveis `*_API_KEY` conhecidas (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`), para que um teste que dependa de chave falhe localmente do mesmo jeito que no CI.

### D8. Makefile como interface do desenvolvedor
Alvos: `help` (padrão), `fmt`, `lint`, `typecheck`, `test`, `build`, `check`. `make check` = `ruff format --check` → `ruff check` → `mypy` → `pytest` (com cobertura), parando na primeira falha. Todos com `uv run --frozen`. Mesmo formato do Makefile do Chronicle, sem os alvos de infraestrutura.
- *Alternativas:* `just` ou `task`: exigem instalação extra; `make` já existe no macOS e nos runners.

### D9. CI com versões fixadas
`.github/workflows/ci.yml` em push e PR para `main`, `permissions: contents: read`, `concurrency` cancelando execuções antigas da mesma ref e nenhum secret:
- `check`: `actions/checkout` → `astral-sh/setup-uv` fixado por SHA (lição do commit `939bd02` do Chronicle: nada de tag major flutuante) com cache → `uv sync --locked` → `make check`. O sync usa `--locked`, e não `--frozen` como o Chronicle: `--frozen` instala a partir do lock sem compará-lo com os `pyproject.toml`, então um lock desatualizado passaria; `--locked` falha nesse caso (cenário "Lock desatualizado" da spec `workspace`). Os alvos do Makefile continuam com `uv run --frozen`, porque a validação do lock já aconteceu no sync.
- `build`: o mesmo setup → `make build` → instalação isolada de `magistrate-contracts` (D6).
- Versões de `uv`, `setup-uv`, `checkout`, `ruff` (pre-commit) e `pre-commit-hooks` iguais às do Chronicle no momento do apply.

### D10. Pre-commit
Cópia do `.pre-commit-config.yaml` do Chronicle: `ruff-format`, `ruff-check --fix`, `detect-private-key`, `check-added-large-files` (500 KB), `end-of-file-fixer`, `trailing-whitespace`, `check-yaml`, `check-toml` e o hook local `language: fail` que bloqueia `.env*` exceto `.env.example`.

### D11. ADRs
`docs/adr/README.md` (índice), `0000-template.md` (MADR, mesmo template do Chronicle), `0000-record-architecture-decisions.md` e `0001-contracts-package-boundary.md`. O ADR-0001 registra a separação de pacotes (D2), a regra de dependências (contratos só com Pydantic, ninguém importa o Chronicle) e como ela é verificada (D5, D6). O ADR "construir o core do zero" (D8 do PRD) fica para a change 3, que é onde o runner nasce e a comparação com o Inspect faz sentido.

## Risks / Trade-offs

- [Cobertura de 85% num esqueleto é fácil e pode dar falsa segurança] → o mínimo vale para o core, que vai crescer; o que importa é que o gate exista antes do primeiro código real.
- [CI só em Linux, embora o NFR-08 peça macOS e Linux] → o desenvolvimento acontece em macOS, e runners macOS custam 10× mais minutos em repositório privado. A matriz entra quando o repositório ficar público ou quando surgir código sensível a SO (subprocess do target shell, change 3).
- [Teste de AST não pega imports dinâmicos (`importlib.import_module("chronicle...")`)] → aceitável: plugins são carregados por entry points, que não referenciam o Chronicle no código do Magistrate; o job de build pega dependências declaradas.
- [Versões copiadas do Chronicle envelhecem de forma independente nos dois repositórios] → o comentário no pre-commit e no workflow aponta que elas devem ficar alinhadas; Renovate/Dependabot fica para depois, nos dois.

## Migration Plan

Não há estado anterior. Rollback = reverter o commit.
