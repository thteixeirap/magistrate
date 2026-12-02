# 0016. Juiz pareado e calibração

- **Status:** Aceito
- **Data:** 2026-12-02
- **Change:** `openspec/changes/pairwise-judge-and-calibration`

## Contexto e problema

O juiz da [ADR-0006](0006-llm-judge.md) dá uma nota por output. Faltam duas coisas para confiar
nele: comparar dois outputs lado a lado, que é o jeito mais estável de um LLM julgar uma mudança
(JDG-05), e medir se as notas concordam com as de uma pessoa, que é a meta de Cohen's kappa ≥ 0,6
da §11 do PRD (JDG-06). Onde encaixar a comparação pareada, como tratar o viés de posição, que
estatística usar, que medida de concordância vale para a meta e onde moram os rótulos humanos?

## Critérios de decisão

- Reusar rubrica, request, hash, clientes e gravações do juiz pontual, sem um segundo protocolo.
- Não tocar o runner nem o `run.json`.
- Medida de concordância correta para escalas ordinais, testável contra valores calculados à mão.
- Rótulos que sobrevivam às runs e que o Chronicle possa versionar do lado dele.
- Testes sem LLM real, sem rede e sem chave de API.

## Opções consideradas

Para a pareada: (a) uma métrica do runner que lê a baseline da run; (b) um comando sobre duas runs
gravadas. Para o viés de posição: uma ordem aleatória por par, a média das duas ordens ou as duas
ordens com empate na discordância. Para a meta: kappa sem pesos ou kappa ponderado. Para os
rótulos: referências `(run_id, case_id)` ou itens autocontidos.

## Decisão

1. **Pareada é um comando sobre duas runs gravadas (D1).** `magistrate judge pairwise <base>
   <head> --metric <nome>`, como `compare` e `rescore`: não toca o runner nem o `run.json`,
   funciona com qualquer par de runs da mesma suíte e não paga o target de novo. O preço é que a
   pareada não entra no gate do PR nesta change.
2. **Troca de posição com empate na discordância (D4).** Cada par é julgado duas vezes, com a base
   em `A` e depois com a head em `A`. Cada resposta vira a preferência da head em {-1, 0, +1}; duas
   iguais dão um par consistente; duas diferentes dão um par inconsistente que vale 0 (empate). A
   taxa de consistência é a medida direta do viés de posição e sai no resultado. Uma ordem
   aleatória por par custaria metade, mas transformaria o viés em ruído em vez de cancelá-lo.
3. **Estatística: média por caso e BCa existente (D5).** A preferência de um caso é a média das
   repetições; a estatística é a média entre os casos, com o `bca_mean_interval` de
   `magistrate.stats` (bootstrap por cluster), na confiança, nas reamostras e na semente da config.
   O veredito segue o sinal do intervalo, sem `min_effect` (a escala é de preferência, não da
   métrica). Um teste do sinal sobre vitórias e derrotas não daria o intervalo, e o BCa já está
   calibrado no projeto (ADR-0007).
4. **A meta usa o kappa ponderado quadrático (D6).** As rubricas são ordinais: o kappa sem pesos
   trata 4 contra 5 como tão errado quanto 1 contra 5. O kappa ponderado quadrático é o padrão
   para escalas ordinais e vale o kappa sem pesos numa escala binária. O kappa sem pesos, o
   Spearman e a concordância exata saem ao lado, e as categorias são todas as notas da escala, não
   só as observadas. É NumPy puro; o Spearman usa o SciPy, que já é dependência do core. Medida
   indefinida é nula, nunca 0 nem 1.
5. **`CalibrationSet` é contrato público autocontido (D7).** Cada item traz `input`, `output`,
   `expected` e `label`, sem apontar para uma run: os rótulos sobrevivem a runs apagadas e o
   Chronicle pode versioná-los. Como é escrito por pessoas, campos desconhecidos são erro.
   `magistrate-contracts` sobe para 0.9.0 (contrato novo é minor) e sai a tag `contracts-v0.9.0`.
6. **Prompt pareado próprio, mesmo `JudgeRequest` (D3).** `PAIRWISE_PROMPT_VERSION` é independente
   de `PROMPT_VERSION`; só os `criteria` da rubrica entram no prompt (escala e âncoras são de nota
   absoluta). O cliente `fake` reconhece o formato pelo schema do request (presença de `winner`).

## Opções descartadas

- **Pareada como métrica do runner:** uma métrica vê um par de uma run, e a pareada precisa de
  dois outputs de runs diferentes.
- **Média das duas ordens:** −1 e +1 dão 0 do mesmo jeito; o que muda é só registrar a
  inconsistência, que o resultado já registra.
- **Kappa sem pesos como meta:** subestima o acordo numa escala ordinal.
- **Rótulos por `(run_id, case_id)`:** exigiriam a run de origem para sempre.

## Consequências

- Boas: a mesma rubrica e as mesmas gravações servem ao juiz pontual, à pareada e à calibração; a
  verificação padrão (`make check`) falha se a rubrica da demo perder a meta de kappa.
- Custo: a pareada faz 2 chamadas por par; `replay` e as gravações evitam repetir.
- Limite assumido: as gravações da demo vêm de um provider roteirizado e os rótulos do exemplo são
  de demonstração. O kappa da demo prova a mecânica, não a qualidade de um modelo; calibrar de
  verdade exige `live` com rótulos de pessoas (follow-up). O juiz pareado também não é calibrado.
- Contratos: `CalibrationSet` novo (`schema_version` 1); `CaseRequest`, `CaseOutcome`,
  `SuiteConfig`, `RunArtifact` e `Rubric` inalterados. `magistrate-contracts` 0.9.0.
