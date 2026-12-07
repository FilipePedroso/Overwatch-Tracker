"""Integração com o Windows: iniciar o capturador junto com o sistema."""

import sys
import winreg
from pathlib import Path

RAIZ_PROJETO = Path(__file__).resolve().parent.parent
CHAVE_INICIAR = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOME_INICIAR = "OW Tracker"


def comando_iniciar():
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    executavel = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{executavel}" "{RAIZ_PROJETO / "OW Tracker.pyw"}" --minimizado'


def inicia_com_windows():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_INICIAR) as chave:
            winreg.QueryValueEx(chave, NOME_INICIAR)
            return True
    except OSError:
        return False


def definir_iniciar_com_windows(ligado):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_INICIAR, 0, winreg.KEY_SET_VALUE) as chave:
        if ligado:
            winreg.SetValueEx(chave, NOME_INICIAR, 0, winreg.REG_SZ, comando_iniciar())
        else:
            try:
                winreg.DeleteValue(chave, NOME_INICIAR)
            except FileNotFoundError:
                pass
