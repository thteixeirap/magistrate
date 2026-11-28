# 0010. Contexto de trace e modo de execução repassados ao target

- **Status:** Aceito
- **Data:** 2026-11-28
- **Change:** `openspec/changes/chronicle-reference-integration`

## Contexto e problema

RUN-05 pede que o target receba o contexto W3C de trace, para que o trace do sistema avaliado
(no Chronicle, a tarefa no event store) fique aninhado no caso. RUN-06 pede que o runner repasse
um modo de execução (`live`, `replay`, `hybrid`, `fake`) "quando o target declarar suporte". O
`CaseRequest` já tinha `trace_context` e `mode`, mas ninguém preenchia o primeiro, e o segundo
vinha só de `target.mode`. As duas decisões afetam o que o Chronicle vê no protocolo.

## Critérios de decisão

- Sem dependência nova no core (OpenTelemetry fica para quando o Magistrate exportar spans).
- O Magistrate funciona com targets que não suportam `hybrid` (PRD §13, CH-2 pode atrasar), e a
  change 10 vai pedir `hybrid` sozinha ao comparar com a baseline.
- O `run.json` não pode esconder com que modo a run foi feita.

## Decisão

1. **Um `trace_id` por run, um span por tentativa.** Cada tentativa (retries incluídos) recebe um
   `parent-id` aleatório e único na run; o `trace_id` é o mesmo para a run inteira. Se o runner
   roda com um `TRACEPARENT` válido (versão `00`, ids diferentes de zero), a run herda o
   `trace_id`, as flags e o `TRACESTATE`; um `TRACEPARENT` inválido é ignorado. Ids de
   `secrets.token_bytes`.
2. **O valor da tentativa sempre vence.** `TRACEPARENT`/`TRACESTATE` no shell e
   `traceparent`/`tracestate` no HTTP (sem diferenciar maiúsculas) sobrepõem `target.env`,
   `target.headers` e o ambiente do runner; sem `tracestate`, o `TRACESTATE` herdado é removido.
3. **Suporte declarado na config, com queda para `live`.** `target.modes` lista os modos que o
   target suporta além de `live` e de `target.mode`. `magistrate run --mode` pede um modo; um modo
   não declarado roda em `live` com aviso. O `run.json` grava o modo efetivo. `--mode` não entra
   no `config_hash`, como `--judge-mode`.

## Opções descartadas

- `trace_id` por caso: perde o agrupamento da run e não ajuda no aninhamento.
- Mesmo span em todos os retries: dois requests com o mesmo pai confundem a visualização.
- Erro para modo não declarado: obrigaria todo usuário a configurar algo para a change 10 não
  quebrar a suíte.
- Perguntar ao target os modos suportados (um comando `capabilities` no protocolo): muda o
  contrato e custa uma chamada a mais por run, por uma informação que é estática.

## Consequências

- `magistrate-contracts` 0.6.0 (campo opcional novo em `SuiteConfig.target`).
- Um target sem `target.modes` continua recebendo só `target.mode` (ou `live`).
- O `trace_id` não é gravado no `run.json`; quando houver exportação de spans, ele entra lá.
