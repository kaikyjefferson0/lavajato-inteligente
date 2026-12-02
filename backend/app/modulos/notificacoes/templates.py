"""Templates de utilidade aprovados na Meta (idioma em WHATSAPP_IDIOMA, pt_BR) e o payload.

O texto de cada template está em docs/WHATSAPP.md; aqui ficam só o nome e a ordem das variáveis.
Regra pura: sem banco e sem rede.

- `lavagem_iniciada`: {{1}} primeiro nome, {{2}} veículo, {{3}} tipo de lavagem, {{4}} pagamento
  ("chave PIX <chave>" ou "é só pagar na retirada, no balcão"); botão de URL com o token.
- `lavagem_concluida`: {{1}} primeiro nome, {{2}} veículo, {{3}} tipo de lavagem, {{4}} hora da
  conclusão (HH:MM, Recife); botão de URL com o token.
- `veiculo_entregue`: {{1}} primeiro nome, {{2}} veículo, {{3}} tipo de lavagem, {{4}} chegada,
  {{5}} entrega. Sem botão (o link expira 24 h depois da entrega).
"""

from typing import Any, Literal

from app.modulos.configuracoes.pix import Pix, formatar_chave

type TipoDeAviso = Literal["iniciou", "concluiu", "entrega"]

TEMPLATES: dict[TipoDeAviso, str] = {
    "iniciou": "lavagem_iniciada",
    "concluiu": "lavagem_concluida",
    "entrega": "veiculo_entregue",
}
COM_BOTAO: frozenset[TipoDeAviso] = frozenset({"iniciou", "concluiu"})

SEM_PIX = "é só pagar na retirada, no balcão"


def primeiro_nome(nome: str) -> str:
    partes = nome.split()
    return partes[0] if partes else nome


def veiculo(modelo: str, placa: str) -> str:
    return f"{modelo} ({placa})"


def pagamento(pix: Pix | None) -> str:
    """O {{4}} da `lavagem_iniciada`. A Meta recusa parâmetro vazio: sem chave, o balcão."""
    return f"chave PIX {formatar_chave(pix)}" if pix is not None else SEM_PIX


def parametros(
    tipo: TipoDeAviso,
    atendimento: Any,
    *,
    pix: Pix | None = None,
    hora: str = "",
    data_entrada: str = "",
    data_saida: str = "",
) -> dict[str, Any]:
    """O que vai em `notificacoes.parametros`: o corpo, em ordem, e o token do botão."""
    base = [
        primeiro_nome(atendimento["nome_cliente"]),
        veiculo(atendimento["modelo"], atendimento["placa"]),
        atendimento["servico_nome"],
    ]
    if tipo == "iniciou":
        corpo = [*base, pagamento(pix)]
    elif tipo == "concluiu":
        corpo = [*base, hora]
    else:
        corpo = [*base, data_entrada, data_saida]
    botao = atendimento["token_acompanhamento"] if tipo in COM_BOTAO else None
    return {"corpo": corpo, "botao": botao}


def payload(destino: str, template: str, idioma: str, params: dict[str, Any]) -> dict[str, Any]:
    """O corpo do POST /{phone-number-id}/messages com `type: template`."""
    componentes: list[dict[str, Any]] = [
        {
            "type": "body",
            "parameters": [{"type": "text", "text": texto} for texto in params["corpo"]],
        }
    ]
    if params.get("botao"):
        componentes.append(
            {
                "type": "button",
                "sub_type": "url",
                "index": "0",
                "parameters": [{"type": "text", "text": params["botao"]}],
            }
        )
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": destino,
        "type": "template",
        "template": {"name": template, "language": {"code": idioma}, "components": componentes},
    }
