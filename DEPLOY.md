# DEPLOY — whatsbot_ia

Como subir a plataforma e provisionar clientes na topologia B (DESIGN.md
secao 8): uma stack e um banco por cliente, na mesma VPS, atras de um proxy
reverso com certificado wildcard. Este documento e o nivel de host; o nivel de
aplicacao (popular `Tenant`/`Configuracao`/admin) e o `manage.py
provisionar_cliente`, chamado pelo `scripts/provisionar.sh`.

## 1. Forma

```
                      Caddy (wildcard TLS, DNS-01)
                      *.whatsbot.exemplo.com
                     /            |             \
          cantina.  …        clinica. …      escola. …
             :8001              :8002           :8003
        stack cantina       stack clinica    stack escola
      web+worker+beat      web+worker+beat  web+worker+beat
         banco cantina       banco clinica    banco escola
```

- **Um host por cliente.** Cada cliente tem um subdominio, uma stack e um
  banco. O webhook do cliente e `https://<cliente>.whatsbot.exemplo.com/webhook/whatsapp/`;
  o `phone_number_id` no payload e conferencia, nao roteamento (invariante 3).
- **Uma stack** por cliente: um processo web (gunicorn, WSGI), um worker Celery
  e um `celery beat`. Sem o beat, a varredura nao roda e o que trava fica
  preso (ver `varrer_pendentes`).
- **Um banco** por cliente, no mesmo Postgres. O isolamento que importa e o de
  banco, onde mora o dado sensivel.
- **Um `.env`** por cliente, com o `DATABASE_URL` apontando para o banco dele.
  As credenciais WABA NAO ficam no `.env`: ficam na `Configuracao`, no banco
  (DESIGN.md secao 8).

## 2. Pre-requisitos do host

- PostgreSQL 16, Redis 7 (ver `docker-compose.yml` para dev).
- `uv` para rodar a aplicacao.
- Caddy 2 como proxy reverso.
- Um provedor de DNS com API, para o Caddy emitir o certificado wildcard por
  desafio DNS-01 (wildcard nao sai por HTTP-01).

## 3. Subir um cliente novo

Com o `.env` do cliente carregado (um ambiente por cliente):

1. **Provisionar banco e cliente** — cria o banco, aplica as migrations e
   popula `Tenant`/`Configuracao`/admin. Idempotente:

   ```bash
   export WHATSAPP_ACCESS_TOKEN=...        # token WABA do cliente
   export PROVISIONAR_ADMIN_SENHA=...      # opcional; sem ele, uma e gerada
   ./scripts/provisionar.sh \
     --slug cantina --nome "Cantina do Ze" --tier llm \
     --phone-number-id 5511999999999 --admin-user ze --admin-email ze@cantina.com
   ```

   Ver `scripts/README.md` para `DATABASE_URL`/`ADMIN_DATABASE_URL`.

2. **Checar a configuracao de producao** — recusa `.env` sem as credenciais do
   webhook e confere o hardening:

   ```bash
   uv run python manage.py check --deploy
   ```

3. **Subir a stack** do cliente (exemplo; adapte a sua supervisao — systemd,
   etc.). Cada cliente numa porta propria:

   ```bash
   uv run gunicorn config.wsgi:application --bind 127.0.0.1:8001
   uv run celery -A config worker -l info
   uv run celery -A config beat -l info
   ```

4. **Rotear no Caddy** — adicionar o bloco do cliente ao `Caddyfile` (ver
   `deploy/Caddyfile`), apontando o subdominio para a porta da stack, e
   recarregar:

   ```bash
   caddy reload --config /etc/caddy/Caddyfile
   ```

5. **Cadastrar o webhook na Meta** — URL
   `https://cantina.whatsbot.exemplo.com/webhook/whatsapp/`, com o
   `WHATSAPP_WEBHOOK_VERIFY_TOKEN` do `.env` do cliente.

## 4. Checklist de producao

Por cliente, no `.env`:

- `SECURE_SSL=True` — HSTS, cookie seguro, redirect https (o Caddy termina o
  TLS e repassa `X-Forwarded-Proto`).
- `ADMIN_URL` fora do `/admin/` padrao; proteger com 2FA, rate limit e, se
  possivel, allowlist de IP.
- `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS` com o subdominio do cliente,
  `CSRF_TRUSTED_ORIGINS` com a origem https dele.
- `celery beat` no ar — sem ele a varredura e inerte.
- `LLM_TETO_TOKENS_MES` medido com `manage.py metricas_resumo` antes de ligar.

## 5. Backup e rotacao

- **Backup por banco**, com restore testado por cliente (um `pg_dump` por
  banco, nao um dump do cluster inteiro).
- **Rotacao do access token** WABA: ate a automacao existir, e um
  reprovisionamento com o novo `WHATSAPP_ACCESS_TOKEN` exportado (o
  `provisionar_cliente` atualiza o token sem recriar nada). O token fica em
  texto na `Configuracao` — cifrar em repouso antes do primeiro cliente
  pagante (TODO no modelo).
