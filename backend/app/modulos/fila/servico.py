"""Ponte entre o banco e a função pura: lê quem espera e quem já foi iniciado hoje, e ordena."""

from datetime import datetime, time
from typing import Any

from app.core.banco import Conexao
from app.core.config import settings
from app.modulos.agenda.regras import hoje_local, inicio_em_utc
from app.modulos.atendimentos import repositorio
from app.modulos.fila.ordem import Iniciado, ItemFila, Posicao, calcular_ordem_da_fila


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
