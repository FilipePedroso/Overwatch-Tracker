// OW Tracker (site): leitura da partida em andamento. O placar do último Tab
// (os números dos 10 jogadores) vira dicas do que está acontecendo e de onde
// atuar. Não depende da página: roda também no Node, para conferir as regras
// contra o histórico (ver ferramentas/conferir_dicas.mjs).
//
// O que decide uma partida, medido em 232 partidas suas com os dois times
// lidos (chance de separar vitória de derrota pelo placar final, AUC):
//   diferença de mortes 0,93 · mortes do tanque 0,90 · mortes dos DPS 0,87 ·
//   mortes dos suportes 0,84 · dano 0,81 · dano dos DPS 0,73 ·
//   mitigado 0,60 · cura 0,57.
// Por isso as mortes vêm primeiro e a cura só aparece junto com elas: cura
// sozinha quase não diz nada (mais cura pode ser só mais dano tomado).
"use strict";

const DICA = {
  MORTES_MINIMAS: 6,       // antes disso o placar ainda não diz nada
  PERDENDO: 0.56,          // fração das mortes que são do seu time
  GANHANDO: 0.44,
  DIFERENCA_FUNCAO: 3,     // mortes a mais de um tanque / dos suportes...
  FRACAO_FUNCAO: 0.06,     // ...e que sejam uma parte real das mortes do jogo
  DANO_RUIM: 0.8,          // dano dos seus DPS / dos DPS deles
  DANO_BOM: 1.25,
  DANO_MINIMO: 3000,
  CURA_MAIS: 1.15,
  CURA_MENOS: 0.8,
  AMEACA_ELIMINACOES: 8,
  AMEACA_FOLGA: 1.4,       // eliminações acima da mediana do time dele
  HISTORICO_MINIMO: 12,    // partidas parecidas para dizer a chance
  MAXIMO: 5,               // dicas além do placar de mortes
};
const FUNCAO_POR_POSICAO = ["tank", "damage", "damage", "support", "support"];
const GRAVIDADE = { ruim: 0, alerta: 1, bom: 2, info: 3 };

// ------------------------------------------------------------------ medidas

function somaDe(lista, campo) {
  // {valor, lidos}: jogadores sem o número (OCR falhou) não somam
  let valor = 0, lidos = 0;
  for (const j of lista) {
    if (j[campo] !== null && j[campo] !== undefined) { valor += j[campo]; lidos++; }
  }
  return { valor, lidos };
}

function jogadoresPorFuncao(lista, funcaoDe) {
  const grupos = { tank: [], damage: [], support: [] };
  for (const j of lista) {
    const f = funcaoDe(j, lista);
    if (grupos[f]) grupos[f].push(j);
  }
  return grupos;
}

// Mortes, dano e cura de cada lado, no total e por função. null = não dá para
// comparar (o time não foi lido o bastante).
function medidasDosTimes(aliados, inimigos, funcaoDe) {
  const total = (lista, campo) => {
    const s = somaDe(lista, campo);
    return s.lidos >= Math.min(4, lista.length) && lista.length ? s.valor : null;
  };
  const daFuncao = (grupo, campo) => {
    const s = somaDe(grupo, campo);
    return grupo.length && s.lidos === grupo.length ? s.valor : null;
  };
  const fa = jogadoresPorFuncao(aliados, funcaoDe), fi = jogadoresPorFuncao(inimigos, funcaoDe);
  const par = (a, i) => (a === null || i === null ? null : { a, i });
  const m = {
    mortes: par(total(aliados, "mortes"), total(inimigos, "mortes")),
    dano: par(total(aliados, "dano"), total(inimigos, "dano")),
    cura: par(total(aliados, "cura"), total(inimigos, "cura")),
    tanque: par(daFuncao(fa.tank, "mortes"), daFuncao(fi.tank, "mortes")),
    suporte: par(daFuncao(fa.support, "mortes"), daFuncao(fi.support, "mortes")),
    curaSuporte: par(daFuncao(fa.support, "cura"), daFuncao(fi.support, "cura")),
    danoDps: par(daFuncao(fa.damage, "dano"), daFuncao(fi.damage, "dano")),
    funcoes: { aliados: fa, inimigos: fi },
  };
  m.T = m.mortes ? m.mortes.a + m.mortes.i : null;
  // medidas sem escala (servem no meio da partida e no fim): para o histórico
  const fracao = (d) => (d && m.T ? (d.a - d.i) / m.T : null);
  const razao = (d, minimo = 1) => (d && d.a >= minimo && d.i >= minimo ? Math.log(d.a / d.i) : null);
  m.chaves = {
    mortes: m.T ? m.mortes.a / m.T : null,
    tanque: fracao(m.tanque),
    suporte: fracao(m.suporte),
    danoDps: razao(m.danoDps, DICA.DANO_MINIMO),
    cura: razao(m.cura, DICA.DANO_MINIMO),
  };
  return m;
}

// ------------------------------------------------------------------ histórico

// [{vitoria, chaves}] das suas partidas, pelos números finais dos dois times.
// linhas: jogadores de todas as partidas; resultados: {partida_id: "Vitória"...}
function historicoDasDicas(linhas, resultados, funcaoDe) {
  const porPartida = new Map();
  for (const j of linhas) {
    const r = resultados[j.partida_id];
    if (r !== "Vitória" && r !== "Derrota") continue;
    if (!porPartida.has(j.partida_id)) porPartida.set(j.partida_id, { vitoria: r === "Vitória", aliados: [], inimigos: [] });
    porPartida.get(j.partida_id)[j.time]?.push(j);
  }
  const historico = [];
  for (const p of porPartida.values()) {
    if (p.aliados.length !== 5 || p.inimigos.length !== 5) continue;
    historico.push({ vitoria: p.vitoria, chaves: medidasDosTimes(p.aliados, p.inimigos, funcaoDe).chaves });
  }
  return historico;
}

const JANELAS = { mortes: 0.04, tanque: 0.04, suporte: 0.05, danoDps: 0.1, cura: 0.1 };

// Das suas partidas que TERMINARAM parecidas com isto, quantas você venceu.
function chanceNoHistorico(historico, chave, valor) {
  if (!historico || valor === null || valor === undefined) return null;
  const parecidas = historico.filter((h) => h.chaves[chave] !== null && Math.abs(h.chaves[chave] - valor) <= JANELAS[chave]);
  if (parecidas.length < DICA.HISTORICO_MINIMO) return null;
  return { taxa: Math.round((100 * parecidas.filter((h) => h.vitoria).length) / parecidas.length), n: parecidas.length };
}

// ------------------------------------------------------------------ dicas

const TEXTO_AMEACA = {
  sharpshooter: "Saiam da linha de visão dele: lutem atrás de cobertura, e quem tem mobilidade pode mergulhar nele.",
  flanker: "Está pegando quem fica sozinho: andem juntos e protejam os suportes.",
  recon: "É prioridade: quem tem tiro de longo alcance deve cuidar dele.",
  specialist: "Está dominando a frente: não fiquem parados no corredor, mudem o ângulo de ataque.",
  tank: "O tanque deles está livre: concentrem o dano nele (anti-cura ajuda).",
  support: "O suporte deles está decidindo as lutas: alguém precisa pressioná-lo.",
};

const vezes = (n, uma, varias) => `${n} ${n === 1 ? uma : varias}`;

// times: {aliados, inimigos} como o capturador envia (posicao, voce, heroi_id,
// eliminacoes, assistencias, mortes, dano, cura, mitigado).
// ctx: {funcaoDe(j, lista), heroi(id) -> {nome, funcao, subfuncao}, funcaoVoce, historico}
// Retorna {placar, dicas}: placar = o cabo de guerra das mortes (ou null).
function leituraDaPartida(times, ctx) {
  const A = times?.aliados || [], I = times?.inimigos || [];
  const m = medidasDosTimes(A, I, ctx.funcaoDe);
  if (!m.mortes) return { placar: null, dicas: [] };
  const historico = ctx.historico;
  const chance = (chave) => chanceNoHistorico(historico, chave, m.chaves[chave]);
  const voce = A.find((j) => j.voce);
  const minha = ctx.funcaoVoce || (voce ? ctx.funcaoDe(voce, A) : null);
  const nome = (j) => ctx.heroi(j.heroi_id)?.nome;
  const { a: ma, i: mi } = m.mortes;
  const s = m.chaves.mortes;

  if (m.T < DICA.MORTES_MINIMAS) {
    return {
      placar: { a: ma, i: mi },
      dicas: [{ id: "cedo", tipo: "info", titulo: "Ainda é cedo para ler a partida",
        texto: `Só ${vezes(m.T, "morte", "mortes")} no placar. As dicas aparecem quando as lutas começarem a se decidir.` }],
    };
  }

  // O resumo: quem está ganhando as lutas.
  let placar;
  if (s >= DICA.PERDENDO) {
    placar = { a: ma, i: mi, tipo: "ruim", titulo: "Seu time está perdendo as lutas",
      texto: "Reagrupem depois de cada morte e não entrem 4 contra 5: esperem o time inteiro (e o tanque) para começar a luta." };
  } else if (s <= DICA.GANHANDO) {
    placar = { a: ma, i: mi, tipo: "bom", titulo: "Seu time está ganhando as lutas",
      texto: "Use a vantagem: quando um inimigo cair, avancem juntos, sem perseguir sozinho." };
  } else {
    placar = { a: ma, i: mi, tipo: "info", titulo: "Lutas equilibradas",
      texto: "A primeira morte de cada luta costuma decidir: segure a posição até o time chegar e não seja a primeira baixa." };
  }
  placar.chance = chance("mortes");

  const dicas = [];
  const dif = (d) => (d ? d.a - d.i : 0);
  const relevante = (d) => Math.abs(dif(d)) >= DICA.DIFERENCA_FUNCAO && Math.abs(dif(d)) / m.T >= DICA.FRACAO_FUNCAO;

  // Tanque contra tanque: o que mais pesa nas suas partidas.
  if (m.tanque && relevante(m.tanque)) {
    const { a, i } = m.tanque;
    if (a > i) {
      dicas.push({ id: "tanque-cai", tipo: "ruim", chance: chance("tanque"),
        titulo: minha === "tank" ? `Você está morrendo mais que o tanque deles: ${a} × ${i}` : `Seu tanque está morrendo mais: ${a} × ${i}`,
        texto: {
          tank: "Mortes do tanque são o que mais decide as suas partidas. Recue antes de gastar todos os recursos e use cobertura entre as investidas.",
          support: "Priorize cura e proteção no tanque durante as lutas: sem ele o time não segura espaço.",
          damage: "Tire a pressão de cima dele: ataque quem está focando o seu tanque.",
        }[minha] || "Sem o tanque o time não segura espaço: protejam-no e punam quem o está focando." });
    } else {
      dicas.push({ id: "tanque-deles-cai", tipo: "bom", chance: chance("tanque"),
        titulo: minha === "tank" ? `Você está ganhando o duelo de tanques: ${a} × ${i} mortes` : `O tanque deles está morrendo mais: ${i} × ${a}`,
        texto: "Quando o tanque deles cair, avancem: são lutas 5 contra 4." });
    }
  }

  // Suportes: quem está sendo caçado.
  if (m.suporte && relevante(m.suporte)) {
    const { a, i } = m.suporte;
    if (a > i) {
      dicas.push({ id: "suportes-caem", tipo: "ruim", chance: chance("suporte"),
        titulo: `Seus suportes estão morrendo mais: ${a} × ${i}`,
        texto: minha === "support"
          ? "Fique perto do tanque e atrás de cobertura, e guarde a habilidade de fuga para quando mergulharem em você."
          : "Proteja a retaguarda: quando mergulharem nos seus suportes, volte para ajudar." });
    } else {
      dicas.push({ id: "suportes-deles-caem", tipo: "bom", chance: chance("suporte"),
        titulo: `Os suportes deles estão morrendo mais: ${i} × ${a}`,
        texto: "Continuem pressionando a retaguarda: sem cura, as lutas deles ficam difíceis." });
    }
  } else if (m.suporte && m.T >= 14 && m.suporte.i <= 2 && m.curaSuporte && m.curaSuporte.i >= 1.1 * m.curaSuporte.a) {
    dicas.push({ id: "suportes-livres", tipo: "alerta",
      titulo: `Os suportes deles estão livres: ${vezes(m.suporte.i, "morte", "mortes")} na partida`,
      texto: minha === "damage"
        ? "Ninguém está pressionando a retaguarda deles: procure um flanco ou um ângulo para tirar a cura de lá."
        : "Alguém precisa pressionar a retaguarda deles (flanco, mergulho ou tiro de longe)." });
  }

  // Dano dos DPS.
  if (m.danoDps && m.danoDps.a >= DICA.DANO_MINIMO && m.danoDps.i >= DICA.DANO_MINIMO) {
    const r = m.danoDps.a / m.danoDps.i;
    if (r <= DICA.DANO_RUIM) {
      dicas.push({ id: "dano-dps", tipo: "ruim", chance: chance("danoDps"),
        titulo: `Os DPS deles estão causando ${Math.round(100 / r - 100)}% mais dano`,
        texto: minha === "damage"
          ? "Procure ângulos diferentes do seu tanque e foque o mesmo alvo que o outro DPS."
          : "Seus DPS estão perdendo o duelo de dano: marquem os alvos e foquem um de cada vez." });
    } else if (r >= DICA.DANO_BOM) {
      dicas.push({ id: "dano-dps-bom", tipo: "bom", chance: chance("danoDps"),
        titulo: `Seus DPS estão causando ${Math.round(100 * r - 100)}% mais dano`,
        texto: "Mantenham a pressão: dano alto também carrega a suprema mais rápido." });
    }
  }

  // Cura: só junto com as mortes (sozinha ela quase não decide).
  if (m.cura && m.cura.a >= DICA.DANO_MINIMO && m.cura.i >= DICA.DANO_MINIMO && s >= 0.53) {
    const r = m.cura.a / m.cura.i;
    if (r >= DICA.CURA_MAIS) {
      dicas.push({ id: "cura-sobra", tipo: "alerta", titulo: "Vocês curam mais e ainda morrem mais",
        texto: "O problema não é cura: o time está tomando dano demais. Lutem perto de cobertura, não entrem separados e saiam da linha de visão quando não estiverem atirando." });
    } else if (r <= DICA.CURA_MENOS) {
      dicas.push({ id: "cura-falta", tipo: "ruim", titulo: `Menos cura (${Math.round(100 - 100 * r)}% a menos) e mais mortes`,
        texto: minha === "support"
          ? "Cure de trás de cobertura e mantenha linha de visão com o tanque: suporte vivo cura mais."
          : "Seus suportes estão sob pressão ou longe: jogue na linha de visão deles e recue para curar quando estiver com pouca vida." });
    }
  }

  // O inimigo que está decidindo.
  const comElim = I.filter((j) => j.eliminacoes !== null && j.eliminacoes !== undefined)
    .sort((x, y) => y.eliminacoes - x.eliminacoes);
  if (comElim.length >= 3) {
    const top = comElim[0], mediana = comElim[Math.floor(comElim.length / 2)].eliminacoes;
    const mortesTop = top.mortes ?? 0;
    if (top.eliminacoes >= DICA.AMEACA_ELIMINACOES && top.eliminacoes >= DICA.AMEACA_FOLGA * Math.max(mediana, 1)
        && mortesTop <= Math.max(2, top.eliminacoes / 4)) {
      const h = ctx.heroi(top.heroi_id);
      const funcao = h?.funcao || ctx.funcaoDe(top, I);
      dicas.push({ id: "ameaca", tipo: "alerta", heroiId: top.heroi_id,
        titulo: `${h ? h.nome : "Um inimigo"} está livre: ${top.eliminacoes} eliminações e ${vezes(mortesTop, "morte", "mortes")}`,
        texto: TEXTO_AMEACA[funcao === "damage" ? h?.subfuncao : funcao] || "Ninguém está pressionando: alguém precisa forçá-lo a se mexer." });
    }
  }

  // Você.
  if (voce && voce.mortes !== null && voce.mortes !== undefined) {
    const outros = A.filter((j) => j !== voce && j.mortes !== null && j.mortes !== undefined);
    if (voce.mortes >= 5 && s >= 0.5 && ma && voce.mortes / ma >= 0.3 && outros.every((j) => j.mortes < voce.mortes)) {
      dicas.push({ id: "voce-morre", tipo: "alerta", titulo: `Você é quem mais morre no seu time: ${voce.mortes} de ${ma}`,
        texto: {
          tank: "Recue antes de ficar sem recursos e use cobertura entre as investidas.",
          damage: "Troque de posição depois de cada abate e não aceite duelo com pouca vida.",
          support: "Jogue um pouco mais atrás e com a fuga guardada: uma morte a menos por luta muda muito.",
        }[minha] || "Uma morte a menos por luta muda muito: recue com pouca vida." });
    }
    const todos = [...A, ...I].filter((j) => j.eliminacoes !== null && j.eliminacoes !== undefined);
    if (voce.eliminacoes >= 8 && todos.every((j) => j === voce || j.eliminacoes < voce.eliminacoes)) {
      dicas.push({ id: "voce-lidera", tipo: "bom", titulo: `Você lidera as eliminações da partida: ${voce.eliminacoes}`,
        texto: "Continue jogando junto do time: é a sua pressão que está abrindo as lutas." });
    }
  }

  dicas.sort((x, y) => GRAVIDADE[x.tipo] - GRAVIDADE[y.tipo]);
  return { placar, dicas: dicas.slice(0, DICA.MAXIMO) };
}

if (typeof module !== "undefined") {
  module.exports = { DICA, medidasDosTimes, historicoDasDicas, chanceNoHistorico, leituraDaPartida, FUNCAO_POR_POSICAO };
}
