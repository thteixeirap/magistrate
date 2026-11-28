## Context

O runner já envia `mode` (de `target.mode`) e o `CaseRequest` já tem os campos `trace_context` e `baseline_trace_ref` desde a `contracts-v1`, mas nenhum transporte preenche ou propaga o contexto de trace, e não existe forma de pedir um modo por run. O único target de exemplo é o `simple-agent`, que não se parece com o Chronicle (sem fixtures, sem medições, sem `trace_ref`). Motivação em proposal.md.

## Goals / Non-Goals

**Goals:**
- Propagação W3C correta e testável nos três transportes, sem dependência nova (sem OpenTelemetry).
- Um modo efetivo por run, honesto no `run.json`, que já sirva à change 10 (o `hybrid` automático contra a baseline vai cair para `live` em targets que não o declaram, como prevê o §13).
- Um target de referência que prove, por teste, que o Chronicle só precisa de `magistrate-contracts` e da CLI.

**Non-Goals:**
- Exportar spans ou gravar o `trace_id` no `run.json` (fica para quando houver OTel).
- `baseline_trace_ref` por caso e marcação de `hybrid` no relatório (change 10).

## Decisions

### D1. Um `trace_id` por run, um span por tentativa
Cada tentativa é uma chamada distinta ao target, então ganha um `parent-id` aleatório próprio; todas compartilham o `trace_id` da run, de modo que os traces do Chronicle de uma run inteira ficam agrupados. Se o runner roda com `TRACEPARENT` válido (ex.: um job de CI instrumentado), herda `trace_id`, flags e `TRACESTATE`, e os spans do target ficam sob o trace do CI.
*Alternativas:* um `trace_id` por caso (perde o agrupamento da run e não ajuda no aninhamento); reutilizar o span entre retries (dois requests com o mesmo parent confundem quem visualiza). Os ids vêm de `secrets.token_bytes`, com gerador injetável para os testes; ids zero são regerados (W3C proíbe).

### D2. O valor do runner vence `target.env` e `target.headers`
`TRACEPARENT`/`TRACESTATE` (shell) e `traceparent`/`tracestate` (HTTP, sem diferenciar maiúsculas) são sobrescritos por tentativa. Um valor fixo na config quebraria o aninhamento em silêncio; não há caso de uso legítimo para fixá-lo. Quando o contexto não tem `tracestate`, `TRACESTATE` é removido do ambiente do target para não vazar um estado que não corresponde ao `traceparent` enviado.

### D3. `target.modes` declara suporte; modo não declarado cai para `live`
RUN-06 diz "quando o target declarar suporte". A declaração fica na config, junto do target, como lista opcional `modes`; `live` e `target.mode` são sempre suportados (todo target roda ao vivo, e quem escreveu `target.mode` já declarou aquele modo). `magistrate run --mode` pede um modo; se o target não o declarou, a run roda em `live` com aviso, em vez de erro. *Por quê:* o §13 diz que o Magistrate funciona sem CH-2 "caindo para `live`", e a change 10 vai pedir `hybrid` automaticamente; um erro forçaria todo usuário a configurar algo para não quebrar. O `run.json` grava o modo efetivo, nunca o pedido: comparar duas runs com modos diferentes precisa ser visível.
*Alternativas:* erro de uso para modo não declarado (rígido demais para a change 10); descobrir o suporte perguntando ao target (exigiria um comando extra no protocolo e muda o contrato).
`--mode` não entra no `config_hash`, como `--judge-mode`: o hash identifica a suíte; o modo é registrado à parte em `run.json.mode`.

### D4. `fake-chronicle` determinístico, com variante de regressão
Um pacote Python em `examples/chronicle/fake_chronicle/`, só stdlib + `magistrate_contracts` (validação por `CaseRequest.model_validate_json`, saída por `CaseOutcome.model_dump_json`), mostrando o caminho que o Chronicle vai seguir. As medições derivam de um SHA-256 de (case id, conteúdo da fixture, variante), e o ruído de `live`/`hybrid` de um SHA-256 de (case id, repetição): reprodutível sem estado. `replay` e `fake` não têm ruído, o que dá a sanidade A vs A do NF-1 (§7.1). `hybrid` se comporta como `live` (sem baseline gravada não há o que reaproveitar; a redução de variância é da change 10). A variante `reviewer-regression` (por `FAKE_CHRONICLE_VARIANT`) subtrai 0,25 do `reviewer_score`, o suficiente para o gate acusar `regressed` com o dataset de referência.
*Alternativa:* um script único em `bin/` — perde o mypy strict e o teste de imports.

### D5. Testes de contrato com mensagens gravadas e regeráveis
`examples/chronicle/contract/*.request.json` + `*.outcome.json`, gerados por `scripts/record_contract.py` (`make chronicle-contract`). O teste valida cada mensagem pelo modelo e pelo JSON Schema commitado (com `jsonschema` `Draft202012Validator`, já usado em `tests/contracts`) e reexecuta o `fake-chronicle` comparando como JSON. Os mesmos arquivos são o que o Chronicle deve usar do lado dele (§7.4).

### Contratos em `magistrate-contracts`
- `SuiteConfig.target.*.modes: list[ExecutionMode]` (novo, opcional, sem repetição): `suite-config` continua `schema_version` 1 (campo opcional aditivo).
- `CaseRequest`/`CaseOutcome`: sem mudança (`schema_version` 1).
- Pacote 0.5.0 → 0.6.0, tag `contracts-v0.6.0`.

### ADR
Sim: `docs/adr/0010-trace-context-and-execution-mode.md`, com D1 a D3 (afetam o protocolo visto pelo Chronicle).

## Risks / Trade-offs

- [Run comparada com modos diferentes passa despercebida] → `run.json.mode` é o efetivo e o resumo da CLI o mostra; marcação no relatório vem na change 10.
- [Aviso de fallback ignorado no CI] → o modo efetivo também sai no `--json` do `run`, que a Action registra.
- [Gravações de contrato envelhecem quando o fake muda] → o teste falha nomeando o arquivo, e `make chronicle-contract` regenera.
- [Ruído do fake não representa o Chronicle real] → o fake serve para contrato e demo, não para calibração; a calibração continua na simulação de `tests/stats`.

## Migration Plan

Aditivo: configs existentes continuam válidas (`modes` vazio), runs antigas continuam legíveis. O Chronicle pode atualizar a tag para `contracts-v0.6.0` quando quiser.
