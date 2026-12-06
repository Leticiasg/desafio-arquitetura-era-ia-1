# 0005. Uma chave virtual por consumidor, com orçamento e limite de requisições no gateway

- Status: aceita; nível revisto de corporativa para solução em 2026-12-06, quando a política de gasto passou para o [ADR 0009](0009-teto-de-gasto-por-consumidor.md)
- Data: 2026-12-06
- Nível: solução

## Contexto

Os modelos cobram por token, e a v1 mostrou o risco: o relatório do mês gastou cerca de US$ 0,85 num pedido que ninguém recebeu. Com as chaves dos providers na aplicação, não havia como saber quem gastou quanto, nem como parar um consumidor sem parar todos. O [ADR 0009](0009-teto-de-gasto-por-consumidor.md) decidiu que cada consumidor tem um teto de gasto, com recusa ao passar dele. Os requisitos pedem pelo menos uma chave com orçamento e uma com limite de requisições, com a recusa acontecendo antes de a chamada chegar ao provider.

## Opções consideradas

1. Uma chave só, a da aplicação, com orçamento e limite.
2. Uma chave por consumidor do gateway, cada uma com os seus limites.

## Decisão

Opção 2. Quem chama o gateway recebe uma chave virtual própria, e as chaves dos providers ficam só no gateway. As chaves são criadas por `gateway/start.py` na subida, a partir dos valores do `.env` ([ADR 0003](0003-banco-do-gateway.md)):

| Chave (apelido) | Variável no `.env` | Limites | Para quê |
|---|---|---|---|
| `helpdesk-app` | `GATEWAY_APP_KEY` | nenhum | a aplicação |
| `demo-orcamento` | `GATEWAY_BUDGET_KEY` | orçamento de US$ 0,0001 | mostrar a recusa por orçamento |
| `demo-limite` | `GATEWAY_RPM_KEY` | 1 requisição por minuto | mostrar a recusa por limite |

Para o gasto ser contado, o gateway precisa saber o preço de cada modelo. O LiteLLM não conhece os modelos simulados e, sem preço, calcula custo zero e nunca recusa por orçamento. Os preços por token do README do provider estão em cada destino de `gateway/config.yaml` (`input_cost_per_token` e `output_cost_per_token`).

A chave da aplicação fica sem limites porque um orçamento estourado nela para o helpdesk inteiro. Os limites estão em chaves separadas para que a demonstração não derrube a aplicação.

## Consequências

- O gateway recusa com `429` e não chama o provider: `budget_exceeded` quando o gasto da chave passou do orçamento, e um erro de limite de requisições quando a chave já fez as chamadas do minuto.
- O orçamento é conferido antes da chamada, com o gasto das chamadas anteriores. A chamada que estoura o orçamento passa; as seguintes são recusadas.
- Sem volume para o banco, o gasto de cada chave volta a zero a cada `docker compose down`.
- A chave da aplicação sem limites é uma escolha deste ambiente. Pelo [ADR 0009](0009-teto-de-gasto-por-consumidor.md), ela recebe um teto mensal (`max_budget` com `budget_duration`) quando o responsável pelo helpdesk definir o valor.

## Evidência

Em 2026-12-06, direto no gateway (`localhost:4000`):

- `demo-orcamento`: a primeira chamada à `ticket-classification` respondeu `200` e custou US$ 0,0001425; a segunda foi recusada com `429` e `"type": "budget_exceeded"`. O `/admin/calls` foi de 0 para 1 chamada e ficou em 1.
- `demo-limite`: a primeira respondeu `200`; a segunda, no mesmo minuto, foi recusada com `429` e a mensagem de limite de requisições. O `/admin/calls` foi de 1 para 2 e ficou em 2.

Os comandos estão no README, no roteiro de governança.
