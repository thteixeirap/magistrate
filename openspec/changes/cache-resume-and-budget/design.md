## Context

O runner (`runner/execute.py`) já executa cada par (caso, repetição) com retry, rate limit e timeout, e o `run.json` só é gravado no fim, depois do scoring. Não há estado entre runs: uma run interrompida perde tudo (Ctrl-C termina com 130 e nada gravado), e duas runs iguais chamam o target duas vezes. `run.max_cost_usd` existe no contrato da config desde a `contracts-v1`, mas a CLI só avisa que não o aplica. A Action (`action/run.sh`) sempre reexecuta a base num worktree do commit base. `RunArtifact.target_version` existe e nunca é preenchido.

## Goals / Non-Goals

**Goals:**
- Reexecutar uma suíte sem mudança no agente não chama o target de novo (RUN-09).
- Uma run interrompida ou abortada continua de onde parou, com o mesmo `run_id` (RUN-10).
- Nenhuma execução passa do teto de custo declarado sem parar (NFR-03, CI-05).
- No PR, a base vem do artefato publicado pela `main` em vez de ser reexecutada (CI-04).

**Non-Goals:**
- Cache distribuído (Redis) ou persistido entre jobs da Action.
- Orçamento do juiz LLM (não há custo em USD do juiz no `run.json`).
- Escolher uma baseline da `main` de outro commit que não o base do PR.

## Decisions

### D1. Cache opcional, ligado só com versão do target explícita
`magistrate run --cache --target-version <v>`. A chave é o SHA-256 do JSON canônico de: versão do formato do cache, `target` da config **como escrita** (antes da interpolação, como o `config_hash`), `target_version`, o caso como está no dataset, o digest (`digest_path`) de cada arquivo ou diretório que o caso referencia por `dataset.refs`, o modo efetivo, a `repetition` e o `baseline_trace_ref` enviado. `--cache` sem `--target-version` é erro de uso (código 2).
*Por quê:* no caso mais comum (target shell no próprio repositório), a config do target é igual na base e na head; sem uma versão, a head reaproveitaria as respostas da base e o gate compararia a base com ela mesma. Exigir a versão torna o perigo explícito e barato de evitar (`--target-version "$(git rev-parse HEAD)"`, ou um hash do diretório do agente).
*Alternativas:* versão derivada automaticamente do git (falha fora de um repositório e com árvore suja); cache ligado por padrão (perigoso pelo motivo acima).
Valores de variáveis de ambiente interpoladas não entram na chave (seriam segredos no disco); trocar a chave de API não invalida o cache, e isso fica documentado.

### D2. Cache em arquivos JSON, um por chave, sem dependência nova
`.magistrate/cache/<2 primeiros hex>/<hash>.json` com `{"outcome": <CaseOutcome>, "latency_ms": ...}`, gravado de forma atômica (arquivo temporário + `os.replace`). Só `CaseOutcome` é guardado (inclusive com `outcome.error`, que é o resultado do agente); falha de infraestrutura nunca é guardada. Uma entrada ilegível é tratada como ausente (e sobrescrita). Um par do cache usa a latência gravada, para as métricas de latência continuarem comparáveis, e não passa pelo rate limit nem pelo retry.
*Por quê não `diskcache` (PRD §6):* ele serializa com pickle (ler um cache de outra máquina executa código) e esconde o conteúdo; JSON é inspecionável e o volume (um arquivo por par) é pequeno. O cache fica atrás de um protocolo `ResponseCache` (`get`/`put`), e o adapter Redis do modo servidor entra depois sem mudar o runner. O ADR registra o desvio do §6.

### D3. `cached` por resultado no `run.json`; `totals.cost_usd` não muda
`CaseResult.cached: bool = False`. `totals.cost_usd` continua a soma dos custos reportados de todos os resultados (é o custo de produzir aquelas respostas e precisa ser comparável entre runs com e sem cache); o custo gasto de fato (`spent_usd`, só os pares não cacheados) aparece no resumo da CLI e é o que o orçamento usa.

### D4. Journal por run, sempre ligado
Toda run grava `.magistrate/runs/<run_id>/journal.jsonl`, mesmo com `--out` em outro lugar: uma linha de cabeçalho (`journal: 1`, `run_id`, `created_at`, `suite`, `config_hash`, `dataset_hash`, `mode`, `baseline_run_id`, `target_version`), uma linha por par concluído (o `CaseResult` sem scores) e uma linha `{"segment_s": ...}` com a duração de cada trecho executado, escrita no `finally` (Ctrl-C ou orçamento incluídos). Cada linha é escrita e descarregada (`flush`) quando o par termina. O journal é apagado depois que o `run.json` é gravado.
`--resume <run_id | journal>`: o journal precisa bater com a run pedida (mesmo `config_hash` da config como escrita, `dataset_hash`, modo efetivo, `baseline_run_id` e `target_version`); diferença é erro (código 1) que nomeia o campo. Os pares do journal não são executados de novo, inclusive os que terminaram em erro de infraestrutura. `duration_s` é a soma dos trechos. Uma última linha truncada (queda no meio da escrita) é ignorada; qualquer outra linha inválida é erro.
*Por quê o mesmo comando:* o journal não guarda o caminho da config nem os traces da baseline; pedir o mesmo comando e conferir os hashes é mais simples e mais seguro que reconstruir a run a partir do journal. `--judge-mode` pode mudar (o scoring roda no fim, sobre tudo).
*Alternativa:* retomar só com o cache — exigiria `--target-version` e geraria um `run_id` novo; o journal funciona sempre.
*Implementação:* "sempre ligado" é da CLI: `run_suite` só grava o journal quando recebe `runs_dir` (padrão `None`), para a biblioteca e os testes do runner não escreverem no diretório atual; a CLI passa `.magistrate/runs` e, depois de gravar o `run.json`, apaga o journal (`run_suite` o deixa em disco). Numa retomada, o journal é reaberto no caminho de onde foi lido (a última linha truncada é cortada antes de anexar).

### D5. Orçamento: teto efetivo, contagem e aborto
Teto efetivo = menor entre `run.max_cost_usd` e `--max-cost-usd` (a flag não entra no `config_hash`, como `--judge-mode`). Gasto = soma dos `usage.cost_usd` dos pares executados nesta invocação (cache e journal não contam). Quando o gasto passa do teto (estritamente maior), o runner para de iniciar pares, cancela os que estão em andamento (o par que estourou já está no journal), e `run_suite` levanta `BudgetExceeded(spent, limit)`; a CLI termina com código 4, sem `run.json`, e diz como retomar. O estouro pode passar do teto pelo custo de um par mais os em andamento: o custo só é conhecido quando o target responde.
Estimativa (NFR-03): antes do primeiro par, com uma run de referência (a `--baseline`, ou os pares já feitos da retomada), estimativa = custo médio por resultado da referência × pares a executar; vai para a saída de erro e para o resumo (`estimated_cost_usd`, `null` sem referência). Estimativa acima do teto só gera aviso (o híbrido costuma custar menos que a base). Teto declarado e nenhum par com `cost_usd` reportado: aviso de que o orçamento não pôde ser aplicado.

### D6. Baseline da `main` por artefato do commit (CI-04)
Num evento `push`, a Action roda só o workspace (`MAGISTRATE_PUBLISH=true` no `run.sh`) e sobe o `run.json` como artefato `magistrate-baseline-<slug da config>-<sha>`. Num PR, antes do `run.sh`, a Action chama `magistrate github fetch-run --name magistrate-baseline-<slug>-<base sha> --commit <base sha> --out <dir>/base/run.json`: lista os artefatos por nome na API (`GET /repos/{repo}/actions/artifacts?name=`), pega o mais recente não expirado, baixa o zip (redirecionamento sem o cabeçalho de autorização, que o httpx já remove entre origens), extrai o único `run.json` (até 64 MiB), valida como `RunArtifact` e confere `git.commit`. Código 0 quando grava, 1 em erro (API, zip, `run.json` inválido ou de outro commit) e **3 quando não há artefato** (falta esperada: a Action roda a base como hoje). Em qualquer código diferente de 0, a Action avisa e segue rodando a base. O `run.sh` recebe o caminho em `MAGISTRATE_BASE_RUN` e, se o arquivo existe, usa-o sem criar o worktree; isso deixa o `run.sh` testável sem rede.
*Por quê o commit exato:* a base de um PR é sempre um commit da `main`; aceitar o artefato de outro commit compararia contra um agente diferente sem aviso. O workflow de `push` da `main` não deve ter filtro de caminhos, para todo commit ter baseline (para o exemplo, que é barato, isso é feito no `magistrate.yml`).
Permissão necessária: `actions: read`. Sem ela, a busca falha com aviso e a base roda como antes.

### D7. Orçamento na Action
Input `max-cost-usd` (padrão vazio). O `run.sh` passa `--max-cost-usd` com o orçamento à base e, à head, o orçamento menos o `spent_usd` da base (lido do resumo `--json` da CLI, que o `run.sh` passa a gravar em `<side>/summary.json`). Base reaproveitada gasta 0. Código 4 da CLI vira código 4 do `run.sh`, e o step `Gate` falha com "o orçamento de custo foi estourado". Sem comentário no PR nesse caso (não há comparação).

*Implementação:* o `run.sh` grava o output `verdict` como `published` (modo publish) ou `budget-exceeded` (código 4); se a base já gastou todo o orçamento, o head nem roda (`--max-cost-usd` precisa ser positivo) e o resultado é o mesmo código 4. O artefato de baseline é publicado por um step próprio do `action.yml` (`Publish the baseline`), e o upload geral das runs não acontece no modo publish.

### Códigos de saída de `magistrate run`
0 run gravada; 1 config, dataset, métrica, baseline, journal ou target inválido; 2 uso; **4 orçamento estourado**; 130 interrompida (agora com dica de `--resume`).

### Contratos em `magistrate-contracts`
- `CaseResult.cached: StrictBool = False` (novo, opcional, "since contracts 0.8.0").
- `run-artifact` continua `schema_version` 1 (aditivo). `RunConfig`, `CaseRequest` e `CaseOutcome` sem mudança.
- Pacote 0.7.0 → 0.8.0, tag `contracts-v0.8.0`.
- O journal e as entradas do cache são formatos internos do core (estado local, não fronteira entre repositórios), versionados por um campo próprio e não publicados como schema.

### ADR
Sim: `docs/adr/0012-cache-resume-and-budget.md`, com D1, D2 (desvio do `diskcache` do §6), D4, D5 e D6.

## Risks / Trade-offs

- [Versão do target errada ou reaproveitada reaproveita respostas velhas] → o cache só liga com `--target-version` explícita, o `run.json` marca `cached` por resultado e grava `target_version`; a Action não liga o cache.
- [Estouro do teto pelo custo dos pares em andamento] → documentado; com `concurrency` alto o excesso cresce, e o aviso de estimativa antes de começar ajuda a ajustar.
- [Target que não reporta custo torna o teto inócuo] → aviso explícito no fim da run.
- [Artefato da `main` expirado (90 dias) ou ausente] → a Action roda a base como antes; nenhuma regressão de comportamento.
- [Journal de outra versão do Magistrate] → campo `journal: 1`; versão desconhecida é erro claro.
