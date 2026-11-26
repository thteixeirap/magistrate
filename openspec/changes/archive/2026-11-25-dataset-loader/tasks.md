## 1. Contrato e dependências

- [x] 1.1 Adicionar `FieldPath` (pattern de segmentos com `[]` opcional e primeiro segmento `input|expected|metadata`) e `DatasetConfig.refs` (padrão `[]`, sem repetição, `uniqueItems`) em `magistrate_contracts` (D2); testes com config sem `refs`, `input.attachments[]` aceito, `input..fixture`, `fixture`, `id` e ref repetida rejeitados; atualizar o cenário das configs do PRD com `refs`
- [x] 1.2 Subir `magistrate-contracts` para `0.2.0`, rodar `make schemas`, atualizar `schemas/examples/suite-config.v1.chronicle.json` e o exemplo do Chronicle em `docs/PRD.md` §8 com `refs: ["input.fixture"]`; confirmar que os testes de divergência e de exemplos passam
- [x] 1.3 Adicionar `pyyaml>=6.0.4` às dependências do core e `types-PyYAML` ao grupo `dev`, regenerar `uv.lock`, criar o pacote `magistrate/datasets/` vazio com `Issue` e `DatasetError` (`__str__` no formato `arquivo:linha: [id] campo: mensagem`) e testes do formato da mensagem; confirmar que o teste de fronteiras dos contratos continua aceitando só `pydantic`

## 2. Leitura estrita

- [x] 2.1 Implementar `_json.py` (D4): `loads_strict` com rejeição de chave duplicada (nomeando a chave) e de `NaN`/`Infinity`/`-Infinity`; testes de cada regra e de JSON aninhado válido
- [x] 2.2 Implementar `_yaml.py` (D4): `StrictLoader` com resolvers de bool, int e float do YAML 1.2 core, sem timestamp; testes de `yes`/`no`/`on`/`off`/`y`/`n`/`NO` como string, `True`/`FALSE` como bool, `2026-11-25` como string, `0o17` e `1_000`, `.nan`/`.inf` rejeitados
- [x] 2.3 Completar o `StrictLoader`: chave duplicada e chave não string rejeitadas, tags explícitas (`!!binary`, `!!python/object`, `!!str`) rejeitadas, aliases rejeitados, documento múltiplo rejeitado, linha inicial dos itens de nível superior exposta; testes de cada caso com a linha no erro

## 3. Config e dataset

- [x] 3.1 Implementar `config.py`: `load_config(path)` lendo YAML com o `StrictLoader`, exigindo mapa na raiz, validando `SuiteConfig` e convertendo erros do Pydantic em `Issue` com arquivo e caminho do campo; guardar o diretório da config e resolver `dataset.path` com as regras de D6; testes com a config do Chronicle da §8 em `tmp_path`, chamada de outro diretório de trabalho (`monkeypatch.chdir`), `concurency`, raiz lista, arquivo ausente e `dataset.path` que escapa do diretório
- [x] 3.2 Implementar `reader.py` para JSONL: seleção pela extensão (`.jsonl`, `.yaml`, `.yml`, erro listando as três), UTF-8 com BOM tolerado, linhas em branco ignoradas, um item por linha com o número da linha; testes de três casos com linha em branco final, BOM, extensão `.csv`, arquivo inexistente e dataset só com linhas em branco
- [x] 3.3 Estender `reader.py` para YAML: raiz deve ser lista, item N com a linha inicial; testes com os mesmos três casos do JSONL (resultado igual), raiz mapa com `cases`, lista vazia
- [x] 3.4 Validar cada item em `Case`, acumulando issues (JSON malformado, campo desconhecido, `id` inválido) com linha/item, `id` quando legível e caminho do campo; detectar `id` repetido com todas as localizações; testes dos cenários "Campo com erro de digitação", "Vários erros", "Id repetido" e "Erro no YAML" da spec

## 4. Referências e hash

- [x] 4.1 Implementar `refs.py`: extração dos valores de um `FieldPath` num caso (segmentos, `[]`, ausente/nulo ignorado, não string é erro) como função pura; testes com Hypothesis sobre objetos JSON gerados (todo valor extraído existe no caso no caminho declarado) e testes unitários de `input.fixture`, `input.attachments[]`, campo ausente, nulo e `42`
- [x] 4.2 Resolver as referências com as regras de D6 (absoluto rejeitado, `resolve(strict=True)`, dentro do diretório da config, link simbólico para fora rejeitado, caminho POSIX normalizado) e acumular issues com a localização do caso; testes de fixture existente, inexistente, `../segredos/chave.pem`, `/etc/passwd`, link simbólico que escapa e `fixtures/./x` igual a `fixtures/x`
- [x] 4.3 Implementar `hashing.py` (D3, D5): `canonical_json`, digest de arquivo em streaming, digest de diretório com ignorados, links pelo destino e diretórios vazios ausentes; testes unitários de cada regra (permissão, `__pycache__`, `.pytest_cache`, `*.pyc`, `.DS_Store`, diretório vazio, link, renomear arquivo muda o digest)
- [x] 4.4 Implementar `dataset_hash` (casos ordenados por id, referências únicas ordenadas) e o teste de hash conhecido: um dataset de referência commitado em `tests/datasets/data/reference/` com um fixture, e o valor `sha256:` gravado no teste com um comentário apontando a ADR-0003
- [x] 4.5 Propriedades com Hypothesis sobre `dataset_hash`: invariância a ordem de casos, ordem de chaves, formato (JSONL vs YAML gerados dos mesmos casos), indentação, nome do arquivo e cópia da árvore para outro `tmp_path`; sensibilidade a mudança de um valor de um caso, caso adicionado/removido, um byte de um arquivo referenciado e arquivo adicionado/renomeado num diretório referenciado

## 5. API e CLI

- [x] 5.1 Implementar `load_suite(config_path)` e os dataclasses imutáveis `Suite`, `Dataset` e `ResolvedRef` (D7), reexportados em `magistrate.datasets`; referências só resolvidas quando todos os casos são válidos; testes do cenário "Resultado completo", da imutabilidade e de que os casos preservam a ordem do arquivo e o caminho original em `input.fixture`
- [x] 5.2 Adicionar o sub-Typer `dataset` com `validate [--config PATH] [--json]` (D8): saída humana com suíte, caminho, casos, referências e hash; `--json` só com o objeto; `DatasetError` em código 1 com um issue por linha no stderr e sem traceback; testes com `CliRunner` dos quatro cenários da spec da CLI e de que o hash com e sem `--json` é o mesmo

## 6. Documentação e fechamento

- [x] 6.1 Escrever `docs/adr/0003-dataset-hash.md` (D3, D5: o que entra no hash, canonicalização, ordem, ignorados, links, alternativas JCS e Merkle do git, consequência para a ordem do `run.json` na change 7, recomendação de `.gitattributes` para fixtures) e adicioná-la ao índice em `docs/adr/README.md`
- [x] 6.2 Atualizar o `README.md` com a seção de datasets (formatos, regras do YAML estrito, `dataset.refs`, `magistrate dataset validate`); rodar `make check` completo e confirmar cobertura ≥ 85%
- [x] 6.3 Criar a tag `contracts-v0.2.0` no commit que contém a versão 0.2.0 dos contratos
