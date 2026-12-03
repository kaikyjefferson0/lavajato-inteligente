"""GET /configuracoes (o que cada papel pode ler, tabela 9.2) e PATCH /configuracoes (admin).

A tela do cliente usa os dias de funcionamento, a antecedência e o horizonte para montar os
botões de data; a grade de cada dia vem de GET /horarios-disponiveis. Nesta versão o PATCH
aceita `vagas`, `previsao_ativa`, `duracoes` (o tempo de cada tipo de lavagem, seção 8), o PIX
(`pix_chave`, `pix_tipo`, `pix_nome`, seção 13), `whatsapp_avisos` e `prioridade_n` (o N da fila,
seção 7), tudo numa transação.
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.core.banco import transacao_imediata
from app.core.config import settings
from app.core.erros import ErroApp
from app.core.esquema import CONFIGURACOES_PIX
from app.core.relogio import AgoraDep
from app.modulos.autenticacao.dependencias import AdminDep, ConexaoDep, UsuarioLogadoDep
from app.modulos.configuracoes.pix import TIPOS_PIX, normalizar_chave, validar_nome
from app.modulos.configuracoes.previsao import (
    conferir_na_leitura,
    desligar_se_incompleta,
    pendencias_da_previsao,
)
from app.modulos.configuracoes.repositorio import Configuracoes, gravar, ler_configuracoes
from app.modulos.mensagens.textos import TipoDoBot
from app.modulos.servicos import repositorio as servicos
from app.modulos.tempo_real.dependencias import HubDep, TextosDep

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
    # Só admin: "cloud_api" (WHATSAPP_ATIVO=true) ou "console" (modo teste, envio pelo wa.me).
    whatsapp_modo: Literal["cloud_api", "console"] | None = None
    pendencias_previsao: list[Pendencia] | None = None  # só admin: o que falta para ligar
    # Só admin. O cliente recebe a chave apenas dentro da mensagem do bot (seção 13).
    pix_chave: str | None = None  # normalizada; "" = sem PIX
    pix_tipo: str | None = None  # celular, email, cpf_cnpj ou aleatoria
    pix_nome: str | None = None  # quem recebe
    # Só admin: o modelo da mensagem de início (config/mensagens-bot.json), para a prévia do PIX
    # mostrar a mensagem inteira e avisar quando o modelo não tem {pix}.
    modelo_iniciou: str | None = None


class MudancaDeConfiguracoes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vagas: Annotated[int, Field(ge=1, le=20)] | None = None
    # A cada N clientes novos iniciados hoje, a vez é de um antigo (seção 7).
    prioridade_n: Annotated[int, Field(ge=1, le=10)] | None = None
    previsao_ativa: bool | None = None
    # {"<id do tipo de lavagem>": minutos}: o "Salvar" da tela grava tudo numa chamada só.
    duracoes: dict[int, Annotated[int, Field(ge=5, le=240)]] | None = None
    # PIX do lava-jato (seção 13): chave vazia = sem PIX nas mensagens.
    pix_chave: Annotated[str, Field(max_length=120)] | None = None
    pix_tipo: Annotated[str, Field(max_length=20)] | None = None
    pix_nome: Annotated[str, Field(max_length=120)] | None = None
    # Avisos por WhatsApp ligados (seção 12). A lista substitui a anterior; [] desliga todos.
    whatsapp_avisos: list[Literal["iniciou", "concluiu", "entrega"]] | None = None


_AVISOS = ("iniciou", "concluiu", "entrega")


def _pix_novo(conexao: Any, dados: MudancaDeConfiguracoes) -> dict[str, str]:
    """Os três valores do PIX já validados e normalizados, ou 422 no campo certo.

    Combina o que foi enviado com o que está gravado: trocar só o tipo confere a chave guardada.
    Chave vazia desliga o PIX (o tipo e o nome podem ficar vazios)."""
    linhas = conexao.execute(
        f"SELECT chave, valor FROM configuracoes WHERE chave IN ({', '.join(['%s'] * 3)})",
        CONFIGURACOES_PIX,
    ).fetchall()
    gravado = {linha["chave"]: linha["valor"] for linha in linhas}
    enviado = {"pix_chave": dados.pix_chave, "pix_tipo": dados.pix_tipo, "pix_nome": dados.pix_nome}
    valores = {
        chave: (enviado[chave] if enviado[chave] is not None else gravado.get(chave, "")).strip()
        for chave in CONFIGURACOES_PIX
    }
    erros: list[dict[str, str]] = []
    tipo = valores["pix_tipo"]
    if tipo and tipo not in TIPOS_PIX:
        erros.append({"campo": "body.pix_tipo", "mensagem": "Escolha o tipo da chave PIX"})
    elif valores["pix_chave"]:
        if not tipo:
            erros.append({"campo": "body.pix_tipo", "mensagem": "Escolha o tipo da chave PIX"})
        else:
            try:
                valores["pix_chave"] = normalizar_chave(tipo, valores["pix_chave"])
            except ValueError as erro:
                erros.append({"campo": "body.pix_chave", "mensagem": str(erro)})
        try:
            valores["pix_nome"] = validar_nome(valores["pix_nome"])
        except ValueError as erro:
            erros.append({"campo": "body.pix_nome", "mensagem": str(erro)})
    if erros:
        raise ErroApp(422, "dados_invalidos", "Confira os dados enviados", detalhes=erros)
    return valores


def _visiveis(
    conexao: Any, c: Configuracoes, papel: str, textos: dict[TipoDoBot, str]
) -> dict[str, Any]:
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
        corpo["whatsapp_avisos"] = [a for a in _AVISOS if a in c.whatsapp_avisos]
        corpo["whatsapp_modo"] = settings.whatsapp_modo
        corpo["pendencias_previsao"] = pendencias_da_previsao(conexao, c.vagas)
        linhas = conexao.execute(
            f"SELECT chave, valor FROM configuracoes WHERE chave IN ({', '.join(['%s'] * 3)})",
            CONFIGURACOES_PIX,
        ).fetchall()
        gravado = {linha["chave"]: linha["valor"] for linha in linhas}
        corpo.update({chave: gravado.get(chave, "") for chave in CONFIGURACOES_PIX})
        corpo["modelo_iniciou"] = textos["iniciou"]
    return corpo


@router.get(
    "",
    response_model=ConfiguracoesVisiveis,
    response_model_exclude_none=True,
    summary="Configurações visíveis para o meu papel",
)
def ler(usuario: UsuarioLogadoDep, conexao: ConexaoDep, agora: AgoraDep, textos: TextosDep) -> Any:
    """O admin recebe também `pendencias_previsao`: o que falta para ligar o tempo previsto."""
    c = conferir_na_leitura(conexao, agora)
    return _visiveis(conexao, c, usuario.papel, textos)


@router.patch(
    "",
    response_model=ConfiguracoesVisiveis,
    response_model_exclude_none=True,
    summary="Muda vagas, prioridade da fila, tempo previsto, PIX e avisos por WhatsApp (admin)",
    responses={422: {"description": "dados_invalidos ou previsao_incompleta"}},
)
def mudar(
    dados: MudancaDeConfiguracoes,
    admin: AdminDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    hub: HubDep,
    textos: TextosDep,
) -> Any:
    """Só as chaves enviadas mudam, todas numa transação: se qualquer valor for inválido, nada é
    gravado. `duracoes` grava o tempo de cada tipo (5 a 240 min; tipo inexistente → 422), com uma
    linha em `servicos_historico` por tipo alterado. Ligar `previsao_ativa` exige `vagas ≥ 1` e
    todos os tipos ativos com tempo (já contando os tempos enviados); senão **422**
    `previsao_incompleta`, com a lista do que falta em `detalhes`. Cada chave alterada grava uma
    linha em `configuracoes_historico`.

    PIX: `pix_tipo` (celular, email, cpf_cnpj, aleatoria), `pix_chave` validada pelo tipo
    (celular E.164, e-mail, CPF/CNPJ com dígitos verificadores, aleatória no formato UUID) e
    `pix_nome`; erro → 422 no campo. `prioridade_n` (1 a 10) é o N da fila (seção 7). Depois do
    commit, a fila é avisada no tempo real (vagas e tempos mudam a previsão; o N muda a ordem)."""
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
        if dados.prioridade_n is not None:
            gravar(
                conexao, "prioridade_n", str(dados.prioridade_n), usuario_id=admin.id, agora=agora
            )
        if dados.previsao_ativa is not None:
            gravar(
                conexao, "previsao_ativa", "1" if ligar else "0", usuario_id=admin.id, agora=agora
            )
        if dados.whatsapp_avisos is not None:
            ligados = [a for a in _AVISOS if a in dados.whatsapp_avisos]
            gravar(conexao, "whatsapp_avisos", ",".join(ligados), usuario_id=admin.id, agora=agora)
        if (dados.pix_chave, dados.pix_tipo, dados.pix_nome) != (None, None, None):
            for chave, valor in _pix_novo(conexao, dados).items():
                gravar(conexao, chave, valor, usuario_id=admin.id, agora=agora)
        c = desligar_se_incompleta(conexao, agora)
    mudou_a_fila = (dados.vagas, dados.previsao_ativa, dados.prioridade_n) != (None, None, None)
    if mudou_a_fila or dados.duracoes:
        hub.publicar_fila(agora)
    return _visiveis(conexao, c, admin.papel, textos)
