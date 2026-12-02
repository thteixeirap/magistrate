# judge-calibration Specification

## Purpose
Medir a concordância das notas de um LLM juiz com rótulos humanos para a mesma rubrica, com Cohen's kappa e Spearman, e verificar a meta de kappa ≥ 0,6 da seção 11 do PRD.
## Requirements
### Requirement: Calibração a partir de rótulos humanos
A calibração SHALL usar a rubrica e os parâmetros do juiz de uma métrica `builtin.judge` da config, escolhida pelo nome, e um arquivo de rótulos que valida como `CalibrationSet` (JDG-06). Para cada item, o juiz MUST dar a nota do `output` do item como no juiz pontual, com o `input` e o `expected` do item, no modo da métrica. Um nome de métrica que não é `builtin.judge`, um arquivo de rótulos inválido ou um `label` fora da escala da rubrica MUST recusar a calibração antes de qualquer chamada ao juiz, nomeando o item. Um item que precisa de `expected` (rubrica com `include_expected`) e não o tem MUST recusar a calibração.

#### Scenario: Rótulo fora da escala
- **WHEN** a rubrica tem escala de 1 a 5 e o item `cal-004` tem `label` 7
- **THEN** a calibração é recusada antes de qualquer chamada, e o erro nomeia `cal-004` e a escala

#### Scenario: Mesmo request do juiz pontual
- **WHEN** um item tem o mesmo `input`, `output` e `expected` de um par da run e a mesma métrica
- **THEN** o hash do request do item é igual ao hash do request do par

### Requirement: Medidas de concordância
O resultado SHALL ter o número de itens, o número de itens com nota do juiz, o Cohen's kappa com pesos quadráticos (kappa ponderado), o Cohen's kappa sem pesos, o coeficiente de Spearman, a concordância exata (fração de itens com nota igual) e a matriz de confusão (rótulo humano × nota do juiz) sobre todas as notas da escala, calculados só com os itens que têm nota do juiz. Uma medida indefinida (por exemplo, kappa quando a concordância esperada é 1, ou Spearman com notas constantes) MUST ser nula, nunca 0 nem 1. O resultado MUST registrar, por item, o `id`, o rótulo, a nota do juiz, a justificativa e o erro, quando houver, e o provider, o modelo, o modo, o hash da rubrica e a versão do template.

#### Scenario: Concordância perfeita
- **WHEN** o juiz dá exatamente o rótulo humano em 10 itens com notas variadas
- **THEN** o kappa ponderado, o kappa sem pesos, o Spearman e a concordância exata valem 1

#### Scenario: Valor conhecido
- **WHEN** os rótulos são `[1, 2, 3, 4, 5, 1, 2, 3, 4, 5]` e as notas do juiz são `[1, 2, 3, 4, 4, 2, 2, 3, 5, 5]` numa escala de 1 a 5
- **THEN** o kappa ponderado e o kappa sem pesos são iguais aos calculados por uma implementação de referência, com tolerância de 1e-9

#### Scenario: Notas constantes
- **WHEN** o juiz dá a mesma nota para todos os itens
- **THEN** o Spearman é nulo

### Requirement: Meta de concordância
A calibração SHALL comparar o kappa ponderado com um limiar mínimo (padrão 0,6, a meta da seção 11 do PRD) e declarar se passou. Ela MUST falhar quando o kappa ponderado for nulo ou menor que o limiar, ou quando algum item ficar sem nota do juiz (resposta inválida, `ReplayMiss` ou erro do provider).

#### Scenario: Abaixo da meta
- **WHEN** o kappa ponderado é 0,45 com o limiar padrão
- **THEN** a calibração falha e o resultado mostra 0,45 e o limiar 0,6

#### Scenario: Item sem nota
- **WHEN** um item tem `ReplayMiss` em `replay`
- **THEN** a calibração falha, mesmo que o kappa dos outros itens passe do limiar, e o erro do item aparece no resultado

### Requirement: Calibração da rubrica padrão
O repositório SHALL ter, para a rubrica `examples/simple-agent/rubrics/tool-choice.yaml`, um conjunto de calibração com ao menos 30 itens rotulados cobrindo todas as âncoras da escala, e as gravações do juiz para esses itens. A verificação padrão de testes MUST rodar a calibração em `replay`, sem rede e sem chave de API, e falhar se o kappa ponderado ficar abaixo de 0,6 ou se algum item ficar sem nota.

#### Scenario: Meta da rubrica padrão
- **WHEN** a calibração da rubrica `tool-choice` roda em `replay` com a rede bloqueada
- **THEN** todos os itens têm nota, o kappa ponderado é ao menos 0,6 e nenhuma conexão é aberta
