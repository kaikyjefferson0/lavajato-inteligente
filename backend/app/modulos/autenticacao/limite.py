"""Limite de tentativas de login (P4): 5 falhas por e-mail+IP em 15 minutos → 429.

Em memória, por processo (o projeto roda com 1 processo; ver seção 11 do ARQUITETURA.md).
Reiniciar a API zera a contagem, o que é aceitável para um limite contra força bruta.
"""

import math
from collections import deque
from datetime import datetime, timedelta
from threading import Lock

MAXIMO_FALHAS = 5
JANELA = timedelta(minutes=15)


class LimiteTentativas:
    def __init__(self, maximo: int = MAXIMO_FALHAS, janela: timedelta = JANELA) -> None:
        self.maximo = maximo
        self.janela = janela
        self._falhas: dict[str, deque[datetime]] = {}
        self._trava = Lock()

    def _recentes(self, chave: str, agora: datetime) -> deque[datetime]:
        falhas = self._falhas.get(chave, deque())
        while falhas and agora - falhas[0] >= self.janela:
            falhas.popleft()
        if not falhas:
            self._falhas.pop(chave, None)
        return falhas

    def segundos_de_espera(self, chave: str, agora: datetime) -> int:
        """0 se pode tentar; senão, quantos segundos faltam para a falha mais antiga vencer."""
        with self._trava:
            falhas = self._recentes(chave, agora)
            if len(falhas) < self.maximo:
                return 0
            restante = self.janela - (agora - falhas[0])
            return max(1, math.ceil(restante.total_seconds()))

    def registrar_falha(self, chave: str, agora: datetime) -> None:
        with self._trava:
            falhas = self._recentes(chave, agora)
            falhas.append(agora)
            self._falhas[chave] = falhas

    def limpar(self, chave: str) -> None:
        with self._trava:
            self._falhas.pop(chave, None)
