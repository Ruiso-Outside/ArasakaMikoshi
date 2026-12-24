"use strict";
// Casca da janela principal: seletor de modelo, título e menu da conversa, comandos com "/",
// botão de ir para o fim e lista de atalhos. Carregado por último; o app.js chama renderShell() quando algo muda.

// ------------------------------------------------------------------ janelinhas (popovers)
const POPS = { modelPop: "#modelBtn", ctxMenu: ".chat-item .more, #chatTitle" };
function closePops() {
  for (const id of Object.keys(POPS)) $("#" + id).hidden = true;
  $("#modelBtn").setAttribute("aria-expanded", "false");
}
document.addEventListener("mousedown", e => {
  for (const [id, opener] of Object.entries(POPS)) if (!$("#" + id).hidden && !e.target.closest("#" + id + ", " + opener)) closePops();
  if (!e.target.closest("#slashMenu, #input")) closeSlash();
});
// Esc fecha primeiro o que estiver aberto por cima, sem interromper a resposta em andamento
document.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  if (!$("#slashMenu").hidden) closeSlash();
  else if (!$("#modelPop").hidden) { closePops(); $("#modelBtn").focus(); }
  else if (!$("#ctxMenu").hidden) closePops();
  else return;
  e.preventDefault(); e.stopPropagation();
}, true);
// setas andam pelos botões de uma janelinha
function arrowNav(box, sel) {
  box.addEventListener("keydown", e => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const all = $$(sel, box), i = all.indexOf(document.activeElement);
    all[(i + (e.key === "ArrowDown" ? 1 : -1) + all.length) % all.length]?.focus();
  });
}

// ------------------------------------------------------------------ seletor de modelo
function renderModelBtn() {
  const st = S.status, e = st.engine, btn = $("#modelBtn");
  const chosen = st.models.find(m => m.path === $("#modelSelect").value);
  const extras = (st.extras || []).filter(x => x.state === "ready").length;
  const label = e.state === "ready" ? modelName() || e.model : e.state === "loading" ? t("Carregando {name}...", { name: modelName() || e.model })
    : e.state === "error" ? t("Erro ao carregar o modelo") : !st.models.length ? t("Nenhum modelo baixado") : t("Escolher modelo");
  btn.className = "model-btn " + e.state;
  $(".nm", btn).textContent = label + (extras ? ` +${extras}` : "");
  btn.title = e.state === "stopped" && chosen ? t("Nenhum modelo carregado") : t("Escolher e carregar o modelo (Ctrl+M)");
  if ($("#modelPop").hidden) return;
  const html = st.models.map(m => {
    const on = m.path === e.model && (e.state === "ready" || e.state === "loading"), err = m.path === e.model && e.state === "error";
    const caps = (m.info?.caps || []).filter(c => ["vision", "audio", "tools", "reasoning", "code", "uncensored"].includes(c.key) && (c.key !== "vision" || m.mmproj)).slice(0, 4);
    return `<button type="button" class="mp-item ${on ? "on" : ""}" data-model="${esc(m.path)}"><span class="mp-main"><b data-noi18n>${esc(m.name)}</b>
      <small><span>${fmtSize(m.size)}</span>${caps.map(c => `<span title="${esc(c.tip)}">${esc(c.label)}</span>`).join("")}</small></span>
      ${on ? (e.state === "loading" ? '<span class="spin"></span>' : ico("check")) : err ? `<span class="mp-err">${t("falhou")}</span>` : ""}</button>`;
  }).join("") || `<p class="muted pal-empty">${t("Nenhum modelo baixado")}</p>`;
  const list = $("#modelList");
  if (list.dataset.sig !== html) {
    const focus = document.activeElement?.dataset?.model; // o status redesenha a lista: mantém o foco do teclado
    list.innerHTML = html; list.dataset.sig = html;
    if (focus) $$(".mp-item", list).find(b => b.dataset.model === focus)?.focus();
  }
}
function toggleModelPop() {
  const open = $("#modelPop").hidden;
  closePops();
  if (!open || !S.status) return;
  $("#modelPop").hidden = false; $("#modelBtn").setAttribute("aria-expanded", "true");
  renderModelBtn();
  ($("#modelList .on") || $("#modelList .mp-item"))?.focus();
}
$("#modelBtn").onclick = toggleModelPop;
$("#modelList").onclick = async e => {
  const b = e.target.closest("[data-model]"); if (!b) return;
  const model = b.dataset.model, eng = S.status.engine;
  if (model === eng.model && eng.state === "ready") return closePops();
  if (S.generating) return toast("Aguarde terminar ou clique em Parar.");
  $("#modelSelect").value = model;
  try { await post("/api/load", { model }); closePops(); } catch (err) { toast(err.message, 5000); }
  refreshStatus();
};
$("#statusPill").addEventListener("click", () => { if (S.status?.engine.state === "error") closePops(); }); // o app.js abre o registro do runtime
arrowNav($("#modelPop"), "button:not(:disabled)");

// ------------------------------------------------------------------ título e menu da conversa
let setupSig = "";
function renderShell() {
  const title = $("#chatTitle"), c = S.chat;
  title.hidden = !c?.messages.length || NAV.page !== "chat";
  if (c && title.textContent !== chatName(c)) title.textContent = chatName(c) || t("Sem título");
  $("#exportBtn").hidden = title.hidden;
  if (S.status) {
    renderModelBtn();
    // instalou o runtime ou baixou o primeiro modelo: a tela inicial avança sozinha
    const sig = `${!!Object.keys(S.status.backends).length}|${!!S.status.models.length}`;
    if (sig !== setupSig) { setupSig = sig; if (!c?.messages.length) renderMessages(); }
  }
  updateToBottom();
}
function openMenu(anchor, items) {
  const box = $("#ctxMenu");
  box.innerHTML = items.map((x, i) => x === "-" ? "<hr>" : x.head ? `<div class="cm-head">${esc(t(x.head))}</div>`
    : `<button type="button" role="menuitem" data-i="${i}" class="${x.danger ? "danger" : ""}">${ico(x.icon)}<span ${x.raw ? "data-noi18n" : ""}>${esc(x.raw ? x.label : t(x.label))}</span></button>`).join("");
  box.hidden = false;
  const a = anchor.getBoundingClientRect(), r = box.getBoundingClientRect();
  box.style.left = Math.max(8, Math.min(a.left, innerWidth - r.width - 8)) + "px";
  box.style.top = (a.bottom + r.height + 12 > innerHeight ? Math.max(8, a.top - r.height - 4) : a.bottom + 4) + "px";
  box.onclick = e => { const b = e.target.closest("[data-i]"); if (!b) return; closePops(); Promise.resolve(items[+b.dataset.i].run()).catch(err => toast(err.message, 5000)); };
  $("button", box)?.focus();
}
arrowNav($("#ctxMenu"), "button");
function openChatMenu(id, anchor) {
  const again = !$("#ctxMenu").hidden && $("#ctxMenu").dataset.id === id;
  closePops(); if (again) return;
  $("#ctxMenu").dataset.id = id;
  const info = S.status.chats.find(c => c.id === id) || {}, pinned = S.pins.has(id);
  const move = gid => async () => {
    if (S.generating && S.chat?.id === id) return toast("Aguarde terminar ou clique em Parar.");
    const c = S.chat?.id === id ? S.chat : await api("/api/chats/" + id);
    if (gid) c.group_id = gid; else delete c.group_id;
    await saveChat(c); if (gid) S.cgOpen.add(gid);
    refreshStatus();
  };
  const groups = S.cgroups.filter(g => g.id !== info.group_id);
  openMenu(anchor, [
    { icon: pinned ? "pinOff" : "pin", label: pinned ? "Desafixar" : "Fixar no alto", run: () => { pinned ? S.pins.delete(id) : S.pins.add(id); lsSet("pins", JSON.stringify([...S.pins])); renderChatList(); } },
    { icon: "edit", label: "Renomear", run: () => { $("#app").classList.remove("side-hidden"); return renameChat(id); } },
    ...(groups.length || info.group_id ? [{ head: "Mover para o grupo" },
      ...groups.map(g => ({ icon: "folder", label: g.name, raw: true, run: move(g.id) })),
      ...(info.group_id ? [{ icon: "x", label: "Tirar do grupo", run: move("") }] : [])] : []),
    "-",
    { icon: "trash", label: "Excluir", danger: true, run: () => deleteChat(id) },
  ]);
}
$("#chatTitle").onclick = e => { if (S.chat) openChatMenu(S.chat.id, e.currentTarget); };

// ------------------------------------------------------------------ comandos com "/"
const SLASH = [
  ["nova", "Nova conversa", "compose", () => newChat()],
  ["modelo", "Escolher e carregar o modelo", "chip", () => toggleModelPop()],
  ["chat", "Mudar para o modo Chat", "chat", () => setMode("chat")],
  ["codex", "Mudar para o modo Codex", "code", () => setMode("codex"), () => partOn("codex")],
  ["imagem", "Mudar para o modo Imagem", "image", () => setMode("image"), () => partOn("image")],
  ["agentes", "Mudar para o modo Agentes", "agents", () => setMode("agents"), () => partOn("agents")],
  ["web", "Ligar ou desligar a pesquisa na web", "globe", () => $("#webBtn").click(), () => S.mode === "chat"],
  ["refazer", "Gerar de novo a última resposta", "refresh", () => $('.msg.last [data-act="regen"]').click(), () => !!$('.msg.last [data-act="regen"]')],
  ["base", "Abrir as bases de documentos (RAG)", "book", () => go("docs"), () => partOn("rag")],
  ["exportar", "Exportar conversa (.md)", "download", () => $("#exportBtn").click(), () => !!S.chat?.messages.length],
  ["liberar", "Descarregar todos os modelos", "stop", () => post("/api/unload", { all: true }).then(refreshStatus)],
  ["carregar", "Escolher o que carregar", "toggles", () => go("settings/parts")],
  ["conexoes", "Abrir Conexões", "plug", () => go("connect")],
  ["config", "Abrir Configurações", "settings", () => go("settings")],
  ["atalhos", "Atalhos de teclado", "keyboard", () => go("settings/keys")],
].map(([name, label, icon, run, when]) => ({ name, label, icon, run, when }));
const SL = { items: [], sel: 0 };
function closeSlash() { $("#slashMenu").hidden = true; }
function updateSlash() {
  const m = $("#input").value.match(/^\/([\p{L}]*)$/u), box = $("#slashMenu");
  SL.items = m && !S.generating ? SLASH.filter(c => c.name.startsWith(norm(m[1])) && (!c.when || c.when())) : [];
  box.hidden = !SL.items.length;
  if (box.hidden) return;
  SL.sel = Math.min(SL.sel, SL.items.length - 1);
  box.innerHTML = SL.items.map((c, i) => `<button type="button" tabindex="-1" class="sl-item ${i === SL.sel ? "sel" : ""}" data-i="${i}">${ico(c.icon)}<b data-noi18n>/${c.name}</b><span>${esc(t(c.label))}</span></button>`).join("");
  $(".sel", box).scrollIntoView({ block: "nearest" });
}
function runSlash(i) {
  const c = SL.items[i]; closeSlash(); if (!c) return;
  $("#input").value = ""; autoGrow();
  Promise.resolve(c.run()).catch(err => toast(err.message, 5000));
}
$("#input").addEventListener("input", () => { SL.sel = 0; updateSlash(); });
$("#slashMenu").addEventListener("click", e => { const b = e.target.closest("[data-i]"); if (b) runSlash(+b.dataset.i); });
// na fase de captura do compositor: com o menu aberto, Enter escolhe o comando em vez de enviar a mensagem
$("#composer").addEventListener("keydown", e => {
  if (e.target.id !== "input" || e.isComposing) return;
  const open = !$("#slashMenu").hidden;
  if (open && (e.key === "ArrowDown" || e.key === "ArrowUp")) { SL.sel = (SL.sel + (e.key === "ArrowDown" ? 1 : -1) + SL.items.length) % SL.items.length; updateSlash(); }
  else if (open && (e.key === "Enter" || e.key === "Tab")) runSlash(SL.sel);
  else if (e.key === "ArrowUp" && !e.target.value) { // campo vazio: traz de volta o último pedido
    const last = [...(S.chat?.messages || [])].reverse().find(m => m.role === "user" && m.content); if (!last) return;
    e.target.value = last.content; autoGrow();
  } else return;
  e.preventDefault(); e.stopPropagation();
}, true);

// ------------------------------------------------------------------ tela inicial, rolagem e etapas
$("#heroTips").addEventListener("click", e => {
  const tip = e.target.closest("[data-tip]"); if (!tip) return;
  $("#input").value = tip.dataset.tip; autoGrow(); $("#input").focus();
});
function updateToBottom() {
  const b = $("#messages");
  $("#toBottom").hidden = !S.chat?.messages.length || b.scrollHeight - b.scrollTop - b.clientHeight < 160;
}
$("#messages").addEventListener("scroll", updateToBottom, { passive: true });
$("#toBottom").onclick = () => { const b = $("#messages"); b.scrollTop = b.scrollHeight; };
$("#messages").addEventListener("toggle", e => {
  const id = e.target.dataset?.run; if (id === undefined) return;
  e.target.open ? S.openRuns.add(id) : S.openRuns.delete(id);
}, true);
// clicar em qualquer ponto vazio da caixa leva o cursor para o texto
$(".composer-box").addEventListener("mousedown", e => { if (e.target.matches(".composer-box, .composer-tools, .composer-tools .spacer")) { e.preventDefault(); $("#input").focus(); } });

// ------------------------------------------------------------------ atalhos
const KEYS = [
  ["Conversa", [["Enter", "Enviar"], ["Shift+Enter", "Quebrar linha"], ["Esc", "Parar a resposta ou fechar a janela aberta"], ["↑", "Trazer de volta o último pedido (com o campo vazio)"], ["/", "Lista de comandos"], ["Ctrl+N", "Nova conversa"]]],
  ["Navegação", [["Ctrl+K", "Paleta de comandos"], ["Ctrl+M", "Escolher e carregar o modelo"], ["Ctrl+1 … 4", "Chat, Codex, Imagem e Agentes"], ["Ctrl+5", "Sprites"], ["Ctrl+B", "Mostrar/ocultar conversas"], ["Ctrl+I", "Painel do sistema"], ["Ctrl+,", "Abrir Configurações"], ["Ctrl+/", "Atalhos de teclado"]]],
];
$("#keysBody").innerHTML = KEYS.map(([h, rows]) => `<div class="set-group"><h4>${esc(t(h))}</h4><div class="keys">${rows.map(([k, l]) => `<span>${esc(t(l))}</span><span>${k.split("+").map(x => `<kbd>${esc(x)}</kbd>`).join(" ")}</span>`).join("")}</div></div>`).join("");
document.addEventListener("keydown", e => {
  if (!e.ctrlKey || e.altKey) return;
  if (e.key === "/") { e.preventDefault(); go(onPage("settings/keys") ? "chat" : "settings/keys"); }
  else if (e.key === ",") { e.preventDefault(); go("settings"); }
  else if (e.key.toLowerCase() === "m") { e.preventDefault(); toggleModelPop(); }
}, true);

renderShell();

// ------------------------------------------------------------------ cor de destaque (Configurações → Geral)
function renderAccents() {
  const cur = document.documentElement.dataset.accent;
  $("#accentPick").innerHTML = Object.entries(ACCENTS).map(([k, [name, c]]) => `<button type="button" data-accent-set="${k}" class="${k === cur ? "on" : ""}" style="--c:${c}" title="${esc(t(name))}" aria-label="${esc(t(name))}" aria-pressed="${k === cur}"></button>`).join("");
}
$("#accentPick").onclick = e => { const b = e.target.closest("[data-accent-set]"); if (b) { lsSet("accent", b.dataset.accentSet); applyAccent(); renderAccents(); } };
renderAccents();
