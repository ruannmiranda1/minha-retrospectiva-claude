---
name: minha-retrospectiva
description: Monta a retrospectiva do ano da pessoa com o Claude Code, a partir do histórico que já está no computador dela (~/.claude). Sai uma página em formato de stories (toque para avançar, salvar cartões para o story) e um vídeo 1080×1920 com trilha de efeitos, pronto para Reels. Mostra tokens, horário de pico, conversas em paralelo, horas, palavras digitadas, dias e sequência, recorde, maior pedido, modelo do ano, skills, recibo, personalidade, uma nota escrita pelo Claude e um fecho com o @ da pessoa. Tudo roda na máquina, nada é enviado. Use quando a pessoa digitar /minha-retrospectiva ou pedir "minha retrospectiva com o Claude", "meu ano no Claude Code", "quantos tokens eu gastei este ano" ou "faz o vídeo da minha retrospectiva".
---

# minha-retrospectiva

Siga o `AGENTS.md` que está nesta mesma pasta (a da skill), do começo ao fim. Duas diferenças quando roda como skill:

- Rode os comandos a partir da pasta da skill (a deste `SKILL.md`), com caminhos completos.
- Grave a saída numa pasta da pessoa, não dentro da skill: acrescente `--saida ~/minha-retrospectiva` em todos os comandos (`python3 retrospectiva.py --saida ~/minha-retrospectiva coletar`, `... montar`, `node render/gravar.mjs --saida ~/minha-retrospectiva`). A nota do Claude vai em `~/minha-retrospectiva/nota.txt`.
