# Guia de rotulagem — piloto

Obrigado por participar! Você vai receber uma ficha (`ficha_avaliador_N.csv`) com 10 pull requests.
Para cada um, abra o link e preencha a coluna **rotulo** com uma das três opções.

| Rótulo | Quando usar |
|---|---|
| `ia` | O PR **declara** que IA participou da escrita do código |
| `sem_ia` | Não há nenhuma declaração de uso de IA |
| `duvida` | Há algo sobre IA, mas você não consegue decidir |

## O que conta como declaração de IA

- O PR foi aberto por uma conta de agente (ex.: **Copilot**, **devin-ai-integration**).
- O nome da branch indica um agente (ex.: `codex/...`, `copilot/...`, `cursor/...`).
- A descrição ou um commit diz que o código foi gerado com IA (ex.: "Generated with Claude Code",
  "Co-authored-by: Claude", "fiz com ajuda do ChatGPT").

Onde olhar: autor do PR (topo da página), descrição, aba **Commits** (abra as mensagens) e o nome
da branch (logo abaixo do título).

## O que NÃO conta

- PRs que **tratam** de IA, mas não foram feitos com ela (ex.: "Adiciona integração com a API do Gemini").
- Revisores automáticos que comentaram no PR (ex.: CodeRabbit): olhamos só quem **escreveu** o código.
- Suspeita sem declaração ("parece código de IA"): use `sem_ia`. Estudamos apenas uso declarado.

## Observações

Use a coluna **observacao** para qualquer dúvida, mesmo quando escolher `ia` ou `sem_ia`.
Essas anotações são o principal resultado do piloto: elas mostram onde este guia precisa melhorar.
