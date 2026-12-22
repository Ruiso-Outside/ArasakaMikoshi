"""Regressoes corrigidas na 1.37.1: modo Agentes (seguranca, texto, Parar, limite), Jarvis, motor que cai e chat que trava."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
os.environ.setdefault("PIPHIN_TOOLS_URL", "")
import agent  # noqa: E402
import agents  # noqa: E402
import jarvis  # noqa: E402
import mcp  # noqa: E402
import safeio  # noqa: E402
from test_server import FAKE_MCP, ServerTest as _Server  # noqa: E402


def call(name, args, cid="c1"):
    return {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": cid, "function": {"name": name, "arguments": json.dumps(args)}}]}}]}


def say(text):
    return {"choices": [{"delta": {"content": text}}]}


class FakeHandler:
    engine_port = 0

    def __init__(self, script, alive=lambda n: True):
        self.script, self.alive, self.events, self.sent, self.rel = list(script), alive, [], [], None

    def reply_rule(self):
        return ""

    def split_content(self, m, mod=None):
        return m["content"], []

    def apply_model_sampling(self, p, rel, t=None):
        self.rel = rel
        return p

    def save_tool_image(self, data, mime):
        return "img1"

    def sse_safe(self, obj):
        self.events.append(obj)
        return self.alive(len(self.events))

    def engine_call(self, payload, stream):
        self.sent.append(json.loads(json.dumps(payload)))
        ev = self.script.pop(0) if self.script else say("fim")

        class Up:
            lines = [b"data: " + json.dumps(ev).encode() + b"\n", b""]

            def readline(self):
                return self.lines.pop(0) if self.lines else b""

            def close(self):
                pass
        up = Up()
        up.lines = list(Up.lines)
        return up

    def groups(self, kind=None):
        return [e["group"] for e in self.events if e and "group" in e and kind in (None, e["group"]["type"])]


class Engine:
    model, device, modalities, n_ctx, port = "m.gguf", "gpu", {}, 32768, 0


class FakeSrv:
    cfg = {"id": "s", "name": "S"}

    def __init__(self):
        self.calls = []

    def call(self, name, args, **kw):
        self.calls.append(name)
        return {"content": [{"type": "text", "text": "feito"}]}


class AgentSteps(unittest.TestCase):
    TOOL = "mcp__s__apagar"

    def setUp(self):
        self.srv, srv_map = FakeSrv(), {}
        srv_map[self.TOOL] = (self.srv, {"name": "apagar", "annotations": {}})

        class M:
            def toolset(self, *a):
                return [{"type": "function", "function": {"name": AgentSteps.TOOL, "parameters": {}}}], srv_map
        self._manager, mcp.MANAGER = mcp.MANAGER, M()

    def tearDown(self):
        mcp.MANAGER = self._manager

    def run_step(self, h, ags, pipe=None):
        ags = [{"name": "A" + a["id"], "icon": "x", "color": "#fff", "instructions": "r", "web": False, "temperature": None,
                "kb": "", "mcp": [], "tools": [], **a} for a in ags]
        steps = [{"agent": a["id"], "role": "agent"} for a in ags]
        group = {"id": "g", "name": "G", "icon": "x", "description": "", "max_retries": 0}
        return agents.run_agent_step(h, h.sse_safe, group, {a["id"]: a for a in ags}, steps, 0, ags[0], False, Engine,
                                     {"content": "PEDIDO"}, [], {}, {}, {}, {}, pipe)

    def answer(self, **ans):
        """Responde a primeira confirmacao que aparecer, como a tela faz."""
        def run():
            for _ in range(100):
                if agent.AgentRun.PENDING:
                    agent.AgentRun.answer(next(iter(agent.AgentRun.PENDING)), **ans)
                    return
                time.sleep(0.02)
        threading.Thread(target=run, daemon=True).start()

    def test_mcp_asks_before_changing(self):
        self.answer(ok=False)
        h = FakeHandler([call(self.TOOL, {})])
        self.run_step(h, [{"id": "1", "mcp": ["s"]}])
        self.assertEqual(self.srv.calls, [])
        self.assertEqual(len(h.groups("approval")), 1)
        self.assertIn("NEGOU", h.groups("tool_end")[0]["result"])

    def test_mcp_always_allows_the_next_ones(self):
        self.answer(ok=True, always=True)
        h, pipe = FakeHandler([call(self.TOOL, {}), call(self.TOOL, {}, "c2")]), {}
        self.run_step(h, [{"id": "1", "mcp": ["s"]}], pipe)
        self.assertEqual((len(self.srv.calls), len(h.groups("approval"))), (2, 1))
        self.assertTrue(pipe["auto"]["mcp:s"])

    def test_no_file_tools_without_folder(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "fora.txt"
            h = FakeHandler([call("ag_write", {"path": str(out), "content": "x"})])
            self.run_step(h, [{"id": "1", "tools": ["files"]}])
            self.assertFalse(out.exists())
            self.assertEqual(h.sent[0]["tools"], [])
            self.assertIn("pasta de trabalho", h.groups("notice")[0]["text"])

    def test_files_stay_inside_the_folder(self):
        with tempfile.TemporaryDirectory() as d:
            ws = Path(d) / "ws"
            ws.mkdir()
            h = FakeHandler([call("ag_write", {"path": "../fora.txt", "content": "x"}), call("ag_write", {"path": "a.exe", "content": "x"}),
                             call("ag_write", {"path": "sub/ok.md", "content": "x"})])
            self.run_step(h, [{"id": "1", "tools": ["files"]}], {"workspace": str(ws)})
            self.assertEqual([p.relative_to(d).as_posix() for p in Path(d).rglob("*") if p.is_file()], ["ws/sub/ok.md"])

    def test_stops_when_client_leaves(self):
        h = FakeHandler([call(self.TOOL, {})] * 5, alive=lambda n: n < 2)
        with self.assertRaises(ConnectionError):
            self.run_step(h, [{"id": "1", "mcp": ["s"]}], {"auto": {"mcp:s": True}})
        self.assertEqual(self.srv.calls, [])

    def test_text_event_and_model_sampling(self):
        h = FakeHandler([say("<think>hum</think>ola")])
        text, _ = self.run_step(h, [{"id": "1"}])
        self.assertEqual(text, "ola")
        self.assertEqual(len(h.groups("delta")), 1)  # o nome que o agents.js trata
        self.assertEqual(h.rel, "m.gguf")

    def test_task_gets_the_instruction(self):
        h = FakeHandler([call("task", {"agent": "A2", "instruction": "SOME-ISTO"}), say("somei"), say("pronto")])
        text, _ = self.run_step(h, [{"id": "1"}, {"id": "2"}])
        self.assertEqual(text, "pronto")
        self.assertIn("SOME-ISTO", h.sent[1]["messages"][-1]["content"])
        self.assertEqual([g["index"] for g in h.groups("step_end")], [1])  # so o fim da delegacao (o do passo 0 e do run_group)

    def test_step_limit_still_answers(self):
        script = [call(self.TOOL, {}, f"c{i}") for i in range(agents.MAX_SUBSTEPS)] + [say("parcial")]
        h = FakeHandler(script)
        text, _ = self.run_step(h, [{"id": "1", "mcp": ["s"]}], {"auto": {"mcp:s": True}})
        self.assertEqual((text, len(self.srv.calls)), ("parcial", agents.MAX_SUBSTEPS))
        self.assertEqual(h.sent[-1]["tool_choice"], "none")
        self.assertTrue(any("Limite" in g["text"] for g in h.groups("notice")))

    def test_engine_error_is_reported(self):
        with self.assertRaisesRegex(RuntimeError, "acabou a memoria"):
            self.run_step(FakeHandler([{"error": {"message": "acabou a memoria"}}]), [{"id": "1"}])


class Small(unittest.TestCase):
    def test_light_models_have_a_ceiling(self):
        ms = [{"path": p} for p in ("Llama-3.3-70B-Instruct-Q4.gguf", "Qwen3-30B-A3B-Q4.gguf", "gemma-9b-Q4.gguf", "Qwen3-4B-Q4.gguf")]
        self.assertEqual(jarvis.light_models(ms), ["gemma-9b-Q4.gguf", "Qwen3-4B-Q4.gguf"])

    def test_sentences(self):
        self.assertEqual(jarvis.sentences_done("São 3.5 graus agora"), 0)
        self.assertEqual(jarvis.sentences_done("Oi! Tudo bem? Sim."), 2)
        self.assertEqual(jarvis.sentences_done("<think>Um. Dois. </think>Oi. "), 1)

    def test_write_keeps_old_file_on_error(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.json"
            safeio.write_text(f, "antigo")
            with self.assertRaises(UnicodeEncodeError):
                safeio.write_text(f, "novo \ud800")
            self.assertEqual((f.read_text("utf-8"), os.listdir(d)), ("antigo", ["a.json"]))

    def test_command_output_is_bounded(self):
        with tempfile.TemporaryDirectory() as d:
            code = "import sys; print('INICIO'); [sys.stdout.write('x' * 1000000) for _ in range(20)]; print('FIM')"
            (Path(d) / "m.py").write_text(code, "utf-8")
            exe = f'& "{sys.executable}"' if os.name == "nt" else f'"{sys.executable}"'
            full = []
            trim, agent._trim_output = agent._trim_output, lambda t, *a: full.append(t) or t
            try:
                agent.tool_run_command(agent.Workspace(d), f"{exe} m.py")
            finally:
                agent._trim_output = trim
            self.assertLess(len(full[0]), 3 * agent.MAX_CMD_BYTES)
            self.assertTrue(full[0].startswith("INICIO") and full[0].endswith("FIM") and "omitidos" in full[0])


class Server(_Server):
    """So os testes desta classe (os da ServerTest rodam no arquivo dela)."""

    def raw(self, path, body):
        s = socket.create_connection(("127.0.0.1", self.port))
        d = json.dumps(body).encode()
        s.sendall(f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nContent-Type: application/json\r\nContent-Length: {len(d)}\r\n\r\n".encode() + d)
        return s

    def wait_log(self, event, seconds):
        for _ in range(int(seconds * 10)):
            if self.log.exists() and f'"event": "{event}"' in self.log.read_text("utf-8"):
                return True
            time.sleep(0.1)
        return False

    @classmethod
    def setUpClass(cls):
        cls._log = tempfile.TemporaryDirectory()
        cls.log = Path(cls._log.name) / "llama.log"
        os.environ["FAKE_LLAMA_LOG"] = str(cls.log)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        os.environ.pop("FAKE_LLAMA_LOG", None)
        cls._log.cleanup()

    def test_stop_during_prompt_reading(self):
        for path, extra in (("/api/chat", {}), ("/api/group/run", {"group_id": "agent:p1"})):
            self.call("/api/agents", {"agents": [{"id": "p1", "name": "P"}], "groups": []}, "PUT")
            self.log.unlink(missing_ok=True)
            s = self.raw(path, {"messages": [{"role": "user", "content": "prefill lento"}], **extra})
            self.assertTrue(self.wait_log("request", 10), path)
            s.close()
            self.assertTrue(self.wait_log("cancelled", 5), path)  # o motor foi liberado na hora

    def test_engine_crash_is_reported(self):
        for path, extra in (("/api/chat", {}), ("/api/agent", {"chat_id": "queda", "workspace": str(self.ws)})):
            self.call("/api/load", {"model": "Qwen3-8B-Q4_K_M.gguf"})
            self.wait_ready()
            ev = self.sse(path, {"messages": [{"role": "user", "content": "motor cai"}], **extra})
            self.assertIn("parou de responder", json.dumps(ev[-1], ensure_ascii=False) if "error" in ev[-1] else str(ev), path)
            st = self.call("/api/status")["engine"]
            self.assertEqual(st["state"], "error")
            self.assertIn("fechou inesperadamente", st["error"])
        self.call("/api/load", {"model": "Qwen3-8B-Q4_K_M.gguf"})
        self.wait_ready()

    def wait_ready(self):
        for _ in range(100):
            if self.call("/api/status")["engine"]["state"] == "ready":
                return
            time.sleep(0.1)
        self.fail("o motor nao voltou")

    def test_two_loads_leave_one_engine(self):
        ts = [threading.Thread(target=self.call, args=("/api/load", {"model": "Qwen3-8B-Q4_K_M.gguf"})) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.wait_ready()
        if sys.platform == "linux":
            out = subprocess.run(["pgrep", "-fc", f"fake_llama.py.*--port {self.port + 1} "], capture_output=True, text=True).stdout
            self.assertEqual(out.strip(), "1")

    def test_unexpected_error_has_an_answer(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.call("/api/agents", {"agents": ["nao e um objeto"]}, "PUT")
        self.assertEqual(cm.exception.code, 500)
        self.assertIn("Erro interno", json.loads(cm.exception.read())["error"])

    def test_jarvis_is_not_cut_by_token(self):
        self.call("/api/settings", {"jarvis_max_sentences": 2}, "PUT")
        text = self.text_of(self.sse("/api/jarvis/ask", {"text": "oi"}))
        self.assertGreater(len(text.split()), 6)  # o eco nao tem pontos: vem inteiro (parava na 3a palavra)

    def test_group_asks_and_accepts(self):
        self.call("/api/mcp", {"servers": [{"id": "fake", "name": "Fake", "command": FAKE_MCP[0], "args": FAKE_MCP[1:]}]}, "PUT")
        self.call("/api/agents", {"agents": [{"id": "ag1", "name": "C", "mcp": ["fake"]}], "groups": []}, "PUT")
        ev = self.sse("/api/group/run", {"group_id": "agent:ag1", "messages": [{"role": "user", "content": "faça"}]}, self.approve_all("group"))
        self.assertEqual([e["group"]["name"] for e in ev if e.get("group", {}).get("type") == "approval"], ["mcp__fake__set_value"])
        self.assertIn("valor = 42", next(e["group"]["final"] for e in ev if e.get("group", {}).get("type") == "done"))


for _n in [n for n in dir(_Server) if n.startswith("test_")]:
    setattr(Server, _n, None)  # herda so o servidor de testes
del _Server


if __name__ == "__main__":
    unittest.main()
