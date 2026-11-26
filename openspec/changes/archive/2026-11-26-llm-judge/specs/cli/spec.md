## ADDED Requirements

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
