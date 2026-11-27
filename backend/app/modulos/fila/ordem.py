"""Ordem da fila com prioridade (seção 7): função pura, sem banco e sem relógio.

O "agora" e o fuso chegam por parâmetro; quem chama lê o banco e passa os dados prontos.

Regras:
1. Ordem base: `chegada_em` crescente, desempate por `id`.
2. Cliente novo (cópia gravada no check-in) tem prioridade sobre o antigo.
3. Se os últimos N atendimentos iniciados HOJE (fuso de Recife, D6) foram todos de clientes
   novos, o próximo é o antigo com a chegada mais antiga.
4. Sem antigos esperando, os novos continuam; sem novos, os antigos seguem por chegada.

A função SIMULA as próximas escolhas para a fila inteira: cada escolha simulada entra na
sequência de iniciados, como se o operador tivesse tocado "Iniciar lavagem". Assim a posição
mostrada a cada cliente é a mesma que o POST /fila/proximo vai seguir (se ninguém novo chegar).
"""

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

type Motivo = Literal["primeira_visita", "vez_dos_antigos", "ordem_de_chegada"]


@dataclass(frozen=True)
class ItemFila:
    """Um atendimento `aguardando`."""

    id: int
    chegada_em: datetime  # check-in
    cliente_novo: bool  # cópia gravada no check-in


@dataclass(frozen=True)
class Iniciado:
    """Um atendimento que já foi para a vaga (`iniciado_em` preenchido), de qualquer dia."""

    id: int
    iniciado_em: datetime
    cliente_novo: bool


@dataclass(frozen=True)
class Posicao:
    """Um item da ordem calculada: `posicao` começa em 1."""

    posicao: int
    item: ItemFila
    motivo: Motivo


def novos_seguidos_hoje(iniciados: Sequence[Iniciado], agora: datetime, fuso: ZoneInfo) -> int:
    """Quantos dos últimos iniciados HOJE (em `fuso`) foram de clientes novos, sem interrupção.

    Os de outro dia não contam (D6): a sequência zera na virada do dia.
    """
    hoje = agora.astimezone(fuso).date()
    de_hoje = sorted(
        (i for i in iniciados if i.iniciado_em.astimezone(fuso).date() == hoje),
        key=lambda i: (i.iniciado_em, i.id),
        reverse=True,
    )
    seguidos = 0
    for iniciado in de_hoje:
        if not iniciado.cliente_novo:
            break
        seguidos += 1
    return seguidos


def calcular_ordem_da_fila(
    aguardando: Sequence[ItemFila],
    iniciados: Sequence[Iniciado],
    n: int,
    agora: datetime,
    fuso: ZoneInfo,
) -> list[Posicao]:
    """A ordem em que "Iniciar lavagem" vai chamar quem está `aguardando`, com o motivo de cada um.

    Motivos:
    - `primeira_visita`: cliente novo que passou na frente de um antigo que chegou antes;
    - `vez_dos_antigos`: antigo chamado porque os últimos `n` iniciados foram todos novos;
    - `ordem_de_chegada`: ninguém foi passado para trás (só novos, só antigos, ou o novo já era
      o primeiro a chegar).
    """
    if n < 1:
        raise ValueError("n precisa ser pelo menos 1")
    base = sorted(aguardando, key=lambda i: (i.chegada_em, i.id))
    novos = deque(i for i in base if i.cliente_novo)
    antigos = deque(i for i in base if not i.cliente_novo)
    seguidos = novos_seguidos_hoje(iniciados, agora, fuso)

    ordem: list[Posicao] = []
    while novos or antigos:
        motivo: Motivo
        if antigos and (not novos or seguidos >= n):
            escolhido = antigos.popleft()
            motivo = "vez_dos_antigos" if novos else "ordem_de_chegada"
            seguidos = 0
        else:
            escolhido = novos.popleft()
            passou_alguem = bool(antigos) and (antigos[0].chegada_em, antigos[0].id) < (
                escolhido.chegada_em,
                escolhido.id,
            )
            motivo = "primeira_visita" if passou_alguem else "ordem_de_chegada"
            seguidos += 1
        ordem.append(Posicao(posicao=len(ordem) + 1, item=escolhido, motivo=motivo))
    return ordem
