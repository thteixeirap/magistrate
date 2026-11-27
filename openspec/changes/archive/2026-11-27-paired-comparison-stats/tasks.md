## 1. Núcleo estatístico

- [x] 1.1 Adicionar NumPy e SciPy ao core (`packages/core/pyproject.toml`, `uv.lock`); teste de fronteira continua garantindo os contratos só com pydantic
- [x] 1.2 `stats/intervals.py`: Wilson e BCa da média com réplicas em blocos; testes com valores publicados (Wilson 8/10), casos degenerados e Hypothesis (o intervalo contém a média; espelhamento ao negar os valores)
- [x] 1.3 `stats/mcnemar.py`: tabela pareada, p-valor exato e intervalo de Newcombe; testes da tabela 36/12/2/0, sem discordantes e Hypothesis (troca base/head nega o intervalo)
- [x] 1.4 `stats/power.py`: poder exato do McNemar, MDE e n necessário binários; MDE e n necessário contínuos; testes de monotonicidade, limites e consistência entre MDE e n necessário
- [x] 1.5 `stats/compare.py`: escolha do método, veredito orientado pela direção, `min_effect`, seed padrão; testes de cada ramo do veredito e de reprodutibilidade
- [x] 1.6 `stats/summary.py`: IC da média por métrica; testes

## 2. Integração com a run

- [x] 2.1 `metrics/aggregate.py` e `runner/artifact.py`: preencher `ci` com `stats` e o tipo de cada métrica; atualizar os testes de agregados e de artefato
- [x] 2.2 `magistrate/compare.py`: pareamento por `case_id`, contagem de casos só num lado, motivos de métricas incomparáveis e notas; testes com `RunArtifact`s montados

## 3. CLI

- [x] 3.1 `cli_compare.py` e registro em `cli.py`: resolução de run (arquivo, diretório, `run_id`), `--config`, tabela e `--json`, códigos de saída; testes de ponta a ponta com o `examples/simple-agent`

## 4. Calibração (STA-09)

- [x] 4.1 Simulador dos cenários de referência em `tests/stats/simulation.py`
- [x] 4.2 `tests/stats/test_calibration.py`: A vs A ≤ 5% em n=30 e n=200 nas duas métricas; 5 pp em n=200 ≥ 95% na contínua; n=30 com regressão do tamanho do MDE ≥ 70% e `improved` ≤ 1%; tempo total abaixo de 30 s

## 5. Documentação

- [x] 5.1 ADR-0007 (método, MDE, seed, cenários e resultados da calibração) e índice das ADRs
- [x] 5.2 `docs/stats.md` (como ler a comparação, `min_effect`, métodos) e `README.md` (`magistrate compare`)
- [x] 5.3 `make check` verde
