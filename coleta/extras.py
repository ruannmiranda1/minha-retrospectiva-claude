#!/usr/bin/env python3
"""Métricas da retrospectiva que o wrapped.py não calcula.

Lê o histórico local do Claude Code (~/.claude, ou CLAUDE_CONFIG_DIR) e grava só contagens:
nenhum texto de pedido, nenhum caminho de pasta, nenhum nome de projeto. Nada sai do computador.

  python3 coleta/extras.py --saida saida/extras.json [--ano 2026] [--tz America/Sao_Paulo]

Métricas:
  tokens          cada chamada à API conta uma vez (o log repete o mesmo uso em várias linhas
                  da mesma resposta); é o mínimo, porque o Claude Code apaga conversas antigas
  paralelo        o máximo de conversas diferentes que receberam pedido dentro de 30 minutos
  horas           pedidos a até 2 h um do outro contam como tempo corrido; bloco isolado soma 5 min
  palavras        o que a pessoa digitou: texto colado fica de fora, e um pedido tirado da
                  conversa conta no máximo 300 palavras
  maior_pedido    o pedido que mais disparou chamadas à API, somando os subagentes dele
  acoes           ferramentas chamadas, comandos de terminal, arquivos escritos e pastas de projeto
Só biblioteca padrão; Python 3.9 ou mais novo.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from collections import defaultdict

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9
    ZoneInfo = None

JANELA_PARALELO = 30 * 60
JANELA_USO = 2 * 3600
BLOCO_ISOLADO = 5 * 60
TETO_PALAVRAS_CONVERSA = 300
ESCRITA = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
RUIDO = re.compile(r"^\s*(<task-notification|<scheduled-wakeup|<background-task|<bash-std|<local-command|<system-reminder|\[Request interrupted|Caveat:)")
COLADO = re.compile(r"<pasted[\s\S]*?</pasted[^>]*>")
COMANDO = re.compile(r"<command-(?:name|message)>/?([^<]+)</command-")


def ts_de(valor):
    """Timestamp em segundos a partir de ISO-8601 ou de milissegundos."""
    if isinstance(valor, (int, float)):
        return valor / 1000 if valor > 1e11 else float(valor)
    if isinstance(valor, str):
        try:
            return dt.datetime.fromisoformat(valor.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def texto_digitado(conteudo):
    """O texto que a pessoa digitou num pedido do log, ou None se a linha não é um pedido."""
    if isinstance(conteudo, str):
        t = conteudo
    elif isinstance(conteudo, list) and conteudo and isinstance(conteudo[0], dict) and conteudo[0].get("type") == "text":
        t = conteudo[0].get("text") or ""
    else:
        return None
    if RUIDO.match(t):
        return None
    m = COMANDO.search(t)
    if m:
        return "/" + m.group(1).strip()
    return COLADO.sub(" ", t).strip()


def arquivos_jsonl(raiz):
    for pasta, _, nomes in os.walk(raiz):
        for n in nomes:
            if n.endswith(".jsonl"):
                yield os.path.join(pasta, n)


def coletar(base, ano, tz):
    inicio = dt.datetime(ano, 1, 1, tzinfo=tz).timestamp()
    fim = dt.datetime(ano + 1, 1, 1, tzinfo=tz).timestamp()
    no_ano = lambda t: t is not None and inicio <= t < fim

    pedidos = []                         # (ts, sessao, palavras, pasta)
    chamadas = {}                        # chave da chamada -> [uso total, saida, cache_lido, entrada_total, pedido]
    pedido_de_sessao = defaultdict(list)  # sessao -> [(ts, id do pedido)] para ligar subagentes
    acoes, bash, escritos = set(), 0, set()
    vistos = set()

    raiz = os.path.join(base, "projects")
    arquivos = sorted(arquivos_jsonl(raiz), key=lambda p: (os.sep + "subagents" + os.sep) in p)
    for arq in arquivos:
        sub = (os.sep + "subagents" + os.sep) in arq
        sessao_mae = arq.split(os.sep + "subagents" + os.sep)[0].rsplit(os.sep, 1)[-1] if sub else None
        atual = None
        try:
            fh = open(arq, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for linha in fh:
                if '"type":"assistant"' not in linha and '"type":"user"' not in linha:
                    continue
                try:
                    e = json.loads(linha)
                except ValueError:
                    continue
                uid = e.get("uuid")
                if uid:
                    if uid in vistos:
                        continue
                    vistos.add(uid)
                t = ts_de(e.get("timestamp"))
                msg = e.get("message") or {}
                if e.get("type") == "user":
                    if sub or e.get("isSidechain") or e.get("isMeta") or e.get("isCompactSummary"):
                        continue
                    texto = texto_digitado(msg.get("content"))
                    if texto is None or not no_ano(t):
                        continue
                    sessao = str(e.get("sessionId") or os.path.basename(arq)[:-6])
                    atual = uid or f"{arq}:{t}"
                    n = min(len(texto.split()), TETO_PALAVRAS_CONVERSA)
                    pedidos.append((t, sessao, n, e.get("cwd") or "", "conversa"))
                    pedido_de_sessao[sessao].append((t, atual))
                    continue
                # resposta do Claude
                if sub and atual is None and t is not None:
                    # o subagente soma no último pedido da conversa-mãe antes dele começar
                    cands = [p for p in pedido_de_sessao.get(sessao_mae, []) if p[0] <= t]
                    atual = max(cands)[1] if cands else None
                for b in msg.get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id") and no_ano(t):
                        if b["id"] in acoes:
                            continue
                        acoes.add(b["id"])
                        nome = b.get("name") or ""
                        if nome == "Bash":
                            bash += 1
                        if nome in ESCRITA:
                            caminho = (b.get("input") or {}).get("file_path") or (b.get("input") or {}).get("notebook_path")
                            if caminho:
                                escritos.add(str(caminho).lower())
                uso = msg.get("usage")
                if not uso or msg.get("model") == "<synthetic>" or not no_ano(t):
                    continue
                chave = e.get("requestId") or msg.get("id") or f"{arq}:{uid}"
                ent = (uso.get("input_tokens") or 0) + (uso.get("cache_read_input_tokens") or 0) + (uso.get("cache_creation_input_tokens") or 0)
                sai = uso.get("output_tokens") or 0
                velho = chamadas.get(chave)
                if velho is None or sai >= velho[1]:
                    chamadas[chave] = [ent + sai, sai, uso.get("cache_read_input_tokens") or 0, ent, velho[4] if velho else atual]

    # pedidos digitados no terminal que o log já não tem (conversas apagadas)
    hist = os.path.join(base, "history.jsonl")
    if os.path.exists(hist):
        das_conversas = sorted(p[0] for p in pedidos)
        import bisect
        with open(hist, encoding="utf-8", errors="replace") as fh:
            for linha in fh:
                try:
                    h = json.loads(linha)
                except ValueError:
                    continue
                t = ts_de(h.get("timestamp"))
                if not no_ano(t):
                    continue
                i = bisect.bisect_left(das_conversas, t - 5)
                if i < len(das_conversas) and das_conversas[i] <= t + 5:
                    continue
                texto = str(h.get("display") or "")
                pedidos.append((t, str(h.get("sessionId") or "historico"), len(texto.split()), h.get("project") or "", "historico"))

    pedidos.sort()
    if not pedidos:
        return None

    # em paralelo: conversas diferentes com pedido dentro da mesma janela
    max_par, a = 0, 0
    por_sessao = defaultdict(int)
    for b, p in enumerate(pedidos):
        por_sessao[p[1]] += 1
        while p[0] - pedidos[a][0] > JANELA_PARALELO:
            por_sessao[pedidos[a][1]] -= 1
            if por_sessao[pedidos[a][1]] == 0:
                del por_sessao[pedidos[a][1]]
            a += 1
        max_par = max(max_par, len(por_sessao))

    # horas: tempo corrido entre pedidos próximos
    seg, ant = 0.0, None
    for p in pedidos:
        salto = p[0] - ant if ant is not None else None
        seg += salto if salto is not None and salto <= JANELA_USO else BLOCO_ISOLADO
        ant = p[0]

    # tokens e o maior pedido
    tot = sai = lido = ent = 0
    por_pedido = defaultdict(lambda: [0, 0])
    for u, s, l, e_, ped in chamadas.values():
        tot += u; sai += s; lido += l; ent += e_
        if ped:
            por_pedido[ped][0] += 1
            por_pedido[ped][1] += u
    maior = max(por_pedido.values(), default=[0, 0])

    return {
        "versao": 1,
        "ano": ano,
        "gerado_em": dt.datetime.now(tz).isoformat(timespec="minutes"),
        "pedidos": len(pedidos),
        "tokens": {"total": tot, "saida": sai, "pct_cache": round(100 * lido / ent, 1) if ent else 0, "chamadas": len(chamadas)},
        "paralelo": {"max": max_par, "conversas": len({p[1] for p in pedidos})},
        "horas": {"estimadas": round(seg / 3600, 1)},
        "palavras": {"digitadas": sum(p[2] for p in pedidos)},
        "maior_pedido": {"chamadas": maior[0], "tokens": maior[1]},
        "acoes": {"total": len(acoes), "bash": bash, "arquivos_escritos": len(escritos),
                  "pastas": len({p[3].lower() for p in pedidos if p[3]})},
    }


def main():
    ap = argparse.ArgumentParser(description="métricas extras da retrospectiva (só contagens)")
    ap.add_argument("--saida", required=True)
    ap.add_argument("--ano", type=int, default=dt.date.today().year)
    ap.add_argument("--tz", help="fuso, ex. America/Sao_Paulo (padrão: o do sistema)")
    ap.add_argument("--home", help="pasta-mãe do .claude (padrão: a sua home)")
    a = ap.parse_args()
    tz = ZoneInfo(a.tz) if a.tz and ZoneInfo else dt.datetime.now().astimezone().tzinfo
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(a.home or os.path.expanduser("~"), ".claude")
    r = coletar(base, a.ano, tz)
    if not r:
        print(f"Não achei pedidos de {a.ano} em {base}. Rode num computador onde você usa o Claude Code, numa sessão local.", file=sys.stderr)
        sys.exit(3)
    os.makedirs(os.path.dirname(os.path.abspath(a.saida)), exist_ok=True)
    with open(a.saida, "w", encoding="utf-8") as fh:
        json.dump(r, fh, ensure_ascii=False, indent=1)
    print(f"ok: {a.saida} · {r['pedidos']} pedidos · {r['tokens']['total']} tokens · {r['acoes']['total']} ações")


if __name__ == "__main__":
    main()
