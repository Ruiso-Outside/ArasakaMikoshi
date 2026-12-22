"""O que carregar: ligar e desligar partes do app, e o que o app carrega sozinho em segundo plano."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path

import test_server
from test_server import ServerTest

APP = Path(__file__).resolve().parent.parent / "app"
QUICK = "gemma-3-4b-it-Q4_K_M.gguf"


class PartsTest(ServerTest):
    """Usa o mesmo servidor de testes; os testes herdados nao rodam de novo aqui."""

    def extras(self):
        return [x["model"] for x in self.call("/api/status")["extras"]]

    def put(self, **kw):
        return self.call("/api/settings", kw, "PUT")

    def wait(self, fn, what, secs=20):
        end = time.time() + secs
        while time.time() < end:
            if fn():
                return
            time.sleep(0.2)
        self.fail("demorou demais: " + what)

    def refused(self, path, body, method=None):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.call(path, body, method)
        self.assertEqual(e.exception.code, 409)
        return json.loads(e.exception.read())["error"]

    def test_01_nothing_loads_alone(self):
        # ha modelos leves baixados e jarvis_keep_loaded vem ligado, mas ninguem escolheu modelo para o assistente
        time.sleep(3.5)
        self.assertEqual(self.extras(), [])

    def test_02_quick_off_unloads_and_refuses(self):
        try:
            self.call("/api/quick/load", {"quick_model": QUICK, "quick_keep_loaded": True})
            self.wait(lambda: self.call("/api/parts")["parts"]["quick"]["now"], "o modelo da pergunta rapida aparecer")
            now = self.call("/api/parts")["parts"]["quick"]["now"][0]
            self.assertEqual((now["kind"], now["gb"]), ("model", 3.0))
            self.wait(lambda: self.call("/api/status")["quick"]["state"] == "ready", "carregar")
            # o assistente de voz usa o mesmo modelo e ainda esta ligado: desligar so a pergunta rapida nao o derruba
            self.put(use_quick=False)
            self.assertEqual(self.extras(), [QUICK])
            self.put(use_jarvis=False)
            self.assertEqual(self.extras(), [])
            self.assertIn("pergunta rápida está desligada", self.refused("/api/quick/load", {}))
            self.assertIn("assistente de voz", self.refused("/api/jarvis/ask", {"text": "oi"}))
            self.put(use_quick=True)  # ligar traz o modelo de volta
            self.wait(lambda: self.extras() == [QUICK], "voltar a carregar")
        finally:
            self.put(use_quick=True, use_jarvis=True, quick_model="")
            self.call("/api/unload", {"extra": "all"})

    def test_03_routes_of_parts_off(self):
        off = {"use_codex": False, "use_agents": False, "use_image": False, "use_rag": False, "use_mcp": False,
               "use_sprites": False, "use_finetune": False}
        srv = {"id": "teste", "name": "Teste", "type": "stdio", "command": test_server.FAKE_MCP[0], "args": test_server.FAKE_MCP[1:], "enabled": True}
        try:
            self.call("/api/mcp", {"servers": [srv]}, "PUT")
            self.call("/api/mcp/test", {"id": "teste"})
            self.assertEqual(self.call("/api/parts")["parts"]["mcp"]["now"], [{"kind": "program", "name": "Teste"}])
            self.put(**off)
            self.wait(lambda: self.call("/api/mcp")["servers"] == [], "fechar os servidores MCP")
            for path, body, method in (("/api/agent", {"workspace": str(self.ws), "messages": []}, None),
                                       ("/api/agent", {"group_id": "x", "messages": []}, None), ("/api/group/run", {}, None),
                                       ("/api/image/generate", {"prompt": "x"}, None), ("/api/kb/create", {"name": "x"}, None),
                                       ("/api/mcp", {"servers": []}, "PUT"), ("/api/sprites/generate", {"prompt": "x"}, None),
                                       ("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, None),
                                       ("/api/train/dataset/create", {"name": "x"}, None)):
                self.assertIn("O que carregar", self.refused(path, body, method), path)
            # o chat continua, mesmo com uma base RAG marcada
            self.assertTrue(self.text_of(self.sse("/api/chat", {"messages": [{"role": "user", "content": "oi"}], "kb": "abc"})))
        finally:
            self.put(**{k: True for k in off})
        # os servidores salvos voltam ao ligar
        self.assertEqual([s["id"] for s in self.call("/api/mcp")["servers"]], ["teste"])

    def test_04_tray_is_small(self):
        tray = self.call("/api/tray")
        self.assertEqual((tray["engine"]["state"], tray["name"]), ("ready", "Qwen3-8B-Q4_K_M"))
        self.assertTrue(tray["settings"]["use_quick"])
        self.assertNotIn("models", tray)
        self.assertNotIn("api_key", tray["settings"])


for _name in [n for n in dir(ServerTest) if n.startswith("test_") and n not in vars(PartsTest)]:
    setattr(PartsTest, _name, None)
del ServerTest  # senao o unittest roda a classe importada de novo neste arquivo


class ReaperTest(unittest.TestCase):
    """O que o usuario descarregou nao volta sozinho, e a opcao de dormir so vai para motores que a conhecem."""

    def run_code(self, code, home):
        env = {**os.environ, "LLM_HOME": home, "PIPHIN_TOOLS_URL": "", "PYTHONIOENCODING": "utf-8"}
        r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(APP)!r})\n" + code], env=env,
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    REAPER = """
import server as s
P = s.POOL
loaded = []
P.load_quick = lambda: loaded.append("quick")
P.load_jarvis = lambda: loaded.append("jarvis")
class Stop(Exception): pass
def once():
    loaded.clear(); n = []
    def sleep(_):
        if n: raise Stop
        n.append(1)
    real, s.time.sleep = s.time.sleep, sleep
    try: P._reaper()
    except Stop: pass
    finally: s.time.sleep = real
    print("+".join(loaded) or "-")
"""

    def test_unloaded_by_user_stays_out(self):
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "models").mkdir()
            (Path(home) / "models" / "leve-4b-q4.gguf").write_bytes(b"x")
            out = self.run_code(self.REAPER + """
once()                                             # so o modelo leve automatico: nada carrega
s.save_settings({"quick_model": "leve-4b-q4.gguf"})
once()                                             # escolhido: mantem
P.release_by_user()
once()                                             # o usuario descarregou: fica fora
P.released.discard("leve-4b-q4.gguf")              # usado de novo (acquire)
once()
s.save_settings({"use_jarvis": False})
once()
s.save_settings({"use_jarvis": True, "quick_keep_loaded": False})
once()                                             # manter carregado so no assistente nao carrega a pergunta rapida
""", home)
            self.assertEqual(out, ["-", "quick+jarvis", "-", "quick+jarvis", "quick", "jarvis"])

    @unittest.skipIf(os.name == "nt", "usa um script de shell como motor")
    def test_sleep_option_only_when_supported(self):
        with tempfile.TemporaryDirectory() as home:
            for name, text in (("novo", "--sleep-idle-seconds SECONDS"), ("antigo", "--port PORT")):
                f = Path(home) / name
                f.write_text(f"#!/bin/sh\necho '{text}'\n")
                f.chmod(f.stat().st_mode | stat.S_IEXEC)
            out = self.run_code("import server as s\n"
                                f"for n in ('novo', 'antigo', 'nenhum'): print(s.engine_supports({home!r} + '/' + n, '--sleep-idle-seconds'))", home)
            self.assertEqual(out, ["True", "False", "False"])


if __name__ == "__main__":
    unittest.main()
