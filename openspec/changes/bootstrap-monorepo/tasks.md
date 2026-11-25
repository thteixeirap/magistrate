## 1. Workspace

- [x] 1.1 Criar o `pyproject.toml` da raiz (projeto virtual, `members = ["packages/*"]`, grupo `dev` com ruff, mypy, pytest, pytest-cov e pre-commit nas versões do Chronicle) com a configuração de ruff, mypy strict, pytest e coverage da D7 do design
- [x] 1.2 Criar `packages/contracts` (`magistrate-contracts`, `src/magistrate_contracts/` com `__init__.py`, `__version__` via `importlib.metadata` e `py.typed`, hatchling, sem dependências)
- [x] 1.3 Criar `packages/core` (`magistrate`, `src/magistrate/`, mesmo formato, dependendo de `magistrate-contracts` via workspace e de typer e rich)
- [x] 1.4 Gerar `uv.lock` e escrever `tests/test_workspace.py`: os dois pacotes importam, `__version__` de cada um é igual a `importlib.metadata.version` da distribuição; confirmar à mão que `uv sync --locked` falha com o lock desatualizado (`--frozen` usa o lock sem validá-lo e não falha)
- [x] 1.5 Atualizar o `.gitignore` se faltar algo (ex.: `coverage.xml`, `dist/` dos membros) e garantir que `uv sync --locked` num clone limpo termina com código 0

## 2. CLI

- [x] 2.1 Implementar `magistrate.cli` (Typer com `no_args_is_help`, callback de grupo, opção eager `--version` com as versões do core e dos contratos) e o entry point `magistrate` no `pyproject.toml` do core
- [x] 2.2 Testes com `CliRunner`: `--help` termina com 0 e mostra nome, descrição e opções; sem argumentos mostra a ajuda; `--version` mostra as duas versões dos metadados; opção desconhecida termina com 2 e menciona a opção na saída de erro
- [x] 2.3 Teste de fumaça por subprocess que executa o binário `magistrate --help` instalado no ambiente e verifica código 0

## 3. Fronteiras de pacote

- [x] 3.1 Escrever `tests/test_boundaries.py` (D5): varrer os `src/` com `ast`, reprovar `magistrate_contracts` → `magistrate` e qualquer import `chronicle*` (inclusive sob `TYPE_CHECKING`), com mensagem que aponta arquivo, linha e import
- [x] 3.2 No mesmo teste, comparar as dependências declaradas de `magistrate-contracts` com a lista permitida e reprovar qualquer distribuição do Chronicle nas dependências do core
- [x] 3.3 Testar o próprio verificador com fontes sintéticas em `tmp_path` (import proibido detectado, `from` relativo ignorado, `TYPE_CHECKING` detectado) e verificar à mão que um import proibido real faz o teste falhar

## 4. Quality gates locais

- [x] 4.1 Criar `tests/conftest.py` com a fixture `autouse` que remove `ANTHROPIC_API_KEY` e `OPENAI_API_KEY` do ambiente, e um teste que confirma que elas não estão definidas durante a suíte
- [x] 4.2 Criar o `Makefile` (D8): `help` padrão, `fmt`, `lint`, `typecheck`, `test`, `build`, `check` parando na primeira falha; rodar `make check` e confirmar código 0 e cobertura ≥ 85%
- [x] 4.3 Verificar à mão as falhas da spec: função sem tipo de retorno reprova no mypy com arquivo e linha; arquivo mal formatado reprova no format check e `make fmt` corrige; cobertura abaixo de 85% reprova com o valor medido
- [x] 4.4 Criar o `.pre-commit-config.yaml` (D10), rodar `uv run pre-commit run --all-files` e verificar à mão que um commit com chave privada falsa e um `.env` forçado no índice são bloqueados

## 5. CI

- [x] 5.1 Criar `.github/workflows/ci.yml` com o job `check` (checkout, `setup-uv` fixado por SHA com cache, `uv sync --locked`, `make check`), `permissions: contents: read` e `concurrency`, com as versões alinhadas ao CI do Chronicle
- [x] 5.2 Adicionar o job `build` (D6): `make build`, venv vazio, instalar só o wheel de `magistrate-contracts`, `import magistrate_contracts` funciona e `import magistrate` falha
- [ ] 5.3 Abrir um PR de teste com um teste quebrado e confirmar que o CI fica vermelho; corrigir e confirmar que os dois jobs ficam verdes

## 6. Documentação e verificação final

- [x] 6.1 Criar `docs/adr/README.md`, `0000-template.md`, `0000-record-architecture-decisions.md` e `0001-contracts-package-boundary.md` (D11)
- [x] 6.2 Atualizar o `README.md`: status ("v0.1 em andamento"), pré-requisitos (uv), `uv sync`, `make check`, `uv run magistrate --help`, `uv run pre-commit install` e links para o PRD e `docs/adr/`
- [x] 6.3 Verificar num clone limpo: `uv sync --locked`, `uv run magistrate --help` e `make check` terminam com código 0
- [x] 6.4 Rodar `openspec validate bootstrap-monorepo --strict` e corrigir qualquer apontamento
