"""Os processos externos (ffmpeg, gifsicle, oxipng): sem janela e interrompíveis.

Duas coisas que o `executar` precisa garantir e que só apareceram com o
programa empacotado:

- **Sem janela de terminal.** O `.exe` é um programa sem console; cada
  programa de console que ele lança ganha um console NOVO, visível. Medido
  nesta máquina: seis chamadas ao ffmpeg a partir de um `pythonw` abriram 15
  janelas do Terminal do Windows; com `CREATE_NO_WINDOW`, nenhuma.
- **Interrompível.** Cancelar ou fechar a janela no meio de um lote esperava
  o ffmpeg da vez terminar. Numa máquina lenta isso passava do prazo de
  fechar, o processo saía e deixava a pasta temporária e um ffmpeg órfão.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time

import pytest

from gifc.formatos import base
from gifc.formatos.base import EncodeError, executar, interromper_processos

DORME = [sys.executable, "-c", "import time; time.sleep(30)"]


def test_executar_esconde_a_janela_do_processo(monkeypatch):
    vistos: list[dict] = []

    class _Popen:
        returncode = 0

        def __init__(self, cmd, **kw):
            vistos.append(kw)

        def communicate(self, timeout=None):
            return "", ""

    monkeypatch.setattr(base.subprocess, "Popen", _Popen)
    executar(["qualquer"], "teste")
    esperado = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    assert vistos[0].get("creationflags", 0) == esperado


def test_executar_continua_capturando_o_erro_da_ferramenta():
    with pytest.raises(EncodeError, match="saiu com erro"):
        executar([sys.executable, "-c", "import sys; sys.stderr.write('saiu com erro'); sys.exit(3)"], "teste")


def test_executar_que_da_certo_nao_levanta():
    executar([sys.executable, "-c", "pass"], "teste")


def test_programa_inexistente_vira_encode_error():
    with pytest.raises(EncodeError, match="Falha ao executar"):
        executar(["nao-existe-este-programa-12345"], "teste")


def test_interromper_mata_o_processo_em_andamento_e_ele_volta_como_erro():
    erro: list[BaseException] = []
    fim = threading.Event()

    def roda():
        try:
            executar(DORME, "dorminhoco")
        except BaseException as exc:  # noqa: BLE001 - inspecionado abaixo
            erro.append(exc)
        fim.set()

    t = threading.Thread(target=roda, daemon=True)
    t.start()
    limite = time.monotonic() + 10
    while not base._em_andamento:
        assert time.monotonic() < limite, "o processo não chegou a começar"
        time.sleep(0.01)
    inicio = time.monotonic()
    assert interromper_processos() == 1
    assert fim.wait(5), "o executar ficou preso depois de interrompido"
    assert time.monotonic() - inicio < 5
    assert isinstance(erro[0], EncodeError)
    assert base._em_andamento == set(), "o processo morto continuou registrado"


def test_interromper_sem_nada_rodando_nao_faz_nada():
    assert interromper_processos() == 0


def test_processo_que_termina_sai_do_registro():
    executar([sys.executable, "-c", "pass"], "teste")
    assert base._em_andamento == set()
