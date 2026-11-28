## Context

A CLI já tem tudo o que o gate precisa: `magistrate run` grava o `run.json`, `magistrate compare` dá o veredito por métrica (com `critical` vindo da config) e `magistrate report --format md --base` gera o Markdown que cabe num comentário (change 7). O contrato `RunArtifact` tem o campo `git` (`commit`, `branch`, `pr`), mas nenhum código o preenche. O CI do repositório já usa `astral-sh/setup-uv` fixado por SHA. Ver proposal.md.

## Goals / Non-Goals

**Goals:**
- Toda decisão (veredito, gate, comentário) em Python testável; a Action só orquestra.
- O mesmo `run.json` local e no CI: a Action só chama a CLI (§6.1).
- Nenhum teste chama a rede nem o GitHub.

**Non-Goals:** baseline da `main` reaproveitada (CI-04), orçamento (CI-05), imagem Docker, Marketplace.

## Decisions

### D1. Action composta com `uv`, sem Docker

`action/action.yml` (composite) usa `astral-sh/setup-uv` (o mesmo SHA do CI) e roda `uv sync --frozen --no-dev --package magistrate` no diretório da Action, com o ambiente em `$RUNNER_TEMP`, e põe o `bin/` desse ambiente no `PATH`. Alternativa: Action Docker (a §6.1 diz "CLI em Docker"); rejeitada para a v0.1: uma Action Docker roda num container sem o Python e as ferramentas do runner, o que quebra o target shell de quem precisa delas (o Chronicle roda `chronicle eval-case`, que precisa do próprio ambiente), além de construir a imagem a cada execução ou exigir um registry. O que importa da §6.1 se mantém: a Action só executa a CLI, com versões travadas pelo lock. Imagem Docker fica como issue.

### D2. Base reexecutada num worktree, pela CLI do head da Action

A Action faz `git fetch --depth=1` do commit base e `git worktree add --detach` em `$RUNNER_TEMP`, e roda a suíte nele com a config do mesmo caminho. As duas runs usam a mesma CLI (a da Action), então a diferença medida é a do agente, não a do Magistrate. Alternativa: baixar o `run.json` da última run da `main` (CI-04); é a change 11. Se a config não existe no commit base (suíte nova), a Action reporta só o head, com `verdict: no-base`, e não falha.

### D3. Orquestração em `action/run.sh`, testável fora do GitHub

O `action.yml` só declara inputs e outputs, instala e chama `action/run.sh`, que recebe tudo por variáveis de ambiente (`MAGISTRATE_CONFIG`, `MAGISTRATE_BASE_SHA`, ...) e escreve os outputs em `$GITHUB_OUTPUT` e o resumo em `$GITHUB_STEP_SUMMARY`. O comando da CLI vem de `MAGISTRATE_BIN` (padrão `magistrate`). Isso deixa um teste de ponta a ponta rodar o script num repositório git temporário com o `examples/simple-agent` (um commit base e um head com o agente quebrado), sem rede (`comment: false`), e conferir outputs, artefatos e código de saída. Alternativa: tudo em Python num comando `magistrate ci`; rejeitada por acoplar `git` e o layout do runner ao core, que deve ser só a CLI do PRD. O upload de artefatos é um step do `action.yml` com `actions/upload-artifact` fixado por SHA.

### D4. Gate em `compare --fail-on-regression`, código 3

A regra "falha se uma métrica crítica tem `regressed`" fica no core, ao lado do veredito, num código de saída próprio (3), distinto de erro de execução (1) e de uso (2), para a Action distinguir "regrediu" de "quebrou". Só `regressed` em métrica crítica falha: `inconclusive` mostra o MDE e não bloqueia (D4 da §14), e métrica que não pôde ser comparada aparece nas notas. Como a Action compara com a config do head, uma métrica é crítica se for marcada na base **ou** na head, e uma métrica crítica na base que a head não deixa comparar (removida, renomeada, retipada) também reprova; sem isso, o PR desligaria o próprio gate editando a config (achado do review). O JSON ganha `critical_regressions` e `critical_uncompared` (campos novos num JSON interno, não num contrato). A Action roda o `compare` uma vez com `--json --fail-on-regression`, guarda o JSON como artefato e decide o output `verdict` pelo código de saída; o step só falha no fim, depois do comentário e dos artefatos.

### D5. Comentário único por marcador e autor

`magistrate.github` é um cliente pequeno sobre `httpx` (já dependência), com o transporte injetável para teste (`httpx.MockTransport`). O corpo leva `<!-- magistrate:comment:<key> -->` (a Action usa o nome da suíte como chave, para várias suítes no mesmo PR). Para achar o comentário, percorre `GET /repos/{repo}/issues/{pr}/comments?per_page=100` seguindo o `Link: rel="next"`, e só edita um comentário cujo autor é `--author` (padrão `github-actions[bot]`, a identidade do `GITHUB_TOKEN`): sem isso, qualquer usuário poderia colar o marcador e ter o comentário dele sobrescrito. Alternativas: `actions/github-script` ou uma Action de terceiros de "sticky comment"; rejeitadas por deixar a lógica sem teste no repositório e por ampliar a cadeia de suprimentos. O corpo é truncado em 65 000 caracteres (limite de 65 536 com folga para a nota e o marcador). Com um token próprio (PAT, App), o input `comment-author` diz qual login editar. Falha na publicação vira `::warning::` na Action: num PR de fork o token é somente leitura, e o gate não pode depender do comentário.

### D6. `run --commit/--branch/--pr`, sem detecção automática

A Action passa o commit e a branch de cada lado explicitamente. Alternativa: ler `GITHUB_SHA` ou `git rev-parse` dentro do `run`; rejeitada: a run da base rodaria com o `GITHUB_SHA` do head, e o `run` passaria a depender do ambiente. Os campos não entram no `config_hash`. No `pull_request`, o checkout é o commit de merge sintético; a Action grava como head o `pull_request.head.sha`, que o leitor encontra no PR.

### D7. Corpo do comentário

Linha de status (`✅ gate passed`, `❌ gate failed: tool_correct regressed` ou `ℹ️ no base run`), link para `$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID` (artefatos e HTML), e o Markdown de `magistrate report --format md --base ... --max-cases <max-cases>`. Padrão de `max-cases` 20, para o comentário ficar legível.

## Contratos e ADR

Nenhum contrato novo ou alterado: `GitInfo` já existe em `RunArtifact` (`schema_version` 1), e `magistrate-contracts` fica em 0.5.0, sem tag. Exige o **ADR-0009**: Action composta em vez de Docker, base reexecutada, comentário por marcador e autor, e o código 3 do gate.

## Risks / Trade-offs

- [Base reexecutada dobra o custo e o tempo da suíte no PR] → aceito até a change 11 (CI-04); documentado.
- [Ruído entre as duas runs com target não determinístico] → é o que o teste pareado e o `min_effect` tratam; só métrica crítica com `regressed` falha.
- [PR de fork sem permissão de comentar] → aviso, resumo do job e artefatos continuam; documentado.
- [Ação em repositório privado não pode ser usada por outro repositório] → README documenta *Settings → Actions → General → Access*; a CLI também pode ser instalada por git e chamada direto.
- [Target Python em processo precisa do pacote do usuário no ambiente da CLI] → fora de escopo, issue; o Chronicle usa shell.
- [Latência medida no runner varia entre as duas runs] → `latency` não é crítica no exemplo; a demo depende só de `tool_correct`.
