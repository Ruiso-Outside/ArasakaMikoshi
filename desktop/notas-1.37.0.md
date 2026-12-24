## 🔧 Correções: Arasaka Construct e modo Agentes

Versão de manutenção: conserta duas regressões que afetavam a conexão com o **Arasaka Construct** e o **modo Agentes** (subagentes e pipes).

### Arasaka Construct
- **A conexão não cai mais sozinha**: salvar as ferramentas MCP (Configurações → Ferramentas MCP), ou um sync em segundo plano, derrubava o Construct e tudo que dependia dele (Codex com as ferramentas do editor, envio de sprites, status na barra). Agora os servidores embutidos (Construct e módulos da Central) são mantidos no que você salva — eles só saem de cena quando o editor é realmente desinstalado.
- O status do Construct na tela é atualizado na hora: se o editor foi instalado ou aberto depois de a IA local ligar, ele aparece sem precisar reiniciar.

### Modo Agentes (subagentes e pipes)
- **As ferramentas MCP voltaram a funcionar nos subagentes**: antes, qualquer ferramenta MCP num agente terminava em "Ferramenta desconhecida" — agora o laço de ferramentas executa as chamadas MCP de verdade (inclusive quando a ferramenta devolve uma imagem).
- **O passo do subagente voltou a aparecer na tela**: texto, ferramentas, confirmações e erros são mostrados na conversa em vez de sumirem.

## Correções e detalhes

- Servidores MCP que saem do meio de uma execução não derrubam mais o laço de um agente no meio de um pipe.
- Suíte de testes completa em verde (139 testes), incluindo a integração com o Construct e os pipes de agentes.