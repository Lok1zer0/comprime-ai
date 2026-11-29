"""Arquivos de amostra para os roteiros de ponta a ponta.

Pequenos o bastante para o roteiro ser rápido, grandes o bastante para a
compressão ter o que fazer: um GIF animado com cara de tela gravada, uma
captura de interface em PNG, uma "foto" JPEG e um WebP.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def _tela(largura: int = 480, altura: int = 360) -> Image.Image:
    base = Image.new("RGB", (largura, altura), (13, 14, 22))
    d = ImageDraw.Draw(base)
    d.rectangle((0, 0, largura, 48), fill=(19, 20, 29))
    d.rectangle((16, 14, 180, 34), fill=(255, 140, 0))
    for i in range(7):
        y = 70 + i * 40
        d.rectangle((18, y, largura - 18, y + 30), fill=(23, 24, 32))
        d.text((30, y + 9), f"arquivo_{i:02d}.gif   pronto", fill=(230, 230, 230))
    return base


def gif_animado(destino: Path, quadros: int = 20) -> Path:
    base = _tela()
    sequencia = []
    for q in range(quadros):
        f = base.copy()
        ImageDraw.Draw(f).rectangle((18, 70 + (q * 13) % 260, 462, 100 + (q * 13) % 260), fill=(255, 140, 0))
        sequencia.append(f.convert("P", palette=Image.ADAPTIVE, colors=256))
    sequencia[0].save(destino, save_all=True, append_images=sequencia[1:], duration=100, loop=0)
    return destino


def png_de_tela(destino: Path) -> Path:
    _tela(640, 480).save(destino, format="PNG")
    return destino


def foto_jpeg(destino: Path) -> Path:
    ruido = Image.effect_noise((160, 120), 64).convert("RGB").resize((1280, 960), Image.BICUBIC)
    ruido.save(destino, format="JPEG", quality=95)
    return destino


def webp(destino: Path) -> Path:
    ruido = Image.effect_noise((120, 90), 50).convert("RGB").resize((800, 600), Image.BICUBIC)
    ruido.save(destino, format="WEBP", quality=95)
    return destino


def gif_grande(destino: Path, quadros: int = 60) -> Path:
    """Um GIF que leva alguns segundos: para cancelar e fechar no meio."""
    sequencia = []
    for q in range(quadros):
        img = Image.effect_noise((480, 360), 40 + q).convert("RGB")
        sequencia.append(img.convert("P", palette=Image.ADAPTIVE, colors=256))
    sequencia[0].save(destino, save_all=True, append_images=sequencia[1:], duration=40, loop=0)
    return destino


def quatro_formatos(pasta: Path) -> list[Path]:
    pasta.mkdir(parents=True, exist_ok=True)
    return [
        gif_animado(pasta / "tela gravada.gif"),
        png_de_tela(pasta / "captura de tela.png"),
        foto_jpeg(pasta / "foto.jpg"),
        webp(pasta / "imagem.webp"),
    ]
