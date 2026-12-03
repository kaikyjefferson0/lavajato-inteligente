"""Recria a demonstração publicada: apaga os dados do banco de DATABASE_URL e semeia de novo.

Uso (GitHub Actions, todo dia de madrugada; ou na mão, na pasta backend):

    DEMO=true SENHA_DEMO_PUBLICA=... DATABASE_URL=postgresql://...neon.tech/...?sslmode=require \\
        uv run python scripts/reiniciar_demo.py --permitir-remoto

O que faz, no banco que JÁ EXISTE em DATABASE_URL (o mesmo que o Render usa):

1. aplica as migrações pendentes (como a API faria na subida);
2. numa transação, com a trava de escrita da API: TRUNCATE de todas as tabelas de negócio e os
   dados iniciais de novo (todo mundo é deslogado; quem se cadastrou some);
3. semeia com o mesmo gerador do `seed_demo.py` (pessoas, carros e ~4 semanas de histórico
   fictícios), mas com contas NOVAS: as três públicas (`admin@`, `operador@` e
   `cliente@demo.invalid`) com SENHA_DEMO_PUBLICA, e as demais (clientes e o segundo operador,
   também @demo.invalid) com uma senha aleatória que ninguém conhece;
4. monta o dia de hoje em horários fixos (07:00 às 08:00 de Recife), para a cena fazer sentido o
   dia inteiro: um carro entregue, um pronto esperando a retirada, seis na fila (novos e antigos),
   as duas vagas livres para quem testar o "Iniciar lavagem", e dois agendamentos à tarde.

A `cliente@demo.invalid` é o Rafael, cliente antigo SEM pedido hoje: a conta abre com a última
lavagem entregue e o botão "Agendar nova lavagem". A conta é uma só para todos: quem agendar
deixa o pedido para os próximos visitantes até o reinício (dá para cancelar enquanto está
"agendado"); o aviso da demo sugere criar uma conta para testar do zero.

Recusa rodar (sem conectar em nada) sem DEMO=true, sem SENHA_DEMO_PUBLICA válida, com
WHATSAPP_ATIVO=true (os celulares fictícios podem ser de alguém) ou com um servidor que não é
local sem o argumento --permitir-remoto.
"""

from __future__ import annotations

import argparse
import logging
import secrets
import string
import sys
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # para rodar de dentro de backend/

from psycopg import sql

from app.core.banco import CHAVE_TRAVA_ESCRITA, conectar
from app.core.config import Settings, settings
from app.core.esquema import DADOS_INICIAIS, TABELAS_DE_NEGOCIO
from app.core.migracoes import executar_migracoes
from app.modulos.demo.contas import CONTAS_PUBLICAS, DOMINIO_DA_DEMO, EMAILS_PUBLICOS
from app.modulos.usuarios.regras import validar_senha
from scripts.seed_demo import (
    ANTONIO,
    BRUNO,
    CAMILA,
    DIEGO,
    FERNANDA,
    HOSTS_LOCAIS,
    JOAO,
    KLEBER,
    LARISSA,
    MARINA,
    RAFAEL,
    RICARDO,
    Balcao,
    Conta,
    Demo,
    Perfil,
    _preencher,
    _servico,
    no_fuso,
)

EMAIL = dict(CONTAS_PUBLICAS)


def perfil_publico(senha_publica: str) -> Perfil:
    """Admin, operador e cliente públicos. A conta cliente pública é o Rafael, cliente antigo
    sem pedido hoje, para quem entrar poder agendar; a cena do dia não o usa."""
    return Perfil(
        admin=EMAIL["admin"],
        operadores=(EMAIL["operador"], f"aline@{DOMINIO_DA_DEMO}"),
        dominio=DOMINIO_DA_DEMO,
        senha_publica=senha_publica,
        senha_interna=senha_aleatoria(),
        publicas=EMAILS_PUBLICOS,
        trocas=((RAFAEL.chave, EMAIL["cliente"]),),
    )


def senha_aleatoria() -> str:
    """32 caracteres aleatórios, com letra e número garantidos (a regra de senha do app)."""
    alfabeto = string.ascii_letters + string.digits
    return "".join(secrets.choice(alfabeto) for _ in range(30)) + "a1"


def motivo_para_recusar(config: Settings, permitir_remoto: bool) -> str | None:
    """Por que não pode rodar, ou None. Nada aqui abre conexão."""
    if not config.DEMO:
        return "DEMO não é true: o reinício só roda na instância de demonstração."
    if config.SENHA_DEMO_PUBLICA is None:
        return "Defina SENHA_DEMO_PUBLICA (a senha das contas públicas)."
    try:
        validar_senha(config.SENHA_DEMO_PUBLICA.get_secret_value())
    except ValueError as erro:
        return f"SENHA_DEMO_PUBLICA inválida: {erro}."
    if config.WHATSAPP_ATIVO:
        return (
            "WHATSAPP_ATIVO=true: o reinício não pode disparar envios de verdade. Os celulares "
            "fictícios ((81) 90000-00xx) podem pertencer a pessoas reais."
        )
    host = urlsplit(config.url_banco).hostname
    if host not in HOSTS_LOCAIS and not permitir_remoto:
        return (
            f"DATABASE_URL aponta para {host}, que não é local: passe --permitir-remoto para "
            "apagar e recriar os dados desse banco."
        )
    return None


def zerar_banco(url: str) -> None:
    """Migrações pendentes e, numa transação só, todas as tabelas de negócio vazias de novo."""
    with conectar(url) as con:
        executar_migracoes(con)
        with con.transaction():
            con.execute("SET LOCAL lock_timeout = '30s'")
            # A mesma trava das escritas da API: nenhuma fica pela metade no meio do TRUNCATE.
            con.execute("SELECT pg_advisory_xact_lock(%s)", (CHAVE_TRAVA_ESCRITA,))
            tabelas = sql.SQL(", ").join(sql.Identifier(t) for t in sorted(TABELAS_DE_NEGOCIO))
            con.execute(sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(tabelas))
            for comando in DADOS_INICIAIS:
                con.execute(comando)


class _Hoje:
    """As ações do dia pela API em processo, num horário fixo de hoje (Recife)."""

    def __init__(self, demo: Demo) -> None:
        self.demo = demo
        self.vespera = no_fuso(demo.hoje - timedelta(days=1), time(20))
        self.operador, self.aline = demo.perfil.operadores

    def as_(self, hora: int, minuto: int) -> datetime:
        return no_fuso(self.demo.hoje, time(hora, minuto))

    def agendar(self, conta: Conta, servico: str, horario: str) -> int:
        corpo = {
            "servico_id": _servico(self.demo, servico),
            "data": self.demo.hoje.isoformat(),
            "horario": horario,
            "placa": conta.placa,
            "modelo": conta.modelo,
            "avisar_whatsapp": conta.whatsapp,
        }
        email = self.demo.perfil.email(conta)
        feito = self.demo.chamar(email, "POST", "/atendimentos", self.vespera, json=corpo)
        return int(feito["id"])

    def mudar(self, atendimento_id: int, status: str, quando: datetime, **extra: Any) -> None:
        self.demo.chamar(
            self.operador,
            "PATCH",
            f"/atendimentos/{atendimento_id}/status",
            quando,
            json={"status": status, **extra},
        )

    def balcao(self, pessoa: Balcao, servico: str, quando: datetime) -> int:
        corpo: dict[str, Any] = {
            "nome": pessoa.nome,
            "placa": pessoa.placa,
            "modelo": pessoa.modelo,
            "servico_id": _servico(self.demo, servico),
            "consentimento_whatsapp": pessoa.whatsapp,
        }
        if pessoa.celular:
            corpo["celular"] = pessoa.celular
        feito = self.demo.chamar(self.operador, "POST", "/atendimentos", quando, json=corpo)
        return int(feito["id"])

    def iniciar(self, quando: datetime) -> int:
        feito = self.demo.chamar(self.operador, "POST", "/fila/proximo", quando, json={})
        return int(feito["id"])


def gerar_hoje_publico(demo: Demo, agora: datetime) -> dict[str, Any]:
    """O dia de hoje da demonstração, de 07:00 às 08:00. `agora` não entra: a cena é a mesma
    a qualquer hora do reinício (os agendamentos são feitos na véspera)."""
    del agora
    simples, completa, cera = "Lavagem simples", "Lavagem completa", "Lavagem completa com cera"
    h = _Hoje(demo)

    # Agendados na véspera: quatro para cedo (chegam antes do horário) e dois para a tarde.
    marina = h.agendar(MARINA, completa, "08:00")
    bruno = h.agendar(BRUNO, simples, "08:00")
    camila = h.agendar(CAMILA, simples, "08:30")
    diego = h.agendar(DIEGO, completa, "08:30")
    h.agendar(FERNANDA, simples, "16:00")
    h.agendar(LARISSA, cera, "17:00")

    # Os dois primeiros do balcão: um entregue, outro pronto esperando a retirada.
    antonio = h.balcao(ANTONIO, completa, h.as_(7, 0))
    h.iniciar(h.as_(7, 2))
    ricardo = h.balcao(RICARDO, simples, h.as_(7, 5))
    h.iniciar(h.as_(7, 6))
    h.mudar(ricardo, "concluido", h.as_(7, 38))
    h.mudar(antonio, "concluido", h.as_(7, 44))
    h.mudar(antonio, "entregue", h.as_(7, 47), forma_pagamento="pix")

    # A fila: clientes do app que chegaram e o balcão, novos e antigos.
    h.mudar(marina, "aguardando", h.as_(7, 48))
    h.mudar(bruno, "aguardando", h.as_(7, 50))
    h.balcao(JOAO, simples, h.as_(7, 52))
    h.mudar(camila, "aguardando", h.as_(7, 53))
    h.mudar(diego, "aguardando", h.as_(7, 55))
    h.balcao(KLEBER, completa, h.as_(7, 57))

    with demo.banco() as con:
        token = con.execute(
            "SELECT token_acompanhamento FROM atendimentos WHERE id = %s", (marina,)
        ).fetchone()["token_acompanhamento"]
    return {"token_cliente": token, "pronto": ricardo}


def reiniciar(
    config: Settings = settings, *, permitir_remoto: bool, agora: datetime | None = None
) -> dict[str, Any]:
    """Apaga e recria a demonstração no banco de `config`. ValueError se não puder rodar."""
    if motivo := motivo_para_recusar(config, permitir_remoto):
        raise ValueError(motivo)
    assert config.SENHA_DEMO_PUBLICA is not None
    agora = (agora or datetime.now(UTC)).astimezone(UTC).replace(second=0, microsecond=0)
    url = config.url_banco
    zerar_banco(url)
    perfil = perfil_publico(config.SENHA_DEMO_PUBLICA.get_secret_value())
    hoje = agora.astimezone(config.fuso).date()
    resultado = _preencher(url, hoje, agora, perfil, gerar_hoje_publico)
    # As sessões que o próprio seed abriu para montar a cena não servem a ninguém.
    with conectar(url) as con:
        con.execute("DELETE FROM sessoes")
    return resultado


def main(argv: list[str] | None = None) -> int:
    leitor = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    leitor.add_argument(
        "--permitir-remoto",
        action="store_true",
        help="aceita um DATABASE_URL que não é local (o Neon da demonstração)",
    )
    args = leitor.parse_args(argv)
    for nome in ("httpx", "httpx2"):
        logging.getLogger(nome).setLevel(logging.WARNING)
    try:
        reiniciar(permitir_remoto=args.permitir_remoto)
    except ValueError as erro:
        print(f"reiniciar_demo: {erro}", file=sys.stderr)
        return 2
    # Sem usuário, senha nem token na saída (o log do Actions é público num repositório aberto).
    print(f"Demonstração recriada em {urlsplit(settings.url_banco).hostname}.")
    print("Contas públicas: " + ", ".join(email for _, email in CONTAS_PUBLICAS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
