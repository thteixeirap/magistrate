## Why

Depois da `deterministic-metrics` (change 4), uma suíte mede o que dá para medir com regra fixa: igualdade, regex, schema, medições reportadas pelo target. Mas a maior parte do que importa num agente (a resposta ajuda? o tom está certo? o raciocínio é válido?) não tem gabarito exato, e é exatamente isso que muda quando alguém mexe num prompt. O LLM-as-judge fecha a promessa "métricas determinísticas e LLM-as-judge no mesmo relatório" (§1) e é a última métrica que falta antes da estatística da change 6. Ele também precisa nascer reprodutível: um juiz que só roda ao vivo torna o CI caro e não determinístico (§13, riscos de custo e de ruído), então os modos `replay` e `fake` são parte do requisito, não um extra.

Implementa a change 5 do roadmap (`docs/PRD.md` §12): os requisitos JDG-01 a JDG-04 da §5.5, com a decisão D7 da §14 (juiz independente do LLM gateway do Chronicle, com o mesmo vocabulário de modos). Critério de pronto: testes só com `fake`; demo em `replay` sem rede.

## What Changes

- **Métrica `builtin.judge` (JDG-01):** um novo `kind` embutido que avalia o output de cada par com um LLM a partir de uma rubrica em YAML (`rubric: rubrics/helpfulness.yaml`). Entra pelo mesmo port de scorer da ADR-0005, como scorer assíncrono; tipo padrão `ordinal`, direção `higher_is_better`. O `kind` do exemplo da §8 do PRD passa de `judge` para `builtin.judge`, coerente com o prefixo reservado das embutidas.
- **Rubrica como contrato:** novo formato `Rubric` em `magistrate-contracts`, com JSON Schema publicado (`rubric.v1.schema.json`): critério em texto, escala inteira (`min`, `max`), descrições opcionais por nível (âncoras) e se o juiz vê o `input` e o `expected` do caso. Validada antes do primeiro caso, como qualquer parâmetro de métrica.
- **Saída estruturada (JDG-02):** o juiz responde por uma chamada de ferramenta forçada com `{score, rationale}`, validada por schema e pela escala da rubrica. Resposta fora do formato ou da escala é erro de scoring daquele par (score nulo, motivo registrado), nunca um score inventado.
- **Juiz fixado e versionado (JDG-03):** `provider`, `model`, `temperature` (padrão 0) e `max_tokens` são obrigatórios ou explícitos na config; modelo com alias móvel (`-latest`) é recusado. O `run.json` grava, na definição de cada métrica de juiz, o provider, o modelo, os parâmetros, o modo, o hash da rubrica e a versão do template de prompt; e, em cada par, o hash do request, o modelo que respondeu, a origem da resposta (`live`, `replay` ou `fake`), os tokens e a justificativa.
- **Três modos (JDG-04):** `live` chama o provider e grava cada resposta num arquivo de gravações (JSONL, um request por linha, por hash); `replay` responde só a partir desse arquivo, casando pelo hash do request, sem rede, e um request sem gravação é erro de scoring que diz como gravar; `fake` responde por script (por `case_id`, com resposta padrão) ou, sem script, com um score determinístico derivado do hash do request. O hash cobre provider, modelo, parâmetros, prompt e schema da resposta, e nunca a chave de API.
- **Provider `anthropic`:** o primeiro adapter `live`, sobre a Messages API com `httpx` (já dependência do core), sem SDK no core (ports & adapters). Timeout, retries com backoff e jitter em 429, 5xx e falha de conexão; a chave vem de uma variável de ambiente (`ANTHROPIC_API_KEY` por padrão), verificada antes do primeiro caso, e nunca aparece no `run.json` nem nas gravações.
- **Scoring concorrente:** os pares passam a ser avaliados em paralelo, limitados por `run.concurrency`, com o resultado montado na mesma ordem (`case_id`, `repetition`) de antes. Com métricas determinísticas nada muda; com o juiz, uma suíte de 200 casos deixa de fazer 200 chamadas em série.
- **Score com detalhe:** o port de scorer passa a aceitar, além de um número, um score com justificativa e metadados da chamada; o `run.json` grava isso em `CaseResult.score_details`. Qualquer plugin pode usar, não só o juiz.
- **CLI:** `magistrate run --judge-mode {live,replay,fake}` sobrescreve o modo de todas as métricas de juiz da suíte (a mesma config grava em `live` localmente e roda em `replay` no CI); o resumo da run mostra o modo do juiz.
- **Contrato:** `Rubric` (novo); `MetricDefinition.judge` e `CaseResult.score_details` (novos, opcionais). Mudanças compatíveis: `schema_version` continua `1`, `magistrate-contracts` vai para `0.5.0`, tag `contracts-v0.5.0`.
- **Exemplo e demo:** `examples/simple-agent` ganha uma rubrica, uma config `magistrate.judge.yaml` em modo `replay` e as gravações commitadas; `magistrate run -c examples/simple-agent/magistrate.judge.yaml` roda sem rede e sem chave. Um teste ponta a ponta roda essa demo com a rede bloqueada.
- **ADR-0006:** modelo do juiz LLM: rubrica como contrato, saída por ferramenta forçada, o que entra no hash do request, gravações por hash (e não por sequência, como no Chronicle), semântica de falha e o que fica gravado no `run.json`.

## Capabilities

### New Capabilities
- `judge`: métrica `builtin.judge`, formato da rubrica, prompt e saída estruturada, fixação e registro do provider e do modelo, modos `live`, `replay` e `fake`, gravações por hash do request, provider `anthropic`, tratamento de chave de API.

### Modified Capabilities
- `contracts`: novo formato `Rubric` com JSON Schema; o `run.json` ganha a definição do juiz por métrica e os detalhes de score por par.
- `metrics`: o scorer pode devolver um score com justificativa e metadados; os pares são avaliados em paralelo, limitados pela concorrência da run, sem mudar o resultado.
- `cli`: `magistrate run --judge-mode` e o modo do juiz no resumo da run.

## Fora de escopo

- Avaliação pareada (A vs B) com troca de posição (JDG-05) e concordância com rótulos humanos, `magistrate judge calibrate` (JDG-06): change 16.
- Outros providers (OpenAI, compatíveis com OpenAI, Ollama) e providers registrados por plugin: o port `JudgeProvider` fica pronto para eles, mas só `anthropic` é entregue. Um provider novo é um adapter, sem mudar a métrica.
- Custo em USD das chamadas do juiz e orçamento (`max_cost_usd`): exigem tabela de preços e entram na change 11 (`cache-resume-and-budget`). Esta change grava os tokens por chamada, que é o insumo.
- Cache de respostas do juiz entre runs como otimização (RUN-09): o `replay` resolve a reprodutibilidade; o cache de custo é da change 11.
- Juiz de trajetória sobre eventos do Chronicle (RSC-03): change 18.
- Repetir a chamada quando a resposta vem fora do formato (auto-reparo): uma resposta inválida é erro de scoring visível; a decisão fica registrada na ADR-0006.
- Rescore com outro juiz sobre um `run.json` gravado: change 12, que reaproveita esta métrica.

## Integração com o Chronicle

Não muda o protocolo do target: `CaseRequest` e `CaseOutcome` continuam iguais, e quem fixou `contracts-v0.4.0` continua válido. O juiz do Magistrate é independente do LLM gateway do Chronicle (decisão D7): nenhum código do Chronicle é importado, só o vocabulário de modos (`live`, `replay`, `fake`) é o mesmo. A diferença é intencional e registrada na ADR-0006: o gateway do Chronicle casa o replay pela sequência das chamadas de uma execução; o juiz casa por hash do request, porque os pares são avaliados em paralelo e em qualquer ordem. O `evals-harness` do Chronicle (change 15 de lá) pode usar `builtin.judge` sobre o output do `chronicle eval-case` sem nenhuma mudança no Chronicle; a rubrica é um contrato publicado que ele pode versionar no próprio repositório.

## Impact

- **Código novo:** `packages/core/src/magistrate/judge/` (métrica, rubrica carregada, prompt, hash do request, clientes `live`/`replay`/`fake`, gravações, provider `anthropic`), `packages/contracts/src/magistrate_contracts/rubric.py`, testes em `tests/judge/`.
- **Alterado:** `packages/contracts/src/magistrate_contracts/run.py` (`JudgeDefinition`, `JudgeCall`, `ScoreDetail`, `MetricDefinition.judge`, `CaseResult.score_details`), `schemas.py` e `schemas/` (novo `rubric.v1.schema.json`, `run.v1.schema.json`), versão de `magistrate-contracts` (0.5.0); `metrics/base.py` (score com detalhe), `metrics/scoring.py` (concorrência e detalhes), `metrics/resolve.py` (definição do juiz), `metrics/builtin/__init__.py`, `runner/execute.py`, `cli_run.py` (`--judge-mode`), `examples/simple-agent/`.
- **Dependências:** nenhuma nova no runtime (`httpx` já é do core). Os contratos continuam só com `pydantic`.
- **Documentação:** `docs/adr/0006-llm-judge.md`, `docs/judge.md` (rubricas, modos, gravações, provider), `docs/metrics.md` (`builtin.judge` na tabela), `README.md`, `docs/PRD.md` §8 (`kind: builtin.judge`, `rubric` e `recordings`).
