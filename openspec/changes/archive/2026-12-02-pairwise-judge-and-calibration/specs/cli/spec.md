## ADDED Requirements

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
