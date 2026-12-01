## ADDED Requirements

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
