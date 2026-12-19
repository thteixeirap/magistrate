# cli Specification

## Purpose

Oferecer o ponto de entrada `magistrate` na linha de comando, a única porta de entrada do sistema tanto localmente quanto no CI, sobre a qual os subcomandos das próximas changes são adicionados.
## Requirements
### Requirement: Comando magistrate disponível no ambiente
A instalação do core SHALL disponibilizar um executável `magistrate` no ambiente do workspace.

#### Scenario: Ajuda pela CLI
- **WHEN** o desenvolvedor executa `uv run magistrate --help` depois de sincronizar o workspace
- **THEN** o comando termina com código de saída 0 e imprime o nome do programa, uma descrição de uma linha e a lista de opções globais

#### Scenario: Sem argumentos
- **WHEN** o desenvolvedor executa `magistrate` sem argumentos
- **THEN** a CLI imprime a mesma ajuda de `--help`, sem executar nenhuma ação

### Requirement: Versão pela CLI
A CLI SHALL oferecer a opção `--version`, que imprime a versão do core e a versão de `magistrate-contracts` instaladas e termina com código de saída 0.

#### Scenario: Consulta de versão
- **WHEN** o desenvolvedor executa `magistrate --version`
- **THEN** a saída contém a versão de `magistrate` e a versão de `magistrate-contracts`, iguais às dos metadados das distribuições

### Requirement: Erro de uso com código dedicado
A CLI SHALL terminar com código de saída 2 e uma mensagem de erro na saída de erro quando receber uma opção ou um comando desconhecido, distinguindo erro de uso de falha de execução.

#### Scenario: Opção desconhecida
- **WHEN** o desenvolvedor executa `magistrate --nao-existe`
- **THEN** a CLI termina com código de saída 2 e a saída de erro menciona a opção desconhecida

### Requirement: Validação do dataset pela CLI
A CLI SHALL oferecer o comando `magistrate dataset validate`, que lê a config da suíte (por padrão `magistrate.yaml` no diretório atual, ou o arquivo passado em `--config`), carrega o dataset com as mesmas regras do runner, e imprime o nome da suíte, o caminho do dataset, o número de casos, o número de arquivos referenciados e o `dataset_hash`. Com `--json`, a saída MUST ser um único objeto JSON com esses campos, e nada mais no stdout. Quando a config ou o dataset tem erros, o comando MUST imprimir todos os erros na saída de erro, cada um com a sua localização, e terminar com código de saída 1. Erros de uso continuam terminando com código 2.

#### Scenario: Dataset válido
- **WHEN** o desenvolvedor executa `magistrate dataset validate --config suite/magistrate.yaml`, numa suíte com dataset válido
- **THEN** o comando termina com código 0 e imprime o número de casos e um `dataset_hash` no formato `sha256:`

#### Scenario: Saída em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json`
- **THEN** o stdout é um objeto JSON com `suite`, `dataset_path`, `cases`, `refs` e `dataset_hash`, e o hash é igual ao da saída sem `--json`

#### Scenario: Dataset inválido
- **WHEN** o dataset tem um `id` repetido e uma linha com JSON malformado
- **THEN** o comando termina com código 1, e a saída de erro mostra os dois erros com as suas linhas

#### Scenario: Config ausente
- **WHEN** o desenvolvedor executa `magistrate dataset validate` num diretório sem `magistrate.yaml`
- **THEN** o comando termina com código 1, e a saída de erro mostra o caminho procurado

### Requirement: Execução da suíte pela CLI
A CLI SHALL oferecer o comando `magistrate run`, que lê a config da suíte (por padrão `magistrate.yaml` no diretório atual, ou o arquivo passado em `--config`), carrega o dataset com as mesmas regras de `magistrate dataset validate`, resolve as métricas, executa todos os casos pelo runner, calcula os scores e grava o `run.json` em `--out` (por padrão `.magistrate/runs/<run_id>/run.json`, relativo ao diretório atual), criando os diretórios que faltarem. Um `--out` que já existe MUST ser recusado antes de executar qualquer caso. O progresso e os avisos MUST ir para a saída de erro, incluindo um aviso por métrica com erros de scoring, com o número de pares afetados e a primeira mensagem de erro. Ao final, o stdout MUST ter um resumo com o `run_id`, o caminho do `run.json`, o número de resultados, quantos tiveram erro de infraestrutura, quantos tiveram erro do agente, quantos vieram do cache, o custo total reportado, o custo gasto nesta execução, a duração e, por métrica, a média, o `n` e o número de erros de scoring. Com `--json`, o stdout MUST ser um único objeto JSON com esses campos (`cached`, `spent_usd` e `estimated_cost_usd` inclusive), e nada mais.

O código de saída MUST ser 0 quando a run termina e o `run.json` é gravado, mesmo com erros por caso ou erros de scoring; 1 quando a config ou o dataset é inválido, alguma métrica é inválida, o target não pode ser preparado (comando, módulo ou função inexistente, variável de ambiente ausente), o journal da retomada não pode ser usado ou o `--out` já existe, imprimindo todos os erros na saída de erro; 4 quando o orçamento de custo é estourado, sem gravar `run.json`; 130 quando a execução é interrompida com Ctrl-C, sem gravar `run.json`. Nos códigos 4 e 130, a saída de erro MUST dizer como retomar a run (`--resume <run_id>`). Erros de uso continuam terminando com código 2.

#### Scenario: Run concluída
- **WHEN** o desenvolvedor executa `magistrate run --config examples/simple-agent/magistrate.shell.yaml --out out/run.json`
- **THEN** o comando termina com código 0, `out/run.json` valida como `RunArtifact` com 50 casos e com scores de todas as métricas da config, e o stdout mostra o `run_id` igual ao do arquivo e a média de cada métrica

#### Scenario: Resumo em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json` e outro `--out`
- **THEN** o stdout é um objeto JSON com `run_id`, `run_path`, `results`, `infra_errors`, `agent_errors`, `cached`, `cost_usd`, `spent_usd`, `estimated_cost_usd`, `duration_s` e `metrics`, este com `mean`, `n` e `score_errors` para cada métrica

#### Scenario: Run com casos falhos
- **WHEN** o target falha por infraestrutura em todas as tentativas num dos casos
- **THEN** o comando termina com código 0, o `run.json` é gravado, e o resumo conta 1 erro de infraestrutura

#### Scenario: Target indisponível
- **WHEN** a config aponta `target.entrypoint` para `simple_agent.nao_existe:run`
- **THEN** o comando termina com código 1 antes de executar qualquer caso, a saída de erro nomeia o entrypoint, e nenhum `run.json` é gravado

#### Scenario: Saída já existe
- **WHEN** o arquivo de `--out` já existe
- **THEN** o comando termina com código 1 sem executar nenhum caso, e o arquivo existente não é alterado

#### Scenario: Orçamento declarado
- **WHEN** a config declara `run.max_cost_usd: 5` e o target reporta custo
- **THEN** a run é limitada a US$ 5, e nenhum aviso de orçamento não aplicado aparece

#### Scenario: Métrica inválida
- **WHEN** a config declara uma métrica `builtin.regex` com `pattern` igual a `([a-z]`
- **THEN** o comando termina com código 1 antes de executar qualquer caso, a saída de erro nomeia a métrica e o parâmetro `pattern`, e nenhum `run.json` é gravado

#### Scenario: Erros de scoring
- **WHEN** uma métrica de plugin levanta exceção em 2 pares
- **THEN** o comando termina com código 0, a saída de erro avisa que a métrica teve erros de scoring em 2 pares, e o resumo mostra 2 erros de scoring para ela

### Requirement: Listagem de métricas pela CLI
A CLI SHALL oferecer o comando `magistrate metrics list`, que lista os `kind`s de métrica disponíveis no ambiente, embutidos e de plugins, ordenados por `kind`, com os tipos aceitos, o tipo e a direção padrão e o pacote de origem. Um plugin que não pode ser carregado e um `kind` em conflito (registrado por mais de um pacote, ou com o prefixo reservado `builtin.` registrado por outro pacote) MUST aparecer marcados, com o motivo, sem impedir a listagem dos outros. Com `--json`, o stdout MUST ser um único array JSON com um objeto por `kind`. O código de saída MUST ser 0 mesmo com plugins quebrados ou em conflito.

#### Scenario: Embutidas e plugin
- **WHEN** o desenvolvedor executa `magistrate metrics list` no ambiente de desenvolvimento
- **THEN** a saída lista `builtin.contains`, `builtin.cost`, `builtin.exact_match`, `builtin.field`, `builtin.json_schema`, `builtin.latency`, `builtin.no_error`, `builtin.regex` e `builtin.similarity`, com o pacote `magistrate`, e as métricas do plugin de exemplo, com o pacote do plugin

#### Scenario: Listagem em JSON
- **WHEN** o desenvolvedor executa `magistrate metrics list --json`
- **THEN** o stdout é um array JSON em que cada objeto tem `kind`, `types`, `default_type`, `default_direction`, `distribution` e `status`

#### Scenario: Plugin quebrado
- **WHEN** um pacote instalado registra um `kind` cujo módulo falha ao importar
- **THEN** o comando termina com código 0, e esse `kind` aparece com status de erro e o tipo da exceção, enquanto os outros aparecem normalmente

### Requirement: Modo do juiz pela CLI
O comando `magistrate run` SHALL aceitar `--judge-mode` com os valores `live`, `replay` ou `fake`, que sobrescreve o `mode` de todas as métricas `builtin.judge` da suíte antes da resolução das métricas, sem alterar o arquivo de config nem o `config_hash`. O modo efetivo MUST ser o gravado na definição de cada métrica de juiz no `run.json`. Sem `--judge-mode`, vale o modo de cada métrica na config. Quando a suíte tem métricas de juiz, o resumo da run MUST mostrar, por métrica de juiz, o modo efetivo, e o resumo com `--json` MUST incluir `judge_mode` nessas métricas. Um valor diferente dos três MUST ser erro de uso (código 2).

#### Scenario: Config em live rodada em replay
- **WHEN** a config declara uma métrica de juiz com `mode: live` e o desenvolvedor executa `magistrate run --judge-mode replay` com as gravações presentes e sem chave de API
- **THEN** o comando termina com código 0 sem abrir conexão, a definição da métrica no `run.json` tem `mode` `replay`, e o `config_hash` é igual ao de uma run sem `--judge-mode`

#### Scenario: Modo no resumo
- **WHEN** o desenvolvedor executa `magistrate run -c examples/simple-agent/magistrate.judge.yaml --json`
- **THEN** a entrada da métrica de juiz em `metrics` tem `judge_mode` igual a `replay`

#### Scenario: Modo inválido
- **WHEN** o desenvolvedor executa `magistrate run --judge-mode record`
- **THEN** o comando termina com código 2 e a mensagem lista os valores aceitos

#### Scenario: Suíte sem juiz
- **WHEN** a suíte não tem métricas de juiz e o desenvolvedor passa `--judge-mode fake`
- **THEN** a run segue normalmente e o resumo não mostra modo de juiz

### Requirement: Comparação de runs pela CLI
A CLI SHALL oferecer o comando `magistrate compare <base> <head>`, em que cada run é o caminho de um `run.json`, um diretório que contém um `run.json`, ou um `run_id` com o arquivo em `.magistrate/runs/<run_id>/run.json`. O comando MUST comparar as duas runs pela spec `stats`, usando a seção `stats` da config passada em `--config` ou, sem ela, os valores padrão. O stdout MUST ter a suíte, os dois `run_id`s e, por métrica, a média na base e na head, o delta, o intervalo de confiança, o `n` pareado, o veredito, o MDE e o método, marcando as métricas críticas; depois, uma linha por métrica `inconclusive` com o MDE e o n necessário, e uma por métrica que não pôde ser comparada, com o motivo (só numa das runs, tipo ou direção diferentes, run sem definições de métrica). Quando o `dataset_hash` difere, o comando MUST avisar que só os casos em comum são pareados. Com `--json`, o stdout MUST ser um único objeto JSON com `suite`, `base_run_id`, `head_run_id`, `dataset_changed`, `stats` (com a seed efetiva) e `metrics`, e nada mais.

O código de saída MUST ser 0 sempre que a comparação é impressa, qualquer que seja o veredito; 1 quando uma run não é encontrada ou não é um `run.json` válido, a config é inválida, ou as runs são de suítes diferentes. Erros de uso continuam terminando com código 2.

#### Scenario: Comparação de duas runs
- **WHEN** o desenvolvedor roda a suíte do `examples/simple-agent` duas vezes e executa `magistrate compare` com os dois `run.json`
- **THEN** o comando termina com código 0 e o stdout tem uma linha por métrica da suíte, com veredito e método

#### Scenario: Saída em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json`
- **THEN** o stdout é um objeto JSON em que cada item de `metrics` tem `name`, `verdict`, `method`, `n`, `delta`, `ci`, `mde` e `required_n`

#### Scenario: Run por run_id
- **WHEN** o desenvolvedor passa o `run_id` de uma run gravada em `.magistrate/runs/`
- **THEN** o comando encontra o `run.json` dessa run

#### Scenario: Suítes diferentes
- **WHEN** as duas runs têm `suite` diferentes
- **THEN** o comando termina com código 1 e a saída de erro nomeia as duas suítes

#### Scenario: Métrica nova na head
- **WHEN** a head tem uma métrica que a base não tem
- **THEN** a métrica aparece sem veredito, com o motivo "not in the base run"

### Requirement: Relatório pela CLI
A CLI SHALL oferecer o comando `magistrate report <run> --format md|html`, em que `<run>` é o caminho de um `run.json`, um diretório que contém um `run.json` ou um `run_id` em `.magistrate/runs/`. `--format` é obrigatório. `--base <run>` MUST incluir a comparação com a base, usando a seção `stats` de `--config` ou os padrões, `--max-cases` MUST limitar a lista de casos do Markdown e `--max-regressions` (padrão 5, 0 omite a seção) MUST limitar a lista de casos que mais regrediram nos dois formatos (spec `reports`). O relatório MUST ir para o stdout, ou para o arquivo de `--out`, que é criado com os diretórios que faltarem e substituído se já existir (o relatório é derivado, o `run.json` não). O código de saída MUST ser 0 quando o relatório é gerado; 1 quando uma run não é encontrada ou é inválida, a config é inválida, ou a base é de outra suíte; erros de uso, inclusive `--max-regressions` negativo, terminam com 2.

#### Scenario: Markdown no stdout
- **WHEN** o desenvolvedor executa `magistrate report <run.json> --format md`
- **THEN** o comando termina com código 0 e o stdout é o relatório Markdown da run

#### Scenario: HTML em arquivo
- **WHEN** o desenvolvedor executa `magistrate report <run_id> --format html --out out/report.html`
- **THEN** `out/report.html` existe e o stdout fica vazio

#### Scenario: Com base
- **WHEN** o desenvolvedor passa `--base <outra run>`
- **THEN** o relatório inclui a tabela de comparação

#### Scenario: Casos regredidos limitados
- **WHEN** o desenvolvedor passa `--base <outra run> --max-regressions 2` e 4 casos pioraram
- **THEN** o relatório lista os 2 casos que mais regrediram

#### Scenario: Formato ausente
- **WHEN** o desenvolvedor executa o comando sem `--format`
- **THEN** o comando termina com código 2

#### Scenario: Run inexistente
- **WHEN** a run não existe
- **THEN** o comando termina com código 1 e a saída de erro mostra o que foi procurado

### Requirement: Commit da run pela CLI
O comando `magistrate run` SHALL aceitar `--commit <sha>`, `--branch <nome>` e `--pr <número>`, que preenchem o campo `git` do `run.json` (`commit`, `branch` e `pr`). Sem nenhuma das três opções, o campo `git` do `run.json` MUST continuar nulo. Uma opção passada como texto vazio conta como ausente. As opções não entram no `config_hash`. Um `--pr` que não é um inteiro positivo MUST ser erro de uso (código 2).

#### Scenario: Run com commit
- **WHEN** o desenvolvedor executa `magistrate run --commit abc123 --branch feat/x --pr 7`
- **THEN** o `run.json` tem `git` com `commit` `abc123`, `branch` `feat/x` e `pr` 7, e o relatório Markdown da run mostra o commit e a branch

#### Scenario: Run sem commit
- **WHEN** o desenvolvedor executa `magistrate run` sem essas opções
- **THEN** o campo `git` do `run.json` é nulo

#### Scenario: PR inválido
- **WHEN** o desenvolvedor executa `magistrate run --pr 0`
- **THEN** o comando termina com código 2

### Requirement: Gate de regressão pela CLI
O comando `magistrate compare` SHALL aceitar `--fail-on-regression`, com o qual termina com código 3, depois de imprimir a comparação, quando alguma métrica crítica tem veredito `regressed` ou quando uma métrica crítica na base não pôde ser comparada (ausente na head, renomeada, tipo ou direção trocados), e lista essas métricas na saída de erro. Uma métrica é crítica quando é marcada `critical` na base **ou** na head, para que o próprio PR não desligue o gate editando a config; uma métrica crítica nova, só na head, não reprova. Sem a opção, o código continua 0 qualquer que seja o veredito. A saída com `--json` MUST incluir `critical_regressions` (métricas críticas com veredito `regressed`) e `critical_uncompared` (métricas críticas na base sem comparação), listas vazias quando não há, com ou sem a opção. Os códigos 1 e 2 continuam com o mesmo significado.

#### Scenario: Regressão crítica com gate
- **WHEN** a métrica crítica `tool_correct` tem veredito `regressed` e o desenvolvedor passa `--fail-on-regression`
- **THEN** o comando imprime a comparação, a saída de erro nomeia `tool_correct`, e o código de saída é 3

#### Scenario: Regressão crítica sem gate
- **WHEN** a mesma comparação roda sem `--fail-on-regression`
- **THEN** o código de saída é 0

#### Scenario: Regressão não crítica
- **WHEN** só uma métrica não crítica tem veredito `regressed` e o desenvolvedor passa `--fail-on-regression`
- **THEN** o código de saída é 0

#### Scenario: Flag crítica removida no PR
- **WHEN** a base marca `success` como crítica, a head a marca como não crítica, e `success` tem veredito `regressed`
- **THEN** com `--fail-on-regression` o código de saída é 3 e `critical_regressions` é `["success"]`

#### Scenario: Métrica crítica removida no PR
- **WHEN** a métrica crítica `success` da base não existe na head
- **THEN** com `--fail-on-regression` o código de saída é 3, `critical_uncompared` é `["success"]`, e a saída de erro nomeia `success`

#### Scenario: Métrica crítica nova na head
- **WHEN** a head tem uma métrica crítica que a base não tem
- **THEN** essa métrica não reprova o gate

#### Scenario: Regressões no JSON
- **WHEN** o desenvolvedor executa a comparação com regressão crítica com `--json`
- **THEN** o objeto tem `critical_regressions` igual a `["tool_correct"]`

### Requirement: Comentário no PR pela CLI
A CLI SHALL oferecer o comando `magistrate github comment --body-file <arquivo> --key <chave>`, que cria ou atualiza, pela API REST do GitHub, um comentário no pull request com o conteúdo do arquivo. O comentário MUST carregar um marcador HTML invisível com a chave; o comando procura, entre os comentários do PR (todas as páginas), um com o marcador e cujo autor é o de `--author` (padrão `github-actions[bot]`), e edita esse comentário; sem ele, cria um novo. O token vem de `GITHUB_TOKEN`, o repositório de `GITHUB_REPOSITORY` (`dono/nome`), a base da API de `GITHUB_API_URL` (padrão `https://api.github.com`), e o número do PR de `--pr` ou, sem ela, do evento em `GITHUB_EVENT_PATH`. Um corpo maior que o limite de comentário do GitHub MUST ser truncado, com uma nota no fim. O stdout MUST ter a URL do comentário. O código de saída MUST ser 0 quando o comentário é criado ou atualizado; 1 quando falta o token, o repositório ou o número do PR, o arquivo não pode ser lido, ou a API responde com erro ou com um corpo inesperado (a mensagem mostra o método, o caminho e o código de status, nunca o token). Erros de uso terminam com 2.

#### Scenario: Sem comentário anterior
- **WHEN** o PR não tem comentário com o marcador da chave
- **THEN** o comando cria um comentário com o corpo e o marcador, imprime a URL e termina com código 0

#### Scenario: Com comentário anterior
- **WHEN** o PR tem, na segunda página de comentários, um comentário do `github-actions[bot]` com o marcador da chave
- **THEN** o comando edita esse comentário e não cria outro

#### Scenario: Marcador de outro autor
- **WHEN** o único comentário com o marcador foi escrito por outro usuário
- **THEN** o comando cria um comentário novo e não edita o do outro usuário

#### Scenario: Corpo grande demais
- **WHEN** o arquivo tem mais caracteres que o limite do GitHub
- **THEN** o comentário enviado cabe no limite e termina com uma nota de truncamento

#### Scenario: Sem token
- **WHEN** `GITHUB_TOKEN` não está definido
- **THEN** o comando termina com código 1 sem fazer nenhuma requisição

#### Scenario: API recusa
- **WHEN** a API responde 403 ao criar o comentário
- **THEN** o comando termina com código 1, e a saída de erro tem o código 403 e não tem o token

### Requirement: Modo do target pela CLI
O comando `magistrate run` SHALL aceitar `--mode` com os valores `live`, `replay`, `hybrid` ou `fake`, que pede esse modo de execução para a run no lugar de `target.mode`, sem alterar o arquivo de config nem o `config_hash`. O modo efetivo MUST ser resolvido pelo runner (spec `runner`); quando ele difere do pedido, a saída de erro MUST avisar que o target não declara o modo pedido e que a run segue em `live`. O resumo MUST mostrar o modo efetivo, e o resumo com `--json` MUST incluir `mode`. Um valor diferente dos quatro MUST ser erro de uso (código 2).

#### Scenario: Replay pedido a um target que declara
- **WHEN** a config declara `target.modes: [live, replay]` e o desenvolvedor executa `magistrate run --mode replay --json`
- **THEN** o comando termina com código 0, o resumo tem `mode` igual a `replay`, o `run.json` tem `mode` `replay`, e o `config_hash` é igual ao de uma run sem `--mode`

#### Scenario: Modo não declarado
- **WHEN** a config não declara `target.modes`, tem `target.mode` omitido, e o desenvolvedor executa `magistrate run --mode hybrid`
- **THEN** a saída de erro avisa que o target não declara `hybrid` e que a run segue em `live`, e o `run.json` tem `mode` `live`

#### Scenario: Modo inválido
- **WHEN** o desenvolvedor executa `magistrate run --mode record`
- **THEN** o comando termina com código 2 e a mensagem lista os valores aceitos

### Requirement: Baseline da run pela CLI
O comando `magistrate run` SHALL aceitar `--baseline` com um `run.json`, o seu diretório ou um `run_id` (como `compare`), que torna essa run a baseline da execução (spec `runner`, RUN-11). Sem `--mode`, a run pede `hybrid`. Quando o modo efetivo é `hybrid`, o resumo MUST mostrar a baseline e quantos pares receberam trace da baseline, e o resumo com `--json` MUST incluir `baseline_run_id` e `baseline_traces`. Quando a baseline foi ignorada porque o target não declara `hybrid`, a saída de erro MUST avisar isso e dizer o modo em que a run segue. `--baseline` com `--mode` diferente de `hybrid` MUST ser erro de uso (código 2). Uma baseline que não pode ser lida, ou que é de outra suíte numa run em `hybrid`, MUST terminar com código 1 antes do primeiro caso. Sem `--baseline`, quando o modo pedido (`--mode` ou `target.mode`) é `hybrid`, a saída de erro MUST avisar que `hybrid` precisa de baseline e que a run segue em `live`.

#### Scenario: Head contra a base
- **WHEN** o usuário roda `magistrate run --baseline <run da base>` numa suíte cujo target declara `hybrid`
- **THEN** a run grava `mode: hybrid` e `baseline_run_id`, e o resumo mostra a baseline e o número de pares com trace

#### Scenario: Target sem hybrid
- **WHEN** o usuário roda `magistrate run --baseline <run>` numa suíte cujo target não declara `hybrid`
- **THEN** a saída de erro avisa que a baseline foi ignorada, a run segue no modo da config e termina com código 0

#### Scenario: Modo incompatível com a baseline
- **WHEN** o usuário roda `magistrate run --baseline <run> --mode replay`
- **THEN** a CLI termina com código 2 sem rodar nenhum caso

#### Scenario: Baseline inexistente
- **WHEN** o usuário roda `magistrate run --baseline 01ZZZ...` e essa run não existe
- **THEN** a CLI termina com código 1 sem rodar nenhum caso

#### Scenario: Hybrid sem baseline
- **WHEN** o usuário roda `magistrate run --mode hybrid` sem `--baseline`, ou a config tem `target.mode: hybrid` e não há `--baseline`
- **THEN** a saída de erro avisa que `hybrid` precisa de baseline, e a run grava `mode: live`

### Requirement: Comparação em hybrid pela CLI
O comando `magistrate compare` SHALL reconhecer a comparação em `hybrid`: quando a head tem `mode: hybrid`, `baseline_run_id` igual ao `run_id` da base e pelo menos um par com `baseline_trace_ref`. Nesse caso, a tabela MUST ter uma nota dizendo que a head reaproveitou os traces da base e quantos pares da head receberam trace, o JSON MUST ter `hybrid: true` e `head_baseline_run_id`, e o aviso de modos de execução diferentes MUST NOT aparecer. Quando a head tem `mode: hybrid` com outra baseline, a saída de erro MUST avisar que a head foi rodada contra outra run; quando a head tem `mode: hybrid` contra a base, mas nenhum par recebeu trace, a saída de erro MUST avisar que a head rodou de fato ao vivo. Nos dois casos o JSON MUST ter `hybrid: false`, e o aviso MUST NOT se repetir nas notas da tabela. `head_baseline_run_id` MUST ser o `baseline_run_id` da head (`null` quando ela não tem).

#### Scenario: Head em hybrid contra a base
- **WHEN** o usuário compara a base `B` (em `live`) com a head em `hybrid` contra `B`
- **THEN** a saída tem a nota de comparação em hybrid, sem o aviso de modos diferentes, e o JSON tem `hybrid: true`

#### Scenario: Head em hybrid contra outra run
- **WHEN** o usuário compara a base `B` com uma head em `hybrid` contra a run `C`
- **THEN** a saída de erro avisa que a head foi rodada contra `C`, não contra `B`, e o JSON tem `hybrid: false`

#### Scenario: Head em hybrid sem nenhum trace
- **WHEN** a head foi rodada em `hybrid` contra a base `B`, mas nenhum par recebeu `baseline_trace_ref`
- **THEN** a saída de erro avisa que nenhum par recebeu trace da baseline, e o JSON tem `hybrid: false` e `head_baseline_run_id` igual a `B`

#### Scenario: Duas runs em live
- **WHEN** o usuário compara duas runs em `live`
- **THEN** o JSON tem `hybrid: false` e `head_baseline_run_id: null`

### Requirement: Cache de respostas pela CLI
`magistrate run` SHALL aceitar `--cache`, que liga o cache de respostas do runner em `.magistrate/cache/` (ou no diretório de `--cache-dir`), e `--target-version <versão>`, gravada no `run.json` e usada na chave do cache. `--cache` (ou `--cache-dir`) sem `--target-version` MUST ser erro de uso (código 2), com uma mensagem que explica que sem versão uma mudança no agente reaproveitaria respostas antigas. `--target-version` sem cache MUST só ser gravada no `run.json`.

#### Scenario: Reexecução barata
- **WHEN** o desenvolvedor executa duas vezes `magistrate run --cache --target-version v1` na mesma suíte
- **THEN** a segunda run não chama o target, o resumo mostra todos os resultados como vindos do cache e `spent_usd` igual a 0

#### Scenario: Cache sem versão
- **WHEN** o desenvolvedor executa `magistrate run --cache` sem `--target-version`
- **THEN** o comando termina com código 2 sem executar nenhum caso

### Requirement: Retomada pela CLI
`magistrate run` SHALL aceitar `--resume <run_id | caminho do journal>`, que retoma a run do journal com o mesmo comando (config, `--mode`, `--baseline`, `--target-version`), executando só os pares que faltam. Um journal inexistente, ilegível ou que não bate com a run pedida MUST terminar com código 1 antes de executar qualquer caso, nomeando o que difere. `--judge-mode` e `--max-cost-usd` podem mudar na retomada.

#### Scenario: Retomada depois de Ctrl-C
- **WHEN** a run é interrompida com Ctrl-C e o desenvolvedor executa o mesmo comando com `--resume <run_id>`
- **THEN** só os pares que faltam são executados, e o `run.json` gravado tem o `run_id` da run interrompida e todos os pares

#### Scenario: Journal inexistente
- **WHEN** `--resume` recebe um `run_id` sem journal
- **THEN** o comando termina com código 1 sem executar nenhum caso

### Requirement: Orçamento de custo pela CLI
`magistrate run` SHALL aplicar `run.max_cost_usd` e aceitar `--max-cost-usd <valor positivo>`, que não entra no `config_hash`; vale o menor dos dois. Antes do primeiro par, a CLI MUST imprimir na saída de erro a estimativa de custo (custo médio por resultado da `--baseline`, ou dos pares já feitos numa retomada, vezes os pares a executar), ou que não há estimativa sem referência, e avisar quando a estimativa passa do teto. Estourado o teto, o comando MUST terminar com código 4, informando o gasto, o teto e como retomar. Com teto e nenhum custo reportado pelo target, a CLI MUST avisar que o orçamento não pôde ser aplicado.

#### Scenario: Orçamento estourado pela flag
- **WHEN** o desenvolvedor executa `magistrate run --max-cost-usd 0.5` numa suíte cujo target reporta `cost_usd: 0.2` por par e que tem 20 pares
- **THEN** o comando termina com código 4, nenhum `run.json` é gravado, e a saída de erro informa o gasto, o teto 0,5 e o comando de retomada

#### Scenario: Estimativa pela baseline
- **WHEN** a `--baseline` tem 10 resultados com custo total 2,0 e a run tem 10 pares e `--max-cost-usd 1`
- **THEN** a saída de erro mostra a estimativa de 2,0 e avisa que ela passa do teto, e a run começa

#### Scenario: Target sem custo
- **WHEN** a config tem `run.max_cost_usd: 1` e o target não reporta `cost_usd`
- **THEN** a run termina com código 0 e a saída de erro avisa que o orçamento não pôde ser aplicado

### Requirement: Busca da run de baseline publicada no GitHub
A CLI SHALL oferecer `magistrate github fetch-run --name <artefato> --out <caminho> [--commit <sha>] [--branch <nome>] [--repo <owner/repo>]`, que procura pela API do GitHub (token em `GITHUB_TOKEN`, repositório em `--repo` ou `GITHUB_REPOSITORY`) o artefato de workflow mais recente com esse nome e não expirado, ignorando os de execuções de fork (`head_repository_id` diferente de `repository_id`), de `head_sha` diferente de `--commit` e de `head_branch` diferente de `--branch` (quando passados), baixa o zip, extrai o único `run.json` dele (até 64 MiB), valida como `RunArtifact`, confere `git.commit` quando `--commit` é passado e grava o arquivo em `--out`. O código de saída MUST ser 0 quando o arquivo é gravado, 3 quando não há artefato com esse nome (entre os aceitos) e 1 em qualquer outro erro (API, zip sem exatamente um `run.json`, `run.json` inválido ou de outro commit), com a causa na saída de erro e sem o token.

#### Scenario: Artefato encontrado
- **WHEN** existe o artefato `magistrate-baseline-x-abc` com um `run.json` de `git.commit` igual a `abc`
- **THEN** `fetch-run --name magistrate-baseline-x-abc --commit abc --out base/run.json` termina com código 0 e grava o arquivo

#### Scenario: Sem artefato
- **WHEN** a API não lista nenhum artefato com o nome pedido
- **THEN** o comando termina com código 3 e não grava nada

#### Scenario: Artefato de fork ou de outra branch
- **WHEN** há um artefato mais novo com o mesmo nome vindo de uma execução de fork ou de outra branch que `--branch`, e um mais antigo legítimo
- **THEN** o comando usa o legítimo

#### Scenario: Commit diferente
- **WHEN** o `run.json` do artefato tem `git.commit` diferente de `--commit`
- **THEN** o comando termina com código 1 e não grava nada

### Requirement: Rescore pela CLI
A CLI SHALL oferecer o comando `magistrate rescore <run>`, em que `<run>` é o caminho de um `run.json`, um diretório que contém um `run.json` ou um `run_id` em `.magistrate/runs/`. Ele lê a suíte de `--config` (padrão `magistrate.yaml`), repontua a run e grava a run derivada em `--out` (padrão `.magistrate/runs/<run_id>/run.json`). `--metrics` MUST aceitar nomes de métricas da config, separados por vírgula ou com a opção repetida; um nome que não está na config é erro de uso. `--judge-mode` MUST sobrepor o modo dos juízes como no `magistrate run`. Um `--out` que já existe MUST ser recusado antes de pontuar. O stdout MUST ter um resumo com o `run_id`, o caminho do `run.json`, o `derived_from`, o número de resultados, as métricas repontuadas e, por métrica, a média, o `n` e o número de erros de scoring; com `--json`, um único objeto JSON com esses campos (`rescored` com os nomes das métricas repontuadas). A saída de erro MUST avisar as métricas com erros de scoring, como no `magistrate run`.

O código de saída MUST ser 0 quando a run derivada é gravada, mesmo com erros de scoring; 1 quando a run de origem não é encontrada ou é inválida, a config ou o dataset é inválido, uma métrica é inválida, a suíte ou o dataset não batem com a origem, ou o `--out` já existe; 2 em erro de uso.

#### Scenario: Rescore concluído
- **WHEN** o desenvolvedor executa `magistrate rescore <run_id> --metrics exact --out out/rescored.json`
- **THEN** o comando termina com código 0, `out/rescored.json` valida como `RunArtifact` com `derived_from` igual a `<run_id>`, e o stdout mostra o `run_id` novo e a média de `exact`

#### Scenario: Resumo em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json` e outro `--out`
- **THEN** o stdout é um objeto JSON com `run_id`, `run_path`, `derived_from`, `results`, `rescored` e `metrics`

#### Scenario: Métrica desconhecida
- **WHEN** o desenvolvedor passa `--metrics nao_existe`
- **THEN** o comando termina com código 2, a saída de erro lista as métricas da config, e nenhum `run.json` é gravado

#### Scenario: Dataset mudado
- **WHEN** o dataset da config não tem o `dataset_hash` da run de origem
- **THEN** o comando termina com código 1 e nenhum `run.json` é gravado

#### Scenario: Saída já existe
- **WHEN** o arquivo de `--out` já existe
- **THEN** o comando termina com código 1 e o arquivo existente não é alterado

### Requirement: Versionamento do dataset pela CLI
A CLI SHALL oferecer os comandos `magistrate dataset add [PATHS...]`, `magistrate dataset push` e `magistrate dataset pull`, que leem a suíte de `--config` (padrão `magistrate.yaml`) e versionam, enviam e trazem o dataset com o DVC, como descrito na capability `dataset-versioning`. `push` e `pull` MUST aceitar `--remote` (ou `-r`) com o nome de um remote do DVC. A saída do `dvc` MUST ir para a saída de erro; o stdout MUST ter um resumo com o caminho do dataset e o `dataset_hash` (e, no `add`, os arquivos `.dvc` a commitar). Com `--json`, o stdout MUST ser um único objeto JSON com esses campos, e nada mais. O código de saída MUST ser 0 em sucesso; 1 quando a config ou o dataset é inválido, o dataset não está versionado, o `dvc` não está instalado ou termina com erro; 2 em erro de uso.

#### Scenario: Add
- **WHEN** o desenvolvedor executa `magistrate dataset add --config suite/magistrate.yaml` numa suíte válida
- **THEN** o comando termina com código 0, e o stdout mostra o `dataset_hash` e o arquivo `.dvc` do dataset

#### Scenario: Push com remote
- **WHEN** o desenvolvedor executa `magistrate dataset push -r backup`
- **THEN** o `dvc push` é chamado com o remote `backup` e o caminho do dataset, e o comando termina com código 0

#### Scenario: Pull em JSON
- **WHEN** o desenvolvedor executa `magistrate dataset pull --json`
- **THEN** o stdout é um objeto JSON com `dataset_path`, `cases` e `dataset_hash`

#### Scenario: DVC ausente
- **WHEN** o `dvc` não está no `PATH`
- **THEN** `magistrate dataset push` termina com código 1 e a saída de erro diz como instalar o DVC

### Requirement: Diff de datasets pela CLI
A CLI SHALL oferecer o comando `magistrate dataset diff`, em duas formas: `magistrate dataset diff OLD NEW`, que compara dois arquivos de dataset sem usar o DVC, e `magistrate dataset diff --rev REV`, que compara o dataset da suíte de `--config` na revisão `REV` do git com o do workspace. Passar os dois arquivos junto com `--rev`, ou nenhum dos dois, MUST ser erro de uso. O stdout MUST listar os casos adicionados, os removidos e os alterados (com os campos alterados) e o número de casos iguais; com `--json`, um único objeto JSON com `added`, `removed`, `changed` (cada item com `id` e `fields`) e `unchanged`. O código de saída MUST ser 0 quando o diff é calculado, com ou sem diferenças; 1 quando um lado é inválido ou não pode ser obtido; 2 em erro de uso.

#### Scenario: Dois arquivos
- **WHEN** o desenvolvedor executa `magistrate dataset diff old.jsonl new.yaml`, e `new.yaml` altera um caso e acrescenta outro
- **THEN** o comando termina com código 0 e o stdout mostra 1 caso adicionado e 1 alterado, com os campos alterados

#### Scenario: Revisão
- **WHEN** o desenvolvedor executa `magistrate dataset diff --rev main --json`
- **THEN** o stdout é um objeto JSON com `added`, `removed`, `changed` e `unchanged`

#### Scenario: Formas misturadas
- **WHEN** o desenvolvedor executa `magistrate dataset diff a.jsonl b.jsonl --rev main`
- **THEN** o comando termina com código 2

### Requirement: Seleção de casos pela CLI
`magistrate run`, `magistrate rescore` e `magistrate dataset validate` SHALL aceitar `--tag` (repetível) para filtrar os casos por tag antes da amostragem da config, como descrito na capability `datasets`. `magistrate dataset validate` MUST mostrar, além do número de casos selecionados, o número total de casos do dataset (`total_cases` no `--json`). Um filtro que não deixa nenhum caso MUST terminar com código 1. No `rescore`, o recorte MUST ser o mesmo da run de origem para o `dataset_hash` bater.

#### Scenario: Run com tag
- **WHEN** o desenvolvedor executa `magistrate run --tag refund` numa suíte com 12 casos `refund` entre 50
- **THEN** o `run.json` tem só os 12 casos `refund`, e o seu `dataset_hash` é o do recorte

#### Scenario: Validate com amostra
- **WHEN** a config declara `sample: {strategy: random, n: 10}` e o desenvolvedor executa `magistrate dataset validate --json`
- **THEN** o objeto JSON tem `cases` igual a 10 e `total_cases` igual a 50

#### Scenario: Tag sem casos
- **WHEN** o desenvolvedor executa `magistrate run --tag nao-existe`
- **THEN** o comando termina com código 1 sem executar nenhum caso, e a saída de erro nomeia a tag

#### Scenario: Rescore de run recortada
- **WHEN** uma run foi feita com `--tag refund` e o desenvolvedor executa `magistrate rescore <run_id> --tag refund`
- **THEN** o `dataset_hash` bate com o da origem e a run derivada é gravada

### Requirement: Comparação pareada pela CLI
A CLI SHALL oferecer o comando `magistrate judge pairwise <base> <head> --metric <nome>`, em que `<base>` e `<head>` são, cada um, o caminho de um `run.json`, um diretório que contém um `run.json` ou um `run_id` em `.magistrate/runs/`. Ele lê a suíte de `--config` (padrão `magistrate.yaml`); `--judge-mode` MUST sobrepor o modo do juiz como no `magistrate run`. O stdout MUST ter um resumo com as vitórias, empates e derrotas da head, a taxa de consistência, a preferência média com o intervalo de confiança, o veredito e o número de pares com erro; com `--json`, o resultado completo da comparação como um único objeto JSON. Com `--out <arquivo>`, o resultado completo MUST ser gravado nesse arquivo; um `--out` que já existe MUST ser recusado antes de chamar o juiz. A saída de erro MUST avisar quando houver pares com erro.

O código de saída MUST ser 0 quando a comparação termina, qualquer que seja o veredito e mesmo com pares com erro; 1 quando uma run não é encontrada ou é inválida, a config ou o dataset é inválido, as runs não são comparáveis, a métrica não pode ser usada (por exemplo, chave de API ausente em `live`) ou o `--out` já existe; 2 em erro de uso, incluindo `--metric` que não nomeia uma métrica `builtin.judge` da config.

#### Scenario: Comparação concluída
- **WHEN** o desenvolvedor executa `magistrate judge pairwise <base> <head> --metric tool_choice --judge-mode fake`
- **THEN** o comando termina com código 0 e o stdout mostra as vitórias, os empates, as derrotas, a consistência e o veredito

#### Scenario: Resultado em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json`
- **THEN** o stdout é um objeto JSON com `verdict`, `wins`, `ties`, `losses`, `consistency` e `pairs`

#### Scenario: Métrica que não é de juiz
- **WHEN** o desenvolvedor passa `--metric tool_correct`, de `kind` `builtin.exact_match`
- **THEN** o comando termina com código 2 e a saída de erro lista as métricas `builtin.judge` da config

### Requirement: Calibração do juiz pela CLI
A CLI SHALL oferecer o comando `magistrate judge calibrate --metric <nome> --labels <arquivo>` (PRD §9), em que `<arquivo>` é um `CalibrationSet` em YAML ou JSON. Ele lê a suíte de `--config` (padrão `magistrate.yaml`); `--judge-mode` MUST sobrepor o modo do juiz; `--min-kappa` MUST definir o limiar do kappa ponderado (padrão 0,6, entre 0 e 1). O stdout MUST ter o número de itens, o kappa ponderado, o kappa sem pesos, o Spearman, a concordância exata, a matriz de confusão, o limiar e se passou; com `--json`, o resultado completo como um único objeto JSON. A saída de erro MUST listar os itens sem nota do juiz.

O código de saída MUST ser 0 quando a calibração passa; 1 quando ela falha (kappa ponderado abaixo do limiar ou nulo, ou item sem nota), ou quando a config, a métrica, o arquivo de rótulos ou um rótulo é inválido; 2 em erro de uso, incluindo `--metric` que não nomeia uma métrica `builtin.judge` da config e `--min-kappa` fora de 0 a 1.

#### Scenario: Calibração da demo
- **WHEN** o desenvolvedor executa `magistrate judge calibrate -c examples/simple-agent/magistrate.judge.yaml --metric tool_choice --labels examples/simple-agent/calibration/tool-choice.yaml`
- **THEN** o comando termina com código 0 e o stdout mostra o kappa ponderado, ao menos 0,6, e que a meta passou

#### Scenario: Limiar não atingido
- **WHEN** o desenvolvedor executa o mesmo comando com `--min-kappa 1` e o kappa ponderado é menor que 1
- **THEN** o comando termina com código 1 e o stdout mostra que a meta não passou

#### Scenario: Arquivo de rótulos inválido
- **WHEN** o arquivo de `--labels` tem um item sem `label`
- **THEN** o comando termina com código 1, a saída de erro nomeia o arquivo e o item, e nenhuma chamada ao juiz é feita

### Requirement: Métricas de tool calling na listagem
A listagem de métricas da CLI SHALL incluir `builtin.tool_name`, `builtin.tool_args` e `builtin.tool_steps`, com os seus tipos aceitos, o tipo padrão e a direção padrão.

#### Scenario: Listagem
- **WHEN** o desenvolvedor executa `magistrate metrics list`
- **THEN** a saída lista `builtin.tool_steps` com o tipo `ordinal` e a direção `lower_is_better`

### Requirement: A/B de variantes pela CLI
A CLI SHALL oferecer o comando `magistrate ab <variante> <variante> [<variante>...]`, em que cada variante é `[rotulo=]run`, e `run` é o caminho de um `run.json`, um diretório que o contém ou um `run_id` em `.magistrate/runs/`. O comando MUST comparar as variantes pela spec `ab-testing`, com a seção `stats` da config de `--config` (ou os padrões) e a métrica de decisão de `--metric`. O stdout MUST ter a suíte, as variantes (rótulo, `run_id` e média por métrica) e, por métrica, uma linha por par com delta, intervalo, p-valor bruto, p-valor de Holm, veredito e MDE, seguida da vencedora (ou de "no winner", com a melhor média e as variantes empatadas). Com `--json`, o stdout MUST ser um único objeto JSON com `suite`, `variants`, `stats` (com a seed efetiva), `decision_metric`, `metrics` (cada uma com os seus `pairs`) e `winner`, e nada mais.

O código de saída MUST ser 0 sempre que o resultado é impresso; 1 quando uma run não é encontrada ou é inválida, a config é inválida, as runs são de suítes diferentes, uma run ou um rótulo se repete, ou a métrica de decisão não existe; 2 em erro de uso (menos de duas variantes).

#### Scenario: Três variantes do exemplo
- **WHEN** o desenvolvedor executa `magistrate ab a=<run1> b=<run2> c=<run3>` com três runs da suíte do `examples/simple-agent`
- **THEN** o comando termina com código 0 e mostra, por métrica, os pares `b vs a`, `c vs a` e `c vs b` com p-valor de Holm e veredito

#### Scenario: Saída em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json`
- **THEN** o stdout é um objeto JSON em que cada par tem `base`, `head`, `delta`, `ci`, `p_value`, `p_holm`, `verdict` e `mde`

#### Scenario: Uma variante só
- **WHEN** o desenvolvedor executa `magistrate ab` com uma variante
- **THEN** o comando termina com código 2

### Requirement: Planejamento de tamanho pela CLI
A CLI SHALL oferecer o comando `magistrate estimate <run> [<run>...] --effect <d> [--metric <nome>...] [--power <p>] [--variants <K>] [--config <arquivo>] [--json]`, que planeja pela spec `power-planning` as métricas pedidas (todas as da primeira run, sem `--metric`). Sem `--effect`, o comando MUST usar o `stats.min_effect` da config quando ele é maior que zero e, senão, terminar com erro de uso. O stdout MUST ter, por métrica, a fonte da variância, o n de referência, o poder e o MDE nesse n, o n necessário, a curva de poder e a projeção de custo e duração, com os avisos (limite superior, efeito não detectável). Com `--json`, o stdout MUST ser um único objeto JSON com `suite`, `effect`, `power`, `variants`, `confidence` (o nível efetivo) e `metrics`, e nada mais.

O código de saída MUST ser 0 quando o plano é impresso; 1 quando uma run não é encontrada ou é inválida, a config é inválida, as runs são de suítes diferentes ou uma métrica pedida não existe; 2 em erro de uso (efeito ausente ou não positivo, poder fora de (0, 1), menos de 2 variantes).

#### Scenario: Plano a partir de duas runs
- **WHEN** o desenvolvedor executa `magistrate estimate <base> <head> --effect 0.05`
- **THEN** o comando termina com código 0 e mostra, por métrica, a fonte `paired`, o n necessário e o custo projetado

#### Scenario: Efeito ausente
- **WHEN** o desenvolvedor executa `magistrate estimate <run>` sem `--effect` e sem config com `min_effect` positivo
- **THEN** o comando termina com código 2

### Requirement: Importação de execuções pela CLI
A CLI SHALL oferecer o comando `magistrate dataset import <kind> --out <arquivo.jsonl> [--param <chave>=<valor>]... [--tag <tag>]... [--expected-from-output] [--dry-run]`, que importa execuções gravadas pela spec `run-import` com o importador `<kind>`. Cada `--param` MUST ser um parâmetro de texto do importador; um `--param` sem `=` ou com chave vazia, ou uma chave repetida, MUST ser erro de uso. Com `--dry-run`, o comando MUST escrever no stdout os casos que seriam anexados, um JSON por linha, e nada mais, sem alterar o destino. Sem `--dry-run`, o stdout MUST dizer quantos casos foram importados e quantos foram pulados, com o caminho do destino.

O código de saída MUST ser 0 quando a importação termina (mesmo que todos os casos sejam pulados); 1 quando o importador é desconhecido ou não carrega, um parâmetro é recusado, uma execução é inválida, os ids se repetem no lote ou o destino é inválido; 2 em erro de uso.

#### Scenario: Importação do exemplo do Chronicle
- **WHEN** o desenvolvedor executa `magistrate dataset import example.chronicle --param store=.fake-chronicle/events --param status=failed --out datasets/regressions.jsonl` depois de uma run de `examples/chronicle/magistrate.trajectory.yaml`
- **THEN** o comando termina com código 0 e `datasets/regressions.jsonl` tem um caso por tarefa que falhou, com a tag `imported` e `metadata.imported_from`

#### Scenario: Simulação
- **WHEN** o desenvolvedor executa o mesmo comando com `--dry-run`
- **THEN** o stdout tem um caso JSON por linha e o destino não é criado

#### Scenario: Parâmetro malformado
- **WHEN** o desenvolvedor passa `--param store`
- **THEN** o comando termina com código 2
