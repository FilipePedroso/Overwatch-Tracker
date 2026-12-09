// OW Tracker (site): interface. Os dados vêm do Supabase por dados.js, que
// responde às mesmas rotas /api/... da versão local; a conta, por entrada.js.
"use strict";

// ------------------------------------------------------------------ estado

const app = {
  catalogo: null,
  partidas: [],
  usuario: null,  // {id, email, apelido, battletag, provedores} (entrada.js)
  jogadores: {},  // times de cada partida, carregados sob demanda
  habilidadesPartida: {},  // uso de habilidades por partida (sob demanda)
  habilidadesHeroi: {},    // uso de habilidades por herói (sob demanda)
  inimigos: {},            // heróis inimigos de cada partida, para o winrate contra (sob demanda)
  estatisticasPartida: {}, // painel do herói no Tab, por partida (sob demanda)
  estatisticasHeroi: {},   // idem, todas as partidas de um herói (sob demanda)
  historicoTimes: {},      // números finais dos dois times de todas as partidas, para as dicas ao vivo (sob demanda)
  dicasAbertas: new Set(), // dicas ao vivo com o texto aberto (o cartão é redesenhado a cada Tab)
  filtros: carregarFiltros(),
  ref: {},  // índices do catálogo
};

function carregarFiltros() {
  try {
    return { periodo: "tudo", fila: "todas", ...JSON.parse(localStorage.getItem("filtros") || "{}") };
  } catch {
    return { periodo: "tudo", fila: "todas" };
  }
}
function salvarFiltros() {
  try { localStorage.setItem("filtros", JSON.stringify(app.filtros)); } catch { /* sem armazenamento: tudo bem */ }
}

const normalizar = (t) => (t || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]/gi, "").toLowerCase();
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => (n === null || n === undefined ? "—" : Math.round(n).toLocaleString("pt-BR"));
const COLUNAS = ["eliminacoes", "assistencias", "mortes", "dano", "cura", "mitigado"];
const CORES_FUNCAO = { tank: "var(--tank)", damage: "var(--damage)", support: "var(--support)" };
const TIPOS_HABILIDADE = {
  arma: "Arma", habilidade: "Habilidade", suprema: "Suprema", passiva: "Passiva",
  vantagem_menor: "Vantagem menor", vantagem_maior: "Vantagem maior",
};

// Teclas e tempos vêm da wiki em inglês.
const TECLAS = {
  "primary fire": "Disparo primário", "secondary fire": "Disparo secundário", "ability 1": "Habilidade 1",
  "ability 2": "Habilidade 2", "ability 3": "Habilidade 3", "ultimate": "Suprema", "melee": "Corpo a corpo",
  "jump": "Pular", "crouch": "Agachar", "reload": "Recarregar", "interact": "Interagir",
};
const traduzirTecla = (t) => t.split(/\s*(?:,|\bor\b)\s*/i).map((k) => TECLAS[k.trim().toLowerCase()] || k.trim()).join(" ou ");
const traduzirTempo = (t) => t.replace(/\s*seconds?\b/gi, " s").replace(/\bper\b/gi, "por");

function indexar() {
  const c = app.catalogo, r = app.ref;
  r.heroi = Object.fromEntries(c.herois.map((h) => [h.id, h]));
  r.heroiNome = {};
  for (const h of c.herois) for (const n of [h.nome, h.nome_en, h.id]) r.heroiNome[normalizar(n)] = h;
  r.mapa = Object.fromEntries(c.mapas.map((m) => [m.id, m]));
  r.mapaNome = {};
  for (const m of c.mapas) for (const n of [m.nome, m.nome_en, m.id]) r.mapaNome[normalizar(n)] = m;
  r.funcao = Object.fromEntries(c.funcoes.map((f) => [f.id, f]));
  r.sub = Object.fromEntries(c.subfuncoes.map((s) => [s.id, s]));
  r.modo = Object.fromEntries(c.modos.map((m) => [m.id, m]));
}
const heroiDe = (p) => app.ref.heroi[p.heroi_id] || app.ref.heroiNome[normalizar(p.heroi)];
const mapaDe = (p) => app.ref.mapa[p.mapa_id] || app.ref.mapaNome[normalizar(p.mapa)];

// ------------------------------------------------------------------ cálculos

function filtradas() {
  const agora = new Date();
  const inicioHoje = new Date(agora.getFullYear(), agora.getMonth(), 1 * agora.getDate());
  const limite = { hoje: inicioHoje, "7d": new Date(agora - 7 * 864e5), "30d": new Date(agora - 30 * 864e5) }[app.filtros.periodo];
  return app.partidas.filter((p) =>
    (!limite || new Date(p.data_hora) >= limite) &&
    (app.filtros.fila === "todas" || p.modo === app.filtros.fila));
}
const vitorias = (l) => l.filter((p) => p.resultado === "Vitória").length;
const derrotas = (l) => l.filter((p) => p.resultado === "Derrota").length;
function taxa(l) {
  const decididas = vitorias(l) + derrotas(l);
  return decididas ? Math.round((100 * vitorias(l)) / decididas) : null;
}
function media(l, campo) {
  const v = l.map((p) => p[campo]).filter((x) => x !== null && x !== undefined);
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
}
const corTaxa = (t) => (t === null ? "var(--texto-3)" : t >= 55 ? "var(--vitoria)" : t >= 45 ? "var(--laranja)" : "var(--derrota)");
const pct = (t) => (t === null ? "—" : `${t}%`);
function agrupar(l, chave) {
  const g = new Map();
  for (const p of l) {
    const k = typeof chave === "function" ? chave(p) : p[chave];
    if (k === undefined || k === null) continue;
    if (!g.has(k)) g.set(k, []);
    g.get(k).push(p);
  }
  return g;
}
function quando(iso) {
  const d = new Date(iso);
  return d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" }) + " " +
         d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
}
function haQuanto(iso) {
  const min = Math.round((Date.now() - new Date(iso)) / 60000);
  if (min < 1) return "agora há pouco";
  if (min < 60) return `há ${min} min`;
  const h = Math.round(min / 60);
  return h < 48 ? `há ${h} h` : `há ${Math.round(h / 24)} dias`;
}

// ------------------------------------------------------------------ componentes

function filtrosHtml() {
  const periodo = [["hoje", "Hoje"], ["7d", "7 dias"], ["30d", "30 dias"], ["tudo", "Tudo"]];
  const fila = [["todas", "Todas"], ["Competitivo", "Competitivo"], ["Partida Rápida", "Partida Rápida"]];
  const chips = (grupo, opcoes) => `<div class="chips" data-filtro="${grupo}">${opcoes.map(([v, n]) =>
    `<button data-valor="${v}" class="${app.filtros[grupo] === v ? "ativo" : ""}">${n}</button>`).join("")}</div>`;
  return `<div class="filtros">${chips("periodo", periodo)}${chips("fila", fila)}</div>`;
}

function linhaPartida(p, completa = false) {
  const h = heroiDe(p), m = mapaDe(p);
  const classe = { "Vitória": "vitoria", "Derrota": "derrota", "Empate": "empate" }[p.resultado];
  const modo = m ? app.ref.modo[m.modo] : null;
  const eam = [p.eliminacoes, p.assistencias, p.mortes].map((v) => v ?? "?").join("/");
  const extras = completa
    ? `<div class="stat"><b>${p.eliminacoes ?? "—"}</b><small>Elim.</small></div>
       <div class="stat"><b>${p.assistencias ?? "—"}</b><small>Assist.</small></div>
       <div class="stat"><b>${p.mortes ?? "—"}</b><small>Mortes</small></div>`
    : `<div class="stat"><b>${p.eliminacoes === null && p.mortes === null ? "—" : eam}</b><small>E / A / M</small></div>`;
  return `<div class="partida ${classe}" data-abrir="${p.id}" title="Ver a partida">
    ${m ? `<img class="mapa-fundo" src="${m.imagem}" alt="">` : ""}
    <div class="faixa"></div>
    ${h ? `<img class="retrato" src="${h.retrato}" alt="">` : `<div class="retrato"></div>`}
    <div class="quem"><b>${esc(h ? h.nome : p.heroi)}${trocasMini(p)}</b>
      <span>${modo ? `<img src="${modo.icone}" alt="">` : ""}${esc(m ? m.nome : p.mapa)} <span class="fila">· ${esc(p.modo)}</span></span></div>
    ${extras}
    <div class="stat"><b>${fmt(p.dano)}</b><small>Dano</small></div>
    <div class="stat"><b>${fmt(p.cura)}</b><small>Cura</small></div>
    <div class="stat"><b>${fmt(p.mitigado)}</b><small>Mitigado</small></div>
    <div class="res">${esc(p.resultado)}<small>${quando(p.data_hora)}</small></div>
  </div>`;
}

const duracao = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

function trocasMini(p) {
  // Na linha do histórico: os heróis da partida em ordem, quando houve troca.
  if (!(p.herois?.length > 1)) return "";
  return `<span class="trocas">${p.herois.map((x) => {
    const h = app.ref.heroi[x.heroi_id];
    return h ? `<img src="${h.retrato}" alt="" title="${esc(`${h.nome} · ${duracao(x.segundos)}`)}">` : "";
  }).join("")}</span>`;
}

function blocoHeroisDaPartida(p) {
  // Linha do tempo dos seus heróis (só aparece quando você trocou).
  if (!(p.herois?.length > 1)) return "";
  const total = p.herois.reduce((a, x) => a + x.segundos, 0) || 1;
  const partes = p.herois.map((x) => ({ ...x, h: app.ref.heroi[x.heroi_id], pct: Math.round((100 * x.segundos) / total) }));
  return `<section class="painel"><header><h2>Heróis usados</h2><small>em ordem, com o tempo aproximado de cada um</small></header>
    <div class="linha-herois">${partes.map((x) => `<div style="flex:${Math.max(x.segundos, 1)};background:${CORES_FUNCAO[x.h?.funcao] || "var(--texto-3)"}" class="trecho" title="${esc(x.h?.nome || x.heroi_id)}"></div>`).join("")}</div>
    <div class="herois-usados">${partes.map((x, i) => `${i ? `<span class="seta">→</span>` : ""}
      <a class="heroi-usado" href="#/herois/${x.heroi_id}">${x.h ? `<img src="${x.h.retrato}" alt="">` : ""}
        <div><b>${esc(x.h?.nome || x.heroi_id)}</b><small>${duracao(x.segundos)} · ${x.pct}%</small></div></a>`).join("")}</div>
  </section>`;
}

function anel(t, tamanho = 64) {
  const raio = tamanho / 2 - 5, volta = 2 * Math.PI * raio, c = tamanho / 2;
  return `<svg class="anel" viewBox="0 0 ${tamanho} ${tamanho}"><circle cx="${c}" cy="${c}" r="${raio}" stroke="#263048"/>
    <circle cx="${c}" cy="${c}" r="${raio}" stroke="${corTaxa(t)}" stroke-linecap="round"
      stroke-dasharray="${(volta * (t || 0)) / 100} ${volta}" transform="rotate(-90 ${c} ${c})"/></svg>`;
}

function itemBarra(icone, cor, nome, lista) {
  const t = taxa(lista);
  return `<div class="item">
    <div class="icone" style="background:color-mix(in srgb, ${cor} 22%, transparent)"><img src="${icone}" alt=""></div>
    <div><div class="nome">${esc(nome)}<span>${lista.length} partida${lista.length === 1 ? "" : "s"}</span></div>
      <div class="barra"><i style="width:${Math.max(t ?? 0, lista.length ? 3 : 0)}%;background:${corTaxa(t)}"></i></div></div>
    <div class="pct" style="color:${corTaxa(t)}">${pct(t)}</div>
  </div>`;
}

function cartaoHeroiTop(h, lista) {
  const t = taxa(lista), e = media(lista, "eliminacoes"), m = media(lista, "mortes");
  return `<a class="heroi" href="#/herois/${h.id}">
    <img class="retrato" src="${h.retrato}" alt="">
    <div><b>${esc(h.nome)}<img src="${app.ref.funcao[h.funcao].icone}" alt=""></b>
      <div class="linha">${lista.length} partida${lista.length > 1 ? "s" : ""} · <span style="color:${corTaxa(t)};font-weight:600">${pct(t)}</span></div></div>
    <div class="barra"><i style="width:${Math.max(t ?? 0, 4)}%;background:${corTaxa(t)}"></i></div>
    <div class="numeros"><span>E/M <b>${e === null ? "—" : e.toFixed(1)}/${m === null ? "—" : m.toFixed(1)}</b></span><span>Dano <b>${fmt(media(lista, "dano"))}</b></span></div>
  </a>`;
}

function tendencia(lista) {
  const seq = [...lista].reverse().slice(-20);
  if (seq.length < 2) return `<div class="vazio">Jogue mais partidas para ver a tendência.</div>`;
  const pontos = seq.map((_, i) => taxa(seq.slice(0, i + 1)) ?? 0);
  const L = 300, H = 90, x = (i) => 6 + (i * (L - 12)) / (pontos.length - 1), y = (t) => H - 8 - (t * (H - 16)) / 100;
  const caminho = pontos.map((t, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(t).toFixed(1)}`).join(" ");
  const cor = (p) => (p.resultado === "Vitória" ? "var(--vitoria)" : p.resultado === "Derrota" ? "var(--derrota)" : "var(--empate)");
  return `<svg viewBox="0 0 ${L} ${H}" preserveAspectRatio="none">
      <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f99e1a" stop-opacity=".35"/><stop offset="1" stop-color="#f99e1a" stop-opacity="0"/></linearGradient></defs>
      <line x1="0" x2="${L}" y1="${y(50)}" y2="${y(50)}" stroke="#2a3550" stroke-dasharray="4 4"/>
      <path d="${caminho} L${x(pontos.length - 1)},${H} L${x(0)},${H} Z" fill="url(#g)"/>
      <path d="${caminho}" fill="none" stroke="#f99e1a" stroke-width="2.5" vector-effect="non-scaling-stroke"/>
      ${pontos.map((t, i) => `<circle cx="${x(i)}" cy="${y(t)}" r="3" fill="${cor(seq[i])}"/>`).join("")}
    </svg>
    <div class="sequencia">${seq.map((p) => `<i style="background:${cor(p)}" title="${quando(p.data_hora)} · ${esc(p.heroi)} · ${esc(p.resultado)}"></i>`).join("")}</div>`;
}

// ------------------------------------------------------------------ dashboard

function blocoBoasVindas() {
  return `<section class="ocioso">
    <span class="ponto" style="background:var(--laranja)"></span>
    <div><b>Sua conta ainda não tem partidas.</b> Abra o OW Tracker no PC e conecte esta conta: as partidas aparecem aqui sozinhas enquanto você joga.
    Também dá para usar <a href="#/historico">+ Registrar partida</a> no histórico.</div>
  </section>`;
}

// ------------------------------------------------------------------ partida ao vivo

// O capturador grava a partida em andamento a cada Tab (e reenvia a cada 60 s);
// sem notícia há mais que isso, o PC fechou no meio: não mostra.
const AO_VIVO_VALIDADE = 3 * 60_000;
let canalAoVivo = null;

function partidaAoVivo() {
  const a = app.aoVivo;
  if (!a?.dados || Date.now() - new Date(a.atualizado_em) > AO_VIVO_VALIDADE) return null;
  return a.dados;
}

function aplicarAoVivo(linha) {
  const anterior = app.aoVivo;
  app.aoVivo = linha;
  // partida nova/alterada/apagada (aqui, no PC ou em outro aparelho): recarrega a lista
  if (anterior && linha?.partidas_em && linha.partidas_em !== anterior.partidas_em) verificarNovidades();
  redesenharAoVivo();
}

function redesenharAoVivo() {
  const slot = document.getElementById("slot-ao-vivo");
  if (slot) slot.innerHTML = blocoAoVivo();
}

function conectarAoVivo(usuarioId) {
  if (canalAoVivo) return;
  const ler = () => lerAoVivo().then(aplicarAoVivo).catch(() => {});
  // a cada (re)conexão lê a linha: pega o que mudou enquanto estava desconectado
  canalAoVivo = assinarAoVivo(usuarioId, aplicarAoVivo, (status) => { if (status === "SUBSCRIBED") ler(); });
}

function desconectarAoVivo() {
  if (canalAoVivo) largarCanal(canalAoVivo);
  canalAoVivo = null;
  app.aoVivo = null;
}

function blocoAoVivo() {
  const p = partidaAoVivo();
  if (!p) {
    if (!app.partidas.length) return "";
    return `<section class="ocioso">
      <span class="ponto" style="background:var(--texto-3)"></span>
      <div><b>Nenhuma partida em andamento.</b> Com o OW Tracker aberto no PC, a partida aparece aqui ao vivo e é atualizada a cada Tab.</div>
    </section>`;
  }
  const h = app.ref.heroiNome[normalizar(p.heroi)], m = app.ref.mapaNome[normalizar(p.mapa)];
  const modo = m ? app.ref.modo[m.modo] : null, f = h ? app.ref.funcao[h.funcao] : null, s = h ? app.ref.sub[h.subfuncao] : null;
  const v = (c) => (p.placar && p.placar[c] !== undefined && p.placar[c] !== null ? fmt(p.placar[c]) : "—");
  const temPlacar = p.placar && Object.keys(p.placar).length;
  return `<section class="ao-vivo">
    ${m ? `<img class="fundo" src="${m.imagem}" alt="">` : ""}
    ${h ? `<img class="retrato-grande" src="${h.retrato}" alt="">` : `<div class="retrato-grande"></div>`}
    <div>
      <div class="selo-vivo"><span class="ponto"></span>AO VIVO</div>
      <h2>${esc(h ? h.nome : p.heroi || "Herói?")}</h2>
      <div class="detalhes">
        <span>${modo ? `<img src="${modo.icone}" alt="">` : ""}${esc(m ? `${m.nome} · ${modo ? modo.nome : ""}` : p.mapa || "Mapa?")}</span>
        ${f ? `<span><img src="${f.icone}" alt="">${esc(f.nome)}${s ? ` · ${esc(s.nome)}` : ""}</span>` : ""}
        ${p.modo ? `<span>${esc(p.modo)}</span>` : ""}
      </div>
      ${usosAoVivo(p.habilidades)}
    </div>
    <div class="placar-vivo">
      <div><div class="numero">${v("eliminacoes")}</div><small>Elim.</small></div>
      <div><div class="numero">${v("assistencias")}</div><small>Assist.</small></div>
      <div><div class="numero">${v("mortes")}</div><small>Mortes</small></div>
      <div><div class="numero">${v("dano")}</div><small>Dano</small></div>
      <div><div class="numero">${v("cura")}</div><small>Cura</small></div>
      <div><div class="numero">${v("mitigado")}</div><small>Mitigado</small></div>
    </div>
    <div class="rodape"><span>${temPlacar ? `Placar do último Tab · atualizado ${haQuanto(app.aoVivo.atualizado_em)}` : "Aperte Tab durante a partida para ver o placar aqui"}</span></div>
  </section>
  ${p.times ? blocoLeituraAoVivo(p, h) : ""}
  ${p.times ? `<div class="times">${painelTimeAoVivo("Seu time", "aliados", p.times.aliados || [])}${painelTimeAoVivo("Time inimigo", "inimigos", p.times.inimigos || [])}</div>` : ""}`;
}

// Função de um jogador do placar: pelo herói; sem ele, pela posição (fila por função).
const funcaoDoJogador = (j, lista) =>
  app.ref.heroi[j.heroi_id]?.funcao || (lista.length === 5 ? FUNCAO_POR_POSICAO[j.posicao] : null);

let historicoDasDicasCalculado = { linhas: null, historico: null };
function historicoParaDicas() {
  // Calculado uma vez por carga do histórico (as partidas mudam -> recarrega).
  const linhas = carregarSobDemanda("historicoTimes", "todas", "/api/historico-times");
  if (!linhas) return null;
  if (historicoDasDicasCalculado.linhas !== linhas) {
    const resultados = Object.fromEntries(app.partidas.map((p) => [p.id, p.resultado]));
    historicoDasDicasCalculado = { linhas, historico: historicoDasDicas(linhas, resultados, funcaoDoJogador) };
  }
  return historicoDasDicasCalculado.historico;
}

const chanceFrase = (chance, como) =>
  `Nas suas partidas que terminaram ${como}: ${chance.taxa}% de vitória (${partidasTxt(chance.n)})`;

const COMO_DICA = {
  "tanque-cai": "com essa diferença de mortes de tanque", "tanque-deles-cai": "com essa diferença de mortes de tanque",
  "suportes-caem": "com essa diferença de mortes de suporte", "suportes-deles-caem": "com essa diferença de mortes de suporte",
  "dano-dps": "com essa diferença de dano dos DPS", "dano-dps-bom": "com essa diferença de dano dos DPS",
};
const MARCA_DICA = { ruim: "▼", alerta: "!", bom: "▲", info: "•" };

function blocoLeituraAoVivo(p, h) {
  // O que o placar do último Tab diz e onde atuar (regras em dicas.js).
  const historico = historicoParaDicas();
  const { placar, dicas } = leituraDaPartida(p.times, {
    funcaoDe: funcaoDoJogador, heroi: (id) => app.ref.heroi[id], funcaoVoce: h?.funcao, historico,
  });
  if (!placar) return "";
  const total = placar.a + placar.i;
  const cabo = `<div class="cabo">
      <span class="lado aliados"><small>Mortes do<br>seu time</small><b>${placar.a}</b></span>
      <div class="barra" title="Mortes de cada time"><i class="aliados" style="flex:${placar.a || 0.001}"></i><i class="inimigos" style="flex:${placar.i || 0.001}"></i></div>
      <span class="lado inimigos"><b>${placar.i}</b><small>Mortes do<br>inimigo</small></span>
    </div>`;
  // Uma linha por dica (título e a vitória nas partidas parecidas); o que
  // fazer abre no clique, para o cartão não empurrar os times para fora da tela.
  const linhas = [
    ...(placar.titulo ? [{ ...placar, id: "placar", como: "com essa proporção de mortes" }] : []),
    ...dicas.map((d) => ({ ...d, como: COMO_DICA[d.id] || "assim" })),
  ];
  return `<section class="painel leitura-vivo">
    <header><h2>Leitura da partida</h2><small>mortes no placar do último Tab (${total})${historico ? ` · comparado com ${partidasTxt(historico.length)} suas` : ""}</small></header>
    ${cabo}
    ${linhas.length ? `<div class="dicas">${linhas.map(linhaDica).join("")}</div>` : ""}
  </section>`;
}

function linhaDica(d) {
  const alvo = d.heroiId ? app.ref.heroi[d.heroiId] : null;
  const aberta = app.dicasAbertas.has(d.id);
  const frase = d.chance ? chanceFrase(d.chance, d.como) : "";
  return `<div class="dica ${d.tipo}${d.id === "placar" ? " principal" : ""}${aberta ? " aberta" : ""}">
    <button type="button" class="dica-linha" data-dica="${esc(d.id)}" aria-expanded="${aberta}">
      ${alvo ? `<img class="sinal" src="${alvo.retrato}" alt="${esc(alvo.nome)}">` : `<span class="sinal">${MARCA_DICA[d.tipo]}</span>`}
      <b>${esc(d.titulo)}</b>
      ${d.chance ? `<span class="chance" style="color:${corTaxa(d.chance.taxa)}" title="${esc(frase)}">${d.chance.taxa}%<small>vitória</small></span>` : ""}
      <span class="seta" aria-hidden="true"></span>
    </button>
    ${aberta ? `<div class="dica-texto">${esc(d.texto)}${frase ? `<small>${esc(frase)}</small>` : ""}</div>` : ""}
  </div>`;
}

function usosAoVivo(lista) {
  // Contadores no cartão da partida em andamento (herói atual primeiro).
  if (!lista?.length) return "";
  return `<div class="usos-vivo">${lista.map((u) => {
    const h = app.ref.heroi[u.heroi_id];
    if (!h) return "";
    const a = habilidadeDe(h, u.habilidade_id);
    return `<span title="${esc(`${h.nome}: ${a.nome}`)}">${a.icone ? `<img src="${a.icone}" alt="">` : ""}<b>${u.usos}</b></span>`;
  }).join("")}</div>`;
}

function painelTimeAoVivo(titulo, time, lista) {
  // Igual ao da página da partida, só para ver (a correção é feita depois, na partida gravada).
  const soma = (c) => lista.reduce((t, j) => t + (j[c] || 0), 0);
  return `<section class="painel time ${time}">
    <header><h2>${titulo}</h2><small>E ${soma("eliminacoes")} · M ${soma("mortes")} · Dano ${fmt(soma("dano"))} · Cura ${fmt(soma("cura"))}</small></header>
    <div class="jogadores">
      <div class="jogador cabecalho"><span></span><span></span><span>E</span><span>A</span><span>M</span><span>Dano</span><span>Cura</span><span>Mit.</span></div>
      ${lista.map((j) => {
        const h = app.ref.heroi[j.heroi_id];
        const f = app.ref.funcao[h ? h.funcao : ["tank", "damage", "damage", "support", "support"][j.posicao]];
        return `<div class="jogador ${j.voce ? "voce" : ""}">
          ${h ? `<img class="retrato" src="${h.retrato}" alt="">` : `<div class="retrato"></div>`}
          <div class="quem">
            <div class="linha-heroi">${f ? `<img src="${f.icone}" alt="">` : ""}<b class="heroi-vivo">${esc(h ? h.nome : "Não identificado")}</b></div>
            <div class="linha-nome"><small>${esc(j.nome || "—")}</small></div>
          </div>
          ${["eliminacoes", "assistencias", "mortes"].map((c) => `<b>${j[c] ?? "—"}</b>`).join("")}
          ${["dano", "cura", "mitigado"].map((c) => `<b>${fmt(j[c])}</b>`).join("")}
        </div>`;
      }).join("")}
    </div></section>`;
}

// ------------------------------------------------------------------ linha do tempo (winrate diário)

const partidasTxt = (n) => `${n} partida${n === 1 ? "" : "s"}`;
const DIAS_SEMANA = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
const ALTURA_DIA = 64;  // px de cada lado da linha dos 50%

function blocoLinhaDoTempo(l) {
  // Um dia por coluna: barra para cima (acima de 50%) ou para baixo (abaixo),
  // e embaixo as partidas do dia, em ordem, como quadradinhos V/D/E.
  if (!l.length) return "";
  const porDia = agrupar(l, (p) => p.data_hora.slice(0, 10));
  const dias = [...porDia.keys()].sort();
  const cor = (p) => (p.resultado === "Vitória" ? "var(--vitoria)" : p.resultado === "Derrota" ? "var(--derrota)" : "var(--empate)");
  const dataDe = (d) => new Date(`${d}T12:00:00`);
  const dd = (d) => `${d.slice(8, 10)}/${d.slice(5, 7)}`;
  const resumo = dias.map((d) => ({ dia: d, partidas: porDia.get(d).sort((a, b) => a.data_hora.localeCompare(b.data_hora)), t: taxa(porDia.get(d)) }));
  const comTaxa = resumo.filter((r) => r.t !== null);
  // Melhor/pior dia: um dia de 1 partida (100% ou 0%) não diz muito; se
  // houver 2+ dias com 3 ou mais partidas, só eles disputam.
  const cheios = comTaxa.filter((r) => r.partidas.length >= 3);
  const candidatos = cheios.length >= 2 ? cheios : comTaxa;
  const melhor = candidatos.reduce((a, r) => (!a || r.t > a.t || (r.t === a.t && r.partidas.length > a.partidas.length) ? r : a), null);
  const pior = candidatos.reduce((a, r) => (!a || r.t < a.t || (r.t === a.t && r.partidas.length > a.partidas.length) ? r : a), null);
  const positivos = comTaxa.filter((r) => r.t > 50).length;
  // dias seguidos acima de 50% até hoje (ou o último dia jogado)
  let seguidos = 0;
  for (let i = comTaxa.length - 1; i >= 0 && comTaxa[i].t > 50; i--) seguidos++;

  const colunas = [];
  resumo.forEach((r, i) => {
    if (i) {
      const vazio = Math.round((dataDe(r.dia) - dataDe(resumo[i - 1].dia)) / 864e5) - 1;
      if (vazio > 0) colunas.push(`<div class="lt-pausa" title="${vazio} dia${vazio > 1 ? "s" : ""} sem jogar"><span>${vazio}d</span></div>`);
    }
    const v = vitorias(r.partidas), dr = derrotas(r.partidas), e = r.partidas.length - v - dr;
    const altura = r.t === null ? 0 : Math.max(3, (Math.abs(r.t - 50) / 50) * ALTURA_DIA);
    const acima = r.t !== null && r.t >= 50;
    const barra = r.t === null ? "" : `<i class="lt-barra ${r.t > 50 ? "pos" : r.t < 50 ? "neg" : "neutra"}"
      style="height:${altura}px;${acima ? `bottom:${ALTURA_DIA}px` : `top:${ALTURA_DIA}px`}"></i>`;
    const herois = [...agrupar(r.partidas, (p) => heroiDe(p)?.nome || p.heroi).entries()]
      .sort((a, b) => b[1].length - a[1].length).map(([n, x]) => `${n} ${vitorias(x)}V ${derrotas(x)}D`).join(" · ");
    const destaque = r === melhor && comTaxa.length > 1 ? "melhor" : r === pior && comTaxa.length > 1 ? "pior" : "";
    const data = dataDe(r.dia);
    colunas.push(`<div class="lt-dia ${destaque}" tabindex="0" aria-label="${esc(`${dd(r.dia)}: ${pct(r.t)}, ${v} vitórias, ${dr} derrotas`)}">
      <div class="lt-plot">${barra}${destaque ? `<b class="lt-rotulo" style="${acima ? `top:${ALTURA_DIA + 3}px` : `bottom:${ALTURA_DIA + 3}px`}">${pct(r.t)}</b>` : ""}</div>
      <div class="lt-data"><b>${dd(r.dia)}</b><small>${DIAS_SEMANA[data.getDay()]}</small></div>
      <div class="lt-partidas">${r.partidas.map((p) => `<i style="background:${cor(p)}"></i>`).join("")}</div>
      <div class="lt-dica"><b>${data.toLocaleDateString("pt-BR", { weekday: "long", day: "2-digit", month: "long" })}</b>
        <div class="lt-dica-taxa" style="color:${corTaxa(r.t)}">${pct(r.t)}</div>
        <div>${v} vitória${v === 1 ? "" : "s"} · ${dr} derrota${dr === 1 ? "" : "s"}${e ? ` · ${e} empate${e === 1 ? "" : "s"}` : ""}</div>
        <small>${esc(herois)}</small></div>
    </div>`);
  });

  return `<section class="painel linha-tempo"><header><h2>Linha do tempo</h2>
      <small>winrate por dia · ${dias.length} dia${dias.length === 1 ? "" : "s"} jogado${dias.length === 1 ? "" : "s"}</small></header>
    <div class="lt-resumo">
      ${melhor ? `<div><small>Melhor dia</small><b style="color:${corTaxa(melhor.t)}">${pct(melhor.t)}</b><span>${dd(melhor.dia)} · ${partidasTxt(melhor.partidas.length)}${candidatos === cheios ? " · dias com 3+" : ""}</span></div>` : ""}
      ${pior && comTaxa.length > 1 ? `<div><small>Pior dia</small><b style="color:${corTaxa(pior.t)}">${pct(pior.t)}</b><span>${dd(pior.dia)} · ${partidasTxt(pior.partidas.length)}${candidatos === cheios ? " · dias com 3+" : ""}</span></div>` : ""}
      <div><small>Dias positivos</small><b>${positivos}<em> / ${comTaxa.length}</em></b><span>acima de 50%</span></div>
      <div><small>Sequência atual</small><b>${seguidos}</b><span>${seguidos === 1 ? "dia acima" : "dias seguidos acima"} de 50%</span></div>
      <div><small>Partidas por dia</small><b>${decimal(l.length / dias.length)}</b><span>média nos dias jogados</span></div>
    </div>
    <div class="lt-grafico">
      <div class="lt-eixo"><span style="top:0">100%</span><span style="top:${ALTURA_DIA}px">50%</span><span style="top:${2 * ALTURA_DIA}px">0%</span></div>
      <div class="lt-rolagem"><div class="lt-colunas">${colunas.join("")}</div></div>
    </div>
    <div class="lt-legenda"><span><i style="background:var(--vitoria)"></i>vitória</span><span><i style="background:var(--derrota)"></i>derrota</span><span><i style="background:var(--empate)"></i>empate</span><span>barra: acima ou abaixo de 50% no dia · passe o mouse num dia para detalhes</span></div>
  </section>`;
}

function paginaDashboard() {
  const l = filtradas();
  const t = taxa(l), v = vitorias(l), d = derrotas(l), em = l.length - v - d;
  const e = media(l, "eliminacoes"), m = media(l, "mortes");
  const melhor = (campo) => l.reduce((a, p) => (p[campo] !== null && (!a || p[campo] > a[campo]) ? p : a), null);
  const melhorDano = melhor("dano"), melhorCura = melhor("cura");
  const porFila = agrupar(l, "modo");

  const porHeroi = [...agrupar(l, (p) => heroiDe(p)?.id).entries()]
    .sort((a, b) => b[1].length - a[1].length || (taxa(b[1]) ?? 0) - (taxa(a[1]) ?? 0)).slice(0, 6);
  const porFuncao = agrupar(l, (p) => heroiDe(p)?.funcao);
  const porSub = [...agrupar(l, (p) => heroiDe(p)?.subfuncao).entries()].sort((a, b) => b[1].length - a[1].length);
  const porModo = agrupar(l, (p) => mapaDe(p)?.modo);

  return `
  <div class="topo"><div><h1>Dashboard</h1>
    <div class="sub">${app.partidas.length ? `Última partida registrada ${haQuanto(app.partidas[0].data_hora)}` : "Nenhuma partida registrada ainda"}</div></div>
    ${filtrosHtml()}</div>
  <div id="slot-ao-vivo" class="slot-ao-vivo">${blocoAoVivo()}</div>
  ${app.partidas.length ? "" : blocoBoasVindas()}
  <section class="kpis">
    <div class="painel kpi winrate">${anel(t)}
      <div><small>Winrate</small><div class="numero">${t ?? "—"}<em>${t === null ? "" : "%"}</em></div>
      <div class="detalhe vde"><b>${v}V</b> · <i>${d}D</i> · ${em}E</div></div></div>
    <div class="painel kpi"><small>Partidas</small><div class="numero">${l.length}</div>
      <div class="detalhe">${[...porFila.entries()].map(([f, x]) => `${x.length} ${esc(f)}`).join(" · ") || "—"}</div></div>
    <div class="painel kpi"><small>Elim. / Mortes</small><div class="numero">${e === null ? "—" : e.toFixed(1)}<em> / ${m === null ? "—" : m.toFixed(1)}</em></div>
      <div class="detalhe">${e !== null && m ? `razão ${(e / m).toFixed(2)} por partida` : "média por partida"}</div></div>
    <div class="painel kpi"><small>Dano médio</small><div class="numero">${fmt(media(l, "dano"))}</div>
      <div class="detalhe">${melhorDano ? `melhor: ${fmt(melhorDano.dano)} de ${esc(melhorDano.heroi)}` : "—"}</div></div>
    <div class="painel kpi"><small>Cura média</small><div class="numero">${fmt(media(l, "cura"))}</div>
      <div class="detalhe">${melhorCura ? `melhor: ${fmt(melhorCura.cura)} de ${esc(melhorCura.heroi)}` : "—"}</div></div>
  </section>
  <div class="grade">
    <div class="coluna">
      <section class="painel"><header><h2>Partidas recentes</h2><a href="#/historico">Ver histórico →</a></header>
        <div class="partidas">${l.slice(0, 8).map((p) => linhaPartida(p)).join("") || `<div class="vazio">Nenhuma partida neste filtro.</div>`}</div></section>
      <section class="painel"><header><h2>Heróis mais jogados</h2><a href="#/herois">Todos os heróis →</a></header>
        ${porHeroi.length ? `<div class="herois-top">${porHeroi.map(([id, x]) => cartaoHeroiTop(app.ref.heroi[id], x)).join("")}</div>` : `<div class="vazio">Sem partidas.</div>`}</section>
    </div>
    <div class="coluna">
      <section class="painel"><header><h2>Por função</h2></header><div class="lista">
        ${app.catalogo.funcoes.map((f) => itemBarra(f.icone, CORES_FUNCAO[f.id], f.nome, porFuncao.get(f.id) || [])).join("")}</div></section>
      <section class="painel"><header><h2>Modos de mapa</h2><a href="#/mapas">Mapas →</a></header><div class="modos">
        ${app.catalogo.modos.map((mo) => { const x = porModo.get(mo.id) || [], tm = taxa(x);
          return `<div class="modo" title="${esc(mo.descricao)}"><img src="${mo.icone}" alt=""><b style="color:${corTaxa(tm)}">${pct(tm)}</b><small>${esc(mo.nome)}</small><small>${x.length} jogos</small></div>`; }).join("")}</div></section>
      <section class="painel"><header><h2>Subfunções</h2></header><div class="lista">
        ${porSub.map(([id, x]) => { const s = app.ref.sub[id]; return itemBarra(s.icone, CORES_FUNCAO[s.funcao], s.nome, x); }).join("") || `<div class="vazio">Sem partidas.</div>`}</div></section>
      <section class="painel"><header><h2>Tendência</h2><small>winrate acumulado · últimas 20</small></header>
        <div class="tendencia">${tendencia(l)}</div></section>
    </div>
  </div>
  ${blocoLinhaDoTempo(l)}`;
}

// ------------------------------------------------------------------ histórico

let buscaHistorico = "";
function paginaHistorico() {
  const termo = normalizar(buscaHistorico);
  const l = filtradas().filter((p) => !termo || normalizar(`${p.heroi} ${p.mapa} ${p.modo} ${p.resultado} ${p.modo_mapa}`).includes(termo));
  return `
  <div class="topo"><div><h1>Histórico</h1><div class="sub">Clique numa partida para corrigir ou apagar</div></div>${filtrosHtml()}</div>
  <section class="painel historico">
    <header><h2>${l.length} partida${l.length === 1 ? "" : "s"}</h2><span></span></header>
    <div class="ferramentas">
      <input class="busca" id="busca" placeholder="Buscar herói, mapa, modo…" value="${esc(buscaHistorico)}">
      <button class="botao principal" data-nova>+ Registrar partida</button>
    </div>
    <div class="partidas">${l.map((p) => linhaPartida(p, true)).join("") || `<div class="vazio">Nenhuma partida encontrada.</div>`}</div>
  </section>`;
}

// ------------------------------------------------------------------ heróis

let funcaoHerois = "todas";
function paginaHerois() {
  const porHeroi = agrupar(filtradas(), (p) => heroiDe(p)?.id);
  const lista = app.catalogo.herois
    .filter((h) => funcaoHerois === "todas" || h.funcao === funcaoHerois)
    .sort((a, b) => (porHeroi.get(b.id)?.length || 0) - (porHeroi.get(a.id)?.length || 0) || a.nome.localeCompare(b.nome));
  const abas = [["todas", "Todos"], ...app.catalogo.funcoes.map((f) => [f.id, f.nome])];
  return `
  <div class="topo"><div><h1>Heróis</h1><div class="sub">${app.catalogo.herois.length} heróis · ordenados pelos que você mais joga</div></div>${filtrosHtml()}</div>
  <section class="painel">
    <header><div class="chips" data-funcao-herois>${abas.map(([id, n]) => `<button data-valor="${id}" class="${funcaoHerois === id ? "ativo" : ""}">${n}</button>`).join("")}</div><span></span></header>
    <div class="galeria">${lista.map((h) => {
      const x = porHeroi.get(h.id) || [], t = taxa(x);
      return `<a class="cartao-heroi ${x.length ? "" : "nunca"}" href="#/herois/${h.id}">
        ${h.novo ? `<span class="novo">NOVO</span>` : ""}
        <img class="retrato" src="${h.retrato}" alt="">
        <div class="info"><b>${esc(h.nome)}<img src="${app.ref.sub[h.subfuncao].icone}" alt="" title="${esc(app.ref.sub[h.subfuncao].nome)}"></b>
          <small>${x.length ? `${x.length} partida${x.length > 1 ? "s" : ""} · <span style="color:${corTaxa(t)}">${pct(t)}</span>` : "Nunca jogado"}</small></div></a>`;
    }).join("")}</div>
  </section>`;
}

function melhoresEPiores(grupos, quantos = 3) {
  // grupos: [[chave, partidas]]. Uma regra só, igual com qualquer filtro:
  // winrate de 50% ou mais vai para os melhores, abaixo disso para os piores.
  // No empate vem primeiro quem tem mais partidas (amostra maior).
  const base = grupos.filter(([, x]) => taxa(x) !== null);
  const melhores = base.filter(([, x]) => taxa(x) >= 50)
    .sort((a, b) => taxa(b[1]) - taxa(a[1]) || b[1].length - a[1].length).slice(0, quantos);
  const piores = base.filter(([, x]) => taxa(x) < 50)
    .sort((a, b) => taxa(a[1]) - taxa(b[1]) || b[1].length - a[1].length).slice(0, quantos);
  return { melhores, piores };
}

function blocoModosDoHeroi(l) {
  const porModo = agrupar(l, (p) => mapaDe(p)?.modo);
  return `<section class="painel"><header><h2>Modos de mapa</h2><small>seu winrate com este herói</small></header><div class="modos">
    ${app.catalogo.modos.map((mo) => { const x = porModo.get(mo.id) || [], tm = taxa(x);
      return `<div class="modo ${x.length ? "" : "sem-jogos"}" title="${esc(mo.descricao)}"><img src="${mo.icone}" alt=""><b style="color:${corTaxa(tm)}">${pct(tm)}</b><small>${esc(mo.nome)}</small><small>${x.length} jogo${x.length === 1 ? "" : "s"}</small></div>`; }).join("")}</div></section>`;
}

function blocoMapasDoHeroi(l) {
  const r = melhoresEPiores([...agrupar(l, (p) => mapaDe(p)?.id).entries()]);
  if (!r.melhores.length && !r.piores.length) return "";
  const item = ([id, x]) => { const m = app.ref.mapa[id], mo = app.ref.modo[m.modo];
    return `<a class="sem-estilo" href="#/mapas/${id}">${itemBarra(mo.icone, "var(--laranja)", m.nome, x)}</a>`; };
  return `<section class="painel"><header><h2>Mapas</h2><small>seu winrate com este herói</small></header>
    ${r.melhores.length ? `<div class="rotulo-lista vitoria">Melhores</div><div class="lista">${r.melhores.map(item).join("")}</div>` : ""}
    ${r.piores.length ? `<div class="rotulo-lista derrota">Piores</div><div class="lista">${r.piores.map(item).join("")}</div>` : ""}</section>`;
}

let funcaoContra = "todas";  // filtro de função dos inimigos em "Contra heróis"
function blocoContraHerois(l) {
  const inimigos = carregarSobDemanda("inimigos", "todas", "/api/inimigos");
  if (!inimigos) return `<section class="painel"><div class="vazio">Carregando os confrontos…</div></section>`;
  const contra = new Map();
  let comTimes = 0;
  for (const p of l) {
    const lista = inimigos[p.id];
    if (!lista) continue;
    comTimes += 1;
    for (const id of new Set(lista)) { if (!contra.has(id)) contra.set(id, []); contra.get(id).push(p); }
  }
  if (!comTimes) {
    return `<section class="painel"><header><h2>Contra heróis</h2></header>
      <div class="vazio">Sem partidas com o time inimigo lido. Abra o <kbd>Tab</kbd> na partida para o app registrar os inimigos.</div></section>`;
  }
  const abas = [["todas", "Todos"], ...app.catalogo.funcoes.map((f) => [f.id, f.nome])];
  const filtro = `<div class="chips pequenas" data-funcao-contra>${abas.map(([id, n]) =>
    `<button data-valor="${id}" class="${funcaoContra === id ? "ativo" : ""}">${n}</button>`).join("")}</div>`;
  const r = melhoresEPiores([...contra.entries()].filter(([id]) =>
    app.ref.heroi[id] && (funcaoContra === "todas" || app.ref.heroi[id].funcao === funcaoContra)), 4);
  const item = ([id, x]) => { const h = app.ref.heroi[id];
    return `<a class="sem-estilo" href="#/herois/${id}">${itemBarra(h.retrato, CORES_FUNCAO[h.funcao], h.nome, x)}</a>`; };
  return `<section class="painel"><header><h2>Contra heróis</h2><small>${comTimes} partida${comTimes > 1 ? "s" : ""} com os inimigos lidos</small></header>
    <div class="filtro-bloco">${filtro}</div>
    ${r.melhores.length ? `<div class="rotulo-lista vitoria">Você vence mais contra</div><div class="lista contra">${r.melhores.map(item).join("")}</div>`
      : r.piores.length ? "" : `<div class="vazio">Nenhum confronto com heróis dessa função.</div>`}
    ${r.piores.length ? `<div class="rotulo-lista derrota">Você perde mais contra</div><div class="lista contra">${r.piores.map(item).join("")}</div>` : ""}</section>`;
}

function paginaHeroi(id) {
  const h = app.ref.heroi[id];
  if (!h) return `<div class="vazio">Herói não encontrado.</div>`;
  const f = app.ref.funcao[h.funcao], s = app.ref.sub[h.subfuncao];
  const l = filtradas().filter((p) => heroiDe(p)?.id === id), t = taxa(l);
  const melhorMapa = [...agrupar(l, (p) => mapaDe(p)?.id).entries()].sort((a, b) => b[1].length - a[1].length)[0];
  const grupos = ["arma", "habilidade", "suprema", "passiva", null];
  const habs = grupos.flatMap((g) => h.habilidades.filter((a) => (a.tipo || null) === g));
  const vantagens = h.habilidades.filter((a) => a.tipo && a.tipo.startsWith("vantagem"));
  const habilidadeHtml = (a) => `<div class="habilidade">
      ${a.icone ? `<img src="${a.icone}" alt="">` : "<span></span>"}
      <div>${a.tipo ? `<span class="tipo ${a.tipo}">${TIPOS_HABILIDADE[a.tipo]}</span>` : ""}
        <b>${esc(a.nome)}${a.nome_en && a.nome_en !== a.nome ? `<small>${esc(a.nome_en)}</small>` : ""}</b>
        <p>${esc(a.descricao || "")}</p></div>
      <div class="meta">${a.tecla ? `<kbd>${esc(traduzirTecla(a.tecla))}</kbd><br>` : ""}${a.recarga ? `recarga ${esc(traduzirTempo(a.recarga))}` : ""}</div>
    </div>`;
  return `
  <div class="topo"><a class="botao" href="#/herois">← Heróis</a>${filtrosHtml()}</div>
  <section class="cabeca-heroi">
    <img class="retrato" src="${h.retrato}" alt="">
    <div><h1>${esc(h.nome)}</h1>
      <div class="chips-info">
        <span class="chip"><img src="${f.icone}" alt="">${esc(f.nome)}</span>
        <span class="chip" title="${esc(s.descricao)}"><img src="${s.icone}" alt="">${esc(s.nome)}: ${esc(s.descricao)}</span>
        ${h.local ? `<span class="chip">${esc(h.local)}</span>` : ""}
        ${h.nome_real ? `<span class="chip">${esc(h.nome_real)}</span>` : ""}
      </div>
      <p>${esc(h.descricao)}</p></div>
    <div class="vitais">
      <div><div class="numero">${h.vida}</div><small>Vida</small></div>
      ${h.armadura ? `<div><div class="numero">${h.armadura}</div><small>Armadura</small></div>` : ""}
      ${h.escudo ? `<div><div class="numero">${h.escudo}</div><small>Escudo</small></div>` : ""}
    </div>
  </section>
  <section class="kpis">
    <div class="painel kpi winrate">${anel(t)}<div><small>Winrate</small><div class="numero">${t ?? "—"}<em>${t === null ? "" : "%"}</em></div>
      <div class="detalhe vde"><b>${vitorias(l)}V</b> · <i>${derrotas(l)}D</i></div></div></div>
    <div class="painel kpi"><small>Partidas</small><div class="numero">${l.length}</div>
      <div class="detalhe">${melhorMapa ? `mais jogado em ${esc(app.ref.mapa[melhorMapa[0]]?.nome || "?")}` : "—"}</div></div>
    <div class="painel kpi"><small>E / A / M</small><div class="numero" style="font-size:28px">${["eliminacoes", "assistencias", "mortes"].map((c) => (media(l, c) === null ? "—" : media(l, c).toFixed(1))).join(" / ")}</div><div class="detalhe">média por partida</div></div>
    <div class="painel kpi"><small>Dano médio</small><div class="numero">${fmt(media(l, "dano"))}</div><div class="detalhe">mitigado ${fmt(media(l, "mitigado"))}</div></div>
    <div class="painel kpi"><small>Cura média</small><div class="numero">${fmt(media(l, "cura"))}</div><div class="detalhe">por partida</div></div>
  </section>
  <div class="grade">
    <div class="coluna">
      ${blocoEstatisticasHeroi(h)}
      ${blocoHabilidadesHeroi(h)}
      <section class="painel"><header><h2>Habilidades</h2></header><div class="habilidades">${habs.map(habilidadeHtml).join("")}</div></section>
      ${vantagens.length ? `<section class="painel"><header><h2>Vantagens</h2><small>escolhidas durante a partida</small></header><div class="habilidades">${vantagens.map(habilidadeHtml).join("")}</div></section>` : ""}
    </div>
    <div class="coluna">
      <section class="painel"><header><h2>Suas partidas</h2></header>
        <div class="partidas">${l.slice(0, 10).map((p) => linhaPartidaCurta(p)).join("") || `<div class="vazio">Você ainda não jogou de ${esc(h.nome)} neste filtro.</div>`}</div></section>
      ${l.length ? blocoModosDoHeroi(l) + blocoMapasDoHeroi(l) + blocoContraHerois(l) : ""}
    </div>
  </div>`;
}

function linhaPartidaCurta(p) {
  const m = mapaDe(p), modo = m ? app.ref.modo[m.modo] : null;
  const classe = { "Vitória": "vitoria", "Derrota": "derrota", "Empate": "empate" }[p.resultado];
  return `<div class="partida ${classe}" data-abrir="${p.id}" style="grid-template-columns:4px minmax(0,1fr) 70px 78px">
    ${m ? `<img class="mapa-fundo" src="${m.imagem}" alt="">` : ""}
    <div class="faixa"></div>
    <div class="quem"><b>${esc(m ? m.nome : p.mapa)}</b><span>${modo ? `<img src="${modo.icone}" alt="">${esc(modo.nome)}` : ""} · ${esc(p.modo)}</span></div>
    <div class="stat"><b>${[p.eliminacoes, p.assistencias, p.mortes].map((v) => v ?? "?").join("/")}</b><small>E / A / M</small></div>
    <div class="res">${esc(p.resultado)}<small>${quando(p.data_hora)}</small></div></div>`;
}

// ------------------------------------------------------------------ mapas

function paginaMapas() {
  const porMapa = agrupar(filtradas(), (p) => mapaDe(p)?.id);
  return `
  <div class="topo"><div><h1>Mapas</h1><div class="sub">${app.catalogo.mapas.length} mapas da Partida Rápida e da Competitiva</div></div>${filtrosHtml()}</div>
  ${app.catalogo.modos.map((mo) => {
    const mapas = app.catalogo.mapas.filter((m) => m.modo === mo.id);
    const todas = mapas.flatMap((m) => porMapa.get(m.id) || []), tm = taxa(todas);
    return `<section class="painel">
      <div class="secao-modo"><img src="${mo.icone}" alt=""><h2>${esc(mo.nome)}</h2>
        <small style="color:var(--texto-3)">${todas.length} partidas</small><span class="pct" style="color:${corTaxa(tm)}">${pct(tm)}</span></div>
      <div class="mapas">${mapas.map((m) => {
        const x = porMapa.get(m.id) || [], t = taxa(x);
        return `<a class="mapa ${x.length ? "" : "nunca"}" href="#/mapas/${m.id}" title="${esc(m.nome_en)}">
          <img src="${m.imagem}" alt="">
          <b>${esc(m.nome)}</b>
          <small><span>${esc(m.pais)}</span><span>${x.length ? `${x.length} jogo${x.length > 1 ? "s" : ""} · <b style="color:${corTaxa(t)};font:inherit">${pct(t)}</b>` : "nunca jogado"}</span></small></a>`;
      }).join("")}</div></section>`;
  }).join("")}`;
}

// ------------------------------------------------------------------ partida (os dois times)

const FONTES = {
  voce: ["Você", "o seu herói, pelas legendas"],
  legendas: ["Legendas", "o jogador falou nas legendas com esse herói"],
  retrato: ["Retrato", "retrato reconhecido de partidas anteriores"],
  vantagens: ["Vantagens", "reconhecido pelos ícones de vantagem (pode errar)"],
  corrigido: ["Corrigido", "corrigido por você"],
};

function carregarJogadores(id) {
  if (app.jogadores[id] !== undefined) return app.jogadores[id];
  app.jogadores[id] = null;  // carregando
  api.ler(`/api/partidas/${id}/jogadores`)
    .then((lista) => { app.jogadores[id] = lista; })
    .catch((erro) => { app.jogadores[id] = []; mostrarToast(erro.message); })
    .then(() => { if (rota().pagina === "partidas") desenhar(); });
  return null;
}

// ------------------------------------------------------------------ uso de habilidades

function habilidadeDe(heroi, id) {
  const r = heroi.rastreaveis.find((a) => a.id === id) || {};
  const a = heroi.habilidades.find((x) => x.id === id) || {};
  return { id, nome: r.nome || a.nome || id, icone: a.icone, tecla: r.tecla_nome, recarga: r.recarga, tipo: r.tipo || a.tipo };
}

// O que mostrar quando uma consulta falha (em vez de "Carregando…" para sempre).
const VAZIO = {
  inimigos: {}, habilidadesPartida: [], estatisticasPartida: [],
  habilidadesHeroi: { partidas: 0, habilidades: [], por_partida: [] },
  estatisticasHeroi: { definicoes: [], partidas: [] },
  historicoTimes: [],
};
function carregarSobDemanda(cache, chave, url) {
  if (app[cache][chave] !== undefined) return app[cache][chave];
  app[cache][chave] = null;  // carregando
  api.ler(url)
    .then((dados) => { app[cache][chave] = dados; })
    .catch((erro) => { app[cache][chave] = VAZIO[cache]; mostrarToast(erro.message); })
    .then(desenhar);
  return null;
}

function cartaoHabilidade(a, numero, rotulo, extra = "") {
  return `<div class="uso ${numero === 0 ? "zero" : ""}">
    <div class="uso-icone">${a.icone ? `<img src="${a.icone}" alt="">` : ""}</div>
    <div class="uso-texto"><b>${esc(a.nome)}</b>
      <small>${a.tecla ? `<kbd>${esc(a.tecla)}</kbd>` : ""}${a.recarga ? ` recarga ${String(a.recarga).replace(".", ",")} s` : a.tipo === "suprema" ? " suprema" : ""}</small>${extra}</div>
    <div class="uso-numero"><div class="numero">${numero}</div><small>${rotulo}</small></div>
  </div>`;
}

// ------------------------------------------------------------------ estatísticas do herói (painel do Tab)

const decimal = (n, casas = 1) => n.toLocaleString("pt-BR", { minimumFractionDigits: 0, maximumFractionDigits: casas });
function valorEstat(valor, tipo) {
  if (valor === null || valor === undefined) return "—";
  if (tipo === "pct") return `${decimal(valor, 0)}%`;
  if (tipo === "tempo") return duracao(Math.round(valor));
  return valor >= 100 ? fmt(valor) : decimal(valor);
}
const rotuloEstat = (r) => r;  // como no jogo, em maiúsculas (siglas como PEM ficam certas)
// Contagens crescem com o tempo de jogo: para comparar partidas, por 10 min.
const por10min = (valor, segundos) => (segundos >= 120 ? (valor * 600) / segundos : null);
const mediaDe = (l) => (l.length ? l.reduce((a, b) => a + b, 0) / l.length : null);

function resumoEstat(def, partidas) {
  // Tudo o que a página do herói mostra de uma estatística.
  const com = partidas.filter((m) => m.valores[def.chave] !== undefined);
  const valores = com.map((m) => m.valores[def.chave]);
  const taxas = def.tipo === "num" ? com.map((m) => por10min(m.valores[def.chave], m.segundos)).filter((v) => v !== null) : [];
  const usarTaxa = def.tipo === "num" && taxas.length === com.length && com.length > 0;
  const medida = (m) => (usarTaxa ? por10min(m.valores[def.chave], m.segundos) : m.valores[def.chave]);
  return {
    com, usarTaxa, medida,
    media: mediaDe(com.map(medida)), mediaPartida: mediaDe(valores), melhor: valores.length ? Math.max(...valores) : null,
    vitorias: mediaDe(com.filter((m) => m.resultado === "Vitória").map(medida)),
    derrotas: mediaDe(com.filter((m) => m.resultado === "Derrota").map(medida)),
  };
}

function blocoEstatisticasPartida(p) {
  if (!p.tem_estatisticas) return "";
  const lista = carregarSobDemanda("estatisticasPartida", p.id, `/api/partidas/${p.id}/estatisticas`);
  if (!lista) return `<section class="painel"><div class="vazio">Carregando as estatísticas do herói…</div></section>`;
  const porHeroi = agrupar(lista, "heroi_id");
  const ordem = [...new Set([...(p.herois || []).map((x) => x.heroi_id), ...porHeroi.keys()])].filter((id) => porHeroi.has(id));
  return `<section class="painel"><header><h2>Estatísticas do herói</h2><small>do painel do Tab · comparadas com a sua média nas outras partidas</small></header>
    ${ordem.map((heroiId) => {
      const h = app.ref.heroi[heroiId], estat = porHeroi.get(heroiId);
      const geral = carregarSobDemanda("estatisticasHeroi", heroiId, `/api/herois/${heroiId}/estatisticas`);
      const outras = geral ? geral.partidas.filter((m) => m.partida_id !== p.id) : [];
      const segundos = (p.herois || []).filter((x) => x.heroi_id === heroiId).reduce((a, x) => a + x.segundos, 0);
      return `<div class="usos-heroi">${ordem.length > 1 && h ? `<div class="usos-titulo"><img src="${h.retrato}" alt="">${esc(h.nome)}</div>` : ""}
        <div class="estats">${estat.map((e) => {
          const r = resumoEstat(e, outras);
          const meu = r.usarTaxa ? por10min(e.valor, segundos) : e.valor;
          let comparacao = "";
          if (r.com.length >= 2 && r.media !== null && meu !== null && (r.media > 0 || meu > 0)) {
            const dif = e.tipo === "pct" ? meu - r.media : r.media > 0 ? (100 * (meu - r.media)) / r.media : 100;
            const texto = e.tipo === "pct" ? `${decimal(Math.abs(dif), 0)} p.p.` : `${decimal(Math.abs(dif), 0)}%`;
            comparacao = Math.abs(dif) < 3 ? `<small class="igual">na média</small>`
              : `<small class="${dif > 0 ? "acima" : "abaixo"}" title="sua média: ${valorEstat(r.media, e.tipo)}${r.usarTaxa ? " por 10 min" : ""}">${dif > 0 ? "▲" : "▼"} ${texto}</small>`;
          }
          return `<div class="estat"><div class="numero">${valorEstat(e.valor, e.tipo)}</div>
            <div class="estat-rotulo">${esc(rotuloEstat(e.rotulo))}</div>${comparacao}</div>`;
        }).join("")}</div></div>`;
    }).join("")}</section>`;
}

function blocoEstatisticasHeroi(h) {
  const dados = carregarSobDemanda("estatisticasHeroi", h.id, `/api/herois/${h.id}/estatisticas`);
  if (!dados) return `<section class="painel"><div class="vazio">Carregando as estatísticas…</div></section>`;
  if (!dados.definicoes.length) return "";
  if (!dados.partidas.length) {
    return `<section class="painel"><header><h2>Estatísticas de ${esc(h.nome)}</h2><small>painel do herói no Tab</small></header>
      <div class="estats-mapeadas">${dados.definicoes.map((d) => `<span class="chip">${esc(rotuloEstat(d.rotulo))}</span>`).join("")}</div>
      <div class="vazio">Ainda sem partidas com esses números. Abra o <kbd>Tab</kbd> durante a partida e no fim dela.</div></section>`;
  }
  const n = dados.partidas.length, recentes = dados.partidas.slice(-12);
  const cor = (m) => (m.resultado === "Vitória" ? "var(--vitoria)" : m.resultado === "Derrota" ? "var(--derrota)" : "var(--texto-3)");
  return `<section class="painel"><header><h2>Estatísticas de ${esc(h.nome)}</h2>
      <small>painel do Tab · ${n} partida${n > 1 ? "s" : ""}</small></header>
    <div class="tabela-estats">
      <div class="cabeca"><span>Estatística</span><span>Média</span><span>Melhor</span><span title="média nas vitórias e nas derrotas">Vitórias · Derrotas</span><span>Últimas partidas</span></div>
      ${dados.definicoes.map((d) => {
        const r = resumoEstat(d, dados.partidas);
        if (!r.com.length) return "";
        const serie = recentes.filter((m) => m.valores[d.chave] !== undefined);
        const maior = Math.max(1e-9, ...serie.map(r.medida));
        const difVD = r.vitorias !== null && r.derrotas !== null ? r.vitorias - r.derrotas : null;
        return `<div class="linha">
          <span class="nome">${esc(rotuloEstat(d.rotulo))}</span>
          <span><b>${valorEstat(r.media, d.tipo)}</b><small>${r.usarTaxa ? "por 10 min" : d.tipo === "num" ? "por partida" : ""}</small></span>
          <span><b>${valorEstat(r.melhor, d.tipo)}</b><small>numa partida</small></span>
          <span class="vd"><b style="color:var(--vitoria)">${valorEstat(r.vitorias, d.tipo)}</b> · <b style="color:var(--derrota)">${valorEstat(r.derrotas, d.tipo)}</b>
            ${difVD !== null && Math.abs(difVD) > 0.05 * Math.max(r.vitorias, r.derrotas, 1e-9) ? `<small>${difVD > 0 ? "maior quando vence" : "maior quando perde"}</small>` : `<small>&nbsp;</small>`}</span>
          <span class="mini-barras" title="últimas partidas (verde = vitória)">${serie.map((m) =>
            `<i style="height:${Math.max(8, (100 * r.medida(m)) / maior)}%;background:${cor(m)}" title="${esc(`${quando(m.data_hora)}: ${valorEstat(m.valores[d.chave], d.tipo)}`)}"></i>`).join("")}</span>
        </div>`;
      }).join("")}
    </div></section>`;
}

function blocoHabilidadesPartida(p) {
  if (!p.tem_habilidades) {
    return `<section class="painel"><header><h2>Suas habilidades</h2></header>
      <div class="vazio">O uso de habilidades não foi registrado nesta partida (o recurso é mais novo que ela).</div></section>`;
  }
  const lista = carregarSobDemanda("habilidadesPartida", p.id, `/api/partidas/${p.id}/habilidades`);
  if (!lista) return `<section class="painel"><div class="vazio">Carregando as habilidades…</div></section>`;
  // heróis na ordem em que foram jogados (também os sem nenhum uso)
  const porHeroi = new Map((p.herois || []).map((x) => [x.heroi_id, []]));
  for (const [id, usos] of agrupar(lista, "heroi_id")) porHeroi.set(id, usos);
  return `<section class="painel"><header><h2>Suas habilidades</h2><small>usos contados pelas teclas, respeitando a recarga</small></header>
    ${[...porHeroi.entries()].map(([heroiId, usos]) => {
      const h = app.ref.heroi[heroiId];
      if (!h) return "";
      const n = Object.fromEntries(usos.map((u) => [u.habilidade_id, u.usos]));
      return `<div class="usos-heroi">${porHeroi.size > 1 ? `<div class="usos-titulo"><img src="${h.retrato}" alt="">${esc(h.nome)}</div>` : ""}
        <div class="usos">${h.rastreaveis.map((r) => cartaoHabilidade(habilidadeDe(h, r.id), n[r.id] || 0, "usos")).join("")}</div></div>`;
    }).join("")}</section>`;
}

function blocoHabilidadesHeroi(h) {
  if (!h.rastreaveis.length) return "";
  const dados = carregarSobDemanda("habilidadesHeroi", h.id, `/api/herois/${h.id}/habilidades`);
  if (!dados) return `<section class="painel"><div class="vazio">Carregando o uso de habilidades…</div></section>`;
  if (!dados.partidas) {
    return `<section class="painel"><header><h2>Uso de habilidades</h2></header>
      <div class="vazio">Ainda não há partidas de ${esc(h.nome)} com o uso de habilidades registrado.</div></section>`;
  }
  const porHabilidade = Object.fromEntries(dados.habilidades.map((x) => [x.habilidade_id, x]));
  const partidas = [...new Set(dados.por_partida.map((x) => x.partida_id))].slice(-12);
  return `<section class="painel"><header><h2>Uso de habilidades</h2><small>${dados.partidas} partida${dados.partidas > 1 ? "s" : ""} registrada${dados.partidas > 1 ? "s" : ""}</small></header>
    <div class="usos">${h.rastreaveis.map((r) => {
      const x = porHabilidade[r.id] || { total: 0, media: 0, maximo: 0 };
      const porPartida = partidas.map((id) => dados.por_partida.find((u) => u.partida_id === id && u.habilidade_id === r.id)?.usos || 0);
      const maior = Math.max(1, ...porPartida);
      const barras = `<div class="mini-barras" title="usos nas últimas partidas">${porPartida.map((v) =>
        `<i style="height:${Math.max(6, (100 * v) / maior)}%"></i>`).join("")}</div>`;
      return cartaoHabilidade(habilidadeDe(h, r.id), String(x.media).replace(".", ","), "por partida",
        `<small class="uso-extra">total ${x.total} · máximo ${x.maximo}</small>${barras}`);
    }).join("")}</div></section>`;
}

function paginaPartida(id) {
  const p = app.partidas.find((x) => x.id === Number(id));
  if (!p) return `<div class="vazio">Partida não encontrada.</div>`;
  const h = heroiDe(p), m = mapaDe(p), modo = m ? app.ref.modo[m.modo] : null;
  const classe = { "Vitória": "vitoria", "Derrota": "derrota", "Empate": "empate" }[p.resultado];
  const jogadores = p.tem_times ? carregarJogadores(p.id) : [];
  const times = jogadores ? { aliados: jogadores.filter((j) => j.time === "aliados"), inimigos: jogadores.filter((j) => j.time === "inimigos") } : null;
  return `
  <div class="topo"><a class="botao" href="#/historico">← Histórico</a>
    <div class="filtros"><button class="botao" data-editar-partida="${p.id}">Corrigir partida</button></div></div>
  <section class="cabeca-mapa cabeca-partida ${classe}">
    ${m ? `<img class="fundo" src="${m.imagem}" alt="">` : ""}
    ${h ? `<img class="retrato-grande" src="${h.retrato}" alt="">` : ""}
    <div>
      <div class="resultado-grande">${esc(p.resultado)}</div>
      <h1>${esc(h ? h.nome : p.heroi)} <span>em</span> ${esc(m ? m.nome : p.mapa)}</h1>
      <div class="chips-info">
        ${modo ? `<span class="chip"><img src="${modo.icone}" alt="">${esc(modo.nome)}</span>` : ""}
        <span class="chip">${esc(p.modo)}</span>
        <span class="chip">${quando(p.data_hora)}</span>
        ${p.observacao ? `<span class="chip">${esc(p.observacao)}</span>` : ""}
      </div>
    </div>
  </section>
  ${blocoHeroisDaPartida(p)}
  ${blocoEstatisticasPartida(p)}
  ${blocoHabilidadesPartida(p)}
  ${!p.tem_times
    ? `<section class="painel"><div class="vazio">O placar dos dois times não foi capturado nesta partida.<br>
        Aperte <kbd>Tab</kbd> durante a partida e quando aparecer o resultado: o app registra aliados e inimigos.</div></section>`
    : !times ? `<section class="painel"><div class="vazio">Carregando os times…</div></section>`
    : `<div class="times">${painelTime("Seu time", "aliados", times.aliados, p)}${painelTime("Time inimigo", "inimigos", times.inimigos, p)}</div>
       <div class="nota-times">Herói errado ou desconhecido? Escolha o certo na lista: o capturador aprende esse retrato e passa a reconhecê-lo sozinho.</div>`}`;
}

function painelTime(titulo, time, lista, p) {
  const soma = (c) => lista.reduce((s, j) => s + (j[c] || 0), 0);
  const herois = [...app.catalogo.herois].sort((a, b) => a.nome.localeCompare(b.nome));
  return `<section class="painel time ${time}">
    <header><h2>${titulo}</h2><small>E ${soma("eliminacoes")} · M ${soma("mortes")} · Dano ${fmt(soma("dano"))} · Cura ${fmt(soma("cura"))}</small></header>
    <div class="jogadores">
      <div class="jogador cabecalho"><span></span><span></span><span>E</span><span>A</span><span>M</span><span>Dano</span><span>Cura</span><span>Mit.</span></div>
      ${lista.map((j) => {
        // Sem herói, mostra a função esperada pela posição (tanque, dano, dano, suporte, suporte).
        const h = app.ref.heroi[j.heroi_id];
        const f = app.ref.funcao[h ? h.funcao : ["tank", "damage", "damage", "support", "support"][j.posicao]];
        const [fonte, explica] = FONTES[j.fonte] || ["?", "herói não identificado"];
        const nomeConfiavel = ["voce", "legendas"].includes(j.fonte);
        return `<div class="jogador ${j.voce ? "voce" : ""}">
          ${j.retrato_url || h ? `<img class="retrato" src="${j.retrato_url || h.retrato}" alt="">` : `<div class="retrato"></div>`}
          <div class="quem">
            <div class="linha-heroi">${f ? `<img src="${f.icone}" alt="">` : ""}
              <select data-corrigir="${p.id}/${time}/${j.posicao}" title="Corrigir o herói">
                <option value="" ${h ? "" : "selected"}>Não identificado</option>
                ${herois.map((x) => `<option value="${x.id}" ${h && h.id === x.id ? "selected" : ""}>${esc(x.nome)}</option>`).join("")}
              </select>
              <span class="fonte f-${j.fonte || "nada"}" title="${esc(explica)}">${esc(fonte)}</span></div>
            <div class="linha-nome">
              <small class="${nomeConfiavel ? "" : "nome-incerto"}" title="${nomeConfiavel ? "" : "nome lido do placar (a fonte estilizada pode atrapalhar)"}">${esc(j.nome || "—")}</small>
              ${vantagensHtml(h, j.vantagens)}
            </div>
          </div>
          ${["eliminacoes", "assistencias", "mortes"].map((c) => `<b>${j[c] ?? "—"}</b>`).join("")}
          ${["dano", "cura", "mitigado"].map((c) => `<b>${fmt(j[c])}</b>`).join("")}
        </div>`;
      }).join("")}
    </div></section>`;
}

function vantagensHtml(heroi, escolhidas) {
  // Ícones das vantagens escolhidas (lidas no Tab), menor antes da maior.
  if (!heroi || !escolhidas?.length) return "";
  const porId = Object.fromEntries(heroi.habilidades.map((a) => [a.id, a]));
  const ordem = { vantagem_menor: 0, vantagem_maior: 1 };
  return `<span class="vantagens-jogador">${[...escolhidas].sort((a, b) => ordem[a.tipo] - ordem[b.tipo]).map((v) => {
    const a = porId[v.id] || {};
    const tipo = v.tipo === "vantagem_maior" ? "Vantagem maior" : "Vantagem menor";
    return `<span class="vantagem ${v.tipo}" title="${esc(`${tipo}: ${v.nome}${a.descricao ? ` — ${a.descricao}` : ""}`)}">
      ${a.icone ? `<img src="${a.icone}" alt="">` : esc(v.nome[0])}</span>`;
  }).join("")}</span>`;
}

function paginaMapa(id) {
  const m = app.ref.mapa[id];
  if (!m) return `<div class="vazio">Mapa não encontrado.</div>`;
  const modo = app.ref.modo[m.modo];
  const todas = filtradas();
  const l = todas.filter((p) => mapaDe(p)?.id === id), t = taxa(l);
  const doModo = todas.filter((p) => mapaDe(p)?.modo === m.modo);
  const comparar = (nome, outra) => {
    const to = taxa(outra);
    if (t === null || to === null) return `${nome}: ${pct(to)}`;
    const dif = t - to;
    return `${nome}: ${pct(to)} <b style="color:${dif >= 0 ? "var(--vitoria)" : "var(--derrota)"}">(${dif >= 0 ? "+" : ""}${dif} p.p.)</b>`;
  };
  const porHeroi = [...agrupar(l, (p) => heroiDe(p)?.id).entries()]
    .sort((a, b) => b[1].length - a[1].length || (taxa(b[1]) ?? 0) - (taxa(a[1]) ?? 0));
  const porFuncao = agrupar(l, (p) => heroiDe(p)?.funcao);
  const porFila = agrupar(l, "modo");
  const irmaos = app.catalogo.mapas.filter((x) => x.modo === m.modo && x.id !== id);
  const lancamento = m.lancamento ? new Date(m.lancamento + "T12:00").toLocaleDateString("pt-BR") : null;
  return `
  <div class="topo"><a class="botao" href="#/mapas">← Mapas</a>${filtrosHtml()}</div>
  <section class="cabeca-mapa">
    <img class="fundo" src="${m.imagem}" alt="">
    <div>
      <h1>${esc(m.nome)}</h1>
      <div class="chips-info">
        <span class="chip"><img src="${modo.icone}" alt="">${esc(modo.nome)}</span>
        <span class="chip">${esc(m.pais)}</span>
        ${lancamento ? `<span class="chip">Lançado em ${lancamento}</span>` : ""}
        ${m.nome_en !== m.nome ? `<span class="chip">${esc(m.nome_en)}</span>` : ""}
      </div>
      <p>${esc(modo.descricao)}</p>
    </div>
  </section>
  <section class="kpis">
    <div class="painel kpi winrate">${anel(t)}<div><small>Winrate</small><div class="numero">${t ?? "—"}<em>${t === null ? "" : "%"}</em></div>
      <div class="detalhe vde"><b>${vitorias(l)}V</b> · <i>${derrotas(l)}D</i> · ${l.length - vitorias(l) - derrotas(l)}E</div></div></div>
    <div class="painel kpi"><small>Partidas</small><div class="numero">${l.length}</div>
      <div class="detalhe">${[...porFila.entries()].map(([f, x]) => `${x.length} ${esc(f)}`).join(" · ") || "nunca jogado"}</div></div>
    <div class="painel kpi"><small>Comparação</small><div class="detalhe" style="white-space:normal;line-height:1.7">
      ${comparar("Geral", todas)}<br>${comparar(modo.nome, doModo)}</div></div>
    <div class="painel kpi"><small>E / A / M</small><div class="numero" style="font-size:28px">${["eliminacoes", "assistencias", "mortes"].map((c) => (media(l, c) === null ? "—" : media(l, c).toFixed(1))).join(" / ")}</div><div class="detalhe">média por partida</div></div>
    <div class="painel kpi"><small>Dano / Cura</small><div class="numero" style="font-size:28px">${fmt(media(l, "dano"))}<em> / ${fmt(media(l, "cura"))}</em></div><div class="detalhe">média por partida</div></div>
  </section>
  <div class="grade">
    <div class="coluna">
      <section class="painel"><header><h2>Suas partidas aqui</h2><small>${l.length} no filtro</small></header>
        <div class="partidas">${l.map((p) => linhaPartida(p)).join("") || `<div class="vazio">Você ainda não jogou em ${esc(m.nome)} neste filtro.</div>`}</div></section>
    </div>
    <div class="coluna">
      <section class="painel"><header><h2>Heróis neste mapa</h2></header>
        ${porHeroi.length ? `<div class="herois-top" style="grid-template-columns:1fr">${porHeroi.map(([hid, x]) => cartaoHeroiTop(app.ref.heroi[hid], x)).join("")}</div>` : `<div class="vazio">Sem partidas.</div>`}</section>
      <section class="painel"><header><h2>Por função</h2></header><div class="lista">
        ${app.catalogo.funcoes.map((f) => itemBarra(f.icone, CORES_FUNCAO[f.id], f.nome, porFuncao.get(f.id) || [])).join("")}</div></section>
      <section class="painel"><header><h2>Outros mapas de ${esc(modo.nome)}</h2></header>
        <div class="lista">${irmaos.map((x) => { const lx = todas.filter((p) => mapaDe(p)?.id === x.id), tx = taxa(lx);
          return `<a class="item" href="#/mapas/${x.id}" style="text-decoration:none">
            <img src="${x.imagem}" alt="" style="width:30px;height:30px;border-radius:6px;object-fit:cover">
            <div class="nome" style="margin:0">${esc(x.nome)}<span>${lx.length} jogo${lx.length === 1 ? "" : "s"}</span></div>
            <div class="pct" style="color:${corTaxa(tx)}">${pct(tx)}</div></a>`; }).join("")}</div></section>
    </div>
  </div>`;
}

// ------------------------------------------------------------------ conta

function paginaConta() {
  const u = app.usuario || {};
  const comSenha = (u.provedores || []).includes("email");
  const nomes = { email: "E-mail e senha", discord: "Discord", google: "Google" };
  return `
  <div class="topo"><div><h1>Conta</h1><div class="sub">${esc(u.email || "")}</div></div></div>
  <section class="painel"><header><h2>Perfil</h2></header><div class="ajustes">
    <div class="ajuste"><div class="texto"><b>Apelido</b><span>Como você aparece no site.</span></div>
      <input type="text" id="apelido" maxlength="40" value="${esc(u.apelido || "")}" style="text-transform:none"></div>
    <div class="ajuste"><div class="texto"><b>BattleTag</b>
      <span>Seu nome no jogo, ex.: NOME#1234. O capturador usa para achar o seu herói nas legendas.</span></div>
      <input type="text" id="battletag" maxlength="40" value="${esc(u.battletag || "")}"></div>
    <div class="ajuste"><div class="texto"><b>&nbsp;</b></div><button class="botao principal" data-salvar-perfil>Salvar perfil</button></div>
  </div></section>
  <section class="painel"><header><h2>Acesso</h2></header><div class="ajustes">
    <div class="ajuste"><div class="texto"><b>Forma de entrar</b>
      <span>${(u.provedores || []).map((x) => esc(nomes[x] || x)).join(" · ") || "—"}</span></div></div>
    ${comSenha ? `<div class="ajuste"><div class="texto"><b>Trocar a senha</b><span>Pelo menos 8 caracteres.</span></div>
      <input type="password" id="nova-senha" autocomplete="new-password" minlength="8" style="text-transform:none">
      <button class="botao" data-trocar-senha>Trocar</button></div>` : ""}
    <div class="ajuste"><div class="texto"><b>Sair da conta</b><span>Neste navegador.</span></div>
      <button class="botao perigo" data-sair>Sair</button></div>
  </div></section>
  <section class="painel"><header><h2>Capturador</h2></header><div class="ajustes">
    <div class="ajuste"><div class="texto"><b>Conectar o PC</b>
      <span>O app para Windows que registra as partidas sozinho ainda está em construção. Quando ficar pronto, ele se conecta a esta conta por aqui.</span></div></div>
  </div></section>`;
}

// ------------------------------------------------------------------ modal de partida

function abrirEdicao(id) {
  const p = id ? app.partidas.find((x) => x.id === id) : null;
  const h = p ? heroiDe(p) : null, m = p ? mapaDe(p) : null;
  const herois = [...app.catalogo.herois].sort((a, b) => a.nome.localeCompare(b.nome));
  const opcoesHeroi = (h || !p ? "" : `<option selected>${esc(p.heroi)}</option>`) +
    herois.map((x) => `<option value="${esc(x.nome)}" ${h && h.id === x.id ? "selected" : ""}>${esc(x.nome)}</option>`).join("");
  const opcoesMapa = (m || !p ? "" : `<option selected>${esc(p.mapa)}</option>`) +
    app.catalogo.modos.map((mo) => `<optgroup label="${esc(mo.nome)}">${app.catalogo.mapas.filter((x) => x.modo === mo.id)
      .map((x) => `<option value="${esc(x.nome)}" ${m && m.id === x.id ? "selected" : ""}>${esc(x.nome)}</option>`).join("")}</optgroup>`).join("");
  const filas = app.catalogo.modos_fila.includes(p?.modo) || !p ? app.catalogo.modos_fila : [p.modo, ...app.catalogo.modos_fila];
  const resultado = p?.resultado || "";
  const nomes = { eliminacoes: "Elim.", assistencias: "Assist.", mortes: "Mortes", dano: "Dano", cura: "Cura", mitigado: "Mitigado" };
  const modal = document.getElementById("modal");
  modal.innerHTML = `<div class="caixa" role="dialog" aria-modal="true">
    <header><h2>${p ? "Corrigir partida" : "Registrar partida"}</h2><button data-fechar aria-label="Fechar">×</button></header>
    <form class="corpo" id="form-partida">
      <div class="campo"><label>Herói</label><select name="heroi" required><option value="" ${p ? "" : "selected"} disabled>Escolha…</option>${opcoesHeroi}</select></div>
      <div class="campo"><label>Mapa</label><select name="mapa" required><option value="" ${p ? "" : "selected"} disabled>Escolha…</option>${opcoesMapa}</select></div>
      <div class="campo"><label>Fila</label><select name="modo">${filas.map((f) => `<option ${f === (p?.modo || "Partida Rápida") ? "selected" : ""}>${esc(f)}</option>`).join("")}</select></div>
      <div class="campo"><label>Resultado</label><div class="segmentado" id="resultado">${app.catalogo.resultados.map((r) =>
        `<button type="button" data-valor="${r}" class="${r === resultado ? "ativo" : ""}">${r}</button>`).join("")}</div></div>
      <div class="campo largo"><label>Placar (Tab)</label></div>
      <div class="placar-campos">${COLUNAS.map((c) => `<div class="campo"><label>${nomes[c]}</label>
        <input type="number" min="0" name="${c}" value="${p && p[c] !== null ? p[c] : ""}"></div>`).join("")}</div>
      ${p ? `<div class="campo largo"><label>Registrada</label><span style="color:var(--texto-2)">${quando(p.data_hora)} · ${p.origem === "auto" ? "automaticamente" : "manualmente"}${p.observacao ? ` · ${esc(p.observacao)}` : ""}</span></div>` : ""}
      <div class="erro-form" id="erro-form"></div>
    </form>
    <footer>
      ${p ? `<button class="botao perigo" data-apagar="${p.id}">Apagar</button>` : ""}
      <button class="botao" data-fechar>Cancelar</button>
      <button class="botao principal" data-salvar="${p ? p.id : ""}">Salvar</button>
    </footer></div>`;
  modal.hidden = false;
}
const fecharModal = () => { document.getElementById("modal").hidden = true; };

async function salvarEdicao(id) {
  const form = document.getElementById("form-partida");
  const dados = Object.fromEntries(new FormData(form).entries());
  dados.resultado = form.querySelector("#resultado .ativo")?.dataset.valor || "";
  try {
    if (id) await api.enviar("PUT", `/api/partidas/${id}`, dados);
    else await api.enviar("POST", "/api/partidas", dados);
    fecharModal();
    await recarregarPartidas();
    mostrarToast(id ? "Partida corrigida." : "Partida registrada.");
  } catch (erro) {
    document.getElementById("erro-form").textContent = erro.message;
  }
}

// ------------------------------------------------------------------ navegação e eventos

const paginas = { dashboard: paginaDashboard, historico: paginaHistorico, herois: paginaHerois, mapas: paginaMapas, conta: paginaConta, partidas: paginaHistorico };
const detalhes = { herois: paginaHeroi, mapas: paginaMapa, partidas: paginaPartida };  // #/<pagina>/<id>
const MENU_DE = { partidas: "historico" };  // item do menu aceso em cada página
function rota() {
  const [, pagina = "dashboard", id] = location.hash.split("/");
  return { pagina: paginas[pagina] ? pagina : "dashboard", id };
}
function desenhar() {
  if (!app.catalogo) return;
  const { pagina, id } = rota();
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("ativo", a.dataset.pagina === (MENU_DE[pagina] || pagina)));
  const foco = document.activeElement?.id;
  const rolagem = document.querySelector(".lt-rolagem");
  const noFim = !rolagem || rolagem.scrollLeft + rolagem.clientWidth >= rolagem.scrollWidth - 8;
  const posicao = rolagem?.scrollLeft;
  document.getElementById("pagina").innerHTML = id && detalhes[pagina] ? detalhes[pagina](decodeURIComponent(id)) : paginas[pagina]();
  if (foco === "busca") { const b = document.getElementById("busca"); b.focus(); b.setSelectionRange(b.value.length, b.value.length); }
  const nova = document.querySelector(".lt-rolagem");
  if (nova) nova.scrollLeft = noFim ? nova.scrollWidth : posicao;
}

document.addEventListener("click", async (e) => {
  const alvo = e.target.closest("button, [data-abrir], [data-fechar]");
  if (!alvo) return;
  const d = alvo.dataset;
  const chips = alvo.closest("[data-filtro]");
  if (chips && d.valor !== undefined) { app.filtros[chips.dataset.filtro] = d.valor; salvarFiltros(); return desenhar(); }
  if (alvo.closest("[data-funcao-herois]") && d.valor) { funcaoHerois = d.valor; return desenhar(); }
  if (alvo.closest("[data-funcao-contra]") && d.valor) { funcaoContra = d.valor; return desenhar(); }
  if (alvo.closest("#resultado") && d.valor) {
    alvo.parentElement.querySelectorAll("button").forEach((b) => b.classList.toggle("ativo", b === alvo));
    return;
  }
  if (d.abrir !== undefined && alvo.classList.contains("partida")) { location.hash = `#/partidas/${d.abrir}`; return; }
  if (d.dica) {
    if (!app.dicasAbertas.delete(d.dica)) app.dicasAbertas.add(d.dica);
    return redesenharAoVivo();
  }
  if (d.editarPartida) return abrirEdicao(Number(d.editarPartida));
  if (d.nova !== undefined) return abrirEdicao(null);
  if (d.fechar !== undefined) return fecharModal();
  if (d.salvar !== undefined) return salvarEdicao(d.salvar ? Number(d.salvar) : null);
  if (d.apagar) {
    if (!confirm("Apagar esta partida? Não dá para desfazer.")) return;
    await api.enviar("DELETE", `/api/partidas/${d.apagar}`);
    fecharModal(); await recarregarPartidas(); return mostrarToast("Partida apagada.");
  }
  if (d.salvarPerfil !== undefined) {
    const apelido = document.getElementById("apelido").value.trim();
    const battletag = document.getElementById("battletag").value.trim().toUpperCase();
    try {
      await conta.salvarPerfil(app.usuario.id, { apelido: apelido || null, battletag: battletag || null });
      Object.assign(app.usuario, { apelido: apelido || app.usuario.apelido, battletag });
      desenharLateral(); desenhar(); mostrarToast("Perfil salvo.");
    } catch (erro) { mostrarToast(erro.message); }
    return;
  }
  if (d.trocarSenha !== undefined) {
    const senha = document.getElementById("nova-senha").value;
    if (senha.length < 8) return mostrarToast("A senha precisa ter pelo menos 8 caracteres.");
    try { await conta.trocarSenha(senha); document.getElementById("nova-senha").value = ""; mostrarToast("Senha trocada."); }
    catch (erro) { mostrarToast(erro.message); }
    return;
  }
  if (d.sair !== undefined) {
    if (!confirm("Sair da conta neste navegador?")) return;
    await conta.sair();
  }
});

document.addEventListener("change", async (e) => {
  const corrigir = e.target.dataset.corrigir;
  if (corrigir) {  // herói de um jogador da partida: "<partida>/<time>/<posição>"
    const [partida, time, posicao] = corrigir.split("/");
    try {
      await api.enviar("PUT", `/api/partidas/${partida}/jogadores/${time}/${posicao}`, { heroi_id: e.target.value });
      delete app.jogadores[partida];
      desenhar();
      mostrarToast(e.target.value ? "Herói corrigido. Esse retrato será reconhecido nas próximas partidas." : "Herói removido.");
    } catch (erro) { mostrarToast(erro.message); }
    return;
  }
});

document.addEventListener("input", (e) => {
  if (e.target.id === "busca") { buscaHistorico = e.target.value; desenhar(); }
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") fecharModal(); });
document.getElementById("modal").addEventListener("click", (e) => { if (e.target.id === "modal") fecharModal(); });
window.addEventListener("hashchange", () => { desenhar(); window.scrollTo(0, 0); });

// ------------------------------------------------------------------ atualização periódica

function mostrarToast(texto) {
  const t = document.getElementById("toast");
  t.textContent = texto; t.hidden = false;
  clearTimeout(mostrarToast.tempo);
  mostrarToast.tempo = setTimeout(() => { t.hidden = true; }, 5000);
}

function desenharLateral() {
  const u = app.usuario;
  const ultimo = app.partidas[0] && heroiDe(app.partidas[0]);
  document.getElementById("jogador").innerHTML = u
    ? `${ultimo ? `<img src="${ultimo.retrato}" alt="">` : ""}<div><b>${esc(u.apelido)}</b><small>${esc(u.battletag || u.email || "")}</small></div>` : "";
}

// Partidas novas chegam do capturador enquanto o site está aberto: confere a
// cada 30 s (só com a aba visível) e quando a aba volta a ficar visível.
const INTERVALO_NOVIDADES = 30_000;
let assinaturaAtual = null;

async function verificarNovidades() {
  if (document.hidden || !app.usuario || !app.catalogo) return;
  const ativo = document.activeElement;
  const digitando = ativo && /^(INPUT|TEXTAREA|SELECT)$/.test(ativo.tagName) && ativo.id !== "busca";
  if (digitando || !document.getElementById("modal").hidden) return;  // não atrapalha quem está editando
  try {
    const assinatura = await assinaturaDasPartidas();
    if (assinaturaAtual !== null && assinatura !== assinaturaAtual) await recarregarPartidas();
    else assinaturaAtual = assinatura;
  } catch { /* sem internet: tenta de novo na próxima */ }
}
setInterval(() => { verificarNovidades(); redesenharAoVivo(); }, INTERVALO_NOVIDADES);  // redesenhar: some se ficar velha
document.addEventListener("visibilitychange", () => { if (!document.hidden) verificarNovidades(); });

async function recarregarPartidas() {
  try {
    // A assinatura vem antes da lista: o que mudar no meio aparece na próxima checagem.
    assinaturaAtual = await assinaturaDasPartidas().catch(() => null);
    app.partidas = await api.ler("/api/partidas");
  } catch (erro) {
    mostrarToast(erro.message);
  }
  app.jogadores = {};
  app.habilidadesPartida = {};
  app.habilidadesHeroi = {};
  app.estatisticasPartida = {};
  app.inimigos = {};
  app.estatisticasHeroi = {};
  app.historicoTimes = {};
  desenharLateral();
  if (document.getElementById("modal").hidden) desenhar();
}

async function iniciar(usuario) {
  app.usuario = usuario;
  if (!app.catalogo) {
    app.catalogo = await api.ler("/api/catalogo");
    indexar();
  }
  await recarregarPartidas();
  conectarAoVivo(usuario.id);
}
