"""As contas públicas da demonstração. O domínio .invalid é reservado (RFC 2606): nunca é de
ninguém e nenhum e-mail sai para ele."""

from typing import Final, Literal

type Papel = Literal["admin", "operador", "cliente"]

CONTAS_PUBLICAS: Final[tuple[tuple[Papel, str], ...]] = (
    ("admin", "admin@demo.invalid"),
    ("operador", "operador@demo.invalid"),
    ("cliente", "cliente@demo.invalid"),
)
EMAILS_PUBLICOS: Final[frozenset[str]] = frozenset(email for _, email in CONTAS_PUBLICAS)
# Clientes e o segundo operador da demonstração (dados, sem acesso público).
DOMINIO_DA_DEMO: Final = "demo.invalid"
