# Contexto base: IA local

## O que é
App da Piphin Studio para rodar modelos de IA locais no PC (antes chamado Piphin LLM; arquivos e pasta de dados ainda se chamam "LLM Local"). Sem conta, sem telemetria, sem nada saindo do PC (exceto downloads que o usuário pede). Repo: github.com/Ruiso-Outside/ArasakaMikoshi. Roda também como módulo (~1 MB) dentro da Central, usando o Electron do Hub.

## Arquitetura (3 camadas)
1. `desktop/` — Shell Electron (`main.js`): inicia o servidor Python escondido, bandeja, janela principal, "pergunta rápida" (Ctrl+Shift+Espaço), atalhos globais, print/clipboard, atualizações por patch (`app-patch-X.zip` troca só `resources\app` e `resources\server`, sem instalador, por causa do SmartScreen). `desktop/module/backend.js` é o mesmo papel dentro da Central. `desktop/scripts/release.js` publica o Release a partir do PC.
2. `app/` — Servidor Python **sem nenhuma dependência externa** (só stdlib, Python 3.10+), em `127.0.0.1:8765`. O motor llama-server roda na porta 8766 com chave nova a cada execução. A API local para outros programas (compatível com Ollama e OpenAI) fica na porta 11434 (`gateway.py`).
3. `app/web/` — Interface em **vanilla JS, sem framework**: `index.html` (janela principal), `quick.html` (pergunta rápida), `app.js` (tela principal), `common.js` (helpers: `$`, `api()`, `esc`, markdown), `attach.js`, `agents.js`, `features.js`, `mcp.js`, `workspace.js`, `sprites.js`, `studio.js`, `nav.js` (páginas e abas: `go("página/aba")`, `data-go` no HTML), `icons.js` (ícones SVG, `ico("nome")`), `ui.js` (seletor de modelo, menu da conversa, comandos com `/`), `i18n.js` (12 idiomas, função `t()`; em PT-BR devolve a chave original).

## Servidor (app/server.py, ~2.200 linhas)
- `Handler` herda de mixins: `ApiRoutes` (routes.py), `MediaRoutes` (media_routes.py), `ChatRoutes` (chat_routes.py). Rotas exatas ficam nas tabelas `GET_ROUTES`/`POST_ROUTES` no fim de routes.py; prefixos (`/api/chats/`, `/api/train/`) são tratados em `do_GET`/`do_POST`/`do_PUT`/`do_DELETE`.
- Dentro dos mixins, o módulo server é referenciado como `S.<nome>` (ex.: `S.load_settings()`); dentro do próprio server.py, use o nome direto (`save_cgroup`, não `S.save_cgroup`).
- `EngineProcess`: gerencia o llama-server (um por vez, o "principal"). `EnginePool`: modelos extras simultâneos (agentes, pergunta rápida), cada um num llama-server próprio, com escolha GPU/CPU, descarregamento por LRU quando falta memória e reaper de ociosos.
- `DEFAULT_SETTINGS` define tudo que é configurável; segredos em `SECRETS` são mascarados no status (`***`).
- Segurança: `check_host`/`check_origin` bloqueiam DNS rebinding (só aceita 127.0.0.1/localhost). Pasta de dados: `LLM_HOME` (no app real, `%APPDATA%\LLM Local`); conversas em `data/chats/*.json`, grupos de conversas em `data/cgroups/*.json`.

## Módulos principais (app/)
- `agent.py` — Codex: `AgentRun` (loop de tool calling com SSE, confirmações via `PENDING`/`SESSION_AUTO`, cancelamento matando o socket), ferramentas de arquivo/comando com sandbox de pasta liberada, checkpoints para desfazer (`Checkpoint`, `undo_checkpoint`), limite de passos com "Continuar" (`LastRuns`), `compact_history` para tarefas longas.
- `mcp.py` — Cliente MCP (Roblox Studio e outros); descobre e conecta o Arasaka Construct sozinho; servidores embutidos: Central (`PIPHIN_TOOLS_URL`) e Construct.
- `sprites.py` + `pixel.py` — Pixel art sem bibliotecas (PNG puro): geração com Qwen-Image/Z-Image/SDXL via stable-diffusion.cpp, pós-processamento (fundo, paleta, contorno) e o servidor MCP da IA local em `/mcp`.
- `parts.py` — partes que o usuário liga e desliga (Configurações → O que carregar, `use_<parte>`): rotas bloqueadas quando a parte está desligada; `server.apply_parts` aplica na hora, `web/parts.js` e `style.css` escondem os botões (`data-part`), e a bandeja (`/api/tray`) solta janelas e atalhos. Uma função nova que carregue modelo ou abra programa deve entrar aqui.
- `kb.py` — RAG (índice vetorial + embeddings). `train.py`/`train_worker.py` — fine-tuning LoRA/QLoRA. `media.py` — Whisper, geração de imagem, anexos. `strata.py`, `rea.py`, `websearch.py`, `modelsettings.py`, `catalog.py`, `nettls.py` (HTTPS com certificados do sistema), `promptcache.py` (estabiliza o prompt para o motor reaproveitar cache), `accel.py` (opções de desempenho dos motores; só usa as que aparecem no `--help` do motor instalado).
- `chat_routes.py` — `proxy_chat` (chat normal com SSE), `run_agent` (Codex), `run_group` (grupos de agentes), busca na web e RAG injetados no prompt.

## Codex e grupos de agentes (não confundir)
- **Codex** = modo de programação (agent.py). **Grupos** (agents.py, modo Agentes) = etapas com agentes e validador. **Grupos de conversas** (1.35.0, `data/cgroups/`) = pastas de conversas com contexto base salvo que é reinjetado como mensagem de sistema em todo pedido.

## Convenções de código
- Python: comentários e nomes sem acento (ex.: "voce", "nao"); strings de UI e mensagens de erro ao usuário COM acento e em PT-BR. Sem dependências externas — se precisar de algo, escreva à mão (ex.: pixel.py lê PNG sem PIL).
- JS: vanilla, sem build; `const $ = sel => document.querySelector(sel)`; estado global em `S` (app.js); `ls()`/`lsSet()` para localStorage.
- Organização da tela: cada assunto em um lugar só. Barra lateral = Trabalho (Chat, Codex, Imagem, Agentes, Sprites), Recursos (Modelos, Documentos, Conexões, Treino), conversas e Configurações. Tudo sobre modelos (quem usa qual, desempenho, imagem, voz) fica em Modelos; o que liga a IA a algo de fora (MCP, web, API local) fica em Conexões; Configurações tem só preferências. Uma função nova entra na página do assunto, não na da tela que a usa.
- Ajustes salvam sozinhos ao mudar: basta um campo com `name` igual à chave e `form="settingsForm"`, em qualquer página.
- CSS: um arquivo só, `style.css`, todo em variáveis (`--bg`, `--panel`, `--accent`...), letra JetBrains Mono em `vendor/`; visual de terminal limpo: linhas finas, um destaque só (Configurações → Geral), sem brilho, sem degradê e sem emoji na interface (use `ico()`). Na Central, `piphin-theme.css` só aponta as variáveis para as dela.
- Textos da interface passam por `t()`/`trText()` (i18n.js) — novas frases em PT-BR funcionam sem tradução e caem em inglês.

## Testes (rodar antes de publicar)
- `python -m unittest discover -s tests` — integração com llama-server falso (`tests/fake_llama.py`), SD falso e Construct falso; sobe o servidor real via `tests/run_server.py` com `LLM_HOME` temporário. Os testes devem isolar o ambiente (`PIPHIN_TOOLS_URL=""`, `ARASAKA_CONSTRUCT_EDITOR` para um caminho inexistente) para não herdar os módulos da Central instalados no PC.
- `node --test desktop/test/*.test.js` — atualizador.
- `cd desktop && npx electron test/ui-smoke.js` — usa a interface de verdade numa janela escondida.

## Publicar uma versão
1. Aumentar `"version"` em `desktop/package.json` + `npm install --package-lock-only`.
2. Commitar no `main` (o release exige árvore limpa).
3. `cd desktop && npm run dist` (zip portátil + app-patch + patch.json + módulo da Central).
4. `npm run release -- notas.md` (envia main e tag, sobe os arquivos conferindo SHA-256 e publica o Release; usa o login do git ou `GH_TOKEN`).
Nada roda sozinho no GitHub Actions (workflows são só manuais).