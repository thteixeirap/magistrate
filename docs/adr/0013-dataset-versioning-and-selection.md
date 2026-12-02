# 0013. Versionamento do dataset com DVC e seleção determinística de casos

- **Status:** Aceito
- **Data:** 2026-12-02
- **Change:** `openspec/changes/dvc-dataset-versioning`

## Contexto e problema

O dataset de uma suíte vivia só no git e era sempre avaliado inteiro. O PRD pede datasets
versionados com DVC e remote configurável (DS-05) e curadoria por tag e amostra estratificada
(DS-06), para rodar um recorte barato no PR sem perder a comparação pareada.

## Critérios de decisão

- Não inflar as dependências de um pacote enxuto com o DVC e os clientes de nuvem.
- Base e head de um PR têm que escolher os mesmos casos, sem estado guardado.
- O `dataset_hash` tem que continuar identificando exatamente o que foi avaliado (DS-03).
- Nenhum teste usa rede nem exige o DVC.

## Decisão

1. **DVC como CLI externa, atrás de uma porta (D1).** `magistrate/dvc.py` chama o `dvc` do `PATH`
   por subprocess (`add`, `push`, `pull`, `get`) através de `DvcRunner`; os testes injetam um
   executor falso. Sem `dvc`, o erro diz como instalar (`dvc[s3]`, `dvc[gs]`). A saída do `dvc`
   vai para o stderr, para o `--json` ficar limpo.
2. **O remote só existe no DVC (D2).** URL e credenciais ficam em `.dvc/config` e no ambiente; o
   Magistrate só repassa `--remote`. Sem campo novo em `SuiteConfig`.
3. **Diff pelo conteúdo parseado (D4).** Os casos são comparados por `id`, na forma que entra no
   hash; a revisão do git é obtida com `dvc get`, que também lê datasets guardados no git.
4. **Seleção determinística por hash do `id`, sem semente (D5).** A chave de ordem é o SHA-256
   do `id`. A amostra aleatória são os `n` menores (min-hash: um caso novo troca no máximo um). A
   estratificada divide `n` entre os estratos pelo maior resto, com pelo menos 1 por estrato
   quando cabe. O resultado mantém a ordem do arquivo.
5. **Hash do recorte (D7).** O dataset inteiro é validado; o `dataset_hash` é recalculado só com
   os casos selecionados e os arquivos que eles referenciam. Sem seleção, o hash não muda.

## Opções descartadas

- `dvc` como dependência ou a API `dvc.api`: dezenas de pacotes e clientes de nuvem num pacote
  enxuto; o `dvc get` já cobre a leitura de uma revisão.
- Campo `dataset.remote` na config: duplicaria o que o DVC guarda e mudaria o contrato.
- `git show REV:path` para o diff: não resolve datasets guardados no DVC.
- Semente aleatória (inclusive `stats.seed`): exigiria guardá-la e mudaria a amostra inteira a
  cada caso novo.

## Consequências

- O `dataset_hash` de uma run recortada não identifica a versão inteira do dataset, e sim o que
  foi avaliado; a versão inteira é rastreável pelo arquivo `.dvc` no git. Mudar `n` ou as tags
  muda o hash e o compare marca `dataset_changed`, o que é o correto.
- O `rescore` precisa das mesmas `--tag` da run de origem.
- No CI o DVC não está instalado: só o fake é exercitado lá; o teste com remote local roda onde
  há `dvc`. Rodar o DVC na Action fica como follow-up.
- `magistrate-contracts` não muda.
