"""Ligação do capturador com a plataforma (Supabase): conta, envio das partidas
e as correções feitas no site.

- Conta: login próprio do capturador (uma sessão só dele, separada da do
  navegador). Discord pelo fluxo PKCE com retorno em http://127.0.0.1:<porta>/callback
  (o servidor local, ver servidor.py), ou e-mail e senha. A sessão fica em
  dados/sessao.bin, protegida pelo Windows (DPAPI: só este usuário do Windows lê).
- Envio: a cada poucos segundos, as partidas com enviada_em vazio (banco.py)
  vão por enviar_partida(); retratos de jogadores não identificados vão para o
  Storage. Sem internet, ficam na fila.
- Correções: heróis corrigidos no site voltam para cá e ensinam a biblioteca
  de retratos (ver Servico.aplicar_correcao).
- Ao vivo: a partida em andamento (a cada Tab) vai por atualizar_ao_vivo() e o
  site recebe pelo Realtime. No máximo uma vez a cada AO_VIVO_MINIMO segundos,
  e de novo a cada AO_VIVO_PULSO enquanto durar (o site sabe que ainda vale).

Só usa a biblioteca padrão (urllib). Endereço e chave pública do projeto em
owtracker/nuvem.json (gerado por ferramentas/gerar_site.py).
"""

import base64
import ctypes
import hashlib
import json
import logging
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

from .banco import PASTA_DADOS

log = logging.getLogger("owtracker.nuvem")

ARQUIVO_CONFIG = Path(__file__).resolve().parent / "nuvem.json"
ARQUIVO_SESSAO = PASTA_DADOS / "sessao.bin"
ARQUIVO_ESTADO = PASTA_DADOS / "nuvem.json"  # última correção puxada etc.
INTERVALO = 15  # s entre ciclos de envio
AO_VIVO_MINIMO = 2.0   # s entre envios da partida em andamento
AO_VIVO_PULSO = 60.0   # s: reenvia a partida em andamento mesmo sem mudança


class ErroNuvem(Exception):
    """Erro com mensagem para mostrar ao usuário."""


def configuracao():
    try:
        return json.loads(ARQUIVO_CONFIG.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- DPAPI (sessão protegida)

class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.LocalFree.argtypes = [ctypes.c_void_p]


def _dpapi(dados, proteger):
    entrada = _BLOB(len(dados), ctypes.cast(ctypes.create_string_buffer(dados, len(dados)),
                                            ctypes.POINTER(ctypes.c_char)))
    saida = _BLOB()
    funcao = _crypt32.CryptProtectData if proteger else _crypt32.CryptUnprotectData
    ok = funcao(ctypes.byref(entrada), None, None, None, None, 0x1, ctypes.byref(saida))  # UI_FORBIDDEN
    if not ok:
        raise OSError(ctypes.get_last_error(), "DPAPI")
    try:
        return ctypes.string_at(saida.pbData, saida.cbData)
    finally:
        _kernel32.LocalFree(ctypes.cast(saida.pbData, ctypes.c_void_p))


def _ler_sessao():
    try:
        return json.loads(_dpapi(ARQUIVO_SESSAO.read_bytes(), False))
    except (OSError, ValueError):
        return None


def _salvar_sessao(sessao):
    PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    if sessao is None:
        ARQUIVO_SESSAO.unlink(missing_ok=True)
    else:
        ARQUIVO_SESSAO.write_bytes(_dpapi(json.dumps(sessao).encode("utf-8"), True))


# ---------------------------------------------------------------- HTTP

def _pedir(metodo, url, corpo=None, cabecalhos=None, bruto=False, tempo=20):
    """(status, resposta) — resposta em JSON (ou bytes com bruto=True)."""
    dados = corpo if isinstance(corpo, (bytes, type(None))) else json.dumps(corpo).encode("utf-8")
    pedido = urllib.request.Request(url, data=dados, method=metodo, headers=cabecalhos or {})
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as r:
            texto = r.read()
            return r.status, (texto if bruto else (json.loads(texto) if texto else None))
    except urllib.error.HTTPError as e:
        texto = e.read()
        try:
            return e.code, json.loads(texto)
        except ValueError:
            return e.code, {"message": texto.decode("utf-8", "replace")}


def _mensagem(resposta):
    if isinstance(resposta, dict):
        for campo in ("msg", "message", "error_description", "error"):
            if resposta.get(campo):
                return str(resposta[campo])
    return "erro desconhecido"


TRADUCOES = {
    "Invalid login credentials": "E-mail ou senha incorretos.",
    "Email not confirmed": "Confirme o seu e-mail antes de conectar.",
}


class Nuvem:
    def __init__(self, banco, trava, aplicar_correcao=None, ao_mudar=None, ao_perfil=None):
        self.banco, self.trava = banco, trava
        self.aplicar_correcao = aplicar_correcao  # (id_local, time, posicao, heroi_id, heroi_anterior)
        self.ao_mudar = ao_mudar or (lambda: None)  # estado mudou (ícone da bandeja)
        self.ao_perfil = ao_perfil or (lambda perfil: None)
        cfg = configuracao()
        self.url, self.chave, self.site = cfg.get("url", ""), cfg.get("chave", ""), cfg.get("site", "")
        self.sessao = _ler_sessao()
        self.ultimo_erro = None
        self.ultimo_envio = None
        self._login = {}  # estado -> verificador (Discord/PKCE em andamento)
        self._acordar = threading.Event()
        self._sair = threading.Event()
        self._thread = None
        self._trava_sessao = threading.Lock()
        self._conferiu_existentes = False
        self._sincronizar_ja = True
        self._ao_vivo = None            # partida em andamento (dict) ou None
        self._ao_vivo_novo = False      # mudou desde o último envio
        self._ao_vivo_no_ar = False     # a plataforma tem uma partida em andamento nossa
        self._ao_vivo_enviado_em = float("-inf")

    # ------------------------------------------------------------ estado

    @property
    def configurada(self):
        return bool(self.url and self.chave)

    @property
    def conectada(self):
        return bool(self.sessao)

    @property
    def conta(self):
        """Nome para mostrar: apelido, senão e-mail."""
        if not self.sessao:
            return None
        return self.sessao.get("apelido") or self.sessao.get("email") or "conta conectada"

    def _cabecalhos(self, token=None, extra=None):
        c = {"apikey": self.chave, "Content-Type": "application/json"}
        if token:
            c["Authorization"] = f"Bearer {token}"
        return {**c, **(extra or {})}

    # ------------------------------------------------------------ login

    def iniciar_discord(self, retorno):
        """URL para abrir no navegador; o Supabase volta em retorno?code=...&estado=..."""
        verificador = secrets.token_urlsafe(48)
        estado = secrets.token_urlsafe(16)
        desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
        self._login = {estado: (verificador, time.time())}
        params = {"provider": "discord", "redirect_to": f"{retorno}?estado={estado}",
                  "code_challenge": desafio, "code_challenge_method": "s256"}
        return f"{self.url}/auth/v1/authorize?{urllib.parse.urlencode(params)}"

    def concluir_discord(self, codigo, estado):
        verificador, quando = self._login.pop(estado, (None, 0))
        if not verificador or time.time() - quando > 600:
            raise ErroNuvem("Este link de conexão expirou. Tente de novo pelo ícone do OW Tracker.")
        status, r = _pedir("POST", f"{self.url}/auth/v1/token?grant_type=pkce",
                           {"auth_code": codigo, "code_verifier": verificador}, self._cabecalhos())
        if status != 200:
            raise ErroNuvem(f"Não foi possível conectar: {_mensagem(r)}")
        self._guardar(r)

    def entrar_com_senha(self, email, senha):
        status, r = _pedir("POST", f"{self.url}/auth/v1/token?grant_type=password",
                           {"email": email, "password": senha}, self._cabecalhos())
        if status != 200:
            msg = _mensagem(r)
            raise ErroNuvem(TRADUCOES.get(msg, f"Não foi possível conectar: {msg}"))
        self._guardar(r)

    def _guardar(self, r):
        usuario = r.get("user") or {}
        sessao = {"access_token": r["access_token"], "refresh_token": r["refresh_token"],
                  "expira": time.time() + int(r.get("expires_in", 3600)),
                  "usuario": usuario.get("id"), "email": usuario.get("email"),
                  "apelido": (self.sessao or {}).get("apelido") if (self.sessao or {}).get("usuario") == usuario.get("id") else None}
        with self._trava_sessao:
            self.sessao = sessao
            _salvar_sessao(sessao)
        self.ultimo_erro = None
        self._conferiu_existentes = False
        log.info("conta conectada: %s", sessao["email"])
        self.ao_mudar()
        self.acordar()

    def desconectar(self):
        with self._trava_sessao:
            sessao, self.sessao = self.sessao, None
            _salvar_sessao(None)
        if sessao:
            try:  # encerra a sessão do capturador no servidor (as do navegador continuam)
                _pedir("POST", f"{self.url}/auth/v1/logout?scope=local", None,
                       self._cabecalhos(sessao["access_token"]), tempo=5)
            except OSError:
                pass
        self.ao_mudar()

    def _token(self):
        """Access token válido (renova pelo refresh token quando está para vencer)."""
        with self._trava_sessao:
            s = self.sessao
            if not s:
                raise ErroNuvem("Conta não conectada.")
            if s["expira"] - time.time() > 60:
                return s["access_token"]
            status, r = _pedir("POST", f"{self.url}/auth/v1/token?grant_type=refresh_token",
                               {"refresh_token": s["refresh_token"]}, self._cabecalhos())
            if status in (400, 401, 403):
                # sessão revogada (desconectado no site, senha trocada...): pede para conectar de novo
                self.sessao = None
                _salvar_sessao(None)
                self.ultimo_erro = "A conexão com a conta expirou. Conecte de novo."
                threading.Thread(target=self.ao_mudar, daemon=True).start()
                raise ErroNuvem(self.ultimo_erro)
            if status != 200:
                raise ErroNuvem(f"Falha ao renovar a sessão: {_mensagem(r)}")
            s.update(access_token=r["access_token"], refresh_token=r["refresh_token"],
                     expira=time.time() + int(r.get("expires_in", 3600)))
            _salvar_sessao(s)
            return s["access_token"]

    # ------------------------------------------------------------ API

    def _rest(self, metodo, caminho, corpo=None, extra=None):
        status, r = _pedir(metodo, f"{self.url}/rest/v1/{caminho}", corpo,
                           self._cabecalhos(self._token(), extra))
        if status >= 300:
            raise ErroNuvem(f"{caminho.split('?')[0]}: {_mensagem(r)}")
        return r

    def _enviar_retrato(self, caminho, png):
        status, r = _pedir("POST", f"{self.url}/storage/v1/object/retratos/{caminho}", png,
                           {**self._cabecalhos(self._token()), "Content-Type": "image/png", "x-upsert": "true"})
        if status >= 300:
            raise ErroNuvem(f"retrato: {_mensagem(r)}")

    # ------------------------------------------------------------ sincronização

    def iniciar(self):
        self._thread = threading.Thread(target=self._loop, daemon=True, name="nuvem")
        self._thread.start()

    def parar(self):
        self._sair.set()
        self._acordar.set()

    def acordar(self):
        """Partida nova ou alterada: sincroniza já."""
        self._sincronizar_ja = True
        self._acordar.set()

    def ao_vivo(self, dados):
        """Partida em andamento mudou (ou acabou, com None)."""
        self._ao_vivo, self._ao_vivo_novo = dados, True
        self._acordar.set()

    def _loop(self):
        proxima = 0.0
        while not self._sair.is_set():
            espera = INTERVALO
            if self.configurada and self.conectada:
                try:
                    agora = time.monotonic()
                    if self._sincronizar_ja or agora >= proxima:
                        self._sincronizar_ja = False
                        proxima = agora + INTERVALO
                        self.sincronizar()
                    espera = min(max(proxima - time.monotonic(), 0.1), self._enviar_ao_vivo())
                    if self.ultimo_erro:
                        self.ultimo_erro = None
                        self.ao_mudar()
                except (ErroNuvem, OSError) as erro:
                    texto = str(erro) if isinstance(erro, ErroNuvem) else "Sem conexão com a plataforma."
                    if texto != self.ultimo_erro:
                        log.warning("sincronização: %s", erro)
                        self.ultimo_erro = texto
                        self.ao_mudar()
                except Exception:
                    log.exception("erro na sincronização")
            self._acordar.wait(espera)
            self._acordar.clear()
        if self._ao_vivo_no_ar and self.conectada:  # saindo: o site não fica com uma partida fantasma
            try:
                self._rest("POST", "rpc/atualizar_ao_vivo", {"dados": None})
            except Exception:
                pass

    def _enviar_ao_vivo(self):
        """Envia a partida em andamento se mudou (ou para o pulso). Devolve
        em quantos segundos precisa ser chamado de novo."""
        agora = time.monotonic()
        desde = agora - self._ao_vivo_enviado_em
        pulso = self._ao_vivo is not None and desde >= AO_VIVO_PULSO
        if not (self._ao_vivo_novo or pulso):
            return AO_VIVO_PULSO - desde if self._ao_vivo is not None else INTERVALO
        if desde < AO_VIVO_MINIMO:
            return AO_VIVO_MINIMO - desde
        if self._ao_vivo is None and not self._ao_vivo_no_ar:
            self._ao_vivo_novo = False  # nada no ar para limpar
            return INTERVALO
        dados = self._ao_vivo
        self._ao_vivo_novo = False
        self._ao_vivo_enviado_em = agora
        try:
            self._rest("POST", "rpc/atualizar_ao_vivo", {"dados": dados})
        except Exception:
            self._ao_vivo_novo = True  # tenta de novo no próximo ciclo
            raise
        self._ao_vivo_no_ar = dados is not None
        return AO_VIVO_MINIMO if self._ao_vivo_novo else (AO_VIVO_PULSO if dados is not None else INTERVALO)

    def sincronizar(self):
        if not self._conferiu_existentes:
            self._perfil()
            self._marcar_existentes()
            self._conferiu_existentes = True
        enviadas = self._enviar_pendentes()
        self._puxar_correcoes()
        if enviadas:
            self.ao_mudar()

    def _perfil(self):
        uid = self.sessao["usuario"]
        linhas = self._rest("GET", f"perfis?select=apelido,battletag&id=eq.{uid}")
        if linhas:
            self.sessao["apelido"] = linhas[0].get("apelido")
            with self._trava_sessao:
                _salvar_sessao(self.sessao)
            self.ao_perfil(linhas[0])

    def _marcar_existentes(self):
        """Partidas que a conta já tem (migradas, ou enviadas por outro PC) não
        precisam ir de novo: reenviar apagaria correções feitas no site."""
        with self.trava:
            pendentes = self.banco.quantas_para_enviar()
        if not pendentes:
            return
        ids, de = [], 0
        while True:
            pagina = self._rest("GET", f"partidas?select=id_cliente&order=id&offset={de}&limit=1000")
            ids += [p["id_cliente"] for p in pagina]
            if len(pagina) < 1000:
                break
            de += 1000
        with self.trava:
            self.banco.marcar_enviadas(ids, _agora())

    def _enviar_pendentes(self):
        total = 0
        while not self._sair.is_set():
            with self.trava:
                ids = self.banco.para_enviar(limite=20)
                lote = [(i, *self.banco.exportar(i)) for i in ids]
            if not lote:
                return total
            for id_local, dados, retratos in lote:
                if dados is None:
                    continue
                for (time_, posicao), png in retratos.items():
                    caminho = f"{self.sessao['usuario']}/{dados['id_cliente']}/{time_}-{posicao}.png"
                    self._enviar_retrato(caminho, png)
                    for j in dados["jogadores"]:
                        if j["time"] == time_ and j["posicao"] == posicao:
                            j["retrato_path"] = caminho
                self._rest("POST", "rpc/enviar_partida", {"dados": dados})
                with self.trava:
                    self.banco.marcar_enviada(id_local, _agora())
                total += 1
                self.ultimo_envio = _agora()
            log.info("enviadas %d partidas", total)

    def _puxar_correcoes(self):
        """Heróis corrigidos no site desde a última vez."""
        estado = _ler_estado()
        desde = estado.get("correcoes_desde", "1970-01-01T00:00:00+00:00")
        filtro = urllib.parse.quote(desde, safe="")
        linhas = self._rest("GET", "jogadores_partida?select=time,posicao,heroi_id,heroi_anterior,corrigido_em,"
                                   f"partidas!inner(id_cliente)&corrigido_em=gt.{filtro}&order=corrigido_em")
        for linha in linhas:
            with self.trava:
                id_local = self.banco.id_por_cliente(linha["partidas"]["id_cliente"])
            if id_local and self.aplicar_correcao:
                self.aplicar_correcao(id_local, linha["time"], linha["posicao"], linha["heroi_id"])
            desde = linha["corrigido_em"]
        if linhas:
            _salvar_estado({**estado, "correcoes_desde": desde})
            log.info("%d correções do site aplicadas", len(linhas))


def _agora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ler_estado():
    try:
        return json.loads(ARQUIVO_ESTADO.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _salvar_estado(estado):
    PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    ARQUIVO_ESTADO.write_text(json.dumps(estado), "utf-8")
