## ADDED Requirements

### Requirement: A/B de variantes pela CLI
A CLI SHALL oferecer o comando `magistrate ab <variante> <variante> [<variante>...]`, em que cada variante é `[rotulo=]run`, e `run` é o caminho de um `run.json`, um diretório que o contém ou um `run_id` em `.magistrate/runs/`. O comando MUST comparar as variantes pela spec `ab-testing`, com a seção `stats` da config de `--config` (ou os padrões) e a métrica de decisão de `--metric`. O stdout MUST ter a suíte, as variantes (rótulo, `run_id` e média por métrica) e, por métrica, uma linha por par com delta, intervalo, p-valor bruto, p-valor de Holm, veredito e MDE, seguida da vencedora (ou de "no winner", com a melhor média e as variantes empatadas). Com `--json`, o stdout MUST ser um único objeto JSON com `suite`, `variants`, `stats` (com a seed efetiva), `decision_metric`, `metrics` (cada uma com os seus `pairs`) e `winner`, e nada mais.

O código de saída MUST ser 0 sempre que o resultado é impresso; 1 quando uma run não é encontrada ou é inválida, a config é inválida, as runs são de suítes diferentes, uma run ou um rótulo se repete, ou a métrica de decisão não existe; 2 em erro de uso (menos de duas variantes).

#### Scenario: Três variantes do exemplo
- **WHEN** o desenvolvedor executa `magistrate ab a=<run1> b=<run2> c=<run3>` com três runs da suíte do `examples/simple-agent`
- **THEN** o comando termina com código 0 e mostra, por métrica, os pares `b vs a`, `c vs a` e `c vs b` com p-valor de Holm e veredito

#### Scenario: Saída em JSON
- **WHEN** o desenvolvedor executa o mesmo comando com `--json`
- **THEN** o stdout é um objeto JSON em que cada par tem `base`, `head`, `delta`, `ci`, `p_value`, `p_holm`, `verdict` e `mde`

#### Scenario: Uma variante só
- **WHEN** o desenvolvedor executa `magistrate ab` com uma variante
- **THEN** o comando termina com código 2

### Requirement: Planejamento de tamanho pela CLI
A CLI SHALL oferecer o comando `magistrate estimate <run> [<run>...] --effect <d> [--metric <nome>...] [--power <p>] [--variants <K>] [--config <arquivo>] [--json]`, que planeja pela spec `power-planning` as métricas pedidas (todas as da primeira run, sem `--metric`). Sem `--effect`, o comando MUST usar o `stats.min_effect` da config quando ele é maior que zero e, senão, terminar com erro de uso. O stdout MUST ter, por métrica, a fonte da variância, o n de referência, o poder e o MDE nesse n, o n necessário, a curva de poder e a projeção de custo e duração, com os avisos (limite superior, efeito não detectável). Com `--json`, o stdout MUST ser um único objeto JSON com `suite`, `effect`, `power`, `variants`, `confidence` (o nível efetivo) e `metrics`, e nada mais.

O código de saída MUST ser 0 quando o plano é impresso; 1 quando uma run não é encontrada ou é inválida, a config é inválida, as runs são de suítes diferentes ou uma métrica pedida não existe; 2 em erro de uso (efeito ausente ou não positivo, poder fora de (0, 1), menos de 2 variantes).

#### Scenario: Plano a partir de duas runs
- **WHEN** o desenvolvedor executa `magistrate estimate <base> <head> --effect 0.05`
- **THEN** o comando termina com código 0 e mostra, por métrica, a fonte `paired`, o n necessário e o custo projetado

#### Scenario: Efeito ausente
- **WHEN** o desenvolvedor executa `magistrate estimate <run>` sem `--effect` e sem config com `min_effect` positivo
- **THEN** o comando termina com código 2
