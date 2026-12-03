#!/usr/bin/env python3
"""claude-wrapped: a retrospectiva do seu ano com o Claude Code (e o Codex), montada a partir do histórico que já está
no seu computador.

Só biblioteca padrão. Nada sai da máquina: o script lê ~/.claude e ~/.codex, escreve um JSON e um HTML numa pasta sua.

  python3 wrapped.py coletar   -> <saida>/dados.json e <saida>/bruto.json (e um resumo no terminal)
  python3 wrapped.py montar    -> <saida>/claude-wrapped-<ano>.html (lê dados.json e, se houver, nota.txt)
  python3 wrapped.py           -> os dois, sem a nota

De onde vem o ano inteiro (o Claude Code apaga as conversas com mais de ~30 dias):
  ~/.claude/projects/**.jsonl    as conversas guardadas: tokens exatos, ferramentas, skills, pedidos
  ~/.claude/stats-cache.json     o resumo do /stats: tokens por modelo e atividade por dia desde o começo
  ~/.claude/history.jsonl        tudo que você digitou (a setinha pra cima)
  ~/.codex/sessions e archived_sessions, e o state_N.sqlite (as conversas do Codex que já saíram do disco)

Mais de uma máquina: rode `coletar --exportar bruto.json` em cada uma e, na principal, `coletar --juntar <bruto.json>`.

Projeto não oficial, sem vínculo com a Anthropic, a OpenAI ou o Spotify.
"""
import argparse
import base64
import bisect
import datetime as dt
import glob
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import webbrowser
from collections import Counter

VERSAO = "1.4.0"   # 1.4.0 (02/dez): salvar os cartões pra story (PNG 1080x1920) e o nome da IA certa pra quem só usa o Codex; 1.3.1: os nomes das 12 personalidades
AQUI = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
RAIZ = os.path.dirname(AQUI)

COMANDOS_NATIVOS = {
    "add-dir", "agents", "bashes", "btw", "buddy", "bug", "clear", "color", "compact", "config", "context", "continue",
    "copy", "cost", "desktop", "diff", "doctor", "effort", "exit", "export", "extra-usage", "fast", "feedback", "fork",
    "goal", "help", "hooks", "ide", "init", "insights", "install-github-app", "install-slack-app", "keybindings",
    "login", "logout", "mcp", "memory", "mobile", "model", "new", "output-style", "passes", "permissions", "plan",
    "plugin", "plugins", "pr-comments", "privacy-settings", "quit", "rate-limit-options", "recap", "release-notes",
    "reload-plugins", "reload-skills", "remote-control", "remote-env", "rename", "resume", "review", "rewind",
    "sandbox", "skills", "stats", "status", "statusline", "stickers", "tasks", "teleport", "terminal-setup", "theme",
    "think-back", "todos", "tui", "upgrade", "usage", "vim", "voice", "workflows",
}
LIXO_PREFIXOS = (
    "<local-command-stdout", "<command-stdout", "<local-command-caveat", "Caveat:", "[Request interrupted",
    "<system-reminder>", "<task-notification>", "<bash-input>", "<bash-stdout>", "<user-memory-input>",
)
GAP_SESSAO = 10 * 60  # segundos: pausa maior que isso não conta como tempo junto
USO_CLAUDE = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
USO_RESUMO = ("inputTokens", "outputTokens", "cacheCreationInputTokens", "cacheReadInputTokens")
PALAVRAS_POR_TOKEN = 0.75
PALAVRAS_POR_LIVRO = 62500  # 250 páginas

# Os tokens saem na mesma conta do /stats do Claude Code: a soma do uso gravado em cada linha de resposta das conversas
# (o stats-cache.json é essa soma já fechada por dia). Assim o número do wrapped bate com o que a pessoa vê no /stats;
# o Codex e as outras máquinas entram por cima. A mesma resposta ocupa mais de uma linha da conversa (uma por bloco:
# raciocínio, texto, ferramenta), todas com o mesmo uso, então esta conta é maior que a de respostas únicas.
CONTAGEM = "linha"

# as ferramentas do Codex entram com o nome da equivalente no Claude Code, pra personalidade valer para os dois
CODEX_TERMINAL = {"exec", "shell", "shell_command", "exec_command", "local_shell", "container.exec", "unified_exec", "write_stdin"}
CODEX_MAPA = {"apply_patch": "Edit", "update_plan": "TodoWrite", "web_search": "WebSearch", "view_image": "Read", "spawn_agent": "Agent"}
ID_CODEX = re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl(?:\.zst)?$")

# os nomes (1.3.1, 02/dez): "as 12 personalidades de vibecode", a partir do "rato de terminal" que o Felipe escolheu pra dele
PERSONALIDADES = {
    "forja": ("Rato de terminal", "Você e o Claude conversam pelo terminal. Pra você, um bom comando vale mais que mil cliques."),
    "lupa": ("Fiscal de código", "Antes de mexer em qualquer coisa, você manda o Claude ler tudo. Ninguém te pega de surpresa."),
    "caneta": ("Editor compulsivo", "Você não discute: reescreve. Arquivo aberto é arquivo mudado."),
    "biblioteca": ("Caçador de docs", "Você usa o Claude pra sair do computador e ir atrás da resposta certa."),
    "regencia": ("Maestro de agentes", "Você não trabalha com um Claude. Trabalha com uma orquestra deles."),
    "planta": ("Planejador ansioso", "Primeiro o plano, depois a obra. Nada começa sem a lista."),
    "madrugada": ("Coruja do deploy", "As suas melhores ideias chegam quando a casa já dormiu."),
    "primeiraluz": ("Galo do prompt", "Você abre o Claude antes do café esfriar."),
    "caixa": ("Colecionador de skills", "Uma skill pra cada coisa. E você usa todas."),
    "maratona": ("Maratonista de sessão", "Sessões longas, foco de quem não larga até terminar."),
    "tirocurto": ("Prompt relâmpago", "Entra, resolve, sai. Muitas conversas rápidas por dia."),
    "papolongo": ("Escritor de textão", "Você explica direitinho o que quer. O Claude agradece."),
}


# ---------------------------------------------------------------- leitura

def ler_ts(s):
    if not s:
        return None
    try:
        if isinstance(s, (int, float)):
            return dt.datetime.fromtimestamp(s / 1000 if s > 1e11 else s, tz=dt.timezone.utc)
        s = s.replace("Z", "+00:00")
        t = dt.datetime.fromisoformat(s)
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        return t
    except (ValueError, OSError, OverflowError, AttributeError):
        return None


def fuso(nome):
    if nome:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(nome)
        except Exception:  # sem tzdata (Windows) ou nome errado: cai no fuso do sistema
            print(f"aviso: fuso '{nome}' indisponível, usando o do sistema", file=sys.stderr)
    return dt.datetime.now().astimezone().tzinfo


def linhas_de(arq):
    """As linhas de um .jsonl. Uma conversa arquivada em .zst passa pelo zstd do Python 3.14 ou pelo do sistema."""
    if arq.endswith(".zst"):
        try:
            from compression import zstd  # Python 3.14+
        except ImportError:
            zstd = None
        if zstd is not None:
            try:
                with zstd.open(arq, "rt", encoding="utf-8", errors="ignore") as fh:
                    for linha in fh:
                        yield linha
            except (OSError, EOFError, zstd.ZstdError):
                pass
            return
        exe = shutil.which("zstd")
        if not exe:
            return
        p = subprocess.Popen([exe, "-dc", arq], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            for bruta in p.stdout:
                yield bruta.decode("utf-8", "ignore")
        finally:
            p.stdout.close()
            p.wait()
        return
    try:
        fh = open(arq, encoding="utf-8", errors="ignore")
    except OSError:
        return
    with fh:
        for linha in fh:
            yield linha


def texto_do_pedido(d):
    """Devolve (texto, comando) se a linha for um pedido digitado pela pessoa; senão None."""
    if d.get("type") != "user" or d.get("isSidechain") or d.get("isMeta") or d.get("promptSource") == "system":
        return None
    msg = d.get("message") or {}
    c = msg.get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return None
        c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    if not isinstance(c, str):
        return None
    t = c.strip()
    if not t or t.startswith(LIXO_PREFIXOS):
        return None
    cmd = None
    m = re.search(r"<command-name>/?([^<\s]+)</command-name>", t)
    if m:
        cmd = m.group(1).strip()
        args = re.search(r"<command-args>(.*?)</command-args>", t, re.S)
        t = "/" + cmd + ((" " + args.group(1).strip()) if args and args.group(1).strip() else "")
    t = re.sub(r"<[^>]{1,40}>", "", t).strip()
    return (t, cmd) if t else None


def texto_codex(t):
    """Um texto de pedido do Codex sem os blocos que o próprio Codex injeta; vazio se não sobrar nada da pessoa."""
    t = (t or "").strip()
    if "## My request for Codex:" in t:  # a extensão do editor manda o contexto da IDE antes do pedido
        t = t.split("## My request for Codex:", 1)[1].strip()
    if not t or re.match(r"^</?[A-Za-z_]+[\s>]", t) or t.startswith(("# AGENTS.md", "Codex could not read")):
        return ""
    return t


def texto_do_pedido_codex(p):
    """O que a pessoa digitou num pedido do Codex."""
    partes = []
    for c in p.get("content") or []:
        if isinstance(c, dict) and c.get("type") == "input_text":
            t = texto_codex(c.get("text"))
            if t:
                partes.append(t)
    return " ".join(partes).strip()


def comando_digitado(texto):
    """O nome do comando de um pedido que começa com barra (/skill argumentos); None se for caminho ou outra coisa."""
    m = re.match(r"^/([a-z][a-z0-9_-]*(?::[a-z][a-z0-9_-]*)*)(?:\s|$)", texto)
    return m.group(1) if m else None


def nome_modelo(m):
    m = (m or "").strip()
    b = m.lower()
    a = re.match(r"claude-(opus|sonnet|haiku|fable)-(\d+)(?:-(\d{1,2}))?(?:-|$|\[)", b)
    if a:
        return a.group(1).capitalize() + " " + a.group(2) + ("." + a.group(3) if a.group(3) else "")
    a = re.match(r"claude-(\d+)(?:-(\d))?-(opus|sonnet|haiku)", b)
    if a:
        return a.group(3).capitalize() + " " + a.group(1) + ("." + a.group(2) if a.group(2) else "")
    partes = b.split("-")
    if partes[0] == "gpt" and len(partes) > 1:
        return "GPT-" + partes[1] + "".join(" " + x.capitalize() for x in partes[2:] if x != "latest")
    return m or "?"


def nome_ferramenta(n):
    if n.startswith("mcp__"):
        partes = n.split("__")
        return "mcp · " + (partes[1] if len(partes) > 1 else n)
    return n


def mil(n):
    return f"{int(round(n)):,}".replace(",", ".")


def dec(x):
    return f"{x:.1f}".replace(".", ",")


def tokens_por_extenso(n):
    """64.800.000.000 -> '64,8 bilhões'."""
    for u, um, uns in ((10 ** 9, "bilhão", "bilhões"), (10 ** 6, "milhão", "milhões"), (1000, "mil", "mil")):
        if n >= u * 0.9995:
            a = n / u
            if a < 99.95:
                v = round(a, 1)
                s = dec(v)[:-2] if v == int(v) else dec(v)
            else:
                v = round(a)
                s = mil(v)
            return s + " " + (um if v < 2 else uns)
    return str(int(n))


def linhas(s):
    return (s.count("\n") + 1) if isinstance(s, str) and s else 0


def unir(intervalos):
    total = 0.0
    fim_atual = None
    ini_atual = None
    for a, b in sorted(intervalos):
        if fim_atual is None or a > fim_atual:
            if fim_atual is not None:
                total += fim_atual - ini_atual
            ini_atual, fim_atual = a, b
        else:
            fim_atual = max(fim_atual, b)
    if fim_atual is not None:
        total += fim_atual - ini_atual
    return total


def casa_com(trechos, texto):
    texto = (texto or "").lower()
    return any(e in texto for e in trechos)


# ---------------------------------------------------------------- o bruto: contagens que somam entre máquinas

# o ano inteiro: pedidos, conversas, chamadas e tokens. só das conversas guardadas (amostra): o resto.
SOMAS = ("arquivos", "conversas", "pedidos", "chamadas", "do_resumo", "palavras", "edicoes", "linhas", "subagentes", "seg_voce", "seg_agentes")
CONTAS = ("pedidos_dia", "tamanhos", "projetos", "skills", "ferramentas", "tool_dia", "modelos_msgs", "modelos_tokens", "tokens", "tokens_dia")


def bruto_vazio(ano):
    b = {"versao": VERSAO, "contagem": CONTAGEM, "ano": ano, "fontes": [], "pedidos_hora": [0] * 24, "primeiro": None, "mais_longa": 0.0, "amostra_desde": None}
    for k in SOMAS:
        b[k] = 0
    for k in CONTAS:
        b[k] = Counter()
    return b


def mais_cedo(a, b):
    return min(x for x in (a, b) if x) if (a or b) else None


def juntar(b, o):
    if o.get("ano") != b["ano"]:
        print(f"aviso: bruto de {o.get('ano')} não entra num wrapped de {b['ano']}", file=sys.stderr)
        return
    if o.get("contagem") != CONTAGEM:
        print(f"aviso: o bruto da versão {o.get('versao')} conta os tokens de outro jeito (sem a repetição das linhas); exporte de novo com a {VERSAO} pra somar igual ao /stats", file=sys.stderr)
    for k in SOMAS:
        b[k] += o.get(k) or 0
    for k in CONTAS:
        b[k].update(o.get(k) or {})
    b["pedidos_hora"] = [x + y for x, y in zip(b["pedidos_hora"], (o.get("pedidos_hora") or [0] * 24))]
    b["mais_longa"] = max(b["mais_longa"], o.get("mais_longa") or 0)
    b["amostra_desde"] = mais_cedo(b["amostra_desde"], o.get("amostra_desde"))
    b["fontes"] += o.get("fontes") or []
    candidato(b, o.get("primeiro"))


def candidato(b, p):
    """Fica o pedido mais antigo; um comando nativo solto (/model, /clear) só vale se não houver outro."""
    if not p:
        return
    a = b["primeiro"]
    if a is None or (a.get("nativo"), a["ts"]) > (p.get("nativo"), p["ts"]):
        b["primeiro"] = p


def registrar_pedido(b, tl, texto, cmd, projeto):
    dia = tl.date().isoformat()
    b["pedidos"] += 1
    b["pedidos_dia"][dia] += 1
    b["pedidos_hora"][tl.hour] += 1
    b["tamanhos"][str(len(texto))] += 1
    b["projetos"][os.path.basename((projeto or "").rstrip("/\\")) or "?"] += 1
    limpo = re.sub(r"\[(?:Pasted text|Image|Imagem)[^\]]{0,40}\]", " ", texto)  # o que o terminal põe no lugar de um colado
    curto = re.sub(r"\s+", " ", limpo).strip() or re.sub(r"\s+", " ", texto).strip()
    if len(curto) > 140:
        curto = curto[:137].rstrip() + "…"
    candidato(b, {"ts": tl.timestamp(), "data": dia, "texto": curto, "nativo": bool(cmd and cmd.lower() in COMANDOS_NATIVOS)})


def ler_resumo(base, ano):
    """O que o stats-cache.json do Claude Code sabe do ano, até o dia em que foi fechado (os dias dele são UTC).

    Devolve None se não houver resumo, ou: corte (o último dia fechado), modelos {id: (tokens do ano, por tipo no total,
    total)}, por_dia {dia: {id: tokens}}, atividade [(dia, conversas, chamadas)] e total (tokens do ano, como o resumo
    conta: linha a linha).
    """
    try:
        with open(os.path.join(base, "stats-cache.json"), encoding="utf-8") as fh:
            c = json.load(fh)
    except (OSError, ValueError):
        return None
    corte = str(c.get("lastComputedDate") or "") if isinstance(c, dict) else ""
    if not re.match(r"\d{4}-\d\d-\d\d$", corte) or not isinstance(c.get("modelUsage"), dict):
        return None
    a = str(ano)
    datado, do_ano, por_dia, com_data = Counter(), Counter(), {}, set()
    for x in c.get("dailyModelTokens") or []:
        if not isinstance(x, dict) or not isinstance(x.get("tokensByModel"), dict) or not str(x.get("date") or "") <= corte:
            continue
        com_data.add(x["date"])
        for m, v in x["tokensByModel"].items():
            v = int(v or 0)
            datado[m] += v
            if x["date"][:4] == a:
                do_ano[m] += v
                por_dia.setdefault(x["date"], Counter())[m] += v
    # o uso por dia começou a ser guardado depois do total por modelo: o que sobra não tem data. vai pro ano na
    # proporção das mensagens dos dias que só a atividade conhece.
    ativ = [x for x in c.get("dailyActivity") or [] if isinstance(x, dict) and re.match(r"\d{4}-\d\d-\d\d$", str(x.get("date") or "")) and x["date"] <= corte]
    fora = [x for x in ativ if x["date"] not in com_data]
    peso = sum(int(x.get("messageCount") or 0) for x in fora)
    if peso:
        frac = sum(int(x.get("messageCount") or 0) for x in fora if x["date"][:4] == a) / peso
    else:
        frac = 1.0 if str(c.get("firstSessionDate") or "")[:4] == a else 0.0
    modelos = {}
    for m in set(c["modelUsage"]) | set(do_ano):
        u = c["modelUsage"].get(m)
        tipos = [int(u.get(k) or 0) for k in USO_RESUMO] if isinstance(u, dict) else [0, 0, 0, 0]
        soma = sum(tipos)
        no_ano = do_ano[m] + max(0, soma - datado[m]) * frac
        if no_ano > 0:
            modelos[m] = (no_ano, tipos, soma)
    return {
        "corte": corte,
        "modelos": modelos,
        "por_dia": por_dia,
        "atividade": [(x["date"], int(x.get("sessionCount") or 0), int(x.get("toolCallCount") or 0)) for x in ativ if x["date"][:4] == a],
        "total": sum(v[0] for v in modelos.values()),
    }


def varrer_claude(base, b, ano, tz, excluir, automacao, ivs):
    """Lê o Claude Code de uma pasta .claude: as conversas, o resumo do ano e o histórico de pedidos."""
    arquivos = sorted(glob.glob(os.path.join(base, "projects", "**", "*.jsonl"), recursive=True))
    arquivos = [a for a in arquivos if not casa_com(excluir, a)]
    resumo = ler_resumo(base, ano)
    corte = resumo["corte"] if resumo else None
    pedidos = []  # (datetime local, texto, comando, projeto)
    msgs = {}  # id da resposta -> [dia local, dia UTC, modelo]
    uso = {}  # (dia local, dia UTC, modelo) -> [entrada, saída, cache escrito, cache lido], somado linha a linha
    linha_ate = 0  # o uso dos dias que o resumo já fechou
    chamadas = Counter()  # (dia local, dia UTC) -> ferramentas chamadas
    vistos_tool = set()
    vistos_texto = set()
    sessoes = {}  # conversa -> [tempo ativo, primeiro dia UTC]
    mais_antiga = None

    for arq in arquivos:
        sub = os.sep + "subagents" + os.sep in arq
        auto = casa_com(automacao, arq)
        tempos = []
        sessao_arq = None
        primeiro_dia = None
        for texto_linha in linhas_de(arq):
            if '"timestamp"' not in texto_linha:
                continue
            try:
                d = json.loads(texto_linha)
            except ValueError:
                continue
            t = ler_ts(d.get("timestamp"))
            if t is None:
                continue
            tl = t.astimezone(tz)
            if tl.year != ano:
                continue
            tipo = d.get("type")
            if tipo not in ("user", "assistant"):
                continue
            sessao_arq = sessao_arq or d.get("sessionId")
            tempos.append(t.timestamp())
            dia = tl.date().isoformat()
            dia_utc = t.astimezone(dt.timezone.utc).date().isoformat()
            primeiro_dia = primeiro_dia or dia_utc
            if tipo == "user" and not sub and not auto:
                p = texto_do_pedido(d)
                if p:
                    texto, cmd = p
                    pedidos.append((tl, texto, cmd, d.get("cwd") or ""))
                    if cmd and cmd.lower() not in COMANDOS_NATIVOS:
                        b["skills"][cmd.split(":")[-1]] += 1
            elif tipo == "assistant":
                msg = d.get("message") or {}
                mid = msg.get("id") or d.get("uuid")
                reg = msgs.get(mid)
                if reg is None:
                    mod = msg.get("model")
                    reg = msgs[mid] = [dia, dia_utc, nome_modelo(mod) if mod and mod != "<synthetic>" else None]
                u = msg.get("usage") or {}
                soma_uso = uso.setdefault((dia, dia_utc, reg[2]), [0, 0, 0, 0])
                for i, k in enumerate(USO_CLAUDE):  # cada linha soma o seu uso, como no /stats
                    v = int(u.get(k) or 0)
                    soma_uso[i] += v
                    if corte and dia_utc <= corte:
                        linha_ate += v
                for bl in msg.get("content") or []:
                    if isinstance(bl, dict) and bl.get("type") == "text" and not sub:
                        chave = (mid, bl.get("text", "")[:80])
                        if chave not in vistos_texto:
                            vistos_texto.add(chave)
                            b["palavras"] += len(bl.get("text", "").split())
                    if not isinstance(bl, dict) or bl.get("type") != "tool_use":
                        continue
                    bid = bl.get("id")
                    if bid in vistos_tool:
                        continue
                    vistos_tool.add(bid)
                    n = bl.get("name") or "?"
                    inp = bl.get("input") or {}
                    b["ferramentas"][nome_ferramenta(n)] += 1
                    chamadas[(dia, dia_utc)] += 1
                    if n == "Skill" and inp.get("skill"):
                        b["skills"][str(inp["skill"]).split(":")[-1]] += 1
                    elif n in ("Task", "Agent"):
                        b["subagentes"] += 1
                    elif n == "Edit":
                        b["edicoes"] += 1
                        b["linhas"] += linhas(inp.get("new_string"))
                    elif n == "MultiEdit":
                        b["edicoes"] += 1
                        b["linhas"] += sum(linhas(e.get("new_string")) for e in inp.get("edits") or [] if isinstance(e, dict))
                    elif n == "Write":
                        b["edicoes"] += 1
                        b["linhas"] += linhas(inp.get("content"))
                    elif n == "NotebookEdit":
                        b["edicoes"] += 1
                        b["linhas"] += linhas(inp.get("new_source"))
        if not tempos:
            continue
        tempos.sort()
        mais_antiga = mais_cedo(mais_antiga, dt.datetime.fromtimestamp(tempos[0], tz).date().isoformat())
        ativo = 0.0
        for x, y in zip(tempos, tempos[1:]):
            if y - x <= GAP_SESSAO:
                ativo += y - x
                if not sub and not auto:
                    ivs.append((x, y))
        b["seg_agentes"] += ativo
        if not sub:
            s = sessoes.setdefault(sessao_arq or arq, [0.0, primeiro_dia])
            s[0] += ativo
            s[1] = min(s[1], primeiro_dia)

    # o histórico de pedidos (a setinha pra cima) vai mais longe que as conversas: entra o que elas não têm
    hist = os.path.join(base, "history.jsonl")
    if os.path.exists(hist):
        das_conversas = sorted(p[0].timestamp() for p in pedidos)
        for texto_linha in linhas_de(hist):
            try:
                d = json.loads(texto_linha)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            t = ler_ts(d.get("timestamp"))
            texto = d.get("display")
            texto = texto.strip() if isinstance(texto, str) else ""
            proj = d.get("project") or ""
            if not t or not texto or casa_com(excluir, proj) or casa_com(automacao, proj):
                continue
            tl = t.astimezone(tz)
            if tl.year != ano:
                continue
            x = t.timestamp()
            i = bisect.bisect_left(das_conversas, x - 5)
            if i < len(das_conversas) and das_conversas[i] <= x + 5:  # o mesmo pedido já veio da conversa
                continue
            cmd = comando_digitado(texto)
            pedidos.append((tl, texto, cmd, proj))
            if cmd and cmd.lower() not in COMANDOS_NATIVOS:
                b["skills"][cmd.split(":")[-1]] += 1

    # o resumo só entra se souber mais que as conversas guardadas (quem nunca apaga conversa tem tudo nelas)
    if not resumo or resumo["total"] <= 0 or linha_ate >= 0.98 * resumo["total"]:
        corte = None
    else:
        for m, (no_ano, tipos, soma) in resumo["modelos"].items():
            partes = [no_ano * (t / soma) for t in tipos] if soma > 0 else [0, 0, 0, no_ano]
            nome = nome_modelo(m)
            b["modelos_tokens"][nome] += int(round(no_ano))
            b["tokens"]["claude_entrada"] += int(round(partes[0]))
            b["tokens"]["claude_saida"] += int(round(partes[1]))
            b["tokens"]["claude_cache"] += int(round(partes[2] + partes[3]))
            b["do_resumo"] += int(round(no_ano))
            for dia, por_modelo in resumo["por_dia"].items():
                if por_modelo.get(m):
                    b["tokens_dia"][dia] += int(por_modelo[m])
        for dia, n_conversas, n_chamadas in resumo["atividade"]:
            b["conversas"] += n_conversas
            b["chamadas"] += n_chamadas
            b["tool_dia"][dia] += n_chamadas

    for tl, texto, cmd, proj in pedidos:
        registrar_pedido(b, tl, texto, cmd, proj)
    for dia, dia_utc, mod in msgs.values():
        if mod and not (corte and dia_utc <= corte):
            b["modelos_msgs"][mod] += 1
    for (dia, dia_utc, mod), (ent, sai, cesc, cler) in uso.items():
        if corte and dia_utc <= corte:
            continue
        total = ent + sai + cesc + cler
        if mod:
            b["modelos_tokens"][mod] += total
        b["tokens"]["claude_entrada"] += ent
        b["tokens"]["claude_saida"] += sai
        b["tokens"]["claude_cache"] += cesc + cler
        b["tokens_dia"][dia] += total
    for (dia, dia_utc), n in chamadas.items():
        if corte and dia_utc <= corte:
            continue
        b["chamadas"] += n
        b["tool_dia"][dia] += n
    b["conversas"] += sum(1 for _, primeiro in sessoes.values() if not (corte and primeiro <= corte))
    b["mais_longa"] = max([b["mais_longa"]] + [s[0] / 3600 for s in sessoes.values()])
    b["amostra_desde"] = mais_cedo(b["amostra_desde"], mais_antiga)
    b["arquivos"] += len(arquivos)
    return len(arquivos), corte


def interessa_codex(linha):
    """As linhas grandes do Codex são saída de ferramenta e imagem: só abre o que o wrapped usa."""
    if len(linha) < 4000:
        return True
    cab = linha[:220]
    if '"response_item"' in cab:
        return '_output"' not in cab and ('"message"' in cab or '_call"' in cab)
    return '"session_meta"' in cab or '"turn_context"' in cab or '"token_usage_record"' in cab or '"token_count"' in cab


def uso_codex(u):
    """(entrada sem cache, cache, saída) de um uso do Codex, em que a entrada já inclui o cache."""
    ent = int(u.get("input_tokens") or 0)
    cache = int(u.get("cached_input_tokens") or 0)
    return [max(0, ent - cache), cache, int(u.get("output_tokens") or 0)]


def banco_codex(casa):
    """As conversas que o Codex registra no state_N.sqlite (id, tokens, modelo, data), inclusive as que saíram do disco."""
    bancos = glob.glob(os.path.join(casa, "state_*.sqlite"))
    if not bancos:
        return []

    def numero(p):
        m = re.search(r"state_(\d+)\.sqlite$", p)
        return int(m.group(1)) if m else -1

    try:
        import sqlite3
        con = sqlite3.connect(pathlib.Path(os.path.abspath(max(bancos, key=numero))).as_uri() + "?mode=ro", uri=True, timeout=3)
        try:
            cur = con.execute("select * from threads")
            colunas = [c[0] for c in cur.description]
            return [dict(zip(colunas, r)) for r in cur]
        finally:
            con.close()
    except Exception:  # sem sqlite, banco travado ou de outra versão: fica só com os arquivos
        return []


def varrer_codex(pastas, casa, b, ano, tz, excluir, automacao, ivs):
    """Lê as conversas do Codex (rollout-*.jsonl, ou .jsonl.zst das arquivadas) e, do banco dele, as que já saíram do
    disco. Devolve (arquivos lidos, conversas que vieram só do banco)."""
    arquivos = set()
    for pasta in pastas:
        for padrao in ("rollout-*.jsonl", "rollout-*.jsonl.zst"):
            arquivos.update(glob.glob(os.path.join(pasta, "**", padrao), recursive=True))
    respostas = set()
    contadas = set()  # ids das conversas que já entraram pelo arquivo
    lidos = 0
    for arq in sorted(arquivos):
        interativa = None  # o `codex exec` e os subagentes são automação: contam nos tokens, não nos pedidos
        pular = False
        projeto = ""
        modelo = None
        anterior = None
        contagem = []  # (dia, modelo, [entrada, cache, saída]) pelo acumulado da conversa
        registros = []  # o mesmo, pelo registro de cada resposta (versões novas), sem repetir resposta
        tempos = []
        pedidos = []
        palavras = 0
        ferramentas = []
        for linha in linhas_de(arq):
            if not interessa_codex(linha):
                continue
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            tipo = d.get("type")
            p = d.get("payload")
            if not isinstance(p, dict):
                continue
            if tipo == "session_meta":
                if interativa is None:
                    fonte = p.get("source")
                    interativa = not (p.get("originator") == "codex_exec" or fonte == "exec" or isinstance(fonte, dict))
                    projeto = str(p.get("cwd") or "")
                    if casa_com(excluir, projeto):
                        pular = True
                        break
                    if casa_com(automacao, projeto):
                        interativa = False
                continue
            if tipo == "turn_context":
                modelo = p.get("model") or modelo
                continue
            t = ler_ts(d.get("timestamp"))
            if t is None:
                continue
            tl = t.astimezone(tz)
            if tl.year != ano:
                continue
            dia = tl.date().isoformat()
            sub = p.get("type")
            if tipo == "token_usage_record":
                rid = p.get("response_id") or (arq, len(registros))
                if rid not in respostas and isinstance(p.get("usage"), dict):
                    respostas.add(rid)
                    registros.append((dia, modelo, uso_codex(p["usage"])))
                tempos.append(t.timestamp())
            elif tipo == "event_msg" and sub == "token_count":
                info = p.get("info") if isinstance(p.get("info"), dict) else {}
                tot = info.get("total_token_usage")
                if not isinstance(tot, dict):
                    continue
                atual = uso_codex(tot)
                delta = [x - y for x, y in zip(atual, anterior)] if anterior else None
                if delta is None or min(delta) < 0:  # conversa retomada ou compactada: vale o uso da última chamada
                    ult = info.get("last_token_usage")
                    delta = uso_codex(ult) if isinstance(ult, dict) else (atual if anterior is None else [0, 0, 0])
                anterior = atual
                if sum(delta) > 0:
                    contagem.append((dia, modelo, delta))
                tempos.append(t.timestamp())
            elif tipo == "response_item" and sub == "message":
                if p.get("role") == "user":
                    texto = texto_do_pedido_codex(p)
                    if texto:
                        pedidos.append((tl, texto))
                        tempos.append(t.timestamp())
                elif p.get("role") == "assistant":
                    for c in p.get("content") or []:
                        if isinstance(c, dict) and c.get("type") == "output_text":
                            palavras += len((c.get("text") or "").split())
            elif tipo == "response_item" and sub in ("function_call", "custom_tool_call", "local_shell_call", "web_search_call"):
                n = p.get("name") or {"local_shell_call": "local_shell", "web_search_call": "web_search"}.get(sub, "?")
                ferramentas.append((dia, n, str(p.get("input") or p.get("arguments") or "") if n == "apply_patch" else ""))
        m = ID_CODEX.search(arq)
        if pular:
            if m:
                contadas.add(m.group(1))  # a pessoa pediu pra pular: o banco também não traz
            continue
        usos = registros or contagem
        if not (usos or pedidos or ferramentas):
            continue
        lidos += 1
        if m and usos:
            contadas.add(m.group(1))
        for dia, mod, (ent, cache, sai) in usos:
            nome = nome_modelo(mod) if mod else "Codex"
            total = ent + cache + sai
            b["modelos_msgs"][nome] += 1
            b["modelos_tokens"][nome] += total
            b["tokens"]["codex_entrada"] += ent
            b["tokens"]["codex_cache"] += cache
            b["tokens"]["codex_saida"] += sai
            b["tokens_dia"][dia] += total
        for dia, n, patch in ferramentas:
            nome = "Bash" if n in CODEX_TERMINAL else CODEX_MAPA.get(n, "codex · " + n)
            b["ferramentas"][nome] += 1
            b["tool_dia"][dia] += 1
            b["chamadas"] += 1
            if nome == "Edit":
                b["edicoes"] += 1
                b["linhas"] += patch.count("\n+") + patch.count("\\n+")
            elif nome == "Agent":
                b["subagentes"] += 1
        tempos.sort()
        if tempos:
            b["amostra_desde"] = mais_cedo(b["amostra_desde"], dt.datetime.fromtimestamp(tempos[0], tz).date().isoformat())
        ativo = sum(y - x for x, y in zip(tempos, tempos[1:]) if y - x <= GAP_SESSAO)
        b["seg_agentes"] += ativo
        if interativa is not False:
            for tl, texto in pedidos:
                sk = re.match(r"^\$([a-z][a-z0-9-]{2,})", texto)  # no Codex, a skill é chamada com $nome
                if sk:
                    b["skills"][sk.group(1)] += 1
                registrar_pedido(b, tl, texto, None, projeto)
            b["palavras"] += palavras
            if pedidos:
                b["conversas"] += 1
                b["mais_longa"] = max(b["mais_longa"], ativo / 3600)
                ivs.extend((x, y) for x, y in zip(tempos, tempos[1:]) if y - x <= GAP_SESSAO)

    # o que o banco sabe e os arquivos não trouxeram: o total de tokens, o modelo, o dia e o primeiro pedido
    do_banco = 0
    for r in banco_codex(casa) if casa else []:
        tid, usados = r.get("id"), int(r.get("tokens_used") or 0)
        t = ler_ts(r.get("created_at_ms") or r.get("created_at"))
        projeto = str(r.get("cwd") or "")
        if not tid or tid in contadas or usados <= 0 or t is None or casa_com(excluir, projeto):
            continue
        tl = t.astimezone(tz)
        if tl.year != ano:
            continue
        do_banco += 1
        b["modelos_tokens"][nome_modelo(r.get("model")) if r.get("model") else "Codex"] += usados
        b["tokens"]["codex_sem_detalhe"] += usados
        b["tokens_dia"][tl.date().isoformat()] += usados
        fonte = str(r.get("source") or "")
        if fonte == "exec" or fonte.startswith("{") or casa_com(automacao, projeto):
            continue
        b["conversas"] += 1
        texto = texto_codex(r.get("first_user_message"))
        if texto:
            registrar_pedido(b, tl, texto, None, projeto)
    b["arquivos"] += lidos
    return lidos, do_banco


# ---------------------------------------------------------------- do bruto ao wrapped

def dois_algarismos(x):
    """65.123.456.789 -> 65.000.000.000: o número de um chute."""
    if x < 100:
        return int(round(x))
    e = 10 ** (int(math.floor(math.log10(x))) - 1)
    return int(round(x / e)) * e


def redondo(x):
    """137.512.000.000 -> 138.000.000.000 e 7.240.000 -> 7.200.000: o número como o cartão mostra (inteiro da unidade;
    abaixo de 10, uma casa)."""
    for u in (10 ** 9, 10 ** 6, 1000):
        if x >= u * 0.9995:
            a = x / u
            return int(math.floor(a * 10 + 0.5)) * u // 10 if a < 9.95 else int(math.floor(a + 0.5)) * u
    return int(round(x))


def jogo_dos_tokens(total):
    """A resposta (o total como o cartão mostra) e duas iscas de dois algarismos. A certa fica no meio ou no topo (muda
    de pessoa pra pessoa), nunca embaixo: quase todo mundo chuta pra menos, e a graça é descobrir que foi mais."""
    r = redondo(total)
    fatores = ((0.3, 3.2), (0.12, 0.4))[total % 2]
    opcoes = [r]
    for f in fatores + (0.5, 2.0, 5.0, 11.0):
        c = dois_algarismos(r * f)
        if len(opcoes) < 3 and c > 0 and all(abs(c - o) / max(c, o) > 0.3 for o in opcoes):
            opcoes.append(c)
    return sorted(opcoes), r


def fechar(b, tz):
    if not b["pedidos"]:
        print(f"não achei nenhum pedido seu de {b['ano']} no histórico", file=sys.stderr)
        sys.exit(2)
    ano = b["ano"]
    total_pedidos = b["pedidos"]
    por_dia = {dt.date.fromisoformat(k): v for k, v in b["pedidos_dia"].items()}
    dias = sorted(por_dia)
    maior, atual, fim_maior = 1, 1, dias[0]
    for x, y in zip(dias, dias[1:]):
        atual = atual + 1 if (y - x).days == 1 else 1
        if atual > maior:
            maior, fim_maior = atual, y
    dias_ativos = len(dias)

    dia_top, n_top = max(por_dia.items(), key=lambda kv: (kv[1], kv[0]))
    por_hora = b["pedidos_hora"]
    pico = max(range(24), key=lambda h: por_hora[h])
    turnos = {"madrugada": range(0, 6), "manhã": range(6, 12), "tarde": range(12, 18), "noite": range(18, 24)}
    turno = max(turnos, key=lambda k: sum(por_hora[h] for h in turnos[k]))

    # tokens: tudo que os modelos leram (entrada), releram (cache) e escreveram (saída)
    tk = b["tokens"]
    t_claude = tk["claude_entrada"] + tk["claude_saida"] + tk["claude_cache"]
    t_codex = tk["codex_entrada"] + tk["codex_saida"] + tk["codex_cache"] + tk["codex_sem_detalhe"]
    total = t_claude + t_codex
    quiz, resposta = jogo_dos_tokens(total)
    fontes = [f for f in ({"nome": "Claude Code", "tokens": t_claude}, {"nome": "Codex", "tokens": t_codex}) if f["tokens"] > 0]
    fontes.sort(key=lambda f: -f["tokens"])

    # modelos: pelo que cada um gastou de tokens (sem uso registrado, pelas respostas)
    peso = b["modelos_tokens"] if sum(b["modelos_tokens"].values()) else b["modelos_msgs"]
    tot_mod = sum(peso.values()) or 1
    lista_modelos = [
        {"nome": n, "msgs": b["modelos_msgs"].get(n, 0), "tokens": b["modelos_tokens"].get(n, 0), "pct": round(100 * v / tot_mod, 1)}
        for n, v in peso.most_common(4)
    ]

    # personalidade: proporções, pra valer igual num histórico de um mês ou de um ano
    ferramentas = b["ferramentas"]
    tot_tools = sum(ferramentas.values()) or 1

    def share(*nomes):
        return sum(ferramentas.get(n, 0) for n in nomes) / tot_tools

    mais_longa = b["mais_longa"]
    conversas_por_dia = b["conversas"] / max(dias_ativos, 1)
    tamanhos = sorted((int(k), v) for k, v in b["tamanhos"].items())
    meio, visto, tam_medio = sum(v for _, v in tamanhos) // 2, 0, 0
    for tam, v in tamanhos:
        visto += v
        if visto > meio:
            tam_medio = tam
            break
    noite = sum(por_hora[h] for h in (22, 23, 0, 1, 2, 3, 4)) / total_pedidos
    manha = sum(por_hora[h] for h in (5, 6, 7, 8)) / total_pedidos
    skills = Counter({k: v for k, v in b["skills"].items() if v > 0 and k.lower() not in COMANDOS_NATIVOS})
    distintas = len([k for k, v in skills.items() if v >= 2])
    usos_skill = sum(skills.values())
    web = ferramentas.get("WebSearch", 0) + ferramentas.get("WebFetch", 0)
    planos = sum(ferramentas.get(n, 0) for n in ("TodoWrite", "ExitPlanMode", "TaskCreate", "TaskUpdate"))
    edicoes, subagentes = b["edicoes"], b["subagentes"]
    sinais = {
        "forja": (share("Bash", "PowerShell") / 0.30, f"{round(100 * share('Bash', 'PowerShell'))}% das ferramentas foram comandos no terminal"),
        "lupa": (share("Read", "Grep", "Glob", "LS") / 0.32, f"{round(100 * share('Read', 'Grep', 'Glob', 'LS'))}% das ferramentas foram leitura e busca"),
        "caneta": (share("Edit", "MultiEdit", "Write", "NotebookEdit") / 0.18, f"{mil(edicoes)} edições em arquivos"),
        "biblioteca": (share("WebSearch", "WebFetch") / 0.04, f"{mil(web)} buscas e leituras na web"),
        "regencia": (share("Agent", "Task") / 0.02, f"{mil(subagentes)} subagentes chamados"),
        "planta": (share("TodoWrite", "ExitPlanMode", "TaskCreate", "TaskUpdate") / 0.06, f"{mil(planos)} listas e planos"),
        "madrugada": (noite / 0.16, f"{round(100 * noite)}% dos pedidos entre 22h e 5h"),
        "primeiraluz": (manha / 0.10, f"{round(100 * manha)}% dos pedidos antes das 9h"),
        "caixa": ((usos_skill / total_pedidos) / 0.08, f"{distintas} skills diferentes, {mil(usos_skill)} vezes"),
        "maratona": (mais_longa / 5, f"a mais longa: {dec(mais_longa)} horas de trabalho numa conversa"),
        "tirocurto": (conversas_por_dia / 8, f"{dec(conversas_por_dia)} conversas por dia, em média"),
        "papolongo": (tam_medio / 350, f"{mil(tam_medio)} caracteres por pedido, na mediana"),
    }
    pid = max(sinais, key=lambda k: sinais[k][0])
    nome_p, desc_p = PERSONALIDADES[pid]

    # horas: só as conversas ainda guardadas têm o tempo de cada mensagem. se elas não cobrem o ano, o ano sai por
    # estimativa, no ritmo dos pedidos (as horas da amostra x os pedidos do ano / os pedidos da amostra)
    desde = b["amostra_desde"] or dias[0].isoformat()
    pedidos_amostra = sum(v for k, v in b["pedidos_dia"].items() if k >= desde)
    h_voce, h_agentes = b["seg_voce"] / 3600, b["seg_agentes"] / 3600
    ano_inteiro = pedidos_amostra >= 0.97 * total_pedidos
    dias_amostra = len([k for k in b["pedidos_dia"] if k >= desde])
    estimativa = None
    if not ano_inteiro and pedidos_amostra >= 60 and dias_amostra >= 7 and h_voce >= 1:
        estimativa = int(round(min(h_voce * total_pedidos / pedidos_amostra, dias_ativos * 16.0)))

    primeiro = b["primeiro"]
    resumos = [f["resumo_ate"] for f in b["fontes"] if f.get("resumo_ate")]
    return {
        "versao": VERSAO,
        "ano": ano,
        "gerado_em": dt.datetime.now(tz).isoformat(timespec="minutes"),
        "fonte": {
            "pasta": b["fontes"][0]["pasta"] if b["fontes"] else "",
            "maquinas": len({f.get("maquina") or f["pasta"] for f in b["fontes"]}),
            "arquivos": b["arquivos"],
            "conversas": b["conversas"],
            "desde": dias[0].isoformat(),
            "ate": dias[-1].isoformat(),
            "resumo_ate": max(resumos) if resumos else None,  # até este dia, os tokens do Claude Code vêm do resumo
        },
        "primeiro_prompt": {"data": primeiro["data"], "texto": primeiro["texto"]},
        "dias": {
            "ativos": dias_ativos,
            "maior_sequencia": maior,
            "sequencia_fim": fim_maior.isoformat(),
            "por_dia": {d.isoformat(): n for d, n in sorted(por_dia.items())},
        },
        "tokens": {
            "total": total,
            "por_extenso": tokens_por_extenso(total),
            "entrada": tk["claude_entrada"] + tk["codex_entrada"],
            "cache": tk["claude_cache"] + tk["codex_cache"],
            "saida": tk["claude_saida"] + tk["codex_saida"],
            "sem_detalhe": tk["codex_sem_detalhe"],
            "do_resumo": b.get("do_resumo", 0),  # a parte que veio do resumo do /stats (o resto, das conversas)
            "fontes": fontes,
            "livros": int(round(total * PALAVRAS_POR_TOKEN / PALAVRAS_POR_LIVRO)),
            "quiz": quiz,
            "resposta": resposta,
        },
        "modelos": lista_modelos,
        "skills": [{"nome": n, "vezes": v} for n, v in skills.most_common(5)],
        "ferramentas": [{"nome": n, "vezes": v} for n, v in ferramentas.most_common(6)],
        "numeros": {
            "pedidos": total_pedidos,
            "conversas": b["conversas"],
            "chamadas": b["chamadas"],
            "modelos": len([1 for v in peso.values() if v > 0]),
            "projetos": len([k for k in b["projetos"] if k != "?"]),
            "tokens": total,
        },
        # o tempo de trabalho: uma hora conta quando há mensagem a menos de 10 min uma da outra. "trabalho" junta as
        # conversas principais (as que se sobrepõem contam uma vez); "agentes" soma cada conversa e subagente à parte
        "horas": {
            "trabalho": round(h_voce, 1),
            "agentes": round(h_agentes, 1),
            "desde": desde,
            "ano_inteiro": ano_inteiro,
            "estimativa_ano": estimativa,  # só quando as conversas guardadas não cobrem o ano
        },
        # só o que as conversas ainda guardadas dizem (não é o ano inteiro quando o Claude Code já apagou as antigas)
        "amostra": {
            "desde": b["amostra_desde"],
            "horas_com_voce": round(b["seg_voce"] / 3600, 1),
            "horas_dos_agentes": round(b["seg_agentes"] / 3600, 1),
            "palavras": b["palavras"],
            "edicoes": edicoes,
            "linhas": b["linhas"],
            "subagentes": subagentes,
        },
        "maior_dia": {
            "data": dia_top.isoformat(),
            "pedidos": n_top,
            "ferramentas": b["tool_dia"].get(dia_top.isoformat(), 0),
            "tokens": b["tokens_dia"].get(dia_top.isoformat(), 0),
        },
        "relogio": {"por_hora": por_hora, "pico": pico, "turno": turno},
        "projetos": [{"nome": n, "pedidos": v} for n, v in b["projetos"].most_common(3)],
        "personalidade": {"id": pid, "nome": nome_p, "descricao": desc_p, "sinal": sinais[pid][1]},
        "nota": None,
        "autor": "@ofelipemart",
    }


def coletar(args):
    tz = fuso(args.tz)
    ano = args.ano
    excluir = [e.lower() for e in (args.excluir or [])]
    automacao = [e.lower() for e in (args.automacao or [])]
    b = bruto_vazio(ano)
    ivs = []
    maquina = args.maquina or os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME") or "esta"
    homes = [os.path.expanduser(h) for h in (args.home or [])]
    if homes:
        pares = [(os.path.join(h, ".claude"), os.path.join(h, ".codex")) for h in homes]
    else:
        casa = os.path.expanduser("~")
        pares = [(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(casa, ".claude"), os.environ.get("CODEX_HOME") or os.path.join(casa, ".codex"))]
    if args.sem_claude and args.sem_codex:  # só juntar os brutos de outras máquinas
        pares = []
    for claude, codex in pares:
        n_claude, corte = (0, None) if args.sem_claude else varrer_claude(claude, b, ano, tz, excluir, automacao, ivs)
        n_codex, n_banco = (0, 0) if args.sem_codex else varrer_codex(
            [os.path.join(codex, "sessions"), os.path.join(codex, "archived_sessions")], codex, b, ano, tz, excluir, automacao, ivs)
        b["fontes"].append({"maquina": maquina, "pasta": claude, "arquivos": n_claude, "resumo_ate": corte, "codex": n_codex, "codex_banco": n_banco})
    for pasta in args.codex or []:
        n_codex, _ = varrer_codex([os.path.expanduser(pasta)], None, b, ano, tz, excluir, automacao, ivs)
        b["fontes"].append({"maquina": maquina, "pasta": pasta, "arquivos": 0, "resumo_ate": None, "codex": n_codex, "codex_banco": 0})
    b["seg_voce"] = unir(ivs)
    for arq in args.juntar or []:
        with open(arq, encoding="utf-8") as fh:
            juntar(b, json.load(fh))

    if args.exportar:  # só o bruto, pra somar noutra máquina
        texto = json.dumps(b, ensure_ascii=False)
        if args.exportar == "-":
            sys.stdout.write(texto + "\n")
        else:
            with open(args.exportar, "w", encoding="utf-8") as fh:
                fh.write(texto)
        return None

    dados = fechar(b, tz)
    os.makedirs(args.saida, exist_ok=True)
    with open(os.path.join(args.saida, "bruto.json"), "w", encoding="utf-8") as fh:
        json.dump(b, fh, ensure_ascii=False)
    caminho = os.path.join(args.saida, "dados.json")
    with open(caminho, "w", encoding="utf-8") as fh:
        json.dump(dados, fh, ensure_ascii=False, indent=1)
    resumo(dados, caminho)
    return dados


def resumo(d, caminho):
    n = d["numeros"]
    t = d["tokens"]
    f = d["fonte"]
    print(f"claude-wrapped {d['ano']} · {mil(f['conversas'])} conversas de {f['desde']} a {f['ate']} · {f['maquinas']} máquina(s)")
    print(f"  primeiro pedido ({d['primeiro_prompt']['data']}): {d['primeiro_prompt']['texto']}")
    print(f"  dias de uso: {d['dias']['ativos']} · maior sequência: {d['dias']['maior_sequencia']} (até {d['dias']['sequencia_fim']})")
    print(f"  tokens gastos: {t['por_extenso']} = {mil(t['total'])} ({' · '.join(x['nome'] + ' ' + mil(x['tokens']) for x in t['fontes'])})")
    print(f"    entrada {mil(t['entrada'])} · cache {mil(t['cache'])} · saída {mil(t['saida'])} · sem detalhe {mil(t['sem_detalhe'])} · jogo: {[tokens_por_extenso(q) for q in t['quiz']]} (certa: {tokens_por_extenso(t['resposta'])})")
    if t["do_resumo"]:
        print(f"    {mil(t['do_resumo'])} vêm do resumo do /stats (até {f['resumo_ate']}); o resto, das conversas guardadas, na mesma conta")
    h = d["horas"]
    print(f"  horas de trabalho: {dec(h['trabalho'])} (agentes somados: {dec(h['agentes'])}) desde {h['desde']}" + (f" · no ano, pelo ritmo dos pedidos: umas {mil(h['estimativa_ano'])}" if h["estimativa_ano"] else ""))
    print(f"  modelos: {', '.join(m['nome'] + ' ' + dec(m['pct']) + '%' for m in d['modelos'])} · skills: {', '.join(s['nome'] for s in d['skills'][:3])}")
    print(f"  maior dia: {d['maior_dia']['data']} ({d['maior_dia']['pedidos']} pedidos, {mil(d['maior_dia']['ferramentas'])} ferramentas, {mil(d['maior_dia']['tokens'])} tokens) · pico: {d['relogio']['pico']}h ({d['relogio']['turno']})")
    print(f"  pedidos: {mil(n['pedidos'])} · ferramentas chamadas: {mil(n['chamadas'])} · modelos: {n['modelos']} · projetos: {n['projetos']}")
    print(f"  personalidade: {d['personalidade']['nome']} ({d['personalidade']['sinal']})")
    print(f"dados: {caminho}")


# ---------------------------------------------------------------- montagem

FONTES = [
    ("Fraunces", "normal", "Fraunces.woff"),
    ("Fraunces", "italic", "Fraunces-Italic.woff"),
    ("Inter", "normal", "Inter.woff"),
    ("JetBrains Mono", "normal", "JetBrainsMono.woff"),
]


def montar(args):
    caminho = os.path.join(args.saida, "dados.json")
    if not os.path.exists(caminho):
        print("falta dados.json: rode antes `wrapped.py coletar`", file=sys.stderr)
        sys.exit(2)
    with open(caminho, encoding="utf-8") as fh:
        dados = json.load(fh)
    nota = args.nota or os.path.join(args.saida, "nota.txt")
    if os.path.exists(nota):
        with open(nota, encoding="utf-8") as fh:
            dados["nota"] = fh.read().strip()[:900] or None
    css = []
    for familia, estilo, arq in FONTES:
        p = os.path.join(RAIZ, "assets", "fonts", arq)
        if os.path.exists(p):
            with open(p, "rb") as fh:
                b64 = base64.b64encode(fh.read()).decode("ascii")
            css.append(
                f"@font-face{{font-family:'{familia}';font-style:{estilo};font-weight:100 900;font-display:block;"
                f"src:url(data:font/woff;base64,{b64}) format('woff');}}"
            )
    with open(os.path.join(RAIZ, "assets", "template.html"), encoding="utf-8") as fh:
        html = fh.read()
    js = json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")
    html = html.replace("/*__FONTES__*/", "\n".join(css)).replace("/*__DADOS__*/null", js)
    saida = os.path.join(args.saida, f"claude-wrapped-{dados['ano']}.html")
    with open(saida, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"wrapped: {saida}")
    if args.abrir:
        webbrowser.open(pathlib.Path(os.path.abspath(saida)).as_uri())
    return saida


def main():
    for fluxo in (sys.stdout, sys.stderr):  # no Windows o terminal nem sempre é UTF-8
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="a retrospectiva do seu ano com o Claude Code e o Codex")
    ap.add_argument("passo", nargs="?", default="tudo", choices=["coletar", "montar", "tudo"])
    ap.add_argument("--ano", type=int, default=dt.date.today().year)
    ap.add_argument("--saida", default=os.path.join(os.path.expanduser("~"), "claude-wrapped"))
    ap.add_argument("--home", action="append", help="pasta-mãe do .claude e do .codex (padrão: a sua home; pode repetir)")
    ap.add_argument("--codex", action="append", help="outra pasta com conversas do Codex, ex. um arquivo morto (pode repetir)")
    ap.add_argument("--sem-codex", action="store_true", help="não lê o Codex")
    ap.add_argument("--sem-claude", action="store_true", help="não lê o Claude Code (só o Codex)")
    ap.add_argument("--juntar", action="append", help="soma o bruto.json de outra máquina (pode repetir)")
    ap.add_argument("--exportar", help="grava só o bruto neste arquivo ('-' = na saída padrão) e para")
    ap.add_argument("--maquina", help="nome desta máquina no bruto (padrão: o do sistema)")
    ap.add_argument("--tz", help="fuso, ex. America/Sao_Paulo (padrão: o do sistema)")
    ap.add_argument("--excluir", action="append", help="pula pastas de projeto que contenham este trecho (pode repetir); não tira do resumo do ano")
    ap.add_argument("--automacao", action="append", help="pastas de projeto em que quem pede é um robô: contam nos tokens, não nos seus pedidos (pode repetir)")
    ap.add_argument("--nota", help="arquivo com a nota do Claude (padrão: <saida>/nota.txt)")
    ap.add_argument("--abrir", action="store_true", help="abre o wrapped no navegador no fim")
    args = ap.parse_args()
    if args.passo in ("coletar", "tudo"):
        if coletar(args) is None:
            return
    if args.passo in ("montar", "tudo"):
        montar(args)


if __name__ == "__main__":
    main()
