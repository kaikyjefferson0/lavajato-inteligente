"""GET /historico/* (só admin; cliente e operador → 403): o que já aconteceu, para consulta.

Só leitura: nada aqui muda dado, então o modo demonstração não bloqueia nenhuma rota. O período
segue as regras do relatório (dias de Recife, os dois inclusive; sem nenhum, hoje; no máximo 31
dias; erro → 422 `dados_invalidos` no campo `query.de` ou `query.ate`).
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Query

from app.core.config import settings
from app.core.erros import ErroApp
from app.core.relogio import AgoraDep
from app.modulos.agenda.regras import hoje_local
from app.modulos.atendimentos import repositorio
from app.modulos.atendimentos.rotas import para_dict
from app.modulos.atendimentos.transicoes import Status
from app.modulos.autenticacao.dependencias import AdminDep, ConexaoDep
from app.modulos.fila.esquemas import StatusDoAviso
from app.modulos.historico import servico
from app.modulos.historico.esquemas import (
    AtendimentoComHistorico,
    PaginaDeAtendimentos,
    PaginaDeAvisos,
    PaginaDeMudancas,
)
from app.modulos.notificacoes.templates import TipoDeAviso
from app.modulos.relatorios.periodo import (
    completar_periodo,
    intervalo_em_utc,
    problema_do_periodo,
)

router = APIRouter(prefix="/historico", tags=["histórico"])

PaginaQuery = Annotated[int, Query(ge=1, le=10_000, description="Começa em 1")]
PorPaginaQuery = Annotated[int, Query(ge=1, le=100)]


def periodo_pedido(de: date | None, ate: date | None, agora: Any) -> tuple[date, date]:
    de, ate = completar_periodo(de, ate, hoje_local(agora, settings.fuso))
    if problema := problema_do_periodo(de, ate):
        raise ErroApp(422, "dados_invalidos", problema["mensagem"], detalhes=[problema])
    return de, ate


@router.get(
    "/atendimentos",
    response_model=PaginaDeAtendimentos,
    summary="Atendimentos de um período, com filtros e paginação (admin)",
    responses={422: {"description": "dados_invalidos: período ou parâmetro fora da faixa"}},
)
def listar_atendimentos(
    _admin: AdminDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    de: date | None = None,
    ate: date | None = None,
    status_: Annotated[list[Status] | None, Query(alias="status")] = None,
    servico_id: int | None = None,
    operador_id: Annotated[
        int | None, Query(description="Quem iniciou, concluiu ou entregou")
    ] = None,
    busca: Annotated[
        str | None,
        Query(max_length=60, description="Parte da placa ou do nome (sem diferença de acento)"),
    ] = None,
    pagina: PaginaQuery = 1,
    por_pagina: PorPaginaQuery = 20,
) -> Any:
    """Pelo dia do atendimento (`data_agendada`; no balcão, o dia da chegada), o mais recente
    primeiro. Com o preço e a forma de pagamento (o admin vê tudo)."""
    de, ate = periodo_pedido(de, ate, agora)
    filtro = servico.FiltroDeAtendimentos(
        de=de,
        ate=ate,
        status=tuple(status_ or ()),
        servico_id=servico_id,
        operador_id=operador_id,
        busca=(busca or "").strip() or None,
    )
    total, linhas = servico.listar_atendimentos(conexao, filtro, pagina, por_pagina)
    return {
        "itens": [para_dict(linha, "admin") for linha in linhas],
        "total": total,
        "pagina": pagina,
        "por_pagina": por_pagina,
    }


@router.get(
    "/atendimentos/{atendimento_id}",
    response_model=AtendimentoComHistorico,
    summary="Um atendimento com a linha do tempo e os avisos do WhatsApp (admin)",
    responses={404: {"description": "nao_encontrado"}},
)
def detalhar_atendimento(_admin: AdminDep, conexao: ConexaoDep, atendimento_id: int) -> Any:
    """Os eventos (quem fez cada mudança, inclusive os desfazer) e os avisos, em ordem."""
    linha = repositorio.buscar(conexao, atendimento_id)
    if linha is None:
        raise ErroApp(404, "nao_encontrado", "Atendimento não encontrado")
    return {
        **para_dict(linha, "admin"),
        "eventos": servico.eventos_do_atendimento(conexao, atendimento_id),
        "avisos": servico.avisos_do_atendimento(conexao, atendimento_id),
    }


@router.get(
    "/configuracoes",
    response_model=PaginaDeMudancas,
    summary="Mudanças de configuração e dos tempos dos tipos de lavagem (admin)",
    responses={422: {"description": "dados_invalidos: período ou parâmetro fora da faixa"}},
)
def listar_mudancas(
    _admin: AdminDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    de: date | None = None,
    ate: date | None = None,
    pagina: PaginaQuery = 1,
    por_pagina: PorPaginaQuery = 20,
) -> Any:
    """Quem mudou o quê e quando, a mais recente primeiro. `usuario: null` é o sistema (com o
    `motivo`, como a previsão desligada automaticamente)."""
    inicio, fim = intervalo_em_utc(*periodo_pedido(de, ate, agora), settings.fuso)
    total, itens = servico.listar_mudancas(conexao, inicio, fim, pagina, por_pagina)
    return {"itens": itens, "total": total, "pagina": pagina, "por_pagina": por_pagina}


@router.get(
    "/notificacoes",
    response_model=PaginaDeAvisos,
    summary="Avisos do WhatsApp com o status de cada um (admin)",
    responses={422: {"description": "dados_invalidos: período ou parâmetro fora da faixa"}},
)
def listar_avisos(
    _admin: AdminDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    de: date | None = None,
    ate: date | None = None,
    status_: Annotated[list[StatusDoAviso] | None, Query(alias="status")] = None,
    tipo: TipoDeAviso | None = None,
    pagina: PaginaQuery = 1,
    por_pagina: PorPaginaQuery = 20,
) -> Any:
    """Pelo instante em que o aviso foi criado (a mudança de status que o gerou), o mais recente
    primeiro. Sem o telefone: o cliente e a placa bastam para achar o atendimento."""
    inicio, fim = intervalo_em_utc(*periodo_pedido(de, ate, agora), settings.fuso)
    total, linhas = servico.listar_avisos(
        conexao, inicio, fim, tuple(status_ or ()), tipo, pagina, por_pagina
    )
    return {"itens": linhas, "total": total, "pagina": pagina, "por_pagina": por_pagina}
