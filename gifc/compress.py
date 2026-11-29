"""Orquestração: de um GIF de entrada ao arquivo comprimido final."""

from __future__ import annotations

import errno
import math
import shutil
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from gifc import formatos
from gifc.formatos.base import EncodeError
from gifc.ladder import Toggles, aplicar_toggles
from gifc.probe import Formato, ImagemInfo, probe
from gifc.search import (
    FALHOU,
    Attempt,
    Cancelled,
    CancelFn,
    ProgressFn,
    RungFailed,
    SearchResult,
    find_best,
)
from gifc.tools import Tools

SUFIXO = "_comprimido"


@dataclass(frozen=True)
class Alvo:
    """O que o usuário quer: um tamanho fixo ou uma fração de cada entrada.

    Um alvo relativo depende do arquivo, então quem chama não consegue
    transformá-lo em bytes antes de o arquivo ser medido: `compress_file`
    chama `bytes_para` depois do `probe`, e é esse número que vale dali em
    diante (limite da busca, piso e `hit_target`).
    """

    modo: str  # "absoluto" (bytes) ou "relativo" (percentual da entrada)
    valor: float

    @classmethod
    def absoluto(cls, bytes_: int) -> Alvo:
        if bytes_ <= 0:
            raise ValueError("O alvo deve ser maior que zero.")
        return cls("absoluto", bytes_)

    @classmethod
    def relativo(cls, pct: float) -> Alvo:
        # `not (0 < pct <= 100)` também recusa NaN, que falha toda comparação.
        if not (0 < pct <= 100):
            raise ValueError("O percentual deve ser maior que 0 e no máximo 100.")
        return cls("relativo", float(pct))

    def bytes_para(self, tamanho_original: int) -> int:
        """O alvo em bytes para uma entrada de `tamanho_original` bytes."""
        if self.modo == "absoluto":
            return int(self.valor)
        # Nunca 0: um alvo de zero byte não cabe em nada.
        return max(1, math.floor(tamanho_original * self.valor / 100))


class CompressError(Exception):
    """Nenhum degrau da escada produziu um resultado utilizável."""


MSG_NOME_LONGO = (
    "O nome do arquivo comprimido não cabe no limite do Windows. Renomeie o "
    "arquivo com um nome mais curto, ou mova-o para uma pasta de caminho mais "
    "curto."
)

# Os códigos com que o Windows recusa um caminho pela forma ou pelo tamanho.
# Medidos nesta máquina: criar um componente de 270 caracteres dá EINVAL, e
# mover para um de 263 dá ERROR_INVALID_NAME.
_ERRO_INVALID_NAME = 123
_ERRO_FILENAME_EXCED_RANGE = 206
_ERRO_BUFFER_OVERFLOW = 111
_WINERROS_DE_NOME = frozenset(
    {_ERRO_INVALID_NAME, _ERRO_FILENAME_EXCED_RANGE, _ERRO_BUFFER_OVERFLOW}
)


def _e_erro_de_nome(exc: OSError) -> bool:
    """Se `exc` é o sistema recusando o CAMINHO, e não negando permissão.

    O `winerror` vem primeiro e não é redundante: o Python mapeia
    `ERROR_FILENAME_EXCED_RANGE` (206) para `ENOENT`, **o mesmo errno de
    "a pasta não existe"** (3). Só o código do Windows distingue os dois, e
    confundi-los manda a pessoa renomear um arquivo quando o problema era a
    pasta, ou o contrário. Os outros dois caem em `EINVAL`, mas estão na lista
    porque depender desse mapeamento seria depender de detalhe do CPython.
    """
    if getattr(exc, "winerror", None) in _WINERROS_DE_NOME:
        return True
    return exc.errno in (errno.ENAMETOOLONG, errno.EINVAL)


def _mensagem_de_destino(dst: Path, exc: OSError) -> str:
    """O que dizer ao usuário quando o destino não aceita ser escrito.

    Duas mensagens e não uma: dizer "o nome não cabe" sobre uma pasta sem
    permissão manda a pessoa renomear um arquivo que não tem nada de errado.
    """
    if _e_erro_de_nome(exc):
        return MSG_NOME_LONGO
    return (
        f"Não foi possível criar o arquivo comprimido em {dst.parent}: "
        f"{exc.strerror or exc}"
    )


def _sondar_destino(dst: Path) -> None:
    """Confirma que `dst` pode ser criado, criando e apagando um arquivo vazio.

    **Sonda, não calcula.** O limite de caminho do Windows varia com a chave
    `LongPathsEnabled` do registro, com o sistema de arquivos e entre caminho
    local e UNC; qualquer número embutido aqui estaria errado em alguma
    máquina. Perguntar ao sistema de arquivos é a única resposta que vale para
    a máquina em que o programa está rodando.

    Chamada ANTES de codificar. Sem isso o usuário espera a compressão inteira
    para então receber o erro — num GIF grande, meio minuto jogado fora antes
    de saber que o nome não cabe.

    Um detalhe que torna a sondagem indispensável em vez de redundante:
    `Path.exists()` devolve `False` calado num caminho inválido, então o laço
    de `unique_output_path` nem roda e ele entrega o caminho impossível como
    se estivesse livre.
    """
    try:
        with dst.open("xb"):
            pass
    except FileExistsError:
        # Alguém criou o arquivo entre `unique_output_path` e aqui. O caminho é
        # válido, que é o que a sondagem quer saber -- e apagar o arquivo de
        # outra pessoa seria perda de dado causada por uma verificação.
        return
    except OSError as exc:
        raise CompressError(_mensagem_de_destino(dst, exc)) from exc
    dst.unlink(missing_ok=True)


def _escrever_destino(dst: Path, escrever: Callable[[], object]) -> None:
    """Executa a escrita final, traduzindo `OSError` em `CompressError`.

    Rede de segurança: a sondagem já recusou o destino impossível antes de
    codificar, então aqui só chega corrida — alguém mexeu na pasta no meio do
    caminho. Uma rede que quase nunca dispara custa nada, e sem ela a falha
    chegaria à interface como texto do sistema.
    """
    try:
        escrever()
    except OSError as exc:
        raise CompressError(_mensagem_de_destino(dst, exc)) from exc


@dataclass
class CompressResult:
    src: Path
    dst: Path
    original_bytes: int
    final_bytes: int
    params: Any | None  # o `Params` do formato do arquivo; None se já otimizado
    hit_target: bool
    already_optimized: bool
    # `formato_saida` é o formato do arquivo que FOI escrito, não o pedido:
    # se a conversão não rendeu e o original foi copiado, é o da entrada.
    formato_entrada: Formato
    formato_saida: Formato
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def reduction_pct(self) -> float:
        if self.original_bytes == 0:
            return 0.0
        return 100.0 * (1 - self.final_bytes / self.original_bytes)


def unique_output_path(src: Path, formato: Formato | None = None) -> Path:
    """`gato.gif` -> `gato_comprimido.gif`, sem nunca sobrescrever.

    Com `formato`, a extensão é a desse formato (a do mapa em
    `gifc.formatos`, nunca `formato.value`); sem ele, a de `src`.
    """
    ext = src.suffix if formato is None else formatos.extensao(formato)
    base = src.with_name(f"{src.stem}{SUFIXO}{ext}")
    if not base.exists():
        return base
    n = 2
    while True:
        candidato = src.with_name(f"{src.stem}{SUFIXO}_{n}{ext}")
        if not candidato.exists():
            return candidato
        n += 1


def _try_path(tmpdir: Path, index: int, formato: Formato) -> Path:
    """Caminho do arquivo intermediário de um degrau dentro do tmpdir.

    Único lugar que sabe a convenção `try_{index}{extensão}` — usado tanto ao
    codificar quanto ao localizar o vencedor depois da busca. A extensão
    segue o formato de SAÍDA da escada em uso (é o WebP numa conversão)
    porque o Pillow escolhe o formato de saída por ela.
    """
    return tmpdir / f"try_{index}{formatos.extensao(formato)}"


def montar_escada(
    formato: Formato, info: ImagemInfo, toggles: Toggles, tools: Tools
) -> tuple[list[Any], int]:
    """A escada que se percorre para `formato`, e quantos dos seus primeiros
    degraus são o prefixo sem perda (`SEM_PERDA`) que a bisecção não pode
    atravessar.

    O prefixo é calculado sobre a MESMA transformação da escada inteira (os
    toggles efetivos e as duas deduplicações, a dos toggles e a dos degraus
    equivalentes nesta máquina): elas mantêm o primeiro de cada grupo e o
    prefixo é o começo da tabela, então o dele é o começo da escada.
    """
    modulo = formatos.para(formato)
    toggles = formatos.toggles_efetivos(formato, toggles, tools)
    escada = formatos.sem_equivalentes(
        formato, aplicar_toggles(modulo.TABELA, info, toggles, modulo.NEUTROS),
        tools,
    )
    prefixo = formatos.sem_equivalentes(
        formato,
        aplicar_toggles(
            modulo.TABELA[: len(modulo.SEM_PERDA)], info, toggles, modulo.NEUTROS
        ),
        tools,
    )
    return escada, len(prefixo)


def _sondar(
    index: int, params: Any, encode_fn: Callable[[int, Any], int]
) -> Attempt[Any]:
    """Uma codificação, com `RungFailed` virando um `Attempt` de tamanho
    `FALHOU`: o mesmo tratamento que `find_best` dá a cada sonda sua."""
    try:
        return Attempt(index, params, encode_fn(index, params))
    except RungFailed as exc:
        return Attempt(index, params, FALHOU, exc.mensagem)


def _sondar_prefixo(
    escada: Sequence[Any],
    n_prefixo: int,
    encode_fn: Callable[[int, Any], int],
    should_cancel: CancelFn | None,
) -> Iterator[Attempt[Any]]:
    """Sonda os degraus do prefixo sem perda, em ordem e um a um. É preguiçoso:
    quem consome decide se o próximo chega a ser codificado."""
    for i in range(n_prefixo):
        if should_cancel is not None and should_cancel():
            raise Cancelled()
        yield _sondar(i, escada[i], encode_fn)


def buscar(
    escada: Sequence[Any],
    n_prefixo: int,
    alvo: int,
    encode_fn: Callable[[int, Any], int],
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> SearchResult[Any]:
    """O degrau de MAIOR qualidade de `escada` que cabe em `alvo`.

    `find_best` bisecta, e a bisecção só é correta numa curva de tamanho
    monótona. Os `n_prefixo` primeiros degraus (os sem perda, ver
    `SEM_PERDA` em `gifc.formatos.base`) quebram essa monotonia, então são
    codificados um a um, em ordem, FORA da bisecção; só a cauda é bisectada.
    Vence o menor índice entre todos os que cabem, do prefixo e da cauda.

    Um degrau do prefixo que cabe encerra a busca: ele tem índice menor que
    qualquer coisa da cauda, e é o que o critério escolheria de qualquer
    forma. O pior caso (nada cabe) custa o prefixo inteiro mais a bisecção.

    Índices e total em `Attempt`/`on_progress` são os da escada inteira.
    Se nada cabe, devolve o menor tamanho medido, com `hit_target=False`.
    """
    if not escada:
        raise ValueError("A escada de qualidade está vazia.")
    total = len(escada)
    tentativas: list[Attempt[Any]] = []

    def registrar(tentativa: Attempt[Any]) -> None:
        tentativas.append(tentativa)
        if on_progress is not None:
            on_progress(tentativa, total)

    cabe_no_prefixo = False
    for tentativa in _sondar_prefixo(escada, n_prefixo, encode_fn, should_cancel):
        registrar(tentativa)
        if tentativa.size_bytes <= alvo:
            cabe_no_prefixo = True
            break

    if not cabe_no_prefixo and n_prefixo < total:
        # `find_best` enxerga só a cauda, com índices locais; deslocar de
        # volta para os da escada inteira, aqui e no `encode_fn`.
        find_best(
            escada[n_prefixo:], alvo,
            lambda i, params: encode_fn(i + n_prefixo, params),
            on_progress=lambda a, _total: registrar(
                replace(a, index=a.index + n_prefixo)
            ),
            should_cancel=should_cancel,
        )

    cabem = [t for t in tentativas if t.size_bytes <= alvo]
    if cabem:
        escolhido = min(cabem, key=lambda t: t.index)
    else:
        # `min` fica com o primeiro dos empatados: o primeiro medido.
        escolhido = min(tentativas, key=lambda t: t.size_bytes)
    return SearchResult(
        index=escolhido.index,
        params=escolhido.params,
        size_bytes=escolhido.size_bytes,
        hit_target=bool(cabem),
        attempts=tentativas,
    )


def medir_conservadores(
    escada: Sequence[Any],
    n_elegiveis: int,
    encode_fn: Callable[[int, Any], int],
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> SearchResult[Any] | None:
    """O MENOR resultado entre os `n_elegiveis` primeiros degraus de `escada`,
    ou `None` se `n_elegiveis` é 0.

    É o regime de uma entrada que JÁ cabe no alvo: aí o pedido é "menor de
    graça", não "menor a qualquer custo", e só os degraus mais conservadores
    entram em consideração: o prefixo sem perda e, para quem não tem prefixo
    (GIF, JPEG), o degrau 0, o menos danoso da escada. Ser elegível NÃO é ser
    sem perda: `SEM_PERDA` continua querendo dizer "comprovadamente sem perda".
    Todos os elegíveis são medidos (vale o menor tamanho, não o primeiro) e
    nenhum degrau além deles. `hit_target` aqui só diz que algo foi medido;
    quem chama o recalcula contra o alvo do usuário.
    """
    total = len(escada)
    tentativas: list[Attempt[Any]] = []
    for tentativa in _sondar_prefixo(escada, n_elegiveis, encode_fn, should_cancel):
        tentativas.append(tentativa)
        if on_progress is not None:
            on_progress(tentativa, total)
    if not tentativas:
        return None
    # `min` fica com o primeiro dos empatados: o de menor índice.
    menor = min(tentativas, key=lambda t: t.size_bytes)
    return SearchResult(
        index=menor.index,
        params=menor.params,
        size_bytes=menor.size_bytes,
        hit_target=menor.size_bytes != FALHOU,
        attempts=tentativas,
    )


def compress_file(
    src: Path,
    alvo: Alvo,
    toggles: Toggles,
    tools: Tools,
    converter_webp: bool = False,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> CompressResult:
    """Comprime `src` buscando o melhor resultado que cabe em `alvo`.

    `alvo` é resolvido aqui, depois de medir a entrada: um alvo relativo vale
    por arquivo. Tudo abaixo trabalha com os bytes já resolvidos.

    Com `converter_webp`, um PNG ou JPEG percorre a escada de WebP. Se nenhum
    degrau ficar menor que a entrada o original é copiado, e então
    `formato_saida` (e a extensão de `dst`) é o da entrada: o resultado diz o
    que foi escrito, não o que foi pedido.
    """
    src = Path(src)
    info = probe(src)
    target_bytes = alvo.bytes_para(info.size_bytes)

    saida = formatos.formato_de_saida(info.formato, converter_webp)
    modulo = formatos.para(saida)

    # Antes de qualquer codificação: o destino aceita ser escrito? Os DOIS
    # destinos possíveis, porque numa conversão que não rende o original é
    # copiado com a extensão da entrada, não com a da saída pedida -- e
    # sondar só um deixaria o outro falhar no fim, que é o que esta sondagem
    # existe para evitar.
    possiveis = [saida] if saida is info.formato else [saida, info.formato]
    for formato_possivel in possiveis:
        _sondar_destino(unique_output_path(src, formato_possivel))

    escada, n_prefixo = montar_escada(saida, info, toggles, tools)
    # Três situações, pelo alvo do USUÁRIO contra a entrada e por haver ou não
    # conversão de formato:
    #
    # - A entrada NÃO cabe no alvo: percorre-se a escada o quanto for preciso
    #   (`buscar`). O alvo é, então, menor que a entrada.
    # - A entrada JÁ cabe e o formato de saída é o MESMO: o melhor resultado que
    #   cabe é a própria entrada, e "menor" passa a significar "menor de
    #   graça". Só os degraus mais conservadores são elegíveis
    #   (`medir_conservadores`): o prefixo sem perda e o degrau 0 (o único, em
    #   GIF e JPEG, que não têm prefixo). Se nenhum encolhe o arquivo a
    #   resposta é `already_optimized`. O degrau 0 é o menos danoso da escada,
    #   então nunca se troca qualidade visível por um arredondamento. Sem este
    #   piso, o alvo padrão de 10 MB faria o PNG que a própria ferramenta gerou
    #   ser quantizado a 128 cores só para economizar 2 KB num arquivo que já
    #   cabia 2 mil vezes.
    # - A entrada já cabe, mas o usuário PEDIU a conversão (a caixa "Converter
    #   para WebP"): marcá-la já é o consentimento para recodificar, e deixá-la
    #   sem efeito no alvo padrão seria pior que não oferecê-la. A escada
    #   inteira é elegível, mas o limite da busca é "menor que a entrada": sem
    #   ele o degrau sem perda do WebP, maior que uma foto, "caberia" no alvo,
    #   venceria por ser o de maior qualidade e o original voltaria. O limite é
    #   só da busca; `hit_target` continua sendo contra o alvo do usuário.
    mesmo_formato = saida == info.formato
    entrada_cabe_no_alvo = info.size_bytes <= target_bytes

    tmpdir = Path(tempfile.mkdtemp(prefix="gifc_"))
    try:
        def encode_fn(index: int, params: Any) -> int:
            # Uma falha transitória do ffmpeg/gifsicle (arquivo temporário
            # ainda travado por antivírus, hiccup de I/O) não pode custar a
            # metade de alta qualidade da escada inteira. Tenta de novo uma
            # vez antes de desistir do degrau; só na segunda falha ele é
            # reportado como RungFailed para a busca tratar como "grande
            # demais".
            #
            # Exceto quando o lote foi cancelado: cancelar interrompe a
            # ferramenta da vez (`interromper_processos`), que volta como
            # EncodeError, e tentar de novo lançaria uma ferramenta NOVA
            # justamente depois do cancelamento.
            ultimo_erro: EncodeError | None = None
            for _tentativa in range(2):
                try:
                    return modulo.codificar(
                        src, _try_path(tmpdir, index, saida),
                        params, info, tools,
                    )
                except EncodeError as exc:
                    if should_cancel is not None and should_cancel():
                        raise Cancelled() from exc
                    ultimo_erro = exc
            assert ultimo_erro is not None  # o loop rodou 2x e sempre falhou
            raise RungFailed(str(ultimo_erro))

        resultado: SearchResult[Any] | None
        if entrada_cabe_no_alvo and mesmo_formato:
            resultado = medir_conservadores(
                escada, max(n_prefixo, 1), encode_fn,
                on_progress=on_progress, should_cancel=should_cancel,
            )
        else:
            resultado = buscar(
                escada, n_prefixo,
                max(0, min(target_bytes, info.size_bytes - 1)), encode_fn,
                on_progress=on_progress, should_cancel=should_cancel,
            )

        if resultado is not None and resultado.size_bytes == FALHOU:
            raise CompressError(
                f"Nenhuma configuração conseguiu comprimir {src.name}. "
                f"O arquivo pode estar corrompido."
            )

        # Arquivos já muito otimizados podem crescer ao serem reescritos, e um
        # WebP pode ficar maior que o PNG/JPEG de origem. Em ambos os casos o
        # original é copiado, no formato (e na extensão) dele. Também é o caso
        # de uma entrada que já cabe no alvo e não tem degrau sem perda
        # (`resultado is None`: GIF e JPEG) ou cujo sem perda não a encolhe.
        if resultado is None or resultado.size_bytes >= info.size_bytes:
            dst = unique_output_path(src, info.formato)
            _escrever_destino(dst, lambda: shutil.copy2(src, dst))
            return CompressResult(
                src=src, dst=dst,
                original_bytes=info.size_bytes,
                final_bytes=dst.stat().st_size,
                params=None,
                hit_target=info.size_bytes <= target_bytes,
                already_optimized=True,
                formato_entrada=info.formato,
                formato_saida=info.formato,
                attempts=[] if resultado is None else resultado.attempts,
            )

        vencedor = _try_path(tmpdir, resultado.index, saida)
        dst = unique_output_path(src, saida)
        _escrever_destino(dst, lambda: shutil.move(str(vencedor), str(dst)))
        return CompressResult(
            src=src, dst=dst,
            original_bytes=info.size_bytes,
            final_bytes=dst.stat().st_size,
            params=resultado.params,
            hit_target=resultado.size_bytes <= target_bytes,
            already_optimized=False,
            formato_entrada=info.formato,
            formato_saida=saida,
            attempts=resultado.attempts,
        )
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
