"""Verifica o pacote construído — o arquivo que o usuário baixa (Tarefa 4).

**Por que isto não olha arquivos dentro de `dist/`.** A Tarefa 4 foi escrita
supondo `onedir`, em que os binários, a página e os `.pyd` do Pillow ficam
como arquivos em `dist/comprime-ai/_internal/`. A medição da Tarefa 3 escolheu
`onefile` (2,0 s de abertura contra o limite de 10 s), e no `onefile` nada
disso existe como arquivo: `dist/` tem só o `.exe`, e o conteúdo só aparece
extraído no `_MEIPASS` enquanto o programa roda.

Então estes testes abrem o arquivo embutido do próprio `.exe` com o leitor do
PyInstaller, conferem o TOC e **extraem** o que precisam para uma pasta
temporária. Com isso cada afirmação é sobre o artefato da release, não sobre
um primo dele: a alternativa — construir o `onedir` e testar a árvore dele —
provaria coisas sobre um arquivo que ninguém vai baixar, e dependeria de os
dois modos saírem iguais da mesma spec para a conclusão valer.

Todos marcados `integration` e pulam com mensagem clara quando o pacote não
existe, para a suíte seguir verde numa máquina que não construiu nada.
"""

from __future__ import annotations

import importlib.util
import marshal
import os
import subprocess
import sys
import sysconfig
import time
from pathlib import Path

import pytest

from gifc import tools as gifc_tools
from gifc.compress import SUFIXO, Alvo, CompressError, compress_file
from gifc.ladder import Toggles
from gifc.probe import Formato
from gifc.tools import PROJECT_ROOT, Tools
from tests.imagens import captura_de_tela, foto
from tools.build import (
    ESSENCIAIS_DA_JANELA,
    NOME,
    _familia,
    _mata_arvore,
    _tem_janela,
    exe_do_pacote,
)

pytestmark = pytest.mark.integration

DIST = PROJECT_ROOT / "dist"
ASSET = exe_do_pacote(DIST, "onefile")

WEB_NO_CODIGO = PROJECT_ROOT / "gifc" / "web"
ARRASTO_OLE = PROJECT_ROOT / "tests" / "e2e" / "arrasto_ole.py"


def _no_pacote(relativo: str) -> str:
    """Dentro do arquivo embutido os nomes usam a barra invertida do Windows."""
    return relativo.replace("/", "\\")


def _por_que_nao_da() -> str | None:
    """A razão de pular, em português, ou None quando o pacote está lá."""
    if ASSET.is_file():
        return None
    pasta_onedir = exe_do_pacote(DIST, "onedir").parent
    if pasta_onedir.is_dir():
        return (
            f"em {DIST} está publicado o `onedir` ({pasta_onedir.name}/), e o "
            f"asset da release é o `onefile`. Rode "
            f"`python tools/build.py --modo onefile` para publicar o que estes "
            f"testes verificam."
        )
    return (
        f"o pacote não existe em {ASSET}. Rode `python tools/build.py` para "
        f"construí-lo (são ~70 MB e alguns minutos)."
    )


def _exige_pacote() -> None:
    motivo = _por_que_nao_da()
    if motivo:
        pytest.skip(motivo)


# ---------------------------------------------------------------- fixtures --


@pytest.fixture(scope="session")
def arquivo_embutido():
    """O leitor do arquivo que o PyInstaller embutiu no `.exe`."""
    _exige_pacote()
    from PyInstaller.archive.readers import CArchiveReader

    return CArchiveReader(str(ASSET))


@pytest.fixture(scope="session")
def toc(arquivo_embutido) -> dict:
    """Nome -> entrada, de tudo que viaja dentro do `.exe`."""
    return arquivo_embutido.toc


@pytest.fixture(scope="session")
def pyz(arquivo_embutido):
    """O arquivo de módulos Python (`PYZ.pyz`) de dentro do `.exe`."""
    return arquivo_embutido.open_embedded_archive("PYZ.pyz")


@pytest.fixture(scope="session")
def extraido(arquivo_embutido, toc, pyz, tmp_path_factory) -> Path:
    """O conteúdo do `.exe` que os testes precisam, extraído para o disco.

    Extrai os três binários e o Pillow inteiro: os
    `.pyd` de codec saem do arquivo embutido e os módulos Python saem do PYZ,
    remontados como `.pyc` para que o `import` normal os encontre. Custa meio
    segundo (o ffmpeg é 132 MB descomprimidos) e vale por sessão.
    """
    destino = tmp_path_factory.mktemp("pacote-extraido")

    for nome in (f"{f}.exe" for f in ("ffmpeg", "gifsicle", "oxipng")):
        (destino / nome).write_bytes(arquivo_embutido.extract(nome))

    for nome in toc:
        norm = nome.replace("\\", "/")
        if norm.startswith("PIL/"):
            alvo = destino / norm
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_bytes(arquivo_embutido.extract(nome))

    PACOTE = 1  # PYZ_ITEM_PKG, do carregador do PyInstaller
    for nome, entrada in pyz.toc.items():
        if nome != "PIL" and not nome.startswith("PIL."):
            continue
        partes = nome.split(".")
        if entrada[0] == PACOTE:
            alvo = destino.joinpath(*partes) / "__init__.pyc"
        else:
            alvo = destino.joinpath(*partes[:-1]) / f"{partes[-1]}.pyc"
        alvo.parent.mkdir(parents=True, exist_ok=True)
        # Cabeçalho de `.pyc` sem fonte ao lado: mágica + flags/mtime/tamanho
        # zerados. Sem `.py` por perto, nada disso é conferido na carga.
        alvo.write_bytes(
            importlib.util.MAGIC_NUMBER + b"\0" * 12 + marshal.dumps(pyz.extract(nome))
        )

    return destino


@pytest.fixture(scope="session")
def ferramentas_do_pacote(extraido) -> Tools:
    """`Tools` apontando para os binários que vieram de dentro do `.exe`."""
    return Tools(
        ffmpeg=str(extraido / "ffmpeg.exe"),
        gifsicle=str(extraido / "gifsicle.exe"),
        oxipng=str(extraido / "oxipng.exe"),
    )


@pytest.fixture
def sem_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """`PATH` vazio: o que funcionar aqui funcionou com o que veio no pacote.

    Sem isto, um teste passaria numa máquina que tem ffmpeg instalado mesmo
    que o empacotamento tivesse esquecido o binário — provaria o ambiente de
    quem construiu, não o pacote.
    """
    monkeypatch.setenv("PATH", "")


def amostra(formato: Formato, pasta: Path, ffmpeg: str, nome: str = "amostra") -> Path:
    """Um arquivo real de `formato` em `pasta`."""
    pasta.mkdir(parents=True, exist_ok=True)
    if formato is Formato.GIF:
        destino = pasta / f"{nome}.gif"
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-f", "lavfi",
             "-i", "testsrc=size=64x64:rate=10:duration=1", str(destino)],
            check=True, capture_output=True,
        )
        return destino
    if formato is Formato.PNG:
        destino = pasta / f"{nome}.png"
        captura_de_tela(400, 300).save(destino, "PNG", optimize=True)
        return destino
    if formato is Formato.JPEG:
        destino = pasta / f"{nome}.jpg"
        foto(320, 240).save(destino, "JPEG", quality=95)
        return destino
    destino = pasta / f"{nome}.webp"
    foto(320, 240).save(destino, "WEBP", quality=90)
    return destino


# ------------------------------------------------- o que viaja no artefato --


def test_o_asset_publicado_e_o_onefile() -> None:
    """`--modo ambos` deixa em `dist/` só o último modo construído.

    O asset da release é o `.exe` único; achar a pasta do `onedir` aqui
    significa que o build terminou publicando o modo errado.
    """
    _exige_pacote()
    assert ASSET.is_file()
    assert not exe_do_pacote(DIST, "onedir").parent.is_dir(), (
        f"{DIST} tem a pasta do onedir publicada junto; o asset da release é "
        f"{ASSET.name}"
    )


def test_os_tres_binarios_estao_no_pacote(toc) -> None:
    for nome in ("ffmpeg.exe", "gifsicle.exe", "oxipng.exe"):
        assert nome in toc, f"{nome} não está dentro de {ASSET.name}"


def test_o_ffmpeg_do_pacote_e_o_build_fixado(toc) -> None:
    """O tamanho descomprimido tem de ser o do binário que `tools.py` fixa.

    "O pacote que você testou tem de ser o pacote que o cliente recebe": um
    ffmpeg diferente do fixado passaria nos testes de comportamento e ainda
    assim seria outro programa.
    """
    _, _, descomprimido, _, _ = toc["ffmpeg.exe"]
    assert descomprimido == gifc_tools.FFMPEG_SIZE


def test_a_pagina_da_janela_vai_no_pacote_e_e_a_do_codigo(arquivo_embutido, toc) -> None:
    """A janela é a página em `gifc/web`. Ela tem de estar no `.exe` no lugar
    em que o `gui_web` a procura, e tem de ser A MESMA do código: um build
    feito antes de uma mudança na página publicaria a página velha."""
    arquivos = [p for p in WEB_NO_CODIGO.rglob("*") if p.is_file()]
    assert arquivos
    for fonte in arquivos:
        relativo = "gifc/web/" + fonte.relative_to(WEB_NO_CODIGO).as_posix()
        nome = _no_pacote(relativo)
        assert nome in toc, f"{relativo} não está no {ASSET.name}"
        assert arquivo_embutido.extract(nome) == fonte.read_bytes(), (
            f"{relativo} no pacote é diferente do código: reconstrua o .exe"
        )


@pytest.mark.parametrize(
    "relativo", [r for r, _ in ESSENCIAIS_DA_JANELA if not r.startswith("gifc/")]
)
def test_webview2_e_a_ponte_com_o_dotnet_vao_no_pacote(toc, relativo) -> None:
    """Sem estas DLLs o WebView2 não carrega ou a ponte com o .NET não sobe,
    e a janela não abre na máquina de quem baixou."""
    assert _no_pacote(relativo) in toc, f"{relativo} não está no {ASSET.name}"


def test_o_tk_nao_vai_no_pacote(toc, pyz) -> None:
    """A interface é web: o Tk, o Tcl e o tkinterdnd2 saíram, e com eles o
    peso que carregavam. Se voltarem, alguém está importando o tkinter."""
    assert not any(n.startswith("tkinter") for n in pyz.toc), "o tkinter voltou ao PYZ"
    tcl_tk = [n for n in toc if "_tkinter" in n or n.startswith(("_tcl_data", "_tk_data", "tcl8", "tk8"))]
    assert tcl_tk == [], tcl_tk[:5]
    assert not any("tkinterdnd2" in n for n in toc)


def test_os_plugins_de_formato_do_pillow_estao_no_pyz(pyz) -> None:
    """Os quatro formatos da v1, cada um com o módulo que o decodifica."""
    for plugin in (
        "PIL.GifImagePlugin",
        "PIL.PngImagePlugin",
        "PIL.JpegImagePlugin",
        "PIL.WebPImagePlugin",
    ):
        assert plugin in pyz.toc, f"{plugin} não está no PYZ de {ASSET.name}"


def test_pillow_do_pacote_tem_os_codecs_em_runtime(extraido, toc) -> None:
    """Review Focus 5, em runtime e não por inventário.

    Importa o Pillow **do pacote** (os `.pyd` do arquivo embutido mais os
    módulos do PYZ) num interpretador separado e codifica de verdade nos
    quatro formatos. O WebP é o que mais some no empacotamento e falharia só
    em tempo de execução, num formato só — o tipo de defeito que nenhum
    inventário de arquivos pega, porque o arquivo pode estar lá e não carregar.

    O `assert` sobre `PIL.__file__` é o que torna o teste honesto: sem ele, o
    subprocesso poderia estar usando o Pillow instalado nesta máquina.
    """
    sufixo = sysconfig.get_config_var("EXT_SUFFIX")
    if f"PIL\\_webp{sufixo}" not in toc:
        pytest.skip(
            f"o pacote foi construído para outro Python (não achei "
            f"PIL\\_webp{sufixo} dentro dele); rode o build com este "
            f"interpretador antes"
        )

    codigo = f"""
import io, sys
sys.path.insert(0, {str(extraido)!r})
import PIL
assert PIL.__file__.startswith({str(extraido)!r}), PIL.__file__
from PIL import Image, features
for formato in ("WEBP", "JPEG", "PNG", "GIF"):
    alvo = io.BytesIO()
    Image.new("RGB", (16, 16), (1, 2, 3)).save(alvo, formato)
    assert alvo.getvalue(), formato
    Image.open(io.BytesIO(alvo.getvalue())).load()
print("webp", features.check("webp"))
print("jpg", features.check_codec("jpg"))
print("zlib", features.check_codec("zlib"))
print("arquivo", PIL.__file__)
"""
    r = subprocess.run(
        [sys.executable, "-c", codigo], capture_output=True, text=True
    )
    assert r.returncode == 0, f"o Pillow do pacote não rodou:\n{r.stderr[-2000:]}"
    assert "webp True" in r.stdout, r.stdout
    assert "jpg True" in r.stdout, r.stdout
    assert "zlib True" in r.stdout, r.stdout


VERSAO_FIXADA = {
    "ffmpeg.exe": ("-hide_banner", "-version", "n9.0"),
    "gifsicle.exe": ("--version", None, "Gifsicle 1.95"),
    "oxipng.exe": ("--version", None, "oxipng 10.2.1"),
}


@pytest.mark.parametrize("binario", sorted(VERSAO_FIXADA))
def test_os_binarios_do_pacote_rodam_nas_versoes_fixadas(
    binario: str, extraido: Path, sem_path: None
) -> None:
    """Rodam, e são as versões que o projeto fixou.

    Estar no TOC não é estar funcionando: binário truncado na montagem ou
    compilado para outra arquitetura aparece no inventário e só falha no
    primeiro uso, na máquina de quem baixou. E conferir a versão é o que
    sustenta "o pacote que você testou é o pacote que o cliente recebe" — um
    gifsicle diferente passaria em todos os testes de comportamento e ainda
    assim seria outro programa.
    """
    primeiro, segundo, esperado = VERSAO_FIXADA[binario]
    comando = [str(extraido / binario), primeiro]
    if segundo:
        comando.append(segundo)
    r = subprocess.run(comando, capture_output=True, text=True, errors="replace")
    saida = r.stdout + r.stderr
    assert esperado in saida, f"{binario} respondeu: {saida[:300]!r}"


def test_o_ffmpeg_do_pacote_tem_os_filtros_de_paleta(
    extraido: Path, sem_path: None
) -> None:
    """O pipeline de GIF é `palettegen`/`paletteuse`; o plano manda não supor.

    A Tarefa 2 conferiu isto no binário de `bin/`. Aqui é no que viajou dentro
    do `.exe`, que é o que o usuário executa.
    """
    r = subprocess.run(
        [str(extraido / "ffmpeg.exe"), "-hide_banner", "-filters"],
        capture_output=True, text=True, errors="replace",
    )
    saida = r.stdout + r.stderr
    assert "palettegen" in saida
    assert "paletteuse" in saida


def test_o_ffmpeg_do_pacote_e_o_build_lgpl(extraido: Path, sem_path: None) -> None:
    """O pacote declara ffmpeg LGPL; o binário tem de ser esse.

    `--enable-gpl` presente tornaria falsa a seção de licenças da release. O
    pacote inteiro segue GPL por causa do gifsicle, mas o que se afirma sobre
    cada dependência tem de ser verdade sobre o arquivo entregue.
    """
    r = subprocess.run(
        [str(extraido / "ffmpeg.exe"), "-hide_banner", "-version"],
        capture_output=True, text=True, errors="replace",
    )
    saida = r.stdout + r.stderr
    assert "--enable-version3" in saida, "não achei a marca do build LGPL"
    assert "--enable-gpl" not in saida, "este é um build GPL, não o LGPL fixado"


# --------------------------------------------- comportamento, com o pacote --


@pytest.mark.slow
@pytest.mark.parametrize("formato", list(Formato))
def test_comprime_cada_formato_usando_so_os_binarios_do_pacote(
    formato: Formato, tmp_path: Path, ferramentas_do_pacote: Tools, sem_path: None
) -> None:
    """Os quatro formatos, com `PATH` vazio e os binários vindos do `.exe`."""
    src = amostra(formato, tmp_path, ferramentas_do_pacote.ffmpeg)
    resultado = compress_file(src, Alvo.relativo(50), Toggles(), ferramentas_do_pacote)
    assert resultado.dst.is_file()
    assert resultado.final_bytes < resultado.original_bytes
    assert resultado.formato_entrada is formato


@pytest.mark.slow
@pytest.mark.parametrize("formato", [Formato.GIF, Formato.PNG])
def test_comprime_em_caminho_com_acentos_e_espacos(
    formato: Formato, tmp_path: Path, ferramentas_do_pacote: Tools, sem_path: None
) -> None:
    """Review Focus 1: a área de trabalho do dono do projeto tem acento.

    GIF e PNG porque são os dois que passam o caminho para um binário
    externo por linha de comando (ffmpeg, gifsicle, oxipng); JPEG e WebP são
    Pillow puro e não arriscam a codificação do ambiente do subprocesso.
    """
    pasta = tmp_path / "Área de Trabalho ção" / "com espaços e ação"
    src = amostra(formato, pasta, ferramentas_do_pacote.ffmpeg)
    resultado = compress_file(src, Alvo.relativo(50), Toggles(), ferramentas_do_pacote)
    assert resultado.dst.is_file()
    assert resultado.final_bytes < resultado.original_bytes
    assert "ção" in str(resultado.dst)


@pytest.mark.slow
def test_caminho_longo_proximo_do_limite_do_windows(
    tmp_path: Path, ferramentas_do_pacote: Tools, sem_path: None
) -> None:
    """Review Focus 2: erro claro em português, não `OSError` cru.

    O gatilho é o sufixo: um nome de 252 caracteres é aceito como entrada e o
    destino, com `_comprimido`, passa dos 255 que o NTFS permite por
    componente de caminho. Esse limite não depende do `LongPathsEnabled` do
    registro — é por isso que o teste mede o componente e não o caminho
    inteiro: nesta máquina a chave está ligada e caminhos de 591 caracteres
    funcionam nos quatro formatos, então um teste "perto dos 260" passaria
    aqui e esconderia o defeito.

    Este é o teste de pacote; o mesmo defeito tem cobertura mais fina em
    `tests/test_compress.py` (a sondagem do destino, a ordem em relação à
    codificação e as duas redes de segurança). Aqui o que se verifica é que
    o comportamento chega inteiro ao caminho que usa os binários do `.exe`.
    """
    nome = "a" * (255 - len(SUFIXO) - len(".png") + 1)
    src = tmp_path / f"{nome}.png"
    captura_de_tela(200, 150).save(src, "PNG", optimize=True)
    assert len(src.name) <= 255, "a entrada tem de ser aceitável"

    with pytest.raises(CompressError) as erro:
        compress_file(src, Alvo.relativo(50), Toggles(), ferramentas_do_pacote)
    msg = str(erro.value)
    assert "mais curto" in msg, f"não diz o que fazer: {msg}"
    assert "WinError" not in msg and "Errno" not in msg, (
        f"texto do sistema vazou para a interface: {msg}"
    )
    assert not list(tmp_path.glob(f"*{SUFIXO}*")), (
        "sobrou arquivo de destino depois da falha"
    )


# --------------------------------------------------------- o executável abre --


@pytest.mark.slow
def test_executavel_abre_sem_crash() -> None:
    """Lança o asset, confirma janela viva, encerra a árvore e confere.

    O plano pedia "processo vivo e stderr sem traceback". Com `--noconsole`
    não há stderr observável: o PyInstaller não anexa console, e um traceback
    de inicialização iria para uma caixa de diálogo do Windows, não para um
    descritor que o teste possa ler. A substituição é mais forte que ler
    stderr: exige **janela visível** com o título certo, o que só acontece se
    a importação, o pywebview, o WebView2 e a construção da janela inteira
    tiverem passado. Um processo que vive mas falhou na inicialização não tem
    janela; um que crashou não tem processo.
    """
    _exige_pacote()
    processo = subprocess.Popen([str(ASSET)], cwd=str(ASSET.parent))
    familia_vista: set[int] = {processo.pid}
    try:
        limite = time.monotonic() + 120
        while time.monotonic() < limite:
            familia_vista = _familia(processo.pid)
            if _tem_janela(familia_vista):
                break
            assert processo.poll() is None or familia_vista != {processo.pid}, (
                f"o {ASSET.name} encerrou com código {processo.returncode} "
                f"antes de abrir janela"
            )
            time.sleep(0.05)
        else:
            pytest.fail(f"o {ASSET.name} não abriu janela em 120 s")

        # Fica de pé depois de aberto, e não fecha sozinho um segundo depois.
        time.sleep(2.0)
        assert _tem_janela(_familia(processo.pid)), (
            "a janela desapareceu depois de abrir"
        )
        assert _titulos(_familia(processo.pid)) == ["Comprime Aí"]
    finally:
        for alvo in sorted(familia_vista | _familia(processo.pid) | {processo.pid}):
            _mata_arvore(alvo)
        processo.wait(timeout=30)

    assert processo.poll() is not None
    assert not _tem_janela(_familia(processo.pid)), (
        "sobrou janela do app depois do encerramento"
    )


def _titulos(pids: set[int]) -> list[str]:
    """Títulos das janelas de topo visíveis dos `pids`."""
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.windll.user32
    achados: list[str] = []
    CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visita(hwnd: int, _lparam: int) -> bool:
        dono = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(dono))
        if dono.value in pids and u32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(hwnd, buf, 256)
            if buf.value:
                achados.append(buf.value)
        return True

    u32.EnumWindows(CALLBACK(visita), 0)
    return achados


def test_o_nome_do_pacote_e_o_esperado() -> None:
    """Guarda contra renomear o executável sem atualizar quem o procura."""
    assert ASSET.name == f"{NOME}.exe"
    assert os.name == "nt", "o pacote é win64; estes testes não valem fora dele"


# ---------- o arquivo de licenças não pode mentir sobre o pacote ----------


def test_third_party_licenses_declara_as_versoes_que_estao_no_pacote(
    extraido: Path, pyz, sem_path: None
) -> None:
    """`THIRD-PARTY-LICENSES.md` é documento de licença, não anotação.

    A obrigação que vem com a GPL e a LGPL é identificar a versão exata que foi
    redistribuída. Um número que envelheceu ali não é imprecisão de
    documentação — é a identificação errada do que o usuário recebeu. Então as
    versões saem do pacote e são conferidas contra o arquivo, em vez de
    copiadas na mão uma vez e esquecidas.
    """
    doc = (PROJECT_ROOT / "THIRD-PARTY-LICENSES.md").read_text(encoding="utf-8")

    declaradas: dict[str, str] = {}
    for binario, (primeiro, segundo, _) in VERSAO_FIXADA.items():
        comando = [str(extraido / binario), primeiro]
        if segundo:
            comando.append(segundo)
        r = subprocess.run(comando, capture_output=True, text=True, errors="replace")
        saida = (r.stdout + r.stderr).splitlines()[0].strip()
        declaradas[binario] = saida

    # ffmpeg: "ffmpeg version n9.0.2-47-g... Copyright ..." -> só a versão
    ffmpeg = declaradas["ffmpeg.exe"].split()[2]
    assert ffmpeg in doc, f"o arquivo de licenças não cita o ffmpeg {ffmpeg}"

    # gifsicle: "LCDF Gifsicle 1.95"
    assert declaradas["gifsicle.exe"] in doc, declaradas["gifsicle.exe"]

    # oxipng: "oxipng 10.2.1"
    assert declaradas["oxipng.exe"] in doc, declaradas["oxipng.exe"]

    espaco: dict = {}
    exec(pyz.extract("PIL._version"), espaco)  # noqa: S102 - código do próprio pacote
    pillow = espaco["__version__"]
    assert f"Pillow {pillow}" in doc, f"o arquivo de licenças não cita o Pillow {pillow}"


def test_third_party_licenses_nao_chama_o_gifsicle_de_gpl2_ou_posterior() -> None:
    """O upstream diz "Version 2 (and only Version 2)".

    Chamar de "GPL-2+" inverte a consequência que importa: GPL-2-ou-posterior
    conviveria com a GPL-3 do nosso código numa obra combinada, e GPL-2-somente
    não. O plano original trazia esse erro; este teste impede que ele volte.
    """
    doc = (PROJECT_ROOT / "THIRD-PARTY-LICENSES.md").read_text(encoding="utf-8")
    assert "somente a versão 2" in doc
    for errado in ("GPL-2+", "GPL 2+", "GPL-2.0-or-later", "GPL-2 ou posterior"):
        assert errado not in doc, f"{errado!r} está no arquivo de licenças"


def test_arrastar_arquivos_para_o_exe_comprime_os_quatro_formatos(tmp_path) -> None:
    """O caminho inteiro, no arquivo que o usuário baixa.

    Abre o `.exe`, arrasta para a janela dele os quatro formatos pelo OLE
    (o objeto de dados do shell do Windows, o mesmo que o Explorer entrega) e
    espera os comprimidos aparecerem no disco, ao lado dos originais. A pasta
    tem acento e espaço, que é onde caminhos costumam quebrar.
    """
    _exige_pacote()
    sys.path.insert(0, str(ARRASTO_OLE.parent))
    import amostras  # noqa: E402 - de tests/e2e

    pasta = tmp_path / "Área de Trabalho ção"
    arquivos = amostras.quatro_formatos(pasta)
    originais = {a: a.read_bytes() for a in arquivos}

    def saidas() -> dict:
        return {a: list(a.parent.glob(a.stem + "_comprimido*")) for a in arquivos}

    vigia = _VigiaDeTerminais()
    processo = subprocess.Popen([str(ASSET)], cwd=str(ASSET.parent))
    familia: set[int] = {processo.pid}
    try:
        limite = time.monotonic() + 120
        while not _tem_janela(_familia(processo.pid)):
            assert time.monotonic() < limite, f"o {ASSET.name} não abriu janela"
            time.sleep(0.1)
        familia = _familia(processo.pid)
        time.sleep(1.5)  # a página carregando por trás da janela já aberta
        vigia.comeca()
        r = subprocess.run(
            [sys.executable, str(ARRASTO_OLE), "Comprime Aí", *map(str, arquivos)],
            capture_output=True, text=True, timeout=90,
        )
        assert r.returncode == 0, r.stderr[-2000:]
        limite = time.monotonic() + 180
        while not all(saidas().values()):
            assert time.monotonic() < limite, {a.name: v for a, v in saidas().items()}
            time.sleep(0.5)
        time.sleep(1.0)  # o último arquivo terminando de ser escrito
    finally:
        terminais = vigia.para()
        for alvo in sorted(familia | _familia(processo.pid) | {processo.pid}):
            _mata_arvore(alvo)
        processo.wait(timeout=30)

    # O .exe não tem console: sem CREATE_NO_WINDOW, cada ffmpeg/gifsicle/
    # oxipng que ele lança abre uma janela de terminal na tela da pessoa.
    assert terminais == [], f"janelas de terminal abriram durante a compressão: {terminais}"

    for original, feitos in saidas().items():
        assert len(feitos) == 1, feitos
        assert feitos[0].stat().st_size < len(originais[original]), feitos[0].name
        assert original.read_bytes() == originais[original], f"{original.name} foi alterado"


class _VigiaDeTerminais:
    """Anota as janelas de terminal que aparecem enquanto o `.exe` trabalha.

    Uma janela de terminal pertence ao terminal (conhost ou Windows Terminal),
    não ao ffmpeg, então a vigia não filtra por processo: anota toda janela
    visível dessas classes que não existia quando ela começou.
    """

    CLASSES = ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow")

    def __init__(self) -> None:
        import threading

        self._parar = threading.Event()
        self._vistas: set[tuple[int, str]] = set()
        self._antes: set[int] = set()
        self._linha = threading.Thread(target=self._laco, daemon=True)

    def _visiveis(self) -> list[tuple[int, str]]:
        import win32gui

        achadas: list[tuple[int, str]] = []

        def cb(h, _):
            if win32gui.IsWindowVisible(h) and win32gui.GetClassName(h) in self.CLASSES:
                achadas.append((h, win32gui.GetClassName(h)))
            return True

        win32gui.EnumWindows(cb, None)
        return achadas

    def comeca(self) -> None:
        self._antes = {h for h, _ in self._visiveis()}
        self._linha.start()

    def _laco(self) -> None:
        while not self._parar.is_set():
            for h, classe in self._visiveis():
                if h not in self._antes:
                    self._vistas.add((h, classe))
            time.sleep(0.01)

    def para(self) -> list[tuple[int, str]]:
        self._parar.set()
        if self._linha.is_alive():
            self._linha.join(timeout=2)
        return sorted(self._vistas)
