# simple-agent

Agente de suporte determinístico, sem LLM e sem rede: lê a mensagem do cliente e escolhe a tool
que um agente real chamaria (`create_refund`, `track_order`, `cancel_order`, `reset_password` ou
`talk_to_human`), com os argumentos. É o alvo do quickstart e dos testes do runner.

| Arquivo | O que é |
|---|---|
| `simple_agent/logic.py` | A lógica do agente (regras por palavra-chave) |
| `simple_agent/app.py` | Target Python: `async def run(request) -> CaseOutcome` |
| `simple_agent/__main__.py` | Target shell: `python -m simple_agent`, só com a biblioteca padrão |
| `datasets/cases.jsonl` | 50 casos em português, com `expected` (o agente erra 4 de propósito) |
| `magistrate.python.yaml`, `magistrate.shell.yaml` | A mesma suíte nos dois transportes |

```bash
uv run magistrate run -c magistrate.shell.yaml
```

As duas configs medem cada caso com métricas embutidas ([`docs/metrics.md`](../../docs/metrics.md)):

| Métrica | `kind` | O que mede |
|---|---|---|
| `tool_correct` (crítica) | `builtin.exact_match` com `output_path: tool` e `expected_path: tool` | A tool escolhida é a esperada (média 0,92: o agente erra a tool em 4 casos) |
| `answer_correct` | `builtin.exact_match` | Tool e argumentos iguais ao `expected` inteiro |
| `no_error` | `builtin.no_error` | O agente não devolveu `error` |
| `cost` | `builtin.cost` | O `usage.cost_usd` reportado (menor é melhor) |
| `latency` | `builtin.latency` | Latência do par em ms (menor é melhor) |

Com `SIMPLE_AGENT_FLAKY_DIR` (um diretório existente) e `SIMPLE_AGENT_FLAKY_RATE` (entre 0 e 1),
a primeira tentativa de uma fração dos pares (caso, repetição) falha como falha de
infraestrutura (exit 1 no shell, `RuntimeError` no Python), e a tentativa seguinte executa. A
escolha vem de um hash do par, então é a mesma em toda execução; o arquivo marcador no diretório
é o que distingue a primeira tentativa das seguintes, mesmo entre processos. Limpe o diretório
para repetir o experimento.
