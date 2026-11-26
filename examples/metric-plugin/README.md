# metric-plugin

Pacote Python separado do core (`magistrate-example-metrics`, módulo `example_metrics`) que
registra duas métricas pelo grupo de entry points `magistrate.metrics`. É o critério de pronto
da change `deterministic-metrics` e o modelo para escrever um plugin
([`docs/metrics.md`](../../docs/metrics.md)).

| `kind` | Como é feita | O que mede |
|---|---|---|
| `example.no_pii` | Função com `@metric(type="binary")` | 0 quando o output contém CPF ou e-mail |
| `example.keyword_coverage` | Objeto com `params` (`keywords`, `output_path`) e `build` | Fração das palavras-chave presentes no valor selecionado |

O ambiente de desenvolvimento já o instala (grupo `dev` da raiz, fonte `path` editável):

```bash
uv run magistrate metrics list
```

Numa suíte:

```yaml
metrics:
  - { name: no_pii, kind: example.no_pii, critical: true }
  - { name: mentions_order, kind: example.keyword_coverage, keywords: [pedido], output_path: tool }
```
