## Context

A change 9 deixou pronto o protocolo: `CaseRequest.baseline_trace_ref` existe desde a `contracts-v1`, `target.modes` declara o suporte e o runner resolve um modo efetivo por run (`effective_mode` em `runner/execute.py`), que vai para o `run.json`. Ninguém preenche `baseline_trace_ref`, o `run.json` não diz contra o que uma run `hybrid` foi feita, e `compare` avisa "modos diferentes" justamente no caso que esta change quer normalizar (base `live`, head `hybrid`). A Action roda base e head de forma independente (`action/run.sh`).

## Goals / Non-Goals

**Goals:**
- A head do PR roda em `hybrid` contra a run da base sem configuração extra, quando o target declara `hybrid`; sem regressão para quem não declara.
- O `run.json` e os relatórios dizem quando e contra o quê a comparação foi híbrida.
- Prova por simulação de que o ganho existe (meta da §11) e de onde ele não existe.

**Non-Goals:**
- Implementar CH-2 (o `hybrid` do LLM gateway é do Chronicle).
- Reaproveitar a baseline da `main` entre PRs (change 11).
- Escolher o modo automaticamente pelo diff do PR.

## Decisions

### D1. A baseline é um argumento da run: `magistrate run --baseline <run>`
O runner precisa do `trace_ref` de cada caso da base *antes* de executar a head, então a baseline entra na run, não no `compare`. Aceita caminho, diretório ou `run_id` (mesmo resolvedor de `compare`/`report`). Uma baseline ilegível ou de outra suíte é erro (código 1) antes do primeiro caso: com outra suíte, o `compare` falharia depois de gastar a run inteira.
*Alternativa:* `magistrate compare --run-head` executando a head internamente — mistura dois comandos que hoje são independentes e quebra o fluxo da Action e do Chronicle.

### D2. Resolução do modo com baseline (refina ADR-0010 D3)
Modo pedido = `--mode`, senão `hybrid` se há baseline, senão `target.mode`. Então:
1. `hybrid` sem baseline → `live` (não há o que reaproveitar; o exemplo do PRD §8 com `target.mode: hybrid` faz a run da base sair em `live`, que é o correto).
2. Modo suportado → ele mesmo.
3. Não suportado e pedido só implicitamente pela baseline → `target.mode`, com aviso de que a baseline foi ignorada. *Por quê:* a base rodou em `target.mode`; cair para `live` faria a head rodar em outro modo e criaria a diferença de ruído que o gate quer evitar. É o que mantém a Action inofensiva para targets sem `hybrid` (como o `simple-agent`).
4. Não suportado e pedido explicitamente → `live` com aviso (comportamento da change 9).

`--baseline` com `--mode` diferente de `hybrid` é erro de uso (código 2): a baseline só tem efeito em `hybrid`, e aceitá-la em silêncio esconderia um engano. *Alternativa:* ignorar com aviso — mais permissivo, mas o usuário que pediu `replay` com baseline quase certamente queria outra coisa.

### D3. Trace por (caso, repetição), com queda para a menor repetição do caso
O trace da mesma repetição é o par natural. Se a base teve menos repetições (ou a repetição falhou por infraestrutura), usar a menor repetição do caso com `trace_ref` ainda reaproveita o trabalho inalterado; o pareamento estatístico é por caso (médias por caso, STA-03), então isso não cria dependência indevida. Caso sem trace segue sem `baseline_trace_ref`: para o target, é um caso ao vivo. *Alternativa:* exigir a mesma repetição — perderia o ganho sempre que `repetitions` muda entre base e head.

### D4. Registro: `baseline_run_id` na run e `baseline_trace_ref` por resultado
Só em runs cujo modo efetivo é `hybrid`. Por resultado porque o número de pares que de fato receberam trace é o que diz se o ganho se aplicou (uma base com metade dos casos em erro reduz muito o ganho), e porque o relatório e o rescore futuro (change 12) podem ligar cada caso ao trace de origem. A baseline não entra no `config_hash`: o hash identifica a suíte, como `--mode` e `--judge-mode`.

### D5. A comparação é híbrida quando `head.mode == hybrid` e `head.baseline_run_id == base.run_id`
É uma propriedade do par (base, head), calculada em `compare_runs` (`RunComparison.hybrid`, `head_baseline_run_id`, `baseline_traces`), usada pela tabela, pelo JSON e pelos relatórios. Nesse caso o aviso de modos diferentes some (é o cenário esperado: base `live`, head `hybrid`). Head `hybrid` contra outra run gera aviso próprio: a redução de variância não vale para essa base.

### D6. Action: head com `--baseline` por padrão, input `hybrid` para desligar
A Action já tem a run da base no mesmo job e no mesmo ambiente (o event store local do Chronicle vê as duas). Passar `--baseline` é inofensivo para targets sem `hybrid` (D2.3). O input `hybrid: false` existe para quem quiser medir o ganho comparando com `live`.

### D7. Simulação: ruído por chamada de LLM, 3 componentes encadeados
Score = verdade do caso + soma dos ruídos de cada componente, com ruído N(0, σ²·k) para um componente de k chamadas: Planner 1, Coder 3 (as `iterations` do exemplo do PRD §7.3), Reviewer 1, σ = 0,04. Em `live` a head sorteia todos os ruídos; em `hybrid` reaproveita os da base até o componente alterado e sorteia a partir dele. A variância da diferença cai de 2σ²·5 para 2σ²·1, então o MDE cai ≈ √5 ≈ 2,24× (protótipo: 2,25× em n=20). Com componentes de mesma variância o ganho seria √3 ≈ 1,7×; a premissa de mais chamadas no Coder fica explícita no ADR e no teste. Mudança no Planner: razão 1,0, e o teste afirma isso para não vender ganho que não existe. A comparação usada é a real (`compare_paired`, bootstrap BCa pareado), com as mesmas configurações da calibração.

### Contratos em `magistrate-contracts`
- `RunArtifact.baseline_run_id: Ulid | None` (novo, opcional).
- `CaseResult.baseline_trace_ref: TraceRef | None` (novo, opcional).
- `run-artifact` continua `schema_version` 1 (aditivo); `CaseRequest`/`CaseOutcome` sem mudança.
- Pacote 0.6.0 → 0.7.0, tag `contracts-v0.7.0`.

### ADR
Sim: `docs/adr/0011-hybrid-replay-comparison.md`, com D2, D3, D5 e D7 (mudam o que o Chronicle recebe e o que o gate afirma).

## Risks / Trade-offs

- [O ganho da simulação depende da premissa de ruído por chamada] → premissa documentada no ADR, teste com o caso sem ganho (mudança no Planner) e `baseline_traces` no relatório para mostrar quando o ganho não se aplicou.
- [Target que declara `hybrid` mas não implementa CH-2 direito] → o gate continua correto (só perde poder); o relatório mostra que a comparação foi híbrida, então um ganho ausente é visível.
- [A vs A em `hybrid` com n pequeno perto de 5% de falso positivo] → o teste de A vs A cobre n=20 e n=200; se o BCa com n pequeno passar do limite, o problema é da calibração (change 6), não do modo.
- [Base e head em ambientes diferentes (trace da base inexistente para o target)] → é responsabilidade do target cair para live no caso (CH-2: divergência não é erro); documentado no guia.

## Migration Plan

Aditivo: runs antigas continuam legíveis (campos ausentes), configs não mudam, a Action passa a usar `--baseline` sem efeito para targets sem `hybrid`. O Chronicle sobe para `contracts-v0.7.0` quando quiser.
