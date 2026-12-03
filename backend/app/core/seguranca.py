"""Senhas e tokens de sessão. Só biblioteca padrão: hashlib.scrypt, hmac e secrets.

Senha: `scrypt$n$r$p$salt_b64$hash_b64`. Os parâmetros ficam no próprio texto salvo, então
dá para endurecê-los no futuro sem invalidar as senhas antigas.

Sessão: o token (`secrets.token_urlsafe(32)`) só existe no cookie; o banco guarda o SHA-256 dele.
Quem ler o banco não consegue montar um cookie válido.
"""

import base64
import hashlib
import hmac
import secrets

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
TAMANHO_SALT = 16
TAMANHO_HASH = 64
# Folga acima do mínimo (128 * n * r = 16 MiB) que o OpenSSL exige para esses parâmetros.
_MEMORIA_MAXIMA = 64 * 1024 * 1024


def _b64(dados: bytes) -> str:
    return base64.b64encode(dados).decode("ascii")


def _scrypt(senha: str, salt: bytes, n: int, r: int, p: int, tamanho: int) -> bytes:
    return hashlib.scrypt(
        senha.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=_MEMORIA_MAXIMA, dklen=tamanho
    )


def gerar_hash_senha(senha: str) -> str:
    salt = secrets.token_bytes(TAMANHO_SALT)
    derivada = _scrypt(senha, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P, TAMANHO_HASH)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(derivada)}"


def verificar_senha(senha: str, salvo: str) -> bool:
    """Compara em tempo constante. Texto salvo malformado nunca autentica."""
    try:
        algoritmo, n, r, p, salt_b64, hash_b64 = salvo.split("$")
        if algoritmo != "scrypt":
            return False
        esperado = base64.b64decode(hash_b64, validate=True)
        salt = base64.b64decode(salt_b64, validate=True)
        calculado = _scrypt(senha, salt, int(n), int(r), int(p), len(esperado))
    except ValueError:
        return False
    return hmac.compare_digest(calculado, esperado)


# Usado quando o e-mail não existe: o login gasta o mesmo tempo e não revela se a conta existe.
HASH_FALSO = gerar_hash_senha(secrets.token_urlsafe(16))


def gerar_token_sessao() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
