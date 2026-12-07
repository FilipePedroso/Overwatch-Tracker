"""Ponto de entrada do OW Tracker (capturador).

Roda em segundo plano: lê o jogo, guarda as partidas numa fila local e envia
para a sua conta na plataforma. Fica no ícone perto do relógio do Windows;
a interface é o site. Para encerrar: ícone → Sair.

    python -m owtracker               abre (e, sem conta conectada, a página de conectar)
    python -m owtracker --minimizado  só o segundo plano (iniciar com o Windows)
"""

import json
import logging
import os
import subprocess
import sys
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

from . import janelas, sistema
from .bandeja import Bandeja
from .banco import PASTA_DADOS
from .servico import Servico, codigo_mudou_desde
from .servidor import criar_servidor, rodar_em_segundo_plano

# Para desenvolvimento: OWTRACKER_PORTA muda a porta e OWTRACKER_SEM_MONITOR=1
# não lê o jogo (só conta, envio e bandeja).
PORTA = int(os.environ.get("OWTRACKER_PORTA", "47815"))
SEM_MONITOR = os.environ.get("OWTRACKER_SEM_MONITOR") == "1"
URL_LOCAL = f"http://127.0.0.1:{PORTA}/"
PASTA_CAPTURAS = Path(__file__).resolve().parent.parent / "capturas"

VK_O, VK_P = 0x4F, 0x50
ATALHOS = {  # nome: (modificadores, tecla)
    "abrir": (janelas.MOD_CONTROL | janelas.MOD_SHIFT, VK_O),   # Ctrl+Shift+O: abrir o site
    "print": (janelas.MOD_CONTROL | janelas.MOD_SHIFT, VK_P),   # Ctrl+Shift+P: print da tela
}

log = logging.getLogger("owtracker")


def ja_rodando():
    """Outra cópia do app já está no ar? (responde no /api/ping)"""
    try:
        with urllib.request.urlopen(URL_LOCAL + "api/ping", timeout=1) as resposta:
            return json.load(resposta).get("app") == "owtracker"
    except OSError:
        return False


def configurar_log():
    PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=PASTA_DADOS / "app.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if sys.stderr is None:  # pythonw não tem console: erros vão para o log
        sys.stderr = open(PASTA_DADOS / "app.log", "a", encoding="utf-8")


def status_curto(texto):
    texto = (texto or "").replace("Automático: ", "").strip().rstrip(".")
    if texto.lower().startswith("lendo o jogo"):
        return "Lendo o jogo"
    if "aguardando" in texto.lower():
        return "Aguardando o Overwatch"
    return texto[:60] or "Iniciando…"


def main():
    configurar_log()
    janelas.ativar_dpi_real()
    minimizado = "--minimizado" in sys.argv
    if ja_rodando():
        if not minimizado:  # abrir de novo pelo atalho: mostra o site (ou a página de conectar)
            webbrowser.open(URL_LOCAL + "conectar")
        return

    servico = Servico()
    nuvem = servico.nuvem
    servidor = criar_servidor(servico, PORTA)
    rodar_em_segundo_plano(servidor)

    def abrir_site():
        webbrowser.open(nuvem.site if (nuvem.conectada and nuvem.site) else URL_LOCAL + "conectar")

    def conectar():
        webbrowser.open(URL_LOCAL + "conectar")

    def alternar_iniciar():
        sistema.definir_iniciar_com_windows(not sistema.inicia_com_windows())

    def alternar_diagnostico():
        servico.definir_diagnostico(not servico.monitor.config.get("diagnostico"))

    def sair(reiniciar=False):
        servico.reiniciar = reiniciar
        servico.sair.set()

    def estado():
        with servico.trava:
            na_fila = servico.banco.quantas_para_enviar() if nuvem.conectada else 0
        p = servico.pendente
        return {
            "status": status_curto(servico.status_monitor) if not SEM_MONITOR else "Sem ler o jogo (teste)",
            "conta": nuvem.conta, "erro": nuvem.ultimo_erro, "na_fila": na_fila,
            "pendente": f"{p['heroi']} · {p['mapa']}" if p else None,
            "inicia_com_windows": sistema.inicia_com_windows(),
            "diagnostico": servico.monitor.config.get("diagnostico"),
            "atualizacao": codigo_mudou_desde(servico.inicio),
        }

    bandeja = Bandeja(estado, {
        "abrir_site": abrir_site, "conectar": conectar, "desconectar": nuvem.desconectar,
        "resultado": servico.confirmar_pendente, "iniciar_com_windows": alternar_iniciar,
        "diagnostico": alternar_diagnostico, "reiniciar": lambda: sair(True), "sair": sair,
        "ao_clicar_aviso": lambda: (bandeja._mostrar_menu() if servico.pendente else abrir_site()),
    })
    bandeja.iniciar()
    servico.notificar = bandeja.avisar
    servico.ao_mudar = bandeja.atualizar
    servico.iniciar(monitor=not SEM_MONITOR)

    def ao_atalho(nome):
        if nome == "abrir":
            abrir_site()
        elif nome == "print":
            PASTA_CAPTURAS.mkdir(exist_ok=True)
            arquivo = PASTA_CAPTURAS / f"{datetime.now():%Y-%m-%d_%H-%M-%S}.png"
            janelas.salvar_png(arquivo, *janelas.capturar_tela())

    atalhos = janelas.Atalhos(ao_atalho)
    for nome, (modificadores, tecla) in ATALHOS.items():
        atalhos.adicionar(nome, modificadores, tecla)
    atalhos.iniciar()

    log.info("no ar em %s (conta: %s)", URL_LOCAL, nuvem.conta or "não conectada")
    if not nuvem.conectada:
        bandeja.avisar("Conecte a sua conta", "As partidas ficam guardadas neste PC até você conectar a conta do site.")
        if not minimizado:
            conectar()
    elif not minimizado:
        bandeja.avisar("OW Tracker rodando", "Registrando as partidas. Clique no ícone para abrir o site.")

    try:
        while not servico.sair.wait(1):  # até "Sair" no ícone (ou Ctrl+C no terminal)
            pass
    except KeyboardInterrupt:
        pass
    atalhos.parar()
    servico.parar()
    bandeja.parar()
    if servico.monitor.is_alive():
        servico.monitor.join(timeout=10)  # deixa o monitor salvar o que aprendeu
    servidor.shutdown()
    servidor.server_close()  # libera a porta para a nova cópia
    if servico.reiniciar:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        executavel = pythonw if pythonw.exists() else Path(sys.executable)
        subprocess.Popen([str(executavel), "-m", "owtracker", "--minimizado"],
                         cwd=str(Path(__file__).resolve().parent.parent),
                         creationflags=subprocess.DETACHED_PROCESS)
