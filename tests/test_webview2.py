"""A checagem do WebView2 e do Windows, com um `winreg` falso (veio do ViralCut).

O registro de verdade desta maquina nao serve de teste: ele sempre tem o
runtime (vem com o Windows 11). O falso deixa montar cada caso: chave
ausente, versao "0.0.0.0" (o que o instalador deixa ao desinstalar) e
versao em cada um dos tres lugares.
"""

from __future__ import annotations

import sys

import pytest

from gifc import webview2

GUID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
WOW = "SOFTWARE\\WOW6432Node\\Microsoft\\EdgeUpdate\\Clients\\" + GUID
NATIVO = "SOFTWARE\\Microsoft\\EdgeUpdate\\Clients\\" + GUID


class _Chave:
    def __init__(self, valores: dict[str, object]) -> None:
        self.valores = valores

    def __enter__(self) -> _Chave:
        return self

    def __exit__(self, *_: object) -> None:
        return None


class WinregFalso:
    """So o que `webview2` usa do `winreg`.

    `chaves` mapeia (raiz, caminho, visao_64) para os valores da chave. A
    visao 64 bits so conta quando o acesso pede `KEY_WOW64_64KEY`.
    """

    HKEY_LOCAL_MACHINE = "HKLM"
    HKEY_CURRENT_USER = "HKCU"
    KEY_READ = 0x20019
    KEY_WOW64_64KEY = 0x0100

    def __init__(self, chaves: dict[tuple[str, str, bool], dict[str, object]]) -> None:
        self.chaves = chaves
        self.abertas: list[tuple[str, str, bool]] = []

    def OpenKey(self, raiz, caminho, reservado=0, acesso=KEY_READ):  # noqa: N802
        visao_64 = bool(acesso & self.KEY_WOW64_64KEY)
        self.abertas.append((raiz, caminho, visao_64))
        try:
            return _Chave(self.chaves[(raiz, caminho, visao_64)])
        except KeyError:
            raise FileNotFoundError(2, "chave ausente") from None

    def QueryValueEx(self, chave, nome):  # noqa: N802
        try:
            return chave.valores[nome], 1
        except KeyError:
            raise FileNotFoundError(2, "valor ausente") from None


def _com(monkeypatch, chaves) -> WinregFalso:
    falso = WinregFalso(chaves)
    monkeypatch.setattr(webview2, "winreg", falso)
    return falso


def test_versao_ausente_none(monkeypatch) -> None:
    falso = _com(monkeypatch, {})
    assert webview2.versao_instalada() is None
    # Procurou nos tres lugares, na ordem do desenho.
    assert falso.abertas == [
        ("HKLM", WOW, False),
        ("HKLM", NATIVO, True),
        ("HKCU", NATIVO, False),
    ]


def test_versao_zero_none(monkeypatch) -> None:
    _com(monkeypatch, {("HKLM", WOW, False): {"pv": "0.0.0.0"}})
    assert webview2.versao_instalada() is None


def test_versao_zero_no_primeiro_lugar_segue_procurando(monkeypatch) -> None:
    _com(
        monkeypatch,
        {
            ("HKLM", WOW, False): {"pv": "0.0.0.0"},
            ("HKCU", NATIVO, False): {"pv": "131.0.2903.70"},
        },
    )
    assert webview2.versao_instalada() == "131.0.2903.70"


def test_versao_lida_do_wow6432node(monkeypatch) -> None:
    _com(monkeypatch, {("HKLM", WOW, False): {"pv": "157.0.4341.46"}})
    assert webview2.versao_instalada() == "157.0.4341.46"


def test_versao_lida_da_visao_64_bits(monkeypatch) -> None:
    _com(monkeypatch, {("HKLM", NATIVO, True): {"pv": "120.0.1.2"}})
    assert webview2.versao_instalada() == "120.0.1.2"


def test_versao_chave_sem_pv_none(monkeypatch) -> None:
    _com(monkeypatch, {("HKLM", WOW, False): {"name": "Microsoft Edge WebView2 Runtime"}})
    assert webview2.versao_instalada() is None


def test_sem_winreg_none(monkeypatch) -> None:
    """Fora do Windows o modulo nem existe: nao pode levantar."""
    monkeypatch.setattr(webview2, "winreg", None)
    assert webview2.versao_instalada() is None


def test_suficiente_86_sim_85_nao() -> None:
    assert webview2.suficiente("86.0.622.0")
    assert webview2.suficiente("157.0.4341.46")
    assert not webview2.suficiente("85.0.564.68")
    assert not webview2.suficiente(None)


@pytest.mark.parametrize("lixo", ["", "abc", "0.0.0.0", ".86"])
def test_suficiente_versao_estranha_nao(lixo: str) -> None:
    assert not webview2.suficiente(lixo)


def test_windows_8_nao_10_sim() -> None:
    assert not webview2.windows_suportado(9200)  # Windows 8
    assert not webview2.windows_suportado(9600)  # Windows 8.1
    assert webview2.windows_suportado(10240)  # Windows 10 RTM
    assert webview2.windows_suportado(26100)  # Windows 11 24H2


@pytest.mark.skipif(sys.platform != "win32", reason="le a versao do Windows")
def test_windows_sem_numero_le_o_sistema() -> None:
    """Esta maquina roda Windows 10 ou 11, e e isso que tem de sair."""
    assert webview2.windows_suportado() is True


# --- a caixa de mensagem (no lugar do launcher do ViralCut) ----------------


def _caixa_que_responde(monkeypatch, botao: int) -> list[tuple[str, int]]:
    mostradas: list[tuple[str, int]] = []

    def caixa(texto: str, botoes: int) -> int:
        mostradas.append((texto, botoes))
        return botao

    monkeypatch.setattr(webview2, "_caixa", caixa)
    return mostradas


def test_sem_webview2_explica_e_abre_a_pagina_so_se_o_usuario_quiser(monkeypatch) -> None:
    abertas: list[str] = []
    monkeypatch.setattr(webview2.os, "startfile", abertas.append, raising=False)

    mostradas = _caixa_que_responde(monkeypatch, 7)  # IDNO
    webview2.mostra_erro_webview2()
    assert abertas == []
    assert "WebView2" in mostradas[0][0]

    _caixa_que_responde(monkeypatch, 6)  # IDYES
    webview2.mostra_erro_webview2()
    assert abertas == [webview2.PAGINA_OFICIAL]


def test_textos_de_erro_em_portugues_e_sem_travessao() -> None:
    for texto in (webview2.TEXTO_SEM_WEBVIEW2, webview2.TEXTO_WINDOWS_ANTIGO):
        assert "Comprime Aí" in texto
        assert "\u2014" not in texto and "\u2013" not in texto


def test_a_pagina_oferecida_e_a_da_microsoft() -> None:
    assert webview2.PAGINA_OFICIAL.startswith("https://developer.microsoft.com/")
