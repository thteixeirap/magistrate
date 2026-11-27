## Why

Até a change 5, o Magistrate executa a suíte e mede cada caso, mas não sabe dizer se a run do PR é melhor ou pior que a da `main`: a média sozinha não separa uma regressão real do ruído do agente e do juiz. A comparação estatística é o produto (§1, "com significância estatística"), e ela precisa funcionar com os datasets pequenos do Chronicle (§7.1.1). Sem ela não há gate no PR (changes 7 e 8), e a v0.2 só começa com as metas de calibração da §11 passando.

Implementa a change 6 do roadmap (`docs/PRD.md` §12): os requisitos STA-01 a STA-06 e STA-09 da §5.6, com as decisões D3, D4 e D5 da §14 e as metas de calibração da §11. Critério de pronto: calibração por simulação em n=30 e n=200 passando as metas da §11; ADR do método.

## What Changes

- **Módulo `magistrate.stats` (puro, sem I/O, §6):** recebe arrays e devolve números. NumPy e SciPy entram como dependências do core (stack da §6.1).
- **IC da média por métrica (STA-01):** cada `aggregates[métrica]` do `run.json` passa a ter `ci` no nível de `stats.confidence`: Wilson para métrica binária com casos 0/1, BCa bootstrap sobre os casos para o resto.
- **Comparação pareada por caso (STA-02, STA-03):** binária → McNemar exato com IC de Newcombe para a diferença pareada; contínua e ordinal (e binária com repetições que discordam) → bootstrap BCa pareado que reamostra casos, nunca execuções. Casos presentes em só uma run ficam fora do pareamento e são contados.
- **Veredito (STA-04):** `improved`, `regressed` ou `inconclusive`, pela direção da métrica. `regressed` só com o IC inteiro do lado ruim e o efeito pontual ≥ `min_effect`; na binária, o McNemar também precisa rejeitar no mesmo nível.
- **MDE e n necessário (STA-05):** toda comparação reporta o efeito mínimo detectável com 80% de poder para o n atual, e o n necessário para detectar `min_effect`. Binária: poder exato do McNemar; contínua: aproximação t pareada.
- **Seed fixa (STA-06):** toda reamostragem usa `stats.seed`; sem seed na config, usa 0. Mesma entrada, mesmo resultado, byte a byte.
- **Calibração do gate (STA-09):** teste automatizado por simulação, em n=30 e n=200: falso positivo em A vs A, poder em regressão de 5 pp, e a consistência do MDE em n=30 (nunca `improved` numa regressão).
- **CLI `magistrate compare <base> <head>` (UC-2, §9):** aceita o caminho de um `run.json`, o seu diretório ou um `run_id` em `.magistrate/runs/`; usa a seção `stats` de `--config` (ou os padrões); imprime uma tabela por métrica (base, head, delta, IC, n, veredito, MDE, método) e, com `--json`, um único objeto JSON. Código 0 sempre que a comparação sai; o gate (falhar o check) é da change 8.
- **ADR-0007:** método estatístico do gate e cenários da calibração.
- **Contratos:** nenhum contrato muda. `Aggregate.ci` e `StatsConfig` já existem; `magistrate-contracts` fica em 0.5.0, sem tag nova.

## Capabilities

### New Capabilities
- `stats`: IC da média, comparação pareada (McNemar/Newcombe e BCa por cluster), veredito, MDE e n necessário, seed fixa e calibração por simulação.

### Modified Capabilities
- `metrics`: os agregados por métrica ganham o intervalo de confiança.
- `cli`: novo comando `magistrate compare`.

## Fora de escopo

- Gate que falha o check e comentário no PR (CI-01 a CI-03): change 8. `gate.fail_on` continua só declarado.
- Relatórios Markdown e HTML com a comparação (RPT-02): change 7, que consome o resultado desta change. Um contrato publicado para o resultado da comparação (`comparison.json`) fica para lá.
- Correção para múltiplas comparações com N variantes (STA-07) e `magistrate estimate` (STA-08): change 17.
- Resolver `base`/`head` por commit ou baseline da `main` (CI-04): change 11.
- `min_effect` por métrica: hoje é um só valor, nas unidades de cada métrica; vira issue.
- Ganho de variância do replay híbrido (meta 4 da §11): change 10, que reaproveita o simulador desta change.

## Integração com o Chronicle

Não muda o protocolo do target nem os contratos: quem fixou `contracts-v0.5.0` continua válido. A change entrega o lado Magistrate do EV-4 do Chronicle com STA-02 a STA-05 dimensionados para n pequeno (§7.1.1): McNemar exato em `tests_passed`, BCa pareado em `reviewer_score` e `iterations`, e MDE em todo `inconclusive`. Nenhum requisito [C] é implementado aqui.

## Impact

- **Código novo:** `packages/core/src/magistrate/stats/` (`intervals`, `mcnemar`, `power`, `compare`, `summary`), `packages/core/src/magistrate/compare.py`, `packages/core/src/magistrate/cli_compare.py`; testes em `tests/stats/` e `tests/test_cli_compare.py`.
- **Alterado:** `metrics/aggregate.py` e `runner/artifact.py` (IC nos agregados), `cli.py` (comando `compare`), `packages/core/pyproject.toml` (NumPy e SciPy), `uv.lock`.
- **Documentação:** `docs/adr/0007-paired-comparison-stats.md`, `docs/stats.md`, `docs/adr/README.md`, `README.md`.
