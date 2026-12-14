## ADDED Requirements

### Requirement: P-valor da comparação por bootstrap
A comparação pareada por bootstrap SHALL reportar um p-valor bilateral definido pela inversão do próprio intervalo BCa: o menor `α` em que o intervalo de nível `1 - α`, calculado com as mesmas réplicas, exclui o zero; 1 quando nenhum nível o exclui. Com todas as diferenças iguais, o p-valor MUST ser o do teste do sinal exato (`min(1, 2 × 0,5^n)` com diferença não nula, 1 com diferença nula). O p-valor MUST ser menor que `1 - confidence` quando o intervalo nesse nível exclui o zero e maior ou igual quando o inclui (salvo uma tolerância numérica de 1e-6), e os vereditos da comparação MUST continuar os mesmos de antes.

#### Scenario: Coerência com o intervalo
- **WHEN** uma métrica contínua é comparada com `confidence` 0,95 e o intervalo exclui o zero
- **THEN** o p-valor é menor que 0,05

#### Scenario: Sem diferença
- **WHEN** base e head têm os mesmos valores em todos os casos
- **THEN** o p-valor é 1

#### Scenario: Reprodutível
- **WHEN** as mesmas runs são comparadas duas vezes com a mesma seed
- **THEN** o p-valor é o mesmo
