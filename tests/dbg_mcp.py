"""Debug manual: sobe o servidor com o llama falso, registra um MCP falso e roda um pipe.
Mostra o estado do servidor MCP e os eventos do pipe. Uso: python tests/dbg_mcp.py"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

TESTS = Path(__file__).resolve().parent
home = Path(os.environ["TEMP"]) / "mk_dbgZA"
shutil.rmtree(home, ignore_errors=True)
(ws := home / "projeto").mkdir(parents=True)
(ws / "app").mkdir()
(ws / "app" / "readme.txt").write_text("Projeto - versao 1\n", encoding="utf-8")
port = 9556 + int(time.time()) % 400
env = dict(os.environ, LLM_HOME=str(home), LLM_PORT=str(port), PYTHONIOENCODING="utf-8",
           PIPHIN_TRAIN_FAKE="1", ARASAKA_CONSTRUCT_EDITOR=str(home / "sem"), PIPHIN_TOOLS_URL="", FAKE_VRAM_CTX="200000")
env.pop("LLM_PARENT_PID", None)
proc = subprocess.Popen([sys.executable, str(TESTS / "run_server.py")], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
base = f"http://127.0.0.1:{port}"


def call(path, body=None, method=None):
    if method is None:
        method = "GET" if body is None else "POST"
    if path in ("/api/settings", "/api/mcp", "/api/agents") and method == "POST":
        method = "PUT"  # salvamentos usam PUT (igual ao app)
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Origin": base},
                                 method=method)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


out = []
for _ in range(100):
    try:
        call("/api/status")
        break
    except Exception:
        time.sleep(0.2)
call("/api/settings", {"workspaces": [str(ws)], "ctx_size": 8192})
call("/api/load", {"model": "Qwen3-8B-Q4_K_M.gguf"})  # POST
for _ in range(100):
    if call("/api/status")["engine"]["state"] == "ready":
        break
    time.sleep(0.2)
call("/api/mcp", {"servers": [{"id": "fake", "name": "Fake", "command": sys.executable, "args": ["tests/fake_mcp.py"], "auto_approve": True}]})
st = call("/api/mcp")
srv = [s for s in st["servers"] if s["id"] == "fake"][0]
out.append("state: %s | error: %r" % (srv.get("state"), srv.get("error")))
out.append("cmd_line: %r" % (srv.get("command_line"),))
doc = call("/api/agents", {"agents": [{"id": "ag1", "name": "Construtor", "instructions": "x", "mcp": ["fake"]}], "groups": []}, "PUT")
req = urllib.request.Request(base + "/api/group/run", data=json.dumps({"group_id": "agent:ag1", "messages": [{"role": "user", "content": "faça"}]}).encode(),
                             headers={"Content-Type": "application/json", "Origin": base})
with urllib.request.urlopen(req, timeout=60) as r:
    for raw in r:
        line = raw.decode().strip()
        if line.startswith("data:") and line != "data: [DONE]":
            ev = json.loads(line[5:])
            g = ev.get("group") or {}
            if g.get("type") in ("tool_start", "tool_end", "notice", "done"):
                out.append("GROUP %s | %s | %s | %s" % (g.get("type"), g.get("name", ""), str(g.get("result", ""))[:100], str(g.get("text", ""))[:60]))
subprocess.run(["taskkill", "/pid", str(proc.pid), "/T", "/F"], capture_output=True)
time.sleep(0.3)
out.append("SERVER LOG tail: " + proc.stdout.read().decode("utf-8", "replace")[-300:])
(Path(os.environ["TEMP"]) / "mk_dbg_out.txt").write_text("\n".join(out), encoding="utf-8")
print("\n".join(out))