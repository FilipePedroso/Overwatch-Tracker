"""Mede a leitura das vantagens (perks) no placar contra ícones conferidos à mão.

Rótulos (ferramentas/rotulos_vantagens.json): por print do Tab, por linha
("aliados#0" ... "inimigos#4"), a vantagem de cada vaga: {"maior": "heroi/id",
"menor": "heroi/id"}. Conferidos agrupando os ícones iguais e comparando cada
grupo com os ícones oficiais e da wiki (326 ícones de 34 Tabs de 07/12/2026).

Mede, com o código do app (placar.ler_times -> retratos):
1. nomear com o herói certo: quantas vantagens saem com nome, e erradas;
2. nomear com um herói ERRADO (outro da mesma função): quantas vezes sai um
   nome mesmo assim (o que acontece quando o herói da linha está errado);
3. reconhecer o herói só pelos ícones da linha.
"atual" usa o cinza e a vaga de cada ícone; "forma" é o método anterior
(só a forma 0/1), para comparar.

Precisa dos prints (capturas/diagnostico/*_placar.png) na 1ª vez; depois usa
ferramentas/.cache/vantagens_rotuladas.pkl.

Uso:  python ferramentas/avaliar_vantagens.py
"""

import json
import pickle
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from owtracker import catalogo, digitos, retratos  # noqa: E402
from owtracker.imagem import ler_png  # noqa: E402
from owtracker.monitor import ARQUIVO_DIGITOS, Tela  # noqa: E402
from owtracker.ocr import OCR  # noqa: E402
from owtracker.placar import ler_times  # noqa: E402

ROTULOS = json.loads((Path(__file__).parent / "rotulos_vantagens.json").read_text("utf-8"))
CACHE = Path(__file__).parent / ".cache" / "vantagens_rotuladas.pkl"


def simbolos_dos_prints():
    """{print: {"aliados#0": [símbolos], ...}} lidos pelo app (OCR é lento: fica em .cache)."""
    cache = pickle.loads(CACHE.read_bytes()) if CACHE.exists() else {}
    faltam = [p for p in ROTULOS if p not in cache]
    if faltam:
        ocr, reconhecedor = OCR(), digitos.carregar(ARQUIVO_DIGITOS)
        for nome in faltam:
            caminho = RAIZ / "capturas" / "diagnostico" / f"{nome}_placar.png"
            if not caminho.exists():
                print("sem o print", caminho.name)
                continue
            largura, altura, rgba = ler_png(caminho)
            bgra = bytearray(len(rgba))
            bgra[0::4], bgra[1::4], bgra[2::4], bgra[3::4] = rgba[2::4], rgba[1::4], rgba[0::4], rgba[3::4]
            bgra = bytes(bgra)
            times = ler_times(ocr.ler(bgra, largura, altura), largura, altura,
                              Tela(ocr, bgra, largura, altura, reconhecedor)) or {}
            cache[nome] = {f"{t}#{j['posicao']}": j["vantagens"] for t, lista in times.items() for j in lista}
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_bytes(pickle.dumps(cache))
    return cache


def so_forma(simbolos):
    """Como eram gravados antes: só a forma, da esquerda para a direita."""
    return [s["forma"] for s in simbolos]


def main():
    lidos = simbolos_dos_prints()
    funcao = {h["id"]: h["funcao"] for h in catalogo.carregar()["herois"]}
    com_modelo = {m[0] for m in retratos.modelos_vantagens()}
    for metodo, converter in (("atual", lambda s: s), ("forma", so_forma)):
        certos = errados = sem_nome = 0
        falsos = tentativas = 0
        heroi = Counter()
        erros = Counter()
        for nome, linhas in ROTULOS.items():
            for chave, vagas in linhas.items():
                simbolos = lidos.get(nome, {}).get(chave)
                if simbolos is None:
                    continue
                simbolos = converter(simbolos)
                certo = {v.split("/")[0] for v in vagas.values()}
                if len(certo) != 1:
                    continue
                certo = certo.pop()
                if len(simbolos) != len(vagas):
                    erros[f"{len(simbolos)} ícones lidos, {len(vagas)} no rótulo ({nome} {chave})"] += 1
                # 1. com o herói certo
                escolhidas = {e["tipo"][9:]: e["id"] for e in retratos.nomear_vantagens(certo, simbolos)}
                for vaga, rotulo in vagas.items():
                    lido = escolhidas.get(vaga)
                    if lido is None:
                        sem_nome += 1
                        erros[f"sem nome: {rotulo}"] += 1
                    elif f"{certo}/{lido}" == rotulo:
                        certos += 1
                    else:
                        errados += 1
                        erros[f"ERRADO: {rotulo} -> {lido}"] += 1
                # 2. com um herói errado da mesma função
                for outro in com_modelo:
                    if outro != certo and funcao.get(outro) == funcao.get(certo):
                        tentativas += len(simbolos)
                        falsos += len(retratos.nomear_vantagens(outro, simbolos))
                # 3. o herói só pelos ícones
                h, _ = retratos.reconhecer_vantagens(simbolos, funcao.get(certo))
                heroi["certo" if h == certo else "sem herói" if h is None else "ERRADO"] += 1
        total = certos + errados + sem_nome
        print(f"[{metodo}] nomes com o herói certo: {certos}/{total} ({100 * certos / total:.1f}%), "
              f"{errados} errados, {sem_nome} sem nome")
        print(f"[{metodo}] com um herói errado sai nome em {falsos}/{tentativas} ícones "
              f"({100 * falsos / max(tentativas, 1):.1f}%)")
        print(f"[{metodo}] herói pelos ícones: {dict(heroi)}")
        for texto, n in erros.most_common(12):
            print(f"    {n:3d}  {texto}")
        print()


if __name__ == "__main__":
    main()
