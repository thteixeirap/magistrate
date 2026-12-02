## Context

O loader (change 2, ADR-0003) lê a config e o dataset, resolve as referências e calcula o `dataset_hash` sobre todos os casos. `SampleConfig` (`strategy`, `by`, `n`) existe em `magistrate-contracts` desde a 0.1.0, mas nada o aplica, e não há `--tag`. `magistrate dataset` só tem `validate`. O DVC não está no ambiente de desenvolvimento nem no CI.

Contratos: nenhum contrato novo ou alterado; `SuiteConfig` e `RunArtifact` continuam em `schema_version` 1, a versão de `magistrate-contracts` (0.8.0) não muda e não há tag. Só a `description` de `SampleConfig.by` pode ser esclarecida; se isso mudar o JSON Schema exportado, os schemas são regenerados e a versão sobe como patch (0.8.1), com tag. ADR: sim, ADR-0013 (versionamento com DVC e seleção de casos).

## Goals / Non-Goals

**Goals:**
- `magistrate dataset add|push|pull|diff` (critério de pronto do §12), com remote S3, GCS ou local configurado no DVC.
- `--tag` e `dataset.sample` aplicados, de forma determinística e com o `dataset_hash` do recorte.
- Nenhum teste chama a rede nem exige o DVC instalado.

**Non-Goals:**
- Ver "Fora de escopo" da proposta (instalar DVC, diff de fixtures, DVC na Action, Postgres, semente).

## Decisions

**D1. DVC como CLI externa, por subprocess, atrás de uma porta.** `magistrate/dvc.py` define `DvcRunner` (protocolo: `run(args, cwd) -> DvcResult`) com a implementação `SubprocessDvc`, que procura o `dvc` com `shutil.which` e levanta `DvcNotInstalled` (mensagem com `uv tool install "dvc[s3]"` / `"dvc[gs]"`) ou `DvcFailed` (código e stderr). Os comandos (`add`, `push`, `pull`, `get`) são funções que recebem o runner. Os testes injetam um `FakeDvc` que grava as chamadas. Alternativas descartadas: `dvc` como dependência ou extra (puxa dezenas de pacotes, inclusive clientes de nuvem, num pacote que hoje é enxuto; o próprio DVC recomenda instalação como ferramenta) e a API Python `dvc.api` (mesma dependência, e `dvc get` já cobre a leitura de uma revisão). O cwd das chamadas é o diretório da config; os caminhos passados são relativos a ele.

**D2. Remote só no DVC.** O remote (URL, credenciais) fica em `.dvc/config` e no ambiente, como o DVC já faz para S3, GCS e local; o Magistrate só repassa `--remote`. Alternativa descartada: um campo `dataset.remote` em `SuiteConfig`, que mudaria o contrato para duplicar o que o DVC já guarda.

**D3. `add` valida antes; `push`/`pull` restritos ao dataset.** `add` carrega a suíte (sem seleção) e só então chama `dvc add <dataset> [extras...]`; extras passam por `resolve_inside` (mesma regra das refs). `push`/`pull` exigem `<dataset>.dvc` e chamam `dvc push|pull [-r R] <dataset> [extras...]`; `pull` recarrega a suíte e informa o hash.

**D4. Diff pelo conteúdo parseado.** `magistrate/datasets/diff.py`: `diff_cases(old, new) -> DatasetDiff` compara por `id`, usando o `Case` em `model_dump(mode="json")` (mesma forma que entra no hash) e lista os caminhos de folha que mudaram (`a.b`, listas comparadas inteiras, `tags` como um campo). Cada lado é lido com `read_cases` (validação completa, sem resolver refs: o diff é dos casos). Na forma `--rev`, o dataset da revisão é obtido com `dvc get . <dataset> --rev REV -o <tmp>`, rodado na raiz do repositório git, num diretório temporário; `dvc get` funciona para arquivos no git e no DVC. Alternativa descartada: `git show REV:path`, que não resolve datasets guardados no DVC.

**D5. Seleção determinística sem semente.** `magistrate/datasets/selection.py`, função pura `select_cases(cases, *, tags, sample, field_value) -> tuple[Case, ...]`. Chave de ordem: `sha256(id)` (bytes UTF-8). Aleatória: os `n` de menor chave (min-hash: acrescentar um caso troca no máximo um da amostra). Estratificada: estratos pelo valor de `by` (`tags` → tupla ordenada das tags; outro campo → JSON canônico do valor no caminho, ou um marcador de ausência); quotas proporcionais pelo maior resto (empates pelo estrato de menor chave canônica), com mínimo de 1 por estrato quando `n` ≥ nº de estratos (o 1 é dado primeiro e o resto é dividido proporcionalmente ao tamanho restante); dentro do estrato, menor chave. Saída na ordem do arquivo. Motivo: base e head do PR precisam do mesmo recorte para o pareamento; uma semente aleatória exigiria guardá-la e mudaria a amostra inteira a cada caso novo. Alternativa descartada: usar `stats.seed` (mistura duas coisas e a amostra mudaria com o dataset).

**D6. Validação da `sample` no loader.** `stratified` sem `by`, `random` com `by` e `by` com sintaxe inválida (segmentos vazios ou com `[]`) viram `Issue`s no `DatasetError` apontando a config e o campo `dataset.sample.by`, junto com os demais erros da config. O contrato continua permissivo (sem mudança de schema).

**D7. Hash do recorte.** `load_suite(config_path, *, tags=())` aplica filtro e amostra depois de validar o dataset inteiro (um caso inválido fora do recorte continua sendo erro: o dataset é um só) e recalcula o hash só com os casos selecionados e as refs deles. `Dataset` ganha `total_cases`. Sem seleção, o objeto é o mesmo de hoje, e o teste de hash conhecido não muda. O `config_hash` já cobre `dataset.sample`; as tags da CLI aparecem no `dataset_hash`. Journal, cache, baseline hybrid e rescore usam o `dataset_hash` como hoje: um recorte diferente é recusado por eles do mesmo jeito que um dataset diferente.

**D8. CLI.** `cli_dataset.py` ganha `add`, `push`, `pull` e `diff`, com `--config/-c`, `--json`, `--remote/-r` (push/pull) e `--rev` (diff); `validate` ganha `--tag` e `total_cases`. `run` e `rescore` ganham `--tag` (lista, repetível). A saída do `dvc` vai para o stderr (o subprocess herda o stderr; o stdout do `dvc` é capturado e repassado ao stderr), para o `--json` continuar limpo. Códigos: 0, 1 (suíte inválida, não versionado, DVC ausente ou com erro, lado do diff inválido), 2 (uso).

**D9. Testes.** Unitários da seleção (propriedades com Hypothesis: determinismo, tamanho `min(n, total)`, estabilidade ao acrescentar um caso, mínimo por estrato), do diff e dos comandos com `FakeDvc`. Um teste de integração com remote local (`dvc init --no-scm`… em `tmp_path`) marcado `skipif` quando `dvc` não está no `PATH`: no CI ele é pulado, e nenhum teste usa rede.

## Risks / Trade-offs

- [O DVC não estar instalado no CI] → os comandos DVC só são exercitados com o fake no CI; o teste real roda em máquinas com DVC. Follow-up: instalar o DVC num job do CI.
- [`dvc get` de uma revisão sem cache local precisa do remote] → é o comportamento esperado; o erro do DVC é repassado.
- [O hash do recorte deixa de identificar a versão inteira do dataset] → o objetivo do `dataset_hash` é identificar o que foi avaliado (DS-03); a versão inteira é rastreável pelo `.dvc` no git. Registrado no ADR-0013.
- [Mudar o `n` ou o filtro muda o hash e o compare marca `dataset_changed`] → correto: o recorte avaliado mudou.
