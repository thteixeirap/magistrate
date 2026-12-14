## Why

Hoje o Magistrate compara só duas runs (`magistrate compare base head`). O caso de uso UC-4 do PRD (§3) pede outra coisa: comparar **N variantes** de prompt no mesmo dataset e eleger a melhor com significância. Com N variantes há N(N-1)/2 comparações por métrica, e sem correção a chance de um falso "melhorou" cresce com cada par (com 4 variantes e 6 pares, chega perto de 26% em vez de 5%). O STA-07 pede a correção de Holm-Bonferroni para isso.

O STA-08 pede a outra metade do planejamento: hoje cada comparação já diz o MDE e o n necessário (STA-05), mas só **depois** de rodar. Antes de montar um dataset ou de lançar um A/B, o time quer saber quantos casos precisa para enxergar um efeito `d`, com que poder, e quanto isso vai custar. A decisão D4 do PRD (§14) adiou essa análise de poder completa para a v0.2. É a change 17 do §12 (v0.2), com o critério de pronto "A/B com N variantes e correção de Holm; `magistrate estimate`".

## What Changes

- **STA-07, A/B com N variantes:** novo comando `magistrate ab <run> <run> [<run>...] [--metric <nome>] [-c config] [--json]`. Cada argumento é uma run gravada, com rótulo opcional (`rotulo=caminho-ou-run_id`); todas têm de ser da mesma suíte. Para cada métrica, o comando compara todos os pares de variantes com a comparação pareada que já existe (McNemar exato ou bootstrap BCa por cluster, STA-02/STA-03) e aplica a correção de **Holm-Bonferroni** à família de comparações da métrica. Cada par traz o delta, o IC no nível do seu passo de Holm, o p-valor bruto, o p-valor ajustado, o veredito corrigido, o MDE e o n necessário. Na métrica de decisão (`--metric`, ou a primeira métrica crítica, ou a primeira métrica), o comando **elege a vencedora**: a variante melhor que todas as outras com veredito corrigido; senão, diz que não há vencedora e lista as variantes que não ficam significativamente atrás da de maior média. Com duas variantes, os vereditos são os do `compare`.
- **p-valor no bootstrap:** a comparação por bootstrap passa a reportar um p-valor bilateral, definido pela inversão do próprio IC BCa (o menor nível em que o intervalo exclui o zero, com as mesmas réplicas). Holm precisa de p-valores, e assim o p-valor nunca contradiz o IC. O `compare --json` passa a trazer esse `p_value` nas métricas por bootstrap, que antes vinha nulo; os vereditos do `compare` não mudam.
- **STA-08, `magistrate estimate`:** novo comando `magistrate estimate <run> [<run>...] --effect <d> [--metric <nome>] [--power 0.8] [--variants K] [-c config] [--json]`. Ele estima, por métrica, a variância que uma comparação pareada vai enfrentar a partir das runs gravadas (diferenças pareadas entre runs; senão a variância entre repetições do mesmo caso; senão um limite superior sem pareamento, com aviso), e devolve o n necessário para detectar `d` com o poder pedido, o poder e o MDE no n atual, uma curva de poder por n e o custo e a duração projetados de uma run com esse n (pelos totais das runs de referência, como o §9 descreve o comando). Com `--variants K`, o nível é o do passo mais exigente de Holm entre K variantes.
- As funções de poder do módulo `stats` passam a aceitar o poder como parâmetro (hoje fixo em 80%), e ganham o poder da aproximação t pareada; tudo continua puro.
- PRD §9: o comando `magistrate ab` entra na tabela da CLI e a linha do `magistrate estimate` passa a citar o tamanho do dataset (STA-08) além de custo e duração.
- Nova ADR-0017 com o método (Holm, p-valor por inversão do BCa, fontes de variância do planejamento).

## Capabilities

### New Capabilities

- `ab-testing`: comparação de N variantes por métrica com correção de Holm-Bonferroni e eleição da vencedora.
- `power-planning`: planejamento do tamanho do dataset a partir da variância observada em runs gravadas (n necessário, poder, MDE, curva de poder, custo e duração).

### Modified Capabilities

- `stats`: o bootstrap da comparação pareada reporta um p-valor coerente com o IC.
- `cli`: comandos `magistrate ab` e `magistrate estimate`.

## Fora de escopo

- Rodar as variantes: cada variante é uma `magistrate run` gravada (com a sua config ou o seu prompt); o `ab` só compara runs prontas.
- Guardar o resultado do A/B no Postgres, na API ou no dashboard, e a fronteira de Pareto qualidade vs custo entre variantes (DSH-03, change 20).
- A/B na GitHub Action e no comentário do PR: o gate continua sendo base vs head.
- Correção de múltiplas comparações **entre métricas** (cada métrica é uma família, como no `compare`).
- Torneio com o juiz pareado (Bradley-Terry) e testes sequenciais.
- Planejar a troca entre mais casos e mais repetições por caso: o `estimate` planeja casos, mantendo as repetições das runs de referência.

## Integração com o Chronicle

Nenhum requisito marcado [C] muda e nada muda em `magistrate-contracts` (sem tag nova). O Chronicle ganha o `magistrate estimate` para dimensionar os datasets pequenos de tarefas (§7.1.1) a partir das runs que já grava, e pode usar o `ab` para comparar variantes de prompt de um agente.

## Impact

- `packages/core`: `magistrate/stats/multiple.py` (Holm, puro), `magistrate/stats/power.py` (poder como parâmetro, poder contínuo), `magistrate/stats/intervals.py` e `magistrate/stats/compare.py` (p-valor do bootstrap), `magistrate/ab.py` (pares, Holm por métrica e vencedora sobre `RunArtifact`s), `magistrate/estimate.py` (fontes de variância, poder e projeção de custo), `magistrate/cli_ab.py`, `magistrate/cli_estimate.py` e o registro no `cli.py`; `magistrate/compare.py` expõe a extração dos valores pareados para ser reusada.
- Testes em `tests/stats/` (Holm, p-valor do bootstrap, poder, simulação do erro de família em A/A/A e do poder planejado) e testes de CLI, sem LLM real nem rede.
- Docs: `docs/stats.md`, ADR-0017, PRD §9, README.
