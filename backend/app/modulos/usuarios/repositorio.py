"""SQL da tabela `usuarios`. Sempre parametrizado; quem chama decide quando fazer commit."""

import sqlite3
from datetime import datetime
from typing import Any

from app.core.banco import Conexao
from app.core.erros import ErroApp
from app.core.seguranca import gerar_hash_senha
from app.modulos.autenticacao.repositorio import iso

_COLUNAS = "id, nome, email, celular, whatsapp_consentimento, papel, ativo, deve_trocar_senha"


def para_dict(linha: Any) -> dict[str, Any]:
    return {
        "id": linha["id"],
        "nome": linha["nome"],
        "email": linha["email"],
        "celular": linha["celular"],
        "whatsapp_consentimento": bool(linha["whatsapp_consentimento"]),
        "papel": linha["papel"],
        "ativo": bool(linha["ativo"]),
        "deve_trocar_senha": bool(linha["deve_trocar_senha"]),
    }


def buscar_por_id(conexao: Conexao, usuario_id: int) -> Any:
    return conexao.execute(
        f"SELECT {_COLUNAS} FROM usuarios WHERE id = ?", (usuario_id,)
    ).fetchone()


def email_em_uso(conexao: Conexao, email: str) -> bool:
    return (
        conexao.execute("SELECT 1 FROM usuarios WHERE email = ?", (email,)).fetchone() is not None
    )


def criar_usuario(
    conexao: Conexao,
    *,
    nome: str,
    email: str,
    senha: str,
    papel: str,
    agora: datetime,
    celular: str | None = None,
    whatsapp_consentimento: bool = False,
    criado_por_id: int | None = None,
    deve_trocar_senha: bool = False,
) -> int:
    """Insere o usuário (sem commit). E-mail repetido → 409 `email_em_uso`."""
    if email_em_uso(conexao, email):
        raise ErroApp(409, "email_em_uso", "Já existe uma conta com esse e-mail")
    try:
        cursor = conexao.execute(
            "INSERT INTO usuarios (nome, email, celular, whatsapp_consentimento, "
            "whatsapp_consentimento_em, senha_hash, papel, criado_por_id, "
            "deve_trocar_senha, criado_em, atualizado_em) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                nome,
                email,
                celular,
                int(whatsapp_consentimento),
                iso(agora) if whatsapp_consentimento else None,
                gerar_hash_senha(senha),
                papel,
                criado_por_id,
                int(deve_trocar_senha),
                iso(agora),
                iso(agora),
            ),
        )
    except sqlite3.IntegrityError as erro:
        # Dois cadastros ao mesmo tempo com o mesmo e-mail: o índice único decide.
        if "usuarios.email" in str(erro):
            raise ErroApp(409, "email_em_uso", "Já existe uma conta com esse e-mail") from erro
        raise
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def atualizar_proprio(
    conexao: Conexao, usuario_id: int, campos: dict[str, Any], agora: datetime
) -> None:
    """Atualiza nome, celular e consentimento (só os campos enviados)."""
    sets: list[str] = []
    valores: list[Any] = []
    if "nome" in campos:
        sets.append("nome = ?")
        valores.append(campos["nome"])
    if "celular" in campos:
        sets.append("celular = ?")
        valores.append(campos["celular"])
    if "whatsapp_consentimento" in campos:
        consentiu = bool(campos["whatsapp_consentimento"])
        sets.append("whatsapp_consentimento = ?")
        valores.append(int(consentiu))
        # Guarda quando o consentimento foi dado; ao retirar, apaga a data.
        sets.append(
            "whatsapp_consentimento_em = CASE WHEN ? = 1 "
            "THEN COALESCE(whatsapp_consentimento_em, ?) ELSE NULL END"
        )
        valores.extend([int(consentiu), iso(agora)])
    if not sets:
        return
    sets.append("atualizado_em = ?")
    valores.append(iso(agora))
    conexao.execute(f"UPDATE usuarios SET {', '.join(sets)} WHERE id = ?", (*valores, usuario_id))


def listar(conexao: Conexao, papel: str | None, ativo: bool | None) -> list[Any]:
    condicoes: list[str] = []
    valores: list[Any] = []
    if papel is not None:
        condicoes.append("papel = ?")
        valores.append(papel)
    if ativo is not None:
        condicoes.append("ativo = ?")
        valores.append(int(ativo))
    onde = f" WHERE {' AND '.join(condicoes)}" if condicoes else ""
    return conexao.execute(
        f"SELECT {_COLUNAS} FROM usuarios{onde} ORDER BY nome COLLATE NOCASE, id", tuple(valores)
    ).fetchall()


def definir_ativo(conexao: Conexao, usuario_id: int, ativo: bool, agora: datetime) -> None:
    conexao.execute(
        "UPDATE usuarios SET ativo = ?, atualizado_em = ? WHERE id = ?",
        (int(ativo), iso(agora), usuario_id),
    )


def contar_admins_ativos(conexao: Conexao) -> int:
    linha = conexao.execute(
        "SELECT COUNT(*) AS n FROM usuarios WHERE papel = 'admin' AND ativo = 1"
    ).fetchone()
    return int(linha["n"])


def existe_admin(conexao: Conexao) -> bool:
    linha = conexao.execute("SELECT 1 FROM usuarios WHERE papel = 'admin' LIMIT 1").fetchone()
    return linha is not None


def senha_hash(conexao: Conexao, usuario_id: int) -> str:
    linha = conexao.execute(
        "SELECT senha_hash FROM usuarios WHERE id = ?", (usuario_id,)
    ).fetchone()
    return str(linha["senha_hash"])


def definir_senha_provisoria(
    conexao: Conexao, usuario_id: int, senha: str, agora: datetime
) -> None:
    """Senha escolhida pelo admin: grava o hash e obriga a troca no próximo acesso."""
    conexao.execute(
        "UPDATE usuarios SET senha_hash = ?, deve_trocar_senha = 1, atualizado_em = ? WHERE id = ?",
        (gerar_hash_senha(senha), iso(agora), usuario_id),
    )


def gravar_nova_senha(conexao: Conexao, usuario_id: int, senha: str, agora: datetime) -> None:
    """Grava o hash da senha nova e libera o usuário (deve_trocar_senha = 0)."""
    conexao.execute(
        "UPDATE usuarios SET senha_hash = ?, deve_trocar_senha = 0, atualizado_em = ? WHERE id = ?",
        (gerar_hash_senha(senha), iso(agora), usuario_id),
    )
