"""Projetos pela API (#142): criar e editar passam pelos serviços; `inicio` segue gravável (decisão de 09/12/2026)."""

from datetime import date

import pytest

from nucleo import services
from nucleo.models import Area, Projeto
from nucleo.tests.apoio import novo_projeto

ROTA = "/api/projetos/"


@pytest.fixture
def educacao(usuario):
    services.perfil_de(usuario)
    return Area.objects.get(usuario=usuario, nome="Educação")


@pytest.fixture
def espiao(monkeypatch):
    """Registra cada chamada de `services.criar_projeto` e `services.atualizar_projeto` sem mudar o retorno."""
    chamadas = []
    for nome in ("criar_projeto", "atualizar_projeto"):
        original = getattr(services, nome)

        def registrar(*args, _original=original, _nome=nome, **kwargs):
            chamadas.append(_nome)
            return _original(*args, **kwargs)

        monkeypatch.setattr(services, nome, registrar)
    return chamadas


# ---------------------------------------------------------------- serviço aceita inicio
def test_criar_projeto_grava_inicio(usuario, educacao):
    projeto = services.criar_projeto(usuario, {"area": educacao, "nome": "TCC", "inicio": date(2026, 10, 19)})

    assert projeto.inicio == date(2026, 10, 19)


# ---------------------------------------------------------------- criar pela API
def test_criar_projeto_pela_api_passa_pelo_servico(api, usuario, educacao, espiao):
    resposta = api.post(
        ROTA,
        {
            "area": educacao.id,
            "nome": "TCC",
            "porque": "Defender em março",
            "inicio": "2026-10-19",
            "fim": "2027-03-01",
        },
        format="json",
    )

    assert resposta.status_code == 201
    projeto = Projeto.objects.get(pk=resposta.data["id"])
    assert (projeto.usuario, projeto.inicio, projeto.fim) == (usuario, date(2026, 10, 19), date(2027, 3, 1))
    assert espiao == ["criar_projeto"]


def test_area_de_outra_pessoa_nao_grava(api, outra):
    services.perfil_de(outra)
    area_de_outra = Area.objects.get(usuario=outra, nome="Educação")

    resposta = api.post(ROTA, {"area": area_de_outra.id, "nome": "Invasão"}, format="json")

    assert resposta.status_code == 400
    assert "area" in resposta.data
    assert not Projeto.objects.exists()


def test_usuario_do_corpo_e_ignorado(api, usuario, outra, educacao):
    resposta = api.post(ROTA, {"area": educacao.id, "nome": "TCC", "usuario": outra.id}, format="json")

    assert resposta.status_code == 201
    assert Projeto.objects.get(pk=resposta.data["id"]).usuario == usuario


# ---------------------------------------------------------------- editar pela API
def test_editar_inicio_pela_api_passa_pelo_servico(api, usuario, espiao):
    projeto = novo_projeto(usuario, nome="TCC", area="Educação")

    resposta = api.patch(f"{ROTA}{projeto.pk}/", {"inicio": "2026-11-01"}, format="json")

    assert resposta.status_code == 200
    projeto.refresh_from_db()
    assert projeto.inicio == date(2026, 11, 1)
    assert espiao == ["atualizar_projeto"]


def test_projeto_de_outra_pessoa_nao_edita(api, outra):
    services.perfil_de(outra)
    projeto = novo_projeto(outra, nome="Dela", area="Educação")

    resposta = api.patch(f"{ROTA}{projeto.pk}/", {"nome": "Minha agora"}, format="json")

    assert resposta.status_code == 404
    projeto.refresh_from_db()
    assert projeto.nome == "Dela"
