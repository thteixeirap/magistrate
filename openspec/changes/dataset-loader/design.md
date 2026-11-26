## Context

Ver `proposal.md` (Why). O estado de partida:

- `magistrate-contracts` 0.1.0 tem `Case` (estrito, `extra="forbid"`) e `SuiteConfig` com `DatasetConfig(path, sample)`. Os contratos só validam dados já parseados e não leem arquivos (design da `contracts-v1`, D1); o pacote só depende de `pydantic` (ADR-0001), e assim continua.
- `RunArtifact.dataset_hash` já existe com o formato `sha256:<64 hex>`; quem calcula é o core.
- O core (`magistrate`) só tem a CLI com `--help` e `--version`. Não há nenhum módulo de domínio ainda: este é o primeiro, e a sua forma vira referência para o runner.
- O dataset do Chronicle (`evals/datasets/*.yaml`) aponta fixtures por `input.fixture: fixtures/<nome>`, um diretório relativo à raiz do repositório do Chronicle, onde o `magistrate.yaml` vai viver.
- PyYAML já está no `uv.lock` (transitiva do pre-commit), mas não é dependência declarada de nenhum pacote.

## Goals / Non-Goals

**Goals:**

- Um único ponto de entrada (`load_suite`) que as changes 3 a 7 usam para obter config, casos, hash e referências.
- Um `dataset_hash` que só muda quando muda o que o target e os scorers veem, travado por um teste com valor conhecido.
- Erros que um curador de dados consegue corrigir sem ler código: todos de uma vez, com arquivo, linha e campo.

**Non-Goals:**

- Performance com datasets enormes: tudo é lido em memória. O PRD fala em centenas de casos (§8, `n: 200`) e o Chronicle em dezenas.
- Um parser YAML próprio ou YAML 1.2 completo: o objetivo é que o subconjunto aceito seja inequívoco, não que todo YAML válido seja aceito.

## Decisions

### D1. Referências declaradas na config, não marcadas no caso

`dataset.refs: ["input.fixture"]` no `magistrate.yaml` diz quais campos são caminhos.

Alternativas:

- **Marcador no valor** (`{"$file": "fixtures/x"}`): muda o `input` que o target recebe, e o Chronicle teria de entender o marcador. Viola "o caso chega ao target como está".
- **Campo novo no `Case`** (`files: [...]`): duplica o caminho (no `input` e em `files`), e os dois podem divergir; obriga todos os casos a repetir a declaração.
- **Detectar strings que parecem caminhos**: mágico e instável; `"input": {"message": "veja docs/a.md"}` viraria referência.

A config é o lugar certo porque a pergunta "este campo é um arquivo?" é da suíte, não de cada caso, e o Chronicle já vai escrever um `magistrate.yaml` próprio.

Sintaxe: segmentos separados por `.`, cada um opcionalmente com `[]` para percorrer uma lista. O primeiro segmento é restrito a `input`, `expected` ou `metadata`, porque `id` e `tags` nunca são caminhos e um erro de digitação ali (`fixture` sem `input.`) deve falhar na validação da config, e não silenciosamente em todo caso. Sem índices numéricos nem curingas de chave na v1: nenhum caso de uso pede isso, e é fácil adicionar depois (versão menor). Campo ausente ou nulo é ignorado, porque casos de um mesmo dataset podem ou não ter fixture.

### D2. Contrato alterado: `DatasetConfig.refs` (schema_version 1, contracts 0.2.0)

| Contrato | Mudança | `schema_version` | Pacote |
|---|---|---|---|
| `SuiteConfig` (`DatasetConfig`) | campo opcional `refs: list[FieldPath]`, padrão `[]`, sem repetição | continua `1` | `0.1.0` → `0.2.0` |

Pela ADR-0002, campo opcional novo é versão menor. Nenhum outro contrato muda; `Case`, `CaseRequest`, `CaseOutcome` e `RunArtifact` ficam como estão. `FieldPath` é um tipo anotado com `pattern` (expressável em JSON Schema), e a unicidade usa o mesmo `AfterValidator` + `uniqueItems` de `Tags`. Regenerar `schemas/suite-config.v1.schema.json` e atualizar `schemas/examples/suite-config.v1.chronicle.json` com `refs`. Uma config com `refs` lida por um Magistrate com contracts 0.1.0 falha com "campo desconhecido": é o comportamento desejado para formatos escritos por pessoas (ADR-0002).

### D3. Algoritmo do `dataset_hash` v1

O hash é SHA-256 sobre um documento canônico, não sobre os bytes do arquivo:

```text
"magistrate-dataset-hash:v1\n"
+ para cada caso, em ordem de id (comparação por code point):
    canonical_json(case.model_dump(mode="json")) + "\n"
+ "refs\n"
+ para cada referência única (caminho relativo POSIX), em ordem:
    caminho + "\0" + digest_da_referência + "\n"
```

- `canonical_json`: `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)` codificado em UTF-8. Usa o dump do modelo, então os padrões (`tags: []`, `metadata: {}`, `expected: null`, `schema_version: 1`) entram explicitamente: omitir `tags` ou escrever `tags: []` dá o mesmo hash, que é o certo, porque o caso é o mesmo.
- Números: o dump do Pydantic preserva `int` e `float` (`1` e `1.0` são diferentes, como para o target); `json.dumps` serializa floats com `repr`, que é determinístico e o mais curto que faz round trip desde o Python 3.1.
- **Ordem por id**, não do arquivo: reordenar casos não muda o que é avaliado, e o hash não deve mudar (spec). O `Dataset` continua expondo os casos na ordem do arquivo; quem precisa de determinismo (o `run.json`, change 7) ordena por `case_id`.
- **Referências deduplicadas por caminho**: dez casos sobre o mesmo fixture fazem o fixture entrar uma vez. Qual campo de qual caso aponta para ele já está no JSON canônico dos casos.
- **Digest de um arquivo**: `sha256(b"file\0" + conteúdo)`. **Digest de um diretório**: `sha256(b"tree\0" + linhas)`, com as linhas `tipo\0caminho_relativo_posix\0digest\n` de cada entrada não ignorada, ordenadas pelo caminho em bytes UTF-8, onde `tipo` é `file` ou `link` (digest de link = `sha256(b"link\0" + destino)`). Diretórios entram só pelos arquivos que contêm, então diretório vazio não muda nada, como no git.
- O prefixo `v1` e a lista de ignorados (D5) são o algoritmo; mudar qualquer um dos dois exige `v2`, ADR atualizada e o teste de hash conhecido atualizado no mesmo PR.

Alternativas: hash dos bytes do arquivo (muda com espaços e comentários, e JSONL e YAML do mesmo conteúdo divergem); RFC 8785 (JCS) (padrão melhor para interoperabilidade, mas exige dependência ou implementação própria de serialização de números, e nenhum outro sistema precisa recalcular o hash; registrado como alternativa na ADR); árvore Merkle no formato do git (reaproveitaria `git hash-object`, mas acopla ao formato de objetos do git e incluiria permissões).

**Novo ADR: sim**, `docs/adr/0003-dataset-hash.md`. O valor é público (todo `run.json`), vai ser chave de cache (RUN-09) e de projeção (`dataset_versions`, RPT-04), e mudar o algoritmo invalida baselines.

### D4. YAML estrito sobre PyYAML

`yaml.safe_load` puro é YAML 1.1: `no` vira `False`, `2026-11-25` vira `date`, chaves duplicadas sobrescrevem em silêncio. Em vez de trocar de biblioteca, um `StrictLoader` derivado de `yaml.SafeLoader`:

- Resolvers implícitos reconstruídos: bool só para `true|True|TRUE|false|False|FALSE`, sem timestamp, int e float no formato do YAML 1.2 core schema (sem octal `0o`/sexagesimal do 1.1); `.nan` e `.inf` rejeitados.
- `construct_mapping` com detecção de chave duplicada e exigência de chave string.
- Construtores só para `str`, `int`, `float`, `bool`, `null`, `seq` e `map`; qualquer outra tag (inclusive explícita `!!str`) cai no construtor padrão que levanta erro com a marca de linha.
- Aliases rejeitados no `compose_node` (anchors não fazem falta num dataset, e assim o risco de "billion laughs" some).
- Documento múltiplo rejeitado (`compose_all` com mais de um).
- Os nós de nível superior guardam `start_mark.line`, usado para o "item N, linha L" dos erros.

Alternativa: `ruamel.yaml` (YAML 1.2 nativo). Mais pesada, API menos estável e ainda exigiria o tratamento de duplicadas e tags. PyYAML com um loader de ~80 linhas e testes de cada regra é suficiente e explícito. Mesmo loader para a config e para o dataset.

JSON: `json.loads` com `object_pairs_hook` que rejeita chaves duplicadas e `parse_constant` que rejeita `NaN`/`Infinity`.

### D5. Ignorados fixos na v1

Lista fixa (ver spec): os diretórios de VCS e de cache de ferramentas Python/Node e `.DS_Store`/`*.pyc`. Motivo: rodar `pytest` dentro de um fixture do Chronicle não pode mudar o hash, ou a baseline da `main` nunca bate com o PR. Respeitar `.gitignore` seria mais preciso, mas exige implementar a semântica completa do gitignore (negação, aninhamento, globais) ou chamar o `git`, e o hash passaria a depender de arquivos fora do dataset. Uma lista configurável (`dataset.refs_ignore`) fica para quando alguém precisar, como versão menor do contrato.

### D6. Segurança dos caminhos

Cada referência: rejeitar caminho absoluto (inclusive `C:\` e `\\`), resolver com `Path.resolve(strict=True)` a partir do diretório da config e exigir `is_relative_to(config_dir.resolve())`. Isso cobre `..` e links simbólicos que saem do diretório. Dentro de um diretório referenciado, links não são seguidos (D3): nada de ciclos nem escape. O caminho usado no hash é o relativo POSIX calculado a partir do caminho resolvido, então `fixtures/./x` e `fixtures/x` são a mesma referência. O mesmo vale para `dataset.path`.

### D7. Estrutura do módulo e API

```text
packages/core/src/magistrate/datasets/
  __init__.py      # load_suite, load_dataset, Suite, Dataset, ResolvedRef, DatasetError, Issue
  errors.py        # Issue e DatasetError
  _json.py         # leitura estrita de JSON (D4)
  _yaml.py         # StrictLoader (D4)
  _files.py        # leitura UTF-8 e conversão de erros do Pydantic em Issue
  _paths.py        # regras de caminho (D6), usadas por dataset.path e pelas refs
  config.py        # load_config(path) -> LoadedConfig (SuiteConfig + config_dir)
  reader.py        # leitura de JSONL/YAML em itens com localização; validação em Case; ids únicos
  refs.py          # extração de caminhos de campo, resolução e digest (D1, D6)
  hashing.py       # canonical_json, digest de arquivo/diretório, dataset_hash (D3, D5)
  loader.py        # load_dataset e load_suite
packages/core/src/magistrate/cli_dataset.py   # sub-Typer `dataset` (D8)
```

- `load_suite(config_path) -> Suite`: lê a config e o dataset; é o que o runner e a CLI chamam.
- `Dataset` é um `@dataclass(frozen=True, slots=True)` com `path`, `cases: tuple[Case, ...]`, `refs: tuple[ResolvedRef, ...]` e `hash: str`. Dataclass, não modelo Pydantic: é um valor interno do core, não um contrato, e não deve aparecer em `schemas/`.
- Erros: `DatasetError(Exception)` com `issues: tuple[Issue, ...]`; `Issue` tem `file`, `line | None`, `item | None`, `case_id | None`, `field | None` e `message`, e `__str__` no formato `arquivo:linha: [id] campo: mensagem`. O leitor acumula issues por item e só levanta no fim; referências só são resolvidas se todos os casos forem válidos (resolver caminhos de um caso inválido produziria ruído). Erros de nível de arquivo (inexistente, extensão, raiz não é lista, YAML sintaticamente inválido) levantam na hora com um único issue.
- Hashing não depende de `Path` da máquina: recebe a raiz e devolve caminhos POSIX, testável com `tmp_path`.

### D8. CLI

`magistrate dataset validate [--config PATH] [--json]`, num sub-Typer `dataset` (onde a change 13 vai pôr `add|push|pull|diff`). Saída humana com Rich; `--json` imprime só o objeto. `DatasetError` vira código 1 com um issue por linha no stderr; nenhum traceback.

## Risks / Trade-offs

- [Git com `autocrlf` no Windows muda os bytes dos fixtures e o hash] → O hash é dos bytes, de propósito (o target vê esses bytes). Documentar na ADR e no README; recomendar `.gitattributes` com `* -text` ou `eol=lf` nos fixtures. O CI do Magistrate e do Chronicle é Linux.
- [Fixtures grandes deixam o carregamento lento] → Digest calculado em streaming (blocos de 1 MiB) e uma vez por caminho único; medir no teste do fixture do Chronicle. Cache por mtime fica para a change 11, se necessário.
- [Hash independente da ordem, mas runner percorre na ordem do arquivo] → Dois datasets com o mesmo hash podem gerar `run.json` com casos em ordens diferentes; a change 7 grava `cases[]` ordenado por (`case_id`, `repetition`). Registrado aqui e na ADR para que a change 7 não esqueça.
- [Mudança de versão do Pydantic altera o `model_dump`] → O teste de hash conhecido quebra no PR de upgrade, que é exatamente onde a mudança deve ser vista.
- [Arquivo ignorado que importa (ex.: um fixture que versiona `node_modules`)] → Raro; a ADR registra a lista, e a saída de `validate` mostra o número de arquivos por referência para que a surpresa seja visível.
- [O `StrictLoader` rejeita YAML que outras ferramentas aceitam (aliases, `yes`)] → Mensagem de erro diz o motivo e como corrigir (citar o valor entre aspas, repetir o bloco).

## Migration Plan

- `magistrate-contracts` 0.2.0 com tag `contracts-v0.2.0` ao final; quem está em 0.1.0 não precisa mudar nada.
- Exemplo do Chronicle em `docs/PRD.md` §8 e em `schemas/examples/` ganha `refs: ["input.fixture"]`.
- Sem dados persistidos ainda: nenhum `run.json` gravado precisa ser recalculado.
