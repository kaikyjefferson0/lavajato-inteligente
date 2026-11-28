"""Testes em tabela de `calcular_previsao` (seção 8). Relógio fixo: 10/03/2027, 12:00 UTC."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.modulos.fila.ordem import ItemFila, calcular_ordem_da_fila
from app.modulos.fila.previsao import (
    Lavando,
    NaFila,
    Previsao,
    arredondar_para_cima,
    calcular_previsao,
)

AGORA = datetime(2027, 3, 10, 12, 0, tzinfo=UTC)


def m(minutos: float) -> datetime:
    """AGORA + minutos."""
    return AGORA + timedelta(minutes=minutos)


CASOS = [
    pytest.param([], [], 2, {}, id="fila vazia"),
    pytest.param(
        [NaFila(1, 30), NaFila(2, 30), NaFila(3, 30)],
        [],
        1,
        {1: Previsao(1, m(30), False), 2: Previsao(2, m(60), False), 3: Previsao(3, m(90), False)},
        id="1 vaga: um depois do outro",
    ),
    pytest.param(
        [NaFila(1, 30), NaFila(2, 30), NaFila(3, 30)],
        [],
        2,
        # espera = frente ÷ 2: 0, 15, 30 → +30 de cada um
        {1: Previsao(1, m(30), False), 2: Previsao(2, m(45), False), 3: Previsao(3, m(60), False)},
        id="2 vagas: a frente se divide",
    ),
    pytest.param(
        [NaFila(1, 30)],
        [Lavando(9, m(-30), 60)],
        1,
        # restante 30 → espera 30 + 30 do próprio
        {9: Previsao(9, m(30), False), 1: Previsao(1, m(60), False)},
        id="carro em lavagem pela metade",
    ),
    pytest.param(
        [NaFila(1, 30)],
        [Lavando(9, m(-90), 60)],
        1,
        # passou 30 min do previsto: restante 0, atrasado e sem horário no passado
        {9: Previsao(9, None, True), 1: Previsao(1, m(30), False)},
        id="carro em lavagem atrasado",
    ),
    pytest.param(
        [NaFila(1, 30)],
        [Lavando(9, m(-60), 60)],
        1,
        # termina exatamente agora: ainda não está atrasado
        {9: Previsao(9, AGORA, False), 1: Previsao(1, m(30), False)},
        id="termina exatamente agora",
    ),
    pytest.param(
        [NaFila(1, 30), NaFila(2, 90)],
        [Lavando(9, m(-20), 60), Lavando(8, m(-50), 60)],
        2,
        # restante 40 + 10 = 50; item 1: 50/2 + 30 = 55; item 2: (50 + 30)/2 + 90 = 130
        {
            9: Previsao(9, m(40), False),
            8: Previsao(8, m(10), False),
            1: Previsao(1, m(55), False),
            2: Previsao(2, m(130), False),
        },
        id="durações diferentes com 2 vagas",
    ),
    pytest.param(
        [NaFila(1, 30), NaFila(2, 60)],
        [Lavando(9, m(-7), 30)],
        2,
        # restante 23: item 1 = 11,5 + 30 = 41,5 → 45; item 2 = (23+30)/2 + 60 = 86,5 → 90
        {9: Previsao(9, m(25), False), 1: Previsao(1, m(45), False), 2: Previsao(2, m(90), False)},
        id="arredonda para cima em blocos de 5 min",
    ),
]


@pytest.mark.parametrize(("ordem", "lavando", "vagas", "esperado"), CASOS)
def test_calcular_previsao(
    ordem: list[NaFila], lavando: list[Lavando], vagas: int, esperado: dict[int, Previsao]
) -> None:
    assert calcular_previsao(ordem, lavando, AGORA, vagas) == esperado


@pytest.mark.parametrize(
    ("momento", "esperado"),
    [
        (m(0), m(0)),
        (m(0) + timedelta(seconds=1), m(5)),
        (m(4), m(5)),
        (m(5), m(5)),
        (m(6), m(10)),
    ],
)
def test_arredondar_para_cima(momento: datetime, esperado: datetime) -> None:
    assert arredondar_para_cima(momento) == esperado


def test_a_prioridade_muda_a_previsao() -> None:
    """A previsão segue a ordem de `calcular_ordem_da_fila`: o novo que passa na frente do
    antigo termina antes, mesmo tendo chegado depois."""
    antigo = ItemFila(id=1, chegada_em=m(-10), cliente_novo=False)
    novo = ItemFila(id=2, chegada_em=m(-5), cliente_novo=True)
    ordem = calcular_ordem_da_fila(
        [antigo, novo], [], n=2, agora=AGORA, fuso=ZoneInfo("America/Recife")
    )
    duracoes = {1: 30, 2: 60}

    previsto = calcular_previsao(
        [NaFila(p.item.id, duracoes[p.item.id]) for p in ordem], [], AGORA, vagas=1
    )

    assert [p.item.id for p in ordem] == [2, 1]
    assert previsto[2].previsto == m(60)  # o novo vai primeiro: 60 min
    assert previsto[1].previsto == m(90)  # o antigo espera o novo: 60 + 30


def test_vagas_precisa_ser_positiva() -> None:
    with pytest.raises(ValueError):
        calcular_previsao([], [], AGORA, vagas=0)
