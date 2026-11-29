"""Roteiro de ponta a ponta na janela de verdade.

Abre o Comprime Aí pelo `gui_web.abre(roteiro=...)`, mexe na página como uma
pessoa mexeria e confere o que aparece na tela e o que fica no disco.

Duas formas de soltar arquivos:

- `solta_pelo_explorer`: arrasto OLE de verdade, num processo separado, com o
  objeto de dados do shell do Windows (o mesmo que o Explorer entrega). É o
  caminho inteiro: WebView2, pywebview, a ponte e a página.
- `solta_pela_pagina`: entrega à página o mesmo evento que o Python manda
  depois de receber a soltura. Serve aos casos em que o assunto é o que vem
  depois (regras, alvo, cancelamento), sem gastar dois segundos de arrasto.

Uso:
    python tests/e2e/roteiro_janela.py PASTA [--fechar-no-meio]

Escreve PASTA/relatorio.json com cada verificação e as fotos da página.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
import traceback
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(AQUI))

import amostras  # noqa: E402
import pagina  # noqa: E402

from gifc import gui_web  # noqa: E402

# Texto que transborda sem reticências de propósito: corte de verdade.
JS_CORTADOS = """
(function () {
  const cortados = [];
  for (const e of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(e);
    if (cs.display === 'none' || cs.visibility === 'hidden' || e.closest('[hidden]')) continue;
    const temTexto = Array.from(e.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
    if (!temTexto) continue;
    if (cs.textOverflow === 'ellipsis') continue;
    if (e.scrollWidth > e.clientWidth + 1 && cs.overflowX !== 'visible') cortados.push(e.className || e.tagName);
    if (e.scrollHeight > e.clientHeight + 1 && cs.overflowY === 'hidden') cortados.push(e.className || e.tagName);
  }
  return cortados;
})()
"""

JS_ITENS = """
Array.from(document.querySelectorAll('#itens .item')).map(li => ({
  classe: li.className,
  titulo: li.querySelector('.item-titulo').textContent,
  estado: li.querySelector('.item-estado').textContent,
  selo: li.querySelector('.selo').textContent,
  aviso: li.querySelector('.item-aviso').hidden ? null : li.querySelector('.item-aviso').textContent,
  miniatura: !!li.querySelector('.mini-capa img'),
  tentativas: li.querySelectorAll('.item-detalhes li').length,
}))
"""

JS_AVISOS = "Array.from(document.querySelectorAll('#avisos .toast span')).map(s => s.textContent)"
JS_MODAL = ("(function(){const m=document.querySelector('#modal');"
            "return m.hidden ? null : {titulo: m.querySelector('#modal-titulo').textContent,"
            "texto: m.querySelector('#modal-texto').textContent};})()")


class Relatorio:
    def __init__(self, pasta: Path) -> None:
        self.pasta = pasta
        self.verificacoes: list[dict] = []
        self.erro: str | None = None

    def confere(self, nome: str, ok: bool, detalhe: object = None) -> bool:
        self.verificacoes.append({"nome": nome, "ok": bool(ok), "detalhe": detalhe})
        return bool(ok)

    def grava(self) -> None:
        (self.pasta / "relatorio.json").write_text(
            json.dumps({"verificacoes": self.verificacoes, "erro": self.erro},
                       ensure_ascii=False, indent=1, default=str),
            encoding="utf-8",
        )


def solta_pelo_explorer(caminhos: list[Path]) -> None:
    r = subprocess.run(
        [sys.executable, str(AQUI / "arrasto_ole.py"), gui_web.TITULO, *map(str, caminhos)],
        timeout=90, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if r.returncode != 0:
        raise RuntimeError(f"o arrasto OLE falhou (código {r.returncode}):\n{r.stderr[-3000:]}")


def solta_pela_pagina(janela, caminhos: list[Path]) -> None:
    lote = [{"tipo": "soltou", "dados": {"caminhos": [str(c) for c in caminhos], "sem_caminho": 0}}]
    pagina.js(janela, f"window.__comprime_eventos({json.dumps(lote, ensure_ascii=True)})")


def espera_fim(janela, prazo: float = 180.0) -> None:
    pagina.espera(
        janela,
        "window.__comprime.itens() > 0 && !window.__comprime.ocupado()"
        " && !document.querySelector('#itens .item.espera, #itens .item.andando')",
        prazo,
    )


def espera_lote_comecar(janela, nomes: list[str], prazo: float = 30.0) -> None:
    alvo = json.dumps(sorted(nomes), ensure_ascii=True)
    pagina.espera(
        janela,
        "JSON.stringify(Array.from(document.querySelectorAll('#itens .item-titulo'))"
        f".map(e => e.textContent).sort()) === JSON.stringify({alvo})",
        prazo,
    )


def fecha_modal(janela) -> None:
    pagina.clica(janela, "#modal-botoes button")
    pagina.espera(janela, "document.querySelector('#modal').hidden", 5)


def _hash(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ---------------------------------------------------------------- cenários


def abertura(janela, rel: Relatorio) -> None:
    t0 = time.monotonic()
    pagina.espera_pronta(janela)
    rel.confere("página pronta", True, f"{time.monotonic() - t0:.2f} s depois do roteiro começar")
    rel.confere("título da janela", janela.title == gui_web.TITULO, janela.title)
    rel.confere("versão no cabeçalho", pagina.js(janela, "document.querySelector('#versao').textContent") == "v1.0.0")
    presets = pagina.js(janela, "Array.from(document.querySelectorAll('#presets button')).map(b => b.textContent)")
    rel.confere("presets", presets == ["Discord 10", "WhatsApp 16", "5 MB", "2 MB"], presets)
    rel.confere("logo", pagina.js(janela, "!!document.querySelector('#logo').getAttribute('src')"))
    time.sleep(0.5)
    rel.confere("fontes carregadas (Rajdhani e Orbitron)",
                pagina.js(janela, "document.fonts.check('16px Rajdhani') && document.fonts.check('16px Orbitron')"))
    padrao = pagina.js(janela, "window.__comprime.opcoes()")
    rel.confere("padrão: reduzir para 50%, manter formato, tudo ligado",
                padrao["modo"] == "relativo" and padrao["pct"] == "50" and padrao["webp"] is False
                and all(padrao["alavancas"].values()), padrao)
    rel.confere("nenhuma alavanca desligada antes de escolher arquivos",
                pagina.js(janela, "document.querySelectorAll('.alavancas input:disabled').length") == 0)
    rel.confere("nada cortado na abertura", pagina.js(janela, JS_CORTADOS) == [], pagina.js(janela, JS_CORTADOS))
    rel.confere("sem rolagem horizontal",
                pagina.js(janela, "document.documentElement.scrollWidth <= innerWidth"))
    pagina.fotografa(janela, rel.pasta / "1-abertura.png")


def arrasto_real_dos_quatro_formatos(janela, rel: Relatorio) -> None:
    arquivos = amostras.quatro_formatos(rel.pasta / "entrada" / "Área de Trabalho ção")
    antes = {a.name: _hash(a) for a in arquivos}
    tamanhos = {a.name: a.stat().st_size for a in arquivos}
    solta_pelo_explorer(arquivos)
    espera_lote_comecar(janela, [a.name for a in arquivos])
    rel.confere("o arrasto do Explorer chegou com os quatro arquivos", True)
    espera_fim(janela)
    itens = pagina.js(janela, JS_ITENS)
    rel.confere("os quatro terminaram prontos",
                all("pronto" in i["classe"] for i in itens) and len(itens) == 4, itens)
    rel.confere("cada um com miniatura", all(i["miniatura"] for i in itens), [i["miniatura"] for i in itens])
    rel.confere("cada um com as tentativas nos detalhes", all(i["tentativas"] > 0 for i in itens),
                [i["tentativas"] for i in itens])
    rel.confere("o selo mostra a redução", all(i["selo"].startswith("−") or i["selo"] == "0%" for i in itens),
                [i["selo"] for i in itens])
    saidas = {}
    for a in arquivos:
        candidatos = list(a.parent.glob(a.stem + "_comprimido*"))
        saidas[a.name] = [c.name for c in candidatos]
        rel.confere(f"{a.name}: o comprimido existe ao lado do original", len(candidatos) == 1, saidas[a.name])
        if candidatos:
            rel.confere(f"{a.name}: o comprimido é menor", candidatos[0].stat().st_size < tamanhos[a.name],
                        (tamanhos[a.name], candidatos[0].stat().st_size))
        rel.confere(f"{a.name}: o original ficou intacto", _hash(a) == antes[a.name])
    rel.confere("abrir pasta liberado", pagina.js(janela, "!document.querySelector('#abrir-pasta').disabled"))
    rel.confere("cancelar desligado de novo", pagina.js(janela, "document.querySelector('#cancelar').disabled"))
    rel.confere("aviso de pronto", any("Pronto" in t for t in pagina.js(janela, JS_AVISOS)),
                pagina.js(janela, JS_AVISOS))
    rel.confere("nada cortado com a lista cheia", pagina.js(janela, JS_CORTADOS) == [], pagina.js(janela, JS_CORTADOS))
    rel.confere("nenhum travessão na tela", not pagina.js(janela, "/[\\u2014\\u2013]/.test(document.body.innerText)"))
    pagina.fotografa(janela, rel.pasta / "2-quatro-formatos.png")


def regras_seguem_os_arquivos(janela, rel: Relatorio) -> None:
    pasta = rel.pasta / "entrada" / "regras"
    pasta.mkdir(parents=True, exist_ok=True)
    png = amostras.png_de_tela(pasta / "so png.png")
    solta_pela_pagina(janela, [png])
    espera_lote_comecar(janela, [png.name])
    espera_fim(janela)
    desligadas = pagina.js(janela, "Array.from(document.querySelectorAll('.alavancas input:disabled')).map(i => i.dataset.alavanca).sort()")
    rel.confere("só PNG: lossy e quadros por segundo desligados", desligadas == ["fps", "lossy"], desligadas)
    pagina.clica(janela, "input[name=saida][value=webp]")
    pagina.espera(janela, "document.querySelector('.alavancas input[data-alavanca=palette]').disabled", 5)
    rel.confere("PNG com conversão para WebP: a paleta desliga junto", True)
    pagina.clica(janela, "input[name=saida][value=manter]")
    pagina.espera(janela, "!document.querySelector('.alavancas input[data-alavanca=palette]').disabled", 5)
    rel.confere("voltar a manter o formato religa a paleta", True)

    gif = amostras.gif_animado(pasta / "so gif.gif", quadros=6)
    solta_pela_pagina(janela, [gif])
    espera_lote_comecar(janela, [gif.name])
    espera_fim(janela)
    rel.confere("só GIF: as opções de formato travam",
                pagina.js(janela, "Array.from(document.querySelectorAll('input[name=saida]')).every(r => r.disabled)"))
    rel.confere("só GIF: todas as alavancas valem",
                pagina.js(janela, "document.querySelectorAll('.alavancas input:disabled').length") == 0)


def alvo_e_presets(janela, rel: Relatorio) -> None:
    pagina.clica(janela, "#abas-alvo button[data-modo=absoluto]")
    rel.confere("a aba Caber em mostra o campo de MB",
                pagina.js(janela, "!document.querySelector('.painel-alvo[data-modo=absoluto]').hidden"
                                  " && document.querySelector('.painel-alvo[data-modo=relativo]').hidden"))
    pagina.clica(janela, "#presets button[data-mb='16']")
    op = pagina.js(janela, "window.__comprime.opcoes()")
    rel.confere("o preset WhatsApp 16 põe 16 MB no modo absoluto", op["modo"] == "absoluto" and op["mb"] == "16", op)
    rel.confere("o preset escolhido fica marcado",
                pagina.js(janela, "document.querySelector('#presets button[data-mb=\"16\"]').getAttribute('aria-pressed')") == "true")
    pagina.fotografa(janela, rel.pasta / "3-caber-em-mb.png")
    pagina.clica(janela, "#abas-alvo button[data-modo=relativo]")
    rel.confere("voltar para Reduzir para", pagina.js(janela, "window.__comprime.modoAtual()") == "relativo")

    pasta = rel.pasta / "entrada" / "alvo"
    pasta.mkdir(parents=True, exist_ok=True)
    png = amostras.png_de_tela(pasta / "alvo.png")
    pagina.digita(janela, "#pct", "abc")
    itens_antes = pagina.js(janela, "window.__comprime.itens()")
    solta_pela_pagina(janela, [png])
    modal = pagina.espera(janela, JS_MODAL, 10)
    rel.confere("alvo inválido abre um aviso claro",
                modal["titulo"] == "Alvo inválido" and "percentual" in modal["texto"], modal)
    rel.confere("o campo inválido fica marcado",
                pagina.js(janela, "document.querySelector('#pct').closest('.campo').classList.contains('erro')"))
    rel.confere("nenhum lote começou", pagina.js(janela, "window.__comprime.itens()") == itens_antes
                and not pagina.js(janela, "window.__comprime.ocupado()"))
    time.sleep(0.4)  # a animação de entrada do aviso dura 220 ms
    pagina.fotografa(janela, rel.pasta / "4-alvo-invalido.png")
    fecha_modal(janela)
    pagina.digita(janela, "#pct", "50")


def arquivos_ignorados(janela, rel: Relatorio) -> None:
    pasta = rel.pasta / "entrada" / "ignorados"
    pasta.mkdir(parents=True, exist_ok=True)
    png = amostras.png_de_tela(pasta / "vale.png")
    txt = pasta / "nota.txt"
    txt.write_text("não é imagem", encoding="utf-8")
    solta_pela_pagina(janela, [png, txt])
    espera_lote_comecar(janela, [png.name])
    espera_fim(janela)
    avisos = pagina.js(janela, JS_AVISOS)
    rel.confere("o arquivo ignorado é avisado", any("1 arquivo ignorado" in a for a in avisos), avisos)


def nome_longo(janela, rel: Relatorio) -> None:
    pasta = rel.pasta / "entrada" / "longo"
    pasta.mkdir(parents=True, exist_ok=True)
    # 248 + ".png" = 252, que o NTFS aceita; com "_comprimido" a saída teria
    # 263, acima dos 255 por componente. (230 caberia, e não testaria nada.)
    longo = amostras.png_de_tela(pasta / ("a" * 248 + ".png"))
    solta_pela_pagina(janela, [longo])
    espera_lote_comecar(janela, [longo.name])
    espera_fim(janela)
    item = pagina.js(janela, JS_ITENS)[0]
    rel.confere("nome longo demais falha com a explicação, não com erro do sistema",
                "falhou" in item["classe"] and "não cabe no limite do Windows" in item["estado"]
                and "WinError" not in item["estado"], item)
    rel.confere("o nome comprido não corta a linha", pagina.js(janela, JS_CORTADOS) == [], pagina.js(janela, JS_CORTADOS))
    pagina.fotografa(janela, rel.pasta / "5-nome-longo.png")


def ocupado_e_cancelar(janela, rel: Relatorio) -> None:
    pasta = rel.pasta / "entrada" / "cancelar"
    pasta.mkdir(parents=True, exist_ok=True)
    grande = amostras.gif_grande(pasta / "grande.gif")
    outro = amostras.gif_grande(pasta / "segundo.gif", quadros=10)
    solta_pela_pagina(janela, [grande, outro])
    pagina.espera(janela, "!!document.querySelector('#itens .item.andando')", 30)
    rel.confere("durante o lote: cancelar ligado e escolher desligado",
                pagina.js(janela, "!document.querySelector('#cancelar').disabled && document.querySelector('#escolher').disabled"))
    pagina.fotografa(janela, rel.pasta / "6-comprimindo.png")
    solta_pela_pagina(janela, [outro])
    pagina.espera(janela, JS_AVISOS.replace(".map(s => s.textContent)", ".some(s => s.textContent.includes('em andamento'))"), 10)
    rel.confere("outro lote no meio é recusado com aviso", True)
    pagina.clica(janela, "#cancelar")
    espera_fim(janela, 60)
    itens = pagina.js(janela, JS_ITENS)
    rel.confere("cancelar para o lote",
                any("cancelado" in i["classe"] for i in itens)
                and not any("pronto" in i["classe"] and i["titulo"] == "segundo.gif" for i in itens), itens)
    rel.confere("aviso de cancelado", any("cancelada" in a for a in pagina.js(janela, JS_AVISOS)),
                pagina.js(janela, JS_AVISOS))
    rel.confere("nunca mais de três avisos na tela, mesmo depois de vários lotes",
                len(pagina.js(janela, JS_AVISOS)) <= 3, pagina.js(janela, JS_AVISOS))


def roteiro_completo(rel: Relatorio):
    def roteiro(janela) -> None:
        try:
            for cenario in (abertura, arrasto_real_dos_quatro_formatos, regras_seguem_os_arquivos,
                            alvo_e_presets, arquivos_ignorados, nome_longo, ocupado_e_cancelar):
                try:
                    cenario(janela, rel)
                except Exception:  # noqa: BLE001 - o cenário falha, o roteiro segue
                    rel.confere(f"{cenario.__name__} rodou até o fim", False, traceback.format_exc())
        finally:
            rel.grava()
            janela.destroy()

    return roteiro


def roteiro_fechar_no_meio(rel: Relatorio):
    def roteiro(janela) -> None:
        try:
            pagina.espera_pronta(janela)
            pasta = rel.pasta / "entrada" / "fechar"
            pasta.mkdir(parents=True, exist_ok=True)
            grande = amostras.gif_grande(pasta / "grande.gif", quadros=80)
            solta_pela_pagina(janela, [grande])
            pagina.espera(janela, "!!document.querySelector('#itens .item.andando')", 30)
            time.sleep(1.0)
            rel.confere("o lote estava rodando ao fechar", pagina.js(janela, "window.__comprime.ocupado()"))
            rel.grava()
        except Exception:  # noqa: BLE001
            rel.erro = traceback.format_exc()
            rel.grava()
        finally:
            (rel.pasta / "fechou_em.txt").write_text(str(time.time()), encoding="utf-8")
            janela.destroy()

    return roteiro


def main() -> int:
    pasta = Path(sys.argv[1])
    pasta.mkdir(parents=True, exist_ok=True)
    rel = Relatorio(pasta)
    roteiro = roteiro_fechar_no_meio(rel) if "--fechar-no-meio" in sys.argv else roteiro_completo(rel)
    try:
        return gui_web.abre(roteiro)
    except Exception:  # noqa: BLE001
        rel.erro = traceback.format_exc()
        rel.grava()
        return 3


if __name__ == "__main__":
    sys.exit(main())
