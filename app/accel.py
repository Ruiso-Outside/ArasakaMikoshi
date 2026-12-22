"""Aceleracao dos motores: opcoes novas do llama.cpp e do stable-diffusion.cpp que deixam a IA mais rapida ou mais leve.

O motor e baixado pelo usuario e pode ser antigo, e um argumento desconhecido faz ele fechar. Por isso cada opcao so
e usada se aparecer no `--help` do motor instalado. O que pode mudar o resultado (cache da imagem) vem desligado.
"""
import json
import os
import re
import subprocess
from pathlib import Path

FLAG_RE = re.compile(r"(?<![\w-])--[a-z0-9][a-z0-9-]*")
CACHE_NAME = "mikoshi-flags.json"  # ao lado do motor: evita abrir o programa toda vez so para ler o --help
MAX_PROMPT_CACHE = 8192  # MB; o padrao do llama-server, pesado demais em PCs com pouca RAM
EXTRA_PROMPT_CACHE = 1024  # MB para cada modelo extra (agentes, pergunta rapida, assistente de voz)
MOE_MODES = ("on", "off")
MOE_GAIN = 1.05  # o cache de especialistas so fica ligado se escrever pelo menos 5% mais rapido
IMAGE_CACHE_STEPS = 20  # com poucos passos (modelos turbo) nao ha o que reaproveitar
_flags = {}


def parse_flags(text):
    return set(FLAG_RE.findall(text or ""))


def lib_env(exe):
    """No Linux, as bibliotecas .so ficam ao lado do programa."""
    if os.name == "nt":
        return None
    return {**os.environ, "LD_LIBRARY_PATH": os.pathsep.join(filter(None, [str(Path(exe).parent), os.environ.get("LD_LIBRARY_PATH", "")]))}


def flags(exe):
    """Opcoes que o motor instalado aceita (conjunto vazio se ele nao abrir: ai nada novo e usado)."""
    exe = str(exe)
    try:
        st = os.stat(exe)
        stamp = [st.st_size, st.st_mtime_ns]
    except OSError:
        stamp = [0, 0]
    key = (exe, *stamp)
    if key in _flags:
        return _flags[key]
    store = Path(exe).with_name(CACHE_NAME)
    try:
        doc = json.loads(store.read_text("utf-8"))
        if doc.get("exe") == Path(exe).name and doc.get("stamp") == stamp and stamp[0]:
            _flags[key] = set(doc["flags"])
            return _flags[key]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    try:
        r = subprocess.run([exe, "--help"], capture_output=True, timeout=20, stdin=subprocess.DEVNULL, env=lib_env(exe),
                           cwd=str(Path(exe).parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        found = parse_flags((r.stdout + r.stderr).decode("utf-8", "replace"))
    except (OSError, subprocess.SubprocessError):
        return set()  # nao guarda: pode ser passageiro (antivirus, disco ocupado)
    _flags[key] = found
    if stamp[0] and found:
        try:
            store.write_text(json.dumps({"exe": Path(exe).name, "stamp": stamp, "flags": sorted(found)}), "utf-8")
        except OSError:
            pass
    return found


def prompt_cache_mb(setting, ram_total, ram_avail, extra=False):
    """RAM (MB) para as conversas ja lidas. setting: -1 = automatico, 0 = desligado, ou o valor em MB."""
    setting = int(setting if setting is not None else -1)
    if setting >= 0:
        size = setting
    elif not ram_total:
        size = MAX_PROMPT_CACHE
    else:  # um oitavo da RAM, sem passar de um quarto do que esta livre agora
        size = max(256, min(MAX_PROMPT_CACHE, ram_total // 8, ram_avail // 4))
    return min(size, EXTRA_PROMPT_CACHE) if extra else size


def is_moe(meta):
    """Modelo com especialistas (MoE), pelo cabecalho do GGUF."""
    n = meta.get(f"{meta.get('general.architecture', '')}.expert_count")
    return isinstance(n, int) and n > 1


def use_moe_cache(meta, mode, enabled, backend, gpus=1):
    """Cache de especialistas na placa. mode: ajuste do modelo ("on" | "off" | "" = automatico).
    No automatico, so CUDA com uma placa: com duas houve relatos de ficar mais lento."""
    if not is_moe(meta) or backend == "cpu" or mode == "off":
        return False
    return True if mode == "on" else bool(enabled) and backend == "cuda" and gpus <= 1


def engine_args(have, s, *, ram=(0, 0), moe=False, extra=False, embed=False):
    """Argumentos do llama-server. have: opcoes aceitas pelo motor; s: configuracoes."""
    args = []
    if "--cache-ram" in have:
        mb = 0 if embed else prompt_cache_mb(s.get("prompt_cache_mb"), *ram, extra=extra)
        args += ["--cache-ram", str(mb)]
    if extra and not embed and "--ctx-checkpoints" in have:
        args += ["--ctx-checkpoints", "8"]  # copias do contexto na RAM: o padrao (32) e demais para um modelo de apoio
    if moe and not embed and "--moe-cache-fit" in have:
        args.append("--moe-cache-fit")  # o motor mede a memoria; se o modelo couber inteiro na placa, nao muda nada
    if s.get("cpu_gentle"):
        if "--prio" in have:
            args += ["--prio", "-1"]
        if "--poll" in have:
            args += ["--poll", "0"]
    return args


def moe_choice(off, on):
    """Ajuste do modelo depois de medir a escrita (tok/s) sem e com o cache de especialistas."""
    return "on" if off and on and on >= off * MOE_GAIN else "off"


def image_args(have, base, *, steps=0, dit=True, sampler="", cache=False):
    """Argumentos do sd-cli: troca opcoes antigas pelas novas e, se pedido, reaproveita calculos entre os passos."""
    args = list(base)
    if "--attn-type" in have:
        # o --diffusion-fa antigo agora desliga a atencao rapida fora do modelo de difusao; o automatico liga em tudo
        args = [a for a in args if a != "--diffusion-fa"]
    if cache and steps >= IMAGE_CACHE_STEPS and "--cache-mode" in have:
        args += ["--cache-mode", "easycache" if dit else "ucache"]
        if not dit and sampler == "euler_a" and "--cache-option" in have:
            args += ["--cache-option", "reset=0"]  # recomendado pelo projeto para o euler_a
    return args
