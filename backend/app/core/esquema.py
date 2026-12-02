"""Esquema do banco: a lista oficial de migrações (seção 9 do docs/ARQUITETURA.md).

Regras (as mesmas do executor em `migracoes.py`):
- Uma migração aplicada NUNCA é editada. Para mudar o banco, acrescente a próxima versão.
- Um comando SQL por item (o adaptador do Turso não executa scripts com vários `;`).
- Dados iniciais usam `INSERT OR IGNORE` sobre uma chave única: repetir o comando não duplica nada.
- Datas em TEXT ISO 8601 UTC com `+00:00`; dinheiro em `*_centavos INTEGER`; booleanos 0/1.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Migracao:
    versao: int
    nome: str
    comandos: tuple[str, ...]


# Mesmo formato de `datetime.now(UTC).isoformat(timespec="seconds")`, gerado pelo próprio banco.
AGORA_SQL = "strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')"

# Status em que o atendimento ainda "ocupa" a conta e a placa (P2).
_STATUS_ATIVOS = "('agendado','aguardando','em_lavagem','concluido')"

V1_USUARIOS_E_SESSOES = Migracao(
    1,
    "usuários e sessões",
    (
        """
        CREATE TABLE usuarios (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          nome TEXT NOT NULL,
          email TEXT NOT NULL,
          celular TEXT,
          whatsapp_consentimento INTEGER NOT NULL DEFAULT 0
            CHECK (whatsapp_consentimento IN (0,1)),
          whatsapp_consentimento_em TEXT,
          senha_hash TEXT NOT NULL,
          papel TEXT NOT NULL CHECK (papel IN ('cliente','operador','admin')),
          ativo INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0,1)),
          criado_por_id INTEGER REFERENCES usuarios(id),
          criado_em TEXT NOT NULL,
          atualizado_em TEXT NOT NULL,
          CHECK (email = lower(email)),
          CHECK (papel <> 'cliente' OR celular IS NOT NULL),
          CHECK (celular IS NULL OR (celular GLOB '+[1-9]*' AND length(celular) BETWEEN 8 AND 16))
        )
        """,
        "CREATE UNIQUE INDEX idx_usuarios_email ON usuarios(email)",
        """
        CREATE TABLE sessoes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
          token_hash TEXT NOT NULL UNIQUE,
          criada_em TEXT NOT NULL,
          expira_em TEXT NOT NULL,
          ultimo_uso_em TEXT NOT NULL
        )
        """,
        "CREATE INDEX idx_sessoes_usuario ON sessoes(usuario_id)",
        "CREATE INDEX idx_sessoes_expira ON sessoes(expira_em)",
    ),
)

V2_SERVICOS = Migracao(
    2,
    "tipos de lavagem",
    (
        """
        CREATE TABLE servicos (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          nome TEXT NOT NULL,
          descricao TEXT NOT NULL DEFAULT '',
          preco_centavos INTEGER NOT NULL
            CHECK (typeof(preco_centavos) = 'integer' AND preco_centavos >= 0),
          duracao_min INTEGER
            CHECK (duracao_min IS NULL OR (typeof(duracao_min) = 'integer' AND duracao_min > 0)),
          ativo INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0,1)),
          ordem INTEGER NOT NULL DEFAULT 0,
          criado_em TEXT NOT NULL,
          atualizado_em TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX idx_servicos_nome ON servicos(nome)",
        f"""
        INSERT OR IGNORE INTO servicos
          (nome, descricao, preco_centavos, duracao_min, ordem, criado_em, atualizado_em)
        VALUES
          ('Lavagem simples', 'Lavagem externa com secagem', 3000, 30, 1,
           {AGORA_SQL}, {AGORA_SQL}),
          ('Lavagem completa', 'Externa, aspiração e painel', 5000, 60, 2,
           {AGORA_SQL}, {AGORA_SQL}),
          ('Lavagem completa com cera', 'Completa mais enceramento', 8000, 90, 3,
           {AGORA_SQL}, {AGORA_SQL})
        """,
    ),
)

V3_ATENDIMENTOS = Migracao(
    3,
    "atendimentos e histórico de eventos",
    (
        """
        CREATE TABLE atendimentos (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          origem TEXT NOT NULL CHECK (origem IN ('app','balcao')),
          usuario_id INTEGER REFERENCES usuarios(id),
          criado_por_id INTEGER NOT NULL REFERENCES usuarios(id),
          nome_cliente TEXT NOT NULL,
          celular TEXT CHECK (celular IS NULL
                              OR (celular GLOB '+[1-9]*' AND length(celular) BETWEEN 8 AND 16)),
          whatsapp_consentimento INTEGER NOT NULL DEFAULT 0
            CHECK (whatsapp_consentimento IN (0,1)),
          placa TEXT NOT NULL,
          modelo TEXT NOT NULL,
          servico_id INTEGER NOT NULL REFERENCES servicos(id),
          servico_nome TEXT NOT NULL,
          preco_centavos INTEGER NOT NULL
            CHECK (typeof(preco_centavos) = 'integer' AND preco_centavos >= 0),
          duracao_min INTEGER,
          agendado_para TEXT,
          data_agendada TEXT NOT NULL,
          horario_agendado TEXT,
          status TEXT NOT NULL CHECK (status IN ('agendado','aguardando','em_lavagem',
            'concluido','entregue','cancelado','nao_compareceu')),
          cliente_novo INTEGER CHECK (cliente_novo IN (0,1)),
          chegada_em TEXT,
          iniciado_em TEXT,
          concluido_em TEXT,
          entregue_em TEXT,
          cancelado_em TEXT,
          nao_compareceu_em TEXT,
          forma_pagamento TEXT CHECK (forma_pagamento IN ('pix','dinheiro','debito','credito')),
          criado_em TEXT NOT NULL,
          atualizado_em TEXT NOT NULL,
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
        # P2: um pedido ativo por conta e um atendimento ativo por placa.
        f"""
        CREATE UNIQUE INDEX idx_atend_usuario_ativo ON atendimentos(usuario_id)
          WHERE usuario_id IS NOT NULL AND status IN {_STATUS_ATIVOS}
        """,
        f"""
        CREATE UNIQUE INDEX idx_atend_placa_ativa ON atendimentos(placa)
          WHERE status IN {_STATUS_ATIVOS}
        """,
        """
        CREATE TABLE atendimento_eventos (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          atendimento_id INTEGER NOT NULL REFERENCES atendimentos(id),
          tipo TEXT NOT NULL CHECK (tipo IN ('criado','status','remarcado')),
          status_de TEXT,
          status_para TEXT,
          em TEXT NOT NULL,
          usuario_id INTEGER REFERENCES usuarios(id),
          detalhe TEXT
        )
        """,
        "CREATE INDEX idx_eventos_atend ON atendimento_eventos(atendimento_id, em)",
        "CREATE INDEX idx_eventos_em ON atendimento_eventos(em)",
        "CREATE INDEX idx_eventos_usuario ON atendimento_eventos(usuario_id, em)",
    ),
)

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
    "whatsapp_avisos": "concluiu,entrega",
}


def _inserir_configuracoes_padrao() -> str:
    valores = ",\n".join(
        f"  ('{chave}', '{valor}', {AGORA_SQL})" for chave, valor in CONFIGURACOES_PADRAO.items()
    )
    return f"INSERT OR IGNORE INTO configuracoes (chave, valor, atualizado_em) VALUES\n{valores}"


V4_CONFIGURACOES = Migracao(
    4,
    "configurações e histórico de mudanças",
    (
        """
        CREATE TABLE configuracoes (
          chave TEXT PRIMARY KEY,
          valor TEXT NOT NULL,
          atualizado_em TEXT NOT NULL,
          atualizado_por_id INTEGER REFERENCES usuarios(id)
        )
        """,
        """
        CREATE TABLE configuracoes_historico (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          chave TEXT NOT NULL REFERENCES configuracoes(chave),
          valor_anterior TEXT,
          valor_novo TEXT NOT NULL,
          alterado_em TEXT NOT NULL,
          usuario_id INTEGER REFERENCES usuarios(id)
        )
        """,
        "CREATE INDEX idx_config_hist_em ON configuracoes_historico(alterado_em)",
        "CREATE INDEX idx_config_hist_chave ON configuracoes_historico(chave, alterado_em)",
        _inserir_configuracoes_padrao(),
    ),
)

V5_MENSAGENS_E_NOTIFICACOES = Migracao(
    5,
    "mensagens do bot e notificações",
    (
        """
        CREATE TABLE mensagens_bot (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          atendimento_id INTEGER NOT NULL REFERENCES atendimentos(id),
          usuario_id INTEGER REFERENCES usuarios(id),
          tipo TEXT NOT NULL CHECK (tipo IN ('agendado','check_in','iniciou','concluiu','entrega')),
          texto TEXT NOT NULL,
          criado_em TEXT NOT NULL
        )
        """,
        "CREATE INDEX idx_msg_usuario ON mensagens_bot(usuario_id, criado_em)",
        "CREATE INDEX idx_msg_atend ON mensagens_bot(atendimento_id)",
        """
        CREATE TABLE notificacoes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          atendimento_id INTEGER REFERENCES atendimentos(id),
          usuario_id INTEGER REFERENCES usuarios(id),
          canal TEXT NOT NULL CHECK (canal IN ('chat','whatsapp','console')),
          destino TEXT NOT NULL,
          modelo TEXT NOT NULL,
          parametros TEXT NOT NULL DEFAULT '{}',
          status TEXT NOT NULL CHECK (status IN ('pendente','enviada','falhou')),
          tentativas INTEGER NOT NULL DEFAULT 0 CHECK (tentativas >= 0),
          erro TEXT,
          id_externo TEXT,
          criado_em TEXT NOT NULL,
          enviado_em TEXT,
          atualizado_em TEXT NOT NULL
        )
        """,
        "CREATE INDEX idx_notif_status ON notificacoes(status, criado_em)",
        "CREATE INDEX idx_notif_atend ON notificacoes(atendimento_id)",
    ),
)

V6_TROCA_DE_SENHA = Migracao(
    6,
    "troca de senha obrigatória",
    (
        # 1 = senha provisória (operador criado pelo admin): só libera a API depois da troca.
        """
        ALTER TABLE usuarios ADD COLUMN deve_trocar_senha INTEGER NOT NULL DEFAULT 0
          CHECK (deve_trocar_senha IN (0,1))
        """,
    ),
)

V7_MOTIVO_NO_HISTORICO = Migracao(
    7,
    "motivo no histórico de configurações",
    (
        # Quando o sistema muda uma configuração sozinho (ex.: a previsão "desligada
        # automaticamente"), o motivo fica aqui e `usuario_id` fica NULL.
        "ALTER TABLE configuracoes_historico ADD COLUMN motivo TEXT",
    ),
)

V8_HISTORICO_DOS_SERVICOS = Migracao(
    8,
    "histórico dos tipos de lavagem",
    (
        # Mudanças de um tipo de lavagem feitas pelo admin (nesta versão, o tempo). Tabela própria:
        # `configuracoes_historico.chave` aponta para `configuracoes`, e o tempo é do tipo.
        """
        CREATE TABLE servicos_historico (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          servico_id INTEGER NOT NULL REFERENCES servicos(id),
          campo TEXT NOT NULL,
          valor_anterior TEXT,
          valor_novo TEXT,
          alterado_em TEXT NOT NULL,
          usuario_id INTEGER REFERENCES usuarios(id)
        )
        """,
        "CREATE INDEX idx_serv_hist_servico ON servicos_historico(servico_id, alterado_em)",
        "CREATE INDEX idx_serv_hist_em ON servicos_historico(alterado_em)",
    ),
)

# Padrão dos avisos por WhatsApp a partir da v10 (a v4 gravou "concluiu,entrega" e não muda):
# início e conclusão ligados; a entrega (agradecimento) fica desligada até o admin ligar.
WHATSAPP_AVISOS_PADRAO = "iniciou,concluiu"

# Chaves do PIX (PR "tempo real e chatbot"), vazias até o admin cadastrar. Ficam fora de
# CONFIGURACOES_PADRAO: aquele dicionário monta a v4, que já foi aplicada e não muda.
CONFIGURACOES_PIX: tuple[str, ...] = ("pix_chave", "pix_tipo", "pix_nome")

V9_CHATBOT_E_PIX = Migracao(
    9,
    "chat do bot: mensagem retirada, dados do PIX e configuração do PIX",
    (
        # Desfazer o Iniciar ou o Concluir retira a mensagem que a ação gerou (não apaga).
        "ALTER TABLE mensagens_bot ADD COLUMN retirada_em TEXT",
        # PIX usado no envio: o "Copiar chave PIX" continua certo se o admin trocar a chave.
        "ALTER TABLE mensagens_bot ADD COLUMN pix_chave TEXT",
        """
        ALTER TABLE mensagens_bot ADD COLUMN pix_tipo TEXT
          CHECK (pix_tipo IS NULL OR pix_tipo IN ('celular','email','cpf_cnpj','aleatoria'))
        """,
        "ALTER TABLE mensagens_bot ADD COLUMN pix_nome TEXT",
        "CREATE INDEX idx_msg_atend_tipo ON mensagens_bot(atendimento_id, tipo, retirada_em)",
        "INSERT OR IGNORE INTO configuracoes (chave, valor, atualizado_em) VALUES\n"
        + ",\n".join(f"  ('{chave}', '', {AGORA_SQL})" for chave in CONFIGURACOES_PIX),
    ),
)

V10_WHATSAPP_E_ACOMPANHAMENTO = Migracao(
    10,
    "WhatsApp: outbox de notificações, contatos e token de acompanhamento",
    (
        # A `notificacoes` da v5 nunca recebeu linha e o CHECK do status não muda no SQLite:
        # a tabela é recriada no formato da outbox (seção 12).
        "DROP INDEX IF EXISTS idx_notif_status",
        "DROP INDEX IF EXISTS idx_notif_atend",
        "DROP TABLE notificacoes",
        """
        CREATE TABLE notificacoes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          atendimento_id INTEGER NOT NULL REFERENCES atendimentos(id),
          tipo TEXT NOT NULL CHECK (tipo IN ('iniciou','concluiu','entrega')),
          telefone TEXT,
          template TEXT NOT NULL,
          parametros TEXT NOT NULL DEFAULT '{}',
          status TEXT NOT NULL CHECK (status IN ('pendente','registrada','enviada','entregue',
            'lida','falhou','ignorada')),
          wamid TEXT,
          tentativas INTEGER NOT NULL DEFAULT 0 CHECK (tentativas >= 0),
          erro_codigo TEXT,
          erro TEXT,
          criado_em TEXT NOT NULL,
          atualizado_em TEXT NOT NULL,
          CHECK (telefone IS NULL OR telefone GLOB '[1-9]*')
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
          atualizado_em TEXT NOT NULL
        )
        """,
        "CREATE INDEX idx_contatos_wa_id ON whatsapp_contatos(wa_id)",
        # Link público de acompanhamento (secrets.token_urlsafe), gerado no check-in.
        "ALTER TABLE atendimentos ADD COLUMN token_acompanhamento TEXT",
        """
        CREATE UNIQUE INDEX idx_atend_token ON atendimentos(token_acompanhamento)
          WHERE token_acompanhamento IS NOT NULL
        """,
        # Avisos por WhatsApp: início e conclusão ligados, entrega desligada. Só troca o valor
        # que ainda é o padrão da v4 (ninguém conseguia mudar essa chave antes desta versão).
        """
        UPDATE configuracoes SET valor = 'iniciou,concluiu'
          WHERE chave = 'whatsapp_avisos' AND valor = 'concluiu,entrega'
        """,
    ),
)

# Lista oficial, em ordem. Só acrescente no final.
MIGRACOES: tuple[Migracao, ...] = (
    V1_USUARIOS_E_SESSOES,
    V2_SERVICOS,
    V3_ATENDIMENTOS,
    V4_CONFIGURACOES,
    V5_MENSAGENS_E_NOTIFICACOES,
    V6_TROCA_DE_SENHA,
    V7_MOTIVO_NO_HISTORICO,
    V8_HISTORICO_DOS_SERVICOS,
    V9_CHATBOT_E_PIX,
    V10_WHATSAPP_E_ACOMPANHAMENTO,
)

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
