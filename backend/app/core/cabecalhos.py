"""Cabeçalhos de segurança em toda resposta (API, front e /docs).

Middleware ASGI puro (não o BaseHTTPMiddleware): só mexe no `http.response.start`, então não
segura o corpo de nenhuma resposta, nem o fluxo do SSE (/api/v1/eventos).

- Nenhuma página do app pode ser aberta dentro de um iframe de outro site (clickjacking).
- O navegador não "adivinha" o tipo de um arquivo (nosniff).
- O Referer leva só a origem para outros sites; a página de acompanhamento já manda
  `no-referrer` (o token está na URL), e o cabeçalho da rota vence o daqui.
- Câmera, microfone e localização desligados: o app não usa.
- HSTS só em produção (HTTPS no Render); em desenvolvimento, http://localhost continua valendo.

Não há uma CSP completa: o /docs (Swagger) carrega scripts de um CDN e um script inline.
"""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

CABECALHOS_SEMPRE: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'self'; object-src 'none'",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
HSTS = ("Strict-Transport-Security", "max-age=31536000")


class CabecalhosDeSeguranca:
    def __init__(self, app: ASGIApp, *, hsts: bool) -> None:
        self.app = app
        extras = dict(CABECALHOS_SEMPRE)
        if hsts:
            extras[HSTS[0]] = HSTS[1]
        self._extras = [(nome.lower().encode(), valor.encode()) for nome, valor in extras.items()]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def enviar(mensagem: Message) -> None:
            if mensagem["type"] == "http.response.start":
                cabecalhos = list(mensagem.get("headers", []))
                existentes = {nome.lower() for nome, _ in cabecalhos}
                # O que a rota já definiu (ex.: Referrer-Policy: no-referrer) fica como está.
                cabecalhos += [(n, v) for n, v in self._extras if n not in existentes]
                mensagem = {**mensagem, "headers": cabecalhos}
            await send(mensagem)

        await self.app(scope, receive, enviar)
