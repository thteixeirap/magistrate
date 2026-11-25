## Context

O workspace já existe (change `bootstrap-monorepo`): `magistrate-contracts` está vazio (só `__version__`), sem dependências, e a fronteira com o core e com o Chronicle é verificada por `tests/test_boundaries.py` e pelo job `build` do CI. A motivação está em `proposal.md`; os requisitos, em `specs/contracts`, `specs/target-protocol` e nos deltas de `workspace` e `quality-gates`. O que molda o design:

- **Dois lados escrevem e leem os mesmos formatos, em repositórios diferentes, com versões fixadas por tag.** O Magistrate escreve `CaseRequest` e lê `CaseOutcome`; o adapter do Chronicle faz o contrário. Os dois vão andar em ritmos diferentes.
- **O pacote só pode depender de Pydantic** (CT-01). Nada de PyYAML, `python-ulid`, `jsonschema` ou cliente HTTP em runtime.
- **Os schemas commitados são o que o Chronicle valida** (§7.4). Se eles e os modelos divergirem, a fronteira deixa de ser verificável.
- O PRD dá exemplos concretos (§7.3, §8) e eles viram fixtures: se um exemplo do PRD não valida, ou o modelo ou o PRD está errado.

**Contratos novos em `magistrate-contracts`** (todos `schema_version = 1`, pacote `0.1.0`):

| Contrato | Schema | Política de campos desconhecidos |
|---|---|---|
| `Case` | `schemas/case.v1.schema.json` | rejeita |
| `CaseRequest` | `schemas/case-request.v1.schema.json` | descarta (inclusive no caso embutido) |
| `CaseOutcome` | `schemas/case-outcome.v1.schema.json` | descarta |
| `SuiteConfig` | `schemas/suite-config.v1.schema.json` | rejeita (exceto parâmetros de métrica) |
| `RunArtifact` | `schemas/run.v1.schema.json` | descarta |
| Target HTTP | `schemas/target-http.v1.openapi.json` | referencia os dois schemas do protocolo |

**ADR:** exige o ADR-0002, "Versionamento e compatibilidade dos contratos" (D2, D3 e D8 abaixo). As demais decisões ficam neste design.

## Goals / Non-Goals

**Goals:**
- Um único lugar onde cada formato é definido (o modelo), do qual saem o schema e o OpenAPI.
- Regras de validação que o JSON Schema também expressa, para que o Chronicle, validando só pelo schema, aceite e rejeite o mesmo que o Magistrate.
- Classificação das respostas do target como função pura, reutilizável pelo runner (change 3) e pelos testes de adapter do Chronicle.

**Non-Goals:**
- Gerar ULIDs, calcular hashes ou ler arquivos: o pacote só valida formatos. Quem gera é o core (changes 2, 3 e 7).
- Validar parâmetros de métricas, juízes e estatística além da forma: cada plugin valida os seus nas changes 4 a 6.
- Esquemas para formatos internos (cache, rubricas): não são contrato público.

## Decisions

### D1. Módulos do pacote
```
magistrate_contracts/
  __init__.py      # reexporta os contratos públicos
  _base.py         # ContractModel, WireModel, tipos anotados (Ulid, Sha256, UtcDatetime, FiniteNumber, HttpUrlStr, ...)
  case.py          # Case (estrito, para datasets) e RequestCase (tolerante, dentro do CaseRequest)
  protocol.py      # CaseRequest, CaseOutcome, Usage, TraceRef, TraceContext, CaseError, ExecutionMode
  config.py        # SuiteConfig e seções (targets, dataset, run, metrics, stats, gate)
  run.py           # RunArtifact, CaseResult, Aggregate, Totals, GitInfo
  transport.py     # classify_shell, classify_http e o resultado da classificação
  schemas.py       # build_schemas() e `python -m magistrate_contracts.schemas <dir>`
```
Módulos privados (`_base`) ficam fora do `__all__`; o que é público sai do topo do pacote. Nomes em inglês, como o resto do código.

### D2. `schema_version` como `Literal[1]` com mensagem própria
Cada contrato declara `schema_version: Literal[1] = 1`. O `Literal` vira `"const": 1` no schema, então o JSON Schema rejeita a versão 2 tanto quanto o modelo. Um `model_validator(mode="before")` comum a todos os contratos checa `schema_version` antes dos outros campos e levanta erro com o nome do contrato, a versão recebida e as suportadas, em vez da mensagem genérica do `Literal`. O conjunto de versões suportadas fica numa constante por contrato (`SUPPORTED_SCHEMA_VERSIONS`), que é onde o upcaster de CT-03 vai entrar: quando existir a v2, o validador `before` passa a converter a v1 em v2.
- *Versão por contrato, não por pacote:* o `run.json` pode mudar sem que o `CaseOutcome` mude, e o Chronicle só se importa com os dois do protocolo. A versão do pacote (SemVer) agrega as mudanças de todos.
- *Alternativa:* `int` com validador. A mensagem fica igual, mas o schema aceitaria qualquer inteiro e divergiria do modelo.
- *Alternativa:* versão como string (`"1.0"`). Não há uso para versões menores dentro de um schema: campo opcional novo é compatível e não muda `schema_version`.

### D3. Escrito por pessoa rejeita o desconhecido; escrito por máquina descarta
A regra é quem escreve o documento, não qual é o formato:
- `ContractModel`: `extra="forbid"`, `frozen=True`. Usada pelo que uma pessoa escreve: `Case` lido do dataset e `SuiteConfig`. Ali, um campo desconhecido é quase sempre erro de digitação (`expcted`, `concurency`) e deve falhar alto. Um Magistrate mais antigo lendo uma config com um campo novo também deve falhar: a pessoa pediu algo que essa versão não sabe fazer.
- `WireModel`: `extra="ignore"`, `frozen=True`. Usada pelo que uma máquina escreve e outra versão pode ler: `CaseRequest` (inclusive o caso dentro dele), `CaseOutcome` e `RunArtifact`, com todos os subtipos. Sem isso, adicionar um campo opcional, que SemVer promete ser compatível, quebraria quem ainda está na versão anterior.
- **O caso dentro do `CaseRequest` é um `RequestCase`**, subclasse de `Case` com `extra="ignore"`. Se fosse o `Case` estrito, o Magistrate com contratos 0.2 serializaria um campo opcional novo do caso (mesmo nulo) e o adapter do Chronicle fixado em 0.1 rejeitaria todos os requests, que é exatamente a quebra que esta decisão existe para evitar.
- **O `run.json` é tolerante** porque é lido por versões diferentes da que o escreveu: a baseline da `main` reaproveitada (CI-04) pode ter sido gravada por um Magistrate mais novo do que o da branch do PR, e a projeção no Postgres (change 14) é reconstruída a partir de artefatos de todas as versões. Ele nunca é reescrito (é imutável), então descartar o desconhecido na leitura não perde dado gravado.
- No schema, `forbid` vira `additionalProperties: false`; `ignore` não emite nada (aceita), o que bate com o comportamento do modelo.
- *Alternativa:* `forbid` em tudo e exigir que os dois lados subam juntos. Acopla os ciclos dos dois repositórios, que é o risco nº 5 da §13.
- *Alternativa:* `extra="allow"` no `run.json`, para preservar campos desconhecidos. Só serviria a quem reescreve o artefato, e ninguém reescreve; custaria um `model_extra` sem tipo em todo leitor.

### D4. Tipos anotados que o schema também expressa
Toda restrição que puder virar JSON Schema é declarada como `Annotated[..., Field(...)]`, não como validador Python:

| Tipo | Regra | No schema |
|---|---|---|
| `CaseId` | `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$` | `pattern` |
| `Ulid` | `^[0-7][0-9A-HJKMNP-TV-Z]{25}$` | `pattern` |
| `Sha256` | `^sha256:[0-9a-f]{64}$` | `pattern` |
| `UtcDatetime` | datetime com fuso e offset zero; serializado com `Z` | `format: date-time` + `pattern` terminando em `(Z\|[+-]00:00)$` |
| `Traceparent` | `^[0-9a-f]{2}-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$` | `pattern` |
| `HttpUrlStr` | `str` com `^https?://\S+$`, sem normalização | `pattern` |
| `FiniteNumber` | `float`, `strict=True`, `allow_inf_nan=False` | `type: number` |
| `NonNegativeInt` | `int`, `strict=True`, `ge=0` | `type: integer, minimum: 0` |
| tags | lista de strings não vazias, sem repetição | `uniqueItems: true` |

`strict=True` em números é o que faz `true` ser rejeitado em `measurements` (em modo lax o Pydantic converte `bool` para número), e `int` continua aceito em campos `float`. `HttpUrlStr` é `str` com padrão, e não `HttpUrl`, porque `HttpUrl` normaliza (barra final, maiúsculas no host) e quebraria o round trip e a comparação de `trace_ref` entre sistemas. `output`, `input`, `expected` e `metadata` usam `pydantic.JsonValue`.

**Regras que o JSON Schema não expressa** ficam em `model_validator`s e são as únicas em que o modelo é mais estrito que o schema. São três: unicidade de `name` nas métricas, unicidade de (`case_id`, `repetition`) nos casos da run e `ci.low <= ci.high`. O UTC de `created_at` não está na lista porque um `pattern` sobre a string expressa a regra no schema. Trocar a lista de métricas por um mapa `nome → config` resolveria a primeira pela estrutura, mas pioraria o YAML que as pessoas escrevem (§8), então não vale. Elas ficam listadas no `docs/target-protocol.md` e na descrição (`description`) do schema correspondente, e os exemplos inválidos que as exercitam ficam num grupo separado nos testes (D9).

### D5. Config da suíte
- `target` é uma união discriminada por `kind`: `PythonTarget(entrypoint)`, `ShellTarget(command, cwd, env)`, `HttpTarget(url, headers)`, todos com `mode` (padrão `live`). O discriminador faz o erro apontar o tipo certo ("`entrypoint` não é campo de `shell`") e vira `oneOf` + `discriminator` no schema.
- **Timeout num lugar só, `run.timeout_s`** (padrão 60). O PRD usa `run.timeout_s` no exemplo do `support-agent` e `target.timeout_s` no do Chronicle; esta change corrige o exemplo do Chronicle no PRD para `run.timeout_s: 900`. `run` é a política de execução (concorrência, repetições, orçamento e, na change 3, retries), e o timeout é política de execução. Na v1 isso custa uma linha no PRD; depois de publicado, remover um dos dois campos exigiria versão maior.
  - *Alternativa:* aceitar os dois com precedência do target. Dá duas formas de dizer a mesma coisa, uma regra de precedência para documentar e testar, e uma remoção futura que quebra contrato.
- `metrics[]` é `MetricConfig(name, kind, critical=False, direction="higher_is_better")` com `extra="allow"`: os campos que sobram (`rubric`, `judge`, `field`) ficam em `model_extra` para o plugin do tipo validar na change 4. `kind` é string livre (`builtin.field`, `judge`, `acme.no_pii`), porque tipos de métrica são plugins (NFR-04).
- `dataset`: `path` e `sample` opcional (`strategy: random | stratified`, `by` opcional, `n > 0`).
- `stats`: `method` (`auto | paired_bootstrap | mcnemar`, padrão `auto`, que é a escolha por tipo de métrica da D3 do PRD), `resamples > 0` (10000), `confidence` em (0, 1) (0.95), `min_effect >= 0` (0), `seed` opcional.
- `gate.fail_on`: lista de `regressed_critical | regressed_any`, padrão `[regressed_critical]`.
- Valores que as changes 4 a 8 precisarem acrescentar entram como opção nova, o que é mudança menor (D3 do ADR-0002).
- O modelo valida a config já parseada: carregar YAML e resolver `dataset.path` é da change 2.

### D6. `RunArtifact`
Segue a tabela da §8 do PRD, com três escolhas:
- `cases[]` é `CaseResult(case_id, repetition, outcome | None, scores, latency_ms, infra_error | None)`. `outcome = None` com `infra_error` preenchido representa um caso em que o target nunca devolveu um outcome (retries esgotados); `outcome.error` continua sendo a falha do agente. É a mesma separação do CT-06.
- `mode` fica no topo da run (o que o runner usou), para o relatório marcar comparações em `hybrid` (RUN-11).
- `contracts_version` tem `default_factory` que lê `importlib.metadata.version("magistrate-contracts")`; ao ler um `run.json` existente, o valor gravado é mantido.
- `aggregates` é deliberadamente mínimo (`n`, `mean`, `ci: {low, high, level} | None`): o formato completo do veredito e do MDE é da change 6, que adiciona campos opcionais.

### D7. Classificação das respostas do target como funções puras
`transport.py` expõe:
```python
@dataclass(frozen=True)
class Executed:          outcome: CaseOutcome           # retryable = False
class InfraFailure:      detail: str; exit_code: int | None; status: int | None   # retryable = True
class ProtocolViolation: detail: str                    # retryable = False
TargetResult = Executed | InfraFailure | ProtocolViolation

def classify_shell(request: CaseRequest, exit_code: int, stdout: bytes) -> TargetResult
def classify_http(request: CaseRequest, status: int, body: bytes) -> TargetResult
```
As duas compartilham a mesma função interna para o caminho de sucesso: decodificar UTF-8, `CaseOutcome.model_validate_json` (que já rejeita lixo antes ou depois do JSON, como uma linha de log), checar `case_id` contra `request.case.id` e preencher `case_id` quando ausente. Nenhuma faz I/O: o runner (change 3) roda o subprocess ou o request, aplica timeout e chama a função; um timeout ele mesmo transforma em `InfraFailure`. Exit code negativo (processo morto por sinal) cai em "diferente de 0".
- *Por que no pacote de contratos:* a tabela de classificação é parte do protocolo (CT-06), e o Chronicle pode usar a mesma função para testar o seu adapter sem depender do core.
- *Alternativa:* exceções em vez de tipos de resultado. Falha de infraestrutura e violação de protocolo são resultados esperados que o runner registra, não erros do programa; um `match` sobre a união é mais claro e o mypy verifica a exaustividade.

### D8. Schemas gerados, commitados e comparados byte a byte
- `build_schemas()` devolve `{nome_do_arquivo: conteúdo}` para os cinco schemas e o OpenAPI, a partir de `model_json_schema(mode="validation")` (o schema descreve o que os leitores aceitam; padrões aparecem como `default`). Cada schema recebe `$schema` (draft 2020-12), `$id` (`urn:magistrate:schema:<contrato>:v<versão>`) e `title`, e é autocontido (`$defs` internos, sem `$ref` entre arquivos).
- O OpenAPI 3.1 (`target-http.v1.openapi.json`) é montado à mão em `schemas.py`, com a operação `POST /v1/cases:run` (`operationId: runCase`), e referencia os schemas do protocolo por `$ref` relativo (`case-request.v1.schema.json`, `case-outcome.v1.schema.json`). Assim "o mesmo payload nos dois transportes" vale por construção, e não por cópia.
- Serialização determinística: `json.dumps(..., indent=2, sort_keys=True, ensure_ascii=False) + "\n"`.
- `python -m magistrate_contracts.schemas schemas/` escreve os arquivos e remove os `*.json` de `schemas/` que não foram gerados (um contrato renomeado não deixa arquivo órfão); `make schemas` chama esse comando. O teste de divergência chama `build_schemas()` em memória e compara com o disco, falhando com a lista de arquivos divergentes, faltando ou sobrando e com o texto "rode `make schemas`".
- `$id` em URN, e não em URL, para não prometer um endereço que não existe enquanto o repositório for privado (D10 do PRD).
- *Alternativa:* schemas escritos à mão e modelos gerados a partir deles (`datamodel-code-generator`). Inverte a fonte da verdade, gera código pior e adiciona uma dependência de build.
- *Alternativa:* não commitar e gerar no build. O Chronicle e qualquer leitor humano perderiam o diff do schema no PR, que é justamente onde uma quebra de contrato deve aparecer.

### D9. Testes de contrato
- `schemas/examples/` guarda os exemplos públicos, um por contrato, tirados do PRD (`case.v1.json`, `case-request.v1.json`, `case-outcome.v1.json`, `suite-config.v1.support-agent.json`, `suite-config.v1.chronicle.json`, `run.v1.json`). São os que o `docs/target-protocol.md` referencia e que o Chronicle pode usar nos seus testes de adapter. Ficam fora do conjunto que `make schemas` gerencia.
- `tests/contracts/fixtures/<contrato>/invalid/*.json`: documentos que os dois validadores devem rejeitar. `.../model_only/*.json`: documentos que só o modelo rejeita (as regras da D4 sem equivalente em JSON Schema); o teste afirma que o modelo rejeita e que o schema aceita, para que uma regra nova expressável não fique escondida ali por engano.
- Um teste parametrizado valida cada exemplo e fixture pelos dois lados: `Model.model_validate_json` e `jsonschema.Draft202012Validator` com os schemas commitados (não os gerados em memória, para testar o que o Chronicle vê).
- Round trip com Hypothesis (`st.builds` sobre os modelos, com estratégias explícitas para `JsonValue`, ULID e hashes), em `CaseOutcome`, `CaseRequest`, `Case` e `RunArtifact`.
- OpenAPI verificado com `openapi-spec-validator`, resolvendo os `$ref` relativos a partir do diretório `schemas/`.
- `jsonschema`, `openapi-spec-validator` e `hypothesis` entram só no grupo `dev`; o pacote continua só com `pydantic`.

### D10. Cobertura, fronteiras e versão
- `--cov=magistrate --cov=magistrate_contracts` e `source = ["magistrate", "magistrate_contracts"]` no coverage: o pacote agora tem lógica (D2, D4, D7).
- `CONTRACTS_ALLOWED_DEPENDENCIES = {"pydantic"}` em `tests/test_boundaries.py`; a dependência declarada é `pydantic>=2.14,<3`, alinhada com o lock do Chronicle (2.14.x) para que os dois resolvam juntos.
- `magistrate-contracts` vai para `0.1.0`. A tag é `contracts-v0.1.0` (SemVer completo; o PRD fala em `contracts-v0.1`, e as menções são atualizadas), criada no commit de merge na `main`, depois do CI verde.

## Risks / Trade-offs

- **Atualizar o Pydantic muda o schema gerado sem mudar o comportamento** → o teste de divergência falha no PR de upgrade e o diff de `schemas/` é revisado ali; é ruído útil, porque é exatamente o que o Chronicle vai ver.
- **Regras só do modelo (D4) fazem o schema aceitar o que o Magistrate rejeita** → são poucas, listadas no documento do protocolo e testadas como grupo separado; nenhuma delas é sobre `CaseOutcome` de topo, exceto `case_id` divergente, que é regra do protocolo e é coberta por `classify_*`.
- **`extra="ignore"` nas mensagens esconde erro de digitação de um target** (`mesurements` some calado) → a validação de schema no lado do target (§7.4, testes de contrato do Chronicle) pega isso; o `docs/target-protocol.md` recomenda validar com `additionalProperties` estrito nos testes do adapter. Além disso, `builtin.field` (change 4) falha alto quando a medição pedida não existe no outcome, então a métrica some com erro, e não em silêncio. Avaliar na change 3 se o runner deve registrar um aviso com os campos descartados.
- **A config aceita `headers` e `env` com valores literais, que podem conter segredos (NFR-05)** → nesta change o contrato só define a forma; a interpolação de variáveis de ambiente e a redação no `run.json` são da change 3, e o `run.json` não copia a config (só `config_hash`).
- **O schema da v1 vai mudar várias vezes durante a v0.1** (changes 4 a 8 adicionam campos opcionais) → cada mudança é menor e compatível por D3; a tag só sobe quando o Chronicle precisar de algo novo, não a cada change.

## Migration Plan

Não há consumidores nem dados existentes. Depois do merge, criar a tag `contracts-v0.1.0` na `main` e anunciar no README o comando que o Chronicle usa para depender dela (fonte git do uv com `subdirectory = "packages/contracts"` e `tag = "contracts-v0.1.0"`). Rollback: reverter o merge; a tag só é criada depois do CI verde.
