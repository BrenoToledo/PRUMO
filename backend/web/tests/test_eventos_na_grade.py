"""Eventos na grade das visões Semana, Dias úteis e Dia (#164)."""

import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from freezegun import freeze_time

from nucleo import services
from nucleo.models import Calendario, EventoCalendario
from nucleo.tests.apoio import nova_tarefa

SP = ZoneInfo("America/Sao_Paulo")
SEG = date(2026, 10, 19)
TER = date(2026, 10, 20)
QUA = date(2026, 10, 21)


def em(dia: date, hora: int = 0, minuto: int = 0) -> datetime:
    return datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=SP)


@pytest.fixture(autouse=True)
def relogio():
    with freeze_time("2026-10-19 11:00"):  # 08:00 em São Paulo, segunda
        yield


@pytest.fixture
def perfil(usuario):
    return services.perfil_de(usuario)


def criar(usuario, titulo: str, inicio: datetime, fim: datetime, **campos):
    return services.criar_evento(usuario, titulo=titulo, inicio=inicio, fim=fim, **campos)


def tela(cliente, visao: str = "uteis", **params):
    return cliente.get(reverse("web:semana"), {"data": SEG.isoformat(), "visao": visao} | params)


def dia_de(resposta, dia: date) -> dict:
    return next(d for d in resposta.context["planejada"] if d["dia"] == dia)


def item_de(resposta, dia: date, titulo: str) -> dict:
    return next(i for i in dia_de(resposta, dia)["com_horario"] if "evento" in i and i["evento"].titulo == titulo)


def cartao(html: str, titulo: str) -> str:
    """A abertura do `<li>` do evento com esse título."""
    return next(li for li in re.findall(r"<li [^>]*>", html) if f'title="Evento: {titulo}' in li)


@pytest.mark.parametrize("visao", ["semana", "uteis", "dia"])
def test_evento_aparece_na_altura_do_horario_com_a_duracao(logado, usuario, perfil, visao):
    criar(usuario, "Dentista", em(SEG, 10), em(SEG, 11, 30), local="Clínica")

    resposta = tela(logado, visao)
    item = item_de(resposta, SEG, "Dentista")
    inicio_da_grade = int(resposta.context["grade"]["ini"].split(":")[0]) * 60

    assert (inicio_da_grade + item["ini"], item["dur"]) == (10 * 60, 90)
    html = resposta.content.decode()
    li = cartao(html, "Dentista")
    assert "tarefa-semana--evento" in li
    assert "draggable" not in li
    assert "data-bloco" not in li
    assert "10:00–11:30" in html
    assert "Clínica" in html


def test_evento_de_calendario_externo_aparece_com_o_nome_do_calendario(logado, usuario, perfil):
    externo = Calendario.objects.create(usuario=usuario, nome="Trabalho", url="https://exemplo.invalid/a.ics")
    EventoCalendario.objects.create(calendario=externo, uid="x", titulo="Reunião", inicio=em(SEG, 9), fim=em(SEG, 10))

    li = cartao(tela(logado).content.decode(), "Reunião")

    assert "Trabalho" in li


def test_evento_de_dia_inteiro_fica_no_topo_fora_da_grade(logado, usuario, perfil):
    criar(usuario, "Feriado", em(SEG), em(TER), dia_inteiro=True)

    resposta = tela(logado)
    segunda = dia_de(resposta, SEG)

    assert [e.titulo for e in segunda["dia_inteiro"]] == ["Feriado"]
    assert not [i for i in segunda["com_horario"] if "evento" in i]
    html = resposta.content.decode()
    assert html.index("Feriado") < html.index("dia__agenda")
    assert resposta.context["grade"]["linhas_topo"] == 1


def test_evento_de_varios_dias_e_cortado_em_cada_dia(logado, usuario, perfil):
    criar(usuario, "Viagem", em(SEG, 14), em(QUA, 9))

    resposta = tela(logado)
    segunda, quarta = item_de(resposta, SEG, "Viagem"), item_de(resposta, QUA, "Viagem")

    assert (segunda["hora"].hour, segunda["dur"]) == (14, 10 * 60)
    assert (quarta["hora"].hour, quarta["dur"]) == (0, 9 * 60)
    assert [e.titulo for e in dia_de(resposta, TER)["dia_inteiro"]] == ["Viagem"]


def test_evento_muito_curto_ainda_tem_altura_para_ler(logado, usuario, perfil):
    criar(usuario, "Remédio", em(SEG, 9), em(SEG, 9, 5))

    assert item_de(tela(logado), SEG, "Remédio")["dur"] == 24


def test_evento_sobreposto_a_um_bloco_divide_a_coluna(logado, usuario, perfil):
    tarefa = nova_tarefa(usuario, "Relatório")
    services.agendar_bloco(tarefa, em(SEG, 10))
    criar(usuario, "Dentista", em(SEG, 10), em(SEG, 11))

    itens = dia_de(tela(logado), SEG)["com_horario"]

    assert sorted((i["coluna"], i["colunas"]) for i in itens) == [(0, 2), (1, 2)]


def test_evento_nao_muda_a_contagem_de_blocos_nem_some_com_o_filtro_de_area(logado, usuario, perfil):
    nova_tarefa(usuario, "Qualquer")
    area = usuario.areas.first()
    criar(usuario, "Dentista", em(SEG, 10), em(SEG, 11))

    resposta = tela(logado, area=str(area.pk))

    assert dia_de(resposta, SEG)["planejados"] == 0
    assert item_de(resposta, SEG, "Dentista")


def test_evento_que_ja_acabou_fica_esmaecido(logado, usuario, perfil):
    criar(usuario, "Café", em(SEG, 6), em(SEG, 7))

    assert "tarefa-semana--passou" in cartao(tela(logado).content.decode(), "Café")


def test_evento_de_outra_pessoa_nao_aparece(logado, usuario, outra, perfil):
    criar(outra, "Da outra pessoa", em(SEG, 10), em(SEG, 11))
    criar(outra, "Férias dela", em(SEG), em(SEG) + timedelta(days=1), dia_inteiro=True)

    html = tela(logado).content.decode()

    assert "Da outra pessoa" not in html
    assert "Férias dela" not in html


def test_arrastar_um_bloco_usa_a_rota_de_mover_e_nao_a_de_feito(logado, usuario, perfil):
    """O card tem dois formulários (feito e mover): o arrastar precisa saber qual é o de mover."""
    bloco = services.agendar_bloco(nova_tarefa(usuario, "Relatório"), em(SEG, 10))

    html = tela(logado).content.decode()
    li = next(li for li in re.findall(r"<li [^>]*>", html) if f'data-bloco="{bloco.pk}"' in li)

    assert f'data-url-mover="{reverse("web:mover_bloco_na_semana", args=[bloco.pk])}"' in li
    script = (Path(__file__).parents[1] / "static/web/telas/semana.js").read_text(encoding="utf-8")
    assert "arrastada.dataset.urlMover" in script
    assert 'querySelector("form")' not in script
