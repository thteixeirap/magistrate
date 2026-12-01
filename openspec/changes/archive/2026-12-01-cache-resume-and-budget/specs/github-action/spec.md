## MODIFIED Requirements

### Requirement: Action composta que roda a suíte no PR
O repositório SHALL oferecer uma GitHub Action composta em `action/` (`uses: <owner>/magistrate/action@<ref>`) que, num evento de pull request, instala a CLI `magistrate` a partir do próprio repositório da Action com as versões do `uv.lock`, obtém a run da base (o artefato de baseline do commit base, requisito "Baseline da main reaproveitada", ou rodando a suíte da config passada no input `config`, caminho relativo à raiz do repositório, no commit base do PR), roda a suíte no commit do workspace, compara as duas runs com a seção `stats` da config do head e gera o relatório Markdown e o relatório HTML com a comparação. As runs executadas MUST ser executadas pela mesma CLI (a da Action), cada uma no seu próprio checkout, e gravar no `run.json` o commit e a branch de onde vieram. A Action MUST aceitar `base-sha` para escolher outro commit base, `judge-mode` (repassado a `magistrate run --judge-mode`), `max-cases` (casos listados no Markdown, padrão 20), `comment` (padrão `true`), `fail-on-regression` (padrão `true`), `max-cost-usd` (orçamento da execução, padrão sem teto além do da config), `reuse-baseline` (padrão `true`), `github-token` (padrão o token do workflow), `comment-author` (o login desse token, padrão `github-actions[bot]`) e `artifact-name` (padrão `magistrate-<job>-<config>`, para jobs de matriz). A Action MUST escrever o relatório Markdown no resumo do job, publicar como artefato do workflow os dois `run.json`, a comparação em JSON e os dois relatórios, e expor como outputs o resultado do gate (`passed`, `regressed` ou `no-base`) e os caminhos dos relatórios. Os caminhos que disparam a suíte (CI-01) são os do `on.pull_request.paths` do workflow que usa a Action.

#### Scenario: PR sem regressão
- **WHEN** um PR altera um arquivo do `examples/simple-agent` sem mudar o comportamento do agente
- **THEN** a Action obtém a run da base e roda a suíte no head, o output `verdict` é `passed`, o resumo do job tem a tabela de comparação e o step termina com sucesso

#### Scenario: Run no commit base
- **WHEN** a Action roda num PR cujo commit base é `B`
- **THEN** o `run.json` da base tem `git.commit` igual a `B`, e o do head tem `git.commit` igual ao commit de head do PR (não o commit de merge que o checkout cria) e `git.pr` igual ao número do PR

#### Scenario: Suíte nova no PR
- **WHEN** o arquivo de `config` não existe no commit base e não há artefato de baseline do commit base
- **THEN** a Action roda só o head, o relatório é o da run do head sem comparação, o output `verdict` é `no-base` e o step termina com sucesso

#### Scenario: Fora de um pull request
- **WHEN** a Action roda num evento que não é `pull_request` nem `push` e `base-sha` não foi passado
- **THEN** o step falha antes de rodar a suíte, com uma mensagem que pede `base-sha`

#### Scenario: Run quebrada
- **WHEN** `magistrate run` termina com código 1 no base ou no head (config inválida, target indisponível)
- **THEN** o step falha com a saída de erro da CLI, e nenhum comentário é publicado

## ADDED Requirements

### Requirement: Baseline da main publicada e reaproveitada
Num evento `push`, a Action SHALL rodar a suíte só no workspace, com o commit e a branch no `run.json`, e publicar esse `run.json` como artefato `magistrate-baseline-<config>-<sha>` (com `<config>` normalizado como no nome padrão de `artifact-name`; com `judge-mode` preenchido, `magistrate-baseline-<config>-<judge-mode>-<sha>`, para nunca reaproveitar uma baseline de outro modo de juiz), sem comparar nem comentar. Num pull request, com `reuse-baseline: true`, a Action MUST procurar o artefato de baseline do commit base (`magistrate github fetch-run --commit <base> --branch <branch base>`, que precisa da permissão `actions: read`) e, quando ele existe e é válido, usá-lo como run da base sem rodar a suíte no commit base. Sem artefato, ou com erro na busca, a Action MUST rodar a base como antes; um erro na busca MUST virar um aviso no log.

#### Scenario: Push na main
- **WHEN** a Action roda num `push` do commit `M` na `main`
- **THEN** o artefato `magistrate-baseline-<config>-M` tem um `run.json` com `git.commit` igual a `M`, e nenhum comentário é publicado

#### Scenario: PR com baseline publicada
- **WHEN** a Action roda num PR cujo commit base `M` tem o artefato de baseline
- **THEN** a suíte não é executada no commit base, a comparação usa esse `run.json` como base, e o head roda com ele como `--baseline`

#### Scenario: PR sem baseline publicada
- **WHEN** o commit base não tem artefato de baseline
- **THEN** a Action roda a suíte no commit base, como antes

### Requirement: Orçamento de custo na Action
Com o input `max-cost-usd`, a Action SHALL limitar o custo da execução inteira: a run da base recebe o teto inteiro e a do head recebe o teto menos o que a base gastou (zero quando a base veio do artefato). Estourado o teto, o step MUST falhar com uma mensagem que diz que o orçamento de custo foi estourado, sem comparar nem comentar, e os artefatos já produzidos MUST continuar sendo publicados.

#### Scenario: Orçamento estourado no head
- **WHEN** `max-cost-usd` é 1, a base gastou 0,7 e o head passa de 0,3
- **THEN** o head é abortado, o step falha com a mensagem de orçamento, e nenhum comentário é publicado
