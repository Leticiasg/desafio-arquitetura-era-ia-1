# 0009. Limitar o gasto com IA por um teto mensal para cada consumidor, com recusa ao passar do teto

- Status: aceita
- Data: 2026-12-06
- Nível: corporativa

## Contexto

Os modelos cobram por token, e o gasto cresce sem que ninguém veja. Na v1, um único pedido do relatório de agosto fez 34 chamadas e gastou cerca de US$ 0,85, quase tudo depois de a borda já ter devolvido `504`: ninguém recebeu o relatório, e a conta chegou do mesmo jeito. Com as chaves dos providers dentro da aplicação, não havia como saber qual sistema gastou quanto, nem como parar um sem parar todos.

A empresa precisa decidir, antes de qualquer configuração, se o gasto com IA tem limite, quem define esse limite e o que acontece quando ele é atingido.

## Opções consideradas

1. Sem teto: acompanhar o gasto pela fatura dos providers e agir depois.
2. Um teto único para a empresa inteira.
3. Um teto mensal para cada consumidor (cada sistema ou equipe que usa IA), definido por quem responde por ele.

Para o que acontece no teto: só avisar, ou recusar as chamadas seguintes.

## Decisão

Opção 3, com recusa.

- Todo consumidor de IA tem um teto de gasto mensal, e o valor é definido pela área que responde por ele.
- Ao passar do teto, as chamadas seguintes daquele consumidor são recusadas até o mês virar ou o teto ser revisto. Um aviso sozinho não impede o caso da v1, em que o gasto acontece sem ninguém olhando.
- O teto é aplicado num ponto que todos os consumidores atravessam, antes de a chamada chegar ao provider. Nenhum consumidor recebe chave de provider.

A opção 1 só mostra o problema depois de pago. A opção 2 deixa um consumidor gastar o teto dos outros e parar todos de uma vez, que é o mesmo acoplamento que a v1 tinha.

## Consequências

- Cada consumidor novo precisa de um responsável pelo teto antes de começar a usar IA.
- Um consumidor que passa do teto para de funcionar nas funcionalidades de IA. Por isso o valor precisa vir de quem conhece o uso dele, e a recusa precisa chegar a quem chamou como um erro claro, e não como falha genérica.
- A forma de aplicar o teto no gateway (chave virtual por consumidor, preços dos modelos, chaves de demonstração) está no [ADR 0005](0005-governanca-de-chaves.md).
- Neste ambiente local, o teto aparece na chave de demonstração `demo-orcamento`. A chave da aplicação ainda não tem teto, porque o valor depende do responsável pelo helpdesk, que não existe neste ambiente.

## Evidência

O roteiro de governança do README mostra a recusa: a chave `demo-orcamento` passa do teto na primeira chamada, a segunda recebe `429` com `"type":"budget_exceeded"`, e o `/admin/calls` do provider não registra a chamada recusada.
