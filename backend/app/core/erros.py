"""Formato padrão de erro da API.

Toda resposta de erro sai assim:

    {"erro": {"codigo": "nao_encontrado", "mensagem": "Atendimento não encontrado"}}

`codigo` é estável (o front decide por ele); `mensagem` é para mostrar ao usuário.
Só o 422 acrescenta `detalhes`, com a lista de campos inválidos.

Nas regras de negócio, levante ErroApp:

    raise ErroApp(409, "horario_lotado", "Esse horário não tem mais vagas")
"""

import logging
from typing import Any

import psycopg
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

CODIGOS_POR_STATUS: dict[int, str] = {
    400: "requisicao_invalida",
    401: "nao_autenticado",
    403: "sem_permissao",
    404: "nao_encontrado",
    405: "metodo_nao_permitido",
    415: "tipo_nao_suportado",
    409: "conflito",
    422: "dados_invalidos",
    429: "muitas_tentativas",
    500: "erro_interno",
    503: "indisponivel",
}


class ErroApp(Exception):
    """Erro de regra de negócio, convertido no JSON padrão com o status indicado."""

    def __init__(
        self,
        status_code: int,
        codigo: str,
        mensagem: str,
        headers: dict[str, str] | None = None,
        detalhes: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(mensagem)
        self.status_code = status_code
        self.codigo = codigo
        self.mensagem = mensagem
        self.headers = headers
        self.detalhes = detalhes  # só no 422: [{"campo", "mensagem"}]


def resposta_erro(
    status_code: int,
    codigo: str,
    mensagem: str,
    detalhes: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    corpo: dict[str, Any] = {"codigo": codigo, "mensagem": mensagem}
    if detalhes is not None:
        corpo["detalhes"] = detalhes
    return JSONResponse(status_code=status_code, content={"erro": corpo}, headers=headers)


async def _erro_app(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ErroApp)
    return resposta_erro(
        exc.status_code, exc.codigo, exc.mensagem, exc.detalhes, headers=exc.headers
    )


async def _erro_http(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    codigo = CODIGOS_POR_STATUS.get(exc.status_code, "erro")
    mensagem = str(exc.detail) if exc.detail else codigo
    # Mensagens padrão do Starlette em inglês ganham um texto em português.
    traducoes = {
        "Not Found": "Recurso não encontrado",
        "Method Not Allowed": "Método não permitido",
    }
    return resposta_erro(
        exc.status_code, codigo, traducoes.get(mensagem, mensagem), headers=exc.headers
    )


async def _erro_validacao(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    detalhes = [
        {
            "campo": ".".join(str(parte) for parte in erro["loc"]),
            # ValueError das regras chega como "Value error, <mensagem>": a tela só quer a mensagem.
            "mensagem": str(erro["msg"]).removeprefix("Value error, "),
        }
        for erro in exc.errors()
    ]
    return resposta_erro(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "dados_invalidos",
        "Confira os dados enviados",
        detalhes,
    )


async def _erro_banco(request: Request, _: Exception) -> JSONResponse:
    # O detalhe fica só no log; a resposta é sempre genérica.
    logger.exception("Erro de banco em %s %s", request.method, request.url.path)
    return resposta_erro(500, "erro_banco", "Erro ao acessar o banco de dados")


async def _erro_inesperado(request: Request, _: Exception) -> JSONResponse:
    logger.exception("Erro inesperado em %s %s", request.method, request.url.path)
    return resposta_erro(500, "erro_interno", "Erro interno no servidor")


def registrar_tratadores_de_erro(app: FastAPI) -> None:
    app.add_exception_handler(ErroApp, _erro_app)
    app.add_exception_handler(StarletteHTTPException, _erro_http)
    app.add_exception_handler(RequestValidationError, _erro_validacao)
    app.add_exception_handler(psycopg.Error, _erro_banco)
    app.add_exception_handler(Exception, _erro_inesperado)
