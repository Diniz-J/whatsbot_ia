# whatsbot_ia

Plataforma de atendimento automatizado no WhatsApp para pequenos negocios
(restaurante, escola, clinica). Um produto, dois tiers de atendimento no mesmo
codigo, escolhidos por configuracao de cada cliente (tenant):

- **rules** — bot deterministico por regras. Barato, previsivel, sem alucinacao.
- **llm** — hibrido: LLM entende a mensagem em linguagem natural, mas sempre
  aterrado nos dados reais do negocio (preco, horario, disponibilidade vem da
  base/ferramenta, nunca da cabeca do modelo).

O tier "rules" e o hibrido com o modulo de LLM desligado. Trocar de um para o
outro e virar uma flag na configuracao do tenant — nao ha migracao nem repo
separado. Isso viabiliza o upsell: cliente comeca no rules e sobe para llm.

## Stack

- **Backend:** Python + Django + Django REST Framework
- **Fila:** Celery + Redis (outbound, processamento de inbound, retries)
- **Banco:** PostgreSQL
- **Canal:** WhatsApp Cloud API (oficial da Meta)
- **Admin:** Django Admin + tema Unfold (back-office por cliente)

Decisao de framework e tema registrada em [DESIGN.md](DESIGN.md).

## Status

A borda (entrada e saida), o catalogo e os dois tiers de atendimento estao de
pe. O que falta e `reservas`, `metricas` e a automacao de provisionamento (ver
abaixo).

| Fatia | O que entrega |
|---|---|
| 0 — fundacao | `Tenant`, `Configuracao`, `Usuario` e o escopo por cliente no admin |
| 1 — borda de entrada | webhook confere assinatura HMAC e numero de destino, grava a entrega crua de forma idempotente e enfileira; o processamento normaliza em contato, conversa e mensagem |
| 2a — borda de saida | envio de texto e de template pela fila; a janela de 24h decide qual dos dois e permitido; a retentativa distingue falha transitoria de permanente; um canal em memoria roda sem tocar na Meta |
| 2b — status e varredura | os callbacks (`sent`/`delivered`/`read`/`failed`) atualizam a mensagem e gravam a categoria de cobranca da Meta; uma varredura destrava o que ficou preso (envio reservado por worker morto, entrega cujo enfileiramento se perdeu) |
| catalogo | cardapio por categoria, preco, disponibilidade e horario (inclusive faixa que passa da meia-noite), com back-office para o dono editar. `catalogo/services.py` e a fonte unica dessas respostas — o que o invariante 2 exige |
| `RuleResponder` | atende por regra: saudacao, cardapio, preco de item, horario e um fallback que oferece gente. Tudo que afirma sai de `catalogo/services.py`; item sem preco cadastrado recebe "nao tenho o preco aqui", nao um numero |
| `LLMResponder` | tier hibrido: o modelo entende linguagem natural, mas preco, horario e disponibilidade saem das mesmas funcoes de `catalogo/services.py` (teste confere a identidade objeto a objeto). O `tenant_id` e injetado do contexto, nunca via schema, para texto de cliente final nao alcancar catalogo alheio. Falha do modelo cai no tier de regra em vez de deixar sem resposta |

Trocar de tier e mudar um unico campo no admin (`Configuracao.responder`) — sem
migracao e sem repo separado.

Endpoint do webhook: `POST /webhook/whatsapp/` (e `GET` para a verificacao da
Meta).

### O que ainda nao existe

- Os apps `reservas` e `metricas` estao vazios. O custo ja fica gravado na
  mensagem — `tokens_entrada`/`tokens_saida` ao lado da categoria de cobranca
  da Meta —, entao `metricas` ja tem as duas fontes de custo que precisava.
- A varredura da fatia 2b depende de um processo `celery beat` no ar; sem ele o
  agendamento e inerte.
- Provisionamento por cliente (template de stack, migrate, rotacao de secret)
  ainda e manual — e o trabalho que a topologia escolhida cria (DESIGN secao 8).

## Estrutura

```
config/              settings, urls, celery, wsgi/asgi
apps/
  common/            base models, mixins de escopo (tenant), permissions
  tenants/           Tenant + Configuracao (responder, credenciais WABA, plano)
  canal/             adaptador de canal (a borda); whatsapp/ com HMAC, templates
  conversas/         Contato, Conversa, Mensagem, EventoWebhook, janela de 24h
  core/              orquestracao: evento -> tenant -> responder -> canal (+ tasks)
  responder/         o plugavel: base, rules, llm/, registry
  catalogo/          cardapio, itens, preco, horario (a fonte da verdade)
  reservas/          reserva/pedido + disponibilidade
  metricas/          custo por mensagem e por token, por tenant
tests/
```

## Desenvolvimento

Requer Python 3.13 e [uv](https://docs.astral.sh/uv/). Configuracao via
variaveis de ambiente — copie `.env.example` para `.env` e preencha. As
credenciais WABA de cada cliente ficam no banco (por tenant), nao no `.env`.

```bash
uv sync                                  # cria .venv e instala do uv.lock
cp .env.example .env                     # e preencha DJANGO_SECRET_KEY
docker compose up -d                     # postgres + redis
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver        # admin em /painel/ (ver ADMIN_URL)
uv run celery -A config worker -l info   # em outro terminal
```

Qualidade, o mesmo que o CI roda:

```bash
uv run ruff check . && uv run ruff format --check .
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
uv run pytest
```
