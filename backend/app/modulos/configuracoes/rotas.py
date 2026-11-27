"""GET /configuracoes: o que cada papel pode ler (tabela 9.2, coluna "Quem lê").

A tela do cliente usa os dias de funcionamento, a antecedência e o horizonte para montar os
botões de data; a grade de cada dia vem de GET /horarios-disponiveis. A escrita entra no PR 10.
"""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.modulos.autenticacao.dependencias import ConexaoDep, UsuarioLogadoDep
from app.modulos.configuracoes.repositorio import ler_configuracoes

router = APIRouter(prefix="/configuracoes", tags=["configurações"])


class ConfiguracoesVisiveis(BaseModel):
    vagas: int
    tolerancia_min: int
    previsao_ativa: bool
    abertura: str
    fechamento: str
    intervalo_min: int
    dias_semana: list[int]
    antecedencia_min: int
    horizonte_dias: int
    prioridade_n: int | None = None  # operador e admin
    whatsapp_avisos: list[str] | None = None  # só admin


@router.get(
    "",
    response_model=ConfiguracoesVisiveis,
    response_model_exclude_none=True,
    summary="Configurações visíveis para o meu papel",
)
def ler(usuario: UsuarioLogadoDep, conexao: ConexaoDep) -> Any:
    c = ler_configuracoes(conexao)
    corpo: dict[str, Any] = {
        "vagas": c.vagas,
        "tolerancia_min": c.tolerancia_min,
        "previsao_ativa": c.previsao_ativa,
        "abertura": c.abertura.strftime("%H:%M"),
        "fechamento": c.fechamento.strftime("%H:%M"),
        "intervalo_min": c.intervalo_min,
        "dias_semana": sorted(c.dias_semana),
        "antecedencia_min": c.antecedencia_min,
        "horizonte_dias": c.horizonte_dias,
    }
    if usuario.papel in ("operador", "admin"):
        corpo["prioridade_n"] = c.prioridade_n
    if usuario.papel == "admin":
        corpo["whatsapp_avisos"] = list(c.whatsapp_avisos)
    return corpo
