-- Partida em andamento ao vivo: o capturador grava o último Tab aqui e o site
-- recebe pelo Supabase Realtime (segunda tela atualiza sozinha).
--
-- Uma linha por conta:
--   dados        a partida em andamento (null: nenhuma)
--   partidas_em  quando as partidas da conta mudaram pela última vez (o site
--                recarrega a lista ao ver esse valor mudar)

create table public.ao_vivo (
    usuario_id    uuid primary key references auth.users (id) on delete cascade,
    dados         jsonb,
    partidas_em   timestamptz,
    atualizado_em timestamptz not null default now()
);

alter table public.ao_vivo enable row level security;

create policy "ao_vivo: dono lê" on public.ao_vivo
    for select to authenticated using (usuario_id = (select auth.uid()));

revoke all on public.ao_vivo from anon, authenticated;
grant select on public.ao_vivo to authenticated;

-- O capturador só escreve pela função (nunca a linha de outra conta).
create function public.atualizar_ao_vivo(dados jsonb)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
    uid uuid := auth.uid();
begin
    if uid is null then
        raise exception 'é preciso estar conectado';
    end if;
    if dados is not null and pg_column_size(dados) > 65536 then
        raise exception 'dados ao vivo grandes demais';
    end if;
    insert into public.ao_vivo (usuario_id, dados, atualizado_em)
    values (uid, dados, now())
    on conflict (usuario_id) do update
        set dados = excluded.dados, atualizado_em = now();
end;
$$;

revoke execute on function public.atualizar_ao_vivo(jsonb) from public, anon;
grant execute on function public.atualizar_ao_vivo(jsonb) to authenticated;

-- Partida nova, alterada ou apagada (pelo capturador, pelo site ou por outro
-- aparelho): avisa quem está com o site aberto.
create function public.avisar_partidas()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
    if tg_op = 'DELETE' then
        -- só update: na exclusão da conta a linha de auth.users já está saindo
        update public.ao_vivo set partidas_em = now() where usuario_id = old.usuario_id;
        return old;
    end if;
    insert into public.ao_vivo (usuario_id, partidas_em)
    values (new.usuario_id, now())
    on conflict (usuario_id) do update set partidas_em = now();
    return new;
end;
$$;

revoke execute on function public.avisar_partidas() from public, anon, authenticated;

create trigger partidas_avisar
    after insert or update or delete on public.partidas
    for each row execute function public.avisar_partidas();

-- Realtime: o site assina as mudanças da própria linha (o RLS acima vale também aqui).
alter publication supabase_realtime add table public.ao_vivo;
