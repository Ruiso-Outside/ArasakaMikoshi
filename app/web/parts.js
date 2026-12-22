"use strict";
// Configurações → O que carregar: liga e desliga as partes do app. O servidor (app/parts.py) para o que estiver
// rodando; aqui a tela esconde os botões (parts.css, por body[data-off]). Carregado antes do app.js.

// [chave, nome, descrição, [opção "sempre carregado", texto]]
const PART_LIST = [
  ["quick", "⚡ Pergunta rápida", "A janelinha que abre por atalho. Ligada, mantém uma janela escondida e, se você escolheu um modelo para ela, esse modelo na memória.", ["quick_keep_loaded", "Deixar o modelo sempre carregado"]],
  ["jarvis", "🎙️ Assistente de voz", "O Jarvis. O modelo carrega quando você fala com ele e sai depois do tempo parado.", ["jarvis_keep_loaded", "Deixar o modelo sempre carregado"]],
  ["codex", "🛠️ Codex", "O agente que cria e edita arquivos. Só pesa durante uma tarefa."],
  ["agents", "👥 Agentes", "Subagentes e pipes. Agentes com modelo próprio carregam mais um modelo enquanto são usados."],
  ["image", "🎨 Imagem", "Gerar imagens. Só pesa durante a geração."],
  ["rag", "📚 RAG", "Respostas com base nos seus documentos. Carrega um modelo de embeddings ao pesquisar ou indexar."],
  ["mcp", "🔌 Ferramentas MCP", "Programas externos (Roblox Studio, REA, Arasaka Construct). O Construct é aberto junto com o app quando está instalado."],
  ["sprites", "👾 Sprites", "Pixel art. Só pesa durante a geração."],
  ["finetune", "🧪 Fine-tuning", "Treinar modelos. Só pesa durante um treino."],
  ["api", "🔗 API local", "Deixa outros programas (Visual Studio, VS Code, Unreal) usarem os seus modelos."],
];
const partKey = k => k === "api" ? "api_enabled" : "use_" + k;
const partOn = k => S.status?.settings?.["use_" + k] !== false; // chat e desconhecidos: sempre ligados
const IDLE_CHOICES = [[0, "Nunca"], [5, "5 minutos"], [15, "15 minutos"], [30, "30 minutos"], [60, "1 hora"]];
let PARTS_NOW = null;

function applyParts() {
  const off = PART_LIST.map(p => p[0]).filter(k => k !== "api" && !partOn(k)).join(" ");
  if ((document.body.dataset.off || "") !== off) {
    document.body.dataset.off = off;
    if (!partOn(S.mode) && !S.generating) setMode("chat");
    if (!partOn("finetune") && document.body.classList.contains("studio-open")) closeStudio();
    if (!partOn("sprites") && document.body.classList.contains("sprites-open")) closeSprites();
    const tab = $(".set-tab.active")?.dataset.part;
    if (tab && !partOn(tab)) showSettingsTab("parts");
    loadMcp();
  }
  if ($("#settingsModal").classList.contains("open") && $('[data-set-pane="parts"]').classList.contains("active")) loadParts();
}

async function loadParts() {
  try { PARTS_NOW = await api("/api/parts"); } catch { return; }
  renderParts();
}

function partNowText(x) {
  if (x.sleeping) return t("{name} fora da memória por ficar parado; volta no próximo pedido", { name: x.name });
  if (x.kind === "model") return t(x.loading ? "carregando {name} ({gb} GB, {dev})" : x.shared ? "usa {name}, que já é o modelo principal" : "{name} na memória ({gb} GB, {dev})",
    { name: x.name, gb: x.gb.toLocaleString(LANG), dev: x.device === "cpu" ? "RAM" : "GPU" });
  if (x.kind === "program") return t("{name} aberto", { name: x.name });
  if (x.kind === "api") return t("ouvindo na porta {p}", { p: x.name });
  return t("treino em andamento");
}

function renderParts() {
  const s = S.status?.settings; if (!s || !PARTS_NOW) return;
  const row = (title, desc, sw, now, extra = "") => `<div class="part"><div><b>${esc(t(title))}</b><p>${esc(t(desc))}</p></div>${sw}
    ${now ? `<div class="part-now ${now.on ? "" : "idle"}">${esc(now.text)}</div>` : ""}${extra}</div>`;
  const check = (key, label) => `<label class="check"><input type="checkbox" data-part-opt="${key}" ${s[key] ? "checked" : ""}> ${esc(t(label))}</label>`;
  const main = PARTS_NOW.main[0];
  const html = row("💬 Modelo principal", "O modelo do Chat, escolhido no topo da janela. É o que mais ocupa memória.", "",
    main ? { on: true, text: t("Agora") + ": " + partNowText({ ...main, shared: false }) } : { text: t("Agora: nada carregado") },
    check("auto_load", "Carregar o último modelo ao abrir o app") +
    `<label class="part-idle">${esc(t("Tirar da memória quando ficar parado"))} <select class="input small-input" data-part-idle>${IDLE_CHOICES.map(([v, l]) =>
      `<option value="${v}" ${v === (s.main_idle_minutes || 0) ? "selected" : ""}>${esc(t(l))}</option>`).join("")}</select></label>`) +
    PART_LIST.map(([k, title, desc, keep]) => {
      const p = PARTS_NOW.parts[k];
      const sw = `<input type="checkbox" class="switch" role="switch" data-part-switch="${k}" aria-label="${esc(t(title))}" ${p.on ? "checked" : ""}>`;
      return row(title, desc, sw, p.on ? { on: p.now.length > 0, text: p.now.length ? t("Agora") + ": " + p.now.map(partNowText).join(" · ") : t("Agora: nada carregado") } : null,
        p.on && keep && PARTS_NOW.kept[k] ? check(...keep) : "");
    }).join("");
  const box = $("#partsList");
  if (box.dataset.sig !== html) {
    const focus = document.activeElement?.dataset?.partSwitch;
    box.innerHTML = html; box.dataset.sig = html;
    if (focus) $(`[data-part-switch="${focus}"]`)?.focus();
  }
}

async function setParts(body) {
  try {
    await api("/api/settings", { method: "PUT", body });
    // o formulário das Configurações é salvo inteiro: acompanha o que mudou aqui
    for (const [k, v] of Object.entries(body)) { const el = $("#settingsForm").elements[k]; if (el?.type === "checkbox") el.checked = v; }
    if ("api_enabled" in body) loadIntegration();
  } catch (e) { toast(e.message, 6000); }
  $("#partsList").dataset.sig = ""; // o interruptor volta ao que o servidor tem, mesmo se ele recusou
  await refreshStatus();
  await loadParts();
  desktop?.setOption?.("parts", true); // janelas e atalhos globais (desktop/main.js ou o módulo da Central)
}
$("#partsList").addEventListener("change", e => {
  const k = e.target.dataset.partSwitch, opt = e.target.dataset.partOpt;
  if ("partIdle" in e.target.dataset) {
    setParts({ main_idle_minutes: Number(e.target.value) });
    if (S.status.engine.state === "ready") toast("Vale a partir da próxima vez que o modelo for carregado.", 4000);
  } else if (k) setParts({ [partKey(k)]: e.target.checked });
  else if (opt) setParts({ [opt]: e.target.checked });
});
$('[data-set-pane="parts"]').addEventListener("click", e => {
  const preset = e.target.dataset.partsPreset; if (!preset) return;
  setParts(Object.fromEntries(PART_LIST.filter(p => p[0] !== "api").map(p => [partKey(p[0]), preset === "all"])));
});
