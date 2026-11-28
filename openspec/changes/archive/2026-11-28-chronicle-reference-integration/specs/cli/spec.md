## ADDED Requirements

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
