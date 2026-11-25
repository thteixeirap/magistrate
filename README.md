# Magistrate

CI de avaliações e regressão para agentes de IA: cada PR que muda um prompt, uma tool ou um modelo roda uma bateria de evals e recebe um comentário com o diff de qualidade, custo e latência, com intervalos de confiança e veredito estatístico.

Projeto irmão do [Chronicle](https://github.com/thteixeirap/chronicle): o Chronicle registra o que os agentes fazem; o Magistrate julga se uma mudança melhorou ou piorou o comportamento deles.

> **Status:** pré-explore. O desenvolvimento é guiado por specs com [OpenSpec](https://github.com/Fission-AI/OpenSpec).

- PRD: [`docs/PRD.md`](docs/PRD.md)
- Integração com o Chronicle: [`docs/PRD.md` §7](docs/PRD.md#7-integração-com-o-chronicle)
- Roadmap e changes: [`docs/PRD.md` §12](docs/PRD.md#12-roadmap--changes-do-openspec)

## Fluxo de trabalho

```text
/opsx:explore            # fechar as questões em aberto do PRD (§13)
/opsx:propose <change>   # uma change por linha do roadmap (§12)
/opsx:apply
/opsx:archive
```
