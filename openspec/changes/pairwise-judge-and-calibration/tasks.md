## 1. Contrato `CalibrationSet`

- [x] 1.1 `magistrate_contracts/calibration.py` com `CalibrationSet` e `CalibrationItem` (campos desconhecidos são erro, `id` único só no modelo e descrito no schema), exportados no `__init__`; testes de validação (conjunto mínimo, id repetido, label 3.5, campo desconhecido)
- [x] 1.2 Exportar `calibration-set.v1.schema.json` (`$id` `urn:magistrate:schema:calibration-set:v1`), exemplos válidos e inválidos em `schemas/examples/`, `make schemas`; testes de modelo vs schema passando
- [x] 1.3 `magistrate-contracts` 0.8.0 → 0.9.0 (pyproject, lock, testes que fixam a versão) e entrada no CHANGELOG/documento de contratos, se houver

## 2. Métricas de tool calling (MET-05)

- [x] 2.1 `metrics/builtin/tools.py`: leitura das chamadas (`tool_key`, `args_key`, objeto/lista/null/forma inválida) com testes
- [x] 2.2 `builtin.tool_name` (`order: strict|any`) e `builtin.tool_args` (`args_match: exact|subset`), binárias; testes dos cenários do spec, incluindo caso sem `expected` e `expected` malformado
- [x] 2.3 `builtin.tool_steps` (ordinal, `lower_is_better`); registro das três em `BUILTINS`; teste da listagem `magistrate metrics list`
- [x] 2.4 Usar `builtin.tool_name` e `builtin.tool_args` na config `examples/simple-agent/magistrate.judge.yaml` (sem quebrar a demo do juiz) e documentar em `docs/metrics.md`

## 3. Juiz pareado (JDG-05)

- [x] 3.1 `judge/pairwise.py`: prompt pareado (`PAIRWISE_PROMPT_VERSION`, blocos `<output_a>`/`<output_b>` delimitados e escapados, só `criteria` da rubrica), schema `{winner, rationale}` e `parse_pairwise_verdict` (`InvalidJudgeResponse`); teste de hash fixado e de instrução embutida tratada como dado
- [x] 3.2 `FakeClient` responde ao formato pareado (vencedor derivado do hash quando o schema pede `winner`); testes
- [x] 3.3 Resolver a métrica de juiz da config pelo nome (erro para nome inexistente ou de outro `kind`, listando as métricas `builtin.judge`) reusando `JudgeMetric.build` para cliente, rubrica e validações de modo/chave/gravações
- [x] 3.4 Comparação: checar suíte e `dataset_hash` das duas runs e da config; casar pares (caso, repetição); pular infra error e caso sem `expected` quando a rubrica pede; duas chamadas por par com troca de posição; preferência, consistência e erro por par
- [x] 3.5 Agregação: vitórias/empates/derrotas, consistência, preferência média por caso com `bca_mean_interval` (confiança, reamostras e semente da config), veredito; modelo pydantic do resultado com provider, modelo, modo, hash da rubrica, versão do template e `run_id`s; testes com cliente roteirizado (head sempre melhor → `improved`; sempre `A` → consistência 0, `inconclusive`; reprodutível)

## 4. Calibração (JDG-06)

- [x] 4.1 `judge/calibration.py` puro: kappa ponderado quadrático, kappa sem pesos, concordância exata e matriz de confusão sobre todas as notas da escala; Spearman via SciPy; medidas indefinidas nulas; testes contra valores calculados à mão (incluindo o cenário "Valor conhecido") e propriedade com Hypothesis (kappa = 1 quando iguais, simetria)
- [x] 4.2 Carregar o `CalibrationSet` (YAML ou JSON), checar labels na escala e `expected` quando a rubrica pede, erros com o item; transformar itens em `Sample` e pontuar com o `JudgeScorer` existente; teste de hash igual ao de um par da run
- [x] 4.3 Resultado: medidas, itens com nota/justificativa/erro, identificação do juiz, limiar e `passed` (falha com kappa nulo, abaixo do limiar ou item sem nota); testes

## 5. CLI `magistrate judge`

- [x] 5.1 `cli_judge.py` com o grupo `judge` e `pairwise <base> <head> --metric [-c] [--judge-mode] [--json] [--out]`; resumo legível e JSON; códigos 0/1/2 conforme o spec; testes com `CliRunner` em modo `fake`
- [x] 5.2 `calibrate --metric --labels [-c] [--judge-mode] [--min-kappa] [--json]`; códigos 0/1/2; testes (passa, `--min-kappa 1` falha, arquivo inválido sem chamar o juiz, `--min-kappa 1.5` erro de uso)

## 6. Demo e meta da §11

- [ ] 6.1 `SIMPLE_AGENT_DEGRADE=args` no `simple_agent` (erra o `order_id` em parte dos reembolsos, determinístico); teste
- [ ] 6.2 `examples/simple-agent/calibration/tool-choice.yaml` com ≥ 36 itens rotulados à mão cobrindo as âncoras 1, 3 e 5 e alguns 2 e 4, marcado como rótulos de demonstração
- [ ] 6.3 `scripts/record_judge.py` grava também as respostas de calibração e pareadas (base vs head degradada) com o `ScriptedDemoProvider`; `make judge-demo` regenera tudo de forma determinística
- [ ] 6.4 Testes da verificação padrão com a rede bloqueada: calibração da demo em `replay` com kappa ponderado ≥ 0,6 e nenhum item sem nota; pareada da demo em `replay` sem erro de par

## 7. Documentação

- [ ] 7.1 ADR-0016 (juiz pareado e calibração: D1, D4, D5, D6, D7) e índice de ADRs
- [ ] 7.2 `docs/judge.md` (pareada, calibração, formato do `CalibrationSet`, aviso de rótulos de demonstração), `docs/metrics.md`, README (comandos novos) e `examples/simple-agent/README.md`
- [ ] 7.3 `make check` verde
