# Helpdesk com IA: da integração frágil à arquitetura resiliente

Desafio original: [README do repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-1/blob/main/README.md).

## Visão geral

O helpdesk de uma loja online usa modelos de IA em quatro funcionalidades: classificar o ticket (o chamado do cliente), sugerir uma resposta ao atendente, gerar um relatório dos temas mais pedidos e extrair o número do pedido para uma automação de troca. Os modelos vêm de dois fornecedores, a OpenAI e a Anthropic, chamados aqui de providers. Na versão recebida, a aplicação chamava os dois direto, com as chaves e os nomes dos modelos no próprio código. Nesta versão, ela chama só um gateway, um serviço intermediário que conhece os providers. A aplicação pede cada funcionalidade por um nome lógico (a capacidade), sem o nome de nenhum modelo no código. Ficam na configuração do gateway: o modelo de cada capacidade, as chaves dos providers, o tempo máximo de cada chamada, as novas tentativas, o modelo alternativo de cada uma (o fallback) e os limites de gasto por chave. Cada funcionalidade entrega o resultado do jeito que quem a usa precisa: a classificação e a extração respondem na hora, a sugestão chega aos poucos enquanto o modelo escreve, e o relatório é processado em segundo plano e consultado depois.

Quando um provider cai, as quatro funcionalidades continuam respondendo. O gateway tenta no máximo duas vezes o modelo grande do provider fora do ar e passa para o modelo grande equivalente do outro provider. Se o provider trava em vez de falhar, o gateway encerra a chamada depois de um tempo fixo por funcionalidade, sem repetir, e também passa para o outro. Com os dois modelos grandes fora, classificação, sugestão e relatório usam um modelo pequeno. Nas medições, ele deu a mesma classificação e o mesmo relatório do grande, e uma sugestão com as mesmas frases, mais curta. Já a extração responde `503` com o motivo, porque o modelo pequeno troca o número do pedido pelo da nota fiscal e o erro iria direto para a automação.

### As quatro funcionalidades

No resto do texto, cada funcionalidade é chamada pelo número. A rota é o endereço HTTP de cada uma:

| | Funcionalidade | Rota | Quem usa |
|---|---|---|---|
| F1 | Classificar o ticket por categoria e prioridade | `POST /tickets/classification` | O cliente, esperando a confirmação na tela |
| F2 | Sugerir uma resposta ao atendente | `POST /tickets/reply-suggestion` | O atendente, que lê e edita o texto |
| F3 | Relatório dos temas mais pedidos num período | `POST /reports/topics` | Um painel interno; o mês tem 5.000 tickets |
| F4 | Extrair o número do pedido e o produto | `POST /tickets/extraction` | Uma automação de troca e devolução |

### Versões no git

- Tag `v1-coupled`: a aplicação como foi recebida, mais os testes de caracterização (ver Como rodar).
- Tag `v2-decoupled`: a aplicação reorganizada, chamando os modelos só pelo gateway, com as mesmas respostas da v1.
- Branch `main`: a versão final, com governança e resiliência no gateway e o modo de entrega de cada funcionalidade.

### Como o ambiente funciona

O ambiente roda em Docker. O arquivo `compose.yaml` sobe cinco serviços, cada um no seu container:

- `edge`, que chamo de borda: um servidor nginx em `localhost:8000`, que faz o papel do proxy da empresa. Toda requisição passa por ele antes de chegar à aplicação. Se a aplicação fica 30 s sem mandar nenhum byte de resposta, o nginx fecha a conexão e devolve o erro `504` a quem fez o pedido. A aplicação não é avisada e continua o que estava fazendo.
- `app`: a aplicação. Ela escuta na porta 8080, mas só os outros serviços chegam a ela; de fora, o acesso é pela borda.
- `gateway`: o [LiteLLM Proxy](https://docs.litellm.ai/docs/simple_proxy), versão 1.102.1, um gateway de código aberto que recebe os pedidos no formato da API da OpenAI e os repassa ao provider configurado para cada capacidade. É o único serviço que tem as chaves dos providers. A aplicação se identifica nele com uma chave do próprio gateway (chave virtual), que o gateway cria sozinho ao subir. A aplicação o chama pela rede interna do compose; a porta 4000 também fica aberta em `localhost:4000`, só nesta máquina, para o roteiro de governança.
- `gateway-db`: um banco Postgres usado só pelo gateway, onde ele guarda as chaves virtuais. O motivo de ter esse serviço a mais está no registro de decisão [0003](docs/adr/0003-banco-do-gateway.md). Os registros de decisão (ADRs, na sigla em inglês) ficam em `docs/adr/`, um arquivo por decisão, com o contexto, as opções avaliadas e o porquê da escolha.
- `provider-fake`: um provider simulado, em `localhost:8090`, que imita os serviços da OpenAI e da Anthropic.
  - Para a mesma entrada, devolve sempre o mesmo texto. Demora como um modelo real e cobra por token, a unidade de texto usada na cobrança (no simulador, cada 4 caracteres valem 1 token). Os tokens de entrada são o texto enviado ao modelo, e os de saída, o texto que ele gera.
  - Cada fornecedor tem dois modelos: um grande (`gpt-fake-large`, `claude-fake-large`) e um pequeno (`gpt-fake-mini`, `claude-fake-mini`), mais rápido e mais barato, que erra em algumas tarefas.
  - `POST /admin/failures` faz o provider falhar de propósito. Os modos são `error_500` (erro interno), `error_429` (limite de requisições excedido), `timeout` (prende a chamada por 300 s), `slow` (fica 10 vezes mais lento) e `midstream_error` (corta no meio uma resposta que está sendo enviada aos poucos).
  - `GET /admin/calls` lista cada chamada que o provider recebeu, com modelo, tarefa, código de resposta, tokens e duração. As contagens de chamadas deste README vêm daqui.
  - `POST /admin/reset` volta tudo ao normal e limpa essa lista.

### Códigos de resposta HTTP que aparecem no texto

| Código | Significado aqui |
|---|---|
| `200` | Deu certo. |
| `202` | Pedido aceito, mas ainda não processado. Usado pelo relatório (F3) na versão atual. |
| `303` | O resultado está em outro endereço, indicado no cabeçalho `Location`. Usado quando o relatório fica pronto. |
| `422` | A entrada é inválida (campo faltando, texto vazio, data impossível). A aplicação recusa o pedido sem chamar o modelo. |
| `429` | O provider recusou porque o limite de requisições foi excedido. Ele manda junto o cabeçalho `Retry-After`, com quantos segundos esperar antes de tentar de novo. |
| `500` | Erro interno. No provider, é a falha simulada. Na aplicação, é o que quem fez o pedido recebe quando um erro não foi tratado. |
| `503` | Na versão atual, a aplicação devolve esse código, com o motivo no corpo, quando nenhum modelo aceitável respondeu. |
| `504` | Tempo esgotado. O nginx da borda devolve esse código quando a aplicação passa 30 s sem responder. |

## Diagnóstico da v1

Na v1, a aplicação (pasta `app/`, em Python 3.12 com FastAPI) usa a biblioteca oficial de cada provider (o SDK) direto no código. F1 e F4 chamam a OpenAI; F2 e F3, a Anthropic. As chaves de acesso e os nomes dos modelos ficam na configuração da própria aplicação. Toda resposta é síncrona: quem faz o pedido fica com a conexão aberta até o modelo terminar e recebe o resultado inteiro de uma vez.

Quando um provider cai, as funcionalidades que usam esse provider param, e as outras seguem. Com a OpenAI em erro, F1 e F4 devolvem `500`, e F2 e F3 funcionam. Quando um provider trava, quem fez o pedido recebe `504` depois de 30 s, mas a aplicação continua esperando o provider por vários minutos e ainda repete a chamada.

Os arquivos e as linhas citados nesta seção são os da v1. Na v2, `llm.py` e `config.py` não existem mais; para vê-los, use `git show v1-coupled:app/helpdesk/llm.py`.

Medi tudo no ambiente original, fazendo as requisições pela borda (`localhost:8000`) e contando as chamadas no `/admin/calls`. Antes de cada medição, zerei o provider com `curl -s -X POST localhost:8090/admin/reset`. Os comandos usam `curl`, que faz requisições HTTP pela linha de comando.

O resultado mostrado logo abaixo de cada comando é da execução daquele comando. A medição completa do relatório e os modos `slow`, `error_429`, `midstream_error` e `timeout` vêm de uma rodada anterior, com as mesmas requisições, feita por um script que chama a borda e lê o `/admin/calls`.

### 1. O relatório do mês nunca chega ao painel, e a aplicação segue gastando

```bash
curl -s -o /dev/null -w "status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/reports/topics -H 'content-type: application/json' -d '{"start":"2026-08-01","end":"2026-08-31"}'
```

O pedido do relatório de agosto teve como resposta `status=504 total=30.05s`. Nesse momento, o provider tinha recebido só 4 das chamadas necessárias.

O relatório precisa de 34 chamadas ao modelo, e cada uma leva cerca de 9 s. A aplicação não é avisada de que o pedido já terminou em erro e faz todas. Na rodada completa, as 34 chamadas deram certo (`200`), cada uma levou de 8,7 s a 9,9 s, e a última começou às 05:09:32, cerca de 5 minutos depois do `504`. Foram 222.114 tokens de entrada e 12.162 de saída, cerca de US$ 0,85 pelos preços do provider simulado, gastos num relatório que ninguém recebeu.

A causa está em `app/helpdesk/report.py`, linhas 15 a 23. Os 5.000 tickets do mês não cabem numa chamada só, então viram 34 lotes de 150 tickets, processados um depois do outro, enquanto o pedido espera. A rota é síncrona (`app/helpdesk/main.py`, linhas 30 a 32): a resposta só sai depois do último lote, muito além dos 30 s da borda.

### 2. O atendente espera 16 s olhando para a tela, e o texto da sugestão aparece todo de uma vez

```bash
curl -s -o /dev/null -w "status=%{http_code} primeiro_byte=%{time_starttransfer}s total=%{time_total}s\n" -X POST localhost:8000/tickets/reply-suggestion -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065."}'
```

O resultado foi `status=200 primeiro_byte=16.16s total=16.16s`. A primeira parte da resposta chegou no mesmo instante que a última: durante 16 s o atendente não tem nada para ler. O `/admin/calls` mostra uma chamada ao `claude-fake-large`, que gerou 613 tokens em 16,1 s. Quase todo esse tempo é o modelo escrevendo.

Com o provider no modo `slow`, a mesma requisição terminou em `504` aos 30 s. A aplicação ainda esperou 161 s pela resposta do provider e pagou por ela.

A causa está em `app/helpdesk/llm.py`, linhas 20 a 26. A função `call_anthropic` pede a resposta pronta, em vez de pedir que o texto venha aos poucos, à medida que o modelo escreve (o que se chama de streaming). A F2 usa essa função em `app/helpdesk/suggestion.py`, linha 6.

### 3. Quando um provider cai ou trava, as funcionalidades que dependem dele param

```bash
curl -s -X POST localhost:8090/admin/failures -H 'content-type: application/json' -d '{"provider":"openai","mode":"error_500"}'
curl -s -w "  status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/tickets/classification -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"O produto veio quebrado, pedido #605065."}'
curl -s -o /dev/null -w "sugestao status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/tickets/reply-suggestion -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"O produto veio quebrado, pedido #605065."}'
```

Com a OpenAI em erro, a classificação (F1) devolveu `Internal Server Error status=500 total=1.43s`, e a sugestão (F2), que usa a Anthropic, deu `status=200 total=16.15s`.

O `/admin/calls` mostra três chamadas ao `gpt-fake-large`, todas com erro, antes de a aplicação devolver o `500`. São a tentativa original e mais duas que o SDK faz sozinho. Ninguém configurou essas novas tentativas: é o comportamento padrão da biblioteca. Depois aparece a chamada da F2 ao `claude-fake-large`, com `200`. Não existe alternativa: F1 e F4 dependem só da OpenAI, e F2 e F3, só da Anthropic.

Nos outros modos de falha:

- Limite de requisições (`error_429`): de novo 3 chamadas. Entre elas, o SDK esperou os 2 s pedidos no `Retry-After`. Quem fez o pedido recebeu `500` depois de 4,06 s.
- Erro no meio da resposta (`midstream_error`): como a aplicação não recebe o texto aos poucos, o provider devolve o erro logo de início, e o resultado é igual ao do `error_500`.
- Provider travado (`timeout`): quem fez o pedido recebeu `504` aos 30 s. A aplicação esperou os 300 s inteiros e tentou mais duas vezes: ficou cerca de 15 minutos ocupada com um pedido que já tinha terminado para quem o fez. A terceira chamada começou 10 min depois da primeira.

As causas estão em três lugares:

- Em `app/helpdesk/llm.py`, linhas 8 e 9, as conexões com os dois providers são criadas sem limite de tempo e sem regra de novas tentativas, então valem os padrões das bibliotecas.
- Em `app/helpdesk/config.py`, linhas 10 a 13, e nas chamadas a `llm.call_openai` e `llm.call_anthropic`, cada funcionalidade fica amarrada a um único provider.
- Nenhuma funcionalidade trata o erro que a biblioteca devolve, e ele chega a quem fez o pedido como um `500` sem explicação.

### 4. Para trocar o modelo de uma funcionalidade, é preciso mudar o código e reconstruir a aplicação

Para demonstrar, mudei a aplicação temporariamente, trocando o modelo da extração (F4) do grande para o pequeno. A linha 11 de `app/helpdesk/config.py` passou a ser `EXTRACTION_MODEL = "gpt-fake-mini"`. Desfiz a mudança antes de marcar a tag `v1-coupled`. Depois da edição:

```bash
docker compose up -d --build --wait app
curl -s -X POST localhost:8000/tickets/extraction -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065. Sou cliente da loja há bastante tempo. Fico no aguardo de uma solução."}'
```

Não há outro jeito de trocar o modelo: é preciso editar o código, gerar de novo a imagem Docker da aplicação e substituir o container que está rodando. O container mudou de identificador (de `da764acc3068` para `49af50919a4b`), e a troca levou 8 s. Depois, o `/admin/calls` registrou a chamada no `gpt-fake-mini`, e a resposta virou `{"ticket_id":"TK-00002","order_number":"#530720","product":null}`. O modelo pequeno pegou o número da nota fiscal (530720) no lugar do número do pedido (605065).

Os testes que conferem se as respostas continuam iguais às da v1 (ver Como rodar) também pegaram a troca: 3 testes falharam, todos da extração (`f4_tk00002`, `f4_tk00007` e `f4_tk00030`), e os outros 15 passaram.

A causa está em `app/helpdesk/config.py`. Nas linhas 10 a 13, o nome do modelo de cada funcionalidade está escrito no código, e nas linhas 3 e 4 a própria aplicação lê as chaves dos providers. Em `app/helpdesk/llm.py`, linhas 3 a 9, há uma biblioteca e uma conexão para cada fornecedor. Trocar o modelo exige publicar uma nova versão da aplicação. Trocar o provider de uma funcionalidade exige ainda mudar a função chamada (`call_openai` ou `call_anthropic`), porque cada fornecedor devolve o texto num campo diferente da resposta.

## Como rodar

Para subir o ambiente:

```bash
cp .env.example .env && docker compose up -d --build --wait
```

O comando só termina quando todos os serviços estão prontos. Nas medições feitas, a subida levou de 26 s a 40 s, quase tudo esperando o gateway, que prepara o banco e cria as chaves virtuais antes de ficar pronto. Os valores do `.env.example` servem só para este ambiente local. O banco do gateway não fica guardado entre subidas: depois de um `docker compose down`, a próxima subida começa com o banco vazio e recria as chaves.

Os testes de caracterização gravam o que a aplicação respondia na v1 e conferem se ela continua respondendo igual. Com eles, dá para reorganizar o código com a garantia de que, para quem usa, nada mudou. Eles rodam com um comando, contra a aplicação já rodando. O comando usa o [uv](https://docs.astral.sh/uv/), um gerenciador de pacotes Python que precisa estar instalado. O uv baixa o Python 3.12, o `pytest` e o `httpx` para um ambiente separado, sem mexer no Python do sistema:

```bash
uv run --no-project --python 3.12 --with-requirements tests/characterization/requirements.txt pytest -p no:cacheprovider tests/characterization
```

Os testes zeram o provider simulado e repetem, pela borda, 17 requisições cujas respostas foram gravadas na v1, em `tests/characterization/cases/`. Cada teste exige o mesmo código de resposta e o mesmo conteúdo, campo a campo. Os casos são:

- F1: cinco tickets, que passam por todas as categorias e prioridades.
- F2: dois tickets, com o texto inteiro da sugestão.
- F4: quatro tickets (pedido com nota fiscal no texto, pedido com produto, só produto, e nenhum dos dois).
- F3: o período de 01/08 a 02/08, com 274 tickets em dois lotes. O mês inteiro não cabe nos 30 s da borda na v1.
- Pelo menos um caso de entrada inválida (`422`) por funcionalidade.

Tudo leva cerca de 1 minuto. Eles passam nas tags `v1-coupled` e `v2-decoupled`. Na versão atual, 15 passam e 3 falham, como esperado: os dois casos da sugestão e o do relatório, porque essas duas funcionalidades mudaram a forma de entregar o resultado (ver Fluxos). Os testes de caracterização ficam como registro do comportamento antigo e não foram alterados.

O contrato atual é conferido por outros testes, em `tests/contract/`, que reaproveitam as respostas gravadas na v1 como valor esperado:

```bash
uv run --no-project --python 3.12 --with-requirements tests/characterization/requirements.txt pytest -p no:cacheprovider tests/contract
```

São 21 testes, que levam cerca de 1,5 minuto:

- F1 e F4: os mesmos casos gravados, com o mesmo corpo.
- F2: o texto montado com todos os trechos do stream é igual à sugestão gravada, e o stream termina com o evento `end`.
- F3: o pedido de 01/08 a 02/08 é aceito com `202`, o status chega a `303`, e o relatório é igual ao gravado.
- Entradas inválidas continuam com o mesmo `422`.
- Falhas provocadas no provider simulado: a extração responde `503` sem nenhum modelo grande; a sugestão termina com o evento `error` quando o provider corta o texto no meio; o relatório chega a `failed` com os dois providers em erro.

### Medir o acoplamento

O script `metrics/coupling.py` usa só a biblioteca padrão do Python. Ele lê a pasta `app/helpdesk` de qualquer versão do código e grava, em `metrics/results/`, uma tabela CSV e um gráfico SVG com o nome escolhido. Para medir uma tag sem sair da versão atual, crie uma cópia de trabalho da tag em outra pasta (`git worktree`), rode o script atual sobre ela e apague a cópia. Exemplo com a `v1-coupled`:

```bash
git worktree add ../v1 v1-coupled
uv run --no-project --python 3.12 python metrics/coupling.py ../v1/app/helpdesk v1-coupled
git worktree remove ../v1
```

Para medir a versão atual, basta apontar para a pasta do projeto:

```bash
uv run --no-project --python 3.12 python metrics/coupling.py app/helpdesk main
```

O que cada número significa está na seção Métrica.

## Métrica

A métrica mostra quanto cada arquivo `.py` de `app/helpdesk/` (cada um é um componente) depende dos outros e quanto os outros dependem dele. As contas são estas:

- Ce (dependências de saída): quantos outros componentes ele importa.
- Ca (dependências de entrada): quantos outros componentes o importam.
- I, a instabilidade: `Ce / (Ce + Ca)`, ou 0 quando os dois são zero. Perto de 0, o componente é usado por muitos e não usa ninguém, então qualquer mudança nele afeta muitos arquivos. Perto de 1, ele usa muitos e ninguém o usa, então pode mudar sem afetar os outros.
- A, a abstração: a fração das classes do arquivo que são só contrato. Um contrato é uma classe que diz quais funções existem e o que recebem e devolvem, sem dizer como funcionam; quem o usa não depende do código que faz o trabalho. Conta como contrato a classe que herda diretamente de `typing.Protocol` ou `abc.ABC`. Sem classes no arquivo, A é 0. Um componente com A perto de 0 é chamado de concreto (só tem implementação); com A perto de 1, de abstrato (só define contratos).
- D, a distância até a Main Sequence: `|A + I - 1|`. A Main Sequence é a reta `A + I = 1` do gráfico. Os componentes perto dela seguem a regra de que quem é muito usado deveria ser abstrato, e quem é concreto deveria ser pouco usado.
- Zona de dor: componente concreto (A < 0,5), muito usado (I < 0,5) e longe da reta (D ≥ 0,5). É difícil de mudar, porque qualquer mudança nele mexe em quem depende dele.

Os imports que contam são os que apontam para outro arquivo de `app/helpdesk/`, em qualquer lugar do código, inclusive dentro de funções. Bibliotecas externas e a biblioteca padrão não entram na conta. Os valores são arredondados para 2 casas, com o meio para cima (0,125 vira 0,13).

### Leitura dos três gráficos

Cada gráfico põe um ponto por arquivo, com a instabilidade (I) no eixo horizontal e a abstração (A) no vertical. A zona de dor é o triângulo vermelho, embaixo à esquerda, e a reta verde é a Main Sequence. As tabelas com todos os números estão logo abaixo.

| v1-coupled | v2-decoupled | main |
|---|---|---|
| ![Gráfico da v1-coupled](metrics/results/v1-coupled.svg) | ![Gráfico da v2-decoupled](metrics/results/v2-decoupled.svg) | ![Gráfico da main](metrics/results/main.svg) |

- Na v1-coupled, `config`, `llm` e `schemas` estão na zona de dor. Nenhum arquivo tem contrato, e todos os pontos ficam na linha de baixo.
- Da v1 para a v2, `config` e `llm` saem do gráfico, porque deixaram de existir. As chaves, endereços e modelos foram para o gateway. A chamada aos modelos ficou num único arquivo, `gateway_client`, que só o `main` importa. O contrato `ports`, que as funcionalidades usam no lugar de `llm`, entra no alto, em cima da reta (A = 1, D = 0). As funcionalidades passam a depender só de `ports` e `schemas`.
- Da v2 para a main, as dependências não mudam. `ports` desce para A = 0,67, porque ganhou uma classe concreta, o erro que o `gateway_client` levanta quando o gateway não responde.
- Exceção declarada: só `schemas` continua na zona de dor, nas três versões. Ele guarda só os formatos de entrada e saída das rotas, que são o contrato do helpdesk com quem o chama e quase não mudam; desde a v1, a única mudança foi tirar um formato que ficou sem uso. O motivo de mantê-lo assim está no [registro 0008](docs/adr/0008-leitura-da-metrica.md). Nem o `gateway_client` nem as funcionalidades precisaram de exceção.

### v1-coupled

Resultado em [`metrics/results/v1-coupled.csv`](metrics/results/v1-coupled.csv) e no gráfico [`metrics/results/v1-coupled.svg`](metrics/results/v1-coupled.svg):

| Componente | Ca | Ce | I | A | D | Zona de dor |
|---|---|---|---|---|---|---|
| classification | 1 | 3 | 0,75 | 0,00 | 0,25 | não |
| config | 6 | 0 | 0,00 | 0,00 | 1,00 | sim |
| extraction | 1 | 3 | 0,75 | 0,00 | 0,25 | não |
| llm | 4 | 1 | 0,20 | 0,00 | 0,80 | sim |
| main | 0 | 5 | 1,00 | 0,00 | 0,00 | não |
| report | 1 | 4 | 0,80 | 0,00 | 0,20 | não |
| schemas | 5 | 0 | 0,00 | 0,00 | 1,00 | sim |
| suggestion | 1 | 3 | 0,75 | 0,00 | 0,25 | não |
| tickets | 1 | 1 | 0,50 | 0,00 | 0,50 | não (I não é menor que 0,5) |

Nenhum arquivo da v1 tem contrato (A = 0 em todos), então todos os pontos ficam na linha de baixo do gráfico. Três componentes caem na zona de dor:

- `config` é importado por 6 dos outros 8 arquivos e guarda as chaves, os endereços e os nomes dos modelos dos dois providers. Por isso, trocar um modelo ou uma chave mexe num arquivo do qual 6 outros dependem.
- `llm` é usado pelas quatro funcionalidades e não tem contrato (A = 0): as funcionalidades chamam direto `call_openai` e `call_anthropic`, que usam o SDK de cada provider. Elas dependem, portanto, de qual provider atende cada uma. Trocar o provider de uma funcionalidade mexe em `llm` e na funcionalidade que o chama.
- `schemas` é importado por 5 arquivos. Ele guarda só os formatos de entrada e de saída das rotas, que são o contrato do helpdesk e quase nunca mudam.

`main` fica no ponto ideal (I = 1, D = 0): monta a aplicação, importa as funcionalidades, e ninguém o importa.

### v2-decoupled

Resultado em [`metrics/results/v2-decoupled.csv`](metrics/results/v2-decoupled.csv) e no gráfico [`metrics/results/v2-decoupled.svg`](metrics/results/v2-decoupled.svg):

| Componente | Ca | Ce | I | A | D | Zona de dor |
|---|---|---|---|---|---|---|
| classification | 1 | 2 | 0,67 | 0,00 | 0,33 | não |
| extraction | 1 | 2 | 0,67 | 0,00 | 0,33 | não |
| gateway_client | 1 | 1 | 0,50 | 0,00 | 0,50 | não (I não é menor que 0,5) |
| main | 0 | 7 | 1,00 | 0,00 | 0,00 | não |
| ports | 6 | 0 | 0,00 | 1,00 | 0,00 | não |
| report | 1 | 2 | 0,67 | 0,00 | 0,33 | não |
| schemas | 5 | 0 | 0,00 | 0,00 | 1,00 | sim |
| suggestion | 1 | 2 | 0,67 | 0,00 | 0,33 | não |
| tickets | 1 | 1 | 0,50 | 0,00 | 0,50 | não (I não é menor que 0,5) |

`config` e `llm` não existem mais, e só `schemas` continua na zona de dor. O que mudou:

- `ports` guarda os dois contratos da aplicação: `TextGenerator`, que gera o texto de uma tarefa para uma capacidade, e `TicketSource`, que lê os tickets de um período. É importado por 6 arquivos, mas só tem contratos (A = 1), então fica em cima da Main Sequence (D = 0). Ser muito usado não é problema para um arquivo que não tem código que mude.
- `gateway_client` é o único arquivo que chama o gateway. Ele importa `ports` porque declara que cumpre o contrato `TextGenerator`, e só o `main` o importa. As funcionalidades não o importam: recebem do `main` um objeto que cumpre o contrato.
- As quatro funcionalidades passaram a importar só `ports` e `schemas` (Ce 2). Antes, cada uma importava também `config` e `llm`.
- `tickets` segue o mesmo desenho: cumpre o contrato `TicketSource`, e o `main` o entrega ao relatório.
- `gateway_client` e `tickets` estão no limite (I = 0,50). Se outro arquivo além do `main` passar a importá-los, eles entram na zona de dor.
- `schemas` não mudou e ficou fora da refatoração.

### main

Resultado em [`metrics/results/main.csv`](metrics/results/main.csv) e no gráfico [`metrics/results/main.svg`](metrics/results/main.svg):

| Componente | Ca | Ce | I | A | D | Zona de dor |
|---|---|---|---|---|---|---|
| classification | 1 | 2 | 0,67 | 0,00 | 0,33 | não |
| extraction | 1 | 2 | 0,67 | 0,00 | 0,33 | não |
| gateway_client | 1 | 1 | 0,50 | 0,00 | 0,50 | não (I não é menor que 0,5) |
| main | 0 | 7 | 1,00 | 0,00 | 0,00 | não |
| ports | 6 | 0 | 0,00 | 0,67 | 0,33 | não |
| report | 1 | 2 | 0,67 | 0,00 | 0,33 | não |
| schemas | 5 | 0 | 0,00 | 0,00 | 1,00 | sim |
| suggestion | 1 | 2 | 0,67 | 0,00 | 0,33 | não |
| tickets | 1 | 1 | 0,50 | 0,00 | 0,50 | não (I não é menor que 0,5) |

As dependências entre os arquivos são as mesmas da v2. A única mudança é em `ports`, que ganhou a classe `GenerationError`, o erro que o `gateway_client` levanta quando o gateway não responde. Ela é uma classe concreta ao lado dos dois contratos, então A caiu de 1 para 0,67 (2 de 3 classes), e D subiu de 0 para 0,33. As funcionalidades tratam esse erro sem importar nada do SDK. Os streams e as tarefas do relatório ficaram dentro dos arquivos que já existiam (`gateway_client`, `suggestion` e `report`). Só `schemas` continua na zona de dor.

## Tabela de capacidades

A aplicação pede texto ao gateway pelo nome de uma capacidade, uma por funcionalidade. Em [`gateway/config.yaml`](gateway/config.yaml), cada capacidade tem até três destinos, tentados nesta ordem: o modelo primário; o fallback técnico, que é o modelo grande equivalente no outro provider; e o modelo fraco, o `mini`, só onde ele foi aceito. As decisões estão nos registros [0002](docs/adr/0002-capacidades-logicas.md) e [0004](docs/adr/0004-resiliencia-e-fallback.md).

| Capacidade | Funcionalidade | Primário | Fallback técnico | Modelo fraco | Timeout por chamada | Chamadas no máximo, por destino |
|---|---|---|---|---|---|---|
| `ticket-classification` | F1 | `gpt-fake-large` | `claude-fake-large` | `gpt-fake-mini` | 5 s | 2 / 2 / 2 |
| `reply-suggestion` | F2 | `claude-fake-large` | `gpt-fake-large` | `claude-fake-mini` | 5 s de espera por trecho do texto | 2 / 2 / 2 |
| `topics-report` | F3 (por lote) | `claude-fake-large` | `gpt-fake-large` | `claude-fake-mini` | 20 s | 2 / 2 / 2 |
| `order-extraction` | F4 | `gpt-fake-large` | `claude-fake-large` | não usa: falha | 5 s | 2 / 2 / – |

As 2 chamadas por destino valem para erro `500`, `503` e `429`. Entre a primeira e a segunda, o gateway espera cerca de meio segundo, ou o tempo pedido pelo provider no cabeçalho `Retry-After`. Quando a chamada passa do timeout, o gateway não repete: vai direto para o próximo destino. A aplicação não repete nada por conta própria, mas também tem um limite: espera o gateway por no máximo 12 s na classificação e na extração, 10 s entre trechos na sugestão e 50 s por lote no relatório.

## Tabela de fallback

O que cada funcionalidade faz quando nenhum dos dois modelos grandes responde:

| Funcionalidade | O que acontece | Status |
|---|---|---|
| F1, classificação | Responde com o `gpt-fake-mini`. Nas 300 comparações feitas, a classificação foi igual à do modelo grande. | `200` |
| F2, sugestão | Responde com o `claude-fake-mini`, em stream: as mesmas frases, num texto mais curto (cerca de 1.000 caracteres, contra 2.400). | `200` |
| F3, relatório | Gera o relatório com o `claude-fake-mini`. Nos 34 lotes de agosto, o resultado foi igual ao do modelo grande. | `202` no pedido e `303` no status quando fica pronto |
| F4, extração | Falha. O `mini` troca o número do pedido pelo da nota fiscal em 45 de 184 tickets, e o resultado vai para uma automação sem conferência humana. Quem pediu recebe `{"detail": "Não foi possível extrair os dados do pedido agora; tente a extração de novo mais tarde"}`. | `503` |

### Como provocar cada caso

Os comandos abaixo derrubam modelos no provider simulado, chamam a funcionalidade pela borda e mostram as chamadas que chegaram ao provider. Antes de cada caso, zere o provider:

```bash
curl -s -X POST localhost:8090/admin/reset
```

Provider primário da F1 em erro, com sucesso no outro provider:

```bash
curl -s -X POST localhost:8090/admin/failures -H 'content-type: application/json' -d '{"provider":"openai","mode":"error_500"}'
curl -s -w "  status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/tickets/classification -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"O produto veio quebrado, pedido #605065."}'
curl -s "localhost:8090/admin/calls?last=10"
```

Resultado medido: `status=200 total=3.56s`. O `/admin/calls` (que lista da chamada mais recente para a mais antiga) mostra `claude-fake-large` com `200`, depois de duas chamadas ao `gpt-fake-large` com `500`.

Os dois modelos grandes em erro:

```bash
curl -s -X POST localhost:8090/admin/failures -H 'content-type: application/json' -d '{"provider":"openai","model":"gpt-fake-large","mode":"error_500"}'
curl -s -X POST localhost:8090/admin/failures -H 'content-type: application/json' -d '{"provider":"anthropic","model":"claude-fake-large","mode":"error_500"}'
curl -s -w "  status=%{http_code}\n" -X POST localhost:8000/tickets/classification -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"O produto veio quebrado, pedido #605065."}'
curl -s -w "  status=%{http_code}\n" -X POST localhost:8000/tickets/extraction -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"O produto veio quebrado, pedido #605065."}'
curl -s "localhost:8090/admin/calls?last=20"
```

Resultado medido: a F1 respondeu `200` depois de 2 chamadas a cada modelo grande e 1 ao `gpt-fake-mini`. A F4 respondeu `503`, com o motivo, depois de 2 chamadas a cada modelo grande, sem chamar nenhum `mini`. Nas mesmas condições, a sugestão chegou em stream e o relatório ficou pronto, os dois com o `claude-fake-mini`.

Provider primário da F1 travado:

```bash
curl -s -X POST localhost:8090/admin/failures -H 'content-type: application/json' -d '{"provider":"openai","mode":"timeout"}'
curl -s -w "  status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/tickets/classification -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"O produto veio quebrado, pedido #605065."}'
```

Resultado medido: `status=200 total=6.25s`, com uma chamada ao `gpt-fake-large`, abandonada aos 5 s, e uma ao `claude-fake-large`.

## Fluxos

A forma de entrega de cada funcionalidade foi decidida a partir de três perguntas: alguém está esperando agora, cabe no tempo que essa pessoa aceita esperar, e o resultado serve aos poucos. A decisão completa está no [registro 0007](docs/adr/0007-modo-de-execucao.md).

| Funcionalidade | Modo | Por quê |
|---|---|---|
| F1, classificação | síncrono | O cliente espera, e o modelo responde em cerca de 1 s. |
| F2, sugestão | streaming | O atendente espera, o texto inteiro leva 16 s, e ele pode começar a ler pelo primeiro trecho. |
| F3, relatório | assíncrono | Ninguém está olhando, e o mês leva cerca de 5 min, bem mais que os 30 s da borda. |
| F4, extração | síncrono | A automação espera, o modelo responde em cerca de 1 s, e um resultado pela metade não serve. |

Os tempos abaixo foram medidos pela borda, com o provider simulado no modo normal.

### F1 e F4: síncronas

```bash
curl -s -w "\n  status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/tickets/classification -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065."}'
curl -s -w "\n  status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/tickets/extraction -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065."}'
```

Resposta medida: `{"ticket_id":"TK-00002","category":"product_defect","priority":"medium"}` em 1,23 s e `{"ticket_id":"TK-00002","order_number":"#605065","product":null}` em 1,10 s. Quando nenhum modelo aceitável responde, as duas devolvem `503` com o motivo em `detail`, em no máximo 12 s.

### F2: streaming

A resposta usa SSE (server-sent events), um formato em que o servidor manda vários eventos pela mesma conexão. O `-N` faz o `curl` mostrar cada evento assim que ele chega:

```bash
curl -sN -X POST localhost:8000/tickets/reply-suggestion -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065."}'
```

Cada `data:` é um trecho do texto, e uma linha em branco separa os eventos. Início e fim da saída medida:

```
data: {"chunk": "Olá!"}

data: {"chunk": " Lam"}

...

event: end
data: {"ticket_id": "TK-00002"}
```

Medido: o primeiro trecho chegou em 0,83 s, e o texto completo, em 18,24 s, em 613 trechos. Se o provider cortar o texto no meio, o stream termina com um evento de erro, porque o status `200` já foi enviado:

```bash
curl -s -X POST localhost:8090/admin/failures -H 'content-type: application/json' -d '{"provider":"anthropic","mode":"midstream_error"}'
curl -sN -X POST localhost:8000/tickets/reply-suggestion -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065."}' | tail -3
curl -s -X POST localhost:8090/admin/reset
```

A saída medida terminou com `event: error` e `data: {"ticket_id": "TK-00002", "message": "A geração foi interrompida"}`, depois de 153 trechos. Se a falha acontecer antes do primeiro trecho e nenhum destino responder, a resposta é `503` com o motivo.

### F3: assíncrona

O pedido é aceito na hora. A resposta traz no cabeçalho `Location` o endereço de status, e em `Retry-After`, quantos segundos esperar antes de consultar:

```bash
curl -si -X POST localhost:8000/reports/topics -H 'content-type: application/json' -d '{"start":"2026-08-01","end":"2026-08-31"}'
```

```
HTTP/1.1 202 Accepted
location: /reports/topics/status/<id>
retry-after: 5

{"id":"<id>","state":"pending"}
```

O status responde `200` com o andamento enquanto o relatório não fica pronto, e `303` quando ele fica:

```bash
curl -si localhost:8000/reports/topics/status/<id>
```

Trechos de duas consultas medidas, uma durante o processamento e outra depois:

```
HTTP/1.1 200 OK
{"state":"running","progress":"0/274"}

HTTP/1.1 303 See Other
location: /reports/topics/<id>
```

O relatório fica no endereço indicado:

```bash
curl -s localhost:8000/reports/topics/<id>
```

Essas duas consultas foram de um pedido de 01/08 a 02/08 (274 tickets), que já estava pronto na consulta feita 23 s depois do pedido. Medido para agosto inteiro: o pedido foi aceito em 0,01 s, e o status deu `303` aos 334,5 s. O relatório veio com `total_tickets` igual a 5000, e o `/admin/calls` registrou 34 chamadas `topics`. Se o relatório não puder ser concluído, o status responde `200` com `{"state":"failed","reason":"..."}`. Com os dois providers em `error_500`, isso aconteceu aos 6,1 s, com o motivo "Os modelos não responderam ao processar o lote 1 de 34". As tarefas ficam na memória da aplicação e se perdem se ela reiniciar.

## Troca de modelo

Para trocar o modelo de uma funcionalidade, mude a linha `model:` do destino em [`gateway/config.yaml`](gateway/config.yaml) e reinicie só o gateway. A aplicação não é reconstruída nem reiniciada. Exemplo, trocando o primário da classificação pelo modelo pequeno:

```yaml
  - model_name: ticket-classification
    litellm_params:
      model: openai/gpt-fake-mini    # antes: openai/gpt-fake-large
```

```bash
docker compose restart gateway
```

O gateway volta em cerca de 10 s, e as chaves virtuais continuam as mesmas. Medido assim: a chamada seguinte da F1 pela borda apareceu no `/admin/calls` como `gpt-fake-mini`, e o container da aplicação manteve o mesmo identificador e a mesma hora de início (`docker inspect -f '{{.State.StartedAt}}' $(docker compose ps -q app)`, antes e depois). O modelo físico deve ser escrito com o prefixo do provider (`openai/` ou `anthropic/`); trocar de provider exige mudar também `api_base`, `api_key` e o preço, como nos outros destinos do arquivo.

## Roteiro de governança

O gateway tem duas chaves só para esta demonstração, criadas na subida ([registro 0005](docs/adr/0005-governanca-de-chaves.md)): uma com orçamento de US$ 0,0001, que se esgota na primeira chamada, e outra com limite de 1 requisição por minuto. Os comandos chamam o gateway direto, em `localhost:4000`, com os valores das chaves no `.env`:

```bash
. ./.env
curl -s -X POST localhost:8090/admin/reset
```

Recusa por orçamento: a primeira chamada responde e gasta mais que o orçamento; a segunda é recusada.

```bash
for i in 1 2; do curl -s -o /dev/null -w "orçamento, chamada $i: status=%{http_code}\n" localhost:4000/v1/chat/completions -H "Authorization: Bearer $GATEWAY_BUDGET_KEY" -H 'content-type: application/json' -d '{"model":"ticket-classification","messages":[{"role":"user","content":"TASK: classify\nMeu pedido não chegou"}]}'; sleep 2; done
```

Recusa por limite de requisições: a segunda chamada no mesmo minuto é recusada.

```bash
for i in 1 2; do curl -s -o /dev/null -w "limite, chamada $i: status=%{http_code}\n" localhost:4000/v1/chat/completions -H "Authorization: Bearer $GATEWAY_RPM_KEY" -H 'content-type: application/json' -d '{"model":"ticket-classification","messages":[{"role":"user","content":"TASK: classify\nMeu pedido não chegou"}]}'; done
```

Por fim, a contagem de chamadas que chegaram ao provider:

```bash
curl -s "localhost:8090/admin/calls?last=50" | grep -o '"id"' | wc -l
```

As duas primeiras chamadas respondem `200` e as duas segundas, `429`. As recusadas não chegam ao provider: a contagem dá 2. Na recusa por orçamento, o corpo da resposta traz `"type":"budget_exceeded"`.

O gasto da chave de orçamento fica guardado até o próximo `docker compose down`. Se o roteiro rodar de novo antes disso, a primeira chamada também é recusada. A chave de limite volta a aceitar uma chamada depois de um minuto.

## Mapa de decisões

Cada decisão está registrada num ADR (registro de decisão de arquitetura), em `docs/adr/`. O nível diz o alcance da decisão: corporativa decide qual problema resolver e com que limites; solução decide como resolver; software decide como construir.

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-gateway-entre-app-e-providers.md) | solução | A aplicação chama os modelos só pelo LiteLLM Proxy, que fica entre ela e os providers e guarda as chaves deles. |
| [0002](docs/adr/0002-capacidades-logicas.md) | software | A aplicação pede texto por uma capacidade por funcionalidade; o gateway escolhe o modelo, e trocá-lo é só configuração. |
| [0003](docs/adr/0003-banco-do-gateway.md) | solução | Um Postgres só para o gateway guardar as chaves virtuais, criadas na subida sem passo manual. |
| [0004](docs/adr/0004-resiliencia-e-fallback.md) | solução | Timeout por capacidade, até 2 chamadas por destino, fallback para o grande do outro provider e modelo pequeno em F1, F2 e F3, mas não na F4. |
| [0005](docs/adr/0005-governanca-de-chaves.md) | solução | Uma chave virtual por consumidor, com orçamento e limite de requisições, e os preços dos modelos no gateway para o gasto ser contado. |
| [0006](docs/adr/0006-porta-do-gateway.md) | software | A porta do gateway fica aberta só em `127.0.0.1`, para o roteiro de governança. |
| [0007](docs/adr/0007-modo-de-execucao.md) | solução | F1 e F4 síncronas, F2 em streaming e F3 assíncrona dentro da aplicação, cada uma decidida pelas três perguntas. |
| [0008](docs/adr/0008-leitura-da-metrica.md) | software | A leitura dos três gráficos de acoplamento e `schemas` declarado como estável por natureza. |
| [0009](docs/adr/0009-teto-de-gasto-por-consumidor.md) | corporativa | Cada consumidor de IA tem um teto de gasto mensal, definido por quem responde por ele, e as chamadas são recusadas ao passar do teto. |

O caminho da refatoração, com o piloto, as revisões e o registro do trabalho entregue ao agente de IA, está em [`docs/refactoring-plan.md`](docs/refactoring-plan.md).
