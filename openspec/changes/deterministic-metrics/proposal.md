## Why

Depois da `async-runner` (change 3), o `magistrate run` executa a suíte e grava o `run.json`, mas cada caso sai com `scores` vazio: a run registra o que o agente fez e não diz se ele acertou. As métricas são a etapa "Scoring" do pipeline (§6) e o insumo de tudo o que vem depois: a estatística da change 6 compara scores por caso, o gate da change 8 bloqueia por métrica crítica, e o juiz LLM da change 5 entra pelo mesmo port de scorer. É também a primeira vez que um dado reportado pelo Chronicle (`reviewer_score`, `tests_passed`, `iterations`) vira número comparável, e a primeira peça "tudo é plugin" (§6, NFR-04) do projeto.

Implementa a change 4 do roadmap (`docs/PRD.md` §12): os requisitos MET-01 a MET-04 da §5.4, o registro de métricas por entry points (§6, NFR-04) e o decorador `@metric` do SDK (§9).

## What Changes

- **Métricas embutidas (MET-01):** `builtin.exact_match`, `builtin.contains`, `builtin.regex`, `builtin.json_schema` (JSON Schema 2020-12, inline ou em arquivo) e `builtin.similarity` (ROUGE-L F1, sem dependências). Cada uma escolhe o valor avaliado com `output_path` (caminho no `outcome.output`, padrão: o output inteiro) e compara com um valor literal ou com `expected_path` (caminho no `expected` do caso).
- **`builtin.field` (MET-02):** lê uma medição numérica reportada pelo target em `outcome.measurements` (ex.: `reviewer_score`, `tests_passed`, `iterations`). Medição ausente é score ausente, nunca zero.
- **Métricas de execução:** `builtin.cost` (`usage.cost_usd` reportado), `builtin.latency` (latência do par em ms), ambas `lower_is_better` por padrão, e `builtin.no_error` (1 quando o agente não devolveu `outcome.error`), usadas nas configs de exemplo da §8 e que fecham o que a ADR-0004 deixou para as métricas: falha do agente é qualidade, medida por métrica.
- **Tipo, direção e criticidade (MET-04):** cada métrica tem `type` (`binary`, `continuous` ou `ordinal`), `direction` e `critical`. O tipo e a direção padrão vêm do plugin; a config pode sobrescrevê-los dentro do que o plugin aceita (ex.: `builtin.field` com `type: binary` para `tests_passed`). O valor de cada score é verificado contra o tipo (binária só 0 ou 1, ordinal só inteiro).
- **Plugins por entry points (MET-03):** métricas externas registradas no grupo `magistrate.metrics`, com o `kind` como nome do entry point (ex.: `acme.no_pii`). O prefixo `builtin.` é reservado. Plugins são carregados só quando usados na config; um plugin quebrado ou dois pacotes registrando o mesmo `kind` só são erro para a suíte que o usa. O SDK ganha o decorador `@metric(type=..., direction=...)` para transformar uma função em plugin, e um protocolo para métricas com parâmetros validados.
- **Scoring na run:** depois de executar todos os pares, o runner calcula os scores de cada par e preenche `scores` e `aggregates` (`n` e `mean` por métrica, média por caso das repetições; o IC fica para a change 6). Par com `infra_error` tem todos os scores nulos; caso sem `expected` tem nulo nas métricas que dependem dele. Uma exceção ou um valor inválido num scorer não derruba a run: o score fica nulo e o erro é registrado no caso.
- **Validação antes do primeiro caso:** `kind` desconhecido, parâmetro inválido, regex ou JSON Schema malformados e tipo não aceito pelo plugin terminam o `magistrate run` com código 1 antes de executar o target, com todos os problemas listados.
- **CLI:** novo `magistrate metrics list [--json]`, com os tipos registrados, o tipo e a direção padrão e o pacote de origem; o resumo do `magistrate run` passa a mostrar média, `n` e erros de scoring por métrica.
- **Contrato:** `MetricConfig.type` (novo, opcional) e `MetricConfig.direction` passa a ser opcional (ausente = padrão do plugin); `RunArtifact.metrics` (novo) grava a definição resolvida de cada métrica (`kind`, `type`, `direction`, `critical`), para que a comparação da change 6 não precise dos plugins instalados; `CaseResult.score_errors` (novo). Mudanças compatíveis: `schema_version` continua `1`, `magistrate-contracts` vai para `0.4.0`, tag `contracts-v0.4.0`.
- **Exemplos:** `examples/simple-agent` passa a usar métricas reais (`builtin.exact_match` sobre `output.tool` e sobre o output inteiro, `builtin.cost`, `builtin.latency`) no lugar de `builtin.tool_match` (MET-05, change 16). Novo `examples/metric-plugin`, um pacote externo instalado no ambiente de desenvolvimento que registra duas métricas por entry point: é o critério de pronto.
- **ADR-0005:** modelo de métricas: protocolo do plugin, namespace e conflitos de entry points, semântica de score ausente vs zero, erro de scorer, verificação por tipo e agregação por caso, porque essas regras ficam gravadas em todo `run.json` e definem o que a change 6 compara.

## Capabilities

### New Capabilities
- `metrics`: métricas determinísticas embutidas, `builtin.field`, tipo, direção e criticidade por métrica, registro de métricas externas por entry points, cálculo dos scores e agregados de uma run.

### Modified Capabilities
- `contracts`: a métrica da config ganha `type` e `direction` opcional; o `run.json` ganha a definição resolvida das métricas e os erros de scoring por caso.
- `runner`: o artefato da run deixa de ter `scores` e `aggregates` vazios; a run é recusada antes do primeiro caso quando as métricas são inválidas.
- `cli`: novo `magistrate metrics list`; o `magistrate run` valida as métricas antes de executar e mostra os agregados no resumo.

## Fora de escopo

- Métricas de tool calling (`builtin.tool_match`, argumentos, número de passos, MET-05): change 16. O exemplo `support-agent` do PRD §8 continua citando `builtin.tool_match`.
- Similaridade por embeddings: exige um provider de modelo e cache, e entra depois como plugin; nesta change `builtin.similarity` só tem `method: rouge_l`.
- Juiz LLM (`kind: judge`, JDG-01 a JDG-04): change 5. Esta change define o port de scorer de forma que um scorer assíncrono entre sem mudar o protocolo.
- Intervalo de confiança, testes pareados, veredito e MDE (STA-01 a STA-06): change 6. `aggregates` ganha só `n` e `mean`, com `ci` nulo.
- Gate por métrica crítica (CI-03): change 8. `critical` é validado e gravado, não aplicado.
- `magistrate rescore` (RSC-01, RSC-02): change 12, que reaproveita o cálculo de scores desta change sobre um `run.json` gravado.
- Métricas locais sem pacote (ex.: `kind: python` com `entrypoint`), métricas agregadas que não são por caso (ex.: p95 de latência como um único número) e validação das métricas em `magistrate dataset validate`.
- Incluir no `config_hash` o conteúdo de arquivos referenciados por métricas (ex.: `schema_file`): change 7, junto com o refinamento do hash.

## Integração com o Chronicle

Afeta a integração: implementa MET-02 (`builtin.field`), marcado **[C]**, que é como o gate do Chronicle lê `reviewer_score` (métrica crítica, decisão D6), `tests_passed` e `iterations` das `measurements` do `CaseOutcome`, e `builtin.cost`, usada na config de referência do Chronicle (§8). O protocolo do target não muda: `CaseRequest` e `CaseOutcome` continuam iguais, e quem fixou `contracts-v0.3.0` continua válido. A regra que o `chronicle eval-case` precisa conhecer fica explícita e testada: uma medição não reportada é score ausente (o caso fica fora da comparação daquela métrica), não zero; e `tests_passed` declarado como `type: binary` precisa vir como 0 ou 1. As mudanças de contrato são na config da suíte e no `run.json`, que o Chronicle não escreve nem lê.

## Impact

- **Código novo:** `packages/core/src/magistrate/metrics/` (port de scorer e protocolo de plugin, registro por entry points, seleção de valores por caminho, métricas embutidas, cálculo de scores e agregados, decorador `@metric`), `packages/core/src/magistrate/cli_metrics.py`, `examples/metric-plugin/`, testes em `tests/metrics/`.
- **Alterado:** `packages/contracts/src/magistrate_contracts/config.py` (`MetricConfig`), `run.py` (`MetricDefinition`, `RunArtifact.metrics`, `CaseResult.score_errors`), `schemas/suite-config.v1.schema.json`, `schemas/run.v1.schema.json` e exemplos, versão de `magistrate-contracts` (0.4.0); `runner/execute.py` e `runner/artifact.py` (scoring e agregados), `cli_run.py` (validação e resumo), `packages/core/pyproject.toml` (entry points das embutidas), `examples/simple-agent/magistrate.*.yaml`, `pyproject.toml` da raiz (plugin de exemplo no grupo `dev`).
- **Dependências:** runtime do core: `jsonschema` (já no grupo `dev`). Os contratos continuam só com `pydantic`.
- **Documentação:** `docs/adr/0005-metric-model.md`, `docs/metrics.md` (referência das métricas embutidas e guia de plugin), `README.md` (seção sobre métricas), `docs/PRD.md` §8 (`type` na config) e §9 (assinatura do `@metric`).
