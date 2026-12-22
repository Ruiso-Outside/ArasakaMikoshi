"""Partes do app que o usuario liga e desliga (Configuracoes > O que carregar).

Cada parte tem um interruptor em settings.json (use_<parte>, ligado por padrao). Uma parte desligada nao carrega
modelo, nao abre programa e nao responde: as rotas dela devolvem um aviso (blocked) e a tela esconde os botoes.
O efeito de ligar e desligar fica em server.apply_parts.
"""

PARTS = {  # aviso mostrado quando a parte esta desligada
    "quick": "A pergunta rápida está desligada",
    "jarvis": "O assistente de voz está desligado",
    "codex": "O Codex está desligado",
    "image": "A geração de imagens está desligada",
    "agents": "O modo Agentes está desligado",
    "rag": "O RAG está desligado",
    "mcp": "As ferramentas MCP estão desligadas",
    "sprites": "O setor Sprites está desligado",
    "finetune": "O fine-tuning está desligado",
}
DEFAULTS = {f"use_{k}": True for k in PARTS}

# rotas de POST e PUT de cada parte. Consultas (GET), exclusoes e "descarregar" continuam funcionando.
# /api/agent (Codex ou grupo) e /mcp (Sprites) conferem dentro do proprio metodo.
ROUTES = (
    ("/api/quick/load", "quick"), ("/api/jarvis/load", "jarvis"), ("/api/jarvis/ask", "jarvis"),
    ("/api/image/generate", "image"), ("/api/group/run", "agents"), ("/api/agents/template", "agents"),
    ("/api/kb/", "rag"), ("/api/mcp", "mcp"), ("/api/construct/", "mcp"), ("/api/sprites/", "sprites"),
    ("/api/train/", "finetune"),
)


def on(s, key):
    return bool(s.get(f"use_{key}", True))


def off_text(key):
    return f"{PARTS[key]}. Ligue em Configurações → O que carregar."


def blocked(path, s):
    """Aviso para a tela se a rota for de uma parte desligada; "" se puder seguir."""
    key = next((k for prefix, k in ROUTES if path.startswith(prefix)), "")
    return off_text(key) if key and not on(s, key) else ""
