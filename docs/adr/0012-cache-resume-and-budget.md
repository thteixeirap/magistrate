# 0012. Cache de respostas, retomada de runs, orçamento de custo e baseline da main

- **Status:** Aceito
- **Data:** 2026-12-01
- **Change:** `openspec/changes/cache-resume-and-budget`

## Contexto e problema

Cada PR roda a suíte duas vezes (base e head), toda reexecução refaz chamadas pagas, uma run
interrompida perde tudo o que já gastou e `run.max_cost_usd` era lido e não aplicado. O PRD §13
coloca "custo de LLM no CI explode" como risco alto e a §11 fixa a meta de até US$ 1 por execução
no CI da demo (RUN-08 a RUN-10, CI-04, CI-05, NFR-03).

## Critérios de decisão

- Reaproveitar uma resposta velha por engano é pior que pagar de novo: o gate compararia a base
  com ela mesma.
- Nenhum segredo vai para o disco nem para a chave do cache.
- A run interrompida ou abortada tem que continuar sem refazer o que já custou, com o mesmo
  `run_id`.
- O teto de custo tem que parar a execução, não só avisar.
- A Action não pode piorar quando falta artefato, permissão ou rede.

## Decisão

1. **Cache opt-in, exigindo a versão do target (D1).** `magistrate run --cache --target-version
   <v>`. A chave é o SHA-256 do JSON canônico de: versão do formato do cache, `target` da config
   como escrita (antes da interpolação, como o `config_hash`), versão do target, o caso, o digest
   de cada caminho que o caso referencia em `dataset.refs`, o modo efetivo, a repetição e o
   `baseline_trace_ref` enviado. `--cache` sem `--target-version` é erro de uso (código 2): no
   caso comum (target shell no próprio repositório) a config do target é igual na base e na head,
   e sem versão a head reaproveitaria as respostas da base. Valores de variáveis de ambiente
   interpoladas não entram na chave; trocar a chave de API não invalida o cache.
2. **Arquivos JSON, sem dependência nova (D2).** `.magistrate/cache/<2 hex>/<hash>.json`, escrita
   atômica (temporário e `os.replace`), só o `CaseOutcome` e a latência. O que o agente respondeu
   (inclusive `outcome.error`) é guardado; falha de infraestrutura, nunca. Entrada ilegível é
   ausente. Um par do cache não passa por rate limit nem por retry e reusa a latência gravada.
   **Desvio do PRD §6**, que prevê `diskcache`: ele serializa com pickle (ler um cache vindo de
   outra máquina executa código) e esconde o conteúdo; JSON é inspecionável e o volume é um
   arquivo por par. O cache fica atrás do protocolo `ResponseCache` (`get`/`put`), e o adapter
   Redis do modo servidor entra depois sem mudar o runner.
3. **`cached` por resultado; `totals.cost_usd` não muda (D3).** `CaseResult.cached` é opcional em
   `magistrate-contracts` 0.8.0 (`schema_version` continua 1). O custo total continua o custo
   reportado de todos os resultados; o gasto de fato (`spent_usd`, só os pares executados) está
   no resumo da CLI.
4. **Journal sempre ligado (D4).** `.magistrate/runs/<run_id>/journal.jsonl`: cabeçalho
   (`journal: 1`, `run_id`, `created_at`, `suite`, `config_hash`, `dataset_hash`, modo,
   `baseline_run_id`, `target_version`), uma linha por par (o `CaseResult` sem scores, descarregada
   ao terminar) e uma linha `segment_s` por trecho executado, escrita no `finally`. Apagado depois
   que o `run.json` é gravado. `--resume <run_id | journal>` refaz o mesmo comando, confere os
   cinco campos e executa só os pares que faltam (os que terminaram em erro de infraestrutura não
   são refeitos); `duration_s` é a soma dos trechos. Última linha truncada é ignorada, qualquer
   outra linha inválida é erro. Por que o mesmo comando e não reconstruir a run: o journal não
   guarda o caminho da config nem os traces da baseline, e conferir hashes é mais simples e mais
   seguro. O journal e as entradas do cache são formatos internos (estado local), versionados por
   campo próprio e não publicados como schema.
5. **Orçamento que para a run (D5).** Teto efetivo = o menor entre `run.max_cost_usd` e
   `--max-cost-usd` (a flag não entra no `config_hash`). Gasto = soma dos `usage.cost_usd` dos
   pares executados nesta invocação (cache e journal não contam). Ao passar do teto, o runner para
   de iniciar pares, cancela os em andamento (o par que estourou já está no journal), não grava
   `run.json` e a CLI termina com **código 4**, dizendo como retomar. O estouro pode passar do
   teto pelo custo de um par mais os em andamento: o custo só é conhecido quando o target
   responde. Antes do primeiro par, a CLI estima o custo (custo médio por resultado da
   `--baseline` ou da parte já feita, vezes os pares a executar), só avisando se passa do teto.
   Teto declarado e nenhum `cost_usd` reportado: aviso de que o orçamento não pôde ser aplicado.
   O juiz LLM não entra: o `run.json` só tem tokens dele, não USD. O orçamento é **por
   invocação**: uma retomada (`--resume`) começa com o teto cheio, e a mensagem do código 4 e a dica
   de retomada dizem isso.
6. **Baseline da `main` por artefato do commit (D6).** Num `push`, a Action roda só o workspace e
   publica o `run.json` como artefato `magistrate-baseline-<config>-<sha>`. Num PR,
   `magistrate github fetch-run` procura o artefato do commit base (mais recente não expirado),
   baixa o zip sem repassar o token no redirecionamento, extrai o único `run.json` (até 64 MiB),
   valida e confere `git.commit`. Códigos: 0 grava, 3 sem artefato, 1 qualquer outro erro; em
   qualquer código diferente de 0 a Action avisa e roda a base como antes. O commit tem que ser o
   exato: a base de um PR é um commit da `main`, e aceitar o de outro compararia contra um agente
   diferente sem aviso. O workflow de `push` não deve ter filtro de caminhos. Precisa de
   `actions: read`.
7. **Orçamento na Action (D7).** Input `max-cost-usd` para a execução inteira: a base recebe o
   teto, o head recebe o teto menos o `spent_usd` da base (lido de `<side>/summary.json`); base
   reaproveitada gasta 0. Código 4 da CLI vira código 4 do `run.sh` e o step `Gate` falha com
   mensagem própria, sem comparar nem comentar.

## Opções descartadas

- Versão do target derivada do git: falha fora de um repositório e com árvore suja.
- Cache ligado por padrão: perigoso pelo motivo do item 1.
- `diskcache`: pickle (item 2).
- Retomar só com o cache: exigiria `--target-version` e geraria um `run_id` novo.
- Baseline "compatível" de outro commit da `main`: exige saber que caminhos afetam a suíte.
- `actions/cache` para persistir o cache entre jobs: a baseline por artefato já tira o custo da
  base no PR.

## Consequências

- `magistrate-contracts` 0.8.0 (campo opcional novo), tag `contracts-v0.8.0`. Runs antigas
  continuam legíveis, com `cached` falso.
- Um workflow de `push` na `main` com a Action passa a ser parte da configuração recomendada; sem
  ele, o PR roda a base como antes.
- O teto de custo só vale para o que o target reporta (RUN-04).
