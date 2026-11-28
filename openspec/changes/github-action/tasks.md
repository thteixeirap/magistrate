## 1. CLI

- [ ] 1.1 `magistrate run --commit/--branch/--pr` preenche `git` no `run.json`, fora do `config_hash`; testes com e sem as opções e `--pr 0` (código 2)
- [ ] 1.2 `magistrate compare --fail-on-regression` (código 3) e `critical_regressions` no JSON; testes com regressão crítica, não crítica e sem a opção

## 2. Comentário no PR

- [ ] 2.1 `magistrate/github.py`: cliente com transporte injetável, paginação por `Link`, busca por marcador e autor, criação e edição, truncamento, erro sem token na mensagem; testes com `httpx.MockTransport`
- [ ] 2.2 `cli_github.py` (`magistrate github comment`) e registro em `cli.py`: env, `--pr` ou evento, códigos de saída; testes de ponta a ponta com o transporte falso

## 3. Action

- [ ] 3.1 `action/run.sh`: worktree da base, runs com commit e branch, compare com gate, relatórios, resumo, outputs, comentário opcional, código de saída; teste de ponta a ponta num repositório git temporário com o `examples/simple-agent` (passa, regride, suíte nova, gate desligado, fora de PR)
- [ ] 3.2 `action/action.yml` (composite, setup-uv e upload-artifact fixados por SHA) e `.github/workflows/magistrate.yml` com `uses: ./action` na suíte shell do `examples/simple-agent`; teste que valida o YAML (inputs, outputs, SHAs fixados)

## 4. Documentação

- [ ] 4.1 ADR-0009 e índice das ADRs
- [ ] 4.2 `docs/github-action.md` (uso, inputs, outputs, permissões, fork, repositório privado) e `README.md`
- [ ] 4.3 `make check` verde
