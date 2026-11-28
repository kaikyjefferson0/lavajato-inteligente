"""SQL da tabela `servicos` (tipos de lavagem). Nesta versão só o tempo muda; criar, preço e ativo
entram no PR do painel do admin."""

from datetime import datetime
from typing import Any

from app.core.banco import Conexao
from app.modulos.autenticacao.repositorio import iso

_COLUNAS = "id, nome, descricao, preco_centavos, duracao_min, ativo, ordem"


def para_dict(linha: Any) -> dict[str, Any]:
    return {
        "id": linha["id"],
        "nome": linha["nome"],
        "descricao": linha["descricao"],
        "preco_centavos": linha["preco_centavos"],
        "duracao_min": linha["duracao_min"],
        "ativo": bool(linha["ativo"]),
        "ordem": linha["ordem"],
    }


def listar(conexao: Conexao, *, incluir_inativos: bool = False) -> list[Any]:
    onde = "" if incluir_inativos else " WHERE ativo = 1"
    return conexao.execute(
        f"SELECT {_COLUNAS} FROM servicos{onde} ORDER BY ordem, nome COLLATE NOCASE, id"
    ).fetchall()


def buscar_ativo(conexao: Conexao, servico_id: int) -> Any:
    return conexao.execute(
        f"SELECT {_COLUNAS} FROM servicos WHERE id = ? AND ativo = 1", (servico_id,)
    ).fetchone()


def buscar(conexao: Conexao, servico_id: int) -> Any:
    return conexao.execute(
        f"SELECT {_COLUNAS} FROM servicos WHERE id = ?", (servico_id,)
    ).fetchone()


def mudar_duracao(conexao: Conexao, servico_id: int, duracao_min: int, agora: datetime) -> bool:
    cursor = conexao.execute(
        "UPDATE servicos SET duracao_min = ?, atualizado_em = ? WHERE id = ?",
        (duracao_min, iso(agora), servico_id),
    )
    return cursor.rowcount > 0
