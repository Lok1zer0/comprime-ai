"""A tela do Comprime Aí: pywebview com o WebView2 (motor do Edge).

Três peças, no desenho do ViralCut (`viralcut/gui_web.py`), que fez esta
migração primeiro:

- a ponte (`Api`): o `js_api` que a página chama, um espelho das ações da
  `interface.Sessao` mais o que só a tela precisa (janela de abrir arquivo,
  abrir a pasta, o logo);
- o despachante (`Despachante`): o ÚNICO caminho de um evento até a página.
  A linha de trabalho do lote nunca chama `evaluate_js`; a sessão entrega cada
  evento ao `Despachante.publica`, que só enfileira, e a linha do despachante
  manda o lote a cada ~100 ms numa chamada só a `window.__comprime_eventos`;
- a abertura (`abre`): confere o Windows e o WebView2, cria a janela, liga a
  soltura de arquivos e espera a janela fechar.

O motor é forçado (`gui="edgechromium"`), mas forçar não basta: sem o
WebView2 o pywebview cai em silêncio no MSHTML (IE11) e a tela sai torta.
Por isso a abertura confere o runtime antes, confere o motor escolhido
depois, e em qualquer falha mostra uma caixa de mensagem nativa no lugar.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import socket
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from gifc import __version__, icone, webview2
from gifc.interface import EXTENSOES_ACEITAS, PRESETS, Sessao
from gifc.tools import icone_path

log = logging.getLogger(__name__)

PAGINA = Path(__file__).resolve().parent / "web" / "index.html"
MOTOR = "edgechromium"
TITULO = "Comprime Aí"
NOME_DA_LINHA = "comprime-ai-despachante"

# O valor de `webview.FileDialog.OPEN`, sem importar o webview aqui: o módulo
# dele só é importado dentro de `abre`, para os testes não dependerem dele.
DIALOGO_ABRIR = 10

TIPOS_DO_DIALOGO = (
    "Imagens (" + ";".join(f"*{e}" for e in sorted(EXTENSOES_ACEITAS)) + ")",
    "Todos os arquivos (*.*)",
)

# A janela abre com 92% da altura útil do monitor (sem a barra de tarefas),
# centralizada nela, sem passar de ALTURA_MAXIMA: um tamanho fixo passaria da
# tela num notebook de 768 px. A largura é fixa.
LARGURA = 760
ALTURA_MAXIMA = 940
ALTURA_MINIMA = 620
ALTURA_PADRAO = 880
FRACAO_DA_ALTURA = 0.92
LARGURA_MINIMA = 600

Area = tuple[int, int, int, int]  # x, y, largura, altura


# ---------------------------------------------------------------- utilitários


def porta_livre() -> int:
    """Uma porta livre em 127.0.0.1, escolhida pelo sistema, nova a cada abertura.

    NUNCA a porta fixa do pywebview. Sem `http_port`, ele serve a página sempre
    em 127.0.0.1:42001, e se a porta já estiver ocupada o bind falha em
    silêncio numa thread: a janela carrega o que quer que esteja ouvindo ali.
    Qualquer processo local que pegasse a 42001 primeiro serviria a página
    dele dentro da nossa janela, com a ponte `js_api` injetada. (Lição do
    ViralCut.)
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _area_util_da_tela() -> tuple[Area, int]:
    """(x, y, largura, altura) da área útil do monitor principal e o DPI do sistema."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    area = wintypes.RECT()
    if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):  # SPI_GETWORKAREA
        raise OSError("SPI_GETWORKAREA falhou")
    return (
        (area.left, area.top, area.right - area.left, area.bottom - area.top),
        int(user32.GetDpiForSystem()),
    )


def em_pixels_logicos(area: Area, dpi: int) -> Area:
    """Converte para pixels lógicos, que é o que o `create_window` espera.

    Com o processo ciente do DPI (o pywebview liga isso ao subir), a área vem
    em pixels físicos e o pywebview multiplica pela escala de novo ao criar a
    janela. Num processo que não é ciente, o DPI do sistema vem 96 e a conta
    não muda nada.
    """
    if dpi <= 0:
        return area
    escala = dpi / 96
    x, y, largura, altura = (round(v / escala) for v in area)
    return x, y, largura, altura


def _area_util_logica() -> Area | None:
    try:
        area, dpi = _area_util_da_tela()
    except Exception as exc:  # noqa: BLE001 - sem medida, a janela abre no padrão
        log.warning("área útil da tela não medida (%s)", exc)
        return None
    return em_pixels_logicos(area, dpi)


def altura_da_janela(area: Area | None) -> int:
    """92% da altura útil, entre o mínimo e o máximo da janela."""
    if not area:
        return ALTURA_PADRAO
    return max(ALTURA_MINIMA, min(ALTURA_MAXIMA, int(area[3] * FRACAO_DA_ALTURA)))


def posicao_da_janela(area: Area | None, largura: int, altura: int) -> tuple[int, int] | None:
    """Canto de cima da janela centralizada na área útil; None sem medida.

    Janela maior que a área encosta no topo dela, para a barra de título
    nunca sumir.
    """
    if not area:
        return None
    x, y, larg_area, alt_area = area
    return x + max(0, (larg_area - largura) // 2), y + max(0, (alt_area - altura) // 2)


def logo_em_data_url(caminho: Path, lado: int = 112) -> str | None:
    """O logo do cabeçalho, a partir do mesmo `.ico` da janela.

    O `.ico` já vai no pacote e é derivado do `cai-logo.png`; usá-lo aqui
    evita embutir o PNG de quase 1 MB só para um círculo de 50 px.
    """
    if not icone.garantir_icone(caminho):
        return None
    try:
        from PIL import Image

        with Image.open(caminho) as img:
            quadro = img.convert("RGBA")
        quadro.thumbnail((lado, lado))
        saida = io.BytesIO()
        quadro.save(saida, format="PNG")
    except Exception:  # noqa: BLE001 - logo e enfeite
        log.debug("logo nao gerado de %s", caminho, exc_info=True)
        return None
    return "data:image/png;base64," + base64.b64encode(saida.getvalue()).decode("ascii")


# ---------------------------------------------------------------- despachante


class Despachante:
    """Leva os eventos da sessão até a página, em lote.

    `publica` só enfileira (sob uma trava curta) e volta: pode ser chamado de
    qualquer linha, sem nunca esperar a página. Uma linha própria manda, a
    cada `intervalo`, o que estiver pendente numa chamada só:
    `window.__comprime_eventos([{tipo, dados}...])`.

    O `progresso` chega a cada tentativa e cada um substitui o anterior: no
    lote fica só o ÚLTIMO, na posição dele. O resto vai inteiro, na ordem.

    No edgechromium o `evaluate_js` espera a resposta da página sem prazo; a
    linha é daemon, então uma janela que morre no meio de um envio prende só
    ela.
    """

    COALESCE = frozenset({"progresso"})

    def __init__(self, enviar: Callable[[str], None], intervalo: float = 0.1) -> None:
        self._enviar = enviar
        self._intervalo = intervalo
        self._trava = threading.Lock()
        self._parar = threading.Event()
        self._pendentes: list[tuple[str, dict]] = []
        self._linha = threading.Thread(target=self._laco, name=NOME_DA_LINHA, daemon=True)
        self._linha.start()

    def publica(self, tipo: str, dados: dict) -> None:
        """Enfileira um evento. Thread-safe; nunca bloqueia nem levanta."""
        if self._parar.is_set():
            log.debug("evento %s depois do fim do despachante", tipo)
            return
        with self._trava:
            if tipo in self.COALESCE:
                self._pendentes = [p for p in self._pendentes if p[0] != tipo]
            self._pendentes.append((tipo, dados))

    def para(self) -> None:
        """Para a linha e entrega, uma última vez, o que estiver pendente."""
        self._parar.set()
        if self._linha is not threading.current_thread():
            self._linha.join(timeout=1.0)
        if self._linha.is_alive():
            log.warning("despachante preso num envio; o último lote ficou de fora")
            return
        self._envia_lote()

    def _laco(self) -> None:
        while not self._parar.wait(self._intervalo):
            self._envia_lote()

    def _envia_lote(self) -> None:
        with self._trava:
            lote, self._pendentes = self._pendentes, []
        if not lote:
            return
        try:
            # ASCII puro: o `evaluate_js` embrulha o script num `eval` de
            # string, e o JSON escapado leva acento e U+2028 intactos.
            corpo = json.dumps(
                [{"tipo": tipo, "dados": dados} for tipo, dados in lote],
                ensure_ascii=True,
                default=str,
            )
            self._enviar(f"window.__comprime_eventos({corpo})")
        except Exception:  # noqa: BLE001 - a linha do despachante não morre
            log.exception("lote de %d evento(s) não entregue à página", len(lote))


# ---------------------------------------------------------------- ponte


class Api:
    """O `js_api` da janela.

    O pywebview expõe à página todo atributo público deste objeto, e desce
    nos objetos que achar. Por isso tudo o que é interno começa com `_`: a
    página só enxerga os métodos de ação abaixo.
    """

    def __init__(
        self,
        sessao: Sessao | None = None,
        despachante: Despachante | None = None,
        abrir_no_sistema: Callable[[str], None] | None = None,
    ) -> None:
        self._janela: object | None = None
        self._despachante = despachante or Despachante(self._envia)
        self._sessao = sessao or Sessao(self._despachante.publica)
        self._abrir_no_sistema = abrir_no_sistema or _abrir_no_sistema
        self._logo: str | None = None

    def _liga_janela(self, janela: object) -> None:
        self._janela = janela

    def _envia(self, script: str) -> None:
        janela = self._janela
        if janela is not None:
            janela.evaluate_js(script)  # type: ignore[attr-defined]

    # ---------- eventos da janela (não expostos à página) ----------

    def _ao_soltar(self, evento: dict) -> None:
        """Arquivos soltos na janela: os caminhos vão para a página.

        A página é que chama `comprimir`, com as opções que ela tem agora; o
        "Escolher arquivos" faz o mesmo caminho. Arquivo sem caminho completo
        (arrastado de um navegador, por exemplo) chega como `None` e é contado
        para a página avisar.
        """
        arquivos = (evento.get("dataTransfer") or {}).get("files") or []
        caminhos = [f.get("pywebviewFullPath") for f in arquivos]
        validos = [c for c in caminhos if c]
        self._despachante.publica(
            "soltou", {"caminhos": validos, "sem_caminho": len(caminhos) - len(validos)}
        )

    def _ao_fechar(self) -> bool:
        """O `closing` da janela: o X, o Alt+F4 ou o `destroy`.

        Com um lote rodando, cancela e espera a limpeza por até
        `FECHAR_JOIN_TIMEOUT_SEGUNDOS`, como a janela Tk fazia, e deixa fechar.
        """
        self._sessao.encerrar()
        return True

    def _termina(self) -> None:
        """Depois do laço do pywebview: a janela não existe mais."""
        self._sessao.encerrar()
        self._janela = None
        self._despachante.para()

    # ---------- ações da página ----------

    def estado_inicial(self) -> dict:
        if self._logo is None:
            self._logo = logo_em_data_url(icone_path()) or ""
        return {
            "versao": __version__,
            "presets": [{"rotulo": r, "mb": v} for r, v in PRESETS],
            "ferramentas": self._sessao.checar_ferramentas(),
            "regras": self._sessao.regras(False),
            "logo": self._logo,
        }

    def comprimir(self, caminhos: list, opcoes: dict) -> dict:
        return self._sessao.comprimir([str(c) for c in caminhos or []], opcoes or {})

    def regras(self, converter_webp: bool) -> dict:
        return self._sessao.regras(bool(converter_webp))

    def cancelar(self) -> None:
        self._sessao.cancelar_lote()

    def baixar_gifsicle(self) -> dict:
        return self._sessao.baixar_gifsicle()

    def escolher_arquivos(self) -> list[str]:
        janela = self._janela
        if janela is None:
            return []
        escolhidos = janela.create_file_dialog(  # type: ignore[attr-defined]
            DIALOGO_ABRIR, allow_multiple=True, file_types=TIPOS_DO_DIALOGO
        )
        return [str(c) for c in escolhidos or []]

    def abrir_pasta(self) -> bool:
        """Abre no Explorer a pasta do último arquivo comprimido.

        Só essa pasta: a página não consegue mandar o sistema abrir um
        caminho qualquer.
        """
        pasta = self._sessao.ultima_pasta
        if pasta is None or not pasta.is_dir():
            return False
        self._abrir_no_sistema(str(pasta))
        return True


def _abrir_no_sistema(caminho: str) -> None:
    os.startfile(caminho)  # noqa: S606 - só a pasta de saída, decidida aqui


# ---------------------------------------------------------------- abertura


def _ao_subir(janela: object, api: Api, roteiro: Callable[[object], None] | None) -> None:
    """Roda numa linha do pywebview, com a janela já criada.

    Confere o motor (sem o WebView2 a tela do IE11 não fica aberta esperando
    o usuário), escurece a barra de título, põe o ícone e liga a soltura de
    arquivos. `roteiro` é o gancho dos testes de ponta a ponta.
    """
    import webview
    from webview.dom import DOMEventHandler

    if webview.renderer != MOTOR:
        log.error("o pywebview subiu com o motor %r em vez do %s", webview.renderer, MOTOR)
        janela.destroy()  # type: ignore[attr-defined]
        return
    try:
        hwnd = int(janela.native.Handle.ToInt64())  # type: ignore[attr-defined]
        icone.barra_escura(hwnd)
        icone.icone_na_janela(hwnd, icone_path())
    except Exception:  # noqa: BLE001 - enfeite
        log.debug("barra escura ou ícone não aplicados", exc_info=True)
    # A janela inteira aceita arquivos. `prevent_default` impede o WebView2
    # de navegar até o arquivo solto, que é o que um navegador faria.
    janela.dom.document.events.drop += DOMEventHandler(api._ao_soltar, True, True)  # type: ignore[attr-defined]
    if roteiro is not None:
        roteiro(janela)


def abre(roteiro: Callable[[object], None] | None = None) -> int:
    """Abre a janela e bloqueia até ela fechar.

    Devolve 0 ao fechar normalmente e 2 quando a tela não pode subir (Windows
    antigo, WebView2 ausente ou quebrado), depois de explicar ao usuário.
    """
    if not webview2.windows_suportado():
        webview2.mostra_erro_windows_antigo()
        return 2
    versao = webview2.versao_instalada()
    if not webview2.suficiente(versao):
        log.error("WebView2 ausente ou antigo demais (versão %s)", versao)
        webview2.mostra_erro_webview2()
        return 2
    icone.identidade_no_windows()

    api = Api()
    try:
        import webview

        area = _area_util_logica()
        altura = altura_da_janela(area)
        posicao = posicao_da_janela(area, LARGURA, altura)
        janela = webview.create_window(
            TITULO,
            url=str(PAGINA),
            js_api=api,
            width=LARGURA,
            height=altura,
            x=posicao[0] if posicao else None,
            y=posicao[1] if posicao else None,
            min_size=(LARGURA_MINIMA, ALTURA_MINIMA),
            background_color="#080912",
            text_select=False,
        )
        api._liga_janela(janela)
        janela.events.closing += api._ao_fechar
        caminho_do_icone = icone_path()
        webview.start(
            _ao_subir,
            (janela, api, roteiro),
            gui=MOTOR,
            http_port=porta_livre(),
            icon=str(caminho_do_icone) if caminho_do_icone.is_file() else None,
        )
    except Exception:  # noqa: BLE001 - qualquer falha do motor vira a caixa de erro
        log.exception("o pywebview não subiu")
        webview2.mostra_erro_webview2()
        return 2
    finally:
        api._termina()

    if webview.renderer != MOTOR:
        log.error("tela fechada: motor %r em vez do %s", webview.renderer, MOTOR)
        webview2.mostra_erro_webview2()
        return 2
    return 0


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    return abre()


if __name__ == "__main__":
    sys.exit(main())
