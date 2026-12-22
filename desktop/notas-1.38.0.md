## ✨ Interface nova, escolha do que carregar e muitas correções

### Interface nova
- **Tela inicial** com a caixa de mensagem no centro: anexo, pasta, base e Web ficam dentro dela.
- **Modelo no topo:** um botão mostra o modelo e abre a lista; clicar em um já carrega (**Ctrl+M**).
- **Conversas:** o botão **⋯** fixa no alto, renomeia, move para um grupo ou exclui.
- **Etapas do Codex e dos agentes** ficam numa linha só, que abre ao clicar. Pedidos de confirmação continuam sempre visíveis.
- **Comandos com `/`**, **↑** para repetir o último pedido e lista de atalhos em **Ctrl+/**.
- Visual mais limpo: superfícies neutras e ícones de linha.

### O que carregar (Configurações → O que carregar)
- Interruptores para Pergunta rápida, Assistente de voz, Codex, Agentes, Imagem, RAG, MCP, Sprites, Fine-tuning e API local. Desligar vale na hora, libera a memória e não apaga nada. Tudo vem ligado.
- O assistente de voz não carrega mais um modelo sozinho ao abrir o app: só no primeiro uso.
- Descarregar um modelo mantido funciona de verdade; antes ele voltava em 30 segundos.
- Com a janela fechada, o app consulta bem menos o servidor e a placa de vídeo.
- Opção para tirar o modelo principal da memória quando ficar parado (desligada por padrão).

### Desempenho
- **Modelos MoE maiores que a placa** podem usar o cache de especialistas; o **Otimizar** mede com e sem.
- A memória para conversas já lidas acompanha a RAM do PC.
- Opções novas: prioridade baixa de CPU, detector de fala no Whisper e reaproveitamento de passos na geração de imagens (esta muda um pouco a imagem e vem desligada).
- Cada opção só é usada se o motor instalado tiver suporte.

## Correções

- **Chats travados:** Parar libera o motor na hora, e uma queda do motor aparece como erro em vez de resposta cortada.
- **Crashes:** duas cargas de modelo ao mesmo tempo não deixam mais um motor perdido ocupando a placa; falhas ao iniciar o Python ou gravar o log não derrubam o app.
- **Conversas e configurações** são gravadas de forma segura, e a pergunta é salva antes da resposta.
- **Agentes:** ferramentas MCP que alteram algo voltam a pedir permissão, sem pasta escolhida o agente não mexe em arquivos, e Parar interrompe as ferramentas.
- **Jarvis:** a resposta não é mais cortada depois de poucas palavras, a voz lê tudo e o atalho funciona na primeira vez.
- **Grupos:** as conversas voltam a aparecer dentro do grupo. **Pipes:** o "+ Novo" funciona.
- **Esc** numa janela aberta não interrompe mais a resposta, e a tela não pula para o fim enquanto você lê.
