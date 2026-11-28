"""Testes em tabela de `calcular_previsao` (seção 8, simulação das vagas).

Relógio fixo: 10/03/2027, 12:00 UTC.
"""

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
        [NaFila(1, 70)],
        [],
        1,
        {1: Previsao(1, m(70), False)},
        id="1 vaga livre: o 1º da fila termina em agora + a própria duração",
    ),
    pytest.param(
        [NaFila(1, 30), NaFila(2, 30), NaFila(3, 30)],
        [],
        1,
        {1: Previsao(1, m(30), False), 2: Previsao(2, m(60), False), 3: Previsao(3, m(90), False)},
        id="1 vaga: um depois do outro",
    ),
    pytest.param(
        [NaFila(1, 30), NaFila(2, 30)],
        [Lavando(9, m(-20), 60)],
        2,
        # vagas livres às 0 e às 40: o 1º usa a vazia (0 → 30); o 2º, a que libera às 30
        {9: Previsao(9, m(40), False), 1: Previsao(1, m(30), False), 2: Previsao(2, m(60), False)},
        id="2 vagas com 1 ocupada",
    ),
    pytest.param(
        [NaFila(1, 30), NaFila(2, 60), NaFila(3, 90)],
        [],
        2,
        # 1: 0 → 30; 2: 0 → 60; 3 espera a vaga do 1 (30) → 120
        {1: Previsao(1, m(30), False), 2: Previsao(2, m(60), False), 3: Previsao(3, m(120), False)},
        id="3 carros em 2 vagas com durações diferentes",
    ),
    pytest.param(
        [NaFila(1, 30)],
        [Lavando(9, m(-30), 60)],
        1,
        {9: Previsao(9, m(30), False), 1: Previsao(1, m(60), False)},
        id="carro em lavagem pela metade",
    ),
    pytest.param(
        [NaFila(1, 30)],
        [Lavando(9, m(-90), 60)],
        1,
        # passou 30 min do previsto: sem horário no passado; a vaga fica ocupada até agora + 5
        {9: Previsao(9, None, True), 1: Previsao(1, m(35), False)},
        id="carro atrasado ocupando a vaga: o de trás NÃO fica mais cedo",
    ),
    pytest.param(
        [NaFila(1, 30)],
        [Lavando(9, m(-60), 60)],
        1,
        # termina exatamente agora: ainda não está atrasado, a vaga libera agora
        {9: Previsao(9, AGORA, False), 1: Previsao(1, m(30), False)},
        id="termina exatamente agora",
    ),
    pytest.param(
        [NaFila(1, 30), NaFila(2, 90)],
        [Lavando(9, m(-20), 60), Lavando(8, m(-50), 60)],
        2,
        # vagas livres às 40 e às 10: 1 começa às 10 → 40; 2 começa às 40 → 130
        {
            9: Previsao(9, m(40), False),
            8: Previsao(8, m(10), False),
            1: Previsao(1, m(40), False),
            2: Previsao(2, m(130), False),
        },
        id="2 vagas ocupadas e durações diferentes",
    ),
    pytest.param(
        [NaFila(1, 30)],
        [Lavando(9, m(-50), 60), Lavando(8, m(-40), 60)],
        1,
        # 2 lavando e só 1 vaga (o admin diminuiu): a fila anda quando o segundo terminar (20)
        {9: Previsao(9, m(10), False), 8: Previsao(8, m(20), False), 1: Previsao(1, m(50), False)},
        id="mais carros lavando que vagas",
    ),
    pytest.param(
        [NaFila(1, 30), NaFila(2, 60)],
        [Lavando(9, m(-7), 30)],
        2,
        # 9 termina às 23 ↑ 25; 1: 0 → 30; 2 começa às 23 → 83 ↑ 85
        {9: Previsao(9, m(25), False), 1: Previsao(1, m(30), False), 2: Previsao(2, m(85), False)},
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


def test_atrasado_nao_adianta_quem_esta_atras() -> None:
    """Quanto mais o carro passa do tempo, a fila não "anda para trás": o de trás nunca fica
    mais cedo do que ficaria com o carro terminando agora."""
    no_tempo = calcular_previsao([NaFila(1, 30)], [Lavando(9, m(-60), 60)], AGORA, 1)
    atrasado = calcular_previsao([NaFila(1, 30)], [Lavando(9, m(-120), 60)], AGORA, 1)

    assert atrasado[1].previsto is not None and no_tempo[1].previsto is not None
    assert atrasado[1].previsto >= no_tempo[1].previsto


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
