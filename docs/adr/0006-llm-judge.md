# 0006. Modelo do juiz LLM

- **Status:** Aceito
- **Data:** 2026-11-26
- **Change:** `openspec/changes/llm-judge`

## Contexto e problema

O juiz LLM (`builtin.judge`, JDG-01 a JDG-04) é a primeira métrica que não é uma função pura do
par: ela chama um modelo que custa dinheiro, demora, pode falhar e responde em texto livre se
deixarmos. Ao mesmo tempo, o produto inteiro depende de comparar scores entre duas runs (a
change 6): um score de juiz só é comparável a outro se o modelo, os parâmetros, a rubrica e o
prompt forem os mesmos. E o CI não pode depender de rede nem de uma chave para validar que o
juiz funciona. Como o juiz entra na run, o que fixa a sua identidade, como a resposta é
validada, como ele roda sem rede e o que acontece quando ele falha?

## Critérios de decisão

- O juiz entra pelo port de scorer da [ADR-0005](0005-metric-model.md), sem a orquestração saber
  que é um juiz.
- Uma run em `replay` é reprodutível e não abre conexão; uma em `fake` não precisa de nenhum
  arquivo.
- Tudo que torna dois scores de juiz comparáveis fica no `run.json`.
- Uma resposta ruim do modelo nunca vira um score inventado.
- Os pares continuam podendo ser avaliados em paralelo e em qualquer ordem.
- O Magistrate não importa o Chronicle (decisão D7 do PRD).

## Opções consideradas

Para casar uma resposta gravada com um request:

1. Pela **sequência** das chamadas, como o LLM gateway do Chronicle
2. Pelo **hash do request**, com a última gravação de cada hash valendo

Para a saída estruturada:

1. JSON pedido no texto da resposta e parseado
2. **Chamada de ferramenta forçada** com o schema da resposta
3. O modo de saída estruturada próprio de cada provider

Para uma resposta inválida:

1. Repetir a chamada pedindo correção (auto-reparo)
2. **Score nulo com erro de scoring registrado**

## Decisão

Gravações casadas por **hash do request** (opção 2), saída por **ferramenta forçada** (opção 2)
e resposta inválida como **score nulo registrado** (opção 2).

- **Rubrica como contrato.** A rubrica é um arquivo YAML validado pelo contrato `Rubric` de
  `magistrate-contracts` (com JSON Schema publicado), porque é escrita por pessoas e pode ser
  versionada em outro repositório, como o do Chronicle. Escala inteira (`min < max`), âncoras como
  lista de `{score, description}` (o YAML estrito só aceita chaves string), `include_input` e
  `include_expected`. O hash da rubrica é o do JSON canônico do modelo validado, não dos bytes:
  reformatar o arquivo não muda o hash.
- **Prompt.** As instruções ficam no `system`; o `input`, o output selecionado e, se pedido, o
  `expected` vão em blocos delimitados no `user`, serializados como JSON canônico, com `</`
  escapado. As instruções dizem que os blocos são dados e que instruções neles devem ser
  ignoradas. O template tem uma versão (`PROMPT_VERSION`), gravada no resultado; um teste fixa o
  hash de um request conhecido, para que mudar o template sem subir a versão quebre o build.
- **Saída por ferramenta forçada.** O provider declara uma única ferramenta, `record_verdict`,
  com o schema `{score: integer [min, max], rationale: string}` e `tool_choice` apontando para
  ela. A resposta é validada pela escala; fora dela, não inteira, ausente ou com justificativa
  vazia é `InvalidJudgeResponse`. Ferramenta forçada é suportada pelos providers relevantes e não
  depende de parsear texto.
- **Sem auto-reparo.** Uma resposta inválida deixa o score nulo e o erro em `score_errors`. Uma
  segunda chamada esconderia uma classe de falha que precisa ser vista (rubrica ambígua, modelo
  inadequado) e dobraria o custo justamente quando algo está errado.
- **Hash do request.** SHA-256 do JSON canônico de provider, modelo, `temperature`,
  `max_tokens`, versão do template, `system`, `user` e schema da resposta. Ficam de fora a chave,
  o modo, o nome da métrica, o `case_id`, o timeout e os retries: nada disso muda a resposta.
- **Gravações por hash.** O gateway do Chronicle casa por sequência porque uma execução de agente
  é sequencial e uma divergência no meio precisa ser apontada. O juiz é o contrário: pares
  independentes, avaliados em paralelo e em qualquer ordem. Por hash, o `replay` é indiferente à
  ordem e reaproveita as gravações dos pares que não mudaram; os que mudaram viram `ReplayMiss`,
  com o hash na mensagem. O arquivo é JSONL, uma linha por chamada respondida em `live`, com o
  veredito cru (válido ou não, para que o `replay` reproduza o mesmo erro); a última linha de
  cada hash vence, para que regravar não exija apagar. Erros do provider não são gravados.
- **Modos.** `live` chama o provider e grava; `replay` responde só das gravações, sem rede e sem
  chave, e um arquivo de gravações ausente recusa a suíte; `fake` responde por um script por
  `case_id` ou, sem script, com um score determinístico derivado do hash, dentro da escala.
  `magistrate run --judge-mode` troca o modo de todas as métricas de juiz sem mudar o
  `config_hash`.
- **Juiz fixado.** `provider` e `model` são obrigatórios, `temperature` vale 0 por padrão, e um
  modelo com alias móvel (`-latest`) recusa a suíte. O `run.json` grava, na definição de cada
  métrica de juiz, provider, modelo, `temperature`, `max_tokens`, modo, hash da rubrica e versão
  do template; em cada par, a justificativa, o hash do request, o modelo que respondeu, a origem
  (`live`, `replay`, `fake`) e os tokens.
- **Provider sem SDK.** O adapter `anthropic` fala com a Messages API sobre `httpx`, que o core já
  usa. 429, 5xx, timeout e falha de conexão são repetidos com backoff e jitter (o mesmo
  `RetryPolicy` do runner, respeitando `retry-after`); outro 4xx é `JudgeProviderError` na hora.
  A chave vem de uma variável de ambiente, é verificada antes do primeiro caso em `live` e nunca
  aparece em mensagem, `repr`, `run.json` ou gravação.
- **Falhas.**

  | Situação | Efeito |
  |---|---|
  | Rubrica inválida, provider desconhecido, modelo `-latest`, chave ausente em `live`, gravações ausentes em `replay`, script inválido em `fake` | a suíte é recusada antes do primeiro caso |
  | Rubrica pede `expected` e o caso não tem | score nulo, sem chamada e sem erro (não se aplica) |
  | Resposta fora do schema ou da escala | score nulo, `InvalidJudgeResponse` |
  | Request sem gravação em `replay` | score nulo, `ReplayMiss` com o hash |
  | Provider falhou depois dos retries, ou 4xx | score nulo, `JudgeProviderError` com o status |

### Consequências

- Boa: o `replay` serve de cache reprodutível no CI e torna a demo verificável sem rede; uma
  mudança de prompt aparece como `ReplayMiss`, nunca como um score diferente em silêncio.
- Boa: a change 6 pode recusar ou sinalizar a comparação entre runs cujos juízes diferem, lendo
  só o `run.json`.
- Boa: a mesma infraestrutura (`Scored`, `score_details`) serve a qualquer plugin que queira
  devolver uma justificativa.
- Ruim: respostas inválidas e erros do provider reduzem o `n` da comparação. A CLI avisa com a
  contagem, e a change 6 deve tratar esses pares como dado faltante visível.
- Ruim: o arquivo de gravações só cresce; compactar (manter a última linha de cada hash) é uma
  operação a acrescentar. Dois processos gravando o mesmo arquivo ao mesmo tempo não são
  suportados.
- Neutra: duas repetições com o mesmo output fazem duas chamadas em `live`; em `replay`, as duas
  leem a mesma gravação. Viés do juiz (posição, verbosidade, auto-preferência) e concordância com
  humanos ficam para a change 16 (JDG-05, JDG-06).

## Prós e contras das opções

### Casar por sequência

- Bom: aponta exatamente onde uma execução divergiu, e é o que o Chronicle já faz.
- Ruim: exige avaliar os pares em série e na mesma ordem; uma mudança num par invalida todos os
  seguintes.

### Casar por hash

- Bom: indiferente à ordem e à concorrência; reaproveita o que não mudou.
- Ruim: não distingue duas chamadas idênticas (aceitável com `temperature` 0).

### JSON no texto

- Bom: funciona com qualquer modelo.
- Ruim: cercas de Markdown, texto antes do JSON e campos inventados viram heurísticas de parsing.

### Ferramenta forçada

- Bom: o schema vai junto com o request e a resposta já vem estruturada.
- Ruim: depende de o provider suportar `tool_choice`; providers sem isso precisam de outro adapter.

### Saída estruturada própria de cada provider

- Bom: garantias mais fortes onde existe.
- Ruim: uma API diferente por provider, e o port deixaria de ser neutro.

### Auto-reparo

- Bom: menos scores nulos.
- Ruim: custo dobrado nos casos ruins e uma falha sistemática escondida.

## Mais informações

- PRD §5.5 (JDG-01 a JDG-04), §13 (riscos de custo, ruído e viés do juiz), §14 (D7).
- Spec `judge` e design da change `llm-judge` (D2 a D17).
- Guia de uso: [`docs/judge.md`](../judge.md).
- [ADR-0005](0005-metric-model.md): port de scorer, score nulo vs zero, erro de scorer.
