"""Respostas de /fila: a visão da equipe (fila inteira) e a do cliente (só a própria posição)."""

from typing import Literal

from pydantic import BaseModel

from app.modulos.atendimentos.esquemas import Atendimento
from app.modulos.atendimentos.transicoes import Status
from app.modulos.fila.ordem import Motivo


class ItemDaOrdem(BaseModel):
    posicao: int
    motivo: Motivo
    atendimento: Atendimento


class FilaDaEquipe(BaseModel):
    visao: Literal["equipe"] = "equipe"
    ordem: list[ItemDaOrdem]
    em_lavagem: list[Atendimento]  # o que entrou primeiro na vaga vem primeiro
    concluidos: list[Atendimento]  # prontos de hoje, o mais recente primeiro
    vagas: int
    prioridade_n: int


class MeuLugar(BaseModel):
    atendimento_id: int
    status: Status
    posicao: int | None  # só em `aguardando`: 1 = o próximo a lavar


class FilaDoCliente(BaseModel):
    visao: Literal["cliente"] = "cliente"
    meu: MeuLugar | None  # None: sem pedido ativo
