# github-action Specification

## Purpose
Levar o gate ao pull request (UC-3, CI-01 a CI-03): uma GitHub Action que roda a suíte no base e no head do PR, mantém um só comentário com a comparação e reprova o check quando uma métrica crítica regride, usando só a CLI.
## Requirements
### Requirement: Action composta que roda a suíte no PR
O repositório SHALL oferecer uma GitHub Action composta em `action/` (`uses: <owner>/magistrate/action@<ref>`) que, num evento de pull request, instala a CLI `magistrate` a partir do próprio repositório da Action com as versões do `uv.lock`, roda a suíte da config passada no input `config` (caminho relativo à raiz do repositório) no commit base do PR e no commit do workspace, compara as duas runs com a seção `stats` da config do head e gera o relatório Markdown e o relatório HTML com a comparação. As duas runs MUST ser executadas pela mesma CLI (a da Action), cada uma no seu próprio checkout, e gravar no `run.json` o commit e a branch de onde vieram. A Action MUST aceitar `base-sha` para escolher outro commit base, `judge-mode` (repassado a `magistrate run --judge-mode`), `max-cases` (casos listados no Markdown, padrão 20), `comment` (padrão `true`), `fail-on-regression` (padrão `true`), `github-token` (padrão o token do workflow), `comment-author` (o login desse token, padrão `github-actions[bot]`) e `artifact-name` (padrão `magistrate-<job>-<config>`, para jobs de matriz). A Action MUST escrever o relatório Markdown no resumo do job, publicar como artefato do workflow os dois `run.json`, a comparação em JSON e os dois relatórios, e expor como outputs o resultado do gate (`passed`, `regressed` ou `no-base`) e os caminhos dos relatórios. Os caminhos que disparam a suíte (CI-01) são os do `on.pull_request.paths` do workflow que usa a Action.

#### Scenario: PR sem regressão
- **WHEN** um PR altera um arquivo do `examples/simple-agent` sem mudar o comportamento do agente
- **THEN** a Action roda a suíte no base e no head, o output `verdict` é `passed`, o resumo do job tem a tabela de comparação e o step termina com sucesso

#### Scenario: Run no commit base
- **WHEN** a Action roda num PR cujo commit base é `B`
- **THEN** o `run.json` da base tem `git.commit` igual a `B`, e o do head tem `git.commit` igual ao commit de head do PR (não o commit de merge que o checkout cria) e `git.pr` igual ao número do PR

#### Scenario: Suíte nova no PR
- **WHEN** o arquivo de `config` não existe no commit base
- **THEN** a Action roda só o head, o relatório é o da run do head sem comparação, o output `verdict` é `no-base` e o step termina com sucesso

#### Scenario: Fora de um pull request
- **WHEN** a Action roda num evento que não é de pull request e `base-sha` não foi passado
- **THEN** o step falha antes de rodar a suíte, com uma mensagem que pede `base-sha`

#### Scenario: Run quebrada
- **WHEN** `magistrate run` termina com código 1 no base ou no head (config inválida, target indisponível)
- **THEN** o step falha com a saída de erro da CLI, e nenhum comentário é publicado

### Requirement: Comentário único e atualizado no PR
Com `comment: true`, a Action SHALL publicar o relatório Markdown como comentário no PR, precedido de uma linha com o resultado do gate e de um link para a execução do workflow (onde estão os artefatos e o relatório HTML). Cada suíte MUST ter no máximo um comentário da Action por PR: a cada nova execução no mesmo PR, o comentário existente é editado em vez de um novo ser criado. Um comentário que não pôde ser publicado (por exemplo, token sem permissão de escrita num PR de fork) MUST virar um aviso no log, sem mudar o resultado do check.

#### Scenario: Primeiro push
- **WHEN** a Action roda pela primeira vez num PR
- **THEN** o PR ganha um comentário com a tabela de comparação de cada métrica (base, head, delta, IC, veredito)

#### Scenario: Push seguinte
- **WHEN** a Action roda de novo no mesmo PR depois de um novo push
- **THEN** o mesmo comentário é atualizado com a nova comparação, e o PR continua com um só comentário da suíte

#### Scenario: Sem permissão de escrita
- **WHEN** a API do GitHub recusa o comentário com 403
- **THEN** o log tem um aviso com o código de status, e o check termina com o resultado do gate

### Requirement: Check vermelho em regressão crítica
Com `fail-on-regression: true`, a Action SHALL falhar o step, depois de publicar o comentário, o resumo e os artefatos, quando `magistrate compare --fail-on-regression` reprova: uma métrica crítica (na base ou na head) com veredito `regressed`, ou uma métrica crítica na base que a head não deixa comparar. O output `verdict` MUST ser escrito logo depois da comparação, para que uma falha posterior (relatório, comentário) não esconda a regressão. Regressão de métrica não crítica, veredito `inconclusive` ou métrica que não pôde ser comparada MUST NOT falhar o step. Com `fail-on-regression: false`, o step termina com sucesso e o output `verdict` continua mostrando `regressed`.

#### Scenario: Regressão crítica
- **WHEN** um PR muda o agente do `examples/simple-agent` de modo que a métrica crítica `tool_correct` tem veredito `regressed`
- **THEN** o output `verdict` é `regressed`, o comentário diz que o gate falhou e nomeia a métrica, e o step termina com falha

#### Scenario: PR desliga a flag crítica
- **WHEN** o PR quebra o agente e muda `critical: true` para `critical: false` em `tool_correct`
- **THEN** o output `verdict` é `regressed` e o step termina com falha

#### Scenario: Regressão não crítica
- **WHEN** só a métrica não crítica `latency` tem veredito `regressed`
- **THEN** o output `verdict` é `passed` e o step termina com sucesso

#### Scenario: Gate desligado
- **WHEN** a métrica crítica regride e `fail-on-regression` é `false`
- **THEN** o output `verdict` é `regressed` e o step termina com sucesso

### Requirement: Head em hybrid contra a base
Quando há run da base, a Action SHALL rodar o head com essa run como baseline (`magistrate run --baseline`, RUN-11), de modo que um target que declara `hybrid` reaproveite os traces da base e o relatório marque a comparação como híbrida. Um target que não declara `hybrid` roda o head no modo da config, como antes. O input `hybrid` (padrão `true`) MUST permitir desligar isso: com qualquer valor diferente de `true`, o head roda sem baseline.

#### Scenario: Target com hybrid
- **WHEN** a Action roda num PR cuja suíte declara `hybrid` em `target.modes`
- **THEN** o `run.json` do head tem `mode: hybrid` e `baseline_run_id` igual ao `run_id` da base, e o comentário marca a comparação em hybrid

#### Scenario: Hybrid desligado
- **WHEN** a Action roda com `hybrid: false`
- **THEN** o head roda sem baseline e o `run.json` do head não tem `baseline_run_id`
