# Rescore

`magistrate rescore <run>` pontua de novo os outputs gravados de uma run, com métricas novas ou
alteradas, sem chamar o target. `<run>` é um `run.json`, o seu diretório ou um `run_id` de
`.magistrate/runs/`. O resultado é uma run derivada: um `run.json` novo e imutável.

```bash
uv run magistrate rescore 01J... --config magistrate.yaml --metrics quality,protocol
uv run magistrate rescore base.json --judge-mode replay --out rescored.json --json
```

| Opção | Faz |
|---|---|
| `--config <arquivo>` | Suíte lida (padrão `magistrate.yaml`): as métricas e os casos do dataset. |
| `--metrics a,b` | Métricas da config a repontuar (vírgulas ou a opção repetida). Sem ela, todas. |
| `--judge-mode live\|replay\|fake` | Sobrepõe o modo dos juízes, como em `magistrate run`. |
| `--out <arquivo>` | Onde gravar (padrão `.magistrate/runs/<run_id>/run.json`); um arquivo existente é recusado. |
| `--json` | Um objeto JSON no stdout: `run_id`, `run_path`, `derived_from`, `results`, `rescored`, `metrics`. |

Saída 0 quando a run derivada é gravada (mesmo com erros de scoring); 1 quando a run, a config, o
dataset ou uma métrica não pode ser usada, a suíte ou o dataset não batem com a run, ou `--out`
existe; 2 em erro de uso (nome de métrica que não está na config).

## O target nunca é chamado

O rescore não cria nem prepara o target: os outputs vêm do `run.json` e os casos (`input`,
`expected`) do dataset. Só as métricas selecionadas são resolvidas, então um juiz sem chave em
outra métrica não impede o rescore.

## Trajetórias

O rescore monta os `trace_resolvers` da config como a run e busca as trajetórias pelos
`trace_ref` gravados no `run.json` de origem: é o caso EV-3 do Chronicle, um juiz de trajetória
sobre uma run já gravada, sem rodar o agente de novo.

```bash
uv run magistrate rescore base.json -c magistrate.trajectory.yaml --metrics trajectory_quality
```

Um resolver mal configurado (parâmetro inválido, `kind` desconhecido) termina com código 1,
antes de pontuar qualquer par e sem gravar a run derivada. Um par sem `trace_ref`, ou cuja
trajetória não é encontrada, fica com score nulo e o motivo em `score_errors`.

## O que é copiado e o que é recalculado

- Novos: `run_id`, `created_at`, `derived_from` (o `run_id` da origem) e `config_hash` (o da
  config usada no rescore).
- Copiados da origem: `suite`, `dataset_hash`, `mode`, `git`, `target_version`, `baseline_run_id`,
  `totals` e, por par, `outcome`, `latency_ms`, `infra_error`, `baseline_trace_ref` e `cached`.
- Métricas repontuadas: definição, scores, erros de scoring e detalhes substituem os da origem.
- Métricas da origem que não foram repontuadas: mantidas como estavam, para a run derivada seguir
  comparável com as demais runs da suíte.
- Agregados: recalculados para todas as métricas, com a seção `stats` da config.

Uma run derivada pode ser repontuada de novo; o `derived_from` aponta sempre para a run imediata.

## Limites

- A suíte e o `dataset_hash` precisam ser os da run. Com o dataset mudado (por exemplo, um
  `expected` corrigido) o rescore é recusado, mostrando os dois hashes.
- `totals` descreve a execução do target: `duration_s` não é o tempo do rescore, e o custo do juiz
  LLM não entra (o `run.json` só registra os tokens do juiz).
- Um juiz `live` gasta dinheiro sem orçamento, como em `magistrate run`; use
  `--judge-mode replay` ou `fake` para não gastar.
- Uma métrica da origem que saiu da config continua na run derivada.
- Juízes de trajetória (`TraceResolver` pelo `trace_ref`) ficam para a change
  `trace-resolver-and-run-import`.
