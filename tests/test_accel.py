"""Opcoes de desempenho dos motores (accel.py) e o detector de fala do Whisper."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import accel  # noqa: E402
import media  # noqa: E402

NEW = {"--cache-ram", "--ctx-checkpoints", "--moe-cache-fit", "--prio", "--poll"}
MOE = {"general.architecture": "qwen3moe", "qwen3moe.expert_count": 128}


class EngineArgs(unittest.TestCase):
    def test_old_engine_gets_nothing_new(self):
        self.assertEqual(accel.engine_args(set(), {"cpu_gentle": True}, ram=(32000, 20000), moe=True), [])

    def test_prompt_cache_follows_the_ram(self):
        self.assertEqual(accel.prompt_cache_mb(-1, 65536, 50000), 8192, "muita RAM: o padrao do llama-server")
        self.assertEqual(accel.prompt_cache_mb(-1, 16384, 9000), 2048)
        self.assertEqual(accel.prompt_cache_mb(-1, 16384, 3000), 750, "pouca RAM livre agora")
        self.assertEqual(accel.prompt_cache_mb(-1, 65536, 50000, extra=True), 1024)
        self.assertEqual(accel.prompt_cache_mb(0, 65536, 50000), 0)
        self.assertEqual(accel.prompt_cache_mb(None, 0, 0), 8192, "sem a medida da RAM, fica o padrao")

    def test_extra_and_embedding_engines_use_less(self):
        args = accel.engine_args(NEW, {}, ram=(65536, 50000), extra=True)
        self.assertEqual(args, ["--cache-ram", "1024", "--ctx-checkpoints", "8"])
        self.assertEqual(accel.engine_args(NEW, {}, ram=(65536, 50000), extra=True, embed=True, moe=True), ["--cache-ram", "0"])

    def test_moe_cache_only_where_it_helps(self):
        self.assertTrue(accel.use_moe_cache(MOE, "", True, "cuda"))
        self.assertFalse(accel.use_moe_cache({"general.architecture": "llama"}, "on", True, "cuda"), "modelo sem especialistas")
        self.assertFalse(accel.use_moe_cache(MOE, "", True, "cuda", gpus=2))
        self.assertFalse(accel.use_moe_cache(MOE, "", True, "vulkan"))
        self.assertTrue(accel.use_moe_cache(MOE, "on", False, "vulkan"), "ligado a mao no modelo")
        self.assertFalse(accel.use_moe_cache(MOE, "on", True, "cpu"))
        self.assertFalse(accel.use_moe_cache(MOE, "off", True, "cuda"))
        self.assertEqual([accel.moe_choice(20, 40), accel.moe_choice(20, 20.5), accel.moe_choice(20, 0)], ["on", "off", "off"])

    def test_flags_are_read_from_help_and_remembered(self):
        self.assertEqual(accel.parse_flags("-cram, --cache-ram N\n  --poll <0|1> a--b"), {"--cache-ram", "--poll"})
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "llama-server"
            exe.write_text("x")
            out = mock.Mock(stdout=b"--cache-ram N", stderr=b"")
            with mock.patch.object(accel.subprocess, "run", return_value=out) as run:
                self.assertEqual(accel.flags(exe), {"--cache-ram"})
                accel._flags.clear()  # como abrir o app de novo: le do arquivo ao lado do motor
                self.assertEqual(accel.flags(exe), {"--cache-ram"})
                self.assertEqual(run.call_count, 1)
                exe.write_text("motor atualizado")
                accel.flags(exe)
                self.assertEqual(run.call_count, 2)
        with mock.patch.object(accel.subprocess, "run", side_effect=OSError):
            self.assertEqual(accel.flags("/nao/existe"), set())


class Images(unittest.TestCase):
    HAVE = {"--attn-type", "--cache-mode", "--cache-option"}

    def test_flash_attention_option(self):
        self.assertEqual(accel.image_args(set(), ["--diffusion-fa", "--vae-tiling"]), ["--diffusion-fa", "--vae-tiling"])
        self.assertEqual(accel.image_args(self.HAVE, ["--diffusion-fa", "--vae-tiling"]), ["--vae-tiling"])

    def test_step_cache(self):
        self.assertEqual(accel.image_args(self.HAVE, [], steps=8, cache=True), [], "turbo: nada a reaproveitar")
        self.assertEqual(accel.image_args(self.HAVE, [], steps=40), [], "desligado")
        self.assertEqual(accel.image_args(self.HAVE, [], steps=40, cache=True), ["--cache-mode", "easycache"])
        self.assertEqual(accel.image_args(self.HAVE, [], steps=30, dit=False, sampler="euler_a", cache=True),
                         ["--cache-mode", "ucache", "--cache-option", "reset=0"])


class WhisperVad(unittest.TestCase):
    def test_uses_vad_and_falls_back_without_speech(self):
        with tempfile.TemporaryDirectory() as d:
            old = (media.ROOT, media.ENGINE, media.MODELS, media.UPLOADS)
            try:
                media.configure(d, None, None)
                exe = media.ENGINE / "whisper" / ("whisper-cli.exe" if os.name == "nt" else "whisper-cli")
                for f in (exe, media.MODELS / "whisper" / "ggml-base-q8_0.bin", media.MODELS / "whisper" / "vad" / media.WHISPER_VAD[1]):
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text("x")
                self.assertEqual(media.whisper_status()["models"], ["ggml-base-q8_0.bin"], "o detector nao e um modelo de transcricao")
                src = media.UPLOADS / "a.wav"
                src.write_text("x")
                calls, speech = [], {"vad": "ola"}

                def run(cmd, **kw):
                    calls.append("--vad" in cmd)
                    Path(cmd[cmd.index("-of") + 1] + ".txt").write_text(speech["vad"] if "--vad" in cmd else "inteiro", "utf-8")
                    return mock.Mock(returncode=0, stderr=b"")
                with mock.patch.object(media.subprocess, "run", run), mock.patch.object(media, "upload_path", return_value=src), \
                        mock.patch.object(accel, "flags", return_value={"--vad", "--vad-model"}):
                    self.assertEqual((media.transcribe("a"), calls), ("ola", [True]))
                    speech["vad"] = ""
                    self.assertEqual((media.transcribe("a"), calls), ("inteiro", [True, True, False]))
                    with mock.patch.object(accel, "flags", return_value=set()):  # Whisper antigo
                        self.assertEqual((media.transcribe("a"), calls[-1]), ("inteiro", False))
            finally:
                media.ROOT, media.ENGINE, media.MODELS, media.UPLOADS = old


if __name__ == "__main__":
    unittest.main()
