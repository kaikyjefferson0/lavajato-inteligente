"""calcular_ordem_da_fila (seção 7): testes em tabela, sem banco e com o "agora" fixo.

Notação dos casos: cada item da fila é "N3" (novo, chegou no minuto 3) ou "A1" (antigo, minuto 1);
o id é a ordem em que aparece na lista. O histórico de iniciados também é "N"/"A" com o minuto,
do mais antigo para o mais recente. Os minutos contam a partir das 08:00 de Recife do dia fixo.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.modulos.fila.ordem import (
    Iniciado,
    ItemFila,
    calcular_ordem_da_fila,
    novos_seguidos_hoje,
)

RECIFE = ZoneInfo("America/Recife")
# Quarta, 10/03/2027, 08:00 em Recife (11:00 UTC).
OITO_HORAS = datetime(2027, 3, 10, 8, 0, tzinfo=RECIFE).astimezone(UTC)
AGORA = OITO_HORAS + timedelta(hours=4)  # 12:00 em Recife


def no_minuto(minuto: int) -> datetime:
    return OITO_HORAS + timedelta(minutes=minuto)


def fila(*itens: str) -> list[ItemFila]:
    return [
        ItemFila(id=i + 1, chegada_em=no_minuto(int(t[1:])), cliente_novo=t[0] == "N")
        for i, t in enumerate(itens)
    ]


def historico(*iniciados: str) -> list[Iniciado]:
    return [
        Iniciado(id=1000 + i, iniciado_em=no_minuto(int(t[1:])), cliente_novo=t[0] == "N")
        for i, t in enumerate(iniciados)
    ]


@dataclass(frozen=True)
class Caso:
    nome: str
    aguardando: list[ItemFila]
    iniciados: list[Iniciado]
    n: int
    ordem: list[int]  # ids na ordem esperada
    motivos: list[str]


CASOS = [
    Caso(
        "só antigos: ordem de chegada",
        fila("A5", "A1", "A3"),
        [],
        2,
        [2, 3, 1],
        ["ordem_de_chegada"] * 3,
    ),
    Caso(
        "só novos: ordem de chegada, ninguém passou ninguém",
        fila("N4", "N2", "N9"),
        [],
        2,
        [2, 1, 3],
        ["ordem_de_chegada"] * 3,
    ),
    Caso(
        "novo tem prioridade sobre o antigo que chegou antes",
        fila("A1", "N2"),
        [],
        2,
        [2, 1],
        ["primeira_visita", "ordem_de_chegada"],
    ),
    Caso(
        "N=2: dois novos seguidos dão a vez a um antigo",
        fila("A1", "A2", "N3", "N4", "N5"),
        [],
        2,
        [3, 4, 1, 5, 2],
        [
            "primeira_visita",
            "primeira_visita",
            "vez_dos_antigos",
            "primeira_visita",
            "ordem_de_chegada",
        ],
    ),
    Caso(
        "N=1 alterna novo e antigo",
        fila("A1", "A2", "N3", "N4"),
        [],
        1,
        [3, 1, 4, 2],
        ["primeira_visita", "vez_dos_antigos", "primeira_visita", "ordem_de_chegada"],
    ),
    Caso(
        "sem antigos esperando, os novos continuam mesmo com a sequência cheia",
        fila("N3", "N4", "N5"),
        historico("N1", "N2"),
        2,
        [1, 2, 3],
        ["ordem_de_chegada"] * 3,
    ),
    Caso(
        "sequência herdada do dia: os 2 últimos iniciados foram novos, o antigo vai primeiro",
        fila("A10", "N11"),
        historico("A1", "N2", "N3"),
        2,
        [1, 2],
        ["vez_dos_antigos", "ordem_de_chegada"],
    ),
    Caso(
        "sequência herdada pela metade: 1 novo iniciado, falta 1 para a vez do antigo",
        fila("A10", "N11", "N12"),
        historico("A1", "N2"),
        2,
        [2, 1, 3],
        ["primeira_visita", "vez_dos_antigos", "ordem_de_chegada"],
    ),
    Caso(
        "um antigo no meio do histórico quebra a sequência",
        fila("A10", "N11"),
        historico("N1", "A2", "N3"),
        2,
        [2, 1],
        ["primeira_visita", "ordem_de_chegada"],
    ),
    Caso(
        "empate de horário: desempata pelo id",
        fila("A1", "A1", "N2", "N2", "N2"),
        [],
        2,
        [3, 4, 1, 5, 2],
        [
            "primeira_visita",
            "primeira_visita",
            "vez_dos_antigos",
            "primeira_visita",
            "ordem_de_chegada",
        ],
    ),
    Caso("fila vazia", [], historico("N1", "N2"), 2, [], []),
]


@pytest.mark.parametrize("caso", CASOS, ids=[c.nome for c in CASOS])
def test_ordem_da_fila(caso: Caso) -> None:
    ordem = calcular_ordem_da_fila(caso.aguardando, caso.iniciados, caso.n, AGORA, RECIFE)

    assert [p.item.id for p in ordem] == caso.ordem
    assert [p.motivo for p in ordem] == caso.motivos
    assert [p.posicao for p in ordem] == list(range(1, len(caso.ordem) + 1))


def test_virada_do_dia_zera_a_sequencia() -> None:
    """Dois novos iniciados ontem às 23:50 (Recife) não contam hoje: o novo continua na frente."""
    ontem = datetime(2027, 3, 9, 23, 50, tzinfo=RECIFE).astimezone(UTC)
    iniciados = [
        Iniciado(id=1, iniciado_em=ontem, cliente_novo=True),
        Iniciado(id=2, iniciado_em=ontem + timedelta(minutes=5), cliente_novo=True),
    ]
    logo_depois_da_meia_noite = datetime(2027, 3, 10, 0, 5, tzinfo=RECIFE).astimezone(UTC)

    ordem = calcular_ordem_da_fila(
        fila("A1", "N2"), iniciados, 2, logo_depois_da_meia_noite, RECIFE
    )

    assert novos_seguidos_hoje(iniciados, logo_depois_da_meia_noite, RECIFE) == 0
    assert [p.item.id for p in ordem] == [2, 1]
    # Ainda no dia anterior, os mesmos dois iniciados dariam a vez ao antigo.
    antes = datetime(2027, 3, 9, 23, 58, tzinfo=RECIFE).astimezone(UTC)
    assert [
        p.item.id for p in calcular_ordem_da_fila(fila("A1", "N2"), iniciados, 2, antes, RECIFE)
    ] == [
        1,
        2,
    ]


def test_o_dia_e_o_de_recife_e_nao_o_utc() -> None:
    """22:00 em Recife já é o dia seguinte em UTC; o iniciado às 21:00 de Recife ainda é de hoje."""
    agora = datetime(2027, 3, 10, 22, 0, tzinfo=RECIFE).astimezone(UTC)
    iniciados = [
        Iniciado(id=1, iniciado_em=datetime(2027, 3, 10, 20, 0, tzinfo=RECIFE), cliente_novo=True),
        Iniciado(id=2, iniciado_em=datetime(2027, 3, 10, 21, 0, tzinfo=RECIFE), cliente_novo=True),
    ]

    assert agora.date() != datetime(2027, 3, 10).date()  # em UTC já virou
    assert novos_seguidos_hoje(iniciados, agora, RECIFE) == 2


def test_historico_fora_de_ordem_e_ordenado_pelo_inicio() -> None:
    iniciados = [
        Iniciado(id=1, iniciado_em=no_minuto(30), cliente_novo=True),
        Iniciado(id=2, iniciado_em=no_minuto(10), cliente_novo=False),
        Iniciado(id=3, iniciado_em=no_minuto(20), cliente_novo=True),
    ]

    assert novos_seguidos_hoje(iniciados, AGORA, RECIFE) == 2


def test_a_simulacao_e_a_mesma_que_iniciar_um_por_um() -> None:
    """A posição mostrada a cada um é a ordem real: iniciar o 1º e recalcular dá o resto igual."""
    aguardando = fila("A1", "A2", "N3", "N4", "N5", "A6", "N7")
    iniciados: list[Iniciado] = []
    simulada = [p.item.id for p in calcular_ordem_da_fila(aguardando, iniciados, 2, AGORA, RECIFE)]

    real: list[int] = []
    restantes = list(aguardando)
    minuto = 100
    while restantes:
        primeiro = calcular_ordem_da_fila(restantes, iniciados, 2, AGORA, RECIFE)[0].item
        real.append(primeiro.id)
        iniciados.append(
            Iniciado(
                id=primeiro.id, iniciado_em=no_minuto(minuto), cliente_novo=primeiro.cliente_novo
            )
        )
        restantes = [i for i in restantes if i.id != primeiro.id]
        minuto += 1

    assert simulada == real


def test_n_menor_que_1_e_recusado() -> None:
    with pytest.raises(ValueError, match="pelo menos 1"):
        calcular_ordem_da_fila(fila("N1"), [], 0, AGORA, RECIFE)
