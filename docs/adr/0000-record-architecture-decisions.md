# 0000. Registrar decisões de arquitetura

- **Status:** Aceito
- **Data:** 2026-11-25
- **Change:** `openspec/changes/bootstrap-monorepo`

## Contexto e problema

O Magistrate é um projeto de portfólio propositalmente overengineered: workspace com
pacote de contratos separado, plugins por entry points, `run.json` imutável com Postgres
como projeção, estatística pareada própria em vez de uma ferramenta pronta. Sem uma
justificativa escrita, cada uma dessas peças parece complexidade acidental. Como tornar
visível, para quem lê o repositório, o raciocínio por trás de cada uma?

## Critérios de decisão

- Quem avalia o projeto precisa distinguir complexidade *intencional* de complexidade acidental.
- As decisões precisam estar perto do código, versionadas com ele e revisáveis em PRs.
- Escrever um registro precisa ser barato o bastante para de fato acontecer.
- As convenções precisam ser as mesmas do Chronicle (PRD §7.4), para que os dois repositórios se leiam do mesmo jeito.

## Opções consideradas

1. Architecture Decision Records em `docs/adr/`, no formato MADR
2. Um único documento de "arquitetura" que cresce com o tempo
3. Decisões só no PRD, nas descrições de PR e nos `design.md` do OpenSpec

## Decisão

Opção escolhida: **ADRs no formato MADR em `docs/adr/`**, porque cada decisão ganha número e
link estáveis, as alternativas e os custos aceitos ficam explícitos, substituir um ADR
preserva o histórico em vez de reescrevê-lo, e é o mesmo formato que o Chronicle já usa.

O `design.md` de cada change do OpenSpec continua sendo o lugar para pensar *uma change*;
qualquer decisão ali que sobreviva à change é promovida a ADR. O design de cada change
informa se ela exige um ADR novo. O registro de decisões do PRD (§14) é o resumo do
explore; as decisões dele que moldam a arquitetura viram ADR na change em que são
implementadas.

### Consequências

- Boa: cada peça intencionalmente complexa aponta para a troca que ela compra.
- Boa: o mesmo template e as mesmas regras nos dois repositórios.
- Ruim: mais um documento para escrever a cada decisão relevante.
- Neutra: ADRs aceitos são imutáveis; mudar de rumo significa um ADR novo que substitui o anterior.

## Prós e contras das opções

### Documento único de arquitetura

- Bom: um só lugar para ler.
- Ruim: o histórico se perde a cada edição; alternativas e custos tendem a sumir.

### Só PRD, descrições de PR e documentos de design

- Bom: nenhum artefato extra.
- Ruim: o PRD descreve o produto, não as trocas; o resto fica espalhado e difícil de achar depois que a change é arquivada.

## Mais informações

- [MADR](https://adr.github.io/madr/)
- [PRD §7.4 — regras de convivência com o Chronicle](../PRD.md#74-regras-de-convivência)
- [PRD §14 — registro de decisões do explore](../PRD.md#14-registro-de-decisões-explore-de-2026-11-25)
