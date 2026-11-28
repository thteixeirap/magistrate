# 0009. Forma da GitHub Action, comentário no PR e código do gate

- **Status:** Aceito
- **Data:** 2026-11-28
- **Change:** `openspec/changes/github-action`

## Contexto e problema

A v0.1 termina com o gate no PR (UC-3, CI-01 a CI-03): rodar a suíte, comentar o diff e reprovar
o check numa regressão crítica. A CLI já faz `run`, `compare` e `report`; falta escolher como a
Action roda a CLI, de onde vem a base, como manter um só comentário por PR e como a CLI diz à
Action que o gate falhou. A baseline reaproveitada da `main` (CI-04) é da change 11.

## Critérios de decisão

- Toda decisão em Python testado; nenhum teste chama a rede ou o GitHub.
- O target shell do Chronicle (`chronicle eval-case`) precisa das ferramentas do próprio runner.
- O mesmo `run.json` local e no CI, com versões travadas.
- Nenhum comentário de outro usuário pode ser sobrescrito.
- Cadeia de suprimentos pequena: actions de terceiros fixadas por SHA.

## Opções consideradas

Forma: (1) Action Docker com a CLI na imagem (o que a §6.1 do PRD sugeria); (2) Action composta
que instala a CLI com `uv` a partir do `uv.lock` do repositório da Action.

Base: (1) reexecutar a suíte no commit base, num worktree; (2) baixar o `run.json` da última run da
`main` (CI-04).

Comentário: (1) `actions/github-script` ou uma Action de "sticky comment"; (2) um comando da CLI
(`magistrate github comment`) sobre `httpx`.

Gate: (1) a Action lê o JSON da comparação e decide; (2) `compare --fail-on-regression` com um
código de saída próprio.

## Decisão

- **Forma: opção 2.** Um container Docker não tem o Python nem as ferramentas do runner, o que
  quebra targets shell como o do Chronicle, e construir a imagem a cada execução (ou manter um
  registry) custa mais que um `uv sync --frozen`. A CLI fica num ambiente em `$RUNNER_TEMP`, fora
  do `PATH`, para não trocar o `python` dos targets. O que a §6.1 queria se mantém: a Action só
  chama a CLI, com versões travadas.
- **Base: opção 1** até a change 11. As duas runs usam a mesma CLI (a da Action), então a diferença
  medida é a do agente. Sem a config no commit base, o relatório é só do head (`no-base`).
- **Comentário: opção 2.** Um marcador HTML (`<!-- magistrate:comment:<chave> -->`, a chave é o
  caminho da config) identifica o comentário, e só um comentário com o marcador **e** escrito pelo
  `github-actions[bot]` é editado. A busca segue a paginação só no host da API, porque o token vai
  em todo request. O corpo é truncado em 65 000 caracteres. Falha ao comentar (PR de fork, token
  somente leitura) é aviso: o gate não depende do comentário.
- **Gate: opção 2.** Código 3 quando uma métrica crítica tem `regressed`, distinto de 1 (erro) e 2
  (uso), para a Action separar "regrediu" de "quebrou". Crítica é a métrica marcada na base ou na head, e uma
  métrica crítica na base que a head não deixa comparar também reprova: a Action usa a config do
  head, e sem isso o PR desligaria o próprio gate. `inconclusive` não reprova. O JSON da comparação
  ganha `critical_regressions` e `critical_uncompared`.
- **Orquestração.** `action/run.sh` recebe tudo por variáveis de ambiente e é testado de ponta a
  ponta num repositório git temporário; o `action.yml` só instala, chama o script, publica os
  artefatos e, no último step, aplica o código de saída. Nenhum `${{ inputs.* }}` entra num corpo
  `run:` (injeção de shell).
- **Proveniência.** `magistrate run --commit/--branch/--pr` preenche o `git` do `run.json`, que o
  contrato já tinha; a Action passa cada lado explicitamente, porque `GITHUB_SHA` é o do head.

### Consequências

- Boa: o check, o comentário e o relatório vêm da mesma CLI que se roda localmente, e o
  comportamento inteiro da Action é testado sem rede.
- Ruim: a base é reexecutada a cada push (custo e tempo dobrados) até a change 11; um target
  Python em processo precisa do pacote do usuário no ambiente da CLI, o que a Action ainda não faz.
- Neutra: publicar no Marketplace e a tag móvel `v1` ficam para o fim da v0.1; uma imagem Docker
  pode voltar como alternativa se algum usuário precisar.
