## 🎙️ Jarvis: assistente de voz que conversa com você (Jarvis-like)

O assistente de voz por atalho global agora funciona de ponta a ponta, **sem precisar baixar modelo nenhum antes**:

- **Modelo leve automático**: na primeira vez que o atalho for apertado sem um modelo configurado, o app baixa sozinho um **Gemma 3 4B (~2,5 GB)** em segundo plano, mostra o progresso na janelinha e responde a pergunta assim que terminar.
- **Escolha inteligente**: se você já tem modelos leves (4B a 9B) baixados, o assistente usa o melhor deles automaticamente (ignora embeddings, visão e modelos de raciocínio longo). Na lista de modelos, os leves ganham a etiqueta "· leve".
- **Respostas curtas de verdade**: as respostas faladas são cortadas no limite de frases configurável (padrão: 3), então o Jarvis fala direto, sem discorrer.
- **Personalidade sua**: campo novo em Configurações → Assistente de voz para escrever as instruções do assistente ("seja brincalhão", "me chame de chefão"...), somado às regras de voz (português, sem markdown, direto ao ponto).
- A janelinha do Jarvis mostra o progresso do download e refaz a pergunta sozinha quando o modelo termina de baixar.

## Como usar

1. Aperte **Ctrl+Alt+J** (atalho configurável) em qualquer lugar do Windows.
2. Fale a pergunta; aperte o atalho de novo para enviar.
3. Na primeira vez, ele baixa o modelo leve sozinho — depois disso responde em segundos, em segundo plano, e descarrega quando fica ocioso.

## Correções e detalhes

- Configurações → Assistente de voz: novas opções "Tamanho das respostas faladas" e "Instruções do assistente".
- O download automático aparece na barra de tarefas do app (como qualquer download de modelo) e pode ser cancelado por lá.