// Camada de dados do site: responde às mesmas rotas /api/... que a interface
// local usava (servidor.py), mas buscando no Supabase. Assim o app.js continua
// igual ao da versão local na maior parte.
"use strict";

const sb = window.supabase.createClient(window.CONFIG.url, window.CONFIG.chave, {
  auth: { flowType: "pkce", persistSession: true, autoRefreshToken: true, detectSessionInUrl: true },
});

const RESULTADO_DB = { "Vitória": "vitoria", "Derrota": "derrota", "Empate": "empate" };
const FILA_DB = { "Competitivo": "competitiva", "Partida Rápida": "rapida" };
const COLUNAS_PLACAR = ["eliminacoes", "assistencias", "mortes", "dano", "cura", "mitigado"];
const PAGINA = 1000;  // o Supabase devolve no máximo 1000 linhas por consulta

const ERROS = [
  [/invalid login credentials/i, "E-mail ou senha incorretos."],
  [/email not confirmed/i, "Confirme o seu e-mail antes de entrar (veja a caixa de entrada)."],
  [/user already registered/i, "Já existe uma conta com este e-mail."],
  [/password should be at least/i, "A senha precisa ter pelo menos 8 caracteres."],
  [/rate limit|too many requests|security purposes/i, "Muitas tentativas. Espere um pouco e tente de novo."],
  [/new password should be different/i, "A nova senha precisa ser diferente da atual."],
  [/jwt|not authenticated|é preciso estar conectado/i, "Sua sessão expirou. Entre de novo."],
  [/permission denied/i, "Sem permissão para ver estes dados. Entre de novo na sua conta."],
  [/failed to fetch|network/i, "Sem conexão com o servidor. Verifique a internet."],
];
function mensagemDeErro(erro) {
  const texto = erro?.message || String(erro || "");
  for (const [padrao, msg] of ERROS) if (padrao.test(texto)) return msg;
  return texto || "Algo deu errado.";
}
async function resultado(consulta) {
  const { data, error } = await consulta;
  if (error) throw new Error(mensagemDeErro(error));
  return data;
}
async function todasAsLinhas(montar) {
  // montar() devolve uma consulta nova (com ordem estável) a cada página.
  const linhas = [];
  for (let de = 0; ; de += PAGINA) {
    const pagina = await resultado(montar().range(de, de + PAGINA - 1));
    linhas.push(...pagina);
    if (pagina.length < PAGINA) return linhas;
  }
}

// O banco guarda timestamptz (UTC); a interface agrupa por dia com
// data_hora.slice(0, 10), então converte para a hora local sem fuso.
function horaLocal(iso) {
  const d = new Date(iso), p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}
const numeroOuNulo = (v) => (v === undefined || v === null || String(v).trim() === "" ? null : Math.max(0, Math.round(Number(v))));

// ------------------------------------------------------------------ leitura

let partidasCarregadas = [];  // última lista, para as rotas que cruzam com ela

async function lerPartidas() {
  const linhas = await todasAsLinhas(() =>
    sb.from("v_partidas").select("*").order("data_hora", { ascending: false }).order("id", { ascending: false }));
  partidasCarregadas = linhas.map((p) => ({ ...p, data_hora: horaLocal(p.data_hora) }));
  return partidasCarregadas;
}

// "Assinatura" barata da lista (1 linha + contagem): muda quando uma partida
// entra (enviada pelo capturador), muda ou sai. O site compara para saber se
// precisa recarregar tudo.
async function assinaturaDasPartidas() {
  const { data, count, error } = await sb.from("partidas").select("atualizado_em", { count: "exact" })
    .order("atualizado_em", { ascending: false }).limit(1);
  if (error) throw new Error(mensagemDeErro(error));
  return `${count}|${data[0]?.atualizado_em || ""}`;
}

// Partida em andamento (o capturador grava a cada Tab) e o aviso de que as
// partidas mudaram. O Realtime entrega cada mudança da linha da conta.
async function lerAoVivo() {
  return await resultado(sb.from("ao_vivo").select("dados,partidas_em,atualizado_em").maybeSingle());
}
function assinarAoVivo(usuarioId, aoMudar, aoStatus) {
  return sb.channel(`ao-vivo-${usuarioId}`)
    .on("postgres_changes", { event: "*", schema: "public", table: "ao_vivo", filter: `usuario_id=eq.${usuarioId}` },
      (msg) => aoMudar(msg.new && msg.new.usuario_id ? msg.new : null))
    .subscribe((status) => aoStatus(status));
}
const largarCanal = (canal) => sb.removeChannel(canal);

function lerInimigos() {
  // {partida_id: [heroi_id dos inimigos identificados]} (só partidas com algum).
  return Object.fromEntries(partidasCarregadas.filter((p) => p.inimigos?.length).map((p) => [p.id, p.inimigos]));
}

async function lerTimesDoHistorico() {
  // Os números finais dos dois times de todas as partidas (sem imagens): base
  // das dicas da partida ao vivo (ver dicas.js).
  return todasAsLinhas(() => sb.from("jogadores_partida")
    .select("partida_id,time,posicao,voce,heroi_id," + COLUNAS_PLACAR.join(","))
    .order("partida_id").order("time").order("posicao"));
}

async function lerJogadores(id) {
  const jogadores = await resultado(sb.from("jogadores_partida")
    .select("partida_id,time,posicao,voce,heroi_id,fonte,nome,vantagens,retrato_path," + COLUNAS_PLACAR.join(","))
    .eq("partida_id", id).order("time").order("posicao"));
  const caminhos = jogadores.map((j) => j.retrato_path).filter(Boolean);
  if (caminhos.length) {
    const { data } = await sb.storage.from("retratos").createSignedUrls(caminhos, 3600);
    const url = Object.fromEntries((data || []).filter((x) => x.signedUrl).map((x) => [x.path, x.signedUrl]));
    for (const j of jogadores) j.retrato_url = url[j.retrato_path] || null;
  }
  for (const j of jogadores) j.vantagens = j.vantagens || [];
  return jogadores;
}

async function definicoes(herois) {
  if (!herois.length) return [];
  return resultado(sb.from("estatistica_def").select("heroi_id,chave,rotulo,tipo,ordem")
    .in("heroi_id", herois).order("heroi_id").order("ordem").order("rotulo"));
}

async function estatisticasDaPartida(id) {
  const valores = await resultado(sb.from("estatisticas_partida").select("heroi_id,chave,valor").eq("partida_id", id));
  const defs = await definicoes([...new Set(valores.map((v) => v.heroi_id))]);
  const def = Object.fromEntries(defs.map((d) => [`${d.heroi_id}/${d.chave}`, d]));
  return valores.filter((v) => def[`${v.heroi_id}/${v.chave}`])
    .map((v) => ({ ...def[`${v.heroi_id}/${v.chave}`], valor: v.valor }))
    .sort((a, b) => a.heroi_id.localeCompare(b.heroi_id) || a.ordem - b.ordem || a.rotulo.localeCompare(b.rotulo));
}

async function estatisticasDoHeroi(heroiId) {
  const [defs, valores] = await Promise.all([
    definicoes([heroiId]),
    todasAsLinhas(() => sb.from("estatisticas_partida").select("partida_id,chave,valor")
      .eq("heroi_id", heroiId).order("partida_id").order("chave")),
  ]);
  const porId = Object.fromEntries(partidasCarregadas.map((p) => [p.id, p]));
  const partidas = {};
  for (const v of valores) {
    const p = porId[v.partida_id];
    if (!p) continue;
    const segundos = (p.herois || []).filter((x) => x.heroi_id === heroiId).reduce((a, x) => a + x.segundos, 0);
    partidas[v.partida_id] ??= { partida_id: v.partida_id, data_hora: p.data_hora, resultado: p.resultado,
                                 segundos: segundos || null, valores: {} };
    partidas[v.partida_id].valores[v.chave] = v.valor;
  }
  return {
    definicoes: defs.map(({ chave, rotulo, tipo, ordem }) => ({ chave, rotulo, tipo, ordem })),
    partidas: Object.values(partidas).sort((a, b) => a.data_hora.localeCompare(b.data_hora)),
  };
}

async function habilidadesDoHeroi(heroiId) {
  const linhas = await todasAsLinhas(() => sb.from("habilidades_partida").select("partida_id,habilidade_id,usos")
    .eq("heroi_id", heroiId).order("partida_id").order("habilidade_id"));
  const porId = Object.fromEntries(partidasCarregadas.map((p) => [p.id, p]));
  const partidas = new Set(linhas.map((l) => l.partida_id)).size;
  const porHabilidade = {};
  for (const l of linhas) {
    const x = (porHabilidade[l.habilidade_id] ??= { habilidade_id: l.habilidade_id, total: 0, maximo: 0 });
    x.total += l.usos;
    x.maximo = Math.max(x.maximo, l.usos);
  }
  for (const x of Object.values(porHabilidade)) x.media = partidas ? Math.round((10 * x.total) / partidas) / 10 : 0;
  const por_partida = linhas.filter((l) => porId[l.partida_id])
    .map((l) => ({ ...l, data_hora: porId[l.partida_id].data_hora, resultado: porId[l.partida_id].resultado }))
    .sort((a, b) => a.data_hora.localeCompare(b.data_hora));
  return { partidas, habilidades: Object.values(porHabilidade), por_partida };
}

const ROTAS_LEITURA = [
  [/^\/api\/catalogo$/, () => fetch("catalogo.json").then((r) => r.json())],
  [/^\/api\/partidas$/, lerPartidas],
  [/^\/api\/inimigos$/, lerInimigos],
  [/^\/api\/historico-times$/, lerTimesDoHistorico],
  [/^\/api\/partidas\/(\d+)\/jogadores$/, (id) => lerJogadores(Number(id))],
  [/^\/api\/partidas\/(\d+)\/habilidades$/, (id) => resultado(sb.from("habilidades_partida")
    .select("heroi_id,habilidade_id,usos").eq("partida_id", Number(id)))],
  [/^\/api\/partidas\/(\d+)\/estatisticas$/, (id) => estatisticasDaPartida(Number(id))],
  [/^\/api\/herois\/([\w-]+)\/estatisticas$/, estatisticasDoHeroi],
  [/^\/api\/herois\/([\w-]+)\/habilidades$/, habilidadesDoHeroi],
];

// ------------------------------------------------------------------ escrita

function camposDaPartida(corpo) {
  // Formulário de partida (herói/mapa pelo nome) -> colunas do banco.
  const heroi = String(corpo.heroi || "").trim(), mapa = String(corpo.mapa || "").trim();
  const resultadoDb = RESULTADO_DB[corpo.resultado];
  if (!heroi || !mapa || !resultadoDb) throw new Error("Preencha herói, mapa e resultado.");
  const h = app.ref.heroiNome[normalizar(heroi)], m = app.ref.mapaNome[normalizar(mapa)];
  const campos = {
    heroi_id: h?.id || null, heroi_nome: h?.nome || heroi,
    mapa_id: m?.id || null, mapa_nome: m?.nome || mapa,
    fila: FILA_DB[corpo.modo] || null, resultado: resultadoDb,
  };
  for (const c of COLUNAS_PLACAR) campos[c] = numeroOuNulo(corpo[c]);
  return campos;
}

async function registrarPartida(corpo) {
  const campos = camposDaPartida(corpo);
  const id = await resultado(sb.rpc("enviar_partida", { dados: {
    ...campos, id_cliente: crypto.randomUUID(), inicio: new Date().toISOString(),
    origem: "manual", observacao: String(corpo.observacao || ""),
  } }));
  return { id };
}

async function corrigirPartida(id, corpo) {
  const linhas = await resultado(sb.from("partidas").update(camposDaPartida(corpo)).eq("id", id).select("id"));
  if (!linhas.length) throw new Error("Partida não encontrada.");
  return { id };
}

async function apagarPartida(id) {
  await resultado(sb.from("partidas").delete().eq("id", id));
  return { ok: true };
}

async function corrigirJogador(partida, time, posicao, corpo) {
  await resultado(sb.rpc("corrigir_jogador", {
    p_partida: partida, p_time: time, p_posicao: posicao, p_heroi: corpo.heroi_id || null,
  }));
  return { ok: true };
}

const ROTAS_ESCRITA = [
  ["POST", /^\/api\/partidas$/, (_, corpo) => registrarPartida(corpo)],
  ["PUT", /^\/api\/partidas\/(\d+)$/, ([id], corpo) => corrigirPartida(Number(id), corpo)],
  ["DELETE", /^\/api\/partidas\/(\d+)$/, ([id]) => apagarPartida(Number(id))],
  ["PUT", /^\/api\/partidas\/(\d+)\/jogadores\/(aliados|inimigos)\/([0-4])$/,
    ([id, time, posicao], corpo) => corrigirJogador(Number(id), time, Number(posicao), corpo)],
];

// ------------------------------------------------------------------ a mesma interface do servidor local

const api = {
  async ler(url) {
    for (const [padrao, fn] of ROTAS_LEITURA) {
      const m = url.match(padrao);
      if (m) return fn(...m.slice(1));
    }
    throw new Error(`Rota desconhecida: ${url}`);
  },
  async enviar(metodo, url, corpo) {
    for (const [verbo, padrao, fn] of ROTAS_ESCRITA) {
      const m = verbo === metodo && url.match(padrao);
      if (m) return fn(m.slice(1), corpo || {});
    }
    throw new Error(`Rota desconhecida: ${metodo} ${url}`);
  },
};

// ------------------------------------------------------------------ conta

const conta = {
  sessao: () => sb.auth.getSession().then(({ data }) => data.session),
  aoMudar: (fn) => sb.auth.onAuthStateChange(fn),
  async entrar(email, senha) {
    await resultado(sb.auth.signInWithPassword({ email, password: senha }));
  },
  async entrarComDiscord() {
    await resultado(sb.auth.signInWithOAuth({ provider: "discord", options: { redirectTo: enderecoDoSite() } }));
  },
  async cadastrar(apelido, email, senha) {
    const dados = await resultado(sb.auth.signUp({
      email, password: senha, options: { emailRedirectTo: enderecoDoSite(), data: { apelido } },
    }));
    return { confirmar: !dados.session };
  },
  async recuperar(email) {
    await resultado(sb.auth.resetPasswordForEmail(email, { redirectTo: enderecoDoSite("nova-senha=1") }));
  },
  async trocarSenha(senha) {
    await resultado(sb.auth.updateUser({ password: senha }));
  },
  async perfil() {
    const { data: { user } } = await sb.auth.getUser();
    if (!user) return null;
    const perfil = await resultado(sb.from("perfis").select("apelido,battletag").eq("id", user.id).maybeSingle());
    return {
      id: user.id, email: user.email,
      provedores: user.app_metadata?.providers || [user.app_metadata?.provider].filter(Boolean),
      apelido: perfil?.apelido || user.email?.split("@")[0] || "Jogador",
      battletag: perfil?.battletag || "",
    };
  },
  async salvarPerfil(id, campos) {
    await resultado(sb.from("perfis").update(campos).eq("id", id));
  },
  sair: () => sb.auth.signOut(),
};

function enderecoDoSite(consulta = "") {
  // Volta para a página atual, sem o #/rota e sem parâmetros antigos.
  return location.origin + location.pathname + (consulta ? `?${consulta}` : "");
}
