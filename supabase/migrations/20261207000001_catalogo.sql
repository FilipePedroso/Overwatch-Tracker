-- Catálogo do jogo: heróis, habilidades, funções, mapas e modos.
-- Conteúdo vem de owtracker/referencia/*.json (ver supabase/seed/catalogo.sql,
-- gerado por ferramentas/gerar_seed_catalogo.py). Leitura pública.

create table public.funcoes (
    id         text primary key,
    nome       text not null,
    nome_en    text,
    descricao  text,
    icone_url  text
);

create table public.subfuncoes (
    id           text primary key,
    funcao_id    text not null references public.funcoes (id),
    nome         text not null,
    nome_en      text,
    descricao    text,
    descricao_en text,
    icone_url    text
);

create table public.herois (
    id           text primary key,
    nome         text not null,
    nome_en      text,
    funcao_id    text references public.funcoes (id),
    subfuncao_id text references public.subfuncoes (id),
    descricao    text,
    nome_real    text,
    local        text,
    vida         integer,
    armadura     integer,
    escudo       integer,
    novo         boolean not null default false,
    retrato_url  text
);

create table public.habilidades (
    heroi_id        text not null references public.herois (id) on delete cascade,
    id              text not null,
    ordem           integer not null,
    nome            text not null,
    nome_en         text,
    tipo            text,
    descricao       text,
    descricao_en    text,
    tecla           text,
    recarga         text,
    duracao         text,
    custo_suprema   text,
    icone_url       text,
    imagem_wiki_url text,
    primary key (heroi_id, id)
);

create table public.modos_mapa (
    id        text primary key,
    nome      text not null,
    nome_en   text,
    descricao text,
    icone_url text
);

create table public.mapas (
    id         text primary key,
    nome       text not null,
    nome_en    text,
    modo_id    text references public.modos_mapa (id),
    pais       text,
    local_en   text,
    lancamento date,
    imagem_url text
);

-- Estatísticas específicas de cada herói (painel do Tab). Crescem com o que o
-- capturador lê no jogo: novas chaves entram por enviar_partida().
create table public.estatistica_def (
    heroi_id text    not null,
    chave    text    not null,
    rotulo   text    not null,
    tipo     text    not null check (tipo in ('num', 'pct', 'tempo')),
    ordem    integer not null default 0,
    primary key (heroi_id, chave)
);

-- Leitura pública; escrita só por migração/seed (dono do banco) ou pelas
-- funções do servidor.
do $$
declare t text;
begin
    foreach t in array array['funcoes', 'subfuncoes', 'herois', 'habilidades',
                             'modos_mapa', 'mapas', 'estatistica_def'] loop
        execute format('alter table public.%I enable row level security', t);
        execute format('revoke all on table public.%I from anon, authenticated', t);
        execute format('grant select on table public.%I to anon, authenticated', t);
        execute format('create policy "leitura publica" on public.%I for select '
                       'to anon, authenticated using (true)', t);
    end loop;
end $$;
