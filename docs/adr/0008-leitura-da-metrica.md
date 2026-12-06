# 0008. Ler a métrica de acoplamento e declarar `schemas` como estável por natureza

- Status: aceita
- Data: 2026-12-06
- Nível: software

## Contexto

A métrica de acoplamento ([`metrics/coupling.py`](../../metrics/coupling.py)) mede cada arquivo de `app/helpdesk/`:

- quantos arquivos ele importa (Ce);
- quantos o importam (Ca);
- a instabilidade, I = Ce / (Ce + Ca);
- a abstração A, a fração das suas classes que herdam direto de `Protocol` ou `ABC`;
- a distância até a reta A + I = 1, D = |A + I − 1|.

Um arquivo está na zona de dor quando é concreto (A < 0,5), muito usado (I < 0,5) e longe da reta (D ≥ 0,5): mudar nele mexe em quem depende dele.

A régua é a mesma nas três medições, e o script foi o mesmo para as três. Ele usa só a biblioteca padrão do Python, conta todos os imports internos, inclusive os de dentro de funções, e arredonda com o meio para cima.

## Opções consideradas

Para os arquivos que continuam na zona de dor na versão final:

1. Mudar o código até nenhum arquivo ficar na zona de dor.
2. Declarar como estável por natureza o arquivo que é concreto e muito usado porque não muda, com a justificativa.

## Decisão

### O que os três gráficos mostram

- **v1-coupled** ([CSV](../../metrics/results/v1-coupled.csv), [gráfico](../../metrics/results/v1-coupled.svg)): três arquivos na zona de dor.
  - `config` (Ca 6, D 1,00) concentrava as chaves, os endereços e os nomes dos modelos, e seis arquivos dependiam dele.
  - `llm` (Ca 4, D 0,80) era chamado direto pelas quatro funcionalidades, sem contrato no meio.
  - `schemas` (Ca 5, D 1,00) guarda os formatos de entrada e saída.
  Nenhum arquivo tinha contrato: todos os pontos ficam em A = 0.
- **v2-decoupled** ([CSV](../../metrics/results/v2-decoupled.csv), [gráfico](../../metrics/results/v2-decoupled.svg)): `config` e `llm` saíram do gráfico, porque deixaram de existir.
  - O contrato `ports` entrou em cima da reta (A 1,00, D 0,00).
  - As funcionalidades passaram a importar só `ports` e `schemas` (Ce 2).
  - `gateway_client`, o único que chama o gateway, ficou com Ca 1 (só o `main`) e Ce 1 (o contrato que cumpre), I 0,50.
  - Só `schemas` ficou na zona de dor.
- **main** ([CSV](../../metrics/results/main.csv), [gráfico](../../metrics/results/main.svg)): as dependências são as mesmas da v2.
  - `ports` desceu para A 0,67 e D 0,33, porque ganhou `GenerationError`, a exceção que faz parte do contrato com o gateway.
  - Os modos novos (streaming e tarefas da F3) ficaram dentro dos arquivos que já existiam, sem dependências novas.
  - Só `schemas` continua na zona de dor.

O caminho de cada componente, com os números de antes e depois do piloto e da migração, está no [plano de refatoração](../refactoring-plan.md).

### Exceção declarada: `schemas`

Opção 2, só para `schemas`. Ele tem apenas classes de valor do Pydantic: o formato do ticket, da classificação, dos dados do pedido, do período e do relatório. É o contrato do helpdesk com quem o chama, fixo nas rotas e nos campos. Na história do projeto, a única mudança nele foi a remoção de um formato que ficou sem uso (`ReplySuggestion`, quando a F2 passou a responder em stream). É usado por cinco arquivos justamente porque é o vocabulário comum deles.

Pôr um `Protocol` na frente desses formatos só mudaria o número: as funcionalidades continuariam dependendo dos mesmos campos.

Nenhum outro arquivo é exceção. `gateway_client` e as funcionalidades estão fora da zona de dor sem precisar de exceção.

## Consequências

- `gateway_client` e `tickets` ficam com I 0,50, no limite. Basta um arquivo além do `main` importar um deles para ele entrar na zona de dor. A regra que os mantém fora é a do código: só o `main` cria e entrega as implementações.
- Uma mudança no formato de entrada ou saída de uma rota mexe em `schemas` e nas funcionalidades que usam esse formato. É o custo esperado de mudar o contrato do helpdesk.
- A métrica não mede o que está fora de `app/helpdesk/`. O acoplamento ao provider agora está na configuração do gateway, não no código.

## Evidência

```bash
uv run --no-project --python 3.12 python metrics/coupling.py app/helpdesk main
grep -E "^(schemas|gateway_client|ports)," metrics/results/main.csv
```

Em 2026-12-06, a saída foi `schemas,5,0,0.00,0.00,1.00`, `gateway_client,1,1,0.50,0.00,0.50` e `ports,6,0,0.00,0.67,0.33`.
