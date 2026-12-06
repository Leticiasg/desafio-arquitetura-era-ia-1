# 0003. Usar um Postgres só para o gateway guardar as chaves virtuais

- Status: aceita
- Data: 2026-12-05
- Nível: solução

## Contexto

A aplicação não pode mais ter as chaves da OpenAI e da Anthropic. Ela precisa falar com o gateway usando uma chave do próprio gateway. Além disso, o gateway precisa ter pelo menos uma chave com orçamento (budget) e uma com limite de requisições, e as chaves têm que existir assim que o ambiente sobe, sem nenhum passo manual.

O gateway escolhido é o LiteLLM Proxy, na imagem `ghcr.io/berriai/litellm:v1.102.1`. Nele, chaves virtuais, orçamentos e gasto por chave só existem com um banco Postgres configurado em `database_url`. Sem banco, a única chave disponível é a `master_key`, que é a chave de administração e permite criar e apagar chaves, mudar modelos e ver gastos.

## Opções consideradas

1. Sem banco: a aplicação usa a `master_key`.
2. Postgres e um serviço extra, que roda uma vez para criar as chaves e termina.
3. Postgres, com as chaves criadas pelo próprio container do gateway, na subida.

## Decisão

Opção 3. O compose ganha um serviço, `gateway-db` (`postgres:16.11-alpine`), usado só pelo gateway.

O gateway não roda direto o comando da imagem. Ele roda `gateway/start.py`, que:

1. sobe o LiteLLM;
2. espera o `/health/liveliness` responder;
3. cria por `/key/generate` as chaves virtuais cujos valores estão no `.env`, mantendo as que já existem;
4. só então marca o container como saudável.

Assim, `docker compose up -d --build --wait` deixa tudo pronto, e a aplicação só sobe depois que a chave dela existe.

A opção 1 foi descartada por dois motivos: daria à aplicação poder de administrador sobre o gateway, e não atende o orçamento por chave. A opção 2 resolve o mesmo problema com um serviço a mais para justificar e operar.

## Consequências

- A aplicação recebe só `GATEWAY_URL` e `GATEWAY_API_KEY`. As chaves dos providers e a `master_key` ficam só no serviço `gateway`.
- A subida fica mais lenta: nas medições feitas, de 26 s a 40 s até o gateway ficar saudável, por causa da preparação do banco pelo LiteLLM.
- Não há volume nomeado para o banco: depois de um `docker compose down`, a próxima subida começa com um banco vazio e recria as chaves a partir do `.env`. O gasto acumulado por chave se perde nesse momento, o que serve para um ambiente local e precisaria mudar em produção.
- O log do gateway mostra uma linha `Key not found in database` na primeira subida. É a consulta que o `start.py` faz antes de criar a chave, e não é um erro.
- Os valores das chaves no `.env.example` só servem para o ambiente local.

## Evidência

```bash
docker compose up -d --build --wait
docker compose logs gateway | grep chave        # "chave helpdesk-app: criada" (ou "já existe" depois de reiniciar)
docker compose config | grep -A4 "^  app:"      # o app não recebe env_file nem chaves de provider
```
