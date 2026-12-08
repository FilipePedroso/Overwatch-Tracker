// Confere as regras das dicas ao vivo (site/dicas.js) contra o seu histórico:
// cada partida com os dois times lidos passa pelas mesmas regras usando o
// placar FINAL, e a chance vem das OUTRAS partidas. Uma dica "ruim" tem que
// aparecer em partidas que você mais perdeu; uma "bom", nas que mais venceu.
//
// Uso:  node ferramentas/conferir_dicas.mjs
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { DatabaseSync } from "node:sqlite";
import { fileURLToPath } from "node:url";

const raiz = new URL("../", import.meta.url);
const caminho = (relativo) => fileURLToPath(new URL(relativo, raiz));
const require = createRequire(import.meta.url);
const { historicoDasDicas, leituraDaPartida, FUNCAO_POR_POSICAO } = require(caminho("site/dicas.js"));

const catalogo = JSON.parse(readFileSync(caminho("site/catalogo.json"), "utf-8"));
const herois = Object.fromEntries(catalogo.herois.map((h) => [h.id, h]));
const funcaoDe = (j, lista) => herois[j.heroi_id]?.funcao || (lista.length === 5 ? FUNCAO_POR_POSICAO[j.posicao] : null);

const banco = new DatabaseSync(caminho("dados/partidas.db"), { readOnly: true });
const resultados = Object.fromEntries(banco.prepare("SELECT id, resultado FROM partidas").all().map((p) => [p.id, p.resultado]));
const linhas = banco.prepare("SELECT partida_id, time, posicao, voce, heroi_id, eliminacoes, assistencias, mortes, dano, cura, mitigado FROM jogadores").all()
  .map((j) => ({ ...j, voce: !!j.voce }));
const partidas = new Map();
for (const j of linhas) {
  if (!partidas.has(j.partida_id)) partidas.set(j.partida_id, { aliados: [], inimigos: [] });
  partidas.get(j.partida_id)[j.time].push(j);
}

const contas = new Map();  // id da dica -> {n, vitorias, tipo}
const conta = (id, tipo, vitoria) => {
  const c = contas.get(id) || { n: 0, vitorias: 0, tipo };
  c.n++; c.vitorias += vitoria;
  contas.set(id, c);
};
let total = 0, comChance = 0, erroChance = 0;
for (const [id, times] of partidas) {
  const r = resultados[id];
  if ((r !== "Vitória" && r !== "Derrota") || times.aliados.length !== 5 || times.inimigos.length !== 5) continue;
  const outras = historicoDasDicas(linhas.filter((j) => j.partida_id !== id), resultados, funcaoDe);
  const { placar, dicas } = leituraDaPartida(times, { funcaoDe, heroi: (h) => herois[h], historico: outras });
  if (!placar) continue;
  total++;
  const vitoria = r === "Vitória" ? 1 : 0;
  conta(`placar: ${placar.titulo || "cedo"}`, placar.tipo || "info", vitoria);
  if (placar.chance) { comChance++; erroChance += (vitoria - placar.chance.taxa / 100) ** 2; }
  for (const d of dicas) conta(d.id, d.tipo, vitoria);
}
console.log(`${total} partidas conferidas (placar final, chance pelas outras partidas)\n`);
for (const [id, c] of [...contas].sort((a, b) => a[1].vitorias / a[1].n - b[1].vitorias / b[1].n)) {
  console.log(`${c.tipo.padEnd(6)} ${id.padEnd(40)} ${String(c.n).padStart(4)} partidas  vitória ${Math.round((100 * c.vitorias) / c.n)}%`);
}
console.log(`\nchance mostrada em ${comChance} partidas; erro quadrático médio ${(erroChance / Math.max(comChance, 1)).toFixed(3)} (chutar 50% dá 0.250)`);
