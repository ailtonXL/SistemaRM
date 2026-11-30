/* Sistema de RM — front-end (JavaScript puro, sem dependências) */
"use strict";

const URGENCIAS = { normal: "Normal", alta: "Alta", critica: "Crítica" };
const STATUS = { pendente: "Pendente", aprovada: "Aprovada", reprovada: "Reprovada" };
const UNIDADES = ["UN", "CX", "KG", "L"];
const ACOES = { criada: "RM criada", aprovada: "Aprovada", reprovada: "Reprovada", email: "E-mail",
  falha_email: "Falha no e-mail", alerta: "Alerta" };

const estado = { usuario: null, setores: [], aba: "solicitar", filaQtd: 0 };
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
  estado.setores = (await api("GET", "/api/setores")).setores;
  const pedida = location.hash.replace("#", "");
  estado.aba = abasDisponiveis().some((a) => a.id === pedida) ? pedida : abasDisponiveis()[0].id;
  renderShell();
}

function abasDisponiveis() {
  const p = estado.usuario.perfil;
  const abas = [];
  if (p !== "almoxarifado") abas.push({ id: "solicitar", nome: "Solicitar RM" });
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
  document.title = "Entrar — Sistema de RM";
  $app.innerHTML = `
    <div class="login-wrap">
      <form class="login" id="form-login" novalidate>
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
      <div class="logo"><span class="selo">RM</span> Requisição de Materiais</div>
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
  document.title = `${titulo} — Sistema de RM`;
  ({ solicitar: renderSolicitar, verificar: renderVerificar, aprovar: renderAprovar })[estado.aba]();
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
    <td class="col-cod"><input name="codigo" placeholder="Código" maxlength="50" aria-label="Código do item ${n}"></td>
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
      <p>Preencha o cabeçalho e os itens. O gestor do setor recebe um e-mail para aprovar.</p></div></div>
    <form id="form-rm" novalidate>
      <div id="rm-erros"></div>
      <section class="cartao">
        <div class="cartao-cab">Cabeçalho</div>
        <div class="cartao-corpo grade">
          <div class="campo"><label for="setor">Setor / Centro de custo *</label>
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
        <div class="cartao-cab"><span>Itens <span id="qtd-itens" style="color:var(--cinza);font-weight:600"></span></span>
          <button type="button" class="btn btn-secundario" id="add-item">+ Adicionar Item</button></div>
        <div class="cartao-corpo">
          <table class="tabela-itens">
            <thead><tr><th></th><th>Código</th><th>Descrição *</th><th>Qtd. *</th><th>Unid.</th><th>Finalidade</th><th></th></tr></thead>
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
    document.getElementById("qtd-itens").textContent = `(${tbody.rows.length})`;
  };
  const adicionar = (foco = true) => {
    tbody.insertAdjacentHTML("beforeend", linhaItem(tbody.rows.length + 1));
    renumerar();
    if (foco) tbody.lastElementChild.querySelector('[name="descricao"]').focus();
  };
  const mostrarGestor = () => {
    const s = estado.setores.find((x) => String(x.id) === form.setor_id.value);
    document.getElementById("ajuda-gestor").textContent = s?.gestor ? `Aprovador: ${s.gestor}` : "⚠ Setor sem gestor cadastrado";
  };
  adicionar(false);
  mostrarGestor();
  form.setor_id.addEventListener("change", mostrarGestor);
  document.getElementById("add-item").onclick = () => adicionar();
  tbody.addEventListener("click", (ev) => {
    if (!ev.target.closest(".btn-remover")) return;
    if (tbody.rows.length === 1) { tbody.rows[0].querySelectorAll("input").forEach((i) => (i.value = "")); return; }
    ev.target.closest("tr").remove();
    renumerar();
  });
  tbody.addEventListener("input", (ev) => ev.target.classList.remove("erro-campo"));
  form.addEventListener("reset", () => setTimeout(() => {
    tbody.innerHTML = ""; adicionar(false); mostrarGestor();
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
    if (!form.data_necessidade.value) { erros.push("Informe a data de necessidade."); form.data_necessidade.classList.add("erro-campo"); }
    else if (form.data_necessidade.value < hojeISO()) { erros.push("A data de necessidade não pode estar no passado."); form.data_necessidade.classList.add("erro-campo"); }
    itens.forEach((it, i) => {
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
    } finally {
      btn.disabled = false;
      btn.textContent = "Enviar para Aprovação";
    }
  });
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
          <th>Nº RM</th><th>Data</th><th>Solicitante</th><th class="ocultar-mob">Setor</th><th class="direita ocultar-mob">Itens</th><th class="ocultar-mob">Urgência</th><th>Status</th>
        </tr></thead><tbody>
        ${rms.map((r) => `<tr tabindex="0" data-id="${r.id}">
          <td class="numero">${esc(r.numero)}</td><td>${dataBR(r.criado_em)}</td><td>${esc(r.solicitante)}</td>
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
  return `<table class="mini-tabela"><thead><tr><th>Material</th><th class="direita">Qtd.</th><th>Un.</th><th>Finalidade</th></tr></thead><tbody>
    ${itens.map((i) => `<tr><td>${i.codigo ? `<span style="color:var(--cinza)">${esc(i.codigo)} · </span>` : ""}${esc(i.descricao)}</td>
      <td class="direita">${qtdBR(i.quantidade)}</td><td>${esc(i.unidade)}</td><td style="color:var(--cinza)">${esc(i.finalidade || "—")}</td></tr>`).join("")}
  </tbody></table>`;
}

function dadosRM(rm) {
  return `<dl class="dados">
    <div><dt>Solicitante</dt><dd>${esc(rm.solicitante)}</dd></div>
    <div><dt>Setor / Centro de custo</dt><dd>${esc(rm.setor)} · ${esc(rm.centro_custo)}</dd></div>
    <div><dt>Criada em</dt><dd>${dataHoraBR(rm.criado_em)}</dd></div>
    <div><dt>Data de necessidade</dt><dd>${dataBR(rm.data_necessidade)}</dd></div>
    <div><dt>Urgência</dt><dd>${urg(rm.urgencia)}</dd></div>
    <div><dt>Status</dt><dd>${badge(rm.status)}</dd></div>
  </dl>
  ${rm.observacao ? `<div class="alerta alerta-info"><strong>Observação:</strong> ${esc(rm.observacao)}</div>` : ""}`;
}

async function abrirDetalhe(id, aoMudar) {
  fecharSobrepostos();
  let rm;
  try { ({ rm } = await api("GET", `/api/rms/${id}`)); } catch (e) { toast(e.message, "erro"); return; }
  document.body.insertAdjacentHTML("beforeend", `
    <div class="veu"></div>
    <aside class="gaveta" role="dialog" aria-modal="true" aria-labelledby="gaveta-titulo">
      <div class="gaveta-cab"><div><h3 id="gaveta-titulo">${esc(rm.numero)}</h3></div><button class="fechar" aria-label="Fechar">×</button></div>
      <div class="gaveta-corpo">
        ${dadosRM(rm)}
        ${rm.status === "reprovada" ? `<div class="motivo"><strong>Motivo da reprovação:</strong> ${esc(rm.motivo_reprovacao)}</div>` : ""}
        ${rm.status !== "pendente" ? `<p style="font-size:14px;margin:0 0 8px">${rm.status === "aprovada" ? "Aprovada" : "Reprovada"} por <strong>${esc(rm.aprovador)}</strong> em ${dataHoraBR(rm.decidido_em)}</p>` : ""}
        <div class="secao">Itens (${rm.itens.length})</div>
        ${tabelaItens(rm.itens)}
        <div class="secao">Histórico de auditoria</div>
        <ul class="timeline">${rm.historico.map((h) => `<li class="${esc(h.acao)}">
          <strong>${esc(ACOES[h.acao] || h.acao)}</strong>${h.usuario ? ` — ${esc(h.usuario)}` : ""}<br>
          ${h.detalhe ? `<span>${esc(h.detalhe)}</span><br>` : ""}<span class="quando">${dataHoraBR(h.em)}</span></li>`).join("")}</ul>
      </div>
      ${rm.pode_decidir ? `<div class="gaveta-rodape">
        <button class="btn btn-reprovar" id="g-reprovar">Reprovar</button>
        <button class="btn btn-aprovar" id="g-aprovar">Aprovar</button></div>` : ""}
    </aside>`);
  document.querySelector(".veu").onclick = fecharSobrepostos;
  document.querySelector(".gaveta .fechar").onclick = fecharSobrepostos;
  document.querySelector(".gaveta .fechar").focus();
  document.addEventListener("keydown", escFecha);
  if (rm.pode_decidir) {
    const posDecisao = () => { fecharSobrepostos(); aoMudar?.(); atualizarContadorFila(); };
    document.getElementById("g-aprovar").onclick = (ev) => decidirLogado(rm, true, ev.currentTarget, posDecisao);
    document.getElementById("g-reprovar").onclick = () => pedirMotivo(rm, (motivo) => decidirLogado(rm, false, null, posDecisao, motivo));
  }
}

async function decidirLogado(rm, aprovar, btn, depois, motivo) {
  if (btn) btn.disabled = true;
  try {
    await api("PATCH", `/api/rms/${rm.id}/${aprovar ? "aprovar" : "reprovar"}`, aprovar ? {} : { motivo });
    toast(`${rm.numero} ${aprovar ? "aprovada" : "reprovada"}. Solicitante notificado.`, aprovar ? "ok" : "");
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
      <h3 id="modal-titulo">Reprovar ${esc(rm.numero)}</h3>
      <p>A justificativa é obrigatória e será enviada ao solicitante.</p>
      <textarea name="motivo" required minlength="5" maxlength="1000" placeholder="Ex.: Material disponível no estoque do setor vizinho."></textarea>
      <div id="modal-erro"></div>
      <div class="acoes" style="margin-top:14px">
        <button type="button" class="btn btn-secundario" id="m-cancelar">Cancelar</button>
        <button type="submit" class="btn btn-reprovar">Confirmar reprovação</button>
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
      <p>Fila de requisições pendentes dos setores que você gere, ordenada por urgência.</p></div></div>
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
          <button class="btn btn-reprovar" data-acao="reprovar">Reprovar</button>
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
  document.title = "Analisar RM — Sistema de RM";
  const casca = (titulo, corpo) => {
    $app.innerHTML = `<div class="token-pagina">
      <div class="cab-token"><small>Requisição de Materiais</small><h1>${titulo}</h1></div>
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
      <button class="btn btn-reprovar btn-grande" id="t-reprovar">Reprovar</button>
      <button class="btn btn-aprovar btn-grande" id="t-aprovar">Aprovar RM</button>
    </div>`);

  const decidirToken = async (aprovar, motivo) => {
    try {
      await api("POST", `/api/token/${encodeURIComponent(token)}/${aprovar ? "aprovar" : "reprovar"}`, aprovar ? {} : { motivo });
      fecharSobrepostos();
      resultado(aprovar ? "✅" : "🚫", `${rm.numero} ${aprovar ? "aprovada" : "reprovada"}`,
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
