"""Corpo do GET /relatorios. Valores em centavos (inteiros) e tempos em minutos inteiros."""

from datetime import date
from typing import Literal

from pydantic import BaseModel


class Totais(BaseModel):
    faturamento_centavos: int
    atendimentos: int
    ticket_medio_centavos: int  # 0 sem atendimentos


class Dia(BaseModel):
    data: date  # dia de Recife
    faturamento_centavos: int
    atendimentos: int


class PorTipo(BaseModel):
    servico_id: int
    nome: str  # o nome gravado no atendimento (o da entrega mais recente do período)
    atendimentos: int
    faturamento_centavos: int


class PorForma(BaseModel):
    forma: Literal["pix", "dinheiro", "debito", "credito"]
    atendimentos: int
    faturamento_centavos: int


class Tempo(BaseModel):
    media: int | None  # None sem atendimentos
    mediana: int | None


class Tempos(BaseModel):
    espera: Tempo  # check-in → início da lavagem
    lavagem: Tempo  # início → conclusão
    permanencia: Tempo  # check-in → entrega


class PorOperador(BaseModel):
    usuario_id: int
    nome: str
    iniciados: int  # entregues do período cujo último "Iniciar lavagem" foi dele
    concluidos: int  # entregues do período cujo último "Concluir" foi dele


class Relatorio(BaseModel):
    de: date
    ate: date
    totais: Totais
    por_dia: list[Dia]  # todos os dias do período, inclusive os sem atendimento
    por_tipo: list[PorTipo]  # maior faturamento primeiro
    por_forma: list[PorForma]  # sempre as 4 formas, na ordem pix, dinheiro, débito, crédito
    tempos_min: Tempos
    por_operador: list[PorOperador]  # quem mais fez primeiro
