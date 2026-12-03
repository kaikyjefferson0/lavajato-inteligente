"""Dados de demonstração num banco PostgreSQL NOVO, só para testar o sistema e tirar prints.

Uso (na pasta backend, com o Postgres do docker compose no ar):

    uv run python scripts/seed_demo.py lavajato_demo

O script cria o banco `lavajato_demo` (CREATE DATABASE) no mesmo servidor de DATABASE_URL e o
preenche. Depois suba a API apontando para ele (no Windows, `uv run python -m uvicorn`):

    DATABASE_URL=postgresql://lavajato:lavajato@127.0.0.1:5432/lavajato_demo \
        uv run uvicorn app.main:app --port 8000

O que cria (tudo fictício: nomes inventados, e-mails @exemplo.com, celulares (81) 90000-00xx e
placas inventadas; todas as contas com a senha `demo1234`):

- admin `dono@exemplo.com`, operadores `carlos@exemplo.com` e `aline@exemplo.com` e clientes;
- cerca de 4 semanas de entregas, gravadas direto no banco (a API só aceita o "agora"), com tipos
  de lavagem e formas de pagamento variados, para a aba Finanças, e os avisos do WhatsApp de cada
  uma (modo console: registrados ou ignorados), para a aba Histórico;
- ajustes do dono nas configurações ao longo dessas semanas (vagas, prioridade, tempo de um tipo e
  avisos), pelo PATCH real, que voltam aos valores de hoje;
- o dia de hoje pelas rotas reais da API (relógio controlado): entregas da manhã, 2 carros em
  lavagem, 1 pronto, 4 na fila (novos e antigos) e 1 agendamento mais tarde. Assim as mensagens
  do bot, os avisos do WhatsApp (modo console) e os links de acompanhamento saem como no uso real.

Os dados são sempre os mesmos (`random.Random(42)`); só as datas acompanham o dia em que roda.

Recusa rodar (e não cria nada) se: o banco já existir, AMBIENTE=producao, o servidor não for
local (localhost/127.0.0.1: nunca o Neon) ou WHATSAPP_ATIVO=true. Se falhar no meio, o banco
criado é apagado. Nada do app importa este script: ele nunca roda sozinho.
"""

from __future__ import annotations

import argparse
import logging
import random
import re
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # para rodar de dentro de backend/

from fastapi.testclient import TestClient
from psycopg import sql
from pydantic import SecretStr

from app.core.banco import Conexao, conectar
from app.core.config import Settings, settings
from app.core.relogio import agora as relogio_do_app
from app.main import criar_app
from app.modulos.acompanhamento.servico import gerar_token
from app.modulos.atendimentos import repositorio
from app.modulos.configuracoes.repositorio import gravar
from app.modulos.notificacoes import outbox
from app.modulos.usuarios.repositorio import criar_usuario

SENHA_DEMO = "demo1234"
SEMENTE = 42
DIAS_DE_HISTORICO = 28
API = "/api/v1"


# --------------------------------------------------------------------------------------------
# Recusas
# --------------------------------------------------------------------------------------------


HOSTS_LOCAIS = frozenset({"localhost", "127.0.0.1", "::1", "db"})
NOME_VALIDO = re.compile(r"[a-z_][a-z0-9_]{0,62}")


def url_do_banco(config: Settings, nome: str) -> str:
    """A URL de DATABASE_URL trocando só o nome do banco."""
    return urlunsplit(urlsplit(config.url_banco)._replace(path=f"/{nome}"))


def banco_existe(config: Settings, nome: str) -> bool:
    with conectar(config.url_banco) as con:
        return (
            con.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nome,)).fetchone()
            is not None
        )


def motivo_para_recusar(nome: str, config: Settings) -> str | None:
    """Por que o seed não pode rodar, ou None. Nenhuma recusa cria nada.

    As travas de ambiente vêm antes de qualquer conexão: um servidor remoto nunca é contatado.
    """
    if not NOME_VALIDO.fullmatch(nome):
        return (
            f"{nome!r} não é um nome de banco válido: use letras minúsculas, números e _ "
            "(ex.: lavajato_demo)."
        )
    if config.AMBIENTE == "producao":
        return "AMBIENTE=producao: o seed de demonstração nunca roda em produção."
    host = urlsplit(config.url_banco).hostname
    if host not in HOSTS_LOCAIS:
        return (
            f"DATABASE_URL aponta para {host}, que não é um servidor local: o seed só cria "
            "bancos no PostgreSQL do docker compose (localhost/127.0.0.1), nunca no Neon."
        )
    if config.WHATSAPP_ATIVO:
        return (
            "WHATSAPP_ATIVO=true: o seed não pode disparar envios de verdade. Os celulares "
            "fictícios ((81) 90000-00xx) podem pertencer a pessoas reais. Rode com "
            "WHATSAPP_ATIVO=false (modo console)."
        )
    if banco_existe(config, nome):
        return (
            f"O banco {nome} já existe. O seed só cria um banco NOVO: escolha outro nome "
            "(ele nunca mexe num banco que já existe)."
        )
    return None


def criar_banco(config: Settings, nome: str) -> None:
    """Cria o banco vazio com o mesmo locale do Neon (provedor builtin, C.UTF-8)."""
    with conectar(config.url_banco) as con:
        con.execute(
            sql.SQL(
                "CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8' "
                "LOCALE_PROVIDER builtin BUILTIN_LOCALE 'C.UTF-8' LOCALE 'C.UTF-8'"
            ).format(sql.Identifier(nome))
        )


def apagar_banco(config: Settings, nome: str) -> None:
    with conectar(config.url_banco) as con:
        con.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nome)))


# --------------------------------------------------------------------------------------------
# Pessoas e carros (fictícios)
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Conta:
    chave: str
    nome: str
    placa: str
    modelo: str
    whatsapp: bool = True


@dataclass(frozen=True)
class Perfil:
    """As contas e as senhas de uma demonstração. Os dados (pessoas, carros e o histórico) são
    os mesmos; o perfil decide os e-mails de login e a senha de cada conta.

    `publicas` None = todas as contas com `senha_publica` (o banco local, para tirar prints).
    Senão, só as de `publicas` têm a senha conhecida e as outras ficam com `senha_interna`.
    """

    admin: str
    operadores: tuple[str, str]
    dominio: str
    senha_publica: str
    senha_interna: str
    publicas: frozenset[str] | None = None
    trocas: tuple[tuple[str, str], ...] = ()  # (chave da Conta, e-mail) fora do padrão

    def email(self, conta: Conta) -> str:
        return dict(self.trocas).get(conta.chave, f"{conta.chave}@{self.dominio}")

    def senha(self, email: str) -> str:
        if self.publicas is None or email in self.publicas:
            return self.senha_publica
        return self.senha_interna


PERFIL_LOCAL = Perfil(
    admin="dono@exemplo.com",
    operadores=("carlos@exemplo.com", "aline@exemplo.com"),
    dominio="exemplo.com",
    senha_publica=SENHA_DEMO,
    senha_interna=SENHA_DEMO,
)


@dataclass(frozen=True)
class Balcao:
    nome: str
    placa: str
    modelo: str
    celular: str | None = None
    whatsapp: bool = False


def celular(n: int) -> str:
    """(81) 90000-00nn em E.164: prefixo 90000, que não é usado por celulares de verdade."""
    return f"+55819000000{n:02d}"


# Clientes com histórico (contam como "antigos" na fila).
THIAGO = Conta("thiago.barreto", "Thiago Barreto", "PEX4B21", "Onix")
LARISSA = Conta("larissa.cavalcanti", "Larissa Cavalcanti", "QYD7C83", "HB20")
BRUNO = Conta("bruno.teixeira", "Bruno Teixeira", "KMN3E56", "Strada", whatsapp=False)
RAFAEL = Conta("rafael.lins", "Rafael Lins", "PGA2F19", "Argo")
PATRICIA = Conta("patricia.nogueira", "Patrícia Nogueira", "QRT5G72", "Kwid")
GUSTAVO = Conta("gustavo.amorim", "Gustavo Amorim", "OYH8J34", "Corolla")
JULIANA = Conta("juliana.freitas", "Juliana Freitas", "PFK1L65", "T-Cross")
RENATO = Conta("renato.siqueira", "Renato Siqueira", "QLB6M90", "Saveiro", whatsapp=False)
CONTAS_ANTIGAS = (THIAGO, LARISSA, BRUNO, RAFAEL, PATRICIA, GUSTAVO, JULIANA, RENATO)

# Clientes novos (primeira visita hoje).
MARINA = Conta("marina.albuquerque", "Marina Albuquerque", "QFZ9A47", "Compass")
CAMILA = Conta("camila.moura", "Camila Moura", "PHW3D28", "Mobi", whatsapp=False)
DIEGO = Conta("diego.pacheco", "Diego Pacheco", "RBC2H51", "Polo")
FERNANDA = Conta("fernanda.rocha", "Fernanda Rocha", "QJS4K16", "Renegade")
CONTAS_NOVAS = (MARINA, CAMILA, DIEGO, FERNANDA)

# Balcão com histórico (a placa conta como "antiga").
ANTONIO = Balcao("Antônio Ferraz", "KLV2213", "Hilux")
SANDRA = Balcao("Sandra Vieira", "PDM5N38", "Fiesta", celular(41), whatsapp=True)
KLEBER = Balcao("Kleber Dantas", "OXA7P42", "S10", celular(42), whatsapp=True)
BALCAO_ANTIGO = (
    ANTONIO,
    SANDRA,
    KLEBER,
    Balcao("Márcio Tavares", "PNE3Q14", "Uno"),
    Balcao("Helena Bastos", "QAB8R27", "Creta", celular(43), whatsapp=True),
    Balcao("Paulo Leite", "KJT6S85", "Ranger"),
    Balcao("Vanessa Duarte", "PZC1T93", "Cronos"),
)
# Balcão de hoje, primeira visita.
RICARDO = Balcao("Ricardo Melo", "RAE5U31", "Nivus", celular(44))
JOAO = Balcao("João Pedro Alves", "QTN4V68", "Sandero")

PRIMEIROS = ("Ana", "Lucas", "Beatriz", "Mateus", "Carla", "Felipe", "Débora", "Igor", "Lívia")
SOBRENOMES = ("Araújo", "Brandão", "Correia", "Farias", "Gusmão", "Holanda", "Macedo", "Queiroz")
MODELOS = ("Gol", "Onix", "HB20", "Argo", "Kwid", "Mobi", "Fox", "Ka", "Prisma", "Voyage", "Up")


def placa_aleatoria(rng: random.Random, usadas: set[str]) -> str:
    letras = "ABCDEFGHJKLMNOPQRSTUVWXYZ"
    while True:
        placa = (
            "".join(rng.choice(letras) for _ in range(3))
            + str(rng.randint(0, 9))
            + rng.choice(letras)
            + f"{rng.randint(0, 99):02d}"
        )
        if placa not in usadas:
            usadas.add(placa)
            return placa


# --------------------------------------------------------------------------------------------
# Datas
# --------------------------------------------------------------------------------------------


def no_fuso(dia: date, hora: time) -> datetime:
    """Um horário de Recife como datetime UTC."""
    return datetime.combine(dia, hora, settings.fuso).astimezone(UTC)


def em_minutos(dia: date, minutos: int) -> datetime:
    return no_fuso(dia, time(0)) + timedelta(minutes=minutos)


def iso(momento: datetime) -> str:
    return momento.astimezone(UTC).replace(microsecond=0).isoformat()


def horario_local(momento: datetime) -> str:
    return momento.astimezone(settings.fuso).strftime("%H:%M")


# --------------------------------------------------------------------------------------------
# Execução
# --------------------------------------------------------------------------------------------


@dataclass
class Demo:
    """O estado do seed: a API em processo, o relógio que ela vê e os ids criados."""

    http: TestClient
    url: str
    hoje: date
    relogio: list[datetime]
    rng: random.Random = field(default_factory=lambda: random.Random(SEMENTE))
    ids: dict[str, int] = field(default_factory=dict)
    sessoes: dict[str, dict[str, str]] = field(default_factory=dict)
    servicos: list[dict[str, Any]] = field(default_factory=list)
    perfil: Perfil = PERFIL_LOCAL

    @contextmanager
    def banco(self) -> Iterator[Conexao]:
        """Uma conexão direta com o banco novo, numa transação (commit no fim do bloco)."""
        with conectar(self.url) as con, con.transaction():
            yield con

    def como(self, email: str) -> TestClient:
        """O cliente HTTP com a sessão de `email` (faz o login na primeira vez)."""
        self.http.cookies.clear()
        if email in self.sessoes:
            self.http.cookies.update(self.sessoes[email])
        else:
            corpo = {"email": email, "senha": self.perfil.senha(email)}
            resposta = self.http.post(f"{API}/sessoes", json=corpo)
            resposta.raise_for_status()
            self.sessoes[email] = dict(self.http.cookies)
        return self.http

    def chamar(self, email: str, metodo: str, rota: str, quando: datetime, **kw: Any) -> Any:
        self.relogio[0] = quando.replace(microsecond=0)
        resposta = self.como(email).request(metodo, f"{API}{rota}", **kw)
        if resposta.status_code >= 400:
            raise RuntimeError(f"{metodo} {rota} → {resposta.status_code}: {resposta.text}")
        return resposta.json() if resposta.content else None


def criar_pessoas(demo: Demo, inicio: datetime) -> None:
    with demo.banco() as con:
        perfil = demo.perfil

        def criar(chave: str, email: str, **kw: Any) -> None:
            senha = perfil.senha(email)
            demo.ids[chave] = criar_usuario(con, email=email, senha=senha, agora=inicio, **kw)

        criar("dono", perfil.admin, nome="Wellington Araújo", papel="admin")
        for chave, nome, email in (
            ("carlos", "Carlos Mendes", perfil.operadores[0]),
            ("aline", "Aline Souza", perfil.operadores[1]),
        ):
            criar(chave, email, nome=nome, papel="operador", criado_por_id=demo.ids["dono"])
        for i, conta in enumerate(CONTAS_ANTIGAS + CONTAS_NOVAS, start=1):
            criar(
                conta.chave,
                perfil.email(conta),
                nome=conta.nome,
                papel="cliente",
                celular=celular(i),
                whatsapp_consentimento=conta.whatsapp,
            )
        demo.servicos = [
            dict(linha)
            for linha in con.execute(
                "SELECT id, nome, preco_centavos, duracao_min FROM servicos ORDER BY ordem"
            )
        ]


def configurar(demo: Demo, quando: datetime) -> None:
    """O que o dono já teria configurado: PIX, previsão ligada e avisos do WhatsApp."""
    demo.chamar(
        demo.perfil.admin,
        "PATCH",
        "/configuracoes",
        quando,
        json={
            "previsao_ativa": True,
            "pix_tipo": "email",
            "pix_chave": "pagamentos@exemplo.com",
            "pix_nome": "Lava-Jato Exemplo",
            "whatsapp_avisos": ["iniciou", "concluiu"],
        },
    )


def mudar_configuracoes_ao_longo_do_tempo(demo: Demo) -> None:
    """Ajustes que o dono fez nas últimas semanas, para a aba Histórico > Configurações. Cada um
    passa pelo PATCH real (com o histórico); no fim tudo volta ao valor de hoje (2 vagas, N = 2 e
    os tempos padrão), então a cena de hoje não muda."""
    completa = next(s for s in demo.servicos if s["nome"] == "Lavagem completa")

    def mudar(dias_atras: int, hora: time, corpo: dict[str, Any]) -> None:
        quando = no_fuso(demo.hoje - timedelta(days=dias_atras), hora)
        demo.chamar(demo.perfil.admin, "PATCH", "/configuracoes", quando, json=corpo)

    minutos = completa["duracao_min"]
    mudar(24, time(7, 40), {"prioridade_n": 3})
    mudar(20, time(7, 50), {"duracoes": {str(completa["id"]): minutos + 10}})
    mudar(15, time(7, 30), {"vagas": 3})
    mudar(14, time(18, 10), {"vagas": 2})
    mudar(10, time(7, 45), {"prioridade_n": 2})
    mudar(8, time(12, 20), {"whatsapp_avisos": ["iniciou", "concluiu", "entrega"]})
    mudar(7, time(9, 5), {"whatsapp_avisos": ["iniciou", "concluiu"]})
    mudar(5, time(7, 35), {"duracoes": {str(completa["id"]): minutos}})


def registrar_avisos(con: Conexao, atendimento_id: int, etapas: dict[str, datetime]) -> None:
    """Os avisos de início e de pronto da entrega passada, como o modo console teria gravado:
    `registrada` (o operador manda pelo wa.me) ou `ignorada` com o motivo (sem consentimento ou
    sem celular). Passa pelo outbox de verdade, com a configuração atual dos avisos."""
    atendimento = repositorio.buscar(con, atendimento_id)
    for tipo in ("iniciou", "concluiu"):
        aviso = outbox.registrar(con, atendimento, tipo, etapas[tipo])
        if aviso is not None:
            con.execute(
                "UPDATE notificacoes SET status = 'registrada', atualizado_em = criado_em "
                "WHERE id = %s",
                (aviso,),
            )


def gerar_historico(demo: Demo) -> None:
    """Entregas dos últimos dias (seg a sáb), direto no banco, com os eventos de cada etapa."""
    rng = demo.rng
    pesos_servico = (50, 35, 15)
    formas, pesos_forma = ("pix", "credito", "debito", "dinheiro"), (45, 20, 20, 15)
    operadores = (demo.ids["carlos"], demo.ids["aline"], demo.ids["dono"])
    placas_usadas = {c.placa for c in CONTAS_ANTIGAS + CONTAS_NOVAS}
    placas_usadas |= {b.placa for b in (*BALCAO_ANTIGO, RICARDO, JOAO)}
    contas_atendidas: set[str] = set()
    placas_atendidas: set[str] = set()

    for atras in range(DIAS_DE_HISTORICO, 0, -1):
        dia = demo.hoje - timedelta(days=atras)
        if dia.isoweekday() == 7:
            continue
        quantos = rng.randint(7, 12) + (3 if dia.isoweekday() == 6 else 0)
        chegadas = sorted(rng.randint(8 * 60, 16 * 60 + 30) for _ in range(quantos))
        vieram_hoje: set[str] = set()
        with demo.banco() as con:
            for minuto in chegadas:
                sorteio = rng.random()
                conta: Conta | None = None
                balcao: Balcao | None = None
                if sorteio < 0.4:
                    livres = [c for c in CONTAS_ANTIGAS if c.chave not in vieram_hoje]
                    conta = rng.choice(livres) if livres else None
                elif sorteio < 0.65:
                    livres_b = [b for b in BALCAO_ANTIGO if b.placa not in vieram_hoje]
                    balcao = rng.choice(livres_b) if livres_b else None
                if conta is None and balcao is None:
                    nome = f"{rng.choice(PRIMEIROS)} {rng.choice(SOBRENOMES)}"
                    balcao = Balcao(nome, placa_aleatoria(rng, placas_usadas), rng.choice(MODELOS))

                servico = rng.choices(demo.servicos, pesos_servico)[0]
                forma = rng.choices(formas, pesos_forma)[0]
                chegada = em_minutos(dia, minuto)
                espera = rng.randint(3, 35) + (rng.randint(30, 60) if rng.random() < 0.08 else 0)
                iniciado = chegada + timedelta(minutes=espera)
                lavagem = max(15, servico["duracao_min"] + rng.randint(-8, 15))
                concluido = iniciado + timedelta(minutes=lavagem)
                entregue = concluido + timedelta(minutes=rng.randint(3, 40))
                quem_inicia = rng.choices(operadores, (45, 45, 10))[0]
                quem_conclui = quem_inicia if rng.random() < 0.8 else rng.choice(operadores[:2])

                if conta is not None:
                    vieram_hoje.add(conta.chave)
                    novo = conta.chave not in contas_atendidas
                    contas_atendidas.add(conta.chave)
                    slot = no_fuso(dia, time(8)) + timedelta(
                        minutes=min(570, max(0, (minuto - 8 * 60 + 29) // 30 * 30))
                    )
                    criado_em = slot - timedelta(hours=rng.randint(3, 30))
                    campos: dict[str, Any] = {
                        "origem": "app",
                        "usuario_id": demo.ids[conta.chave],
                        "criado_por_id": demo.ids[conta.chave],
                        "nome_cliente": conta.nome,
                        "celular": celular(1 + (CONTAS_ANTIGAS + CONTAS_NOVAS).index(conta)),
                        "whatsapp_consentimento": conta.whatsapp,
                        "placa": conta.placa,
                        "modelo": conta.modelo,
                        "agendado_para": iso(slot),
                        "horario_agendado": horario_local(slot),
                    }
                else:
                    assert balcao is not None
                    vieram_hoje.add(balcao.placa)
                    novo = balcao.placa not in placas_atendidas
                    criado_em = chegada
                    campos = {
                        "origem": "balcao",
                        "usuario_id": None,
                        "criado_por_id": quem_inicia,
                        "nome_cliente": balcao.nome,
                        "celular": balcao.celular,
                        "whatsapp_consentimento": balcao.whatsapp,
                        "placa": balcao.placa,
                        "modelo": balcao.modelo,
                        "agendado_para": None,
                        "horario_agendado": None,
                    }
                placas_atendidas.add(campos["placa"])

                atendimento_id = repositorio.inserir(
                    con,
                    {
                        **campos,
                        "servico_id": servico["id"],
                        "servico_nome": servico["nome"],
                        "preco_centavos": servico["preco_centavos"],
                        "duracao_min": servico["duracao_min"],
                        "data_agendada": dia.isoformat(),
                        "status": "entregue",
                        "cliente_novo": novo,
                        "chegada_em": iso(chegada),
                        "iniciado_em": iso(iniciado),
                        "concluido_em": iso(concluido),
                        "entregue_em": iso(entregue),
                        "forma_pagamento": forma,
                        "token_acompanhamento": gerar_token(),
                        "criado_em": iso(criado_em),
                        "atualizado_em": iso(entregue),
                    },
                )
                etapas: list[tuple[datetime, int | None, str | None, str, Any]] = []
                if campos["origem"] == "app":
                    etapas.append((criado_em, campos["usuario_id"], None, "agendado", None))
                    etapas.append((chegada, quem_inicia, "agendado", "aguardando", None))
                else:
                    etapas.append((chegada, quem_inicia, None, "aguardando", None))
                etapas += [
                    (iniciado, quem_inicia, "aguardando", "em_lavagem", None),
                    (concluido, quem_conclui, "em_lavagem", "concluido", None),
                    (entregue, quem_conclui, "concluido", "entregue", {"forma_pagamento": forma}),
                ]
                for i, (em, usuario_id, de, para, detalhe) in enumerate(etapas):
                    repositorio.registrar_evento(
                        con,
                        atendimento_id=atendimento_id,
                        tipo="criado" if i == 0 else "status",
                        em=em,
                        usuario_id=usuario_id,
                        status_de=de,
                        status_para=para,
                        detalhe=detalhe,
                    )
                registrar_avisos(con, atendimento_id, {"iniciou": iniciado, "concluiu": concluido})


def _servico(demo: Demo, nome: str) -> int:
    return next(s["id"] for s in demo.servicos if s["nome"] == nome)


def _slot_de_hoje(demo: Demo, chegada: datetime, ocupados: dict[str, int]) -> str:
    """O horário agendado logo depois da chegada (o cliente chega um pouco antes), com vaga."""
    minuto = chegada.astimezone(settings.fuso)
    total = minuto.hour * 60 + minuto.minute
    candidato = min(17 * 60 + 30, max(8 * 60, (total + 29) // 30 * 30))
    for passo in (0, 30, -30, 60, -60, 90, -90):
        m = candidato + passo
        if (
            8 * 60 <= m <= 17 * 60 + 30
            and ocupados.get(texto := f"{m // 60:02d}:{m % 60:02d}", 0) < 2
        ):
            ocupados[texto] = ocupados.get(texto, 0) + 1
            return texto
    raise RuntimeError("sem horário livre hoje para o seed")


def gerar_hoje(demo: Demo, agora: datetime) -> dict[str, Any]:
    """O dia de hoje pelas rotas reais, em ordem de tempo. T = agora; tudo em minutos antes."""
    simples, completa, cera = "Lavagem simples", "Lavagem completa", "Lavagem completa com cera"
    carlos, aline = demo.perfil.operadores
    dono = demo.perfil.admin
    vespera = no_fuso(demo.hoje - timedelta(days=1), time(20))
    ocupados: dict[str, int] = {}

    def t(minutos: int) -> datetime:
        return agora - timedelta(minutes=minutos)

    def agendar(conta: Conta, servico: str, horario: str) -> int:
        corpo = {
            "servico_id": _servico(demo, servico),
            "data": demo.hoje.isoformat(),
            "horario": horario,
            "placa": conta.placa,
            "modelo": conta.modelo,
            "avisar_whatsapp": conta.whatsapp,
        }
        feito = demo.chamar(demo.perfil.email(conta), "POST", "/atendimentos", vespera, json=corpo)
        demo.ids[f"atend:{conta.chave}"] = feito["id"]
        return int(feito["id"])

    # Os clientes do app agendaram na vespera, cada um para logo depois da hora em que chega.
    chegadas_app = {THIAGO: 160, CAMILA: 110, LARISSA: 55, MARINA: 40, BRUNO: 7, DIEGO: 4}
    servicos_app = {
        THIAGO: completa,
        CAMILA: simples,
        LARISSA: cera,
        MARINA: completa,
        BRUNO: simples,
        DIEGO: completa,
    }
    for conta, minutos in chegadas_app.items():
        agendar(conta, servicos_app[conta], _slot_de_hoje(demo, t(minutos), ocupados))
    # Fernanda agendou para mais tarde (fica "agendado"), se ainda houver horário hoje.
    mais_tarde = agora + timedelta(minutes=45)
    local = mais_tarde.astimezone(settings.fuso)
    if local.date() == demo.hoje and local.hour * 60 + local.minute <= 17 * 60 + 30:
        agendar(FERNANDA, simples, _slot_de_hoje(demo, mais_tarde, ocupados))

    def chegou(conta: Conta, minutos: int, quem: str = carlos) -> None:
        demo.chamar(
            quem,
            "PATCH",
            f"/atendimentos/{demo.ids[f'atend:{conta.chave}']}/status",
            t(minutos),
            json={"status": "aguardando"},
        )

    def balcao(pessoa: Balcao, servico: str, minutos: int, quem: str = carlos) -> int:
        corpo: dict[str, Any] = {
            "nome": pessoa.nome,
            "placa": pessoa.placa,
            "modelo": pessoa.modelo,
            "servico_id": _servico(demo, servico),
            "consentimento_whatsapp": pessoa.whatsapp,
        }
        if pessoa.celular:
            corpo["celular"] = pessoa.celular
        feito = demo.chamar(quem, "POST", "/atendimentos", t(minutos), json=corpo)
        return int(feito["id"])

    def iniciar(minutos: int, quem: str = carlos) -> int:
        return int(demo.chamar(quem, "POST", "/fila/proximo", t(minutos), json={})["id"])

    def mudar(atendimento_id: int, status: str, minutos: int, quem: str = carlos, **extra: Any):
        demo.chamar(
            quem,
            "PATCH",
            f"/atendimentos/{atendimento_id}/status",
            t(minutos),
            json={"status": status, **extra},
        )

    # Manhã: quatro carros do começo ao fim (um só na fila a cada "Iniciar", vagas = 2).
    a = balcao(ANTONIO, completa, 170)
    iniciar(165)
    chegou(THIAGO, 160)
    b = iniciar(155, aline)
    mudar(a, "concluido", 130)
    ricardo = balcao(RICARDO, simples, 125, aline)
    iniciar(118, aline)
    mudar(a, "entregue", 120, forma_pagamento="pix")
    chegou(CAMILA, 110)
    mudar(b, "concluido", 105, aline)
    d = iniciar(100)
    mudar(b, "entregue", 95, aline, forma_pagamento="credito")
    mudar(ricardo, "concluido", 88, aline)
    mudar(ricardo, "entregue", 80, aline, forma_pagamento="dinheiro")
    # Larissa: lavagem com cera, concluída há pouco e esperando a retirada.
    chegou(LARISSA, 55)
    g = iniciar(50, dono)
    mudar(d, "concluido", 45)
    mudar(d, "entregue", 40, forma_pagamento="debito")
    # Marina (cliente nova) e Sandra (balcão, antiga) estão em lavagem agora.
    chegou(MARINA, 40, aline)
    marina = iniciar(20)
    sandra = balcao(SANDRA, simples, 18)
    mudar(g, "concluido", 10, dono)
    iniciar(8, aline)
    # Na fila agora: dois antigos e dois novos.
    chegou(BRUNO, 7)
    balcao(JOAO, simples, 6, aline)
    chegou(DIEGO, 4)
    balcao(KLEBER, completa, 2)

    with demo.banco() as con:
        token = con.execute(
            "SELECT token_acompanhamento FROM atendimentos WHERE id = %s", (marina,)
        ).fetchone()["token_acompanhamento"]
    return {"token_marina": token, "em_lavagem": [marina, sandra], "pronto": g}


@contextmanager
def configuracao_do_seed(url: str) -> Iterator[None]:
    """Aponta a API em processo para o banco, sem admin do .env e com cookie sem Secure (o
    TestClient fala HTTP)."""
    trocas = {
        "DATABASE_URL": SecretStr(url),
        "ADMIN_EMAIL": None,
        "ADMIN_SENHA": None,
        "COOKIE_SEGURO": False,
    }
    antes = {nome: getattr(settings, nome) for nome in trocas}
    for nome, valor in trocas.items():
        setattr(settings, nome, valor)
    try:
        yield
    finally:
        for nome, valor in antes.items():
            setattr(settings, nome, valor)


def semear(nome: str, agora: datetime | None = None) -> dict[str, Any]:
    """Cria e preenche o banco de demonstração `nome`. Levanta ValueError se não puder rodar."""
    if motivo := motivo_para_recusar(nome, settings):
        raise ValueError(motivo)
    agora = (agora or datetime.now(UTC)).astimezone(UTC).replace(second=0, microsecond=0)
    local = agora.astimezone(settings.fuso)
    if local.hour < 3:
        raise ValueError("Rode depois das 03:00 (o dia de hoje começa ~3 h antes do agora).")
    config = settings.model_copy()
    criar_banco(config, nome)
    try:
        return _preencher(url_do_banco(config, nome), local.date(), agora)
    except BaseException:
        # Nada pela metade: o banco criado some e o mesmo nome pode ser usado de novo.
        apagar_banco(config, nome)
        raise


def _preencher(
    url: str,
    hoje: date,
    agora: datetime,
    perfil: Perfil = PERFIL_LOCAL,
    gerar: Callable[[Demo, datetime], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Preenche o banco já migrado (ou vazio) de `url`: pessoas, configurações, o histórico e o
    dia de hoje (`gerar`, padrão: `gerar_hoje`, relativo ao `agora`)."""
    relogio = [agora]
    with configuracao_do_seed(url):
        app = criar_app()
        app.dependency_overrides[relogio_do_app] = lambda: relogio[0]
        with TestClient(app) as http:
            demo = Demo(http=http, url=url, hoje=hoje, relogio=relogio, perfil=perfil)
            inicio = no_fuso(hoje - timedelta(days=DIAS_DE_HISTORICO + 1), time(7, 30))
            criar_pessoas(demo, inicio)
            if hoje.isoweekday() == 7:
                # Domingo fica fechado; para a demonstração funcionar hoje, abre o domingo.
                with demo.banco() as con:
                    gravar(con, "dias_semana", "1,2,3,4,5,6,7", usuario_id=None, agora=inicio)
            configurar(demo, inicio)
            mudar_configuracoes_ao_longo_do_tempo(demo)
            gerar_historico(demo)
            resultado = (gerar or gerar_hoje)(demo, agora)
        http.cookies.clear()
    return resultado


def main(argv: list[str] | None = None) -> int:
    leitor = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    leitor.add_argument("banco", help="nome do banco NOVO (ex.: lavajato_demo)")
    args = leitor.parse_args(argv)
    # As requisições internas (TestClient) não interessam no terminal; os avisos do console sim.
    for nome in ("httpx", "httpx2"):
        logging.getLogger(nome).setLevel(logging.WARNING)
    try:
        resultado = semear(args.banco)
    except ValueError as erro:
        print(f"seed_demo: {erro}", file=sys.stderr)
        return 2
    servidor = urlsplit(settings.url_banco)
    # Sem usuário e senha na saída: só o servidor e o nome do banco.
    endereco = f"{servidor.hostname}:{servidor.port or 5432}"
    print(f"Banco de demonstração criado: {args.banco} em {endereco}")
    print("Suba a API com DATABASE_URL apontando para ele (troque só o nome do banco).")
    print(f"Contas (senha {SENHA_DEMO}): dono@exemplo.com, carlos@exemplo.com, ")
    print("  aline@exemplo.com, marina.albuquerque@exemplo.com (em lavagem agora) e ")
    print("  rafael.lins@exemplo.com (sem pedido: tela de agendamento).")
    print(f"Acompanhamento público da Marina: /acompanhar/{resultado['token_marina']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
