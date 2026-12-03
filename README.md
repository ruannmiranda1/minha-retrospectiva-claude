# Minha retrospectiva com Claude

O seu ano com o Claude Code num vídeo em pé (1080×1920, uns 1min45, com trilha de efeitos), pronto para Reels ou stories. São 15 cartões animados: tokens, horário de pico, conversas em paralelo, horas, palavras digitadas, dias e sequência, recorde num dia, maior pedido, modelo do ano, skills, o recibo do que o Claude fez, personalidade, pôster e fecho com o seu @.

Tudo roda no seu computador. Os scripts leem o histórico que o Claude Code já guarda em `~/.claude` e gravam só contagens: nenhum texto de pedido, nenhum nome de projeto, nenhum caminho de pasta vai para a página ou para o vídeo. Nada é enviado para lugar nenhum.

## Do jeito fácil: pelo Claude Code

1. Baixe este repositório (Code → Download ZIP, e descompacte) ou clone:

   ```bash
   git clone https://github.com/ruannmiranda1/minha-retrospectiva-claude.git
   ```

2. Abra o Claude Code dentro da pasta (no terminal, ou no aplicativo do Claude na aba Code, sessão local) e cole:

   ```
   Faz a minha retrospectiva seguindo o AGENTS.md desta pasta.
   ```

Ele confere o que falta instalar, levanta os seus números, faz três perguntas (o seu @, se o fecho tem chamada para comentar e o texto do balão do maior pedido), mostra as telas e grava o vídeo. Leva de 10 a 20 minutos.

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
- `montar` gera `saida/retrospectiva.html`, a página animada (toque para avançar). `--palavra` é a palavra do "Comente PALAVRA que eu te mando como gerar o seu"; sem ela, o fecho fica "Meu ano com o Claude" e o seu @. `--balao` troca o texto do balão do maior pedido.
- `npm run telas` grava um quadro de cada cartão em `saida/telas.jpg`, para conferir antes.
- `npm run video` grava `saida/minha-retrospectiva.mp4` e uma versão leve (`-leve.mp4`, uns 25 MB) para mandar pelo celular. `node render/gravar.mjs --sem-som` grava sem a trilha.

O navegador que grava o vídeo (Chrome headless) é baixado sozinho na primeira vez para `~/.cache/minha-retrospectiva`. Se você já tem um Chrome ou Chromium, aponte com `CHROME_PATH=/caminho/do/chrome`.

## O que é estimativa

- **Tokens e ações são o mínimo.** O Claude Code apaga conversas antigas, então só conta o que ainda está no disco. Cada chamada à API conta uma vez; por isso o número fica abaixo do `/stats`, que soma o mesmo uso em cada linha da resposta.
- **Horas:** pedidos a até 2 horas um do outro contam como tempo corrido; um pedido isolado soma 5 minutos.
- **Em paralelo:** conversas diferentes que receberam pedido dentro da mesma meia hora. Sessões automáticas (agendadas, SDK) entram na conta.
- **Palavras digitadas:** texto colado não conta, e um pedido tirado da conversa conta no máximo 300 palavras.
- **Pedidos, dias, sequência, recorde, relógio, modelos, skills e personalidade** vêm do `coleta/wrapped.py`.

## Antes de postar

- Veja o vídeo no celular do começo ao fim.
- Confira o seu @ no fecho.
- O vídeo mostra os nomes das suas 5 skills mais usadas. Se alguma tiver nome de cliente, troque antes (`visual/template.html`, cartão "Em repeat") ou peça ao Claude para tirar o cartão.

## Créditos

- `coleta/wrapped.py` e a base de `visual/template.html` (motor de cartões, fundo fluido, recibo, cartas) vêm do claude-wrapped, de @ofelipemart, licença MIT. O visual foi refeito: tipografia, paleta e cartões novos.
- Ideia do formato inspirada no kit de retrospectiva do @santoosaraujo. Nenhum código do kit está aqui: a coleta extra (`coleta/extras.py`), o gravador e a trilha (`render/`) foram escritos do zero.
- Fontes: Plus Jakarta Sans e JetBrains Mono, SIL Open Font License 1.1.
- Feito por [@ruanvamoo.ai](https://www.instagram.com/ruanvamoo.ai/). Claude e Claude Code são marcas da Anthropic; este projeto é independente, sem vínculo com a Anthropic.
