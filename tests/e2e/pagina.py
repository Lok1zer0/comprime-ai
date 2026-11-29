"""Ajudantes dos roteiros de ponta a ponta: esperar, ler e fotografar a página.

Roda dentro do processo da janela (o roteiro é o gancho `abre(roteiro=...)`
do `gui_web`), numa linha do pywebview que não é a da tela.

A foto vem do próprio WebView2 (`CapturePreviewAsync`): é a página do
Comprime Aí renderizada, e só ela. Nada do resto da tela do computador entra
na imagem.
"""

from __future__ import annotations

import json
import time
from pathlib import Path


def js(janela, expressao: str):
    """Avalia `expressao` na página e devolve o valor (JSON)."""
    return janela.evaluate_js(expressao)


def espera(janela, expressao: str, prazo: float = 20.0, passo: float = 0.1):
    """Espera `expressao` ficar verdadeira na página. Devolve o último valor."""
    limite = time.monotonic() + prazo
    valor = None
    while time.monotonic() < limite:
        try:
            valor = js(janela, expressao)
        except Exception:  # noqa: BLE001 - página ainda carregando
            valor = None
        if valor:
            return valor
        time.sleep(passo)
    raise TimeoutError(f"a página não chegou a: {expressao} (último valor: {valor!r})")


def espera_pronta(janela, prazo: float = 20.0) -> None:
    espera(janela, "document.body && !document.body.classList.contains('carregando')", prazo)


def clica(janela, seletor: str) -> None:
    """Clique de verdade pelo DOM (dispara os mesmos ouvintes do mouse)."""
    ok = js(janela, f"(function(){{const e=document.querySelector({json.dumps(seletor)});"
                    f"if(!e) return false; e.click(); return true;}})()")
    if not ok:
        raise AssertionError(f"nada para clicar em {seletor}")


def digita(janela, seletor: str, texto: str) -> None:
    """Troca o valor de um campo e dispara o `input`, como a digitação faria."""
    ok = js(janela, f"(function(){{const e=document.querySelector({json.dumps(seletor)});"
                    f"if(!e) return false; e.value={json.dumps(texto)};"
                    f"e.dispatchEvent(new Event('input',{{bubbles:true}})); return true;}})()")
    if not ok:
        raise AssertionError(f"nenhum campo em {seletor}")


def fotografa(janela, destino: Path) -> Path:
    """Salva um PNG da página pelo próprio WebView2."""
    from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat
    from System import Action
    from System.IO import MemoryStream

    formulario = janela.native
    fluxo = MemoryStream()
    caixa: dict = {}

    def comeca() -> None:
        # O CoreWebView2 só pode ser tocado na linha da tela.
        nucleo = formulario.webview.CoreWebView2
        caixa["tarefa"] = nucleo.CapturePreviewAsync(
            CoreWebView2CapturePreviewImageFormat.Png, fluxo
        )

    formulario.Invoke(Action(comeca))
    caixa["tarefa"].Wait()
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(bytes(fluxo.ToArray()))
    return destino
