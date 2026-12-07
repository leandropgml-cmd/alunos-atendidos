# Alunos Atendidos

Painel de alunos atendidos (kits) por unidade, série e turma, com dados da API SMCE SAS.

- `index.html`: página do painel (GitHub Pages)
- `data.csv`: contagens por turma, sem nomes de alunos, atualizadas automaticamente

## Botão "Atualizar dados" do site

O botão dispara o workflow `atualiza.yml` direto pela API do GitHub e recarrega a página quando os dados novos são publicados (1 a 3 minutos).
Na primeira vez, o navegador pede um token do GitHub (fine-grained, só o repositório `alunos-atendidos`, permissão **Actions: Read and write**). O token fica guardado apenas naquele navegador; se expirar ou for recusado, o site pede outro.
