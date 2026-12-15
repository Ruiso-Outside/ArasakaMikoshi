"""Codex: limite de passos, Continuar, proxima mensagem depois do limite e destravar (cancelar o pedido no motor).

Sobe o servidor de verdade com o llama-server falso (tests/fake_llama.py):
- "tarefa longa": o modelo so termina depois de 7 consultas (list_files), entao bate num limite baixo;
- "prefill lento": o motor demora a ler o prompt (nada chega, nem os cabecalhos) e desiste se a conexao fechar.
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import test_server  # noqa: E402

LOG = Path(tempfile.gettempdir()) / f"fake-llama-{os.getpid()}.jsonl"


class CodexLimitTest(unittest.TestCase):
    call = classmethod(test_server.ServerTest.call.__func__)
    sse = test_server.ServerTest.sse

    @classmethod
    def setUpClass(cls):
        LOG.unlink(missing_ok=True)
        os.environ["FAKE_LLAMA_LOG"] = str(LOG)
        test_server.ServerTest.setUpClass.__func__(cls)
        cls.call("/api/settings", {"agent_max_steps": 3, "agent_confirm_commands": False}, "PUT")

    @classmethod
    def tearDownClass(cls):
        test_server.ServerTest.tearDownClass.__func__(cls)
        os.environ.pop("FAKE_LLAMA_LOG", None)
        LOG.unlink(missing_ok=True)

    # -- auxiliares
    @staticmethod
    def log():
        if not LOG.exists():
            return []
        return [json.loads(x) for x in LOG.read_text("utf-8").splitlines() if x.strip()]

    def agent(self, chat_id, messages, **extra):
        ev = self.sse("/api/agent", {"chat_id": chat_id, "workspace": str(self.ws), "messages": messages, **extra})
        a = [e["agent"] for e in ev if "agent" in e]
        trace = next(x for x in a if x["type"] == "trace")
        errors = [e["error"]["message"] for e in ev if "error" in e]
        text = "".join(x.get("delta", "") for x in a if x["type"] == "text")
        return {"events": a, "trace": trace, "errors": errors, "text": text,
                "tools": [x for x in a if x["type"] == "tool_start"]}

    @staticmethod
    def assert_pairs(test, msgs):
        """Toda chamada de ferramenta tem resultado (o historico e valido para o proximo pedido)."""
        pending = set()
        for m in msgs:
            if m["role"] == "assistant":
                test.assertFalse(pending, "chamada sem resultado antes de nova resposta")
                pending = {tc["id"] for tc in m.get("tool_calls") or []}
            elif m["role"] == "tool":
                pending.discard(m["tool_call_id"])
            else:
                test.assertFalse(pending, "chamada sem resultado antes da mensagem do usuario")
        test.assertFalse(pending)

    # -- testes
    def test_01_limit_then_continue_then_next_message(self):
        chat = "limite1"
        user = {"role": "user", "content": "faça uma tarefa longa"}
        # 1) bate no limite (3 passos): para com aviso, sem erro, e devolve o trabalho feito
        r1 = self.agent(chat, [user])
        self.assertEqual(r1["errors"], [])
        self.assertEqual(len(r1["tools"]), 3)
        self.assertTrue(any(x["type"] == "limit" and x["steps"] == 3 for x in r1["events"]))
        self.assertEqual(r1["trace"]["stopped"], "limit")
        self.assertEqual(r1["trace"]["trace"][-1]["role"], "tool", "parou depois de rodar as ferramentas do passo")
        self.assert_pairs(self, r1["trace"]["trace"])
        msg = {"role": "assistant", "content": r1["text"], "trace": r1["trace"]["trace"], "run_id": r1["trace"]["run_id"]}

        # 2) Continuar: retoma de onde parou, sem nova mensagem; o motor recebe exatamente o que ja tinha + o novo
        before = len(self.log())
        r2 = self.agent(chat, [user, msg], resume=True)
        self.assertEqual(r2["errors"], [])
        self.assertTrue(r2["trace"]["append"])
        reqs = [x for x in self.log()[before:] if x["event"] == "request"]
        first_resume = reqs[0]["messages"]
        last_run = [x for x in self.log()[:before] if x["event"] == "request"][-1]["messages"]
        # o pedido do Continuar comeca com o ultimo pedido da execucao anterior (cache do motor aproveitado)
        self.assertEqual(first_resume[:len(last_run)], last_run)
        self.assertEqual(len(first_resume), len(last_run) + 2, "+ a ultima chamada e o seu resultado")
        self.assertEqual(sum(1 for m in first_resume if m["role"] == "tool"), 3)
        msg = {**msg, "content": msg["content"] + r2["text"], "trace": msg["trace"] + r2["trace"]["trace"],
               "run_id": r2["trace"]["run_id"]}
        self.assertEqual(r2["trace"]["stopped"], "limit")  # 6 de 7 consultas

        # 3) Continuar de novo: termina (7 consultas) com a resposta final
        r3 = self.agent(chat, [user, msg], resume=True)
        self.assertEqual(r3["errors"], [])
        self.assertIsNone(r3["trace"]["stopped"])
        self.assertIn("resultados=<", r3["text"])
        msg = {**msg, "content": msg["content"] + r3["text"], "trace": msg["trace"] + r3["trace"]["trace"],
               "run_id": r3["trace"]["run_id"]}
        self.assertEqual(sum(1 for m in msg["trace"] if m["role"] == "tool"), 7)
        self.assert_pairs(self, msg["trace"])

        # 4) outra mensagem depois: funciona (nao fica travado) e o motor recebe um historico valido
        before = len(self.log())
        r4 = self.agent(chat, [user, msg, {"role": "user", "content": "agora so responda"}])
        self.assertEqual(r4["errors"], [])
        self.assertIn("resultados=<", r4["text"])
        sent = [x for x in self.log()[before:] if x["event"] == "request"][0]["messages"]
        self.assertEqual(sent[-1]["content"], "agora so responda")
        self.assert_pairs(self, sent)

    def test_02_next_message_right_after_limit(self):
        """O caso relatado: bateu no limite e o usuario manda outra mensagem (sem Continuar)."""
        chat = "limite2"
        user = {"role": "user", "content": "faça uma tarefa longa"}
        r1 = self.agent(chat, [user])
        self.assertEqual(r1["trace"]["stopped"], "limit")
        msg = {"role": "assistant", "content": r1["text"], "trace": r1["trace"]["trace"], "run_id": r1["trace"]["run_id"]}
        before = len(self.log())
        r2 = self.agent(chat, [user, msg, {"role": "user", "content": "continue a tarefa longa"}])
        self.assertEqual(r2["errors"], [])
        sent = [x for x in self.log()[before:] if x["event"] == "request"][0]["messages"]
        last_run = [x for x in self.log()[:before] if x["event"] == "request"][-1]["messages"]
        self.assertEqual(sent[:len(last_run)], last_run, "continua do que o motor ja tinha")
        self.assert_pairs(self, sent)
        self.assertEqual(len(r2["tools"]), 3)  # 3 + 3 = 6: ainda trabalhando, bateu no limite de novo
        # sem o estado no servidor (ex.: app reiniciado), o historico salvo pela interface tambem serve
        self.call("/api/agent/reset", {"chat_id": chat})
        r3 = self.agent(chat, [user, msg, {"role": "user", "content": "agora so responda"}])
        self.assertEqual(r3["errors"], [])
        self.assertIn("resultados=<", r3["text"])

    def test_03_stop_during_slow_prefill_cancels_engine_request(self):
        """Parar enquanto o motor le um prompt enorme: antes o pedido continuava ocupando o motor (e os seguintes
        esperavam atras dele); agora a conexao com o motor fecha e ele desiste."""
        body = json.dumps({"chat_id": "lento1", "workspace": str(self.ws),
                           "messages": [{"role": "user", "content": "prefill lento"}]}).encode()
        req = urllib.request.Request(self.base + "/api/agent", data=body,
                                     headers={"Content-Type": "application/json", "Origin": self.base})
        r = urllib.request.urlopen(req, timeout=60)
        time.sleep(1.0)
        r.close()  # o usuario clicou em Parar (a interface fecha a conexao)
        t0 = time.time()
        while time.time() - t0 < 20 and not any(x["event"] == "cancelled" for x in self.log()):
            time.sleep(0.2)
        self.assertTrue(any(x["event"] == "cancelled" for x in self.log()), "o motor nao foi avisado")
        self.assertLess(time.time() - t0, 15)
        # e o proximo pedido funciona na hora
        r2 = self.agent("lento1", [{"role": "user", "content": "oi"}])
        self.assertEqual(r2["errors"], [])

    def test_04_manual_reset_unsticks(self):
        """Destravar: cancela a execucao presa (a conexao da interface continua aberta) e libera o motor."""
        before = len(self.log())
        out = {}

        def run():
            t = time.time()
            out["events"] = self.sse("/api/agent", {"chat_id": "lento2", "workspace": str(self.ws),
                                                    "messages": [{"role": "user", "content": "prefill lento"}]})
            out["took"] = time.time() - t
        th = threading.Thread(target=run)
        th.start()
        time.sleep(1.5)
        res = self.call("/api/agent/reset", {"chat_id": "lento2"})
        self.assertEqual(res["cancelled"], 1)
        th.join(20)
        self.assertFalse(th.is_alive(), "a execucao continuou presa")
        self.assertLess(out["took"], 10)
        t0 = time.time()
        while time.time() - t0 < 5 and not any(x["event"] == "cancelled" for x in self.log()[before:]):
            time.sleep(0.2)
        self.assertTrue(any(x["event"] == "cancelled" for x in self.log()[before:]))
        self.assertEqual(self.call("/api/agent/reset", {"chat_id": "lento2"})["cancelled"], 0)


class TraceUnits(unittest.TestCase):
    def test_close_trace_fills_missing_results(self):
        import agent
        t = [{"role": "assistant", "content": "", "tool_calls": [
            {"id": "a", "type": "function", "function": {"name": "x", "arguments": "{}"}},
            {"id": "b", "type": "function", "function": {"name": "y", "arguments": "{}"}}]},
             {"role": "tool", "tool_call_id": "a", "content": "ok"}]
        out = agent.close_trace(t)
        self.assertEqual([m.get("tool_call_id") for m in out[1:]], ["a", "b"])
        CodexLimitTest.assert_pairs(self, out)
        self.assertEqual(agent.close_trace(out), out)

    def test_max_steps_bounds(self):
        import agent
        self.assertEqual(agent.max_steps_of({}), agent.DEFAULT_MAX_STEPS)
        self.assertEqual(agent.max_steps_of({"agent_max_steps": 500}), 500)
        self.assertEqual(agent.max_steps_of({"agent_max_steps": 10 ** 6}), agent.MAX_STEPS_LIMIT)
        self.assertEqual(agent.max_steps_of({"agent_max_steps": "x"}), agent.DEFAULT_MAX_STEPS)

    def test_long_old_trace_is_compacted(self):
        import agent
        trace = []
        for i in range(100):
            trace += [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "type": "function",
                                                                          "function": {"name": "read_file", "arguments": "{}"}}]},
                      {"role": "tool", "tool_call_id": f"c{i}", "content": "x" * 5000}]
        full = sum(len(m.get("content") or "") for m in trace)
        small = sum(len(m.get("content") or "") for m in agent.compact_history(trace, keep_full=False))
        self.assertLess(small, full / 8)


if __name__ == "__main__":
    unittest.main()
