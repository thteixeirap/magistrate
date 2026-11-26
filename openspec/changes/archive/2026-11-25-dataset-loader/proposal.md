## Why

O runner (change 3) precisa de casos validados para mandar ao target, e todo `run.json` precisa de um `dataset_hash` que diga exatamente qual versão do dataset gerou aquele resultado: sem isso, comparar uma baseline com um PR não tem significado, porque não se sabe se os dois rodaram sobre os mesmos casos. Hoje os contratos validam um caso já parseado, mas nada lê `magistrate.yaml`, JSONL ou YAML do disco, e nada calcula o hash. No caso do Chronicle, os casos apontam para fixtures (`input.fixture: fixtures/fizzbuzz-py`): se um fixture muda e o hash não, uma regressão causada pelo fixture aparece como regressão do prompt.

Implementa a change 2 do roadmap (`docs/PRD.md` §12): os requisitos DS-01, DS-02, DS-03 e DS-04 da §5.2, a etapa "Loader" da arquitetura (§6) e o campo `dataset_hash` do `run.json` (§8). Fecha também o que a `contracts-v1` deixou explicitamente para esta change: ler o YAML da config e resolver `dataset.path`.

## What Changes

- **Leitura da config da suíte:** `magistrate.yaml` lido do disco e validado como `SuiteConfig`, com `dataset.path` resolvido em relação ao diretório da config.
- **Leitura do dataset (DS-01, DS-02):** JSONL (um caso por linha) ou YAML (lista de casos), escolhido pela extensão; cada caso validado pelo contrato `Case`; `id` único no dataset; dataset vazio é erro. Todos os erros de um arquivo são reportados de uma vez, com a localização (linha no JSONL, posição do item no YAML) e o campo.
- **Leitura estrita e previsível:** chaves duplicadas, `NaN`/`Infinity` e valores que não são JSON (datas do YAML, tags arbitrárias) são rejeitados; no YAML, `yes`/`no`/`on`/`off` continuam strings, e só `true`/`false` são booleanos.
- **Referências a arquivos externos (DS-04):** a config declara em `dataset.refs` quais campos dos casos são caminhos (ex.: `input.fixture`). O loader resolve cada um em relação ao diretório da config, exige que o arquivo ou diretório exista e fique dentro desse diretório, e inclui o conteúdo no hash. Diretórios entram por inteiro, ignorando artefatos gerados (`__pycache__`, `.pytest_cache`, `.git` e afins).
- **`dataset_hash` (DS-03):** SHA-256 no formato `sha256:<hex>` do conteúdo semântico dos casos mais o conteúdo dos arquivos referenciados. O hash não muda com formatação, ordem de chaves, ordem dos casos, formato (JSONL ou YAML com os mesmos casos) ou local do checkout; muda com qualquer mudança em um caso ou em um byte de arquivo referenciado. O algoritmo é versionado e travado por um teste com hash conhecido.
- **API do core** para as próximas changes: carregar a suíte e obter casos, hash e referências resolvidas.
- **CLI:** `magistrate dataset validate [--config PATH]` valida a config e o dataset e imprime o número de casos e o `dataset_hash`; termina com código 1 quando há erros.
- **Contrato:** `DatasetConfig` ganha o campo opcional `refs` (lista de caminhos de campo). Mudança compatível: `schema_version` continua `1`, `magistrate-contracts` vai para `0.2.0`, tag `contracts-v0.2.0`.
- **ADR-0003:** algoritmo do `dataset_hash` (o que entra, canonicalização, o que é ignorado), porque o valor é público, fica gravado em todo `run.json` e vai ser chave de cache (RUN-09).

## Capabilities

### New Capabilities
- `datasets`: leitura da config da suíte e do dataset (JSONL e YAML), validação dos casos, resolução das referências a arquivos e o cálculo do `dataset_hash`.

### Modified Capabilities
- `contracts`: a config da suíte passa a aceitar `dataset.refs`, a lista de campos dos casos que são caminhos para arquivos externos.
- `cli`: novo subcomando `magistrate dataset validate`.

## Fora de escopo

- Filtro por tag e amostragem (DS-06, `dataset.sample`): o campo já existe no contrato e continua sendo só validado; aplicar é da change 13. O hash é sempre do dataset inteiro.
- Versionamento com DVC e `magistrate dataset add|push|pull|diff` (DS-05, change 13).
- Importar execuções externas como casos (DS-07, change 18).
- `config_hash`: depende da config "resolvida" (interpolação de variáveis de ambiente, change 3) e é gravado junto com o `run.json` (change 7).
- `target_version` (hash de prompts e tools monitorados).
- Executar targets ou passar os arquivos referenciados ao target: o caso chega ao target como está no dataset (o caminho continua sendo uma string), e o target é quem abre o fixture.
- Respeitar `.gitignore` ao percorrer diretórios referenciados: a lista de ignorados é fixa na v1 do algoritmo.
- Datasets remotos (S3, HTTP) e datasets maiores que a memória (streaming).

## Integração com o Chronicle

Afeta a integração: implementa DS-01 (YAML, o formato de `evals/datasets/*.yaml`) e DS-04 (fixtures por caminho relativo dentro do hash), ambos marcados **[C]**. A config de referência do Chronicle passa a declarar `dataset.refs: ["input.fixture"]`, e o `dataset_hash` de uma run do Chronicle muda quando qualquer arquivo de um fixture muda, mas não quando o desenvolvedor roda os testes do fixture localmente e gera `__pycache__`. O Chronicle não precisa mudar nada: o formato do caso é o mesmo, e o campo novo vive no `magistrate.yaml`. Quem fixar `contracts-v0.1.0` continua funcionando; só quem quiser validar uma config com `refs` precisa de `contracts-v0.2.0`.

## Impact

- **Código novo:** `packages/core/src/magistrate/datasets/` (leitura de config, JSONL, YAML, referências, hash, erros), subcomando `dataset` em `cli.py`, testes em `tests/datasets/` com fixtures em disco e propriedades com Hypothesis.
- **Alterado:** `packages/contracts/src/magistrate_contracts/config.py` (`DatasetConfig.refs`), `schemas/suite-config.v1.schema.json` e o exemplo do Chronicle em `schemas/examples/`, versão de `magistrate-contracts` (0.2.0), `docs/PRD.md` §8 (exemplo do Chronicle com `refs`).
- **Dependências:** runtime do core: `pyyaml`. Dev: `types-PyYAML`. Os contratos continuam só com `pydantic`.
- **Documentação:** `docs/adr/0003-dataset-hash.md`, `README.md` (seção sobre datasets e `magistrate dataset validate`).
