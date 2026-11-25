# 0002. Versionamento e compatibilidade dos contratos

- **Status:** Aceito
- **Data:** 2026-11-25
- **Change:** `openspec/changes/contracts-v1`

## Contexto e problema

O Magistrate e o Chronicle escrevem e leem os mesmos formatos em repositórios diferentes, cada
um fixado numa tag de `magistrate-contracts` (PRD §7.4, D10). O Magistrate escreve
`CaseRequest` e lê `CaseOutcome`; o adapter `chronicle eval-case` faz o contrário. O `run.json`
de uma baseline da `main` é lido por versões mais antigas ou mais novas do que a que o gravou.
Os dois lados vão subir de versão em momentos diferentes. Como versionar os contratos para que
uma mudança compatível nunca quebre o outro lado, uma incompatível sempre falhe alto, e o
JSON Schema que o Chronicle valida nunca divirja do modelo?

## Critérios de decisão

- Uma mudança compatível (campo opcional novo) não pode quebrar um leitor na versão anterior.
- Uma versão de formato desconhecida falha com uma mensagem que diz o que veio e o que é aceito.
- Erros de digitação em arquivos escritos por pessoas falham alto.
- O schema publicado aceita e rejeita o mesmo que o modelo, verificado por máquina em todo PR.
- Existe um ponto óbvio para o upcaster de uma versão maior (CT-03).

## Opções consideradas

1. `schema_version` inteiro por contrato, SemVer no pacote, campos desconhecidos rejeitados no que pessoas escrevem e descartados no que máquinas escrevem, schemas gerados dos modelos e commitados
2. Rejeitar campos desconhecidos em todos os formatos e subir os dois lados juntos
3. Uma única versão para o pacote inteiro, sem `schema_version` nos documentos
4. Schemas escritos à mão como fonte da verdade, modelos gerados a partir deles

## Decisão

Opção escolhida: **opção 1**, porque é a única que atende os cinco critérios ao mesmo tempo.

- **`schema_version` por contrato**, inteiro, declarado como `Literal[1]` (vira `const` no
  schema). Um validador comum checa a versão antes de qualquer outro campo e falha com o nome do
  contrato, a versão recebida e as suportadas. O conjunto de versões suportadas fica numa
  constante por contrato; quando existir uma v2, o validador passa a converter a v1 ali.
- **SemVer no pacote** (NFR-10): campo opcional novo é versão menor; remover ou tornar
  obrigatório um campo, restringir valores ou mudar o significado sobe o `schema_version` do
  contrato e a versão maior do pacote. Cada versão tem a tag `contracts-v<versão>`.
- **Quem escreve decide a política de campos desconhecidos.** O que pessoas escrevem (casos de
  dataset, `magistrate.yaml`) rejeita, porque ali um campo desconhecido é erro de digitação. O
  que máquinas escrevem e outra versão lê (`CaseRequest`, inclusive o caso embutido,
  `CaseOutcome` e `run.json`) descarta, para que um campo opcional novo seja de fato compatível.
- **Schemas gerados dos modelos e commitados em `schemas/`**, com saída determinística, e um
  teste que compara byte a byte e falha indicando `make schemas`. Toda regra que JSON Schema
  expressa é declarada como restrição de campo; as poucas que não expressa (unicidade entre
  itens, comparação entre campos) ficam listadas na descrição do schema e testadas à parte.

### Consequências

- Boa: o Chronicle pode ficar numa tag antiga enquanto o Magistrate adiciona campos opcionais.
- Boa: uma quebra de contrato aparece no diff de `schemas/` do PR, onde deve ser revisada.
- Ruim: um target com erro de digitação num campo do outcome (`mesurements`) não falha na
  leitura; a mitigação é validar o adapter contra o schema estrito nos testes do lado do target
  e as métricas falharem quando a medição pedida não existe.
- Ruim: atualizar o Pydantic pode mudar o schema gerado sem mudar o comportamento, e o PR de
  upgrade precisa regenerar `schemas/`.
- Neutra: o upcaster de CT-03 só é escrito quando houver uma v2.

## Prós e contras das opções

### Rejeitar campos desconhecidos em tudo

- Bom: nenhum erro de digitação passa calado.
- Ruim: transforma toda versão menor em incompatível e obriga os dois repositórios a subirem
  juntos, que é o risco de acoplamento da PRD §13.

### Uma versão só para o pacote

- Bom: menos números para acompanhar.
- Ruim: um documento sem versão não diz como deve ser lido, e uma mudança no `run.json`
  obrigaria o Chronicle a tratar como nova a versão do `CaseOutcome`, que não mudou.

### Schemas à mão como fonte da verdade

- Bom: o artefato que o Chronicle consome é o que se edita.
- Ruim: modelos gerados são piores de usar, exigem uma ferramenta de build a mais e a
  validação Python passaria a depender do gerador.

## Mais informações

- [PRD §5.1 — CT-02 e CT-03](../PRD.md#51-contratos-contracts)
- [PRD §7.4 — regras de convivência](../PRD.md#74-regras-de-convivência)
- [`docs/target-protocol.md`](../target-protocol.md)
- `openspec/changes/contracts-v1/design.md` (D2, D3, D4, D8)
