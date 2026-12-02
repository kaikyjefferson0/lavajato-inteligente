"""SQL da tabela `usuarios`. Sempre parametrizado; quem chama decide quando fazer commit."""

from datetime import datetime
from typing import Any

import psycopg

from app.core.banco import ORDEM_POR_NOME, Conexao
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
        f"SELECT {_COLUNAS} FROM usuarios WHERE id = %s", (usuario_id,)
    ).fetchone()


def email_em_uso(conexao: Conexao, email: str) -> bool:
    return (
        conexao.execute("SELECT 1 FROM usuarios WHERE email = %s", (email,)).fetchone() is not None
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
        linha = conexao.execute(
            "INSERT INTO usuarios (nome, email, celular, whatsapp_consentimento, "
            "whatsapp_consentimento_em, senha_hash, papel, criado_por_id, "
            "deve_trocar_senha, criado_em, atualizado_em) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                nome,
                email,
                celular,
                whatsapp_consentimento,
                iso(agora) if whatsapp_consentimento else None,
                gerar_hash_senha(senha),
                papel,
                criado_por_id,
                deve_trocar_senha,
                iso(agora),
                iso(agora),
            ),
        ).fetchone()
    except psycopg.errors.UniqueViolation as erro:
        # Dois cadastros ao mesmo tempo com o mesmo e-mail: o índice único decide.
        if erro.diag.constraint_name == "idx_usuarios_email":
            raise ErroApp(409, "email_em_uso", "Já existe uma conta com esse e-mail") from erro
        raise
    return int(linha["id"])


def atualizar_proprio(
    conexao: Conexao, usuario_id: int, campos: dict[str, Any], agora: datetime
) -> None:
    """Atualiza nome, celular e consentimento (só os campos enviados)."""
    sets: list[str] = []
    valores: list[Any] = []
    if "nome" in campos:
        sets.append("nome = %s")
        valores.append(campos["nome"])
    if "celular" in campos:
        sets.append("celular = %s")
        valores.append(campos["celular"])
    if "whatsapp_consentimento" in campos:
        consentiu = bool(campos["whatsapp_consentimento"])
        sets.append("whatsapp_consentimento = %s")
        valores.append(consentiu)
        # Guarda quando o consentimento foi dado; ao retirar, apaga a data.
        sets.append(
            "whatsapp_consentimento_em = CASE WHEN %s "
            "THEN COALESCE(whatsapp_consentimento_em, %s) ELSE NULL END"
        )
        valores.extend([consentiu, iso(agora)])
    if not sets:
        return
    sets.append("atualizado_em = %s")
    valores.append(iso(agora))
    conexao.execute(f"UPDATE usuarios SET {', '.join(sets)} WHERE id = %s", (*valores, usuario_id))


def listar(conexao: Conexao, papel: str | None, ativo: bool | None) -> list[Any]:
    condicoes: list[str] = []
    valores: list[Any] = []
    if papel is not None:
        condicoes.append("papel = %s")
        valores.append(papel)
    if ativo is not None:
        condicoes.append("ativo = %s")
        valores.append(ativo)
    onde = f" WHERE {' AND '.join(condicoes)}" if condicoes else ""
    return conexao.execute(
        f"SELECT {_COLUNAS} FROM usuarios{onde} ORDER BY {ORDEM_POR_NOME}, id",
        tuple(valores),
    ).fetchall()


def definir_ativo(conexao: Conexao, usuario_id: int, ativo: bool, agora: datetime) -> None:
    conexao.execute(
        "UPDATE usuarios SET ativo = %s, atualizado_em = %s WHERE id = %s",
        (ativo, iso(agora), usuario_id),
    )


def contar_admins_ativos(conexao: Conexao) -> int:
    linha = conexao.execute(
        "SELECT COUNT(*) AS n FROM usuarios WHERE papel = 'admin' AND ativo"
    ).fetchone()
    return int(linha["n"])


def existe_admin(conexao: Conexao) -> bool:
    linha = conexao.execute("SELECT 1 FROM usuarios WHERE papel = 'admin' LIMIT 1").fetchone()
    return linha is not None


def senha_hash(conexao: Conexao, usuario_id: int) -> str:
    linha = conexao.execute(
        "SELECT senha_hash FROM usuarios WHERE id = %s", (usuario_id,)
    ).fetchone()
    return str(linha["senha_hash"])


def definir_senha_provisoria(
    conexao: Conexao, usuario_id: int, senha: str, agora: datetime
) -> None:
    """Senha escolhida pelo admin: grava o hash e obriga a troca no próximo acesso."""
    conexao.execute(
        "UPDATE usuarios SET senha_hash = %s, deve_trocar_senha = TRUE, atualizado_em = %s "
        "WHERE id = %s",
        (gerar_hash_senha(senha), iso(agora), usuario_id),
    )


def gravar_nova_senha(conexao: Conexao, usuario_id: int, senha: str, agora: datetime) -> None:
    """Grava o hash da senha nova e libera o usuário (deve_trocar_senha = 0)."""
    conexao.execute(
        "UPDATE usuarios SET senha_hash = %s, deve_trocar_senha = FALSE, atualizado_em = %s "
        "WHERE id = %s",
        (gerar_hash_senha(senha), iso(agora), usuario_id),
    )
