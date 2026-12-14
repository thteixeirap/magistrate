# 0017. A/B com N variantes (Holm) e planejamento de tamanho

- **Status:** Aceito
- **Data:** 2026-12-14
- **Change:** `openspec/changes/multi-variant-ab-testing-and-power`

## Contexto e problema

O `compare` ([ADR-0007](0007-paired-comparison-stats.md)) compara duas runs. O UC-4 pede N
variantes de prompt no mesmo dataset e a eleição da melhor com significância; com N variantes há
N(N-1)/2 pares por métrica, e sem correção a chance de um falso "melhorou" passa de 5% (cerca de
26% com 4 variantes). O STA-08 pede o outro lado: saber, antes de rodar, quantos casos um efeito
`d` exige e quanto isso custa. Como representar variantes, como corrigir, que IC e veredito
mostrar, de onde tirar a variância do plano e como validar?

## Critérios de decisão

- Nenhuma mudança em `magistrate-contracts`: variante é uma run gravada.
- Com duas variantes, exatamente o resultado do `compare`; o IC do `compare` não muda.
- IC, p-valor e veredito que não se contradizem (princípio da ADR-0007).
- Plano e `compare` concordando entre si (mesmos modelos de poder).
- Testes sem LLM real e sem rede; `magistrate.stats` continua puro.

## Decisão

1. **Variante é uma run gravada; comando novo `ab` (D1).** `compare` tem semântica base/head e é o
   gate (código 3); misturar N variantes nele confunde os dois usos. Rótulo `rotulo=run`.
2. **Holm por métrica (D2).** Cada métrica tem a sua família de m = K(K-1)/2 pares comparáveis;
   sem correção entre métricas, como no `compare`. Holm é mais poderoso que Bonferroni e não
   supõe independência, o que importa porque os pares compartilham variantes.
3. **IC, MDE e veredito no nível do passo de Holm (D3).** Cada par é recomparado com
   `compare_paired` em `1 - α/(m - k + 1)`; o veredito exige isso **e** p ajustado < α. Com m = 1,
   o resultado é o do `compare`. Descartado: IC simultâneo de Bonferroni.
4. **P-valor do bootstrap por aleatorização de sinais (D4).** O McNemar exato já tem p-valor; o
   bootstrap não. A primeira implementação inverteu o BCa (o menor α em que o IC exclui o zero),
   coerente com o IC, e a simulação A/A/A mostrou o problema: o BCa é liberal em n pequeno, e o
   Holm sobre esses p-valores deu 7% a 11% de erro de família. Passou-se a um teste de
   aleatorização por troca de sinal das diferenças por caso: `p = (1 + c) / (B + 1)`, com
   `B = stats.resamples` trocas, `c` as trocas com média absoluta pelo menos a observada, e a
   seed da config (`stats/randomization.py`, puro, em blocos de memória limitada). É exato sob a
   simetria das diferenças em A/A e não supõe normalidade. Usado só no A/B: o `compare` não
   muda (sem p-valor no bootstrap, mesmos IC, MDE e vereditos). Com duas variantes, delta, IC e
   MDE são os do `compare` e o veredito é o dele ou `inconclusive`, quando o teste não rejeita.
   Descartados: inverter o BCa e o teste t pareado (supõe normalidade).
5. **Vencedora = melhor que todas com veredito corrigido (D5).** Sem vencedora, a saída mostra a
   de maior média e as variantes não significativamente atrás dela (o empate técnico).
6. **Fontes de variância do plano (D6).** `paired` (duas ou mais runs: diferenças por caso;
   binária 0/1: `2·min(b,c)/n`), `repetitions` (uma run com repetições: `√(2 s²/r)`, piso A/A,
   otimista) e `unpaired_bound` (`√2·sd`; binária `2p̄(1-p̄)`; limite superior). A potência de uma
   comparação pareada depende do desvio das diferenças, não do de uma run: o limite superior
   ignora o ganho do pareamento e a saída avisa.
7. **Poder como parâmetro, curva pela aproximação t (D7).** `power` entra em todas as funções de
   `stats/power.py` com o padrão de 0,8; `continuous_power` inverte a aproximação do MDE, de modo
   que poder, MDE e n necessário são consistentes. Acima de 20 mil pares, o poder binário usa a
   aproximação normal de Connor (a exata aloca um vetor por par).
8. **`--variants K` usa o passo mais exigente (D8)** e **custo e duração escalam linearmente (D9)**
   a partir dos totais das runs de referência.

## Resultados das simulações

Seeds fixas, 2000 réplicas, métrica contínua de referência da ADR-0007 (Beta(5, 2) com ruído
N(0; 0,1) por run, cortado em [0, 1]).

**Erro de família em A/A/A** (3 variantes idênticas, n = 30, 1000 simulações, 2000 réplicas; o
teste usa a seed 7 e leva cerca de 5 s):

| Seed | Com Holm | Sem correção (algum p bruto < 0,05) |
|---|---|---|
| 7 | 4,2% | 12,6% |
| 8 | 3,7% | 13,0% |

O limite do teste é 0,05 + 2·√(0,05 × 0,95 / 1000) ≈ 6,4% e o erro com Holm fica abaixo dele e
em menos da metade do erro sem correção. Com o p-valor invertido do BCa, a mesma simulação dava
7% a 11% (Holm) contra 16% a 18% (sem correção): uma comparação A/A isolada errava 6,2% a 95% e
3,5% em `1 - 0,05/3`, no lugar de 5% e 1,7%, também em dados normais puros (6,2% em n=30 e 6,0%
em n=60). O BCa liberal em n pequeno continua no `compare` (bilateral), e fica como follow-up
(correção t do intervalo); o gate da §11 mede só `regressed` unilateral e passa.

**Poder planejado.** Para `d` = 0,05 e desvio das diferenças `√2 × 0,1` (a métrica de referência),
o plano pede n = 65. Em 400 simulações com a regressão injetada, 77,8% (seed 17) e 81,0% (seed
18) das comparações saem `regressed`, nenhuma `improved`: o poder planejado de 80% se confirma
(o teste exige pelo menos 70%, como a calibração do MDE da ADR-0007, para absorver o corte em
[0, 1]).

## Opções descartadas

- **`compare` aceitar N runs:** mistura o gate base/head com o A/B.
- **Variantes dentro de uma run (contrato novo):** muda `run.json` e o runner sem ganho.
- **Correção entre métricas:** penaliza o gate; nenhuma decisão do produto é "qualquer métrica".
- **P-valor invertido do BCa e teste t pareado para o bootstrap:** o primeiro herda o BCa liberal
  em n pequeno; o segundo supõe normalidade.
- **Estimar custo por tokens e preço de modelo:** exigiria uma tabela de preços.

## Consequências

- Boas: UC-4 e STA-07/08 atendidos sem tocar `magistrate-contracts`; o `compare` fica como era;
  o plano e o `compare` concordam no MDE.
- Custo: o A/B recompara cada par no nível do passo, então o bootstrap roda até duas vezes por
  par; K pequeno (2 a 6 variantes) mantém isso em segundos.
- Limite assumido: com duas variantes, o `ab` no bootstrap pode ser mais conservador que o
  `compare` (`inconclusive` onde o BCa rejeita e a aleatorização não). `repetitions` subestima a
  variância quando o efeito varia por caso; `unpaired_bound` é só um limite superior; a projeção
  de custo supõe as mesmas repetições e concorrência.
- Contratos: nenhum. O resultado de `ab` e `estimate` é saída de CLI (o `--json` está em
  `docs/stats.md`); `compare --json` não muda.
