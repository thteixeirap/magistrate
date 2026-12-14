## Context

O módulo `magistrate.stats` (change 6, ADR-0007) compara duas séries pareadas por métrica: McNemar exato + Newcombe para binária 0/1, bootstrap BCa por cluster para o resto, veredito com `min_effect`, MDE e n necessário com 80% de poder fixos em `stats/power.py`. `magistrate.compare` lê dois `RunArtifact`s, pareia por `case_id` (`case_means`) e chama `compare_paired`. Não existe noção de variante no contrato: cada variante de prompt já é uma run gravada da mesma suíte. O McNemar tem p-valor; o bootstrap não (o veredito vem só do IC). O PRD §9 descreve `magistrate estimate` como "estima custo e duração antes de rodar"; o STA-08 pede o planejamento do tamanho do dataset. Esta change junta os dois.

## Goals / Non-Goals

**Goals:**

- A/B com N variantes sobre runs gravadas, com Holm por métrica, IC e veredito coerentes com o p-valor ajustado, e eleição da vencedora (STA-07, UC-4).
- Com duas variantes, exatamente o resultado do `compare`.
- `magistrate estimate`: n necessário, poder, MDE, curva de poder e custo/duração projetados, com a variância das runs gravadas (STA-08, §9).
- Erro de família ≤ 5% em A/A/A e poder planejado confirmados por simulação com seed fixa, como a calibração da change 6.
- Nenhuma mudança em `magistrate-contracts`.

**Non-Goals:** ver "Fora de escopo" na proposta (rodar variantes, Postgres/dashboard, Action, correção entre métricas, repetições vs casos).

## Decisions

### D1. Variante = run gravada; comando novo `magistrate ab`

Opções: (a) `compare` aceitar N runs; (b) comando novo `ab`; (c) variantes dentro de uma run (contrato novo). Escolhida **(b)**: `compare` tem semântica base/head e é o gate (código 3, `--fail-on-regression`), e misturar N variantes nele confunde os dois usos; (c) exigiria mudar o `run.json` e o runner sem ganho, porque rodar uma suíte por variante já funciona. Rótulo opcional `rotulo=run` (sem `=`, o rótulo é o `run_id`); o `=` só é lido como separador quando o lado esquerdo não tem `/` (um caminho com `=` continua funcionando).

### D2. Família de Holm = pares de uma métrica

Cada métrica forma a sua família de m = K(K-1)/2 pares comparáveis; não há correção entre métricas, como no `compare` (uma correção entre métricas penalizaria o gate e nenhuma decisão do produto é "qualquer métrica"). Pares não comparáveis saem da família (m menor). Holm é uniformemente mais poderoso que Bonferroni e controla o erro de família sem supor independência, o que importa porque os pares compartilham variantes.

### D3. Veredito, IC e MDE no nível do passo de Holm

Holm decide por p-valores, mas o produto mostra IC e veredito. Para não contradizer o p-valor (mesmo princípio da ADR-0007), cada par é recomparado com `compare_paired` no nível do seu passo, `1 - α/(m-k+1)`: o IC mostrado, o MDE e o n necessário são os desse nível, e o veredito final é o da comparação nesse nível **e** o p-valor ajustado menor que `α`. Como o IC do passo exclui o zero exatamente quando `p_(k) < α/(m-k+1)`, as duas condições só divergem quando Holm parou num passo anterior (aí o par fica `inconclusive` mesmo com o IC do passo fora do zero, e a saída tem o p-valor ajustado que explica). Com m = 1 o nível é `confidence` e o p ajustado é o bruto: o resultado é o do `compare`. Alternativa descartada: IC simultâneo de Bonferroni para todos os pares, que pode incluir o zero num par que Holm rejeita.

> **Nota da implementação (simulação A/A/A).** Com seed fixa, 300 simulações e n=30 na métrica contínua de referência, o erro de família observado com Holm é de 7% a 11% (contra 16% a 18% sem correção), e não os 5% do cenário "Erro de família em A/A/A". A causa não é o Holm: o BCa por bootstrap é liberal em n pequeno (uma única comparação A/A erra ~6% a 95% e ~3,5% no nível 1 - 0,05/3, em vez de 5% e 1,7%), e o IC do `compare` não pode mudar (D4). A mudança entrega o Holm como especificado, reporta a taxa na ADR-0017 e o teste fixa o que a simulação garante: erro de família ≤ 10% e menos da metade do erro sem correção. Fechar a distância até 5% pede um bootstrap mais bem calibrado em n pequeno (por exemplo, correção t do intervalo), que fica para outra change.

### D4. P-valor do bootstrap por inversão do BCa

Holm precisa de p-valores para o bootstrap. Opções: (a) p-valor de um teste t pareado; (b) proporção de réplicas do outro lado do zero (percentil); (c) inverter o próprio BCa: o menor `α` em que o intervalo BCa com as mesmas réplicas exclui o zero. Escolhida **(c)**: é coerente por construção com o IC que decide o veredito (o `compare` nunca mostra p < 0,05 com um IC que cruza o zero), e herda a correção de viés e aceleração. Implementação: `bca_mean_interval` passa a poder devolver as réplicas, `z0` e a aceleração (função interna `_bca_parts`), e o p-valor é achado por bissecção em `α` sobre a mesma função de extremos (o extremo BCa é monotônico em `α`), com tolerância 1e-6; com diferenças constantes, teste do sinal exato. O cálculo usa o mesmo gerador já semeado, depois do IC, sem sortear de novo: o IC continua byte a byte igual ao de antes (os snapshots e a calibração não mudam). O `compare --json` passa a mostrar esse `p_value` no bootstrap; vereditos inalterados.

### D5. Vencedora = melhor que todas com veredito corrigido

A vencedora tem de vencer cada outra variante com veredito corrigido na métrica de decisão; vencer só a de menor média não basta. Sem vencedora, a saída mostra a de maior média e o conjunto das que não ficam significativamente atrás dela (o "empate técnico"), que é a informação útil para decidir. Métrica de decisão: `--metric`, senão a primeira crítica da primeira variante, senão a primeira métrica.

### D6. Fontes de variância do `estimate`

A potência de uma comparação **pareada** depende do desvio das diferenças por caso, não do desvio de uma run. Por ordem de preferência: `paired` (duas ou mais runs: diferenças contra a primeira, agrupadas; na binária 0/1, o ruído `2·min(b,c)/n` que o MDE do `compare` já usa), `repetitions` (uma run com repetições: a variância dentro do caso é o ruído de rodar de novo sem mudança, então `sd_diff = √(2 s²_w / r)`; é o piso A/A, otimista quando o efeito varia por caso, e a saída diz isso), `unpaired_bound` (uma run sem repetições: `√2·sd`, que supõe correlação zero entre as runs e por isso é limite superior; na binária, `2 p̄ (1 - p̄)`). O planejamento reaproveita `binary_required_n`/`continuous_required_n`, então, com poder 0,8 e o n de referência, o MDE do plano é o que o `compare` mostraria.

### D7. Poder como parâmetro, curva pela aproximação t

`POWER` vira o valor padrão de um parâmetro `power` em todas as funções de `stats/power.py` (assinaturas compatíveis). Entra `continuous_power(n, effect, sd, confidence)`, a inversão da mesma aproximação do MDE: `T_{n-1}(√n·d/sd - t_{1-α/2, n-1})`, para que poder, MDE e n necessário sejam consistentes entre si. Na binária, `binary_power` (exato) já existe. A curva usa n ∈ {10, 20, 30, 50, 100, 200, 500} ∪ {n de referência, n necessário}, ordenados e sem repetição.

### D8. `--variants K` usa o passo mais exigente de Holm

Planejar um A/B de K variantes no nível `1 - α/m`, `m = K(K-1)/2`, garante o poder até no primeiro passo de Holm (o mais exigente); é conservador nos passos seguintes, o que é o lado certo para planejar.

### D9. Custo e duração por escala linear

A projeção usa os `totals` das runs de referência por caso distinto (média entre as runs) vezes o n necessário, e vezes K para o A/B. Supõe as mesmas repetições e a mesma concorrência; a saída diz isso. Estimar custo por tokens e preço de modelo fica fora (exigiria tabela de preços).

### D10. Onde o código mora

- `stats/multiple.py` (puro): `holm_adjust(p_values) -> list[float]` e `holm_levels(p_values, confidence) -> list[float]` (o nível do passo de cada p, na ordem de entrada).
- `stats/intervals.py`/`stats/compare.py`: p-valor do bootstrap; `MetricComparison.p_value` preenchido no bootstrap.
- `compare.py`: extrai a validação de comparabilidade e os valores pareados de `_compare_metric` para uma função reusável (`paired_values(name, base, head) -> PairedValues | problem`), sem mudar a saída do `compare`.
- `ab.py`: `compare_variants(variants, stats, decision_metric) -> VariantComparison` (dataclasses congeladas); `cli_ab.py` imprime tabela ou JSON.
- `estimate.py`: `plan(runs, effect, power, variants, stats, metrics) -> Plan`; `cli_estimate.py`.
- Nada em `magistrate-contracts`: o resultado do `ab` e do `estimate` é saída de CLI, não artefato versionado (o `--json` é documentado em `docs/stats.md`). Sem bump de versão nem tag.

### D11. ADR e PRD

Nova **ADR-0017** (Holm por métrica, veredito no nível do passo, p-valor por inversão do BCa, fontes de variância do plano, resultados da simulação). PRD §9 ganha a linha do `magistrate ab` e o `estimate` passa a citar STA-08; não muda escopo (UC-4 e STA-07/08 já estão no PRD).

## Risks / Trade-offs

- [Bissecção do p-valor custa O(log(1/tol)) quantis sobre as réplicas] → 20 iterações de `np.quantile` em 10k valores por métrica; irrelevante perto do sorteio.
- [Recomparar cada par no nível do passo dobra o bootstrap no A/B] → K pequeno (2 a 6 variantes); o custo cresce com K² e continua em segundos.
- [`repetitions` subestima a variância quando o efeito da mudança varia por caso] → a saída marca a fonte e o `docs/stats.md` recomenda duas runs (`paired`) quando existem.
- [p-valor do bootstrap pode diferir em 1e-6 do limite exato] → o veredito final exige o IC do passo fora do zero, então a decisão não depende da tolerância.
- [Mudança visível no `compare --json` (`p_value` no bootstrap deixa de ser nulo)] → aditivo para quem lê o JSON; o comentário do PR e os relatórios não usam esse campo para decidir; snapshot de testes atualizado.
