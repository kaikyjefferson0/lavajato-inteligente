"""Admin inicial (o dono), criado na subida a partir de ADMIN_EMAIL e ADMIN_SENHA.

- Só cria se ainda não existe NENHUM admin no banco. Trocar as variáveis depois não altera
  o admin existente (nem e-mail, nem senha).
- Sem as duas variáveis e sem admin: só avisa no log (a API sobe, mas ninguém administra).
- E-mail inválido, senha fraca ou e-mail já usado por outra conta: a API não sobe, com a
  mensagem do problema no log. Melhor do que subir com um admin errado.
"""

import logging
from datetime import datetime

from app.core.banco import Conexao, transacao
from app.core.config import Settings
from app.modulos.usuarios import repositorio
from app.modulos.usuarios.regras import normalizar_email, validar_senha

logger = logging.getLogger(__name__)


class ErroAdminInicial(RuntimeError):
    """ADMIN_EMAIL/ADMIN_SENHA inválidos para criar o admin inicial."""


def garantir_admin_inicial(conexao: Conexao, config: Settings, agora: datetime) -> bool:
    """Cria o admin se for preciso. Devolve True se criou agora."""
    if repositorio.existe_admin(conexao):
        return False

    senha = config.ADMIN_SENHA.get_secret_value() if config.ADMIN_SENHA else ""
    if not config.ADMIN_EMAIL or not senha:
        logger.warning("Nenhum admin no banco: defina ADMIN_EMAIL e ADMIN_SENHA para criar o dono")
        return False

    try:
        email = normalizar_email(config.ADMIN_EMAIL)
        validar_senha(senha)
    except ValueError as erro:
        raise ErroAdminInicial(f"ADMIN_EMAIL/ADMIN_SENHA inválidos: {erro}") from None
    if repositorio.email_em_uso(conexao, email):
        raise ErroAdminInicial(
            "ADMIN_EMAIL já pertence a outra conta; use outro e-mail para o admin"
        )

    with transacao(conexao):
        repositorio.criar_usuario(
            conexao, nome="Administrador", email=email, senha=senha, papel="admin", agora=agora
        )
    logger.info("Admin inicial criado: %s", email)
    return True
