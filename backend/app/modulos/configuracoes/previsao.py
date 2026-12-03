"""O interruptor do tempo previsto (seção 8): o que falta para ligar e o desligamento automático.

A previsão só liga com `vagas ≥ 1` e todos os tipos de lavagem ATIVOS com `duracao_min`. Se a
configuração ficar incompleta depois (ex.: o admin ativa um tipo sem tempo), `previsao_ativa`
desliga sozinha, com `usuario_id` NULL e o motivo "desligada automaticamente" no histórico.
"""

from datetime import datetime

from app.core.banco import ORDEM_POR_NOME, Conexao, transacao_imediata
from app.modulos.configuracoes.repositorio import Configuracoes, gravar, ler_configuracoes

MOTIVO_AUTOMATICO = "desligada automaticamente"


def pendencias_da_previsao(conexao: Conexao, vagas: int) -> list[dict[str, str]]:
    """O que falta para ligar a previsão, no formato dos `detalhes` do 422 ({campo, mensagem})."""
    pendencias: list[dict[str, str]] = []
    if vagas < 1:
        pendencias.append(
            {"campo": "vagas", "mensagem": "Informe quantos carros são lavados ao mesmo tempo"}
        )
    sem_tempo = conexao.execute(
        "SELECT id, nome FROM servicos WHERE ativo AND duracao_min IS NULL "
        f"ORDER BY ordem, {ORDEM_POR_NOME}, id"
    ).fetchall()
    pendencias.extend(
        {
            "campo": f"servicos.{linha['id']}.duracao_min",
            "mensagem": f"Informe o tempo da {linha['nome']}",
        }
        for linha in sem_tempo
    )
    return pendencias


def desligar_se_incompleta(conexao: Conexao, agora: datetime) -> Configuracoes:
    """Desliga a previsão se ela está ligada mas a configuração ficou incompleta.

    Roda depois de cada escrita de configuração ou de tipo de lavagem e no começo das leituras
    que mostram a previsão (como a varredura do não compareceu, seção 6.4). Quem chama abre a
    transação. Devolve as configurações já com o valor final.
    """
    c = ler_configuracoes(conexao)
    if c.previsao_ativa and pendencias_da_previsao(conexao, c.vagas):
        gravar(
            conexao, "previsao_ativa", "0", usuario_id=None, agora=agora, motivo=MOTIVO_AUTOMATICO
        )
        c = ler_configuracoes(conexao)
    return c


def conferir_na_leitura(conexao: Conexao, agora: datetime) -> Configuracoes:
    """`desligar_se_incompleta` para as leituras: só pega a trava de escrita quando precisa."""
    c = ler_configuracoes(conexao)
    if not (c.previsao_ativa and pendencias_da_previsao(conexao, c.vagas)):
        return c
    with transacao_imediata(conexao):
        return desligar_se_incompleta(conexao, agora)
