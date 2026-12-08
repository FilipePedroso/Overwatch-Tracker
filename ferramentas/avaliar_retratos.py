"""Mede a identificação dos heróis no placar (Tab) contra telas conferidas à mão.

Refaz as partidas com o código do app: o log de diagnóstico (legendas, seu
herói) passa pelo Detector e cada print do Tab entra na hora em que foi tirado,
com a memória da partida (retratos.Rastreio) e o aprendizado no fim. Nada é
gravado: a biblioteca de retratos usada aqui fica só na memória.

Rótulos (ferramentas/rotulos_retratos.json), um por jogador, aliados e depois
inimigos: o id do herói; "*heroi" = retrato coberto (morto, selo piscando) de
quem se sabe o herói; "*" = coberto, herói desconhecido; null = linha vazia;
"~" = não conferido.

Precisa dos prints (capturas/diagnostico/*_placar.png) e do log de diagnóstico
(dados/diagnostico.log*) do período dos rótulos.

Uso:  python ferramentas/avaliar_retratos.py [reconstruida|atual|vazia]
  reconstruida (padrão): biblioteca montada com as partidas ANTERIORES aos rótulos
  atual: dados/retratos.json como está
  vazia: começa do zero (mostra o que o app aprende sozinho)
"""

import itertools
import json
import pickle
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from owtracker import digitos, retratos  # noqa: E402
from owtracker.banco import PASTA_DADOS  # noqa: E402
from owtracker.detector import Detector  # noqa: E402
from owtracker.imagem import ler_png  # noqa: E402
from owtracker.monitor import ARQUIVO_DIGITOS, LOG_DIAGNOSTICO, Tela, carregar_config  # noqa: E402
from owtracker.ocr import OCR, Linha  # noqa: E402
from owtracker.placar import ler_times  # noqa: E402

ROTULOS = json.loads((Path(__file__).parent / "rotulos_retratos.json").read_text("utf-8"))
CACHE = Path(__file__).parent / ".cache" / "times_rotulados.pkl"
RE_CABECALHO = re.compile(r"^(\S+ \S+) (\d+)x(\d+) .*? :: (.*)$")
RE_ITEM = re.compile(r"(.*?) \[(?:x=(\d+) )?y=(\d+) h=(\d+)\](?: \| |$)")


def instante(nome):
    return datetime.strptime(nome[:19], "%Y-%m-%d_%H-%M-%S")


def times_dos_prints(prints):
    """Os dois times de cada print (OCR é lento: fica guardado em .cache)."""
    cache = pickle.loads(CACHE.read_bytes()) if CACHE.exists() else {}
    faltam = [p for p in prints if p.name[:19] not in cache]
    if faltam:
        ocr, reconhecedor = OCR(), digitos.carregar(ARQUIVO_DIGITOS)
        for caminho in faltam:
            largura, altura, rgba = ler_png(caminho)
            bgra = bytearray(len(rgba))
            bgra[0::4], bgra[1::4], bgra[2::4], bgra[3::4] = rgba[2::4], rgba[1::4], rgba[0::4], rgba[3::4]
            bgra = bytes(bgra)
            tela = Tela(ocr, bgra, largura, altura, reconhecedor)
            cache[caminho.name[:19]] = ler_times(ocr.ler(bgra, largura, altura), largura, altura, tela)
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_bytes(pickle.dumps(cache))
    return cache


def biblioteca(modo, primeiro_rotulo):
    bib = retratos.Biblioteca.__new__(retratos.Biblioteca)  # sem ler nem gravar o arquivo
    bib.trava, bib.mudou, bib.versao, bib.retratos = retratos.threading.Lock(), False, retratos.VERSAO_BIBLIOTECA, {}
    if modo == "atual":
        salvo = json.loads(retratos.ARQUIVO_BIBLIOTECA.read_text("utf-8"))
        bib.retratos = salvo["retratos"] if "versao" in salvo else salvo
    elif modo == "reconstruida":
        con = sqlite3.connect((PASTA_DADOS / "partidas.db").as_uri() + "?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        antes = primeiro_rotulo.strftime("%Y-%m-%dT%H:%M:%S")
        bib.retratos = retratos.reconstruir([
            {"heroi_id": j["heroi_id"], "fonte": j["fonte"], "voce": bool(j["voce"]), "posicao": j["posicao"],
             "retrato": j["retrato"], "vetor": json.loads(j["vetor"] or "[]"),
             "simbolos": json.loads(j["simbolos"] or "[]")}
            for j in con.execute("SELECT j.* FROM jogadores j JOIN partidas p ON p.id = j.partida_id "
                                 "WHERE j.retrato IS NOT NULL AND p.data_hora < ?", (antes,))])
    bib.salvar = lambda: None
    return bib


def ler_log():
    arquivos = [Path(str(LOG_DIAGNOSTICO) + ".1"), Path(LOG_DIAGNOSTICO)]
    log = []
    for texto in itertools.chain.from_iterable(open(a, encoding="utf-8") for a in arquivos if a.exists()):
        m = RE_CABECALHO.match(texto.rstrip("\n"))
        if m:
            linhas = [Linha(t, float(x or 0), float(y), 0.0, float(h)) for t, x, y, h in RE_ITEM.findall(m.group(4))]
            log.append((datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"), int(m.group(2)), int(m.group(3)),
                        linhas, "legendas" not in texto.split(" :: ")[0]))
    return log


def comparar(jogadores, rotulos, placar, erros, onde):
    for k, (j, rotulo) in enumerate(zip(jogadores, rotulos)):
        if rotulo in ("~", "*"):
            continue
        esperado = rotulo.lstrip("*") if rotulo else None
        tipo = "vazia" if rotulo is None else "coberto" if rotulo.startswith("*") else "limpo"
        heroi = j.get("heroi_id")
        resultado = "certo" if heroi == esperado else "sem herói" if heroi is None else "errado"
        placar[tipo, resultado] += 1
        if resultado == "errado":
            erros.append(f"{onde} jogador {k}: {heroi} ({j.get('fonte')}), era {rotulo}")


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "reconstruida"
    # o app apaga os prints antigos: os já lidos ficam no .cache e bastam
    guardados = pickle.loads(CACHE.read_bytes()) if CACHE.exists() else {}
    pasta = RAIZ / "capturas" / "diagnostico"
    prints = sorted(pasta / f"{nome}_placar.png" for nome in ROTULOS
                    if nome in guardados or (pasta / f"{nome}_placar.png").exists())
    if not prints:
        sys.exit("Nenhum print rotulado em capturas/diagnostico.")
    times = times_dos_prints(prints)
    log = ler_log()
    if not log or log[0][0] > instante(prints[0].name):
        print("Aviso: o log de diagnóstico não cobre os prints (sem legendas e sem o seu herói).")
    bib = biblioteca(modo, instante(prints[0].name))
    inicial = sum(map(len, bib.retratos.values()))
    detector = Detector(carregar_config()["nome_jogador"])
    detector.biblioteca = bib
    base = min(([log[0][0]] if log else []) + [instante(prints[0].name)])
    eventos = sorted([(q, 0, k) for k, (q, *_) in enumerate(log)] + [(instante(p.name), 1, p) for p in prints],
                     key=lambda e: (e[0], e[1]))
    ao_vivo, finais, erros, ultimo = Counter(), Counter(), [], None
    nomes = Counter()  # (nome lido pelo OCR, nome mostrado) de cada linha
    for quando, tipo, item in eventos:
        agora = (quando - base).total_seconds()
        if tipo == 0:
            _, largura, altura, linhas, inteira = log[item]
            registro, _ = detector.processar(linhas, largura, altura, agora, inteira)
            if registro and registro.times and ultimo:
                comparar([j for t in ("aliados", "inimigos") for j in registro.times[t]],
                         ROTULOS[ultimo], finais, erros, f"registro ({ultimo})")
            continue
        nome, lidos = item.name[:19], times[item.name[:19]]
        if not lidos:
            continue
        if agora < detector.ignorar_ate:  # Tab depois do fim: o mesmo caminho do detector
            heroi, falas, rastreio = detector.contexto_fim
            vistos = detector._rastrear(rastreio, lidos, heroi, falas, agora, confirmado=True)
            rastreio.aprender(bib)
        else:
            p = detector.partida
            vistos = detector._rastrear(p.rastreio, lidos, p.heroi_atual, detector._falas_da_partida(p), agora)
            p.times, p.times_em, p.times_vistos = lidos, agora, vistos
        jogadores = [j for t in ("aliados", "inimigos") for j in vistos[t]]
        comparar(jogadores, ROTULOS[nome], ao_vivo, erros, nome)
        for j, lido in zip(jogadores, [j for t in ("aliados", "inimigos") for j in lidos[t]]):
            nomes[lido.get("nome_lido", lido.get("nome")) or "", j.get("nome") or ""] += 1
        ultimo = nome
        print(nome, " ".join((j.get("heroi_id") or "?") + ("*" if j.get("coberto") else "") for j in jogadores))

    print(f"\nBiblioteca: {modo}, {inicial} retratos no início, {sum(map(len, bib.retratos.values()))} no fim")
    for titulo, placar in (("Cada Tab (ao vivo)", ao_vivo), ("Registros das partidas", finais)):
        print(titulo)
        for tipo in ("limpo", "coberto", "vazia"):
            contas = {r: placar[tipo, r] for r in ("certo", "errado", "sem herói")}
            if any(contas.values()):
                print(f"  retrato {tipo:8} {contas}")
    for erro in erros:
        print("  ERRO", erro)
    com_nome = sum(n for (_, mostrado), n in nomes.items() if mostrado)
    print(f"Nomes: {com_nome} de {sum(nomes.values())} linhas com nome (o seu ou confirmado pelas legendas)")
    for (lido, mostrado), n in sorted(nomes.items(), key=lambda x: -x[1]):
        if mostrado:
            print(f"  {mostrado!r} (lido {lido!r}) x{n}")


if __name__ == "__main__":
    main()
