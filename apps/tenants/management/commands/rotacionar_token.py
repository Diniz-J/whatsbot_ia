"""Troca o access token WABA de um cliente existente, sem tocar no resto.

Rotacao e operacao estreita e frequente, separada do provisionamento de
proposito: diferente do `provisionar_cliente`, este comando recusa um slug que
nao existe em vez de criar, para uma rotacao com slug errado nao fazer nascer
um cliente vazio. O token vem do ambiente, nunca por argumento (ficaria no
historico do shell e num `ps`).
"""

import os

from django.core.management.base import BaseCommand, CommandError

from apps.tenants.models import Configuracao, Tenant

ENV_TOKEN = "WHATSAPP_ACCESS_TOKEN"


class Command(BaseCommand):
    help = "Troca o access token WABA de um cliente existente."

    def add_arguments(self, parser):
        parser.add_argument("--slug", required=True, help="Identificador do cliente.")

    def handle(self, *args, **opcoes):
        token = os.environ.get(ENV_TOKEN)
        if not token:
            raise CommandError(f"Defina {ENV_TOKEN} com o novo token antes de rotacionar.")

        try:
            tenant = Tenant.objects.get(slug=opcoes["slug"])
        except Tenant.DoesNotExist as erro:
            raise CommandError(f"Cliente nao encontrado: {opcoes['slug']}") from erro

        try:
            config = tenant.configuracao
        except Configuracao.DoesNotExist as erro:
            raise CommandError(
                f"Cliente sem configuracao; provisione antes de rotacionar: {opcoes['slug']}"
            ) from erro

        config.whatsapp_access_token = token
        config.save()
        self.stdout.write(self.style.SUCCESS(f"Token rotacionado: {tenant.slug}"))
