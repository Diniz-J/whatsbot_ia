"""Testa o comando que rotaciona o access token WABA de um cliente.

A rotacao troca so o token e recusa o que poderia corromper o dado: cliente
inexistente (nao cria), sem token no ambiente, cliente sem configuracao.
"""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.tenants.models import Configuracao, Tenant

pytestmark = pytest.mark.django_db


def test_rotaciona_token_sem_tocar_no_resto(restaurante, monkeypatch):
    config = restaurante.configuracao
    config.whatsapp_access_token = "token-antigo"
    config.responder = Configuracao.Tier.LLM
    config.save()

    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "token-novo")
    call_command("rotacionar_token", slug=restaurante.slug)

    config.refresh_from_db()
    assert config.whatsapp_access_token == "token-novo"
    # O resto fica como estava.
    assert config.responder == Configuracao.Tier.LLM
    assert config.whatsapp_phone_number_id == "111"


def test_recusa_cliente_inexistente_e_nao_cria(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "token-novo")
    with pytest.raises(CommandError, match="nao encontrado"):
        call_command("rotacionar_token", slug="fantasma")
    assert not Tenant.objects.filter(slug="fantasma").exists()


def test_recusa_sem_token_no_ambiente(restaurante, monkeypatch):
    monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN", raising=False)
    with pytest.raises(CommandError, match="WHATSAPP_ACCESS_TOKEN"):
        call_command("rotacionar_token", slug=restaurante.slug)


def test_recusa_cliente_sem_configuracao(monkeypatch):
    Tenant.objects.create(nome="Sem Config", slug="sem-config")
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "token-novo")
    with pytest.raises(CommandError, match="sem configuracao"):
        call_command("rotacionar_token", slug="sem-config")
