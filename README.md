# Helpdesk com IA: da integração frágil à arquitetura resiliente

Enunciado original: [README do repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-1/blob/main/README.md).

## Visão geral

O helpdesk de uma loja online usa modelos de IA em quatro pontos do atendimento. No resto do texto, cada um é chamado pelo número:

| | Feature | Rota | Quem usa |
|---|---|---|---|
| F1 | Classificar o ticket (categoria e prioridade) | `POST /tickets/classification` | O cliente, esperando a confirmação na tela |
| F2 | Sugerir uma resposta ao atendente | `POST /tickets/reply-suggestion` | O atendente, que lê e edita o texto |
| F3 | Relatório dos temas mais pedidos num período | `POST /reports/topics` | Um painel interno; o mês tem 5.000 tickets |
| F4 | Extrair o número do pedido e o produto | `POST /tickets/extraction` | Uma automação de troca e devolução |

Os modelos vêm de dois fornecedores, a OpenAI e a Anthropic, que neste texto chamo de providers. A aplicação que recebi (pasta `app/`, em Python 3.12 com FastAPI) usa a biblioteca oficial de cada um (o SDK) direto no código: F1 e F4 chamam a OpenAI, e F2 e F3 chamam a Anthropic. As chaves de acesso e os nomes dos modelos ficam na configuração da própria aplicação. Toda resposta é síncrona: quem pede fica com a conexão aberta até o modelo terminar e recebe o resultado inteiro de uma vez. A tag `v1-coupled` marca esse código como ele chegou.

### Como o ambiente funciona

O `compose.yaml` sobe três serviços:

- `edge`, a borda: um nginx em `localhost:8000`, que é a única entrada para a aplicação. Toda requisição de fora passa por ele. Se a aplicação fica 30 s sem mandar nenhum byte de resposta, o nginx fecha a conexão e devolve ao cliente o erro `504`. A aplicação não é avisada e continua o que estava fazendo.
- `app`: a aplicação, ouvindo na porta 8080 dentro da rede do compose, sem acesso direto pelo host.
- `provider-fake`: um provider de mentira, em `localhost:8090`, que imita as APIs da OpenAI e da Anthropic. Ele responde sempre o mesmo texto para a mesma entrada, demora como um modelo real e cobra por token, que é a unidade de texto pela qual o provider cobra (no simulador, 4 caracteres).
  - Cada fornecedor tem dois modelos: um grande (`gpt-fake-large`, `claude-fake-large`) e um pequeno (`gpt-fake-mini`, `claude-fake-mini`), mais rápido e barato, que erra em algumas tarefas.
  - `POST /admin/failures` faz o provider falhar de propósito. Os modos são `error_500` (erro interno), `error_429` (limite de requisições excedido), `timeout` (prende a chamada por 300 s), `slow` (fica 10 vezes mais lento) e `midstream_error` (corta uma resposta enviada aos poucos).
  - `GET /admin/calls` lista cada chamada que o provider recebeu, com modelo, tarefa, código de resposta, tokens e duração. É daqui que vêm as contagens de chamadas deste README.
  - `POST /admin/reset` volta tudo ao normal e limpa essa lista.

### Códigos de resposta HTTP que aparecem no texto

| Código | Significado aqui |
|---|---|
| `200` | Deu certo. |
| `422` | A entrada é inválida (campo faltando, texto vazio, data impossível). A aplicação recusa sem chamar o modelo. |
| `429` | O provider recusou porque passou do limite de requisições. Manda junto o cabeçalho `Retry-After`, dizendo quantos segundos esperar. |
| `500` | Erro interno. No provider, é a falha simulada. Na aplicação, é o que o cliente recebe quando o erro não foi tratado. |
| `504` | Tempo esgotado. O nginx da borda devolve esse código quando a aplicação passa 30 s sem responder. |

Hoje, quando um provider cai, as features que usam esse provider param e as outras seguem. Com a OpenAI em erro, F1 e F4 devolvem `500`, e F2 e F3 funcionam. Quando um provider trava, o cliente recebe `504` depois de 30 s, mas a aplicação continua esperando o provider por vários minutos, e ainda repete a chamada.

## Diagnóstico da v1

Medi tudo no compose original, fazendo as requisições pela borda (`localhost:8000`) e contando as chamadas no `/admin/calls`. Antes de cada medição, zerei o provider com `curl -s -X POST localhost:8090/admin/reset`.

Os resultados logo abaixo de cada comando são da execução daquele comando. A medição completa do relatório e os modos `slow`, `error_429`, `midstream_error` e `timeout` vêm de uma rodada anterior, com as mesmas requisições, feita por um script que chama a borda e lê o `/admin/calls`.

### 1. O relatório do mês nunca chega ao painel, e a aplicação segue gastando

```bash
curl -s -o /dev/null -w "status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/reports/topics -H 'content-type: application/json' -d '{"start":"2026-08-01","end":"2026-08-31"}'
```

O pedido do relatório de agosto teve como resposta `status=504 total=30.05s`. Nesse momento, o provider tinha recebido só 4 das chamadas necessárias.

O relatório precisa de 34 chamadas ao modelo, e cada uma leva cerca de 9 s. A aplicação não sabe que o cliente já recebeu o erro e faz todas. Na rodada completa, as 34 chamadas deram certo (`200`), levaram de 8,7 s a 9,9 s cada e a última começou às 05:09:32, cerca de 5 minutos depois de o cliente receber o erro. Somaram 222.114 tokens de entrada e 12.162 de saída: cerca de US$ 0,85 pelos preços do provider simulado, por um relatório que ninguém recebeu.

A causa está em [`app/helpdesk/report.py`](app/helpdesk/report.py), linhas 15 a 23. Os 5.000 tickets do mês não cabem numa chamada só, então viram 34 lotes de 150 tickets, processados um depois do outro dentro da mesma requisição. A rota é síncrona ([`app/helpdesk/main.py`](app/helpdesk/main.py), linhas 30 a 32): a resposta só sai depois do último lote, muito além dos 30 s da borda.

### 2. O atendente espera 16 s olhando para a tela, e o texto da sugestão aparece todo de uma vez

```bash
curl -s -o /dev/null -w "status=%{http_code} primeiro_byte=%{time_starttransfer}s total=%{time_total}s\n" -X POST localhost:8000/tickets/reply-suggestion -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065."}'
```

O resultado foi `status=200 primeiro_byte=16.16s total=16.16s`. A primeira parte da resposta chegou no mesmo instante que a última: durante 16 s o atendente não tem nada para ler. O `/admin/calls` mostra uma chamada ao `claude-fake-large`, que gerou 613 tokens em 16,1 s. Quase todo o tempo é o modelo escrevendo.

Com o provider no modo `slow`, a mesma requisição terminou em `504` aos 30 s. A aplicação ainda esperou 161 s pela resposta do provider e pagou por ela.

A causa está em [`app/helpdesk/llm.py`](app/helpdesk/llm.py), linhas 20 a 26: `call_anthropic` pede a resposta pronta, em vez de pedir que o texto venha aos poucos (streaming), à medida que o modelo escreve. A F2 usa essa função em [`app/helpdesk/suggestion.py`](app/helpdesk/suggestion.py), linha 6.

### 3. Quando um provider cai ou trava, as features que dependem dele param

```bash
curl -s -X POST localhost:8090/admin/failures -H 'content-type: application/json' -d '{"provider":"openai","mode":"error_500"}'
curl -s -w "  status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/tickets/classification -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"O produto veio quebrado, pedido #605065."}'
curl -s -o /dev/null -w "sugestao status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/tickets/reply-suggestion -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"O produto veio quebrado, pedido #605065."}'
```

Com a OpenAI em erro, a classificação (F1) devolveu `Internal Server Error status=500 total=1.43s`, e a sugestão (F2), que usa a Anthropic, deu `status=200 total=16.15s`.

O `/admin/calls` mostra três chamadas ao `gpt-fake-large`, todas com erro, antes de a aplicação devolver o `500`. São a tentativa original e mais duas que o SDK faz sozinho (retries). Ninguém configurou isso; é o comportamento padrão da biblioteca. Depois aparece a chamada da F2 ao `claude-fake-large`, com `200`. Não existe plano B: F1 e F4 dependem só da OpenAI, F2 e F3 só da Anthropic.

Nos outros modos de falha:

- Limite de requisições (`error_429`): de novo 3 chamadas. Entre elas, o SDK esperou os 2 s que o provider pediu no `Retry-After`. O cliente recebeu `500` depois de 4,06 s.
- Erro no meio da resposta (`midstream_error`): como a aplicação não usa streaming, o provider devolve erro logo de cara, e o resultado é igual ao do `error_500`.
- Provider travado (`timeout`): o cliente recebeu `504` aos 30 s. A aplicação esperou os 300 s inteiros e tentou mais duas vezes, ficando cerca de 15 minutos presa numa requisição que já tinha terminado para o cliente. A terceira chamada começou 10 min depois da primeira.

As causas estão em três lugares:

- Em [`app/helpdesk/llm.py`](app/helpdesk/llm.py), linhas 8 e 9, os clientes dos SDKs são criados sem limite de tempo e sem regra de novas tentativas, então valem os padrões das bibliotecas.
- Em [`app/helpdesk/config.py`](app/helpdesk/config.py), linhas 10 a 13, e nas chamadas a `llm.call_openai` e `llm.call_anthropic`, cada feature fica amarrada a um único provider.
- Nenhuma feature trata o erro que o SDK levanta, e ele chega ao cliente como um `500` sem explicação.

### 4. Para trocar o modelo de uma feature, é preciso mudar o código e reconstruir a aplicação

Para demonstrar, mudei a aplicação temporariamente, trocando o modelo da extração (F4) do grande para o pequeno. A linha 11 de `app/helpdesk/config.py` passou a ser `EXTRACTION_MODEL = "gpt-fake-mini"`. Desfiz a mudança antes de marcar a tag `v1-coupled`. Depois da edição:

```bash
docker compose up -d --build --wait app
curl -s -X POST localhost:8000/tickets/extraction -H 'content-type: application/json' -d '{"ticket_id":"TK-00002","text":"Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065. Sou cliente da loja há bastante tempo. Fico no aguardo de uma solução."}'
```

Não há outro jeito de trocar o modelo: é preciso editar o código, reconstruir a imagem e recriar o container da aplicação. O ID do container mudou de `da764acc3068` para `49af50919a4b`, e isso levou 8 s. Depois, o `/admin/calls` registrou a chamada no `gpt-fake-mini`, e a resposta virou `{"ticket_id":"TK-00002","order_number":"#530720","product":null}`. O modelo pequeno pegou o número da nota fiscal (530720) no lugar do número do pedido (605065).

A troca também foi pega pelos testes que conferem se as respostas continuam iguais às da v1 (ver Como rodar): 3 testes falharam, todos da extração (`f4_tk00002`, `f4_tk00007` e `f4_tk00030`), e os outros 15 passaram.

A causa está em [`app/helpdesk/config.py`](app/helpdesk/config.py). Nas linhas 10 a 13, o nome do modelo de cada feature está escrito no código, e nas linhas 3 e 4 a própria aplicação lê as chaves dos providers. Em [`app/helpdesk/llm.py`](app/helpdesk/llm.py), linhas 3 a 9, há uma biblioteca e um cliente para cada fornecedor. Trocar o modelo exige um novo deploy da aplicação. Trocar o provider de uma feature exige ainda mudar a função chamada (`call_openai` ou `call_anthropic`), porque cada fornecedor devolve o texto num campo diferente da resposta.

## Como rodar

Subir o ambiente:

```bash
cp .env.example .env && docker compose up -d --build --wait
```

Os testes de caracterização gravam o que a aplicação responde hoje e conferem se ela continua respondendo igual. Eles permitem reorganizar o código com a garantia de que, para quem usa, nada mudou. Rodam com um comando, em Python 3.12 via [uv](https://docs.astral.sh/uv/), contra a aplicação no compose:

```bash
uv run --no-project --python 3.12 --with-requirements tests/characterization/requirements.txt pytest -p no:cacheprovider tests/characterization
```

Os testes zeram o provider simulado e repetem, pela borda, 17 requisições cujas respostas foram gravadas na v1, em `tests/characterization/cases/`. Cada teste exige o mesmo código de resposta e o mesmo conteúdo, campo a campo. Os casos são:

- F1: cinco tickets, que passam por todas as categorias e prioridades.
- F2: dois tickets, com o texto inteiro da sugestão.
- F4: quatro tickets (pedido com nota fiscal no texto, pedido com produto, só produto, e nenhum dos dois).
- F3: o período de 01/08 a 02/08, com 274 tickets em dois lotes. O mês inteiro não cabe nos 30 s da borda na v1.
- Pelo menos um caso de entrada inválida (`422`) por feature.

Tudo leva cerca de 1 minuto.
