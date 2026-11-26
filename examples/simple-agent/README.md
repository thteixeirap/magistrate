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

Com `SIMPLE_AGENT_FLAKY_DIR` (um diretório existente) e `SIMPLE_AGENT_FLAKY_RATE` (entre 0 e 1),
a primeira tentativa de uma fração dos pares (caso, repetição) falha como falha de
infraestrutura (exit 1 no shell, `RuntimeError` no Python), e a tentativa seguinte executa. A
escolha vem de um hash do par, então é a mesma em toda execução; o arquivo marcador no diretório
é o que distingue a primeira tentativa das seguintes, mesmo entre processos. Limpe o diretório
para repetir o experimento.
