"""IP de quem fez a requisição, para os limites por IP (login P4 e página de acompanhamento).

Atrás de proxies, o IP do socket é o do último proxy, e o cliente de verdade está no
X-Forwarded-For. Só que cada proxy ACRESCENTA ao cabeçalho o que recebeu, sem limpar o que o
cliente mandou: as entradas da esquerda podem ser inventadas por quem faz a requisição. Por isso
o IP vem da direita: com N proxies confiáveis (`PROXIES_CONFIAVEIS`), cada um acrescentou uma
entrada, e a N-ésima a contar da direita é o endereço que o primeiro proxy viu, ou seja, o
cliente. No Render o caminho é cliente → Cloudflare → proxy do Render: N = 2.

O uvicorn com `--forwarded-allow-ips='*'` (Dockerfile) troca o `request.client` pela entrada
MAIS À ESQUERDA, que o cliente controla; por isso o cabeçalho é lido aqui, cru.
"""

from fastapi import Request

from app.core.config import settings

DESCONHECIDO = "desconhecido"


def ip_do_cliente(request: Request, proxies: int | None = None) -> str:
    """IP do cliente: a N-ésima entrada do X-Forwarded-For pela direita, com N proxies
    confiáveis; sem proxies (N = 0) ou com o cabeçalho curto demais, o IP da conexão."""
    n = settings.PROXIES_CONFIAVEIS if proxies is None else proxies
    if n > 0:
        # Vários cabeçalhos X-Forwarded-For equivalem a um só, juntado por vírgulas, na ordem.
        entradas = [
            parte.strip()
            for valor in request.headers.getlist("x-forwarded-for")
            for parte in valor.split(",")
            if parte.strip()
        ]
        if len(entradas) >= n:
            return entradas[-n]
    return request.client.host if request.client else DESCONHECIDO
