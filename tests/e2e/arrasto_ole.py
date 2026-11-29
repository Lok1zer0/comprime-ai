"""Arrasto de arquivos pelo OLE, do mesmo jeito que o Explorer faz.

A janela que recebe nao distingue isto de um arrasto feito a mao: o objeto
de dados e o que o proprio shell do Windows cria para os arquivos (o mesmo
que o Explorer entrega), e o arrasto passa pelo DoDragDrop do Windows.

Tres coisas que custaram para descobrir, e por isso estao aqui:

- o arrasto PRECISA partir de uma janela deste processo, com o botao
  apertado em cima dela: o Windows so entrega o mouse a quem tem a janela
  onde o botao foi apertado, e sem isso o DoDragDrop espera para sempre;
- a fonte do arrasto responde DEVOLVENDO o codigo (DRAGDROP_S_DROP etc.);
  lancar COMException com um codigo de sucesso derruba o Python (0xC0000005);
- o botao e sempre liberado no fim, mesmo com erro, e o cursor volta para
  onde estava.

O arrasto parte de uma janelinha cinza nossa, ao lado do destino, e nunca
aperta o mouse em cima de outro programa.
"""
from __future__ import annotations

import ctypes
import threading
import time
from pathlib import Path

import pythoncom
import win32api
import win32con
import win32gui
import winerror
from win32com.server.util import wrap

class _Fonte:
    """Fonte de arrasto padrao: solta quando o botao esquerdo e liberado."""
    _com_interfaces_ = [pythoncom.IID_IDropSource]
    _public_methods_ = ["QueryContinueDrag", "GiveFeedback"]

    def __init__(self, desistir: threading.Event) -> None:
        self._desistir = desistir

    def QueryContinueDrag(self, esc, teclas):
        if esc or self._desistir.is_set():
            return winerror.DRAGDROP_S_CANCEL
        if not teclas & win32con.MK_LBUTTON:
            return winerror.DRAGDROP_S_DROP
        return winerror.S_OK

    def GiveFeedback(self, efeito):
        return winerror.DRAGDROP_S_USEDEFAULTCURSORS


def dados_do_shell(caminhos: list[Path]):
    """O IDataObject que o proprio Explorer entregaria para estes arquivos.

    Todos precisam estar na mesma pasta: e assim que o Explorer arrasta.
    """
    from win32com.shell import shell
    pastas = {Path(c).resolve().parent for c in caminhos}
    if len(pastas) != 1:
        raise ValueError("arraste arquivos de uma pasta so, como no Explorer")
    mesa = shell.SHGetDesktopFolder()
    _n, pidl_pasta, _a = mesa.ParseDisplayName(0, None, str(pastas.pop()))
    pasta = mesa.BindToObject(pidl_pasta, None, shell.IID_IShellFolder)
    pidls = [pasta.ParseDisplayName(0, None, Path(c).name)[1] for c in caminhos]
    return pasta.GetUIObjectOf(0, pidls, pythoncom.IID_IDataObject, 0)[1]


def _move(x: int, y: int) -> None:
    larg = win32api.GetSystemMetrics(win32con.SM_CXSCREEN)
    alt = win32api.GetSystemMetrics(win32con.SM_CYSCREEN)
    win32api.mouse_event(
        win32con.MOUSEEVENTF_MOVE | win32con.MOUSEEVENTF_ABSOLUTE,
        int(x * 65535 / (larg - 1)), int(y * 65535 / (alt - 1)), 0, 0,
    )


def centro_da_janela(titulo: str, prazo: float = 20.0) -> tuple[int, int]:
    limite = time.monotonic() + prazo
    while time.monotonic() < limite:
        hwnd = win32gui.FindWindow(None, titulo)
        if hwnd and win32gui.IsWindowVisible(hwnd):
            e, t, d, b = win32gui.GetWindowRect(hwnd)
            return (e + d) // 2, (t + b) // 2
        time.sleep(0.1)
    raise TimeoutError(f"janela {titulo!r} nao apareceu")


def _janela_de_origem(x: int, y: int, lado: int = 60) -> int:
    """Uma janelinha nossa, no alto de tudo, de onde o arrasto parte.

    Precisa existir: o Windows so entrega o mouse a quem tem a janela onde o
    botao foi apertado. Sem ela, o DoDragDrop fica esperando um movimento que
    vai para outro programa, e nunca termina. O Explorer tem a dele.
    """
    classe = "ArrastoOleOrigem"
    wc = win32gui.WNDCLASS()
    wc.lpszClassName = classe
    wc.lpfnWndProc = lambda h, m, w, l: win32gui.DefWindowProc(h, m, w, l)
    wc.hbrBackground = win32gui.GetStockObject(win32con.GRAY_BRUSH)
    try:
        win32gui.RegisterClass(wc)
    except win32gui.error:
        pass  # ja registrada nesta execucao
    hwnd = win32gui.CreateWindowEx(
        win32con.WS_EX_TOPMOST | win32con.WS_EX_TOOLWINDOW, classe, "origem",
        win32con.WS_POPUP | win32con.WS_VISIBLE,
        x - lado // 2, y - lado // 2, lado, lado, 0, 0, 0, None,
    )
    win32gui.PumpWaitingMessages()
    return hwnd


def arrasta(caminhos: list[Path], destino: tuple[int, int], prazo: float = 15.0) -> int:
    """Arrasta `caminhos` ate `destino` (pixels fisicos) e solta. Devolve o efeito.

    O arrasto parte de uma janelinha nossa 220 px a esquerda do destino (o
    botao e apertado em cima dela, nunca em cima de outro programa) e o botao
    e SEMPRE liberado no fim, mesmo com erro.
    """
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    pythoncom.OleInitialize()
    desistir = threading.Event()
    original = win32api.GetCursorPos()
    x, y = destino
    inicio = (x - 220, y)
    origem = _janela_de_origem(*inicio)

    def conduz() -> None:
        time.sleep(0.3)
        for i in range(1, 31):
            _move(inicio[0] + (x - inicio[0]) * i // 30, y)
            time.sleep(0.03)
        time.sleep(0.4)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        for i in range(5):
            time.sleep(0.05)
            _move(x + (i % 2), y)

    def vigia() -> None:
        time.sleep(prazo)
        desistir.set()

    win32api.SetCursorPos(inicio)
    win32gui.PumpWaitingMessages()
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    try:
        win32gui.PumpWaitingMessages()
        threading.Thread(target=conduz, daemon=True).start()
        threading.Thread(target=vigia, daemon=True).start()
        dados = dados_do_shell(caminhos)
        fonte = wrap(_Fonte(desistir), pythoncom.IID_IDropSource, useDispatcher=0)
        return pythoncom.DoDragDrop(dados, fonte, 1)  # 1 = DROPEFFECT_COPY
    finally:
        if win32api.GetAsyncKeyState(win32con.VK_LBUTTON) & 0x8000:
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        win32api.SetCursorPos(original)
        win32gui.DestroyWindow(origem)


if __name__ == "__main__":
    import sys
    titulo, *arquivos = sys.argv[1:]
    print("efeito:", arrasta([Path(a) for a in arquivos], centro_da_janela(titulo)))
