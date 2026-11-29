"""Os documentos públicos não podem mentir sobre o que vai no pacote.

`THIRD-PARTY-LICENSES.md` identifica cada componente redistribuído pela
versão; as licenças MIT e BSD pedem o texto delas junto da distribuição. Um
número que envelhece ali, ou um link para um texto que sumiu, é
identificação errada do que o usuário recebeu.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
LICENCAS = RAIZ / "THIRD-PARTY-LICENSES.md"
PUBLICOS = [
    RAIZ / "README.md",
    RAIZ / "CONTRIBUTING.md",
    LICENCAS,
    RAIZ / "docs" / "notas-da-release-v1.0.0.md",
]


def _fixadas() -> dict[str, str]:
    """As dependências de runtime fixadas em `requirements.txt`."""
    fixadas = {}
    for linha in (RAIZ / "requirements.txt").read_text(encoding="utf-8").splitlines():
        m = re.fullmatch(r"\s*([A-Za-z0-9_.-]+)==([0-9][^\s#]*)\s*(#.*)?", linha)
        if m:
            fixadas[m.group(1)] = m.group(2)
    return fixadas


def test_ha_dependencias_fixadas_para_conferir():
    assert {"Pillow", "pywebview", "pythonnet", "clr_loader"} <= set(_fixadas())


@pytest.mark.parametrize("pacote", sorted(_fixadas()))
def test_cada_dependencia_fixada_aparece_com_a_mesma_versao(pacote):
    texto = LICENCAS.read_text(encoding="utf-8")
    versao = _fixadas()[pacote]
    nomes = {pacote, pacote.replace("_", "-"), pacote.lower()}
    assert any(re.search(rf"\b{re.escape(n)}\b[^\n]*\b{re.escape(versao)}\b", texto, re.I) for n in nomes), (
        f"{pacote} {versao} não aparece em {LICENCAS.name}"
    )


def test_todo_texto_de_licenca_citado_existe():
    texto = LICENCAS.read_text(encoding="utf-8")
    citados = set(re.findall(r"\]\(((?:licencas|gifc)/[^)]+)\)", texto))
    assert citados
    faltando = [c for c in citados if not (RAIZ / c).is_file()]
    assert faltando == []


def test_todo_arquivo_da_pasta_de_licencas_e_citado():
    """Licença órfã na pasta indica um componente que saiu do pacote, ou um
    que entrou e não foi listado."""
    texto = LICENCAS.read_text(encoding="utf-8")
    orfas = [p.name for p in (RAIZ / "licencas").iterdir() if f"licencas/{p.name}" not in texto]
    assert orfas == []


@pytest.mark.parametrize("documento", PUBLICOS, ids=lambda p: p.name)
def test_nenhum_documento_publico_tem_travessao(documento):
    for n, linha in enumerate(documento.read_text(encoding="utf-8").splitlines(), 1):
        assert "—" not in linha and "–" not in linha, f"{documento.name}:{n}: {linha.strip()}"
