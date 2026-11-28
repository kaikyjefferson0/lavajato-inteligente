"""GET /fila (visão por papel) e POST /fila/proximo ("Iniciar lavagem", D9)."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.banco import transacao_imediata
from app.core.erros import ErroApp
from app.core.relogio import AgoraDep
from app.modulos.atendimentos import repositorio
from app.modulos.atendimentos.esquemas import Atendimento
from app.modulos.atendimentos.rotas import para_dict
from app.modulos.autenticacao.dependencias import (
    ConexaoDep,
    UsuarioLogado,
    UsuarioLogadoDep,
    exigir_papel,
)
from app.modulos.autenticacao.repositorio import iso
from app.modulos.configuracoes.repositorio import ler_configuracoes
from app.modulos.fila.esquemas import FilaDaEquipe, FilaDoCliente
from app.modulos.fila.servico import inicio_de_hoje, ordem_atual

router = APIRouter(prefix="/fila", tags=["fila"])

EquipeDep = Annotated[UsuarioLogado, Depends(exigir_papel("operador"))]

_FILA_VAZIA = ErroApp(409, "fila_vazia", "Ninguém está esperando na fila")


@router.get(
    "",
    response_model=FilaDaEquipe | FilaDoCliente,
    summary="A fila na ordem calculada (equipe) ou a própria posição (cliente)",
)
def ver_fila(usuario: UsuarioLogadoDep, conexao: ConexaoDep, agora: AgoraDep) -> Any:
    """Equipe: a ordem de `calcular_ordem_da_fila` com o motivo de cada posição, os carros em
    lavagem e os prontos de hoje. Cliente: só o próprio pedido ativo, com a posição na fila
    (nenhum dado de outro cliente)."""
    c = ler_configuracoes(conexao)
    ordem, linhas = ordem_atual(conexao, agora, c.prioridade_n)
    if usuario.papel == "cliente":
        meu = repositorio.ativo_do_cliente(conexao, usuario.id)
        if meu is None:
            return {"visao": "cliente", "meu": None}
        posicao = next((p.posicao for p in ordem if p.item.id == meu["id"]), None)
        return {
            "visao": "cliente",
            "meu": {"atendimento_id": meu["id"], "status": meu["status"], "posicao": posicao},
        }
    return {
        "visao": "equipe",
        "ordem": [
            {
                "posicao": p.posicao,
                "motivo": p.motivo,
                "atendimento": para_dict(linhas[p.item.id], usuario.papel),
            }
            for p in ordem
        ],
        "em_lavagem": [
            para_dict(linha, usuario.papel)
            for linha in sorted(
                repositorio.listar_por_status(conexao, "em_lavagem"),
                key=lambda linha: (linha["iniciado_em"], linha["id"]),
            )
        ],
        "concluidos": [
            para_dict(linha, usuario.papel)
            for linha in repositorio.concluidos_desde(conexao, inicio_de_hoje(agora))
        ],
        "vagas": c.vagas,
        "prioridade_n": c.prioridade_n,
    }


@router.post(
    "/proximo",
    response_model=Atendimento,
    summary="Iniciar lavagem: leva o primeiro da ordem para uma vaga",
    responses={409: {"description": "fila_vazia ou vagas_cheias"}},
)
def iniciar_proximo(usuario: EquipeDep, conexao: ConexaoDep, agora: AgoraDep) -> Any:
    """`aguardando → em_lavagem` do primeiro da ordem calculada, com `iniciado_em = agora`.

    Tudo numa transação `BEGIN IMMEDIATE`: a contagem das vagas, a ordem e o UPDATE. Dois
    operadores tocando juntos ficam em fila na trava; o segundo já vê o carro que o primeiro
    iniciou, então nunca iniciam o mesmo carro nem passam do limite de vagas (D8).
    """
    with transacao_imediata(conexao):
        c = ler_configuracoes(conexao)
        ordem, _ = ordem_atual(conexao, agora, c.prioridade_n)
        if not ordem:
            raise _FILA_VAZIA
        ocupadas = repositorio.contar_em_lavagem(conexao)
        if ocupadas >= c.vagas:
            raise ErroApp(
                409,
                "vagas_cheias",
                f"Todas as vagas estão ocupadas ({ocupadas} de {c.vagas}). "
                "Conclua uma lavagem antes de iniciar outra",
            )
        primeiro = ordem[0]
        if not repositorio.mudar_status(
            conexao,
            primeiro.item.id,
            de="aguardando",
            para="em_lavagem",
            agora=agora,
            extras={"iniciado_em": iso(agora)},
        ):  # a trava de escrita impede; fica como garantia
            raise ErroApp(409, "status_mudou", "Outra pessoa já mudou a fila. Tente de novo")
        repositorio.registrar_evento(
            conexao,
            atendimento_id=primeiro.item.id,
            tipo="status",
            em=agora,
            usuario_id=usuario.id,
            status_de="aguardando",
            status_para="em_lavagem",
            detalhe={"motivo": primeiro.motivo, "posicao": primeiro.posicao},
        )
    return para_dict(repositorio.buscar(conexao, primeiro.item.id), usuario.papel)
