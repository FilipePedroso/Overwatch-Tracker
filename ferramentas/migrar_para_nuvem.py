"""Leva as partidas do app local (dados/partidas.db) para uma conta da plataforma.

Conecta direto no Postgres do Supabase com a senha do .env (só o dono do
projeto tem) e grava pela mesma função que o capturador vai usar,
enviar_partida(), agindo como o usuário escolhido: o RLS e as regras da
função valem igual. Tudo numa transação: só confirma se as contagens no
banco baterem com as locais. Rodar de novo não duplica (id_cliente fixo por
partida local).

O banco local é aberto só para leitura.
Os retratos (PNG) não sobem: ficam no PC (ver docs/plataforma.md, 3.4).

Uso:
    python ferramentas/migrar_para_nuvem.py                 a única conta do projeto
    python ferramentas/migrar_para_nuvem.py --usuario <id>  uma conta específica
    python ferramentas/migrar_para_nuvem.py --simular       confere tudo e desfaz
"""

import argparse
import json
import sqlite3
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from supabase_banco import RAIZ, conectar  # noqa: E402

BANCO_LOCAL = RAIZ / "dados" / "partidas.db"
# Fixo por partida local: reenviar atualiza a mesma partida em vez de duplicar.
ESPACO_IDS = uuid.uuid5(uuid.NAMESPACE_URL, "owtracker/partida-local")
# O app local grava a hora local sem fuso. O Brasil não tem horário de verão
# desde 2019, então a hora de Brasília é sempre -03:00.
FUSO = "-03:00"
FILA = {"Competitivo": "competitiva", "Partida Rápida": "rapida"}
RESULTADO = {"Vitória": "vitoria", "Derrota": "derrota", "Empate": "empate"}
PLACAR = ("eliminacoes", "assistencias", "mortes", "dano", "cura", "mitigado")
TABELAS = {  # local -> nuvem
    "partidas": "partidas", "jogadores": "jogadores_partida", "herois_partida": "herois_partida",
    "habilidades_partida": "habilidades_partida", "estatisticas_partida": "estatisticas_partida",
}


def json_ou_nulo(texto):
    if not texto:
        return None
    try:
        return json.loads(texto)
    except ValueError:
        return None


def ler_local():
    con = sqlite3.connect(f"file:{BANCO_LOCAL.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row

    def por_partida(sql):
        saida = {}
        for r in con.execute(sql):
            saida.setdefault(r["partida_id"], []).append(dict(r))
        return saida

    jogadores = por_partida("SELECT * FROM jogadores ORDER BY partida_id, time, posicao")
    herois = por_partida("SELECT * FROM herois_partida ORDER BY partida_id, ordem")
    habilidades = por_partida("SELECT * FROM habilidades_partida ORDER BY partida_id")
    estatisticas = por_partida("SELECT * FROM estatisticas_partida ORDER BY partida_id")
    partidas = []
    for p in con.execute("SELECT * FROM partidas ORDER BY id"):
        if p["resultado"] not in RESULTADO:
            raise SystemExit(f"Partida {p['id']}: resultado desconhecido {p['resultado']!r}")
        dados = {
            "id_cliente": str(uuid.uuid5(ESPACO_IDS, str(p["id"]))),
            "inicio": p["data_hora"] + FUSO,
            "heroi_id": p["heroi_id"], "heroi_nome": p["heroi"],
            "mapa_id": p["mapa_id"], "mapa_nome": p["mapa"],
            "fila": FILA.get(p["modo"]), "resultado": RESULTADO[p["resultado"]],
            "origem": p["origem"] if p["origem"] in ("auto", "manual") else "manual",
            "observacao": p["observacao"] or "",
            **{c: p[c] for c in PLACAR},
            "jogadores": [{
                "time": j["time"], "posicao": j["posicao"], "voce": bool(j["voce"]),
                "heroi_id": j["heroi_id"], "fonte": j["fonte"], "nome": j["nome"],
                **{c: j[c] for c in PLACAR},
                "vantagens": json_ou_nulo(j["vantagens"]), "simbolos": json_ou_nulo(j["simbolos"]),
                "vetor": json_ou_nulo(j["vetor"]),
            } for j in jogadores.get(p["id"], [])],
            "herois": [{"heroi_id": h["heroi_id"], "segundos": h["segundos"]} for h in herois.get(p["id"], [])],
            "habilidades": [{"heroi_id": a["heroi_id"], "habilidade_id": a["habilidade_id"], "usos": a["usos"]}
                            for a in habilidades.get(p["id"], [])],
            "estatisticas": [{"heroi_id": e["heroi_id"], "chave": e["chave"], "valor": e["valor"]}
                             for e in estatisticas.get(p["id"], [])],
        }
        partidas.append(dados)
    definicoes = [dict(r) for r in con.execute("SELECT * FROM estatistica_heroi")]
    contagens = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABELAS}
    con.close()
    return partidas, definicoes, contagens


def contar_na_nuvem(cur, usuario):
    cur.execute("""
        select
          (select count(*) from public.partidas where usuario_id = %(u)s),
          (select count(*) from public.jogadores_partida x join public.partidas p on p.id = x.partida_id where p.usuario_id = %(u)s),
          (select count(*) from public.herois_partida x join public.partidas p on p.id = x.partida_id where p.usuario_id = %(u)s),
          (select count(*) from public.habilidades_partida x join public.partidas p on p.id = x.partida_id where p.usuario_id = %(u)s),
          (select count(*) from public.estatisticas_partida x join public.partidas p on p.id = x.partida_id where p.usuario_id = %(u)s)
    """, {"u": usuario})
    return dict(zip(TABELAS, cur.fetchone()))


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--usuario", help="id (uuid) da conta; padrão: a única conta do projeto")
    a.add_argument("--simular", action="store_true", help="faz tudo e desfaz no fim (nada fica gravado)")
    args = a.parse_args()

    partidas, definicoes, locais = ler_local()
    print("local:", ", ".join(f"{t} {n}" for t, n in locais.items()))

    con = conectar()
    cur = con.cursor()
    try:
        if args.usuario:
            cur.execute("select id, p.apelido from auth.users u left join public.perfis p using (id) where u.id = %s",
                        (args.usuario,))
        else:
            cur.execute("select u.id, p.apelido from auth.users u left join public.perfis p on p.id = u.id")
        contas = cur.fetchall()
        if len(contas) != 1:
            raise SystemExit(f"Encontrei {len(contas)} contas: use --usuario <id>.")
        usuario, apelido = contas[0]
        print(f"conta: {apelido} ({usuario})")

        # Definições do painel do Tab aprendidas no jogo (catálogo comum).
        cur.executemany(
            "insert into public.estatistica_def (heroi_id, chave, rotulo, tipo, ordem) values (%s, %s, %s, %s, %s) "
            "on conflict (heroi_id, chave) do nothing",
            [(d["heroi_id"], d["chave"], d["rotulo"], d["tipo"], d["ordem"]) for d in definicoes])

        # Age como a conta: auth.uid() = usuario, com as permissões de um usuário logado.
        cur.execute("set local role authenticated")
        cur.execute("select set_config('request.jwt.claims', %s, true)",
                    (json.dumps({"sub": str(usuario), "role": "authenticated"}),))
        for i, dados in enumerate(partidas, 1):
            cur.execute("select public.enviar_partida(%s)", (json.dumps(dados),))
            if i % 50 == 0 or i == len(partidas):
                print(f"  enviadas {i}/{len(partidas)}")
        cur.execute("reset role")

        na_nuvem = contar_na_nuvem(cur, usuario)
        print("nuvem:", ", ".join(f"{t} {n}" for t, n in na_nuvem.items()))
        diferentes = [t for t in TABELAS if na_nuvem[t] != locais[t]]
        if diferentes:
            con.rollback()
            raise SystemExit(f"Contagens diferentes em {diferentes}: nada foi gravado.")
        if args.simular:
            con.rollback()
            print("Simulação: tudo conferido e desfeito.")
        else:
            con.commit()
            print("Migração concluída e confirmada.")
    finally:
        con.close()


if __name__ == "__main__":
    main()
