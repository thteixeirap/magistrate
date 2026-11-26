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
| `magistrate.judge.yaml` | A suíte com um juiz LLM (`builtin.judge`) em modo `replay` |
| `rubrics/tool-choice.yaml` | A rubrica do juiz: a tool e os argumentos resolvem o pedido? |
| `judge-recordings/tool_choice.jsonl` | As respostas gravadas do juiz, uma por request |
| `scripts/record_judge.py` | Regrava as respostas sem modelo (`make judge-demo`) |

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

## Juiz LLM em replay

`magistrate.judge.yaml` acrescenta a métrica `tool_choice`, um juiz LLM com a rubrica
`rubrics/tool-choice.yaml` ([`docs/judge.md`](../../docs/judge.md)). Ela roda em `replay`: as
respostas vêm de `judge-recordings/tool_choice.jsonl`, casadas pelo hash de cada request, sem
rede e sem chave de API.

```bash
uv run magistrate run -c magistrate.judge.yaml
```

As gravações commitadas **não vêm de um modelo real**: foram escritas por
`scripts/record_judge.py`, que roda a suíte no modo `live` com um provider roteirizado (5 quando
a tool e os argumentos batem com o `expected`, 3 quando só a tool bate, 1 quando a tool está
errada), e cada linha diz `"model": "scripted-demo"`. O código que grava é o mesmo do `live`. Um
teste roda esta demo com a rede bloqueada; se o prompt do juiz mudar sem regravar, ele falha com
`ReplayMiss`: rode `make judge-demo`.

Para gravar com um modelo de verdade (gasta tokens):

```bash
export ANTHROPIC_API_KEY=...
uv run magistrate run -c magistrate.judge.yaml --judge-mode live
```
