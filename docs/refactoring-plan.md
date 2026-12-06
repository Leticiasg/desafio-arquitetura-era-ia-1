# Plano de refatoração

Este plano leva a aplicação do estado recebido (tag `v1-coupled`) ao estado em que ela chama os modelos de IA só por um gateway (tag `v2-decoupled`), sem mudar nada do que as quatro funcionalidades respondem. Os termos e a medição estão explicados no [README](../README.md), nas seções Diagnóstico da v1 e Métrica.

## Ponto de partida

Na v1, cada funcionalidade chama a OpenAI ou a Anthropic por uma função própria de `llm.py`, e `config.py` guarda chaves, endereços e nomes de modelos dos dois providers. A medição da v1 ([`metrics/results/v1-coupled.csv`](../metrics/results/v1-coupled.csv)) mostra três componentes na zona de dor:

| Componente | Ca | Ce | I | A | D | Por que está ali |
|---|---|---|---|---|---|---|
| config | 6 | 0 | 0,00 | 0,00 | 1,00 | Seis arquivos leem dele as chaves, os endereços e os nomes dos modelos. |
| llm | 4 | 1 | 0,20 | 0,00 | 0,80 | As quatro funcionalidades chamam direto `call_openai` ou `call_anthropic`, sem contrato no meio. |
| schemas | 5 | 0 | 0,00 | 0,00 | 1,00 | Guarda os formatos de entrada e saída das rotas. |

## Aonde queremos chegar

As funcionalidades passam a pedir texto por um contrato, sem saber qual provider ou modelo responde:

- Um contrato (uma classe `Protocol`), com uma operação do tipo "gere o texto desta tarefa para esta capacidade". A capacidade é um nome lógico, como `ticket-classification`, que o gateway traduz para um modelo físico.
- Uma única implementação concreta desse contrato, que fala com o gateway. Só ela conhece o endereço do gateway e a chave da aplicação.
- O `main.py` é o único lugar que cria essa implementação e a entrega às funcionalidades. Isso se chama compor em vez de herdar: a funcionalidade recebe pronto aquilo de que precisa.
- O que hoje está em `config.py` vai para quem usa:
  - o endereço do gateway e a chave, para a implementação que fala com o gateway;
  - o caminho do arquivo de tickets, para `tickets.py`;
  - o tamanho do lote, para `report.py`.
  - Os nomes dos modelos físicos saem da aplicação e vão para a configuração do gateway.

## Componentes-alvo e estratégia

| Componente | Estratégia | O que esperamos na métrica |
|---|---|---|
| llm | Inverter a dependência e aumentar a abstração: as funcionalidades dependem do contrato, e a implementação concreta só é usada pelo `main`. | O contrato fica com A = 1 e I perto de 0, em cima da Main Sequence. A implementação deixa de ser importada pelas funcionalidades, e o Ca dela cai para 1 (só o `main`). |
| config | Reduzir o Ca: cada valor vai para o componente que o usa, e o arquivo deixa de existir. | O componente some. Nenhum arquivo concentra os dados dos providers. |
| classification, suggestion, extraction, report | Receber o contrato em vez de importar `llm` e `config`. | O Ce cai, e os componentes continuam fora da zona de dor (eles nunca estiveram nela). |
| tickets | Por enquanto, nenhuma mudança. | Ao perder o import de `config`, `tickets` pode cair na zona de dor (Ca 1, Ce 0). Vamos medir antes de decidir. |
| schemas | Fica fora dos alvos. É candidato a estável por natureza: são tipos de valor do contrato do helpdesk, que não muda. | Continua na zona de dor. A decisão final vai para o ADR da métrica. |

## Critério de pronto

Para a tag `v2-decoupled`:

1. Os testes de caracterização passam sem nenhuma alteração: `git diff v1-coupled -- tests/characterization/` vazio e `18 passed`.
2. Nenhum nome de modelo físico nem chave de provider aparece em `app/`: `grep -rE "gpt-fake|claude-fake|FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY" app/` vazio.
3. Pela métrica:
   - nenhum componente na zona de dor, a não ser os declarados como estáveis por natureza no ADR da métrica;
   - o código que chama o gateway fica num único componente, que nenhuma funcionalidade importa e que só o `main` importa.
4. Cada passo é aceito só com testes e métrica conferidos de novo depois da mudança, nunca pelo que o agente diz que fez.

## Como a refatoração é entregue ao agente

O código é escrito por um subagente do Claude Code, separado da sessão que conduz o plano. Para cada passo, a sessão principal escreve um brief com o alvo, as regras e o critério de aceite. O subagente devolve o código, e a sessão principal só aceita depois de:

1. rodar os testes de caracterização contra a aplicação no compose;
2. medir com `metrics/coupling.py` e comparar com o esperado neste plano;
3. ler o diff, conferindo que nada fora do alvo mudou (`provider-fake/`, `edge/`, `data/`, `tests/characterization/`).

Se uma dessas conferências falha, o passo volta para o agente com o motivo. Cada rodada fica registrada abaixo.

## Piloto: `llm`

O piloto mexe só no caminho da classificação (F1). O objetivo é testar a estratégia do `llm` antes de aplicá-la às outras três funcionalidades.

### O que foi entregue ao agente

O brief do piloto pediu ao subagente quatro coisas:

1. Um contrato em `ports.py`: uma classe `Protocol` com um método que recebe a capacidade, a tarefa e o conteúdo, e devolve o texto.
2. Uma classe concreta em `llm.py` que cumpre o contrato usando os SDKs atuais.
3. Que a `classify` passe a receber o contrato como parâmetro, sem importar `llm` nem `config`.
4. Que o `main.py` crie a implementação e a entregue à F1.

As regras do brief:

- não mudar nada do comportamento externo;
- não mexer nas outras funcionalidades, em `config.py` nem em nada fora de `app/helpdesk`;
- não adicionar dependências, testes ou commits;
- não acrescentar nem tirar imports só para mudar a métrica.

O brief também avisou que o trabalho seria julgado pelos testes de caracterização e pela métrica.

### O que o agente devolveu

- `ports.py` com o contrato `TextGenerator`, com o método `generate(capability, task, content)`.
- `llm.py` com a classe `SdkTextGenerator`. Ela traduz a capacidade `ticket-classification` para `call_openai(config.CLASSIFICATION_MODEL, ...)` e recusa capacidades desconhecidas com `ValueError`. Ela não herda do contrato: cumpre-o só pela assinatura do método, e `llm.py` não importa `ports`.
- `classification.py` recebendo o contrato e usando `json.loads`, que é o que `llm.parse_json` fazia.
- `main.py` criando uma única instância de `SdkTextGenerator` e passando-a para a F1.

O agente avisou que não rodou os testes, porque o brief proibia usar o Docker.

### Como foi aceito

1. Diff: só `app/helpdesk/` mudou (`ports.py` novo e `llm.py`, `classification.py` e `main.py` alterados). Nada em `provider-fake/`, `edge/`, `data/`, `tests/` nem no `compose.yaml`.
2. Testes de caracterização com o compose reconstruído: `18 passed in 62.26s`. No `/admin/calls`, a classificação continuou chamando `gpt-fake-large` com a tarefa `classify`.
3. Métrica antes (v1) e depois do piloto, com `metrics/coupling.py`:

| Componente | Antes: Ca / Ce / I / A / D | Depois: Ca / Ce / I / A / D |
|---|---|---|
| ports | (não existia) | 1 / 0 / 0,00 / 1,00 / 0,00 |
| classification | 1 / 3 / 0,75 / 0,00 / 0,25 | 1 / 2 / 0,67 / 0,00 / 0,33 |
| llm | 4 / 1 / 0,20 / 0,00 / 0,80 | 4 / 1 / 0,20 / 0,00 / 0,80 |
| config | 6 / 0 / 0,00 / 0,00 / 1,00 | 5 / 0 / 0,00 / 0,00 / 1,00 |
| main | 0 / 5 / 1,00 / 0,00 / 0,00 | 0 / 6 / 1,00 / 0,00 / 0,00 |
| demais (extraction, report, schemas, suggestion, tickets) | sem mudança | sem mudança |

O contrato nasceu em cima da Main Sequence (A = 1, I = 0, D = 0). A classificação passou a depender só dele e de `schemas`. O piloto foi aceito.

## Revisões do plano

### Revisão 1, depois do piloto

1. **Migrar uma funcionalidade por vez não tira o `llm` da zona de dor.** O Ca do `llm` continuou 4: a F1 deixou de importá-lo, mas o `main` passou a importar. O plano esperava ver o Ca cair já no piloto, e isso não acontece. O `llm` só sai da zona de dor quando as quatro funcionalidades usam o contrato e a implementação passa a ser importada só pelo `main`. Com isso, as funções `call_openai` e `call_anthropic` deixam de ter quem as use. Mudança no plano: as outras três funcionalidades migram juntas, no mesmo passo em que a implementação passa a falar com o gateway, e `llm.py` fica só com essa implementação.
2. **A implementação pode cair na zona de dor ao perder o `config`.** Hoje o `llm` importa `config` (Ce 1). Quando `config` deixar de existir e a implementação for importada só pelo `main`, ela ficará com Ca 1 e Ce 0, ou seja, I 0, A 0 e D 1, dentro da zona de dor. O enunciado não permite declarar como "estável por natureza" o componente que chama o gateway. A causa é real, e não só da conta: o único que conhece a implementação é o `main`, e ela não declara em lugar nenhum que cumpre o contrato. Há duas saídas, e a escolha fica para a etapa do gateway, com a medição na mão:
   - a implementação declara o contrato que cumpre (`class ...(TextGenerator)`), o que deixa explícita a direção da dependência (implementação para contrato);
   - a implementação recebe do `main` o endereço do gateway e a chave, em vez de lê-los sozinha.
   Em qualquer dos casos, o motivo precisa estar no código e no ADR da métrica, e não apenas no número.
3. **`tickets` não mudou** (Ca 1, Ce 1, I 0,50). O risco previsto na tabela de alvos continua: ao perder o import de `config`, ele também pode cair na zona de dor. Vai ser medido no mesmo passo.

### Revisão 2, antes da migração

1. **A segunda saída da Revisão 1 não resolvia o problema.** Se o `main` passasse o endereço e a chave para a implementação, ela continuaria sem importar nenhum componente da aplicação (Ce 0), com I 0 e D 1, ainda na zona de dor. Só a primeira saída muda a direção da dependência. Foi a escolhida: `GatewayTextGenerator` herda explicitamente de `TextGenerator`, o que também deixa o verificador de tipos conferir a implementação na definição da classe.
2. **`tickets` ganha um contrato de leitura.** Sem `config`, `tickets` ficaria com Ca 1 e Ce 0, na zona de dor, e `report` continuaria importando direto quem lê o arquivo. Decisão: um segundo contrato em `ports.py`, `TicketSource`, implementado por `tickets.py` e entregue pelo `main` ao `report`, do mesmo jeito que o gerador de texto.

## Migração: as outras três funcionalidades e o gateway

### O que foi entregue ao agente

O brief pediu, num passo só:

1. Trocar `llm.py` por `gateway_client.py`, com a classe `GatewayTextGenerator(TextGenerator)`. Ela usa o SDK da OpenAI apontado para o gateway, lê `GATEWAY_URL` e `GATEWAY_API_KEY` e desliga as novas tentativas do SDK (`max_retries=0`), porque a política de novas tentativas vai ficar no gateway. O nome da capacidade vai no campo `model`.
2. Que as quatro funcionalidades recebam o contrato e usem cada uma a sua capacidade: `ticket-classification`, `reply-suggestion`, `order-extraction` e `topics-report`.
3. O contrato `TicketSource` em `ports.py`, implementado em `tickets.py` e recebido pelo `report`. O tamanho do lote (150) vira constante de `report.py`.
4. Apagar `config.py`, sem nenhum nome de modelo físico nem de chave de provider em `app/`, nem em comentário. O `max_tokens` que a Anthropic exige passa para a configuração do gateway.
5. Que só o `main` crie o gerador e a fonte de tickets.
6. Tirar `anthropic` de `app/requirements.txt`.

As regras foram as do piloto, mais a de não mexer em nada fora de `app/`. O `compose.yaml` e a pasta `gateway/` foram escritos antes, pela sessão principal.

### O que o agente devolveu

- `gateway_client.py` novo; `llm.py` e `config.py` apagados.
- `suggestion.py`, `extraction.py` e `report.py` recebendo o contrato. `extraction` e `report` trocaram `llm.parse_json` por `json.loads`, que era o que a função fazia.
- `tickets.py` com a classe `JsonlTicketSource(TicketSource)` e o caminho do arquivo.
- `main.py` criando `GatewayTextGenerator` e `JsonlTicketSource` uma vez e passando-os às rotas.
- `anthropic` fora de `app/requirements.txt`.

O agente listou as decisões que tomou sozinho (nomes, ordem dos parâmetros de `report.topics`, cliente criado no construtor) e avisou que não rodou os testes, porque o brief proibia o Docker. Também avisou que a F2 e a F3 passam a ler o texto em `choices[0].message.content`, e que o resultado só seria igual se o gateway repassasse o texto da Anthropic sem mudança.

### Como foi aceito

1. Diff: só `app/` mudou, nos arquivos acima.
2. Testes de caracterização com o compose reconstruído e a mesma pasta `tests/` da `v1-coupled`: `18 passed in 63.37s`. O texto da F2 veio igual, campo a campo, o que responde ao aviso do agente.
3. Greps: `grep -rnE "gpt-fake|claude-fake|FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY|sk-fake|sk-ant" app/` não encontra nada. Dentro do container da aplicação, as únicas variáveis do projeto são `GATEWAY_URL` e `GATEWAY_API_KEY`.
4. No `/admin/calls`, as quatro rotas chamadas pela borda chegaram ao modelo certo: `classify` e `extract` no `gpt-fake-large`, `suggest` e `topics` no `claude-fake-large`. Com a OpenAI em `error_500`, a F1 gerou 1 chamada ao provider, contra 3 na v1: o SDK não repete mais por conta própria.
5. Métrica, antes (v1) e depois da migração ([`metrics/results/v2-decoupled.csv`](../metrics/results/v2-decoupled.csv)):

| Componente | v1: Ca / Ce / I / A / D | v2: Ca / Ce / I / A / D |
|---|---|---|
| config | 6 / 0 / 0,00 / 0,00 / 1,00 | (apagado) |
| llm | 4 / 1 / 0,20 / 0,00 / 0,80 | (apagado) |
| gateway_client | (não existia) | 1 / 1 / 0,50 / 0,00 / 0,50 |
| ports | (não existia) | 6 / 0 / 0,00 / 1,00 / 0,00 |
| classification | 1 / 3 / 0,75 / 0,00 / 0,25 | 1 / 2 / 0,67 / 0,00 / 0,33 |
| suggestion | 1 / 3 / 0,75 / 0,00 / 0,25 | 1 / 2 / 0,67 / 0,00 / 0,33 |
| extraction | 1 / 3 / 0,75 / 0,00 / 0,25 | 1 / 2 / 0,67 / 0,00 / 0,33 |
| report | 1 / 4 / 0,80 / 0,00 / 0,20 | 1 / 2 / 0,67 / 0,00 / 0,33 |
| tickets | 1 / 1 / 0,50 / 0,00 / 0,50 | 1 / 1 / 0,50 / 0,00 / 0,50 |
| main | 0 / 5 / 1,00 / 0,00 / 0,00 | 0 / 7 / 1,00 / 0,00 / 0,00 |
| schemas | 5 / 0 / 0,00 / 0,00 / 1,00 | 5 / 0 / 0,00 / 0,00 / 1,00 |

Só `schemas` continua na zona de dor, como o plano previa. O código que chama o gateway ficou num único componente, importado só pelo `main`. `gateway_client` e `tickets` ficaram com I = 0,50, no limite: estão fora da zona de dor porque I não é menor que 0,5. Hoje cada um tem uma dependência de entrada (o `main`) e uma de saída (o contrato que cumpre); se alguém passar a importá-los fora do `main`, eles caem na zona de dor, e a métrica mostra isso na próxima medição.

A migração foi aceita sem nova rodada com o agente.
