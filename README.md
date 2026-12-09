# OW Tracker

Registra **sozinho** as suas partidas de Overwatch 2 (herói, mapa, modo e
resultado), com histórico e winrate por herói, mapa e modo.

- **Automático**: lê a tela do jogo e registra quando aparece VITÓRIA/DERROTA/EMPATE.
- **Funciona em tela cheia exclusiva** e em qualquer resolução (detectada a cada leitura).
- **Zero dependências**: só Python 3.10+. Captura, OCR e atalhos usam APIs do próprio Windows.
- **Leve**: roda em segundo plano (prioridade abaixo do normal), no ícone perto
  do relógio do Windows. Toda a interface fica no **site** da plataforma.
- **Seguro para a conta**: só vê a tela, como o OBS. Nunca lê a memória do jogo,
  não injeta nada, não aperta teclas e não mexe nos arquivos do Overwatch.

## Como usar

1. Crie a sua conta no site da plataforma.
2. Instale a dependência da janela: `pip install -r requirements.txt`
   (CustomTkinter; sem ela, a conexão abre no navegador).
3. Dê dois cliques em `OW Tracker.pyw` (ou `python -m owtracker`). Na primeira vez
   abre a janela **Conectar este PC**: entre com e-mail e senha ali mesmo, ou com
   Discord (abre o navegador, onde você já está logado, e a janela atualiza
   sozinha quando a conta conecta).
4. Jogue. Cada partida aparece num aviso do Windows e vai para a sua conta.
   Com o site aberto (numa segunda tela, por exemplo), a partida em andamento
   aparece **ao vivo** no Dashboard e é atualizada a cada Tab. O cartão traz a
   **Leitura da partida**: mortes de cada time e dicas do que está acontecendo e
   onde atuar (tanque ou suportes morrendo mais, dano dos DPS, cura que não
   compensa as mortes, inimigo livre), cada uma com a taxa de vitória das suas
   partidas que terminaram parecidas (regras em `site/dicas.js`, conferidas com
   `node ferramentas/conferir_dicas.mjs`).

Sem internet ou sem conta conectada, as partidas ficam numa fila local
(`dados/partidas.db`) e são enviadas depois. Heróis corrigidos no site voltam
para o PC e ensinam a biblioteca de retratos.

**Clique no ícone da bandeja** (ou abra o app pelo atalho): abre a janela do app,
pequena. Sem conta, é a tela de conectar; conectado, o painel: o que o app está
fazendo (lendo o jogo / aguardando o Overwatch), partidas aguardando envio,
resultado de uma partida que não foi lido (Vitória/Derrota/Empate), *Abrir o
site*, *Iniciar com o Windows*, desconectar e *Sair*. Fechar a janela não para o
app. Botão direito no ícone: o menu (o mesmo, mais o *Modo diagnóstico*).
`Ctrl+Shift+O` abre o site (funciona dentro do jogo).

### Como o app é montado

```
OW Tracker.pyw ─► capturador em segundo plano (Python; só a janela usa CustomTkinter)
                   ├─ monitor: captura + OCR + detector (lê o jogo)
                   ├─ banco SQLite (dados/partidas.db): fila de envio
                   ├─ nuvem: envia para o Supabase e puxa as correções do site
                   ├─ bandeja: ícone, menu e avisos do Windows
                   ├─ janela do app: conectar a conta e o painel (thread principal)
                   └─ servidor local 127.0.0.1:47815 (retorno do Discord e página reserva)
site/ (Cloudflare) ─► interface: dashboard, histórico, heróis, mapas, conta
```

`owtracker/nuvem.json` (endereço do Supabase, chave pública e do site) é gerado
por `python ferramentas/gerar_site.py` a partir do `.env`.

## Como a detecção funciona

O OCR do Windows não lê a fonte estilizada dos títulos do Overwatch, mas lê
bem as **legendas** e o texto comum. Por isso **deixe as legendas ligadas** no jogo.

```
só com o Overwatch em primeiro plano:
  a cada 1 s   faixa das legendas  -> "[FILIPE (ROADHOG)] ..."  = seu herói
                                    -> "[ATHENA] Derrota."        = fim da partida
  a cada 3 s   tela inteira        -> "CONTROLE - COMPETITIVO | NEPAL" (placar/Tab) = mapa e modo
                                    -> "Filipe trocou para Ana (era Kiriko)" (chat)
                                    -> abas RESUMO/RECOMPENSAS = tela pós-partida
```

- **Tab**: o app percebe quando você segura a tecla Tab (só consulta o estado da
  tecla, não intercepta nada) e lê o placar na hora, e de novo a cada segundo.
  - Cabeçalho: "CONTROLE - COMPETITIVO | NEPAL" na Competitiva, "HÍBRIDO | HOLLYWOOD"
    na Partida Rápida, o que dá o mapa e o modo.
  - A sua linha (E, A, M, Dano, Cura, Mitigado) é achada pela cor (tem destaque) e
    ganha uma leitura extra ampliada. Quando a partida termina, os números do
    **último Tab aberto** são gravados junto com ela. Coluna não lida fica vazia.
  - **Os dois times**: o Tab também é lido por inteiro (no máximo a cada 2,5 s):
    os números dos 10 jogadores, o retrato de cada um e as vantagens. Clique numa partida
    no Histórico para ver aliados e inimigos. O placar não escreve o herói, então
    ele é identificado (`retratos.py`), limitado à função da linha, por, em ordem:
    ícones de vantagem comparados com os ícones oficiais (não dependem de nada aprendido); na
    sua linha, o herói do detector (mas um retrato que já mostra outro herói ganha:
    o detector demora a notar uma troca); a biblioteca de retratos aprendida, só
    com folga sobre o 2º herói mais parecido; aliados que falaram nas legendas
    depois da última troca de retrato.
    - O app lembra de cada linha durante a partida: retrato coberto (caveira de
      quem morreu, selo da função piscando) não diz nada e vale o herói que a
      linha já tinha; um retrato novo é troca de herói.
    - A biblioteca só aprende no fim da partida, com o que se confirmou mais de
      uma vez, e nunca um retrato quase igual ao de outro herói. Na primeira vez
      com esta versão ela é refeita a partir do histórico (a antiga fica em
      `dados/retratos_v1.json`).
    - Herói errado/desconhecido: escolha o certo na página da partida e o app
      aprende aquele retrato.
    - Para medir uma mudança: `python ferramentas/avaliar_retratos.py` refaz 41
      telas conferidas à mão (`ferramentas/rotulos_retratos.json`; os prints que o
      app já apagou ficam lidos em `ferramentas/.cache`).
  - **Vantagens escolhidas** de cada jogador. No placar cada linha tem até dois
    discos brancos: o da esquerda é a vantagem **maior** (nível 3), o da direita a
    **menor** (nível 2); um só é sempre a menor. Cada símbolo é recortado em tons
    de cinza e comparado (correlação) com os ícones oficiais do site da Blizzard
    (`referencia/assets/vantagens/`) e os da wiki, só com as 2 vantagens daquela vaga. Os
    ícones também dizem o herói da linha (média das duas vagas, com folga sobre o
    2º herói). Em 326 ícones conferidos à mão (30 telas): 322 nomeados, 0 errados
    (antes: 282 e 0 errados); herói pelos ícones em 201 de 207 linhas, 0 errados
    (antes: 170). Para medir: `python ferramentas/avaliar_vantagens.py`
    (`ferramentas/rotulos_vantagens.json`).
  - **Nomes dos jogadores**: só os confiáveis. A fonte dos nomes no placar é
    condensada e inclinada e o OCR do Windows quase nunca acerta (1 de 36
    conferidos), então o nome lido serve só para achar a linha de quem falou nas
    legendas. Fica o seu nome na sua linha e, nas outras, o nome das legendas
    quando o nome lido se parece com ele **e** o herói da linha (pelos ícones ou
    retrato) é um com que ele falou. Grafias diferentes da mesma pessoa nas
    legendas viram uma só. Os demais ficam sem nome.
  - Partida registrada sem os times? Se o diagnóstico salvou um print do Tab:
    `python ferramentas/recuperar_times.py <id da partida> capturas/diagnostico/<print>_placar.png`
  - **Dica: aperte Tab quando aparecer DERROTA/VITÓRIA.** O placar ainda abre por
    uns 20 s depois do fim, com os números finais, e eles corrigem o registro.
  - Em cada Tab aberto vale o valor mais repetido entre as leituras, então uma
    leitura errada isolada não entra.
  - O app nunca aperta teclas no jogo (seria automação, contra os termos da Blizzard).
  - O OCR do Windows não lê um dígito sozinho (o "1"), e o jogo mostra o zero em
    cinza. Para isso há um reconhecedor de dígitos próprio (`digitos.py`): ele separa
    os dígitos, reconhece o "1" pela forma e aprende os outros com os números que o
    OCR acerta (modelos em `dados/digitos.json`).
- A tela pós-partida de votos ("DERROTA | ILIOS | TEMPO DA PARTIDA") também confirma o resultado.
- O seu nome no jogo vem da BattleTag da página **Conta** do site. Se ficar vazia, o app aprende sozinho:
  é o nome que fala em várias partidas (os colegas mudam, você não).
- Falas de inimigos aparecem só como "[HAZARD]" e são ignoradas.
- Telas com vários mapas ou modos (menu Jogar, votação de mapa) não contam.
- O mapa vem do cabeçalho do Tab. Nome de mapa lido em outro lugar da tela só
  vale se o Tab não foi aberto na partida, porque nomes de jogadores confundem
  ("SAMOANP" virava Samoa). Uma partida só é dada como nova quando o Tab
  mostra outro mapa (2 leituras), mais de 3 min depois do último Tab.
- Se a tela pós-partida aparecer sem a legenda do resultado, o app preenche o
  Registro manual e só falta você clicar no resultado.
- Para calibrar sem jogar: `python -m owtracker.reproduzir dados/diagnostico.log FILIPE`.

## Heróis usados (trocas)

Cada partida guarda os seus heróis em ordem, com o tempo aproximado de cada um
(página da partida, "Heróis usados", e retratos pequenos no histórico). O
principal é o que você jogou por mais tempo.

A fonte do seu herói é o Tab: o nome escrito no painel à direita do placar.
- Depois que o Tab mostrou o seu herói, só outro Tab muda o herói; as legendas
  não trocam mais nada (um aliado "FELIPE" de Doomfist já virou "FILIPE").
- A linha do tempo da partida usa só as leituras do painel. A hora de uma
  troca é a sua primeira fala com o herói novo entre os dois Tabs.
- Antes do primeiro Tab (ou em partidas sem Tab) valem as legendas, com
  cuidado: a mesma fala parada na tela conta uma vez só; um herói só entra com
  2 falas distintas ou com a mensagem "X trocou para Y"; o nome tem de ser o
  seu, aceitando só um caractere a mais ou a menos na ponta.
- As habilidades contam para o herói atual; depois de trocar de herói, abra o
  Tab para o app saber.

## Estatísticas do herói (painel do Tab)

O Tab mostra, à direita do placar, as estatísticas próprias do herói que você
está jogando: precisão da arma, "Cura com Ajuste", "Kits médicos hackeados"...
O app lê esse painel a cada Tab (e no Tab depois do fim, com os números
finais) e mostra:

- na página da partida, "Estatísticas do herói", com cada número comparado à
  sua média nas outras partidas com o herói (contagens por 10 min jogados);
- na página do herói, a média, o melhor valor, a média nas vitórias e nas
  derrotas e as últimas partidas de cada estatística.

Como funciona (`painel.py`):
- os rótulos e a maioria dos valores vêm do OCR; dígito sozinho vem do
  reconhecedor próprio; os números das caixas do topo (fonte estilizada) são
  lidos com recortes ampliados e, se for um dígito só, com o recorte repetido
  lado a lado ("8" vira "888", que o OCR lê);
- o herói do painel é o nome escrito nele. A fonte é estilizada e o OCR lê
  torto ("ROBOHOG", "RRlNHIJUNKfR"): várias leituras, cada uma comparada com
  a lista de heróis, e ganha o mais votado com folga. Sem o nome, vale o herói
  dono das estatísticas exclusivas da tela (as comuns a vários, como
  "Auto-cura", não contam). O retrato da sua linha não decide nada;
- singular e plural viram a mesma estatística ("Kit médico hackeado" = "Kits
  médicos hackeados"); um valor de outro tipo (um tempo lido como número) é
  descartado.

As estatísticas de cada herói ficam na tabela `estatistica_heroi`: começa com
as já mapeadas (`referencia/estatisticas.json`) e aprende as dos outros heróis
quando você joga com eles. Para preencher partidas antigas a partir dos prints
guardados: `python ferramentas/recuperar_estatisticas.py --gravar`.

## Uso de habilidades

Com o seu herói conhecido (pela legenda), o app conta quantas vezes você usou
cada habilidade e mostra isso na página da partida ("Suas habilidades"), na
página do herói ("Uso de habilidades": média por partida, total, máximo e as
últimas partidas) e no cartão da partida em andamento.

- As teclas são lidas de forma passiva (`GetAsyncKeyState`, `entradas.py`), só
  com o jogo em primeiro plano. Nada é enviado ao jogo e a memória dele não é lida.
- Teclas consideradas: Shift, E, Q, botão direito e R, nas posições padrão do
  jogo. Quem mudou as teclas no jogo terá contagens erradas.
- Um aperto só conta se a habilidade já saiu da recarga (85% do tempo base,
  porque vantagens e subfunções reduzem um pouco a recarga). Assim, apertar
  várias vezes seguidas conta um uso só.
- Não conta com o chat aberto (Enter… Enter/Esc) nem morto ("RESSURGIRÁ EM").
- A suprema conta pelos pixels do HUD: o círculo do centro mostra a suprema
  pronta (anel branco com brilho amarelo-esverdeado). Conta quando você aperta
  Q com ela vista pronta nos últimos 4 s e depois ela some por 2 leituras
  seguidas (a leitura oscila com efeitos na tela, como a invisibilidade da
  Sombra). Sem o Q (morreu com ela pronta, abriu o Tab) não conta.
- O que conta como habilidade fica em `habilidades.py`. Ficam de fora: tiros
  (o botão direito da Lifeweaver, por exemplo), habilidades sem recarga ou com
  recarga muito curta, e barreiras de segurar (Reinhardt, Brigitte...).

Com o modo diagnóstico ligado, `dados/teclas.log` grava cada tecla de
habilidade e o que o detector fez com ela: contou, estava em recarga, chat
aberto, morto, aguardando confirmar o herói. Grava também quando o HUD mostra a
suprema pronta e quando ela deixa de estar pronta, com ou sem Q. Só as teclas
de habilidade, Enter e Esc entram no registro, nunca o que você digita.

## Modo diagnóstico (ligado por padrão nesta fase)

Para calibrar com as telas reais do jogo, o app guarda:
- `dados/diagnostico.log`: o texto lido em cada tela;
- `capturas/diagnostico/`: alguns prints reduzidos (no máximo 300, os antigos são apagados).

Liga e desliga no menu do ícone da bandeja (*Diagnóstico*).

## Referência do jogo (heróis, habilidades, mapas, modos)

`owtracker/referencia/*.json` tem o catálogo atual do jogo, em pt-BR e inglês:
54 heróis (função, subfunção, vida/armadura/escudo, habilidades com tipo, tecla,
recarga e descrição, vantagens), 3 funções, 10 subfunções, 30 mapas de
Partida Rápida/Competitiva e seus 5 modos, com as URLs dos ícones oficiais.

Ao abrir, o app instala isso como tabelas no próprio banco (`dados/partidas.db`):
`funcao`, `subfuncao`, `heroi`, `habilidade`, `modo_mapa` e `mapa`. Cada partida
tem `heroi_id`/`mapa_id`, e a view **`vw_partidas`** traz o histórico já cruzado
(função, subfunção, modo do mapa). Exemplo:

```sql
SELECT subfuncao, COUNT(*) AS jogos, SUM(resultado = 'Vitória') AS vitorias
FROM vw_partidas GROUP BY subfuncao;
```

Atualizar quando sair herói/mapa novo:

```
python ferramentas/coletar_referencia.py   # site oficial (pt-BR/en) + Overwatch Wiki
python ferramentas/baixar_assets.py        # ícones e imagens (~27 MB, uso pessoal)
```

As vantagens (nome, descrição e ícone) vêm das páginas oficiais dos heróis, que
estão sempre na versão atual do jogo; a wiki só completa detalhes quando a
vantagem existe com o mesmo nome. Ícone novo: rode os dois e depois
`python ferramentas/avaliar_vantagens.py` para conferir.

```
```

## Estrutura

```
owtracker/
  app.py       ponto de entrada: sobe o serviço, a bandeja e o servidor local
  servico.py   liga o monitor ao banco (fila) e à nuvem; estado da bandeja
  nuvem.py     conta da plataforma: login, envio das partidas, correções do site
  bandeja.py   ícone perto do relógio, menu e avisos do Windows
  janela.py    janela do app (CustomTkinter): conectar a conta e o painel do capturador
  servidor.py  servidor local (127.0.0.1): retorno do Discord e página reserva de conectar
  sistema.py   Windows: iniciar com o sistema
  monitor.py   thread do modo automático + diagnóstico
  detector.py  regras: mapa, herói, modo e fim de partida
  captura.py   captura DXGI (tela cheia) com reserva GDI; acha a janela do jogo
  ocr.py       OCR do Windows (Windows.Media.Ocr) via ctypes
  placar.py    leitura do placar (Tab): acha a sua linha e as colunas
  painel.py    painel do herói no Tab: estatísticas específicas do herói
  habilidades.py  habilidades contáveis de cada herói (tecla e recarga)
  entradas.py  leitura passiva das teclas de habilidade
  digitos.py   reconhecedor de dígitos próprio (completa o que o OCR pula)
  com.py       mini camada para chamar COM/WinRT
  imagem.py    recorte e redução de imagens
  janelas.py   atalhos globais, captura GDI, encoder PNG
  banco.py     SQLite: fila local das partidas e o que o detector aprendeu
  catalogo.py  referência do jogo (lê referencia/*.json e cria as tabelas)
  dados.py     listas da interface/detector (vêm do catálogo)
  referencia/  catálogo em JSON (+ assets/ com as imagens, fora do git)
ferramentas/
  coletar_referencia.py  gera o catálogo a partir das fontes
  baixar_assets.py       baixa os ícones e imagens do catálogo
  avaliar_retratos.py    mede a identificação dos heróis em telas conferidas
  avaliar_vantagens.py   mede a leitura das vantagens em telas conferidas
```

Herói ou mapa novo: adicione em `owtracker/dados.py`. Se o jogo mostrar o nome
diferente (tradução), coloque em `APELIDOS_MAPAS` / `APELIDOS_HEROIS`.
