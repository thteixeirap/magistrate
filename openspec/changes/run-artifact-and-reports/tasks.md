## 1. Gravação e leitura do run.json (RPT-01)

- [ ] 1.1 `magistrate/runs.py`: `write_run` (atômica, sem substituir, 0444), `load_run`, `resolve_run`, `RunNotFoundError`; mover o código de `cli_run` e `cli_compare` e adaptar os dois; testes de permissão, não-substituição, arquivo inválido e limpeza do temporário
- [ ] 1.2 Teste de que o valor de uma variável interpolada no target não aparece no `run.json` (suíte shell com `${...}`)

## 2. Modelo de visão

- [ ] 2.1 `report/model.py`: `build_report` com cabeçalho, métricas, comparação opcional, custo e latência, casos (problemas primeiro, limite) e `TraceLink`; testes com runs montadas
- [ ] 2.2 Escape e links: funções de escape de Markdown e HTML e validação do esquema da URL; testes com entradas hostis e Hypothesis (a linha da tabela mantém o número de colunas)

## 3. Renderizadores (RPT-02, RPT-03)

- [ ] 3.1 `report/markdown.py`; testes de cada seção, do limite de casos e do `trace_ref` com e sem `url`
- [ ] 3.2 `report/html.py` standalone; testes de ausência de `<script` e de recurso externo, de todos os casos e do escape

## 4. CLI

- [ ] 4.1 `cli_report.py` e registro em `cli.py`: `--format`, `--base`, `--config`, `--max-cases`, `--out`, códigos de saída; testes de ponta a ponta com o `examples/simple-agent`

## 5. Documentação

- [ ] 5.1 ADR-0008 e índice das ADRs
- [ ] 5.2 `docs/reports.md` e `README.md` (`magistrate report`)
- [ ] 5.3 `make check` verde
