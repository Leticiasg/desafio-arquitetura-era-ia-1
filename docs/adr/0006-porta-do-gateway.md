# 0006. Publicar a porta do gateway só para a própria máquina

- Status: aceita
- Data: 2026-12-06
- Nível: software

## Contexto

O roteiro de governança precisa mostrar uma requisição recusada por orçamento e outra recusada por limite de requisições, com o `/admin/calls` provando que elas não chegaram ao provider. As chaves com esses limites não podem ser a da aplicação ([ADR 0005](0005-governanca-de-chaves.md)), e a borda (`localhost:8000`) só leva à aplicação. Sem publicar a porta, o gateway só é alcançável de dentro da rede do compose.

## Opções consideradas

1. Rodar o roteiro de dentro de um container, com `docker compose exec` e um script em Python (a imagem do gateway não tem `curl`).
2. Publicar a porta 4000 do gateway em todas as interfaces.
3. Publicar a porta 4000 só em `127.0.0.1`.

## Decisão

Opção 3: `127.0.0.1:4000:4000` no serviço `gateway` do `compose.yaml`. O roteiro fica com `curl`, como os outros comandos do README, e o gateway só é alcançado a partir da própria máquina.

## Consequências

- A aplicação continua chamando o gateway pela rede interna (`http://gateway:4000`); a porta publicada não muda nada para ela.
- Quem está na máquina consegue chamar o gateway direto, inclusive com a `master_key`, que fica no `.env`. É aceitável num ambiente local; em produção, o gateway não seria exposto assim.

## Evidência

```bash
docker compose port gateway 4000    # 127.0.0.1:4000
```
