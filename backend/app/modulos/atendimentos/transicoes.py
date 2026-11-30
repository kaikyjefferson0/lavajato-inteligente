"""Máquina de status do atendimento (seção 6.2): dicionário puro, lido pelas rotas e pelos testes.

`aguardando → em_lavagem` NÃO está aqui: só acontece por POST /fila/proximo (D9), que escolhe o
carro pela ordem da fila. Por isso o PATCH /status recusa esse destino a partir de `aguardando`.
`concluido → entregue` exige a forma de pagamento (rotas.py: 422 `pagamento_obrigatorio`).
"""

from datetime import timedelta
from enum import StrEnum
from typing import Literal

type Papel = Literal["cliente", "operador", "admin"]
type Status = Literal[
    "agendado", "aguardando", "em_lavagem", "concluido", "entregue", "cancelado", "nao_compareceu"
]

EQUIPE: frozenset[Papel] = frozenset({"operador", "admin"})
TODOS: frozenset[Papel] = frozenset({"cliente", "operador", "admin"})

TRANSICOES: dict[tuple[Status, Status], frozenset[Papel]] = {
    ("agendado", "cancelado"): TODOS,  # cliente só no próprio (as rotas recortam pelo dono)
    ("agendado", "aguardando"): EQUIPE,  # check-in "Chegou", só no dia agendado
    ("agendado", "nao_compareceu"): EQUIPE,  # P5: manual; o automático é a varredura
    ("aguardando", "cancelado"): EQUIPE,
    # Desfazer o "Chegou": só app, antes de lavar e até PRAZO_DESFAZER_CHECK_IN (rotas.py confere)
    ("aguardando", "agendado"): EQUIPE,
    ("em_lavagem", "concluido"): EQUIPE,  # "Concluir"
    # Desfazer o "Iniciar lavagem": até PRAZO_DESFAZER_INICIO, volta à fila na mesma posição
    ("em_lavagem", "aguardando"): EQUIPE,
    ("em_lavagem", "cancelado"): EQUIPE,  # D7: "Cancelar lavagem", com confirmação na tela
    # Desfazer o "Concluir": só antes da entrega e até PRAZO_DESFAZER_CONCLUIR (rotas.py confere)
    ("concluido", "em_lavagem"): EQUIPE,
    ("concluido", "entregue"): EQUIPE,  # "Entregar", com a forma de pagamento obrigatória
    # Desfazer a entrega: até PRAZO_DESFAZER_ENTREGA (rotas.py confere)
    ("entregue", "concluido"): EQUIPE,
}

# Janela para desfazer um check-in feito na linha errada.
PRAZO_DESFAZER_CHECK_IN = timedelta(minutes=2)
# Janela para desfazer um "Iniciar lavagem" tocado por engano (o carro errado foi para a vaga).
PRAZO_DESFAZER_INICIO = timedelta(minutes=2)
# Janela para desfazer um "Concluir" tocado por engano (o aviso ao cliente chega no PR do SSE).
PRAZO_DESFAZER_CONCLUIR = timedelta(minutes=2)
# Janela para desfazer uma entrega registrada por engano (carro ou forma de pagamento errados).
PRAZO_DESFAZER_ENTREGA = timedelta(minutes=2)

type FormaPagamento = Literal["pix", "dinheiro", "debito", "credito"]

# Ocupam a vaga do horário (6.5) e, os quatro primeiros, a conta e a placa (P2).
STATUS_QUE_OCUPAM_VAGA: tuple[Status, ...] = (
    "agendado",
    "aguardando",
    "em_lavagem",
    "concluido",
    "entregue",
)
STATUS_ATIVOS: tuple[Status, ...] = ("agendado", "aguardando", "em_lavagem", "concluido")


class Veredito(StrEnum):
    PERMITIDA = "permitida"
    SEM_PERMISSAO = "sem_permissao"  # 403: esse papel nunca faz essa ação
    INVALIDA = "transicao_invalida"  # 409: a ação existe para o papel, não a partir deste status


def avaliar(de: Status, para: Status, papel: Papel) -> Veredito:
    """Pode `papel` levar o atendimento de `de` para `para`?

    403 quando `para` é ação de outro papel, que este nunca faz (ex.: cliente fazendo check-in).
    Qualquer outra recusa é 409: o papel faz a ação, mas não a partir de `de` (cliente cancelando
    depois do check-in), ou ninguém chega a `para` por esta rota (`em_lavagem`, `concluido`...).
    """
    if papel in TRANSICOES.get((de, para), frozenset()):
        return Veredito.PERMITIDA
    quem_alcanca = frozenset().union(
        *(papeis for (_, alvo), papeis in TRANSICOES.items() if alvo == para)
    )
    if quem_alcanca and papel not in quem_alcanca:
        return Veredito.SEM_PERMISSAO
    return Veredito.INVALIDA
