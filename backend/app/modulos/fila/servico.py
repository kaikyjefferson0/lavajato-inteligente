"""Ponte entre o banco e as funções puras: lê quem espera e quem já foi iniciado hoje, ordena e
calcula a previsão. Monta também o estado da fila e a visão de cada papel (GET /fila e SSE)."""

import math
from dataclasses import dataclass
from datetime import datetime, time
from typing import Any

from app.core.banco import Conexao
from app.core.config import settings
from app.modulos.agenda.regras import hoje_local, inicio_em_utc
from app.modulos.atendimentos import repositorio
from app.modulos.autenticacao.repositorio import iso
from app.modulos.configuracoes.previsao import conferir_na_leitura
from app.modulos.configuracoes.repositorio import Configuracoes
from app.modulos.fila.ordem import Iniciado, ItemFila, Posicao, calcular_ordem_da_fila
from app.modulos.fila.previsao import Lavando, NaFila, Previsao, calcular_previsao
from app.modulos.notificacoes.outbox import resumo_para_a_equipe


def inicio_de_hoje(agora: datetime) -> datetime:
    """00:00 de hoje em Recife, em UTC (o "hoje" da D6 e dos prontos do dia)."""
    return inicio_em_utc(hoje_local(agora, settings.fuso), time(0, 0), settings.fuso)


def ordem_atual(conexao: Conexao, agora: datetime, n: int) -> tuple[list[Posicao], dict[int, Any]]:
    """A ordem calculada e as linhas de quem está `aguardando`, por id."""
    linhas = {linha["id"]: linha for linha in repositorio.listar_por_status(conexao, "aguardando")}
    aguardando = [
        ItemFila(
            id=linha["id"],
            chegada_em=datetime.fromisoformat(linha["chegada_em"]),
            cliente_novo=bool(linha["cliente_novo"]),
        )
        for linha in linhas.values()
    ]
    iniciados = [
        Iniciado(
            id=linha["id"],
            iniciado_em=datetime.fromisoformat(linha["iniciado_em"]),
            cliente_novo=bool(linha["cliente_novo"]),
        )
        for linha in repositorio.iniciados_desde(conexao, inicio_de_hoje(agora))
    ]
    ordem = calcular_ordem_da_fila(aguardando, iniciados, n, agora, settings.fuso)
    return ordem, linhas


def previsoes(
    conexao: Conexao,
    ordem: list[Posicao],
    linhas: dict[int, Any],
    em_lavagem: list[Any],
    agora: datetime,
    vagas: int,
) -> dict[int, Previsao]:
    """A previsão de cada carro na fila e em lavagem (seção 8).

    A duração é a ATUAL do tipo de lavagem (o que o admin ajusta), com a cópia gravada no
    atendimento como reserva. Se algum carro não tiver nenhuma das duas, não há previsão para
    ninguém: um horário calculado sem um dos carros estaria errado para todos atrás dele.
    """
    atuais = {
        linha["id"]: linha["duracao_min"]
        for linha in conexao.execute("SELECT id, duracao_min FROM servicos").fetchall()
    }

    def duracao(linha: Any) -> int | None:
        return atuais.get(linha["servico_id"]) or linha["duracao_min"]

    fila = [NaFila(p.item.id, d) for p in ordem if (d := duracao(linhas[p.item.id])) is not None]
    lavando = [
        Lavando(linha["id"], datetime.fromisoformat(linha["iniciado_em"]), d)
        for linha in em_lavagem
        if (d := duracao(linha)) is not None
    ]
    if len(fila) < len(ordem) or len(lavando) < len(em_lavagem):
        return {}
    return calcular_previsao(fila, lavando, agora, vagas)


# --- Estado da fila e a visão de cada papel (GET /fila e o SSE de /eventos) ---------------


@dataclass(frozen=True)
class EstadoDaFila:
    """Uma leitura do banco com tudo que as visões precisam. O SSE monta um por aviso e dele tira
    a visão de cada conexão, sem voltar ao banco."""

    agora: datetime
    configuracoes: Configuracoes
    ordem: list[Posicao]
    linhas: dict[int, Any]  # quem está aguardando, por id
    em_lavagem: list[Any]  # o que entrou primeiro na vaga vem primeiro
    concluidos: list[Any]  # prontos de qualquer dia, ainda não entregues, o mais recente primeiro
    previsto: dict[int, Previsao]  # vazio com a previsão desligada
    ativos_por_cliente: dict[int, Any]  # o pedido ativo de cada conta (P2: no máximo um)
    # Lavando e prontos: o status do último aviso por WhatsApp e o texto para o wa.me.
    whatsapp: dict[int, dict[str, Any]]


def montar_estado(conexao: Conexao, agora: datetime) -> EstadoDaFila:
    c = conferir_na_leitura(conexao, agora)
    ordem, linhas = ordem_atual(conexao, agora, c.prioridade_n)
    em_lavagem = sorted(
        repositorio.listar_por_status(conexao, "em_lavagem"),
        key=lambda linha: (linha["iniciado_em"], linha["id"]),
    )
    previsto = (
        previsoes(conexao, ordem, linhas, em_lavagem, agora, c.vagas) if c.previsao_ativa else {}
    )
    concluidos = repositorio.prontos_para_entrega(conexao)
    return EstadoDaFila(
        agora=agora,
        configuracoes=c,
        ordem=ordem,
        linhas=linhas,
        em_lavagem=em_lavagem,
        concluidos=concluidos,
        previsto=previsto,
        ativos_por_cliente={
            linha["usuario_id"]: linha for linha in repositorio.ativos_de_clientes(conexao)
        },
        whatsapp=resumo_para_a_equipe(
            conexao, [linha["id"] for linha in (*em_lavagem, *concluidos)]
        ),
    )


def _campos(previsao: Previsao | None) -> dict[str, Any]:
    if previsao is None:
        return {"previsto": None, "atrasado": None}
    return {
        "previsto": iso(previsao.previsto) if previsao.previsto else None,
        "atrasado": previsao.atrasado,
    }


def _minutos_ate(previsto: datetime, agora: datetime) -> int:
    return max(0, math.ceil((previsto - agora).total_seconds() / 60))


def visao_do_cliente(estado: EstadoDaFila, usuario_id: int) -> dict[str, Any]:
    """Só o próprio pedido ativo: status, posição e previsão. Nada de outro cliente."""
    previsao_ativa = estado.configuracoes.previsao_ativa
    meu = estado.ativos_por_cliente.get(usuario_id)
    if meu is None:
        return {"visao": "cliente", "meu": None, "previsao_ativa": previsao_ativa}
    posicao = next((p.posicao for p in estado.ordem if p.item.id == meu["id"]), None)
    minha = estado.previsto.get(meu["id"])
    return {
        "visao": "cliente",
        "meu": {
            "atendimento_id": meu["id"],
            "status": meu["status"],
            "posicao": posicao,
            **_campos(minha),
            "minutos_restantes": (
                _minutos_ate(minha.previsto, estado.agora) if minha and minha.previsto else None
            ),
        },
        "previsao_ativa": previsao_ativa,
    }


def visao_da_equipe(estado: EstadoDaFila, papel: str) -> dict[str, Any]:
    """A fila inteira. O operador não vê preço (D16): `para_dict` recorta pelo papel."""
    from app.modulos.atendimentos.rotas import para_dict  # evita import circular

    c = estado.configuracoes
    return {
        "visao": "equipe",
        "ordem": [
            {
                "posicao": p.posicao,
                "motivo": p.motivo,
                "atendimento": para_dict(estado.linhas[p.item.id], papel),
                **_campos(estado.previsto.get(p.item.id)),
            }
            for p in estado.ordem
        ],
        "em_lavagem": [
            {
                **para_dict(linha, papel),
                **_campos(estado.previsto.get(linha["id"])),
                "whatsapp": estado.whatsapp.get(linha["id"]),
            }
            for linha in estado.em_lavagem
        ],
        # D16: o operador vê o valor só na entrega, então só os prontos trazem o valor a cobrar.
        "concluidos": [
            {
                **para_dict(linha, papel),
                "valor_a_cobrar_centavos": linha["preco_centavos"],
                "whatsapp": estado.whatsapp.get(linha["id"]),
            }
            for linha in estado.concluidos
        ],
        "vagas": c.vagas,
        "prioridade_n": c.prioridade_n,
        "previsao_ativa": c.previsao_ativa,
        "whatsapp_modo": settings.whatsapp_modo,
    }


def visao(estado: EstadoDaFila, usuario_id: int, papel: str) -> dict[str, Any]:
    if papel == "cliente":
        return visao_do_cliente(estado, usuario_id)
    return visao_da_equipe(estado, papel)
