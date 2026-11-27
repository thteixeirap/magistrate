## Context

O `run.json` já guarda, por caso e repetição, os scores de cada métrica e, por métrica, a definição resolvida (`type`, `direction`, `critical`, juiz). `Aggregate.ci` e `StatsConfig` (`method`, `resamples`, `confidence`, `min_effect`, `seed`) existem nos contratos desde a `contracts-v1`, sem uso. `metrics.aggregate.case_means` já faz a média das repetições por caso. O PRD fixa a stack (NumPy e SciPy, bootstrap vetorizado próprio, §6.1) e um módulo `stats` puro (§6). Ver proposal.md para a motivação.

## Goals / Non-Goals

**Goals:**
- Um núcleo estatístico puro, testável com arrays, que a change 7 (relatórios), a 8 (gate) e a 10 (simulação do replay híbrido) reaproveitam sem mudanças.
- Vereditos honestos em n pequeno: nunca `improved` numa regressão, e `inconclusive` sempre com MDE e n necessário.
- Calibração rápida o bastante para rodar em todo `make check` (alvo: menos de 30 s).

**Non-Goals:**
- Publicar o resultado da comparação como contrato. Ele é interno (dataclasses) até a change 7 decidir o formato do relatório.
- Gate e código de saída por veredito.

## Decisions

### D1. Módulo `magistrate.stats` puro; `magistrate.compare` faz o pareamento

`stats` recebe arrays já pareados e uma `StatsConfig`; não lê arquivo nem conhece `RunArtifact`. `magistrate.compare` lê as duas runs, resolve definições, pareia por `case_id` e chama `stats`. Alternativa: um único módulo que recebe `RunArtifact`s; rejeitada porque a simulação (STA-09) e a change 10 querem chamar o teste com arrays sintéticos, sem montar runs.

### D2. Unidade de reamostragem é o caso, com as repetições já em média

A média das repetições de cada caso é o valor do cluster; o bootstrap reamostra esses valores (STA-03). Alternativa: bootstrap em dois estágios (casos e, dentro deles, repetições); rejeitada por custo e porque, para a média, reamostrar só o nível de cima já é conservador. Consequência: o `n` da comparação é o número de casos pareados.

### D3. Binária com McNemar exato **e** Newcombe; o veredito exige os dois

Newcombe dá o IC da diferença (o PR mostra o intervalo); o McNemar dá o p-valor exato. Em tabelas pequenas os dois podem discordar por pouco. Exigir os dois para `regressed`/`improved` deixa o veredito mais conservador do que só o IC (STA-04 continua valendo: "só quando" o IC está do lado ruim) e evita mostrar um p-valor de 0,07 ao lado de `regressed`. Alternativa: só o IC; rejeitada pela inconsistência visível.

### D4. Binária com repetições que discordam cai para o bootstrap

Com repetições, a média por caso de uma métrica binária é uma proporção, e o McNemar não se aplica. `auto` usa o bootstrap por cluster nesse caso; `method: mcnemar` recusa a métrica com o motivo. Alternativa: arredondar a média do caso; rejeitada porque descarta informação e muda o resultado conforme o número de repetições.

### D5. MDE binário pelo poder exato do McNemar

A primeira versão usava a fórmula de Connor (1987) e, na simulação, detectava só 58% a 68% das regressões do tamanho do MDE informado (deveria ser 80%), porque a aproximação normal ignora a discretude do teste exato em n pequeno. O MDE passa a ser o menor efeito cujo poder exato (soma sobre o número de discordantes) chega a 80%, com o ruído estimado pelos discordantes simétricos `2 × min(b, c) / n`: os pares que trocam ao acaso se dividem igualmente entre os dois lados, e o efeito soma pares do lado ruim. Sem nenhum discordante, o MDE é o de uma regressão perfeitamente limpa (cerca de 0,25 em n=30), nunca zero. Acima de 200 mil pares, volta para Connor, que ali é exato o bastante. Contínua: aproximação t pareada, `(t_{1-α/2} + t_{0,8}) × sd / √n`. O poder é fixo em 80%, sem opção de config (STA-08 trata do planejamento completo).

### D6. Seed padrão 0, gerador novo por métrica

`StatsConfig.seed` é opcional no contrato; STA-06 pede seed fixa. Sem seed, o core usa 0 (`DEFAULT_SEED`), e o JSON da comparação mostra a seed efetiva. Cada métrica cria o seu `numpy.random.Generator` a partir da seed, então o resultado de uma métrica não depende de quantas vieram antes. Alternativa: mudar o padrão do contrato para 42; rejeitada porque mexe no `config_hash` de toda config existente sem ganho.

### D7. BCa com aceleração por jackknife e blocos de memória limitada

Réplicas em blocos de até 2 milhões de índices; viés corrigido pela fração de réplicas abaixo da estimativa (empates contam meio), limitada a `[1/(B+1), B/(B+1)]` para não virar infinito; aceleração pelo jackknife da média. Valores constantes dão um intervalo de um ponto; por isso o bootstrap só dá veredito a partir do n mínimo de um teste do sinal exato (6 a 95%). O intervalo é alargado para conter a estimativa pontual.

### D8. `magistrate compare` sem gate

Código 0 sempre que a comparação sai. A change 8 decide o código de saída do gate a partir de `gate.fail_on`. A config é opcional: `run.json` não guarda a `StatsConfig`, então quem compara diz qual usar (ou aceita os padrões).

### D9. Métrica incomparável vira linha com motivo, não erro

Métrica só numa run, com `type` ou `direction` diferentes, ou run anterior a `contracts 0.4.0` (sem definições): aparece sem veredito, com o motivo. Juiz ou `kind` diferentes geram só uma nota: mudar o juiz pode ser o próprio PR. Suítes diferentes são erro (código 1).

### D10. Cenários de referência da calibração

A calibração (STA-09) simula dois cenários, registrados na ADR-0007:
- **Contínua:** média por caso ~ Beta(5, 2), cada run soma ruído N(0; 0,1) e corta em [0, 1]; regressão de `d` subtrai `d` de cada caso na head.
- **Binária:** 90% dos casos estáveis (p = 0,99 ou 0,01, com 75% passando) e 10% instáveis (p ~ U(0,2; 0,8)); regressão de `d` quebra (p = 0) uma fração `d / média(p)` dos casos na head.

As metas da §11 são verificadas assim: A vs A ≤ 5% `regressed` nos dois cenários e nos dois n; 5 pp em n=200 ≥ 95% na contínua; em n=30, regressão do tamanho do MDE detectada em ≥ 70% (nominal 80%) e `improved` ≤ 1% sob qualquer regressão injetada. Na binária, 5 pp em n=200 **não** chega a 95% com esse ruído (cerca de 54%; o n necessário fica perto de 400): o teste registra o poder observado e o MDE, e a ADR explica por quê. É a razão da decisão D6 do PRD (métrica contínua como crítica) e do replay híbrido (change 10), não uma falha do teste. 400 simulações por célula e 2000 réplicas de bootstrap mantêm o erro de Monte Carlo em torno de 1 pp e o tempo abaixo do alvo.

### Contratos e ADR

Nenhum contrato novo ou alterado: `Aggregate.ci` passa a ser preenchido, e `schema_version` continua 1; `magistrate-contracts` fica em 0.5.0. A change exige a ADR-0007 (método estatístico e calibração).

## Risks / Trade-offs

- [BCa subcobre em n pequeno (cerca de 93% em n=30)] → o veredito binário usa Newcombe e McNemar; na contínua, a calibração mostra falso positivo abaixo de 5% mesmo assim.
- [`min_effect` único, nas unidades de cada métrica (0,02 é 2 pp numa binária e US$ 0,02 em `cost`)] → documentado em `docs/stats.md`; issue para `min_effect` por métrica.
- [Poder exato não é monotônico em n (teste discreto)] → o n necessário é o primeiro n que atinge 80% numa busca binária; documentado como aproximado.
- [NumPy e SciPy aumentam a instalação do core] → previstos na stack da §6.1; os contratos continuam só com pydantic (teste de fronteira).
- [Meta binária de 5 pp em n=200 não é atingida no cenário de referência] → registrado na ADR-0007 e no PR; a meta vale para a métrica contínua de referência.
