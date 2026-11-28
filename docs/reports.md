# Relatórios

`magistrate report <run> --format md|html` renderiza uma run. `<run>` é um `run.json`, o seu
diretório ou um `run_id` de `.magistrate/runs/`.

| Opção | Faz |
|---|---|
| `--format md\|html` | Obrigatória. Markdown para o PR, HTML standalone. |
| `--base <run>` | Inclui a comparação pareada com a base (mesma tabela de `magistrate compare`). |
| `--config <arquivo>` | Seção `stats` usada na comparação; sem ela, os padrões. |
| `--max-cases N` | Casos listados no Markdown (padrão 50). O HTML lista todos. |
| `--out <arquivo>` | Grava o relatório (substituindo-o); sem ela, vai para o stdout. |

Saída 0 quando o relatório sai; 1 quando uma run ou a config não pode ser lida, ou a base é de
outra suíte.

## O que o relatório mostra

- Cabeçalho: suíte, `run_id`, data, modo, commit e branch, custo, duração e taxa de erro.
- Comparação (com `--base`): por métrica, base, head, delta, IC, `n`, veredito, MDE e método;
  métricas críticas marcadas com `*`; notas de métricas não comparáveis e de casos fora do pareamento.
- Métricas: média, IC e `n` de cada uma, e quantos pares falharam ao pontuar.
- Casos: um por caso e repetição, com status (`ok`, `agent error` ou o tipo do erro de
  infraestrutura), scores, latência, `trace_ref` e detalhes (erros, rationale do juiz). Os casos
  com problema vêm primeiro.

## `trace_ref`

Com `url` http(s), o `trace_ref` vira link (`system:id`); sem `url`, aparece como texto. Para o
Chronicle, a `url` é a da time-travel UI da tarefa (CH-3).

## Segurança

Todo texto que vem do target ou do dataset é escapado nos dois formatos, e o HTML não tem script
nem recurso externo. O relatório mostra o que a run guarda: se o target devolver um segredo no
próprio output, ele aparece no `run.json` e no relatório.
