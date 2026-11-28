"""Ponte entre o banco e as funções puras: lê quem espera e quem já foi iniciado hoje, ordena e
calcula a previsão."""

from datetime import datetime, time
from typing import Any

from app.core.banco import Conexao
from app.core.config import settings
from app.modulos.agenda.regras import hoje_local, inicio_em_utc
from app.modulos.atendimentos import repositorio
from app.modulos.fila.ordem import Iniciado, ItemFila, Posicao, calcular_ordem_da_fila
from app.modulos.fila.previsao import Lavando, NaFila, Previsao, calcular_previsao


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
