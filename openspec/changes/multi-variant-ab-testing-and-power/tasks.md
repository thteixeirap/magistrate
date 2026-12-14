## 1. Estatística pura

- [x] 1.1 `stats/power.py`: parâmetro `power` (padrão `POWER`) em `binary_mde`, `binary_power`, `binary_required_n`, `continuous_mde`, `continuous_required_n`; nova `continuous_power(n, effect, sd, confidence)` pela inversão da aproximação t (D7); testes: valores atuais inalterados com o padrão, `continuous_power(n=required_n) >= power`, `continuous_power` no MDE ≈ `power`, poder maior pede n maior
- [x] 1.2 `stats/multiple.py`: `holm_adjust` e `holm_levels` (empates na ordem de entrada, monotonicidade, `min(1, ·)`); testes com o cenário 0,01/0,04/0,03 → 0,03/0,06/0,06, m=1 identidade, lista vazia, propriedade com Hypothesis (ajustado ≥ bruto, ≤ 1, ordem preservada)
- [x] 1.3 `stats/intervals.py` + `stats/compare.py`: p-valor do bootstrap por inversão do BCa com as mesmas réplicas (D4), sem sortear de novo; diferenças constantes → teste do sinal; `MetricComparison.p_value` preenchido no bootstrap; testes dos cenários do delta `stats` (coerência com o IC em vários níveis, sem diferença → 1, reprodutível) e verificação de que IC, MDE e veredito não mudaram (testes e calibração existentes passando sem alteração)

## 2. A/B com N variantes (STA-07)

- [x] 2.1 `compare.py`: extrair a validação de comparabilidade e os valores pareados de `_compare_metric` para uma função reusável, sem mudar a saída do `compare` (testes existentes verdes)
- [x] 2.2 `ab.py`: modelo das variantes (rótulo, run), validações (≥ 2, mesma suíte, run repetida, rótulo repetido, aviso de `dataset_hash` diferente), pares (i, j) com i base e j head; testes
- [x] 2.3 `ab.py`: por métrica, p-valores brutos, Holm, recomparação no nível do passo e veredito corrigido (D3); pares não comparáveis fora da família; teste de que com 2 variantes delta/IC/MDE/veredito são os do `compare_runs`; teste do cenário "Métrica só em algumas variantes"
- [x] 2.4 `ab.py`: métrica de decisão (padrão: primeira crítica, senão primeira; erro se inexistente), vencedora e empate técnico (D5); testes dos cenários "Uma variante melhor que todas" e "Empate técnico" com runs construídas em `tests/stats/runs.py`
- [x] 2.5 Simulação em `tests/stats/`: 300 A/A/A em n=30 na métrica contínua de referência (reuso de `tests/stats/simulation.py`, seed fixa, 2000 réplicas), erro de família ≤ 5%; registrar a taxa observada para a ADR

## 3. Planejamento (STA-08)

- [x] 3.1 `estimate.py`: fontes de variância `paired`, `repetitions` e `unpaired_bound` (D6) por métrica, com o motivo quando não dá para estimar; testes dos três cenários do spec `power-planning` com valores calculados à mão
- [x] 3.2 `estimate.py`: n necessário, poder e MDE no n de referência, curva de poder, efeito não detectável, nível com `variants` (D8); testes ("Plano contínuo", "Mais variantes pedem mais casos", MDE do plano = MDE do `compare` com poder 0,8)
- [x] 3.3 `estimate.py`: projeção de custo e duração (D9); teste do cenário "Projeção linear" e da projeção nula
- [x] 3.4 Simulação: no n planejado para a métrica contínua de referência com `d` = 0,05, ≥ 70% de `regressed` (seed fixa); registrar a taxa para a ADR

## 4. CLI

- [x] 4.1 `cli_ab.py` e registro `ab` no `cli.py`: parsing `[rotulo=]run` (D1), `--metric`, `-c`, `--json`; tabela e JSON do spec; códigos 0/1/2; testes com `CliRunner` sobre runs gravadas em `tmp_path` (três variantes, JSON, uma variante → 2, suítes diferentes → 1, rótulo repetido → 1, métrica de decisão inexistente → 1)
- [x] 4.2 `cli_estimate.py` e registro `estimate`: `--effect` (ou `min_effect` da config), `--metric` repetível, `--power`, `--variants`, `-c`, `--json`; códigos 0/1/2; testes com `CliRunner` (duas runs → `paired`, sem efeito → 2, poder fora de (0,1) → 2, métrica inexistente → 1)
- [x] 4.3 Atualizar o snapshot/testes do `compare --json` para o `p_value` do bootstrap, se algum fixar o valor nulo

## 5. Documentação

- [x] 5.1 ADR-0017 (Holm por métrica, veredito no passo, p-valor por inversão do BCa, fontes de variância, resultados das simulações) e índice em `docs/adr/README.md`
- [x] 5.2 `docs/stats.md`: seções "A/B com N variantes" e "Planejando o tamanho do dataset", com exemplos de saída e o `--json`; PRD §9 (linha do `ab`, `estimate` citando STA-08); README (comandos novos)
- [x] 5.3 `make check` verde

## 6. P-valor por aleatorização (revisão do D4 após a simulação)

- [x] 6.1 Reverter o p-valor por inversão do BCa: `stats/intervals.py`, `stats/compare.py` e o snapshot `tests/api/contract/compare.json` voltam ao estado da `main` (o `compare` sem p-valor no bootstrap); remover os testes desse p-valor
- [x] 6.2 `stats/randomization.py`: `sign_flip_p_value(differences, *, resamples, rng)` em blocos de memória limitada; testes dos cenários do delta `stats` (sem diferença → 1, todas positivas → < 0,001, reprodutível, válido em A/A com 1000 simulações e a tolerância de Monte Carlo)
- [x] 6.3 `ab.py`: p-valor bruto do bootstrap = aleatorização sobre as diferenças pareadas (seed da config); McNemar inalterado; ajustar o teste "duas variantes = compare" ao novo cenário (mesmo delta/IC/MDE, veredito igual ou `inconclusive`)
- [x] 6.4 Simulação A/A/A com 1000 simulações em n=30: erro de família ≤ 0,05 + 2·√(0,05·0,95/1000) e < metade do sem correção; atualizar a ADR-0017, o `docs/stats.md` e a nota do design com as taxas observadas
- [x] 6.5 `make check` verde
