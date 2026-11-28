## Why

A v0.1 promete "o gate no PR" (UC-3), e tudo o que ele precisa já existe na CLI: `run`, `compare` com veredito por métrica e `report` em Markdown. Falta o que liga isso ao GitHub: rodar a suíte no PR, comentar o diff e reprovar o check quando uma métrica crítica regride. É a última change da v0.1.

Implementa a change 8 do roadmap (`docs/PRD.md` §12): CI-01, CI-02 e CI-03 da §5.9, a Action da §9 (`thteixeirap/magistrate/action@v1`) e a "Composite GitHub Action" da §6.1, no diretório `action/` da §6.2. Critério de pronto: PR de demo com comentário de diff e check vermelho numa regressão.

## What Changes

- **Composite Action em `action/` (CI-01):** instala a CLI a partir do próprio repositório da Action (com o `uv.lock`), roda a suíte no commit base do PR (num worktree) e no head, compara, gera o relatório Markdown e o HTML, publica o resumo do job e os artefatos (`run.json` das duas runs, relatórios) e termina com o resultado do gate. Os caminhos que disparam a suíte ficam no `on.pull_request.paths` do workflow de quem usa (CI-01), como no exemplo da §9.
- **Comentário único no PR (CI-02):** `magistrate github comment` cria ou atualiza, pela API REST do GitHub, um só comentário por suíte no PR, identificado por um marcador HTML; a cada push o mesmo comentário é editado. O corpo é o relatório Markdown com comparação, precedido do resultado do gate e do link para a execução do workflow (onde está o HTML).
- **Gate (CI-03):** `magistrate compare --fail-on-regression` termina com código 3 quando alguma métrica crítica tem veredito `regressed`; a Action propaga esse resultado para o check.
- **Commit na run:** `magistrate run --commit/--branch/--pr` preenche o campo `git` do `run.json` (já existente no contrato e nunca preenchido), para o relatório mostrar de que commit veio cada run.
- **Workflow de demo:** `.github/workflows/magistrate.yml` usa a Action local (`uses: ./action`) na suíte do `examples/simple-agent` para PRs que alteram o agente ou a Action.
- **Contratos:** nenhum contrato muda; `magistrate-contracts` fica em 0.5.0, sem tag.

## Capabilities

### New Capabilities
- `github-action`: a Action composta, o comentário único no PR e o gate do check.

### Modified Capabilities
- `cli`: `run` aceita `--commit`, `--branch` e `--pr`; `compare` aceita `--fail-on-regression`; novo comando `magistrate github comment`.

## Fora de escopo

- Baseline reaproveitada da última run da `main` (CI-04, P1) e orçamento de custo que aborta a execução (CI-05): change 11. Aqui a base é reexecutada a cada PR.
- Os 5 casos que mais regrediram com diff de output (RPT-05): change 14. O comentário lista os casos com problema primeiro, como o relatório da change 7.
- Imagem Docker da Action (§6.1 fala em "CLI em Docker"): a Action composta instala a CLI com `uv` a partir do lock (ver design D1); Docker fica como issue.
- Targets Python em processo cujo pacote não está no ambiente da CLI: a Action cobre os targets shell e HTTP (o caminho do Chronicle, D1 da §14); instalar o pacote do usuário no ambiente fica como issue.
- Publicar a Action no Marketplace e a tag `v1` móvel: quando a v0.1 fechar.
- O GIF do README: precisa de gravação de tela manual; fica como issue, com o link para o PR de demo no README.

## Integração com o Chronicle

Prepara o EV-4 do Chronicle (§7.3: relatório de regressão no CI): o Chronicle usará esta Action, ou a CLI direto, com o seu target shell `chronicle eval-case`. Não muda o protocolo do target nem os contratos. O risco da §13 sobre Action em repositório privado vale aqui: o README documenta a liberação em *Settings → Actions → General → Access*.

## Impact

- **Código novo:** `action/action.yml` e `action/run.sh`; `packages/core/src/magistrate/github.py` (cliente do comentário) e `packages/core/src/magistrate/cli_github.py`; `.github/workflows/magistrate.yml`; testes em `tests/`.
- **Alterado:** `cli_run.py` (`--commit`, `--branch`, `--pr`), `cli_compare.py` (`--fail-on-regression`), `cli.py` (grupo `github`).
- **Documentação:** ADR-0009 (Action composta, base reexecutada, comentário e gate), `docs/github-action.md`, `docs/adr/README.md`, `README.md`.
