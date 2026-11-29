# Componentes de terceiros

O executável do **Comprime Aí** carrega componentes de terceiros. Os quatro
principais, que fazem a compressão, vêm primeiro; depois, os que formam a
janela e o que vai junto com o Python. Nenhum deles foi modificado: cada um é
o artefato oficial do projeto de origem, na versão exata listada.

O texto integral da licença de cada componente está na pasta
[`licencas/`](licencas/), copiado dos próprios pacotes instalados.

Todas as versões aqui foram lidas **de dentro do pacote construído**, não do
ambiente da máquina de build: os três binários respondendo `--version`, e o
Pillow pelo `PIL._version` de dentro do arquivo embutido no `.exe`.

---

## ffmpeg 9.0.2

| | |
|---|---|
| Versão empacotada | `n9.0.2-47-gb204e94e90-20261106` |
| Licença | LGPL (ver a nota sobre a versão abaixo) |
| Código-fonte | <https://github.com/FFmpeg/FFmpeg>, tag [`n9.0.2`](https://github.com/FFmpeg/FFmpeg/releases/tag/n9.0.2) |
| Página do projeto | <https://ffmpeg.org/> |
| Como é usado | Executável separado (`ffmpeg.exe`), chamado por linha de comando |

**Procedência.** É o build LGPL para win64 do
[BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds), extraído sem
modificação e espelhado nos
[releases deste projeto](https://github.com/Lok1zer0/comprime-ai/releases/tag/ferramentas-v1)
porque a BtbN apaga autobuilds antigos e a URL original morreu em menos de
quatro semanas. O espelho mantém o build reproduzível.

**Sobre a versão da LGPL.** O ffmpeg é LGPL 2.1 ou posterior por padrão. A
configuração *deste* build (que se lê no próprio binário, com
`ffmpeg -version`) traz `--enable-version3` e **não** traz `--enable-gpl`.
Pela documentação do ffmpeg, `--enable-version3` eleva a licença para a
versão 3; então o binário empacotado é **LGPL v3**, e não é um build GPL.
Há um teste automatizado que confere as duas marcas no binário de dentro do
pacote (`tests/test_pacote.py::test_o_ffmpeg_do_pacote_e_o_build_lgpl`).

**Conformidade com a LGPL.** O ffmpeg vai como executável separado e é invocado
por linha de comando: não é ligado ao nosso programa. Quem quiser trocar a
versão do ffmpeg pode substituir o `ffmpeg.exe` sem recompilar nada nosso.

---

## gifsicle 1.95

| | |
|---|---|
| Versão empacotada | `LCDF Gifsicle 1.95` |
| Licença | **GPL versão 2, e somente a versão 2** |
| Código-fonte | <https://github.com/kohler/gifsicle> |
| Página do projeto | <https://www.lcdf.org/gifsicle/> |
| Como é usado | Executável separado (`gifsicle.exe`), chamado por linha de comando |

**Procedência.** Binário para win64 de
[eternallybored.org/misc/gifsicle](https://eternallybored.org/misc/gifsicle/),
baixado de URL fixada na versão 1.95 e conferido por tamanho e SHA256 (ver
`gifc/tools.py`).

**A versão da GPL é "somente a 2", e isso não é detalhe.** O README do gifsicle
diz, textualmente: *"This code is distributed under the GNU General Public
License, Version 2 (and only Version 2)."* O arquivo `COPYING` do repositório é
o texto da GPL versão 2. Não há cláusula "ou, à sua escolha, qualquer versão
posterior"; portanto **não** é GPL-2-ou-posterior.

Copyright (C) 1997-2025 Eddie Kohler.

---

## oxipng 10.2.1

| | |
|---|---|
| Versão empacotada | `oxipng 10.2.1` |
| Licença | MIT |
| Código-fonte | <https://github.com/oxipng/oxipng>, tag [`v10.2.1`](https://github.com/oxipng/oxipng/releases/tag/v10.2.1) |
| Como é usado | Executável separado (`oxipng.exe`), chamado por linha de comando |

Copyright (c) 2016 Joshua Holmer.

---

## Pillow 10.3.0

| | |
|---|---|
| Versão empacotada | `10.3.0` |
| Licença | HPND (*Historical Permission Notice and Disclaimer*) |
| Código-fonte | <https://github.com/python-pillow/Pillow>, tag [`10.3.0`](https://github.com/python-pillow/Pillow/tree/10.3.0) |
| Como é usado | **Biblioteca Python**, embutida dentro do executável |

É o único dos quatro que não é um programa separado: o Pillow é importado pelo
nosso código e vai compilado dentro do `.exe` (os módulos Python no arquivo
embutido, os codecs como `_webp` e `_imaging` como `.pyd`).

The Python Imaging Library (PIL) is Copyright © 1997-2011 by Secret Labs AB e
Copyright © 1995-2011 by Fredrik Lundh and contributors. Pillow is Copyright ©
2010-2024 by Jeffrey A. Clark and contributors.

---

## A janela (desde a 1.0.0)

A interface é uma página HTML dentro de uma janela do Windows, desenhada
pelo **Microsoft Edge WebView2**. Estes componentes vão dentro do executável;
todos têm licenças permissivas, que pedem só que o aviso de copyright e o
texto da licença acompanhem a distribuição.

| Componente | Versão | Licença | Texto | Código-fonte |
|---|---|---|---|---|
| pywebview | 6.2.1 | BSD 3-Clause | [`licencas/pywebview.txt`](licencas/pywebview.txt) | <https://github.com/r0x0r/pywebview> |
| pythonnet (Python.NET) | 3.2.1 | MIT | [`licencas/pythonnet.txt`](licencas/pythonnet.txt) | <https://github.com/pythonnet/pythonnet> |
| clr_loader | 0.3.1 | MIT | [`licencas/clr_loader.txt`](licencas/clr_loader.txt) | <https://github.com/pythonnet/clr-loader> |
| cffi | 2.0.0 | MIT | [`licencas/cffi.txt`](licencas/cffi.txt) | <https://github.com/python-cffi/cffi> |
| pycparser | 3.0 | BSD 3-Clause | [`licencas/pycparser.txt`](licencas/pycparser.txt) | <https://github.com/eliben/pycparser> |
| bottle | 0.13.5 | MIT | [`licencas/bottle.txt`](licencas/bottle.txt) | <https://github.com/bottlepy/bottle> |
| proxy_tools | 0.1.0 | MIT | [`licencas/proxy_tools.txt`](licencas/proxy_tools.txt) | <https://github.com/jtushman/proxy_tools> |
| typing_extensions | 4.15.0 | PSF 2.0 | [`licencas/typing_extensions.txt`](licencas/typing_extensions.txt) | <https://github.com/python/typing_extensions> |
| WebView2 SDK (Microsoft) | 1.0.3856.49 | estilo BSD de 3 cláusulas | [`licencas/webview2-sdk.txt`](licencas/webview2-sdk.txt) | <https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49> |

O WebView2 SDK são três DLLs que o pywebview traz
(`Microsoft.Web.WebView2.Core.dll`, `Microsoft.Web.WebView2.WinForms.dll` e
`WebView2Loader.dll`). Copyright (C) Microsoft Corporation. All rights
reserved. O motor que desenha a página, o **WebView2 Runtime**, NÃO vai no
executável: é um componente do Windows, instalado pela Microsoft.

### Fontes

| Fonte | Licença | Texto |
|---|---|---|
| Orbitron | SIL Open Font License 1.1, com o nome reservado "Orbitron" | [`gifc/web/fonts/OFL-Orbitron.txt`](gifc/web/fonts/OFL-Orbitron.txt) |
| Rajdhani (Medium, SemiBold e Bold) | SIL Open Font License 1.1 | [`gifc/web/fonts/OFL-Rajdhani.txt`](gifc/web/fonts/OFL-Rajdhani.txt) |

Vão sem modificação, dentro do executável, para o programa funcionar sem
internet. Orbitron: Copyright 2018 The Orbitron Project Authors. Rajdhani:
Copyright (c) 2014, Indian Type Foundry.

---

## O que vai junto com o Python

| Componente | Versão | Licença | Texto |
|---|---|---|---|
| Python (o interpretador, embutido pelo PyInstaller) | 3.12 | PSF License | [`licencas/python.txt`](licencas/python.txt) |
| Bibliotecas que o Pillow embute (FreeType, HarfBuzz, libjpeg-turbo, libpng, libwebp, zlib, xz e outras) | as do Pillow 10.3.0 | várias, todas permissivas | [`licencas/pillow-e-bibliotecas-embutidas.txt`](licencas/pillow-e-bibliotecas-embutidas.txt) |

A licença do FreeType pede este reconhecimento na documentação: *Portions of
this software are copyright © The FreeType Project (www.freetype.org). All
rights reserved.*

---

## Licença do conjunto

O **código próprio** deste projeto é GPL-3.0: ver [`LICENSE`](LICENSE).

Cada componente de terceiros continua sob a licença dele, listada acima. De
todos, apenas o gifsicle tem licença que impõe condições fortes a quem
redistribui: o ffmpeg é LGPL, e os demais (oxipng, Pillow, os componentes da
janela, o Python e as fontes) têm licenças permissivas, que conviveriam com
praticamente qualquer licença de projeto.

**Como o pacote é montado, em termos factuais:** o `.exe` do Comprime Aí é um
arquivo único que carrega, além do nosso código e do Pillow, os três binários
de terceiros **inalterados**. Em tempo de execução eles são extraídos para uma
pasta temporária e executados como processos separados, recebendo caminhos de
arquivo por linha de comando. Não há ligação de código entre o nosso programa
e o ffmpeg, o gifsicle ou o oxipng: nenhum deles é compilado junto nem carregado
como biblioteca.

> **Ponto aberto, para decisão do dono do projeto antes de publicar.** Como
> caracterizar juridicamente o conjunto (agregação de programas independentes,
> em que cada um mantém a sua licença, ou obra combinada) não é uma afirmação
> que este arquivo deva fazer por conta própria, e ela importa porque a GPL
> versão 2 **somente** do gifsicle e a GPL-3.0 do nosso código não são
> compatíveis entre si para uma obra combinada. A descrição factual de como o
> pacote é montado está no parágrafo acima, que é o que a decisão precisa.

Quem quiser relicenciar o projeto para algo mais permissivo deve começar pelo
gifsicle: é o único componente que impede isso, e o README dele oferece uma
licença alternativa mediante contato com o autor.
