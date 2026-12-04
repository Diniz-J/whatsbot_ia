#!/usr/bin/env bash
# Bootstrap de um cliente na topologia B (DESIGN.md secao 8): o nivel de host.
# Garante o banco do cliente, aplica as migrations e chama o seed de aplicacao
# (manage.py provisionar_cliente). Idempotente: rodar de novo nao recria o
# banco nem duplica o cliente.
#
# A instancia e um banco por cliente, entao cada cliente tem seu proprio
# ambiente (um .env por cliente) com o DATABASE_URL apontando para o banco
# dele. Carregue esse ambiente antes de chamar este script.
#
# Variaveis exigidas:
#   DATABASE_URL        conexao da instancia, ja apontando para o banco do cliente
#   ADMIN_DATABASE_URL  conexao de manutencao (ex: banco 'postgres') com permissao
#                       de criar banco; usada so para o CREATE DATABASE
#
# Uso:
#   ./scripts/provisionar.sh --slug cantina --nome "Cantina do Ze" --tier llm \
#       --phone-number-id 5511999999999 --admin-user ze --admin-email ze@cantina.com
#
# Todos os argumentos sao repassados inteiros ao provisionar_cliente; o token e
# a senha do admin vem por variavel de ambiente, nunca por argumento (ver o
# comando). Veja scripts/README.md.

set -euo pipefail

: "${DATABASE_URL:?defina DATABASE_URL (banco do cliente)}"
: "${ADMIN_DATABASE_URL:?defina ADMIN_DATABASE_URL (conexao de manutencao)}"

# Nome do banco: ultimo segmento do caminho do DATABASE_URL, sem query string.
banco="$(printf '%s' "$DATABASE_URL" | sed -E 's#.*/([^/?]+).*#\1#')"

# So identificador simples. Fecha a interpolacao do nome no SQL abaixo (DDL de
# CREATE DATABASE nao aceita parametro) e pega um DATABASE_URL malformado cedo.
if ! printf '%s' "$banco" | grep -qE '^[A-Za-z0-9_]+$'; then
  echo "Nome de banco invalido ou ausente em DATABASE_URL: '$banco'" >&2
  exit 1
fi

# CREATE DATABASE nao tem IF NOT EXISTS, entao a checagem e explicita. Corre na
# conexao de manutencao, nao no DATABASE_URL, que aponta para um banco que pode
# ainda nao existir.
existe="$(psql "$ADMIN_DATABASE_URL" -tAc "SELECT 1 FROM pg_database WHERE datname = '$banco'")"
if [ "$existe" = "1" ]; then
  echo "Banco ja existe: $banco"
else
  echo "Criando banco: $banco"
  psql "$ADMIN_DATABASE_URL" -c "CREATE DATABASE \"$banco\""
fi

# Migrations e seed rodam na conexao do cliente (DATABASE_URL).
echo "Aplicando migrations"
uv run python manage.py migrate --noinput

echo "Provisionando cliente"
uv run python manage.py provisionar_cliente "$@"

echo "Pronto: $banco provisionado."
