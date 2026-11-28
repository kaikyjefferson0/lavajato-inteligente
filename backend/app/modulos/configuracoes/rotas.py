"""GET /configuracoes (o que cada papel pode ler, tabela 9.2) e PATCH /configuracoes (admin).

A tela do cliente usa os dias de funcionamento, a antecedência e o horizonte para montar os
botões de data; a grade de cada dia vem de GET /horarios-disponiveis. Nesta versão o PATCH
aceita `vagas`, `previsao_ativa` e `duracoes` (o tempo de cada tipo de lavagem, seção 8), tudo
numa transação; as outras chaves entram no painel do admin.
"""

from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.core.banco import transacao_imediata
from app.core.erros import ErroApp
from app.core.relogio import AgoraDep
from app.modulos.autenticacao.dependencias import AdminDep, ConexaoDep, UsuarioLogadoDep
from app.modulos.configuracoes.previsao import (
    conferir_na_leitura,
    desligar_se_incompleta,
    pendencias_da_previsao,
)
from app.modulos.configuracoes.repositorio import Configuracoes, gravar, ler_configuracoes
from app.modulos.servicos import repositorio as servicos

router = APIRouter(prefix="/configuracoes", tags=["configurações"])


class Pendencia(BaseModel):
    campo: str  # "vagas" ou "servicos.{id}.duracao_min"
    mensagem: str  # em linguagem simples, direto para a tela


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
    pendencias_previsao: list[Pendencia] | None = None  # só admin: o que falta para ligar


class MudancaDeConfiguracoes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vagas: Annotated[int, Field(ge=1, le=20)] | None = None
    previsao_ativa: bool | None = None
    # {"<id do tipo de lavagem>": minutos}: o "Salvar" da tela grava tudo numa chamada só.
    duracoes: dict[int, Annotated[int, Field(ge=5, le=240)]] | None = None


def _visiveis(conexao: Any, c: Configuracoes, papel: str) -> dict[str, Any]:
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
    if papel in ("operador", "admin"):
        corpo["prioridade_n"] = c.prioridade_n
    if papel == "admin":
        corpo["whatsapp_avisos"] = list(c.whatsapp_avisos)
        corpo["pendencias_previsao"] = pendencias_da_previsao(conexao, c.vagas)
    return corpo


@router.get(
    "",
    response_model=ConfiguracoesVisiveis,
    response_model_exclude_none=True,
    summary="Configurações visíveis para o meu papel",
)
def ler(usuario: UsuarioLogadoDep, conexao: ConexaoDep, agora: AgoraDep) -> Any:
    """O admin recebe também `pendencias_previsao`: o que falta para ligar o tempo previsto."""
    c = conferir_na_leitura(conexao, agora)
    return _visiveis(conexao, c, usuario.papel)


@router.patch(
    "",
    response_model=ConfiguracoesVisiveis,
    response_model_exclude_none=True,
    summary="Muda vagas e o interruptor do tempo previsto (admin)",
    responses={422: {"description": "dados_invalidos ou previsao_incompleta"}},
)
def mudar(
    dados: MudancaDeConfiguracoes, admin: AdminDep, conexao: ConexaoDep, agora: AgoraDep
) -> Any:
    """Só as chaves enviadas mudam, todas numa transação: se qualquer valor for inválido, nada é
    gravado. `duracoes` grava o tempo de cada tipo (5 a 240 min; tipo inexistente → 422), com uma
    linha em `servicos_historico` por tipo alterado. Ligar `previsao_ativa` exige `vagas ≥ 1` e
    todos os tipos ativos com tempo (já contando os tempos enviados); senão **422**
    `previsao_incompleta`, com a lista do que falta em `detalhes`. Cada chave alterada grava uma
    linha em `configuracoes_historico`."""
    with transacao_imediata(conexao):
        if dados.duracoes:
            desconhecidos = sorted(set(dados.duracoes) - servicos.ids_existentes(conexao))
            if desconhecidos:
                raise ErroApp(
                    422,
                    "dados_invalidos",
                    "Confira os dados enviados",
                    detalhes=[
                        {
                            "campo": f"body.duracoes.{i}",
                            "mensagem": "Tipo de lavagem não encontrado",
                        }
                        for i in desconhecidos
                    ],
                )
            for servico_id, minutos in sorted(dados.duracoes.items()):
                servicos.mudar_duracao(
                    conexao, servico_id, minutos, agora=agora, usuario_id=admin.id
                )
        atual = ler_configuracoes(conexao)
        vagas = dados.vagas if dados.vagas is not None else atual.vagas
        ligar = dados.previsao_ativa if dados.previsao_ativa is not None else atual.previsao_ativa
        if dados.previsao_ativa and (pendencias := pendencias_da_previsao(conexao, vagas)):
            raise ErroApp(
                422,
                "previsao_incompleta",
                "Para mostrar o tempo previsto, preencha o que falta",
                detalhes=pendencias,
            )
        if dados.vagas is not None:
            gravar(conexao, "vagas", str(vagas), usuario_id=admin.id, agora=agora)
        if dados.previsao_ativa is not None:
            gravar(
                conexao, "previsao_ativa", "1" if ligar else "0", usuario_id=admin.id, agora=agora
            )
        c = desligar_se_incompleta(conexao, agora)
    return _visiveis(conexao, c, admin.papel)
