"""O WebView2 (motor do Edge) e o Windows que a tela exige.

A tela do Comprime Aí é uma página dentro do pywebview, e o pywebview NÃO
falha quando falta o WebView2: ele cai em silêncio no MSHTML (o motor do
IE11), que não entende variáveis CSS nem grid, e a tela sairia torta em vez
de ausente. Por isso a checagem é feita aqui, ANTES de abrir a janela, pela
mesma chave de registro que o pywebview e o instalador da Microsoft usam.

Veio do ViralCut (`viralcut/webview2.py`), que passou por isto primeiro. A
diferença: lá um launcher instala o runtime quando falta; aqui o programa é
um `.exe` só, então ele explica numa caixa de mensagem nativa do Windows e
oferece a página oficial.
"""

from __future__ import annotations

import os
import sys

try:
    import winreg
except ImportError:  # fora do Windows; os testes trocam por um falso
    winreg = None  # type: ignore[assignment]

# O Evergreen Runtime. As chaves de Beta, Dev e Canary ficam de fora: o
# usuário final tem o runtime estável.
GUID_RUNTIME = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

# A versão mínima que o pywebview aceita (`platforms/winforms.py`).
VERSAO_MINIMA = 86

# Windows 10 RTM. Abaixo disso (7, 8, 8.1) o programa não abre.
BUILD_MINIMO = 10240

PAGINA_OFICIAL = "https://developer.microsoft.com/microsoft-edge/webview2/"

TITULO_ERRO = "Comprime Aí"
TEXTO_SEM_WEBVIEW2 = (
    "O Comprime Aí precisa do Microsoft Edge WebView2, um componente do "
    "Windows que já vem no Windows 11 e na maioria dos Windows 10 atualizados."
    "\n\nEle não foi encontrado neste computador. Quer abrir a página oficial "
    "da Microsoft para instalar? É gratuito e leva um minuto."
)
TEXTO_WINDOWS_ANTIGO = (
    "O Comprime Aí precisa do Windows 10 ou 11 e não funciona nesta versão "
    "do Windows."
)


def _lugares() -> list[tuple[object, str, int]]:
    """Onde o runtime se registra, na ordem em que vale procurar.

    1. HKLM WOW6432Node: a instalação por máquina, em Windows 64 bits.
    2. HKLM na visão 64 bits: a mesma instalação vista sem o redirecionamento.
    3. HKCU: a instalação por usuário, sem administrador.
    """
    assert winreg is not None
    cliente = "Microsoft\\EdgeUpdate\\Clients\\" + GUID_RUNTIME
    return [
        (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + cliente, 0),
        (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + cliente, winreg.KEY_WOW64_64KEY),
        (winreg.HKEY_CURRENT_USER, "SOFTWARE\\" + cliente, 0),
    ]


def versao_instalada() -> str | None:
    """A versão do WebView2 Runtime (valor `pv`), ou None se não houver.

    "0.0.0.0" conta como ausente: é o que fica na chave depois de uma
    desinstalação. Nunca levanta; registro ilegível é o mesmo que ausente.
    """
    if winreg is None:
        return None
    for raiz, caminho, visao in _lugares():
        try:
            with winreg.OpenKey(raiz, caminho, 0, winreg.KEY_READ | visao) as chave:
                valor, _tipo = winreg.QueryValueEx(chave, "pv")
        except OSError:
            continue
        versao = str(valor).strip()
        if versao and versao != "0.0.0.0":
            return versao
    return None


def suficiente(versao: str | None) -> bool:
    """Se a versão serve ao pywebview: 86 ou mais no número principal."""
    if not versao:
        return False
    try:
        principal = int(versao.split(".", 1)[0])
    except ValueError:
        return False
    return principal >= VERSAO_MINIMA


def _build_do_sistema() -> int | None:
    """O número de build do Windows, ou None fora dele.

    `platform_version` vem da versão do kernel32.dll e não mente. O `build`
    puro vem do `GetVersionEx`, que num executável sem manifesto de
    compatibilidade devolve o do Windows 8 (9200) mesmo no 10 e no 11. Fica o
    maior dos dois.
    """
    obter = getattr(sys, "getwindowsversion", None)
    if obter is None:
        return None
    v = obter()
    plataforma = getattr(v, "platform_version", None) or (0, 0, 0)
    return max(int(v.build), int(plataforma[2]))


def windows_suportado(build: int | None = None) -> bool:
    """Windows 10 ou 11 (build 10240 ou mais). Sem `build`, lê o do sistema."""
    if build is None:
        build = _build_do_sistema()
    if build is None:
        return False
    return build >= BUILD_MINIMO


def _caixa(texto: str, botoes: int) -> int:
    """Uma caixa de mensagem nativa do Windows. Devolve o botão escolhido.

    Nativa e não Tk de propósito: o Tk saiu do pacote, e esta caixa aparece
    justamente quando a tela web não pode subir.
    """
    import ctypes

    MB_ICONWARNING = 0x30
    return int(ctypes.windll.user32.MessageBoxW(None, texto, TITULO_ERRO, botoes | MB_ICONWARNING))


def mostra_erro_webview2() -> None:
    """Explica a falta do WebView2 e, se o usuário quiser, abre a página."""
    MB_YESNO, IDYES = 0x4, 6
    if _caixa(TEXTO_SEM_WEBVIEW2, MB_YESNO) == IDYES:
        os.startfile(PAGINA_OFICIAL)  # noqa: S606 - endereço fixo, da Microsoft


def mostra_erro_windows_antigo() -> None:
    _caixa(TEXTO_WINDOWS_ANTIGO, 0x0)  # MB_OK
