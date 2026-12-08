"""O "cérebro" do capturador: liga o monitor do jogo ao banco local (fila) e à
plataforma (nuvem.py), e guarda o estado que o ícone da bandeja mostra.

Tudo que mexe no banco passa pela trava: monitor, envio e bandeja rodam em
threads diferentes.
"""

import logging
import shutil
import threading
import time
from pathlib import Path

from . import catalogo, dados, retratos
from .banco import Banco
from .monitor import Monitor, salvar_config
from .nuvem import Nuvem

log = logging.getLogger("owtracker")


class Servico:
    def __init__(self):
        self.trava = threading.RLock()
        self.sair = threading.Event()
        self.reiniciar = False       # sair para abrir de novo (código atualizado)
        self.inicio = time.time()
        self.banco = Banco()
        self.status_monitor = "Iniciando…"
        self.parcial = None          # partida em andamento
        self.pendente = None         # partida que acabou sem o resultado lido
        self.ultimo_auto_id = None   # recebe o placar final do Tab aberto depois do fim
        self._extras_pendentes = None
        self.notificar = lambda titulo, texto: None  # aviso do Windows (bandeja.py)
        self.ao_mudar = lambda: None                 # estado mudou (bandeja.py)
        self.monitor = Monitor(
            avisar=self._ao_status, ao_registrar=self._ao_registrar,
            ao_atualizar=self._ao_parcial, ao_corrigir_placar=self._ao_placar_final)
        self._estatisticas_conhecidas()
        self.nuvem = Nuvem(self.banco, self.trava, aplicar_correcao=self.aplicar_correcao,
                           ao_mudar=lambda: self.ao_mudar(), ao_perfil=self._ao_perfil)

    def iniciar(self, monitor=True):
        if monitor:
            self.monitor.start()
        self.nuvem.iniciar()
        if self.monitor.biblioteca.precisa_reconstruir:
            threading.Thread(target=self._reconstruir_retratos, daemon=True, name="retratos").start()

    def _reconstruir_retratos(self):
        """A biblioteca de retratos está num formato antigo, aprendida sem as
        proteções de agora (retratos cobertos, heróis parecidos): monta de novo
        com o histórico de partidas, uma vez. A antiga fica guardada ao lado."""
        biblioteca = self.monitor.biblioteca
        try:
            with self.trava:
                jogadores = self.banco.jogadores_para_retratos()
            novos = retratos.reconstruir(jogadores)
            antiga = retratos.ARQUIVO_BIBLIOTECA
            copia = antiga.with_name(f"retratos_v{biblioteca.versao}.json")
            if antiga.exists() and not copia.exists():
                shutil.copyfile(antiga, copia)
            biblioteca.trocar_tudo(novos)
            biblioteca.salvar()
            log.info("biblioteca de retratos reconstruída: %d heróis, %d retratos (de %d jogadores)",
                     len(novos), sum(map(len, novos.values())), len(jogadores))
        except Exception:
            log.exception("falha ao reconstruir a biblioteca de retratos")

    def parar(self):
        self.monitor.parar()
        self.nuvem.parar()

    # ------------------------------------------------------------ eventos do monitor

    def _ao_status(self, texto):
        anterior, self.status_monitor = self.status_monitor, texto
        if anterior != texto:
            self.ao_mudar()

    def _ao_parcial(self, parcial):
        self.parcial = parcial
        self.nuvem.ao_vivo(parcial)  # site na segunda tela (Realtime)

    def _ao_registrar(self, r):
        with self.trava:
            if r.resultado is None:
                # Vimos a tela pós-partida, mas não o resultado: a bandeja pergunta.
                self.ultimo_auto_id = None
                self.pendente = {"heroi": r.heroi, "mapa": r.mapa, "modo": r.modo, "placar": r.placar}
                self._extras_pendentes = r
            else:
                self.ultimo_auto_id = self.banco.registrar(
                    r.heroi, r.mapa, r.modo, r.resultado, origem="auto", placar=r.placar)
                self._salvar_extras(self.ultimo_auto_id, r)
        if r.resultado is None:
            self.notificar("Partida sem resultado",
                           f"{r.heroi} · {r.mapa}: não li o resultado. Clique no ícone do OW Tracker para escolher.")
        else:
            self.notificar(f"{r.resultado} registrada", f"{r.heroi} · {r.mapa} · {r.modo}")
            self.nuvem.acordar()
        self.ao_mudar()

    def _ao_placar_final(self, placar, times=None, estatisticas=None):
        with self.trava:
            if not self.ultimo_auto_id:
                return
            self.banco.atualizar_placar(self.ultimo_auto_id, placar)
            if times:  # Tab depois do fim: os números finais de todo mundo
                self.banco.salvar_jogadores(self.ultimo_auto_id, times)
            if estatisticas:  # idem para o painel do herói
                self.banco.salvar_estatisticas(self.ultimo_auto_id, estatisticas)
                self._estatisticas_conhecidas()
            self.banco.marcar_para_envio(self.ultimo_auto_id)
        self.nuvem.acordar()

    # ------------------------------------------------------------ ações (bandeja)

    def confirmar_pendente(self, resultado):
        """Grava a partida que acabou sem resultado lido (ou descarta, com None)."""
        with self.trava:
            p, self.pendente = self.pendente, None
            extras, self._extras_pendentes = self._extras_pendentes, None
            if p and resultado in dados.RESULTADOS:
                self.ultimo_auto_id = self.banco.registrar(
                    p["heroi"], p["mapa"], p["modo"], resultado, origem="auto", placar=p["placar"])
                if extras:
                    self._salvar_extras(self.ultimo_auto_id, extras)
        self.nuvem.acordar()
        self.ao_mudar()

    def descartar_andamento(self):
        self.monitor.descartar_partida()
        self.parcial = None

    def aplicar_correcao(self, id_partida, time_, posicao, heroi_id):
        """Herói corrigido no site: corrige aqui e ensina a biblioteca de
        retratos (da próxima vez, esse retrato/skin é reconhecido sozinho)."""
        if heroi_id and not catalogo.heroi(heroi_id):
            return
        biblioteca = self.monitor.biblioteca
        with self.trava:
            anterior = self.banco.definir_heroi_jogador(id_partida, time_, posicao, heroi_id)
            if anterior is None:
                return
            heroi_antigo, _, vetor, simbolos = anterior
            if heroi_antigo == heroi_id:
                return
            if heroi_antigo and vetor:
                biblioteca.esquecer(heroi_antigo, vetor)
            png = self.banco.retrato(id_partida, time_, posicao)
            if heroi_id and vetor and not (png and retratos.png_coberto(png)):
                # você corrigiu: vale mais que o que a biblioteca achava
                biblioteca.aprender(heroi_id, vetor, forcar=True)
            biblioteca.salvar()
            self.banco.definir_vantagens_jogador(id_partida, time_, posicao,
                                                 retratos.nomear_vantagens(heroi_id, simbolos))

    def _ao_perfil(self, perfil):
        """BattleTag da conta (página Conta do site) = nome usado nas legendas."""
        nome = (perfil.get("battletag") or "").split("#")[0].strip().upper()
        if nome and nome != self.monitor.config.get("nome_jogador"):
            log.info("nome no jogo vindo da conta: %s", nome)
            self.monitor.definir_nome(nome)

    def definir_diagnostico(self, ligado):
        self.monitor.config["diagnostico"] = bool(ligado)
        salvar_config(self.monitor.config)

    # ------------------------------------------------------------ apoio

    def _salvar_extras(self, id_partida, r):
        """Times, uso de habilidades e linha do tempo de heróis de um Registro."""
        if r.times:
            self.banco.salvar_jogadores(id_partida, r.times)
        if r.habilidades:
            self.banco.salvar_habilidades(id_partida, r.habilidades)
        if r.herois:
            self.banco.salvar_herois(id_partida, r.herois)
        if r.estatisticas:
            self.banco.salvar_estatisticas(id_partida, r.estatisticas)
            self._estatisticas_conhecidas()

    def _estatisticas_conhecidas(self):
        """Entrega ao detector o que o banco já conhece do painel de cada herói
        (chave -> tipo): ele confere o tipo e aceita na primeira leitura."""
        conhecidas = self.monitor.detector.estatisticas_conhecidas
        conhecidas.clear()
        for heroi_id, lista in self.banco.definicoes_estatisticas().items():
            conhecidas[heroi_id] = {e["chave"]: e["tipo"] for e in lista}


PASTA_CODIGO = Path(__file__).resolve().parent
ATUALIZACAO_ASSENTADA = 20  # s sem nenhum arquivo mudar antes de avisar


def codigo_mudou_desde(instante):
    """O app foi atualizado depois que abriu e a atualização já terminou?

    Conta o código Python e o catálogo (só são relidos ao reiniciar). Só avisa
    quando nada mudou nos últimos ATUALIZACAO_ASSENTADA segundos: reiniciar no
    meio de uma atualização aplicaria só parte dela."""
    arquivos = [*PASTA_CODIGO.glob("*.py"), *catalogo.PASTA.glob("*.json")]
    mais_recente = max(a.stat().st_mtime for a in arquivos)
    return mais_recente > instante + 1 and time.time() - mais_recente > ATUALIZACAO_ASSENTADA
