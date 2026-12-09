# Plataforma: plano de arquitetura e de ação

O tracker vira um **site** (toda a interface, com conta de usuário) e um
**capturador** (app acompanhante na Microsoft Store, sem interface própria, que lê
o jogo e envia as partidas).

- O app atual, 100% local, fica na branch `app-local` (backup e uso pessoal).
- Este trabalho é feito na branch `plataforma`.

**Ordem de prioridade**
1. Banco + login (Supabase)
2. Site (Cloudflare Pages)
3. Os meus dados atuais no site
4. O novo capturador
5. Microsoft Store
6. Comunidade e AdSense (baixa prioridade)

---

## 1. Visão geral

```
PC do jogador                          Nuvem
┌───────────────────────────┐          ┌──────────────────────────────────────┐
│ Capturador (Python)       │          │ Supabase                             │
│  monitor/OCR/Tab (atual)  │  HTTPS   │  Auth: e-mail + Discord/Google       │
│  fila local (SQLite)      │ ───────► │  Postgres: partidas, jogadores...    │
│  login via navegador      │  RPC     │  RLS: cada um só vê o que é seu      │
│  ícone na bandeja         │          │  Storage: retratos não identificados │
└───────────────────────────┘          └──────────────────▲───────────────────┘
                                                          │ supabase-js
                                       ┌──────────────────┴───────────────────┐
             navegador comum ────────► │ Cloudflare Pages (site estático)      │
                                       │  login, dashboard, histórico, partida,│
                                       │  heróis, mapas, conta                 │
                                       └───────────────────────────────────────┘
```

**Princípios**
- **Sem servidor próprio no começo.** O site é estático e fala direto com o
  Supabase. A segurança fica no banco (Row Level Security), não no código do
  site.
- **Postgres comum.** Tabelas, views e funções em SQL padrão, com migrações
  versionadas no repositório (`supabase/migrations`). Isso permite trocar o
  Supabase por uma VPS (ou pelo Supabase auto-hospedado) sem reescrever nada.
- **Uma só porta de entrada no capturador.** Toda a comunicação com a nuvem fica
  em `owtracker/nuvem.py`. O endereço do servidor é configurável.
- **Envio idempotente.** Cada partida nasce no PC com um `id_cliente` (UUID).
  Reenviar a mesma partida nunca duplica nada.

---

## 2. Estrutura do repositório (branch `plataforma`)

```
supabase/
  config.toml              # Supabase CLI
  migrations/              # esquema, RLS, views e funções (SQL versionado)
  seed/catalogo.sql        # gerado de owtracker/referencia/*.json
site/
  index.html, app.js, estilo.css   # derivados de owtracker/web/
  supabase.js              # cliente e camada de dados (substitui o /api local)
  config.js                # URL do projeto + chave pública (anon)
owtracker/                 # vira o capturador (fase 4)
  nuvem.py                 # login, envio, fila
ferramentas/
  gerar_seed_catalogo.py   # referencia/*.json -> supabase/seed/catalogo.sql
  migrar_para_nuvem.py     # SQLite atual -> Supabase (com a minha conta)
docs/plataforma.md         # este arquivo
```

---

## 3. Banco de dados (Supabase / Postgres)

### 3.1 Catálogo do jogo (leitura pública)
Mesmo conteúdo de `owtracker/referencia/*.json`, gerado por script:

| Tabela | Conteúdo |
|---|---|
| `funcoes`, `subfuncoes` | tanque/dano/suporte e subfunções |
| `herois` | id, nome, nome_en, função, subfunção, retrato_url |
| `habilidades` | por herói, com ícone |
| `modos_mapa`, `mapas` | os 5 modos e os mapas |
| `estatistica_def` | definições das estatísticas por herói (painel do Tab) |

O catálogo pode ser lido por qualquer um e só é alterado por migração ou seed.

### 3.2 Dados do usuário

```sql
perfis (
  id uuid PK -> auth.users,     -- criado por trigger no cadastro
  apelido text, battletag text,
  publico boolean default false, -- perfil público (fase 6)
  criado_em timestamptz
)

partidas (
  id bigint PK identity,
  usuario_id uuid -> auth.users,
  id_cliente uuid,               -- gerado no PC; UNIQUE (usuario_id, id_cliente)
  inicio timestamptz,            -- data_hora atual, convertida de America/Sao_Paulo
  heroi_id text -> herois, mapa_id text -> mapas,
  heroi_nome text, mapa_nome text,   -- texto original (quando o id não é conhecido)
  fila text,                     -- 'competitiva' | 'rapida' | null (hoje: coluna modo)
  resultado text check (vitoria|derrota|empate),
  origem text,                   -- auto | manual
  observacao text,
  eliminacoes, assistencias, mortes, dano, cura, mitigado int,
  criado_em, atualizado_em timestamptz
)

jogadores_partida (            -- os 10 do Tab
  partida_id -> partidas on delete cascade,
  time text (aliados|inimigos), posicao smallint 0..4,
  voce boolean, heroi_id text, fonte text, nome text,
  eliminacoes ... mitigado int,
  vantagens jsonb, simbolos jsonb, vetor jsonb,
  retrato_path text,             -- só quando o herói não foi identificado (ver 3.4)
  PK (partida_id, time, posicao)
)

herois_partida      (partida_id, ordem, heroi_id, segundos)
habilidades_partida (partida_id, heroi_id, habilidade_id, usos)
estatisticas_partida(partida_id, heroi_id, chave, valor)
```

Índices: `partidas (usuario_id, inicio desc)`, `jogadores_partida (heroi_id)`.

### 3.3 Segurança (RLS)
- `partidas`: `usuario_id = auth.uid()` para ler, inserir, alterar e apagar.
- Tabelas filhas: a mesma regra, via `exists (select 1 from partidas p where
  p.id = partida_id and p.usuario_id = auth.uid())`.
- `perfis`: cada um lê e altera o seu.
- O **nome dos outros jogadores** (lido do Tab) é dado de terceiros. Fica visível
  só para o dono da partida e nunca aparece em perfil público nem em estatística
  da comunidade (LGPD).

### 3.4 Retratos (imagens recortadas do Tab)
Hoje são ~23 MB de PNG para 276 partidas. Para muitos usuários isso não
escala (~13 MB por usuário por mês).
- **Os PNGs ficam no PC.** Só o `vetor` (resumo numérico) vai para o banco.
- **Exceção**: o retrato de jogador **não identificado** vai para o Storage
  (`retratos/{usuario}/{partida}/{time}-{posicao}.png`), para corrigir no site.
- Na migração dos meus dados, sobem só os retratos sem `heroi_id`
  (62 hoje).

### 3.5 Funções (RPC)
- `enviar_partida(dados jsonb) returns bigint`: grava a partida e todas as
  tabelas filhas numa transação. Se o `id_cliente` já existe, atualiza em vez de
  duplicar. É `security definer`: o usuário não tem permissão de inserir direto
  nas tabelas, e a função grava sempre com `usuario_id = auth.uid()`. É a única
  porta de escrita do capturador e da migração.
- `corrigir_jogador(partida, time, posicao, heroi_id)`: correção feita no site.

### 3.6 Views para o site (`security_invoker`, respeitam RLS)
- `v_partidas`: partidas com nome do herói, mapa, modo e função.
- `v_resumo_heroi`, `v_resumo_mapa`, `v_resumo_modo`: winrate e médias.
- `v_contra_herois`: winrate contra cada herói inimigo.
- `v_por_dia`: linha do tempo do dashboard.

Hoje o `app.js` calcula boa parte disso no navegador, a partir da lista de
partidas. **Na primeira versão do site isso continua assim**: o site baixa as
partidas do usuário e calcula no navegador. As views entram quando o volume
pedir.

---

## 4. Login

### 4.1 No site
- **Supabase Auth**: e-mail + senha (com confirmação por e-mail) e
  **Discord** (o público é de jogadores). Google é opcional.
- Ao se cadastrar, um trigger cria a linha em `perfis`.
- URLs de redirecionamento permitidas: o domínio do Pages (`*.pages.dev`, e
  depois o domínio próprio) e `http://127.0.0.1:47815/**` (capturador).

### 4.2 No capturador ("Conectar conta")
Mesmo esquema do `gh auth login`:
1. O capturador já tem um servidor local (`127.0.0.1:47815`). Ele abre o
   navegador em `https://<site>/conectar?porta=47815&estado=<aleatório>`.
2. O usuário entra no site (ou já está logado) e clica em **Autorizar este PC**.
3. O site redireciona para `http://127.0.0.1:47815/conectado`, passando a sessão
   (o refresh token) e o `estado`.
4. O capturador confere o `estado` e guarda o refresh token protegido pelo
   Windows (DPAPI), não em texto puro.
5. Depois disso, usa a API REST do Supabase com o access token, renovando-o
   pelo refresh token.

---

## 5. Site (Cloudflare Pages)

- **Base**: o `owtracker/web/` atual (HTML, CSS e JS puro, sem build). A troca
  principal é o objeto `api` do `app.js`, que passa a chamar o Supabase
  (`supabase.js`) em vez do `/api` local.
- **Telas**:
  - Novas: entrar, cadastrar, recuperar senha, conectar PC, conta.
  - Atuais: dashboard, histórico, página da partida, heróis, mapas.
- **O que sai do site**: tudo que é do PC (status do monitor, partida em
  andamento ao vivo, ajustes do app, pasta de diagnóstico, sair/reiniciar).
  Ou some, ou vai para o menu do capturador.
- **Partida em andamento**: fica para depois. A primeira versão mostra só
  partidas terminadas.
- **Imagens do catálogo**: no beta fechado, as URLs oficiais
  (`retrato_url`, `icone_url`) carregadas direto da fonte, sem hospedar cópias.
  Antes de abrir ao público, revisar (visual próprio + retratos do jogo do
  usuário), conforme conversado.
- **Hospedagem**:
  - Pages ligado ao GitHub, branch `plataforma`, pasta `site/`, sem comando de
    build.
  - A chave `anon` é pública por natureza (a proteção é o RLS). A chave
    `service_role` **nunca** vai para o site nem para o repositório.
- **Domínio próprio**: depois de decidir o nome do produto. Até lá,
  `<projeto>.pages.dev`.

---

## 6. Migração dos meus dados

`ferramentas/migrar_para_nuvem.py`:
1. Conecta direto no Postgres com a senha do banco (`.env`, só o dono do
   projeto tem) e age como a conta escolhida (`auth.uid()` = ela), gravando
   por `enviar_partida`. **Não usa a chave `service_role`.** Para outros
   usuários do app local, a importação vai entrar no capturador (fase 4),
   com o login normal.
2. Lê `dados/partidas.db` (somente leitura; antes, faz uma cópia `.bak`).
3. Para cada partida, monta o JSON e chama `enviar_partida`, com o `id_cliente`
   derivado do id local (UUID v5). Rodar de novo não duplica.
4. Converte:
   - `data_hora` local → `timestamptz` (America/Sao_Paulo);
   - `modo` ('Competitivo', 'Partida Rápida', 'Não detectado') → `fila`;
   - `resultado` → minúsculas sem acento.
5. Sobe os retratos não identificados para o Storage.
6. Confere no final: contagens no banco iguais às locais. Hoje:

   | Tabela | Linhas |
   |---|---|
   | partidas | 276 |
   | jogadores | 2.590 |
   | herois_partida | 379 |
   | habilidades_partida | 1.190 |
   | estatisticas_partida | 2.548 |

7. Também serve, depois, para quem já usa o app local e quer subir o histórico.

---

## 7. Capturador (fase 4)

**O que continua**: `monitor`, `captura`, `ocr`, `detector`, `placar`,
`painel`, `retratos`, `digitos`, `entradas`, `janelas`, `sistema`, `com`,
`imagem`, `catalogo` (o catálogo continua local, porque a detecção precisa
dele).

**O que muda**
- `banco.py` vira uma **fila local**: guarda as partidas com `id_cliente` e
  `enviada_em`. Mantém os retratos em PNG localmente (para aprender e para
  diagnóstico).
- Novo `nuvem.py`: login (4.2), renovação do token, envio pela RPC
  `enviar_partida` com repetição e espera crescente. Sem internet, a partida
  espera na fila.
- **Ícone na bandeja** em vez da janela do Edge:
  - status (capturando / Overwatch não detectado / N partidas na fila);
  - abrir o site;
  - conectar ou desconectar a conta;
  - iniciar com o Windows;
  - pausar;
  - sair.
- Aviso do Windows: "Partida registrada: Vitória em Nepal", que abre a partida
  no site.
- `servidor.py` encolhe: só a rota de retorno do login e `/api/ping`.
- `web/` sai do capturador.
- **Correções feitas no site** (herói errado) voltam para o capturador
  aprender: ele baixa periodicamente os `vetor`/`heroi_id` corrigidos das suas
  partidas. Mais tarde isso pode virar uma biblioteca de retratos
  compartilhada entre usuários.
- Os dados saem da pasta do app: `%LOCALAPPDATA%\<Produto>\` (exigência do
  MSIX).

## 8. Microsoft Store (fase 5)
- Gerar o `.exe` com PyInstaller (ou Nuitka) e empacotar em MSIX. A janela da
  conta usa CustomTkinter: no PyInstaller, `--collect-data customtkinter` (os
  temas são arquivos .json do pacote). O tkinter vai junto com o Python.
- `StartupTask` no manifesto (iniciar com o Windows).
- Nome próprio, sem imagens da Blizzard no pacote, aviso de que o app não tem
  ligação com a Blizzard.
- Conta de desenvolvedor individual no Partner Center. Política de privacidade
  publicada no site (exigida pela Store e pela LGPD).

## 9. Comunidade e AdSense (fase 6, baixa prioridade)
- Estatísticas da comunidade em views materializadas (atualizadas por
  `pg_cron`), só com dados anonimizados, sem nomes de jogadores.
- Perfil público opcional.
- Cartão da partida para compartilhar.
- AdSense só no site, no navegador comum, depois de revisar o uso das imagens.

---

## 10. Plano de ação

### Fase 1: Supabase (banco + login)
- [x] Criar o projeto e preencher o `.env` (URL, chave publishable, ref, senha
      do banco). A `service_role` não sai do painel.
- [x] Migrações em `supabase/migrations`, aplicadas por
      `python ferramentas/supabase_banco.py`, sem a CLI. Ele registra cada uma
      na mesma tabela da CLI, então dá para adotar a CLI depois:
  - [x] 001 catálogo;
  - [x] 002 perfis + trigger de cadastro;
  - [x] 003 partidas e tabelas filhas;
  - [x] 004 RLS + bucket `retratos`;
  - [x] 005 `enviar_partida`, `corrigir_jogador` e a view `v_partidas`.
- [x] Seed do catálogo: `python ferramentas/gerar_seed_catalogo.py`, depois
      `python ferramentas/supabase_banco.py --seed`.
- [x] Teste de segurança com dois usuários e um visitante:
      `python ferramentas/testar_seguranca.py`. Roda numa transação desfeita.
- [ ] Auth no painel (manual):
  - [ ] e-mail com confirmação;
  - [ ] Discord;
  - [ ] URLs de redirecionamento.

### Fase 2: Site
- [x] `site/` a partir de `owtracker/web/`:
  - `dados.js` responde às mesmas rotas `/api/...`, mas pelo Supabase;
  - `entrada.js` cuida do login;
  - `catalogo.json` e `config.js` são gerados por
    `python ferramentas/gerar_site.py`.
- [x] Telas de entrar, cadastrar, recuperar senha e conta. Saiu do site o que é
      do PC: monitor, partida ao vivo, ajustes do app.
- [x] Teste local (`.claude/launch.json` → "site", em `http://localhost:8788`).
- [ ] Conectar o Cloudflare Pages ao GitHub (branch `plataforma`, saída
      `site`, sem build).
- [ ] No Supabase, em URL Configuration: a Site URL do Pages e os redirects
      do Pages e de `http://localhost:8788/**`.
- [ ] Criar a minha conta e ver o site vazio funcionando.

### Fase 3: Meus dados no site
- [x] `ferramentas/migrar_para_nuvem.py`:
  - conecta com a senha do banco (`.env`) e grava por `enviar_partida`,
    agindo como a conta escolhida (RLS valendo), numa transação;
  - `--simular` confere tudo e desfaz;
  - rodar de novo não duplica.
- [x] Migrado para a minha conta (Discord), conferido tabela por tabela:
  - partidas 276, jogadores 2.590, herois_partida 379,
    habilidades_partida 1.190, estatisticas_partida 2.548;
  - mesmos totais de dano e eliminações por resultado e mesmo período.
- [ ] Retratos não identificados (PNG) não subiram: o capturador da fase 4
      sobe esses arquivos.
- [ ] Olhar o dashboard do site ao lado do app local (`app-local`).

### Fase 4: Capturador
- [x] `nuvem.py` + fila no `banco.py` (`id_cliente`, `enviada_em`; as partidas
      já migradas são reconhecidas e não são reenviadas).
- [x] Ícone na bandeja + avisos (`bandeja.py`). Saíram a janela do Edge, o `web/`
      e `ferramentas/interface_demo.py`.
- [x] Página "Conectar este PC" no próprio capturador (127.0.0.1:47815/conectar):
      Discord (PKCE, sessão própria do PC) ou e-mail e senha. Sessão guardada
      com DPAPI em `dados/sessao.bin`.
- [x] Janela do app (`owtracker/janela.py`, CustomTkinter, nas cores do site),
      aberta com um clique no ícone da bandeja ou pelo atalho (`/api/janela`).
      Sem conta: e-mail e senha na janela; Discord no navegador (onde a pessoa
      já está logada) com a janela atualizando sozinha. Conectado: painel com o
      status, a fila de envio, o resultado não lido, abrir o site, iniciar com o
      Windows, desconectar e sair. A página 127.0.0.1:47815/conectar fica como reserva.
- [x] Sincronizar as correções de volta para `retratos.py`.
- [x] `owtracker/nuvem.json` gerado por `gerar_site.py` (precisa de `SITE_URL` no `.env`).
- [x] Supabase → Redirect URLs: `http://127.0.0.1:47815/**`.
- [x] Ao vivo: tabela `ao_vivo` (migração 007) + Supabase Realtime. O capturador
      grava a partida em andamento a cada Tab (no máximo a cada 2 s, pulso a cada
      60 s) e o site mostra o cartão "AO VIVO" com os dois times no Dashboard. Um
      gatilho em `partidas` avisa o site para recarregar a lista (sem F5).
      Reserva: o site confere a cada 30 s se algo mudou.
- [x] Heróis do placar mais confiáveis (`retratos.py`): retrato coberto (caveira,
      selo piscando) ignorado, memória de cada linha durante a partida, vantagens
      antes da biblioteca, biblioteca com folga e refeita sem os retratos errados,
      aprendizado só no fim. Em 41 telas conferidas à mão
      (`ferramentas/avaliar_retratos.py`): retratos visíveis 79,6% certos e 55
      errados → 96,7% certos e 0 errados; retratos cobertos: antes 49 de 107
      saíam com herói errado, agora os 70 de herói conhecido dão 61 certos,
      0 errados e 9 sem herói.
- [x] Leitura da partida ao vivo (`site/dicas.js`): com o placar do último Tab dos
      dois times, o cartão "AO VIVO" diz quem está perdendo as lutas e onde atuar.
      Escolhido pelo histórico (232 partidas com os dois times; quanto cada número
      do placar final separa vitória de derrota, AUC): diferença de mortes 0,93,
      mortes de tanque 0,90, de DPS 0,87, de suporte 0,84, dano 0,81, cura só 0,57.
      Por isso cura só aparece junto com mortes ("curam mais e ainda morrem mais" /
      "menos cura e mais mortes"). Cada dica mostra a vitória nas suas partidas
      que terminaram parecidas (medidas sem escala: fração das mortes, diferença
      por função ÷ total de mortes, razão de dano/cura), lidas de
      `jogadores_partida` (`/api/historico-times`). `node ferramentas/conferir_dicas.mjs`
      passa cada partida do `dados/partidas.db` pelas regras (chance pelas outras
      partidas): dicas ruins em partidas de 0–23% de vitória, boas em 67–95%;
      erro quadrático da chance 0,114 (chutar 50% dá 0,250).
- [x] Vantagens e nomes do placar (`retratos.py`, `placar.py`): catálogo de
      vantagens tirado das páginas oficiais (a wiki estava desatualizada: Ana,
      Baptiste, Lifeweaver), 223 ícones oficiais, vaga maior (esquerda) e menor
      (direita), comparação em tons de cinza. Em 326 ícones conferidos
      (`ferramentas/avaliar_vantagens.py`): 282 → 322 nomeados, 0 errados; herói
      pelos ícones 170 → 201 de 207 linhas, 0 errados. Nomes: o OCR acerta 1 de 36,
      então só ficam o seu e os confirmados pelas legendas (nome parecido + mesmo
      herói). Os nomes antigos do histórico não foram limpos.
- [ ] Dados em `%LOCALAPPDATA%`.
- [ ] Jogar algumas partidas de verdade, de ponta a ponta.

### Fase 5: Microsoft Store
- [ ] Nome do produto, domínio, política de privacidade.
- [ ] PyInstaller + MSIX + testes em um PC limpo.
- [ ] Partner Center, envio e beta fechado (pacote "privado" da Store, só para
      testadores).

### Fase 6: Comunidade e AdSense
- [ ] Estatísticas agregadas, perfil público, cartão para compartilhar.
- [ ] Revisar as imagens e só então pedir o AdSense.

---

## 11. Decisões pendentes
| Decisão | Quando | Sugestão |
|---|---|---|
| Nome do produto e domínio | Antes da fase 5 | Nome próprio, sem "Overwatch" |
| Login com Discord, Google ou os dois | Fase 1 | Discord + e-mail |
| Imagens no site público | Antes de abrir o site | Visual próprio + retratos do jogo do usuário |
| Partida em andamento ao vivo no site | Depois da fase 4 | Supabase Realtime, se valer a pena |

## 12. Custos esperados
- Fases 1 a 4: **R$ 0** (Supabase Free + Cloudflare Pages + `*.pages.dev`).
- Domínio: ~R$ 40/ano, quando houver um nome.
- Supabase Pro (US$ 25/mês): só quando passar dos limites do Free (500 MB de
  banco, 1 GB de Storage) ou para evitar a pausa por inatividade.
