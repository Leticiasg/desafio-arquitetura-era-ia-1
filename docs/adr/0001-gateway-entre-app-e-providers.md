# 0001. Colocar um gateway LiteLLM Proxy entre a aplicação e os providers

- Status: aceita
- Data: 2026-12-05
- Nível: solução

## Contexto

Na v1, a aplicação chama a OpenAI e a Anthropic com o SDK de cada uma, guarda as chaves dos dois providers e escreve o nome dos modelos no código. O diagnóstico mediu as consequências: trocar o modelo de uma funcionalidade exige editar código e publicar uma nova imagem; quando um provider cai, as funcionalidades dele param, sem alternativa; e as novas tentativas acontecem escondidas no SDK (3 chamadas por erro, sem ninguém ter configurado).

Os requisitos pedem que as chaves dos providers fiquem fora da aplicação, que a troca de modelo seja só configuração, que existam chaves com orçamento e com limite de requisições, e que timeout, novas tentativas e fallback para o outro provider valham para toda funcionalidade.

## Opções consideradas

1. Resolver tudo na aplicação: um módulo que escolhe o provider, repete e troca de destino. A aplicação continua com as chaves dos providers, e orçamento por chave teria de ser escrito do zero.
2. Usar o LiteLLM como biblioteca dentro da aplicação. Unifica o formato, mas as chaves e os modelos continuam na aplicação, e trocar o modelo continua exigindo nova versão dela.
3. Um gateway separado, o LiteLLM Proxy, como um serviço do compose entre a aplicação e o provider simulado.

## Decisão

Opção 3, com a imagem `ghcr.io/berriai/litellm:v1.102.1`, a versão que o README do provider simulado diz ter testado.

Posição: a aplicação fala só com o gateway (`http://gateway:4000`), no formato Chat Completions da OpenAI, com uma chave virtual do próprio gateway. O gateway fala com cada provider no formato nativo dele. Nenhum outro serviço chama os providers.

O gateway concentra o que muda sem mudar a aplicação: qual modelo atende cada capacidade ([ADR 0002](0002-capacidades-logicas.md)), timeout, novas tentativas e fallback ([ADR 0004](0004-resiliencia-e-fallback.md)), e chaves, orçamentos e limites ([ADR 0005](0005-governanca-de-chaves.md)).

## Consequências

- A aplicação usa um único SDK (`openai`) apontado para o gateway, com as novas tentativas desligadas (`max_retries=0`). Retry configurado em dois lugares se multiplica; aqui ele existe só no gateway.
- O gateway precisa de um banco para as chaves virtuais ([ADR 0003](0003-banco-do-gateway.md)) e passa a ser um ponto único: se ele cair, nenhuma funcionalidade responde.
- A configuração do gateway (`gateway/config.yaml`) passa a ser o lugar onde se lê o comportamento de cada capacidade.

## Evidência

```bash
docker compose exec app env | grep -E "GATEWAY|FAKE"    # só GATEWAY_URL e GATEWAY_API_KEY
grep -rE "gpt-fake|claude-fake|FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY" app/    # vazio
```
