"""Testes da lógica da janela (`gifc.interface`), sem tela nenhuma.

As funções puras vieram do `test_app.py` da janela Tk com as mesmas
afirmações. O que era teste de widget virou teste da `Sessao`: o que a
janela fazia com um clique, a sessão faz com um dicionário de opções, e
o que ela mostrava, ela publica como evento.
"""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass, fields
from pathlib import Path

import pytest

from gifc.compress import Alvo, CompressResult
from gifc.formatos import gif, jpeg, png, webp
from gifc.formatos.gif import Params
from gifc.interface import (
    EXTENSOES_ACEITAS,
    MB,
    PRESETS,
    TENTATIVAS_ESPERADAS_POR_ARQUIVO,
    Sessao,
    _alavancas_aplicaveis,
    _conversao_possivel,
    _descrever_params,
    _filtrar_caminhos,
    _formatos_dos_arquivos,
    _mb,
    _parse_alvo_mb,
    _parse_alvo_pct,
    _texto_alvo_nao_atingido,
    _texto_resultado,
    _texto_tentativa,
    alvo_das_opcoes,
    miniatura,
    resultado_para_tela,
)
from gifc.ladder import ALAVANCAS, Toggles
from gifc.probe import Formato
from gifc.search import Attempt, Cancelled
from gifc.tools import DownloadError, MissingToolError, Tools


# ---------- _mb ----------


def test_mb_zero():
    assert _mb(0) == "0,0 KB"


def test_mb_um_mb_exato():
    assert _mb(MB) == "1,00 MB"


def test_mb_fracionario():
    assert _mb(int(2.5 * MB)) == "2,50 MB"


def test_mb_arredonda():
    assert _mb(int(1.005 * MB)) in ("1,00 MB", "1,01 MB")


@pytest.mark.parametrize(
    "n, esperado",
    [(0, "0,0 KB"), (512, "0,5 KB"), (8_500, "8,3 KB"), (MB, "1,00 MB")],
)
def test_mb_e_adaptativo_e_usa_virgula(n, esperado):
    assert _mb(n) == esperado


# ---------- leitura do alvo ----------


def test_parse_alvo_inteiro():
    assert _parse_alvo_mb("10") == 10 * MB


def test_parse_alvo_decimal_com_ponto():
    assert _parse_alvo_mb("2.5") == int(2.5 * MB)


def test_parse_alvo_decimal_com_virgula():
    assert _parse_alvo_mb("2,5") == int(2.5 * MB)


def test_parse_alvo_com_espacos():
    assert _parse_alvo_mb("  8  ") == 8 * MB


@pytest.mark.parametrize(
    "texto",
    ["", "   ", "0", "0,0", "-5", "-1.5", "abc", "dez", "1,2,3"],
)
def test_parse_alvo_invalido_levanta_value_error(texto):
    with pytest.raises(ValueError):
        _parse_alvo_mb(texto)


@pytest.mark.parametrize("texto", ["abc", "dez", "1,2,3"])
def test_texto_nao_numerico_no_mb_explica_em_portugues(texto):
    """Antes vazava o `could not convert string to float` do Python."""
    with pytest.raises(ValueError, match="MB maior que zero"):
        _parse_alvo_mb(texto)


@pytest.mark.parametrize(
    "texto, esperado",
    [("50", 50.0), ("37,5", 37.5), ("37.5", 37.5), ("  100 ", 100.0)],
)
def test_parse_alvo_pct_aceita_numero_com_virgula_ou_ponto(texto, esperado):
    assert _parse_alvo_pct(texto) == esperado


@pytest.mark.parametrize("texto", ["inf", "-inf", "nan", "1e400"])
def test_parse_alvo_mb_recusa_o_nao_finito_em_portugues(texto):
    with pytest.raises(ValueError, match="MB maior que zero"):
        _parse_alvo_mb(texto)


@pytest.mark.parametrize("texto", ["", "  ", "abc", "0", "-5", "101", "nan"])
def test_parse_alvo_pct_recusa_o_invalido(texto):
    with pytest.raises(ValueError):
        _parse_alvo_pct(texto)


@pytest.mark.parametrize("texto", ["abc", "x%"])
def test_texto_nao_numerico_no_pct_explica_em_portugues(texto):
    with pytest.raises(ValueError, match="percentual"):
        _parse_alvo_pct(texto)


def test_alvo_das_opcoes_le_so_o_campo_do_modo_ativo():
    """Lixo no campo do modo inativo não pode impedir o lote."""
    assert alvo_das_opcoes({"modo": "relativo", "pct": "50", "mb": "lixo"}) == Alvo.relativo(50)
    assert alvo_das_opcoes({"modo": "absoluto", "pct": "lixo", "mb": "16"}) == Alvo.absoluto(16 * MB)


def test_presets_sao_os_da_janela_antiga_em_mb():
    assert [v for _, v in PRESETS] == [10.0, 16.0, 5.0, 2.0]
    assert [r for r, _ in PRESETS][:2] == ["Discord 10", "WhatsApp 16"]


# ---------- filtragem de caminhos ----------


def _criar(tmp_path: Path, *nomes: str) -> list[Path]:
    caminhos = []
    for nome in nomes:
        p = tmp_path / nome
        p.write_bytes(b"x")
        caminhos.append(p)
    return caminhos


def test_extensoes_aceitas_sao_exatamente_as_cinco():
    assert EXTENSOES_ACEITAS == {".gif", ".png", ".jpg", ".jpeg", ".webp"}


def test_extensoes_aceitas_incluem_os_quatro_formatos(tmp_path):
    caminhos = _criar(tmp_path, "a.gif", "b.png", "c.jpg", "d.jpeg", "e.webp")
    aceitos, ignorados = _filtrar_caminhos(caminhos)
    assert aceitos == caminhos
    assert ignorados == 0


def test_extensao_e_aceita_sem_diferenciar_maiusculas(tmp_path):
    caminhos = _criar(tmp_path, "A.GIF", "B.PNG", "C.JPG", "D.JPEG", "E.WebP")
    aceitos, ignorados = _filtrar_caminhos(caminhos)
    assert aceitos == caminhos
    assert ignorados == 0


@pytest.mark.parametrize("nome", ["nota.txt", "foto.bmp", "scan.tiff", "sem_extensao"])
def test_extensao_nao_suportada_e_recusada(tmp_path, nome):
    aceitos, ignorados = _filtrar_caminhos(_criar(tmp_path, nome))
    assert aceitos == []
    assert ignorados == 1


def test_pasta_e_arquivo_inexistente_sao_recusados(tmp_path):
    pasta = tmp_path / "pasta.png"
    pasta.mkdir()
    fantasma = tmp_path / "fantasma.png"
    aceitos, ignorados = _filtrar_caminhos([pasta, fantasma])
    assert aceitos == []
    assert ignorados == 2


def test_filtragem_mistura_e_conta_so_os_recusados(tmp_path):
    caminhos = _criar(tmp_path, "a.png", "b.txt", "c.jpg", "d.bmp", "e.webp")
    aceitos, ignorados = _filtrar_caminhos(caminhos)
    assert [p.name for p in aceitos] == ["a.png", "c.jpg", "e.webp"]
    assert ignorados == 2


def test_formatos_por_extensao():
    assert _formatos_dos_arquivos(
        [Path("a.GIF"), Path("b.jpeg"), Path("c.jpg"), Path("d.webp"), Path("e.png")]
    ) == {Formato.GIF, Formato.JPEG, Formato.WEBP, Formato.PNG}


# ---------- quais alavancas valem para o que foi solto ----------


def test_so_png_nao_tem_framerate_nem_lossy():
    assert _alavancas_aplicaveis({Formato.PNG}, False) == {"palette", "scale"}


def test_gif_tem_todas_as_alavancas():
    assert _alavancas_aplicaveis({Formato.GIF}, False) == set(ALAVANCAS)


def test_jpeg_e_webp_so_tem_escala():
    for f in (Formato.JPEG, Formato.WEBP):
        assert _alavancas_aplicaveis({f}, False) == {"scale"}


def test_png_convertido_para_webp_perde_a_paleta():
    """A decisão segue o formato de SAÍDA: com a conversão, o PNG percorre a
    escada de WebP, que não tem coluna de cores."""
    assert _alavancas_aplicaveis({Formato.PNG}, True) == {"scale"}


@pytest.mark.parametrize("ordem", [
    [Formato.PNG, Formato.GIF], [Formato.GIF, Formato.PNG],
], ids=["png-primeiro", "gif-primeiro"])
@pytest.mark.parametrize("converter", [False, True])
def test_alavancas_de_um_lote_misto_sao_a_uniao_em_qualquer_ordem(ordem, converter):
    """Recebe LISTAS, de propósito: com um `set` de enum a ordem de iteração
    muda com o PYTHONHASHSEED, e um `=` no lugar de `|=` só falharia em parte
    das execuções. Com a ordem explícita, os dois sentidos são exercitados
    sempre: o resultado é a união, não o da última entrada."""
    assert _alavancas_aplicaveis(ordem, converter) == set(ALAVANCAS)


@pytest.mark.parametrize("ordem", [
    [Formato.PNG, Formato.JPEG], [Formato.JPEG, Formato.PNG],
], ids=["png-primeiro", "jpeg-primeiro"])
def test_uniao_de_png_e_jpeg_sem_conversao_inclui_a_paleta(ordem):
    """PNG tem paleta, JPEG não: a união tem, em qualquer ordem."""
    assert _alavancas_aplicaveis(ordem, False) == {"palette", "scale"}


def test_nada_solto_nao_restringe_nada():
    assert _alavancas_aplicaveis(set(), False) == set(ALAVANCAS)
    assert _conversao_possivel(set()) is True


@pytest.mark.parametrize(
    "entradas, esperado",
    [
        ({Formato.GIF}, False),
        ({Formato.WEBP}, False),
        ({Formato.PNG}, True),
        ({Formato.JPEG}, True),
        ({Formato.GIF, Formato.PNG}, True),
        ({Formato.GIF, Formato.WEBP}, False),
    ],
)
def test_conversao_so_e_possivel_com_png_ou_jpeg(entradas, esperado):
    assert _conversao_possivel(entradas) is esperado


# ---------- texto das tentativas ----------


def test_tentativa_bem_sucedida_mostra_o_tamanho():
    a = Attempt(
        index=3, params=Params(colors=128, lossy=30, scale_pct=100, fps=None),
        size_bytes=int(1.5 * MB),
    )
    texto = _texto_tentativa(a, total=10)
    assert "1,50 MB" in texto
    assert "falhou" not in texto


def test_tentativa_que_falhou_mostra_a_mensagem_nao_um_tamanho():
    """Regressão: um degrau que falhou não pode aparecer como um arquivo de
    8796093022208.00 MB; o sentinela FALHOU (sys.maxsize) nunca chega como
    tamanho na tela. A mensagem de `Attempt.erro` é mostrada no lugar."""
    a = Attempt(
        index=7, params=Params(colors=64, lossy=100, scale_pct=85, fps=None),
        size_bytes=sys.maxsize, erro="ffmpeg falhou: codec não suportado",
    )
    texto = _texto_tentativa(a, total=10)
    assert "falhou" in texto and "ffmpeg falhou: codec não suportado" in texto
    assert "MB" not in texto


def test_tentativa_que_falhou_trunca_mensagem_longa():
    a = Attempt(
        index=1, params=Params(colors=256, lossy=0, scale_pct=100, fps=None),
        size_bytes=sys.maxsize, erro="x" * 5000,
    )
    assert len(_texto_tentativa(a, total=10)) < 500


_FORMATOS = pytest.mark.parametrize(
    "modulo", [gif, png, jpeg, webp], ids=lambda m: m.__name__.rsplit(".", 1)[-1]
)


@_FORMATOS
def test_tentativa_renderiza_todos_os_degraus_de_cada_formato(modulo):
    """`Params` de cada formato tem colunas diferentes; o texto não pode supor
    nenhuma. Sem isto, o `.colors` do GIF levantava AttributeError no
    primeiro degrau de JPEG/WebP."""
    textos = [
        _texto_tentativa(Attempt(index=i, params=p, size_bytes=MB), len(modulo.TABELA))
        for i, p in enumerate(modulo.TABELA)
    ]
    assert all("1,00 MB" in t for t in textos)


@_FORMATOS
def test_descricao_de_params_distingue_todos_os_degraus(modulo):
    """Se uma coluna ficasse sem renderizar, dois degraus diferentes
    pareceriam iguais nos detalhes."""
    descricoes = [_descrever_params(p) for p in modulo.TABELA]
    assert len(set(descricoes)) == len(descricoes)


@_FORMATOS
def test_descricao_de_params_menciona_cada_coluna(modulo):
    """Uma parte por coluna, nenhuma alavanca escondida."""
    p = modulo.TABELA[-1]
    texto = _descrever_params(p)
    assert f"{p.scale_pct}%" in texto
    assert texto.count("·") == len(fields(p)) - 1


def test_descricao_de_params_nao_quebra_com_coluna_desconhecida():
    @dataclass(frozen=True)
    class Futuro:
        brilho: int
        scale_pct: int

    texto = _descrever_params(Futuro(3, 80))
    assert "brilho" in texto and "3" in texto and "80%" in texto


@pytest.mark.parametrize("modulo", [jpeg, webp], ids=["jpeg", "webp"])
def test_tentativas_nunca_afirmam_ausencia_de_perda(modulo):
    """A tentativa não sabe de onde o arquivo veio. O degrau 0 do WebP roda
    tanto para PNG (sem perda de verdade) quanto para JPEG (nunca), então a
    frase só pode aparecer no resultado, que conhece a entrada."""
    for i, params in enumerate(modulo.TABELA):
        texto = _texto_tentativa(
            Attempt(index=i, params=params, size_bytes=MB), len(modulo.TABELA)
        )
        assert "sem perda" not in texto.lower()
        assert "lossless" not in texto.lower()


def test_tentativa_do_gif_mantem_o_formato_antigo():
    texto = _texto_tentativa(
        Attempt(index=3, params=Params(128, 30, 100, None), size_bytes=int(1.5 * MB)),
        total=20,
    )
    assert texto == "degrau 3/19 · 128 cores · lossy 30 · 100% · orig → 1,50 MB"


# ---------- texto do resultado ----------


def _resultado(**kw) -> CompressResult:
    base = dict(
        src=Path("foto.png"), dst=Path("foto_comprimido.png"),
        original_bytes=4 * MB, final_bytes=2 * MB,
        params=png.TABELA[2], hit_target=True, already_optimized=False,
        formato_entrada=Formato.PNG, formato_saida=Formato.PNG,
    )
    base.update(kw)
    return CompressResult(**base)


def test_resultado_de_jpeg_nunca_promete_ausencia_de_perda():
    """A spec é explícita: reempacotar JPEG degrada mesmo no degrau mais
    conservador. Vale para TODOS os degraus, e para a saída JPEG e WebP."""
    for saida, modulo in ((Formato.JPEG, jpeg), (Formato.WEBP, webp)):
        for params in modulo.TABELA:
            r = _resultado(
                src=Path("foto.jpg"), dst=Path("foto_comprimido.x"),
                params=params, formato_entrada=Formato.JPEG, formato_saida=saida,
            )
            texto = _texto_resultado(r)
            assert "sem perda" not in texto.lower(), (saida, params, texto)
            assert "lossless" not in texto.lower(), (saida, params, texto)
            assert resultado_para_tela(r, False, Alvo.relativo(50))["sem_perda"] is False


def test_resultado_de_png_sem_perda_pode_dizer_sem_perda():
    for params in png.TABELA[:2]:
        assert "sem perda" in _texto_resultado(_resultado(params=params))


def test_resultado_de_png_com_perda_nao_diz_sem_perda():
    for params in png.TABELA[2:]:
        assert "sem perda" not in _texto_resultado(_resultado(params=params))


def test_resultado_de_webp_sem_perda_so_no_degrau_zero():
    textos = [
        _texto_resultado(_resultado(
            src=Path("a.webp"), dst=Path("a_comprimido.webp"), params=p,
            formato_entrada=Formato.WEBP, formato_saida=Formato.WEBP,
        ))
        for p in webp.TABELA
    ]
    assert "sem perda" in textos[0]
    assert all("sem perda" not in t for t in textos[1:])


def test_png_convertido_no_degrau_zero_do_webp_e_sem_perda():
    r = _resultado(
        dst=Path("foto_comprimido.webp"), params=webp.TABELA[0],
        formato_saida=Formato.WEBP,
    )
    assert "sem perda" in _texto_resultado(r)


def test_resultado_de_gif_nunca_diz_sem_perda():
    for params in gif.TABELA:
        r = _resultado(
            src=Path("a.gif"), dst=Path("a_comprimido.gif"), params=params,
            formato_entrada=Formato.GIF, formato_saida=Formato.GIF,
        )
        assert "sem perda" not in _texto_resultado(r)


def test_resultado_sem_conversao_nao_nomeia_formatos():
    texto = _texto_resultado(_resultado())
    assert "→ WebP" not in texto
    assert "PNG →" not in texto
    assert "foto_comprimido.png" in texto
    assert resultado_para_tela(_resultado(), False, Alvo.relativo(50))["conversao"] is None


@pytest.mark.parametrize(
    "entrada, rotulo", [(Formato.PNG, "PNG"), (Formato.JPEG, "JPEG")]
)
def test_resultado_convertido_nomeia_os_dois_formatos(entrada, rotulo):
    r = _resultado(
        dst=Path("foto_comprimido.webp"), params=webp.TABELA[3],
        formato_entrada=entrada, formato_saida=Formato.WEBP,
    )
    texto = _texto_resultado(r)
    assert f"{rotulo} → WebP" in texto
    assert "foto_comprimido.webp" in texto
    assert resultado_para_tela(r, True, Alvo.relativo(50))["conversao"] == f"{rotulo} → WebP"


def _mantido(entrada: Formato = Formato.PNG, **kw) -> CompressResult:
    ext = {Formato.PNG: "png", Formato.JPEG: "jpg", Formato.GIF: "gif",
           Formato.WEBP: "webp"}[entrada]
    base = dict(
        src=Path(f"a.{ext}"), dst=Path(f"a_comprimido.{ext}"), params=None,
        already_optimized=True, final_bytes=4 * MB,
        formato_entrada=entrada, formato_saida=entrada,
    )
    base.update(kw)
    return _resultado(**base)


def test_original_mantido_sem_conversao_diz_que_ja_estava_otimizado():
    texto = _texto_resultado(_mantido(), converteu_webp=False)
    assert "já estava otimizado" in texto
    assert "WebP" not in texto and "webp" not in texto
    assert "a_comprimido.png" in texto


@pytest.mark.parametrize("entrada", [Formato.PNG, Formato.JPEG])
def test_original_mantido_com_conversao_explica_que_o_webp_nao_ajudou(entrada):
    """Com a conversão pedida o arquivo nunca percorreu a escada do próprio
    formato: "já estava otimizado" seria mentira sobre ela. O texto explica
    por que o original ficou, sem prometer um `.webp` que não existe."""
    r = _mantido(entrada)
    texto = _texto_resultado(r, converteu_webp=True)
    rotulo = "PNG" if entrada is Formato.PNG else "JPEG"
    assert "nenhum degrau de WebP ficou menor" in texto
    assert f"a escada de {rotulo} não foi tentada" in texto
    assert "já estava otimizado" not in texto
    assert r.dst.name in texto and ".webp" not in texto
    assert "sem perda" not in texto
    tela = resultado_para_tela(r, True, Alvo.relativo(50))
    assert tela["ja_otimizado"] is True
    assert "Nenhum degrau de WebP ficou menor" in tela["explicacao"]


@pytest.mark.parametrize("entrada", [Formato.GIF, Formato.WEBP])
def test_original_mantido_de_gif_ou_webp_nunca_cita_a_conversao(entrada):
    """A conversão vale para o LOTE; só PNG/JPEG podem ter tentado converter.
    Um GIF (que nunca converte) ou um WebP num lote com a conversão ligada
    mantém o texto de sempre."""
    texto = _texto_resultado(_mantido(entrada), converteu_webp=True)
    assert "já estava otimizado" in texto
    assert "nenhum degrau de WebP" not in texto


def test_com_conversao_que_funcionou_o_texto_nao_explica_nada():
    r = _resultado(
        dst=Path("foto_comprimido.webp"), params=webp.TABELA[3],
        formato_saida=Formato.WEBP,
    )
    texto = _texto_resultado(r, converteu_webp=True)
    assert "nenhum degrau" not in texto and "não foi tentada" not in texto
    assert "PNG → WebP" in texto


def test_original_mantido_de_jpeg_nao_diz_sem_perda():
    for conv in (False, True):
        texto = _texto_resultado(_mantido(Formato.JPEG), converteu_webp=conv)
        assert "JPEG" in texto
        assert "sem perda" not in texto


def test_texto_traz_tamanhos_e_reducao():
    texto = _texto_resultado(_resultado())
    assert "4,00 MB" in texto and "2,00 MB" in texto and "50%" in texto


def test_tela_recebe_os_mesmos_numeros_do_texto():
    tela = resultado_para_tela(_resultado(), False, Alvo.relativo(50))
    assert tela["antes"] == "4,00 MB"
    assert tela["depois"] == "2,00 MB"
    assert tela["reducao"] == 50
    assert tela["nome_saida"] == "foto_comprimido.png"
    assert tela["aviso"] is None


# ---------- aviso de alvo não atingido ----------


def _com_final(final: int, original: int = 1000):
    return _resultado(hit_target=False, original_bytes=original, final_bytes=final)


def test_aviso_relativo_diz_o_que_ficou_e_o_que_se_pediu_na_mesma_base():
    # 1000 -> 680: removeu 32%, ficou em 68% do original, pediu "para 50%".
    texto = _texto_alvo_nao_atingido(_com_final(680), Alvo.relativo(50))
    assert "Ficou em 68% do original, e você pediu 50%" in texto
    assert "32" not in texto, "a base removida não pode vazar para a frase"
    assert "ATENÇÃO" not in texto and "\n" not in texto
    assert "menor tamanho possível sem perder mais qualidade" in texto


def test_aviso_pinta_o_quase_acerto_com_uma_casa_abaixo_de_10_por_cento():
    texto = _texto_alvo_nao_atingido(_com_final(52), Alvo.relativo(5))
    assert "Ficou em 5,2% do original, e você pediu 5%" in texto
    assert "ATENÇÃO" not in texto


def test_aviso_acima_de_10_por_cento_nao_tem_casa_decimal():
    texto = _texto_alvo_nao_atingido(_com_final(123), Alvo.relativo(10))
    assert "Ficou em 12% do original, e você pediu 10%" in texto


def test_aviso_relativo_com_pedido_fracionario_usa_virgula():
    texto = _texto_alvo_nao_atingido(_com_final(600), Alvo.relativo(37.5))
    assert "você pediu 37,5%" in texto


def test_aviso_absoluto_diz_os_dois_tamanhos_com_a_mesma_unidade():
    r = _com_final(int(12.3 * MB), original=20 * MB)
    texto = _texto_alvo_nao_atingido(r, Alvo.absoluto(10 * MB))
    assert "Ficou em 12,30 MB, e você pediu 10,00 MB" in texto
    assert "ATENÇÃO" not in texto


def test_aviso_absoluto_pequeno_nao_vira_zero_mb():
    r = _com_final(8_500, original=50_000)
    texto = _texto_alvo_nao_atingido(r, Alvo.absoluto(2_048))
    assert "Ficou em 8,3 KB, e você pediu 2,0 KB" in texto
    assert "0,00" not in texto


def test_nenhum_texto_de_resultado_tem_travessao():
    """Regra do projeto para o que o usuário lê."""
    textos = [
        _texto_alvo_nao_atingido(_com_final(680), Alvo.relativo(50)),
        _texto_alvo_nao_atingido(_com_final(680), Alvo.absoluto(500)),
        _texto_resultado(_resultado()),
        _texto_resultado(_mantido(), converteu_webp=True),
        _texto_resultado(_mantido(), converteu_webp=False),
    ]
    for t in textos:
        assert "—" not in t and "–" not in t, t


def test_tela_avisa_quando_nao_atingiu_e_usa_o_alvo_do_lote():
    tela = resultado_para_tela(_resultado(hit_target=False), False, Alvo.relativo(10))
    assert "você pediu 10%" in tela["aviso"]


# ---------- miniatura ----------


def test_miniatura_de_uma_imagem_vira_data_url_pequena(tmp_path):
    from PIL import Image

    src = tmp_path / "grande.png"
    Image.new("RGB", (2000, 1000), (255, 140, 0)).save(src)
    url = miniatura(src)
    assert url is not None and url.startswith("data:image/png;base64,")
    import base64
    import io

    with Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))) as img:
        assert img.width <= 224 and img.height <= 126


def test_miniatura_de_um_arquivo_quebrado_nao_derruba_nada(tmp_path):
    lixo = tmp_path / "lixo.png"
    lixo.write_bytes(b"nao e imagem")
    assert miniatura(lixo) is None


# ---------- a sessão: ferramentas ----------


class _Eventos:
    """Grava o que a sessão publica, e de qual linha."""

    def __init__(self) -> None:
        self.lista: list[tuple[str, dict]] = []
        self.linhas: list[str] = []
        self._trava = threading.Lock()
        self.fim = threading.Event()

    def __call__(self, tipo: str, dados: dict) -> None:
        with self._trava:
            self.lista.append((tipo, dados))
            self.linhas.append(threading.current_thread().name)
        if tipo == "fim":
            self.fim.set()

    def tipos(self) -> list[str]:
        return [t for t, _ in self.lista]

    def de(self, tipo: str) -> list[dict]:
        return [d for t, d in self.lista if t == tipo]


def _tools() -> Tools:
    return Tools("ffmpeg", "gifsicle", "oxipng")


def _sessao(eventos=None, *, comprimir=None, tools=None, **kw) -> Sessao:
    eventos = eventos if eventos is not None else _Eventos()
    s = Sessao(
        eventos,
        comprimir=comprimir or (lambda *a, **k: None),
        achar_ferramentas=lambda _bin: tools or _tools(),
        fazer_miniatura=kw.pop("fazer_miniatura", lambda _p: None),
        **kw,
    )
    s.checar_ferramentas()
    return s


def test_sem_ffmpeg_a_sessao_explica_e_nao_comeca_lote(tmp_path):
    def falta(_bin):
        raise MissingToolError("ffmpeg")

    s = Sessao(_Eventos(), achar_ferramentas=falta)
    estado = s.checar_ferramentas()
    assert estado["ok"] is False and "ffmpeg" in estado["erro"]
    r = s.comprimir(_criar(tmp_path, "a.png"), {})
    assert r["ok"] is False and r["motivo"] == "sem_ferramentas"
    assert "ffmpeg" in r["mensagem"]


def test_sem_gifsicle_a_sessao_avisa_para_a_tela_perguntar():
    s = _sessao(tools=Tools("ffmpeg", None, "oxipng"))
    assert s.checar_ferramentas()["falta_gifsicle"] is True
    assert _sessao().checar_ferramentas()["falta_gifsicle"] is False


def test_baixar_gifsicle_procura_as_ferramentas_de_novo(tmp_path):
    achou = [Tools("ffmpeg", None)]

    def achar(_bin):
        return achou[-1]

    def baixar(_bin):
        achou.append(Tools("ffmpeg", "gifsicle"))

    s = Sessao(_Eventos(), achar_ferramentas=achar, baixar_gifsicle=baixar)
    s.checar_ferramentas()
    assert s.baixar_gifsicle() == {"ok": True, "erro": None}
    assert s.tools.gifsicle == "gifsicle"


def test_download_do_gifsicle_que_falha_volta_com_a_mensagem():
    def baixar(_bin):
        raise DownloadError("sem rede")

    s = Sessao(_Eventos(), achar_ferramentas=lambda _b: Tools("ffmpeg", None),
               baixar_gifsicle=baixar)
    s.checar_ferramentas()
    assert s.baixar_gifsicle() == {"ok": False, "erro": "sem rede"}


# ---------- a sessão: regras ----------


def test_regras_sem_arquivos_liberam_tudo():
    regras = _sessao().regras(False)
    assert set(regras["alavancas"]) == set(ALAVANCAS)
    assert regras["conversao_possivel"] is True


def test_regras_seguem_os_ultimos_arquivos_e_a_conversao():
    s = _sessao()
    s.entradas = {Formato.PNG}
    assert s.regras(False)["alavancas"] == ["palette", "scale"]
    assert s.regras(True)["alavancas"] == ["scale"], "a conversão muda a escada"
    s.entradas = {Formato.GIF}
    assert s.regras(True)["conversao_possivel"] is False
    assert set(s.regras(True)["alavancas"]) == set(ALAVANCAS)


# ---------- a sessão: o lote ----------


def _lote(tmp_path, *nomes, opcoes=None, comprimir=None, eventos=None, **kw):
    """Roda um lote de verdade com um `compress_file` falso; espera o fim."""
    eventos = eventos if eventos is not None else _Eventos()
    chamadas: list[tuple] = []

    def falso(src, alvo, toggles, tools, **k):
        chamadas.append((src, alvo, toggles, k["converter_webp"]))
        return _resultado(src=src, dst=src.with_name(src.stem + "_comprimido" + src.suffix))

    s = _sessao(eventos, comprimir=comprimir or falso, **kw)
    # Sem opções, o que a tela manda por padrão: reduzir para 50%.
    r = s.comprimir(_criar(tmp_path, *nomes), opcoes or {"modo": "relativo", "pct": "50"})
    if r["ok"]:
        assert eventos.fim.wait(timeout=5), "o lote não terminou"
        s._thread.join(timeout=5)
    return s, r, chamadas, eventos


def test_o_lote_recebe_um_alvo_relativo_por_padrao(tmp_path):
    _, _, chamadas, _ = _lote(tmp_path, "a.png", opcoes={"modo": "relativo", "pct": "50"})
    assert chamadas[-1][1] == Alvo.relativo(50)


def test_o_lote_recebe_o_percentual_digitado(tmp_path):
    _, _, chamadas, _ = _lote(tmp_path, "a.png", opcoes={"modo": "relativo", "pct": "37,5"})
    assert chamadas[-1][1] == Alvo.relativo(37.5)


def test_o_lote_recebe_o_alvo_absoluto(tmp_path):
    _, _, chamadas, _ = _lote(tmp_path, "a.png", opcoes={"modo": "absoluto", "mb": "16"})
    assert chamadas[-1][1] == Alvo.absoluto(16 * MB)


def test_o_campo_do_modo_inativo_nao_atrapalha(tmp_path):
    _, r, chamadas, _ = _lote(
        tmp_path, "a.png", opcoes={"modo": "relativo", "pct": "50", "mb": "lixo"}
    )
    assert r["ok"] and chamadas[-1][1] == Alvo.relativo(50)


@pytest.mark.parametrize("modo, campo", [("relativo", "pct"), ("absoluto", "mb")])
@pytest.mark.parametrize("texto", ["", "abc", "0", "-3", "inf", "nan", "1e400"])
def test_alvo_invalido_no_modo_ativo_nao_comeca_o_lote(tmp_path, modo, campo, texto):
    s, r, chamadas, eventos = _lote(tmp_path, "a.png", opcoes={"modo": modo, campo: texto})
    assert r["ok"] is False and r["motivo"] == "alvo"
    assert r["titulo"] == "Alvo inválido" and r["mensagem"], "o usuário precisa saber por quê"
    assert chamadas == [] and s.trabalhando is False
    assert "lote" not in eventos.tipos()


def test_estouro_inesperado_no_alvo_tambem_volta_como_recusa(tmp_path, monkeypatch):
    """Defesa em profundidade: um OverflowError que escape do parse não pode
    virar silêncio num app sem console."""
    import gifc.interface as interface

    def estoura(_opcoes):
        raise OverflowError("cannot convert float infinity to integer")

    monkeypatch.setattr(interface, "alvo_das_opcoes", estoura)
    _, r, chamadas, _ = _lote(tmp_path, "a.png")
    assert r["ok"] is False and r["titulo"] == "Alvo inválido" and chamadas == []


def test_extensao_recusada_nao_comeca_o_lote_e_conta_os_ignorados(tmp_path):
    s, r, chamadas, _ = _lote(tmp_path, "nota.txt", "foto.bmp")
    assert r["ok"] is False and r["motivo"] == "nada"
    assert r["ignorados"] == 2, "o usuário precisa saber o que foi deixado de lado"
    assert chamadas == [] and s.trabalhando is False


def test_ignorados_sao_contados_num_lote_que_comeca(tmp_path):
    _, r, chamadas, eventos = _lote(tmp_path, "a.png", "b.txt")
    assert r["ok"] and r["ignorados"] == 1
    assert eventos.de("lote")[0]["ignorados"] == 1
    assert len(chamadas) == 1


def test_a_opcao_webp_chega_ao_compress_file(tmp_path):
    _, _, chamadas, _ = _lote(tmp_path, "a.png", opcoes={"webp": True, "pct": "50"})
    assert chamadas[-1][3] is True


def test_sem_a_opcao_webp_chega_como_falso(tmp_path):
    _, _, chamadas, _ = _lote(tmp_path, "a.png", opcoes={"pct": "50"})
    assert chamadas[-1][3] is False


def test_webp_pedido_nao_vale_para_um_lote_so_de_gif(tmp_path):
    """O pedido pode estar marcado; o que vale é o que ele PODE fazer."""
    _, r, chamadas, _ = _lote(tmp_path, "a.gif", opcoes={"webp": True, "pct": "50"})
    assert chamadas[-1][3] is False
    assert r["conversao_possivel"] is False


def test_soltar_pngs_desliga_as_alavancas_de_gif(tmp_path):
    _, r, chamadas, _ = _lote(tmp_path, "a.png", "b.png", opcoes={"pct": "50"})
    assert r["alavancas"] == ["palette", "scale"]
    assert len(chamadas) == 2


def test_soltar_gif_depois_de_png_religa_as_alavancas(tmp_path):
    s, _, _, _ = _lote(tmp_path, "a.png", opcoes={"pct": "50"})
    eventos = _Eventos()
    s._publica = eventos
    r = s.comprimir(_criar(tmp_path, "b.gif"), {"pct": "50"})
    assert eventos.fim.wait(5)
    assert set(r["alavancas"]) == set(ALAVANCAS)
    assert r["conversao_possivel"] is False


def test_as_alavancas_escolhidas_chegam_ao_lote(tmp_path):
    _, _, chamadas, _ = _lote(
        tmp_path, "a.gif",
        opcoes={"pct": "50", "alavancas": {"palette": False, "lossy": True,
                                           "scale": False, "fps": True}},
    )
    assert chamadas[-1][2] == Toggles(palette=False, lossy=True, scale=False, fps=True)


def test_alavancas_ausentes_valem_como_ligadas(tmp_path):
    _, _, chamadas, _ = _lote(tmp_path, "a.gif", opcoes={"pct": "50"})
    assert chamadas[-1][2] == Toggles()


def test_lote_em_andamento_recusa_outro(tmp_path):
    liberar = threading.Event()

    def demorado(src, *a, **k):
        liberar.wait(5)
        return _resultado(src=src)

    eventos = _Eventos()
    s = _sessao(eventos, comprimir=demorado)
    assert s.comprimir(_criar(tmp_path, "a.png"), {"pct": "50"})["ok"]
    r = s.comprimir(_criar(tmp_path, "b.png"), {"pct": "50"})
    assert r["ok"] is False and r["motivo"] == "ocupado"
    liberar.set()
    assert eventos.fim.wait(5)
    s._thread.join(5)
    assert s.trabalhando is False


def test_o_lote_publica_a_sequencia_completa(tmp_path):
    _, r, _, eventos = _lote(tmp_path, "a.png", "b.jpg", opcoes={"pct": "50"})
    tipos = eventos.tipos()
    assert tipos[0] == "progresso" and "lote" in tipos
    assert tipos.count("resultado") == 2
    assert tipos[-1] == "fim"
    assert [i["nome"] for i in r["itens"]] == ["a.png", "b.jpg"]
    assert eventos.de("fim")[-1] == {"cancelado": False, "tem_pasta": True}
    resultado = eventos.de("resultado")[0]
    assert resultado["id"] == 0 and resultado["nome_saida"] == "a_comprimido.png"


def test_a_linha_de_trabalho_so_publica_nunca_chama_mais_nada(tmp_path):
    """O análogo do vigia do Tk: a sessão não tem tela para tocar, só o
    `publica`. Os eventos do lote saem da linha de trabalho, não de quem
    chamou `comprimir`, que volta na hora."""
    _, _, _, eventos = _lote(tmp_path, "a.png", opcoes={"pct": "50"})
    linhas = dict(zip(range(len(eventos.lista)), eventos.linhas))
    for i, (tipo, _) in enumerate(eventos.lista):
        if tipo in ("resultado", "fim", "arquivo"):
            assert linhas[i] == "comprime-ai-lote", (tipo, linhas[i])


def test_comprimir_volta_antes_do_lote_terminar(tmp_path):
    liberar = threading.Event()

    def demorado(src, *a, **k):
        liberar.wait(5)
        return _resultado(src=src)

    eventos = _Eventos()
    s = _sessao(eventos, comprimir=demorado)
    inicio = time.monotonic()
    assert s.comprimir(_criar(tmp_path, "a.png"), {"pct": "50"})["ok"]
    assert time.monotonic() - inicio < 1.0
    assert not eventos.fim.is_set()
    liberar.set()
    assert eventos.fim.wait(5)


def test_erro_num_arquivo_nao_derruba_o_lote(tmp_path):
    def metade(src, *a, **k):
        if src.name == "a.png":
            raise RuntimeError("arquivo corrompido")
        return _resultado(src=src)

    _, _, _, eventos = _lote(tmp_path, "a.png", "b.png", opcoes={"pct": "50"}, comprimir=metade)
    assert eventos.de("erro_arquivo") == [{"id": 0, "mensagem": "arquivo corrompido"}]
    assert [d["id"] for d in eventos.de("resultado")] == [1]
    assert eventos.de("fim")[-1]["cancelado"] is False


def test_cancelar_para_o_lote_no_arquivo_da_vez(tmp_path):
    comecou = threading.Event()

    def cancelavel(src, alvo, toggles, tools, should_cancel, **k):
        comecou.set()
        while not should_cancel():
            time.sleep(0.01)
        raise Cancelled()

    eventos = _Eventos()
    s = _sessao(eventos, comprimir=cancelavel)
    assert s.comprimir(_criar(tmp_path, "a.png", "b.png"), {"pct": "50"})["ok"]
    assert comecou.wait(5)
    s.cancelar_lote()
    assert eventos.fim.wait(5)
    assert eventos.de("fim")[-1]["cancelado"] is True
    assert {"id": 0, "estado": "cancelado"} in eventos.de("arquivo")
    assert not any(d["id"] == 1 for d in eventos.de("arquivo")), "o segundo nem começou"


def test_cada_arquivo_ganha_miniatura_quando_da(tmp_path):
    _, _, _, eventos = _lote(
        tmp_path, "a.png", opcoes={"pct": "50"},
        fazer_miniatura=lambda p: "data:image/png;base64,AAAA",
    )
    assert eventos.de("miniatura") == [{"id": 0, "src": "data:image/png;base64,AAAA"}]


def test_tentativas_chegam_com_o_id_do_arquivo(tmp_path):
    def com_tentativas(src, alvo, toggles, tools, on_progress, **k):
        on_progress(Attempt(index=0, params=png.TABELA[0], size_bytes=MB), 10)
        on_progress(Attempt(index=5, params=png.TABELA[5], size_bytes=MB // 2), 10)
        return _resultado(src=src)

    _, _, _, eventos = _lote(tmp_path, "a.png", opcoes={"pct": "50"}, comprimir=com_tentativas)
    tentativas = eventos.de("tentativa")
    assert [t["id"] for t in tentativas] == [0, 0]
    assert tentativas[0]["texto"].startswith("degrau 0/9")


# ---------- a sessão: progresso ----------


def test_progresso_comeca_em_zero():
    s = _sessao()
    s._iniciar_lote(3)
    assert s.progresso() == 0


def test_progresso_avanca_com_as_tentativas():
    s = _sessao()
    s._iniciar_lote(1)
    s.tentativas_arquivo_atual = 1
    assert s.progresso() == pytest.approx(100.0 / TENTATIVAS_ESPERADAS_POR_ARQUIVO, abs=0.01)


def test_progresso_conta_o_lote_inteiro_nao_um_arquivo_so():
    """Com 2 arquivos, terminar o primeiro deve dar ~50%, não 100%."""
    s = _sessao()
    s._iniciar_lote(2)
    s.arquivos_concluidos = 1
    assert s.progresso() == pytest.approx(50.0, abs=0.01)


def test_progresso_nunca_passa_de_100():
    s = _sessao()
    s._iniciar_lote(1)
    s.tentativas_arquivo_atual = 999
    assert s.progresso() == 100.0


def test_um_arquivo_com_tentativas_demais_nao_invade_a_parte_do_proximo():
    """Com 2 arquivos, o primeiro sozinho não passa de 50%, mesmo que a
    busca faça mais tentativas que o previsto."""
    s = _sessao()
    s._iniciar_lote(2)
    s.tentativas_arquivo_atual = 999
    assert s.progresso() == pytest.approx(50.0, abs=0.01)


def test_progresso_ignora_lote_vazio():
    s = _sessao()
    s._iniciar_lote(0)
    assert s.progresso() == 0


def test_novo_lote_zera_o_progresso_do_anterior():
    s = _sessao()
    s._iniciar_lote(1)
    s.tentativas_arquivo_atual = TENTATIVAS_ESPERADAS_POR_ARQUIVO
    assert s.progresso() == 100.0
    s._iniciar_lote(2)
    assert s.progresso() == 0
    assert s.arquivos_concluidos == 0 and s.tentativas_arquivo_atual == 0


# ---------- a sessão: encerrar (a janela vai fechar) ----------


def test_encerrar_sinaliza_o_cancelamento():
    s = _sessao()
    s.encerrar()
    assert s.cancelar.is_set()


def test_encerrar_espera_a_linha_de_trabalho_terminar():
    """Fechar no meio do lote não pode deixar a linha de trabalho (e o tmpdir
    que ela limpa no `finally`) para trás: se ela termina dentro do prazo,
    `encerrar` espera por ela."""
    s = _sessao()
    terminou = threading.Event()
    t = threading.Thread(target=lambda: (time.sleep(0.1), terminou.set()), daemon=True)
    t.start()
    s._thread = t
    s.encerrar(timeout=1.0)
    assert terminou.is_set() and not t.is_alive()


def test_encerrar_nao_bloqueia_para_sempre_com_a_linha_presa():
    """Presa numa chamada longa de subprocesso, a linha não pode fazer a
    janela parecer travada: o `join` tem prazo."""
    s = _sessao()
    liberar = threading.Event()
    t = threading.Thread(target=lambda: liberar.wait(5), daemon=True)
    t.start()
    s._thread = t
    inicio = time.monotonic()
    s.encerrar(timeout=0.1)
    assert time.monotonic() - inicio < 2.0
    liberar.set()
    t.join(2)


# ---------- do motor real ao texto ----------


def _png_real(tmp_path: Path) -> Path:
    from PIL import Image

    src = tmp_path / "tela.png"
    Image.effect_noise((64, 64), 60).convert("RGB").save(src, format="PNG")
    return src


@pytest.mark.parametrize("delta, converteu", [(+500, False), (-500, True)])
def test_texto_descreve_o_arquivo_escrito_e_nao_o_pedido(
    tmp_path, monkeypatch, delta, converteu
):
    """Com a conversão PEDIDA nos dois casos, só o resultado do motor decide
    o que a mensagem promete: um WebP maior que a entrada faz o original ser
    copiado, e a linha não pode citar `.webp`."""
    from gifc.compress import compress_file
    from gifc.formatos import webp as formato_webp

    src = _png_real(tmp_path)
    tamanho = src.stat().st_size + delta

    def webp_falso(s, d, params, info, tools):
        d.write_bytes(b"w" * tamanho)
        return tamanho

    monkeypatch.setattr(formato_webp, "codificar", webp_falso)
    r = compress_file(
        src, Alvo.absoluto(10 * MB), Toggles(), Tools("ffmpeg", None),
        converter_webp=True,
    )

    texto = _texto_resultado(r, converteu_webp=True)
    assert r.dst.is_file()
    assert r.dst.name in texto
    if converteu:
        assert r.dst.suffix == ".webp"
        assert "PNG → WebP" in texto
    else:
        assert r.dst.suffix == ".png"
        assert ".webp" not in texto
        assert "nenhum degrau de WebP ficou menor" in texto
        assert "cópia mantida (PNG)" in texto


# ---------- a sessão interrompe a ferramenta da vez ----------


def test_cancelar_interrompe_a_ferramenta_da_vez(monkeypatch):
    """Sem isto, cancelar esperava o ffmpeg do degrau terminar."""
    import gifc.interface as interface

    chamadas: list[int] = []
    monkeypatch.setattr(interface, "interromper_processos", lambda: chamadas.append(1) or 0)
    s = _sessao()
    s.cancelar_lote()
    assert s.cancelar.is_set() and chamadas == [1]


def test_encerrar_interrompe_e_repete_enquanto_espera(monkeypatch):
    """A linha de trabalho pode ter começado outro degrau entre uma
    interrupção e outra; o fechamento repete até ela sair ou o prazo vencer."""
    import gifc.interface as interface

    chamadas: list[float] = []
    monkeypatch.setattr(interface, "interromper_processos",
                        lambda: chamadas.append(time.monotonic()) or 0)
    s = _sessao()
    t = threading.Thread(target=lambda: time.sleep(0.5), daemon=True)
    t.start()
    s._thread = t
    s.encerrar(timeout=2.0)
    assert not t.is_alive()
    assert len(chamadas) >= 3, chamadas


def test_encerrar_sem_lote_interrompe_uma_vez_e_volta(monkeypatch):
    import gifc.interface as interface

    chamadas: list[int] = []
    monkeypatch.setattr(interface, "interromper_processos", lambda: chamadas.append(1) or 0)
    s = _sessao()
    inicio = time.monotonic()
    s.encerrar()
    assert time.monotonic() - inicio < 0.5 and chamadas == [1]
