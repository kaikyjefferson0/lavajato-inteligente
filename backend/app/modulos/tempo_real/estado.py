"""Leituras do tempo real, cada uma com a sua conexão curta (aberta e fechada na hora).

Rodam em thread (`anyio.to_thread.run_sync`): a rota SSE é `async` e nunca segura uma conexão de
banco enquanto espera os avisos.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from app.core.banco import abrir_conexao
from app.modulos.fila.servico import montar_estado, visao
from app.modulos.mensagens import servico as mensagens


def calcular_visoes(agora: datetime) -> Callable[[int, str], dict[str, Any]]:
    """Lê o estado da fila uma vez; a função devolvida dá a visão de cada conexão sem o banco."""
    conexao = abrir_conexao()
    try:
        estado = montar_estado(conexao, agora)
    finally:
        conexao.close()
    return lambda usuario_id, papel: visao(estado, usuario_id, papel)


def calcular_acompanhamentos(agora: datetime, ids: frozenset[int]) -> dict[int, dict[str, Any]]:
    """A visão pública de cada atendimento acompanhado; os expirados ficam de fora."""
    from app.modulos.acompanhamento import servico as acompanhamento

    if not ids:
        return {}
    conexao = abrir_conexao()
    try:
        estado = montar_estado(conexao, agora)
        marcadores = ", ".join("?" * len(ids))
        linhas = conexao.execute(
            f"SELECT * FROM atendimentos WHERE id IN ({marcadores})", tuple(ids)
        ).fetchall()
    finally:
        conexao.close()
    return {
        linha["id"]: acompanhamento.visao(linha, estado)
        for linha in linhas
        if acompanhamento.valido(linha, agora)
    }


def estado_inicial(usuario_id: int, papel: str, agora: datetime) -> dict[str, Any]:
    """O `event: estado` da conexão: a visão da fila e, para o cliente, o histórico do chat."""
    conexao = abrir_conexao()
    try:
        corpo: dict[str, Any] = {"fila": visao(montar_estado(conexao, agora), usuario_id, papel)}
        if papel == "cliente":
            corpo["mensagens"] = mensagens.chat_do_cliente(conexao, usuario_id)
        return corpo
    finally:
        conexao.close()


def sessao_ainda_vale(sessao_id: int) -> bool:
    """A sessão existe, não venceu, o usuário está ativo e não deve trocar a senha."""
    agora = datetime.now(UTC).replace(microsecond=0)
    conexao = abrir_conexao()
    try:
        linha = conexao.execute(
            "SELECT s.expira_em, u.ativo, u.deve_trocar_senha "
            "FROM sessoes s JOIN usuarios u ON u.id = s.usuario_id WHERE s.id = ?",
            (sessao_id,),
        ).fetchone()
    finally:
        conexao.close()
    return (
        linha is not None
        and bool(linha["ativo"])
        and not linha["deve_trocar_senha"]
        and datetime.fromisoformat(linha["expira_em"]) > agora
    )
