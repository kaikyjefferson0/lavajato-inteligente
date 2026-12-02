"""Rotas de /atendimentos: agendar, balcão, listar, remarcar e mudar o status.

Uma URL responde de acordo com o papel (A6): o cliente agenda e vê só os seus; operador e admin
cadastram o balcão e operam a agenda do dia. Toda escrita grava o evento na mesma transação.
"""

from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Query, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from app.core.banco import Conexao, transacao_imediata
from app.core.config import settings
from app.core.erros import ErroApp
from app.core.relogio import AgoraDep
from app.modulos.acompanhamento.servico import gerar_token
from app.modulos.agenda.regras import hoje_local
from app.modulos.agenda.servico import reservar_horario
from app.modulos.atendimentos import repositorio
from app.modulos.atendimentos.esquemas import (
    Atendimento,
    AtendimentoMudado,
    ListaAtendimentos,
    MudancaDeStatus,
    NovoAgendamento,
    NovoBalcao,
    Remarcacao,
)
from app.modulos.atendimentos.regras import horario_texto, trecho_de_placa
from app.modulos.atendimentos.transicoes import (
    PRAZO_DESFAZER_CHECK_IN,
    PRAZO_DESFAZER_CONCLUIR,
    PRAZO_DESFAZER_ENTREGA,
    PRAZO_DESFAZER_INICIO,
    Status,
    Veredito,
    avaliar,
)
from app.modulos.atendimentos.varredura import varrer_nao_compareceu
from app.modulos.autenticacao.dependencias import (
    ConexaoDep,
    UsuarioLogado,
    UsuarioLogadoDep,
    exigir_papel,
)
from app.modulos.autenticacao.repositorio import iso
from app.modulos.configuracoes.repositorio import ler_configuracoes
from app.modulos.mensagens import servico as mensagens
from app.modulos.notificacoes import outbox
from app.modulos.notificacoes.dependencias import DespachanteDep
from app.modulos.servicos import repositorio as servicos
from app.modulos.tempo_real.dependencias import HubDep, TextosDep
from app.modulos.usuarios import repositorio as usuarios

router = APIRouter(prefix="/atendimentos", tags=["atendimentos"])

ClienteDep = Annotated[UsuarioLogado, Depends(exigir_papel("cliente"))]

_NAO_ENCONTRADO = ErroApp(404, "nao_encontrado", "Atendimento não encontrado")
_STATUS_MUDOU = ErroApp(
    409, "status_mudou", "Outra pessoa já mudou este atendimento. A lista foi atualizada"
)


def para_dict(linha: Any, papel: str) -> dict[str, Any]:
    return {
        "id": linha["id"],
        "origem": linha["origem"],
        "nome_cliente": linha["nome_cliente"],
        "celular": linha["celular"],
        "whatsapp_consentimento": bool(linha["whatsapp_consentimento"]),
        "placa": linha["placa"],
        "modelo": linha["modelo"],
        "servico_id": linha["servico_id"],
        "servico_nome": linha["servico_nome"],
        "preco_centavos": None if papel == "operador" else linha["preco_centavos"],
        "duracao_min": linha["duracao_min"],
        "data_agendada": linha["data_agendada"],
        "horario_agendado": linha["horario_agendado"],
        "agendado_para": linha["agendado_para"],
        "status": linha["status"],
        "cliente_novo": None if linha["cliente_novo"] is None else bool(linha["cliente_novo"]),
        "chegada_em": linha["chegada_em"],
        "iniciado_em": linha["iniciado_em"],
        "concluido_em": linha["concluido_em"],
        "cancelado_em": linha["cancelado_em"],
        "nao_compareceu_em": linha["nao_compareceu_em"],
        "entregue_em": linha["entregue_em"],
        "forma_pagamento": linha["forma_pagamento"],
        "criado_em": linha["criado_em"],
    }


def _validar[M: BaseModel](modelo: type[M], corpo: Any) -> M:
    """Valida o corpo no modelo do papel, com o mesmo 422 (campo `body.<nome>`) do FastAPI."""
    try:
        return modelo.model_validate(corpo)
    except ValidationError as erro:
        raise RequestValidationError(
            [
                {**detalhe, "loc": ("body", *detalhe["loc"])}
                for detalhe in erro.errors(include_url=False, include_context=False)
            ]
        ) from None


def _servico_ativo(conexao: Conexao, servico_id: int) -> Any:
    servico = servicos.buscar_ativo(conexao, servico_id)
    if servico is None:
        raise RequestValidationError(
            [
                {
                    "loc": ("body", "servico_id"),
                    "msg": "Escolha um tipo de lavagem da lista",
                    "type": "value_error",
                }
            ]
        )
    return servico


def _do_usuario(conexao: Conexao, atendimento_id: int, usuario: UsuarioLogado) -> Any:
    """O atendimento, ou 404 se não existe ou é de outro cliente (não revela que existe)."""
    linha = repositorio.buscar(conexao, atendimento_id)
    if linha is None or (usuario.papel == "cliente" and linha["usuario_id"] != usuario.id):
        raise _NAO_ENCONTRADO
    return linha


def _copia_do_servico(servico: Any) -> dict[str, Any]:
    return {
        "servico_id": servico["id"],
        "servico_nome": servico["nome"],
        "preco_centavos": servico["preco_centavos"],
        "duracao_min": servico["duracao_min"],
    }


def _agendar(conexao: Conexao, dados: NovoAgendamento, usuario: UsuarioLogado, agora: Any) -> int:
    servico = _servico_ativo(conexao, dados.servico_id)
    c = ler_configuracoes(conexao)
    with transacao_imediata(conexao):
        repositorio.recusar_se_ocupado(conexao, usuario_id=usuario.id, placa=dados.placa)
        inicio = reservar_horario(conexao, c, dados.data, dados.horario, agora)
        if dados.avisar_whatsapp:
            # Opt-in contextual (seção 5.1): ação explícita do cliente. False não retira nada.
            usuarios.atualizar_proprio(conexao, usuario.id, {"whatsapp_consentimento": True}, agora)
        conta = usuarios.buscar_por_id(conexao, usuario.id)
        atendimento_id = repositorio.inserir(
            conexao,
            {
                "origem": "app",
                "usuario_id": usuario.id,
                "criado_por_id": usuario.id,
                "nome_cliente": conta["nome"],
                "celular": conta["celular"],
                "whatsapp_consentimento": int(bool(conta["whatsapp_consentimento"])),
                "placa": dados.placa,
                "modelo": dados.modelo,
                **_copia_do_servico(servico),
                "agendado_para": iso(inicio),
                "data_agendada": dados.data.isoformat(),
                "horario_agendado": horario_texto(dados.horario),
                "status": "agendado",
                "criado_em": iso(agora),
                "atualizado_em": iso(agora),
            },
        )
        repositorio.registrar_evento(
            conexao,
            atendimento_id=atendimento_id,
            tipo="criado",
            em=agora,
            usuario_id=usuario.id,
            status_para="agendado",
        )
    return atendimento_id


def _cadastrar_balcao(
    conexao: Conexao, dados: NovoBalcao, usuario: UsuarioLogado, agora: Any
) -> int:
    servico = _servico_ativo(conexao, dados.servico_id)
    with transacao_imediata(conexao):
        repositorio.recusar_se_ocupado(conexao, usuario_id=None, placa=dados.placa)
        atendimento_id = repositorio.inserir(
            conexao,
            {
                "origem": "balcao",
                "usuario_id": None,
                "criado_por_id": usuario.id,
                "nome_cliente": dados.nome,
                "celular": dados.celular,
                "whatsapp_consentimento": int(dados.consentimento_whatsapp),
                "placa": dados.placa,
                "modelo": dados.modelo,
                **_copia_do_servico(servico),
                "data_agendada": hoje_local(agora, settings.fuso).isoformat(),
                "status": "aguardando",
                "chegada_em": iso(agora),
                "token_acompanhamento": gerar_token(),
                "cliente_novo": int(
                    repositorio.eh_cliente_novo(conexao, usuario_id=None, placa=dados.placa)
                ),
                "criado_em": iso(agora),
                "atualizado_em": iso(agora),
            },
        )
        repositorio.registrar_evento(
            conexao,
            atendimento_id=atendimento_id,
            tipo="criado",
            em=agora,
            usuario_id=usuario.id,
            status_para="aguardando",
        )
    return atendimento_id


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=Atendimento,
    summary="Agendar (cliente) ou cadastrar cliente de balcão (operador e admin)",
    responses={
        403: {"description": "O corpo é do outro papel"},
        409: {"description": "pedido_ativo, placa_ativa ou horario_lotado"},
        422: {"description": "dados_invalidos, fora_da_janela ou fora_do_funcionamento"},
    },
)
def criar(
    usuario: UsuarioLogadoDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    hub: HubDep,
    corpo: Annotated[
        dict[str, Any],
        Body(
            description=(
                "Cliente: `{servico_id, data, horario, placa, modelo, avisar_whatsapp}` → "
                "`agendado`. Operador/admin: `{nome, placa, modelo, servico_id, celular?, "
                "consentimento_whatsapp?}` → `aguardando` (balcão)."
            )
        ),
    ],
) -> Any:
    if usuario.papel == "cliente":
        modelo_do_papel, modelo_do_outro = NovoAgendamento, NovoBalcao
    else:
        modelo_do_papel, modelo_do_outro = NovoBalcao, NovoAgendamento
    try:
        dados = _validar(modelo_do_papel, corpo)
    except RequestValidationError as invalido:
        # Corpo válido só para o outro papel: é falta de permissão, não dado inválido.
        try:
            modelo_do_outro.model_validate(corpo)
        except ValidationError:
            raise invalido from None
        raise ErroApp(403, "sem_permissao", "Você não tem permissão para isso") from None

    if isinstance(dados, NovoAgendamento):
        atendimento_id = _agendar(conexao, dados, usuario, agora)
    else:
        assert isinstance(dados, NovoBalcao)
        atendimento_id = _cadastrar_balcao(conexao, dados, usuario, agora)
    hub.publicar_fila(agora)  # depois do commit; agendar não gera mensagem do bot
    return para_dict(repositorio.buscar(conexao, atendimento_id), usuario.papel)


@router.get("", response_model=ListaAtendimentos, summary="Listar atendimentos")
def listar(
    usuario: UsuarioLogadoDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    hub: HubDep,
    data: date | None = None,
    status_: Annotated[list[Status] | None, Query(alias="status")] = None,
    ativo: bool | None = None,
    placa: Annotated[
        str | None,
        Query(
            max_length=20,
            description="Equipe: parte da placa (maiúsculas, hífen e espaço não importam); "
            "busca só nos atendimentos de hoje",
        ),
    ] = None,
) -> Any:
    """Cliente: só os próprios, o mais recente primeiro (`?ativo=true` para o pedido atual).

    Operador e admin: todos, na ordem da agenda, filtrando por `?data=` e `?status=` (repetível).
    `?placa=` busca por parte da placa, só no dia de hoje (Recife): é a busca da tela de operação.
    """
    varrer_nao_compareceu(conexao, agora, hub)
    if usuario.papel == "cliente":
        if placa is not None:
            raise ErroApp(403, "sem_permissao", "Você não tem permissão para isso")
        linhas = repositorio.listar(conexao, usuario_id=usuario.id, ativo=ativo)
    elif placa is not None:
        trecho = trecho_de_placa(placa)
        if not trecho:
            raise RequestValidationError(
                [
                    {
                        "loc": ("query", "placa"),
                        "msg": "Digite pelo menos uma letra ou número da placa",
                        "type": "value_error",
                    }
                ]
            )
        linhas = repositorio.listar(
            conexao,
            dia=hoje_local(agora, settings.fuso),
            status=status_,
            ativo=ativo,
            placa_contem=trecho,
        )
    else:
        linhas = repositorio.listar(conexao, dia=data, status=status_, ativo=ativo)
    return {"itens": [para_dict(linha, usuario.papel) for linha in linhas]}


@router.get("/{atendimento_id}", response_model=Atendimento, summary="Um atendimento")
def detalhar(
    atendimento_id: int,
    usuario: UsuarioLogadoDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    hub: HubDep,
) -> Any:
    varrer_nao_compareceu(conexao, agora, hub)
    return para_dict(_do_usuario(conexao, atendimento_id, usuario), usuario.papel)


@router.patch(
    "/{atendimento_id}",
    response_model=Atendimento,
    summary="Remarcar data e horário (cliente dono, só em agendado)",
    responses={
        404: {"description": "Não existe ou não é seu"},
        409: {"description": "transicao_invalida, horario_lotado ou status_mudou"},
        422: {"description": "fora_da_janela ou fora_do_funcionamento"},
    },
)
def remarcar(
    atendimento_id: int,
    dados: Remarcacao,
    usuario: ClienteDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    hub: HubDep,
) -> Any:
    """Mesmas validações do agendamento (funcionamento, janela, capacidade), sem contar a si."""
    atual = _do_usuario(conexao, atendimento_id, usuario)
    if atual["status"] != "agendado":
        raise ErroApp(
            409, "transicao_invalida", "Só dá para remarcar enquanto a lavagem está agendada"
        )
    novo_horario = horario_texto(dados.horario)
    if (atual["data_agendada"], atual["horario_agendado"]) == (
        dados.data.isoformat(),
        novo_horario,
    ):
        return para_dict(atual, usuario.papel)
    c = ler_configuracoes(conexao)
    with transacao_imediata(conexao):
        inicio = reservar_horario(
            conexao, c, dados.data, dados.horario, agora, exceto_id=atendimento_id
        )
        if not repositorio.remarcar(
            conexao,
            atendimento_id,
            dia=dados.data,
            horario=novo_horario,
            agendado_para=inicio,
            agora=agora,
        ):
            raise _STATUS_MUDOU
        repositorio.registrar_evento(
            conexao,
            atendimento_id=atendimento_id,
            tipo="remarcado",
            em=agora,
            usuario_id=usuario.id,
            detalhe={
                "de": f"{atual['data_agendada']} {atual['horario_agendado']}",
                "para": f"{dados.data.isoformat()} {novo_horario}",
            },
        )
    hub.publicar_fila(agora)
    return para_dict(repositorio.buscar(conexao, atendimento_id), usuario.papel)


_MENSAGEM_INVALIDA: dict[str, str] = {
    "cancelado": "Esse atendimento não pode mais ser cancelado por aqui",
    "aguardando": "Esse atendimento não está agendado, então não dá para fazer o check-in",
    "nao_compareceu": "Só dá para marcar quem ainda está agendado",
    "em_lavagem": "Para começar a lavar, use Iniciar lavagem: ele segue a ordem da fila",
    "concluido": "Só dá para concluir um carro que está sendo lavado",
    "entregue": "Só dá para entregar um carro que está pronto",
}


def _conferir_desfazer_entrega(conexao: Conexao, atual: Any, agora: datetime) -> None:
    """`entregue → concluido` só para corrigir uma entrega registrada por engano (409 senão).
    Também recusa se a conta ou a placa já têm outro pedido ativo (o cliente agendou de novo):
    voltar a `concluido` daria dois pedidos ativos (P2)."""
    motivo: str | None = None
    if (
        atual["entregue_em"] is None
        or agora - datetime.fromisoformat(atual["entregue_em"]) > PRAZO_DESFAZER_ENTREGA
    ):
        motivo = "Já passaram 2 minutos desde a entrega"
    else:
        try:
            repositorio.recusar_se_ocupado(
                conexao, usuario_id=atual["usuario_id"], placa=atual["placa"], exceto_id=atual["id"]
            )
        except ErroApp:
            motivo = "Já existe outra lavagem ativa para este cliente ou esta placa"
    if motivo is not None:
        raise ErroApp(409, "desfazer_indisponivel", f"Não dá mais para desfazer: {motivo.lower()}")


def _conferir_desfazer_inicio(atual: Any, agora: datetime) -> None:
    """`em_lavagem → aguardando` só para corrigir um "Iniciar lavagem" tocado por engano."""
    if (
        atual["iniciado_em"] is None
        or agora - datetime.fromisoformat(atual["iniciado_em"]) > PRAZO_DESFAZER_INICIO
    ):
        raise ErroApp(
            409,
            "desfazer_indisponivel",
            "Não dá mais para desfazer: já passaram 2 minutos desde o início da lavagem",
        )


def _conferir_desfazer_concluir(atual: Any, agora: datetime) -> None:
    """`concluido → em_lavagem` só para corrigir um "Concluir" tocado por engano (409 senão)."""
    motivo: str | None = None
    if atual["status"] == "entregue" or atual["entregue_em"] is not None:
        motivo = "O carro já foi entregue"
    elif atual["status"] != "concluido":
        motivo = "A lavagem não está concluída"
    elif (
        atual["concluido_em"] is None
        or agora - datetime.fromisoformat(atual["concluido_em"]) > PRAZO_DESFAZER_CONCLUIR
    ):
        motivo = "Já passaram 2 minutos desde a conclusão"
    if motivo is not None:
        raise ErroApp(409, "desfazer_indisponivel", f"Não dá mais para desfazer: {motivo.lower()}")


def _conferir_desfazer_check_in(atual: Any, agora: datetime) -> None:
    """`aguardando → agendado` só para corrigir um "Chegou" na linha errada (409 senão)."""
    motivo: str | None = None
    if atual["status"] != "aguardando" or atual["iniciado_em"] is not None:
        motivo = "A lavagem já começou ou o cliente não está na fila"
    elif atual["origem"] != "app":
        motivo = "Cliente de balcão não tem agendamento para onde voltar"
    elif (
        atual["chegada_em"] is None
        or agora - datetime.fromisoformat(atual["chegada_em"]) > PRAZO_DESFAZER_CHECK_IN
    ):
        motivo = "Já passaram 2 minutos desde a chegada"
    if motivo is not None:
        raise ErroApp(409, "desfazer_indisponivel", f"Não dá mais para desfazer: {motivo.lower()}")


@router.patch(
    "/{atendimento_id}/status",
    response_model=AtendimentoMudado,
    summary="Mudar o status (cancelar, check-in, não compareceu, concluir, entregar e desfazer)",
    responses={
        403: {"description": "O papel não faz essa ação"},
        404: {"description": "Não existe ou não é seu"},
        409: {
            "description": "transicao_invalida, status_mudou, fora_do_dia, antes_do_horario "
            "ou desfazer_indisponivel"
        },
        422: {"description": "pagamento_obrigatorio (entregar sem forma_pagamento)"},
    },
)
def mudar_status(
    atendimento_id: int,
    dados: MudancaDeStatus,
    usuario: UsuarioLogadoDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    hub: HubDep,
    textos: TextosDep,
    despachante: DespachanteDep,
    tarefas: BackgroundTasks,
) -> Any:
    """Transições da tabela de `transicoes.py`. O UPDATE é condicional ao status lido:
    se outro operador mexeu antes, 409 `status_mudou` (também quando `status_atual`, o que a
    tela mostrava, já não é o atual).

    Mensagens do bot, na mesma transação: "Concluir" grava a "concluiu"; desfazer o Iniciar ou o
    Concluir retira a mensagem que aquela ação gerou. Check-in e cancelamento não geram mensagem.
    Depois do commit, o hub avisa a fila e entrega (ou retira) a mensagem no chat do dono.

    WhatsApp (outbox, na mesma transação): "Concluir" grava o `lavagem_concluida` e "Entregar" o
    `veiculo_entregue` (se o admin ligou); desfazer marca como `ignorada` o aviso que ainda não
    saiu. O check-in gera o token do link público de acompanhamento (se ainda não tinha)."""
    atual = _do_usuario(conexao, atendimento_id, usuario)
    de: str = atual["status"]
    if dados.status_atual is not None and dados.status_atual != de:
        raise _STATUS_MUDOU
    veredito = avaliar(de, dados.status, usuario.papel)  # type: ignore[arg-type]
    if veredito is Veredito.SEM_PERMISSAO:
        raise ErroApp(403, "sem_permissao", "Você não tem permissão para isso")
    if dados.status == "agendado":
        # Desfazer o "Chegou": qualquer recusa tem o mesmo código, com o motivo na mensagem.
        _conferir_desfazer_check_in(atual, agora)
    elif dados.status == "aguardando" and de == "em_lavagem":
        # Desfazer o "Iniciar lavagem": volta para a fila na mesma posição (chegada mantida).
        _conferir_desfazer_inicio(atual, agora)
    elif dados.status == "em_lavagem" and de in ("concluido", "entregue"):
        # Desfazer o "Concluir". De `aguardando` não: esse caminho é só o POST /fila/proximo (D9).
        _conferir_desfazer_concluir(atual, agora)
    elif dados.status == "concluido" and de == "entregue":
        _conferir_desfazer_entrega(conexao, atual, agora)
    elif veredito is Veredito.INVALIDA:
        raise ErroApp(
            409,
            "transicao_invalida",
            _MENSAGEM_INVALIDA.get(dados.status, "Essa mudança de status não é permitida"),
        )
    if dados.status == "entregue" and dados.forma_pagamento is None:
        raise ErroApp(
            422,
            "pagamento_obrigatorio",
            "Escolha a forma de pagamento: PIX, dinheiro, débito ou crédito",
            detalhes=[
                {"campo": "body.forma_pagamento", "mensagem": "Escolha a forma de pagamento"}
            ],
        )

    extras: dict[str, Any] = {}
    detalhe: dict[str, Any] | None = None
    hoje = hoje_local(agora, settings.fuso).isoformat()
    desfaz_inicio = dados.status == "aguardando" and de == "em_lavagem"
    if (
        dados.status in ("aguardando", "nao_compareceu")
        and not desfaz_inicio
        and atual["data_agendada"] != hoje
    ):
        raise ErroApp(409, "fora_do_dia", "Isso só pode ser feito no dia agendado")
    if (
        dados.status == "nao_compareceu"
        and atual["agendado_para"] is not None
        and agora < datetime.fromisoformat(atual["agendado_para"])
    ):
        # P5 deixa marcar antes de acabar a tolerância, mas não antes do horário: o cliente
        # ainda nem está atrasado, e a ação não tem volta.
        raise ErroApp(409, "antes_do_horario", "Só dá para marcar depois do horário agendado")
    if desfaz_inicio:
        # chegada_em e cliente_novo ficam: a posição na fila é a mesma de antes do toque.
        extras["iniciado_em"] = None
        detalhe = {"motivo": "início desfeito"}
    elif dados.status == "aguardando":
        extras["chegada_em"] = iso(agora)
        # Desfazer o check-in mantém o token: o link mandado antes continua valendo.
        extras["token_acompanhamento"] = atual["token_acompanhamento"] or gerar_token()
        extras["cliente_novo"] = int(
            repositorio.eh_cliente_novo(
                conexao, usuario_id=atual["usuario_id"], placa=atual["placa"]
            )
        )
    elif dados.status == "nao_compareceu":
        extras["nao_compareceu_em"] = iso(agora)
        detalhe = {"motivo": "manual"}
    elif dados.status == "cancelado":
        extras["cancelado_em"] = iso(agora)
    elif dados.status == "agendado":
        extras["chegada_em"] = None
        extras["cliente_novo"] = None
        detalhe = {"motivo": "check-in desfeito"}
    elif dados.status == "concluido" and de == "entregue":
        extras["entregue_em"] = None
        extras["forma_pagamento"] = None
        detalhe = {"motivo": "entrega desfeita", "forma_pagamento": atual["forma_pagamento"]}
    elif dados.status == "concluido":
        extras["concluido_em"] = iso(agora)
    elif dados.status == "entregue":
        extras["entregue_em"] = iso(agora)
        extras["forma_pagamento"] = dados.forma_pagamento
        detalhe = {"forma_pagamento": dados.forma_pagamento}
    elif dados.status == "em_lavagem":
        extras["concluido_em"] = None
        detalhe = {"motivo": "conclusão desfeita"}

    desfaz_entrega = dados.status == "concluido" and de == "entregue"
    with transacao_imediata(conexao):
        if desfaz_entrega:
            # De novo dentro da trava: o cliente pode ter agendado entre a leitura e o UPDATE.
            _conferir_desfazer_entrega(conexao, atual, agora)
        if not repositorio.mudar_status(
            conexao, atendimento_id, de=de, para=dados.status, agora=agora, extras=extras
        ):
            raise _STATUS_MUDOU
        repositorio.registrar_evento(
            conexao,
            atendimento_id=atendimento_id,
            tipo="status",
            em=agora,
            usuario_id=usuario.id,
            status_de=de,
            status_para=dados.status,
            detalhe=detalhe,
        )
        depois = repositorio.buscar(conexao, atendimento_id)
        nova = retirada = None
        aviso: int | None = None
        if desfaz_entrega:
            retirada = mensagens.retirar(conexao, atendimento_id, "entrega", agora)
            outbox.ignorar_pendentes(conexao, atendimento_id, "entrega", agora)
        elif dados.status == "concluido":
            nova = mensagens.gravar(conexao, textos, "concluiu", depois, agora)
            aviso = outbox.registrar(conexao, depois, "concluiu", agora)
        elif dados.status == "entregue":
            nova = mensagens.gravar_entrega(conexao, textos, depois, agora)
            aviso = outbox.registrar(conexao, depois, "entrega", agora)
        elif desfaz_inicio:
            retirada = mensagens.retirar(conexao, atendimento_id, "iniciou", agora)
            outbox.ignorar_pendentes(conexao, atendimento_id, "iniciou", agora)
        elif dados.status == "em_lavagem":  # desfazer o Concluir
            retirada = mensagens.retirar(conexao, atendimento_id, "concluiu", agora)
            outbox.ignorar_pendentes(conexao, atendimento_id, "concluiu", agora)
    hub.publicar_fila(agora)
    if aviso is not None:
        tarefas.add_task(despachante.processar, [aviso])
    if nova is not None:
        hub.publicar_mensagem(nova.usuario_id, nova.dados)
    if retirada is not None:
        hub.publicar_mensagem_retirada(retirada.usuario_id, retirada.dados)
    resposta = para_dict(depois, usuario.papel)
    if dados.status == "entregue" and nova is not None and depois["usuario_id"] is None:
        # Balcão (D10): sem chat, o operador copia o agradecimento e manda por conta própria.
        resposta["mensagem_entrega"] = nova.dados["texto"]
    return resposta
