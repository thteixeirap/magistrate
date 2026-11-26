## 1. Contratos e dependências

- [x] 1.1 Adicionar `RunConfig.retries` (`NonNegativeInt`, padrão 2) e `RunConfig.rate_limit_per_s` (`PositiveNumber | None`) em `magistrate_contracts` (D11); testes dos cenários "Política de retry e rate limit", "Padrões de run" e "Retries negativo" da spec de contratos
- [x] 1.2 Adicionar `InfraError.kind` (`Literal["infra_failure", "timeout", "protocol_violation"] | None`) (D11); testes dos cenários "Tipo do erro de infraestrutura", "Erro de infraestrutura sem tipo" e "Tipo desconhecido"; incluir `kind` em um exemplo de `schemas/examples/` e um exemplo inválido com `kind: crash`
- [x] 1.3 Subir `magistrate-contracts` para `0.3.0`, rodar `make schemas`, atualizar `docs/PRD.md` §8 (`run.retries` no exemplo `support-agent`) e o README (versão dos contratos); confirmar que os testes de divergência, exemplos e fronteiras passam e que `case-request` e `case-outcome` não mudaram
- [x] 1.4 Adicionar `httpx` às dependências do core e regenerar `uv.lock`; criar o pacote vazio `magistrate/runner/` com `targets/base.py` (`Target` Protocol, `Attempt`, `TargetSetupError`) (D1); teste de que o pacote de contratos continua só com `pydantic`

## 2. Peças puras

- [x] 2.1 Implementar `runner/retry.py` (D7): `RetryPolicy(retries, base=1, cap=30)` com `delay(n, rng)` e `should_retry(result)`; testes com Hypothesis de que `delay(n)` está em `[0, min(30, 2^(n-1))]` e unitários de `Executed`/`ProtocolViolation` não repetidos e `InfraFailure` repetido
- [x] 2.2 Implementar `Clock` (sistema e falso, D3) e `runner/ratelimit.py` (`TokenBucket`, D8); testes com relógio falso: rajada de `floor(rate)`, ritmo médio, `rate < 1` com rajada 1, e o cenário "Limite por segundo" (20 inícios a 5/s levam ≥ 3 s no relógio falso)
- [x] 2.3 Implementar `runner/env.py` (D9): `${NOME}`, `$${`, nome inválido, `${` sem fechar, variável ausente, erros acumulados com o caminho do campo e sem valores; aplicar só a `target.env`/`target.headers`; testes dos três cenários da spec de interpolação e de que `url`, `command` e `cwd` não são interpolados
- [x] 2.4 Implementar `runner/ulid.py` (D10) com relógio e RNG injetados; testes de que o resultado valida no tipo `Ulid` dos contratos, de ordem lexicográfica por tempo e de determinismo com seed fixa

## 3. Targets

- [x] 3.1 Implementar `ShellTarget.prepare` (D4): resolução do `cwd` relativo à config, `command[0]` com `/` contra o `cwd`, `shutil.which` com o `PATH` final, `env` sobreposto; testes de "Diretório de trabalho padrão", "Variáveis de ambiente" e "Comando inexistente" com scripts Python gerados em `tmp_path`
- [x] 3.2 Implementar `ShellTarget.attempt`: stdin com o `CaseRequest`, stdout até EOF com limite de 16 MiB, stderr drenado com os últimos 4 KiB, classificação por `classify_shell`; testes de "Caso executado", "Log no stdout", exit 1, morte por sinal e stdout acima do limite (com o limite reduzido por parâmetro no teste)
- [x] 3.3 Encerramento da árvore no `ShellTarget` (D4): `start_new_session`, `killpg` SIGTERM → 5 s → SIGKILL num `finally`, timeout vira falha do tipo `timeout`; testes de "Target lento" e "Neto do processo" (com um neto que ignora SIGTERM e grava o PID, conferido com `os.kill(pid, 0)`), com timeouts ≤ 1 s e grace reduzido por parâmetro
- [x] 3.4 Implementar `HttpTarget` (D5) com `httpx.AsyncClient` injetável, URL com `rstrip("/")`, cabeçalhos, timeout por `asyncio.timeout`, `TransportError` como `InfraFailure`; testes com `httpx.MockTransport` de "Caso executado por HTTP", "Barra no fim da URL", 503, 404 (violação), conexão recusada e timeout
- [x] 3.5 Implementar `PythonTarget` e `classify_python` (D6): `Suite.root` no `sys.path`, import, exigência de `async def`, exceção como `InfraFailure` com o tipo da exceção, retorno `CaseOutcome` ou `dict`, regra de `case_id`, timeout cancelando a chamada; testes de "Função válida", "Função síncrona", módulo e atributo inexistentes, "Retorno inválido", `case_id` divergente e timeout, com módulos gerados em `tmp_path`

## 4. Orquestração e artefato

- [x] 4.1 Implementar `run_suite` em `runner/execute.py` (D2): expansão de pares, fila, `TaskGroup` com `min(concurrency, n)` workers, laço de tentativas com `RetryPolicy`, `TokenBucket` e `Clock`, resultado por par com latência da última tentativa; testes com um target falso em memória de "Dataset com repetições", "Modo repassado", "Caso chega como está no dataset" e "Um caso quebrado"
- [x] 4.2 Testes de concorrência e retry da orquestração com relógio falso: "Limite respeitado" (pico igual a 8, nunca acima), "Concorrência 1", "Falha transitória", "Tentativas esgotadas" (com `attempts` e `kind`), "Sem retries", "Espera entre tentativas" e "Agente falhou" sem retry
- [x] 4.3 Implementar `runner/artifact.py` (D10): `config_hash` sobre a config antes da interpolação, `CaseResult`s ordenados por (`case_id`, `repetition`), `totals` (soma de `cost_usd` reportado, duração de parede, `error_rate` só com `infra_error`), `scores`/`aggregates` vazios, `RunArtifact` válido; testes de "Ordem estável", "Totais", "Hash da config sem segredos" e "Uso reportado" (campos ausentes continuam ausentes)
- [x] 4.4 Cancelamento (D2): ao cancelar `run_suite`, tentativas em andamento são canceladas, processos shell e descendentes encerrados, nenhum par novo iniciado e nenhum artefato devolvido; teste do cenário "Interrupção" com 5 processos shell reais (PIDs conferidos depois do cancelamento)

## 5. CLI

- [x] 5.1 Adicionar `magistrate run [--config PATH] [--out PATH] [--json]` em `cli_run.py`: `load_suite`, interpolação, `prepare` dos targets com todos os erros em código 1, recusa de `--out` existente antes de executar, aviso de `max_cost_usd` não aplicado, escrita atômica do `run.json` (temporário + rename) no caminho padrão `.magistrate/runs/<run_id>/run.json`; testes com `CliRunner` de "Target indisponível", "Saída já existe" e "Orçamento declarado"
- [x] 5.2 Progresso Rich na saída de erro (desligado quando não é TTY), resumo humano e `--json` no stdout, tail do stderr do target na saída de erro quando um par falha, código 130 no Ctrl-C; testes de "Resumo em JSON", "Run com casos falhos" e de que o stdout com `--json` é só o objeto; teste de que o valor de uma variável interpolada não aparece no stdout, no stderr nem no `run.json`

## 6. Exemplo simple-agent e critério de pronto

- [x] 6.1 Criar `examples/simple-agent/` (D12): `simple_agent/app.py` (`async def run`), `simple_agent/__main__.py` (stdin → stdout, logs no stderr), lógica determinística por palavras-chave, `datasets/cases.jsonl` com 50 casos, `magistrate.python.yaml` e `magistrate.shell.yaml`; testes unitários da lógica e de que os dois transportes devolvem o mesmo outcome para um caso, e `magistrate dataset validate` passando nas duas configs
- [x] 6.2 Modo de falhas transitórias (`SIMPLE_AGENT_FLAKY_DIR`, `SIMPLE_AGENT_FLAKY_RATE`, escolha por hash do par, marcador em disco); testes de que a primeira tentativa dos pares escolhidos falha e a segunda executa, e de que a escolha é a mesma entre execuções
- [x] 6.3 Teste de ponta a ponta do critério de pronto: `magistrate run` nas duas configs (shell com `sys.executable`), 50 casos, `concurrency: 8`, `retries: 2`, falhas transitórias ligadas; as duas runs com 50 resultados sem `infra_error`, retries observados pelos marcadores e `output`s iguais caso a caso; cenário "Run concluída" da spec da CLI

## 7. Documentação e fechamento

- [x] 7.1 Escrever `docs/adr/0004-runner-execution-model.md` (D13: taxonomia de falhas, o que é repetido, backoff full jitter com parâmetros fixos, latência da última tentativa, `error_rate` só de infraestrutura, slot ocupado no backoff, grupo de processos, alternativa tenacity) e adicioná-la ao índice em `docs/adr/README.md`; atualizar `docs/PRD.md` §6.1 (retry próprio)
- [x] 7.2 Atualizar `docs/target-protocol.md` com o comportamento do runner (diretório de trabalho e ambiente do shell, timeout por tentativa com encerramento do grupo de processos, retries, stderr fora do `run.json`) e o `README.md` com a seção `magistrate run` e o quickstart do `simple-agent`
- [x] 7.3 Rodar `make check` completo e confirmar cobertura ≥ 85% e nenhum teste com rede externa ou LLM real; criar a tag `contracts-v0.3.0` no commit que contém a versão 0.3.0 dos contratos
