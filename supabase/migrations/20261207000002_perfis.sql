-- Perfil de cada usuário, criado automaticamente no cadastro.

create table public.perfis (
    id        uuid primary key references auth.users (id) on delete cascade,
    apelido   text,
    battletag text,
    publico   boolean     not null default false,  -- perfil público (fase 6)
    criado_em timestamptz not null default now()
);

alter table public.perfis enable row level security;
revoke all on table public.perfis from anon, authenticated;
grant select on table public.perfis to authenticated;
grant update (apelido, battletag, publico) on table public.perfis to authenticated;

create policy "ver o proprio perfil" on public.perfis
    for select to authenticated using (id = (select auth.uid()));
create policy "alterar o proprio perfil" on public.perfis
    for update to authenticated
    using (id = (select auth.uid())) with check (id = (select auth.uid()));

-- Cadastro (e-mail, Discord, Google...) -> cria o perfil.
create function public.criar_perfil()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
    insert into public.perfis (id, apelido)
    values (
        new.id,
        coalesce(
            nullif(new.raw_user_meta_data ->> 'apelido', ''),
            nullif(new.raw_user_meta_data ->> 'full_name', ''),
            nullif(new.raw_user_meta_data ->> 'name', ''),
            split_part(coalesce(new.email, ''), '@', 1)
        )
    );
    return new;
end;
$$;

revoke execute on function public.criar_perfil() from public, anon, authenticated;

create trigger ao_criar_usuario
    after insert on auth.users
    for each row execute function public.criar_perfil();
