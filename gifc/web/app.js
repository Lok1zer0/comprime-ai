/* A janela do Comprime Aí.

   Esta página não decide nada: o alvo, as alavancas que valem e cada frase
   de resultado vêm do Python (`gifc.interface`), pela ponte
   `window.pywebview.api`. Aqui só se lê o que a pessoa escolheu, chama a
   ponte e desenha os eventos que o despachante manda em lote para
   `window.__comprime_eventos`.

   Texto que vem de fora (nome de arquivo, mensagem de erro) entra SEMPRE por
   textContent, nunca como HTML: um arquivo chamado "<img onerror=...>.png"
   tem de aparecer como nome, não rodar. */
(function () {
  "use strict";

  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));

  let api = null;
  let ocupado = false;
  // Itens do lote atual, por id: o <li> e o que já se sabe dele.
  const itens = new Map();

  // ---------------------------------------------------------- utilitários
  function el(tag, classe, texto) {
    const e = document.createElement(tag);
    if (classe) e.className = classe;
    if (texto !== undefined && texto !== null) e.textContent = texto;
    return e;
  }
  function icone(nome, classe) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    if (classe) svg.setAttribute("class", classe);
    const use = document.createElementNS(ns, "use");
    use.setAttribute("href", "#" + nome);
    svg.appendChild(use);
    return svg;
  }

  // ---------------------------------------------------------- avisos flutuantes
  // No máximo MAXIMO_DE_AVISOS na tela, e o mesmo texto não aparece duas
  // vezes: empilhados, eles cobriam a lista, que é onde estão os resultados.
  const MAXIMO_DE_AVISOS = 3;
  function tiraAvisos(filtro = () => true) {
    $$("#avisos .toast").filter(filtro).forEach((t) => t.remove());
  }
  function aviso(texto, tipo = "aviso", duracao = 5000) {
    tiraAvisos((t) => $("span", t).textContent === texto);
    const atuais = $$("#avisos .toast");
    atuais.slice(0, Math.max(0, atuais.length - MAXIMO_DE_AVISOS + 1)).forEach((t) => t.remove());
    const t = el("div", "toast " + tipo);
    t.appendChild(el("span", null, texto));
    const x = el("button", "toast-x");
    x.type = "button";
    x.setAttribute("aria-label", "Fechar aviso");
    x.appendChild(icone("i-x"));
    t.appendChild(x);
    const some = () => {
      t.classList.remove("visivel");
      setTimeout(() => t.remove(), 220);
    };
    x.addEventListener("click", some);
    $("#avisos").appendChild(t);
    requestAnimationFrame(() => t.classList.add("visivel"));
    if (duracao) setTimeout(some, duracao);
  }

  // ---------------------------------------------------------- modal
  // `botoes`: [{rotulo, valor, primario}]. Devolve a Promise do valor
  // escolhido; Esc e o fundo valem o último botão (o "não").
  let fechaModalAtual = null;
  function modal(titulo, paragrafos, botoes = [{ rotulo: "Entendi", valor: true, primario: true }]) {
    if (fechaModalAtual) fechaModalAtual(null);
    const m = $("#modal");
    $("#modal-titulo").textContent = titulo;
    const texto = $("#modal-texto");
    texto.replaceChildren(...[].concat(paragrafos).map((p) => el("p", null, p)));
    const lugar = $("#modal-botoes");
    lugar.replaceChildren();
    const anterior = document.activeElement;
    return new Promise((resolve) => {
      function fecha(valor) {
        if (fechaModalAtual !== fecha) return;
        fechaModalAtual = null;
        m.classList.remove("aberto");
        document.removeEventListener("keydown", teclado);
        setTimeout(() => { if (!fechaModalAtual) m.hidden = true; }, 200);
        if (anterior && anterior.focus) anterior.focus();
        resolve(valor);
      }
      function teclado(e) {
        if (e.key === "Escape") fecha(botoes[botoes.length - 1].valor);
      }
      fechaModalAtual = fecha;
      let primeiro = null;
      botoes.forEach((b) => {
        const bt = el("button", "secundario" + (b.primario ? " cheio" : ""), b.rotulo);
        bt.type = "button";
        bt.addEventListener("click", () => fecha(b.valor));
        lugar.appendChild(bt);
        if (b.primario && !primeiro) primeiro = bt;
      });
      $(".modal-fundo", m).onclick = () => fecha(botoes[botoes.length - 1].valor);
      document.addEventListener("keydown", teclado);
      m.hidden = false;
      requestAnimationFrame(() => {
        m.classList.add("aberto");
        (primeiro || $(".modal-caixa", m)).focus();
      });
    });
  }

  // ---------------------------------------------------------- opções da tela
  function modoAtual() {
    return $("#abas-alvo button[aria-selected=true]").dataset.modo;
  }
  function opcoes() {
    const alavancas = {};
    $$(".alavancas input[data-alavanca]").forEach((i) => { alavancas[i.dataset.alavanca] = i.checked; });
    return {
      modo: modoAtual(),
      pct: $("#pct").value,
      mb: $("#mb").value,
      alavancas,
      webp: $("input[name=saida]:checked").value === "webp",
    };
  }

  function mudaModo(modo, foca = true) {
    const abas = $("#abas-alvo");
    $$("button", abas).forEach((b) => b.setAttribute("aria-selected", String(b.dataset.modo === modo)));
    abas.dataset.lado = modo === "absoluto" ? "1" : "0";
    $$(".painel-alvo").forEach((p) => { p.hidden = p.dataset.modo !== modo; });
    $$(".campo").forEach((c) => c.classList.remove("erro"));
    marcaPreset();
    if (foca) (modo === "absoluto" ? $("#mb") : $("#pct")).focus();
  }

  function marcaPreset() {
    const valor = $("#mb").value.trim().replace(",", ".");
    $$("#presets button").forEach((b) => {
      b.setAttribute("aria-pressed", String(modoAtual() === "absoluto" && Number(b.dataset.mb) === Number(valor)));
    });
  }

  // As regras vêm do Python: quais alavancas fazem efeito nos arquivos
  // escolhidos e se a conversão para WebP é possível (só PNG e JPEG).
  function aplicaRegras(regras) {
    if (!regras || !regras.alavancas) return;
    $$(".alavancas li[data-alavanca]").forEach((li) => {
      const vale = regras.alavancas.includes(li.dataset.alavanca);
      const input = $("input", li);
      input.disabled = !vale;
      li.title = vale ? "" : "Não faz efeito nos arquivos escolhidos";
    });
    $$("input[name=saida]").forEach((r) => { r.disabled = !regras.conversao_possivel; });
    $("#dica-saida").textContent = regras.conversao_possivel
      ? "Só PNG e JPEG convertem. O WebP fica menor, mas alguns programas antigos não abrem."
      : "Os arquivos escolhidos não são PNG nem JPEG, então ficam no formato original.";
  }

  // ---------------------------------------------------------- lote
  function defineOcupado(sim) {
    ocupado = sim;
    $("#cancelar").disabled = !sim;
    $("#escolher").disabled = sim;
    if (sim) $("#abrir-pasta").disabled = true;
  }

  async function comprimir(caminhos) {
    if (!caminhos || !caminhos.length) return;
    let r;
    try {
      r = await api.comprimir(caminhos, opcoes());
    } catch (e) {
      modal("Erro", ["Não foi possível começar a compressão.", String(e)]);
      return;
    }
    if (r.alavancas) aplicaRegras(r);
    if (r.ignorados) {
      aviso(r.ignorados + (r.ignorados === 1
        ? " arquivo ignorado: não é GIF, PNG, JPEG ou WebP."
        : " arquivos ignorados: não são GIF, PNG, JPEG ou WebP."));
    }
    if (r.ok) return;
    if (r.motivo === "alvo") {
      const campo = (modoAtual() === "absoluto" ? $("#mb") : $("#pct")).closest(".campo");
      campo.classList.add("erro", "treme");
      setTimeout(() => campo.classList.remove("treme"), 260);
    }
    if (r.motivo === "ocupado") {
      aviso(r.mensagem);
      return;
    }
    if (r.motivo === "nada" && r.ignorados) return; // o aviso acima já disse
    modal(r.titulo, [r.mensagem]);
  }

  function criaItem(dados) {
    const li = el("li", "item espera");
    li.dataset.id = dados.id;
    const capa = el("div", "mini-capa");
    const extensao = (dados.nome.split(".").pop() || "").toUpperCase();
    capa.appendChild(el("span", null, extensao));
    const texto = el("div", "item-texto");
    const titulo = el("span", "item-titulo", dados.nome);
    titulo.title = dados.nome;
    const estado = el("span", "item-estado", dados.tamanho + " · na fila");
    const barra = el("div", "barra");
    barra.appendChild(el("i"));
    const avisoItem = el("p", "item-aviso");
    avisoItem.hidden = true;
    const detalhes = el("details", "item-detalhes");
    detalhes.appendChild(el("summary", null, "Detalhes"));
    detalhes.appendChild(el("ol"));
    detalhes.hidden = true;
    texto.append(titulo, estado, barra, avisoItem, detalhes);
    const selo = el("div", "selo", "");
    li.append(capa, texto, selo);
    itens.set(dados.id, { li, tamanho: dados.tamanho, tentativas: 0, nome: dados.nome });
    return li;
  }

  function item(id) { return itens.get(id); }
  function estadoDe(it, classe, texto) {
    it.li.classList.remove("espera", "andando", "pronto", "falhou", "cancelado");
    it.li.classList.add(classe);
    $(".item-estado", it.li).textContent = texto;
  }

  function resumo(feitos, total) {
    $("#resumo").textContent = total ? `${feitos} de ${total} ${total === 1 ? "arquivo" : "arquivos"}` : "";
  }

  // ---------------------------------------------------------- eventos do Python
  const tratadores = {
    soltou(d) {
      if (d.sem_caminho) {
        aviso(d.sem_caminho === 1
          ? "Um item solto não é um arquivo do computador. Arraste do Explorer."
          : `${d.sem_caminho} itens soltos não são arquivos do computador. Arraste do Explorer.`);
      }
      if (d.caminhos && d.caminhos.length) comprimir(d.caminhos);
    },
    lote(d) {
      // O "Pronto" do lote anterior não diz nada sobre este.
      tiraAvisos((t) => t.classList.contains("ok"));
      itens.clear();
      const lista = $("#itens");
      lista.replaceChildren(...d.itens.map(criaItem));
      $("#vazio").hidden = true;
      $("#barra-geral").hidden = false;
      $("#barra-geral i").style.transform = "scaleX(0)";
      resumo(0, d.itens.length);
      defineOcupado(true);
    },
    arquivo(d) {
      const it = item(d.id);
      if (!it) return;
      if (d.estado === "andando") {
        estadoDe(it, "andando", it.tamanho + " · comprimindo...");
        it.li.scrollIntoView({ block: "nearest", behavior: "smooth" });
      } else if (d.estado === "cancelado") {
        estadoDe(it, "cancelado", it.tamanho + " · cancelado");
      }
    },
    miniatura(d) {
      const it = item(d.id);
      if (!it) return;
      const capa = $(".mini-capa", it.li);
      const img = el("img");
      img.alt = "";
      img.src = d.src;
      capa.replaceChildren(img);
    },
    tentativa(d) {
      const it = item(d.id);
      if (!it) return;
      it.tentativas += 1;
      const li = el("li", d.erro ? "erro" : null, d.texto);
      $(".item-detalhes ol", it.li).appendChild(li);
      $(".item-detalhes", it.li).hidden = false;
      // Cerca de 6 tentativas por arquivo: a barra do item não passa de 95%
      // antes do resultado chegar.
      const fracao = Math.min(0.95, it.tentativas / 6);
      $(".barra i", it.li).style.transform = `scaleX(${fracao})`;
    },
    progresso(d) {
      $("#barra-geral i").style.transform = `scaleX(${Math.min(1, (d.pct || 0) / 100)})`;
      resumo(d.feitos || 0, d.total || 0);
    },
    resultado(d) {
      const it = item(d.id);
      if (!it) return;
      let texto;
      if (d.ja_otimizado) {
        texto = d.explicacao;
        $(".selo", it.li).textContent = "0%";
      } else {
        texto = `${d.antes} → ${d.depois}`;
        if (d.conversao) texto += " · " + d.conversao;
        if (d.sem_perda) texto += " · sem perda";
        $(".selo", it.li).textContent = "−" + d.reducao + "%";
      }
      estadoDe(it, "pronto", texto + " · " + d.nome_saida);
      it.li.title = d.texto;
      if (d.aviso) {
        const av = $(".item-aviso", it.li);
        av.replaceChildren(icone("i-alerta"), el("span", null, d.aviso));
        av.hidden = false;
      }
    },
    erro_arquivo(d) {
      const it = item(d.id);
      if (!it) return;
      estadoDe(it, "falhou", d.mensagem);
      $(".selo", it.li).textContent = "erro";
    },
    fim(d) {
      defineOcupado(false);
      $("#barra-geral").hidden = true;
      $("#abrir-pasta").disabled = !d.tem_pasta;
      let prontos = 0;
      let falhas = 0;
      itens.forEach((it) => {
        if (it.li.classList.contains("espera")) estadoDe(it, "cancelado", it.tamanho + " · não processado");
        if (it.li.classList.contains("pronto")) prontos += 1;
        if (it.li.classList.contains("falhou")) falhas += 1;
      });
      resumo(prontos, itens.size);
      if (d.cancelado) aviso("Compressão cancelada.", "aviso");
      else if (falhas) aviso(`${falhas} ${falhas === 1 ? "arquivo falhou" : "arquivos falharam"}. O motivo está na lista.`, "erro");
      else aviso(prontos === 1 ? "Pronto! O arquivo comprimido está na mesma pasta do original." : `Pronto! ${prontos} arquivos comprimidos, na mesma pasta dos originais.`, "ok");
    },
  };

  window.__comprime_eventos = function (lote) {
    for (const ev of lote) {
      const fn = tratadores[ev.tipo];
      if (!fn) continue;
      try { fn(ev.dados || {}); } catch (e) { console.error("evento", ev.tipo, e); }
    }
  };

  // ---------------------------------------------------------- arrastar
  // A janela inteira aceita arquivos. O Python recebe a soltura (e os
  // caminhos); aqui só o véu de "solte para comprimir". O contador existe
  // porque dragenter/dragleave disparam a cada elemento cruzado.
  let profundidade = 0;
  function temArquivos(e) {
    return e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
  }
  document.addEventListener("dragenter", (e) => {
    if (!temArquivos(e)) return;
    e.preventDefault();
    profundidade += 1;
    $("#veu").hidden = false;
  });
  document.addEventListener("dragover", (e) => {
    if (!temArquivos(e)) return;
    e.preventDefault(); // sem isto o navegador recusa a soltura
    e.dataTransfer.dropEffect = ocupado ? "none" : "copy";
  });
  document.addEventListener("dragleave", () => {
    profundidade = Math.max(0, profundidade - 1);
    if (!profundidade) $("#veu").hidden = true;
  });
  document.addEventListener("drop", (e) => {
    e.preventDefault();
    profundidade = 0;
    $("#veu").hidden = true;
  });

  // ---------------------------------------------------------- ligações
  function liga() {
    $$("#abas-alvo button").forEach((b) => b.addEventListener("click", () => mudaModo(b.dataset.modo)));
    $("#pct").addEventListener("input", () => $("#pct").closest(".campo").classList.remove("erro"));
    $("#mb").addEventListener("input", () => {
      $("#mb").closest(".campo").classList.remove("erro");
      marcaPreset();
    });
    $$("input[name=saida]").forEach((r) => r.addEventListener("change", async () => {
      aplicaRegras(await api.regras(opcoes().webp));
    }));
    $("#escolher").addEventListener("click", async () => {
      const caminhos = await api.escolher_arquivos();
      comprimir(caminhos);
    });
    $("#cancelar").addEventListener("click", () => {
      $("#cancelar").disabled = true;
      api.cancelar();
    });
    $("#abrir-pasta").addEventListener("click", () => api.abrir_pasta());
  }

  function montaPresets(presets) {
    const lugar = $("#presets");
    lugar.replaceChildren(...presets.map((p) => {
      const b = el("button", null, p.rotulo);
      b.type = "button";
      b.dataset.mb = String(p.mb);
      b.setAttribute("aria-pressed", "false");
      b.addEventListener("click", () => {
        $("#mb").value = String(p.mb).replace(".", ",");
        mudaModo("absoluto", false);
        marcaPreset();
      });
      return b;
    }));
  }

  async function ferramentas(estado) {
    if (!estado.ok) {
      modal("Ferramenta ausente", [estado.erro]);
      $("#escolher").disabled = true;
      return;
    }
    if (!estado.falta_gifsicle) return;
    // Só acontece fora do pacote (o .exe traz o gifsicle).
    const baixar = await modal("Baixar o gifsicle?", [
      "O gifsicle faz a compressão com perda do GIF, a alavanca mais eficiente.",
      "São cerca de 225 KB, baixados de " + estado.gifsicle_url + ", que ficam na pasta bin do programa. Nada é instalado no sistema.",
      "Sem ele o programa funciona, mas o GIF comprime bem menos.",
    ], [{ rotulo: "Baixar", valor: true, primario: true }, { rotulo: "Agora não", valor: false }]);
    if (!baixar) {
      aviso("Sem o gifsicle, o GIF comprime menos.");
      return;
    }
    aviso("Baixando o gifsicle...", "aviso", 3000);
    const r = await api.baixar_gifsicle();
    if (r.ok) aviso("gifsicle instalado.", "ok");
    else modal("O download falhou", [r.erro || "Não foi possível baixar o gifsicle.", "Sem ele o GIF comprime menos."]);
  }

  async function inicia() {
    api = window.pywebview.api;
    const estado = await api.estado_inicial();
    if (estado.logo) $("#logo").src = estado.logo;
    $("#versao").textContent = estado.versao ? "v" + estado.versao : "";
    montaPresets(estado.presets || []);
    aplicaRegras(estado.regras);
    liga();
    document.body.classList.remove("carregando");
    ferramentas(estado.ferramentas || { ok: true });
  }

  // Para os testes de ponta a ponta lerem o estado sem depender de layout.
  window.__comprime = { opcoes, modoAtual, itens: () => itens.size, ocupado: () => ocupado };

  if (window.pywebview && window.pywebview.api) inicia();
  else window.addEventListener("pywebviewready", inicia, { once: true });
})();
