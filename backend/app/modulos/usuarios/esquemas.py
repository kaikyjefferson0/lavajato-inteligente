"""Corpos e respostas de /usuarios. Campos desconhecidos (como `papel`) são ignorados."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from app.modulos.usuarios.regras import (
    normalizar_celular,
    normalizar_email,
    normalizar_nome,
    validar_senha,
)

Nome = Annotated[str, Field(max_length=200), AfterValidator(normalizar_nome)]
Email = Annotated[str, Field(max_length=254), AfterValidator(normalizar_email)]
Celular = Annotated[str, Field(max_length=30), AfterValidator(normalizar_celular)]
Senha = Annotated[str, Field(max_length=128), AfterValidator(validar_senha)]


class CadastroCliente(BaseModel):
    nome: Nome
    email: Email
    celular: Celular
    senha: Senha
    whatsapp_consentimento: bool = False


class NovoOperador(BaseModel):
    nome: Nome
    email: Email
    senha: Senha  # provisória, definida pelo admin e repassada ao operador
    celular: Celular | None = None


class AtualizacaoPropria(BaseModel):
    nome: Nome | None = None
    celular: Celular | None = None
    whatsapp_consentimento: bool | None = None


class AtualizacaoPeloAdmin(BaseModel):
    ativo: bool


class Usuario(BaseModel):
    id: int
    nome: str
    email: str
    celular: str | None
    whatsapp_consentimento: bool
    papel: Literal["cliente", "operador", "admin"]
    ativo: bool
    deve_trocar_senha: bool


class EstadoSessao(BaseModel):
    """GET /sessoes/atual: sempre 200. `usuario` só vem com `autenticado: true`."""

    autenticado: bool
    usuario: Usuario | None = None


class TrocaDeSenha(BaseModel):
    # Obrigatória e conferida na troca voluntária; ignorada na troca obrigatória
    # (deve_trocar_senha = 1), em que a sessão já foi aberta com a senha provisória.
    senha_atual: Annotated[str, Field(max_length=128)] | None = None
    senha_nova: Senha


class RedefinicaoPeloAdmin(BaseModel):
    senha_provisoria: Senha


class ListaUsuarios(BaseModel):
    itens: list[Usuario]
