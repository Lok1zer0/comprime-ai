# Interface web (pywebview), no estilo do ViralCut: desenho

Data: 2026-11-28.

## Intenção

O dono do projeto pediu que o Comprime Aí ganhe a mesma linguagem visual do
ViralCut, que acabou de migrar a interface de Tkinter para pywebview, e que
tudo seja testado na cara nova antes da release v1.0.0. A release e o post do
LinkedIn esperam por isto.

Ele saiu e pediu a implementação direta: as decisões abaixo são minhas, para
ele revisar na volta.

## O que foi provado antes de desenhar (spike)

As duas partes frágeis, testadas primeiro, como o ViralCut fez com a dele:

1. **Arrastar do Explorer entrega o caminho completo.** Num pywebview 6.2.1
   com o WebView2, um arrasto OLE de verdade (o mesmo mecanismo do Explorer,
   com o objeto de dados que o próprio shell do Windows cria) entregou os dois
   caminhos, inclusive numa pasta `Área de Trabalho ção`, com acento e
   espaço.
2. **Funciona dentro de um `.exe` onefile.** Empacotado com PyInstaller, o
   teste abriu com o motor `edgechromium` em 1,2 a 1,4 s e recebeu o arrasto
   do mesmo jeito.

O ViralCut não recebe arquivos arrastados na tela web (usa a janela de abrir
arquivo), então isto não vinha provado de lá.

## Decisões

- **Visual:** o do ViralCut. Fundo `#080912` com a grade de 44 px, laranja
  `#FF8C00`, Orbitron nos títulos e Rajdhani no texto (as duas OFL, dentro do
  pacote, sem internet), bordas de 4 px, nenhum brilho, texto de 13 px para
  cima com contraste AA. A tira de filme do ViralCut fica de fora: é a marca
  de um programa de vídeo e não diz nada num compressor de imagem.
- **Só web.** O Tkinter sai do produto, como no ViralCut. O `tkinterdnd2`
  deixa de ser dependência.
- **Requisito:** Windows 10 ou 11 com o WebView2. O Windows 11 já traz; sem
  ele, o programa mostra uma caixa de mensagem nativa do Windows (sem Tk) que
  explica e oferece abrir a página oficial da Microsoft. Não há launcher para
  instalar sozinho, como no ViralCut: o Comprime Aí é um `.exe` só.
- **Textos:** só português, como hoje. Nenhum travessão em texto de
  interface.
- **Arrastar:** a janela inteira aceita arquivos, não só a área marcada. O
  realce aparece enquanto um arquivo passa por cima.

## Arquitetura (a do ViralCut, em ponto menor)

1. **`gifc/interface.py`:** a lógica sem tela. As funções puras que hoje
   estão no `app.py` (formatação, leitura do alvo, filtro de arquivos,
   alavancas aplicáveis, textos de resultado) e uma `Sessao`, que faz o que
   a classe `App` fazia fora dos widgets: ferramentas, lote, linha de
   trabalho, cancelamento, progresso. Ela avisa a tela por um único
   `publica(tipo, dados)`.
2. **`gifc/gui_web.py`:** a janela. O `js_api` (`Api`), o despachante que
   leva os eventos à página em lote a cada ~100 ms, a soltura de arquivos,
   a janela de abrir arquivo, o fechamento e a abertura.
3. **`gifc/web/`:** `index.html`, `estilo.css`, `app.js` e as fontes.
4. **`gifc/webview2.py`:** a checagem do runtime pelo registro, a mesma do
   ViralCut.
5. **`gifc/icone.py`:** o que sobrevive do `tema.py` sem Tk: a identidade na
   barra de tarefas, o `.ico` derivado do logo e a barra de título escura.

Lições do ViralCut que entram como estão: motor forçado e conferido depois
de subir, porta local aleatória a cada abertura (a fixa do pywebview deixaria
outro processo servir a página com a ponte injetada), página com CSP sem
nada inline, eventos só pelo despachante e em JSON ASCII.

## Comportamento: tudo o que a janela Tk fazia

- arrastar e "Escolher arquivos";
- arquivos ignorados contados e avisados;
- alvo relativo (padrão 50%) ou em MB, com os presets Discord 10,
  WhatsApp 16, 5 e 2, e só o campo ativo editável;
- as quatro alavancas, desligadas quando não se aplicam ao que foi solto;
- manter formato ou converter para WebP, travado quando só há GIF;
- validação do alvo com mensagem clara;
- progresso do lote por tentativa, resultado por arquivo, aviso calmo de
  alvo não atingido, erro de um arquivo sem derrubar o lote;
- cancelar, abrir a pasta, compressão em andamento recusando outro lote;
- ffmpeg ausente com mensagem clara; gifsicle ausente (só fora do pacote)
  com a pergunta de baixar;
- fechar no meio do lote cancela e espera a limpeza por até 2 s.

O que a tela nova acrescenta: uma linha por arquivo, com miniatura, antes e
depois e as tentativas recolhidas num "detalhes".

## Testes

- A lógica (`interface`) com os testes que já existem, mais os da `Sessao`.
- A ponte e o despachante com uma janela falsa.
- **De ponta a ponta numa janela de verdade**, com um roteiro que mexe na
  página e arrasta arquivos pelo OLE, do mesmo jeito que o Explorer.
- **No `.exe`:** arrastar arquivos reais e conferir os comprimidos no disco.
