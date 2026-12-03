"""Esquema do banco (PostgreSQL): a lista oficial de migrações (seção 9 do docs/ARQUITETURA.md).

Regras (as mesmas do executor em `migracoes.py`):
- Uma migração aplicada NUNCA é editada. Para mudar o banco, acrescente a próxima versão.
- Um comando SQL por item da lista (o erro aponta o comando que falhou).
- Dados iniciais usam `INSERT ... ON CONFLICT DO NOTHING` sobre uma chave única: repetir o
  comando não duplica nada.
- Tipos: datas em `TIMESTAMPTZ` (UTC; o app lê e grava o texto ISO com `+00:00`),
  `data_agendada` em `DATE`, `horario_agendado` em `TEXT 'HH:MM'`, dinheiro em
  `*_centavos INTEGER`, booleanos em `BOOLEAN` e JSON em `JSONB`.

A v1 consolida as 10 versões da época do SQLite: o PostgreSQL começou do zero com ela.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Migracao:
    versao: int
    nome: str
    comandos: tuple[str, ...]


# O "agora" gerado pelo próprio banco, sem microssegundos (como o app grava).
AGORA_SQL = "date_trunc('second', now())"

# Status em que o atendimento ainda "ocupa" a conta e a placa (P2).
_STATUS_ATIVOS = "('agendado','aguardando','em_lavagem','concluido')"

# Celular em E.164 (+ e de 7 a 15 dígitos, sem começar por 0).
_CELULAR_E164 = r"'^\+[1-9][0-9]{6,14}$'"

# Valores padrão da tabela 9.2. Todos TEXT; o Python valida faixa e formato ao ler e gravar.
CONFIGURACOES_PADRAO: dict[str, str] = {
    "prioridade_n": "2",
    "vagas": "2",
    "previsao_ativa": "0",
    "tolerancia_min": "15",
    "abertura": "08:00",
    "fechamento": "18:00",
    "intervalo_min": "30",
    "dias_semana": "1,2,3,4,5,6",
    "antecedencia_min": "30",
    "horizonte_dias": "30",
    # Avisos por WhatsApp: início e conclusão ligados; a entrega fica desligada até o admin ligar.
    "whatsapp_avisos": "iniciou,concluiu",
}
WHATSAPP_AVISOS_PADRAO = CONFIGURACOES_PADRAO["whatsapp_avisos"]

# Chaves do PIX, vazias até o admin cadastrar.
CONFIGURACOES_PIX: tuple[str, ...] = ("pix_chave", "pix_tipo", "pix_nome")

_TABELAS = (
    """
    CREATE TABLE usuarios (
      id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      nome TEXT NOT NULL,
      email TEXT NOT NULL,
      celular TEXT,
      whatsapp_consentimento BOOLEAN NOT NULL DEFAULT FALSE,
      whatsapp_consentimento_em TIMESTAMPTZ,
      senha_hash TEXT NOT NULL,
      papel TEXT NOT NULL CHECK (papel IN ('cliente','operador','admin')),
      ativo BOOLEAN NOT NULL DEFAULT TRUE,
      -- Senha provisória (operador criado pelo admin): só libera a API depois da troca.
      deve_trocar_senha BOOLEAN NOT NULL DEFAULT FALSE,
      criado_por_id BIGINT REFERENCES usuarios(id),
      criado_em TIMESTAMPTZ NOT NULL,
      atualizado_em TIMESTAMPTZ NOT NULL,
      CHECK (email = lower(email)),
      CHECK (papel <> 'cliente' OR celular IS NOT NULL),
      CONSTRAINT usuarios_celular_e164 CHECK (celular IS NULL OR celular ~ """
    + _CELULAR_E164
    + """)
    )
    """,
    "CREATE UNIQUE INDEX idx_usuarios_email ON usuarios(email)",
    """
    CREATE TABLE sessoes (
      id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      usuario_id BIGINT NOT NULL REFERENCES usuarios(id),
      token_hash TEXT NOT NULL UNIQUE,
      criada_em TIMESTAMPTZ NOT NULL,
      expira_em TIMESTAMPTZ NOT NULL,
      ultimo_uso_em TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX idx_sessoes_usuario ON sessoes(usuario_id)",
    "CREATE INDEX idx_sessoes_expira ON sessoes(expira_em)",
    """
    CREATE TABLE servicos (
      id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      nome TEXT NOT NULL,
      descricao TEXT NOT NULL DEFAULT '',
      preco_centavos INTEGER NOT NULL CHECK (preco_centavos >= 0),
      duracao_min INTEGER CHECK (duracao_min IS NULL OR duracao_min > 0),
      ativo BOOLEAN NOT NULL DEFAULT TRUE,
      ordem INTEGER NOT NULL DEFAULT 0,
      criado_em TIMESTAMPTZ NOT NULL,
      atualizado_em TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE UNIQUE INDEX idx_servicos_nome ON servicos(nome)",
    # Mudanças de um tipo de lavagem feitas pelo admin (nesta versão, o tempo).
    """
    CREATE TABLE servicos_historico (
      id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      servico_id BIGINT NOT NULL REFERENCES servicos(id),
      campo TEXT NOT NULL,
      valor_anterior TEXT,
      valor_novo TEXT,
      alterado_em TIMESTAMPTZ NOT NULL,
      usuario_id BIGINT REFERENCES usuarios(id)
    )
    """,
    "CREATE INDEX idx_serv_hist_servico ON servicos_historico(servico_id, alterado_em)",
    "CREATE INDEX idx_serv_hist_em ON servicos_historico(alterado_em)",
    """
    CREATE TABLE atendimentos (
      id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      origem TEXT NOT NULL CHECK (origem IN ('app','balcao')),
      usuario_id BIGINT REFERENCES usuarios(id),
      criado_por_id BIGINT NOT NULL REFERENCES usuarios(id),
      nome_cliente TEXT NOT NULL,
      celular TEXT CONSTRAINT atendimentos_celular_e164 CHECK (celular IS NULL OR celular ~ """
    + _CELULAR_E164
    + """),
      whatsapp_consentimento BOOLEAN NOT NULL DEFAULT FALSE,
      placa TEXT NOT NULL,
      modelo TEXT NOT NULL,
      servico_id BIGINT NOT NULL REFERENCES servicos(id),
      servico_nome TEXT NOT NULL,
      preco_centavos INTEGER NOT NULL CHECK (preco_centavos >= 0),
      duracao_min INTEGER,
      agendado_para TIMESTAMPTZ,
      data_agendada DATE NOT NULL,
      horario_agendado TEXT
        CHECK (horario_agendado IS NULL OR horario_agendado ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'),
      status TEXT NOT NULL CHECK (status IN ('agendado','aguardando','em_lavagem',
        'concluido','entregue','cancelado','nao_compareceu')),
      cliente_novo BOOLEAN,
      chegada_em TIMESTAMPTZ,
      iniciado_em TIMESTAMPTZ,
      concluido_em TIMESTAMPTZ,
      entregue_em TIMESTAMPTZ,
      cancelado_em TIMESTAMPTZ,
      nao_compareceu_em TIMESTAMPTZ,
      forma_pagamento TEXT CHECK (forma_pagamento IN ('pix','dinheiro','debito','credito')),
      -- Link público de acompanhamento (secrets.token_urlsafe), gerado no check-in.
      token_acompanhamento TEXT,
      criado_em TIMESTAMPTZ NOT NULL,
      atualizado_em TIMESTAMPTZ NOT NULL,
      CHECK (origem <> 'app'
             OR (usuario_id IS NOT NULL AND agendado_para IS NOT NULL
                 AND horario_agendado IS NOT NULL)),
      CHECK (status IN ('agendado','cancelado','nao_compareceu')
             OR (chegada_em IS NOT NULL AND cliente_novo IS NOT NULL)),
      CHECK (status <> 'entregue'
             OR (entregue_em IS NOT NULL AND forma_pagamento IS NOT NULL))
    )
    """,
    """
    CREATE INDEX idx_atend_data_agendada
      ON atendimentos(data_agendada, horario_agendado, status)
    """,
    "CREATE INDEX idx_atend_status_chegada ON atendimentos(status, chegada_em)",
    "CREATE INDEX idx_atend_iniciado ON atendimentos(iniciado_em)",
    "CREATE INDEX idx_atend_entregue ON atendimentos(entregue_em)",
    "CREATE INDEX idx_atend_placa ON atendimentos(placa)",
    "CREATE INDEX idx_atend_usuario ON atendimentos(usuario_id)",
    # P2: um pedido ativo por conta e um atendimento ativo por placa. O nome do índice é o que
    # `erro.diag.constraint_name` traz numa corrida (vira o 409 certo).
    f"""
    CREATE UNIQUE INDEX idx_atend_usuario_ativo ON atendimentos(usuario_id)
      WHERE usuario_id IS NOT NULL AND status IN {_STATUS_ATIVOS}
    """,
    f"""
    CREATE UNIQUE INDEX idx_atend_placa_ativa ON atendimentos(placa)
      WHERE status IN {_STATUS_ATIVOS}
    """,
    """
    CREATE UNIQUE INDEX idx_atend_token ON atendimentos(token_acompanhamento)
      WHERE token_acompanhamento IS NOT NULL
    """,
    """
    CREATE TABLE atendimento_eventos (
      id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      atendimento_id BIGINT NOT NULL REFERENCES atendimentos(id),
      tipo TEXT NOT NULL CHECK (tipo IN ('criado','status','remarcado')),
      status_de TEXT,
      status_para TEXT,
      em TIMESTAMPTZ NOT NULL,
      usuario_id BIGINT REFERENCES usuarios(id),
      detalhe JSONB
    )
    """,
    "CREATE INDEX idx_eventos_atend ON atendimento_eventos(atendimento_id, em)",
    "CREATE INDEX idx_eventos_em ON atendimento_eventos(em)",
    "CREATE INDEX idx_eventos_usuario ON atendimento_eventos(usuario_id, em)",
    """
    CREATE TABLE configuracoes (
      chave TEXT PRIMARY KEY,
      valor TEXT NOT NULL,
      atualizado_em TIMESTAMPTZ NOT NULL,
      atualizado_por_id BIGINT REFERENCES usuarios(id)
    )
    """,
    # Quando o sistema muda uma configuração sozinho (ex.: a previsão "desligada
    # automaticamente"), o motivo fica em `motivo` e `usuario_id` fica NULL.
    """
    CREATE TABLE configuracoes_historico (
      id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      chave TEXT NOT NULL REFERENCES configuracoes(chave),
      valor_anterior TEXT,
      valor_novo TEXT NOT NULL,
      alterado_em TIMESTAMPTZ NOT NULL,
      usuario_id BIGINT REFERENCES usuarios(id),
      motivo TEXT
    )
    """,
    "CREATE INDEX idx_config_hist_em ON configuracoes_historico(alterado_em)",
    "CREATE INDEX idx_config_hist_chave ON configuracoes_historico(chave, alterado_em)",
    # Desfazer o Iniciar ou o Concluir retira a mensagem (`retirada_em`), sem apagar. O PIX
    # usado no envio fica gravado: o "Copiar chave PIX" continua certo se o admin trocar a chave.
    """
    CREATE TABLE mensagens_bot (
      id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      atendimento_id BIGINT NOT NULL REFERENCES atendimentos(id),
      usuario_id BIGINT REFERENCES usuarios(id),
      tipo TEXT NOT NULL CHECK (tipo IN ('agendado','check_in','iniciou','concluiu','entrega')),
      texto TEXT NOT NULL,
      criado_em TIMESTAMPTZ NOT NULL,
      retirada_em TIMESTAMPTZ,
      pix_chave TEXT,
      pix_tipo TEXT
        CHECK (pix_tipo IS NULL OR pix_tipo IN ('celular','email','cpf_cnpj','aleatoria')),
      pix_nome TEXT
    )
    """,
    "CREATE INDEX idx_msg_usuario ON mensagens_bot(usuario_id, criado_em)",
    "CREATE INDEX idx_msg_atend ON mensagens_bot(atendimento_id)",
    "CREATE INDEX idx_msg_atend_tipo ON mensagens_bot(atendimento_id, tipo, retirada_em)",
    # Outbox do WhatsApp (seção 12).
    """
    CREATE TABLE notificacoes (
      id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      atendimento_id BIGINT NOT NULL REFERENCES atendimentos(id),
      tipo TEXT NOT NULL CHECK (tipo IN ('iniciou','concluiu','entrega')),
      telefone TEXT CHECK (telefone IS NULL OR telefone ~ '^[1-9][0-9]*$'),
      template TEXT NOT NULL,
      parametros JSONB NOT NULL DEFAULT '{}'::jsonb,
      status TEXT NOT NULL CHECK (status IN ('pendente','registrada','enviada','entregue',
        'lida','falhou','ignorada')),
      wamid TEXT,
      tentativas INTEGER NOT NULL DEFAULT 0 CHECK (tentativas >= 0),
      erro_codigo TEXT,
      erro TEXT,
      criado_em TIMESTAMPTZ NOT NULL,
      atualizado_em TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX idx_notif_status ON notificacoes(status, criado_em)",
    "CREATE INDEX idx_notif_atend ON notificacoes(atendimento_id, id)",
    "CREATE UNIQUE INDEX idx_notif_wamid ON notificacoes(wamid) WHERE wamid IS NOT NULL",
    # Celulares brasileiros: a Meta pode identificar o número sem o 9 depois do DDD.
    # O wa_id devolvido no envio (ou no webhook) é o destino dos envios seguintes.
    """
    CREATE TABLE whatsapp_contatos (
      telefone TEXT PRIMARY KEY,
      wa_id TEXT NOT NULL,
      atualizado_em TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX idx_contatos_wa_id ON whatsapp_contatos(wa_id)",
)


def _inserir_configuracoes() -> str:
    valores = {**CONFIGURACOES_PADRAO, **dict.fromkeys(CONFIGURACOES_PIX, "")}
    linhas = ",\n".join(
        f"  ('{chave}', '{valor}', {AGORA_SQL})" for chave, valor in valores.items()
    )
    return (
        f"INSERT INTO configuracoes (chave, valor, atualizado_em) VALUES\n{linhas}\n"
        "ON CONFLICT (chave) DO NOTHING"
    )


# Os dados iniciais: também usados pelos testes depois de esvaziar as tabelas.
DADOS_INICIAIS: tuple[str, ...] = (
    f"""
    INSERT INTO servicos
      (nome, descricao, preco_centavos, duracao_min, ordem, criado_em, atualizado_em)
    VALUES
      ('Lavagem simples', 'Lavagem externa com secagem', 3000, 30, 1, {AGORA_SQL}, {AGORA_SQL}),
      ('Lavagem completa', 'Externa, aspiração e painel', 5000, 60, 2, {AGORA_SQL}, {AGORA_SQL}),
      ('Lavagem completa com cera', 'Completa mais enceramento', 8000, 90, 3,
       {AGORA_SQL}, {AGORA_SQL})
    ON CONFLICT (nome) DO NOTHING
    """,
    _inserir_configuracoes(),
)

V1_ESQUEMA_INICIAL = Migracao(1, "esquema inicial", (*_TABELAS, *DADOS_INICIAIS))

# Lista oficial, em ordem. Só acrescente no final.
MIGRACOES: tuple[Migracao, ...] = (V1_ESQUEMA_INICIAL,)

# Tabelas que o /health/db exige depois das migrações.
TABELAS_DE_NEGOCIO: frozenset[str] = frozenset(
    {
        "usuarios",
        "sessoes",
        "servicos",
        "atendimentos",
        "atendimento_eventos",
        "configuracoes",
        "configuracoes_historico",
        "servicos_historico",
        "mensagens_bot",
        "notificacoes",
        "whatsapp_contatos",
    }
)
