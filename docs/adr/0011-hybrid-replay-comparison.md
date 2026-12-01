# 0011. Replay híbrido: baseline na run, modo efetivo e simulação do ganho

- **Status:** Aceito
- **Data:** 2026-12-01
- **Change:** `openspec/changes/hybrid-replay-comparison`

## Contexto e problema

Os datasets do Chronicle têm 10 a 30 casos (PRD §7.1.1). Com esse n, um gate que roda base e head
ao vivo diz `inconclusive` em quase toda mudança: a variância do sistema inteiro (Planner, Coder,
Reviewer) cobre o efeito da parte que o PR mudou. O replay híbrido (RUN-11, decisão D2 do §14) faz
a head reaproveitar da baseline o que não mudou. A ADR-0010 deixou o protocolo pronto
(`CaseRequest.baseline_trace_ref`, `target.modes`, modo efetivo); faltava o Magistrate preencher a
baseline por caso, registrar e mostrar que a comparação foi híbrida, e provar o ganho.

## Critérios de decisão

- A Action tem que continuar inofensiva para targets sem `hybrid` (PRD §13: CH-2 pode atrasar).
- Base e head têm que rodar no mesmo modo quando o `hybrid` não está disponível, ou o gate mede a
  diferença de ruído do modo e não a da mudança.
- O `run.json` e os relatórios não podem esconder que a comparação foi híbrida, nem contra quê.
- O ganho afirmado tem que ser medido pela mesma comparação do gate, e a simulação tem que mostrar
  também onde ele não existe.

## Decisão

1. **A baseline é argumento da run** (`magistrate run --baseline <run>`: caminho, diretório ou
   `run_id`). O runner precisa do `trace_ref` de cada caso antes de executar a head. Baseline
   ilegível ou de outra suíte é erro (código 1) antes do primeiro caso.
2. **Resolução do modo (D2).** Modo pedido = `--mode`, senão `hybrid` com baseline, senão
   `target.mode`. `hybrid` sem baseline roda em `live`. Modo suportado: ele mesmo. Não suportado e
   pedido só implicitamente pela baseline: `target.mode`, com aviso de que a baseline foi
   ignorada. Não suportado e pedido explicitamente: `live`, com aviso. `--baseline` com `--mode`
   diferente de `hybrid` é erro de uso (código 2).
3. **Trace por (caso, repetição), com queda para a menor repetição do caso (D3).** Caso sem trace
   na baseline segue sem `baseline_trace_ref` (o target o roda ao vivo). O pareamento estatístico
   é por caso, então a queda não cria dependência indevida.
4. **Registro (D4).** `run.json` ganha `baseline_run_id` (só em runs `hybrid`) e, por resultado,
   `baseline_trace_ref`. A baseline não entra no `config_hash`. `magistrate-contracts` 0.7.0.
5. **A comparação é híbrida quando `head.mode == hybrid` e `head.baseline_run_id == base.run_id`
   (D5).** É propriedade do par: `compare` e os relatórios marcam, com a contagem de pares com
   trace; o aviso de modos diferentes deixa de aparecer. Head `hybrid` contra outra run gera aviso
   próprio.
6. **A Action passa `--baseline` na head (D6)**, com input `hybrid` (padrão `true`) para desligar.
7. **Simulação do ganho (D7).** Score = verdade do caso + soma dos ruídos dos componentes, com
   ruído N(0, σ²·k) para k chamadas de LLM: Planner 1, Coder 3 (as `iterations` do exemplo do PRD
   §7.3), Reviewer 1, σ = 0,04. Em `live` a head sorteia todo o ruído; em `hybrid` reaproveita o da
   base até o componente alterado. A variância da diferença cai de 2σ²·5 para 2σ²·1, então o MDE
   cai ≈ √5. Resultado medido (n=20, 200 simulações, `compare_paired` com a configuração da
   calibração): MDE 0,078 em `live` contra 0,036 em `hybrid` (2,2×); mudando o Planner a razão é
   1,0; A vs A em `hybrid` dá 3,5% de `regressed` em n=20 e 2% em n=200.

## Premissas e limites

- O ganho depende de o ruído crescer com o número de chamadas e de o componente alterado vir
  depois da maior parte delas. Com componentes de mesma variância o ganho seria √3 ≈ 1,7×, abaixo
  da meta de 2× da §11; a premissa de mais chamadas no Coder é explícita aqui e no teste.
- O ganho real depende do CH-2 (o gateway do Chronicle servir da baseline). O `fake-chronicle`
  só ecoa a baseline. Se o target declara `hybrid` e não reaproveita nada, o gate continua correto
  e só perde poder; o relatório mostra os pares com trace para o ganho ausente ser visível.

## Opções descartadas

- `magistrate compare --run-head`, executando a head dentro do `compare`: mistura dois comandos
  independentes e quebra o fluxo da Action e do Chronicle.
- Cair para `live` quando o `hybrid` implícito não é suportado: a head rodaria em outro modo que
  a base e criaria a diferença de ruído que o gate quer evitar.
- Ignorar com aviso `--baseline` com `--mode` diferente de `hybrid`: quem pediu `replay` com
  baseline quase certamente queria outra coisa.
- Exigir a mesma repetição: perderia o ganho sempre que `repetitions` muda entre base e head.

## Consequências

- `magistrate-contracts` 0.7.0 (campos opcionais novos; `schema_version` continua 1), tag
  `contracts-v0.7.0`. Runs antigas continuam legíveis.
- Com CH-2 pronto, o Chronicle só precisa declarar `hybrid` em `target.modes`.
- Reaproveitar a run da base entre PRs (cache) é da change 11.
