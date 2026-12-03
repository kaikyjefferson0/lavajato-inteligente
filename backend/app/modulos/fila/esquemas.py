"""Respostas de /fila: a visão da equipe (fila inteira) e a do cliente (só a própria posição)."""

from typing import Literal

from pydantic import BaseModel

from app.modulos.atendimentos.esquemas import Atendimento
from app.modulos.atendimentos.transicoes import Status
from app.modulos.fila.ordem import Motivo


class InicioDoProximo(BaseModel):
    """Corpo do POST /fila/proximo: o carro que o operador viu como "Próximo da fila"."""

    # Diferente do primeiro da ordem na hora de gravar → 409 status_mudou e nada é iniciado.
    # Ausente: inicia o primeiro da ordem, seja quem for (o front sempre manda).
    atendimento_id_esperado: int | None = None


class ItemDaOrdem(BaseModel):
    posicao: int
    motivo: Motivo
    atendimento: Atendimento
    previsto: str | None = None  # ISO UTC, já arredondado; null com a previsão desligada
    atrasado: bool | None = None  # na fila é sempre false (com a previsão ligada)


type StatusDoAviso = Literal[
    "pendente", "registrada", "enviada", "entregue", "lida", "falhou", "ignorada"
]


class AvisoWhatsApp(BaseModel):
    """O último aviso por WhatsApp do atendimento (seção 12), para o ícone do card."""

    tipo: Literal["iniciou", "concluiu", "entrega"] | None  # None: nenhum aviso nem mensagem
    status: StatusDoAviso | None  # None: aviso desligado pelo admin (nenhuma linha)
    erro: str | None  # o motivo, em linguagem simples (falhou ou ignorada)
    motivo: str | None  # código: sem_consentimento, sem_celular, 131031...
    # A última mensagem de andamento (iniciou/concluiu), com o link de acompanhamento: é o texto
    # do botão "Enviar pelo WhatsApp" (wa.me).
    texto: str | None


class EmLavagem(Atendimento):
    previsto: str | None = None  # iniciado_em + duração; null se atrasado ou desligada
    atrasado: bool | None = None  # true: passou do tempo previsto
    whatsapp: AvisoWhatsApp | None = None


class ProntoParaEntrega(Atendimento):
    valor_a_cobrar_centavos: int  # D16: o operador vê o valor daquele atendimento na entrega
    whatsapp: AvisoWhatsApp | None = None


class FilaDaEquipe(BaseModel):
    visao: Literal["equipe"] = "equipe"
    ordem: list[ItemDaOrdem]
    em_lavagem: list[EmLavagem]  # o que entrou primeiro na vaga vem primeiro
    # Todo concluído ainda não entregue, de qualquer dia, o mais recente primeiro.
    concluidos: list[ProntoParaEntrega]
    vagas: int
    prioridade_n: int
    previsao_ativa: bool
    # "console" (modo teste): o operador envia pelo wa.me; "cloud_api": envio automático.
    whatsapp_modo: Literal["cloud_api", "console"] = "console"


class MeuLugar(BaseModel):
    atendimento_id: int
    status: Status
    posicao: int | None  # só em `aguardando`: 1 = o próximo a lavar
    # Tempo previsto (seção 8): só em `aguardando` e `em_lavagem`, e só com a previsão ligada.
    previsto: str | None = None  # ISO UTC, arredondado para cima em blocos de 5 min
    minutos_restantes: int | None = None  # até `previsto`
    atrasado: bool | None = None  # em lavagem e passou do tempo: sem horário no passado


class FilaDoCliente(BaseModel):
    visao: Literal["cliente"] = "cliente"
    meu: MeuLugar | None  # None: sem pedido ativo
    previsao_ativa: bool
