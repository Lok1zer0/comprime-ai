# Comprime Aí

Deixa GIF, PNG, JPEG e WebP mais leves perdendo o mínimo de qualidade
possível. Você arrasta os arquivos, diz quanto quer encolher, e o programa
procura sozinho a melhor qualidade que cabe nesse tamanho.

<!--
GIF de demonstração entra AQUI, logo abaixo da frase de abertura e acima da
seção "Só quero usar": uma gravação curta de tela mostrando arrastar dois ou
três arquivos para a janela e o resultado aparecendo na lista. Sem áudio, sem
cursor piscando, de 5 a 10 segundos. Suba como asset da release e referencie
pela URL dela, para o clone do repositório não carregar o peso.
-->

---

## Só quero usar

**Tudo acontece no seu computador.** Nenhum arquivo é enviado para a internet,
nem no primeiro uso nem depois. O programa não precisa de conexão para
funcionar, não tem conta, não tem cadastro e não instala nada no sistema: é um
arquivo só, que você apaga quando quiser.

### Antes de baixar: o Windows vai reclamar

O programa não tem assinatura digital (um certificado custa mais do que o
projeto vale hoje), então o Windows mostra uma tela azul dizendo
**"O Windows protegeu o seu computador"**. Isso é esperado e acontece com
qualquer programa novo de autor pequeno.

Para abrir mesmo assim:

1. Clique em **Mais informações**
2. Clique em **Executar assim mesmo**

Se preferir não fazer isso, não baixe. É uma decisão razoável.

### Baixar

**[Baixar o Comprime Aí (um arquivo, 70 MB)](https://github.com/Lok1zer0/comprime-ai/releases/download/v1.0.0/comprime-ai.exe)**

São 70 MB porque o ffmpeg vai dentro: é o que permite o programa funcionar sem
você instalar mais nada. Se o link não abrir, a
[página da versão](https://github.com/Lok1zer0/comprime-ai/releases/tag/v1.0.0)
tem o arquivo.

Não precisa extrair nada nem instalar: é um `.exe` só. A abertura leva cerca
de 2 segundos, e é assim todas as vezes.

**Requisitos:** Windows 10 ou 11, 64 bits, com o Microsoft Edge WebView2, um
componente do Windows que desenha a janela. Ele já vem no Windows 11 e na
maioria dos Windows 10 atualizados; se faltar, o programa avisa e oferece a
página oficial da Microsoft para instalar.

### Usar, em três passos

1. **Abra** o `comprime-ai.exe`
2. **Arraste** os arquivos para qualquer lugar da janela (pode ser vários de
   uma vez), ou clique em **Escolher arquivos**
3. **Espere.** Os arquivos comprimidos aparecem na mesma pasta dos originais,
   com `_comprimido` no nome

**Os originais nunca são alterados.** O programa só escreve arquivos novos.

### Formatos aceitos

**GIF, PNG, JPEG e WebP.** PNG e JPEG também podem ser convertidos para WebP,
em "Formato de saída". Costuma render mais que comprimir no formato original,
mas gera um arquivo que alguns programas antigos não abrem.

**GIF animado é o caso principal** e funciona normalmente. Já **PNG e WebP
animados** não são aceitos: só o primeiro quadro seria comprimido e a animação
se perderia, então o programa recusa com mensagem clara em vez de estragar o
arquivo.

### O que esperar

O padrão é **reduzir para 50%** do tamanho original. Medido nesta máquina, com
esse padrão e as quatro alavancas ligadas:

| Arquivo | Tamanho | Virou | Reduziu | Tempo |
|---|---|---|---|---|
| GIF de tela gravada, 618×779, 30 quadros a 10 fps | 490 KB | 171 KB | **65%** | 4 s |
| PNG de captura de interface, 618×779 | 26 KB | 11 KB | **59%** | menos de 1 s |
| JPEG de foto, 4032×3024 (tamanho de celular) | 6,4 MB | 2,9 MB | **54%** | 1 s |
| WebP de foto, 4032×3024 | 2,9 MB | 1,4 MB | **53%** | 12 s |

Todos passam de 50% porque é isso que o padrão pede: o programa escolhe o
degrau de maior qualidade que **cabe** no alvo, e o degrau que cabe costuma
sobrar um pouco. **Pedindo mais, vem mais:** com o alvo em 25%, aquele mesmo
JPEG cai 78% (1,4 MB). O GIF chega a 67% e o programa **avisa que não
alcançou** os 25%, em vez de fingir que chegou.

Fotos grandes levam alguns segundos; imagens de tela são quase instantâneas.

> Como estes números foram obtidos, para você poder descontar: o PNG é uma
> captura real da janela do próprio programa, e o GIF foi montado a partir
> dessa mesma captura, deslizando, para ter a forma de uma gravação de tela.
> As fotos de 4032×3024 são **sintéticas** (ruído de baixa frequência
> ampliado), não fotografias de verdade: elas se comportam como foto para o
> compressor, mas não são uma amostra de uso real. Tamanhos exatos em bytes:
> 501.988→175.032, 26.385→10.894, 6.688.450→3.052.585, 3.032.100→1.428.180.

### Se algo der errado

- **"O nome do arquivo comprimido não cabe no limite do Windows"**: o nome do
  arquivo é comprido demais e, com o `_comprimido` no fim, passa do que o
  Windows aceita. Renomeie o arquivo com um nome mais curto, ou mova-o para
  uma pasta de caminho mais curto. O programa avisa antes de começar, sem
  gastar tempo.
- **Um arquivo falhou e os outros não**: uma falha não interrompe o lote. O
  que deu errado aparece na lista com o motivo.

---

## Quero o código

Python 3.12+. A janela é uma página HTML desenhada pelo WebView2 (o motor do
Edge), por meio do pywebview, no mesmo estilo do ViralCut. Nada vai para a
internet: a página é servida só para a própria janela, por um servidor local
em `127.0.0.1`, numa porta sorteada a cada abertura.

**Quer contribuir?** Leia o [`CONTRIBUTING.md`](CONTRIBUTING.md): como preparar o
ambiente, rodar os testes, e a regra da escada que não pode ser quebrada.

```bash
python -m pip install -r requirements-dev.txt
python tools/build.py --ferramentas
python main.py
```

### A ideia central

A engine não testa todas as combinações de parâmetros. Cada formato tem uma
**escada de qualidade** ordenada do sacrifício menos perceptível ao mais
agressivo, e a busca é uma **bisecção** nessa escada procurando o degrau de
maior qualidade cujo resultado caiba no alvo. São cerca de 5 codificações em
vez de uma por degrau.

| Formato | Degraus | Pipeline |
|---|---|---|
| GIF | 20 | `ffmpeg` (`palettegen`/`paletteuse`, escala, fps) → `gifsicle -O3 --lossy` |
| PNG | 10 | Pillow `quantize()` → `oxipng` |
| JPEG | 12 | Pillow, requalidade e subamostragem; EXIF e ICC preservados, CMYK segue CMYK |
| WebP | 11 | Pillow, `quality` com `method=6` |

Cada formato vive em `gifc/formatos/`, dono da sua tabela de degraus e do seu
codificador. O que é comum (o tipo `Toggles`, a filtragem da tabela pelas
alavancas) fica em `gifc/ladder.py`; a bisecção genérica, em `gifc/search.py`.

**Onde a bisecção não vale, e o que se faz a respeito.** O degrau sem perda é
*incomparável* com o resto, não só fora de ordem: numa captura de tela de
2560×1440, o WebP sem perda dá 4.218 bytes e o degrau seguinte (q90) dá
280.798, 67× maior. A bisecção, sondando o meio e não cabendo, descartaria o
degrau 0 junto. Por isso cada formato declara `SEM_PERDA`, o prefixo de degraus
codificados à parte: `(0,)` no WebP, `(0, 1)` no PNG, vazio no GIF e no JPEG.
Vence o menor índice entre todos os que couberem.

Dentro da cauda ainda existem inversões menores (o pior caso medido é um PNG de
256 para 128 cores num gradiente radial, que fica 38,6% **maior**). Essas ficam
aceitas e documentadas: 13 testes de curva real as registram como `xfail`, para
ficarem visíveis em vez de supostas. Corrigir exigiria varrer a escada inteira,
de ~5 para ~11 codificações por arquivo, e a troca não vale.

**O piso.** Quando a entrada já cabe no alvo e o formato de saída é o mesmo da
entrada, só o prefixo `SEM_PERDA` e o degrau 0 ficam elegíveis: "encolher de
graça", não "encolher a qualquer custo". Sem isso, um PNG de 4,5 KB já otimizado
era quantizado para 128 cores para economizar 1,9 KB. A exceção é a conversão
pedida: marcar "converter para WebP" já é consentimento para recodificar.

### A janela

A mesma divisão do ViralCut, que fez esta migração primeiro:

- **`gifc/interface.py`** é a lógica sem tela: ler o alvo, saber quais
  alavancas valem para os arquivos escolhidos, tocar o lote numa linha de
  trabalho e escrever cada frase de resultado. É testada sem abrir janela.
- **`gifc/gui_web.py`** é a janela: a ponte que a página chama
  (`window.pywebview.api`), o despachante que leva os eventos do lote para a
  página em lote a cada ~100 ms, e a soltura de arquivos.
- **`gifc/web/`** é a página: HTML, CSS, JS e as fontes, tudo local. A
  página não decide nada; ela mostra o que o Python manda.

Arrastar arquivos do Explorer foi a primeira coisa provada, antes de qualquer
tela: o WebView2 entrega o caminho completo de cada arquivo solto, inclusive em
pastas com acento e espaço. Os testes `e2e` refazem essa prova a cada rodada,
com um arrasto de verdade.

### As ferramentas externas

`ffmpeg`, `gifsicle` e `oxipng` ficam em `bin/`, **fora do git**: nenhum
executável de terceiro é commitado. Eles são baixados sob demanda, de URLs fixadas
em versão específica e conferidas por tamanho e SHA256 (`gifc/tools.py`). O
ffmpeg, que tem 132 MB, é guardado em `build/cache-de-pacotes` para um build
limpo não retransferir tudo.

Com os binários em `bin/`, **não é preciso ter nada no PATH** para desenvolver.
A busca tem precedência explícita: pasta do executável congelado, `sys._MEIPASS`,
`bin/`, e o PATH só como último recurso.

### Testes

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Há 14 `xfail` deliberados: 13 das inversões de curva acima e um em
`test_search.py`. Os marcados `integration` executam ffmpeg, gifsicle e oxipng
de verdade; para rodar só os unitários, `-m "not integration"`. Os marcados
`e2e` abrem a janela de verdade e arrastam arquivos para ela pelo mesmo
mecanismo do Explorer (cerca de 20 s). Os de `tests/test_pacote.py` pulam com
mensagem clara quando não existe pacote construído.

### Empacotar

```bash
python tools/build.py --modo onefile # o asset da release
python tools/build.py --modo ambos   # os dois, e aplica a regra de decisão
python tools/build.py --verifica     # confere o pacote sem reconstruir
python tools/build.py --ferramentas  # só baixa ffmpeg, gifsicle e oxipng
```

O `tools/build.py` garante os binários em `bin/`, gera o ícone a partir de
`assets/cai-logo.png` (o `.ico` não é commitado), chama o PyInstaller e mede o
tempo de abertura. Ele recusa o build com o `.exe` do pacote aberto, constrói
numa pasta de estágio e só então substitui `dist/`.

**O modo foi escolhido medindo, não por preferência.** A regra era "`onefile`
abaixo de 10 s de abertura" (pior de três, cronometrado até a janela existir).
Com a janela web, o `onefile` tem 70,1 MiB e abre em 1,5 s, então o asset da
release é um `.exe` único. Na primeira medição, ainda com a janela Tk, o
`onedir` dava 164,0 MiB: o `.exe` único também é um download menos da metade
do tamanho.

O `excludes=` do `comprime-ai.spec` corta 47,9 MiB do que o PyInstaller
arrastaria: o grosso é o `numpy`, que entra porque o hook do `PIL.ImageFilter`
o declara como import escondido, e que nenhum caminho deste programa usa.

### Licença

GPL-3.0 para o código próprio: ver [`LICENSE`](LICENSE).

Os textos integrais das licenças de terceiros estão em [`licencas/`](licencas/).
Os componentes, as versões exatas empacotadas e os links de
código-fonte estão em
[`THIRD-PARTY-LICENSES.md`](THIRD-PARTY-LICENSES.md). O gifsicle é GPL versão 2
**e somente a versão 2**, o que é o ponto que importa para quem pensar em
relicenciar.
