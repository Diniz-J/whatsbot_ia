"""Testa o comando que provisiona um cliente na instancia.

Cobre o nivel de aplicacao do provisionamento (DESIGN.md secao 8): criar e
reprovisionar sem duplicar nem reverter, e as recusas que protegem o dado.
"""

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.tenants.models import Configuracao, Tenant

pytestmark = pytest.mark.django_db


def test_cria_tenant_e_configuracao_com_tier_padrao():
    call_command("provisionar_cliente", slug="cantina", nome="Cantina do Ze")

    tenant = Tenant.objects.get(slug="cantina")
    assert tenant.nome == "Cantina do Ze"
    assert tenant.ativo is True
    assert tenant.configuracao.responder == Configuracao.Tier.RULES


def test_cria_com_tier_llm_e_phone_number_id():
    call_command(
        "provisionar_cliente",
        slug="clinica",
        nome="Clinica Sol",
        tier="llm",
        phone_number_id="999",
    )

    config = Tenant.objects.get(slug="clinica").configuracao
    assert config.responder == Configuracao.Tier.LLM
    assert config.whatsapp_phone_number_id == "999"


def test_reprovisionar_nao_duplica_e_mantem_tier_nao_informado():
    call_command("provisionar_cliente", slug="cantina", nome="Cantina do Ze", tier="llm")
    # Re-roda sem --tier: nao pode rebaixar para regra um cliente que ja usa IA.
    call_command("provisionar_cliente", slug="cantina")

    assert Tenant.objects.filter(slug="cantina").count() == 1
    assert Configuracao.objects.filter(tenant__slug="cantina").count() == 1
    assert Tenant.objects.get(slug="cantina").configuracao.responder == Configuracao.Tier.LLM


def test_reprovisionar_reativa_cliente_desativado():
    call_command("provisionar_cliente", slug="cantina", nome="Cantina do Ze")
    Tenant.objects.filter(slug="cantina").update(ativo=False)

    call_command("provisionar_cliente", slug="cantina")

    assert Tenant.objects.get(slug="cantina").ativo is True


def test_criar_sem_nome_e_recusado():
    with pytest.raises(CommandError, match="--nome"):
        call_command("provisionar_cliente", slug="cantina")


def test_phone_number_id_de_outro_cliente_e_recusado(restaurante):
    # A fixture `restaurante` ja ocupa o phone number id "111".
    with pytest.raises(CommandError):
        call_command(
            "provisionar_cliente",
            slug="clinica",
            nome="Clinica Sol",
            phone_number_id="111",
        )
    # A transacao nao pode deixar o tenant pela metade apos a recusa.
    assert not Tenant.objects.filter(slug="clinica").exists()


def test_token_vem_do_ambiente_nao_do_argumento(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "token-secreto")
    call_command("provisionar_cliente", slug="cantina", nome="Cantina do Ze")

    config = Tenant.objects.get(slug="cantina").configuracao
    assert config.whatsapp_access_token == "token-secreto"


def test_admin_criado_com_vinculo_e_senha_do_ambiente(monkeypatch):
    monkeypatch.setenv("PROVISIONAR_ADMIN_SENHA", "senha-de-teste-123")
    call_command(
        "provisionar_cliente",
        slug="cantina",
        nome="Cantina do Ze",
        admin_user="ze",
        admin_email="ze@cantina.com",
    )

    usuario = get_user_model().objects.get(username="ze")
    assert usuario.tenant.slug == "cantina"
    assert usuario.is_staff is True
    assert usuario.email == "ze@cantina.com"
    assert usuario.check_password("senha-de-teste-123")


def test_reprovisionar_admin_existente_garante_vinculo(restaurante, clinica):
    Usuario = get_user_model()
    # Usuario que hoje pertence a outro cliente e sera movido no reprovisionamento.
    Usuario.objects.create_user(username="ana", password="x", tenant=clinica)

    call_command(
        "provisionar_cliente",
        slug=restaurante.slug,
        admin_user="ana",
    )

    ana = Usuario.objects.get(username="ana")
    assert ana.tenant_id == restaurante.pk
    assert ana.is_staff is True


def test_reprovisionar_nao_zera_token_nem_phone_ja_definidos(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "token-inicial")
    call_command(
        "provisionar_cliente",
        slug="cantina",
        nome="Cantina do Ze",
        phone_number_id="555",
    )
    # Re-roda sem token no ambiente e sem --phone-number-id: um reprovisionamento
    # parcial nao pode apagar em silencio o que o cliente ja tem.
    monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN", raising=False)
    call_command("provisionar_cliente", slug="cantina")

    config = Tenant.objects.get(slug="cantina").configuracao
    assert config.whatsapp_access_token == "token-inicial"
    assert config.whatsapp_phone_number_id == "555"


def test_admin_sem_senha_no_ambiente_recebe_senha_gerada(monkeypatch):
    monkeypatch.delenv("PROVISIONAR_ADMIN_SENHA", raising=False)
    call_command(
        "provisionar_cliente",
        slug="cantina",
        nome="Cantina do Ze",
        admin_user="ze",
    )

    # Sem senha no ambiente, uma aleatoria e gerada: o admin loga, nao fica com
    # senha inutilizavel.
    assert get_user_model().objects.get(username="ze").has_usable_password()
