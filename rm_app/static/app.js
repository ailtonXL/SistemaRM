/* Sistema de RM — front-end (JavaScript puro, sem dependências) */
"use strict";

const URGENCIAS = { normal: "Normal", alta: "Alta", critica: "Crítica" };
const STATUS = { pendente: "Em revisão", aprovada: "Aprovada", reprovada: "Negada" };
const TIPOS = { rm: "RM — Requisição de Material", sc: "SC — Solicitação de Compra" };
const UNIDADES = ["UN", "CX", "KG", "L"];
const ACOES = { criada: "RM criada", aprovada: "Aprovada", reprovada: "Negada", email: "E-mail",
  falha_email: "Falha no e-mail", alerta: "Alerta", numero_alterado: "Número alterado" };
const NUMERO_RM_RE = /^[A-Z0-9](?:[A-Z0-9./-]{0,28}[A-Z0-9])?$/;
const limparNumero = (v) => String(v || "").toUpperCase().replace(/[^A-Z0-9./-]/g, "").slice(0, 30);

const estado = { usuario: null, setores: [], catalogos: { locais: [], maquinas: [], equipamentos: [] }, aba: "solicitar", filaQtd: 0 };
const $app = document.getElementById("app");

// ------------------------------------------------------------ utilidades
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const dataBR = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "—");
const dataHoraBR = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleDateString("pt-BR") + " " + d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
};
const qtdBR = (n) => Number(n).toLocaleString("pt-BR", { maximumFractionDigits: 3 });
const hojeISO = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};
const badge = (s) => `<span class="badge badge-${esc(s)}">${esc(STATUS[s] || s)}</span>`;
const urg = (u) => `<span class="urg urg-${esc(u)}">${esc(URGENCIAS[u] || u)}</span>`;

function toast(msg, tipo = "") {
  const el = document.createElement("div");
  el.className = `toast ${tipo}`;
  el.textContent = msg;
  document.getElementById("toasts").appendChild(el);
  setTimeout(() => el.remove(), 4500);
}

async function api(metodo, url, corpo) {
  const opts = { method: metodo, headers: { Accept: "application/json" }, credentials: "same-origin" };
  if (corpo !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(corpo);
  }
  let resp;
  try {
    resp = await fetch(url, opts);
  } catch {
    throw Object.assign(new Error("Sem conexão com o servidor."), { status: 0 });
  }
  const dados = await resp.json().catch(() => ({}));
  if (resp.status === 401 && !url.startsWith("/api/auth/login") && !url.startsWith("/api/token")) {
    estado.usuario = null;
    renderLogin("Sua sessão expirou. Entre novamente.");
  }
  if (!resp.ok) throw Object.assign(new Error(dados.erro || `Erro ${resp.status}`), { status: resp.status });
  return dados;
}

// ------------------------------------------------------------ inicialização
async function iniciar() {
  const m = location.pathname.match(/^\/rm\/analisar\/([\w-]+)/);
  if (m) return renderToken(m[1]);
  try {
    const { usuario } = await api("GET", "/api/auth/me");
    await entrar(usuario);
  } catch {
    renderLogin();
  }
}

async function entrar(usuario) {
  estado.usuario = usuario;
  [estado.setores, estado.catalogos] = await Promise.all([
    api("GET", "/api/setores").then((d) => d.setores),
    api("GET", "/api/catalogos"),
  ]);
  const pedida = location.hash.replace("#", "");
  estado.aba = abasDisponiveis().some((a) => a.id === pedida) ? pedida : abasDisponiveis()[0].id;
  renderShell();
}

function abasDisponiveis() {
  const p = estado.usuario.perfil;
  const abas = [];
  if (p !== "almoxarifado") abas.push({ id: "solicitar", nome: "Solicitar RM" });
  abas.push({ id: "acompanhamento", nome: "Acompanhamento" });
  abas.push({ id: "verificar", nome: p === "almoxarifado" ? "RMs Aprovadas" : "Verificar RMs" });
  if (p === "aprovador") abas.push({ id: "aprovar", nome: "Aprovar RMs" });
  return abas;
}

window.addEventListener("hashchange", () => {
  if (!estado.usuario) return;
  const id = location.hash.replace("#", "");
  if (abasDisponiveis().some((a) => a.id === id) && id !== estado.aba) {
    estado.aba = id;
    renderShell();
  }
});

// ------------------------------------------------------------ login
function renderLogin(aviso = "") {
  document.title = "Entrar — Sistema de RM · Oxbow Brasil";
  $app.innerHTML = `
    <div class="login-wrap">
      <form class="login" id="form-login" novalidate>
        <img class="login-logo" src="/static/img/oxbow-logo.png" alt="Oxbow Brasil">
        <div class="marca">Requisição de Materiais</div>
        <h1>Sistema de RM</h1>
        <div id="login-msg">${aviso ? `<div class="alerta alerta-info">${esc(aviso)}</div>` : ""}</div>
        <div class="campo">
          <label for="email">E-mail corporativo</label>
          <input id="email" name="email" type="email" autocomplete="username" required placeholder="nome@empresa.com.br">
        </div>
        <div class="campo">
          <label for="senha">Senha</label>
          <input id="senha" name="senha" type="password" autocomplete="current-password" required>
        </div>
        <div class="campo"><button class="btn btn-primario btn-bloco btn-grande" type="submit">Entrar</button></div>
      </form>
    </div>`;
  const form = document.getElementById("form-login");
  form.email.focus();
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const btn = form.querySelector("button");
    btn.disabled = true;
    try {
      const { usuario } = await api("POST", "/api/auth/login", { email: form.email.value, senha: form.senha.value });
      await entrar(usuario);
    } catch (e) {
      document.getElementById("login-msg").innerHTML = `<div class="alerta alerta-erro">${esc(e.message)}</div>`;
      btn.disabled = false;
      form.senha.select();
    }
  });
}

// ------------------------------------------------------------ casca
function renderShell() {
  const u = estado.usuario;
  const abas = abasDisponiveis();
  const perfil = { solicitante: "Solicitante", aprovador: "Aprovador", almoxarifado: "Almoxarifado" }[u.perfil];
  $app.innerHTML = `
    <header class="topo"><div class="topo-inner">
      <div class="logo"><img src="/static/img/oxbow-simbolo-branco.png" alt="Oxbow Brasil"><div><span class="logo-empresa">Oxbow Brasil</span><span class="logo-sistema">Requisição de Materiais</span></div></div>
      <nav class="abas" aria-label="Seções">
        ${abas.map((a) => `<a href="#${a.id}" class="${a.id === estado.aba ? "ativa" : ""}" ${a.id === estado.aba ? 'aria-current="page"' : ""}>
          ${esc(a.nome)}${a.id === "aprovar" ? `<span class="contador" id="contador-fila" ${estado.filaQtd ? "" : "hidden"}>${estado.filaQtd}</span>` : ""}</a>`).join("")}
      </nav>
      <div class="usuario">
        <div class="quem"><strong>${esc(u.nome)}</strong><br><small>${esc(perfil)} · ${esc(u.setor || "")}</small></div>
        <button class="btn-sair" id="sair">Sair</button>
      </div>
    </div></header>
    <main id="conteudo"></main>`;
  document.getElementById("sair").onclick = async () => {
    await api("POST", "/api/auth/logout", {}).catch(() => {});
    estado.usuario = null;
    history.replaceState(null, "", "/");
    renderLogin();
  };
  const titulo = abas.find((a) => a.id === estado.aba).nome;
  document.title = `${titulo} — Sistema de RM · Oxbow Brasil`;
  ({ solicitar: renderSolicitar, acompanhamento: renderAcompanhamento, verificar: renderVerificar, aprovar: renderAprovar })[estado.aba]();
  if (u.perfil === "aprovador") atualizarContadorFila();
}

async function atualizarContadorFila() {
  try {
    const { rms } = await api("GET", "/api/rms/fila");
    estado.filaQtd = rms.length;
    const el = document.getElementById("contador-fila");
    if (el) { el.textContent = rms.length; el.hidden = !rms.length; }
  } catch { /* silencioso */ }
}

// ------------------------------------------------------------ Aba 1: Solicitar RM
function linhaItem(n) {
  return `<tr>
    <td class="num">${n}</td>
    <td class="col-cod"><input name="codigo" placeholder="Código *" maxlength="10" inputmode="numeric" pattern="[0-9]*" autocomplete="off" required aria-label="Código do item ${n}"></td>
    <td class="col-desc"><input name="descricao" placeholder="Descrição do material *" maxlength="300" aria-label="Descrição do item ${n}"></td>
    <td class="col-qtd"><input name="quantidade" type="number" min="0" step="any" inputmode="decimal" placeholder="Qtd. *" aria-label="Quantidade do item ${n}"></td>
    <td class="col-un"><select name="unidade" aria-label="Unidade do item ${n}">${UNIDADES.map((x) => `<option>${x}</option>`).join("")}</select></td>
    <td class="col-fin"><input name="finalidade" placeholder="Finalidade" maxlength="500" aria-label="Finalidade do item ${n}"></td>
    <td class="col-acao"><button type="button" class="btn-remover" title="Remover item" aria-label="Remover item ${n}">×</button></td>
  </tr>`;
}

function renderSolicitar() {
  const u = estado.usuario;
  document.getElementById("conteudo").innerHTML = `
    <div class="titulo-pagina"><div><h2>Nova Requisição de Material</h2>
      <p>Preencha o cabeçalho e os itens. Os Aprovadores recebem um e-mail para decidir.</p></div></div>
    <form id="form-rm" novalidate>
      <div id="rm-erros"></div>
      <section class="cartao">
        <div class="cartao-cab">Cabeçalho</div>
        <div class="cartao-corpo grade">
          <div class="campo"><label id="lbl-tipo">Tipo *</label>
            <div class="segmentado" role="radiogroup" aria-labelledby="lbl-tipo">
              <label title="${TIPOS.rm}"><input type="radio" name="tipo" value="rm" checked><span>RM · Requisição</span></label>
              <label title="${TIPOS.sc}"><input type="radio" name="tipo" value="sc"><span>SC · Compra</span></label>
            </div></div>
          <div class="campo"><label for="numero-rm">Nº da RM</label>
            <input id="numero-rm" name="numero" maxlength="30" autocomplete="off" spellcheck="false" placeholder="Automático">
            <div class="ajuda" id="ajuda-numero">Deixe em branco para numeração automática.</div></div>
          <div class="campo"><label for="setor">Setor solicitante / Centro de custo *</label>
            <select id="setor" name="setor_id" required>
              ${estado.setores.map((s) => `<option value="${s.id}" ${s.id === u.setor_id ? "selected" : ""}>${esc(s.nome)} · ${esc(s.centro_custo)}</option>`).join("")}
            </select>
            <div class="ajuda" id="ajuda-gestor"></div></div>
          <div class="campo"><label for="data">Data de necessidade *</label>
            <input id="data" name="data_necessidade" type="date" min="${hojeISO()}" required></div>
          <div class="campo"><label id="lbl-urg">Urgência *</label>
            <div class="segmentado" role="radiogroup" aria-labelledby="lbl-urg">
              ${Object.entries(URGENCIAS).map(([v, n]) => `<label class="${v}"><input type="radio" name="urgencia" value="${v}" ${v === "normal" ? "checked" : ""}><span>${n}</span></label>`).join("")}
            </div></div>
        </div>
      </section>
      <section class="cartao">
        <div class="cartao-cab"><span>Aplicação <span class="cab-ajuda">— campos do formulário em papel, todos opcionais</span></span></div>
        <div class="cartao-corpo grade">
          ${[["local", "local_id", "Setor (local)", "locais"], ["maquina", "maquina_id", "Máquina / veículo", "maquinas"],
             ["equipamento", "equipamento_id", "Equipamento", "equipamentos"]].map(([id, nome, rotulo, cat]) => `
          <div class="campo"><label for="${id}">${rotulo}</label>
            <select id="${id}" name="${nome}"><option value="">—</option>
              ${estado.catalogos[cat].map((c) => `<option value="${c.id}">${esc(c.codigo)} — ${esc(c.nome)}</option>`).join("")}
            </select></div>`).join("")}
          <div class="campo"><label for="os">Nº OS</label><input id="os" name="numero_os" maxlength="20" autocomplete="off"></div>
          <div class="campo"><label for="po">Nº PO</label><input id="po" name="numero_po" maxlength="20" autocomplete="off"></div>
          <div class="campo"><label for="aplicacao">Aplicação / Patrimônio</label><input id="aplicacao" name="aplicacao" maxlength="120" autocomplete="off" placeholder="Ex.: Gerador da ETE — patrimônio 00812"></div>
        </div>
      </section>
      <section class="cartao">
        <div class="cartao-cab"><span>Itens <span id="qtd-itens" style="color:var(--cinza);font-weight:600"></span></span>
          <button type="button" class="btn btn-secundario" id="add-item">+ Adicionar Item</button></div>
        <div class="cartao-corpo">
          <table class="tabela-itens">
            <thead><tr><th></th><th>Código *</th><th>Descrição *</th><th>Qtd. *</th><th>Unid.</th><th>Finalidade</th><th></th></tr></thead>
            <tbody id="itens"></tbody>
          </table>
          <div class="campo" style="margin-top:16px"><label for="obs">Observação (opcional)</label>
            <textarea id="obs" name="observacao" maxlength="1000" placeholder="Informações adicionais para o aprovador"></textarea></div>
        </div>
      </section>
      <div class="acoes" style="margin-top:18px">
        <button type="reset" class="btn btn-secundario">Limpar</button>
        <button type="submit" class="btn btn-primario btn-grande" id="enviar">Enviar para Aprovação</button>
      </div>
    </form>`;

  const form = document.getElementById("form-rm");
  const tbody = document.getElementById("itens");
  const renumerar = () => {
    [...tbody.rows].forEach((tr, i) => (tr.querySelector(".num").textContent = i + 1));
    const n = tbody.rows.length, folhas = Math.ceil(n / 10);
    document.getElementById("qtd-itens").textContent = `(${n})${folhas > 1 ? ` · ${folhas} folhas no formulário` : ""}`;
  };
  const adicionar = (foco = true) => {
    tbody.insertAdjacentHTML("beforeend", linhaItem(tbody.rows.length + 1));
    renumerar();
    if (foco) tbody.lastElementChild.querySelector('[name="descricao"]').focus();
  };
  const mostrarGestor = () => {
    const s = estado.setores.find((x) => String(x.id) === form.setor_id.value);
    document.getElementById("ajuda-gestor").textContent = s?.gestor
      ? `E-mail de aprovação para ${s.gestor} · qualquer Aprovador pode decidir`
      : "E-mail de aprovação para todos os Aprovadores";
  };
  adicionar(false);
  mostrarGestor();
  const sugerirNumero = () => api("GET", "/api/rms/proximo-numero").then(({ numero }) => {
    form.numero.placeholder = `Automático: ${numero}`;
  }).catch(() => {});
  sugerirNumero();
  form.numero.addEventListener("input", () => {
    form.numero.value = limparNumero(form.numero.value);
    form.numero.classList.remove("erro-campo");
  });
  form.setor_id.addEventListener("change", mostrarGestor);
  document.getElementById("add-item").onclick = () => adicionar();
  tbody.addEventListener("click", (ev) => {
    if (!ev.target.closest(".btn-remover")) return;
    if (tbody.rows.length === 1) { tbody.rows[0].querySelectorAll("input").forEach((i) => (i.value = "")); return; }
    ev.target.closest("tr").remove();
    renumerar();
  });
  tbody.addEventListener("input", (ev) => {
    ev.target.classList.remove("erro-campo");
    if (ev.target.name === "codigo") ev.target.value = ev.target.value.replace(/\D/g, "").slice(0, 10);
  });
  form.addEventListener("reset", () => setTimeout(() => {
    tbody.innerHTML = ""; adicionar(false); mostrarGestor(); sugerirNumero();
    document.getElementById("rm-erros").innerHTML = "";
  }));

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const erros = [];
    const linhas = [...tbody.rows];
    const itens = linhas.map((tr) => {
      const g = (n) => tr.querySelector(`[name="${n}"]`);
      return { el: g, codigo: g("codigo").value.trim(), descricao: g("descricao").value.trim(),
        quantidade: g("quantidade").value, unidade: g("unidade").value, finalidade: g("finalidade").value.trim() };
    }).filter((it, i) => it.descricao || it.quantidade || it.codigo || it.finalidade || i === 0);

    form.data_necessidade.classList.remove("erro-campo");
    if (form.numero.value && !NUMERO_RM_RE.test(form.numero.value)) {
      erros.push("Nº da RM inválido: use letras, números, '-', '/' ou '.', começando e terminando com letra ou número.");
      form.numero.classList.add("erro-campo");
    }
    if (!form.data_necessidade.value) { erros.push("Informe a data de necessidade."); form.data_necessidade.classList.add("erro-campo"); }
    else if (form.data_necessidade.value < hojeISO()) { erros.push("A data de necessidade não pode estar no passado."); form.data_necessidade.classList.add("erro-campo"); }
    itens.forEach((it, i) => {
      if (!it.codigo) { erros.push(`Item ${i + 1}: informe o código do item.`); it.el("codigo").classList.add("erro-campo"); }
      else if (!/^\d{1,10}$/.test(it.codigo)) { erros.push(`Item ${i + 1}: o código deve ter apenas números (máximo 10 dígitos).`); it.el("codigo").classList.add("erro-campo"); }
      if (!it.descricao) { erros.push(`Item ${i + 1}: informe a descrição.`); it.el("descricao").classList.add("erro-campo"); }
      if (!(Number(it.quantidade) > 0)) { erros.push(`Item ${i + 1}: quantidade deve ser maior que zero.`); it.el("quantidade").classList.add("erro-campo"); }
    });
    const caixa = document.getElementById("rm-erros");
    if (erros.length) {
      caixa.innerHTML = `<div class="alerta alerta-erro">${erros.map(esc).join("<br>")}</div>`;
      caixa.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    caixa.innerHTML = "";
    const btn = document.getElementById("enviar");
    btn.disabled = true;
    btn.textContent = "Enviando…";
    try {
      const { rm } = await api("POST", "/api/rms", {
        numero: form.numero.value,
        tipo: form.tipo.value,
        numero_os: form.numero_os.value,
        numero_po: form.numero_po.value,
        aplicacao: form.aplicacao.value,
        local_id: form.local_id.value || null,
        maquina_id: form.maquina_id.value || null,
        equipamento_id: form.equipamento_id.value || null,
        setor_id: Number(form.setor_id.value),
        data_necessidade: form.data_necessidade.value,
        urgencia: form.urgencia.value,
        observacao: form.observacao.value,
        itens: itens.map(({ el, ...resto }) => resto),
      });
      toast(`${rm.numero} enviada para aprovação.`, "ok");
      form.reset();
      location.hash = "verificar";
    } catch (e) {
      caixa.innerHTML = `<div class="alerta alerta-erro">${esc(e.message)}</div>`;
      if (e.status === 409) { form.numero.classList.add("erro-campo"); form.numero.focus(); }
    } finally {
      btn.disabled = false;
      btn.textContent = "Enviar para Aprovação";
    }
  });
}

// ------------------------------------------------------------ Acompanhamento (quadro de cores)
const COLUNAS = [
  { status: "pendente", titulo: "Em revisão", cor: "branco", vazio: "Nenhuma RM aguardando revisão." },
  { status: "reprovada", titulo: "Negadas", cor: "vermelho", vazio: "Nenhuma RM negada." },
  { status: "aprovada", titulo: "Aprovadas", cor: "verde", vazio: "Nenhuma RM aprovada ainda." },
];
let timerAcompanhamento;

function cartaoRM(r) {
  const decisao = r.status === "pendente"
    ? `<div class="rm-linha">Necessária até <strong>${dataBR(r.data_necessidade)}</strong> · ${urg(r.urgencia)}</div>`
    : `<div class="rm-linha">${r.status === "aprovada" ? "Aprovada" : "Negada"} por <strong>${esc(r.aprovador || "—")}</strong> em ${dataBR(r.decidido_em)}</div>`;
  return `<article class="rm-cartao ${COLUNAS.find((c) => c.status === r.status).cor}" tabindex="0" data-id="${r.id}"
            aria-label="${esc(r.numero)}, ${esc(STATUS[r.status])}">
    <div class="rm-topo"><span class="rm-numero">${esc(r.numero)}</span><span class="rm-tipo">${(r.tipo || "rm").toUpperCase()}</span></div>
    <div class="rm-linha">${esc(r.solicitante)} · ${esc(r.setor)}</div>
    <div class="rm-linha">${r.qtd_itens} item(ns) · criada em ${dataBR(r.criado_em)}</div>
    ${decisao}
    ${r.status === "reprovada" && r.motivo_reprovacao ? `<div class="rm-motivo">${esc(r.motivo_reprovacao)}</div>` : ""}
    ${r.status === "aprovada" ? botoesPDF(r, true) : ""}
  </article>`;
}

function renderAcompanhamento() {
  const alvo = document.getElementById("conteudo");
  alvo.innerHTML = `
    <div class="titulo-pagina"><div><h2>Acompanhamento</h2>
      <p>Cada RM aparece na cor da sua situação. Clique em uma RM para ver detalhes. Atualiza sozinho a cada 30 segundos.</p></div>
      <input class="busca-quadro" id="busca-quadro" type="search" placeholder="Buscar Nº da RM, solicitante ou setor" aria-label="Buscar RM"></div>
    <div class="legenda" aria-hidden="true">
      <span><i class="branco"></i> Branco = em revisão</span><span><i class="vermelho"></i> Vermelho = negada</span><span><i class="verde"></i> Verde = aprovada</span>
    </div>
    <div class="quadro" id="quadro">
      ${COLUNAS.map((c) => `<section class="coluna ${c.cor}" aria-labelledby="col-${c.status}">
        <header><h3 id="col-${c.status}">${c.titulo}</h3><span class="contagem" id="qtd-${c.status}">…</span></header>
        <div class="cartoes" id="cartoes-${c.status}"><div class="vazio-coluna">Carregando…</div></div>
      </section>`).join("")}
    </div>`;
  let rms = [];
  const busca = document.getElementById("busca-quadro");
  const desenhar = () => {
    const termo = busca.value.trim().toLowerCase();
    const filtradas = termo ? rms.filter((r) => `${r.numero} ${r.solicitante} ${r.setor}`.toLowerCase().includes(termo)) : rms;
    for (const c of COLUNAS) {
      const lista = filtradas.filter((r) => r.status === c.status);
      document.getElementById(`qtd-${c.status}`).textContent = lista.length;
      document.getElementById(`cartoes-${c.status}`).innerHTML = lista.length
        ? lista.map(cartaoRM).join("") : `<div class="vazio-coluna">${termo ? "Nada encontrado." : c.vazio}</div>`;
    }
  };
  const carregar = async () => {
    if (!document.getElementById("quadro")) { clearInterval(timerAcompanhamento); return; }
    try {
      rms = (await api("GET", "/api/rms?limite=500")).rms;
      desenhar();
    } catch (e) {
      if (e.status !== 401) toast(e.message, "erro");
    }
  };
  busca.addEventListener("input", desenhar);
  const quadro = document.getElementById("quadro");
  const abrir = (ev) => {
    if (ev.target.closest("a")) return;  // botão de baixar PDF
    const card = ev.target.closest(".rm-cartao");
    if (card && (ev.type === "click" || ev.key === "Enter")) abrirDetalhe(Number(card.dataset.id), carregar);
  };
  quadro.addEventListener("click", abrir);
  quadro.addEventListener("keydown", abrir);
  clearInterval(timerAcompanhamento);
  timerAcompanhamento = setInterval(() => { if (!document.hidden) carregar(); }, 30000);
  carregar();
}

// ------------------------------------------------------------ Aba 2: Verificar RMs
const filtrosSalvos = { numero: "", status: "", de: "", ate: "" };

function renderVerificar() {
  const almox = estado.usuario.perfil === "almoxarifado";
  document.getElementById("conteudo").innerHTML = `
    <div class="titulo-pagina"><div><h2>${almox ? "RMs aprovadas" : "Verificar RMs"}</h2>
      <p>${almox ? "Requisições liberadas para separação de estoque ou cotação." : "Acompanhe as requisições do seu setor. Clique em uma linha para ver detalhes e histórico."}</p></div></div>
    <section class="cartao">
      <form class="cartao-corpo filtros" id="filtros">
        <div><label for="f-num">Nº da RM</label><input id="f-num" name="numero" placeholder="Ex.: 0012" value="${esc(filtrosSalvos.numero)}"></div>
        <div><label for="f-status">Status</label><select id="f-status" name="status" ${almox ? "disabled" : ""}>
          <option value="">Todos</option>${Object.entries(STATUS).map(([v, n]) => `<option value="${v}" ${filtrosSalvos.status === v ? "selected" : ""}>${n}</option>`).join("")}
        </select></div>
        <div><label for="f-de">De</label><input id="f-de" name="de" type="date" value="${esc(filtrosSalvos.de)}"></div>
        <div><label for="f-ate">Até</label><input id="f-ate" name="ate" type="date" value="${esc(filtrosSalvos.ate)}"></div>
        <div><button type="button" class="btn btn-secundario" id="limpar-filtros">Limpar</button></div>
      </form>
    </section>
    <section class="cartao"><div id="lista"><div class="vazio">Carregando…</div></div></section>`;

  const form = document.getElementById("filtros");
  if (almox) filtrosSalvos.status = "aprovada";
  let timer;
  const buscar = async () => {
    Object.assign(filtrosSalvos, { numero: form.numero.value.trim(), status: almox ? "aprovada" : form.status.value, de: form.de.value, ate: form.ate.value });
    const qs = new URLSearchParams(Object.entries(filtrosSalvos).filter(([, v]) => v));
    const lista = document.getElementById("lista");
    try {
      const { rms } = await api("GET", `/api/rms?${qs}`);
      if (!rms.length) {
        lista.innerHTML = `<div class="vazio"><strong>Nenhuma RM encontrada</strong>${Object.values(filtrosSalvos).some(Boolean) ? "Ajuste os filtros para ampliar a busca." : "As requisições criadas aparecerão aqui."}</div>`;
        return;
      }
      lista.innerHTML = `<table class="tabela"><thead><tr>
          <th>Nº RM</th><th>Data</th><th class="ocultar-mob">Solicitante</th><th class="ocultar-mob">Setor</th><th class="direita ocultar-mob">Itens</th><th class="ocultar-mob">Urgência</th><th>Status</th>
        </tr></thead><tbody>
        ${rms.map((r) => `<tr tabindex="0" data-id="${r.id}">
          <td class="numero">${esc(r.numero)}</td><td>${dataBR(r.criado_em)}</td><td class="ocultar-mob">${esc(r.solicitante)}</td>
          <td class="ocultar-mob">${esc(r.setor)}</td><td class="direita ocultar-mob">${r.qtd_itens}</td><td class="ocultar-mob">${urg(r.urgencia)}</td><td>${badge(r.status)}</td>
        </tr>`).join("")}</tbody></table>`;
    } catch (e) {
      lista.innerHTML = `<div class="vazio"><strong>Não foi possível carregar</strong>${esc(e.message)}</div>`;
    }
  };
  form.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(buscar, 300); });
  form.addEventListener("submit", (ev) => { ev.preventDefault(); buscar(); });
  document.getElementById("limpar-filtros").onclick = () => {
    form.reset(); form.numero.value = ""; form.de.value = ""; form.ate.value = "";
    if (!almox) form.status.value = "";
    buscar();
  };
  const abrir = (ev) => {
    const tr = ev.target.closest("tr[data-id]");
    if (tr && (ev.type === "click" || ev.key === "Enter")) abrirDetalhe(Number(tr.dataset.id), buscar);
  };
  document.getElementById("lista").addEventListener("click", abrir);
  document.getElementById("lista").addEventListener("keydown", abrir);
  buscar();
}

// ------------------------------------------------------------ Gaveta de detalhes
function fecharSobrepostos() {
  document.querySelectorAll(".veu, .gaveta, .modal").forEach((el) => el.remove());
  document.removeEventListener("keydown", escFecha);
}
function escFecha(ev) { if (ev.key === "Escape") fecharSobrepostos(); }

function tabelaItens(itens) {
  return `<table class="mini-tabela"><thead><tr><th>Código</th><th>Material</th><th class="direita">Qtd.</th><th>Un.</th><th>Finalidade</th></tr></thead><tbody>
    ${itens.map((i) => `<tr><td class="codigo-item">${esc(i.codigo || "—")}</td><td>${esc(i.descricao)}</td>
      <td class="direita">${qtdBR(i.quantidade)}</td><td>${esc(i.unidade)}</td><td style="color:var(--cinza)">${esc(i.finalidade || "—")}</td></tr>`).join("")}
  </tbody></table>`;
}

const catalogo = (c) => (c ? `${esc(c.codigo)} — ${esc(c.nome)}` : "");

function dadosRM(rm) {
  const extras = [
    ["Setor (local)", catalogo(rm.local)], ["Máquina / veículo", catalogo(rm.maquina)],
    ["Equipamento", catalogo(rm.equipamento)], ["Nº OS", esc(rm.numero_os || "")], ["Nº PO", esc(rm.numero_po || "")],
    ["Aplicação / Patrimônio", esc(rm.aplicacao || "")],
  ].filter(([, v]) => v);
  return `<dl class="dados">
    <div><dt>Tipo</dt><dd>${esc(TIPOS[rm.tipo] || TIPOS.rm)}</dd></div>
    <div><dt>Solicitante</dt><dd>${esc(rm.solicitante)}</dd></div>
    <div><dt>Setor solicitante</dt><dd>${esc(rm.setor)} · ${esc(rm.centro_custo)}</dd></div>
    <div><dt>Criada em</dt><dd>${dataHoraBR(rm.criado_em)}</dd></div>
    <div><dt>Data de necessidade</dt><dd>${dataBR(rm.data_necessidade)}</dd></div>
    <div><dt>Urgência</dt><dd>${urg(rm.urgencia)}</dd></div>
    <div><dt>Status</dt><dd>${badge(rm.status)}</dd></div>
    ${extras.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}
  </dl>
  ${rm.observacao ? `<div class="alerta alerta-info"><strong>Observação:</strong> ${esc(rm.observacao)}</div>` : ""}`;
}

function botoesPDF(rm, compacto = false) {
  const base = `/api/rms/${rm.id}/pdf`;
  return `<div class="pdf-acoes${compacto ? " compacto" : ""}">
    <a class="btn btn-aprovar" href="${base}" download>⬇ Baixar formulário (PDF)</a>
    ${compacto ? "" : `<a class="btn btn-secundario" href="${base}?ver=1" target="_blank" rel="noopener">Visualizar</a>`}
  </div>`;
}

async function abrirDetalhe(id, aoMudar) {
  fecharSobrepostos();
  let rm;
  try { ({ rm } = await api("GET", `/api/rms/${id}`)); } catch (e) { toast(e.message, "erro"); return; }
  document.body.insertAdjacentHTML("beforeend", `
    <div class="veu"></div>
    <aside class="gaveta" role="dialog" aria-modal="true" aria-labelledby="gaveta-titulo">
      <div class="gaveta-cab">
        <div id="cab-numero">
          <h3 id="gaveta-titulo">${esc(rm.numero)}</h3>
          ${rm.pode_alterar_numero ? '<button type="button" class="link-detalhe" id="g-alterar-numero">Alterar número</button>' : ""}
        </div>
        <button class="fechar" aria-label="Fechar">×</button></div>
      <div class="gaveta-corpo">
        ${dadosRM(rm)}
        ${rm.status === "reprovada" ? `<div class="motivo"><strong>Motivo da negativa:</strong> ${esc(rm.motivo_reprovacao)}</div>` : ""}
        ${rm.status !== "pendente" ? `<p style="font-size:14px;margin:0 0 8px">${rm.status === "aprovada" ? "Aprovada" : "Negada"} por <strong>${esc(rm.aprovador)}</strong> em ${dataHoraBR(rm.decidido_em)}</p>` : ""}
        ${rm.status === "aprovada" ? botoesPDF(rm) : ""}
        <div class="secao">Itens (${rm.itens.length})</div>
        ${tabelaItens(rm.itens)}
        <div class="secao">Histórico de auditoria</div>
        <ul class="timeline">${rm.historico.map((h) => `<li class="${esc(h.acao)}">
          <strong>${esc(ACOES[h.acao] || h.acao)}</strong>${h.usuario ? ` — ${esc(h.usuario)}` : ""}<br>
          ${h.detalhe ? `<span>${esc(h.detalhe)}</span><br>` : ""}<span class="quando">${dataHoraBR(h.em)}</span></li>`).join("")}</ul>
      </div>
      ${rm.pode_decidir ? `<div class="gaveta-rodape">
        <button class="btn btn-reprovar" id="g-reprovar">Negar</button>
        <button class="btn btn-aprovar" id="g-aprovar">Aprovar</button></div>` : ""}
    </aside>`);
  document.querySelector(".veu").onclick = fecharSobrepostos;
  document.querySelector(".gaveta .fechar").onclick = fecharSobrepostos;
  document.querySelector(".gaveta .fechar").focus();
  document.addEventListener("keydown", escFecha);
  if (rm.pode_alterar_numero) {
    document.getElementById("g-alterar-numero").onclick = () => editarNumero(rm, aoMudar);
  }
  if (rm.pode_decidir) {
    const posDecisao = () => { fecharSobrepostos(); aoMudar?.(); atualizarContadorFila(); };
    document.getElementById("g-aprovar").onclick = (ev) => decidirLogado(rm, true, ev.currentTarget, posDecisao);
    document.getElementById("g-reprovar").onclick = () => pedirMotivo(rm, (motivo) => decidirLogado(rm, false, null, posDecisao, motivo));
  }
}

function editarNumero(rm, aoMudar) {
  const caixa = document.getElementById("cab-numero");
  caixa.innerHTML = `
    <form class="form-numero" novalidate>
      <label for="novo-numero">Novo número da RM</label>
      <div class="linha-numero">
        <input id="novo-numero" name="numero" maxlength="30" autocomplete="off" spellcheck="false" value="${esc(rm.numero)}">
        <button type="submit" class="btn btn-primario">Salvar</button>
        <button type="button" class="btn btn-secundario" id="cancelar-numero">Cancelar</button>
      </div>
      <div id="erro-numero"></div>
    </form>`;
  const form = caixa.querySelector("form");
  const input = form.numero;
  input.focus(); input.select();
  input.addEventListener("input", () => { input.value = limparNumero(input.value); input.classList.remove("erro-campo"); });
  input.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { ev.stopPropagation(); abrirDetalhe(rm.id, aoMudar); } });
  document.getElementById("cancelar-numero").onclick = () => abrirDetalhe(rm.id, aoMudar);
  const erro = (msg) => {
    input.classList.add("erro-campo");
    document.getElementById("erro-numero").innerHTML = `<div class="alerta alerta-erro" style="margin:8px 0 0">${esc(msg)}</div>`;
  };
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const novo = input.value;
    if (!NUMERO_RM_RE.test(novo)) return erro("Use letras, números, '-', '/' ou '.', começando e terminando com letra ou número.");
    if (novo === rm.numero) return abrirDetalhe(rm.id, aoMudar);
    form.querySelector('[type="submit"]').disabled = true;
    try {
      await api("PATCH", `/api/rms/${rm.id}/numero`, { numero: novo });
      toast(`Número alterado de ${rm.numero} para ${novo}.`, "ok");
      aoMudar?.();
      abrirDetalhe(rm.id, aoMudar);
    } catch (e) {
      form.querySelector('[type="submit"]').disabled = false;
      erro(e.message);
    }
  });
}

async function decidirLogado(rm, aprovar, btn, depois, motivo) {
  if (btn) btn.disabled = true;
  try {
    await api("PATCH", `/api/rms/${rm.id}/${aprovar ? "aprovar" : "reprovar"}`, aprovar ? {} : { motivo });
    toast(`${rm.numero} ${aprovar ? "aprovada" : "negada"}. Solicitante notificado.`, aprovar ? "ok" : "");
    depois?.();
    return true;
  } catch (e) {
    toast(e.message, "erro");
    if (btn) btn.disabled = false;
    if (e.status === 409) depois?.();
    return false;
  }
}

function pedirMotivo(rm, confirmar) {
  document.querySelector(".modal")?.remove();
  const temVeu = document.querySelector(".veu");
  document.body.insertAdjacentHTML("beforeend", `
    ${temVeu ? "" : '<div class="veu"></div>'}
    <form class="modal" novalidate role="dialog" aria-modal="true" aria-labelledby="modal-titulo">
      <h3 id="modal-titulo">Negar ${esc(rm.numero)}</h3>
      <p>A justificativa é obrigatória e será enviada ao solicitante.</p>
      <textarea name="motivo" required minlength="5" maxlength="1000" placeholder="Ex.: Material disponível no estoque do setor vizinho."></textarea>
      <div id="modal-erro"></div>
      <div class="acoes" style="margin-top:14px">
        <button type="button" class="btn btn-secundario" id="m-cancelar">Cancelar</button>
        <button type="submit" class="btn btn-reprovar">Confirmar negativa</button>
      </div>
    </form>`);
  const modal = document.querySelector(".modal");
  modal.motivo.focus();
  document.addEventListener("keydown", escFecha);
  const fechar = () => { modal.remove(); if (!temVeu) document.querySelector(".veu")?.remove(); };
  document.getElementById("m-cancelar").onclick = fechar;
  if (!temVeu) document.querySelector(".veu").onclick = fechar;
  modal.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const motivo = modal.motivo.value.trim();
    if (motivo.length < 5) {
      document.getElementById("modal-erro").innerHTML = '<div class="alerta alerta-erro" style="margin:10px 0 0">Descreva o motivo (mínimo 5 caracteres).</div>';
      return;
    }
    modal.querySelector('[type="submit"]').disabled = true;
    const ok = await confirmar(motivo);
    if (ok !== false) fechar(); else modal.querySelector('[type="submit"]').disabled = false;
  });
}

// ------------------------------------------------------------ Aba 3: Aprovar RMs
async function renderAprovar() {
  const alvo = document.getElementById("conteudo");
  alvo.innerHTML = `
    <div class="titulo-pagina"><div><h2>Aprovar RMs</h2>
      <p>Requisições pendentes de todos os setores, ordenadas por urgência. Somente o cargo Aprovador decide.</p></div></div>
    <div id="fila" class="fila"><div class="cartao vazio">Carregando…</div></div>`;
  const recarregar = () => renderFila();
  async function renderFila() {
    const caixa = document.getElementById("fila");
    if (!caixa) return;
    let rms;
    try { ({ rms } = await api("GET", "/api/rms/fila")); } catch (e) { caixa.innerHTML = `<div class="cartao vazio">${esc(e.message)}</div>`; return; }
    estado.filaQtd = rms.length;
    const cont = document.getElementById("contador-fila");
    if (cont) { cont.textContent = rms.length; cont.hidden = !rms.length; }
    if (!rms.length) {
      caixa.innerHTML = '<div class="cartao vazio"><strong>Nenhuma RM pendente 🎉</strong>Quando houver novas requisições, elas aparecerão aqui e você também receberá um e-mail.</div>';
      return;
    }
    caixa.innerHTML = rms.map((r) => `
      <article class="item-fila ${esc(r.urgencia)}" data-id="${r.id}">
        <div class="faixa"></div>
        <div class="info">
          <div class="linha1"><span class="numero">${esc(r.numero)}</span>${urg(r.urgencia)}</div>
          <div class="meta">${esc(r.solicitante)} · ${esc(r.setor)} · ${r.qtd_itens} item(ns) · criada em ${dataBR(r.criado_em)} · necessária até <strong>${dataBR(r.data_necessidade)}</strong></div>
          <button class="link-detalhe" data-acao="ver">Ver itens e histórico</button>
        </div>
        <div class="botoes">
          <button class="btn btn-reprovar" data-acao="reprovar">Negar</button>
          <button class="btn btn-aprovar" data-acao="aprovar">Aprovar</button>
        </div>
      </article>`).join("");
    caixa.querySelectorAll(".item-fila").forEach((card) => {
      const r = rms.find((x) => x.id === Number(card.dataset.id));
      card.querySelector('[data-acao="ver"]').onclick = () => abrirDetalhe(r.id, recarregar);
      card.querySelector('[data-acao="aprovar"]').onclick = (ev) => decidirLogado(r, true, ev.currentTarget, recarregar);
      card.querySelector('[data-acao="reprovar"]').onclick = () => pedirMotivo(r, (motivo) => decidirLogado(r, false, null, recarregar, motivo));
    });
  }
  renderFila();
}

// ------------------------------------------------------------ Página do link do e-mail (token)
async function renderToken(token) {
  document.title = "Analisar RM — Sistema de RM · Oxbow Brasil";
  const casca = (titulo, corpo) => {
    $app.innerHTML = `<div class="token-pagina">
      <div class="cab-token"><div><small>Oxbow Brasil · Requisição de Materiais</small><h1>${titulo}</h1></div><img src="/static/img/oxbow-simbolo-branco.png" alt="Oxbow Brasil"></div>
      <div class="corpo-token">${corpo}</div></div>`;
  };
  const resultado = (icone, titulo, texto) => casca("Sistema de RM", `<div class="resultado"><div class="icone">${icone}</div>
      <h2>${esc(titulo)}</h2><p style="color:var(--cinza)">${esc(texto)}</p>
      <p><a class="btn btn-secundario" href="/">Ir para o Sistema de RM</a></p></div>`);

  let dados;
  try { dados = await api("GET", `/api/token/${encodeURIComponent(token)}`); } catch (e) {
    return resultado("⏱️", "Link indisponível", e.message);
  }
  const rm = dados.rm;
  casca(esc(rm.numero), `
    <p style="margin:0 0 18px">Olá, <strong>${esc(dados.aprovador)}</strong>. Analise a requisição abaixo.
      <span style="color:var(--cinza);font-size:13px">Link válido até ${dataHoraBR(dados.expira_em)}, uso único.</span></p>
    ${dadosRM(rm)}
    <div class="secao">Itens (${rm.itens.length})</div>
    ${tabelaItens(rm.itens)}
    <div class="acoes" style="margin-top:24px">
      <button class="btn btn-reprovar btn-grande" id="t-reprovar">Negar</button>
      <button class="btn btn-aprovar btn-grande" id="t-aprovar">Aprovar RM</button>
    </div>`);

  const decidirToken = async (aprovar, motivo) => {
    try {
      await api("POST", `/api/token/${encodeURIComponent(token)}/${aprovar ? "aprovar" : "reprovar"}`, aprovar ? {} : { motivo });
      fecharSobrepostos();
      resultado(aprovar ? "✅" : "🚫", `${rm.numero} ${aprovar ? "aprovada" : "negada"}`,
        "O solicitante foi notificado por e-mail. Este link não pode mais ser usado.");
      return true;
    } catch (e) {
      if (e.status === 410 || e.status === 404 || e.status === 409) { fecharSobrepostos(); resultado("⏱️", "Link indisponível", e.message); return true; }
      toast(e.message, "erro");
      return false;
    }
  };
  document.getElementById("t-aprovar").onclick = async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    if (!(await decidirToken(true))) btn.disabled = false;
  };
  document.getElementById("t-reprovar").onclick = () => pedirMotivo(rm, (motivo) => decidirToken(false, motivo));
}

iniciar();
