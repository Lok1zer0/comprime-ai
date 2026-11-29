"""Contrato comum a todos os módulos de formato.

Fica fora de `__init__` para que cada módulo de formato possa importá-lo
sem ciclo com o registro.
"""

from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Protocol

from gifc.probe import ImagemInfo
from gifc.tools import Tools


TIMEOUT_SEGUNDOS = 600

# O `.exe` é um programa sem console, e cada programa de console que ele lança
# ganha um console NOVO, visível. Medido: seis chamadas ao ffmpeg a partir de
# um `pythonw` abriram 15 janelas do Terminal do Windows. Com esta flag,
# nenhuma. Fora do Windows a flag não existe e não faz falta.
_SEM_JANELA = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

# Os processos externos em andamento, para `interromper_processos` poder
# matá-los quando o lote é cancelado ou a janela fecha.
_em_andamento: set[subprocess.Popen] = set()
_trava = threading.Lock()


class EncodeError(Exception):
    """Um dos estágios de codificação falhou.

    Dentro do `encode_fn` do `compress_file` quer dizer "ESTE degrau falhou":
    tenta-se de novo e, se persistir, a busca segue para o próximo.
    """


class FormatoNaoSuportado(Exception):
    """O formato não tem módulo em `gifc.formatos`.

    Não é um `EncodeError` de propósito: aquele é "este degrau falhou,
    continue", e este é "este arquivo é impossível". Nenhum retry nem
    degrau seguinte resolve.
    """


def executar(cmd: list[str], etapa: str) -> None:
    """Roda um programa externo; qualquer falha vira `EncodeError`.

    `etapa` é o nome do estágio, usado nas mensagens ao usuário. O processo
    roda sem janela e fica registrado enquanto vive, para poder ser
    interrompido (`interromper_processos`); interrompido, ele volta como
    `EncodeError`, como qualquer outra falha.
    """
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_SEM_JANELA,
        )
    except OSError as exc:
        raise EncodeError(f"Falha ao executar {etapa}: {exc}") from exc

    with _trava:
        _em_andamento.add(proc)
    try:
        try:
            _saida, erro = proc.communicate(timeout=TIMEOUT_SEGUNDOS)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            proc.communicate()
            raise EncodeError(f"{etapa} demorou demais e foi interrompido.") from exc
    finally:
        with _trava:
            _em_andamento.discard(proc)

    if proc.returncode != 0:
        raise EncodeError(f"{etapa} falhou: {(erro or '').strip()[:500]}")


def interromper_processos() -> int:
    """Mata os processos externos em andamento. Devolve quantos eram.

    Para o cancelamento e o fechamento da janela não esperarem o ffmpeg da
    vez terminar: numa máquina lenta isso passava do prazo de fechar, e o
    processo saía deixando a pasta temporária e um ffmpeg órfão. Cada
    `executar` interrompido volta como `EncodeError`.
    """
    with _trava:
        vivos = list(_em_andamento)
    for proc in vivos:
        try:
            proc.kill()
        except OSError:
            pass  # já tinha terminado
    return len(vivos)


class ModuloFormato(Protocol):
    """O que todo módulo em `gifc.formatos` expõe.

    - `Params`: dataclass congelada (hashável) com uma coluna por alavanca.
    - `TABELA`: a escada do formato, do sacrifício menos ao mais perceptível.
    - `SENTIDOS`: para cada campo de `Params`, `"maior"` se um valor mais
      ALTO é mais agressivo (ex.: `lossy`) ou `"menor"` se um valor mais
      BAIXO é (ex.: `colors`, `scale_pct`, `fps`). `None` conta como o
      maior valor possível ("sem limite"/original). O teste de invariante
      de monotonicidade lê este mapa e exige que ele cubra TODOS os campos.
    - `SEM_PERDA`: os índices da TABELA cujo tamanho NÃO é comparável ao dos
      demais — na prática os degraus sem perda. É sempre um prefixo
      (`(0,)`, `(0, 1)`, ou `()` quando não há nenhum). A bisecção só é
      correta numa curva de tamanho monótona, e um degrau sem perda quebra
      a monotonia: em arte chapada ele é muito MENOR que os com perda logo
      abaixo (ver `gifc.compress`). Por isso o prefixo é codificado à parte
      e só o resto da escada é bisectado. O teste de meta em
      `tests/test_ladder.py` falha se o campo faltar ou for incoerente.
    - `NEUTROS`: para cada coluna controlada por um toggle (ver
      `ladder.ALAVANCAS`), o valor MENOS agressivo dela — o que ela assume
      com a alavanca desligada. É por formato porque não é universal: 256
      cores no GIF, mas "não quantizar" (`None`) no PNG.
    - `toggles_efetivos(toggles, tools) -> Toggles` (OPCIONAL): ajusta os
      toggles às ferramentas disponíveis. Quem o chama é
      `formatos.toggles_efetivos`, que devolve os toggles inalterados se o
      módulo não o define.
    - `chave_de_equivalencia(params, tools) -> Hashable` (OPCIONAL): duas
      `Params` com a mesma chave geram o MESMO arquivo com estas ferramentas
      (p. ex. o nível do oxipng, sem oxipng instalado). Quem a usa é
      `formatos.sem_equivalentes`, que mantém só o primeiro de cada grupo
      para não gastar uma codificação à toa.
    - `codificar`: parte sempre de `src` e escreve `dst`; devolve o tamanho.
    """

    Params: type
    TABELA: tuple[Any, ...]
    SENTIDOS: dict[str, str]
    SEM_PERDA: tuple[int, ...]
    NEUTROS: dict[str, object]

    def codificar(
        self, src: Path, dst: Path, params: Any, info: ImagemInfo, tools: Tools
    ) -> int: ...
