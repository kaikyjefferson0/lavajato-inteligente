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


def mudar_duracao(
    conexao: Conexao, servico_id: int, duracao_min: int, *, agora: datetime, usuario_id: int
) -> bool:
    """Grava o tempo e, se mudou, uma linha em `servicos_historico`. False se o tipo não existe.

    Quem chama abre a transação: o tempo e o histórico entram juntos.
    """
    linha = conexao.execute(
        "SELECT duracao_min FROM servicos WHERE id = ?", (servico_id,)
    ).fetchone()
    if linha is None:
        return False
    anterior = linha["duracao_min"]
    if anterior == duracao_min:
        return True
    conexao.execute(
        "UPDATE servicos SET duracao_min = ?, atualizado_em = ? WHERE id = ?",
        (duracao_min, iso(agora), servico_id),
    )
    conexao.execute(
        "INSERT INTO servicos_historico "
        "(servico_id, campo, valor_anterior, valor_novo, alterado_em, usuario_id) "
        "VALUES (?, 'duracao_min', ?, ?, ?, ?)",
        (
            servico_id,
            None if anterior is None else str(anterior),
            str(duracao_min),
            iso(agora),
            usuario_id,
        ),
    )
    return True


def ids_existentes(conexao: Conexao) -> set[int]:
    return {linha["id"] for linha in conexao.execute("SELECT id FROM servicos").fetchall()}
