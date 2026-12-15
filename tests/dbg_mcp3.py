"""Debug: sobe o servidor, registra o MCP falso, cria um pipe e roda. Uso: python tests/dbg_mcp3.py"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

TESTS = Path(__file__).resolve().parent
home = Path(os.environ["TEMP"]) / "mk_dbgACX"
shutil.rmtree(home, ignore_errors=True)
(ws := home / "projeto").mkdir(parents=True)
port = 9884
env = dict(os.environ, LLM_HOME=str(home), LLM_PORT=str(port), PYTHONIOENCODING="utf-8",
           PIPHIN_TRAIN_FAKE="1", ARASAKA_CONSTRUCT_EDITOR=str(home / "sem"), PIPHIN_TOOLS_URL="", FAKE_VRAM_CTX="200000")
env.pop("LLM_PARENT_PID", None)
proc = subprocess.Popen([sys.executable, "tests/run_server.py"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
base = f"http://127.0.0.1:{port}"
for _ in range(100):
    try:
        with urllib.request.urlopen(base + "/api/status", timeout=5) as r:
            r.read()
        break
    except Exception:
        time.sleep(0.2)


def call(path, body=None, method=None):
    if method is None:
        method = "GET" if body is None else "POST"
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Origin": base}, method=method)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


call("/api/settings", {"workspaces": [str(ws)], "ctx_size": 8192}, "PUT")
call("/api/mcp", {"servers": [{"id": "fake", "name": "Fake", "command": sys.executable, "args": ["tests/fake_mcp.py"], "auto_approve": True}]}, "PUT")
call("/api/load", {"model": "Qwen3-8B-Q4_K_M.gguf"})
s = {}
for n in range(300):
    s = call("/api/status")
    if s["engine"]["state"] == "ready":
        break
    if n == 299:
        print("LOG servidor:", proc.stdout.read().decode("utf-8", "replace")[-1500:])
        print("LOG do motor:", call("/api/status")["engine"].get("notice"), s["engine"])
    time.sleep(0.2)
print("engine:", s["engine"]["state"], "n_ctx:", s["engine"].get("n_ctx"))
st = call("/api/mcp")
srv = [s for s in st["servers"] if s["id"] == "fake"][0]
print("MCP state:", srv.get("state"), "| error:", repr(srv.get("error")))
doc = {"agents": [{"id": "ag1", "name": "Construtor", "icon": "🤖", "color": "#7c6cf2", "instructions": "Use as ferramentas.",
                   "temperature": None, "web": False, "model": "", "device": "auto", "kb": "", "mcp": ["fake"], "tools": []}],
       "groups": [{"id": "g1", "name": "Pipe", "icon": "👥", "color": "#7c6cf2", "context": "", "retries": 0,
                   "steps": [{"agent": "ag1", "validator": False, "retry": 0}]}]}
call("/api/agents", doc, "PUT")
req = urllib.request.Request(base + "/api/group/run", data=json.dumps({"group_id": "g1", "messages": [{"role": "user", "content": "oi"}], "workspace": str(ws)}).encode(),
                             headers={"Content-Type": "application/json", "Origin": base}, method="POST")
with urllib.request.urlopen(req, timeout=60) as r:
    for raw in r:
        line = raw.decode("utf-8", "replace").strip()
        if line.startswith("data: ") and line != "data: [DONE]":
            ev = json.loads(line[6:])
            print("EV", json.dumps(ev, ensure_ascii=False)[:400])
subprocess.run(["taskkill", "/pid", str(proc.pid), "/T", "/F"], capture_output=True)
time.sleep(0.3)
print("LOG:", proc.stdout.read().decode("utf-8", "replace")[-200:])