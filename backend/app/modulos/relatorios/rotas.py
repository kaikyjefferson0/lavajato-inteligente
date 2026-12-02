"""GET /relatorios (só admin): finanças e tempos de um período de até 31 dias (seção 10.3)."""

from datetime import date
from typing import Any

from fastapi import APIRouter

from app.core.config import settings
from app.core.erros import ErroApp
from app.core.relogio import AgoraDep
from app.modulos.agenda.regras import hoje_local
from app.modulos.autenticacao.dependencias import AdminDep, ConexaoDep
from app.modulos.relatorios.esquemas import Relatorio
from app.modulos.relatorios.periodo import problema_do_periodo
from app.modulos.relatorios.servico import montar_relatorio

router = APIRouter(prefix="/relatorios", tags=["relatórios"])


@router.get(
    "",
    response_model=Relatorio,
    summary="Faturamento, atendimentos e tempos de um período (admin)",
    responses={422: {"description": "dados_invalidos: data inválida, de > ate ou mais de 31 dias"}},
)
def relatorio(
    _admin: AdminDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    de: date | None = None,
    ate: date | None = None,
) -> Any:
    """`?de=AAAA-MM-DD&ate=AAAA-MM-DD`, dias de Recife, os dois inclusive. Sem nenhum, hoje; com um
    só, aquele dia. Conta os atendimentos `entregue` pelo dia de `entregue_em`."""
    if de is None and ate is None:
        de = ate = hoje_local(agora, settings.fuso)
    de = de or ate
    ate = ate or de
    assert de is not None and ate is not None
    if problema := problema_do_periodo(de, ate):
        raise ErroApp(422, "dados_invalidos", problema["mensagem"], detalhes=[problema])
    return montar_relatorio(conexao, de, ate, settings.fuso)
