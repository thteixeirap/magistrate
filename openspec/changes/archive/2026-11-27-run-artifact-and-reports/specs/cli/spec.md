## ADDED Requirements

### Requirement: Relatório pela CLI
A CLI SHALL oferecer o comando `magistrate report <run> --format md|html`, em que `<run>` é o caminho de um `run.json`, um diretório que contém um `run.json` ou um `run_id` em `.magistrate/runs/`. `--format` é obrigatório. `--base <run>` MUST incluir a comparação com a base, usando a seção `stats` de `--config` ou os padrões, e `--max-cases` MUST limitar a lista de casos do Markdown. O relatório MUST ir para o stdout, ou para o arquivo de `--out`, que é criado com os diretórios que faltarem e substituído se já existir (o relatório é derivado, o `run.json` não). O código de saída MUST ser 0 quando o relatório é gerado; 1 quando uma run não é encontrada ou é inválida, a config é inválida, ou a base é de outra suíte; erros de uso terminam com 2.

#### Scenario: Markdown no stdout
- **WHEN** o desenvolvedor executa `magistrate report <run.json> --format md`
- **THEN** o comando termina com código 0 e o stdout é o relatório Markdown da run

#### Scenario: HTML em arquivo
- **WHEN** o desenvolvedor executa `magistrate report <run_id> --format html --out out/report.html`
- **THEN** `out/report.html` existe e o stdout fica vazio

#### Scenario: Com base
- **WHEN** o desenvolvedor passa `--base <outra run>`
- **THEN** o relatório inclui a tabela de comparação

#### Scenario: Formato ausente
- **WHEN** o desenvolvedor executa o comando sem `--format`
- **THEN** o comando termina com código 2

#### Scenario: Run inexistente
- **WHEN** a run não existe
- **THEN** o comando termina com código 1 e a saída de erro mostra o que foi procurado
