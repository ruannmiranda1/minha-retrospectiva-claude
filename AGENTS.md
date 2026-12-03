# Para o agente: fazer a retrospectiva da pessoa

Esta pasta gera "Minha retrospectiva com Claude": um vídeo 1080×1920 com os números do ano da pessoa no Claude Code. Quando ela pedir a retrospectiva, siga os passos abaixo do começo ao fim, sozinho. Fale na língua dela, em frases curtas. Só pare onde está escrito **PERGUNTE**.

## 0. Lugar certo

Só funciona no Claude Code rodando no computador da pessoa (terminal, ou aba Code do aplicativo em sessão local): os números saem do `~/.claude` dela. Se você não consegue rodar comandos nem ler arquivos deste computador (chat comum, celular, sessão na nuvem), explique em duas linhas e peça para abrir o Claude Code localmente nesta pasta. Pare.

## 1. Ferramentas

Rode `python3 --version` (3.9+; no Windows, `python` ou `py`), `node --version` (20+) e `ffmpeg -version`. Se faltar algo, **PERGUNTE** se pode instalar e instale:

- macOS: `brew install python node ffmpeg` (sem Homebrew, peça o ok para instalar por https://brew.sh)
- Windows: `winget install -e --id Python.Python.3.12`, `winget install -e --id OpenJS.NodeJS.LTS`, `winget install -e --id Gyan.FFmpeg`
- Linux: pelo gerenciador de pacotes, conferindo Node 20+

Depois, nesta pasta: `npm install`.

## 2. Números

```bash
python3 retrospectiva.py coletar
```

- Leva de um a dois minutos num histórico grande. Se terminar dizendo que não achou pedidos, repasse a explicação e pare.
- Mostre um resumo curto a partir de `saida/dados.json` e `saida/extras.json`: pedidos, dias ativos, maior sequência, recorde num dia, tokens (`extras.tokens.total`), horas (`extras.horas.estimadas`), palavras digitadas e o maior pedido.
- **Não abra, não mostre e não envie** o conteúdo de `~/.claude`. Só os dois JSON de contagens interessam.

## 3. Três perguntas, de uma vez só (**PERGUNTE**)

1. Qual é o seu @? (vai no fecho)
2. O fecho tem chamada "Comente PALAVRA que eu te mando como gerar o seu"? Se sim, qual palavra?
3. O que escrever no balão do "maior pedido"? (uma palavra ou frase curta; o padrão é "Maior pedido")

## 4. Montar e conferir

```bash
python3 retrospectiva.py montar --arroba "<@>" --palavra "<PALAVRA ou vazio>" --balao "<texto>"
```

```bash
npm run telas
```

- Abra `saida/telas.jpg` (macOS: `open`, Windows: `start`, Linux: `xdg-open`) e olhe você também: texto estourando a borda, número encavalado, cartão vazio. Se algo quebrou, ajuste o tamanho da fonte do cartão em `visual/template.html` e rode `montar` e `telas` de novo.
- Confira o cartão "Em repeat": se alguma das 5 skills tiver nome de cliente, de empresa ou de pessoa, avise e ofereça trocar o nome ou tirar o cartão.
- **PERGUNTE** se pode gravar o vídeo ou se ela quer algum ajuste.

## 5. Gravar

```bash
npm run video
```

Leva alguns minutos (são uns 3 mil quadros). Na primeira vez, baixa o navegador headless. Sem som: `node render/gravar.mjs --sem-som`.

## 6. Entregar

Diga onde estão `saida/minha-retrospectiva.mp4` e `saida/minha-retrospectiva-leve.mp4` (a leve, uns 25 MB, é para mandar pelo celular), com a duração. Lembre de conferir antes de postar: o @ certo, o vídeo visto no celular do começo ao fim, nenhum nome de cliente na tela. Tokens e ações aparecem como mínimo e horas como estimativa (ver README).

## Regras

- Só entra na tela número que está nos JSON de `saida/`. Não invente nem arredonde para cima.
- Não publique, não envie e não suba nada de `saida/` para lugar nenhum.
- Mudou visual ou texto de cartão? É em `visual/template.html`; os números chegam pelo objeto `D` (`D.extra`, `D.fecho`).
