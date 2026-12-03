"""GET /demo (público): diz ao login se é a demonstração e quais são os acessos."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings
from app.core.erros import ErroApp
from app.modulos.demo.contas import CONTAS_PUBLICAS

router = APIRouter(prefix="/demo", tags=["demonstração"])


class ContaPublica(BaseModel):
    papel: Literal["admin", "operador", "cliente"]
    email: str


class Demonstracao(BaseModel):
    ativo: bool
    contas: list[ContaPublica]
    senha: str | None


@router.get("", response_model=Demonstracao, summary="É a demonstração? Quais são os acessos")
def demonstracao() -> Demonstracao:
    """Com DEMO=false: `{ativo: false, contas: [], senha: null}`. Com DEMO=true, as três contas
    públicas e a senha de demonstração (pública de propósito: está na tela de login)."""
    if not settings.DEMO or settings.SENHA_DEMO_PUBLICA is None:
        return Demonstracao(ativo=False, contas=[], senha=None)
    return Demonstracao(
        ativo=True,
        contas=[ContaPublica(papel=papel, email=email) for papel, email in CONTAS_PUBLICAS],
        senha=settings.SENHA_DEMO_PUBLICA.get_secret_value(),
    )


def recusar_na_demo(o_que: str) -> None:
    """403 `bloqueado_na_demo` com DEMO=true: a ação travaria a demonstração até o reinício."""
    if settings.DEMO:
        raise ErroApp(
            403,
            "bloqueado_na_demo",
            f"{o_que} fica desligado na demonstração, para ela continuar aberta a todos",
        )
