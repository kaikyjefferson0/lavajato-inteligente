"""SQL da tabela `sessoes`. Sempre parametrizado; quem chama decide quando fazer commit."""

from datetime import datetime, timedelta
from typing import Any

from app.core.banco import Conexao
from app.core.seguranca import gerar_token_sessao, hash_token


def iso(momento: datetime) -> str:
    return momento.isoformat(timespec="seconds")


def criar_sessao(conexao: Conexao, usuario_id: int, agora: datetime, duracao: timedelta) -> str:
    """Grava a sessão e devolve o token (que só vai para o cookie)."""
    token = gerar_token_sessao()
    conexao.execute(
        "INSERT INTO sessoes (usuario_id, token_hash, criada_em, expira_em, ultimo_uso_em) "
        "VALUES (%s, %s, %s, %s, %s)",
        (usuario_id, hash_token(token), iso(agora), iso(agora + duracao), iso(agora)),
    )
    return token


def buscar_sessao(conexao: Conexao, token: str) -> Any:
    """Sessão + usuário dono, ou None. Não filtra validade: quem chama confere."""
    return conexao.execute(
        "SELECT s.id AS sessao_id, s.expira_em, u.id, u.nome, u.email, u.papel, u.ativo, "
        "u.deve_trocar_senha "
        "FROM sessoes s JOIN usuarios u ON u.id = s.usuario_id WHERE s.token_hash = %s",
        (hash_token(token),),
    ).fetchone()


def renovar_sessao(conexao: Conexao, sessao_id: int, agora: datetime, duracao: timedelta) -> None:
    conexao.execute(
        "UPDATE sessoes SET expira_em = %s, ultimo_uso_em = %s WHERE id = %s",
        (iso(agora + duracao), iso(agora), sessao_id),
    )


def apagar_sessao(conexao: Conexao, sessao_id: int) -> None:
    conexao.execute("DELETE FROM sessoes WHERE id = %s", (sessao_id,))


def apagar_sessoes_do_usuario(conexao: Conexao, usuario_id: int) -> None:
    conexao.execute("DELETE FROM sessoes WHERE usuario_id = %s", (usuario_id,))


def limpar_sessoes_expiradas(conexao: Conexao, agora: datetime) -> None:
    # Texto ISO UTC com o mesmo formato: a comparação de texto é cronológica.
    conexao.execute("DELETE FROM sessoes WHERE expira_em <= %s", (iso(agora),))


def apagar_outras_sessoes(conexao: Conexao, usuario_id: int, manter_sessao_id: int) -> None:
    conexao.execute(
        "DELETE FROM sessoes WHERE usuario_id = %s AND id <> %s", (usuario_id, manter_sessao_id)
    )
