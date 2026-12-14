## Context

O módulo `magistrate.stats` (change 6, ADR-0007) compara duas séries pareadas por métrica: McNemar exato + Newcombe para binária 0/1, bootstrap BCa por cluster para o resto, veredito com `min_effect`, MDE e n necessário com 80% de poder fixos em `stats/power.py`. `magistrate.compare` lê dois `RunArtifact`s, pareia por `case_id` (`case_means`) e chama `compare_paired`. Não existe noção de variante no contrato: cada variante de prompt já é uma run gravada da mesma suíte. O McNemar tem p-valor; o bootstrap não (o veredito vem só do IC). O PRD §9 descreve `magistrate estimate` como "estima custo e duração antes de rodar"; o STA-08 pede o planejamento do tamanho do dataset. Esta change junta os dois.

## Goals / Non-Goals

**Goals:**

- A/B com N variantes sobre runs gravadas, com Holm por métrica, IC e veredito coerentes com o p-valor ajustado, e eleição da vencedora (STA-07, UC-4).
- Com duas variantes, o resultado do `compare` (no bootstrap, o mesmo veredito ou `inconclusive`, ver D4).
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

Holm decide por p-valores, mas o produto mostra IC e veredito. Para não contradizer o p-valor (mesmo princípio da ADR-0007), cada par é recomparado com `compare_paired` no nível do seu passo, `1 - α/(m-k+1)`: o IC mostrado, o MDE e o n necessário são os desse nível, e o veredito final é o da comparação nesse nível **e** o p-valor ajustado menor que `α`. As duas condições divergem quando Holm parou num passo anterior ou quando o teste que dá o p-valor e o IC discordam na fronteira; nos dois casos o par fica `inconclusive`, e a saída mostra o p-valor ajustado que explica. Exigir as duas é só mais conservador que Holm sozinho, então o erro de família continua controlado. Com m = 1 o nível é `confidence` e o p ajustado é o bruto (ver D4 para a diferença no bootstrap). Alternativa descartada: IC simultâneo de Bonferroni para todos os pares, que pode incluir o zero num par que Holm rejeita.

### D4. P-valor do bootstrap: teste de aleatorização por troca de sinal

Holm precisa de p-valores **válidos** para o bootstrap (o McNemar exato já tem). Opções: (a) inverter o próprio BCa (o menor `α` em que o intervalo exclui o zero); (b) teste t pareado; (c) teste de aleatorização por troca de sinal das diferenças por caso. A primeira implementação usou **(a)**, coerente por construção com o IC, e a simulação A/A/A mostrou o problema: o BCa é liberal em n pequeno (≈ 5,4% a 6% de rejeição por teste bilateral a 95% em n=30), e o Holm sobre esses p-valores deu erro de família de ≈ 8,2% (2.900 simulações, n=30, 3 variantes), contra 5% prometidos. Escolhida **(c)**: sob H0 de A/A as diferenças pareadas são simétricas em torno de zero, então trocar os sinais ao acaso é exato (p = (1 + #{|média trocada| ≥ |média observada|}) / (B + 1), com B = `stats.resamples` e a seed da config); com ele o erro de família medido foi ≈ 5,1% nas mesmas 2.900 simulações, dentro do erro de Monte Carlo. (b) deu números parecidos, mas supõe normalidade das diferenças, e (c) não supõe nada além da simetria sob H0.

O teste de aleatorização é usado **só no A/B**, para ordenar e ajustar os p-valores de Holm. O `compare` não muda: continua sem p-valor no bootstrap (o veredito vem do IC), e o IC, o MDE e o veredito de cada par no A/B continuam os do `compare_paired` no nível do passo. Consequência para D3: com duas variantes, delta, IC, MDE e p-valor do McNemar são os do `compare`; no bootstrap o veredito é o do `compare` **ou** `inconclusive`, quando o teste de aleatorização não rejeita (o A/B é um pouco mais conservador onde o BCa é liberal). Taxas observadas (1000 simulações, n=30, 3 variantes, seeds 7 e 8): erro de família com Holm de 4,2% e 3,7%, contra 12,6% e 13,0% sem correção; o teste fixa o limite 0,05 + 2·√(0,05·0,95/1000) e menos da metade do erro sem correção. O BCa liberal em n pequeno no próprio `compare` é registrado na ADR-0017 e vira issue de follow-up (o gate da §11 mede só `regressed` unilateral e passa).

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
- `stats/randomization.py` (puro): `sign_flip_p_value(differences, resamples, rng)`; `stats/intervals.py` e `stats/compare.py` ficam como estavam antes da change.
- `compare.py`: extrai a validação de comparabilidade e os valores pareados de `_compare_metric` para uma função reusável (`paired_values(name, base, head) -> PairedValues | problem`), sem mudar a saída do `compare`.
- `ab.py`: `compare_variants(variants, stats, decision_metric) -> VariantComparison` (dataclasses congeladas); `cli_ab.py` imprime tabela ou JSON.
- `estimate.py`: `plan(runs, effect, power, variants, stats, metrics) -> Plan`; `cli_estimate.py`.
- Nada em `magistrate-contracts`: o resultado do `ab` e do `estimate` é saída de CLI, não artefato versionado (o `--json` é documentado em `docs/stats.md`). Sem bump de versão nem tag.

### D11. ADR e PRD

Nova **ADR-0017** (Holm por métrica, veredito no nível do passo, p-valor por aleatorização, fontes de variância do plano, resultados da simulação). PRD §9 ganha a linha do `magistrate ab` e o `estimate` passa a citar STA-08; não muda escopo (UC-4 e STA-07/08 já estão no PRD).

## Risks / Trade-offs

- [Teste de aleatorização custa B × n por par] → em blocos de memória limitada, como o bootstrap; segundos com K ≤ 6.
- [Recomparar cada par no nível do passo dobra o bootstrap no A/B] → K pequeno (2 a 6 variantes); o custo cresce com K² e continua em segundos.
- [`repetitions` subestima a variância quando o efeito da mudança varia por caso] → a saída marca a fonte e o `docs/stats.md` recomenda duas runs (`paired`) quando existem.
- [O A/B com duas variantes pode ser mais conservador que o `compare` no bootstrap] → documentado (D4); é o lado certo, porque o BCa é liberal em n pequeno.
- [O `compare` continua com o BCa liberal em n pequeno no bilateral] → fora do escopo (mudaria o gate e a calibração da ADR-0007); issue de follow-up.
