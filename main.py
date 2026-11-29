"""Entrypoint do Comprime Aí, o compressor de imagens (GIF, PNG, JPEG e WebP)."""

from __future__ import annotations

import sys


def main() -> int:
    from gifc.gui_web import main as abre_a_janela

    return abre_a_janela()


if __name__ == "__main__":
    sys.exit(main())
