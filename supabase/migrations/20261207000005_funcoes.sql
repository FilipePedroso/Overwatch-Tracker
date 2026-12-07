-- Funções chamadas pelo capturador, pela migração e pelo site (RPC), e a view
-- de partidas usada pelo site.

-- Grava uma partida inteira numa transação. Idempotente por id_cliente:
-- reenviar a mesma partida atualiza em vez de duplicar. As listas (jogadores,
-- herois, habilidades, estatisticas) só são substituídas quando vêm no JSON.
--
-- dados = {
--   id_cliente, inicio, heroi_id, heroi_nome, mapa_id, mapa_nome, fila,
--   resultado, origem, observacao, eliminacoes, assistencias, mortes, dano,
--   cura, mitigado,
--   jogadores:   [{time, posicao, voce, heroi_id, fonte, nome, eliminacoes, ...,
--                  vantagens, simbolos, vetor, retrato_path}],
--   herois:      [{heroi_id, segundos}]                 (na ordem jogada)
--   habilidades: [{heroi_id, habilidade_id, usos}],
--   estatisticas:[{heroi_id, chave, valor}],
--   estatistica_def: [{heroi_id, chave, rotulo, tipo, ordem}]  (novas chaves)
-- }
create function public.enviar_partida(dados jsonb)
returns bigint
language plpgsql
security definer
set search_path = ''
as $$
declare
    uid uuid := auth.uid();
    pid bigint;
begin
    if uid is null then
        raise exception 'É preciso estar conectado.' using errcode = '28000';
    end if;
    if jsonb_typeof(dados) is distinct from 'object' or (dados ->> 'id_cliente') is null
       or (dados ->> 'inicio') is null or (dados ->> 'resultado') is null then
        raise exception 'Partida incompleta (id_cliente, inicio e resultado são obrigatórios).'
            using errcode = '22023';
    end if;
    if coalesce(jsonb_array_length(dados -> 'jogadores'), 0) > 10
       or coalesce(jsonb_array_length(dados -> 'herois'), 0) > 60
       or coalesce(jsonb_array_length(dados -> 'habilidades'), 0) > 300
       or coalesce(jsonb_array_length(dados -> 'estatisticas'), 0) > 300
       or coalesce(jsonb_array_length(dados -> 'estatistica_def'), 0) > 100 then
        raise exception 'Partida grande demais.' using errcode = '22023';
    end if;

    insert into public.partidas as p (
        usuario_id, id_cliente, inicio, heroi_id, heroi_nome, mapa_id, mapa_nome, fila,
        resultado, origem, observacao, eliminacoes, assistencias, mortes, dano, cura, mitigado)
    values (
        uid,
        (dados ->> 'id_cliente')::uuid,
        (dados ->> 'inicio')::timestamptz,
        nullif(dados ->> 'heroi_id', ''),
        coalesce(dados ->> 'heroi_nome', ''),
        nullif(dados ->> 'mapa_id', ''),
        coalesce(dados ->> 'mapa_nome', ''),
        nullif(dados ->> 'fila', ''),
        dados ->> 'resultado',
        coalesce(nullif(dados ->> 'origem', ''), 'manual'),
        coalesce(dados ->> 'observacao', ''),
        (dados ->> 'eliminacoes')::integer,
        (dados ->> 'assistencias')::integer,
        (dados ->> 'mortes')::integer,
        (dados ->> 'dano')::integer,
        (dados ->> 'cura')::integer,
        (dados ->> 'mitigado')::integer)
    on conflict (usuario_id, id_cliente) do update set
        inicio = excluded.inicio, heroi_id = excluded.heroi_id,
        heroi_nome = excluded.heroi_nome, mapa_id = excluded.mapa_id,
        mapa_nome = excluded.mapa_nome, fila = excluded.fila,
        resultado = excluded.resultado, origem = excluded.origem,
        observacao = excluded.observacao, eliminacoes = excluded.eliminacoes,
        assistencias = excluded.assistencias, mortes = excluded.mortes,
        dano = excluded.dano, cura = excluded.cura, mitigado = excluded.mitigado
    returning p.id into pid;

    if dados ? 'jogadores' then
        delete from public.jogadores_partida where partida_id = pid;
        insert into public.jogadores_partida (
            partida_id, time, posicao, voce, heroi_id, fonte, nome, eliminacoes,
            assistencias, mortes, dano, cura, mitigado, vantagens, simbolos, vetor, retrato_path)
        select pid, j.time, j.posicao, coalesce(j.voce, false), nullif(j.heroi_id, ''),
               j.fonte, j.nome, j.eliminacoes, j.assistencias, j.mortes, j.dano, j.cura,
               j.mitigado, j.vantagens, j.simbolos, j.vetor, j.retrato_path
        from jsonb_to_recordset(dados -> 'jogadores') as j(
            time text, posicao smallint, voce boolean, heroi_id text, fonte text, nome text,
            eliminacoes integer, assistencias integer, mortes integer, dano integer,
            cura integer, mitigado integer, vantagens jsonb, simbolos jsonb, vetor jsonb,
            retrato_path text);
    end if;

    if dados ? 'herois' then
        delete from public.herois_partida where partida_id = pid;
        insert into public.herois_partida (partida_id, ordem, heroi_id, segundos)
        select pid, (h.ordem - 1)::integer, h.valor ->> 'heroi_id', (h.valor ->> 'segundos')::integer
        from jsonb_array_elements(dados -> 'herois') with ordinality as h(valor, ordem);
    end if;

    if dados ? 'habilidades' then
        delete from public.habilidades_partida where partida_id = pid;
        insert into public.habilidades_partida (partida_id, heroi_id, habilidade_id, usos)
        select pid, a.heroi_id, a.habilidade_id, a.usos
        from jsonb_to_recordset(dados -> 'habilidades')
             as a(heroi_id text, habilidade_id text, usos integer);
    end if;

    if dados ? 'estatisticas' then
        delete from public.estatisticas_partida where partida_id = pid;
        insert into public.estatisticas_partida (partida_id, heroi_id, chave, valor)
        select pid, e.heroi_id, e.chave, e.valor
        from jsonb_to_recordset(dados -> 'estatisticas')
             as e(heroi_id text, chave text, valor real);
    end if;

    -- Chaves novas do painel do Tab entram no catálogo; as existentes não mudam.
    if dados ? 'estatistica_def' then
        insert into public.estatistica_def (heroi_id, chave, rotulo, tipo, ordem)
        select d.heroi_id, d.chave, d.rotulo, d.tipo, coalesce(d.ordem, 0)
        from jsonb_to_recordset(dados -> 'estatistica_def')
             as d(heroi_id text, chave text, rotulo text, tipo text, ordem integer)
        where d.tipo in ('num', 'pct', 'tempo')
        on conflict (heroi_id, chave) do nothing;
    end if;

    return pid;
end;
$$;

-- Corrige o herói de um jogador (página da partida no site).
create function public.corrigir_jogador(
    p_partida bigint, p_time text, p_posicao integer, p_heroi text)
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
    if auth.uid() is null then
        raise exception 'É preciso estar conectado.' using errcode = '28000';
    end if;
    if nullif(p_heroi, '') is not null
       and not exists (select 1 from public.herois h where h.id = p_heroi) then
        raise exception 'Herói desconhecido.' using errcode = '22023';
    end if;

    update public.jogadores_partida j
    set heroi_anterior = j.heroi_id,
        heroi_id       = nullif(p_heroi, ''),
        fonte          = 'corrigido',
        corrigido_em   = now()
    from public.partidas p
    where p.id = j.partida_id
      and p.usuario_id = auth.uid()
      and j.partida_id = p_partida
      and j.time = p_time
      and j.posicao = p_posicao;

    if not found then
        raise exception 'Jogador não encontrado.' using errcode = 'P0002';
    end if;
end;
$$;

revoke execute on function public.enviar_partida(jsonb) from public, anon;
revoke execute on function public.corrigir_jogador(bigint, text, integer, text) from public, anon;
grant execute on function public.enviar_partida(jsonb) to authenticated;
grant execute on function public.corrigir_jogador(bigint, text, integer, text) to authenticated;
revoke execute on function public.marcar_atualizacao() from public, anon, authenticated;

-- Partidas já cruzadas com o catálogo, no formato que a interface atual usa
-- (data_hora, heroi, mapa, modo, resultado com os rótulos de sempre).
-- security_invoker: respeita o RLS de quem consulta.
create view public.v_partidas
with (security_invoker = true)
as
select
    p.id,
    p.id_cliente,
    p.inicio                                           as data_hora,
    coalesce(h.nome, nullif(p.heroi_nome, ''), '?')    as heroi,
    coalesce(m.nome, nullif(p.mapa_nome, ''), '?')     as mapa,
    case p.fila when 'competitiva' then 'Competitivo'
                when 'rapida'      then 'Partida Rápida'
                else 'Não detectado' end               as modo,
    case p.resultado when 'vitoria' then 'Vitória'
                     when 'derrota' then 'Derrota'
                     else 'Empate' end                 as resultado,
    p.fila,
    p.origem,
    p.observacao,
    p.eliminacoes, p.assistencias, p.mortes, p.dano, p.cura, p.mitigado,
    p.heroi_id,
    p.mapa_id,
    h.nome                                             as heroi_nome,
    f.nome                                             as funcao,
    s.nome                                             as subfuncao,
    m.nome                                             as mapa_nome,
    mm.nome                                            as modo_mapa,
    exists (select 1 from public.jogadores_partida x where x.partida_id = p.id)    as tem_times,
    exists (select 1 from public.habilidades_partida x where x.partida_id = p.id)  as tem_habilidades,
    exists (select 1 from public.estatisticas_partida x where x.partida_id = p.id) as tem_estatisticas,
    coalesce((select jsonb_agg(jsonb_build_object('heroi_id', x.heroi_id, 'segundos', x.segundos)
                               order by x.ordem)
              from public.herois_partida x where x.partida_id = p.id), '[]'::jsonb) as herois,
    coalesce((select jsonb_agg(x.heroi_id order by x.posicao)
              from public.jogadores_partida x
              where x.partida_id = p.id and x.time = 'inimigos' and x.heroi_id is not null),
             '[]'::jsonb)                              as inimigos
from public.partidas p
left join public.herois     h  on h.id  = p.heroi_id
left join public.funcoes    f  on f.id  = h.funcao_id
left join public.subfuncoes s  on s.id  = h.subfuncao_id
left join public.mapas      m  on m.id  = p.mapa_id
left join public.modos_mapa mm on mm.id = m.modo_id;

revoke all on public.v_partidas from anon, authenticated;
grant select on public.v_partidas to authenticated;
