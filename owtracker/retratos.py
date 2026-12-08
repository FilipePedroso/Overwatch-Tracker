"""Identificação do herói de cada jogador no placar (Tab).

O placar não escreve o nome do herói: só mostra o retrato (que muda com a
skin) e, depois que o jogador escolhe, os ícones das vantagens (perks), que
são exclusivos de cada herói. Em cada leitura do Tab, linha a linha:

0. retrato coberto (selo da função piscando, caveira de quem morreu): não
   diz nada; vale o que já se sabia daquela linha;
1. os ícones de vantagem, comparados pela forma com os ícones da wiki: não
   dependem de nada aprendido (0 erros em 141 casos conferidos à mão);
2. a sua linha: o herói que o detector acompanha (legendas, painel); mas se
   o retrato já mostra outro herói, vale o retrato (a troca ainda não foi
   confirmada pelo detector);
3. a biblioteca de retratos APRENDIDA, com folga sobre o 2º herói mais parecido;
4. aliados que falaram nas legendas ("[STRIKING (DOCTRINE)]"), casando o nome
   lido, mas só falas DEPOIS da última troca de retrato daquela linha.

O Rastreio guarda a partida inteira: um retrato coberto ou sem resposta
mantém o herói anterior da linha, e um retrato novo (troca de herói) começa
do zero. A biblioteca só aprende no fim, com o que a partida confirmou mais
de uma vez (ver Rastreio.aprender), e nunca um retrato parecido com o de
outro herói: um erro aprendido se repetiria em todas as partidas seguintes.

A busca é limitada à função da linha: na fila por função o placar segue a
ordem tanque, dano, dano, suporte, suporte.
"""

import json
import threading
from collections import Counter
from functools import lru_cache

from . import catalogo
from .banco import PASTA_DADOS
from .imagem import ler_png

ARQUIVO_BIBLIOTECA = PASTA_DADOS / "retratos.json"
ARQUIVO_VANTAGENS = PASTA_DADOS / "vantagens.json"

LADO_VETOR = 12           # retrato reduzido a 12x12 (RGB) para comparar
LIMIAR_RETRATO = 14       # diferença média por canal (0-255) para aceitar
RAZAO_RETRATO = 0.75      # o mais parecido precisa ser bem mais parecido que o 2º herói
CONFLITO_RETRATO = 8      # não aprende um retrato tão parecido com o de OUTRO herói
RETRATOS_POR_HEROI = 30   # skins/variações guardadas por herói
VERSAO_BIBLIOTECA = 2     # 2: reconstruída sem retratos cobertos nem conflitos
LADO_GRADE = 16           # símbolo de vantagem normalizado em 16x16
NOTA_VANTAGEM = 0.55      # semelhança mínima (IoU) para reconhecer o herói por um ícone
NOTA_NOMEAR = 0.40        # idem para dizer QUAL vantagem foi (herói já conhecido: só 4 opções)
VERSAO_MODELOS = 2        # muda quando o formato de dados/vantagens.json muda
BONUS_DUAS_VANTAGENS = 0.15
FUNCAO_POR_POSICAO = ("tank", "damage", "damage", "support", "support")


# ---------------------------------------------------------------- retratos

def _blocos(rgb, largura, altura, lado):
    """Média de cor (r, g, b) de cada bloco de uma grade lado x lado, linha a linha."""
    blocos = []
    for j in range(lado):
        y0, y1 = j * altura // lado, (j + 1) * altura // lado
        for i in range(lado):
            x0, x1 = i * largura // lado, (i + 1) * largura // lado
            soma, n = [0, 0, 0], 0
            for y in range(y0, max(y1, y0 + 1)):
                inicio = (y * largura + x0) * 3
                for k in range(inicio, inicio + max(x1 - x0, 1) * 3, 3):
                    soma[0] += rgb[k]
                    soma[1] += rgb[k + 1]
                    soma[2] += rgb[k + 2]
                    n += 1
            blocos.append(tuple(s // n for s in soma))
    return blocos


def vetor_retrato(rgb, largura, altura):
    """Média de cor em blocos 12x12: resume o retrato e tolera pequenas diferenças."""
    return [c for bloco in _blocos(rgb, largura, altura, LADO_VETOR) for c in bloco]


def distancia(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


# ---------------------------------------------------------------- retrato coberto

# Em ~28% das leituras do Tab o retrato está coberto (conferido à mão em 41
# telas): o selo da função piscando (bloco de cor pura com o ícone branco) ou a
# caveira de quem morreu, com a contagem para renascer. Comparar isso com a
# biblioteca dava um herói qualquer (46% das vezes) e, pior, ensinava errado.
FLASH_MIN = 0.45    # fração de cor pura na parte esquerda (retratos normais: até 0.38)
CAVEIRA_MIN = 0.65  # semelhança com o molde da caveira (retratos normais: até 0.55; caveira: ~0.89)
# Para APRENDER o limite é mais rígido: uma caveira que escapou de CAVEIRA_MIN
# (algumas ficam em 0.5-0.6) não pode virar o retrato de um herói.
FLASH_APRENDER = 0.30
CAVEIRA_APRENDER = 0.45
LADO_MOLDE = 16
# Onde a caveira (cinza-claro) aparece, de 0 a 9, numa grade 16x16: média de 46
# caveiras em 41 telas conferidas à mão (sem nenhum retrato limpo acima de 0.55).
MOLDE_CAVEIRA = (
    "0000000000000000"
    "0000000000000000"
    "0000000000000000"
    "0000000001000000"
    "0000006778960000"
    "0000077667791000"
    "0000067788776000"
    "0000103888607000"
    "0000050292015000"
    "0000107838702000"
    "0000017707721000"
    "0000010476010000"
    "0000000131000000"
    "0000000000000000"
    "0000000000000000"
    "0000000000000000"
)


def _mascara_clara(rgb, lado):
    return [1.0 if min(b) > 140 and max(b) - min(b) < 50 else 0.0
            for b in _blocos(rgb, lado, lado, LADO_MOLDE)]


def _correlacao(a, b):
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = sum((x - ma) ** 2 for x in a) ** 0.5
    db = sum((y - mb) ** 2 for y in b) ** 0.5
    return num / (da * db) if da and db else 0.0


@lru_cache(maxsize=1)
def _molde():
    return [int(c) / 9 for c in MOLDE_CAVEIRA]


def fracao_flash(rgb, lado):
    """Fração de pixels de cor pura (selo da função) nos 60% da esquerda."""
    puros = total = 0
    ate = int(lado * 0.6)
    for y in range(lado):
        base = y * lado * 3
        for k in range(base, base + ate * 3, 3):
            r, g, b = rgb[k], rgb[k + 1], rgb[k + 2]
            maior = max(r, g, b)
            total += 1
            if maior > 180 and maior - min(r, g, b) > 130:
                puros += 1
    return puros / total if total else 0.0


def nota_caveira(rgb, lado):
    return _correlacao(_mascara_clara(rgb, lado), _molde())


def notas_cobertura(rgb, lado):
    """(selo, caveira): quanto o retrato parece coberto por cada um."""
    if not rgb or not lado:
        return 0.0, 0.0
    return fracao_flash(rgb, lado), nota_caveira(rgb, lado)


def retrato_coberto(rgb, lado):
    """O retrato está escondido (selo piscando ou caveira)? Então não diz o herói."""
    flash, caveira = notas_cobertura(rgb, lado)
    return flash >= FLASH_MIN or caveira >= CAVEIRA_MIN


class Biblioteca:
    """Retratos já identificados: {heroi_id: [vetores]} em dados/retratos.json."""

    def __init__(self):
        self.trava = threading.Lock()
        self.mudou = False
        self.versao = 0
        try:
            salvo = json.loads(ARQUIVO_BIBLIOTECA.read_text("utf-8"))
        except (OSError, ValueError):
            salvo = {"versao": VERSAO_BIBLIOTECA, "retratos": {}}
        if "versao" in salvo:
            self.versao, self.retratos = salvo["versao"], salvo["retratos"]
        else:  # formato antigo: {heroi: [vetores]}, aprendido sem as proteções de agora
            self.versao, self.retratos = 1, salvo

    @property
    def precisa_reconstruir(self):
        return self.versao < VERSAO_BIBLIOTECA

    def conflito(self, heroi_id, vetor):
        """Outro herói tem um retrato quase igual? (heroi_id, distância) ou None."""
        with self.trava:
            for outro, lista in self.retratos.items():
                if outro == heroi_id:
                    continue
                for v in lista:
                    d = distancia(vetor, v)
                    if d < CONFLITO_RETRATO:
                        return outro, d
        return None

    def aprender(self, heroi_id, vetor, forcar=False):
        """Guarda o retrato do herói. Recusa (False) se outro herói já tem um
        retrato quase igual, a não ser com forcar (correção feita por você no
        site): aí os retratos conflitantes do outro herói saem."""
        if not heroi_id or not vetor:
            return False
        if forcar:
            with self.trava:
                for outro, lista in self.retratos.items():
                    if outro != heroi_id:
                        lista[:] = [v for v in lista if distancia(vetor, v) >= CONFLITO_RETRATO]
        elif self.conflito(heroi_id, vetor):
            return False
        with self.trava:
            lista = self.retratos.setdefault(heroi_id, [])
            if any(distancia(vetor, v) < LIMIAR_RETRATO / 3 for v in lista):
                return True  # já conhecido (mesma skin)
            lista.append(vetor)
            del lista[:-RETRATOS_POR_HEROI]
            self.mudou = True
        return True

    def esquecer(self, heroi_id, vetor):
        """Remove um retrato que tinha sido atribuído ao herói errado."""
        with self.trava:
            lista = self.retratos.get(heroi_id, [])
            antes = len(lista)
            lista[:] = [v for v in lista if distancia(vetor, v) >= LIMIAR_RETRATO / 3]
            self.mudou |= len(lista) != antes

    def reconhecer(self, vetor, funcao=None):
        """(heroi_id, distância) do retrato mais parecido, ou (None, None).

        Só aceita se estiver perto (LIMIAR_RETRATO) E bem mais perto que o
        herói seguinte (RAZAO_RETRATO): dois heróis quase empatados = dúvida."""
        permitidos = _herois_da_funcao(funcao)
        por_heroi = {}
        with self.trava:
            for heroi_id, lista in self.retratos.items():
                if (permitidos and heroi_id not in permitidos) or not lista:
                    continue
                por_heroi[heroi_id] = min(distancia(vetor, v) for v in lista)
        if not por_heroi:
            return None, None
        ordem = sorted(por_heroi.items(), key=lambda x: x[1])
        heroi_id, d1 = ordem[0]
        d2 = ordem[1][1] if len(ordem) > 1 else float("inf")
        if d1 < LIMIAR_RETRATO and d1 <= RAZAO_RETRATO * d2:
            return heroi_id, d1
        return None, None

    def trocar_tudo(self, retratos):
        with self.trava:
            self.retratos, self.versao, self.mudou = retratos, VERSAO_BIBLIOTECA, True

    def salvar(self):
        with self.trava:
            if not self.mudou and self.versao >= VERSAO_BIBLIOTECA and ARQUIVO_BIBLIOTECA.exists():
                return
            PASTA_DADOS.mkdir(parents=True, exist_ok=True)
            dados = {"versao": max(self.versao, 1), "retratos": self.retratos}
            temporario = ARQUIVO_BIBLIOTECA.with_suffix(".tmp")
            temporario.write_text(json.dumps(dados), "utf-8")
            temporario.replace(ARQUIVO_BIBLIOTECA)
            self.mudou = False


def _herois_da_funcao(funcao):
    if not funcao:
        return None
    return {h["id"] for h in catalogo.carregar()["herois"] if h["funcao"] == funcao}


# ---------------------------------------------------------------- vantagens

def grade_simbolo(mascara, largura, altura):
    """Recorta o símbolo (pixels ligados) e o normaliza num quadrado 16x16.
    Retorna uma string de '0'/'1' (ou None se não há símbolo)."""
    xs = [x for y in range(altura) for x in range(largura) if mascara[y][x]]
    if len(xs) < 12:
        return None
    ys = [y for y in range(altura) for x in range(largura) if mascara[y][x]]
    x0, x1, y0, y1 = min(xs), max(xs) + 1, min(ys), max(ys) + 1
    lado = max(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    bits = []
    for j in range(LADO_GRADE):
        ya = int(cy - lado / 2 + j * lado / LADO_GRADE)
        yb = max(ya + 1, int(cy - lado / 2 + (j + 1) * lado / LADO_GRADE))
        for i in range(LADO_GRADE):
            xa = int(cx - lado / 2 + i * lado / LADO_GRADE)
            xb = max(xa + 1, int(cx - lado / 2 + (i + 1) * lado / LADO_GRADE))
            total = ligados = 0
            for y in range(ya, yb):
                for x in range(xa, xb):
                    total += 1
                    if 0 <= y < altura and 0 <= x < largura and mascara[y][x]:
                        ligados += 1
            bits.append("1" if ligados * 2 >= total else "0")
    return "".join(bits)


def semelhanca(a, b):
    """Interseção sobre união das duas formas (1 = idênticas)."""
    inter = sum(1 for x, y in zip(a, b) if x == "1" and y == "1")
    uniao = sum(1 for x, y in zip(a, b) if x == "1" or y == "1")
    return inter / uniao if uniao else 0.0


@lru_cache(maxsize=1)
def modelos_vantagens():
    """[(heroi_id, id da vantagem, nome, tipo, grade)] a partir dos ícones da
    wiki em referencia/assets (símbolo branco sobre fundo transparente). O
    cálculo é guardado em dados/vantagens.json e refeito se os ícones mudarem."""
    arquivos = []
    for h in catalogo.carregar()["herois"]:
        for a in h["habilidades"]:
            if (a["tipo"] or "").startswith("vantagem"):
                caminho = catalogo.PASTA / "assets" / "habilidades" / f"{h['id']}__{a['id']}.png"
                if caminho.exists():
                    arquivos.append((h["id"], a["id"], a["nome"] or a["nome_en"], a["tipo"], caminho))
    assinatura = [VERSAO_MODELOS] + [[str(c.name), c.stat().st_size] for *_, c in arquivos]
    try:
        salvo = json.loads(ARQUIVO_VANTAGENS.read_text("utf-8"))
        if salvo["assinatura"] == assinatura:
            return [tuple(m) for m in salvo["modelos"]]
    except (OSError, ValueError, KeyError):
        pass
    modelos = []
    for heroi_id, vantagem_id, nome, tipo, caminho in arquivos:
        try:
            largura, altura, rgba = ler_png(caminho)
        except ValueError:
            continue
        mascara = [[rgba[(y * largura + x) * 4 + 3] > 128 for x in range(largura)] for y in range(altura)]
        grade = grade_simbolo(mascara, largura, altura)
        if grade:
            modelos.append((heroi_id, vantagem_id, nome, tipo, grade))
    PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    ARQUIVO_VANTAGENS.write_text(json.dumps({"assinatura": assinatura, "modelos": modelos}), "utf-8")
    return modelos


def simbolos_de_vantagem(bgra, largura_tela, x0, x1, yc, raio_busca):
    """Acha os discos brancos dos ícones de vantagem numa linha do placar e
    devolve a grade do símbolo escuro de cada um (no jogo: preto sobre branco)."""
    x0, x1 = max(0, int(x0)), int(x1)
    y0, y1 = int(yc - raio_busca), int(yc + raio_busca)
    l, a = x1 - x0, y1 - y0

    def pixel(x, y):
        k = ((y0 + y) * largura_tela + x0 + x) * 4
        return bgra[k + 2], bgra[k + 1], bgra[k]

    branco = [[min(pixel(x, y)) > 200 for x in range(l)] for y in range(a)]
    visto, grades = set(), []
    minimo = (raio_busca * 0.8) ** 2  # área mínima de um disco
    for j in range(a):
        for i in range(l):
            if not branco[j][i] or (i, j) in visto:
                continue
            pilha, pontos = [(i, j)], []
            visto.add((i, j))
            while pilha:  # componente conectado (flood fill)
                p, q = pilha.pop()
                pontos.append((p, q))
                for np_, nq in ((p + 1, q), (p - 1, q), (p, q + 1), (p, q - 1)):
                    if 0 <= np_ < l and 0 <= nq < a and branco[nq][np_] and (np_, nq) not in visto:
                        visto.add((np_, nq))
                        pilha.append((np_, nq))
            if len(pontos) < minimo:
                continue
            xs, ys = [p[0] for p in pontos], [p[1] for p in pontos]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            r = (max(xs) - min(xs)) / 2 * 0.85  # dentro do disco, sem a borda
            mascara = [[(x - cx) ** 2 + (y - cy) ** 2 <= r * r and max(pixel(x, y)) < 110
                        for x in range(l)] for y in range(a)]
            grade = grade_simbolo(mascara, l, a)
            if grade:
                grades.append((cx, grade))
    return [g for _, g in sorted(grades)]


def reconhecer_vantagens(grades, funcao=None):
    """(heroi_id, nota) pelo(s) ícone(s) de vantagem, ou (None, None)."""
    permitidos = _herois_da_funcao(funcao)
    melhores = []
    for grade in grades:
        notas = [(semelhanca(grade, g), heroi_id) for heroi_id, *_, g in modelos_vantagens()
                 if not permitidos or heroi_id in permitidos]
        if notas:
            melhores.append(max(notas))
    if not melhores:
        return None, None
    nota, heroi_id = max(melhores)
    if len(melhores) == 2 and melhores[0][1] == melhores[1][1]:
        nota += BONUS_DUAS_VANTAGENS  # os dois ícones apontam para o mesmo herói
    return (heroi_id, round(nota, 2)) if nota >= NOTA_VANTAGEM else (None, None)


def nomear_vantagens(heroi_id, grades):
    """Quais vantagens o jogador escolheu: cada ícone é comparado só com as
    vantagens DO SEU HERÓI (são 4), o que é bem mais seguro que reconhecer o
    herói. Retorna [{"id", "nome", "tipo"}] (menor/maior), sem repetir."""
    if not heroi_id:
        return []
    do_heroi = [m for m in modelos_vantagens() if m[0] == heroi_id]
    escolhidas = []
    for grade in grades:
        notas = sorted(((semelhanca(grade, m[4]), m) for m in do_heroi), reverse=True)
        if notas and notas[0][0] >= NOTA_NOMEAR:
            _, vantagem_id, nome, tipo, _ = notas[0][1]
            if all(e["id"] != vantagem_id for e in escolhidas):
                escolhidas.append({"id": vantagem_id, "nome": nome, "tipo": tipo})
    return escolhidas


# ---------------------------------------------------------------- times

NOTA_APRENDER = 0.70       # vantagens tão parecidas que o retrato pode ir para a biblioteca
SEMELHANCA_NOME = 0.6      # nome lido no placar x nome nas legendas
# Mesma linha, mesmo herói: os retratos de Tabs diferentes ficam a até ~29
# (efeitos na tela); uma troca de herói fica a 41 ou mais (41 telas conferidas).
MESMO_RETRATO = 30
# Quem diz o herói de uma linha, do mais ao menos confiável. No mesmo retrato,
# um herói diferente só entra com uma fonte mais forte que a atual.
FORCA = {"corrigido": 5, "vantagens": 4, "voce": 3, "retrato": 2, "legendas": 1}


def _funcao(time, posicao):
    return FUNCAO_POR_POSICAO[posicao] if len(time) == 5 else None


def _falantes(falas, nome_jogador):
    """{NOME: [(instante, heroi_id)]} em ordem de tempo, sem as suas falas.
    falas: [(instante, nome, herói)] das legendas da partida."""
    from .detector import mesmo_nome
    falantes = {}
    for instante, nome, heroi in sorted(falas or (), key=lambda f: f[0]):
        h = catalogo.heroi(heroi)
        if h and not (nome_jogador and mesmo_nome(nome, nome_jogador)):
            falantes.setdefault(nome.upper(), []).append((instante, h["id"]))
    return falantes


def _quem_falou(nome_lido, falantes):
    """O nome das legendas que casa com o nome lido no placar, ou None."""
    from .detector import compactar, similaridade
    if not nome_lido or not falantes:
        return None
    lido = compactar(nome_lido)
    nota, falante = max((similaridade(lido, compactar(n)), n) for n in falantes)
    return falante if nota >= SEMELHANCA_NOME else None


class Rastreio:
    """Os heróis de cada linha do placar ao longo de uma partida.

    Cada Tab passa por atualizar(). Cada linha guarda os retratos limpos já
    vistos, agrupados (mesmo retrato = MESMO_RETRATO), cada grupo com o seu
    herói, a fonte e a força dela:
    - retrato coberto: vale o grupo atual (os ícones de vantagem continuam
      visíveis e ainda contam);
    - um retrato de um grupo conhecido: volta a ele (era o mesmo herói; ou o
      jogador destrocou); ali o herói só muda por uma fonte mais forte;
    - um retrato novo: o jogador trocou de herói, começa do zero.
    Quando a sua linha muda de posição (alguém saiu e o placar se reordenou),
    as linhas do seu time recomeçam. No fim, aprender() ensina à biblioteca o
    que a partida confirmou."""

    GRUPOS_POR_LINHA = 6
    VETORES_POR_GRUPO = 8

    def __init__(self):
        self.linhas = {}       # (time, posição) -> {"grupos": [...], "atual": grupo ou None}
        self.sua_posicao = {}  # time -> posição da sua linha no último Tab
        self.observacoes = {}  # (time, posição) -> [(vetor, Counter(herói: votos))]

    def atualizar(self, times, heroi_jogador, biblioteca, falas=(), nome_jogador="", agora=0.0,
                  registrar=True, confirmado=False):
        """Uma leitura do Tab. Devolve uma cópia de times com heroi_id, fonte,
        coberto e escolhidas (vantagens) de cada jogador.

        heroi_jogador: o seu herói segundo o detector; confirmado=True quando
        ele já é o da linha do tempo da partida (no fim), sem o atraso de quem
        acompanha ao vivo. falas: [(instante, nome, herói)] das legendas.
        registrar=False: releitura do mesmo Tab (não conta de novo para o
        aprendizado)."""
        seu = catalogo.heroi(heroi_jogador) if heroi_jogador else None
        seu = seu["id"] if seu else None
        falantes = _falantes(falas, nome_jogador)
        saida = {}
        for time, lista in times.items():
            posicao = next((j["posicao"] for j in lista if j.get("voce")), None)
            if posicao is not None:
                if self.sua_posicao.get(time, posicao) != posicao:
                    for chave in [k for k in self.linhas if k[0] == time]:
                        del self.linhas[chave]
                self.sua_posicao[time] = posicao
            saida[time] = []
            for j in lista:
                j = {**j, "valores": dict(j.get("valores") or {})}
                self._linha(time, j, _funcao(lista, j["posicao"]), (seu, confirmado), biblioteca,
                            falantes if time == "aliados" else {}, nome_jogador, agora, registrar)
                j["escolhidas"] = nomear_vantagens(j.get("heroi_id"), j.get("vantagens", []))
                saida[time].append(j)
        return saida

    def _novo_grupo(self, linha):
        atual = linha["atual"]
        grupo = {"heroi": None, "fonte": None, "forca": 0, "vetores": [], "retrato": None, "lado": None,
                 "visto": float("-inf"),
                 "anterior": atual["heroi"] if atual else None,              # herói antes da troca
                 "antes": atual["visto"] if atual else float("-inf")}         # quando foi visto por último
        linha["grupos"].append(grupo)
        if len(linha["grupos"]) > self.GRUPOS_POR_LINHA:
            linha["grupos"].remove(next(g for g in linha["grupos"] if g is not atual))
        return grupo

    @staticmethod
    def _mostrar(j, grupo):
        j["heroi_id"], j["fonte"] = (grupo["heroi"], grupo["fonte"]) if grupo else (None, None)

    def _linha(self, time, j, funcao, seu, biblioteca, falantes, nome_jogador, agora, registrar):
        chave = (time, j["posicao"])
        linha = self.linhas.setdefault(chave, {"grupos": [], "atual": None})
        if j.get("voce") and nome_jogador:
            j["nome"] = nome_jogador
        falante = None if j.get("voce") else _quem_falou(j.get("nome"), falantes)
        if falante:
            j["nome"] = falante
        vetor = j.get("vetor")
        flash, caveira = notas_cobertura(j.get("retrato"), j.get("lado"))
        j["coberto"] = not vetor or flash >= FLASH_MIN or caveira >= CAVEIRA_MIN
        if j["coberto"]:
            self._coberto(linha, j, funcao)
            return

        grupo, menor = None, MESMO_RETRATO
        for g in linha["grupos"]:
            for v in g["vetores"]:
                d = distancia(vetor, v)
                if d < menor:
                    grupo, menor = g, d
        atual = linha["atual"]
        if grupo is None:
            # retrato nunca visto: o primeiro limpo do que os Tabs cobertos já
            # diziam (se não mostrar outro herói), ou uma troca de herói
            if atual is not None and not atual["vetores"] and self._combina(atual, j, funcao, biblioteca):
                grupo = atual
            else:
                grupo = self._novo_grupo(linha)
        elif grupo is not atual and atual is not None:
            grupo.update(anterior=atual["heroi"], antes=atual["visto"])  # voltou a um retrato já visto
        linha["atual"] = grupo
        grupo["vetores"] = (grupo["vetores"] + [vetor])[-self.VETORES_POR_GRUPO:]
        grupo.update(retrato=j.get("retrato"), lado=j.get("lado"), visto=agora)

        heroi, fonte, votos = self._ler(j, funcao, seu, biblioteca, falantes, falante, grupo)
        if registrar and flash < FLASH_APRENDER and caveira < CAVEIRA_APRENDER:
            self.observacoes.setdefault(chave, []).append((vetor, votos))
        # vantagens contra vantagens: vale a leitura mais nova (o jogador trocou)
        if heroi and (FORCA[fonte] > grupo["forca"]
                      or fonte == grupo["fonte"] == "vantagens" and heroi != grupo["heroi"]):
            grupo.update(heroi=heroi, fonte=fonte, forca=FORCA[fonte])
        self._mostrar(j, grupo)

    @staticmethod
    def _combina(grupo, j, funcao, biblioteca):
        """O retrato não contradiz o herói do grupo (vantagens, biblioteca)?"""
        heroi, _ = reconhecer_vantagens(j.get("vantagens", []), funcao)
        if heroi is None and biblioteca is not None:
            heroi, _ = biblioteca.reconhecer(j["vetor"], funcao)
        return heroi is None or grupo["heroi"] in (None, heroi)

    def _coberto(self, linha, j, funcao):
        """Retrato coberto (morto, selo piscando): vale o que a linha já sabia,
        com o último retrato limpo dela; os ícones de vantagem ainda valem."""
        atual = linha["atual"]
        heroi, _ = reconhecer_vantagens(j.get("vantagens", []), funcao)
        if heroi:
            if atual is None:
                atual = linha["atual"] = self._novo_grupo(linha)
            if atual["heroi"] in (None, heroi):
                if FORCA["vantagens"] > atual["forca"]:
                    atual.update(heroi=heroi, fonte="vantagens", forca=FORCA["vantagens"])
            else:  # os ícones já são de outro herói: trocou e ainda não vimos o retrato novo
                j["heroi_id"], j["fonte"] = heroi, "vantagens"
                return
        self._mostrar(j, atual)
        if atual and atual["retrato"]:
            j["retrato"], j["lado"], j["vetor"] = atual["retrato"], atual["lado"], atual["vetores"][-1]

    @staticmethod
    def _ler(j, funcao, seu, biblioteca, falantes, falante, grupo):
        """O herói que este retrato mostra: (heroi_id, fonte, votos para aprender)."""
        votos = Counter()
        candidatos = []
        heroi, nota = reconhecer_vantagens(j.get("vantagens", []), funcao)
        if heroi:  # não dependem de nada aprendido
            votos[heroi] += 2 if nota >= NOTA_APRENDER else 1
            candidatos.append((heroi, "vantagens"))
        conhecido = biblioteca.reconhecer(j["vetor"], funcao)[0] if biblioteca is not None else None
        if j.get("voce"):
            # Ao vivo o detector demora a notar uma troca: com um retrato novo,
            # o herói do retrato anterior não serve; e um retrato que a
            # biblioteca reconhece como outro herói vale mais que ele.
            seu, confirmado = seu
            atual = seu if seu and (confirmado or seu != grupo["anterior"]) else None
            if conhecido and conhecido != atual:
                candidatos.append((conhecido, "retrato"))
            if atual:
                votos[atual] += 1
                candidatos.append((atual, "voce"))
        elif conhecido:
            candidatos.append((conhecido, "retrato"))
        if falante:
            # a última fala desde a troca de retrato (antes disso, era outro herói)
            instante, heroi = falantes[falante][-1]
            if instante > grupo["antes"] and heroi != grupo["anterior"]:
                votos[heroi] += 1
                candidatos.append((heroi, "legendas"))
        if not candidatos:
            return None, None, votos
        heroi, fonte = candidatos[0]
        return heroi, fonte, votos

    def aprender(self, biblioteca):
        """Ensina à biblioteca os retratos que a partida confirmou: em cada
        linha, os retratos parecidos (o mesmo herói) somam os votos de todas
        as leituras; entra o herói com 2+ votos, de 2+ leituras, e 3x mais
        que o 2º. Votos: vantagens (2 se bem nítidas), seu herói no detector
        e legendas (1)."""
        if biblioteca is None:
            return 0
        novos = 0
        for leituras in self.observacoes.values():
            grupos = []  # [[vetores], Counter(votos), Counter(leituras com voto)]
            for vetor, votos in leituras:
                for vetores, soma, vezes in grupos:
                    if distancia(vetor, vetores[0]) < MESMO_RETRATO:
                        vetores.append(vetor)
                        soma.update(votos)
                        vezes.update(votos.keys())
                        break
                else:
                    grupos.append([[vetor], Counter(votos), Counter(votos.keys())])
            for vetores, soma, vezes in grupos:
                ordem = soma.most_common(2)
                if not ordem:
                    continue
                heroi, pontos = ordem[0]
                segundo = ordem[1][1] if len(ordem) > 1 else 0
                if pontos >= 2 and vezes[heroi] >= 2 and pontos >= 3 * segundo:
                    # o retrato mais central do grupo (menos afetado por efeitos)
                    centro = min(vetores, key=lambda v: sum(distancia(v, w) for w in vetores))
                    novos += biblioteca.aprender(heroi, centro)
        return novos


def identificar(times, heroi_jogador, biblioteca, falas=None, nome_jogador=""):
    """Um Tab avulso (ex.: ferramentas/recuperar_times.py): identifica os
    heróis e ensina à biblioteca o que ficou confirmado. Altera times.

    falas: [(instante, nome, herói)] das legendas da partida."""
    rastreio = Rastreio()
    resultado = rastreio.atualizar(times, heroi_jogador, biblioteca, falas, nome_jogador)
    rastreio.aprender(biblioteca)
    times.update(resultado)
    return times


# ---------------------------------------------------------------- reconstrução

def _rgb_do_png(png):
    largura, altura, rgba = ler_png(png)
    rgb = bytearray(largura * altura * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = rgba[0::4], rgba[1::4], rgba[2::4]
    return bytes(rgb), largura


def png_coberto(png):
    """O retrato guardado (PNG) está coberto pelo selo ou pela caveira?"""
    try:
        rgb, lado = _rgb_do_png(png)
    except (ValueError, OSError):
        return False
    return retrato_coberto(rgb, lado)


def reconstruir(jogadores):
    """Monta a biblioteca do zero com o histórico de partidas, só com o que é
    seguro: correções feitas por você, vantagens bem nítidas e a sua linha;
    nunca retratos cobertos, e nada que pareça com outro herói (a não ser que
    um lado tenha 3x mais apoio). jogadores: dicts com heroi_id, fonte, voce,
    posicao, retrato (PNG), vetor e simbolos. Retorna {heroi_id: [vetores]}."""
    grupos = {}  # herói -> [[vetor, apoio]]
    for j in jogadores:
        if not j.get("retrato") or not j.get("vetor") or png_coberto(j["retrato"]):
            continue
        funcao = FUNCAO_POR_POSICAO[j["posicao"]] if 0 <= j["posicao"] < 5 else None
        if j.get("fonte") == "corrigido":
            heroi, apoio = j.get("heroi_id"), 10
        else:
            heroi, nota = reconhecer_vantagens(j.get("simbolos") or [], funcao)
            apoio = 1
            if not (heroi and nota >= NOTA_APRENDER):
                heroi = j["heroi_id"] if j.get("voce") and j.get("fonte") == "voce" else None
        if not heroi:
            continue
        for g in grupos.setdefault(heroi, []):
            if distancia(j["vetor"], g[0]) < LIMIAR_RETRATO / 3:
                g[1] += apoio
                break
        else:
            grupos[heroi].append([j["vetor"], apoio])
    itens = [(h, k, g) for h, lista in grupos.items() for k, g in enumerate(lista)]
    fora = set()
    for a, (h1, k1, g1) in enumerate(itens):
        for h2, k2, g2 in itens[a + 1:]:
            if h1 != h2 and distancia(g1[0], g2[0]) < CONFLITO_RETRATO:
                if g1[1] >= 3 * g2[1]:
                    fora.add((h2, k2))
                elif g2[1] >= 3 * g1[1]:
                    fora.add((h1, k1))
                else:
                    fora.update({(h1, k1), (h2, k2)})
    retratos = {}
    for h, k, g in itens:
        if (h, k) not in fora:
            retratos.setdefault(h, []).append(g[0])
    for lista in retratos.values():
        del lista[:-RETRATOS_POR_HEROI]
    return retratos
