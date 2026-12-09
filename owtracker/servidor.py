"""Servidor local do capturador (só 127.0.0.1): a página para conectar a conta
da plataforma e o retorno do login com Discord.

    /conectar           página: Entrar com Discord ou e-mail e senha
    /conectar/discord   vai para o Discord (via Supabase, fluxo PKCE)
    /callback           volta do Discord com o código (?code=...&estado=...)
    /api/conectar       POST {email, senha}
    /api/janela         POST: mostra a janela da conta (a outra cópia do app, aberta pelo atalho)
    /api/ping           a outra cópia do app pergunta se já há uma rodando

A janela do app (janela.py) é o jeito normal de conectar; esta página fica para
o retorno do Discord e para quando a janela não está disponível.

Segurança:
- escuta apenas em 127.0.0.1 e confere o cabeçalho Host (evita "DNS rebinding");
- o POST exige o cabeçalho X-OWTracker e a mesma origem: uma página de outro
  site não consegue mandar o PC entrar numa conta dela;
- o retorno do Discord só vale com o "estado" que este app gerou, e o código
  só serve com o verificador PKCE que ficou só aqui.
"""

import html
import json
import logging
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .nuvem import ErroNuvem

log = logging.getLogger("owtracker.servidor")


def criar_servidor(servico, porta, abrir_janela=None):
    class Manipulador(_Manipulador):
        pass
    Manipulador.servico = servico
    Manipulador.porta = porta
    Manipulador.abrir_janela = staticmethod(abrir_janela or (lambda: None))
    Manipulador.hosts = {f"127.0.0.1:{porta}", f"localhost:{porta}"}
    return ThreadingHTTPServer(("127.0.0.1", porta), Manipulador)


def rodar_em_segundo_plano(servidor):
    threading.Thread(target=servidor.serve_forever, daemon=True, name="servidor").start()


class _Manipulador(BaseHTTPRequestHandler):
    servico = None
    porta = 0
    hosts = set()

    def log_message(self, formato, *args):  # sem poluir o console
        pass

    def _enviar(self, codigo, corpo, tipo="application/json", extra=None):
        corpo = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for nome, valor in (extra or {}).items():
            self.send_header(nome, valor)
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, dados, codigo=200):
        self._enviar(codigo, json.dumps(dados, ensure_ascii=False))

    def _pagina(self, conteudo, codigo=200):
        self._enviar(codigo, PAGINA.replace("{{conteudo}}", conteudo), "text/html; charset=utf-8")

    def _host_ok(self):
        if self.headers.get("Host") in self.hosts:
            return True
        self._json({"erro": "host não permitido"}, 403)
        return False

    @property
    def _nuvem(self):
        return self.servico.nuvem

    def do_GET(self):
        if not self._host_ok():
            return
        url = urllib.parse.urlsplit(self.path)
        consulta = dict(urllib.parse.parse_qsl(url.query))
        try:
            if url.path == "/api/ping":
                return self._json({"app": "owtracker"})
            if url.path in ("/", "/conectar"):
                return self._pagina(self._tela_conectar())
            if url.path == "/conectar/discord":
                retorno = f"http://127.0.0.1:{self.porta}/callback"
                return self._enviar(302, b"", "text/plain", {"Location": self._nuvem.iniciar_discord(retorno)})
            if url.path == "/callback":
                if "code" not in consulta:
                    erro = consulta.get("error_description") or "O login foi cancelado."
                    return self._pagina(self._tela_conectar(erro=erro), 400)
                self._nuvem.concluir_discord(consulta["code"], consulta.get("estado", ""))
                return self._pagina(self._tela_conectado())
            self._json({"erro": "não encontrado"}, 404)
        except ErroNuvem as erro:
            self._pagina(self._tela_conectar(erro=str(erro)), 400)
        except Exception:
            log.exception("erro em %s", url.path)
            self._pagina(self._tela_conectar(erro="Algo deu errado. Tente de novo."), 500)

    def do_POST(self):
        if not self._host_ok():
            return
        origem = self.headers.get("Origin")
        if self.headers.get("X-OWTracker") != "1" or (origem and origem not in {f"http://{h}" for h in self.hosts}):
            return self._json({"erro": "pedido não permitido"}, 403)
        if self.path == "/api/janela":
            self.abrir_janela()
            return self._json({"ok": True})
        if self.path != "/api/conectar":
            return self._json({"erro": "não encontrado"}, 404)
        try:
            tamanho = min(int(self.headers.get("Content-Length") or 0), 10_000)
            corpo = json.loads(self.rfile.read(tamanho) or b"{}")
            self._nuvem.entrar_com_senha(str(corpo.get("email", "")).strip(), str(corpo.get("senha", "")))
            self._json({"ok": True, "conta": self._nuvem.conta})
        except ErroNuvem as erro:
            self._json({"erro": str(erro)}, 400)
        except (ValueError, OSError):
            self._json({"erro": "Sem conexão com a plataforma. Verifique a internet."}, 502)

    # ------------------------------------------------------------ telas

    def _tela_conectar(self, erro=""):
        n = self._nuvem
        if not n.configurada:
            return "<h1>Plataforma não configurada</h1><p>Falta o arquivo owtracker/nuvem.json.</p>"
        aviso = f'<div class="aviso erro">{html.escape(erro)}</div>' if erro else ""
        if n.conectada and not erro:
            return self._tela_conectado()
        return f"""
          <h1>Conectar este PC</h1>
          <p class="explica">Entre com a mesma conta do site: as partidas registradas aqui vão para ela.</p>
          {aviso}
          <a class="botao discord" href="/conectar/discord">Entrar com Discord</a>
          <div class="ou"><span>ou com e-mail</span></div>
          <form id="form">
            <label>E-mail<input name="email" type="email" autocomplete="email" required></label>
            <label>Senha<input name="senha" type="password" autocomplete="current-password" required></label>
            <div class="aviso erro" id="erro" hidden></div>
            <button class="botao principal" type="submit">Conectar</button>
          </form>
          <script>
            document.getElementById("form").addEventListener("submit", async (e) => {{
              e.preventDefault();
              const dados = Object.fromEntries(new FormData(e.target).entries());
              const botao = e.target.querySelector("button"); botao.disabled = true;
              const r = await fetch("/api/conectar", {{ method: "POST",
                headers: {{ "Content-Type": "application/json", "X-OWTracker": "1" }}, body: JSON.stringify(dados) }});
              const resposta = await r.json();
              if (r.ok) location.href = "/conectar";
              else {{ const c = document.getElementById("erro"); c.textContent = resposta.erro; c.hidden = false; botao.disabled = false; }}
            }});
          </script>"""

    def _tela_conectado(self):
        n = self._nuvem
        site = f'<a class="botao principal" href="{html.escape(n.site)}">Abrir o site</a>' if n.site else ""
        return f"""
          <h1>PC conectado</h1>
          <div class="aviso ok">Conectado como <b>{html.escape(n.conta or "")}</b>. As partidas deste PC vão para a sua conta.</div>
          <p class="explica">Pode fechar esta aba e voltar ao OW Tracker: ele continua no ícone perto do relógio do Windows.</p>
          {site}"""


PAGINA = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>OW Tracker · Conectar</title>
<style>
  :root { --fundo:#0b0f17; --painel:#131a26; --painel-2:#182133; --borda:#222c40; --texto:#e8ecf3; --texto-2:#8e9ab0;
          --laranja:#f99e1a; --vitoria:#35d08a; --derrota:#f0505a; }
  * { box-sizing:border-box; margin:0; }
  body { background:var(--fundo); color:var(--texto); font:14px/1.45 system-ui, sans-serif; min-height:100vh;
         display:flex; flex-direction:column; align-items:center; justify-content:center; gap:16px; padding:24px; }
  .marca { font:italic 700 22px system-ui; letter-spacing:.03em; } .marca span { color:var(--laranja); }
  .cartao { width:min(400px,100%); background:var(--painel); border:1px solid var(--borda); border-radius:12px;
            padding:26px; display:flex; flex-direction:column; gap:14px; }
  h1 { font-size:26px; font-style:italic; text-transform:uppercase; }
  .explica { color:var(--texto-2); font-size:13px; }
  form { display:flex; flex-direction:column; gap:12px; }
  label { display:flex; flex-direction:column; gap:6px; color:var(--texto-2); font-size:12px; text-transform:uppercase;
          letter-spacing:.06em; font-weight:600; }
  input { background:var(--painel-2); border:1px solid var(--borda); border-radius:8px; padding:10px 12px;
          color:var(--texto); font:inherit; text-transform:none; letter-spacing:0; }
  input:focus { outline:none; border-color:var(--laranja); }
  .botao { display:flex; justify-content:center; padding:11px; border-radius:8px; font-weight:600; text-decoration:none;
           border:1px solid var(--borda); background:var(--painel-2); color:var(--texto); cursor:pointer; font-size:14px; }
  .botao.principal { background:var(--laranja); border-color:var(--laranja); color:#14100a; }
  .botao.discord { background:#5865f2; border-color:#5865f2; color:#fff; }
  .botao:disabled { opacity:.6; }
  .ou { display:flex; align-items:center; gap:10px; color:var(--texto-2); font-size:12px; }
  .ou::before, .ou::after { content:""; flex:1; height:1px; background:var(--borda); }
  .aviso { font-size:13px; padding:10px 12px; border-radius:8px; }
  .aviso.erro { background:rgba(240,80,90,.1); border:1px solid rgba(240,80,90,.4); }
  .aviso.ok { background:rgba(53,208,138,.1); border:1px solid rgba(53,208,138,.4); }
  [hidden] { display:none; }
</style></head>
<body><div class="marca">OW <span>TRACKER</span></div><main class="cartao">{{conteudo}}</main></body></html>"""
