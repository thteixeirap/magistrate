## MODIFIED Requirements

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

## ADDED Requirements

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
