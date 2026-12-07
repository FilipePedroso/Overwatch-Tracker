"""Testa o RLS e as funções do Supabase com dois usuários de mentira.

Tudo roda dentro de uma transação que é desfeita no fim (rollback): nada fica
gravado no banco, nem os usuários de teste.

Uso:  python ferramentas/testar_seguranca.py
"""

import json
import sys
import uuid
from pathlib import Path

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from supabase_banco import conectar  # noqa: E402

A, B = str(uuid.uuid4()), str(uuid.uuid4())
falhas = []


def checar(nome, condicao):
    print(("ok    " if condicao else "FALHOU") + "  " + nome)
    if not condicao:
        falhas.append(nome)


def como(cur, usuario):
    """Passa a agir como o usuário (ou anon), igual ao que a API do Supabase faz."""
    cur.execute("reset role")
    if usuario is None:
        cur.execute("set local role anon")
        cur.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"role": "anon"}),))
    else:
        cur.execute("set local role authenticated")
        cur.execute("select set_config('request.jwt.claims', %s, true)",
                    (json.dumps({"sub": usuario, "role": "authenticated"}),))


def recusado(cur, sql, args=()):
    """True se o comando foi recusado (erro); desfaz só aquele comando."""
    cur.execute("savepoint s")
    try:
        cur.execute(sql, args)
        cur.execute("release savepoint s")
        return False
    except psycopg2.Error:
        cur.execute("rollback to savepoint s")
        return True


def linhas(cur, sql, args=()):
    cur.execute(sql, args)
    return cur.rowcount


PARTIDA = {
    "id_cliente": str(uuid.uuid4()), "inicio": "2026-12-06T21:59:38-03:00",
    "heroi_id": "ana", "heroi_nome": "Ana", "mapa_id": "nepal", "mapa_nome": "Nepal",
    "fila": "competitiva", "resultado": "vitoria", "origem": "auto",
    "eliminacoes": 5, "mortes": 3, "dano": 4000,
    "jogadores": [{"time": "aliados", "posicao": 0, "voce": True, "heroi_id": "ana",
                   "fonte": "voce", "nome": "Teste", "vetor": [1, 2, 3]},
                  {"time": "inimigos", "posicao": 2, "heroi_id": "reinhardt", "fonte": "retrato",
                   "nome": "Outro"}],
    "herois": [{"heroi_id": "kiriko", "segundos": 60}, {"heroi_id": "ana", "segundos": 500}],
    "habilidades": [{"heroi_id": "ana", "habilidade_id": "sleep-dart", "usos": 7}],
    "estatisticas": [{"heroi_id": "ana", "chave": "teste-x", "valor": 12}],
    "estatistica_def": [{"heroi_id": "ana", "chave": "teste-x", "rotulo": "TESTE X", "tipo": "num"}],
}


def main():
    con = conectar()
    con.autocommit = False
    cur = con.cursor()
    try:
        for uid, email in ((A, "teste-a@exemplo.invalid"), (B, "teste-b@exemplo.invalid")):
            cur.execute("insert into auth.users (id, email, raw_user_meta_data, aud, role) "
                        "values (%s, %s, '{}', 'authenticated', 'authenticated')", (uid, email))
        cur.execute("select count(*) from public.perfis where id in (%s, %s)", (A, B))
        checar("cadastro cria o perfil", cur.fetchone()[0] == 2)

        # --- usuário A envia a partida (duas vezes: não pode duplicar)
        como(cur, A)
        cur.execute("select public.enviar_partida(%s)", (json.dumps(PARTIDA),))
        pid = cur.fetchone()[0]
        cur.execute("select public.enviar_partida(%s)", (json.dumps({**PARTIDA, "resultado": "derrota"}),))
        checar("reenvio devolve a mesma partida", cur.fetchone()[0] == pid)
        cur.execute("select count(*), max(resultado) from public.partidas")
        n, res = cur.fetchone()
        checar("reenvio não duplica e atualiza", n == 1 and res == "derrota")
        cur.execute("select count(*) from public.jogadores_partida")
        checar("jogadores gravados", cur.fetchone()[0] == 2)
        cur.execute("select heroi, mapa, modo, resultado, tem_times, herois, inimigos from public.v_partidas")
        v = cur.fetchone()
        checar("v_partidas no formato da interface",
               v[:5] == ("Ana", "Nepal", "Competitivo", "Derrota", True)
               and [h["heroi_id"] for h in v[5]] == ["kiriko", "ana"] and v[6] == ["reinhardt"])
        cur.execute("select count(*) from public.estatistica_def where chave = 'teste-x'")
        checar("estatística nova entra no catálogo", cur.fetchone()[0] == 1)
        checar("A altera o resultado da sua partida",
               linhas(cur, "update public.partidas set resultado = 'vitoria' where id = %s", (pid,)) == 1)
        checar("A não troca o dono da partida",
               recusado(cur, "update public.partidas set usuario_id = %s where id = %s", (B, pid)))
        checar("A não insere partida direto (só pela função)",
               recusado(cur, "insert into public.partidas (usuario_id, id_cliente, inicio, resultado) "
                             "values (%s, gen_random_uuid(), now(), 'vitoria')", (A,)))
        checar("A não altera jogadores direto",
               recusado(cur, "update public.jogadores_partida set nome = 'x'"))
        cur.execute("select public.corrigir_jogador(%s, 'inimigos', 2, 'winston')", (pid,))
        cur.execute("select heroi_id, heroi_anterior, fonte from public.jogadores_partida "
                    "where time = 'inimigos' and posicao = 2")
        checar("A corrige um jogador", cur.fetchone() == ("winston", "reinhardt", "corrigido"))
        cur.execute("select public.enviar_partida(%s)", (json.dumps(PARTIDA),))
        cur.execute("select heroi_id, fonte from public.jogadores_partida where time = 'inimigos' and posicao = 2")
        checar("reenvio não desfaz a correção", cur.fetchone() == ("winston", "corrigido"))
        checar("herói inexistente é recusado",
               recusado(cur, "select public.corrigir_jogador(%s, 'inimigos', 2, 'nao-existe')", (pid,)))
        cur.execute("select partidas_em is not null from public.ao_vivo")
        checar("enviar partida avisa o site (ao_vivo.partidas_em)", cur.fetchone() == (True,))
        cur.execute("select public.atualizar_ao_vivo(%s)", (json.dumps({"heroi": "Ana", "mapa": "Nepal"}),))
        cur.execute("select dados->>'heroi' from public.ao_vivo")
        checar("A grava a partida ao vivo", cur.fetchone() == ("Ana",))
        checar("A não grava ao_vivo direto (só pela função)",
               recusado(cur, "update public.ao_vivo set dados = null"))

        # --- usuário B não enxerga nem mexe em nada de A
        como(cur, B)
        for tabela in ("partidas", "v_partidas", "jogadores_partida", "herois_partida",
                       "habilidades_partida", "estatisticas_partida"):
            cur.execute(f"select count(*) from public.{tabela}")
            checar(f"B não vê {tabela} de A", cur.fetchone()[0] == 0)
        cur.execute("select count(*) from public.perfis")
        checar("B só vê o próprio perfil", cur.fetchone()[0] == 1)
        cur.execute("select count(*) from public.ao_vivo where usuario_id = %s", (A,))
        checar("B não vê a partida ao vivo de A", cur.fetchone()[0] == 0)
        cur.execute("select public.atualizar_ao_vivo(null)")
        cur.execute("reset role")
        cur.execute("select dados->>'heroi' from public.ao_vivo where usuario_id = %s", (A,))
        checar("B não apaga a partida ao vivo de A", cur.fetchone() == ("Ana",))
        como(cur, B)
        checar("B não altera partida de A",
               linhas(cur, "update public.partidas set resultado = 'empate' where id = %s", (pid,)) == 0)
        checar("B não apaga partida de A",
               linhas(cur, "delete from public.partidas where id = %s", (pid,)) == 0)
        checar("B não corrige jogador de A",
               recusado(cur, "select public.corrigir_jogador(%s, 'aliados', 0, 'mercy')", (pid,)))
        cur.execute("select public.enviar_partida(%s)", (json.dumps(PARTIDA),))
        pid_b = cur.fetchone()[0]
        checar("mesmo id_cliente de outro usuário vira outra partida", pid_b != pid)

        # --- visitante sem login
        como(cur, None)
        cur.execute("select count(*) from public.herois")
        checar("visitante lê o catálogo", cur.fetchone()[0] > 0)
        checar("visitante não lê partidas", recusado(cur, "select count(*) from public.partidas"))
        checar("visitante não envia partida",
               recusado(cur, "select public.enviar_partida(%s)", (json.dumps(PARTIDA),)))
        checar("visitante não lê perfis", recusado(cur, "select count(*) from public.perfis"))
        checar("visitante não lê ao_vivo", recusado(cur, "select count(*) from public.ao_vivo"))
        checar("visitante não grava ao_vivo", recusado(cur, "select public.atualizar_ao_vivo('{}')"))

        # --- A apaga a sua partida: tudo dela vai junto
        como(cur, A)
        checar("A apaga a sua partida",
               linhas(cur, "delete from public.partidas where id = %s", (pid,)) == 1)
        cur.execute("reset role")
        cur.execute("select count(*) from public.jogadores_partida where partida_id = %s", (pid,))
        checar("apagar a partida apaga os jogadores", cur.fetchone()[0] == 0)
        cur.execute("select count(*) from pg_publication_tables where pubname = 'supabase_realtime' "
                    "and schemaname = 'public' and tablename = 'ao_vivo'")
        checar("ao_vivo está no Realtime", cur.fetchone()[0] == 1)
        checar("apagar a conta continua funcionando (com o gatilho)",
               not recusado(cur, "delete from auth.users where id in (%s, %s)", (A, B)))
    finally:
        con.rollback()  # nada do teste fica no banco
        con.close()
    print(f"\n{'Tudo certo' if not falhas else f'{len(falhas)} falha(s)'} (transação desfeita).")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
