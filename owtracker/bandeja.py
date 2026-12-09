"""Ícone do OW Tracker perto do relógio do Windows (área de notificação), com
menu e avisos ("Vitória registrada"). Só ctypes, sem dependências.

Roda numa thread própria com janela invisível e loop de mensagens. As ações
do menu chamam as funções recebidas em `acoes` nessa thread.
"""

import ctypes
import logging
import struct
import threading
from ctypes import wintypes

from .banco import PASTA_DADOS

log = logging.getLogger("owtracker.bandeja")

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
                ("szTip", ctypes.c_wchar * 128), ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
                ("szInfo", ctypes.c_wchar * 256), ("uVersion", wintypes.UINT), ("szInfoTitle", ctypes.c_wchar * 64),
                ("dwInfoFlags", wintypes.DWORD), ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HICON)]


user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                   wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
user32.CreateWindowExW.restype = wintypes.HWND
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.SetMenuDefaultItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wintypes.HWND, wintypes.LPVOID]
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                              wintypes.UINT]
user32.LoadImageW.restype = wintypes.HANDLE
user32.DestroyIcon.argtypes = [wintypes.HICON]
shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

WM_DESTROY, WM_CLOSE, WM_NULL, WM_USER = 0x0002, 0x0010, 0x0000, 0x0400
WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x0202, 0x0203, 0x0205
NIN_BALLOONUSERCLICK = WM_USER + 5
WM_BANDEJA = WM_USER + 20
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
NIIF_INFO, NIIF_WARNING = 0x1, 0x2
MF_STRING, MF_GRAYED, MF_CHECKED, MF_POPUP, MF_SEPARATOR = 0x0, 0x1, 0x8, 0x10, 0x800
TPM_RIGHTBUTTON, TPM_NONOTIFY, TPM_RETURNCMD = 0x2, 0x80, 0x100

ARQUIVO_ICONE = PASTA_DADOS / "icone.ico"


def _icone_ico(lado=32):
    """Ícone redondo laranja com um anel escuro (desenhado aqui, sem arquivos)."""
    pixels = bytearray()
    c = (lado - 1) / 2
    for y in range(lado - 1, -1, -1):  # BMP: de baixo para cima
        for x in range(lado):
            d = ((x - c) ** 2 + (y - c) ** 2) ** 0.5
            alfa = max(0.0, min(1.0, c + 0.5 - d))           # borda suavizada
            anel = 0.30 * lado <= d <= 0.40 * lado             # anel escuro
            centro = d <= 0.16 * lado                          # ponto central escuro
            r, g, b = (11, 15, 23) if (anel or centro) else (249, 158, 26)
            pixels += bytes((b, g, r, int(255 * alfa)))
    mascara = bytes(((lado + 31) // 32) * 4 * lado)
    cabecalho_bmp = struct.pack("<IiiHHIIiiII", 40, lado, lado * 2, 1, 32, 0, len(pixels) + len(mascara), 0, 0, 0, 0)
    imagem = cabecalho_bmp + bytes(pixels) + mascara
    return struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", lado, lado, 0, 0, 1, 32, len(imagem), 22) + imagem


def _carregar_icone():
    PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    if not ARQUIVO_ICONE.exists():
        ARQUIVO_ICONE.write_bytes(_icone_ico())
    return user32.LoadImageW(None, str(ARQUIVO_ICONE), 1, 0, 0, 0x10 | 0x40)  # IMAGE_ICON, FROMFILE|DEFAULTSIZE


class Bandeja:
    """estado() -> dict com o que mostrar; acoes: {nome: função}."""

    def __init__(self, estado, acoes):
        self.estado = estado
        self.acoes = acoes
        self.hwnd = None
        self._icone = None
        self._thread = None
        self._comandos = {}
        self._proc = WNDPROC(self._janela)  # referência viva enquanto a janela existir
        self._taskbar_criada = user32.RegisterWindowMessageW("TaskbarCreated")

    def iniciar(self):
        pronto = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(pronto,), daemon=True, name="bandeja")
        self._thread.start()
        pronto.wait(5)

    def parar(self):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    # ------------------------------------------------------------ ícone e avisos

    def _dados(self, flags):
        n = NOTIFYICONDATAW()
        n.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        n.hWnd, n.uID, n.uFlags = self.hwnd, 1, flags
        return n

    def _adicionar(self):
        n = self._dados(NIF_MESSAGE | NIF_ICON | NIF_TIP)
        n.uCallbackMessage, n.hIcon = WM_BANDEJA, self._icone
        n.szTip = self._dica()
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(n))

    def _dica(self):
        e = self.estado()
        partes = ["OW Tracker", e.get("status", "")]
        if e.get("na_fila"):
            partes.append(f"{e['na_fila']} na fila de envio")
        return " · ".join(p for p in partes if p)[:127]

    def atualizar(self):
        """Estado mudou: atualiza a dica do ícone (qualquer thread)."""
        if not self.hwnd:
            return
        n = self._dados(NIF_TIP)
        n.szTip = self._dica()
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(n))

    def avisar(self, titulo, texto, alerta=False):
        """Aviso do Windows saindo do ícone (qualquer thread)."""
        if not self.hwnd:
            return
        n = self._dados(NIF_INFO)
        n.szInfoTitle, n.szInfo = titulo[:63], texto[:255]
        n.dwInfoFlags = NIIF_WARNING if alerta else NIIF_INFO
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(n))

    # ------------------------------------------------------------ menu

    def _menu(self):
        e = self.estado()
        self._comandos = {}
        menu = user32.CreatePopupMenu()

        def item(texto, acao=None, marcado=False, alvo=menu, padrao=False):
            id_ = len(self._comandos) + 1
            self._comandos[id_] = acao
            flags = MF_STRING | (0 if acao else MF_GRAYED) | (MF_CHECKED if marcado else 0)
            user32.AppendMenuW(alvo, flags, id_, texto)
            if padrao:
                user32.SetMenuDefaultItem(alvo, id_, False)

        def separador(alvo=menu):
            user32.AppendMenuW(alvo, MF_SEPARATOR, 0, None)

        item(e.get("status") or "OW Tracker")
        if e.get("conta"):
            item(f"Conta: {e['conta']}")
        if e.get("erro"):
            item(f"⚠ {e['erro']}"[:80])
        if e.get("na_fila"):
            item(f"{e['na_fila']} partida(s) aguardando envio")
        separador()
        if e.get("pendente"):
            sub = user32.CreatePopupMenu()
            for resultado in ("Vitória", "Derrota", "Empate"):
                item(resultado, lambda r=resultado: self.acoes["resultado"](r), alvo=sub)
            separador(sub)
            item("Descartar", lambda: self.acoes["resultado"](None), alvo=sub)
            user32.AppendMenuW(menu, MF_POPUP, sub, f"Partida sem resultado: {e['pendente']}"[:80])
            separador()
        item("Abrir o OW Tracker", self.acoes["painel"], padrao=True)
        item("Abrir o site", self.acoes["abrir_site"])
        if e.get("conta"):
            item("Desconectar a conta", self.acoes["desconectar"])
        else:
            item("Conectar a conta…", self.acoes["conectar"])
        separador()
        item("Iniciar com o Windows", self.acoes["iniciar_com_windows"], marcado=e.get("inicia_com_windows"))
        item("Modo diagnóstico", self.acoes["diagnostico"], marcado=e.get("diagnostico"))
        if e.get("atualizacao"):
            item("Reiniciar para atualizar", self.acoes["reiniciar"])
        item("Sair", self.acoes["sair"])
        return menu

    def _mostrar_menu(self):
        menu = self._menu()
        ponto = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(ponto))
        user32.SetForegroundWindow(self.hwnd)  # sem isso o menu não fecha ao clicar fora
        escolha = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
                                        ponto.x, ponto.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(menu)
        self._executar(self._comandos.get(escolha))

    def _executar(self, acao):
        if acao:
            try:
                acao()
            except Exception:
                log.exception("erro numa ação da bandeja")

    # ------------------------------------------------------------ janela invisível

    def _janela(self, hwnd, msg, wparam, lparam):
        if msg == WM_BANDEJA:
            evento = lparam & 0xFFFF
            if evento == WM_RBUTTONUP:
                self._mostrar_menu()
            elif evento in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):  # clique: a janela do app
                self._executar(self.acoes["painel"])
            elif evento == NIN_BALLOONUSERCLICK:
                self._executar(self.acoes["ao_clicar_aviso"])
            return 0
        if msg == self._taskbar_criada:  # o Explorer reiniciou: o ícone some, põe de novo
            self._adicionar()
            return 0
        if msg == WM_CLOSE:
            user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._dados(0)))
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _loop(self, pronto):
        try:
            instancia = kernel32.GetModuleHandleW(None)
            classe = WNDCLASSW()
            classe.lpfnWndProc = self._proc
            classe.hInstance = instancia
            classe.lpszClassName = "OWTrackerBandeja"
            user32.RegisterClassW(ctypes.byref(classe))
            self.hwnd = user32.CreateWindowExW(0, classe.lpszClassName, "OW Tracker", 0, 0, 0, 0, 0,
                                               None, None, instancia, None)
            self._icone = _carregar_icone()
            self._adicionar()
        finally:
            pronto.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        if self._icone:
            user32.DestroyIcon(self._icone)
        self.hwnd = None
