"use strict";
// Programas que a IA usa por MCP: lista em Conexões → Programas (inclusive o Arasaka Construct), seleção no Codex e nos agentes.
// Carregado antes do app.js; só usa S/app.js quando as funções são chamadas.

const MCP = { list: [], roblox: false, busy: {}, construct: null };
const mcpEnabled = () => MCP.list.filter(s => s.enabled);
const mcpName = id => (MCP.list.find(s => s.id === id) || {}).name || id;

async function loadMcp() {
  try { const r = await api("/api/mcp"); MCP.list = r.servers; MCP.roblox = r.roblox_detected; } catch { return; }
  renderMcpList();
  if (typeof renderModeBars === "function") renderModeBars();
  if (S.status) renderChips();
}
async function saveMcp(list) {
  try { const r = await api("/api/mcp", { method: "PUT", body: { servers: list } }); MCP.list = r.servers; }
  catch (e) { toast(trText(e.message), 4000); }
  renderMcpList(); renderModeBars();
}

const mcpOn = s => s.tools.filter(x => x.enabled);
const mcpTokens = s => mcpOn(s).reduce((a, x) => a + (x.tokens || 0), 0);
function mcpToolsHTML(s) {
  if (!s.tools.length) return "";
  const on = mcpOn(s), tk = mcpTokens(s), heavy = tk > 6000;
  return `<details class="mcp-tools" ${MCP.open?.[s.id] ? "open" : ""} data-mcp-tools="${esc(s.id)}"><summary>${t("Ferramentas: {on} de {n} ligadas", { on: on.length, n: s.tools.length })} · <span class="${heavy ? "err-text" : ""}">~${fmtNum(tk)} tokens</span></summary>
    ${heavy ? `<div class="warn-box">${t("Ferramentas demais: elas ocupam ~{n} tokens do contexto em cada pedido. Deixe ligadas só as que vai usar.", { n: fmtNum(tk) })}</div>` : ""}
    <div class="row wrap mcp-tool-btns">${Object.keys(s.profiles || {}).map(k => `<button type="button" class="btn small" data-mcp-sel="${esc(k)}">${esc(t(PROFILE_LABEL[k] || k))}</button>`).join("")}<button type="button" class="btn small" data-mcp-sel="all">${t("Todas")}</button><button type="button" class="btn small" data-mcp-sel="none">${t("Nenhuma")}</button></div>
    <div class="mcp-tool-list">${s.tools.map(x => `<label class="check" title="${esc(x.description)}"><input type="checkbox" data-mcp-tool="${esc(x.name)}" ${x.enabled ? "checked" : ""}> <code>${esc(x.name)}</code>${x.read_only ? ` <small class="muted">${t("(só leitura)")}</small>` : ""} <small class="muted">~${fmtNum(x.tokens || 0)}</small></label>`).join("")}</div></details>`;
}
function setMcpTools(id, names) {
  saveMcp(MCP.list.map(s => s.id !== id ? s : { ...s, allowed: names === null ? null : names }));
}

function mcpStateHTML(s) {
  if (MCP.busy[s.id]) return `<span class="spin"></span> <small class="muted">${t("conectando...")}</small>`;
  if (s.state === "pronto" && s.tools.length) return `<span class="mcp-dot ok"></span><small>${t("{n} ferramentas", { n: s.tools.length })}</small>`;
  if (s.state === "erro" || s.error) return `<span class="mcp-dot bad"></span><small class="err-text">${esc(trText(s.error || t("erro")))}</small>`;
  return `<span class="mcp-dot"></span><small class="muted">${t("conecta quando for usado")}</small>`;
}
function renderMcpList() {
  const box = $("#mcpList"); if (!box) return;
  box.innerHTML = MCP.list.length ? MCP.list.map(s => `<div class="item mcp-item" data-mcp="${esc(s.id)}">
      <div class="mcp-main"><div class="mcp-title"><b>${esc(s.name)}</b>${s.builtin ? ` <small class="muted">${t("(automático)")}</small>` : ""} ${mcpStateHTML(s)}</div>
        <small class="muted mcp-cmd" title="${esc(s.url || s.command_line)}">${esc(s.url || s.command_line)}</small>
        ${s.id === "construct" ? constructHTML() : ""}
        ${mcpToolsHTML(s)}
        <div class="mcp-opts"><label class="check"><input type="checkbox" data-mcp-opt="enabled" ${s.enabled ? "checked" : ""}> ${t("Usar no Codex")}</label>
          <label class="check" title="${esc(t("Sem isso, o app pede sua confirmação antes de cada ação que altera algo (ferramentas só de leitura não pedem)."))}"><input type="checkbox" data-mcp-opt="auto_approve" ${s.auto_approve ? "checked" : ""}> ${t("Não pedir confirmação")}</label></div></div>
      <div class="mcp-btns"><button type="button" class="btn small" data-mcp-act="test">${s.id === "construct" ? t("Reconectar") : t("Testar")}</button>${s.builtin ? "" : `<button type="button" class="btn small danger" data-mcp-act="del">${t("Remover")}</button>`}</div>
    </div>`).join("") : `<p class="muted small-note">${t("Nenhum servidor MCP.")}</p>`;
  if (MCP.construct && !MCP.construct.installed) box.insertAdjacentHTML("beforeend", `<p class="muted small-note">${t("Não encontrei o editor neste PC. Instale o Arasaka Construct pela Central (aba Apps); a IA local conecta sozinha depois.")}</p>`);
  const rb = $("#mcpAddRoblox");
  rb.hidden = MCP.list.some(s => s.id === "roblox");
  rb.disabled = !MCP.roblox; rb.title = MCP.roblox ? "" : t("Roblox Studio não encontrado neste PC.");
}

$("#mcpList").addEventListener("toggle", e => {
  const d = e.target.closest?.("[data-mcp-tools]"); if (d) (MCP.open ||= {})[d.dataset.mcpTools] = d.open;
}, true);
$("#mcpList").addEventListener("change", e => {
  if (e.target.id === "constructProject") return setConstructProject(e.target.value);
  const tool = e.target.dataset.mcpTool;
  if (tool) {
    const s = MCP.list.find(x => x.id === e.target.closest("[data-mcp]").dataset.mcp);
    const names = new Set(mcpOn(s).map(x => x.name)); e.target.checked ? names.add(tool) : names.delete(tool);
    return setMcpTools(s.id, names.size === s.tools.length ? null : [...names]);
  }
  const opt = e.target.dataset.mcpOpt; if (!opt) return;
  const id = e.target.closest("[data-mcp]").dataset.mcp;
  saveMcp(MCP.list.map(s => s.id === id ? { ...s, [opt]: e.target.checked } : s));
});
$("#mcpList").addEventListener("click", async e => {
  const sel = e.target.closest("[data-mcp-sel]")?.dataset.mcpSel;
  if (sel) {
    const id = e.target.closest("[data-mcp]").dataset.mcp;
    return setMcpTools(id, sel === "all" ? null : sel === "none" ? [] : (MCP.list.find(s => s.id === id)?.profiles?.[sel] || []));
  }
  if (e.target.closest("[data-construct-pick]")) {
    const dir = desktop?.chooseFolder ? await desktop.chooseFolder() : prompt(t("Pasta do projeto (a que tem project.luau):"));
    return dir && setConstructProject(dir);
  }
  const act = e.target.closest("[data-mcp-act]")?.dataset.mcpAct; if (!act) return;
  const id = e.target.closest("[data-mcp]").dataset.mcp;
  if (act === "del") {
    if (!confirm(t("Remover \"{name}\"?", { name: mcpName(id) }))) return;
    return saveMcp(MCP.list.filter(s => s.id !== id));
  }
  if (act === "test" && id === "construct") { // reabre o editor e conecta de novo
    MCP.busy[id] = true; renderMcpList();
    try { await post("/api/construct/connect"); } catch (err) { toast(trText(err.message), 5000); }
    delete MCP.busy[id]; await refreshConstruct(); return loadMcp();
  }
  if (act === "test") {
    MCP.busy[id] = true; renderMcpList();
    try { const r = await post("/api/mcp/test", { id }); MCP.list = r.servers; const s = MCP.list.find(x => x.id === id);
      toast(s?.tools.length ? t("{name}: {n} ferramentas", { name: s.name, n: s.tools.length }) : trText(s?.error || ""), 4000); }
    catch (err) { toast(trText(err.message), 5000); await loadMcp(); }
    delete MCP.busy[id]; renderMcpList();
  }
});
// ------------------------------------------------------------------ Arasaka Construct
// Conecta sozinho quando o app abre; aqui ficam o projeto usado e os avisos. Os sprites vão para este projeto.
function constructHTML() {
  const c = MCP.construct; if (!c?.installed) return "";
  const recent = [...new Set([...(c.recent || []), ...(c.project ? [c.project] : [])])];
  return `${c.state === "pronto" && !c.can_sprites ? `<div class="warn-box">${t("Este Construct é antigo e não recebe imagens. Atualize-o pela Central para enviar sprites.")}</div>` : ""}
    <div class="row construct-row"><span class="muted">${t("Projeto")}</span><select id="constructProject" class="input">${recent.map(p => `<option value="${esc(p)}" ${p === c.project ? "selected" : ""}>${esc(p.split(/[\\/]/).pop())} — ${esc(p)}</option>`).join("") || `<option value="">${t("(nenhum projeto recente)")}</option>`}</select>
      <button type="button" class="btn small" data-construct-pick>${t("Outra pasta…")}</button></div>
    <small class="muted">${c.project_choice ? t("Escolhido por você.") : t("Sem escolha: usa o projeto aberto por último no editor.")}</small>`;
}
let conTimer, conTries = 0;
async function refreshConstruct() {
  clearTimeout(conTimer);
  let c; try { c = await api("/api/construct"); } catch { conTimer = setTimeout(refreshConstruct, 15000); return; }
  // enquanto conecta (logo depois de abrir o app), olha de novo em seguida
  conTimer = setTimeout(refreshConstruct, c.installed && c.state !== "pronto" && c.state !== "erro" && conTries++ < 20 ? 1500 : 15000);
  const before = JSON.stringify(MCP.construct); MCP.construct = c;
  if (before !== JSON.stringify(c)) loadMcp();
}
async function setConstructProject(path) {
  try { await post("/api/construct/project", { path }); toast(t("Projeto do Construct: {p}", { p: path.split(/[\\/]/).pop() })); }
  catch (err) { toast(trText(err.message), 5000); }
  setTimeout(refreshConstruct, 1500);
}


const PROFILE_LABEL = { essentials: "Essenciais", windows: "Windows completo" };
$("#mcpAddRea").onclick = async () => {
  const b = $("#mcpAddRea"); b.disabled = true;
  try {
    const r = await post("/api/mcp/preset", { kind: "rea" }); MCP.list = r.servers; renderMcpList(); renderModeBars(); renderRea();
    toast(t("REA adicionado como servidor MCP (usa a cópia instalada no runtime, sem internet)."), 6000);
  } catch (e) { toast(trText(e.message), 6000); }
  b.disabled = false;
};
$("#mcpAddRoblox").onclick = async () => {
  try { const r = await post("/api/mcp/preset", { kind: "roblox" }); MCP.list = r.servers; renderMcpList(); renderModeBars();
    toast(t("Roblox Studio adicionado. Deixe o Studio aberto com um jogo para usar as ferramentas."), 4500); }
  catch (e) { toast(trText(e.message), 4000); }
};
const mcpType = () => $("#mcpType").value;
function mcpFormType() { const http = mcpType() === "http"; $("#mcpCmdRow").hidden = http; $("#mcpEnvRow").hidden = http; $("#mcpUrlRow").hidden = !http; }
$("#mcpType").onchange = mcpFormType;
$("#mcpAddCustom").onclick = () => { $("#mcpForm").hidden = false; ["#mcpName", "#mcpCmd", "#mcpUrl", "#mcpEnv"].forEach(s => $(s).value = ""); mcpFormType(); $("#mcpName").focus(); };
$("#mcpCancel").onclick = () => { $("#mcpForm").hidden = true; };
$("#mcpSave").onclick = async () => {
  const name = $("#mcpName").value.trim(); if (!name) return toast(t("Dê um nome."));
  const s = mcpType() === "http" ? { name, type: "http", url: $("#mcpUrl").value.trim() }
    : { name, type: "stdio", command_line: $("#mcpCmd").value.trim(), env: $("#mcpEnv").value };
  const before = MCP.list.length;
  await saveMcp([...MCP.list, { ...s, enabled: true, auto_approve: false }]);
  if (MCP.list.length > before) { $("#mcpForm").hidden = true; toast(t("Servidor adicionado. Clique em Testar para conectar.")); }
};

// ---- rótulos das ferramentas MCP nas respostas
function mcpToolLabel(name, label) {
  const m = /^mcp__([a-z0-9_]+?)__(.+)$/.exec(name || "");
  if (!m) return null;
  return label || `${mcpName(m[1])} · ${m[2]}`;
}
// corpo do passo: código Luau/JS em destaque, demais argumentos em JSON
function mcpArgsHTML(args) {
  args = args || {}; let h = "";
  const rest = {};
  for (const [k, v] of Object.entries(args)) {
    if (typeof v === "string" && (/^(code|source|script|command|query)$/i.test(k) || v.includes("\n"))) h += codeBlock(/code|source|script/i.test(k) ? "lua" : "", v);
    else rest[k] = v;
  }
  if (Object.keys(rest).length) h = `<pre class="tool-out">${esc(JSON.stringify(rest, null, 2))}</pre>` + h;
  return h;
}
$("#mcpSelf").textContent = `claude mcp add --transport http mikoshi ${location.origin}/mcp`;
