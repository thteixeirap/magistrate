# 0005. Modelo de métricas

- **Status:** Aceito
- **Data:** 2026-11-26
- **Change:** `openspec/changes/deterministic-metrics`

## Contexto e problema

Até a change 3, o `run.json` registra o que o agente fez em cada par (caso, repetição), mas
`scores` e `aggregates` saem vazios. As métricas transformam cada par em números comparáveis, e
três consumidores dependem das regras que elas gravam: a estatística da change 6 (quais pares
entram num teste pareado), o gate da change 8 (métrica crítica) e o `rescore` da change 12
(recalcular scores de um `run.json` gravado). Métricas vêm de três lugares — embutidas, pacotes de
terceiros e, na change 5, o juiz LLM — e uma run do Chronicle custa até 900 s por caso, então um
erro de config descoberto no meio da run é caro. Como uma métrica entra na run, de onde vem o
seu `kind`, o que é score ausente e o que é zero, e o que acontece quando um scorer falha?

## Critérios de decisão

- Embutidas, plugins e o juiz entram pelo mesmo port, sem a orquestração saber qual é qual.
- Erros de config aparecem antes do primeiro caso, todos de uma vez.
- O mesmo outcome e o mesmo caso dão sempre o mesmo score, sem rede e sem estado entre pares.
- Um plugin quebrado ou mal instalado não afeta suítes que não o usam.
- "Não se aplica" e "errou" nunca se confundem num mesmo número.
- O `run.json` basta para comparar duas runs, sem os plugins instalados.

## Opções consideradas

1. Só funções `(outcome, expected) -> float`, descobertas por entry points, com tipo e direção
   vindos da config
2. Protocolo em duas etapas (`build` uma vez, `score` por par), embutidas em código e plugins por
   entry points com `builtin.` reservado, definição resolvida gravada no `run.json`
3. Classe base abstrata no core, com as embutidas também registradas por entry points do
   próprio pacote

## Decisão

Opção escolhida: **2**, porque é a única em que parâmetros são validados uma vez antes da run,
em que um plugin não precisa herdar nada do core, e em que o `builtin.` fica reservado por
construção.

- **Protocolo.** Um `MetricPlugin` declara `types` (os tipos aceitos), `default_type`,
  `default_direction` e `params` (um modelo Pydantic, ou `None`), e tem
  `build(params, context) -> Scorer`. O `Scorer` tem `score(sample)`, que devolve um número, um
  booleano, `None` ou um aguardável disso: o juiz da change 5 é um `Scorer` assíncrono. O
  decorador `@metric(type=..., direction=...)` transforma uma função de um par num plugin sem
  parâmetros. `name` e `critical` são da suíte, nunca do plugin.
- **Registro.** As embutidas ficam numa tabela no código. Plugins são os entry points do grupo
  `magistrate.metrics`, com o nome igual ao `kind`. Um entry point só é carregado quando a suíte
  usa o seu `kind`; o erro de importação vira problema daquela métrica. Um `kind` registrado por
  duas distribuições, ou um entry point com o prefixo `builtin.`, é conflito: o primeiro só é erro
  para a suíte que o usa, o segundo é ignorado (a embutida continua valendo). Dois entry points
  sem distribuição conhecida e com o mesmo nome contam como conflito.
- **Resolução antes da run.** `run_suite` resolve todas as métricas antes de criar o target:
  `kind`, `type` aceito, parâmetros (modelo do plugin) e `build` (regex compilada, JSON Schema
  verificado, arquivo lido). Todos os problemas viram `Issue`s, com `metrics[i].param` e o
  `name`; nenhum processo sobe e nenhuma conexão abre.
- **Definição gravada.** `RunArtifact.metrics` grava `kind`, `type`, `direction` e `critical`
  resolvidos. A comparação da change 6 lê isso do artefato, não do plugin instalado.
- **Score nulo vs zero.**

  | Situação | Score | Erro de scoring |
  |---|---|---|
  | Par com `infra_error` (sem outcome) | nulo em todas as métricas | não |
  | Campo ausente no output (`output_path`) | 0: o agente não produziu | não |
  | Referência ausente no `expected` (caso sem `expected` ou `expected_path` inexistente) | nulo: a métrica não se aplica ao caso | não |
  | Medição não reportada (`builtin.field`, `builtin.cost`) | nulo | não |
  | Agente falhou (`outcome.error`) | avaliado normalmente com o output que houver | não |
  | Exceção no scorer, ou valor fora do tipo | nulo | sim, `TipoDaExceção: mensagem` (≤ 200 caracteres) |

  A assimetria entre output e `expected` é intencional: faltar no output é erro do agente; faltar
  no `expected` é o dataset dizendo que aquela métrica não vale para o caso.
- **Erro de scorer.** `Exception` num scorer deixa só aquele score nulo e fica em
  `CaseResult.score_errors`; a run continua e a CLI avisa com a contagem. `BaseException`
  (cancelamento, Ctrl-C) propaga.
- **Verificação por tipo.** Todo score é normalizado pelo tipo resolvido: booleano vira 1 ou 0;
  `binary` só aceita 0 ou 1, `ordinal` só inteiros (`4.0` vira `4`), `continuous` qualquer número
  finito; `NaN`, infinito ou não número é erro de scoring.
- **Ordem e agregação.** Os scores são calculados depois de todos os pares, em ordem
  (`case_id`, `repetition`) e na ordem das métricas da config. `aggregates` tem, por métrica, `n`
  (casos com ao menos um score não nulo) e `mean` (média, entre esses casos, da média das
  repetições de cada caso); o IC é da change 6.

### Consequências

- Boa: o juiz LLM, o `rescore` e qualquer métrica de terceiros reaproveitam o mesmo port e o
  mesmo cálculo (`score_results` sobre `CaseResult`s), sem mudar o protocolo.
- Boa: um `kind` com erro de digitação ou um regex inválido custa milissegundos, não uma run.
- Ruim: score nulo por erro de scorer reduz o `n` e pode esconder uma regressão. A change 6 deve
  reportar o `n` efetivo por métrica e tratar `score_errors` como dado faltante visível no
  relatório.
- Ruim: um plugin roda no processo do Magistrate com a mesma confiança do target Python; não há
  sandbox.
- Neutra: o conteúdo de um `schema_file` não entra no `config_hash` (change 7).

## Prós e contras das opções

### Só funções

- Bom: a menor API possível para quem escreve uma métrica.
- Ruim: não há onde validar parâmetros nem compilar regex/schema antes da run; o tipo e a direção
  ficam todos na config, sem padrão do `kind`.

### Protocolo em duas etapas

- Bom: validação uma vez, score por par; plugins são qualquer objeto com a forma certa.
- Bom: `@metric` cobre o caso simples de uma função.
- Ruim: dois conceitos (plugin e scorer) para quem escreve uma métrica com parâmetros.

### Classe base e entry points também para as embutidas

- Bom: as embutidas seriam registradas como qualquer plugin (dogfooding).
- Ruim: todo plugin importaria e herdaria do core; o `builtin.` precisaria de uma exceção para a
  distribuição `magistrate`, e as embutidas quebrariam num checkout sem metadados instalados.

## Mais informações

- PRD §5.4 (MET-01 a MET-04), §6 (pipeline, "tudo é plugin"), §9 (`@metric`).
- Spec `metrics` e design da change `deterministic-metrics` (D2 a D9).
- Referência das métricas e guia de plugin: [`docs/metrics.md`](../metrics.md).
- [ADR-0004](0004-runner-execution-model.md): falha do agente é qualidade, medida por métrica.
