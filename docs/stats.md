# Estatística: comparando runs, A/B e planejamento

`magistrate compare <base> <head>` responde, por métrica, se a head é melhor, pior ou
indistinguível da base. O método e a calibração estão na
[ADR-0007](adr/0007-paired-comparison-stats.md); esta página é a referência de uso.

```text
suite   simple-agent
base    01M8EM30PKJ6Q6ADRG6YM7K93F
head    01M8EM31Q91XSQ9NGZPGQ48JPX

metric                   base     head     delta                95% CI    n verdict          MDE  method
tool_correct *         0.9200   0.9200   +0.0000    [-0.0599, +0.0599]   50 inconclusive  0.1535  mcnemar
latency                0.0278   0.0227   -0.0051    [-0.0372, +0.0113]   50 inconclusive  0.0326  paired_bootstrap

tool_correct: inconclusive; detectable with n=50: 0.1535
* critical metric
```

## Como ler

| Coluna | Significado |
|---|---|
| `base`, `head` | Média da métrica nos casos pareados; cada caso vale a média das suas repetições |
| `delta` | `head - base`, nas unidades da métrica (não importa a direção) |
| `95% CI` | Intervalo de confiança do `delta`, no nível `stats.confidence` |
| `n` | Casos com score nas duas runs; repetições não contam |
| `verdict` | `improved`, `regressed` ou `inconclusive`, pela `direction` da métrica |
| `MDE` | Menor efeito que esta comparação detectaria com 80% de poder |
| `method` | `mcnemar` (binária com casos 0/1) ou `paired_bootstrap` (o resto) |

O `compare` não tem p-valor no bootstrap: o veredito vem do IC. O `p_value` do `--json` é o do
McNemar exato, e fica nulo nas outras métricas.

O veredito é `regressed` só quando o IC inteiro está do lado ruim **e** o `|delta|` é pelo menos
`min_effect`; na binária, o McNemar exato também precisa rejeitar. Um `inconclusive` não diz
"não mudou": diz "esta comparação não vê efeitos menores que o MDE". Com `min_effect` declarado,
a linha de baixo diz quantos casos seriam necessários para vê-lo.

Casos presentes em só uma das runs ficam fora do pareamento e são contados numa nota. Uma métrica
que não pode ser comparada (só numa run, `type` ou `direction` diferentes) aparece sem veredito,
com o motivo. Juiz ou `kind` diferentes geram só uma nota: trocar o juiz pode ser o próprio PR.

## Configuração

A seção `stats` vem da config passada em `--config`; sem ela, valem os padrões:

```yaml
stats:
  method: auto          # auto | paired_bootstrap | mcnemar
  resamples: 10000      # réplicas do bootstrap
  confidence: 0.95
  min_effect: 0.02      # nas unidades de cada métrica
  seed: 42              # ausente: 0
```

- `auto` escolhe pelo tipo: McNemar para binária com casos 0/1, bootstrap para o resto
  (inclusive binária com repetições que discordam). `paired_bootstrap` usa o bootstrap em tudo;
  `mcnemar` recusa uma binária com proporções.
- `min_effect` é um só número para todas as métricas, nas unidades de cada uma: 0,02 é 2 pp numa
  binária e US$ 0,02 em `cost`.
- A mesma entrada com a mesma `stats` dá a mesma saída, byte a byte.

## A/B com N variantes

`magistrate ab <variante> <variante> [<variante>...]` compara N variantes de um prompt (ou de
qualquer outra coisa) no mesmo dataset e elege a melhor com significância (UC-4, STA-07). Cada
variante é uma run gravada da mesma suíte, com rótulo opcional: `v2=runs/v2.json` ou só o
caminho, o diretório ou o `run_id` (aí o rótulo é o `run_id`). O `=` só vale como separador quando
o lado esquerdo não tem `/`. Rodar a suíte uma vez por variante continua sendo o `magistrate run`.

```text
suite   demo
variant a  01M8EM30PKJ6Q6ADRG6YM7K901
variant b  01M8EM30PKJ6Q6ADRG6YM7K902
variant c  01M8EM30PKJ6Q6ADRG6YM7K903

quality *  (a=0.7331  b=0.7594  c=0.7926; Holm over 3 pair(s) at 95%)
  pair       delta          CI (Holm step)        p   p Holm verdict          MDE
  b vs a   +0.0263      [-0.0113, +0.0620]   0.1726   0.1726 inconclusive  0.0561
  c vs a   +0.0595      [+0.0183, +0.1055]  9.2e-05   0.0003 improved      0.0629
  c vs b   +0.0332      [-0.0090, +0.0718]   0.0727   0.1454 inconclusive  0.0577

decision metric: quality
no winner: c has the best mean; not significantly behind it: b, c
* critical metric
```

Cada métrica forma a sua família de K(K-1)/2 pares (`c vs a` é `c - a`, na ordem dada), e o
**Holm-Bonferroni** controla o erro de família sem supor independência entre os pares. Não há
correção entre métricas, como no `compare`. Cada linha traz:

- `p` e `p Holm`: o p-valor bilateral bruto (McNemar exato ou, no bootstrap, um teste de
  aleatorização por troca de sinal das diferenças por caso, com `stats.resamples` trocas e a seed
  da config) e o ajustado. O ajustado do k-ésimo menor é o máximo, até k, de `(m - l + 1) × p_(l)`.
- `CI (Holm step)`, `MDE` e o n necessário são os do nível do passo do par, `1 - α/(m - k + 1)`:
  o primeiro par (menor p) é testado em `1 - α/m`, o último em `1 - α`. Por isso o IC não
  contradiz o p ajustado.
- `verdict` é `improved` ou `regressed` só quando o p ajustado é menor que `α` **e** a comparação
  no nível do passo daria o mesmo veredito; senão, `inconclusive`. Com duas variantes o resultado
  é o do `compare`.

A **vencedora** é a variante melhor, com veredito corrigido, que cada uma das outras na métrica
de decisão (`--metric`; senão a primeira crítica; senão a primeira). Sem vencedora, a saída diz
qual variante tem a maior média e quais não ficam significativamente atrás dela, que é o empate
técnico (acima, `b` e `c`). Métrica que falta em alguma variante sai sem veredito nos pares dela
e fica fora da família. Com `--json`, `metrics[].pairs[]` tem `base`, `head`, `delta`, `ci` (com
`level`), `p_value`, `p_holm`, `verdict`, `mde` e `required_n`, e `winner` tem `label`, `best` e
`not_behind`.

Um erro de uso (menos de duas variantes) sai com 2; run ilegível, suítes diferentes, run ou
rótulo repetido e métrica de decisão inexistente saem com 1; o resto sai com 0. O `ab` não é um
gate: não tem `--fail-on-regression`.

O erro de família em A/A/A foi simulado (n=30, métrica contínua, 3 variantes, 1000 simulações por
seed, seeds fixas): com Holm, 4,2% (seed 7) e 3,7% (seed 8) dos experimentos acusam algum par,
contra 12,6% e 13,0% sem correção, dentro dos 5% mais a tolerância de Monte Carlo. O p-valor do
bootstrap vem da aleatorização, e não da inversão do BCa, porque o BCa é liberal em n pequeno
(cerca de 6% de rejeição a 95% em n=30), e o Holm sobre ele passava de 8%. Como o veredito exige
também o IC do passo, com duas variantes o resultado é o do `compare` ou `inconclusive`, quando o
teste de aleatorização não rejeita. O `compare` não mudou. Detalhes na
[ADR-0017](adr/0017-multi-variant-ab-and-power.md).

## Planejando o tamanho do dataset

`magistrate estimate <run> [<run>...] --effect <d>` responde, antes de montar um dataset ou de
lançar um A/B, quantos casos são necessários para enxergar um efeito `d` com o poder pedido
(padrão 0,8, `--power`), e quanto uma run desse tamanho custa e demora (STA-08, PRD §9). Sem
`--effect`, vale o `stats.min_effect` da config. `--metric` (repetível) escolhe as métricas.

```text
suite    demo
runs     01M8EM30PKJ6Q6ADRG6YM7K901, 01M8EM30PKJ6Q6ADRG6YM7K902
effect   0.05   power 0.8   level 95.00%   variants 2

quality  [paired, paired t]
  reference n 30: power 0.70, MDE 0.0561
  required n: 38
  power curve: 10:0.23  20:0.51  30:0.70  38:0.81  50:0.90  100:1.00  200:1.00  500:1.00
  one run of 38 cases: US$ 0.76, 114 s; 2 runs: US$ 1.52, 228 s

note: the projection assumes the same repetitions and concurrency as the reference runs
```

O ruído vem das runs gravadas. A potência de uma comparação **pareada** depende do desvio das
diferenças por caso, não do desvio de uma run, e a fonte aparece ao lado da métrica:

| Fonte | Quando | Estimativa |
|---|---|---|
| `paired` | duas ou mais runs | diferenças por caso contra a primeira run; na binária 0/1, `2·min(b,c)/n` |
| `repetitions` | uma run com repetições | `√(2 s² / r)`, com `s²` a variância dentro do caso: o piso A/A, otimista se o efeito varia por caso |
| `unpaired_bound` | uma run sem repetições | `√2 · sd` (binária: `2 p̄ (1 - p̄)`): limite superior, que ignora o ganho do pareamento |

Rode a suíte duas vezes quando puder: `paired` é a única fonte que enxerga o ruído real do par.
Poder, MDE e n necessário usam os mesmos modelos do MDE do `compare` (McNemar exato na binária,
t pareado nas demais), então, com poder 0,8 e o n das runs, o MDE do plano é o que o `compare`
mostraria. `--variants K` planeja no nível do passo mais exigente de Holm, `1 - α/(K(K-1)/2)`
(acima, 3 variantes pedem 50 casos em vez de 38). Um efeito maior que a proporção que sobra além
do ruído de uma métrica binária não é detectável por nenhum n, e a saída diz isso.

A projeção escala linearmente, por caso distinto, o custo e a duração das runs de referência
(média entre elas) até o n necessário, e multiplica por K para o A/B. Supõe as mesmas repetições
e a mesma concorrência. Não estima custo por tokens nem preço de modelo.

`--json` imprime `suite`, `effect`, `power`, `variants`, `confidence` (o nível efetivo) e
`metrics[]` com `source`, `reference_n`, `power_at_reference`, `mde`, `required_n`, `curve`,
`projection` e `warnings`. Sem efeito, com poder fora de (0, 1) ou com menos de 2 variantes, sai
com 2; run ilegível, suítes diferentes e métrica inexistente saem com 1.

## Datasets pequenos

Com n=30, uma métrica binária só detecta regressões de 25 pp ou mais; uma contínua com pouco
ruído detecta 7 pp. Por isso a métrica crítica de suítes pequenas deve ser contínua (um score de
juiz, por exemplo), e a binária fica como métrica reportada. A tabela da ADR-0007 tem os números
da calibração.

## Ganho do replay híbrido

Com `magistrate run --baseline <base>` e um target que declara `hybrid`, a head reaproveita da
base os componentes que o PR não mexeu, e só o resto soma ruído à diferença (RUN-11). A simulação
`tests/stats/test_hybrid_gain.py` usa três componentes encadeados (Planner 1 chamada, Coder 3,
Reviewer 1, ruído de 0,04 por chamada) e a comparação pareada real do gate, com n=20:

| Componente alterado | MDE `live` | MDE `hybrid` | Razão |
|---|---|---|---|
| Reviewer (último) | 0,078 | 0,036 | 2,2× |
| Planner (primeiro) | 0,078 | 0,078 | 1,0× |

A razão é ≈ √5 porque o Coder pesa 3 chamadas; com componentes de mesma variância seria √3 ≈ 1,7×.
Mudar o primeiro componente não ganha nada, porque tudo diverge desde o início. A vs A em `hybrid`
dá no máximo 5% de `regressed` em n=20 e n=200. Decisão em [ADR-0011](adr/0011-hybrid-replay-comparison.md).

## No `run.json`

Cada `aggregates[métrica]` tem `ci` com o intervalo da média no nível `stats.confidence` da
suíte: Wilson para binária com casos 0/1, BCa bootstrap sobre os casos para o resto. Com um
único caso de uma métrica não binária, `ci` é nulo.
