# Comprime Aí 1.0.0

Deixa **GIF, PNG, JPEG e WebP** mais leves perdendo o mínimo de qualidade
possível. Você arrasta os arquivos para a janela, diz quanto quer encolher, e o
programa procura sozinho a melhor qualidade que cabe nesse tamanho.

**Tudo acontece no seu computador.** Nenhum arquivo é enviado para a internet.
Não tem conta, não tem cadastro, não precisa de conexão e não instala nada no
sistema: é um arquivo só, que você apaga quando quiser.

---

## Antes de baixar: o Windows vai reclamar

O programa não tem assinatura digital (um certificado custa mais do que o
projeto vale hoje), então o Windows mostra uma tela azul dizendo **"O Windows
protegeu o seu computador"**. Isso é esperado e acontece com qualquer programa
novo de autor pequeno.

Para abrir mesmo assim:

1. Clique em **Mais informações**
2. Clique em **Executar assim mesmo**

Se preferir não fazer isso, não baixe. É uma decisão razoável.

---

## Baixar

**Um arquivo só, 70 MB:** `comprime-ai.exe`, no fim desta página.

São 70 MB porque o ffmpeg vai dentro: é o que permite o programa funcionar
sem você instalar mais nada. Não precisa extrair nem instalar: abre em cerca
de 2 segundos, e é assim todas as vezes.

## Usar, em três passos

1. **Abra** o `comprime-ai.exe`
2. **Arraste** os arquivos para qualquer lugar da janela (pode ser vários de
   uma vez), ou clique em **Escolher arquivos**
3. **Espere.** Os comprimidos aparecem na mesma pasta dos originais, com
   `_comprimido` no nome

**Os originais nunca são alterados.** O programa só escreve arquivos novos.

---

## O que esperar

O padrão é reduzir para 50% do tamanho original. Medido com esse padrão:

| Arquivo | Tamanho | Virou | Reduziu |
|---|---|---|---|
| GIF de tela gravada, 618×779, 30 quadros | 490 KB | 171 KB | **65%** |
| PNG de captura de interface, 618×779 | 26 KB | 11 KB | **59%** |
| JPEG de foto, 4032×3024 (tamanho de celular) | 6,4 MB | 2,9 MB | **54%** |

Todos passam de 50% porque é isso que o padrão pede: o programa escolhe o
degrau de maior qualidade que **cabe** no alvo, e o que cabe costuma sobrar um
pouco. **Pedindo mais, vem mais:** com o alvo em 25%, aquele mesmo JPEG cai
78%. E quando não dá para chegar ao alvo, o programa **avisa**, em vez de fingir
que chegou.

Imagens de tela são quase instantâneas; fotos grandes levam alguns segundos.

> As fotos usadas na medição são sintéticas (ruído de baixa frequência
> ampliado): comportam-se como foto para o compressor, mas não são uma amostra
> de uso real. O GIF e o PNG são capturas de verdade.

## Formatos

**GIF, PNG, JPEG e WebP.** PNG e JPEG também podem ser convertidos para WebP,
em "Formato de saída". Costuma render mais que comprimir no formato original,
mas gera um arquivo que alguns programas antigos não abrem.

**GIF animado é o caso principal** e funciona normalmente. PNG e WebP
*animados* não são aceitos: só o primeiro quadro seria comprimido e a animação
se perderia, então o programa recusa com mensagem clara em vez de estragar o
arquivo.

---

## Requisitos

Windows 10 ou 11, 64 bits, com o Microsoft Edge WebView2, um componente do
Windows que já vem no Windows 11 e na maioria dos Windows 10 atualizados. Se
faltar, o programa avisa e oferece a página oficial da Microsoft para
instalar. Testado no Windows 11.

## Licença

Código aberto sob **GPL-3.0**: você pode usar, estudar e modificar. O
executável carrega ffmpeg, gifsicle, oxipng, Pillow e os componentes da janela,
cada um na licença dele, sem modificação; as versões exatas e os links do código-fonte estão em
[`THIRD-PARTY-LICENSES.md`](https://github.com/Lok1zer0/comprime-ai/blob/main/THIRD-PARTY-LICENSES.md).
