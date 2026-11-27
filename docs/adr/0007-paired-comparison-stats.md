# 0007. Método estatístico da comparação e calibração do gate

- **Status:** Aceito
- **Data:** 2026-11-27
- **Change:** `openspec/changes/paired-comparison-stats`

## Contexto e problema

O gate do Magistrate é um teste estatístico: ele decide, por métrica, se a run do PR é pior que
a da `main`. Os datasets que importam são pequenos (10 a 30 casos no Chronicle, §7.1.1), as
métricas são binárias, contínuas ou ordinais, as runs podem ter repetições por caso, e um gate
que grita "regrediu" à toa é pior que nenhum. O PRD já escolheu a família de métodos (decisões
D3 a D5); falta fixar os detalhes que mudam o resultado. Como comparar, quando declarar um
veredito, como calcular o MDE e como provar que o gate tem as taxas de erro que promete?

## Critérios de decisão

- Falso positivo (A vs A) de no máximo 5%, em n=30 e em n=200 (§11).
- Numa regressão, nunca `improved`; um `inconclusive` sempre diz quanto o teste conseguiria ver.
- O MDE informado tem de valer: uma regressão desse tamanho é detectada com o poder anunciado.
- Reprodutível byte a byte (STA-06) e puro: arrays entram, números saem.
- Rápido o bastante para a calibração rodar em todo `make check`.

## Opções consideradas

Para a métrica binária pareada:

1. Só o IC de Newcombe decide o veredito.
2. Newcombe **e** McNemar exato precisam rejeitar.
3. Bootstrap também na binária.

Para o MDE binário:

1. Aproximação normal de Connor (1987).
2. Poder exato do McNemar, somando sobre o número de pares discordantes.

## Decisão

**Comparação.** Os casos são pareados por `case_id`; cada caso vale a média das suas repetições
e é a unidade de reamostragem (bootstrap por cluster, STA-03). O efeito é `head - base`.

- Binária com casos 0/1 nas duas runs: McNemar exato (binomial nos discordantes) e IC de
  Newcombe (1998, método 10) para a diferença pareada. **Opção 2**: o veredito exige o IC
  inteiro do lado ruim e o McNemar rejeitando no mesmo nível, porque em tabelas pequenas os dois
  discordam por pouco, e mostrar `p = 0,07` ao lado de `regressed` destrói a confiança no gate.
  É mais conservador que só o IC, e STA-04 ("só quando") continua valendo.
- Binária com repetições que discordam (a média do caso vira proporção), contínua e ordinal:
  bootstrap BCa da média das diferenças, aceleração por jackknife, réplicas em blocos de memória
  limitada. Com `method: mcnemar`, uma binária com proporções é recusada com o motivo.

**Veredito.** `regressed` só com o IC estritamente do lado ruim (pela `direction`) e
`|efeito| ≥ min_effect`; `improved` espelhado; o resto é `inconclusive`. Menos de 2 pares:
`inconclusive`, sem IC nem MDE. No bootstrap, com menos pares que o mínimo de um teste do sinal
exato (6 a 95%), o veredito também é `inconclusive`: com diferenças iguais o BCa dá um intervalo
de um ponto, que em 2 ou 3 casos não é evidência (achado do review).

**MDE e n necessário (80% de poder, nível bilateral `1 - confidence`).** Binária: **opção 2**,
poder exato. Os discordantes simétricos `2 × min(b, c)` são o ruído, que troca de lado ao acaso;
o efeito soma pares do lado ruim. A primeira implementação usou Connor e, na simulação, detectava
só 58% a 68% das regressões do tamanho do MDE informado: a aproximação normal ignora a discretude
do teste exato em n pequeno. Sem nenhum discordante o MDE não é zero: é o de uma regressão
perfeitamente limpa (cerca de 0,25 em n=30). Acima de 200 mil pares, Connor volta (é exato o
bastante e o poder exato fica caro). Contínua e ordinal: `(t_{1-α/2} + t_{0,8}) × sd / √n` sobre
as diferenças por caso. O n necessário é o primeiro n que atinge 80% (o poder exato não é
monotônico em n; é uma aproximação honesta).

**Seed.** `stats.seed`, ou 0 quando a config não declara; um gerador novo por métrica, então a
ordem das métricas não muda nada. O IC da média no `run.json` (STA-01) usa a mesma regra:
Wilson para binária 0/1, BCa sobre os casos para o resto.

**Calibração (STA-09).** `tests/stats/test_calibration.py`, com seeds fixas, 400 simulações por
célula e 2000 réplicas de bootstrap (cerca de 15 s). Dois cenários de referência:

- **Contínua:** média por caso ~ Beta(5, 2); cada run soma ruído N(0; 0,1) e corta em [0, 1];
  uma regressão de `d` subtrai `d` de cada caso na head.
- **Binária:** 90% dos casos estáveis (p = 0,99 ou 0,01, com 75% passando) e 10% instáveis
  (p ~ U(0,2; 0,8)); uma regressão de `d` quebra (p = 0) uma fração `d / média(p)` dos casos.

Resultados observados na versão desta change:

| Cenário | n | A vs A `regressed` | 5 pp `regressed` | MDE médio | Regressão do tamanho do MDE detectada |
|---|---|---|---|---|---|
| Contínua | 30 | 1,5% | — | 0,071 | 75% |
| Contínua | 200 | 2,0% | **99,75%** | 0,027 | — |
| Binária | 30 | 0,0% | — | 0,277 | 78% |
| Binária | 200 | 1,5% | 54% | 0,069 | — |

Nenhuma regressão injetada (0,02, 0,05 e 0,1 em n=30) teve veredito `improved`.

### Consequências

- Boa: as metas 1 a 3 da §11 viram testes que falham se alguém mexer na estatística.
- Boa: `inconclusive` sempre vem com MDE e n necessário, e o MDE é calibrado (75% a 78% de
  detecção contra 80% nominais; a diferença vem do corte em [0, 1] e da exigência dupla
  McNemar + Newcombe).
- Ruim: **a meta "5 pp detectados em ≥ 95% com n=200" vale para a métrica contínua de
  referência, não para a binária.** Com 10% de casos instáveis, a binária detecta 5 pp em cerca
  de metade das vezes e precisaria de perto de 400 casos. Não é defeito do teste: é a variância
  de uma métrica de um bit. É exatamente por isso que o PRD faz da métrica contínua a crítica
  (D6) e aposta no replay híbrido (D2, change 10) para baixar o ruído; o teste
  `test_binary_5pp_at_n_200_is_reported_with_an_honest_mde` registra esse limite.
- Ruim: `min_effect` é um só número, nas unidades de cada métrica (0,02 é 2 pp numa binária e
  US$ 0,02 em `cost`). Um `min_effect` por métrica pede uma mudança de contrato.
- Neutra: o BCa subcobre um pouco em n=30 (cerca de 93%); o falso positivo continua abaixo de 5%.
- Neutra: o simulador (`tests/stats/simulation.py`) é a base da simulação do replay híbrido
  (meta 4 da §11, change 10).

## Prós e contras das opções

### Só o IC de Newcombe

- Bom: é literalmente o texto de STA-04.
- Ruim: o PR pode mostrar `regressed` com um p-valor exato acima de 0,05.

### Newcombe e McNemar

- Bom: veredito e p-valor nunca se contradizem; mais conservador em n pequeno.
- Ruim: perde um pouco de poder nos casos de fronteira.

### Bootstrap na binária

- Bom: um único método para tudo.
- Ruim: instável para proporções com n pequeno (decisão D3 do PRD).

### MDE por Connor

- Bom: fórmula fechada, barata.
- Ruim: subestima o MDE em n pequeno (58% a 68% de detecção no MDE informado, contra 80%).

### MDE por poder exato

- Bom: calibrado com o teste que de fato decide o veredito.
- Ruim: O(n) por avaliação e busca por bissecção; irrelevante até 200 mil pares.

## Mais informações

- PRD §5.6 (STA-01 a STA-06, STA-09), §7.1.1, §11 e decisões D3 a D6 da §14.
- Newcombe, R. G. (1998). Improved confidence intervals for the difference between binomial
  proportions based on paired data. *Statistics in Medicine*, 17(22).
- Connor, R. J. (1987). Sample size for testing differences in proportions for the paired-sample
  design. *Biometrics*, 43(1).
- Efron, B. (1987). Better bootstrap confidence intervals. *JASA*, 82(397).
- Guia de uso: [`docs/stats.md`](../stats.md).
