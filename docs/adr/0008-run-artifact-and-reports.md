# 0008. Imutabilidade do `run.json` e formato dos relatórios

- **Status:** Aceito
- **Data:** 2026-11-27
- **Change:** `openspec/changes/run-artifact-and-reports`

## Contexto e problema

O `run.json` é a fonte da verdade (PRD §6): o Postgres e o dashboard são projeções dele, e o gate
compara a run do PR com a da `main`. Ele precisa ser imutável, e precisa virar algo legível: um
comentário de PR em Markdown e uma página HTML que se abre sozinha. Os dois relatórios mostram
texto que não é nosso (o output do target, as mensagens de erro, o rationale do juiz, o `url` do
`trace_ref`), então o formato é também uma fronteira de segurança.

## Critérios de decisão

- Nenhuma escrita acidental sobre uma run gravada.
- MD e HTML não podem divergir no conteúdo.
- Texto do target nunca vira HTML, link ativo ou coluna a mais numa tabela.
- Sem dependência nova; HTML que funciona sem rede.
- O comentário do PR cabe no limite do GitHub (65 536 caracteres).

## Opções consideradas

Imutabilidade: (1) só não substituir (`os.link`); (2) não substituir e `chmod 0444`; (3) mais um
hash do conteúdo gravado ao lado ou dentro do arquivo.

Renderização: (1) motor de templates (Jinja); (2) um modelo de visão em strings e dois
renderizadores que escapam à mão.

Tamanho do Markdown: (1) truncar por bytes; (2) limitar o número de casos, problemas primeiro.

## Decisão

- **Imutabilidade: opção 2.** `write_run` grava num temporário, deixa-o 0444 e o liga ao destino
  com `os.link`, que falha se o destino existe. Um único módulo (`magistrate.runs`) grava e lê.
  O hash (opção 3) não protege de quem controla o disco e exigiria um campo novo no contrato; a
  projeção em Postgres da change 14 reconstrói tudo dos arquivos. No Windows o `chmod` é melhor
  esforço.
- **Renderização: opção 2.** `build_report` devolve um modelo (`ReportView`) com strings já
  formatadas e sem escape; `render_markdown` e `render_html` só escapam e montam. São duas tabelas;
  Jinja traria uma dependência e escapes espalhados em templates.
- **Escape.** HTML: `html.escape` em todo texto. Markdown: texto numa linha só, truncado em 200
  caracteres, e barra invertida antes de `\ ` `` ` `` `* _ [ ] < > | & ! # ~`. O `url` do
  `trace_ref` só vira link se for http(s) (o contrato já exige, o relatório confere de novo, porque
  um `run.json` pode ser editado à mão); no Markdown, `( ) | < >`, espaço e barra invertida da URL
  são codificados em percentual.
- **Tamanho: opção 2.** O Markdown lista `--max-cases` casos (padrão 50): primeiro os com erro de
  infraestrutura, do agente ou de scoring, depois por `case_id`; o que sobra é contado. O HTML
  lista todos.
- **HTML standalone.** Um arquivo, CSS inline com tema claro e escuro, sem JavaScript e sem recurso
  externo; os únicos `href` são os `trace_ref`, com `rel="noopener noreferrer"`.
- **Comparação.** `--base` reaproveita `compare_runs` e as notas de `magistrate compare`
  (`comparison_notes`); o relatório não calcula estatística.

## Consequências

- A Action da change 8 posta a saída de `magistrate report --format md --base <main>`.
- Um relatório é derivado: `--out` o substitui. O `run.json` nunca.
- Sem diff de output dos casos regredidos (RPT-05, change 14) e sem redação de segredos que o
  target devolva no próprio output: o relatório mostra o que a run guarda.
