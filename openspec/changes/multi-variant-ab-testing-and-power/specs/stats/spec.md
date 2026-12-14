## ADDED Requirements

### Requirement: Teste de aleatorização pareado
O sistema SHALL oferecer um teste de aleatorização bilateral por troca de sinal para a média das diferenças pareadas por caso: com B = `stats.resamples` trocas de sinal aleatórias e a seed `stats.seed` (ou 0), o p-valor MUST ser `(1 + c) / (B + 1)`, em que `c` conta as trocas cuja média, em valor absoluto, é pelo menos a média observada em valor absoluto. Com todas as diferenças nulas, o p-valor MUST ser 1. O p-valor MUST ser reprodutível com a mesma seed e MUST ter taxa de rejeição no nível `α` de no máximo `α` sob diferenças simétricas em torno de zero. A comparação de duas runs (`compare`) MUST continuar sem p-valor no bootstrap e com os mesmos intervalos, MDEs e vereditos.

#### Scenario: Sem diferença
- **WHEN** base e head têm os mesmos valores em todos os casos
- **THEN** o p-valor é 1

#### Scenario: Diferença clara
- **WHEN** as 30 diferenças pareadas são todas positivas
- **THEN** o p-valor é menor que 0,001

#### Scenario: Reprodutível
- **WHEN** o teste roda duas vezes sobre as mesmas diferenças com a mesma seed
- **THEN** o p-valor é o mesmo

#### Scenario: Válido em A/A
- **WHEN** uma simulação com seed fixa aplica o teste, 1000 vezes, a 30 diferenças A/A da métrica contínua de referência da ADR-0007
- **THEN** a fração com p-valor menor que 0,05 é no máximo 0,05 mais duas vezes o erro de Monte Carlo (√(0,05 × 0,95 / 1000))
