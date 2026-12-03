from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from app.modulos.usuarios.regras import normalizar_email


class Login(BaseModel):
    email: Annotated[str, Field(max_length=254), AfterValidator(normalizar_email)]
    senha: Annotated[str, Field(min_length=1, max_length=128)]


class UsuarioResumo(BaseModel):
    id: int
    nome: str
    papel: Literal["cliente", "operador", "admin"]
    deve_trocar_senha: bool


class SessaoAberta(BaseModel):
    usuario: UsuarioResumo
    destino: str
