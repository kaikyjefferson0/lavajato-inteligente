# Plano da versão 2 do LavaAjato

> Documento de planejamento. Nenhum código foi alterado para escrevê-lo.
> Base: branch `develop` no commit `7e01ba5` (26/11/2026).
> O arquivo `docs/escopo.pdf` não foi lido: não havia ferramenta para abrir PDF nesta máquina.

Sumário

- [Parte 1: o que existe hoje](#parte-1-o-que-existe-hoje)
- [Parte 2: plano de implementação](#parte-2-plano-de-implementação)
- [Parte 3: dúvidas e conflitos para decidir antes de começar](#parte-3-dúvidas-e-conflitos-para-decidir-antes-de-começar)

---

## Parte 1: o que existe hoje

### 1.1 Stack

| Camada | Hoje |
|---|---|
| Linguagem | Python ≥ 3.12 (o Render usa 3.12.16 e o CI usa 3.12) |
| Framework | FastAPI 0.165, Starlette 1.10, Pydantic e pydantic-settings, Uvicorn 0.54 |
| Dependências | `uv` com `uv.lock` (`package = false`). Dev: pytest, httpx, ruff |
| Banco | SQLite. Local: arquivo `lavaajato.db` (`sqlite3` da stdlib). Produção: Turso, pelo driver `turso-serverless` 0.1.0 (Python puro, **síncrono, via HTTP, sem timeout**) |
| Conexão | `src/agenda_fila/conexao.py`: se `TURSO_DATABASE_URL` e `TURSO_AUTH_TOKEN` estiverem preenchidas, usa `ConexaoTurso`, um adaptador que imita o `sqlite3.Connection` (`Linha` funciona como `sqlite3.Row` e os erros do driver viram `sqlite3.Error`). Sem elas, abre o arquivo com `mode=rw`. Uma conexão por requisição (`get_conexao`, via `Depends`) |
| Schema | `src/agenda_fila/banco.py`: `inicializar_banco()` roda no `lifespan` com `CREATE TABLE IF NOT EXISTS` e insere os serviços iniciais se a tabela estiver vazia. **Não existem migrações** |
| Erros | `src/compartilhado/erros.py`: tudo sai como `{"erro": {"codigo", "mensagem", "detalhes"}}`. Validação dá 400 em `/api/*` e 422 no resto. `sqlite3.Error` vira 500 genérico |
| Front | HTML, CSS e JS nativo (módulos ES), sem build. Servido pelo próprio FastAPI com `FrontendSemExtensao` (`/agenda` entrega `agenda.html` e `/agenda.html` responde 301 para `/agenda`), montado em `/` **por último** |
| Front → API | `fetch` em `js/features/customer/customer-service.js` (`sendRequest`). Base vinda de `js/core/config.js`: na porta 5500 usa `http://127.0.0.1:8000`, fora dela usa a mesma origem. O cliente se identifica pelo header `X-Usuario-Id`, que é um UUID gerado no navegador |
| Login | Só de demonstração e só no navegador: `auth-repository.js` guarda os usuários no `localStorage` (PBKDF2 via WebCrypto) e a sessão no `sessionStorage`. O servidor não sabe quem está logado |
| Render | `render.yaml`: 1 web service free (região virginia), deploy da branch **`Principal!`**. Build `uv sync --locked --no-dev`, start `uvicorn src.main:app` com **1 worker**, health check `/health/db`. Variáveis: `SECRET_KEY` (gerada pelo Render, ainda sem uso), Turso, `SQLITE_PATH` e `TIMEZONE=America/Recife` |
| CI | `.github/workflows/ci.yml`: `ruff check`, `ruff format --check` e `pytest` em PRs e pushes para `develop` e `Principal!` |

### 1.2 Estrutura de pastas

```
LavaAJato-v2/
├── src/
│   ├── main.py                  # app, CORS, /api (índice), /health, /health/db e o mount do front
│   ├── compartilhado/           # config.py (Settings), erros.py, estaticos.py (URL sem .html)
│   ├── agenda_fila/             # ÚNICO módulo com código
│   │   ├── banco.py             # DDL e serviços iniciais
│   │   ├── conexao.py           # SQLite ou Turso
│   │   ├── esquemas.py          # Pydantic
│   │   ├── regras.py            # regras da área do cliente
│   │   ├── regras_gestao.py     # regras da gestão (tabela TRANSICOES)
│   │   ├── repositorio.py       # SQL parametrizado
│   │   ├── rotas.py             # /cliente/*
│   │   ├── rotas_gestao.py      # /gestao/*
│   │   └── rotas_api.py         # /api/agendamentos
│   ├── clientes_veiculos/ servicos_precos/ pedidos_pagamentos/ produtos_estoque/
│   ├── status_servico/ cancelamentos/ avaliacoes_relatorios/   # só README.md (planejamento)
├── frontend/
│   ├── *.html                   # 12 páginas (ver 1.4)
│   ├── css/                     # style.css (gestão), client.css + customer-area.css (cliente), auth.css
│   └── js/
│       ├── app.js               # "roteador" por <body data-page> e guarda de sessão
│       ├── core/                # config, storage, ui, validation
│       └── features/            # auth, customer, navigation, requests, services
├── tests/                       # 90 testes: API, health, Turso (fake), fuso, front (inclui 1 com Node)
├── backend/                     # código antigo (referência, fora do ruff)
├── docs/                        # escopo.pdf, imagens, requisitos.md e regras-de-negocio.md (vazios)
├── scripts/README.md            # sem scripts
├── index.html                   # redireciona para frontend/ (sobra da época do GitHub Pages)
├── lavaajato.db                 # VERSIONADO, apesar do *.db no .gitignore
└── render.yaml, pyproject.toml, uv.lock
```

### 1.3 Rotas da API

**Saúde e índice (abertas)**

| Método | Caminho | O que faz |
|---|---|---|
| GET | `/health` | `{"status": "ok"}` |
| GET | `/health/db` | Confere se o banco abre e tem `servicos`, `clientes` e `agendamentos`. Se não, 503 |
| GET | `/api` | Índice das rotas em JSON, gerado do OpenAPI |
| GET | `/docs`, `/redoc`, `/openapi.json` | Documentação |

**Área do cliente `/cliente/*`** (exige o header `X-Usuario-Id`, sem nenhuma verificação)

| Método | Caminho | O que faz |
|---|---|---|
| GET | `/cliente/servicos` | Serviços ativos |
| GET | `/cliente/perfil` | Perfil do cliente (404 se ainda não existir) |
| PUT | `/cliente/perfil` | Cria ou atualiza o perfil (nome, telefone, carro, marca, placa) |
| GET | `/cliente/agendamentos` | Agendamentos do próprio cliente |
| GET | `/cliente/agendamentos/{id}` | Um agendamento do cliente (de outro cliente dá 404) |
| POST | `/cliente/agendamentos` | Cria um agendamento (data e hora futuras, guarda o preço e a duração da hora) |
| PATCH | `/cliente/agendamentos/{id}` | Remarca, só se o status for `agendado` |
| POST | `/cliente/agendamentos/{id}/cancelar` | Cancela, só se o status for `agendado` |
| POST | `/cliente/agendamentos/{id}/pagar` | Passa de `pronto-retirada` para `concluido` (pagamento simulado) |

**Gestão `/gestao/*`** (aberta, sem autenticação)

| Método | Caminho | O que faz |
|---|---|---|
| GET | `/gestao/servicos` | Serviços ativos |
| GET | `/gestao/clientes` | Todos os clientes |
| GET | `/gestao/agendamentos` | Todos os agendamentos (`?data=&status=`) |
| POST | `/gestao/agendamentos` | Cria um agendamento para um cliente existente |
| POST | `/gestao/agendamentos/{id}/confirmar` | `agendado` → `confirmado` |
| POST | `/gestao/agendamentos/{id}/pronto-retirada` | `confirmado` → `pronto-retirada` |
| POST | `/gestao/agendamentos/{id}/cancelar` | `agendado` ou `confirmado` → `cancelado` |

**API REST `/api/agendamentos`** (aberta, com escrita e DELETE de verdade)

| Método | Caminho | O que faz |
|---|---|---|
| GET | `/api/agendamentos` | Lista (`?data=&status=`) |
| GET | `/api/agendamentos/{id}` | Um agendamento |
| POST | `/api/agendamentos` | Cria |
| PUT | `/api/agendamentos/{id}` | Substitui cliente, serviço, data, hora e status (**aceita qualquer status, sem respeitar `TRANSICOES`**) |
| DELETE | `/api/agendamentos/{id}` | Apaga a linha |

### 1.4 Telas existentes

| URL | Arquivo | Situação |
|---|---|---|
| `/` | `index.html` | Redireciona para `/cliente` |
| `/auth` | `auth.html` | Login e cadastro **de demonstração** (localStorage). Sem `next`, manda para `/gestao` |
| `/cliente` | `cliente.html` | **Funciona com a API**: perfil, catálogo, agendar, remarcar, cancelar e "pagar" |
| `/gestao` | `gestao.html` | Painel. Só "Solicitações pendentes" e a tabela recente leem `/api/agendamentos`; os outros KPIs são `0` fixo |
| `/agenda` | `agenda.html` | **Funciona com a API**: cria agendamento para um cliente, confirma, marca pronto e cancela |
| `/pedidos` | `pedidos.html` | **Funciona**: lista `/api/agendamentos` e muda status por `/gestao/*` |
| `/servicos` | `servicos.html` | CRUD **só no localStorage**. Não afeta o banco |
| `/clientes`, `/produtos`, `/status`, `/cancelamentos`, `/avaliacoes`, `/relatorios` | | Protótipos estáticos, sem JS |

### 1.5 Tabelas do banco

Schema real (igual no `lavaajato.db` versionado, no `banco.DDL` e no `tests/conftest.py`):

**`clientes`**

| Coluna | Tipo | Observação |
|---|---|---|
| id | INTEGER PK AUTOINCREMENT | |
| nome | TEXT NOT NULL | |
| telefone, carro, marca, placa | TEXT | O veículo fica no perfil e não é copiado para o agendamento |
| usuario_id | TEXT | UUID do navegador. Índice único parcial `idx_clientes_usuario` |
| criado_em, atualizado_em | TEXT | ISO 8601 em UTC (`+00:00`) |

**`servicos`**

| Coluna | Tipo | Observação |
|---|---|---|
| id | INTEGER PK AUTOINCREMENT | |
| nome | TEXT NOT NULL | |
| preco | REAL NOT NULL | Dinheiro em ponto flutuante |
| duracao_min | INTEGER NOT NULL | Iniciais: 15, 30, 30 |
| descricao | TEXT NOT NULL DEFAULT '' | |
| ativo | INTEGER NOT NULL DEFAULT 1 | |

**`agendamentos`**

| Coluna | Tipo | Observação |
|---|---|---|
| id | INTEGER PK AUTOINCREMENT | |
| cliente_id | INTEGER NOT NULL FK → clientes | |
| servico_id | INTEGER NOT NULL FK → servicos | |
| data, horario | TEXT NOT NULL | `AAAA-MM-DD` e `HH:MM` no fuso `TIMEZONE` (hora local, não UTC) |
| status | TEXT DEFAULT 'agendado' | Sem CHECK. Valores: agendado, confirmado, pronto-retirada, concluido, cancelado |
| preco_snapshot | REAL | |
| duracao_snapshot_min | INTEGER | |
| criado_em, atualizado_em | TEXT | ISO UTC. **Não há data/hora de cada mudança de status** |

Índice: `idx_agendamentos_cliente_data (cliente_id, data, horario)`.

### 1.6 Pontos frágeis que podem atrapalhar a v2

1. **A autenticação não existe no servidor.** `X-Usuario-Id` pode ser falsificado (quem manda o id de outro cliente age como ele), e `/gestao/*` e `/api/agendamentos` (com DELETE) estão abertos para qualquer um. Tudo isso precisa sair ou ficar protegido. Não dá para ser "remendado".
2. **Os prefixos da API colidem com as páginas.** `/cliente` é página e `/cliente/*` é API, e o `main.py` avisa para não criar uma rota exatamente em `/cliente`. Com `/operador` e `/admin` o risco aumenta. Recomendação: **toda a API em `/api/*`** e as 4 páginas na raiz.
3. **Não há migrações.** `CREATE TABLE IF NOT EXISTS` não adiciona colunas, e o Turso de produção já tem dados. O `tests/conftest.py` tem **uma cópia** do DDL, separada do `banco.py`, e a divergência é questão de tempo. Os testes têm que montar o banco pelo mesmo código de migração.
4. **O vocabulário de status muda inteiro.** Os nomes atuais (`agendado/confirmado/pronto-retirada/concluido`) se repetem em `regras.py`, `regras_gestao.py` e `esquemas.py`, em 4 arquivos JS (cada um com sua tabela de rótulos), no README e em vários testes.
5. **O modelo muda de "agendamento com data e hora futuras" para "fila por ordem de chegada".** `_exigir_futuro`, remarcação e `data/horario` deixam de fazer sentido (ver Parte 3, D1).
6. **O veículo vem do perfil atual.** Trocar a placa no perfil "reescreve" os atendimentos antigos. A v2 exige copiar nome, placa e modelo para dentro do atendimento.
7. **Dinheiro em `REAL`.** Somas de faturamento com float acumulam erro. Na v2 o valor deve ser guardado em centavos (`INTEGER`).
8. **Dois formatos de tempo.** `criado_em` está em ISO UTC e `data/horario` é texto local. As consultas por dia (faturamento) precisam converter o dia local em um intervalo UTC, sempre no mesmo formato ISO, para a comparação de texto funcionar.
9. **Rotas síncronas com um driver HTTP síncrono e sem timeout.** O SSE precisa de código assíncrono. Uma conexão SSE não pode ficar segurando conexão de banco nem thread. Se o Turso travar, ele prende threads do pool (40 por padrão).
10. **Só 1 processo.** Um hub de eventos em memória só funciona com 1 worker do Uvicorn, que é o que roda hoje. Isso precisa ficar documentado e travado no `render.yaml`.
11. **Front com 3 paletas e fontes que não carregam.** `style.css` usa `#0b6fb8`, `client.css` usa `#1978ba` e `auth.css` usa `#1676d2`. `Manrope` e `DM Sans` são declaradas mas nunca carregadas, então a tela cai para Segoe UI ou Arial.
12. **Contraste abaixo do WCAG AA (medido):** texto `--muted #748396` sobre branco dá 3,87:1, `#738394` sobre `#f6f8fa` dá 3,65:1, `--cor-ok #1f9d55` dá 3,49:1 e `--cor-alerta #d98a00` dá 2,77:1 (o mínimo para texto normal é 4,5:1). Branco sobre os azuis primários passa (4,6 a 5,3).
13. **`config.js` com a porta 5500.** Com login por cookie, `localhost:5500` → `127.0.0.1:8000` conta como outro site, e o cookie `SameSite` não vai. O modo 5500 tem que sair (o README já diz que o Live Server não funciona).
14. **Funções "privadas" usadas por outros módulos** (`regras._exigir_futuro` e `regras._para_agendamento` são chamadas em `regras_gestao.py` e `rotas_api.py`).
15. **Testes presos às telas antigas:** `tests/test_frontend.py` testa `/agenda`, `/gestao` e `/auth`, e roda `auth-navigation.js` no Node. Vão ser reescritos.
16. **Deploy e Git:** o Render publica a branch `Principal!`, mas o repositório também tem uma `main` (e o Git local a vê como principal). `TIMEZONE=America/Recife`, mas o requisito pede `America/Sao_Paulo`. O `.env` local ainda tem `GESTAO_CHAVE`, de uma função já removida. `lavaajato.db` é versionado e cada migração local vai gerar diff binário.
17. **O README está desatualizado:** diz que `gestao.html` e `pedidos.html` usam localStorage, mas eles já leem a API.
18. **Deploy com SSE aberto:** sem `--timeout-graceful-shutdown`, o Uvicorn espera as conexões abertas fecharem antes de reiniciar.
19. **Render free "dorme" após 15 min.** As conexões SSE caem quando o serviço dorme ou faz deploy. O cliente precisa reconectar sozinho e buscar o estado de novo.

---

## Parte 2: plano de implementação

### 2.0 Decisões de arquitetura transversais

| Tema | Proposta | Por quê |
|---|---|---|
| Prefixo da API | Tudo em `/api/...`. Páginas: `/login`, `/cliente`, `/operador`, `/admin` | Resolve a colisão do item 1.6.2 e deixa o mount do front simples |
| Sessão | Cookie `HttpOnly`, `SameSite=Lax`, `Secure` em produção, com token opaco aleatório (`secrets.token_urlsafe`). O **hash** do token fica na tabela `sessoes` | O `EventSource` **não envia o header `Authorization`**, mas envia cookie da mesma origem. Sessão no banco permite cortar o acesso na hora ao desativar um operador |
| Hash de senha | `hashlib.scrypt` da stdlib (salt de 16 bytes, n=2^14, r=8, p=1, formato `scrypt$n$r$p$salt$hash`), comparado com `hmac.compare_digest` | Nenhuma dependência nova. Ver a alternativa argon2 na Parte 3 |
| CSRF | `SameSite=Lax`, mais exigir `Content-Type: application/json` nas escritas, mais CORS vazio em produção | Front e API ficam na mesma origem |
| Autorização | Dependências do FastAPI: `usuario_logado` (401) e `exigir_papel("admin")` ou `exigir_papel("operador", "admin")` (403) | Uma linha por rota e fácil de testar |
| Migrações | Tabela `schema_migracoes(versao, aplicada_em)` e lista ordenada de passos SQL em `src/compartilhado/migracoes.py`, rodada no `lifespan` | Funciona igual no SQLite e no Turso. Os testes passam a usar o mesmo código |
| Fuso | `TIMEZONE=America/Sao_Paulo`. Tudo é gravado em ISO UTC e formatado só na saída: no servidor para o bot, no front com `Intl.DateTimeFormat(..., {timeZone})` | Requisito 7 |
| Dinheiro | Colunas `*_centavos INTEGER` | Somas exatas |
| Tempo real | Hub em memória (`asyncio`), publicado depois de cada escrita, e `GET /api/eventos` em SSE com ping a cada 20 s | 1 processo no Render (item 1.6.10) |
| Lógica pura | `calcular_ordem_da_fila` e `calcular_previsao` em `src/agenda_fila/fila.py`, sem banco e sem relógio (o "agora" vem por parâmetro) | Testáveis com tabelas de casos |
| Organização | Reaproveitar as pastas de módulo que já existem (ver 2.9) | Respeita a divisão do time |

### 2.1 Modelo de dados novo (todas as migrações)

```sql
-- v1: controle de migração
CREATE TABLE schema_migracoes (versao INTEGER PRIMARY KEY, aplicada_em TEXT NOT NULL);

-- v2: usuários e sessões
CREATE TABLE usuarios (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nome TEXT NOT NULL,
  email TEXT NOT NULL,                 -- guardado em minúsculas
  telefone TEXT,
  senha_hash TEXT NOT NULL,
  papel TEXT NOT NULL CHECK (papel IN ('cliente','operador','admin')),
  ativo INTEGER NOT NULL DEFAULT 1,
  criado_em TEXT NOT NULL, atualizado_em TEXT NOT NULL
);
CREATE UNIQUE INDEX idx_usuarios_email ON usuarios(email);

CREATE TABLE sessoes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
  token_hash TEXT NOT NULL UNIQUE,     -- sha256 do token; o token só existe no cookie
  criada_em TEXT NOT NULL, expira_em TEXT NOT NULL
);

-- v3: tipos de lavagem (aproveita a tabela servicos)
ALTER TABLE servicos ADD COLUMN preco_centavos INTEGER;   -- preenchido a partir de preco
-- duracao_min já existe e vira "tempo em minutos" do requisito 5

-- v4: atendimentos (substituem agendamentos)
CREATE TABLE atendimentos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  usuario_id INTEGER REFERENCES usuarios(id),   -- NULL = cliente de balcão sem conta
  origem TEXT NOT NULL CHECK (origem IN ('app','balcao')),
  criado_por_id INTEGER NOT NULL REFERENCES usuarios(id),
  nome_cliente TEXT NOT NULL,
  placa TEXT NOT NULL,                  -- normalizada: ABC1D23 / ABC1234, sem hífen
  modelo TEXT NOT NULL,
  servico_id INTEGER NOT NULL REFERENCES servicos(id),
  servico_nome TEXT NOT NULL,           -- cópia do momento
  preco_centavos INTEGER NOT NULL,      -- cópia do momento
  duracao_min INTEGER NOT NULL,         -- cópia do momento
  cliente_novo INTEGER NOT NULL CHECK (cliente_novo IN (0,1)),  -- cópia do momento da entrada
  status TEXT NOT NULL CHECK (status IN ('aguardando','em_lavagem','concluido','entregue','cancelado')),
  chegada_em TEXT NOT NULL,             -- obrigatória
  iniciado_em TEXT, concluido_em TEXT, entregue_em TEXT, cancelado_em TEXT,
  forma_pagamento TEXT CHECK (forma_pagamento IN ('pix','dinheiro','debito','credito')),
  atualizado_em TEXT NOT NULL,
  CHECK (status <> 'entregue' OR (entregue_em IS NOT NULL AND forma_pagamento IS NOT NULL))
);
CREATE INDEX idx_atend_status_chegada ON atendimentos(status, chegada_em);
CREATE INDEX idx_atend_entregue ON atendimentos(entregue_em);
CREATE INDEX idx_atend_placa ON atendimentos(placa);
CREATE INDEX idx_atend_iniciado ON atendimentos(iniciado_em);
-- no máximo 1 atendimento ativo por placa e por conta (protege contra corrida)
CREATE UNIQUE INDEX idx_atend_placa_ativa ON atendimentos(placa)
  WHERE status IN ('aguardando','em_lavagem','concluido');
CREATE UNIQUE INDEX idx_atend_usuario_ativo ON atendimentos(usuario_id)
  WHERE usuario_id IS NOT NULL AND status IN ('aguardando','em_lavagem','concluido');

-- histórico de cada mudança (quem e quando)
CREATE TABLE atendimento_eventos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  atendimento_id INTEGER NOT NULL REFERENCES atendimentos(id),
  status_de TEXT, status_para TEXT NOT NULL,
  em TEXT NOT NULL,
  usuario_id INTEGER REFERENCES usuarios(id)
);

-- v5: configurações (chave/valor)
CREATE TABLE configuracoes (chave TEXT PRIMARY KEY, valor TEXT NOT NULL, atualizado_em TEXT NOT NULL);
-- linhas iniciais: prioridade_n=2, vagas=(vazio), previsao_ativa=0

-- v6: chatbot
CREATE TABLE mensagens_bot (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  atendimento_id INTEGER NOT NULL REFERENCES atendimentos(id),
  usuario_id INTEGER REFERENCES usuarios(id),   -- NULL no balcão
  tipo TEXT NOT NULL CHECK (tipo IN ('entrou_fila','iniciou_lavagem','concluiu_lavagem','entrega')),
  texto TEXT NOT NULL,                  -- já montado (o histórico não muda se o modelo mudar)
  criado_em TEXT NOT NULL
);
CREATE INDEX idx_msg_usuario ON mensagens_bot(usuario_id, criado_em);
```

O destino de `clientes` e `agendamentos` depende da decisão D3 (Parte 3).

### 2.2 Funcionalidade 1: perfis de acesso

**Arquivos**

| Ação | Arquivo |
|---|---|
| criar | `src/compartilhado/migracoes.py` (executor e lista de passos) |
| alterar | `src/agenda_fila/banco.py` (passa a chamar as migrações), `src/main.py` (routers novos, `TABELAS_OBRIGATORIAS`) |
| criar | `src/compartilhado/seguranca.py`: `gerar_hash_senha`, `verificar_senha`, `novo_token`, `hash_token` |
| criar | `src/compartilhado/autenticacao/`: `repositorio.py`, `regras.py`, `esquemas.py`, `dependencias.py` (`usuario_logado`, `exigir_papel`), `rotas.py` |
| alterar | `src/compartilhado/config.py`: `SESSAO_HORAS` (padrão 12), `COOKIE_SEGURO` (true no Render), `ADMIN_EMAIL` e `ADMIN_SENHA` (bootstrap) |
| alterar | `render.yaml`: `ADMIN_EMAIL`/`ADMIN_SENHA` com `sync: false` e `TIMEZONE` |
| criar | `tests/autenticacao/` com cadastro, login, logout, 401, 403, usuário desativado, senha errada, e-mail repetido e cookie |

**Rotas**

| Método | Caminho | Quem | O que faz |
|---|---|---|---|
| POST | `/api/auth/cadastro` | público | Cria uma conta **com papel cliente sempre** (o campo `papel` no corpo é ignorado ou recusado), abre a sessão e responde 201 |
| POST | `/api/auth/login` | público | Confere a senha, grava o cookie e devolve `{papel, destino}` (`/cliente`, `/operador` ou `/admin`). Mensagem genérica no erro |
| POST | `/api/auth/logout` | logado | Apaga a sessão e o cookie |
| GET | `/api/auth/eu` | logado | `{id, nome, email, papel}` |

**Regras**: senha com no mínimo 8 caracteres, uma letra e um número (a regra que o front já usa). O e-mail é normalizado. Usuário com `ativo = 0` recebe 401 e perde as sessões. O primeiro admin é criado na subida, a partir de `ADMIN_EMAIL` e `ADMIN_SENHA`, **só se ainda não houver nenhum admin** (o Render free não tem shell). Um limite simples de tentativas de login (em memória, por e-mail e IP) evita força bruta.

**Páginas protegidas no servidor**: `GET /cliente`, `/operador` e `/admin` passam por uma checagem antes do mount estático. Sem sessão, 302 para `/login`. Com papel errado, 302 para a página do próprio papel. O usuário nunca vê a tela piscar, e a API continua sendo a barreira de verdade.

**Riscos**: esquecer de proteger uma rota (mitigação: um teste que percorre `app.routes` e confere que toda rota `/api/*`, menos as públicas declaradas, tem dependência de autenticação), cookie `Secure` atrapalhando o teste local em http (resolvido com `COOKIE_SEGURO`) e a perda das contas de demonstração do navegador (é esperado).

### 2.3 Funcionalidade 3: fluxo do atendimento e balcão

**Transições** (tabela única em `src/status_servico/transicoes.py`):

```
aguardando ──iniciar──▶ em_lavagem ──concluir──▶ concluido ──entregar(pagamento)──▶ entregue
     │                      │                        │
     └────────cancelar──────┴──────(ver D7)──────────┘──▶ cancelado
```

Cada mudança, numa única transação: `UPDATE ... WHERE id=? AND status=?` (o mesmo padrão do `atualizar_status_se`, que protege contra dois operadores clicando juntos), preenche a coluna `*_em`, insere em `atendimento_eventos`, grava a mensagem do bot quando houver e **depois do commit** publica no hub SSE.

**Arquivos**

| Ação | Arquivo |
|---|---|
| criar | `src/status_servico/transicoes.py` (tabela de transições, pura) |
| criar | `src/agenda_fila/atendimentos/` (ou reescrever o módulo): `esquemas.py`, `repositorio.py`, `regras.py`, `rotas_cliente.py`, `rotas_operador.py` |
| criar | `src/clientes_veiculos/placa.py`: normalização e validação (`^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$`) |
| criar | `src/pedidos_pagamentos/formas.py`: enum `pix`, `dinheiro`, `debito`, `credito` e rótulos |
| remover | `rotas.py`, `rotas_gestao.py`, `rotas_api.py`, `regras.py`, `regras_gestao.py` e as partes antigas de `esquemas.py` e `repositorio.py` (ver D3/D4) |
| criar | testes de transições válidas e inválidas (409), corrida, cancelamento e entrega sem forma de pagamento (422) |

**Rotas**

| Método | Caminho | Quem | O que faz |
|---|---|---|---|
| GET | `/api/servicos` | logado | Tipos de lavagem ativos `{id, nome, preco_centavos, duracao_min}` |
| GET | `/api/cliente/atendimento` | cliente | O atendimento ativo da conta (ou `null`), com posição e previsão |
| POST | `/api/cliente/fila` | cliente | Entra na fila `{servico_id, placa, modelo}`. O nome vem da conta. 409 se já houver um ativo |
| POST | `/api/cliente/atendimento/cancelar` | cliente | Só em `aguardando` e só o próprio |
| GET | `/api/cliente/historico` | cliente | Últimos atendimentos (opcional, ver D12) |
| GET | `/api/operador/painel` | operador, admin | `{fila: [...ordenada], em_lavagem: [...], prontos: [...]}` |
| POST | `/api/operador/atendimentos` | operador, admin | Balcão `{nome, placa, modelo, servico_id}`, 201 |
| POST | `/api/operador/fila/iniciar-proximo` | operador, admin | Pega o 1º de `calcular_ordem_da_fila` e inicia. 409 se a fila estiver vazia ou as vagas cheias (D8) |
| POST | `/api/operador/atendimentos/{id}/concluir` | operador, admin | `em_lavagem` → `concluido` |
| POST | `/api/operador/atendimentos/{id}/entregar` | operador, admin | `{forma_pagamento}` obrigatório, `concluido` → `entregue` |
| POST | `/api/operador/atendimentos/{id}/cancelar` | operador, admin | Conforme D7 |

**Riscos**: a definição de "chegada" num pedido feito pelo app (D2) e um cliente com conta usando a placa de um atendimento de balcão ainda ativo (o índice único devolve 409 com uma mensagem clara).

### 2.4 Funcionalidade 4: fila com prioridade

**Função pura** em `src/agenda_fila/fila.py`:

```python
@dataclass(frozen=True)
class ItemFila:
    id: int
    chegada_em: datetime
    cliente_novo: bool

def calcular_ordem_da_fila(
    aguardando: Sequence[ItemFila],
    ultimos_iniciados_novos: Sequence[bool],  # os N mais recentes, do mais novo para o mais antigo
    n: int,
) -> list[ItemFila]:
    novos   = sorted([i for i in aguardando if i.cliente_novo],   key=lambda i: (i.chegada_em, i.id))
    antigos = sorted([i for i in aguardando if not i.cliente_novo], key=lambda i: (i.chegada_em, i.id))
    # sequência atual: quantos dos últimos iniciados seguidos foram de clientes novos
    sequencia = 0
    for foi_novo in ultimos_iniciados_novos:
        if not foi_novo:
            break
        sequencia += 1
    ordem = []
    while novos or antigos:
        if novos and (sequencia < n or not antigos):
            ordem.append(novos.pop(0)); sequencia += 1
        else:
            ordem.append(antigos.pop(0)); sequencia = 0
    return ordem
```

- A função **simula** as próximas escolhas. Assim a posição mostrada a cada cliente é coerente com o que vai acontecer.
- O desempate pelo `id` deixa a ordem determinística quando duas chegadas têm o mesmo segundo.
- `cliente_novo` é **gravado na entrada da fila** (é uma cópia). Isso deixa o histórico reproduzível: a classificação de um atendimento antigo não muda depois que ele é concluído.
- Regra de "novo": conta sem nenhum atendimento com `concluido_em` preenchido. No balcão (`usuario_id` nulo): placa sem nenhum atendimento concluído. Ver D5 e D6.
- `ultimos_iniciados_novos` vem de `SELECT cliente_novo FROM atendimentos WHERE iniciado_em IS NOT NULL [AND dia de hoje, ver D6] ORDER BY iniciado_em DESC LIMIT N`.
- `n` vem de `configuracoes.prioridade_n`, de 1 a 10, padrão 2.

**Testes** (`tests/agenda_fila/test_fila.py`, em tabela): só antigos (FIFO), só novos (FIFO), 2 novos seguidos com N=2 dão a vez a um antigo, N=1 alterna, nenhum antigo esperando (novos continuam), sequência herdada do histórico, empate de horário e lista vazia.

**Riscos**: entender "novo" de outra forma (D5), escopo da sequência (D6) e o operador querer escolher fora de ordem (D9).

### 2.5 Funcionalidade 5: tempo previsto

**Função pura** `calcular_previsao(ordem, em_lavagem, agora, vagas) -> dict[id, datetime]`:

```
restante_em_lavagem = Σ max(0, duracao_i − (agora − iniciado_em_i))
para o item na posição k (0 = primeiro):
    frente = Σ duracao dos itens 0..k−1 da ordem
    espera = (restante_em_lavagem + frente) / vagas
    previsto_pronto = agora + espera + duracao_do_proprio
```

Arredondada para cima em blocos de 5 min. O cliente vê "Pronto por volta de 14:35". Em `em_lavagem`, a previsão é `iniciado_em + duracao`.

**Configuração**: `PUT /api/admin/configuracoes` aceita `previsao_ativa=true` **só se** `vagas ≥ 1` e todos os tipos ativos tiverem `duracao_min > 0`. Se não, responde 422 com a lista do que falta. Se o admin apagar as vagas depois, o interruptor desliga sozinho. A tela mostra o interruptor desabilitado, com o motivo ao lado.

**Arquivos**: `src/agenda_fila/fila.py` (a função), `src/servicos_precos/` (edição de tempo e preço), `src/compartilhado/configuracoes.py` (ler e gravar com validação), testes.

**Riscos**: a fórmula é uma aproximação (pedida assim). Com vaga livre e ninguém à frente, ela ainda soma `restante/vagas`, então a previsão pode sair alguns minutos maior. Documentar isso, não "consertar" sem combinar.

### 2.6 Funcionalidades 6 e 7: tempo real (SSE), chatbot e mensagem de entrega

**SSE**

| Ação | Arquivo |
|---|---|
| criar | `src/compartilhado/tempo_real.py`: `Hub` com um `asyncio.Queue` por conexão. `publicar()` é chamável de rota síncrona via `loop.call_soon_threadsafe`, com o loop guardado no `lifespan` |
| criar | `src/compartilhado/rotas_eventos.py`: `GET /api/eventos` (logado, qualquer papel) |
| alterar | `render.yaml`: start com `--workers 1 --timeout-graceful-shutdown 5` |

Desenho:
- A rota é `async`. Ela abre, lê o estado inicial em `anyio.to_thread.run_sync` (sem segurar conexão de banco) e envia um `event: estado`. Depois espera a fila de eventos com `asyncio.wait_for(..., 20)` e, quando estoura o tempo, manda `: ping` (comentário SSE), que mantém o proxy do Render e o navegador vivos.
- A cada escrita, o hub recebe **um** aviso ("a fila mudou"). O estado da fila é recalculado **uma vez** e cada conexão recebe a sua visão: o cliente vê só a própria posição e previsão (sem dados de outros clientes) e o operador ou admin vê a fila inteira. Mensagens do bot vão só para o `usuario_id` dono, como `event: mensagem`.
- Headers: `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`. Sem GZip.
- Primeiro verificar se o FastAPI 0.165 traz `fastapi.sse.EventSourceResponse`. Se não trouxer, usar `StreamingResponse`. Nenhuma dependência nova.
- `retry: 3000` e, ao reconectar, o front recebe o `estado` completo de novo. Não é preciso `Last-Event-ID`, porque o histórico do chat vem do banco.
- A rota detecta a desconexão (`request.is_disconnected()`) e tira a fila do hub.

**Chatbot**

| Ação | Arquivo |
|---|---|
| criar | `config/mensagens-bot.json`: `{"entrou_fila": "...", "iniciou_lavagem": "...", "concluiu_lavagem": "..."}` (textos seus) |
| criar | `config/mensagem-entrega.txt`: texto livre seu |
| criar | `src/compartilhado/bot.py`: carrega e valida os arquivos **na subida** (falha logo se faltar uma chave ou se aparecer uma variável desconhecida), `montar(tipo, atendimento)` e `registrar_e_enviar()` |
| criar | rota `GET /api/cliente/mensagens` (cliente): histórico do próprio usuário |

Variáveis:
- Mensagens fixas: `{nome}`, `{placa}`, `{modelo}`, `{tipo_lavagem}` e, se a previsão estiver ligada, `{previsao}` (ver D11).
- Entrega: **somente** `{nome} {modelo} {placa} {tipo_lavagem} {data_entrada} {data_saida}`.

Substituição por regex, só nas chaves permitidas (**não** usar `str.format`, que quebra com `{` solto no texto). As quebras de linha são preservadas. Datas no formato `DD/MM/AAAA - HH:MM` no fuso `America/Sao_Paulo` (`strftime("%d/%m/%Y - %H:%M")`), com `data_entrada = chegada_em` e `data_saida = entregue_em`.

O que **nunca** entra na mensagem de entrega: o dicionário passado ao montador **contém só as 6 variáveis**, então não existe nem a possibilidade de inserir valor, forma de pagamento, número do atendimento ou permanência. Um teste confere isso. O texto livre do modelo é responsabilidade de quem escreve (se você digitar o nome da empresa no `.txt`, ele vai aparecer).

Front: as mensagens entram com `textContent` (o nome vem do usuário, então isso evita XSS) e `white-space: pre-line`.

Momentos: entrou na fila → `entrou_fila`. "Iniciar" → `iniciou_lavagem`. "Concluir" → `concluiu_lavagem`, com aviso imediato via SSE (mais vibração ou som curto no celular, se você aprovar, ver D13). "Entregar" → `entrega`.

**Riscos**: o hub em memória perde eventos no reinício (sem problema, porque a reconexão manda o estado de novo), cliente de balcão sem conta não vê o chat (D10), arquivos de config com encoding errado (forçar UTF-8 na leitura) e o Render free dormindo derruba as conexões (o `EventSource` reconecta; não dá para confiar no SSE para manter o serviço acordado).

### 2.7 Funcionalidade 8: painel do admin

| Método | Caminho | Quem | O que faz |
|---|---|---|---|
| GET | `/api/admin/painel?de=AAAA-MM-DD&ate=AAAA-MM-DD` | admin | Sem filtro, mostra hoje. `{faturamento_centavos, quantidade, ticket_medio_centavos, por_tipo: [{tipo, quantidade, total}], por_forma: [{forma, quantidade, total}]}`, considerando só `status='entregue'` e `entregue_em` dentro do intervalo |
| GET | `/api/admin/configuracoes` | admin | `{prioridade_n, vagas, previsao_ativa, pendencias: [...]}` |
| PUT | `/api/admin/configuracoes` | admin | Valida e grava |
| GET | `/api/admin/servicos` | admin | Todos, inclusive os inativos |
| PUT | `/api/admin/servicos/{id}` | admin | `{duracao_min, preco_centavos?, ativo?}` (D14) |
| GET | `/api/admin/usuarios?papel=operador` | admin | Lista |
| POST | `/api/admin/usuarios` | admin | `{nome, email, senha_provisoria, papel: operador\|admin}` |
| POST | `/api/admin/usuarios/{id}/desativar` e `/ativar` | admin | Desativar apaga as sessões. O admin não pode desativar a si mesmo nem o último admin |

Faturamento: os dias locais `de` e `ate` são convertidos em um intervalo UTC `[de 00:00 local, ate+1 00:00 local)` em Python, e o SQL compara as strings ISO. Ticket médio = faturamento ÷ quantidade (0 se não houver atendimentos). Os números financeiros **só existem** em `/api/admin/*`.

**Arquivos**: `src/avaliacoes_relatorios/` (`repositorio.py`, `regras.py`, `rotas.py`) e testes (dia sem venda, virada de dia no fuso, entregas canceladas fora da conta e 403 para operador).

### 2.8 Funcionalidade 2: as 4 telas

**Estrutura nova do front**

```
frontend/
├── login.html  cliente.html  operador.html  admin.html   (index.html → /login)
├── fonts/                   # Manrope e DM Sans em woff2 (self-host, D15)
├── css/
│   ├── tokens.css           # paleta única (navy #102a43 + azul da marca), espaçamento, raio, tipografia
│   ├── base.css             # reset, tipografia, foco visível, prefers-reduced-motion
│   └── componentes.css      # botão (min 44×44), campo, cartão, aviso, selo de status, abas, folha inferior, chat
└── js/
    ├── core/api.js          # fetch same-origin; 401 → /login; 403 → aviso; erro padrão {erro:{mensagem}}
    ├── core/tempo-real.js   # EventSource + indicador "ao vivo / reconectando"
    ├── core/formatos.js     # data/hora no fuso de SP, moeda, placa
    ├── core/ui.js           # aviso (aria-live), botão ocupado, estados carregando/vazio/erro
    └── paginas/login.js  cliente.js  operador.js  admin.js
```

Saem: `auth.html`, `gestao.html`, `agenda.html`, `pedidos.html`, `servicos.html`, `clientes.html`, `produtos.html`, `status.html`, `cancelamentos.html`, `avaliacoes.html`, `relatorios.html`, `css/style.css`, `client.css`, `customer-area.css`, `auth.css` (o que valer a pena vai para os tokens) e todo o `js/features/*`, `storage.js`, `validation.js` e `config.js`.

**Conteúdo de cada tela (uma ação principal por tela)**

| Tela | Ação principal | Conteúdo |
|---|---|---|
| `/login` | **Entrar** | Abas Entrar / Criar conta. Cadastro: nome, e-mail, celular, senha. Mostrar senha. Erro em uma linha, perto do botão |
| `/cliente` sem atendimento | **Entrar na fila** | Tipos de lavagem em cartões grandes (nome, preço, tempo), placa e modelo preenchidos com o último usado |
| `/cliente` com atendimento | (acompanhar) | Cartão de status com etapas (Aguardando → Em lavagem → Pronto → Entregue), "Você é o 3º da fila", "Pronto por volta de 14:35", chat do bot embaixo, "Cancelar" secundário (só aguardando, com confirmação) e indicador "ao vivo" |
| `/operador` | **Iniciar próximo** | Abas Fila / Em lavagem / Prontos com contadores. O próximo da fila em destaque, com selo "Novo" ou "Retorno". "Concluir" em cada item em lavagem. "Entregar" abre uma folha com 4 botões grandes (PIX, Dinheiro, Débito, Crédito), mais o valor a cobrar (D16) e Confirmar. "+ Cliente no balcão" abre um diálogo curto |
| `/admin` | depende da aba | Abas **Painel** (filtro Hoje/Ontem/Período, 3 cartões grandes, listas por tipo e por forma com barras em CSS), **Configurações** (N, vagas, tempo de cada tipo, interruptor com o motivo quando bloqueado) e **Usuários** (lista, criar e desativar). Link "Abrir operação" para `/operador` (D17) |

**Regras de UX em todas as telas**: mobile-first (desenho base em 360 px), área de toque de pelo menos 44×44 px, foco visível, `aria-live` nos avisos, botão desabilitado com "Salvando…" durante o envio, estados de carregando (esqueleto), vazio (texto e ação) e erro (texto e "Tentar de novo"), textos curtos ("Você está na fila", "Lavando seu carro", "Pronto para retirar"), contraste AA (corrigir os tokens do item 1.6.12: `muted` vai para cerca de `#5b6b7d`, verde e laranja de texto ficam mais escuros, e laranja não é usado em texto) e `prefers-reduced-motion`.

**Uso das skills e MCPs de design**

| Ferramenta | Onde entra |
|---|---|
| **UI/UX Pro Max** (`ui-ux-pro-max`, `design-system`) | Antes de codar: consolidar os tokens a partir das 3 paletas atuais, escala tipográfica e de espaçamento, e as regras de UX (toque, feedback, estados) |
| **Impeccable** | Para cada tela: critique e polish depois da 1ª versão. No fim, o `impeccable-documenter` gera o `DESIGN.md` a partir do que foi entregue |
| **Magic (21st.dev)** | Só como **inspiração e referência** para componentes específicos (etapas de status, bolha de chat, folha inferior, interruptor). A saída dele é React e precisa ser **traduzida** para HTML e CSS nativos |
| **shadcn** | Referência de anatomia e acessibilidade dos componentes (Tabs, Dialog, Sheet, Switch, Toast) e dos nomes de tokens. **Não** instalar React nem Tailwind (ver D18) |
| **chrome-devtools** | Verificar cada tela em 360, 390, 768 e 1280 px, auditoria Lighthouse de acessibilidade (meta ≥ 95), conferir no Network que o `/api/eventos` está em stream com ping, console sem erros, medir as áreas de toque e testar com a rede lenta (estados de carregando e de reconexão) |
| `web-design-guidelines` | Revisão final de acessibilidade e boas práticas |

**Riscos**: componentes copiados do Magic ou do shadcn trazerem dependências (proibido: o front continua sem build), `<dialog>` no iOS antigo (testar) e o SSE em aba de fundo no celular (o navegador pausa, então ao voltar `visibilitychange` força a reconexão).

### 2.9 Onde cada coisa mora no `src/`

| Pasta existente | Conteúdo na v2 |
|---|---|
| `compartilhado/` | config, erros, estáticos, migracoes, seguranca, autenticacao/, tempo_real, bot, configuracoes |
| `agenda_fila/` | conexao, banco, `fila.py` (ordem e previsão), atendimentos (rotas do cliente e do operador) |
| `status_servico/` | transições e histórico de eventos |
| `clientes_veiculos/` | placa e regra de "cliente novo" |
| `servicos_precos/` | tipos de lavagem (tempo e preço) |
| `pedidos_pagamentos/` | formas de pagamento e a entrega |
| `avaliacoes_relatorios/` | painel financeiro |
| `produtos_estoque/`, `cancelamentos/` | sem mudança (fora do escopo) |

### 2.10 Ordem sugerida

Cada etapa é um PR para a `develop`, com testes e CI verde.

1. **Decisões da Parte 3** fechadas e ajuste do `TIMEZONE`.
2. **Migrações** e testes montando o banco pelo mesmo código (sai a cópia do DDL no `conftest`).
3. **Autenticação e papéis**: usuários, sessões, hash, dependências, bootstrap do admin e o teste "toda rota protegida".
4. **Atendimentos e transições**, com balcão, cópias dos dados e eventos.
5. **`calcular_ordem_da_fila`** com os testes em tabela, ligada ao "iniciar próximo".
6. **Configurações e previsão**, com a função pura e o interruptor validado.
7. **Bot**: arquivos de config, montador, tabela, os 4 momentos e os testes de "só as 6 variáveis" e de formato de data.
8. **SSE**: hub, `/api/eventos`, ping e as visões por papel.
9. **Painel do admin**: agregados com fuso e testes.
10. **Front**: tokens e base → `/login` → `/operador` (o mais usado no balcão) → `/cliente` → `/admin`, com a verificação no chrome-devtools a cada tela.
11. **Limpeza**: remover as rotas, páginas e JS antigos, `backend/` (D19), o `index.html` da raiz e o modo 5500. Atualizar README, `render.yaml` e CI.
12. **Deploy**: backup do Turso (`turso db shell <banco> .dump > backup.sql`), variáveis novas no painel do Render, merge na `Principal!` e um teste do fluxo completo em produção.

As etapas 2 e 3 bloqueiam todo o resto. A 5 e a 6 podem ser feitas em paralelo à 4 (são funções puras). O front pode começar os tokens e o `/login` assim que a etapa 3 estiver pronta.

---

## Parte 3: dúvidas e conflitos para decidir antes de começar

Em ordem de impacto. Cada item traz uma recomendação para você aceitar ou trocar.

| # | Dúvida ou conflito | Recomendação |
|---|---|---|
| **D1** | **Agendamento ou fila?** Hoje o cliente marca uma data e hora futuras. Os requisitos falam em fila por "horário do pedido". O agendamento com data continua existindo? | Acabar com o agendamento com data. O cliente "entra na fila agora", e a remarcação deixa de existir |
| **D2** | **O que é a "chegada do carro" num pedido feito pelo app?** O cliente pode entrar na fila de casa. A `chegada_em` é o momento do pedido ou o momento em que o carro chega (confirmado pelo operador)? | Usar o momento do pedido como `chegada_em` (é o que ordena a fila) e não criar o passo "confirmar chegada". Se você quer exigir a presença do carro, isso vira um status a mais e muda a fila |
| **D3** | **Dados atuais** (`clientes`, `agendamentos`, os 4 registros locais e o que houver no Turso de produção). Migrar ou começar do zero? | Começar do zero: as contas atuais são UUIDs de navegador, sem e-mail nem senha, e não dá para migrá-las. Manter as tabelas antigas intocadas (sem uso) por um tempo e apagar depois, com backup |
| **D4** | **A API REST aberta `/api/agendamentos` (com DELETE) e o `/api`** aparecem no README e na demonstração pública. Eles são exigidos pela disciplina ou avaliação? | Remover o CRUD aberto. Manter `/docs` e o índice `/api` (só leitura). Se a disciplina exigir um CRUD REST, ele volta protegido para admin |
| **D5** | **Quando um atendimento conta como "atendido"** para a regra de cliente novo: ao chegar em `concluido` ou só em `entregue`? E uma conta cuja **placa** já foi atendida no balcão também é "antiga"? | Contar a partir de `concluido_em` preenchido. Para conta, olhar só o histórico da conta (como está escrito), sem misturar com a placa |
| **D6** | **A sequência dos "últimos N iniciados"** considera só o dia de hoje ou todo o histórico? | Só o dia de hoje (no fuso de SP). Cada dia começa sem "dívida" com os clientes antigos |
| **D7** | **Quem cancela e até quando?** O cliente pelo app só em `aguardando`? O operador pode cancelar em `em_lavagem` ou `concluido`? | Cliente: só em `aguardando`. Operador: em `aguardando` e `em_lavagem`. Em `concluido`, não (o carro está pronto e precisa ser entregue) |
| **D8** | **As vagas limitam o "Iniciar"?** Se `vagas = 2` e já houver 2 em lavagem, o sistema bloqueia o 3º? Isso vale com a previsão desligada? | Bloquear sempre que `vagas` estiver preenchida, com previsão ligada ou desligada |
| **D9** | **O operador pode iniciar alguém fora da ordem** (por exemplo, o 1º da fila ainda não chegou)? | Na 1ª versão, só "Iniciar próximo". Se precisar pular alguém, isso entra depois, com o motivo registrado |
| **D10** | **Cliente de balcão sem conta** não tem tela, então as mensagens do bot dele ficam gravadas mas ninguém vê. Isso basta? | Sim: gravar e não mostrar. Um link público de acompanhamento por placa pode vir depois (precisa de cuidado com privacidade) |
| **D11** | **Variáveis das mensagens fixas** (`mensagens-bot.json`): só `{nome}` e `{placa}`, ou também `{modelo}`, `{tipo_lavagem}` e `{previsao}` (horário)? | Liberar `{nome} {placa} {modelo} {tipo_lavagem}` e, se a previsão estiver ligada, `{previsao}` (vazia quando desligada) |
| **D12** | **A tela do cliente mostra um histórico** dos atendimentos anteriores? | Não na 1ª versão (uma ação principal por tela). Só o atendimento atual e o chat |
| **D13** | **Aviso de "pronto" além do chat**: vibração, som curto ou título da aba piscando? (A notificação do sistema exige permissão e não funciona bem com a aba fechada) | Vibração (se houver) e título da aba. Sem som e sem notificação push na 1ª versão |
| **D14** | **Quem gerencia os tipos de lavagem e os preços?** As abas pedidas são Configurações e Usuários, e não há aba de tipos. O admin pode criar tipos e mudar preços, ou só o tempo? | Na aba Configurações, o admin edita o tempo, o preço e ativo/inativo dos tipos existentes, e pode criar um tipo novo. O preço novo não muda atendimentos já criados |
| **D15** | **Fontes**: carregar Manrope e DM Sans (que são declaradas mas não carregam) ou assumir a fonte do sistema? | Self-host das duas em woff2 (sem chamada externa). Se quiser a tela mais leve, usar a fonte do sistema e tirar as declarações |
| **D16** | **O operador vê o preço?** "Finanças são exclusivas do admin", mas na entrega alguém precisa saber quanto cobrar | O operador vê o valor **daquele atendimento** na tela de entrega. Totais e relatórios ficam só com o admin |
| **D17** | **O admin também opera a fila** (acessa `/operador` e as rotas de operador)? | Sim: admin ⊇ operador. O admin cai em `/admin` e tem o link "Abrir operação" |
| **D18** | **shadcn e Magic geram React + Tailwind**, mas o projeto é HTML/CSS/JS nativo sem build. Mudar a stack do front? | Não mudar: usá-los só como referência e traduzir para CSS nativo. Mudar para React + build mexe no Render, no CI e na equipe |
| **D19** | **Limpeza**: apagar `backend/` (código antigo), o `index.html` da raiz, as pastas de módulo sem código e o `lavaajato.db` versionado? | Apagar `backend/` e o `index.html` da raiz. Manter as pastas com README. Tirar o `lavaajato.db` do Git (`git rm --cached`), porque o banco local passa a ser criado pelas migrações |
| **D20** | **Fuso**: o requisito pede `America/Sao_Paulo`, e o Render e o `.env.example` usam `America/Recife`. Hoje os dois têm o mesmo horário (UTC−3, sem horário de verão), mas uma mudança futura de lei pode separá-los | Trocar tudo para `America/Sao_Paulo`, se a loja está em SP. Se a loja está em PE, me diga, e o requisito 7 passa a usar Recife |
| **D21** | **Branch de deploy**: o Render publica a `Principal!`, mas existe também uma `main`. Qual é a de produção e para onde vão os PRs da v2? | PRs para `develop`, e release para `Principal!` (como diz o CONTRIBUTING). Avaliar se a `main` pode ser apagada |
| **D22** | **Hash de senha**: `hashlib.scrypt` (stdlib, zero dependência) ou `argon2-cffi` (`uv add argon2-cffi`, o padrão mais atual)? | `scrypt` da stdlib é suficiente e não adiciona dependência. Se preferir argon2, o custo é uma dependência com binário |
| **D23** | **Cadastro do cliente**: quais campos são obrigatórios (nome, e-mail, celular e senha)? Placa e modelo ficam salvos na conta ou só no atendimento (pré-preenchidos com o último)? | Nome, e-mail, celular e senha. Placa e modelo só no atendimento, pré-preenchidos com o último |
| **D24** | **Validação de erro** responde 400 em `/api/*` e 422 no resto. Com tudo em `/api`, tudo passa a ser 400 | Padronizar em 422 para dados inválidos (padrão do FastAPI) e 400 só para regras simples. Os testes atuais serão reescritos de qualquer forma |
