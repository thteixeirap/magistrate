# dataset-versioning Specification

## Purpose
Versionar o dataset de uma suíte com DVC, guardando o conteúdo num remote configurável (S3, GCS ou diretório local), e comparar duas versões de um dataset caso a caso (DS-05).
## Requirements
### Requirement: DVC como ferramenta externa
O versionamento SHALL usar a CLI `dvc` encontrada no `PATH`, sem exigir o DVC como dependência do Magistrate. Quando o `dvc` não é encontrado, os comandos que precisam dele MUST falhar antes de qualquer efeito, com uma mensagem que diz que o DVC não está instalado e como instalá-lo com suporte ao remote desejado. Quando o `dvc` termina com erro, o comando MUST falhar repassando a saída de erro do `dvc`. O remote MUST ser o configurado no DVC do repositório; quando um remote é nomeado na chamada, ele MUST ser repassado ao `dvc`. O versionamento MUST funcionar com remotes S3, GCS e diretório local, pois só repassa o nome do remote.

#### Scenario: DVC ausente
- **WHEN** o `dvc` não está no `PATH` e o desenvolvedor pede o push do dataset
- **THEN** o comando falha sem chamar nada, e a mensagem diz que o DVC não está instalado e cita `dvc[s3]` e `dvc[gs]`

#### Scenario: Erro do DVC
- **WHEN** o `dvc push` termina com código diferente de zero e uma mensagem sobre credenciais
- **THEN** o comando falha e a saída de erro inclui a mensagem do `dvc`

#### Scenario: Remote nomeado
- **WHEN** o desenvolvedor pede o push com o remote `backup`
- **THEN** o `dvc push` é chamado com `--remote backup`

### Requirement: Adicionar o dataset ao DVC
O sistema SHALL versionar o arquivo do dataset da suíte com `dvc add`. Antes de chamar o DVC, a suíte MUST ser carregada e validada; uma suíte inválida MUST impedir o versionamento, mostrando os erros. Caminhos extras (por exemplo, diretórios de fixtures) MAY ser versionados na mesma chamada; eles MUST ser relativos ao diretório da config e estar dentro dele. Ao final, o sistema MUST informar o `dataset_hash` versionado e os arquivos `.dvc` que devem ir para o git.

#### Scenario: Dataset válido
- **WHEN** o desenvolvedor adiciona o dataset de uma suíte válida
- **THEN** o `dvc add` é chamado com o caminho do dataset, e a saída mostra o `dataset_hash` e o arquivo `<dataset>.dvc`

#### Scenario: Dataset inválido
- **WHEN** o dataset tem um `id` repetido
- **THEN** o comando falha mostrando o erro, e o `dvc` não é chamado

#### Scenario: Fixtures junto
- **WHEN** o desenvolvedor adiciona o dataset e o diretório `fixtures`
- **THEN** o `dvc add` é chamado com os dois caminhos

#### Scenario: Caminho fora da suíte
- **WHEN** o caminho extra é `../outro`
- **THEN** o comando falha dizendo que o caminho está fora do diretório da config, e o `dvc` não é chamado

### Requirement: Enviar e trazer o dataset
O sistema SHALL enviar o dataset da suíte ao remote com `dvc push` e trazê-lo com `dvc pull`, sempre restritos ao arquivo do dataset (e aos caminhos extras pedidos). O dataset MUST estar versionado no DVC (existir `<dataset>.dvc`); caso contrário, o comando MUST falhar sugerindo `magistrate dataset add`. Depois do `pull`, a suíte MUST ser carregada e validada, e o `dataset_hash` do conteúdo trazido MUST ser informado; um dataset trazido inválido MUST fazer o comando falhar com os erros.

#### Scenario: Push
- **WHEN** o dataset está versionado e o desenvolvedor pede o push
- **THEN** o `dvc push` é chamado com o caminho do dataset

#### Scenario: Pull
- **WHEN** o desenvolvedor pede o pull num checkout sem o arquivo do dataset, e o remote tem o conteúdo
- **THEN** o `dvc pull` é chamado com o caminho do dataset, e a saída mostra o número de casos e o `dataset_hash`

#### Scenario: Dataset não versionado
- **WHEN** não existe `<dataset>.dvc` e o desenvolvedor pede o push
- **THEN** o comando falha, sugere `magistrate dataset add`, e o `dvc` não é chamado

#### Scenario: Ida e volta por remote local
- **WHEN** o dataset é adicionado e enviado a um remote local, o arquivo e o cache local são apagados, e o pull é feito
- **THEN** o dataset volta com o mesmo `dataset_hash` de antes

### Requirement: Diff de datasets caso a caso
O sistema SHALL comparar duas versões de um dataset pelo `id` dos casos e informar os casos adicionados, os removidos e os alterados, com os caminhos dos campos que mudaram em cada caso alterado (por exemplo, `expected.answer` ou `tags`), e o número de casos iguais. A comparação MUST usar o conteúdo dos casos depois de parseados, de modo que mudanças só de formatação, de ordem das chaves, de ordem dos casos ou de formato (JSONL ou YAML) não aparecem como alterações. As duas versões MAY ser dois arquivos de dataset, ou o dataset da suíte numa revisão do git e o do workspace; a versão de uma revisão MUST ser obtida pelo DVC, de modo que funcione tanto para datasets guardados no git quanto no DVC. Cada lado MUST ser validado com as mesmas regras do carregamento; um lado inválido MUST fazer o diff falhar mostrando os erros. As listas MUST vir ordenadas por `id`.

#### Scenario: Caso alterado
- **WHEN** a versão nova muda `expected.answer` do caso `refund-007` e acrescenta a tag `smoke` ao caso `refund-010`
- **THEN** o diff lista `refund-007` com o campo `expected.answer` e `refund-010` com o campo `tags`

#### Scenario: Casos adicionados e removidos
- **WHEN** a versão nova tem o caso `refund-051` e não tem o caso `refund-003`
- **THEN** o diff lista `refund-051` como adicionado e `refund-003` como removido

#### Scenario: Só formatação
- **WHEN** a versão nova é o mesmo dataset convertido de JSONL para YAML, com os casos em outra ordem
- **THEN** o diff não tem casos adicionados, removidos nem alterados

#### Scenario: Revisão do git
- **WHEN** o desenvolvedor pede o diff do dataset da suíte contra a revisão `HEAD~1`
- **THEN** o dataset de `HEAD~1` é obtido com `dvc get` naquela revisão e comparado com o do workspace

#### Scenario: Lado inválido
- **WHEN** um dos arquivos comparados tem JSON malformado na linha 3
- **THEN** o diff falha e o erro aponta o arquivo e a linha 3
