"""Janela do capturador, pequena: sem conta, conectar este PC à plataforma
(Discord ou e-mail e senha); conectado, o painel do app (o que ele está
fazendo, partidas aguardando envio, resultado que não foi lido, abrir o site,
iniciar com o Windows, desconectar e sair). Abre com um clique no ícone da
bandeja e ao abrir o app pelo atalho.

Feita com CustomTkinter, no tema escuro e nas cores do site. Roda na thread
principal do app, que fora isso só espera o "Sair" (o tkinter quer uma thread
só): abrir() pode ser chamado de qualquer thread (menu da bandeja, outra cópia
do app aberta pelo atalho) e só deixa um pedido na fila. A janela é criada no
primeiro pedido e, ao fechar, só se esconde.

O Discord continua no navegador, onde a pessoa já está logada: a janela abre
/conectar/discord do servidor local (PKCE, ver servidor.py) e muda sozinha
quando a conta aparece. Sem a CustomTkinter instalada, abrir() abre a página
de conectar no navegador, como antes.
"""

import logging
import queue
import threading
import time
import tkinter
import webbrowser

from .bandeja import ARQUIVO_ICONE, _carregar_icone
from .nuvem import ErroNuvem

try:
    import customtkinter as ctk
except ImportError:  # dependência do visual: sem ela, a página no navegador
    ctk = None

log = logging.getLogger("owtracker.janela")

COR = {
    "fundo": "#0b0f17", "painel": "#131a26", "painel_2": "#182133", "painel_3": "#1e2840",
    "borda": "#222c40", "texto": "#e8ecf3", "texto_2": "#8e9ab0", "texto_3": "#5d6a82",
    "laranja": "#f99e1a", "laranja_2": "#ffb547", "escuro": "#14100a",
    "discord": "#5865f2", "discord_2": "#4752c4",
    # avisos: a cor a 10% sobre o painel, borda a 40% (como no site)
    "erro_fundo": "#291f2b", "erro_borda": "#6b303b", "ok_fundo": "#162c30", "ok_borda": "#21634e",
    "derrota": "#f0505a", "vitoria": "#35d08a",
}
LARGURA = 380             # do cartão, em pixels a 100% de escala
ESPERA_DISCORD = 600      # s: o código do login com Discord vale 10 min (nuvem.concluir_discord)
VIGIA_MS = 200
PAINEL_MS = 1000          # o painel relê o estado do app (status, fila...) a cada segundo
ITALICO = " "             # a última letra em itálico passa da caixa do texto: um espaço evita o corte


class JanelaConta:
    def __init__(self, nuvem, url_local, sair, estado=None, acoes=None):
        self.nuvem = nuvem
        self.url_local = url_local
        self.sair = sair                  # threading.Event do app
        self.estado = estado or dict      # () -> o mesmo dict que a bandeja mostra (app.estado)
        self.acoes = acoes or {}          # as ações da bandeja: abrir_site, resultado, sair...
        self._mostrado = None             # estado desenhado no painel
        self._lido_em = 0.0
        self._pedidos = queue.Queue()     # "abrir", de qualquer thread
        self._respostas = queue.Queue()   # (tipo, erro) das tarefas de rede
        self.raiz = None
        self._tela = None
        self._discord_ate = 0.0           # esperando o Discord no navegador até este instante
        self._erro = ""
        self._ocupado = False             # entrando/desconectando: botões travados
        self._confirmar_ate = 0.0         # "Desconectar" pede um segundo clique até aqui
        self._escala = 1.0                # escala do Windows (125%, 150%...)
        self._email_digitado = ""

    @property
    def disponivel(self):
        return ctk is not None

    # ------------------------------------------------------------ outras threads

    def abrir(self):
        """Mostra a janela (seguro de qualquer thread)."""
        if not self.disponivel:
            webbrowser.open(self.url_local + "conectar")
            return
        self._pedidos.put("abrir")

    # ------------------------------------------------------------ thread principal

    def rodar(self):
        """Fica na thread principal até o "Sair", mostrando a janela quando pedirem."""
        while not self.sair.is_set():
            try:
                self._pedidos.get(timeout=1)
            except queue.Empty:
                continue
            try:
                self._criar()
            except Exception:  # sem janela (Tk quebrado?): a página no navegador
                log.exception("não foi possível abrir a janela da conta")
                webbrowser.open(self.url_local + "conectar")
                continue
            # depois do mainloop começar: a CustomTkinter esconde a janela ao pintar a barra de título
            self.raiz.after(20, self._mostrar)
            self.raiz.after(VIGIA_MS, self._vigiar)
            self.raiz.mainloop()  # até o "Sair" (fechar a janela só a esconde)
            break
        if self.raiz is not None:
            try:
                self.raiz.destroy()
            except Exception:
                pass

    def _criar(self):
        ctk.set_appearance_mode("dark")
        r = self.raiz = ctk.CTk(fg_color=COR["fundo"])
        r.withdraw()
        r.title("OW Tracker")
        r.resizable(False, False)
        try:
            _carregar_icone()  # garante o arquivo (o mesmo ícone da bandeja)
            r.iconbitmap(str(ARQUIVO_ICONE))
        except Exception:
            pass
        r.protocol("WM_DELETE_WINDOW", r.withdraw)
        r.bind("<Escape>", lambda _: r.withdraw())

        self.f_titulo = ctk.CTkFont("Bahnschrift SemiBold Condensed", 27, slant="italic")
        self.f_marca = ctk.CTkFont("Bahnschrift SemiBold Condensed", 21, slant="italic")
        self.f_texto = ctk.CTkFont("Segoe UI", 13)
        self.f_negrito = ctk.CTkFont("Segoe UI Semibold", 13)
        self.f_rotulo = ctk.CTkFont("Segoe UI Semibold", 11)
        self.f_pequeno = ctk.CTkFont("Segoe UI", 12)

        topo = ctk.CTkFrame(r, fg_color="transparent")
        topo.pack(padx=24, pady=(22, 12))
        self._escala = ctk.ScalingTracker.get_widget_scaling(r)
        lado = round(26 * self._escala)
        logo = ctk.CTkCanvas(topo, width=lado, height=lado, bg=COR["fundo"], highlightthickness=0)
        _desenhar_logo(logo, lado)
        logo.pack(side="left", padx=(0, 9))
        ctk.CTkLabel(topo, text="OW" + ITALICO, font=self.f_marca, text_color=COR["texto"]).pack(side="left")
        ctk.CTkLabel(topo, text="TRACKER" + ITALICO, font=self.f_marca, text_color=COR["laranja"]).pack(side="left")

        self.cartao = ctk.CTkFrame(r, width=LARGURA, fg_color=COR["painel"], corner_radius=12,
                                   border_width=1, border_color=COR["borda"])
        self.cartao.pack(padx=24, pady=(0, 24))
        self._desenhar(self._tela_certa())

    # ------------------------------------------------------------ laço da janela

    def _vigiar(self):
        if self.sair.is_set():
            self.raiz.quit()
            return
        try:
            while True:
                self._pedidos.get_nowait()
                self._mostrar()
        except queue.Empty:
            pass
        respondeu = False
        try:
            while True:
                _, erro = self._respostas.get_nowait()
                self._ocupado, self._erro, respondeu = False, erro or "", True
        except queue.Empty:
            pass
        tela = self._tela_certa()
        if tela == self._tela == "conectado" and self.raiz.state() == "normal" \
                and time.monotonic() - self._lido_em >= PAINEL_MS / 1000:
            respondeu = respondeu or self._ler_estado() != self._mostrado  # algo mudou no app
        if tela != self._tela or respondeu:  # troca de tela, ou mostra o erro / destrava os botões
            veio_do_discord = self._tela == "discord"
            self._desenhar(tela)
            if tela == "conectado" and veio_do_discord:
                self._mostrar()  # voltou do navegador: traz a janela para a frente
        self.raiz.after(VIGIA_MS, self._vigiar)

    def _tela_certa(self):
        n = self.nuvem
        if not n.configurada:
            return "sem_plataforma"
        if n.conectada:
            self._discord_ate, self._erro = 0.0, ""  # erro de uma tentativa anterior não vale mais
            return "conectado"
        if time.time() < self._discord_ate:
            return "discord"
        if self._discord_ate:
            self._discord_ate = 0.0
            self._erro = "O tempo para entrar com o Discord acabou. Tente de novo."
        return "conectar"

    def _mostrar(self):
        self._lido_em = 0.0  # o painel relê o estado do app ao aparecer
        r = self.raiz
        if r.state() == "withdrawn":
            r.update_idletasks()
            r.eval(f"tk::PlaceWindow {r._w} center")
        r.deiconify()
        r.lift()
        r.attributes("-topmost", True)  # o Windows não deixa roubar o foco: fica por cima um instante
        r.after(300, lambda: r.attributes("-topmost", False))
        r.focus_force()
        if self._tela == "conectar":
            r.after(50, lambda: (self._senha if self._email_digitado else self._email).focus_set())

    # ------------------------------------------------------------ telas

    def _desenhar(self, tela):
        for filho in self.cartao.winfo_children():
            filho.destroy()
        self._tela = tela
        corpo = ctk.CTkFrame(self.cartao, width=LARGURA, fg_color="transparent")
        corpo.pack(padx=26, pady=24, fill="x")
        corpo.columnconfigure(0, weight=1, minsize=round((LARGURA - 52) * self._escala))
        getattr(self, f"_tela_{tela}")(corpo)

    def _linha(self, corpo, widget, espaco=(0, 12)):
        widget.grid(row=len(corpo.grid_slaves()), column=0, sticky="ew", pady=espaco)
        return widget

    def _titulo(self, corpo, texto):
        self._linha(corpo, ctk.CTkLabel(corpo, text=texto.upper() + ITALICO, font=self.f_titulo, text_color=COR["texto"],
                                        anchor="w"), (0, 6))

    def _explica(self, corpo, texto, espaco=(0, 14)):
        self._linha(corpo, ctk.CTkLabel(corpo, text=texto, font=self.f_texto, text_color=COR["texto_2"],
                                        anchor="w", justify="left", wraplength=LARGURA - 52), espaco)

    def _aviso(self, corpo, texto, tipo="erro", negrito=None):
        caixa = ctk.CTkFrame(corpo, fg_color=COR[f"{tipo}_fundo"], border_width=1, border_color=COR[f"{tipo}_borda"],
                             corner_radius=8)
        ctk.CTkLabel(caixa, text=texto, font=self.f_texto, text_color=COR["texto"], anchor="w", justify="left",
                     wraplength=LARGURA - 80).pack(padx=12, pady=9, fill="x")
        self._linha(corpo, caixa)

    def _botao(self, corpo, texto, comando, estilo="principal", espaco=(0, 12)):
        cores = {
            "principal": dict(fg_color=COR["laranja"], hover_color=COR["laranja_2"], text_color=COR["escuro"]),
            "discord": dict(fg_color=COR["discord"], hover_color=COR["discord_2"], text_color="#ffffff"),
            "neutro": dict(fg_color=COR["painel_2"], hover_color=COR["painel_3"], text_color=COR["texto"],
                           border_width=1, border_color=COR["borda"]),
        }[estilo]
        return self._linha(corpo, ctk.CTkButton(corpo, text=texto, command=comando, height=40, corner_radius=8,
                                                font=self.f_negrito, **cores), espaco)

    def _link(self, corpo, texto, comando, cor="texto_2"):
        link = ctk.CTkLabel(corpo, text=texto, font=self.f_pequeno, text_color=COR[cor], cursor="hand2")
        link.bind("<Button-1>", lambda _: comando())
        link.bind("<Enter>", lambda _: link.configure(text_color=COR["texto"]))
        link.bind("<Leave>", lambda _: link.configure(text_color=COR[cor]))
        self._linha(corpo, link, (0, 0))
        return link

    def _campo(self, corpo, rotulo, **opcoes):
        self._linha(corpo, ctk.CTkLabel(corpo, text=rotulo.upper(), font=self.f_rotulo, text_color=COR["texto_2"],
                                        anchor="w"), (0, 4))
        return self._linha(corpo, ctk.CTkEntry(corpo, height=40, corner_radius=8, font=self.f_texto,
                                               fg_color=COR["painel_2"], border_color=COR["borda"],
                                               text_color=COR["texto"], **opcoes))

    def _tela_sem_plataforma(self, corpo):
        self._titulo(corpo, "Plataforma não configurada")
        self._explica(corpo, "Falta o arquivo owtracker/nuvem.json. As partidas continuam guardadas neste PC.",
                      (0, 0))

    def _tela_conectar(self, corpo):
        self._titulo(corpo, "Conectar este PC")
        self._explica(corpo, "Entre com a mesma conta do site: as partidas registradas aqui vão para ela.")
        if self._erro:
            self._aviso(corpo, self._erro)
        self._botao(corpo, "Entrar com Discord", self._discord, "discord", (0, 14))

        ou = ctk.CTkFrame(corpo, fg_color="transparent")
        ou.columnconfigure((0, 2), weight=1)
        for coluna in (0, 2):
            tkinter.Frame(ou, height=1, bg=COR["borda"]).grid(row=0, column=coluna, sticky="ew")  # linha fina
        ctk.CTkLabel(ou, text="ou com e-mail", font=self.f_pequeno, text_color=COR["texto_2"]).grid(
            row=0, column=1, padx=10)
        self._linha(corpo, ou, (0, 10))

        self._email = self._campo(corpo, "E-mail", placeholder_text="voce@exemplo.com")
        self._senha = self._campo(corpo, "Senha", show="•")
        if self._email_digitado:  # a tela é redesenhada a cada erro: o e-mail fica
            self._email.insert(0, self._email_digitado)
        if self.raiz.state() == "normal":
            (self._senha if self._email_digitado else self._email).focus_set()
        for campo in (self._email, self._senha):
            campo.bind("<Return>", lambda _: self._entrar())
        self._entrar_botao = self._botao(corpo, "Conectando…" if self._ocupado else "Conectar", self._entrar,
                                         espaco=(4, 14))
        if self._ocupado:
            self._entrar_botao.configure(state="disabled")
        if self.nuvem.site:
            self._link(corpo, "Não tem conta? Crie no site", lambda: webbrowser.open(self.nuvem.site))

    def _tela_discord(self, corpo):
        self._titulo(corpo, "Continue no navegador")
        self._explica(corpo, "Abrimos o Discord no seu navegador. Autorize o OW Tracker lá: esta janela "
                             "atualiza sozinha quando a conta conectar.")
        barra = ctk.CTkProgressBar(corpo, mode="indeterminate", height=6, corner_radius=3,
                                   progress_color=COR["laranja"], fg_color=COR["painel_2"])
        self._linha(corpo, barra, (2, 18))
        barra.start()
        self._botao(corpo, "Abrir o navegador de novo", self._abrir_discord, "neutro", (0, 12))
        self._link(corpo, "Voltar", self._voltar)

    def _ler_estado(self):
        self._lido_em = time.monotonic()
        try:
            return self.estado()
        except Exception:
            log.exception("erro ao ler o estado do app")
            return {}

    def _tela_conectado(self, corpo):
        """O painel do app."""
        e = self._mostrado = self._ler_estado()
        status = e.get("status") or "OW Tracker"
        cor = ("vitoria" if status.lower().startswith("lendo") else
               "texto_3" if "aguardando" in status.lower() else "laranja")
        linha = ctk.CTkFrame(corpo, fg_color="transparent")
        ponto = ctk.CTkFrame(linha, width=10, height=10, corner_radius=5, fg_color=COR[cor])
        ponto.pack(side="left", padx=(1, 10), pady=(4, 0))
        ctk.CTkLabel(linha, text=status.upper() + ITALICO, font=self.f_titulo, text_color=COR["texto"],
                     anchor="w").pack(side="left")
        self._linha(corpo, linha, (0, 2))
        envio = (f"{e['na_fila']} partida{'s' if e['na_fila'] > 1 else ''} aguardando envio" if e.get("na_fila")
                 else "Tudo enviado")
        self._explica(corpo, f"Conta {self.nuvem.conta} · {envio}")
        if e.get("erro"):
            self._aviso(corpo, e["erro"])

        if e.get("pendente"):  # partida que acabou sem o resultado lido
            caixa = ctk.CTkFrame(corpo, fg_color=COR["painel_2"], border_width=1, border_color=COR["laranja"],
                                 corner_radius=8)
            ctk.CTkLabel(caixa, text=f"Não li o resultado: {e['pendente']}", font=self.f_negrito,
                         text_color=COR["texto"], anchor="w", wraplength=LARGURA - 80).pack(
                padx=12, pady=(10, 8), fill="x")
            botoes = ctk.CTkFrame(caixa, fg_color="transparent")
            botoes.pack(padx=12, pady=(0, 6), fill="x")
            for i, (resultado, cor_botao) in enumerate((("Vitória", COR["vitoria"]), ("Derrota", COR["derrota"]),
                                                        ("Empate", COR["painel_3"]))):
                botoes.columnconfigure(i, weight=1, uniform="resultado")
                ctk.CTkButton(botoes, text=resultado, width=1, height=32, corner_radius=6, font=self.f_negrito,
                              fg_color=cor_botao, hover_color=cor_botao, text_color=COR["escuro"] if i < 2 else COR["texto"],
                              command=lambda r=resultado: self._acao("resultado", r)).grid(
                    row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
            descartar = ctk.CTkLabel(caixa, text="Descartar a partida", font=self.f_pequeno,
                                     text_color=COR["texto_2"], cursor="hand2")
            descartar.bind("<Button-1>", lambda _: self._acao("resultado", None))
            descartar.pack(pady=(0, 8))
            self._linha(corpo, caixa, (0, 14))

        if self.nuvem.site:
            self._botao(corpo, "Abrir o site", lambda: webbrowser.open(self.nuvem.site))
        if e.get("atualizacao"):
            self._botao(corpo, "Reiniciar para atualizar", lambda: self._acao("reiniciar"), "neutro")
        if "inicia_com_windows" in e:
            chave = ctk.CTkSwitch(corpo, text="Iniciar com o Windows", font=self.f_texto, text_color=COR["texto_2"],
                                  progress_color=COR["laranja"], button_color=COR["texto"],
                                  button_hover_color="#ffffff", fg_color=COR["painel_3"],
                                  command=lambda: self._acao("iniciar_com_windows"))
            if e["inicia_com_windows"]:
                chave.select()
            self._linha(corpo, chave, (2, 14))

        rodape = ctk.CTkFrame(corpo, fg_color="transparent")
        confirmando = time.time() < self._confirmar_ate
        self._sair_link = ctk.CTkLabel(rodape, font=self.f_pequeno, text_color=COR["derrota"], cursor="hand2",
                                       text="Desconectando…" if self._ocupado else
                                       "Clique de novo para desconectar" if confirmando else "Desconectar este PC")
        self._sair_link.bind("<Button-1>", lambda _: self._desconectar())
        self._sair_link.pack(side="left")
        if "sair" in self.acoes:
            fechar = ctk.CTkLabel(rodape, text="Sair do OW Tracker", font=self.f_pequeno, text_color=COR["texto_2"],
                                  cursor="hand2")
            fechar.bind("<Button-1>", lambda _: self._acao("sair"))
            fechar.pack(side="right")
        self._linha(corpo, rodape, (0, 0))

    def _acao(self, nome, *args):
        """Uma ação da bandeja (gravar o resultado, iniciar com o Windows...), fora da thread da janela."""
        acao = self.acoes.get(nome)
        if acao:
            def rodar():
                try:
                    acao(*args)
                except Exception:
                    log.exception("erro na ação %s", nome)
                self._lido_em = 0.0  # relê o painel já
            threading.Thread(target=rodar, daemon=True, name=f"janela-{nome}").start()

    # ------------------------------------------------------------ ações

    def _discord(self):
        self._erro = ""
        self._abrir_discord()
        self._discord_ate = time.time() + ESPERA_DISCORD
        self._desenhar("discord")

    def _abrir_discord(self):
        webbrowser.open(self.url_local + "conectar/discord")

    def _voltar(self):
        self._discord_ate = 0.0
        self._desenhar("conectar")

    def _entrar(self):
        if self._ocupado:
            return
        email, senha = self._email.get().strip(), self._senha.get()
        self._email_digitado = email
        if not email or not senha:
            self._erro = "Preencha o e-mail e a senha."
            return self._desenhar("conectar")
        self._ocupado = True
        self._entrar_botao.configure(state="disabled", text="Conectando…")
        self._em_segundo_plano("senha", lambda: self.nuvem.entrar_com_senha(email, senha))

    def _desconectar(self):
        if self._ocupado:
            return
        if time.time() > self._confirmar_ate:  # um clique só pede confirmação
            self._confirmar_ate = time.time() + 4
            self._sair_link.configure(text="Clique de novo para desconectar")
            self.raiz.after(4000, self._desfazer_confirmacao)
            return
        self._ocupado = True
        self._sair_link.configure(text="Desconectando…")
        self._em_segundo_plano("sair", self.nuvem.desconectar)

    def _desfazer_confirmacao(self):
        if self._tela == "conectado" and not self._ocupado and time.time() > self._confirmar_ate:
            self._sair_link.configure(text="Desconectar este PC")

    def _em_segundo_plano(self, tipo, tarefa):
        """Rede fora da thread da janela; a resposta volta pela fila (ver _vigiar)."""
        def rodar():
            erro = None
            try:
                tarefa()
            except ErroNuvem as e:
                erro = str(e)
            except (ValueError, OSError):
                erro = "Sem conexão com a plataforma. Verifique a internet."
            except Exception:
                log.exception("erro na janela da conta (%s)", tipo)
                erro = "Algo deu errado. Tente de novo."
            self._respostas.put((tipo, erro))
        threading.Thread(target=rodar, daemon=True, name=f"janela-{tipo}").start()


def _desenhar_logo(tela, lado):
    """O ícone da bandeja (círculo laranja, anel e ponto escuros), em vetor."""
    c, r = lado / 2, lado / 2 - 0.5
    tela.create_oval(c - r, c - r, c + r, c + r, fill=COR["laranja"], outline="")
    for raio, cor in ((0.40, COR["fundo"]), (0.30, COR["laranja"]), (0.16, COR["fundo"])):
        tela.create_oval(c - raio * lado, c - raio * lado, c + raio * lado, c + raio * lado, fill=cor, outline="")
