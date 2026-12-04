"""Popula um cliente na instancia: `Tenant`, `Configuracao` e o admin dele.

E o nivel de aplicacao do provisionamento (DESIGN.md secao 8): roda dentro de
uma instancia ja migrada e deixa o cliente pronto para atender. Criar o banco,
rodar o `migrate` e subir a stack sao o nivel de host, feitos pelo script de
bootstrap antes deste comando.

Idempotente de proposito: re-rodar com os mesmos dados nao duplica nada e so
atualiza o que foi informado. O que nao vier no argumento fica como esta — um
re-provisionamento parcial nao pode reverter em silencio o tier ou o numero de
um cliente que ja atende.

Segredo nao entra por argumento, para nao vazar no historico do shell nem num
`ps`: o access token do WhatsApp vem de `WHATSAPP_ACCESS_TOKEN` e a senha do
admin, de `PROVISIONAR_ADMIN_SENHA` (sem ela, uma senha aleatoria e gerada e
impressa uma unica vez).
"""

import os
import secrets

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from apps.tenants.models import Configuracao, Tenant

# Nome das variaveis de ambiente que carregam segredo. Fixas para o script de
# bootstrap saber o que exportar antes de chamar o comando.
ENV_TOKEN = "WHATSAPP_ACCESS_TOKEN"
ENV_SENHA_ADMIN = "PROVISIONAR_ADMIN_SENHA"


class Command(BaseCommand):
    help = "Provisiona um cliente (tenant, configuracao e admin) nesta instancia."

    def add_arguments(self, parser):
        parser.add_argument("--slug", required=True, help="Identificador unico do cliente.")
        parser.add_argument(
            "--nome",
            help="Nome do negocio. Obrigatorio ao criar; ignorado num cliente que ja existe.",
        )
        parser.add_argument(
            "--tier",
            choices=Configuracao.Tier.values,
            help="Tier de atendimento. Ao criar, o padrao e 'rules'; omitido, mantem o atual.",
        )
        parser.add_argument(
            "--phone-number-id",
            help="Phone number id da Cloud API. Resolve o cliente no webhook.",
        )
        parser.add_argument("--waba-id", help="WhatsApp Business Account id.")
        parser.add_argument(
            "--admin-user",
            help="Cria ou garante um usuario de back-office para o cliente (is_staff).",
        )
        parser.add_argument("--admin-email", default="", help="E-mail do usuario admin.")

    @transaction.atomic
    def handle(self, *args, **opcoes):
        tenant, criado_tenant = self._upsert_tenant(opcoes["slug"], opcoes["nome"])
        self._upsert_configuracao(
            tenant,
            tier=opcoes["tier"],
            phone_number_id=opcoes["phone_number_id"],
            waba_id=opcoes["waba_id"],
        )
        if opcoes["admin_user"]:
            self._upsert_admin(opcoes["admin_user"], opcoes["admin_email"], tenant)

        verbo = "criado" if criado_tenant else "atualizado"
        self.stdout.write(self.style.SUCCESS(f"Cliente {verbo}: {tenant.slug}"))

    def _upsert_tenant(self, slug: str, nome: str | None) -> tuple[Tenant, bool]:
        tenant = Tenant.objects.filter(slug=slug).first()
        if tenant is None:
            if not nome:
                raise CommandError("--nome e obrigatorio ao criar um cliente.")
            return Tenant.objects.create(slug=slug, nome=nome), True

        # Cliente ja existe: so o nome informado atualiza, e o cliente volta a
        # ativo (reprovisionar um cliente desativado e religar o atendimento).
        if nome:
            tenant.nome = nome
        tenant.ativo = True
        tenant.save()
        return tenant, False

    def _upsert_configuracao(
        self,
        tenant: Tenant,
        *,
        tier: str | None,
        phone_number_id: str | None,
        waba_id: str | None,
    ) -> Configuracao:
        config, criada = Configuracao.objects.get_or_create(tenant=tenant)

        if tier is not None:
            config.responder = tier
        elif criada:
            # Sem --tier num cliente novo, o padrao conservador e a regra: nao
            # ligar a IA (e o gasto de token) sem alguem pedir.
            config.responder = Configuracao.Tier.RULES

        if phone_number_id is not None:
            config.whatsapp_phone_number_id = phone_number_id
        if waba_id is not None:
            config.whatsapp_business_account_id = waba_id

        token = os.environ.get(ENV_TOKEN)
        if token:
            config.whatsapp_access_token = token

        # full_clean pega o tier fora do choices e o resto das regras do modelo
        # antes de ir ao banco; o IntegrityError cobre a corrida no unique do
        # phone number id, que a validacao sozinha nao fecha.
        try:
            config.full_clean()
            config.save()
        except ValidationError as erro:
            raise CommandError(f"Configuracao invalida: {erro.messages}") from erro
        except IntegrityError as erro:
            raise CommandError(
                f"phone number id ja usado por outro cliente: {phone_number_id}"
            ) from erro
        return config

    def _upsert_admin(self, username: str, email: str, tenant: Tenant) -> None:
        Usuario = get_user_model()
        usuario, criado = Usuario.objects.get_or_create(
            username=username,
            defaults={"email": email, "tenant": tenant, "is_staff": True},
        )
        if not criado:
            # Usuario ja existe: garante o vinculo e o acesso ao back-office, e
            # atualiza o e-mail so quando informado.
            usuario.tenant = tenant
            usuario.is_staff = True
            if email:
                usuario.email = email
            usuario.save()
            self.stdout.write(f"Admin ja existia, vinculo garantido: {username}")
            return

        senha = os.environ.get(ENV_SENHA_ADMIN)
        gerada = senha is None
        if gerada:
            senha = secrets.token_urlsafe(16)
        usuario.set_password(senha)
        usuario.save()

        if gerada:
            # Impressa uma unica vez: a operacao copia e troca no primeiro login.
            self.stdout.write(self.style.WARNING(f"Senha gerada para {username}: {senha}"))
