"""SQL da tabela `servicos` (tipos de lavagem). Criar e editar entram no PR do painel do admin."""

from typing import Any

from app.core.banco import Conexao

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
