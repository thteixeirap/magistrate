## ADDED Requirements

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
