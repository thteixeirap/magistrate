# Relatórios

`magistrate report <run> --format md|html` renderiza uma run. `<run>` é um `run.json`, o seu
diretório ou um `run_id` de `.magistrate/runs/`.

| Opção | Faz |
|---|---|
| `--format md\|html` | Obrigatória. Markdown para o PR, HTML standalone. |
| `--base <run>` | Inclui a comparação pareada com a base (mesma tabela de `magistrate compare`). |
| `--config <arquivo>` | Seção `stats` usada na comparação; sem ela, os padrões. |
| `--max-cases N` | Casos listados no Markdown (padrão 50). O HTML lista todos. |
| `--max-regressions N` | Casos que mais regrediram listados com `--base` (padrão 5; 0 omite a seção). |
| `--out <arquivo>` | Grava o relatório (substituindo-o); sem ela, vai para o stdout. |

## Casos que mais regrediram

Com `--base`, o Markdown e o HTML ganham a seção "Most regressed cases" (RPT-05): até
`--max-regressions` casos presentes nas duas runs, ordenados pela piora nas métricas comparadas. A
piora de cada métrica segue a sua `direction`, usa a média do caso entre as repetições e é
normalizada pela amplitude dos valores da métrica nas duas runs; a ordem é a maior piora somada nas
métricas críticas, depois nas demais, depois o `case_id`. Cada caso mostra o valor na base e na
head de cada métrica que mudou, o `trace_ref` dos dois lados e o diff unificado do output (JSON com
chaves ordenadas, no máximo 60 linhas). No Markdown cada caso vai num `<details>`, e o bloco de
código usa uma cerca maior que qualquer sequência de crases do output. Como o comentário do PR é o
relatório Markdown, a Action mostra esses casos.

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
