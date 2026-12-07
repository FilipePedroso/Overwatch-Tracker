"""Gera os arquivos do site que vêm do projeto:

- site/catalogo.json: o mesmo catálogo que a interface local recebe em
  /api/catalogo (servico.catalogo_web), com as URLs originais das imagens.
- site/config.js e owtracker/nuvem.json (capturador): URL do projeto Supabase,
  a chave pública (publishable/anon) e o endereço do site (SITE_URL), lidos do .env. A chave pública pode ir para o site: quem protege os dados é o
  RLS do banco. A service_role nunca entra aqui.

Uso:  python ferramentas/gerar_site.py
"""

import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from owtracker import catalogo, habilidades  # noqa: E402

SITE = RAIZ / "site"

# Filas que o banco da plataforma guarda (partidas.fila).
MODOS_FILA = ["Competitivo", "Partida Rápida"]
RESULTADOS = ["Vitória", "Derrota", "Empate"]


def gerar_catalogo():
    c = catalogo.carregar()
    saida = {
        "funcoes": [{"id": f["id"], "nome": f["nome"], "descricao": f["descricao"], "icone": f["icone_url"]}
                    for f in c["funcoes"]],
        "subfuncoes": [{"id": s["id"], "nome": s["nome"], "funcao": s["funcao"], "descricao": s["descricao"],
                        "icone": s["icone_url"]} for s in c["subfuncoes"]],
        "modos": [{"id": m["id"], "nome": m["nome"], "descricao": m["descricao"], "icone": m["icone_url"]}
                  for m in c["modos"]],
        "mapas": [{"id": m["id"], "nome": m["nome"], "nome_en": m["nome_en"], "modo": m["modo"],
                   "pais": m["pais"], "lancamento": m["lancamento"], "imagem": m["imagem_url"]}
                  for m in c["mapas"]],
        "herois": [{
            "id": h["id"], "nome": h["nome"], "nome_en": h["nome_en"], "funcao": h["funcao"],
            "subfuncao": h["subfuncao"], "descricao": h["descricao"], "nome_real": h["nome_real"],
            "local": h["local"], "vida": h["vida"], "armadura": h["armadura"], "escudo": h["escudo"],
            "novo": h["novo"], "retrato": h["retrato_url"],
            "habilidades": [{
                "id": a["id"], "nome": a["nome"] or a["nome_en"], "nome_en": a["nome_en"], "tipo": a["tipo"],
                "descricao": a["descricao"] or a["descricao_en"], "tecla": a["tecla"], "recarga": a["recarga"],
                "icone": a["icone_url"] or a.get("imagem_wiki_url"),
            } for a in h["habilidades"]],
            "rastreaveis": [{**r, "tecla_nome": habilidades.NOME_DA_TECLA[r["tecla"]]}
                            for r in habilidades.rastreaveis(h["id"])],
        } for h in c["herois"]],
        "modos_fila": MODOS_FILA,
        "resultados": RESULTADOS,
    }
    destino = SITE / "catalogo.json"
    destino.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"{destino.relative_to(RAIZ)}: {len(saida['herois'])} heróis, {len(saida['mapas'])} mapas")


def gerar_config():
    env = {}
    for linha in (RAIZ / ".env").read_text("utf-8").splitlines():
        m = re.match(r"^([A-Z_][A-Z0-9_]*)=(.*)$", linha.strip())
        if m:
            env[m.group(1)] = m.group(2).strip().strip("'\"")
    url, chave = env.get("SUPABASE_URL", "").rstrip("/"), env.get("SUPABASE_ANON_KEY", "")
    if not url or not chave:
        sys.exit("Preencha SUPABASE_URL e SUPABASE_ANON_KEY no .env.")
    if chave.startswith("sb_secret_") or "service_role" in chave:
        sys.exit("SUPABASE_ANON_KEY parece ser uma chave secreta: use a publishable/anon.")
    destino = SITE / "config.js"
    destino.write_text(
        "// Gerado por ferramentas/gerar_site.py. Chave pública (publishable): pode ficar no site.\n"
        f"window.CONFIG = {json.dumps({'url': url, 'chave': chave}, indent=2)};\n", "utf-8")
    print(f"{destino.relative_to(RAIZ)}: ok")
    site = env.get("SITE_URL", "").rstrip("/")
    if not site:
        print("aviso: SITE_URL vazio no .env (o capturador não terá o botão Abrir o site)")
    destino = RAIZ / "owtracker" / "nuvem.json"
    destino.write_text(json.dumps({"url": url, "chave": chave, "site": site and site + "/"}, indent=2) + chr(10), "utf-8")
    print(f"{destino.relative_to(RAIZ)}: ok")


if __name__ == "__main__":
    SITE.mkdir(exist_ok=True)
    gerar_catalogo()
    gerar_config()
