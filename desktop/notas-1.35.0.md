## 📁 Grupos de conversas (contexto base salvo)

Agora as conversas podem viver dentro de **grupos**: cada grupo guarda um **contexto base** — o aprendizado sobre a engine, as convenções do projeto, as regras do time — e uma base RAG opcional.

- Clique no **📁** na barra lateral (ao lado de "+ Nova") para criar e editar grupos.
- **"＋ Nova conversa aqui"** cria uma conversa já dentro do grupo: ela já começa com o contexto base, sem precisar colar nada em cada conversa nova.
- O contexto é reaplicado em **todo pedido** da conversa e sobrevive quando a conversa antiga é resumida para caber no contexto.
- Na barra lateral, os grupos aparecem como seções recolhíveis (📁 nome + número de conversas), com "Nova conversa aqui" e "✎ Editar". Conversas de um grupo mostram 📁.
- Excluir o grupo **não apaga** as conversas dele (elas só perdem o contexto base).
- Grupos entram no **backup** e são restaurados junto com as conversas.

## Correções

- Os testes não são mais "contaminados" pelos módulos da Arasaka Central e pelo Construct instalados no PC (agora rodam isolados, como no GitHub Actions).
- `DELETE` com corpo vazio respondia cortando a conexão em vez de devolver a resposta.