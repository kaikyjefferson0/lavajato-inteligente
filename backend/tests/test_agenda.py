"""Grade do dia (P1), janela de agendamento (P3) e GET /horarios-disponiveis, com relógio fixo."""

from collections.abc import Callable
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.modulos.agenda.regras import (
    ErroDeHorario,
    Funcionamento,
    Motivo,
    conferir_horario,
    grade_do_dia,
    horarios_na_janela,
    motivo_da_data,
)
from tests.conftest import Relogio, entrar

RECIFE = ZoneInfo("America/Recife")
PADRAO = Funcionamento(
    abertura=time(8),
    fechamento=time(18),
    intervalo_min=30,
    dias_semana=frozenset({1, 2, 3, 4, 5, 6}),
    antecedencia_min=30,
    horizonte_dias=30,
)
QUARTA = date(2027, 3, 10)
DOMINGO = date(2027, 3, 14)
# 09:00 em Recife (UTC-3).
AGORA = datetime(2027, 3, 10, 12, 0, tzinfo=UTC)


# --- Regras puras ------------------------------------------------------------------------


def test_grade_vai_da_abertura_ate_antes_do_fechamento() -> None:
    grade = grade_do_dia(PADRAO, QUARTA)

    assert grade[0] == time(8, 0)
    assert grade[-1] == time(17, 30)
    assert len(grade) == 20


def test_grade_respeita_o_intervalo_configurado() -> None:
    f = Funcionamento(time(8), time(10), 45, frozenset({3}), 0, 30)

    assert grade_do_dia(f, QUARTA) == [time(8, 0), time(8, 45), time(9, 30)]


def test_dia_fora_de_dias_semana_nao_tem_grade() -> None:
    assert grade_do_dia(PADRAO, DOMINGO) == []
    assert motivo_da_data(PADRAO, DOMINGO, AGORA, RECIFE) is Motivo.DIA_FECHADO


def test_janela_esconde_o_que_comeca_antes_da_antecedencia() -> None:
    horarios = horarios_na_janela(PADRAO, QUARTA, AGORA, RECIFE)

    # 09:00 + 30 min de antecedência: o primeiro aceito é 09:30, inclusive.
    assert horarios[0] == time(9, 30)
    assert time(9, 0) not in horarios


@pytest.mark.parametrize(
    ("dia", "motivo"),
    [
        (date(2027, 3, 9), Motivo.DATA_PASSADA),
        (date(2027, 4, 9), None),  # hoje + 30 dias: ainda vale
        (date(2027, 4, 10), Motivo.ALEM_DO_HORIZONTE),
        (DOMINGO, Motivo.DIA_FECHADO),
    ],
)
def test_motivo_da_data(dia: date, motivo: Motivo | None) -> None:
    assert motivo_da_data(PADRAO, dia, AGORA, RECIFE) is motivo


@pytest.mark.parametrize(
    ("dia", "horario", "erro"),
    [
        (QUARTA, time(9, 30), None),
        (QUARTA, time(9, 0), ErroDeHorario.FORA_DA_JANELA),  # menos de 30 min
        (QUARTA, time(8, 0), ErroDeHorario.FORA_DA_JANELA),  # já passou
        (date(2027, 3, 9), time(10, 0), ErroDeHorario.FORA_DA_JANELA),
        (date(2027, 4, 10), time(10, 0), ErroDeHorario.FORA_DA_JANELA),
        (DOMINGO, time(10, 0), ErroDeHorario.FORA_DO_FUNCIONAMENTO),
        (QUARTA, time(18, 0), ErroDeHorario.FORA_DO_FUNCIONAMENTO),  # fechamento não é início
        (QUARTA, time(7, 30), ErroDeHorario.FORA_DO_FUNCIONAMENTO),
        (QUARTA, time(10, 15), ErroDeHorario.FORA_DO_FUNCIONAMENTO),  # fora da grade
    ],
)
def test_conferir_horario(dia: date, horario: time, erro: ErroDeHorario | None) -> None:
    assert conferir_horario(PADRAO, dia, horario, AGORA, RECIFE) is erro


def test_hoje_e_o_dia_de_recife_e_nao_o_de_utc() -> None:
    # 22:30 de terça em Recife já é quarta em UTC: "hoje" continua terça.
    noite = datetime(2027, 3, 10, 1, 30, tzinfo=UTC)

    assert motivo_da_data(PADRAO, date(2027, 3, 9), noite, RECIFE) is None
    assert motivo_da_data(PADRAO, date(2027, 3, 8), noite, RECIFE) is Motivo.DATA_PASSADA


# --- GET /horarios-disponiveis ----------------------------------------------------------


@pytest.fixture
def logado(cliente: TestClient, novo_usuario: Callable[..., int], relogio: Relogio) -> TestClient:
    novo_usuario("cliente", email="ana@exemplo.com")
    entrar(cliente, "ana@exemplo.com")
    return cliente


def _grade(http: TestClient, dia: str) -> dict[str, object]:
    resposta = http.get("/api/v1/horarios-disponiveis", params={"data": dia})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def test_exige_sessao(cliente: TestClient) -> None:
    resposta = cliente.get("/api/v1/horarios-disponiveis", params={"data": "2027-03-11"})

    assert resposta.status_code == 401


def test_grade_de_hoje_comeca_depois_da_antecedencia(logado: TestClient) -> None:
    grade = _grade(logado, "2027-03-10")

    horarios = grade["horarios"]
    assert isinstance(horarios, list)
    assert horarios[0] == {"horario": "09:30", "vagas_livres": 2}
    assert horarios[-1] == {"horario": "17:30", "vagas_livres": 2}
    assert grade["capacidade"] == 2
    assert grade["motivo"] is None


def test_grade_de_amanha_e_completa(logado: TestClient) -> None:
    horarios = _grade(logado, "2027-03-11")["horarios"]

    assert isinstance(horarios, list)
    assert len(horarios) == 20


def test_grade_segue_as_configuracoes(logado: TestClient, configurar: Callable[..., None]) -> None:
    configurar(abertura="09:00", fechamento="11:00", intervalo_min="60", vagas="3")

    grade = _grade(logado, "2027-03-11")

    assert grade["horarios"] == [
        {"horario": "09:00", "vagas_livres": 3},
        {"horario": "10:00", "vagas_livres": 3},
    ]
    assert grade["capacidade"] == 3


def test_dia_fechado_devolve_lista_vazia_com_o_motivo(logado: TestClient) -> None:
    grade = _grade(logado, "2027-03-14")

    assert grade["horarios"] == []
    assert grade["motivo"] == {
        "codigo": "dia_fechado",
        "mensagem": "O lava-jato não abre neste dia",
    }


def test_dia_fechado_pela_configuracao(logado: TestClient, configurar: Callable[..., None]) -> None:
    configurar(dias_semana="1,2,3,5,6")  # quinta fechada

    grade = _grade(logado, "2027-03-11")

    assert grade["horarios"] == []
    assert grade["motivo"]["codigo"] == "dia_fechado"  # type: ignore[index]


@pytest.mark.parametrize(
    ("dia", "codigo"),
    [("2027-03-09", "data_passada"), ("2027-04-10", "alem_do_horizonte")],
)
def test_fora_da_janela_devolve_lista_vazia(logado: TestClient, dia: str, codigo: str) -> None:
    grade = _grade(logado, dia)

    assert grade["horarios"] == []
    assert grade["motivo"]["codigo"] == codigo  # type: ignore[index]


def test_fim_do_dia_avisa_que_os_horarios_acabaram(logado: TestClient, relogio: Relogio) -> None:
    relogio.ir_para("2027-03-10 17:10")  # 17:30 começa em menos de 30 min

    grade = _grade(logado, "2027-03-10")

    assert grade["horarios"] == []
    assert grade["motivo"]["codigo"] == "horarios_de_hoje_acabaram"  # type: ignore[index]


def test_antecedencia_e_horizonte_configuraveis(
    logado: TestClient, configurar: Callable[..., None]
) -> None:
    configurar(antecedencia_min="120", horizonte_dias="1")

    hoje = _grade(logado, "2027-03-10")["horarios"]
    depois_de_amanha = _grade(logado, "2027-03-12")

    assert isinstance(hoje, list)
    assert hoje[0]["horario"] == "11:00"
    assert depois_de_amanha["motivo"]["codigo"] == "alem_do_horizonte"  # type: ignore[index]


def test_data_invalida_da_422(logado: TestClient) -> None:
    resposta = logado.get("/api/v1/horarios-disponiveis", params={"data": "10/03/2027"})

    assert resposta.status_code == 422
    assert resposta.json()["erro"]["codigo"] == "dados_invalidos"
