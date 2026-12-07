-- enviar_partida: um reenvio da partida pelo capturador não desfaz os heróis
-- corrigidos no site (fonte = 'corrigido').

create or replace function public.enviar_partida(dados jsonb)
returns bigint
language plpgsql
security definer
set search_path = ''
as $$
declare
    uid uuid := auth.uid();
    pid bigint;
    corrigidos jsonb;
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
        -- Heróis corrigidos no site valem mais que a leitura do PC: um reenvio
        -- (ex.: Tab depois do fim) não desfaz a correção.
        select coalesce(jsonb_object_agg(c.time || '/' || c.posicao, jsonb_build_object(
                   'heroi_id', c.heroi_id, 'heroi_anterior', c.heroi_anterior, 'corrigido_em', c.corrigido_em)),
               '{}'::jsonb)
        into corrigidos
        from public.jogadores_partida c
        where c.partida_id = pid and c.fonte = 'corrigido';

        delete from public.jogadores_partida where partida_id = pid;
        insert into public.jogadores_partida (
            partida_id, time, posicao, voce, heroi_id, fonte, nome, eliminacoes,
            assistencias, mortes, dano, cura, mitigado, vantagens, simbolos, vetor, retrato_path,
            heroi_anterior, corrigido_em)
        select pid, j.time, j.posicao, coalesce(j.voce, false),
               case when k.c is not null then nullif(k.c ->> 'heroi_id', '') else nullif(j.heroi_id, '') end,
               case when k.c is not null then 'corrigido' else j.fonte end,
               j.nome, j.eliminacoes, j.assistencias, j.mortes, j.dano, j.cura,
               j.mitigado, j.vantagens, j.simbolos, j.vetor, j.retrato_path,
               k.c ->> 'heroi_anterior', (k.c ->> 'corrigido_em')::timestamptz
        from jsonb_to_recordset(dados -> 'jogadores') as j(
            time text, posicao smallint, voce boolean, heroi_id text, fonte text, nome text,
            eliminacoes integer, assistencias integer, mortes integer, dano integer,
            cura integer, mitigado integer, vantagens jsonb, simbolos jsonb, vetor jsonb,
            retrato_path text)
        cross join lateral (select corrigidos -> (j.time || '/' || j.posicao) as c) as k;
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
