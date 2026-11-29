"""A ponte, o despachante e a abertura, sem abrir janela.

A janela de verdade é exercitada em `tests/test_e2e_janela.py`. Aqui fica o
que dá para provar com uma janela falsa: que a página só enxerga os métodos
de ação, que os eventos chegam em lote e em ASCII, que a soltura vira
caminhos e que a pasta aberta é sempre a do último resultado.
"""

from __future__ import annotations

import json
import re
import socket
import threading
import time
from pathlib import Path

import pytest

from gifc import gui_web
from gifc.gui_web import (
    ALTURA_MAXIMA,
    ALTURA_MINIMA,
    ALTURA_PADRAO,
    Api,
    Despachante,
    altura_da_janela,
    em_pixels_logicos,
    logo_em_data_url,
    porta_livre,
    posicao_da_janela,
)

WEB = Path(gui_web.__file__).resolve().parent / "web"


# ---------- utilitários ----------


def test_porta_livre_e_de_verdade_livre_e_nao_e_a_fixa_do_pywebview():
    porta = porta_livre()
    assert porta != 42001
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", porta))  # levantaria se estivesse ocupada


def test_pixels_logicos_dividem_pela_escala():
    assert em_pixels_logicos((0, 0, 3840, 2100), 192) == (0, 0, 1920, 1050)
    assert em_pixels_logicos((0, 0, 1366, 728), 96) == (0, 0, 1366, 728)
    assert em_pixels_logicos((10, 20, 30, 40), 0) == (10, 20, 30, 40)


def test_altura_cabe_num_notebook_de_768_e_nao_cresce_sem_fim():
    assert altura_da_janela((0, 0, 1366, 728)) == int(728 * 0.92)
    assert altura_da_janela((0, 0, 1920, 1400)) == ALTURA_MAXIMA
    assert altura_da_janela((0, 0, 800, 500)) == ALTURA_MINIMA
    assert altura_da_janela(None) == ALTURA_PADRAO


def test_posicao_centraliza_e_nunca_esconde_a_barra_de_titulo():
    assert posicao_da_janela((0, 0, 1920, 1040), 760, 900) == (580, 70)
    assert posicao_da_janela((0, 0, 700, 600), 760, 900) == (0, 0)
    assert posicao_da_janela(None, 760, 900) is None


def test_logo_vem_do_ico_como_data_url(tmp_path):
    from PIL import Image

    ico = tmp_path / "icone.ico"
    Image.new("RGBA", (256, 256), (255, 140, 0, 255)).save(ico, sizes=[(256, 256)])
    url = logo_em_data_url(ico)
    assert url and url.startswith("data:image/png;base64,")


def test_logo_ausente_nao_derruba_nada(tmp_path, monkeypatch):
    monkeypatch.setattr(gui_web.icone, "garantir_icone", lambda _c: False)
    assert logo_em_data_url(tmp_path / "nao-existe.ico") is None


# ---------- despachante ----------


class _Enviados:
    def __init__(self) -> None:
        self.scripts: list[str] = []
        self.linhas: list[str] = []
        self.chegou = threading.Event()

    def __call__(self, script: str) -> None:
        self.scripts.append(script)
        self.linhas.append(threading.current_thread().name)
        self.chegou.set()

    def eventos(self) -> list[dict]:
        saida = []
        for s in self.scripts:
            m = re.fullmatch(r"window\.__comprime_eventos\((.*)\)", s, re.S)
            assert m, s
            saida.extend(json.loads(m.group(1)))
        return saida


def test_despachante_manda_em_lote_e_na_ordem():
    enviados = _Enviados()
    d = Despachante(enviados, intervalo=0.05)
    for i in range(5):
        d.publica("tentativa", {"id": 0, "n": i})
    assert enviados.chegou.wait(2)
    d.para()
    assert [e["dados"]["n"] for e in enviados.eventos()] == [0, 1, 2, 3, 4]
    assert len(enviados.scripts) <= 2, "cinco eventos seguidos não são cinco envios"


def test_despachante_fica_so_com_o_ultimo_progresso():
    enviados = _Enviados()
    d = Despachante(enviados, intervalo=10)  # a linha não envia sozinha no teste
    d.publica("progresso", {"pct": 10})
    d.publica("resultado", {"id": 0})
    d.publica("progresso", {"pct": 20})
    d.para()
    eventos = enviados.eventos()
    assert [e["tipo"] for e in eventos] == ["resultado", "progresso"]
    assert eventos[-1]["dados"]["pct"] == 20


def test_despachante_manda_ascii_puro():
    """O `evaluate_js` embrulha o script num `eval` de string: acento e
    U+2028 cru quebrariam o script. Escapados, chegam intactos."""
    enviados = _Enviados()
    d = Despachante(enviados, intervalo=10)
    d.publica("resultado", {"texto": "Área ção → 50%\u2028fim"})
    d.para()
    assert enviados.scripts[0].isascii()
    assert enviados.eventos()[0]["dados"]["texto"] == "Área ção → 50%\u2028fim"


def test_despachante_envia_da_linha_dele_nunca_de_quem_publica():
    """Quem chama `evaluate_js` é só a linha do despachante: a linha de
    trabalho do lote publica e volta, sem esperar a página."""
    enviados = _Enviados()
    d = Despachante(enviados, intervalo=0.02)
    d.publica("resultado", {"id": 0})
    assert enviados.chegou.wait(2)
    d.para()
    assert set(enviados.linhas) == {gui_web.NOME_DA_LINHA}


def test_publicar_nunca_bloqueia_mesmo_com_a_pagina_presa():
    trava = threading.Event()

    def preso(_script):
        trava.wait(5)

    d = Despachante(preso, intervalo=0.01)
    d.publica("progresso", {"pct": 1})
    time.sleep(0.1)  # a linha do despachante está presa no envio
    inicio = time.monotonic()
    for i in range(100):
        d.publica("tentativa", {"n": i})
    assert time.monotonic() - inicio < 0.5
    trava.set()
    d.para()


def test_erro_no_envio_nao_mata_a_linha():
    chamadas: list[str] = []
    segundo = threading.Event()

    def falha_uma_vez(script):
        chamadas.append(script)
        if len(chamadas) == 1:
            raise RuntimeError("página recarregando")
        segundo.set()

    d = Despachante(falha_uma_vez, intervalo=0.02)
    d.publica("resultado", {"id": 0})
    time.sleep(0.15)
    d.publica("resultado", {"id": 1})
    assert segundo.wait(2), "a linha morreu no primeiro erro"
    d.para()


def test_evento_depois_do_fim_e_ignorado():
    enviados = _Enviados()
    d = Despachante(enviados, intervalo=10)
    d.para()
    d.publica("resultado", {"id": 0})
    assert enviados.scripts == []


# ---------- a ponte ----------


class _SessaoFalsa:
    def __init__(self) -> None:
        self.chamadas: list[tuple] = []
        self.ultima_pasta: Path | None = None
        self.encerrada = 0

    def comprimir(self, caminhos, opcoes):
        self.chamadas.append(("comprimir", caminhos, opcoes))
        return {"ok": True}

    def regras(self, converter):
        self.chamadas.append(("regras", converter))
        return {"alavancas": [], "conversao_possivel": True}

    def cancelar_lote(self):
        self.chamadas.append(("cancelar",))

    def encerrar(self):
        self.encerrada += 1

    def checar_ferramentas(self):
        return {"ok": True, "erro": None, "falta_gifsicle": False}

    def baixar_gifsicle(self):
        return {"ok": True, "erro": None}


class _JanelaFalsa:
    def __init__(self, escolhidos=None) -> None:
        self.escolhidos = escolhidos
        self.dialogos: list[tuple] = []
        self.scripts: list[str] = []

    def create_file_dialog(self, tipo, allow_multiple=False, file_types=()):
        self.dialogos.append((tipo, allow_multiple, file_types))
        return self.escolhidos

    def evaluate_js(self, script):
        self.scripts.append(script)


def _api(**kw):
    enviados = _Enviados()
    despachante = Despachante(enviados, intervalo=10)
    sessao = _SessaoFalsa()
    abertas: list[str] = []
    api = Api(sessao=sessao, despachante=despachante, abrir_no_sistema=abertas.append, **kw)
    return api, sessao, despachante, enviados, abertas


def test_a_pagina_so_enxerga_os_metodos_de_acao():
    """O pywebview expõe à página todo atributo público e desce nos objetos
    que achar. Uma sessão pública daria à página o `cancelar`, as
    ferramentas e o resto; por isso tudo o que é interno começa com `_`."""
    api, *_ = _api()
    publicos = sorted(n for n in dir(api) if not n.startswith("_"))
    assert publicos == sorted([
        "abrir_pasta", "baixar_gifsicle", "cancelar", "comprimir",
        "escolher_arquivos", "estado_inicial", "regras",
    ])
    assert all(callable(getattr(api, n)) for n in publicos)


def test_soltura_vira_caminhos_para_a_pagina():
    api, _sessao, despachante, enviados, _ = _api()
    api._ao_soltar({"dataTransfer": {"files": [
        {"name": "a.png", "pywebviewFullPath": r"C:\Área ção\a.png"},
        {"name": "b.gif", "pywebviewFullPath": r"C:\x\b.gif"},
    ]}})
    despachante.para()
    assert enviados.eventos() == [{
        "tipo": "soltou",
        "dados": {"caminhos": [r"C:\Área ção\a.png", r"C:\x\b.gif"], "sem_caminho": 0},
    }]


def test_soltura_sem_caminho_completo_e_contada_nao_perdida():
    """Arrastado de um navegador, o item não tem caminho no disco."""
    api, _sessao, despachante, enviados, _ = _api()
    api._ao_soltar({"dataTransfer": {"files": [
        {"name": "a.png"}, {"name": "b.png", "pywebviewFullPath": r"C:\b.png"},
    ]}})
    despachante.para()
    assert enviados.eventos()[0]["dados"] == {"caminhos": [r"C:\b.png"], "sem_caminho": 1}


def test_soltura_vazia_nao_quebra():
    api, _sessao, despachante, enviados, _ = _api()
    api._ao_soltar({})
    despachante.para()
    assert enviados.eventos()[0]["dados"] == {"caminhos": [], "sem_caminho": 0}


def test_comprimir_repassa_a_sessao_com_caminhos_em_texto():
    api, sessao, despachante, *_ = _api()
    assert api.comprimir([r"C:\a.png"], {"pct": "50"}) == {"ok": True}
    assert api.comprimir(None, None) == {"ok": True}
    despachante.para()
    assert sessao.chamadas == [
        ("comprimir", [r"C:\a.png"], {"pct": "50"}),
        ("comprimir", [], {}),
    ]


def test_escolher_arquivos_usa_a_janela_de_abrir_com_varios_e_o_filtro_de_imagens():
    api, _sessao, despachante, *_ = _api()
    janela = _JanelaFalsa(escolhidos=(r"C:\a.png", r"C:\b.gif"))
    api._liga_janela(janela)
    assert api.escolher_arquivos() == [r"C:\a.png", r"C:\b.gif"]
    tipo, varios, filtros = janela.dialogos[0]
    assert tipo == gui_web.DIALOGO_ABRIR and varios is True
    for extensao in ("*.gif", "*.png", "*.jpg", "*.jpeg", "*.webp"):
        assert extensao in filtros[0]
    despachante.para()


def test_escolher_cancelado_devolve_lista_vazia():
    api, _sessao, despachante, *_ = _api()
    api._liga_janela(_JanelaFalsa(escolhidos=None))
    assert api.escolher_arquivos() == []
    despachante.para()


def test_abrir_pasta_abre_so_a_do_ultimo_resultado(tmp_path):
    api, sessao, despachante, _env, abertas = _api()
    assert api.abrir_pasta() is False and abertas == []
    sessao.ultima_pasta = tmp_path
    assert api.abrir_pasta() is True and abertas == [str(tmp_path)]
    sessao.ultima_pasta = tmp_path / "sumiu"
    assert api.abrir_pasta() is False
    despachante.para()


def test_fechar_a_janela_encerra_a_sessao_e_deixa_fechar():
    api, sessao, despachante, *_ = _api()
    assert api._ao_fechar() is True
    assert sessao.encerrada == 1
    despachante.para()


def test_terminar_solta_a_janela_e_para_o_despachante():
    api, sessao, despachante, *_ = _api()
    api._liga_janela(_JanelaFalsa())
    api._termina()
    assert api._janela is None and sessao.encerrada == 1
    despachante.publica("resultado", {"id": 0})  # depois do fim: ignorado


def test_estado_inicial_traz_o_que_a_pagina_precisa(monkeypatch):
    monkeypatch.setattr(gui_web, "logo_em_data_url", lambda _c: "data:image/png;base64,AA")
    api, _sessao, despachante, *_ = _api()
    estado = api.estado_inicial()
    despachante.para()
    assert estado["versao"] == "1.0.0"
    assert [p["mb"] for p in estado["presets"]] == [10.0, 16.0, 5.0, 2.0]
    assert estado["ferramentas"]["ok"] is True
    assert estado["logo"].startswith("data:")
    assert set(estado["regras"]) == {"alavancas", "conversao_possivel"}


# ---------- abertura ----------


def test_sem_windows_10_explica_e_nao_abre(monkeypatch):
    avisos: list[str] = []
    monkeypatch.setattr(gui_web.webview2, "windows_suportado", lambda: False)
    monkeypatch.setattr(gui_web.webview2, "mostra_erro_windows_antigo", lambda: avisos.append("antigo"))
    assert gui_web.abre() == 2
    assert avisos == ["antigo"]


def test_sem_webview2_explica_e_nao_abre(monkeypatch):
    avisos: list[str] = []
    monkeypatch.setattr(gui_web.webview2, "windows_suportado", lambda: True)
    monkeypatch.setattr(gui_web.webview2, "versao_instalada", lambda: None)
    monkeypatch.setattr(gui_web.webview2, "mostra_erro_webview2", lambda: avisos.append("sem"))
    assert gui_web.abre() == 2
    assert avisos == ["sem"]


# ---------- a página ----------


def _texto(nome: str) -> str:
    return (WEB / nome).read_text(encoding="utf-8")


def test_a_pagina_tem_csp_sem_nada_inline():
    html = _texto("index.html")
    assert "Content-Security-Policy" in html and "script-src 'self'" in html
    assert "style=" not in html, "a CSP recusa estilo inline"
    assert re.search(r"<script(?![^>]*\bsrc=)", html) is None, "nenhum script embutido"
    assert "http://" not in html.replace("http://www.w3.org", "") and "https://" not in html


def test_nada_da_pagina_vem_da_internet():
    """O programa é offline: fontes, estilo e script são da própria pasta."""
    css = _texto("estilo.css")
    for url in re.findall(r"url\(\"?([^\")]+)", css):
        assert url.startswith("fonts/") or url.startswith("data:"), url
        if url.startswith("fonts/"):
            assert (WEB / url).is_file(), url


def test_as_fontes_vao_com_a_licenca():
    fontes = WEB / "fonts"
    assert (fontes / "OFL-Orbitron.txt").is_file() and (fontes / "OFL-Rajdhani.txt").is_file()


def test_nenhum_travessao_no_que_a_pessoa_le():
    for nome in ("index.html", "app.js"):
        for n, linha in enumerate(_texto(nome).splitlines(), 1):
            assert "\u2014" not in linha and "\u2013" not in linha, f"{nome}:{n}: {linha.strip()}"


def test_todo_id_que_o_js_procura_existe_no_html():
    html, js = _texto("index.html"), _texto("app.js")
    ids_html = set(re.findall(r'\bid="([^"]+)"', html))
    procurados = set(re.findall(r'\$\("#([\w-]+)', js))
    assert procurados - ids_html == set()


def test_o_js_so_chama_metodos_que_a_ponte_tem():
    js = _texto("app.js")
    chamados = set(re.findall(r"\bapi\.(\w+)\(", js))
    assert chamados and chamados <= {n for n in dir(Api) if not n.startswith("_")}


def test_o_js_trata_todo_evento_que_o_python_publica():
    """Um evento sem tratador some em silêncio na página."""
    js = _texto("app.js")
    tratados = set(re.findall(r"^\s{4}(\w+)\(d\) \{", js, re.M))
    publicados = {"soltou", "lote", "arquivo", "miniatura", "tentativa", "progresso",
                  "resultado", "erro_arquivo", "fim"}
    assert publicados <= tratados, publicados - tratados


def test_texto_de_fora_entra_sem_innerhtml():
    """Nome de arquivo e mensagem de erro entram por textContent: um arquivo
    chamado `<img onerror=...>.png` tem de aparecer como nome, não rodar."""
    assert "innerHTML" not in _texto("app.js")
    assert "insertAdjacentHTML" not in _texto("app.js")
