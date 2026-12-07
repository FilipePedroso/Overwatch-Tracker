"""Aplica as migrações (supabase/migrations) e o seed no banco do Supabase.

Lê a conexão do .env (SUPABASE_PROJECT_REF e SUPABASE_DB_PASSWORD) e registra
cada migração em supabase_migrations.schema_migrations, a mesma tabela da
Supabase CLI: se um dia a CLI for usada, ela vê o que já foi aplicado.

Uso:
    python ferramentas/supabase_banco.py            aplica as migrações pendentes
    python ferramentas/supabase_banco.py --seed     ... e depois o seed do catálogo
    python ferramentas/supabase_banco.py --status   só lista o que já foi aplicado

Precisa de psycopg2 (pip install psycopg2-binary).
"""

import argparse
import re
import sys
from pathlib import Path

import psycopg2

RAIZ = Path(__file__).resolve().parent.parent
MIGRACOES = RAIZ / "supabase" / "migrations"
SEED = RAIZ / "supabase" / "seed" / "catalogo.sql"


def ler_env():
    arquivo = RAIZ / ".env"
    if not arquivo.exists():
        sys.exit("Falta o arquivo .env (copie de .env.example e preencha).")
    valores = {}
    for linha in arquivo.read_text("utf-8").splitlines():
        m = re.match(r"^([A-Z_][A-Z0-9_]*)=(.*)$", linha.strip())
        if m:
            valores[m.group(1)] = m.group(2).strip().strip("'\"")
    return valores


def conectar():
    env = ler_env()
    ref, senha = env.get("SUPABASE_PROJECT_REF"), env.get("SUPABASE_DB_PASSWORD")
    if not ref or not senha:
        sys.exit("Preencha SUPABASE_PROJECT_REF e SUPABASE_DB_PASSWORD no .env.")
    return psycopg2.connect(host=f"db.{ref}.supabase.co", port=5432, dbname="postgres",
                            user="postgres", password=senha, sslmode="require", connect_timeout=15)


def preparar_controle(cur):
    cur.execute("create schema if not exists supabase_migrations")
    cur.execute("create table if not exists supabase_migrations.schema_migrations "
                "(version text primary key, statements text[], name text)")


def aplicadas(cur):
    cur.execute("select version from supabase_migrations.schema_migrations")
    return {r[0] for r in cur.fetchall()}


def migrar(con):
    with con, con.cursor() as cur:
        preparar_controle(cur)
        ja = aplicadas(cur)
    pendentes = [a for a in sorted(MIGRACOES.glob("*.sql")) if a.name.split("_", 1)[0] not in ja]
    if not pendentes:
        print("Nenhuma migração pendente.")
    for arquivo in pendentes:
        versao, nome = arquivo.stem.split("_", 1)
        sql = arquivo.read_text("utf-8")
        with con, con.cursor() as cur:  # cada migração numa transação
            cur.execute(sql)
            cur.execute("insert into supabase_migrations.schema_migrations (version, statements, name) "
                        "values (%s, %s, %s)", (versao, [sql], nome))
        print(f"aplicada: {arquivo.name}")


def semear(con):
    if not SEED.exists():
        sys.exit("Falta o seed: rode ferramentas/gerar_seed_catalogo.py antes.")
    with con, con.cursor() as cur:
        cur.execute(SEED.read_text("utf-8"))
        cur.execute("select (select count(*) from public.herois), (select count(*) from public.habilidades), "
                    "(select count(*) from public.mapas), (select count(*) from public.estatistica_def)")
        h, a, m, e = cur.fetchone()
    print(f"seed: {h} heróis, {a} habilidades, {m} mapas, {e} estatísticas")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--seed", action="store_true", help="aplica o seed do catálogo depois das migrações")
    p.add_argument("--status", action="store_true", help="só mostra as migrações aplicadas")
    args = p.parse_args()
    con = conectar()
    try:
        if args.status:
            with con, con.cursor() as cur:
                preparar_controle(cur)
                for v in sorted(aplicadas(cur)):
                    print(v)
            return
        migrar(con)
        if args.seed:
            semear(con)
    finally:
        con.close()


if __name__ == "__main__":
    main()
