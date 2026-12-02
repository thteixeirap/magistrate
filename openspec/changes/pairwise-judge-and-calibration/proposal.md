## Why

O juiz LLM da change 5 só dá notas pontuais (um output por vez) e ninguém sabe se as notas dele concordam com as de uma pessoa. O PRD §5.4 pede duas coisas que faltam para confiar no juiz: a comparação pareada A vs B com troca de posição (JDG-05), que é o jeito mais estável de um LLM julgar uma mudança, e a medida de concordância com rótulos humanos (JDG-06), que é a meta da §11 ("Cohen's kappa ≥ 0,6 nas rubricas padrão"). O §5.3 pede ainda as métricas de tool calling (MET-05), que hoje só se montam à mão com `exact_match` e `output_path`. É a change 16 do §12 (v0.2), com o critério de pronto "Kappa ≥ 0,6 nas rubricas padrão".

## What Changes

- **JDG-05, pareada:** novo comando `magistrate judge pairwise <base> <head> --metric <nome> [-c config] [--judge-mode ...] [--json] [--out ...]`. Ele reaproveita a rubrica e os parâmetros do juiz de uma métrica `builtin.judge` da config e, para cada caso presente nas duas runs, pergunta ao juiz qual dos dois outputs atende melhor à rubrica (`A`, `B` ou empate). Cada par é julgado **duas vezes, com as posições trocadas**; se as duas respostas se contradizem, o par vira empate e conta como inconsistente. O resultado tem vitórias, empates e derrotas da head, a taxa de consistência entre as posições, a preferência média por caso com IC bootstrap BCa (reuso de `magistrate.stats`) e um veredito (`improved`, `regressed` ou `inconclusive`).
- **JDG-06, calibração:** novo comando `magistrate judge calibrate --metric <nome> --labels <arquivo> [-c config] [--judge-mode ...] [--min-kappa 0.6] [--json]` (PRD §9). O arquivo de rótulos humanos é um contrato novo, `CalibrationSet` (itens com `input`, `output`, `expected` opcional e a nota humana `label`). O comando pede a nota do juiz para cada item e calcula o Cohen's kappa com pesos quadráticos (a medida que vale para a meta), o kappa sem pesos, o Spearman e a matriz de confusão. Termina com código 1 quando o kappa ponderado fica abaixo de `--min-kappa`.
- **MET-05, tool calling:** três métricas embutidas, `builtin.tool_name` (binária: a tool chamada é a esperada), `builtin.tool_args` (binária: tool e argumentos iguais aos esperados, ou contendo os esperados com `args_match: subset`) e `builtin.tool_steps` (ordinal, menor é melhor: quantas chamadas de tool o output tem). Aceitam uma chamada única ou uma lista, com chaves configuráveis (`tool`/`args` por padrão, como no `examples/simple-agent`).
- **Meta da §11:** a rubrica padrão do repositório (`examples/simple-agent/rubrics/tool-choice.yaml`) ganha um conjunto de calibração com rótulos e as gravações do juiz para ele; a verificação padrão roda `magistrate judge calibrate` em `replay`, sem rede, e falha se o kappa ponderado ficar abaixo de 0,6. A demo também ganha gravações pareadas.
- `magistrate-contracts` 0.8.0 → **0.9.0** (minor: contrato novo `CalibrationSet` e o schema `calibration-set.v1.schema.json`).

## Capabilities

### New Capabilities

- `judge-pairwise`: comparação pareada de duas runs por um juiz LLM, com troca de posição, contagem de vitórias, consistência e veredito.
- `judge-calibration`: concordância do juiz com rótulos humanos (kappa ponderado, kappa, Spearman) e a meta de kappa ≥ 0,6.

### Modified Capabilities

- `metrics`: métricas embutidas de tool calling (`builtin.tool_name`, `builtin.tool_args`, `builtin.tool_steps`).
- `contracts`: contrato `CalibrationSet` e o seu JSON Schema na lista de schemas commitados.
- `cli`: comandos `magistrate judge pairwise` e `magistrate judge calibrate`.

## Fora de escopo

- Medir o kappa com um modelo real: exige chave de API e gasto. As gravações da demo vêm do provider roteirizado (como as da change 5), e os rótulos do exemplo são de demonstração; a calibração real em `live`, com rótulos de pessoas, fica como follow-up.
- Juiz pareado como métrica dentro do `magistrate run` (contra a baseline, no gate do PR) e no comentário do PR: aqui ele é um comando avulso sobre duas runs gravadas.
- Pareada com N variantes (torneio, Bradley-Terry): change 17 trata de A/B com N variantes.
- Calibrar o juiz pareado contra preferências humanas (só o pontual é calibrado).
- Biblioteca de rubricas padrão além da do exemplo e o `magistrate init`.
- Tool calling a partir da trajetória do Chronicle (`trace_ref`): change 18 (RSC-03).

## Integração com o Chronicle

Nenhum requisito marcado [C] muda. O Chronicle pode usar as métricas de tool calling se o seu output trouxer as chamadas, e o `CalibrationSet` é público em `magistrate-contracts` para o Chronicle versionar rótulos do Reviewer; nada muda no protocolo do target. A tag `contracts-v0.9.0` sai no fim da change.

## Impact

- `packages/contracts`: `calibration.py` (`CalibrationSet`, `CalibrationItem`), exportação de schema, versão 0.9.0; `schemas/calibration-set.v1.schema.json`.
- `packages/core`: `magistrate/judge/pairwise.py` (prompt, veredito e agregação pareada), `magistrate/judge/calibration.py` (kappa e Spearman, puros), `magistrate/metrics/builtin/tools.py`, `magistrate/cli_judge.py` e o registro no `cli.py`; o `FakeClient` responde também ao formato pareado.
- `examples/simple-agent`: `calibration/tool-choice.yaml`, gravações regeneradas por `scripts/record_judge.py` (calibração e pareada).
- Testes em `tests/judge/` e `tests/metrics/`, sem LLM real nem rede.
- Docs: `docs/judge.md`, `docs/metrics.md`, ADR-0016 (juiz pareado e calibração), README.
