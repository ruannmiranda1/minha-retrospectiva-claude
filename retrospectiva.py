#!/usr/bin/env python3
"""Minha retrospectiva com Claude: coleta os números e monta a página animada.

  python3 retrospectiva.py coletar [--ano 2026] [--tz America/Sao_Paulo]
  python3 retrospectiva.py montar --arroba @seu.perfil [--palavra RETRO] [--balao "Faz tudo"] [--primeiro-pedido]

A pasta de saída é ./saida (ou a de --saida / RETRO_SAIDA). A nota do Claude, se existir, fica em <saida>/nota.txt.

Depois, para o vídeo: `npm install` e `node render/gravar.mjs` (veja o README).
Tudo roda no seu computador. Nada é enviado para lugar nenhum.
"""
import argparse
import base64
import datetime as dt
import json
import os
import subprocess
import sys

RAIZ = os.path.dirname(os.path.abspath(__file__))
SAIDA = os.environ.get("RETRO_SAIDA") or os.path.join(RAIZ, "saida")
FONTES = [
    ("Jakarta", "PlusJakartaSans.ttf", "truetype", "font/ttf", "200 800"),
    ("JetBrains Mono", "JetBrainsMono.woff", "woff", "font/woff", "100 900"),
]
# o que o wrapped.py guarda e não deve ir para uma página que a pessoa vai mostrar
PRIVADO = ("projetos", "nota")


def coletar(a):
    os.makedirs(SAIDA, exist_ok=True)
    py = sys.executable or "python3"
    base = [py, "-I"]
    w = base + [os.path.join(RAIZ, "coleta", "wrapped.py"), "coletar", "--saida", SAIDA, "--ano", str(a.ano), "--sem-codex"]
    e = base + [os.path.join(RAIZ, "coleta", "extras.py"), "--saida", os.path.join(SAIDA, "extras.json"), "--ano", str(a.ano)]
    if a.tz:
        w += ["--tz", a.tz]; e += ["--tz", a.tz]
    for cmd in (w, e):
        r = subprocess.run(cmd)
        if r.returncode:
            sys.exit(r.returncode)
    print(f"\nnúmeros em {SAIDA}/dados.json e {SAIDA}/extras.json")


def montar(a):
    try:
        with open(os.path.join(SAIDA, "dados.json"), encoding="utf-8") as fh:
            dados = json.load(fh)
        with open(os.path.join(SAIDA, "extras.json"), encoding="utf-8") as fh:
            extras = json.load(fh)
    except FileNotFoundError:
        print("faltam os números: rode antes `python3 retrospectiva.py coletar`", file=sys.stderr)
        sys.exit(2)
    for k in PRIVADO:
        dados.pop(k, None)
    if not a.primeiro_pedido:
        dados.pop("primeiro_prompt", None)
    nota = os.path.join(SAIDA, "nota.txt")
    if os.path.exists(nota):
        with open(nota, encoding="utf-8") as fh:
            dados["nota"] = fh.read().strip()[:600] or None
    dados.get("fonte", {}).pop("pasta", None)
    dados["extra"] = extras
    cfg_arq = os.path.join(SAIDA, "config.json")
    cfg = {}
    if os.path.exists(cfg_arq):
        with open(cfg_arq, encoding="utf-8") as fh:
            cfg = json.load(fh)
    for k in ("arroba", "palavra", "balao"):
        v = getattr(a, k)
        if v is not None:
            cfg[k] = v.strip()
    if cfg.get("arroba") and not cfg["arroba"].startswith("@"):
        cfg["arroba"] = "@" + cfg["arroba"]
    with open(cfg_arq, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=1)
    dados["fecho"] = cfg
    dados["autor"] = cfg.get("arroba", "")

    css = []
    for familia, arq, fmt, mime, pesos in FONTES:
        with open(os.path.join(RAIZ, "visual", "fontes", arq), "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode("ascii")
        css.append(f"@font-face{{font-family:'{familia}';font-style:normal;font-weight:{pesos};font-display:block;"
                   f"src:url(data:{mime};base64,{b64}) format('{fmt}');}}")
    with open(os.path.join(RAIZ, "visual", "template.html"), encoding="utf-8") as fh:
        html = fh.read()
    js = json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")
    html = html.replace("/*__FONTES__*/", "\n".join(css)).replace("/*__DADOS__*/null", js)
    saida = os.path.join(SAIDA, "retrospectiva.html")
    with open(saida, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"página: {saida}")
    if not cfg.get("arroba"):
        print("aviso: sem @ no fecho. Rode de novo com --arroba @seu.perfil", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description="minha retrospectiva com Claude")
    ap.add_argument("--saida", help="pasta de saída (padrão: ./saida)")
    sub = ap.add_subparsers(dest="passo", required=True)
    c = sub.add_parser("coletar", help="lê o histórico do Claude Code e grava só contagens")
    c.add_argument("--ano", type=int, default=dt.date.today().year)
    c.add_argument("--tz", help="fuso, ex. America/Sao_Paulo (padrão: o do sistema)")
    m = sub.add_parser("montar", help="monta saida/retrospectiva.html")
    m.add_argument("--arroba", help="o seu @, no fecho")
    m.add_argument("--palavra", help="palavra do 'Comente PALAVRA que eu te mando como gerar o seu' (vazio = sem chamada)")
    m.add_argument("--balao", help="texto do balão do maior pedido (padrão: Maior pedido)")
    m.add_argument("--primeiro-pedido", action="store_true", help="mostra o texto do seu primeiro pedido do ano (fica de fora por padrão)")
    a = ap.parse_args()
    if a.saida:
        global SAIDA
        SAIDA = os.path.abspath(os.path.expanduser(a.saida))
    {"coletar": coletar, "montar": montar}[a.passo](a)


if __name__ == "__main__":
    main()
