-- Row Level Security: cada usuário só vê e altera o que é seu.
-- Inserir partidas (e tudo que vem com elas) e corrigir jogadores só pelas
-- funções de 20261207000005_funcoes.sql, que conferem o dono.

-- partidas: ler, alterar (campos editáveis no site) e apagar as suas.
alter table public.partidas enable row level security;
revoke all on table public.partidas from anon, authenticated;
grant select, delete on table public.partidas to authenticated;
grant update (inicio, heroi_id, heroi_nome, mapa_id, mapa_nome, fila, resultado,
              observacao, eliminacoes, assistencias, mortes, dano, cura, mitigado)
    on table public.partidas to authenticated;

create policy "ver as proprias partidas" on public.partidas
    for select to authenticated using (usuario_id = (select auth.uid()));
create policy "alterar as proprias partidas" on public.partidas
    for update to authenticated
    using (usuario_id = (select auth.uid())) with check (usuario_id = (select auth.uid()));
create policy "apagar as proprias partidas" on public.partidas
    for delete to authenticated using (usuario_id = (select auth.uid()));

-- Tabelas de cada partida: só leitura, e só das suas partidas.
do $$
declare t text;
begin
    foreach t in array array['jogadores_partida', 'herois_partida',
                             'habilidades_partida', 'estatisticas_partida'] loop
        execute format('alter table public.%I enable row level security', t);
        execute format('revoke all on table public.%I from anon, authenticated', t);
        execute format('grant select on table public.%I to authenticated', t);
        execute format(
            'create policy "ver das proprias partidas" on public.%I for select to authenticated '
            'using (exists (select 1 from public.partidas p '
            'where p.id = partida_id and p.usuario_id = (select auth.uid())))', t);
    end loop;
end $$;

-- Storage: retratos de jogadores não identificados, em retratos/<usuario>/...
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('retratos', 'retratos', false, 262144, array['image/png'])
on conflict (id) do nothing;

create policy "retratos: ver os seus" on storage.objects
    for select to authenticated
    using (bucket_id = 'retratos' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "retratos: enviar os seus" on storage.objects
    for insert to authenticated
    with check (bucket_id = 'retratos' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "retratos: trocar os seus" on storage.objects
    for update to authenticated
    using (bucket_id = 'retratos' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "retratos: apagar os seus" on storage.objects
    for delete to authenticated
    using (bucket_id = 'retratos' and (storage.foldername(name))[1] = (select auth.uid())::text);
