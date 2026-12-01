# Estatística: comparando duas runs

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
