"""Eventos na agenda do período (#164): cada dia traz os eventos que o tocam."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from freezegun import freeze_time

from nucleo import services
from nucleo.models import Calendario, EventoCalendario

SP = ZoneInfo("America/Sao_Paulo")
SEG = date(2026, 10, 19)
TER = date(2026, 10, 20)
DOM = date(2026, 10, 25)


def em(dia: date, hora: int = 0, minuto: int = 0) -> datetime:
    return datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=SP)


@pytest.fixture(autouse=True)
def relogio():
    with freeze_time("2026-10-19 11:00"):  # 08:00 em São Paulo
        yield


def por_dia(usuario) -> dict[date, list[str]]:
    return {d["dia"]: [e.titulo for e in d["eventos"]] for d in services.agenda_do_periodo(usuario, SEG, DOM)}


def test_cada_dia_traz_os_eventos_criados_e_os_lidos(usuario):
    services.criar_evento(usuario, titulo="Dentista", inicio=em(SEG, 10), fim=em(SEG, 11))
    externo = Calendario.objects.create(usuario=usuario, nome="Trabalho", url="https://exemplo.invalid/a.ics")
    EventoCalendario.objects.create(calendario=externo, uid="x", titulo="Reunião", inicio=em(TER, 9), fim=em(TER, 10))

    dias = por_dia(usuario)

    assert dias[SEG] == ["Dentista"]
    assert dias[TER] == ["Reunião"]
    assert dias[DOM] == []


def test_evento_de_varios_dias_aparece_em_todos_e_dia_inteiro_vem_primeiro(usuario):
    services.criar_evento(usuario, titulo="Plantão", inicio=em(SEG, 22), fim=em(TER, 6))
    services.criar_evento(usuario, titulo="Feriado", inicio=em(TER), fim=em(TER) + timedelta(days=1), dia_inteiro=True)

    dias = por_dia(usuario)

    assert dias[SEG] == ["Plantão"]
    assert dias[TER] == ["Feriado", "Plantão"]
    assert dias[date(2026, 10, 21)] == []


def test_evento_que_acaba_a_meia_noite_nao_vaza_para_o_dia_seguinte(usuario):
    services.criar_evento(usuario, titulo="Jantar", inicio=em(SEG, 22), fim=em(TER))

    assert por_dia(usuario)[TER] == []


def test_evento_de_outra_pessoa_nao_entra(usuario, outra):
    services.criar_evento(outra, titulo="Da outra", inicio=em(SEG, 10), fim=em(SEG, 11))

    assert por_dia(usuario)[SEG] == []
