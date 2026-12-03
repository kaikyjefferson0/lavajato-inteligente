"""Respostas de /historico (só admin). Listas paginadas no servidor: `{itens, total, pagina,
por_pagina}`, onde `total` conta todos os que passam nos filtros (não só os da página)."""

from typing import Any, Literal

from pydantic import BaseModel

from app.modulos.atendimentos.esquemas import Atendimento
from app.modulos.atendimentos.transicoes import Status
from app.modulos.fila.esquemas import StatusDoAviso


class Pagina(BaseModel):
    total: int
    pagina: int  # começa em 1; depois da última, `itens` vem vazia
    por_pagina: int


class PaginaDeAtendimentos(Pagina):
    itens: list[Atendimento]  # o mais recente primeiro (dia, depois chegada ou horário)


class Pessoa(BaseModel):
    id: int
    nome: str


class Evento(BaseModel):
    """Uma linha de `atendimento_eventos`: criado, remarcado ou mudança de status."""

    id: int
    em: str  # ISO UTC
    tipo: Literal["criado", "status", "remarcado"]
    status_de: Status | None
    status_para: Status | None
    usuario: Pessoa | None  # None: o sistema (ex.: não compareceu automático)
    detalhe: dict[str, Any] | None  # ex.: {"motivo": "primeira_visita", "posicao": 1} no início


class Aviso(BaseModel):
    """Uma linha de `notificacoes` (WhatsApp), sem o telefone."""

    id: int
    atendimento_id: int
    nome_cliente: str
    placa: str
    tipo: Literal["iniciou", "concluiu", "entrega"]
    status: StatusDoAviso
    erro_codigo: str | None
    erro: str | None
    tentativas: int
    criado_em: str
    atualizado_em: str


class AtendimentoComHistorico(Atendimento):
    eventos: list[Evento]  # na ordem em que aconteceram
    avisos: list[Aviso]  # na ordem em que foram criados


class PaginaDeAvisos(Pagina):
    itens: list[Aviso]  # o mais recente primeiro


class Mudanca(BaseModel):
    """Uma mudança de configuração (`configuracoes_historico`) ou do tempo de um tipo de lavagem
    (`servicos_historico`). Os valores vêm como foram gravados (texto); a tela os traduz."""

    id: str  # "c12" ou "s3": único entre as duas tabelas
    origem: Literal["configuracao", "servico"]
    chave: str  # a chave da configuração ou o campo do tipo (`duracao_min`)
    servico_id: int | None
    servico_nome: str | None
    valor_anterior: str | None
    valor_novo: str | None
    em: str
    usuario: Pessoa | None  # None: o sistema (ex.: previsão desligada automaticamente)
    motivo: str | None


class PaginaDeMudancas(Pagina):
    itens: list[Mudanca]  # a mais recente primeiro
