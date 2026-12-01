## ADDED Requirements

### Requirement: Simulação do ganho do replay híbrido
O repositório SHALL ter um teste automatizado e determinístico (sementes fixas) que simula um sistema de 3 componentes encadeados (Planner, Coder, Reviewer), cada chamada de LLM com ruído independente, e uma mudança só no último componente, e compara pela mesma comparação pareada do gate a head rodada em `live` (todos os componentes ao vivo) e em `hybrid` (os componentes anteriores à mudança reaproveitados da base). No mesmo n, o MDE médio em `hybrid` MUST ser pelo menos 2× menor que em `live` (meta da §11), e a taxa de `regressed` em A vs A em `hybrid` MUST ser no máximo 5%. O teste MUST mostrar também que uma mudança no primeiro componente não reduz o MDE, porque tudo diverge desde o início.

#### Scenario: Mudança no Reviewer
- **WHEN** a simulação roda com n=20 e a mudança no último componente
- **THEN** o MDE médio em `hybrid` é no máximo metade do MDE médio em `live`

#### Scenario: A vs A em hybrid
- **WHEN** a simulação roda sem efeito em `hybrid`, com n=20 e n=200
- **THEN** a taxa de `regressed` é no máximo 5%

#### Scenario: Mudança no Planner
- **WHEN** a simulação roda com a mudança no primeiro componente
- **THEN** a razão entre o MDE em `live` e em `hybrid` fica entre 0,9 e 1,1
