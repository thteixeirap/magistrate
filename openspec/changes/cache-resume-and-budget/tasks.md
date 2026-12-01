## 1. Contratos

- [x] 1.1 `CaseResult.cached: StrictBool = False` em `magistrate_contracts.run` (descrição "since contracts 0.8.0"), com testes (run 0.7.0 sem o campo válida e lida com `cached` falso; `"yes"` rejeitado no modelo e no schema); fixture `tests/contracts/fixtures/run/v0.7.0/run.json`
- [x] 1.2 Regenerar `schemas/` (`make schemas`), conferir o teste modelo × schema, subir `magistrate-contracts` para 0.8.0 e atualizar `uv.lock`

## 2. Cache de respostas (RUN-09)

- [x] 2.1 `magistrate.runner.cache`: protocolo `ResponseCache` (`get`/`put`), `FileResponseCache` (arquivos JSON em `<dir>/<2 hex>/<hash>.json`, escrita atômica, entrada ilegível = ausente) e `cache_key(...)` conforme design D1 (config do target como escrita, versão, caso, digests dos `dataset.refs` do caso via `digest_path`, modo, repetição, `baseline_trace_ref`); testes de chave (cada componente muda a chave; segredo interpolado não muda) e de armazenamento
- [x] 2.2 Integração em `run_cases`/`run_suite`: consulta antes da tentativa (sem rate limit nem retry), grava só `CaseOutcome`, `PairResult.cached` e latência do cache; `case_result` grava `cached`; `target_version` no artefato (fora do `config_hash`); testes dos cenários do spec `runner` (segunda run igual, versão diferente, fixture alterada, falha não guardada)

## 3. Journal e retomada (RUN-10)

- [x] 3.1 `magistrate.runner.journal`: escrita (cabeçalho, linha por par com flush, linha `segment_s` no `finally`), leitura (última linha truncada ignorada, outras inválidas são erro, `journal: 1`), conferência com a run pedida nomeando o campo que difere; remoção depois do `run.json`; testes
- [x] 3.2 `run_suite` com `resume`: mesmo `run_id`/`created_at`, só pares que faltam, scoring sobre todos, `duration_s` = soma dos trechos; journal sempre gravado em `.magistrate/runs/<run_id>/` (diretório configurável para testes); testes (cancelamento depois de 4 de 10 pares e retomada; dataset alterado recusado)

## 4. Orçamento (NFR-03, CI-05)

- [x] 4.1 `magistrate.runner.budget`: teto efetivo (menor entre config e pedido), gasto só de pares executados, `BudgetExceeded(spent, limit)`; em `run_cases`, ao estourar, parar de iniciar pares e cancelar os em andamento (o par que estourou já no journal); estimativa a partir de uma run de referência; testes (20 pares, concurrency 1, 0,2 por par, teto 0,5 → 3 chamadas; cache não conta; teto menor da flag)

## 5. CLI

- [x] 5.1 `magistrate run`: `--cache`, `--cache-dir`, `--target-version` (erro 2 com cache sem versão), `--max-cost-usd`, `--resume`; código 4 com gasto, teto e dica de retomada; dica de `--resume` no Ctrl-C; estimativa e avisos (estimativa acima do teto, orçamento não aplicado sem custo reportado); remover o aviso "max_cost_usd is not enforced yet"; resumo e `--json` com `cached`, `spent_usd` e `estimated_cost_usd`; testes em `tests/test_cli_run.py`
- [x] 5.2 `magistrate.github`: listar artefatos por nome, baixar o zip (sem repassar o token no redirecionamento), extrair o único `run.json` (até 64 MiB), validar e conferir `git.commit`; `magistrate github fetch-run` com códigos 0, 3 e 1; testes com `httpx.MockTransport` (encontrado, sem artefato, expirado ignorado, commit diferente, zip com dois `run.json`, token fora da saída)

## 6. Action (CI-04, CI-05)

- [x] 6.1 `action/run.sh`: `MAGISTRATE_PUBLISH=true` roda só o head e termina (sem compare/comentário); `MAGISTRATE_BASE_RUN` usado como base sem worktree quando o arquivo existe; `MAGISTRATE_MAX_COST_USD` repassado à base e, descontado o `spent_usd` da base (de `<side>/summary.json`, gravado com `--json`), ao head; código 4 da CLI vira código 4; testes em `tests/test_action.py` (base reaproveitada não roda o worktree; publish; orçamento estourado)
- [x] 6.2 `action/action.yml`: inputs `max-cost-usd` e `reuse-baseline`; no `push`, modo publish e upload do artefato `magistrate-baseline-<slug>-<sha>`; no PR, step de `fetch-run` (aviso em erro) antes do `run.sh`; `Gate` com mensagem para o código 4; `.github/workflows/magistrate.yml` com `push` na `main` (sem filtro de caminhos) e `actions: read`; testes em `tests/test_action_yaml.py`

## 7. Documentação e fechamento

- [ ] 7.1 `docs/adr/0012-cache-resume-and-budget.md` (D1, D2 com o desvio do `diskcache`, D4, D5, D6) e índice dos ADRs
- [ ] 7.2 `docs/github-action.md` (baseline da `main`, `actions: read`, `max-cost-usd`), `docs/chronicle-integration.md` (workflow de `push` para o CH-1), README (cache, retomada, orçamento)
- [ ] 7.3 Teste ponta a ponta do critério de pronto: baseline publicada reaproveitada no PR (via `run.sh` com `MAGISTRATE_BASE_RUN`) e execução abortada com código 4 ao estourar o orçamento; `make check` verde
