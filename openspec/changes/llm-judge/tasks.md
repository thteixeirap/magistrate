## 1. Contratos

- [x] 1.1 Adicionar `Rubric` e `RubricScale` em `magistrate_contracts/rubric.py` (D4, D16): `ContractModel`, `min < max`, chaves de `anchors` dentro da escala, regras na descrição do schema; exportar do topo do pacote e registrar `rubric` em `CONTRACTS`; testes de "Rubrica mínima", "Campo desconhecido", "Escala vazia", escala invertida e âncora fora da escala
- [x] 1.2 Adicionar `JudgeMode`, `JudgeDefinition`, `JudgeCall`, `ScoreDetail`, `MetricDefinition.judge` e `CaseResult.score_details` em `run.py` (D16); testes de "Definição de juiz", "Detalhe de score", "Origem desconhecida" e "Run gravada antes do juiz" (fixture de `run.json` da 0.4.0)
- [x] 1.3 Subir `magistrate-contracts` para `0.5.0`, rodar `make schemas`, adicionar `schemas/examples/rubric.v1.json`, exemplos inválidos (rubrica com campo desconhecido, `source: cache` no run) e uma métrica de juiz em `schemas/examples/run.v1.json`; confirmar que os testes de divergência, exemplos e fronteiras passam e que `case-request` e `case-outcome` não mudaram

## 2. Port de scorer

- [x] 2.1 Adicionar `Scored` e estender `ScoreValue` em `metrics/base.py`; em `scoring.py`, desembrulhar `Scored`, aplicar `check` ao valor e gravar `score_details` só quando o valor passa (D11); testes de "Plugin com justificativa", "Métrica embutida sem detalhe" e valor recusado sem detalhe
- [x] 2.2 Tornar `score_results` concorrente com `concurrency` (semáforo + `gather`, ordem preservada) e chamar `aclose()` opcional dos scorers num `finally` em `run_suite` (D12); testes de "Avaliação concorrente limitada" (contador de pico com 20 pares e concorrência 4), "Ordem de término não muda o resultado" (atrasos aleatórios com seed) e cancelamento propagado
- [x] 2.3 Ler `judge_definition` opcional do scorer em `resolve.py` e gravá-lo em `MetricDefinition.judge` (D13); teste com um plugin falso que expõe a definição

## 3. Peças puras do juiz

- [x] 3.1 Implementar `judge/params.py` (`JudgeParams`, `JudgeSettings`, `JudgeMode`, recusa de `-latest`, padrões de `temperature`, `max_tokens`, `timeout_s`, `retries`) e `judge/rubric.py` (carregar YAML, validar com `Rubric`, hash canônico, caminho dentro da raiz) (D3, D4); testes de "Modelo com alias móvel", "Rubrica inexistente", "Rubrica alterada" (hash muda), YAML reformatado (hash igual) e parâmetro desconhecido em `judge`
- [x] 3.2 Implementar `judge/prompt.py` (com `JudgeRequest.hash`) (D5, D7): `PROMPT_VERSION`, blocos delimitados com JSON canônico, `include_input`/`include_expected`, `NotApplicable` para caso sem `expected`, hash do request; testes de "Output com instrução embutida", "Mesmo request, mesmo hash", "Modelo diferente", hash fixado de um request conhecido (protege o template) e independência de chave, modo e nome da métrica
- [x] 3.3 Implementar `judge/verdict.py` (D6): `parse_verdict` com `StrictInt`, escala e `rationale` não vazio, `InvalidJudgeResponse`; testes de "Resposta válida", "Score fora da escala", "Sem objeto estruturado", score booleano, score `4.0` e justificativa vazia

## 4. Gravações e clientes

- [x] 4.1 Implementar `judge/recordings.py` (D8): leitura com "última vence", linha malformada como `MetricParamError` com número da linha, append com lock e `flush`, criação de diretórios; testes de leitura, duplicata, linha malformada, arquivo ausente e 50 appends concorrentes sem linha corrompida
- [x] 4.2 Implementar `judge/clients.py` (D9): `LiveClient`, `ReplayClient` (`ReplayMiss` com hash e instrução), `FakeClient` com script (por `case_id`, `default`, `FakeScriptMiss`) e sem script (score determinístico pelo hash dentro da escala); testes de "Request não gravado", "Fake por script", "Fake sem script" (duas runs iguais, dentro da escala, Hypothesis sobre escalas) e script inválido como erro de config

## 5. Provider Anthropic

- [x] 5.1 Implementar `judge/providers/base.py` e `providers/anthropic.py` sobre `httpx` (D10): request com ferramenta forçada, leitura defensiva do bloco `tool_use`, `ANTHROPIC_BASE_URL`, retries em 429/5xx/timeout/conexão com `RetryPolicy` e `retry-after`, `JudgeProviderError` sem retry em 4xx; testes só com `httpx.MockTransport` de "Rate limit transitório", "Erro permanente", resposta sem `tool_use`, formato do request enviado (headers, `tool_choice`) e de que a chave nunca aparece em mensagens de erro nem em `repr`

## 6. Métrica `builtin.judge`

- [x] 6.1 Implementar `judge/metric.py` (`JudgeMetric`, `JudgeScorer`) e registrar `builtin.judge` na tabela de embutidas (D1, D2, D9, D13): tipos aceitos, `binary` só com escala 0..1, `build` que resolve caminhos, carrega rubrica, script e gravações, verifica a chave em `live` e o provider, `client_factory` injetável, `judge_definition`, `aclose`; testes de "Config do PRD", "Binária com escala de 1 a 5", "Gravações ausentes", "Chave ausente em live" (nenhum processo do target iniciado), "Provider desconhecido", "Caso sem expected" (nenhuma chamada) e "Definição gravada"
- [x] 6.2 Teste de integração `live` → `replay` com o provider sobre `MockTransport`: "Live grava" (3 linhas, mesmos scores em replay) e "Chave ausente dos artefatos" (`sk-test-123` ausente do `run.json`, das gravações e da saída da CLI)

## 7. CLI

- [x] 7.1 Adicionar `--judge-mode` ao `magistrate run` e o override em `run_suite` antes da resolução, com `config_hash` da config original (D14); coluna `judge` no resumo e `judge_mode` no `--json`; testes de "Config em live rodada em replay", "Modo no resumo", "Modo inválido" (código 2) e "Suíte sem juiz"

## 8. Demo, documentação e ADR

- [x] 8.1 Criar em `examples/simple-agent` a rubrica `rubrics/tool-choice.yaml`, a config `magistrate.judge.yaml` (`mode: replay`), `scripts/record_judge.py`, o alvo `make judge-demo` e as gravações commitadas em `judge-recordings/tool_choice.jsonl` (D15); atualizar o README do exemplo e incluir o script no `mypy`
- [x] 8.2 Teste ponta a ponta da demo em `tests/judge/test_demo.py`: CLI com `socket`/`httpx` bloqueados e sem `ANTHROPIC_API_KEY`, zero erros de scoring, mensagem apontando `make judge-demo` em caso de `ReplayMiss` ("Replay sem rede", "Prompt mudou sem regravar")
- [x] 8.3 Escrever `docs/adr/0006-llm-judge.md` (D17) e `docs/judge.md` (rubricas, parâmetros, modos, gravações, provider, segredos, prompt injection); adicionar `builtin.judge` em `docs/metrics.md`, atualizar `README.md` (juiz e versão dos contratos) e `docs/PRD.md` §8 (`kind: builtin.judge`, `rubric`, `recordings`)
- [x] 8.4 Rodar `make check` completo (format, lint, mypy strict, testes com cobertura ≥ 85%) e `openspec validate llm-judge --strict`, corrigindo o que falhar
