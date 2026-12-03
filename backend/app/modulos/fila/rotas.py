"""GET /fila (visão por papel) e POST /fila/proximo ("Iniciar lavagem", D9)."""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends

from app.core.banco import Conexao, transacao_imediata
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
from app.modulos.configuracoes.previsao import pendencias_da_previsao
from app.modulos.configuracoes.repositorio import Configuracoes, ler_configuracoes
from app.modulos.fila.esquemas import FilaDaEquipe, FilaDoCliente, InicioDoProximo
from app.modulos.fila.servico import montar_estado, ordem_atual, previsoes, visao
from app.modulos.mensagens import servico as mensagens
from app.modulos.notificacoes import outbox
from app.modulos.notificacoes.dependencias import DespachanteDep
from app.modulos.tempo_real.dependencias import HubDep, TextosDep

router = APIRouter(prefix="/fila", tags=["fila"])

EquipeDep = Annotated[UsuarioLogado, Depends(exigir_papel("operador"))]

_FILA_VAZIA = ErroApp(409, "fila_vazia", "Ninguém está esperando na fila")
_FILA_MUDOU = ErroApp(409, "status_mudou", "A fila mudou. Confira o próximo antes de iniciar")


@router.get(
    "",
    response_model=FilaDaEquipe | FilaDoCliente,
    summary="A fila na ordem calculada (equipe) ou a própria posição (cliente)",
)
def ver_fila(usuario: UsuarioLogadoDep, conexao: ConexaoDep, agora: AgoraDep) -> Any:
    """Equipe: a ordem de `calcular_ordem_da_fila` com o motivo de cada posição, os carros em
    lavagem e os prontos de hoje. Cliente: só o próprio pedido ativo, com a posição na fila
    (nenhum dado de outro cliente).

    Com `previsao_ativa`, cada item da fila e cada carro em lavagem trazem `previsto` e
    `atrasado` (seção 8); o cliente recebe só a previsão do próprio atendimento. Desligada, os
    campos vêm nulos. É o mesmo corpo do evento `fila` do SSE (seção 11)."""
    return visao(montar_estado(conexao, agora), usuario.id, usuario.papel)


@router.post(
    "/proximo",
    response_model=Atendimento,
    summary="Iniciar lavagem: leva o primeiro da ordem para uma vaga",
    responses={409: {"description": "fila_vazia, vagas_cheias ou status_mudou"}},
)
def iniciar_proximo(
    usuario: EquipeDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    hub: HubDep,
    textos: TextosDep,
    despachante: DespachanteDep,
    tarefas: BackgroundTasks,
    dados: InicioDoProximo | None = None,
) -> Any:
    """`aguardando → em_lavagem` do primeiro da ordem calculada, com `iniciado_em = agora`.

    Tudo numa `transacao_imediata` (advisory lock): a contagem das vagas, a ordem e o UPDATE. Dois
    operadores tocando juntos ficam em fila na trava; o segundo já vê o carro que o primeiro
    iniciou, então nunca iniciam o mesmo carro nem passam do limite de vagas (D8).

    `atendimento_id_esperado`: o carro que o operador viu como "Próximo da fila". Se, dentro da
    transação, o primeiro da ordem for outro (a fila mudou no instante do toque), 409
    `status_mudou` e nada é iniciado: o operador confere o novo próximo antes de tocar de novo.

    A mensagem "iniciou" do bot (com a previsão e o PIX) e o aviso `lavagem_iniciada` do WhatsApp
    (outbox) são gravados na mesma transação; depois do commit, o hub avisa a fila, entrega a
    mensagem ao dono (o balcão grava e não mostra, D10) e o WhatsApp sai em segundo plano.
    """
    with transacao_imediata(conexao):
        c = ler_configuracoes(conexao)
        ordem, _ = ordem_atual(conexao, agora, c.prioridade_n)
        if not ordem:
            raise _FILA_VAZIA
        esperado = dados.atendimento_id_esperado if dados is not None else None
        if esperado is not None and ordem[0].item.id != esperado:
            raise _FILA_MUDOU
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
            raise _FILA_MUDOU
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
        iniciado = repositorio.buscar(conexao, primeiro.item.id)
        mensagem = mensagens.gravar(
            conexao,
            textos,
            "iniciou",
            iniciado,
            agora,
            previsto=_previsto_ao_iniciar(conexao, iniciado["id"], agora, c),
        )
        aviso = outbox.registrar(conexao, iniciado, "iniciou", agora)
    hub.publicar_fila(agora)
    if aviso is not None:
        tarefas.add_task(despachante.processar, [aviso])
    hub.publicar_mensagem(mensagem.usuario_id, mensagem.dados)
    return para_dict(iniciado, usuario.papel)


def _previsto_ao_iniciar(
    conexao: Conexao, atendimento_id: int, agora: datetime, c: Configuracoes
) -> datetime | None:
    """O término previsto do carro que acabou de ir para a vaga (só com a previsão ligada)."""
    if not c.previsao_ativa or pendencias_da_previsao(conexao, c.vagas):
        return None
    ordem, linhas = ordem_atual(conexao, agora, c.prioridade_n)
    em_lavagem = repositorio.listar_por_status(conexao, "em_lavagem")
    previsao = previsoes(conexao, ordem, linhas, em_lavagem, agora, c.vagas).get(atendimento_id)
    return previsao.previsto if previsao is not None else None
