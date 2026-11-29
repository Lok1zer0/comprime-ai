"""O que a janela precisa do Windows e não é desenho da página.

A identidade na barra de tarefas, o ícone da janela e a barra de título
escura. Vieram do `tema.py` da janela Tk, sem o Tk: as três falam direto com
o Windows pelo identificador da janela (`hwnd`), e o pywebview entrega esse
identificador.

Tudo aqui é enfeite e falha em silêncio: sem ícone ou sem barra escura o
programa funciona igual, e derrubar a janela por isso seria desproporcional.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

log = logging.getLogger(__name__)

ID_DO_APP = "Lok1zer0.ComprimeAi"


def identidade_no_windows(id_do_app: str = ID_DO_APP) -> bool:
    """Diz ao Windows que este processo é um aplicativo próprio.

    Sem um AppUserModelID, a barra de tarefas trata o processo como mais uma
    janela do interpretador que o hospeda e resolve o ícone do botão pela
    associação desse interpretador: é assim que a pena do Python aparece num
    programa que não tem nada a ver com ela.

    Tem de ser chamada ANTES de a primeira janela existir, senão o Windows já
    agrupou o botão e não reavalia.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(id_do_app)
        return True
    except Exception:  # noqa: BLE001 - identidade e enfeite
        log.debug("nao consegui definir o AppUserModelID", exc_info=True)
        return False


def garantir_icone(caminho: Path) -> bool:
    """True se o `.ico` está em `caminho`, derivando-o do logo se faltar.

    O `.ico` não é commitado: `assets/cai-logo.png` é a fonte da verdade e o
    arquivo é derivado dela no empacotamento. Num clone novo, portanto, ele não
    existe, e sem gerar aqui o desenvolvimento ficaria com a pena do Python na
    barra de tarefas até alguém rodar o build à mão.

    Falha macio, por dois motivos distintos: no app congelado o `tools/` não
    vem no pacote e o import não resolve (lá o `.ico` já veio pronto nos
    `datas`), e fora dele a geração pode falhar por disco, permissão ou logo
    ausente.
    """
    if caminho.exists():
        return True
    try:
        from tools.gerar_icone import gerar

        gerar(destino=caminho)
    except Exception:  # noqa: BLE001 - icone e enfeite
        log.debug("nao consegui gerar o icone em %s", caminho, exc_info=True)
        return False
    return caminho.exists()


def icone_na_janela(hwnd: int, caminho: Path) -> bool:
    """Põe o `.ico` na janela pela API do Windows. True se conseguiu.

    Quem manda no botão da barra de tarefas e na barra de título é o ícone da
    JANELA, e ele se define mandando `WM_SETICON` para ela. São dois tamanhos
    diferentes, carregados separados: o grande alimenta a barra de tarefas e o
    Alt+Tab, o pequeno a barra de título. Carregar um só e deixar o Windows
    reduzir dá o resultado borrado que aparecia na janela Tk antes disto.

    Os handles carregados não são destruídos: precisam viver enquanto a janela
    existir, e a janela vive até o processo acabar.
    """
    if sys.platform != "win32" or not hwnd:
        return False
    if not garantir_icone(caminho):
        log.debug("sem icone em %s", caminho)
        return False
    try:
        import ctypes
        from ctypes import wintypes

        u32 = ctypes.windll.user32
        # Sem declarar o tipo de retorno o ctypes trunca o handle para 32 bits,
        # e num processo de 64 bits o HICON resultante e invalido.
        u32.LoadImageW.restype = wintypes.HANDLE
        u32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        u32.SendMessageW.restype = ctypes.c_void_p
        u32.SendMessageW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p,
        ]
        IMAGE_ICON, LR_LOADFROMFILE = 1, 0x0010
        WM_SETICON, ICON_SMALL, ICON_BIG = 0x0080, 0, 1
        SM_CXICON, SM_CYICON, SM_CXSMICON, SM_CYSMICON = 11, 12, 49, 50
        tamanhos = (
            (ICON_BIG, u32.GetSystemMetrics(SM_CXICON), u32.GetSystemMetrics(SM_CYICON)),
            (ICON_SMALL, u32.GetSystemMetrics(SM_CXSMICON), u32.GetSystemMetrics(SM_CYSMICON)),
        )
        for qual, cx, cy in tamanhos:
            h = u32.LoadImageW(None, str(caminho), IMAGE_ICON, cx, cy, LR_LOADFROMFILE)
            if not h:
                return False
            u32.SendMessageW(hwnd, WM_SETICON, qual, h)
        return True
    except Exception:  # noqa: BLE001 - icone e enfeite
        log.debug("nao consegui por o icone da janela", exc_info=True)
        return False


def barra_escura(hwnd: int) -> bool:
    """Pinta a barra de título do Windows de escuro. True se conseguiu.

    A moldura da janela é desenhada pelo SISTEMA, não pela página: nenhuma cor
    do CSS chega nela. Quem manda é o gerenciador de janelas, pelo atributo
    `DWMWA_USE_IMMERSIVE_DARK_MODE`. O pywebview só o liga quando o Windows
    está em tema escuro; o Comprime Aí é escuro sempre.

    O número do atributo mudou: é 20 a partir da build 19041, e era 19 antes,
    quando o recurso ainda não era oficial. A moldura só se redesenha no
    próximo evento de janela; o `SetWindowPos` com `FRAMECHANGED` força isso
    na hora.
    """
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        import ctypes

        atributo = 20 if sys.getwindowsversion().build >= 19041 else 19
        valor = ctypes.c_int(1)
        resultado = ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, atributo, ctypes.byref(valor), ctypes.sizeof(valor)
        )
        # SWP_NOSIZE | SWP_NOMOVE | SWP_FRAMECHANGED
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0020)
        return resultado == 0
    except Exception:  # noqa: BLE001 - barra escura e enfeite
        log.debug("nao consegui escurecer a barra de titulo", exc_info=True)
        return False
