// Teste da interface (frontend) com o Electron do projeto, sem GPU e sem modelo de verdade:
// sobe o servidor de testes (tests/run_server.py, com o llama-server falso), abre a página numa janela escondida
// e usa a tela como uma pessoa usaria: escolhe o modelo, manda uma mensagem e lê a resposta, abre as Configurações.
// Falha se a página registrar erro de JavaScript.
//   cd desktop && npx electron test/ui-smoke.js          (no Linux sem tela: xvfb-run -a npx electron ...)
"use strict";
const { app, BrowserWindow } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const net = require("net");

const ROOT = path.join(__dirname, "..", "..");
const PY = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
const TIMEOUT = 90000;
let server, home, win, failed = false;
const step = msg => console.log("  ✓ " + msg);
const fail = msg => { failed = true; throw new Error(msg); };

const freePort = () => new Promise((res, rej) => {
  // o motor falso usa a porta seguinte: procura duas livres em sequência
  const s = net.createServer().listen(0, "127.0.0.1", () => {
    const p = s.address().port; s.close(() => {
      const t = net.createServer().once("error", () => freePort().then(res, rej)).listen(p + 1, "127.0.0.1", () => t.close(() => res(p)));
    });
  });
});

async function waitFor(fn, what, ms = 20000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { const v = await fn(); if (v) return v; } catch {}
    await new Promise(r => setTimeout(r, 150));
  }
  fail("demorou demais: " + what);
}

async function main() {
  home = fs.mkdtempSync(path.join(os.tmpdir(), "mikoshi-ui-"));
  const port = await freePort();
  const base = `http://127.0.0.1:${port}`;
  const env = { ...process.env, LLM_HOME: home, LLM_PORT: String(port), PYTHONIOENCODING: "utf-8",
    MIKOSHI_NO_CONSTRUCT: "1", ARASAKA_CONSTRUCT_EDITOR: path.join(home, "sem-construct"), PIPHIN_TOOLS_URL: "" };
  delete env.LLM_PARENT_PID; delete env.ELECTRON_RUN_AS_NODE;
  server = spawn(PY, [path.join(ROOT, "tests", "run_server.py")], { env, stdio: ["ignore", "pipe", "pipe"] });
  let log = ""; server.stdout.on("data", d => log += d); server.stderr.on("data", d => log += d);
  server.on("exit", c => { if (c && !failed) console.error(log); });
  await waitFor(async () => (await fetch(base + "/api/status")).ok, "o servidor subir: " + log);
  step("servidor de testes no ar");

  const errors = [];
  win = new BrowserWindow({ show: false, width: 1240, height: 820, webPreferences: { contextIsolation: true, sandbox: true } });
  win.webContents.on("console-message", (e, ...old) => {
    // Electron novo: tudo no evento (level "error"); antigo: (evento, nível 3, mensagem, linha, arquivo)
    const level = e.level ?? old[0], message = e.message ?? old[1], where = `${e.sourceId ?? old[3] ?? ""}:${e.lineNumber ?? old[2] ?? ""}`;
    if (level === "error" || level === 3) errors.push(`${message} (${where})`);
  });
  win.webContents.on("render-process-gone", (e, d) => errors.push("renderer: " + d.reason));
  await win.loadURL(base + "/");
  const js = code => win.webContents.executeJavaScript(code);
  await waitFor(() => js(`document.querySelectorAll("#modelSelect option").length > 1`), "a lista de modelos aparecer");
  step("página carregou com a lista de modelos");

  const models = await js(`[...document.querySelectorAll("#modelSelect option")].map(o => o.value)`);
  if (!models.some(m => /Qwen3-8B/.test(m))) fail("modelo falso não está na lista: " + models.join(", "));
  // escolhe o modelo no seletor do topo e clica em Carregar; espera a tela (não só o servidor) saber que está pronto
  await js(`(() => { const s = document.querySelector("#modelSelect"); s.value = ${JSON.stringify(models.find(m => /Qwen3-8B/.test(m)))};
    s.dispatchEvent(new Event("change")); document.querySelector("#loadBtn").click(); })()`);
  await waitFor(async () => (await (await fetch(base + "/api/status")).json()).engine.state === "ready", "o modelo carregar");
  await waitFor(() => js(`/Qwen3-8B/.test(document.querySelector("#statusPill").innerText) && document.querySelector("#modelSelect").value.includes("Qwen3-8B")`),
    "a tela mostrar o modelo carregado");
  step("modelo escolhido e carregado pelo botão Carregar");

  // a tela atualiza o status sozinha a cada poucos segundos; antes disso o Enviar avisa "Aguarde o modelo terminar de carregar"
  await waitFor(() => js(`S.status?.engine?.state === "ready"`), "a tela saber que o modelo está pronto");
  await js(`(() => { const i = document.querySelector("#input"); i.value = "olá, teste da interface"; i.dispatchEvent(new Event("input"));
    document.querySelector("#sendBtn").click(); })()`);
  const reply = await waitFor(() => js(`(() => { const m = [...document.querySelectorAll(".msg.assistant")].pop();
    const t = m && m.innerText || ""; return /Qwen3-8B/.test(t) && !document.querySelector(".msg.assistant .live") ? t : ""; })()`),
    "a resposta aparecer na tela", 30000);
  if (!(await js(`[...document.querySelectorAll(".msg.user")].some(m => m.innerText.includes("olá, teste da interface"))`)))
    fail("a mensagem enviada não aparece na conversa");
  step("mensagem enviada e resposta exibida (" + reply.split("\n").find(l => /Qwen3/.test(l)).trim().slice(0, 60) + ")");
  await waitFor(() => js(`document.querySelectorAll("#chatList > *").length > 0`), "a conversa aparecer na lista");
  step("conversa salva na barra lateral");

  // cada função em uma página: Configurações, Modelos, Conexões...
  const page = () => js(`document.querySelector(".view:not([hidden])").dataset.page + "/" + NAV.tab`);
  for (const [name, at] of Object.entries({ settings: "general", models: "local", connect: "programs", docs: "", train: "dash" })) {
    await js(`document.querySelector('#nav [data-go="${name}"]').click()`);
    if (await page() !== `${name}/${at}`) fail(`a página ${name} não abriu (${await page()})`);
  }
  await js(`go("connect/programs")`);
  if (!(await js(`!!document.querySelector("#mcpList").offsetParent && !document.querySelector('[data-page="sprites"] [id^="mcp"]')`))) fail("as conexões MCP não estão em Conexões");
  await js(`document.querySelector('#modes [data-mode="chat"]').click()`);
  if (await page() !== "chat/") fail("não voltou ao chat");
  step("páginas abrem pela barra lateral e o chat volta");

  // menu da conversa: fixar no alto
  await js(`document.querySelector("#chatList .chat-item .more").click()`);
  await js(`document.querySelector("#ctxMenu button").click()`);
  if (!(await js(`S.pins.size === 1 && /Fixadas|Pinned/.test(document.querySelector("#chatList").innerText)`))) fail("a conversa não foi fixada");
  await js(`(() => { S.pins.clear(); lsSet("pins", "[]"); renderChatList(); })()`);
  step("conversa fixada pelo menu");

  await js(`document.querySelector("#newChat").click()`);
  if (await js(`document.querySelectorAll(".msg").length`)) fail("Nova conversa não limpou a tela");
  step("nova conversa");
  const say = text => js(`(() => { const i = document.querySelector("#input"); i.value = ${JSON.stringify(text)}; i.dispatchEvent(new Event("input"));
    document.querySelector("#sendBtn").click(); })()`);

  // grupos de conversas: cria um grupo com contexto base e uma conversa dentro dele
  await js(`document.querySelector("#newGroup").click()`);
  if (!(await js(`document.querySelector("#cgroupModal").classList.contains("open")`))) fail("Grupos não abriu");
  await js(`document.querySelector("#cgNew").click()`);
  await js(`(() => { document.querySelector("#cgName").value = "Engine de teste";
    document.querySelector("#cgContext").value = "A engine usa o sistema Z."; })()`);
  await js(`document.querySelector("#cgSave").click()`);
  await waitFor(() => js(`S.cgroups.length === 1 && S.cgroups[0].name === "Engine de teste"`), "o grupo salvar");
  await js(`document.querySelector("#cgroupModal [data-close]").dispatchEvent(new MouseEvent("mousedown", { bubbles: true }))`);
  await js(`document.querySelector("#newGroup").click()`);
  await js(`document.querySelector("#cgList [data-cgnew]").click()`);
  await waitFor(() => js(`S.cgActive === S.cgroups[0].id`), "a conversa nova marcar o grupo");
  await say("oi do grupo");
  await waitFor(() => js(`!S.generating && S.chat?.group_id`), "a conversa responder dentro do grupo");
  if (!(await js(`document.querySelector("#chatList").innerText.includes("Engine de teste")`))) fail("o grupo não aparece na barra lateral");
  await waitFor(() => js(`S.status.chats.some(c => c.group_id === S.cgroups[0].id) && document.querySelector("#chatList .cg-head .n").innerText === "1"`), "a conversa aparecer dentro do grupo na lista");
  step("grupos: contexto base salvo e conversa criada dentro do grupo");

  // Codex: bate no limite de passos, Continuar até terminar, Parar com o motor ainda lendo o prompt e outra mensagem
  const ws = path.join(home, "projeto"); fs.mkdirSync(ws);
  const r = await fetch(base + "/api/settings", { method: "PUT", headers: { "Content-Type": "application/json", Origin: base },
    body: JSON.stringify({ workspaces: [ws], agent_max_steps: 3 }) });
  if (!r.ok) fail("não salvou as configurações do Codex");
  await waitFor(() => js(`refreshStatus().then(() => S.status.settings.agent_max_steps === 3)`), "a tela ler o limite de passos");
  // comandos com "/": Enter escolhe o comando (não envia a mensagem)
  await js(`(() => { const i = document.querySelector("#input"); i.value = "/cod"; i.dispatchEvent(new Event("input"));
    i.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); })()`);
  if (!(await js(`S.mode === "codex" && document.querySelector("#input").value === ""`))) fail("/codex não trocou de modo");
  step("comando /codex troca de modo");
  await waitFor(() => js(`S.mode === "codex" && !!S.workspace`), "o modo Codex com a pasta");
  await js(`document.querySelector("#newChat").click()`);  // conversa limpa para o teste do Codex (a anterior era do grupo)
  const tools = () => js(`S.chat.messages.at(-1).trace.filter(m => m.role === "tool").length`);
  const last = act => `[...document.querySelectorAll(".msg.assistant")].pop()?.querySelector('[data-act="${act}"]')`;
  await say("faça uma tarefa longa");
  for (const n of [3, 6]) {
    await waitFor(() => js(`!S.generating && !!${last("codex-continue")}`), "o botão Continuar aparecer");
    if (await tools() !== n) fail(`esperava ${n} ferramentas, veio ${await tools()}`);
    await js(`${last("codex-continue")}.click()`);
  }
  await waitFor(() => js(`!S.generating && /resultados=</.test(S.chat.messages.at(-1).content)`), "a tarefa longa terminar");
  if (await tools() !== 7 || await js(`S.chat.messages.length`) !== 2) fail("o Continuar não seguiu na mesma resposta");
  if (!(await js(`document.querySelectorAll(".msg.last details.run details.tool").length >= 2`))) fail("as etapas do Codex não foram agrupadas");
  if (await js(`!!${last("codex-continue")}`)) fail("Continuar ainda aparece depois de terminar");
  step("Codex: parou no limite e o Continuar foi até o fim");
  await say("prefill lento");
  await waitFor(() => js(`S.generating`), "o pedido lento começar");
  await new Promise(r => setTimeout(r, 1000));
  await js(`document.querySelector("#sendBtn").click()`);
  await waitFor(() => js(`!S.generating && !!${last("codex-reset")}`), "Parar devolver a tela e mostrar Destravar");
  await js(`${last("codex-reset")}.click()`);
  await say("agora so responda");
  await waitFor(() => js(`!S.generating && S.chat.messages.length === 6 && /resultados=</.test(S.chat.messages.at(-1).content)`), "o Codex responder depois de Parar");
  step("Codex: Parar, Destravar e a mensagem seguinte funcionam");

  // O que carregar: desligar o Codex tira o botão da tela e sai do modo; ligar traz de volta
  const shown = sel => js(`getComputedStyle(document.querySelector(${JSON.stringify(sel)})).display !== "none"`);
  await js(`go("settings/parts")`);
  await waitFor(() => js(`!!document.querySelector('[data-part-switch="codex"]')`), "a lista de O que carregar aparecer");
  await js(`document.querySelector('[data-part-switch="codex"]').click()`);
  await waitFor(async () => !(await shown('#modes [data-mode="codex"]')) && await js(`S.mode === "chat"`), "o Codex sumir e o modo voltar ao Chat");
  await js(`document.querySelector('[data-parts-preset="min"]').click()`);
  await waitFor(async () => !(await shown("#studioBtn")) && !(await shown('[data-tab="settings/jarvis"]')), "Só o chat esconder o resto");
  if (!(await shown('#modes [data-mode="chat"]'))) fail("o Chat sumiu");
  await js(`document.querySelector('[data-parts-preset="all"]').click()`);
  await waitFor(async () => await shown('#modes [data-mode="codex"]') && await shown("#studioBtn"), "Ligar tudo trazer as partes de volta");
  step("O que carregar: desliga e liga as partes na hora");

  if (errors.length) fail("erros de JavaScript na página:\n" + errors.join("\n"));
  step("sem erros de JavaScript");
}

function cleanup() {
  try {
    if (server && server.exitCode === null) {
      if (process.platform === "win32") require("child_process").spawnSync("taskkill", ["/pid", String(server.pid), "/T", "/F"]);
      else server.kill("SIGKILL");
    }
  } catch {}
  try { fs.rmSync(home, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 }); } catch {}
}

app.commandLine.appendSwitch("no-sandbox"); // CI no Linux roda como root/sem namespaces
app.whenReady().then(() => Promise.race([main(), new Promise((_, rej) => setTimeout(() => rej(new Error("tempo esgotado")), TIMEOUT))]))
  .then(() => { console.log("✓ interface ok"); cleanup(); app.exit(0); })
  .catch(async e => {
    console.error("✗ " + e.message);
    try { // o que estava na tela, para entender a falha
      console.error(await win.webContents.executeJavaScript(`JSON.stringify({ status: document.querySelector("#statusPill")?.innerText,
        model: document.querySelector("#modelSelect")?.value, state: typeof S !== "undefined" && { mode: S.mode, generating: S.generating, engine: S.status?.engine?.state, mode_switch: S.status?.settings?.mode_switch, atts: S.attachments?.length }, input: document.querySelector("#input")?.value,
        hint: document.querySelector("#hint")?.innerText, toast: [...document.querySelectorAll(".toast")].map(t => t.innerText),
        messages: [...document.querySelectorAll(".msg")].map(m => m.innerText.slice(0, 200)) }, null, 1)`));
    } catch {}
    cleanup(); app.exit(1);
  });
app.on("window-all-closed", () => {});
