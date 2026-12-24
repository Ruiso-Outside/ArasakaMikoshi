"use strict";
// Páginas da janela principal. go("página/aba") troca de tela; no HTML, data-go="página/aba" faz o mesmo.
// Cada assunto mora em um lugar só:
//   Modelos       tudo sobre os modelos: baixar, quem usa qual, desempenho, imagem, voz e runtime
//   Documentos    bases para responder com os seus arquivos (RAG)
//   Conexões      o que a IA usa de fora (programas MCP, web) e quem usa a IA (API local)
//   Configurações preferências do app
// Carregado antes do app.js; só usa S e as funções dos outros arquivos quando é chamado.

const PAGES = {
  chat: {},
  sprites: { title: "Sprites", part: "sprites", enter: () => enterSprites(), leave: () => leaveSprites() },
  agents: { title: "Agentes", part: "agents", enter: () => { renderAgentsPage(); loadAgents(); } },
  models: { title: "Modelos", enter: tab => { fillSettings(); loadMedia(); if (tab === "runtime") loadLog(); if (tab === "get" && !$("#hfResults").innerHTML) hfSearch("GGUF"); } },
  docs: { title: "Documentos", part: "rag", enter: () => { renderKb(); loadKbs(); } },
  connect: { title: "Conexões", enter: tab => { fillSettings(); loadMedia(); if (tab === "programs") loadMcp(); if (tab === "api") loadIntegration(); } },
  train: { title: "Treino", part: "finetune", enter: tab => enterStudio(tab), leave: () => leaveStudio() },
  settings: { title: "Configurações", enter: tab => { fillSettings(); if (tab === "parts") loadParts(); if (tab === "data") loadBackupInfo(); } },
};
const NAV = { page: "chat", tab: "" };
const onPage = path => { const [p, tb] = path.split("/"); return NAV.page === p && (!tb || NAV.tab === tb); };

function go(path = "chat") {
  let [page, tab = ""] = path.split("/");
  if (!PAGES[page] || (PAGES[page].part && !partOn(PAGES[page].part))) page = "chat";
  const view = $(`.view[data-page="${page}"]`);
  const tabs = $$("[data-tab]", view).filter(b => !b.dataset.part || partOn(b.dataset.part));
  const has = k => tabs.some(b => b.dataset.tab === `${page}/${k}`);
  if (tabs.length && !has(tab)) { tab = ls("tab:" + page, ""); if (!has(tab)) tab = tabs[0].dataset.tab.split("/")[1]; }
  if (page !== NAV.page) PAGES[NAV.page].leave?.();
  if (typeof closePops === "function") closePops();
  Object.assign(NAV, { page, tab });
  if (tab) lsSet("tab:" + page, tab);
  document.body.dataset.page = page;
  $$(".view").forEach(v => { v.hidden = v !== view; });
  $$("[data-tab]", view).forEach(b => { const on = b.dataset.tab === `${page}/${tab}`; b.classList.toggle("on", on); on ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); });
  if (tabs.length) $$("[data-pane]", view).forEach(p => p.classList.toggle("on", p.dataset.pane === tab));
  const body = $(".view-body", view); if (body) body.scrollTop = 0;
  renderNav();
  if (S.status) { PAGES[page].enter?.(tab); renderPage(); }
}
function renderNav() {
  $$("#modes [data-mode]").forEach(b => b.classList.toggle("on", b.dataset.mode === S.mode && (NAV.page === "chat" || (NAV.page === "agents" && S.mode === "agents"))));
  $$("#nav [data-go]").forEach(b => b.classList.toggle("on", b.dataset.go === NAV.page));
  const tab = $(`[data-tab="${NAV.page}/${NAV.tab}"]`);
  const name = NAV.page === "chat" ? t({ chat: "Chat", codex: "Codex", image: "Imagem", agents: "Agentes" }[S.mode]) : t(PAGES[NAV.page].title);
  $("#pathPage").innerHTML = `<b>${esc(name)}</b>${tab ? `<i>/</i>${esc(t(tab.textContent))}` : ""}`;
  if (typeof renderShell === "function") renderShell();
}
// redesenha o que depende do status na página aberta (o app.js chama a cada atualização)
function renderPage() {
  if (!S.status) return;
  if (onPage("models")) {
    if (NAV.tab === "local") renderLocalModels();
    else if (NAV.tab === "use") renderQuickCard();
    else if (NAV.tab === "runtime") renderEngine();
    else if (NAV.tab === "image" || NAV.tab === "voice") renderMedia();
  } else if (onPage("docs")) renderKb();
  else if (onPage("connect/programs")) renderRea();
}

document.addEventListener("click", e => {
  const b = e.target.closest("[data-go], [data-tab]"); if (!b) return;
  e.preventDefault(); go(b.dataset.go || b.dataset.tab);
});
