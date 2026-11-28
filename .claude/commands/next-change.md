---
description: Implementa a próxima change do roadmap (PRD §12) de ponta a ponta e para
argument-hint: "[nome-da-change opcional]"
---

Modo autônomo, sem perguntar ao usuário (autorizado). Faça **uma** change e pare.

1. **Escolher a change.** Se `$ARGUMENTS` não estiver vazio, use esse nome. Senão, leia a tabela do
   `docs/PRD.md` §12 e pegue a primeira change cujo nome não aparece em
   `openspec/changes/archive/` (nem em `openspec/changes/`). Respeite os gates entre releases do
   §12: se a próxima change abre uma release cujo gate não está cumprido, pare e explique.
   Anuncie qual change vai fazer.
2. **Preparar.** `git checkout main && git pull --ff-only`; criar o branch `feat/<change>`.
3. **Propor.** `/opsx:propose <change>` citando as seções e IDs do PRD. Decida pela opção
   recomendada e registre a justificativa no `design.md` (ou em ADR, se a change pedir).
   `openspec validate <change> --strict`; commit dos artefatos.
4. **Implementar.** `/opsx:apply <change>`, todas as tarefas. Testes nunca chamam LLM real nem
   rede. `make check` verde antes de seguir.
5. **PR.** Commits convencionais por assunto, push e `gh pr create`. Corpo em português com o que
   entra, as decisões tomadas sem consulta e o critério de pronto.
6. **Revisar.** `/code-review medium main...feat/<change>`; corrija o que for real, com teste de
   regressão, `make check`, commit e push.
7. **Merge.** Só depois que as correções do review estiverem no PR e o CI estiver verde **no
   último commit** (confira o `headSha` da run). `gh pr merge --merge --delete-branch`.
8. **Arquivar.** Na `main` atualizada: `openspec archive <change> --yes`. Se ele recusar um
   MODIFIED por cenário faltando, recoloque o cenário existente no delta e rode de novo. Rode
   `openspec validate --all --strict`, faça o commit (o pre-commit pode corrigir o fim de linha
   e abortar: adicione de novo e repita), faça o push na `main` e espere o CI verde.
9. **Tag.** Se a versão de `magistrate-contracts` mudou, crie e envie a tag `contracts-v<versão>`.
10. **Follow-ups.** Abra issues (`gh issue create`) para o que ficou fora do escopo.
11. **Parar.** Não comece a próxima change. Termine com um resumo curto: PRs, decisões tomadas,
    issues abertas e qual é a próxima change.

Pare antes e avise se: o CI falhar 3 vezes pela mesma causa, uma decisão mudar o escopo do PRD,
ou a tarefa exigir chave de API ou gasto real.
