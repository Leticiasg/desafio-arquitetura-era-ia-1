# 0007. Modo de execução de cada funcionalidade

- Status: aceita
- Data: 2026-12-06
- Nível: solução

## Contexto

Na v1, as quatro funcionalidades respondiam de forma síncrona: quem pedia ficava com a conexão aberta até o modelo terminar. A borda (o nginx em `localhost:8000`) encerra com `504` uma requisição que passa 30 s sem receber nenhum byte. O diagnóstico mediu duas consequências: o relatório do mês (34 chamadas de cerca de 9,8 s) nunca chega, e a sugestão de resposta deixa o atendente 16 s sem nada na tela.

Os requisitos de experiência, medidos pela borda: F1 completa em até 3 s; F2 mostra o primeiro trecho em até 1,5 s; F3 aceita o pedido do mês em até 1 s e entrega o relatório depois; nenhuma requisição termina em `504`; uma funcionalidade síncrona responde em até 15 s mesmo com o provider travado.

Para cada funcionalidade, a decisão seguiu três perguntas: alguém está esperando agora? Cabe no orçamento de latência? É consumível aos poucos?

## Opções consideradas

Para cada funcionalidade: síncrono (o resultado vem na resposta), streaming (o texto chega aos poucos, por SSE, à medida que o modelo escreve) e assíncrono (a resposta só confirma o pedido, e quem pediu consulta o resultado depois).

Para o assíncrono da F3: processar dentro da própria aplicação, com o estado em memória, ou acrescentar uma fila e um processo separado (worker) ao compose.

## Decisão

### F1, classificação: síncrona

- Alguém está esperando agora? Sim, o cliente, na tela de confirmação da abertura do ticket.
- Cabe no orçamento de latência? Sim. O `large` responde em cerca de 1,1 s, e a saída é curta (categoria e prioridade).
- É consumível aos poucos? Não: são dois valores fixos, inúteis pela metade.

A aplicação limita a espera pelo gateway a 12 s. Se nenhum destino responder, devolve `503` com o motivo, dentro dos 15 s.

### F2, sugestão de resposta: streaming (SSE)

- Alguém está esperando agora? Sim, o atendente, olhando a tela.
- Cabe no orçamento de latência? Não. O texto inteiro leva 16 s no `large`, e o primeiro trecho precisa aparecer em até 1,5 s.
- É consumível aos poucos? Sim: o atendente começa a ler e editar assim que o texto aparece.

A resposta é `200` com `Content-Type: text/event-stream`. Cada trecho vai num evento `data: {"chunk": "..."}`, e o fim, em `event: end` com o `ticket_id`. Se a geração falhar depois de o texto começar, o stream termina com `event: error` e a mensagem `A geração foi interrompida`, porque o status `200` já foi enviado. Se falhar antes do primeiro trecho, a resposta é `503` com o motivo. A aplicação envia o cabeçalho `X-Accel-Buffering: no` para o nginx da borda repassar cada trecho na hora.

### F3, relatório de temas: assíncrona (Asynchronous Request-Reply), dentro da aplicação

- Alguém está esperando agora? Não. Quem pede é um painel interno, e ninguém fica olhando para ele.
- Cabe no orçamento de latência? Não. O mês são 34 lotes de cerca de 9,8 s, uns 5 min, dez vezes os 30 s da borda.
- É consumível aos poucos? Não: um relatório com metade dos lotes dá contagens erradas. E o painel não oferece um endereço para ser avisado (callback), então quem pede precisa consultar.

O pedido responde `202 Accepted` com os cabeçalhos `Location` (a URL de status) e `Retry-After: 5`. A URL de status responde `200` com o estado (`pending`, `running` com o progresso em tickets, ou `failed` com o motivo) e, quando o relatório fica pronto, `303 See Other` apontando para o resultado. Os lotes rodam numa thread da própria aplicação, e o estado fica em memória. Cada lote tem no máximo 50 s; um erro em qualquer lote leva a tarefa a `failed`, nunca a deixa presa em `running`.

Ficou dentro da aplicação, e não numa fila com worker, porque os requisitos não pedem que uma tarefa sobreviva a um reinício da aplicação. Uma fila e um worker seriam dois serviços a mais no compose para um efeito fora do escopo.

### F4, extração de pedido e produto: síncrona

- Alguém está esperando agora? Sim, a automação de troca e devolução, que só segue com os dados.
- Cabe no orçamento de latência? Sim. O `large` responde em cerca de 1,1 s.
- É consumível aos poucos? Não: um JSON pela metade não serve para a automação.

Como na F1, a espera pelo gateway é de no máximo 12 s, e a falha vira `503` com o motivo. Sem nenhum `large`, a F4 falha de propósito ([ADR 0004](0004-resiliencia-e-fallback.md)).

## Consequências

- O contrato de F2 e F3 mudou para quem chama: a F2 passa a ser lida como stream, e a F3 em três passos (pedido, status, resultado). Os testes de caracterização continuam registrando o contrato antigo e, contra a versão atual, falham de propósito nos 3 casos de F2 e F3. O contrato novo é conferido por `tests/contract/`.
- O contrato da aplicação com o gateway ganhou o método `stream` e o erro `GenerationError`, em `ports.py`. As funcionalidades tratam esse erro sem conhecer o SDK.
- As tarefas da F3 se perdem se a aplicação reiniciar, e o estado de tarefas antigas nunca é apagado. Para mais de uma instância da aplicação, ou para muitos pedidos, o estado precisaria ir para um armazenamento compartilhado, com expiração.
- Um relatório em andamento continua consumindo chamadas mesmo que ninguém consulte o resultado.

## Evidência

Medido pela borda em 2026-12-06:

- F1: `200` em 1,23 s. F4: `200` em 1,10 s.
- F2: `200`, `text/event-stream`, primeiro trecho em 0,83 s, texto completo em 18,24 s (613 trechos), terminando em `event: end`.
- F3, agosto inteiro: `202` em 0,01 s; o status passou de `pending` a `running` e deu `303` aos 334,5 s; o resultado veio com `total_tickets` igual a 5000, e o `/admin/calls` registrou 34 chamadas `topics`, todas `200`.
- F3 com os dois providers inteiros em `error_500`: `failed` aos 6,1 s, com o motivo "Os modelos não responderam ao processar o lote 1 de 34".
- F2 com a Anthropic em `midstream_error`: primeiro trecho em 0,85 s, 153 trechos e depois `event: error` com `{"ticket_id": "TK-00002", "message": "A geração foi interrompida"}`.
- F2 com a Anthropic em `timeout`: primeiro trecho em 5,86 s, vindo do `gpt-fake-large`, e o texto completo em 24,95 s, sem `504`.
- F1 com a OpenAI em `timeout`: `200` em 6,22 s. Com os dois providers em `timeout`: `503` com motivo em 12,04 s.
- F4 sem nenhum `large`: `503` em 5,19 s, com `{"detail": "Não foi possível extrair os dados do pedido agora; tente a extração de novo mais tarde"}`.
