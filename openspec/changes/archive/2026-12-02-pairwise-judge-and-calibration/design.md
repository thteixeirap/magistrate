## Context

O juiz da change 5 (`magistrate.judge`, ADR-0006) já resolve o que é difícil: rubrica validada, request com hash estável, modos `live`/`replay`/`fake`, gravações JSONL e provider Anthropic com tool call obrigatória. Tudo isso está preso a um formato: um output, uma nota `{score, rationale}`. O motivo da change está no `proposal.md`; aqui está como encaixar a pareada, a calibração e as métricas de tool calling sem duplicar essa base.

Restrições: os testes nunca chamam LLM real nem rede; não há chave de API nesta change (a meta de kappa é verificada em `replay` com gravações do provider roteirizado, como a demo da change 5); o módulo `stats` continua puro.

## Goals / Non-Goals

**Goals:**
- Reusar request, hash, clientes, gravações e providers do juiz pontual para a pareada e a calibração.
- Kappa, kappa ponderado e Spearman puros e testados contra valores calculados à mão.
- Uma verificação no `make check` que falha se a rubrica padrão perder a meta de kappa.

**Non-Goals:**
- Pareada dentro do `magistrate run` ou do gate (ver proposal, Fora de escopo).
- Persistir o resultado pareado ou da calibração em `run.json` ou no Postgres.

## Decisions

### D1. Pareada como comando sobre duas runs gravadas, não como métrica

Uma métrica do runner vê um par (caso, repetição) de uma run; a pareada precisa de dois outputs de runs diferentes. As alternativas eram (a) uma métrica que lê a baseline da run (existe no modo `hybrid`), ou (b) um comando sobre duas runs gravadas, como `compare` e `rescore`. Fica (b): não toca o runner nem o `run.json`, funciona com qualquer par de runs da mesma suíte e não paga o target de novo. O preço é que a pareada não entra no gate do PR nesta change (follow-up).

### D2. A pareada reusa uma métrica `builtin.judge` da config

Em vez de um bloco novo na config (e um campo novo em `SuiteConfig`, que mexeria no contrato), `--metric` aponta para uma métrica de juiz já declarada: rubrica, provider, modelo, modo, gravações e `output_path` vêm dela. Só `criteria`, `include_input` e `include_expected` da rubrica entram no prompt pareado: escala e âncoras são de nota absoluta.

### D3. Prompt pareado próprio, mesmo `JudgeRequest`

O prompt pareado é outro template (`PAIRWISE_PROMPT_VERSION = 1`, independente de `PROMPT_VERSION`) com blocos `<output_a>`/`<output_b>` e o schema `{winner: "A"|"B"|"tie", rationale}`. Ele produz o mesmo `JudgeRequest` (mesmo hash, mesmos clientes, mesmo arquivo de gravações). O provider Anthropic hoje fixa a ferramenta `record_verdict` com o schema do request; como o schema vai no request, o provider não muda. O `FakeClient` sem script responde, para um request pareado, um vencedor derivado do hash; com script, o script só vale para o pontual (a pareada em `fake` com script usa o hash), e os testes injetam clientes roteirizados pelo `ClientFactory` que já existe.

O cliente decide o formato da resposta pelo schema do request (presença de `winner`), para não criar um segundo protocolo de cliente.

### D4. Troca de posição: duas chamadas, empate quando discordam

Cada par é julgado nas duas ordens; as respostas viram preferência da head em {−1, 0, +1}; discordância vira 0 e conta como inconsistente. Alternativas: uma ordem aleatória por par (metade do custo, mas o viés de posição vira ruído em vez de sumir) ou média das duas preferências (−1 e +1 dariam 0 do mesmo jeito; o que muda é só registrar a inconsistência). A taxa de consistência é a medida direta do viés de posição e sai no resultado.

### D5. Estatística da pareada: média por caso e BCa existente

A preferência de cada caso é a média das repetições (já com as duas ordens resolvidas); a estatística é a média entre casos com o `bca_mean_interval` de `magistrate.stats` (bootstrap por cluster, STA-03), na confiança, nas reamostras e na semente da config. Veredito pelo sinal do IC, sem `min_effect` (a escala é de preferência, não da métrica). Alternativa descartada: teste do sinal sobre vitórias e derrotas; o BCa já está calibrado no projeto (STA-09) e dá um IC, que o teste do sinal não dá.

### D6. Kappa com pesos quadráticos como medida da meta

O PRD pede "Cohen's kappa ou Spearman" e a meta é kappa ≥ 0,6. As rubricas são ordinais (1 a 5): o kappa sem pesos trata 4 vs 5 como tão errado quanto 1 vs 5. A meta usa o **kappa ponderado quadrático** (o padrão para escalas ordinais e equivalente ao kappa sem pesos numa escala binária); o kappa sem pesos, o Spearman e a concordância exata são reportados ao lado. As categorias são todas as notas da escala da rubrica, não só as observadas. A implementação é NumPy pura em `magistrate/judge/calibration.py` (sem scikit-learn); o Spearman usa `scipy.stats.spearmanr`, já dependência do core. Medida indefinida é nula.

### D7. `CalibrationSet` é contrato público autocontido

O arquivo de rótulos traz `input`, `output`, `expected` e `label` por item, sem apontar para uma run: rótulos sobrevivem a runs apagadas e o Chronicle pode versioná-los do lado dele. Por isso vai para `magistrate-contracts` (escrito por pessoas: campos desconhecidos são erro), com schema `calibration-set.v1.schema.json`; a versão sobe para 0.9.0 (contrato novo = minor) e sai a tag `contracts-v0.9.0`. Alternativa descartada: rótulos por `(run_id, case_id)`, que exigiriam a run de origem para sempre.

Cada item vira um `Sample` sintético (o `Case` com `id`, `input` e `expected` do item; o `CaseOutcome` com o `output`) e passa pelo `JudgeScorer` existente: o request é idêntico ao de um par da run com o mesmo conteúdo (cenário do spec), e o `fake` com script funciona por `id` do item.

### D8. Rótulos e gravações da demo

Não há chave de API nesta change. As gravações de calibração e pareada da demo saem do mesmo `ScriptedDemoProvider` de `examples/simple-agent/scripts/record_judge.py` (5/3/1 pela tool e pelos argumentos; para a pareada, vence o output com a maior nota roteirizada, empate quando iguais). O conjunto de calibração tem 36 itens rotulados à mão seguindo as âncoras, com alguns rótulos intermediários (2 e 4) que o juiz roteirizado não dá, para o kappa ficar realista (abaixo de 1, acima de 0,6). O README e o `docs/judge.md` dizem claramente que esses rótulos são de demonstração e que a calibração real roda em `live` com rótulos de pessoas (follow-up). A demo pareada compara a run da demo (base) com uma run do mesmo agente com um defeito injetado pela variável de ambiente `SIMPLE_AGENT_DEGRADE` (nova; com `args`, o agente erra o `order_id` em parte dos casos de reembolso), para a pareada ter vitórias da base e empates de verdade. O `simple_agent` é determinístico, então as duas runs são reproduzidas no teste e as gravações casam.

### D9. Métricas de tool calling como builtins simples

`builtin.tool_name`, `builtin.tool_args` e `builtin.tool_steps` em `metrics/builtin/tools.py`, com `OutputParams`/`ReferenceParams` existentes mais `tool_key`, `args_key`, `order` e `args_match`. O formato padrão (`tool`/`args`) é o do `examples/simple-agent`; outros formatos (OpenAI `name`/`arguments`) se configuram pelas chaves. Argumentos em string JSON (como na API da OpenAI) não são decodificados nesta change.

### D10. CLI `magistrate judge`

Um grupo Typer `judge` em `cli_judge.py`, com `pairwise` e `calibrate`. Códigos de saída: 0 terminou (pairwise) / passou (calibrate), 1 falha de execução ou meta não atingida, 2 erro de uso, como nos outros comandos. A pareada sempre termina com 0 qualquer que seja o veredito: quem quiser bloquear usa `--json`.

### ADR

Sim: **ADR-0016 — juiz pareado e calibração** (D1, D4, D5, D6, D7).

### Contratos

- Novo: `CalibrationSet` (`schema_version` 1) e `CalibrationItem`, em `magistrate_contracts.calibration`.
- Inalterados: `CaseRequest`, `CaseOutcome`, `SuiteConfig`, `RunArtifact`, `Rubric` (todos `schema_version` 1).
- `magistrate-contracts` 0.8.0 → 0.9.0.

## Risks / Trade-offs

- [O kappa da demo vem de um juiz roteirizado, não de um modelo] → dito no README, no `docs/judge.md` e no PR; issue de follow-up para calibrar em `live` com rótulos humanos.
- [A pareada custa 2 chamadas por par] → documentado; `replay` e o cache de gravações evitam repetir.
- [O provider pode ter viés de verbosidade além do de posição] → a instrução do prompt pede para ignorar o tamanho; medir isso fica fora.
- [O `FakeClient` decidir o formato pelo schema do request acopla cliente e prompt] → o acoplamento fica num só lugar, coberto por teste.
