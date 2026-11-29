"""A janela de verdade, de ponta a ponta.

Roda `tests/e2e/roteiro_janela.py` num processo próprio (o pywebview quer a
linha principal do processo para a tela) e confere o relatório. O roteiro
abre o Comprime Aí, arrasta arquivos pelo OLE como o Explorer arrasta, mexe
na página e confere a tela e o disco.

Leva cerca de 20 segundos. Para a suíte rápida: `-m "not e2e"`.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
ROTEIRO = RAIZ / "tests" / "e2e" / "roteiro_janela.py"

pytestmark = [pytest.mark.integration, pytest.mark.e2e]


def _precisa_da_janela() -> None:
    if sys.platform != "win32":
        pytest.skip("a janela é Windows")
    from gifc import webview2

    if not webview2.suficiente(webview2.versao_instalada()):
        pytest.skip("sem o WebView2 nesta máquina")
    from gifc.tools import MissingToolError, find_tools

    try:
        find_tools()
    except MissingToolError:
        pytest.skip("sem o ffmpeg: rode `python tools/build.py --ferramentas`")


def _relatorio(pasta: Path) -> dict:
    arquivo = pasta / "relatorio.json"
    assert arquivo.is_file(), "o roteiro não chegou a escrever o relatório"
    return json.loads(arquivo.read_text(encoding="utf-8"))


def test_roteiro_completo_na_janela(tmp_path):
    _precisa_da_janela()
    r = subprocess.run(
        [sys.executable, str(ROTEIRO), str(tmp_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
    )
    rel = _relatorio(tmp_path)
    falhas = [v for v in rel["verificacoes"] if not v["ok"]]
    assert rel["erro"] is None, rel["erro"]
    assert not falhas, json.dumps(falhas, ensure_ascii=False, indent=1)
    assert r.returncode == 0, r.stderr[-2000:]
    # O roteiro tem dezenas de verificações; poucas significa que um cenário
    # inteiro deixou de rodar sem dizer.
    assert len(rel["verificacoes"]) >= 50, len(rel["verificacoes"])


def test_fechar_no_meio_do_lote_limpa_tudo(tmp_path):
    """Fechar com um lote rodando cancela, espera a limpeza e sai: sem pasta
    temporária de tentativas e sem ffmpeg/gifsicle órfão."""
    _precisa_da_janela()
    temp = Path(tempfile.gettempdir())
    antes = set(temp.glob("gifc_*"))
    r = subprocess.run(
        [sys.executable, str(ROTEIRO), str(tmp_path), "--fechar-no-meio"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
    )
    saiu_em = time.time()
    rel = _relatorio(tmp_path)
    assert rel["erro"] is None, rel["erro"]
    assert all(v["ok"] for v in rel["verificacoes"]), rel["verificacoes"]
    assert r.returncode == 0, r.stderr[-2000:]
    fechou_em = float((tmp_path / "fechou_em.txt").read_text(encoding="utf-8"))
    assert saiu_em - fechou_em < 10, "a janela demorou demais para fechar"
    assert set(temp.glob("gifc_*")) - antes == set(), "sobrou pasta temporária"
    assert _ferramentas_do_projeto_vivas() == [], "sobrou ffmpeg/gifsicle/oxipng órfão"


def _ferramentas_do_projeto_vivas() -> list[str]:
    """ffmpeg, gifsicle e oxipng rodando a partir do `bin/` deste projeto.

    Só os do projeto: outro ffmpeg da máquina (o do WinGet, de outro programa)
    não é assunto deste teste.
    """
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process | Where-Object { $_.Name -in "
         "'ffmpeg.exe','gifsicle.exe','oxipng.exe' } | ForEach-Object { $_.ExecutablePath }"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )
    bin_dir = str(RAIZ / "bin").lower()
    return [linha for linha in r.stdout.splitlines() if linha.strip().lower().startswith(bin_dir)]
