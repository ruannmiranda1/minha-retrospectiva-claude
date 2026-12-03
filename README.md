# Minha retrospectiva com Claude

O seu ano com o Claude Code de dois jeitos:

- **uma página em formato de stories**: toque para avançar, jogo dos tokens, nota escrita pelo Claude e "Salvar pra story" para levar os cartões para o Instagram;
- **um vídeo em pé** (1080×1920, uns 2 minutos, com trilha de efeitos), pronto para Reels.

Os cartões: tokens, horário de pico, conversas em paralelo, horas, palavras digitadas, dias e sequência, recorde num dia, maior pedido, modelo do ano, skills mais usadas, o recibo do que o Claude fez, personalidade, a nota do Claude, pôster e fecho com o seu @.

Tudo roda no seu computador. Os scripts leem o histórico que o Claude Code já guarda em `~/.claude` e gravam só contagens: nenhum nome de projeto, nenhum caminho de pasta e nenhum texto de pedido vai para a página ou para o vídeo (o primeiro pedido do ano só aparece se você pedir). Nada é enviado para lugar nenhum.

## Do jeito fácil: pelo Claude Code

Abra o Claude Code no computador (no terminal, ou no aplicativo do Claude, aba Code, sessão local) e cole:

```
Instala a skill do repositório https://github.com/ruannmiranda1/minha-retrospectiva-claude e verifica a segurança antes. Depois faz a minha retrospectiva.
```

O Claude lê o repositório, instala a skill `/minha-retrospectiva`, confere o que falta instalar, levanta os seus números, faz quatro perguntas (o seu @, se o fecho tem chamada para comentar, o texto do balão do maior pedido e se mostra o seu primeiro pedido), mostra as telas e grava o vídeo. Leva de 10 a 20 minutos. Nos próximos anos, é só digitar `/minha-retrospectiva`.

Sem instalar a skill: baixe este repositório (Code → Download ZIP), abra o Claude Code dentro da pasta e cole `Faz a minha retrospectiva seguindo o AGENTS.md desta pasta.`

## Na mão

Precisa de Python 3.9+, Node 20+ e FFmpeg.

```bash
python3 retrospectiva.py coletar
```

```bash
python3 retrospectiva.py montar --arroba @seu.perfil --palavra RETRO
```

```bash
npm install
```

```bash
npm run telas
```

```bash
npm run video
```

- `coletar` grava `saida/dados.json` e `saida/extras.json` (só contagens). Opções: `--ano 2026`, `--tz America/Sao_Paulo`.
- Escreva, se quiser, a nota do Claude em `saida/nota.txt` (até 400 caracteres). Vira o cartão "Uma nota do Claude".
- `montar` gera `saida/retrospectiva.html`, a página interativa. `--palavra` é a palavra do "Comente PALAVRA que eu te mando como gerar o seu"; sem ela, o fecho fica "Meu ano com o Claude" e o seu @. `--balao` troca o texto do balão do maior pedido. `--primeiro-pedido` mostra o texto do seu primeiro pedido do ano.
- `npm run telas` grava um quadro de cada cartão do vídeo em `saida/telas.jpg`, para conferir antes (`node render/gravar.mjs --telas --pagina` mostra os da página).
- `npm run video` grava `saida/minha-retrospectiva.mp4` e uma versão leve (`-leve.mp4`, uns 25 MB) para mandar pelo celular. `node render/gravar.mjs --sem-som` grava sem a trilha.
- Outra pasta de saída: `python3 retrospectiva.py --saida ~/minha-retrospectiva coletar` (e o mesmo `--saida` no `montar` e no `gravar.mjs`).

O navegador que grava o vídeo (Chrome headless) é baixado sozinho na primeira vez para `~/.cache/minha-retrospectiva`. Se você já tem um Chrome ou Chromium, aponte com `CHROME_PATH=/caminho/do/chrome`.

## O que é estimativa

- **Tokens e ações são o mínimo.** O Claude Code apaga conversas antigas, então só conta o que ainda está no disco. Cada chamada à API conta uma vez; por isso o número fica abaixo do `/stats`, que soma o mesmo uso em cada linha da resposta. Não serve para calcular custo: a maior parte é releitura do cache.
- **Horas:** pedidos a até 2 horas um do outro contam como tempo corrido; um pedido isolado soma 5 minutos.
- **Em paralelo:** conversas diferentes que receberam pedido dentro da mesma meia hora. Sessões automáticas (agendadas, SDK) entram na conta.
- **Palavras digitadas:** texto colado não conta, e um pedido tirado da conversa conta no máximo 300 palavras.

Para o ano que vem ficar completo, aumente o tempo que o Claude Code guarda as conversas: `"cleanupPeriodDays": 400` no `~/.claude/settings.json`.

## Antes de postar

- Veja o vídeo no celular do começo ao fim e confira o seu @ no fecho.
- O vídeo mostra os nomes das suas 5 skills mais usadas. Se alguma tiver nome de cliente, troque antes (`visual/template.html`, cartão "Em repeat") ou peça ao Claude para tirar o cartão.
- Para postar a página, use as imagens do "Salvar pra story" ou o vídeo, não o arquivo HTML.

## Créditos

- Feito por [@ruanvamoo.ai](https://www.instagram.com/ruanvamoo.ai/), da VAMOO AI.
- Fontes: Plus Jakarta Sans e JetBrains Mono, SIL Open Font License 1.1 (`visual/fontes/OFL.txt`).
- Licença MIT (`LICENSE`).
- Claude e Claude Code são marcas da Anthropic. Este projeto é independente, sem vínculo com a Anthropic.
