"""Tempo previsto (seção 8): função pura, sem banco e sem relógio.

O "agora" chega por parâmetro e a ordem é a MESMA de `calcular_ordem_da_fila`: quem chama passa
os itens na ordem calculada, cada um com a duração do seu tipo de lavagem.

Simulação das vagas (decidida em 28/11/2026, no lugar da fórmula do "balde"):

    cada vaga tem a hora em que fica livre (agora, se está vazia)
    cada carro em_lavagem ocupa uma vaga até iniciado_em + duração;
        se já passou (atrasado), ocupa até agora + 5 min
    percorrendo a fila NA ORDEM: o carro começa na vaga que fica livre primeiro,
        termina em início + duração do próprio serviço, e a vaga fica livre nesse término
    previsto = término, arredondado para cima em blocos de 5 min
    em_lavagem: previsto = iniciado_em + duração; atrasado → sem horário (nunca no passado)

Continua sendo uma estimativa: não sabe de quem ainda vai chegar e passar na frente pela
prioridade, nem quanto o operador demora entre um carro e outro. A tela diz "por volta de".
"""

import heapq
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

BLOCO_MIN = 5
# Um carro que passou do tempo ainda ocupa a vaga: supõe-se que termina logo.
FOLGA_DO_ATRASADO = timedelta(minutes=5)


@dataclass(frozen=True)
class NaFila:
    """Um item da fila, já na ordem de `calcular_ordem_da_fila`."""

    id: int
    duracao_min: int


@dataclass(frozen=True)
class Lavando:
    """Um carro `em_lavagem`."""

    id: int
    iniciado_em: datetime
    duracao_min: int


@dataclass(frozen=True)
class Previsao:
    id: int
    previsto: datetime | None  # None só quando atrasado (nunca um horário no passado)
    atrasado: bool


def arredondar_para_cima(momento: datetime, bloco_min: int = BLOCO_MIN) -> datetime:
    """Próximo múltiplo de `bloco_min` minutos (o próprio, se já for exato)."""
    bloco = bloco_min * 60
    segundos = momento.timestamp()
    return datetime.fromtimestamp(math.ceil(segundos / bloco) * bloco, tz=UTC)


def calcular_previsao(
    ordem: Sequence[NaFila],
    em_lavagem: Sequence[Lavando],
    agora: datetime,
    vagas: int,
) -> dict[int, Previsao]:
    """A previsão de término de cada carro na fila e em lavagem, pelo id do atendimento."""
    if vagas < 1:
        raise ValueError("vagas precisa ser pelo menos 1")
    previsoes: dict[int, Previsao] = {}

    # Hora em que cada vaga fica livre (heap: a primeira a liberar sai primeiro).
    livres: list[datetime] = []
    for carro in em_lavagem:
        fim = carro.iniciado_em + timedelta(minutes=carro.duracao_min)
        if fim < agora:
            previsoes[carro.id] = Previsao(carro.id, None, atrasado=True)
            livres.append(agora + FOLGA_DO_ATRASADO)
        else:
            previsoes[carro.id] = Previsao(carro.id, arredondar_para_cima(fim), atrasado=False)
            livres.append(fim)
    livres.extend([agora] * max(0, vagas - len(livres)))
    heapq.heapify(livres)
    # Mais carros lavando que vagas (o admin diminuiu as vagas): a fila só anda quando sobrarem
    # `vagas` ocupadas, então as que liberam primeiro não contam como vaga livre.
    while len(livres) > vagas:
        heapq.heappop(livres)

    for item in ordem:
        inicio = heapq.heappop(livres)
        termino = inicio + timedelta(minutes=item.duracao_min)
        previsoes[item.id] = Previsao(item.id, arredondar_para_cima(termino), atrasado=False)
        heapq.heappush(livres, termino)
    return previsoes
