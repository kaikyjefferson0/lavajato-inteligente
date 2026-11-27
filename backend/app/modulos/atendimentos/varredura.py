"""Varredura do "não compareceu" automático (A13, seção 6.4).

Roda nas leituras que mostram a agenda (GET /horarios-disponiveis, GET /atendimentos e
GET /atendimentos/{id}), sem tarefa em segundo plano: o Render free dorme e uma tarefa
periódica pararia junto; e, com a varredura antes de cada leitura, ninguém vê um `agendado`
vencido. É idempotente: rodar duas vezes seguidas não muda mais nada nem duplica evento.
"""

from datetime import datetime

from app.core.banco import Conexao, transacao_imediata
from app.modulos.atendimentos import repositorio
from app.modulos.configuracoes.repositorio import ler_configuracoes


def varrer_nao_compareceu(conexao: Conexao, agora: datetime) -> int:
    tolerancia = ler_configuracoes(conexao).tolerancia_min
    # Leitura barata primeiro: na maioria das leituras não há nada vencido e nenhuma trava é pega.
    if not repositorio.ha_vencidos(conexao, agora, tolerancia):
        return 0
    with transacao_imediata(conexao):
        return repositorio.marcar_nao_compareceu_vencidos(conexao, agora, tolerancia)
