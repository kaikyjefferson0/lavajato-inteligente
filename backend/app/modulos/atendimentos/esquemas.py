"""Corpos e respostas de /atendimentos."""

from datetime import date, time
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, model_validator

from app.modulos.atendimentos.regras import converter_horario, normalizar_modelo, normalizar_placa
from app.modulos.atendimentos.transicoes import FormaPagamento, Status
from app.modulos.usuarios.esquemas import Celular, Nome

Placa = Annotated[str, Field(max_length=20), AfterValidator(normalizar_placa)]
Modelo = Annotated[str, Field(max_length=200), AfterValidator(normalizar_modelo)]
Horario = Annotated[time, BeforeValidator(converter_horario)]


class NovoAgendamento(BaseModel):
    """Cliente agendando pelo app (origem `app`). Nome e celular vêm da conta."""

    servico_id: int
    data: date
    horario: Horario
    placa: Placa
    modelo: Modelo
    # Opt-in contextual: true grava o consentimento na conta; false não mexe no que já existe.
    avisar_whatsapp: bool = False


class NovoBalcao(BaseModel):
    """Operador ou admin cadastrando quem chegou sem agendar (origem `balcao`)."""

    nome: Nome
    placa: Placa
    modelo: Modelo
    servico_id: int
    celular: Celular | None = None
    consentimento_whatsapp: bool = False

    @model_validator(mode="after")
    def _consentimento_precisa_de_celular(self) -> Self:
        if self.consentimento_whatsapp and self.celular is None:
            raise ValueError("Informe o celular para o cliente receber avisos pelo WhatsApp")
        return self


class Remarcacao(BaseModel):
    data: date
    horario: Horario


class MudancaDeStatus(BaseModel):
    status: Status
    # O status que a tela mostrava. Diferente do atual → 409 status_mudou (outro operador mexeu).
    status_atual: Status | None = None
    # Obrigatória na entrega (`entregue`; sem ela → 422 pagamento_obrigatorio); ignorada no resto.
    forma_pagamento: FormaPagamento | None = None


class Atendimento(BaseModel):
    id: int
    origem: Literal["app", "balcao"]
    nome_cliente: str
    celular: str | None
    whatsapp_consentimento: bool
    placa: str
    modelo: str
    servico_id: int
    servico_nome: str
    preco_centavos: int | None  # D16: o operador só vê o valor na entrega (PR da entrega)
    duracao_min: int | None
    data_agendada: date
    horario_agendado: str | None
    agendado_para: str | None
    status: Status
    cliente_novo: bool | None
    chegada_em: str | None
    iniciado_em: str | None
    concluido_em: str | None
    cancelado_em: str | None
    nao_compareceu_em: str | None
    entregue_em: str | None
    forma_pagamento: FormaPagamento | None
    criado_em: str


class AtendimentoMudado(Atendimento):
    """Resposta do PATCH /status. `mensagem_entrega` só vem na entrega de um cliente de balcão:
    o agradecimento pronto, para o operador copiar (D10: o balcão não tem chat)."""

    mensagem_entrega: str | None = None


class ListaAtendimentos(BaseModel):
    itens: list[Atendimento]
