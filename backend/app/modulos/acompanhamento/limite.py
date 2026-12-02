"""Limite de acessos à rota pública de acompanhamento, contra varredura de tokens.

Por IP, em memória (1 processo, como o limite do login): até `por_minuto` requisições por minuto
e até `erros` tokens inválidos em `janela_de_erros`. Passou disso → 429 até a janela andar.
"""

import math
from collections import deque
from datetime import datetime, timedelta
from threading import Lock

POR_MINUTO = 60
ERROS = 20
JANELA_DE_ERROS = timedelta(minutes=10)
_MINUTO = timedelta(minutes=1)


class LimiteDoAcompanhamento:
    def __init__(
        self, por_minuto: int = POR_MINUTO, erros: int = ERROS, janela: timedelta = JANELA_DE_ERROS
    ) -> None:
        self.por_minuto = por_minuto
        self.erros = erros
        self.janela = janela
        self._acessos: dict[str, deque[datetime]] = {}
        self._erros: dict[str, deque[datetime]] = {}
        self._trava = Lock()

    @staticmethod
    def _podar(fila: deque[datetime], agora: datetime, janela: timedelta) -> None:
        while fila and agora - fila[0] >= janela:
            fila.popleft()

    def acessar(self, ip: str, agora: datetime) -> int:
        """Registra o acesso. 0 se pode seguir; senão, os segundos de espera."""
        with self._trava:
            erros = self._erros.setdefault(ip, deque())
            self._podar(erros, agora, self.janela)
            if len(erros) >= self.erros:
                return max(1, math.ceil((self.janela - (agora - erros[0])).total_seconds()))
            acessos = self._acessos.setdefault(ip, deque())
            self._podar(acessos, agora, _MINUTO)
            if len(acessos) >= self.por_minuto:
                return max(1, math.ceil((_MINUTO - (agora - acessos[0])).total_seconds()))
            acessos.append(agora)
            return 0

    def registrar_erro(self, ip: str, agora: datetime) -> None:
        with self._trava:
            self._erros.setdefault(ip, deque()).append(agora)
