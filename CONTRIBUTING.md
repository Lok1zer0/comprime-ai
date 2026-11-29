# Como contribuir com o Comprime Aí

Que bom que você quer ajudar. Este guia diz como rodar o projeto, como os
testes funcionam e, o mais importante, a única regra do código que, se
quebrada, faz o programa entregar resultados piores **sem dar erro nenhum**.

Tudo no projeto é em português: código, comentários, commits, issues e pull
requests. Escreva em português também.

## O que dá para fazer

- **Reportar um problema**: um arquivo que comprimiu mal, uma mensagem
  confusa, um travamento. Veja "Reportar um problema", no fim.
- **Melhorar a compressão** de um formato, com medição de antes e depois.
- **Adicionar um formato** novo.
- **Melhorar a interface** ou a documentação.

Se for algo grande, abra uma issue antes para conversarmos sobre a ideia. Isso
evita que você gaste um fim de semana num caminho que não vai ser aceito.

## Preparar o ambiente

Precisa de **Windows 10 ou 11 de 64 bits**, com o **Microsoft Edge WebView2**
(que desenha a janela; já vem no Windows 11), e **Python 3.12 ou mais novo**.
O desenvolvimento é feito no Windows 11.

```bash
git clone https://github.com/Lok1zer0/comprime-ai.git
cd comprime-ai
python -m pip install -r requirements-dev.txt
python tools/build.py --ferramentas
python main.py
```

O `--ferramentas` baixa o **ffmpeg**, o **gifsicle** e o **oxipng** para a
pasta `bin/`, a partir de endereços fixados em versão e conferidos por tamanho
e SHA256 (`gifc/tools.py`). São cerca de 135 MB, quase tudo ffmpeg, e só na
primeira vez. Com eles em `bin/`, não é preciso instalar nada no PATH.

Nenhum binário de terceiro vai para o git. Não comite nada de `bin/`, `build/`
nem `dist/`.

## Rodar os testes

```bash
python -m pytest -q
```

- Os testes marcados `integration` executam o ffmpeg, o gifsicle e o oxipng de
  verdade. Para rodar só os unitários, que são rápidos:
  `python -m pytest -q -m "not integration"`.
- 45 testes de `tests/test_probe.py` conferem o nosso leitor de GIF contra o
  `ffprobe`, e **pulam** se ele não estiver no PATH. O ffprobe não faz parte do
  app; para rodá-los, instale um ffmpeg completo, por exemplo com
  `winget install Gyan.FFmpeg`.
- Os marcados `e2e` abrem a janela de verdade e arrastam arquivos para ela
  pelo mesmo mecanismo do Explorer (cerca de 20 s). Para pular:
  `-m "not e2e"`.
- Os de `tests/test_pacote.py` verificam o `.exe` da release e **pulam** quando
  ele não existe. Para rodá-los, construa antes:
  `python tools/build.py --modo onefile`.
- Há **14 `xfail` deliberados**. Treze são inversões conhecidas de tamanho
  entre degraus vizinhos, registradas para ficarem visíveis em vez de
  supostas; o outro, em `tests/test_search.py`, documenta que a bisecção só
  vale numa escada monotônica (a regra abaixo). Se algum deles passar a
  **passar**, investigue antes de comemorar: pode ser que um teste tenha
  deixado de medir o que mede.

O GitHub Actions roda a suíte, com as três ferramentas, em cada push e em
cada pull request, tudo menos os testes do pacote, que precisam do `.exe`
construído. Um PR só entra com ela verde.

## A regra que não pode ser quebrada: a escada é monotônica

O programa não testa todas as combinações de parâmetros. Cada formato tem uma
**escada de qualidade** (`TABELA`, em `gifc/formatos/<formato>.py`), ordenada
do sacrifício menos perceptível ao mais agressivo. Para achar a melhor
qualidade que cabe no tamanho pedido, ele faz uma **bisecção** nessa escada:
testa o meio, e conforme coube ou não, descarta metade.

A bisecção só funciona se **cada degrau for pelo menos tão agressivo quanto o
anterior em todas as colunas ao mesmo tempo**. Se um degrau reduzir as cores
mas aumentar a resolução, por exemplo, o tamanho deixa de crescer numa direção
só, e a bisecção pode descartar justamente a metade onde estava o melhor
resultado. Nada quebra, nenhum erro aparece: o programa só passa a entregar
arquivos piores do que poderia.

Cada formato declara, além da `TABELA`:

- **`SENTIDOS`**: para cada coluna, se um valor `"maior"` ou `"menor"` é o
  mais agressivo.
- **`NEUTROS`**: o valor menos agressivo de cada coluna que o usuário pode
  desligar numa caixa da interface.
- **`SEM_PERDA`**: os degraus sem perda, que não são comparáveis com os outros
  e por isso são testados à parte, fora da bisecção.

O contrato completo está em `ModuloFormato`, em `gifc/formatos/base.py`.

**A regra é verificada automaticamente**, para todos os formatos, por
`tests/test_ladder.py::test_invariante_de_monotonicidade_por_formato`. Se você
mexer numa escada e esse teste falhar, a escada está errada, não o teste.

## Onde fica cada coisa

| Arquivo | O que faz |
|---|---|
| `gifc/formatos/` | Um módulo por formato: escada e codificador |
| `gifc/ladder.py` | As alavancas que o usuário liga e desliga, aplicadas à escada |
| `gifc/search.py` | A bisecção genérica, que não sabe nada de formato |
| `gifc/compress.py` | Orquestra: mede a entrada, busca, grava a saída |
| `gifc/probe.py` | Reconhece o formato **pelo conteúdo**, nunca pela extensão |
| `gifc/tools.py` | Acha e baixa as ferramentas externas |
| `gifc/interface.py` | A lógica da janela, sem tela: alvo, regras, o lote e o progresso |
| `gifc/gui_web.py` | A janela: a ponte com a página, o envio de eventos, a soltura de arquivos |
| `gifc/web/` | A página: HTML, CSS, JS e as fontes |
| `tools/build.py`, `comprime-ai.spec` | O empacotamento com PyInstaller |

## Como escrevemos testes

- **Teste antes do código.** Escreva o teste, veja ele falhar pelo motivo
  certo, e só então escreva o código.
- **Prove que o teste pega o erro.** Depois de passar, quebre de propósito o
  código que ele cobre e confirme que ele falha. Volte o código ao normal.
  Isto não é formalidade: neste projeto já apareceram vários testes que
  passavam contra código errado: um teste de "sem perda" que passava com
  código que reduzia cores, um teste de arrastar arquivo que nunca verificava
  se alguém chamava a função. Um teste que não falha quando devia é pior que
  nenhum, porque dá confiança falsa.
- **Mudou a compressão? Meça.** No PR, diga em que tipo de arquivo mediu e o
  tamanho antes e depois, em bytes. "Ficou melhor" sem número não dá para
  avaliar.

## Trocar a versão de uma ferramenta

Ao atualizar o ffmpeg, o gifsicle ou o oxipng, mude a URL, o tamanho e o
SHA256 em `gifc/tools.py` **e** a versão em `THIRD-PARTY-LICENSES.md`. Há um
teste que lê a versão de dentro do `.exe` e confere contra esse arquivo: a
licença dessas ferramentas exige identificar a versão exata que é distribuída.

O gifsicle é GPL versão 2 e o ffmpeg é LGPL. Antes de propor uma ferramenta
nova, confira se a licença dela pode ser distribuída junto com o resto.

## Pull requests

1. Crie um branch a partir da `main`.
2. Um assunto por PR. Dois consertos independentes são dois PRs.
3. Na descrição, diga **o que** mudou e **por quê**. O "como" o código já
   mostra.
4. A suíte tem de estar verde, aí e no GitHub Actions.

## Reportar um problema

Abra uma issue dizendo:

- a versão do Windows;
- o formato e o tamanho do arquivo;
- o que você esperava e o que aconteceu;
- a mensagem que apareceu, se apareceu, copiada como está.

Se puder, anexe o arquivo que deu problema, mas **só se não for uma imagem
pessoal ou de trabalho**. Issues são públicas.

## Licença

O Comprime Aí é GPL-3.0. Ao contribuir, você concorda que a sua contribuição
seja distribuída sob a mesma licença.
