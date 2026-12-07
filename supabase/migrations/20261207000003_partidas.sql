-- Partidas de cada usuário e o que foi lido nelas.
-- Os ids de herói/mapa NÃO têm chave estrangeira para o catálogo: um herói ou
-- mapa novo, ainda fora do catálogo, não pode fazer uma partida ser recusada.

create table public.partidas (
    id            bigint generated always as identity primary key,
    usuario_id    uuid not null references auth.users (id) on delete cascade,
    id_cliente    uuid not null,     -- gerado no PC; reenvio não duplica
    inicio        timestamptz not null,
    heroi_id      text,
    heroi_nome    text not null default '',   -- texto original lido/digitado
    mapa_id       text,
    mapa_nome     text not null default '',
    fila          text check (fila in ('competitiva', 'rapida')),  -- null = não detectada
    resultado     text not null check (resultado in ('vitoria', 'derrota', 'empate')),
    origem        text not null default 'manual' check (origem in ('auto', 'manual')),
    observacao    text not null default '',
    eliminacoes   integer,
    assistencias  integer,
    mortes        integer,
    dano          integer,
    cura          integer,
    mitigado      integer,
    criado_em     timestamptz not null default now(),
    atualizado_em timestamptz not null default now(),
    unique (usuario_id, id_cliente)
);

create index partidas_usuario_inicio on public.partidas (usuario_id, inicio desc);

-- Os 10 jogadores do Tab (aliados e inimigos).
create table public.jogadores_partida (
    partida_id   bigint   not null references public.partidas (id) on delete cascade,
    time         text     not null check (time in ('aliados', 'inimigos')),
    posicao      smallint not null check (posicao between 0 and 4),
    voce         boolean  not null default false,
    heroi_id     text,               -- null = não identificado
    fonte        text,               -- voce, legendas, retrato, vantagens, corrigido
    nome         text,               -- dado de terceiro: só o dono da partida vê
    eliminacoes  integer,
    assistencias integer,
    mortes       integer,
    dano         integer,
    cura         integer,
    mitigado     integer,
    vantagens    jsonb,
    simbolos     jsonb,
    vetor        jsonb,              -- resumo do retrato, para reaprender
    retrato_path text,               -- Storage, só de quem não foi identificado
    -- Correção feita no site: o capturador baixa e reaprende o retrato
    -- (esquece heroi_anterior, aprende heroi_id) e renomeia as vantagens.
    heroi_anterior text,
    corrigido_em   timestamptz,
    primary key (partida_id, time, posicao)
);

create index jogadores_partida_heroi on public.jogadores_partida (heroi_id);

-- Seus heróis na partida, na ordem em que foram jogados.
create table public.herois_partida (
    partida_id bigint  not null references public.partidas (id) on delete cascade,
    ordem      integer not null,
    heroi_id   text    not null,
    segundos   integer not null,
    primary key (partida_id, ordem)
);

-- Quantas vezes você usou cada habilidade.
create table public.habilidades_partida (
    partida_id    bigint  not null references public.partidas (id) on delete cascade,
    heroi_id      text    not null,
    habilidade_id text    not null,
    usos          integer not null,
    primary key (partida_id, heroi_id, habilidade_id)
);

-- Valores do painel do Tab (ver estatistica_def).
create table public.estatisticas_partida (
    partida_id bigint not null references public.partidas (id) on delete cascade,
    heroi_id   text   not null,
    chave      text   not null,
    valor      real   not null,
    primary key (partida_id, heroi_id, chave)
);

create function public.marcar_atualizacao()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    new.atualizado_em = now();
    return new;
end;
$$;

create trigger partidas_atualizado_em
    before update on public.partidas
    for each row execute function public.marcar_atualizacao();
