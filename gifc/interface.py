"""A lógica da janela, sem tela nenhuma.

Tudo o que a interface decide e que não é desenho mora aqui: ler o alvo,
filtrar os arquivos, saber quais alavancas valem, escrever o resultado de
cada arquivo e tocar o lote numa linha de trabalho. A tela web
(`gui_web`) só mostra e repassa cliques.

Era o miolo da classe `App` do Tkinter. As funções puras vieram de lá sem
mudar de comportamento; a `Sessao` é a `App` sem os widgets.

Disciplina de threading: o lote roda numa linha separada (`_trabalhar`), que
nunca fala com a tela. Ela só chama `publica(tipo, dados)`, e quem a recebe
(o despachante da `gui_web`) é que leva o evento à página, em lote, numa
linha dele. `cancelar` é um `threading.Event`, seguro entre linhas.
"""

from __future__ import annotations

import base64
import io
import math
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import fields
from pathlib import Path

from gifc import formatos
from gifc.compress import Alvo, CompressResult, compress_file
from gifc.formatos.base import interromper_processos
from gifc.ladder import ALAVANCAS, Toggles
from gifc.probe import Formato
from gifc.search import Attempt, Cancelled
from gifc.tools import (
    BIN_DIR,
    GIFSICLE_URL,
    DownloadError,
    MissingToolError,
    Tools,
    download_gifsicle,
    find_tools,
)

MB = 1024 * 1024

# Extensão aceita -> formato. É a única fonte da lista de extensões: o filtro,
# a janela de abrir arquivo e as regras de alavanca saem todos daqui. O
# formato real do arquivo é decidido pelo conteúdo, em `probe`; a extensão
# serve só para filtrar a entrada e decidir quais alavancas ficam ligadas.
_FORMATO_DA_EXTENSAO: dict[str, Formato] = {
    ".gif": Formato.GIF,
    ".png": Formato.PNG,
    ".jpg": Formato.JPEG,
    ".jpeg": Formato.JPEG,
    ".webp": Formato.WEBP,
}
EXTENSOES_ACEITAS = frozenset(_FORMATO_DA_EXTENSAO)

ROTULO_FORMATO: dict[Formato, str] = {
    Formato.GIF: "GIF",
    Formato.PNG: "PNG",
    Formato.JPEG: "JPEG",
    Formato.WEBP: "WebP",
}

# Formatos que "Converter para WebP" afeta. O GIF nunca converte.
_CONVERSIVEIS = frozenset({Formato.PNG, Formato.JPEG})

PRESETS = [("Discord 10", 10.0), ("WhatsApp 16", 16.0), ("5 MB", 5.0), ("2 MB", 2.0)]

# Pior caso de codificações por arquivo: o prefixo sem perda do formato (ver
# `SEM_PERDA`), codificado um a um, mais a busca binária sobre o resto da
# escada. GIF: 0 + floor(log2(18..20)) + 1 = 5. PNG: 2 + floor(log2(8)) + 1 = 6.
# WebP: 1 + floor(log2(10)) + 1 = 5. JPEG: 0 + floor(log2(12)) + 1 = 4. Usado
# só para estimar o progresso do lote de forma honesta; não afeta a busca.
TENTATIVAS_ESPERADAS_POR_ARQUIVO = 6

# Quanto `encerrar` espera a linha de trabalho terminar sozinha (e rodar o
# `finally` de limpeza do tmpdir) antes de a janela fechar de qualquer jeito.
# É um best-effort limitado: a linha pode estar presa numa chamada longa de
# ffmpeg/gifsicle, e a janela não pode parecer travada por isso.
FECHAR_JOIN_TIMEOUT_SEGUNDOS = 2.0

# Miniatura de cada arquivo na lista: o dobro do quadro da tela, para ficar
# nítida em tela de alta densidade.
LADO_DA_MINIATURA = (224, 126)

MB_INVALIDO = "Informe um número de MB maior que zero."
PCT_INVALIDO = "O percentual deve ser maior que 0 e no máximo 100."


# ---------------------------------------------------------------- formatação


def _mb(n: int) -> str:
    """Formata bytes para o usuário: KB abaixo de 1 MB, MB acima.

    Vírgula decimal, como o campo de alvo. Em MB são duas casas; em KB, uma
    (abaixo de 1 MB, "0,00 MB" esconderia qualquer arquivo pequeno).
    """
    if n >= MB:
        texto = f"{n / MB:.2f} MB"
    else:
        texto = f"{n / 1024:.1f} KB"
    return texto.replace(".", ",")


def _pct(valor: float) -> str:
    """Percentual com vírgula; uma casa decimal abaixo de 10%.

    Sem a casa, 5,2% contra um pedido de 5% leria como "5 contra 5".
    """
    texto = f"{valor:.1f}" if valor < 10 else f"{valor:.0f}"
    return texto.replace(".", ",")


# ---------------------------------------------------------------- o alvo


def _parse_alvo_mb(texto: str) -> int:
    """Converte o texto do campo de alvo (em MB) para um inteiro de bytes.

    Aceita vírgula ou ponto como separador decimal e ignora espaços nas
    pontas. Levanta `ValueError` para texto vazio, não numérico, zero ou
    negativo.
    """
    texto = texto.strip().replace(",", ".")
    if not texto:
        raise ValueError(MB_INVALIDO)
    try:
        valor = float(texto)
    except ValueError:
        raise ValueError(MB_INVALIDO) from None
    # `not (valor > 0)` também recusa NaN; `isfinite` recusa inf/1e400, que
    # estourariam em `int()` com uma mensagem em inglês (ou nenhuma).
    if not math.isfinite(valor) or valor <= 0:
        raise ValueError(MB_INVALIDO)
    return int(valor * MB)


def _parse_alvo_pct(texto: str) -> float:
    """Converte o texto do campo de alvo relativo (em %) para um número.

    Mesmas regras de `_parse_alvo_mb` quanto a vírgula e espaços. Aceita de
    mais que 0 até 100; fora disso (ou não numérico) levanta `ValueError`.
    """
    texto = texto.strip().replace(",", ".")
    if not texto:
        raise ValueError(PCT_INVALIDO)
    try:
        valor = float(texto)
    except ValueError:
        raise ValueError(PCT_INVALIDO) from None
    if not (0 < valor <= 100):
        raise ValueError(PCT_INVALIDO)
    return valor


def alvo_das_opcoes(opcoes: dict) -> Alvo:
    """Lê o modo e o campo ativos. Só o campo ativo é validado."""
    if opcoes.get("modo", "relativo") == "relativo":
        return Alvo.relativo(_parse_alvo_pct(str(opcoes.get("pct", ""))))
    return Alvo.absoluto(_parse_alvo_mb(str(opcoes.get("mb", ""))))


def _texto_alvo_nao_atingido(r: CompressResult, alvo: Alvo) -> str:
    """Uma linha calma, com o conseguido e o pedido NA MESMA BASE.

    O alvo relativo é "reduzir PARA N%", o que sobra; `reduction_pct` é o que
    foi removido. Misturar as duas bases faria 95% removidos parecerem uma
    falha contra um pedido de 5%. Aqui os dois números são o que ficou.
    """
    if alvo.modo == "relativo":
        ficou = 100.0 * r.final_bytes / r.original_bytes if r.original_bytes else 100.0
        frase = (
            f"Ficou em {_pct(ficou)}% do original, "
            f"e você pediu {f'{alvo.valor:g}'.replace('.', ',')}%"
        )
    else:
        frase = f"Ficou em {_mb(r.final_bytes)}, e você pediu {_mb(int(alvo.valor))}"
    return f"{frase}. É o menor tamanho possível sem perder mais qualidade."


# ---------------------------------------------------------------- arquivos


def _filtrar_caminhos(caminhos: Iterable[Path]) -> tuple[list[Path], int]:
    """Separa os caminhos que o app sabe comprimir dos que ele ignora.

    Devolve `(aceitos, quantidade_ignorada)`. Um caminho é aceito se for um
    arquivo existente com extensão em `EXTENSOES_ACEITAS` (sem distinguir
    maiúsculas). Pastas, arquivos inexistentes e extensões desconhecidas
    contam como ignorados. Mantém a ordem recebida.
    """
    aceitos: list[Path] = []
    total = 0
    for p in caminhos:
        total += 1
        if p.suffix.lower() in EXTENSOES_ACEITAS and p.is_file():
            aceitos.append(p)
    return aceitos, total - len(aceitos)


def _formatos_dos_arquivos(caminhos: Iterable[Path]) -> set[Formato]:
    """Os formatos dos caminhos, pela extensão (já filtrados)."""
    return {_FORMATO_DA_EXTENSAO[p.suffix.lower()] for p in caminhos}


def _conversao_possivel(entradas: Iterable[Formato]) -> bool:
    """"Converter para WebP" só faz algo se houver PNG ou JPEG.

    Sem nenhum arquivo solto ainda não há o que restringir: a opção fica
    disponível.
    """
    entradas = set(entradas)
    return not entradas or bool(entradas & _CONVERSIVEIS)


def _alavancas_aplicaveis(
    entradas: Iterable[Formato], converter_webp: bool
) -> frozenset[str]:
    """Quais alavancas (chaves de `ladder.ALAVANCAS`) mudam algo.

    Uma alavanca vale se a coluna que ela controla existe no `Params` da
    escada que o arquivo vai percorrer, e essa escada é a do formato de
    SAÍDA (com a conversão, um PNG percorre a de WebP). Sem arquivos, todas.
    """
    # Dedupe que preserva a ordem recebida: iterar um `set` de enum dependeria
    # do PYTHONHASHSEED, e um bug de união ("=" no lugar de "|=") só apareceria
    # em parte das execuções.
    entradas = list(dict.fromkeys(entradas))
    if not entradas:
        return frozenset(ALAVANCAS)
    aplicaveis: set[str] = set()
    for entrada in entradas:
        saida = formatos.formato_de_saida(entrada, converter_webp)
        colunas = {c.name for c in fields(formatos.para(saida).Params)}
        aplicaveis |= {t for t, coluna in ALAVANCAS.items() if coluna in colunas}
    return frozenset(aplicaveis)


# ---------------------------------------------------------------- textos de resultado


def _subamostragem(valor: object) -> str:
    nomes = {-1: "croma da fonte", 0: "4:4:4", 1: "4:2:2", 2: "4:2:0"}
    return nomes.get(valor, f"subamostragem {valor}")  # type: ignore[call-overload]


# Como mostrar cada coluna conhecida de `Params`. Uma coluna que não está
# aqui é mostrada como `nome valor`: um formato novo nunca derruba o log.
_FORMATADORES_DE_COLUNA: dict[str, Callable[[object], str]] = {
    "colors": lambda v: "sem quantizar" if v is None else f"{v} cores",
    "lossy": lambda v: f"lossy {v}",
    "oxipng": lambda v: f"oxipng {v}",
    # `None` é o degrau sem perda do WebP, mas o log de tentativas não sabe de
    # onde o arquivo veio: para um JPEG de entrada essa frase seria mentira.
    # A afirmação fica só em `_texto_resultado`, onde há o formato de entrada.
    "quality": lambda v: "qualidade máxima" if v is None else f"qualidade {v}",
    "subsampling": _subamostragem,
    "scale_pct": lambda v: f"{v}%",
    "fps": lambda v: "orig" if v is None else f"{v:g}fps",
}


def _descrever_params(params: object) -> str:
    """Uma linha com todas as colunas de um `Params` de qualquer formato.

    Percorre `dataclasses.fields`, sem supor quais colunas existem.
    """
    partes = []
    for campo in fields(params):  # type: ignore[arg-type]
        valor = getattr(params, campo.name)
        formatador = _FORMATADORES_DE_COLUNA.get(campo.name)
        partes.append(
            formatador(valor) if formatador is not None else f"{campo.name} {valor}"
        )
    return " · ".join(partes)


def _texto_tentativa(a: Attempt, total: int) -> str:
    """Uma tentativa da busca, para os detalhes de cada arquivo."""
    if a.erro is not None:
        mensagem = a.erro if len(a.erro) <= 200 else a.erro[:200] + "..."
        return f"degrau {a.index}/{total - 1} falhou: {mensagem}"
    return (
        f"degrau {a.index}/{total - 1} · {_descrever_params(a.params)} "
        f"→ {_mb(a.size_bytes)}"
    )


def _sem_perda(r: CompressResult) -> bool:
    """O resultado pode ser descrito como sem perda?

    A regra é por formato de ENTRADA, e só vale onde é verdade. PNG nos
    degraus sem quantizar e sem escalar é só recompressão. WebP no degrau
    sem perda também. JPEG NUNCA: a entrada já é lossy, então reempacotar
    degrada de novo mesmo no degrau mais conservador (spec, "JPEG é perda
    sobre perda"), inclusive quando a saída é o degrau sem perda do WebP.
    GIF também fica de fora: nenhum degrau dele é garantidamente exato.
    """
    if r.already_optimized or r.params is None:
        return False
    if r.formato_entrada not in (Formato.PNG, Formato.WEBP):
        return False
    # Limite conhecido, não verificado de ponta a ponta: um PNG cinza de 16 bits
    # passa por `_para_8_bits` em qualquer degrau do WebP (o do PNG copia o
    # arquivo nos degraus 0-1), então para essa entrada a frase pode ser falsa.
    if r.formato_saida is Formato.PNG:
        return r.params.colors is None and r.params.scale_pct == 100
    if r.formato_saida is Formato.WEBP:
        return r.params.quality is None and r.params.scale_pct == 100
    return False


def _texto_ja_otimizado(r: CompressResult, converteu_webp: bool) -> str:
    """Por que o original foi mantido, sem prometer o que não aconteceu.

    Com a conversão pedida, o arquivo nunca percorreu a escada do próprio
    formato, então "já estava otimizado" seria uma afirmação sobre ela.
    """
    rotulo = ROTULO_FORMATO[r.formato_saida]
    if (
        converteu_webp
        and r.formato_entrada in _CONVERSIVEIS
        and r.formato_saida is not Formato.WEBP
    ):
        return (
            f"Nenhum degrau de WebP ficou menor que o original; cópia mantida "
            f"({rotulo}), a escada de {rotulo} não foi tentada"
        )
    return f"Já estava otimizado, cópia mantida ({rotulo})"


def _texto_resultado(r: CompressResult, converteu_webp: bool = False) -> str:
    """A linha de resultado de um arquivo.

    O que se PROMETE vem só do que `r` diz que foi escrito (`formato_saida`,
    `dst`): nunca se anuncia um `.webp` que não existe. `converteu_webp` (se o
    lote pediu a conversão) só serve para EXPLICAR por que o original foi
    mantido, e só quando `r` confirma que foi isso que aconteceu.
    """
    if r.already_optimized:
        texto = _texto_ja_otimizado(r, converteu_webp)
        return f"{r.src.name}: {texto[0].lower()}{texto[1:]} → {r.dst.name}"
    texto = (
        f"{r.src.name}: {_mb(r.original_bytes)} → {_mb(r.final_bytes)} "
        f"(−{r.reduction_pct:.0f}%)"
    )
    if r.formato_saida is not r.formato_entrada:
        texto += (
            f" · {ROTULO_FORMATO[r.formato_entrada]} → "
            f"{ROTULO_FORMATO[r.formato_saida]}"
        )
    if _sem_perda(r):
        texto += " · sem perda"
    return f"{texto} → {r.dst.name}"


def resultado_para_tela(
    r: CompressResult, converteu_webp: bool, alvo: Alvo
) -> dict[str, object]:
    """O que a linha de um arquivo pronto mostra, já em texto final.

    A tela não decide nada: cada frase sai daqui, das mesmas funções que os
    testes cobrem, para a página e o texto completo nunca divergirem.
    """
    conversao = None
    if r.formato_saida is not r.formato_entrada:
        conversao = (
            f"{ROTULO_FORMATO[r.formato_entrada]} → {ROTULO_FORMATO[r.formato_saida]}"
        )
    return {
        "texto": _texto_resultado(r, converteu_webp),
        "antes": _mb(r.original_bytes),
        "depois": _mb(r.final_bytes),
        "reducao": round(r.reduction_pct),
        "ja_otimizado": r.already_optimized,
        "explicacao": _texto_ja_otimizado(r, converteu_webp) if r.already_optimized else None,
        "sem_perda": _sem_perda(r),
        "conversao": conversao,
        "nome_saida": r.dst.name,
        "aviso": None if r.hit_target else _texto_alvo_nao_atingido(r, alvo),
    }


def miniatura(caminho: Path) -> str | None:
    """O primeiro quadro do arquivo, pequeno, como `data:` para a página.

    Falha macio: miniatura é enfeite, e um arquivo que o Pillow não abre vai
    falhar com uma mensagem melhor na compressão logo em seguida.
    """
    try:
        from PIL import Image

        with Image.open(caminho) as img:
            img.draft("RGB", LADO_DA_MINIATURA)  # JPEG grande: decodifica já reduzido
            quadro = img.convert("RGBA")
        quadro.thumbnail(LADO_DA_MINIATURA)
        saida = io.BytesIO()
        quadro.save(saida, format="PNG")
    except Exception:  # noqa: BLE001 - enfeite nunca derruba o lote
        return None
    return "data:image/png;base64," + base64.b64encode(saida.getvalue()).decode("ascii")


# ---------------------------------------------------------------- a sessão

Publica = Callable[[str, dict], None]


class Sessao:
    """A `App` do Tkinter sem os widgets: ferramentas, lote, progresso.

    Avisa a tela só por `publica(tipo, dados)`. Os métodos públicos são
    chamados pela ponte da página, cada um numa linha do pywebview; o estado
    que duas linhas podem tocar ao mesmo tempo fica sob `_trava`.
    """

    def __init__(
        self,
        publica: Publica,
        *,
        comprimir: Callable[..., CompressResult] = compress_file,
        achar_ferramentas: Callable[[Path], Tools] = find_tools,
        baixar_gifsicle: Callable[[Path], object] = download_gifsicle,
        fazer_miniatura: Callable[[Path], str | None] = miniatura,
        bin_dir: Path = BIN_DIR,
    ) -> None:
        self._publica = publica
        self._comprimir = comprimir
        self._achar_ferramentas = achar_ferramentas
        self._baixar_gifsicle = baixar_gifsicle
        self._fazer_miniatura = fazer_miniatura
        self._bin_dir = bin_dir

        self.tools: Tools | None = None
        self.erro_ferramentas: str | None = None
        self.cancelar = threading.Event()
        self._trava = threading.Lock()
        self.trabalhando = False
        self._thread: threading.Thread | None = None
        # Formatos do último conjunto recebido; vazio antes de qualquer um.
        self.entradas: set[Formato] = set()
        self.ultima_pasta: Path | None = None

        # Progresso do lote atual, em unidades de tentativa.
        self.total_arquivos = 0
        self.arquivos_concluidos = 0
        self.tentativas_arquivo_atual = 0

    # ---------- ferramentas ----------

    def checar_ferramentas(self) -> dict:
        """Procura as ferramentas. Sem ffmpeg nada funciona; sem gifsicle
        (só fora do pacote, que o traz) o GIF comprime menos."""
        try:
            self.tools = self._achar_ferramentas(self._bin_dir)
            self.erro_ferramentas = None
        except MissingToolError as exc:
            self.tools = None
            self.erro_ferramentas = str(exc)
            return {"ok": False, "erro": self.erro_ferramentas, "falta_gifsicle": False}
        return {
            "ok": True,
            "erro": None,
            "falta_gifsicle": self.tools.gifsicle is None,
            "gifsicle_url": GIFSICLE_URL,
        }

    def baixar_gifsicle(self) -> dict:
        """Baixa o gifsicle para `bin/` e procura as ferramentas de novo."""
        try:
            self._baixar_gifsicle(self._bin_dir)
        except DownloadError as exc:
            return {"ok": False, "erro": str(exc)}
        self.checar_ferramentas()
        return {"ok": self.tools is not None and self.tools.gifsicle is not None, "erro": None}

    # ---------- o que vale para o que foi solto ----------

    def regras(self, converter_webp: bool) -> dict:
        """Quais alavancas e se a conversão valem para os últimos arquivos.

        Uma alavanca que não faria nada fica desligada em vez de aceitar o
        clique e ignorá-lo em silêncio. Sem conversão possível (só GIF),
        manter o formato é o único estado válido, e as duas opções travam.
        """
        possivel = _conversao_possivel(self.entradas)
        aplicaveis = _alavancas_aplicaveis(self.entradas, converter_webp and possivel)
        return {
            "alavancas": sorted(aplicaveis),
            "conversao_possivel": possivel,
        }

    # ---------- o lote ----------

    def comprimir(self, caminhos: Iterable[str | Path], opcoes: dict) -> dict:
        """Começa um lote. Devolve na hora; o andamento chega por eventos.

        A ordem das recusas é a da janela Tk: lote em andamento, ferramentas,
        nada aproveitável, alvo inválido. Os arquivos ignorados são contados
        mesmo quando nada sobra, para a tela poder dizer por quê.
        """
        with self._trava:
            if self.trabalhando:
                return _recusa(
                    "ocupado", "Aguarde", "Já existe uma compressão em andamento."
                )
            if self.tools is None:
                return _recusa(
                    "sem_ferramentas",
                    "Ferramenta ausente",
                    self.erro_ferramentas or "O ffmpeg não foi encontrado.",
                )

            arquivos, ignorados = _filtrar_caminhos(Path(c) for c in caminhos)
            if not arquivos:
                return {
                    **_recusa("nada", "Nada a fazer", "Nenhuma imagem válida."),
                    "ignorados": ignorados,
                }

            self.entradas = _formatos_dos_arquivos(arquivos)
            converter_pedido = bool(opcoes.get("webp", False))
            regras = self.regras(converter_pedido)

            # Lido AQUI, antes da linha de trabalho: ela recebe um `Alvo`
            # (valor congelado), nunca o que a página tem agora. Um alvo
            # relativo só vira bytes dentro de `compress_file`, arquivo a
            # arquivo.
            try:
                alvo = alvo_das_opcoes(opcoes)
            except (ValueError, OverflowError) as exc:
                return {
                    **_recusa("alvo", "Alvo inválido", str(exc)),
                    "ignorados": ignorados,
                    **regras,
                }

            escolhidas = opcoes.get("alavancas") or {}
            toggles = Toggles(
                palette=bool(escolhidas.get("palette", True)),
                lossy=bool(escolhidas.get("lossy", True)),
                scale=bool(escolhidas.get("scale", True)),
                fps=bool(escolhidas.get("fps", True)),
            )
            # O pedido pode estar marcado com só GIF na entrada; o que vale é
            # o que ele pode fazer.
            converter_webp = converter_pedido and regras["conversao_possivel"]

            self.trabalhando = True
            self.cancelar.clear()
            self._iniciar_lote(len(arquivos))
            itens = [
                {"id": i, "nome": a.name, "tamanho": _mb(a.stat().st_size)}
                for i, a in enumerate(arquivos)
            ]
            self._publica("lote", {"itens": itens, "ignorados": ignorados})
            self._thread = threading.Thread(
                target=self._trabalhar,
                args=(arquivos, alvo, toggles, converter_webp),
                name="comprime-ai-lote",
                daemon=True,
            )
            self._thread.start()
        return {"ok": True, "ignorados": ignorados, "itens": itens, **regras}

    def cancelar_lote(self) -> None:
        """Para o lote já: sinaliza e interrompe a ferramenta da vez.

        Sem interromper, o cancelamento esperava o ffmpeg do degrau atual
        terminar, o que num GIF grande são vários segundos.
        """
        self.cancelar.set()
        interromper_processos()

    def encerrar(self, timeout: float = FECHAR_JOIN_TIMEOUT_SEGUNDOS) -> None:
        """A janela vai fechar: cancela, interrompe e espera a limpeza.

        A linha de trabalho precisa terminar para rodar o `finally` de
        `compress_file` que remove o tmpdir; sem isso, um `gifc_*` cheio de
        tentativas fica em %TEMP% e o ffmpeg/gifsicle continua órfão. Antes,
        só se esperava, e numa máquina lenta o ffmpeg da vez passava do prazo
        (aconteceu no GitHub Actions). Agora a ferramenta é interrompida, e a
        interrupção se repete enquanto se espera: entre uma e outra a linha
        pode ter começado o degrau seguinte. O prazo continua valendo.
        """
        self.cancelar.set()
        limite = time.monotonic() + timeout
        thread = self._thread
        while True:
            interromper_processos()
            if thread is None or not thread.is_alive():
                return
            restante = limite - time.monotonic()
            if restante <= 0:
                return
            thread.join(timeout=min(0.1, restante))

    # ---------- a linha de trabalho ----------
    #
    # Tudo daqui para baixo roda fora da linha que chamou `comprimir`. Nada
    # aqui fala com a tela: só `self._publica` e `self.cancelar`.

    def _trabalhar(
        self,
        arquivos: list[Path],
        alvo: Alvo,
        toggles: Toggles,
        converter_webp: bool,
    ) -> None:
        assert self.tools is not None
        cancelado = False
        try:
            for i, arquivo in enumerate(arquivos):
                if self.cancelar.is_set():
                    cancelado = True
                    break
                self._publica("arquivo", {"id": i, "estado": "andando"})
                capa = self._fazer_miniatura(arquivo)
                if capa is not None:
                    self._publica("miniatura", {"id": i, "src": capa})
                try:
                    r = self._comprimir(
                        arquivo, alvo, toggles, self.tools,
                        converter_webp=converter_webp,
                        on_progress=lambda a, t, i=i: self._tentativa(i, a, t),
                        should_cancel=self.cancelar.is_set,
                    )
                except Cancelled:
                    cancelado = True
                    self._publica("arquivo", {"id": i, "estado": "cancelado"})
                    break
                except Exception as exc:  # falha em um arquivo não derruba o lote
                    self._concluir_arquivo()
                    self._publica("erro_arquivo", {"id": i, "mensagem": str(exc)})
                    continue
                self.ultima_pasta = r.dst.parent
                self._concluir_arquivo()
                self._publica(
                    "resultado",
                    {"id": i, **resultado_para_tela(r, converter_webp, alvo)},
                )
        finally:
            with self._trava:
                self.trabalhando = False
            self._publica(
                "fim",
                {"cancelado": cancelado, "tem_pasta": self.ultima_pasta is not None},
            )

    def _tentativa(self, i: int, a: Attempt, total: int) -> None:
        self.tentativas_arquivo_atual += 1
        self._publica(
            "tentativa",
            {"id": i, "texto": _texto_tentativa(a, total), "erro": a.erro is not None},
        )
        self._publicar_progresso()

    # ---------- progresso do lote ----------

    def _iniciar_lote(self, total_arquivos: int) -> None:
        """Zera o progresso no começo de cada lote."""
        self.total_arquivos = total_arquivos
        self.arquivos_concluidos = 0
        self.tentativas_arquivo_atual = 0
        self._publicar_progresso()

    def _concluir_arquivo(self) -> None:
        self.arquivos_concluidos += 1
        self.tentativas_arquivo_atual = 0
        self._publicar_progresso()

    def progresso(self) -> float:
        """Progresso do lote inteiro, de 0 a 100, não de um arquivo isolado.

        Conta em unidades de tentativa: cada arquivo custa cerca de
        TENTATIVAS_ESPERADAS_POR_ARQUIVO codificações, então a barra anda de
        forma suave mesmo com um único GIF, em vez de ficar parada em zero por
        vinte segundos e pular direto para 100.
        """
        if self.total_arquivos <= 0:
            return 0.0
        esperado = self.total_arquivos * TENTATIVAS_ESPERADAS_POR_ARQUIVO
        feito = (
            self.arquivos_concluidos * TENTATIVAS_ESPERADAS_POR_ARQUIVO
            + min(self.tentativas_arquivo_atual, TENTATIVAS_ESPERADAS_POR_ARQUIVO)
        )
        return min(100.0, 100.0 * feito / esperado)

    def _publicar_progresso(self) -> None:
        self._publica(
            "progresso",
            {
                "pct": self.progresso(),
                "feitos": self.arquivos_concluidos,
                "total": self.total_arquivos,
            },
        )


def _recusa(motivo: str, titulo: str, mensagem: str) -> dict:
    return {"ok": False, "motivo": motivo, "titulo": titulo, "mensagem": mensagem}
