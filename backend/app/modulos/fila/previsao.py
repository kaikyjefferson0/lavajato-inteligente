"""Tempo previsto (seção 8): função pura, sem banco e sem relógio.

O "agora" chega por parâmetro e a ordem é a MESMA de `calcular_ordem_da_fila`: quem chama passa
os itens na ordem calculada, cada um com a duração do seu tipo de lavagem.

Fórmula (uma aproximação, combinada com o dono do produto; não "corrigir" sem combinar):

    restante_em_lavagem = Σ max(0, duracao_i - (agora - iniciado_em_i))
    para o item na posição k da fila (0 = primeiro):
        frente   = Σ duracao dos itens 0..k-1
        espera   = (restante_em_lavagem + frente) ÷ vagas
        previsto = agora + espera + duracao_do_proprio
    em_lavagem: previsto = iniciado_em + duracao; se já passou → atrasado, sem horário

Por que é aproximação: trata as vagas como um "balde" de minutos dividido igualmente, em vez de
simular qual vaga libera primeiro. Com durações parecidas o erro é pequeno; com uma lavagem longa
na frente de várias curtas, o horário pode sair alguns minutos cedo ou tarde. A tela diz "por
volta de" e arredonda para cima em blocos de 5 min para não prometer exatidão.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

BLOCO_MIN = 5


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

    restante = timedelta()
    for carro in em_lavagem:
        fim = carro.iniciado_em + timedelta(minutes=carro.duracao_min)
        restante += max(timedelta(), fim - agora)
        if fim < agora:
            previsoes[carro.id] = Previsao(carro.id, None, atrasado=True)
        else:
            previsoes[carro.id] = Previsao(carro.id, arredondar_para_cima(fim), atrasado=False)

    frente = timedelta()
    for item in ordem:
        duracao = timedelta(minutes=item.duracao_min)
        espera = (restante + frente) / vagas
        previsoes[item.id] = Previsao(
            item.id, arredondar_para_cima(agora + espera + duracao), atrasado=False
        )
        frente += duracao
    return previsoes
