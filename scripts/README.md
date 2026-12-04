# scripts

Ferramental de operacao da plataforma. Ver DESIGN.md secao 8 para a topologia.

## provisionar.sh

Sobe um cliente na topologia B (um banco por cliente): cria o banco, aplica as
migrations e popula o cliente (`Tenant`, `Configuracao`, admin). Idempotente:
rodar de novo nao recria o banco nem duplica o cliente.

### Ambiente

Carregue o `.env` do cliente antes de chamar (um ambiente por cliente). O
script exige:

| Variavel | Para que |
|---|---|
| `DATABASE_URL` | Conexao da instancia, apontando para o banco do cliente. Migrations e seed rodam aqui. |
| `ADMIN_DATABASE_URL` | Conexao de manutencao (ex: banco `postgres`) com permissao de criar banco. Usada so para o `CREATE DATABASE`. |

Segredos nunca entram por argumento (ficariam no historico do shell e num
`ps`). Exporte antes de chamar, quando aplicavel:

| Variavel | Para que |
|---|---|
| `WHATSAPP_ACCESS_TOKEN` | Access token WABA do cliente, gravado na `Configuracao`. |
| `PROVISIONAR_ADMIN_SENHA` | Senha do admin criado. Ausente, uma aleatoria e gerada e impressa uma vez. |

### Uso

```bash
./scripts/provisionar.sh \
  --slug cantina \
  --nome "Cantina do Ze" \
  --tier llm \
  --phone-number-id 5511999999999 \
  --admin-user ze --admin-email ze@cantina.com
```

Os argumentos sao repassados inteiros ao `manage.py provisionar_cliente`; veja
`--help` do comando para a lista completa.
