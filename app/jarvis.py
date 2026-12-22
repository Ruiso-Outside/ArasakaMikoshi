"""Jarvis: assistente de voz que conversa por atalho global em qualquer lugar do Windows.

O usuario aperta o atalho, fala; o Whisper transcreve e o modelo leve (configurado em
Configuracoes > Assistente de voz) responde em voz alta com as vozes do Windows. O modelo
roda em segundo plano num llama-server proprio (EnginePool) e e descarregado quando fica
ocioso. Sem modelo escolhido, o app baixa sozinho um modelo leve (~4B, Q4_K_M) na primeira
vez que o assistente e usado.

Este modulo define as constantes, as mensagens de sistema, a escolha do modelo leve
automatico e o download; as rotas ficam em routes.py e o modelo em segundo plano na
EnginePool (server.py).
"""
import re
from datetime import datetime

JARVIS_DEFAULT_MODEL_KEY = "quick_model"  # sem assistente proprio, usa o modelo da pergunta rapida

# Modelo leve baixado automaticamente na primeira vez que o assistente e usado (~2,5 GB em Q4_K_M).
JARVIS_AUTO_REPO = "bartowski/gemma-3-4b-it-GGUF"
JARVIS_AUTO_PATH = "gemma-3-4b-it-Q4_K_M.gguf"

# regras de voz do assistente (o limite de frases e injetado conforme a configuracao)
JARVIS_INSTRUCTIONS = (
    "Você é o Jarvis, o assistente de voz do Arasaka Mikoshi. A mensagem do usuário chegou por voz "
    "(pode ter erros de transcrição). Responda SEMPRE em português do Brasil, em linguagem natural e "
    "direta, como se estivesse falando ao vivo: sem markdown, sem listas, sem código, sem títulos. "
    "Se a mensagem não fizer sentido, peça para repetir."
)


def jarvis_system(s=None):
    """Mensagem de sistema do assistente: as instrucoes do usuario (se houver) + as regras de voz."""
    import server as S  # noqa: PLC0415
    s = s or S.load_settings()
    extra = str(s.get("jarvis_instructions") or "").strip()
    maxs = int(s.get("jarvis_max_sentences") or 0)
    regras = JARVIS_INSTRUCTIONS
    if 0 < maxs <= 10:
        regras = regras.replace("Responda SEMPRE em português do Brasil,",
                                f"Responda SEMPRE em português do Brasil, no máximo em {maxs} frases curtas,")
    if extra:
        regras = extra + "\n\n" + regras
    return regras


def jarvis_messages(history, question, s=None):
    """Historico do jarvis + a pergunta nova, com a mensagem de sistema (e a regra de idioma do app)."""
    import server as S  # noqa: PLC0415  (importado pelo proprio server; usado so dentro das funcoes)
    msgs = [{"role": "system", "content": jarvis_system(s)}]
    msgs += [m for m in history if m.get("role") in ("user", "assistant") and m.get("content")]
    msgs.append({"role": "user", "content": question})
    return S.with_reply_rule(msgs, s)


def jarvis_greeting(s=None):
    """Saudacao falada quando o assistente e aberto."""
    hora = datetime.now().hour
    parte = "Boa tarde" if 12 <= hora < 18 else "Boa noite" if hora >= 18 else "Bom dia"
    return f"{parte}! Jarvis à escuta. O que você precisa?"


# ---------------------------------------------------------------- modelo leve automatico
LIGHT_MAX_B = 9  # bilhoes de parametros: acima disso o assistente ocuparia a placa inteira em segundo plano
SIZE_RE = re.compile(r"(?:^|[-_.])(\d+(?:\.\d+)?)b(?=[-_.]|$)")


def sentences_done(text):
    """Quantas frases ja terminaram (o ponto seguido de espaco; "3.5" nao conta). O raciocinio do modelo nao e falado."""
    text = re.sub(r"<think>[\s\S]*?(</think>|$)", "", text or "")
    return len(re.findall(r"\w[^\s.!?…]*[.!?…]+[\"')*]*\s", text))


def is_light(rel):
    """O arquivo parece um modelo leve de conversa (indicado para o assistente de voz)?

    Leva o tamanho no nome (4b, 8b, 9b...) e nao e de visao, embedding ou raciocinio longo.
    """
    name = (rel or "").split("/")[-1].lower()
    if not name.endswith(".gguf"):
        return False
    sizes = [float(x) for x in SIZE_RE.findall(name)]
    if not sizes or max(sizes) > LIGHT_MAX_B:
        return False
    if re.search(r"mmproj|embed|vision|vl\b|r1\b|qwq|thinking", name):
        return False
    return True


def light_models(models):
    """Os modelos ja baixados que servem de 'modelo leve' (mais perto de 9B primeiro: melhor qualidade, ainda leve)."""
    out = []
    for m in models or []:
        rel = m.get("path") or m.get("rel") or ""
        if not is_light(rel):
            continue
        out.append((max(float(x) for x in SIZE_RE.findall(rel.split("/")[-1].lower())), rel))
    out.sort(key=lambda x: -x[0])
    return [rel for _, rel in out]


def auto_pick(s, models):
    """Qual modelo usar no assistente: o escolhido, o da pergunta rapida ou o mais leve ja baixado ("" se nada)."""
    chosen = (s.get("jarvis_model") or "").strip()
    if chosen:
        return chosen
    if s.get("quick_model"):
        return s["quick_model"]
    light = light_models(models)
    return light[0] if light else ""  # sem nada baixado: quem chama decide (baixa o JARVIS_AUTO_PATH)


def _download_task():
    """A tarefa de download do modelo leve (rodando ou com erro recente), se houver."""
    import server as S  # noqa: PLC0415
    for task in S.public_tasks():
        if task.get("kind") == "model" and JARVIS_AUTO_REPO in (task.get("label") or ""):
            return task
    return None


def ensure_model(s, models):
    """Garante um modelo leve para o assistente; se nao houver nenhum, inicia o download.

    Devolve (rel, msg): rel vazio quando o download comecou/esta em andamento (o assistente
    mostra o progresso e tenta de novo depois). Nunca levanta excecao de rede.
    """
    import server as S  # noqa: PLC0415
    rel = auto_pick(s, models)
    if rel:
        return rel, ""
    # nada leve baixado: baixa o padrao em segundo plano
    task = _download_task()
    if task and task["status"] == "running":
        return "", ""  # ja esta baixando: o assistente espera sem incomodar
    try:
        t = S.new_task("model", f"{JARVIS_AUTO_REPO} / {JARVIS_AUTO_PATH} (assistente de voz)")
        S.run_task(t, lambda task: S.download_model(task, JARVIS_AUTO_REPO, JARVIS_AUTO_PATH))
        return "", ""
    except Exception as e:  # noqa: BLE001  (rede fora, disco cheio...: o usuario ve a mensagem)
        return "", f"Não consegui baixar o modelo leve automaticamente ({e}). Baixe um modelo de 4B a 9B em Modelos → Hugging Face."