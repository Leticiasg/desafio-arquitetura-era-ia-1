# 0002. Pedir texto por capacidade lógica, e não por modelo

- Status: aceita
- Data: 2026-12-05
- Nível: software

## Contexto

Na v1, cada funcionalidade escolhia o provider (`call_openai` ou `call_anthropic`) e o modelo (`config.CLASSIFICATION_MODEL` e semelhantes). Para mudar o modelo de uma funcionalidade era preciso mudar código, e para mudar o provider, também a função chamada.

## Opções consideradas

1. A aplicação manda o nome do modelo físico (`gpt-fake-large`) ao gateway.
2. A aplicação manda um nome por provider (`openai-large`), e o gateway só traduz o nome.
3. A aplicação manda o nome do que precisa, uma capacidade por funcionalidade, e o gateway decide o resto.

## Decisão

Opção 3. A aplicação conhece quatro capacidades, uma por funcionalidade, que vão no campo `model` da chamada:

| Capacidade | Funcionalidade |
|---|---|
| `ticket-classification` | F1, classificar o ticket |
| `reply-suggestion` | F2, sugerir resposta |
| `topics-report` | F3, relatório de temas |
| `order-extraction` | F4, extrair pedido e produto |

Em `gateway/config.yaml`, cada capacidade tem até três destinos, cada um com um nome próprio: o primário (o nome da capacidade), o fallback técnico (`<capacidade>-alt`) e o modelo fraco (`<capacidade>-weak`), quando o [ADR 0004](0004-resiliencia-e-fallback.md) o aceita. Cada destino aponta para um modelo físico.

Uma capacidade por funcionalidade, mesmo quando duas usam o mesmo modelo (F1 e F4 usam `gpt-fake-large`), porque a escolha de modelo, o timeout e o modelo fraco são diferentes para cada uma: F4 não aceita o `mini`, F1 aceita.

Na aplicação, o contrato `TextGenerator` (em `ports.py`) recebe a capacidade, e só `gateway_client.py` sabe que ela vira o campo `model` de uma chamada ao gateway.

## Consequências

- Trocar o modelo de uma funcionalidade é mudar uma linha `model:` em `gateway/config.yaml` e reiniciar só o gateway. A aplicação não muda nem reinicia.
- Os nomes `-alt` e `-weak` também são aceitos pelo gateway se alguém os pedir direto. A aplicação nunca os pede.
- Uma funcionalidade nova pede uma capacidade nova nos dois lados: na aplicação e no gateway.

## Evidência

Troca do primário da F1 para o `mini`, feita em 2026-12-06: mudar `model: openai/gpt-fake-large` para `openai/gpt-fake-mini` no destino `ticket-classification` e rodar `docker compose restart gateway`. O gateway ficou saudável cerca de 10 s depois. A chamada seguinte da F1 pela borda apareceu no `/admin/calls` como `openai gpt-fake-mini classify 200`, e o container da aplicação continuou o mesmo, com a mesma hora de início. A troca foi desfeita do mesmo jeito.
