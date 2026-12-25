"""Blocos de gasto (essencial ou não essencial) e painel por bloco nas finanças (docs/contratos.md)."""

from datetime import date

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from nucleo import services
from nucleo.models import Categoria

Usuario = get_user_model()


def _cliente(usuario):
    c = APIClient()
    c.force_authenticate(usuario)
    return c


@pytest.mark.django_db
def test_categoria_nasce_com_bloco_e_aparece_na_api(casa_financas):
    household, breno, _, _ = casa_financas
    resp = _cliente(breno).post(
        f"/api/financas/households/{household.pk}/categorias/",
        {"nome": "Supermercado", "bloco": "essencial"},
        format="json",
    )

    assert resp.status_code == 201
    assert resp.json()["bloco"] == "essencial"


@pytest.mark.django_db
def test_bloco_fora_das_escolhas_e_recusado(casa_financas):
    household, breno, _, _ = casa_financas
    resp = _cliente(breno).post(
        f"/api/financas/households/{household.pk}/categorias/",
        {"nome": "Roupas", "bloco": "luxo"},
        format="json",
    )

    assert resp.status_code == 422


@pytest.mark.django_db
def test_patch_muda_o_bloco_da_categoria(casa_financas):
    household, breno, _, _ = casa_financas
    categoria = services.criar_categoria(household, nome="Roupas")

    resp = _cliente(breno).patch(
        f"/api/financas/households/{household.pk}/categorias/{categoria.pk}/",
        {"bloco": "nao_essencial"},
        format="json",
    )

    assert resp.status_code == 200
    assert resp.json()["bloco"] == "nao_essencial"
    categoria.refresh_from_db()
    assert categoria.bloco == "nao_essencial"


@pytest.mark.django_db
def test_patch_de_categoria_de_outro_household_da_404(casa_financas, db):
    household, breno, _, _ = casa_financas
    outro = services.criar_household(Usuario.objects.create_user("outra", password="senha-forte-123"), nome="Outra")
    categoria = services.criar_categoria(outro, nome="Farmácia")

    resp = _cliente(breno).patch(
        f"/api/financas/households/{household.pk}/categorias/{categoria.pk}/",
        {"bloco": "essencial"},
        format="json",
    )

    assert resp.status_code == 404


@pytest.mark.django_db
def test_lancamento_grava_categoria_em_todas_as_parcelas(casa_financas):
    household, breno, _, cartao = casa_financas
    categoria = services.criar_categoria(household, nome="Supermercado", bloco="essencial")

    criados = services.criar_lancamento(
        cartao,
        descricao="Compra grande",
        valor_centavos=30000,
        data_compra=date(2026, 9, 10),
        n_parcelas=3,
        por=breno,
        categoria=categoria,
    )

    assert [lc.categoria_id for lc in criados] == [categoria.pk] * 3


@pytest.mark.django_db
def test_lancamento_com_categoria_de_outro_household_e_recusado(casa_financas, db):
    household, breno, _, cartao = casa_financas
    outro = services.criar_household(Usuario.objects.create_user("outra2", password="senha-forte-123"), nome="Outra")
    categoria_alheia = services.criar_categoria(outro, nome="Farmácia")

    with pytest.raises(services.ErroDeNegocio):
        services.criar_lancamento(
            cartao,
            descricao="Remédio",
            valor_centavos=1000,
            data_compra=date(2026, 9, 10),
            n_parcelas=1,
            por=breno,
            categoria=categoria_alheia,
        )


@pytest.mark.django_db
def test_api_lancamento_aceita_categoria_id_e_devolve_o_campo(casa_financas):
    household, breno, _, cartao = casa_financas
    categoria = services.criar_categoria(household, nome="Farmácia", bloco="essencial")

    resp = _cliente(breno).post(
        f"/api/financas/households/{household.pk}/lancamentos/",
        {
            "cartao_id": cartao.pk,
            "descricao": "Remédio",
            "valor_centavos": 4500,
            "data_compra": "2026-09-10",
            "categoria_id": categoria.pk,
        },
        format="json",
    )

    assert resp.status_code == 201
    assert resp.json()["results"][0]["categoria_id"] == categoria.pk


@pytest.mark.django_db
def test_api_lancamento_com_categoria_alheia_da_422(casa_financas, db):
    household, breno, _, cartao = casa_financas
    outro = services.criar_household(Usuario.objects.create_user("outra3", password="senha-forte-123"), nome="Outra")
    alheia = services.criar_categoria(outro, nome="Farmácia")

    resp = _cliente(breno).post(
        f"/api/financas/households/{household.pk}/lancamentos/",
        {
            "cartao_id": cartao.pk,
            "descricao": "Remédio",
            "valor_centavos": 4500,
            "data_compra": "2026-09-10",
            "categoria_id": alheia.pk,
        },
        format="json",
    )

    assert resp.status_code == 422


@pytest.mark.django_db
def test_resumo_soma_por_bloco_e_ranqueia_top_categorias(casa_financas):
    household, breno, _, cartao = casa_financas
    mercado = services.criar_categoria(household, nome="Supermercado", bloco="essencial")
    roupas = services.criar_categoria(household, nome="Roupas", bloco="nao_essencial")
    services.criar_categoria(household, nome="Sem bloco")
    services.criar_lancamento(cartao, "Mercado", 40000, date(2026, 9, 15), 1, por=breno, categoria=mercado)
    services.criar_lancamento(cartao, "Camisa", 15000, date(2026, 9, 15), 1, por=breno, categoria=roupas)
    services.criar_lancamento(cartao, "Avulso", 5000, date(2026, 9, 15), 1, por=breno)

    resumo = services.resumo_financas(breno, household, mes="2026-09")

    assert resumo["por_bloco"] == {"essencial": 40000, "nao_essencial": 15000, "sem_bloco": 5000}
    assert [t["nome"] for t in resumo["top_categorias"]] == ["Supermercado", "Roupas"]
    assert resumo["top_categorias"][0] == {
        "categoria_id": mercado.pk,
        "nome": "Supermercado",
        "bloco": "essencial",
        "total": 40000,
    }


@pytest.mark.django_db
def test_painel_por_bloco_respeita_visibilidade(casa_financas):
    from nucleo.models import Lancamento

    household, breno, paloma, cartao = casa_financas
    mercado = services.criar_categoria(household, nome="Supermercado", bloco="essencial")
    services.criar_lancamento(
        cartao,
        "Presente secreto",
        9000,
        date(2026, 9, 15),
        1,
        por=breno,
        visibilidade=Lancamento.Visibilidade.PRIVADO,
        categoria=mercado,
    )

    assert services.resumo_financas(breno, household, mes="2026-09")["por_bloco"]["essencial"] == 9000
    assert services.resumo_financas(paloma, household, mes="2026-09")["por_bloco"]["essencial"] == 0


@pytest.mark.django_db
def test_categoria_bloco_invalido_e_erro_de_negocio(casa_financas):
    household, _, _, _ = casa_financas
    with pytest.raises(services.ErroDeNegocio):
        services.criar_categoria(household, nome="X", bloco="luxo")
    assert Categoria.objects.filter(household=household).count() == 0
