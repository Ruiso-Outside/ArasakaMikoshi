"""Subagentes e pipes do modo Agentes (reconstrucao 2.0).

Subagente: nome, icone, cor, modelo e uma funcao (instrucoes). Roda no mesmo laco de
tool calling do Codex (agent.AgentLoop): pode ler/escrever numa pasta, usar ferramentas
MCP, consultar uma base RAG, pesquisar na web e delegar para outros subagentes do pipe
(ferramenta `task`). Encerra chamando `done` com o resultado final (estilo Claude Code).

Pipe: sequencia de subagentes; cada um recebe o pedido e o trabalho dos anteriores.
Opcionalmente uma etapa `validator` termina com "VEREDITO: APROVADO/REPROVADO"; se
reprovar, a etapa anterior refaz com o feedback (ate max_retries vezes).

Compatibilidade: documentos antigos (agents/groups com temperature/web/model/device/kb/mcp)
sao lidos como antes; `tools` vazio em agente novo significa "so conversa".
"""
import json
import os
import re
import time
import uuid
from pathlib import Path

import mcp
import safeio
from agent import AgentLoop, AgentRun, ToolError, TASK_TOOL, DONE_TOOL, _read_text, _write_exact, wait_approval

FILE = None
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
VERDICT_RE = re.compile(r"VEREDITO\s*[:\-–]\s*\**\s*(APROVAD[OA]|REPROVAD[OA])", re.I)
THINK_RE = re.compile(r"<think>[\s\S]*?(</think>|$)")
VALIDATOR_SUFFIX = ("\n\nVocê é o VALIDADOR desta etapa. Confira tudo com rigor, refazendo os cálculos ou o raciocínio "
                    "por conta própria. Ao final, escreva em uma linha separada exatamente \"VEREDITO: APROVADO\" se "
                    "estiver tudo correto, ou \"VEREDITO: REPROVADO\" se houver qualquer erro, e explique o motivo em uma frase.")
TOOL_NAMES = ("files", "mcp", "web", "kb", "task", "done")
MAX_SUBSTEPS = 30          # chamadas de ferramenta por subagente (o Codex usa o limite das Configuracoes)
MAX_DEPTH = 2              # profundidade maxima da delegacao `task`
SKIP_DIRS = {"node_modules", "__pycache__", ".git", ".venv", "venv", "dist", "build", ".next", ".idea", ".vs"}

# tipos de arquivo que o subagente pode escrever
SAFE_EXT = {".txt", ".md", ".markdown", ".rst", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml", ".toml", ".ini",
            ".cfg", ".env", ".log", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".lua", ".luau", ".c", ".h",
            ".cpp", ".hpp", ".cs", ".java", ".go", ".rs", ".rb", ".php", ".pl", ".sh", ".bat", ".ps1", ".sql", ".html",
            ".css", ".scss", ".xml", ".svg", ".tex", ".gitignore", ".gitattributes", ".editorconfig"}
MAX_FILE_BYTES = 2 * 1024 * 1024


def configure(data_dir):
    global FILE
    FILE = Path(data_dir) / "agents.json"


def load():
    try:
        return json.loads(FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {"agents": [], "groups": []}


def _s(v, n):
    return str(v or "")[:n]


def _tools_of(a):
    """Lista de ferramentas do agente (aceita string separada por virgula/espaco ou lista)."""
    if isinstance(a.get("tools"), str):
        a["tools"] = [x for x in re.split(r"[,\s]+", a["tools"]) if x]
    out = []
    for x in (a.get("tools") or []):
        if x in TOOL_NAMES and x not in out:
            out.append(x)
    return out


def save(doc):
    """Valida e grava o documento inteiro de subagentes e pipes."""
    agents, ids = [], set()
    for a in (doc.get("agents") or [])[:200]:
        aid = a.get("id") if ID_RE.match(str(a.get("id", ""))) else uuid.uuid4().hex[:10]
        temp = a.get("temperature")
        agents.append({
            "id": aid, "name": _s(a.get("name"), 60) or "Agente", "icon": _s(a.get("icon"), 8) or "🤖",
            "color": _s(a.get("color"), 20) or "#7c6cf2", "instructions": _s(a.get("instructions"), 20000),
            "temperature": None if temp in (None, "") else max(0.0, min(float(temp), 2.0)),
            "web": bool(a.get("web")),
            "model": _s(a.get("model"), 400),  # "" = modelo principal
            "device": a.get("device") if a.get("device") in ("gpu", "cpu") else "auto",
            "kb": a.get("kb") if re.match(r"^[a-f0-9]{10}$", str(a.get("kb") or "")) else "",
            "mcp": [m for m in (a.get("mcp") or []) if mcp.ID_RE.match(str(m))][:10],  # servidores MCP que o agente usa
            "tools": [x for x in _tools_of(a)],  # ferramentas do laco (files, web, task, done...)
        })
        ids.add(aid)
    groups = []
    for g in (doc.get("groups") or [])[:100]:
        gid = g.get("id") if ID_RE.match(str(g.get("id", ""))) else uuid.uuid4().hex[:10]
        steps = [{"agent": s["agent"], "role": "validator" if s.get("role") == "validator" else "agent"}
                 for s in (g.get("steps") or [])[:20] if s.get("agent") in ids]
        groups.append({"id": gid, "name": _s(g.get("name"), 60) or "Grupo", "icon": _s(g.get("icon"), 8) or "👥",
                       "description": _s(g.get("description"), 2000), "steps": steps,
                       "max_retries": max(0, min(int(g.get("max_retries") or 0), 5))})
    out = {"agents": agents, "groups": groups, "updated": time.time()}
    safeio.write_text(FILE, json.dumps(out, ensure_ascii=False, indent=1))
    return out


def get_agent(aid):
    return next((a for a in load()["agents"] if a["id"] == aid), None)


def verdict_of(text):
    m = None
    for m in VERDICT_RE.finditer(text or ""):
        pass  # vale o ultimo veredito do texto
    return None if not m else ("APROVADO" if m.group(1).upper().startswith("APROVAD") else "REPROVADO")


# ---------------------------------------------------------------- arquivos do subagente (sandbox leve)

def _safe_file(p):
    ext = p.suffix.lower() or (p.name.lower() if p.name.startswith(".") else "")
    if ext and ext not in SAFE_EXT:  # sem extensao pode (Dockerfile, Makefile, LICENSE)
        raise ToolError(f"Extensao nao permitida ({ext}). O subagente edita texto, codigo, "
                        "markdown, json, csv, yaml...")
    if p.exists() and p.stat().st_size > MAX_FILE_BYTES:
        raise ToolError("Arquivo grande demais (limite de 2 MB).")


def _ag_tools(pipe):
    """Ferramentas de arquivo do subagente, presas na pasta liberada do pipe.
    Lista de {"fn", "tool", "run"}: `tool` vai para o motor, `run` executa."""
    root = Path(pipe["workspace"]).resolve()  # sem pasta liberada, quem chama nao oferece estas ferramentas

    def resolve(rel):
        rel = (rel or ".").strip().strip('"').replace("\\", "/")
        p = Path(rel)
        p = (p if p.is_absolute() else root / p).resolve()
        if p != root and root not in p.parents:
            raise ToolError("Acesso negado: caminho fora da pasta do pipe.")
        return p

    def rel_of(p):
        rp = Path(p).resolve()
        if root in rp.parents:
            return rp.relative_to(root).as_posix()
        return rp.name

    def t_list(path=".", max_depth=3):
        base = resolve(path)
        if not base.is_dir():
            raise ToolError("Nao e uma pasta.")
        depth = max(1, min(int(max_depth or 3), 6))
        lines = []
        for row in sorted(base.rglob("*"), key=lambda x: x.as_posix().lower()):
            try:
                r = row.relative_to(base)
            except ValueError:
                continue
            if len(r.parts) > depth:
                continue
            if any(x in SKIP_DIRS for x in r.parts[:-1]):
                continue
            size = row.stat().st_size
            lines.append(f"{r.as_posix()}/" if row.is_dir() else (f"{r.as_posix()} ({size // 1024} KB)" if size >= 1024 else r.as_posix()))
            if len(lines) >= 400:
                lines.append("... (cortado em 400 itens)")
                break
        return "\n".join(lines) or "(pasta vazia)"

    def t_read(path, start_line=None, end_line=None):
        p = resolve(path)
        if not p.is_file():
            raise ToolError("Arquivo nao encontrado.")
        lines = _read_text(p).splitlines()
        a = max(1, int(start_line or 1))
        b = min(len(lines), int(end_line or len(lines)))
        out = "\n".join(f"{i:>5}| {lines[i - 1]}" for i in range(a, b + 1))
        return out[:60_000] or "(arquivo vazio)"

    def t_write(path, content):
        p = resolve(path)
        existed = p.exists()
        _safe_file(p)
        p.parent.mkdir(parents=True, exist_ok=True)
        _write_exact(p, content)
        return f"{'Atualizado' if existed else 'Criado'}: {rel_of(p)} ({content.count(chr(10)) + 1} linhas)"

    def t_edit(path, old_text, new_text, replace_all=False):
        p = resolve(path)
        if not p.is_file():
            raise ToolError("Arquivo nao encontrado.")
        _safe_file(p)
        text = _read_text(p)
        crlf = "\r\n" in text
        if crlf:
            text = text.replace("\r\n", "\n")
            old_text, new_text = old_text.replace("\r\n", "\n"), new_text.replace("\r\n", "\n")
        n = text.count(old_text)
        if n == 0:
            raise ToolError("old_text nao encontrado. Leia o arquivo e copie o trecho exatamente.")
        if n > 1 and not replace_all:
            raise ToolError(f"old_text aparece {n} vezes. Inclua mais contexto ou use replace_all.")
        text = text.replace(old_text, new_text) if replace_all else text.replace(old_text, new_text, 1)
        _write_exact(p, text.replace("\n", "\r\n") if crlf else text)
        return f"Editado: {rel_of(p)} ({n if replace_all else 1} substituicao)"

    def t_search(pattern, path=".", glob="*"):
        base = resolve(path)
        try:
            rx = re.compile(pattern, re.I)
        except re.error as e:
            raise ToolError(f"Expressao regular invalida: {e}")
        hits = []
        for rootdir, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for f in files:
                if not Path(f).match(glob or "*"):
                    continue
                fp = Path(rootdir) / f
                try:
                    if fp.stat().st_size > 2_000_000:
                        continue
                    for i, line in enumerate(_read_text(fp).splitlines(), 1):
                        if rx.search(line):
                            hits.append(f"{rel_of(fp)}:{i}: {line.strip()[:200]}")
                            if len(hits) >= 100:
                                return "\n".join(hits) + "\n... (limite de 100 resultados)"
                except (ToolError, OSError):
                    continue
        return "\n".join(hits) or "Nenhum resultado."

    def _f(name, desc, props, required=()):
        return {"type": "function", "function": {"name": name, "description": desc,
                                                 "parameters": {"type": "object", "properties": props, "required": list(required)}}}

    S, I, B = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
    return [
        {"fn": "ag_list", "tool": _f("ag_list", "Lista arquivos e pastas da pasta do trabalho (arvore).",
                                     {"path": S, "max_depth": I}),
         "run": lambda a: t_list(a.get("path", "."), a.get("max_depth", 3))},
        {"fn": "ag_read", "tool": _f("ag_read", "Le um arquivo de texto com numeros de linha.",
                                     {"path": S, "start_line": I, "end_line": I}, ["path"]),
         "run": lambda a: t_read(a["path"], a.get("start_line"), a.get("end_line"))},
        {"fn": "ag_write", "tool": _f("ag_write", "Cria ou substitui um arquivo inteiro (texto, codigo, markdown, json...).",
                                      {"path": S, "content": S}, ["path", "content"]),
         "run": lambda a: t_write(a["path"], a.get("content", ""))},
        {"fn": "ag_edit", "tool": _f("ag_edit", "Substitui um trecho exato de um arquivo; old_text deve aparecer uma vez.",
                                     {"path": S, "old_text": S, "new_text": S, "replace_all": B}, ["path", "old_text", "new_text"]),
         "run": lambda a: t_edit(a["path"], a["old_text"], a.get("new_text", ""), a.get("replace_all", False))},
        {"fn": "ag_search", "tool": _f("ag_search", "Procura um texto ou expressao regular nos arquivos da pasta do trabalho.",
                                       {"pattern": S, "path": S, "glob": S}, ["pattern"]),
         "run": lambda a: t_search(a["pattern"], a.get("path", "."), a.get("glob", "*"))},
    ]


# ---------------------------------------------------------------- prompts

def _role_text(ag):
    """A funcao do agente, como texto (usada no sistema e no fim da mensagem)."""
    return (ag["instructions"] or "Você é um assistente útil.") + \
        f"\n\nVocê é o agente \"{ag['name']}\". Faça somente a sua função, sem repetir o trabalho dos outros " \
        "agentes. Responda no idioma do usuário."


def _sub_system(h, ag, group, is_val, total_steps, with_handoff):
    rule = h.reply_rule()
    rule = f"\n\n{rule}" if rule else ""
    goal = f" Objetivo do grupo: {group['description']}" if group["description"] else ""
    role = _role_text(ag) + ("" if total_steps > 1 else goal) + (VALIDATOR_SUFFIX if is_val else "")
    if total_steps == 1:  # agente sozinho: a funcao vai no sistema (o comeco fica estavel entre pedidos)
        return role + rule
    base = (f"Você participa do grupo de agentes \"{group['name']}\".{goal} A sua função nesta etapa vem no fim da "
            "mensagem, em \"SUA FUNÇÃO\": siga-a como instrução principal." + rule)
    if with_handoff:
        base += ("\n\nVocê tem as ferramentas `task` (delegar para outro agente do grupo) e `done` (entregar o "
                 "resultado final). Trabalhe com as suas ferramentas e, quando o pedido estiver completo, chame "
                 "`done` com o resultado final pronto.")
    return base


# ---------------------------------------------------------------- execucao de um subagente

def run_agent_step(h, emit, group, agents, steps, i, ag, is_val, eng, task_msg, history, outputs, feedback,
                   retries, sampling, pipe=None, depth=0, delegated=""):
    """Executa uma etapa do pipe no motor `eng` com o laco de ferramentas do Codex (AgentLoop).
    pipe: {"workspace": pasta liberada, "confirm_writes": bool, "auto": confirmacoes ja dadas nesta conversa}.
    delegated: a instrucao de quem delegou (ferramenta `task`).
    Devolve (texto, timings); levanta ConnectionError (ou devolve texto None) se o cliente desconectou."""
    pipe = pipe if pipe is not None else {}
    auto = pipe.setdefault("auto", {})
    if depth > MAX_DEPTH:
        return "Erro: profundidade maxima de delegacao atingida.", None
    model_name = Path(eng.model).stem if eng.model else ""
    if not emit({"group": {"type": "step_start", "index": i, "agent": {k: ag[k] for k in ("id", "name", "icon", "color")},
                           "role": steps[i]["role"], "attempt": retries.get(i, 0) + 1, "model": model_name,
                           "device": eng.device}}):
        return None, None

    # -- ferramentas deste subagente
    tools, file_tools, mcp_map = [], [], {}
    tl = _tools_of(ag)
    if "files" in tl and pipe.get("workspace"):
        file_tools = _ag_tools(pipe)
        tools += [ft["tool"] for ft in file_tools]
    elif "files" in tl:
        emit({"group": {"type": "notice", "level": "error", "text": "⚠ Este agente usa arquivos, mas nenhuma pasta de trabalho está "
                        "escolhida: ele vai responder sem ler nem gravar arquivos."}})
    if ag.get("mcp"):
        mtools, mcp_map = mcp.MANAGER.toolset(ag["mcp"], lambda: emit(None),
                                              lambda name, err: emit({"group": {"type": "notice", "level": "error", "text": f"⚠ {err}"}}))
        tools += mtools
        if not mtools:
            emit({"group": {"type": "notice", "level": "error", "text": "⚠ Nenhuma ferramenta MCP disponível para este agente."}})
    handoff = len(steps) > 1  # em pipes, qualquer etapa pode delegar e entrega com `done`
    if handoff:
        tools += [TASK_TOOL, DONE_TOOL]

    def confirm(name, args):
        if name in mcp_map:
            srv, tool = mcp_map[name]
            return mcp.needs_approval(srv, tool) and not auto.get("mcp:" + srv.cfg["id"])
        return name in ("ag_write", "ag_edit") and bool(pipe.get("confirm_writes")) and not auto.get("files")

    def ask(name, call_id, args):
        """Permitir / Sempre nesta conversa / Negar, na tela."""
        ans = wait_approval(call_id, lambda: emit({"group": {"type": "approval", "id": call_id, "name": name, "args": args}}),
                            lambda: emit(None), AgentRun.PENDING)
        if ans is None:
            raise ConnectionError("cliente desconectou")
        if ans.get("ok") and ans.get("always"):
            auto["mcp:" + mcp_map[name][0].cfg["id"] if name in mcp_map else "files"] = True
        return bool(ans.get("ok"))

    def execute(name, args):
        if name == "task":
            target = next((a for a in agents.values()
                           if a["id"] == args.get("agent") or a["name"].lower() == str(args.get("agent", "")).strip().lower()), None)
            if not target:
                raise ToolError(f"Agente desconhecido: {args.get('agent')}. Escolha um destes: " +
                                ", ".join(a["name"] for a in agents.values()))
            idx = next((j for j, s in enumerate(steps) if s["agent"] == target["id"]), None)
            if idx is None:
                raise ToolError(f"\"{target['name']}\" não está neste grupo.")
            emit({"group": {"type": "notice", "text": f"⤷ Delegando para {target['icon']} {target['name']}..."}})
            sub_val = steps[idx]["role"] == "validator"
            text, _ = run_agent_step(h, emit, group, agents, steps, idx, target, sub_val, eng, task_msg, history,
                                     dict(outputs), {}, {}, sampling, pipe, depth + 1, str(args.get("instruction") or ""))
            emit({"group": {"type": "step_end", "index": idx, "verdict": verdict_of(text) if sub_val else None}})
            return text or "(o agente não devolveu resposta)"
        if name == "done":
            return "Entregue. Encerre agora com o resultado final."
        for ft in file_tools:
            if ft["fn"] == name:
                return ft["run"](args)
        if name in mcp_map:  # ferramentas MCP do subagente (mcp__<servidor>__<ferramenta>)
            srv, tool = mcp_map[name]
            try:
                res = srv.call(tool["name"], args, ping=lambda: emit(None))
            except mcp.MCPError as e:
                if not emit(None):
                    raise ConnectionError("cliente desconectou") from e
                raise ToolError(str(e)) from e
            text, images = mcp.result_text(res, h.save_tool_image)
            return {"text": text, "image": images[0]} if images else text
        raise ToolError(f"Ferramenta desconhecida: {name}")

    # -- mensagens: o comeco (conversa, pedido e trabalho anterior) e igual para todos e a funcao vem no fim,
    # para o motor reaproveitar o cache de um agente para o outro (igual ao de antes, so que com ferramentas).
    system = _sub_system(h, ag, group, is_val, len(steps), handoff)
    task_text, task_parts = h.split_content(task_msg, eng.modalities)
    user = f"Pedido do usuário:\n{task_text}"
    prev = [(steps[j], outputs[j]) for j in range(i) if j in outputs]
    if prev:
        user += "\n\nTrabalho dos agentes anteriores:\n\n" + "\n\n".join(
            f"### {agents[s['agent']]['icon']} {agents[s['agent']]['name']}\n{text}" for s, text in prev)
    if i in feedback:
        old, fb = feedback.pop(i)
        user += (f"\n\nSua resposta anterior foi REPROVADA pelo validador.\n\nSua resposta anterior:\n{old}"
                 f"\n\nFeedback do validador:\n{fb}\n\nRefaça a sua parte corrigindo os problemas apontados.")
    if delegated:
        user += f"\n\nTAREFA DELEGADA A VOCÊ por outro agente do grupo (faça só isto):\n{delegated}"
    if len(steps) > 1:
        user += (f"\n\n---\nSUA FUNÇÃO (responda cumprindo exatamente isto):\n{_role_text(ag)}"
                 + (VALIDATOR_SUFFIX if is_val else ""))
    content = task_parts + [{"type": "text", "text": user}] if task_parts else user
    messages = [{"role": "system", "content": system}] + history + [{"role": "user", "content": content}]
    if ag.get("kb"):
        messages = h.kb_augment(messages, ag["kb"])
    if ag.get("web"):
        messages = h.web_augment(messages)

    sampling = dict(sampling)
    if ag.get("temperature") is not None:
        sampling["temperature"] = ag["temperature"]
    # o laco fala com um handler igual ao do servidor, mas os eventos do passo saem com o prefixo "group"
    # (a interface espera {"group": {...}} no modo Agentes; o AgentLoop emite {"agent": {...}})
    class _H:
        engine_call = h.engine_call
        split_content = h.split_content
        client_gone = staticmethod(getattr(h, "client_gone", lambda: False))
        loading_notifier = getattr(h, "loading_notifier", None)
        reply_rule = h.reply_rule

        def __init__(self):
            self.engine_port = h.engine_port

        def apply_model_sampling(self, payload, rel, temperature=None):
            return h.apply_model_sampling(payload, rel or eng.model, ag.get("temperature"))

        def sse_safe(self, obj):
            if isinstance(obj, dict) and "agent" in obj:
                ev = obj["agent"]
                if ev.get("type") == "text":
                    ev = {**ev, "type": "delta"}  # o nome que a tela espera no modo Agentes (sem isto o texto nao aparecia)
                obj = {"group": ev}
            return h.sse_safe(obj)

    loop = AgentLoop(_H(), None, eng.n_ctx, sampling, system, tools, max_steps=MAX_SUBSTEPS,
                     confirm=confirm, ask=ask, execute=execute, handoff=True)
    text, timings = loop.run(messages)
    return THINK_RE.sub("", text).strip(), timings


def run_group(h, group_id, task_msg, history, sampling, pipe=None):
    """Executa um pipe (ou um subagente sozinho, group_id "agent:<id>").
    h = Handler do servidor (engine_for, engine_call, sse_safe, web_augment, split_content, kb_augment...)."""
    doc = load()
    group = next((g for g in doc["groups"] if g["id"] == group_id), None)
    if not group and group_id.startswith("agent:"):
        ag = next((a for a in doc["agents"] if a["id"] == group_id[6:]), None)
        if ag:
            group = {"id": group_id, "name": ag["name"], "icon": ag["icon"], "description": "", "max_retries": 0,
                     "steps": [{"agent": ag["id"], "role": "agent"}]}
    if not group:
        raise RuntimeError("Grupo não encontrado.")
    agents = {a["id"]: a for a in doc["agents"]}
    steps = [s for s in group["steps"] if s["agent"] in agents]
    if not steps:
        raise RuntimeError("Este grupo não tem agentes. Adicione etapas em Agentes.")

    alive = {"ok": True}

    def emit(obj):
        if alive["ok"]:
            alive["ok"] = h.sse_safe(obj)
        return alive["ok"]

    outputs, feedback, retries = {}, {}, {}
    last_timings, i, n_run, approved = None, 0, 0, None
    while i < len(steps):
        st, ag = steps[i], agents[steps[i]["agent"]]
        is_val = st["role"] == "validator"
        # o acquire fica FORA do with: se falhar (ex.: nenhum modelo carregado), o erro sobe para a rota
        # em vez de ser engolido pelo __exit__ do lease
        lease = h.engine_for(ag.get("model", ""), h.loading_notifier(
            lambda name, idx=i: {"group": {"type": "loading", "index": idx, "model": name}}),
            ag.get("device", "auto") if ag.get("model") else "auto")
        with lease as eng:
            h.engine_port = eng.port
            text, timings = run_agent_step(h, emit, group, agents, steps, i, ag, is_val, eng, task_msg, history,
                                           outputs, feedback, retries, sampling, pipe)
        last_timings = timings or last_timings
        if text is None:  # cliente desconectou
            return last_timings
        outputs[i] = text
        n_run += 1
        verdict = verdict_of(text) if is_val else None
        emit({"group": {"type": "step_end", "index": i, "verdict": verdict}})
        if is_val:
            approved = verdict != "REPROVADO"
            if verdict == "REPROVADO" and i > 0 and retries.get(i - 1, 0) < group["max_retries"]:
                retries[i - 1] = retries.get(i - 1, 0) + 1
                feedback[i - 1] = (outputs.get(i - 1, ""), text)
                emit({"group": {"type": "retry", "index": i - 1, "attempt": retries[i - 1] + 1}})
                i -= 1
                continue
        i += 1
    final = next((outputs[j] for j in range(len(steps) - 1, -1, -1) if j in outputs and steps[j]["role"] != "validator"), "")
    emit({"group": {"type": "done", "final": final, "approved": approved, "steps_run": n_run}})
    return last_timings


# ---------------------------------------------------------------- modelos prontos

def _ag(name, icon, color, instructions, tools=None, web=False, temperature=None):
    return {"id": uuid.uuid4().hex[:10], "name": name, "icon": icon, "color": color, "instructions": instructions,
            "tools": tools or [], "web": web, "temperature": temperature}


def template(kind):
    if kind == "math":
        a = [_ag("Criador de cálculos", "🧮", "#4fc3f7",
                 "Você cria UM problema de matemática claro e bem definido, de acordo com o tema e o nível pedidos pelo "
                 "usuário (se ele não disser, escolha algo de nível médio). Apresente apenas o enunciado, com todos os dados "
                 "necessários. NÃO resolva o problema.", temperature=0.9),
             _ag("Resolvedor", "✏️", "#7c6cf2",
                 "Você resolve o problema criado pelo agente anterior. Mostre o passo a passo de forma clara e organizada, "
                 "com as contas, e termine com a resposta final destacada em negrito.", temperature=0.3),
             _ag("Validador", "✅", "#3ecf8e",
                 "Você confere se o enunciado faz sentido e se a resolução e a resposta final estão corretas. Refaça as "
                 "contas por conta própria, de outro jeito se possível, e aponte exatamente onde estiver qualquer erro.",
                 temperature=0.1)]
        g = {"name": "Matemática", "icon": "🧮", "description": "Cria um cálculo, resolve passo a passo e valida o resultado.",
             "max_retries": 2, "roles": ["agent", "agent", "validator"]}
    elif kind == "writing":
        a = [_ag("Pesquisador", "🔎", "#f2b84b",
                 "Você levanta os fatos, dados e pontos principais sobre o tema pedido pelo usuário, em tópicos curtos e "
                 "objetivos. Não escreva o texto final.", tools=["web"], web=True, temperature=0.3),
             _ag("Redator", "📝", "#7c6cf2",
                 "Você escreve o texto pedido pelo usuário usando os pontos levantados pelo pesquisador: bem estruturado, "
                 "com título, introdução, desenvolvimento e conclusão, em linguagem clara.", temperature=0.7),
             _ag("Revisor", "🧐", "#3ecf8e",
                 "Você revisa o texto do redator: gramática, clareza, coerência e se os fatos batem com a pesquisa. "
                 "Liste os problemas encontrados de forma específica.", temperature=0.2)]
        g = {"name": "Redação", "icon": "📝", "description": "Pesquisa o tema, escreve o texto e revisa.",
             "max_retries": 1, "roles": ["agent", "agent", "validator"]}
    elif kind == "code":
        a = [_ag("Planejador", "🗺️", "#f2b84b",
                 "Você transforma o pedido do usuário em um plano técnico curto: requisitos, estrutura de arquivos/funções "
                 "e passos. Não escreva o código.", temperature=0.4),
             _ag("Programador", "💻", "#7c6cf2",
                 "Você implementa o plano do planejador escrevendo código completo, funcional e comentado. Se houver pasta "
                 "de trabalho, crie e edite os arquivos direto nela; senão, apresente o código em blocos com o nome de "
                 "cada arquivo.", tools=["files"], temperature=0.2),
             _ag("Revisor de código", "🔍", "#3ecf8e",
                 "Você revisa o código do programador (e os arquivos que ele escreveu na pasta) procurando bugs, casos não "
                 "tratados, problemas de segurança e se ele cumpre o pedido. Seja específico sobre o que corrigir.",
                 tools=["files"], temperature=0.1)]
        g = {"name": "Programação", "icon": "💻", "description": "Planeja, programa e revisa o código.",
             "max_retries": 2, "roles": ["agent", "agent", "validator"]}
    else:
        raise ValueError("modelo desconhecido")
    group = {"id": uuid.uuid4().hex[:10], "name": g["name"], "icon": g["icon"], "description": g["description"],
             "max_retries": g["max_retries"], "steps": [{"agent": x["id"], "role": r} for x, r in zip(a, g["roles"])]}
    doc = load()
    doc["agents"] += a
    doc["groups"].append(group)
    return save(doc), group["id"]