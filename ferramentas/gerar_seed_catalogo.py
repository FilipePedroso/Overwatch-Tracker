"""Gera supabase/seed/catalogo.sql a partir de owtracker/referencia/*.json.

O SQL é idempotente (insert ... on conflict do update): rodar de novo depois de
atualizar a referência só atualiza o catálogo no Supabase.

Uso:  python ferramentas/gerar_seed_catalogo.py
Depois: python ferramentas/supabase_banco.py --seed
"""

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from owtracker import catalogo  # noqa: E402

DESTINO = RAIZ / "supabase" / "seed" / "catalogo.sql"


def literal(valor):
    if valor is None:
        return "null"
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, (int, float)):
        return str(valor)
    return "'" + str(valor).replace("'", "''") + "'"


def upsert(tabela, colunas, chave, linhas):
    if not linhas:
        return ""
    valores = ",\n".join("    (" + ", ".join(literal(v) for v in linha) + ")" for linha in linhas)
    atualizar = ", ".join(f"{c} = excluded.{c}" for c in colunas if c not in chave)
    return (f"insert into public.{tabela} ({', '.join(colunas)}) values\n{valores}\n"
            f"on conflict ({', '.join(chave)}) do update set {atualizar};\n\n")


def main():
    c = catalogo.carregar()
    estatisticas = json.loads((catalogo.PASTA / "estatisticas.json").read_text("utf-8"))
    partes = ["-- Gerado por ferramentas/gerar_seed_catalogo.py. Não editar à mão.\n",
              "begin;\n\n"]
    partes.append(upsert("funcoes", ["id", "nome", "nome_en", "descricao", "icone_url"], ["id"], [
        (f["id"], f["nome"], f["nome_en"], f["descricao"], f["icone_url"]) for f in c["funcoes"]]))
    partes.append(upsert(
        "subfuncoes", ["id", "funcao_id", "nome", "nome_en", "descricao", "descricao_en", "icone_url"],
        ["id"], [(s["id"], s["funcao"], s["nome"], s["nome_en"], s["descricao"], s["descricao_en"],
                  s["icone_url"]) for s in c["subfuncoes"]]))
    partes.append(upsert(
        "herois", ["id", "nome", "nome_en", "funcao_id", "subfuncao_id", "descricao", "nome_real",
                   "local", "vida", "armadura", "escudo", "novo", "retrato_url"],
        ["id"], [(h["id"], h["nome"], h["nome_en"], h["funcao"], h["subfuncao"], h["descricao"],
                  h["nome_real"], h["local"], h["vida"], h["armadura"], h["escudo"], bool(h["novo"]),
                  h["retrato_url"]) for h in c["herois"]]))
    habilidades, vistas = [], set()
    for h in c["herois"]:
        for i, a in enumerate(h["habilidades"]):
            if (h["id"], a["id"]) in vistas:  # mesmo critério do app local (INSERT OR IGNORE)
                continue
            vistas.add((h["id"], a["id"]))
            habilidades.append((h["id"], a["id"], i, (a["nome"] or a["nome_en"] or a["id"]).strip(), a["nome_en"], a["tipo"],
                                a["descricao"], a["descricao_en"], a["tecla"], a["recarga"],
                                a["duracao"], a["custo_suprema"], a["icone_url"],
                                a.get("imagem_wiki_url")))
    partes.append(upsert(
        "habilidades", ["heroi_id", "id", "ordem", "nome", "nome_en", "tipo", "descricao",
                        "descricao_en", "tecla", "recarga", "duracao", "custo_suprema", "icone_url",
                        "imagem_wiki_url"], ["heroi_id", "id"], habilidades))
    partes.append(upsert("modos_mapa", ["id", "nome", "nome_en", "descricao", "icone_url"], ["id"], [
        (m["id"], m["nome"], m["nome_en"], m["descricao"], m["icone_url"]) for m in c["modos"]]))
    partes.append(upsert(
        "mapas", ["id", "nome", "nome_en", "modo_id", "pais", "local_en", "lancamento", "imagem_url"],
        ["id"], [(m["id"], m["nome"], m["nome_en"], m["modo"], m["pais"], m["local_en"],
                  m["lancamento"] or None, m["imagem_url"]) for m in c["mapas"]]))
    # Definições conhecidas do painel do Tab: só entram as que ainda não existem
    # (rótulos aprendidos no jogo não são sobrescritos).
    defs = [(heroi_id, e["chave"], e["rotulo"], e["tipo"], i)
            for heroi_id, lista in estatisticas.items() for i, e in enumerate(lista)]
    if defs:
        valores = ",\n".join("    (" + ", ".join(literal(v) for v in d) + ")" for d in defs)
        partes.append("insert into public.estatistica_def (heroi_id, chave, rotulo, tipo, ordem) "
                      f"values\n{valores}\non conflict (heroi_id, chave) do nothing;\n\n")
    partes.append("commit;\n")
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_text("".join(partes), "utf-8")
    print(f"{DESTINO.relative_to(RAIZ)}: {len(c['herois'])} heróis, {len(habilidades)} habilidades, "
          f"{len(c['mapas'])} mapas, {len(defs)} estatísticas")


if __name__ == "__main__":
    main()
