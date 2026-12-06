# 0004. Timeout, novas tentativas e fallback no gateway, com modelo fraco decidido por funcionalidade

- Status: aceita; timeout da F2 e resposta da F4 revistos em 2026-12-06, junto com o [ADR 0007](0007-modo-de-execucao.md)
- Data: 2026-12-06
- Nível: solução

## Contexto

Na v1 valiam os padrões dos SDKs: sem limite de tempo útil e com 2 novas tentativas por erro. Com o provider travado, a aplicação esperou 300 s por chamada e repetiu duas vezes, enquanto a borda já tinha devolvido `504` aos 30 s. Com um provider em erro, as funcionalidades dele paravam.

O provider simulado tem dois modelos grandes (`large`) equivalentes, um em cada provider, com a mesma saída para a mesma entrada, e dois pequenos (`mini`), mais rápidos e mais baratos. Para saber onde o `mini` serve, cada tarefa foi chamada nos dois tamanhos, direto no provider, com tickets reais de `data/tickets.jsonl`, tomando a saída do `large` como referência (medição de 2026-12-06):

| Tarefa | Amostra | Diferenças do `mini` | Tempo médio, large → mini |
|---|---|---|---|
| `classify` (F1) | 300 tickets | nenhuma, nos dois providers | 1,11 s → 0,40 s |
| `suggest` (F2) | 10 tickets | as mesmas frases, em outra ordem e mais curtas: 1.069 caracteres em média, contra 2.423 | 15,96 s → 2,10 s |
| `topics` (F3) | os 34 lotes de agosto | nenhuma, nos 34 lotes | 9,82 s → 2,72 s (um lote) |
| `extract` (F4) | 300 tickets | em 45 dos 184 tickets com pedido, devolve o número da nota fiscal no lugar do número do pedido; não encontra nenhum dos 54 produtos | 1,09 s → 0,39 s |

## Opções consideradas

1. Mecanismos na aplicação, em volta de `gateway_client.py`.
2. Mecanismos no gateway, configurados em `gateway/config.yaml`.

Para o modelo fraco, por funcionalidade: responder com o `mini` quando nenhum `large` responde, ou falhar.

## Decisão

Opção 2: timeout, novas tentativas e fallback ficam no gateway, e a aplicação não repete nada (`max_retries=0`).

Cada capacidade tem esta ordem de destinos: o primário, depois o `large` equivalente no outro provider (fallback técnico), depois o `mini` (modelo fraco), só nas funcionalidades em que ele foi aceito.

Novas tentativas, por destino e por tipo de erro (`retry_policy` do gateway):

| Erro do provider | Chamadas no mesmo destino | Espera antes da segunda |
|---|---|---|
| `500` ou `503` | até 2 | 0,5 s mais até 0,75 s aleatórios |
| `429` | até 2 | o `Retry-After` do provider (2 s no simulador) mais até 0,75 s |
| timeout | 1 | não repete: um provider que travou tende a continuar travado, e o tempo vai para o próximo destino |

Timeout por capacidade, válido para todos os destinos dela. Ele parte do tempo medido no `large` e do limite de 30 s da borda:

| Capacidade | Tempo medido do `large` | Timeout |
|---|---|---|
| `ticket-classification` | 1,1 s | 5 s |
| `order-extraction` | 1,1 s | 5 s |
| `topics-report` | 9,8 s por lote | 20 s |
| `reply-suggestion` | 16 s para o texto inteiro; 0,8 s até o primeiro trecho | 5 s de espera por trecho (`stream_timeout`), porque a F2 é chamada em streaming |

Com esses números, a F1 com o primário travado leva no pior caso 5 s mais uma chamada ao outro `large`, bem abaixo dos 15 s exigidos.

### F1, classificação: aceita o modelo fraco

Quem espera é o cliente, na tela de confirmação. Nas 300 comparações, o `mini` deu a mesma categoria e a mesma prioridade do `large`. Uma classificação igual e mais rápida é melhor que um erro.

### F2, sugestão de resposta: aceita o modelo fraco

Quem usa é o atendente, que lê e edita o texto antes de enviar. O `mini` usa as mesmas frases do `large`, só que mais curtas e em outra ordem. Um rascunho mais curto ainda poupa trabalho; sem ele, o atendente escreve do zero.

### F3, relatório de temas: aceita o modelo fraco

Nos 34 lotes de agosto, o `mini` devolveu os mesmos temas, contagens e exemplos do `large`. O relatório é lido num painel interno, sem ninguém esperando na hora.

### F4, extração de pedido e produto: falha

O resultado vai para uma automação de troca e devolução, sem uma pessoa conferindo. O `mini` erra o número do pedido em 45 de 184 casos, trocando-o pelo da nota fiscal, e o número errado tem o formato válido (`#NNNNNN`), então a validação da aplicação não o barra. Uma troca aberta para o pedido errado custa mais que uma extração que falha e pode ser refeita depois.

## Consequências

- Cada destino recebe no máximo 2 chamadas por pedido. Com os dois `large` em erro, a F1 faz até 5 chamadas ao provider (2 + 2 + 1 no `mini`).
- Sem nenhum `large`, F1, F2 e F3 respondem com a saída do `mini`; F4 responde `503` com o motivo no corpo. A aplicação converte a falha do gateway num erro explícito.
- Na F2, em streaming, o gateway espera no máximo 5 s por um trecho. Com o provider primário travado, o fallback começa aos 5 s, antes de qualquer texto ter sido enviado, e o atendente recebe o texto do outro provider.
- Na F2, depois que o primeiro trecho saiu, o gateway não troca de destino: um erro no meio do texto chega ao atendente como evento `error` ([ADR 0007](0007-modo-de-execucao.md)).
- A F3 faz uma chamada por lote; cada lote passa pelo fallback de forma independente.
- Os nomes dos destinos (`-alt`, `-weak`) e a ordem ficam em `router_settings.fallbacks`, em `gateway/config.yaml`.

## Evidência

Medido pela borda em 2026-12-06, com o `/admin/calls` zerado antes de cada caso:

- OpenAI inteira em `error_500`: F1 respondeu `200` em 3,6 s. No `/admin/calls`: `gpt-fake-large 500`, `gpt-fake-large 500`, `claude-fake-large 200`. A F4 fez o mesmo caminho. Com a Anthropic em `error_500`, F2 e F3 foram para o `gpt-fake-large` depois de duas chamadas `500` ao `claude-fake-large`.
- Os dois `large` em `error_500`: F1 `200` em 5,5 s (`gpt-fake-large` 500 ×2, `claude-fake-large` 500 ×2, `gpt-fake-mini` 200); F2 `200` em 7,2 s, com o `claude-fake-mini`; F3 `200` em 7,1 s, com o `claude-fake-mini`; F4 `500` em 4,7 s, depois de 2 chamadas a cada `large` e nenhuma a um `mini` (depois da revisão, a mesma situação dá `503` com motivo: medido em 5,2 s).
- OpenAI em `timeout`: F1 `200` em 6,2 s, com uma chamada ao `gpt-fake-large` (sem resposta) e uma ao `claude-fake-large`.
- OpenAI em `error_429`: F1 `200` em 6,1 s; as duas chamadas ao `gpt-fake-large` ficaram 2,6 s uma da outra, respeitando o `Retry-After`.

O erro do `mini` na extração aparece com um ticket só (TK-00002, que cita a nota fiscal 530720 e o pedido #605065), direto no provider, com as variáveis do `.env` carregadas (`. ./.env`):

```bash
for m in gpt-fake-large gpt-fake-mini; do curl -s localhost:8090/openai/v1/chat/completions -H "Authorization: Bearer $FAKE_OPENAI_KEY" -H 'content-type: application/json' -d "{\"model\":\"$m\",\"messages\":[{\"role\":\"user\",\"content\":\"TASK: extract\\nTenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065.\"}]}" | grep -o '"content":"[^}]*}'; done
```

O `large` devolve `#605065`, e o `mini`, `#530720`. Os comandos para repetir os casos de fallback estão no README.
