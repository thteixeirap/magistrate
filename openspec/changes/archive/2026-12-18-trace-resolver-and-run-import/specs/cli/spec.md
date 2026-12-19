## ADDED Requirements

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
