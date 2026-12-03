# Arquitetura do lavajato-inteligente

> **Fonte da verdade do projeto.** Se o código e este documento discordarem, um dos dois está errado:
> corrija no mesmo PR. Mudou uma decisão, rota, tabela, status ou variável? Atualize aqui.
>
> Base: `docs/PLANO-REFERENCIA.md` (projeto antigo, FastAPI + HTML puro). Os requisitos, as decisões
> D1 a D24 e o modelo de dados de lá servem de ponto de partida; **o que está aqui substitui** o que
> for diferente lá (ver a seção 3).

Sumário

1. [Visão geral](#1-visão-geral)
2. [Stack](#2-stack)
3. [Decisões](#3-decisões)
4. [Estrutura do repositório](#4-estrutura-do-repositório)
5. [Perfis, sessão e autorização](#5-perfis-sessão-e-autorização)
6. [Fluxo do atendimento](#6-fluxo-do-atendimento)
7. [Fila com prioridade](#7-fila-com-prioridade)
8. [Tempo previsto](#8-tempo-previsto)
9. [Modelo de dados](#9-modelo-de-dados)
10. [API REST /api/v1](#10-api-rest-apiv1)
11. [Tempo real (SSE)](#11-tempo-real-sse)
12. [Notificações: chat, WhatsApp e console](#12-notificações-chat-whatsapp-e-console)
13. [Mensagens do bot e de entrega](#13-mensagens-do-bot-e-de-entrega)
14. [Telas](#14-telas)
15. [Design da base do front](#15-design-da-base-do-front)
16. [Datas, fuso e dinheiro](#16-datas-fuso-e-dinheiro)
17. [Infraestrutura: Docker, CI e deploy](#17-infraestrutura-docker-ci-e-deploy)
18. [Git Flow e ordem das funcionalidades](#18-git-flow-e-ordem-das-funcionalidades)
19. [Pendências e riscos conhecidos](#19-pendências-e-riscos-conhecidos)

---

## 1. Visão geral

Sistema de **agendamento e fila do dia** para um lava-jato, com três perfis:

| Perfil | Quem é | O que faz |
|---|---|---|
| **cliente** | Quem tem conta (cadastro público) | Agenda data, horário e tipo de lavagem; remarca ou cancela enquanto "agendado"; acompanha a fila e conversa com o bot |
| **operador** | Funcionário, criado pelo admin | Faz o check-in, cadastra o cliente de balcão, inicia, conclui e entrega |
| **admin** | O dono, criado uma vez na subida | Tudo o que o operador faz, mais histórico, finanças, configurações e equipe |

Um único serviço web: o **FastAPI** atende a API REST em `/api/v1` e entrega o **React** compilado.
Atualizações em tempo real por **SSE** e avisos por **WhatsApp Cloud API**.

```
navegador ──HTTPS──▶ Render (1 contêiner, 1 processo)
                       ├─ /api/v1/*      FastAPI (REST + SSE em /api/v1/eventos)
                       ├─ /docs          Swagger
                       └─ /*             React compilado (fallback para index.html)
                              │
                              ├──▶ Neon (PostgreSQL 18, TLS)         ← produção
                              └──▶ graph.facebook.com (WhatsApp)    ← avisos
```

---

## 2. Stack

| Camada | Escolha | Observação |
|---|---|---|
| Front | React 19 + TypeScript (strict) + Vite | `noUncheckedIndexedAccess` ligado |
| Estilo | Tailwind CSS v4 + shadcn/ui (Radix) | Tokens em `frontend/src/index.css` (seção 15) |
| Rotas do front | React Router | Rotas protegidas por papel (só UX) |
| Dados no front | TanStack Query | Cliente HTTP em `src/lib/api.ts` |
| Qualidade do front | ESLint (typescript-eslint) + Vitest + Testing Library | TypeScript fixado em 6.0: o typescript-eslint ainda não suporta o 7 |
| Back | Python 3.14 + FastAPI + Uvicorn | Gerenciado com **uv** (`pyproject.toml` + `uv.lock`) |
| Qualidade do back | pytest + ruff (lint e formatação) | |
| Banco | **PostgreSQL 18** (psycopg 3 síncrono + `psycopg_pool`): docker compose no desenvolvimento e nos testes, **Neon** em produção | Migrações versionadas na tabela `schema_migracoes`; o mesmo locale do Neon em todo lugar (provedor `builtin`, `C.UTF-8`) |
| Tempo real | SSE em `GET /api/v1/eventos` | Hub em memória: exige 1 processo |
| Notificação | WhatsApp Cloud API (oficial da Meta) | Modelos aprovados pela Meta |
| Entrega | Docker multi-stage, docker-compose (dev), GitHub Actions, Render | |

---

## 3. Decisões

### 3.1 Decisões deste projeto (substituem o plano antigo)

| # | Decisão |
|---|---|
| A1 | **Existe agendamento** com data e horário. O cliente só entra na fila quando o operador faz o **check-in** ("Chegou"). |
| A2 | `chegada_em` = horário do check-in. A fila ordena por ela. |
| A3 | Capacidade de cada horário = **vagas** configuradas. As vagas também limitam quantos carros ficam `em_lavagem` ao mesmo tempo. |
| A4 | Fuso **America/Recife**. Tudo gravado em UTC (`TIMESTAMPTZ`, sessão do banco em UTC); a API devolve ISO 8601 com `+00:00`; convertido só para exibir e para definir "hoje". |
| A5 | Dinheiro em **centavos** (`INTEGER`). |
| A6 | API REST versionada em `/api/v1`, documentação em `/docs`. Uma URL responde de acordo com o papel. |
| A7 | Sessão em cookie `HttpOnly` + `SameSite=Lax` (+ `Secure` em produção) com token opaco; o **hash** do token fica em `sessoes`. Senha com `hashlib.scrypt`. |
| A8 | Cadastro público cria **sempre** cliente. Admin vem de `ADMIN_EMAIL`/`ADMIN_SENHA` na subida (só se ainda não houver admin). Operadores são criados pelo admin. |
| A9 | Admin ⊇ operador: o botão "Abrir operação" leva à tela do operador. Toda ação registra quem fez. |
| A10 | Cliente de balcão: celular opcional e consentimento marcado pelo operador. "Copiar mensagem" é só o plano B (sem celular ou sem consentimento). |
| A11 | Front em React + TypeScript + Tailwind + shadcn/ui, compilado e servido pelo FastAPI. Fonte do sistema. |
| A12 | Git Flow: `main` (produção), `develop`, `feature/*`, `release/*`, `hotfix/*`. Deploy no Render a partir da `main`. |
| A13 | `nao_compareceu` automático após a **tolerância** (padrão 15 min) depois do horário agendado, sem check-in. |

### 3.2 O que aconteceu com cada decisão D1–D24 do plano antigo

| # | Tema | Situação | Como fica |
|---|---|---|---|
| D1 | Agendamento ou fila | **Substituída** | Os dois: agendamento com data/horário + fila do dia após o check-in (A1) |
| D2 | O que é a chegada | **Substituída** | Momento do check-in (A2) |
| D3 | Dados antigos | Não se aplica | Repositório e banco novos, sem migração de dados |
| D4 | CRUD aberto `/api/agendamentos` | **Substituída** | Não existe rota aberta; tudo em `/api/v1` com papel (seção 10) |
| D5 | Quando conta como atendido | Mantida | `concluido_em` preenchido. Conta: histórico da conta. Balcão: histórico da placa |
| D6 | Escopo dos "últimos N" | Mantida | Só os iniciados **hoje** (fuso de Recife) |
| D7 | Quem cancela | Ajustada | Cliente: só em `agendado`. Operador/admin: `agendado`, `aguardando` e `em_lavagem`. Em `concluido`, nunca |
| D8 | Vagas limitam "Iniciar" | Mantida e ampliada | Também limitam a capacidade de cada horário (A3) |
| D9 | Iniciar fora de ordem | Mantida | Só "Iniciar próximo" (`POST /fila/proximo`) |
| D10 | Balcão sem conta | **Substituída** | Recebe por WhatsApp se tiver celular e consentimento; senão, "Copiar mensagem" (A10). A mensagem do bot é **gravada** (`mensagens_bot.usuario_id` NULL) e **não aparece** em nenhum chat |
| D11 | Variáveis das mensagens fixas | Mantida e ampliada | `{nome} {placa} {modelo} {tipo_lavagem} {valor} {previsao} {pix}` (seção 13); a entrega tem as suas |
| D12 | Histórico na tela do cliente | Mantida | Não na 1ª versão |
| D13 | Aviso de "pronto" | Mantida + WhatsApp | Chat (SSE: mensagem "concluiu"), vibração/título da aba e WhatsApp (PR 8) |
| D14 | Quem gerencia tipos de lavagem | Mantida | Admin, na aba "Configurações e equipe" |
| D15 | Fontes | **Substituída** | Fonte do sistema (sem download) |
| D16 | Operador vê o preço | Mantida | Só o valor daquele atendimento, na entrega |
| D17 | Admin opera a fila | Mantida | A9 |
| D18 | React/Tailwind ou HTML puro | **Substituída** | React + TS + Tailwind + shadcn/ui (A11) |
| D19 | Limpeza do repositório antigo | Não se aplica | Repositório novo |
| D20 | Fuso | **Substituída** | America/Recife (A4) |
| D21 | Branch de deploy | **Substituída** | `main` (A12) |
| D22 | Hash de senha | Mantida | `hashlib.scrypt` (n=2^14, r=8, p=1, salt de 16 bytes) |
| D23 | Campos do cadastro | Mantida e ampliada | Nome, e-mail, celular (E.164, obrigatório), senha e consentimento do WhatsApp |
| D24 | 400 ou 422 | Mantida | 422 para dados inválidos |

### 3.3 Propostas P1–P5 (decididas em 26/11/2026)

Não estavam no pedido original; foram propostas para o projeto andar e decididas em 26/11/2026.

| # | Proposta | Decisão | Como fica |
|---|---|---|---|
| P1 | Horário de funcionamento e grade de horários (sem isso não há `horarios-disponiveis`) | **Aceita** | Abertura 08:00, fechamento 18:00, intervalo de 30 min, segunda a sábado (`abertura`, `fechamento`, `intervalo_min`, `dias_semana=1,2,3,4,5,6`); tudo configurável pelo admin |
| P2 | Um pedido ativo por conta e um atendimento ativo por placa | **Aceita** | Índices únicos parciais (seção 9) |
| P3 | Antecedência mínima para agendar | **Ajustada** | Antecedência mínima de 30 min (`antecedencia_min`) e horizonte máximo de 30 dias (`horizonte_dias`), ambos configuráveis pelo admin. Horário que já passou nunca é aceito |
| P4 | Limite de tentativas de login | **Aceita** | 5 falhas por e-mail+IP em 15 min → 429 (em memória) |
| P5 | Operador pode marcar `nao_compareceu` à mão antes da tolerância | **Aceita** | Registrado em `atendimento_eventos` |

---

## 4. Estrutura do repositório

```
lavajato-inteligente/
├── backend/                     FastAPI (uv)
│   ├── pyproject.toml, uv.lock
│   ├── app/
│   │   ├── main.py              criar_app(), lifespan (pool e migrações), router /api/v1, front estático
│   │   ├── core/                infraestrutura comum
│   │   │   ├── config.py        Settings (variáveis de ambiente)
│   │   │   ├── erros.py         ErroApp e o formato {"erro": {...}}
│   │   │   ├── banco.py         PostgreSQL: pool, conectar, transacao(_imediata), get_conexao
│   │   │   ├── migracoes.py     executor das migrações
│   │   │   ├── esquema.py       lista MIGRACOES (v1: tabelas, índices, dados iniciais)
│   │   │   ├── estaticos.py     React compilado com fallback para index.html (nunca em /api)
│   │   │   ├── seguranca.py     scrypt, token de sessão e hash SHA-256
│   │   │   ├── relogio.py       o "agora" das rotas (dependência; os testes trocam por um relógio fixo)
│   │   │   ├── rede.py          IP do cliente atrás de proxies (PROXIES_CONFIAVEIS)
│   │   │   ├── cabecalhos.py    cabeçalhos de segurança em toda resposta (middleware ASGI)
│   │   │   └── saude.py         GET /health e /health/db (confere as tabelas de negócio)
│   │   └── modulos/             um pacote por assunto; cada um ganha código no seu PR
│   │       ├── autenticacao/    sessões, cookie, usuario_logado, exigir_papel, limite de login
│   │       ├── usuarios/        cadastro, dados próprios, equipe, admin inicial
│   │       ├── servicos/        tipos de lavagem (GET /servicos)
│   │       ├── agenda/          grade do dia (P1), janela (P3), capacidade e GET /horarios-disponiveis
│   │       ├── atendimentos/    agendamento, check-in, balcão, transições e a varredura do não compareceu
│   │       ├── fila/            ordem.py (calcular_ordem_da_fila, pura), previsao.py (calcular_previsao, pura),
│   │       │                    servico.py, GET /fila e POST /fila/proximo
│   │       ├── tempo_real/      hub.py (hub em memória), estado.py (leituras curtas), GET /eventos (SSE)
│   │       ├── mensagens/       textos.py (carga validada e montagem), servico.py (gravar, retirar), GET /mensagens
│   │       ├── notificacoes/    canais chat, WhatsApp e console
│   │       ├── relatorios/      finanças e tempos
│   │       ├── historico/       atendimentos passados, linha do tempo, mudanças de configuração e avisos
│   │       │                    do WhatsApp, só leitura e paginado (10.4)
│   │       ├── demo/            modo demonstração: contas públicas, GET /demo e os bloqueios (5.4)
│   │       └── configuracoes/   leitura tipada e escrita com histórico (repositorio.py), o interruptor da
│   │                            previsão (previsao.py: pendências e desligamento automático), a chave PIX
│   │                            (pix.py: validação por tipo e formatação), GET e PATCH /configuracoes
│   ├── scripts/seed_demo.py     banco de demonstração (cria um banco novo no Postgres local)
│   ├── scripts/reiniciar_demo.py   recria a demonstração publicada no banco que já existe (5.4)
│   └── tests/                   contra um PostgreSQL real (banco por execução, TRUNCATE entre testes)
├── frontend/                    Vite + React + TS
│   ├── src/
│   │   ├── index.css            tokens (seção 15)
│   │   ├── main.tsx             QueryClient + Router
│   │   ├── rotas/               rotas.tsx (/, /login, /cliente, /operador, /admin) e RotaProtegida
│   │   ├── lib/                 api.ts (HTTP same-origin, cookie, erro padrão), auth.ts (sessão),
│   │   │                        saida.ts (pergunta "Sair sem salvar?"), validacao.ts (inclui placa), formulario.ts (erros por campo, foco no
│   │   │                        primeiro erro), titulo.ts (título da aba) e agenda.ts (tipos, consultas,
│   │   │                        datas de Recife e erros 409/422 em linguagem simples)
│   │   ├── components/ui/       shadcn/ui (Button, Card, Input, Label, Tabs, Checkbox, Switch, DropdownMenu, Dialog, Badge, Table, Select, Toaster)
│   │   ├── components/formulario/ Campo, CampoSenha, CaixaDeMarcar, RegrasDaSenha, ErroDoEnvio e BotaoEnviar
│   │   ├── components/agenda/   GrupoDeOpcoes (rádios em cartões), tipo de lavagem, dia, horário e selo de status
│   │   ├── components/estado/   Esqueleto, Carregando, ErroAoCarregar ("Tentar de novo") e Vazio
│   │   ├── components/texto/    ItensComPonto (itens com "·" que nunca abre nem fecha a linha)
│   │   ├── components/atendimento/ Partes do cartão: carro e placa, selos Novo/Retorno e Balcão, término previsto
│   │   ├── components/periodo/  SeletorDePeriodo (Finanças e Histórico; estado em usePeriodo, lib/relatorios.ts)
│   │   ├── components/demo/     AvisoDaDemo (login: contas públicas da demonstração)
│   │   ├── components/layout/   LayoutBase (menu do usuário: Meu perfil, Trocar senha e Sair),
│   │   │                        TelaDeAcesso (login e troca de senha) e PaginaEmConstrucao
│   │   └── paginas/
│   └── vite.config.ts           proxy de /api para o backend + Vitest
├── config/                      mensagens-bot.json: iniciou, concluiu e entrega (seção 13)
├── docs/                        ARQUITETURA.md (este), PLANO-REFERENCIA.md
├── Dockerfile                   multi-stage: front → api-dev → produção
├── docker-compose.yml           desenvolvimento: db (PostgreSQL 18), api e web
├── render.yaml                  Blueprint do Render (seção 17.5)
├── CHANGELOG.md                 o que mudou em cada versão
├── .github/                     CI, reinício diário da demonstração e modelo de PR
└── .env.example
```

Cada módulo de negócio segue o mesmo desenho: `esquemas.py` (Pydantic), `repositorio.py` (SQL
parametrizado), `regras.py` (regra pura, sem FastAPI) e `rotas.py` (HTTP fino). Funções puras
(`calcular_ordem_da_fila`, `calcular_previsao`, montagem de mensagens) recebem o "agora" por parâmetro.

---

## 5. Perfis, sessão e autorização

Código: `backend/app/core/seguranca.py` (senha e token), `backend/app/modulos/autenticacao/`
(sessão, dependências, limite de tentativas, `/sessoes`) e `backend/app/modulos/usuarios/`
(cadastro, dados próprios, equipe, admin inicial).

### 5.1 Contas

- `POST /api/v1/usuarios` (público) cria **sempre** um cliente: nome, e-mail, celular, senha e
  `whatsapp_consentimento` (padrão `false` na API e caixa **desmarcada** na tela). Qualquer campo `papel` no corpo
  é ignorado. Devolve **201** já com a sessão aberta (cookie + `{usuario, destino}`). E-mail repetido → **409** `email_em_uso`.
- O admin é criado na subida a partir de `ADMIN_EMAIL` e `ADMIN_SENHA`, **só se não houver nenhum admin**.
  Trocar as variáveis depois não altera o admin existente (nem e-mail, nem senha). Sem as variáveis, a API
  sobe e avisa no log. E-mail inválido, senha fraca ou e-mail já usado por outra conta **impedem a subida**
  (`ErroAdminInicial`): a conta existente nunca é promovida a admin.
- Operadores são criados pelo admin em `POST /usuarios/equipe`, com uma **senha provisória** escolhida pelo
  admin e repassada ao operador. O operador nasce com `deve_trocar_senha = 1`: no primeiro acesso, a API
  só libera `GET /usuarios/eu`, `PATCH /usuarios/eu/senha` e `DELETE /sessoes/atual`; todo o resto dá
  **403** `troca_de_senha_obrigatoria` até ele criar a própria senha. Cliente e admin nascem com 0.
- Ativar e desativar: `PATCH /usuarios/{id}` com `{"ativo": true|false}`.
  Desativar apaga as sessões dele na hora (a próxima requisição dá 401) e impede novo login.
- **Redefinição de senha pelo admin**: `PATCH /usuarios/{id}/senha` com `{senha_provisoria}` (mesma regra de
  senha forte; fraca → **422** `dados_invalidos` no campo `body.senha_provisoria`). Vale para operador e
  cliente que esqueceram a senha: grava o hash, marca `deve_trocar_senha = 1` e apaga **todas** as sessões do
  usuário (ele cai na hora e, no próximo login, cai na troca obrigatória). O admin não usa esta rota na
  própria conta (**422** `use_troca_propria`: para isso existe `PATCH /usuarios/eu/senha`). Usuário
  inexistente → **404**. Ainda sem tela: a interface entra no painel do admin, aba **Configurações e
  equipe** (PR 10); até lá, o admin usa o `/docs`.
- O admin não pode desativar a si mesmo (**409** `desativar_a_si_mesmo`) nem o último admin ativo (**409** `ultimo_admin`).
- `PATCH /usuarios/eu`: o próprio usuário muda nome, celular e consentimento (só os campos enviados).
  Papel, `ativo` e e-mail não mudam por aqui. Dar o consentimento grava `whatsapp_consentimento_em`; retirar apaga.
- `PATCH /usuarios/eu/senha` com `{senha_atual?, senha_nova}` (qualquer papel, inclusive com a troca pendente):
  - **troca voluntária** (`deve_trocar_senha = 0`): `senha_atual` é obrigatória (vazia → **422**
    `dados_invalidos` no campo `body.senha_atual`) e conferida (errada → **422** `senha_atual_incorreta`, que
    **conta como falha no limite da P4**, na mesma chave e-mail+IP do login);
  - **troca obrigatória** (`deve_trocar_senha = 1`): `senha_atual` é **opcional e não é conferida** (nem conta
    no limite). A sessão acabou de ser aberta com a senha provisória; pedir de novo só atrapalha;
  - nos dois casos: aplica a regra de senha (fraca → **422** `dados_invalidos` no campo `body.senha_nova`),
    recusa a nova igual à senha guardada, a atual ou a provisória (**422** `senha_nova_igual`), grava o hash,
    zera `deve_trocar_senha` e **apaga as outras sessões** do usuário (a atual continua valendo). Devolve o usuário.
- **Consentimento do WhatsApp é sempre uma ação explícita do cliente** (LGPD: manifestação livre e
  inequívoca; política de opt-in da Meta para mensagens iniciadas pela empresa). No cadastro, a caixa
  "Quero receber avisos da minha lavagem pelo WhatsApp" vem **desmarcada**, com a dica "Você pode mudar
  isso quando quiser no seu perfil." (`PATCH /usuarios/eu`). A segunda oportunidade é contextual, no
  agendamento: a caixa "Me avise no WhatsApp quando meu carro ficar pronto" (desmarcada) manda
  `avisar_whatsapp`; `true` grava o consentimento na conta, na mesma transação do agendamento, e `false`
  **nunca** retira um consentimento existente (retirar é só pelo perfil). Quem já consentiu vê a caixa marcada,
  sem poder desmarcar ali, com "Você já recebe avisos pelo WhatsApp" e o link para **Meu perfil** (`/perfil`).
  No balcão, o operador marca "Cliente autorizou receber avisos pelo WhatsApp" (desmarcada), e só com celular
  (sem celular → **422**). Nunca marcar por padrão nem tratar o celular informado como consentimento.
- Rótulo do papel na interface: **Cliente**, **Operador** e **Administrador** (menu do usuário, títulos e
  textos; a tela é o "Painel do administrador"). O valor técnico na API continua `admin`.
- Validação (`modulos/usuarios/regras.py`, a mesma no front em `src/lib/validacao.ts`):
  - e-mail sem espaços nas pontas e em minúsculas;
  - senha com 8 a 128 caracteres, pelo menos uma letra e um número;
  - celular brasileiro em qualquer formato (`(81) 99999-9999`, `81999999999`, `081 9…`, `+55 81 …`,
    `5581…`) → **E.164** `+5581999999999`. Precisa de DDD válido (11 a 99) e 9 dígitos começando por 9;
  - nome com 2 a 80 caracteres (espaços repetidos viram um).

  Inválido → **422** `dados_invalidos` com `detalhes: [{campo, mensagem}]` (a mensagem vai direto para a tela).

### 5.2 Sessão

| Item | Valor |
|---|---|
| Token | `secrets.token_urlsafe(32)`, só no cookie |
| Banco | `sha256(token)` em `sessoes.token_hash` |
| Cookie | nome `sessao`, `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age` = validade, `Secure` com `COOKIE_SEGURO=true` (vazio = só em produção) |
| Validade | `SESSAO_HORAS` (padrão 12). **Renovada no uso** quando já passou da metade: `expira_em` e o cookie ganham a validade inteira de novo |
| Expirada | Não vale (401) e é apagada ao ser usada; o login também apaga todas as vencidas (`idx_sessoes_expira`) |
| Senha | `hashlib.scrypt` (n=2^14, r=8, p=1, salt de 16 bytes, 64 bytes), formato `scrypt$n$r$p$salt_b64$hash_b64`, comparação com `hmac.compare_digest` |
| Login | `POST /sessoes` com `{email, senha}` → **201** `{usuario: {id, nome, papel, deve_trocar_senha}, destino}` (`/cliente`, `/operador` ou `/admin`; com `deve_trocar_senha` o front vai antes para `/trocar-senha`). Erro genérico **401** `credenciais_invalidas` ("E-mail ou senha incorretos"), igual para e-mail inexistente, senha errada e conta desativada; sem conta, o scrypt roda do mesmo jeito (mesmo tempo de resposta) |
| Limite (P4) | 5 falhas por e-mail+IP em 15 min → **429** `muitas_tentativas` com `Retry-After`. Em memória, por processo (`app.state.limite_login`); o acerto zera a contagem |
| Há sessão? | `GET /sessoes/atual` (**pública**, sempre **200**): `{autenticado: false, usuario: null}` ou `{autenticado: true, usuario: {...}}` (o mesmo corpo de `GET /usuarios/eu`). Sessão vencida, inexistente ou de usuário desativado responde `autenticado: false` e apaga o cookie. O front usa esta rota para saber quem está logado, então as telas públicas não geram 401 no console |
| Logout | `DELETE /sessoes/atual` → **204**, apaga a sessão no banco e o cookie |
| CSRF | `SameSite=Lax` + escrita (POST/PUT/PATCH) só com `Content-Type: application/json` (senão **415** `tipo_nao_suportado`) + mesma origem, **sem CORS** (nenhum `CORSMiddleware`) |

### 5.3 Autorização

- Dependências do FastAPI (`modulos/autenticacao/dependencias.py`):
  - `sessao_valida`: sem sessão, sessão expirada ou usuário desativado → **401** `nao_autenticado`;
  - `usuario_logado` = `sessao_valida` + senha já trocada (senão **403** `troca_de_senha_obrigatoria`). É a
    dependência padrão de toda rota autenticada. Só as rotas de `ROTAS_LIVRES_DA_TROCA`
    (`GET /usuarios/eu`, `PATCH /usuarios/eu/senha`, `DELETE /sessoes/atual`) usam `sessao_valida` direto;
  - `exigir_papel(...)` (em cima de `usuario_logado`): papel errado → **403** `sem_permissao`.
- **Admin ⊇ operador**: `exigir_papel("operador")` também aceita o admin. Rota só de cliente
  (`exigir_papel("cliente")`) **não** aceita o admin, que não tem pedido próprio. Rota de admin: `exigir_papel("admin")`.
- Dados de cliente são **recortados pelo id da sessão**: o id de outro cliente dá **404** (não revela que existe).
- **Teste obrigatório** (`tests/test_rotas_protegidas.py`): percorre as rotas do app com
  `fastapi.routing.iter_route_contexts` (o FastAPI 0.165 guarda os routers incluídos como `_IncludedRouter`)
  e falha se alguma rota `/api/v1` não estiver em `ROTAS_PUBLICAS` e não depender de `sessao_valida`, ou se
  alguma rota autenticada fora de `ROTAS_LIVRES_DA_TROCA` não depender de `usuario_logado`.
- No front, `RotaProtegida` redireciona: sem sessão → `/login`; senha provisória → `/trocar-senha`; papel
  errado → a tela do próprio papel (o admin entra em `/operador`). É **só UX**: a barreira real é a API.

`ROTAS_PUBLICAS`: `GET /health`, `GET /health/db`, `POST /sessoes`, `GET /sessoes/atual`, `POST /usuarios`,
`GET /demo` (além do acompanhamento público e do webhook da Meta).

### 5.4 Modo demonstração (`DEMO=true`)

Código: `app/modulos/demo/` e `scripts/reiniciar_demo.py`. A instância publicada no Render **é** a demonstração
(um serviço, um banco no Neon).

- Contas públicas: `admin@demo.invalid`, `operador@demo.invalid` e `cliente@demo.invalid` (o domínio `.invalid` é
  reservado e nunca recebe e-mail), todas com `SENHA_DEMO_PUBLICA`. Com `DEMO=true`, a API não sobe sem essa
  senha (ou com ela fraca). As outras contas fictícias (clientes e o segundo operador, também `@demo.invalid`)
  ficam com uma senha aleatória que ninguém conhece.
- `GET /api/v1/demo` (público): `{ativo, contas: [{papel, email}], senha}`; fora da demonstração,
  `{ativo: false, contas: [], senha: null}`. O login mostra o aviso "Ambiente de demonstração: os dados são
  fictícios e reiniciam todo dia", um botão "Entrar como …" para cada conta, a senha e a linha "Para testar do
  zero, crie sua conta na aba Criar conta".
- Bloqueado só o que travaria a demonstração até o próximo reinício, com **403** `bloqueado_na_demo`:
  `PATCH /usuarios/{id}/senha` (redefinir a senha de outra pessoa), `PATCH /usuarios/{id}` com `ativo: false`
  (ativar continua livre) e `PATCH /usuarios/eu/senha` **das três contas públicas** (quem se cadastrou na demo troca
  a própria senha normalmente). O resto (PIX, vagas, equipe, atendimentos) fica livre.
- Reinício diário (`.github/workflows/reiniciar-demo.yml`, 03:00 de Recife e sob demanda, com o código da `main`):
  `reiniciar_demo.py --permitir-remoto` aplica as migrações pendentes, faz `TRUNCATE` de todas as tabelas de
  negócio numa transação com a trava de escrita da API, recoloca os dados iniciais e semeia com o gerador do
  `seed_demo.py` (pessoas, carros e ~4 semanas de histórico). O dia de hoje tem horário fixo (07:00 às 08:00):
  um carro entregue, um pronto, seis na fila com as duas vagas livres e dois agendamentos à tarde. A
  `cliente@demo.invalid` é um cliente antigo **sem pedido hoje** (fora da cena do dia): abre com a última lavagem
  entregue e o botão "Agendar nova lavagem". As 4 semanas trazem também os avisos do WhatsApp de cada entrega (como o
  modo console grava: `registrada` ou `ignorada` sem consentimento) e alguns ajustes do admin nas configurações
  (vagas, prioridade, tempo da lavagem completa e avisos), feitos pelo `PATCH` real e desfeitos depois, para a aba
  Histórico abrir com conteúdo; a configuração final é a mesma de antes. Limite aceito: a conta é uma só para todos, então quem agendar deixa um
  pedido ativo para os próximos visitantes até o reinício (dá para cancelar enquanto está `agendado`). O script recusa
  rodar sem `DEMO=true`, sem senha válida, com `WHATSAPP_ATIVO=true` ou num servidor remoto sem
  `--permitir-remoto`; não imprime senha nem token (o log do Actions é público).

---

## 6. Fluxo do atendimento

### 6.1 Status

| Status | Significado | Na fila? |
|---|---|---|
| `agendado` | Cliente marcou data e horário; ainda não chegou | Não |
| `aguardando` | Check-in feito (ou balcão); esperando a vez | **Sim** |
| `em_lavagem` | Em uma das vagas | Não (conta para as vagas) |
| `concluido` | Lavagem pronta, carro esperando retirada | Não |
| `entregue` | Carro entregue e pago | Final |
| `cancelado` | Cancelado pelo cliente ou pela equipe | Final |
| `nao_compareceu` | Não houve check-in até a tolerância | Final |

### 6.2 Transições

```
             check-in (operador)          Iniciar próximo           Concluir            Entregar(pagamento)
 agendado ───────────────────────▶ aguardando ───────────────▶ em_lavagem ─────────▶ concluido ──────────────────▶ entregue
    │  │                               │                           │
    │  └─▶ nao_compareceu              │                           │
    │      (sistema após a tolerância, │                           │
    │       ou operador)               │                           │
    └──────────────┬───────────────────┴───────────────────────────┘
                   ▼
               cancelado   (cliente: só de agendado; operador/admin: de agendado, aguardando ou em_lavagem)
```

| De | Para | Quem | Como |
|---|---|---|---|
| — | `agendado` | cliente | `POST /atendimentos` (data, horário, tipo, placa, modelo) |
| — | `aguardando` | operador, admin | `POST /atendimentos` balcão (entra direto na fila) |
| `agendado` | `agendado` | cliente (próprio) | Remarcar: `PATCH /atendimentos/{id}` (data e horário) |
| `agendado` | `aguardando` | operador, admin | Check-in: `PATCH /atendimentos/{id}/status` |
| `agendado` | `cancelado` | cliente (próprio), operador, admin | `PATCH .../status` |
| `agendado` | `nao_compareceu` | sistema, operador, admin | Varredura automática ou `PATCH .../status` |
| `aguardando` | `em_lavagem` | operador, admin | **Só** `POST /fila/proximo` |
| `aguardando` | `cancelado` | operador, admin | `PATCH .../status` |
| `aguardando` | `agendado` | operador, admin | Desfazer o check-in: `PATCH .../status` (só app, antes de lavar, até 2 min) |
| `em_lavagem` | `concluido` | operador, admin | "Concluir": `PATCH .../status` (grava `concluido_em`) |
| `em_lavagem` | `aguardando` | operador, admin | Desfazer o "Iniciar lavagem": `PATCH .../status` (até 2 min; volta na mesma posição) |
| `em_lavagem` | `cancelado` | operador, admin | "Cancelar lavagem" (D7, AlertDialog na tela): `PATCH .../status` |
| `concluido` | `em_lavagem` | operador, admin | Desfazer o "Concluir": `PATCH .../status` (antes da entrega, até 2 min) |
| `concluido` | `entregue` | operador, admin | "Entregar": `PATCH .../status` com `forma_pagamento` obrigatória (`pix`, `dinheiro`, `debito`, `credito`); grava `entregue_em` |
| `entregue` | `concluido` | operador, admin | Desfazer a entrega: `PATCH .../status` (até 2 min; limpa `entregue_em` e `forma_pagamento`) |

A tabela de transições é **um dicionário puro** em `modulos/atendimentos/transicoes.py`; rotas e testes leem dela.
Ela tem onze transições: as cinco do PR 4 (cancelar, check-in, não compareceu manual, cancelar quem está na fila e
desfazer o check-in), as quatro da lavagem do PR "fila com prioridade" (concluir, cancelar em lavagem, desfazer o
iniciar e desfazer o concluir) e as duas da entrega (entregar e desfazer a entrega). `aguardando → em_lavagem` **não**
está nela: só acontece por `POST /fila/proximo` (D9), e o `PATCH .../status` para `em_lavagem` a partir de `aguardando`
dá **409** `transicao_invalida` ("use Iniciar lavagem").

**Entregar** (`concluido → entregue`, só operador e admin): o corpo leva `forma_pagamento`; sem ela, **422**
`pagamento_obrigatorio` (com `detalhes` no campo `body.forma_pagamento`) e nada muda; valor fora dos quatro, **422**
`dados_invalidos`. Grava `entregue_em = agora` e a forma (o CHECK da v3 exige as duas em `entregue`), o evento com
`detalhe = {"forma_pagamento"}` e, na mesma transação, a mensagem de agradecimento (seção 13). Entregar quem não está
`concluido` → **409** `transicao_invalida` ("Só dá para entregar um carro que está pronto"); a ordem das recusas é
403 (cliente) → 409 → 422. A resposta é o atendimento (`AtendimentoMudado`), com `mensagem_entrega` preenchida **só**
no balcão: o texto pronto para o operador copiar (D10).

**Desfazer a entrega** (`entregue → concluido`, só operador e admin): mesmo padrão dos outros desfazer, só até
**2 minutos** depois da entrega (`PRAZO_DESFAZER_ENTREGA`; exatamente 2 min ainda vale). Limpa `entregue_em` e
`forma_pagamento` (o `concluido_em` fica), grava o evento com `detalhe = {"motivo": "entrega desfeita",
"forma_pagamento": <a que foi desfeita>}` e retira o agradecimento do chat. Também recusa se a conta ou a placa já têm
outro pedido ativo (o cliente agendou de novo nesses 2 minutos): voltar a `concluido` daria dois pedidos ativos (P2).
Fora disso → **409** `desfazer_indisponivel`, com o motivo na mensagem. A conferência roda de novo dentro da trava
(`transacao_imediata`). Na tela, o aviso "Entregue — <nome> (<placa>) · <forma>" traz **Desfazer** por 10 s.

**Desfazer o "Concluir"** (`concluido → em_lavagem`, só operador e admin): no PR do tempo real, "Concluir" vai avisar o
cliente (chat e WhatsApp), então o engano precisa ser corrigível na hora. Mesmo padrão do desfazer o check-in: só se o
carro ainda não foi entregue e se a conclusão foi há no máximo **2 minutos** (`PRAZO_DESFAZER_CONCLUIR`). Limpa
`concluido_em` (o `iniciado_em` fica: a lavagem continua de onde estava) e grava o evento com
`detalhe = {"motivo": "conclusão desfeita"}`. Fora disso → **409** `desfazer_indisponivel`, com o motivo na mensagem.
Na tela, o aviso "Pronto — <nome> (<placa>)" traz **Desfazer** por 10 segundos.

**Desfazer o "Iniciar lavagem"** (`em_lavagem → aguardando`, só operador e admin; entrou na auditoria de UX deste PR:
era a ação principal da tela, de um toque, e a única sem volta). Só até **2 minutos** depois do início
(`PRAZO_DESFAZER_INICIO`). Limpa `iniciado_em` e mantém `chegada_em` e `cliente_novo`, então o carro volta exatamente
para a posição de antes e o início desfeito não conta na sequência de novos do dia. Evento com
`detalhe = {"motivo": "início desfeito"}`. Fora do prazo → **409** `desfazer_indisponivel`. Na tela, o aviso
"Lavagem iniciada — <nome> (<placa>)" traz **Desfazer** por 10 s.

**Desfazer o check-in** (`aguardando → agendado`, só operador e admin): corrige um "Chegou" tocado na linha
errada, o engano mais comum no balcão (auditoria de UX do PR 4). Só vale se o atendimento veio de agendamento
(`origem = 'app'`; o balcão não tem horário para onde voltar), se a lavagem não começou (`iniciado_em` nulo) e se o
check-in foi há no máximo **2 minutos** (`PRAZO_DESFAZER_CHECK_IN` em `transicoes.py`). Limpa `chegada_em` e
`cliente_novo` e grava o evento com `detalhe = {"motivo": "check-in desfeito"}`. Fora dessas condições →
**409** `desfazer_indisponivel`, com o motivo na mensagem. Na tela, o aviso "Chegada registrada — <nome>" traz o
botão **Desfazer** por 10 segundos, bem dentro do prazo da API. Se o horário + tolerância já tiver passado, a
varredura (6.4) marca o atendimento desfeito como não compareceu na próxima leitura, o que está certo: a pessoa
não tinha chegado.

Recusa de `PATCH .../status`:

- **403** `sem_permissao` quando o destino é ação de outro papel, que este nunca faz (ex.: cliente fazendo
  check-in ou marcando não compareceu);
- **409** `transicao_invalida` em qualquer outra recusa: o papel faz a ação, mas não a partir do status atual
  (cliente cancelando depois do check-in), ou ninguém chega a esse destino por esta rota (`em_lavagem`, `concluido`...);
- **409** `fora_do_dia` no check-in e no não compareceu manual fora do dia agendado (`data_agendada` ≠ hoje em Recife);
- **409** `antes_do_horario` no não compareceu manual antes do horário marcado (`agora < agendado_para`). A P5 continua:
  dá para marcar antes de acabar a tolerância, mas não antes de o cliente estar atrasado. Motivo (auditoria de UX do
  PR 4): às 11h dava para marcar o cliente das 16h, sem volta. A tela só mostra o botão a partir do horário;
- **409** `desfazer_indisponivel` ao desfazer um check-in fora das condições acima (balcão, lavagem iniciada ou
  mais de 2 minutos), um "Iniciar lavagem", um "Concluir" (já entregue ou mais de 2 minutos) ou uma entrega (mais de
  2 minutos ou outro pedido ativo da conta ou da placa). Para o cliente, `→ agendado`, `→ em_lavagem`, `→ concluido` e
  `→ entregue` são ações de outro papel: **403**;
- **422** `pagamento_obrigatorio` ao entregar sem `forma_pagamento`.

### 6.3 Cada mudança de status, numa transação

1. `UPDATE atendimentos SET status = :para, <coluna>_em = :agora, ... WHERE id = :id AND status = :de`.
   `rowcount = 0` → **409** `status_mudou` ("Outra pessoa já mudou este atendimento"). Protege contra cliques simultâneos.
   O corpo aceita `status_atual` (o status que a tela mostrava): se já não é o atual, também **409** `status_mudou`.
   Sem ele, um operador com a tela velha receberia `transicao_invalida`, que não explica o que aconteceu.
2. `INSERT INTO atendimento_eventos (atendimento_id, tipo, status_de, status_para, em, usuario_id, detalhe)`.
3. No check-in: grava `chegada_em` e a cópia `cliente_novo` (seção 7).
4. Grava a mensagem do bot ("iniciou" no `POST /fila/proximo`, "concluiu" no `em_lavagem → concluido`, "entrega" no
   `concluido → entregue`) ou marca como retirada a que o desfazer anula (seção 13); no PR 8, cria também as
   `notificacoes` pendentes.
5. **Depois do commit**: publica no hub SSE (seção 11) e, no PR 8, agenda os envios de WhatsApp em `BackgroundTasks`.

### 6.4 Não compareceu

`agendado` com `agendado_para + tolerancia_min < agora` e sem check-in vira `nao_compareceu` com
`usuario_id = NULL` no evento (sistema) e `detalhe = {"motivo": "automático"}`. Exatamente na tolerância ainda vale.

**Sem tarefa em segundo plano** (mudou no PR "agendamento e check-in"): a varredura
(`modulos/atendimentos/varredura.py`) roda no começo das leituras que mostram a agenda,
`GET /horarios-disponiveis`, `GET /atendimentos` e `GET /atendimentos/{id}`. Motivo: o Render free dorme
e uma tarefa periódica pararia junto; com a varredura antes de cada leitura, ninguém vê um `agendado`
vencido, e o comportamento fica testável com o relógio fixo. É idempotente (`UPDATE ... WHERE status =
'agendado'`, numa `transacao_imediata`) e, quando não há vencidos, faz só um `SELECT ... LIMIT 1`.

O não compareceu manual (P5) grava o operador no evento e `detalhe = {"motivo": "manual"}`; só no dia agendado e a
partir do horário marcado (6.2).

**O que o cliente lê** (decidido em 27/11/2026): "Chegue às 16:00 (tolerância até 16:15)", com `horario_agendado` e
`horario_agendado + tolerancia_min`. O horário marcado é o combinado e a tolerância é só a margem. Por isso a P5
continua igual: o operador pode marcar "Não compareceu" a partir do horário, mesmo antes de a tolerância acabar,
e o texto não promete o contrário. A auditoria do PR 4 tinha mostrado o conflito: com "Chegue até 16:15", o
cliente entendia que 16:01 ainda era pontual.

### 6.5 Agendamento e capacidade

- `GET /horarios-disponiveis?data=AAAA-MM-DD` devolve a grade do dia (P1) com as vagas livres de cada horário:
  `{data, capacidade, horarios: [{horario: "HH:MM", vagas_livres}], motivo}`. Horário lotado **continua na lista**
  com `vagas_livres: 0` (a tela mostra "Lotado", desabilitado). Lista vazia vem com
  `motivo: {codigo, mensagem}`: `dia_fechado`, `data_passada`, `alem_do_horizonte` ou `horarios_de_hoje_acabaram`.
- A grade vai de `abertura` até antes de `fechamento`, de `intervalo_min` em `intervalo_min`; criar ou remarcar
  fora dela (ex.: 10:15 com intervalo de 30) também é `fora_do_funcionamento`.
- Janela de agendamento (P3): só vale horário com início **≥ agora + `antecedencia_min`** (padrão 30 min)
  e data **≤ hoje + `horizonte_dias`** (padrão 30 dias), no fuso de Recife. Horário que já passou nunca é aceito.
  A grade não mostra horários fora da janela; criar ou remarcar fora dela → **422** `fora_da_janela`.
- Dia fora de `dias_semana` ou horário fora de `[abertura, fechamento)` → **422** `fora_do_funcionamento`.
- Ocupam vaga do horário: `agendado`, `aguardando`, `em_lavagem`, `concluido`, `entregue`.
  Liberam: `cancelado` e `nao_compareceu`.
- A checagem "ocupados < vagas" e o `INSERT`/`UPDATE` ficam **na mesma transação**
  (`core/banco.py: transacao_imediata`: `pg_advisory_xact_lock` global, que serializa as escritas que conferem
  antes de gravar; no READ COMMITTED do Postgres, sem a trava, duas requisições veriam a mesma vaga livre). Lotado → **409** `horario_lotado`. Na remarcação, o próprio atendimento
  não conta contra ele mesmo. Há testes com duas requisições simultâneas (threads, contra o Postgres) pela última vaga (uma 201, outra
  409 `horario_lotado`) e pela mesma placa (409 `placa_ativa`, nunca 500).
- Ordem das validações: data fora da janela → dia fechado ou horário fora da grade → início antes de
  agora + antecedência → P2 (`pedido_ativo`, `placa_ativa`) → capacidade.
- Placa: maiúsculas, sem hífen nem espaço; padrão antigo `ABC1234` ou Mercosul `ABC1D23` (senão **422** no campo
  `body.placa`). Modelo com 2 a 60 caracteres.

---

## 7. Fila com prioridade

**Função pura** em `modulos/fila/ordem.py` (sem banco e sem relógio):

```python
@dataclass(frozen=True)
class ItemFila:
    id: int
    chegada_em: datetime      # check-in
    cliente_novo: bool        # cópia gravada no check-in

@dataclass(frozen=True)
class Iniciado:               # quem já foi para a vaga (iniciado_em preenchido)
    id: int
    iniciado_em: datetime
    cliente_novo: bool

@dataclass(frozen=True)
class Posicao:
    posicao: int              # 1 = o próximo
    item: ItemFila
    motivo: Literal["primeira_visita", "vez_dos_antigos", "ordem_de_chegada"]

def calcular_ordem_da_fila(
    aguardando: Sequence[ItemFila],
    iniciados: Sequence[Iniciado],   # de qualquer dia: a função filtra o "hoje"
    n: int,                          # prioridade_n, 1 a 10, padrão 2
    agora: datetime,
    fuso: ZoneInfo,                  # America/Recife
) -> list[Posicao]: ...
```

Regras:

1. Ordem base: `chegada_em` crescente, desempate por `id`.
2. **Cliente novo** = conta sem nenhum atendimento com `concluido_em` preenchido. No balcão (sem conta): **placa** sem atendimento concluído.
   O valor é calculado **no check-in** e gravado em `atendimentos.cliente_novo` (cópia: o histórico não muda depois).
3. Novos têm prioridade sobre antigos.
4. Se os **últimos N iniciados hoje** (fuso de Recife, D6) foram todos de clientes novos, o próximo é o **antigo** com o
   check-in mais antigo. A sequência é contada do início mais recente para o mais antigo e para no primeiro antigo; os
   iniciados de outro dia não contam (a virada do dia zera a sequência).
5. Sem antigos esperando, os novos continuam. Sem novos, os antigos seguem por chegada.

A função **simula** as próximas escolhas para a fila inteira: cada escolha simulada entra na sequência, como se o
operador tivesse tocado "Iniciar lavagem". Assim a posição mostrada a cada cliente é a mesma que o
`POST /fila/proximo` vai seguir, se ninguém novo chegar (há um teste que compara a simulação com iniciar um por um).

O motivo de cada posição, mostrado ao operador em linguagem simples:

| `motivo` | Quando | Na tela |
|---|---|---|
| `primeira_visita` | Novo que passou na frente de um antigo que chegou antes | "Prioridade: primeira visita" |
| `vez_dos_antigos` | Antigo chamado porque os últimos N foram novos | "Vez dos clientes que já vieram" |
| `ordem_de_chegada` | Ninguém foi passado para trás (só novos, só antigos, ou o novo já era o primeiro a chegar) | "Ordem de chegada" |

**`POST /fila/proximo`** (operador e admin): numa `transacao_imediata` (advisory lock), lê as configurações, recalcula a ordem,
conta os `em_lavagem` e faz `aguardando → em_lavagem` do primeiro com `iniciado_em = agora`. O evento guarda
`detalhe = {"motivo", "posicao"}`. Fila vazia → **409** `fila_vazia`; `em_lavagem ≥ vagas` → **409** `vagas_cheias`
(D8, "Todas as vagas estão ocupadas (2 de 2)"). Dois operadores tocando juntos ficam em fila na trava: o segundo já
vê o carro iniciado pelo primeiro, então nunca iniciam o mesmo carro nem passam do limite (teste com duas requisições
simultâneas). **Carro certo** (PR "tempo real e chatbot"): o corpo traz `atendimento_id_esperado`, o carro que o
operador viu como "Próximo da fila"; se, dentro da transação, o primeiro da ordem for outro, **409** `status_mudou`
("A fila mudou. Confira o próximo antes de iniciar") e nada é iniciado nem gravado. Sem o campo, inicia o primeiro da
ordem como antes (o front sempre manda).

Testes em tabela (`tests/test_fila_ordem.py`): só antigos, só novos, novo antes do antigo, N=2 dá a vez ao antigo,
N=1 alterna, sem antigos esperando, sequência herdada do dia (inteira e pela metade), antigo no meio do histórico,
empate de horário, fila vazia, virada do dia e o dia de Recife diferente do dia UTC.

---

## 8. Tempo previsto

Opcional, ligado pelo admin na aba **Configurações** do `/admin` (interruptor `previsao_ativa`).

**Função pura** em `modulos/fila/previsao.py` (no mesmo módulo da fila, sem banco e sem relógio):

```python
@dataclass(frozen=True)
class NaFila:      id: int; duracao_min: int                       # na ordem de calcular_ordem_da_fila
@dataclass(frozen=True)
class Lavando:     id: int; iniciado_em: datetime; duracao_min: int
@dataclass(frozen=True)
class Previsao:    id: int; previsto: datetime | None; atrasado: bool

def calcular_previsao(ordem: Sequence[NaFila], em_lavagem: Sequence[Lavando],
                      agora: datetime, vagas: int) -> dict[int, Previsao]: ...
```

**Simulação das vagas** (decidida em 28/11/2026; substituiu a fórmula do "balde", que dividia os minutos da
fila pelas vagas):

```
livres = uma posição por vaga, com a hora em que ela fica livre (agora, se está vazia)
cada carro em_lavagem ocupa uma posição até iniciado_em + duracao
    se já passou (atrasado): ocupa até agora + 5 min, sem previsão própria (nunca um horário no passado)
percorrendo a fila NA ORDEM de calcular_ordem_da_fila:
    inicio   = hora da posição que fica livre primeiro
    termino  = inicio + duracao_do_proprio
    a posição passa a ficar livre em termino
    previsto = termino
em_lavagem (no tempo): previsto = iniciado_em + duracao
tudo arredondado para cima em blocos de 5 min; agendado (sem check-in) não tem previsão
```

Mais carros lavando que vagas (o admin diminuiu as vagas com a operação andando): a fila só anda quando sobrarem
`vagas` ocupadas, então as posições que liberam primeiro são descartadas da simulação.

- **Mesma ordem da fila**: quem chama (`fila/servico.py: previsoes`) passa os itens na ordem de
  `calcular_ordem_da_fila`, então a prioridade muda a previsão (o novo que passa na frente termina antes).
- **Duração**: a **atual** do tipo de lavagem (o que o admin ajusta), com a cópia gravada no atendimento como
  reserva. Se algum carro da fila ou em lavagem não tiver nenhuma das duas (tipo inativo sem tempo), **ninguém**
  recebe previsão: um horário calculado sem ele estaria errado para todos atrás.
- **Por que a simulação**: o "balde" tinha dois efeitos que o cliente e o operador viam: o 1º da fila, com uma vaga
  livre, recebia uma espera (metade do que faltava na vaga ocupada), e um carro atrasado **adiantava** a previsão de
  todos atrás dele (o restante dele contava 0). Simulando as vagas, o 1º com vaga livre termina em agora + a própria
  duração, e o atrasado segura a vaga por mais 5 min (quem está atrás nunca fica mais cedo por causa do atraso).
- **Continua sendo uma estimativa**: não sabe de quem ainda vai chegar e passar na frente pela prioridade, nem
  quanto o operador demora entre um carro e outro. Por isso a tela fala em **"por volta de"** e **"cerca de"**,
  arredonda **para cima** (promete um pouco depois, não antes) e, atrasado, diz "Está levando um pouco mais que o
  previsto" em vez de um horário que já passou.
- Testes em tabela (`tests/test_fila_previsao.py`): fila vazia; 1 vaga livre e o 1º da fila (agora + a própria
  duração); 1 vaga, um depois do outro; 2 vagas com 1 ocupada; 3 carros em 2 vagas com durações diferentes; carro em
  lavagem pela metade; carro atrasado ocupando a vaga (os de trás não ficam mais cedo); terminando exatamente agora;
  2 vagas ocupadas; mais carros lavando que vagas; arredondamento de 5 min; e a prioridade mudando a previsão.

**O interruptor** (`modulos/configuracoes/previsao.py`):

- Só liga com `vagas ≥ 1` e **todos os tipos ativos** com `duracao_min`. Senão, `PATCH /configuracoes` responde
  **422** `previsao_incompleta` com `detalhes: [{campo, mensagem}]` (`campo` = `vagas` ou
  `servicos.{id}.duracao_min`; mensagem em linguagem simples: "Informe o tempo da Lavagem completa"). Nada é gravado
  (a transação inteira volta, inclusive as vagas enviadas junto).
- **Desligamento automático**: se a configuração ficar incompleta com a previsão ligada (ex.: o admin ativa um tipo
  sem tempo, no PR do painel), `previsao_ativa` volta a `0` sozinha, com uma linha em `configuracoes_historico`
  com `usuario_id = NULL` e `motivo = "desligada automaticamente"`. Roda depois de cada escrita de configuração ou de
  tipo de lavagem e no começo de `GET /fila` e `GET /configuracoes`, como a varredura do não compareceu (6.4): só pega
  a trava de escrita quando precisa desligar, e desliga uma vez só.
- **Histórico**: cada chave **alterada** grava uma linha em `configuracoes_historico` (anterior, novo, quem, quando,
  motivo), na mesma transação do valor; cada tempo de tipo de lavagem alterado grava uma linha em
  `servicos_historico` (migração v8). Mandar o mesmo valor não grava nada.
- **Salvar numa chamada**: `PATCH /configuracoes` aceita `{vagas?, previsao_ativa?, duracoes?: {"<id do tipo>":
  minutos}}` e grava tudo numa transação: um valor inválido (tempo fora de 5 a 240, tipo inexistente, vagas fora da
  faixa) ou a previsão incompleta desfaz tudo, inclusive os tempos enviados. A pendência é conferida já com os tempos
  enviados. O "Salvar" da tela usa só essa chamada; `PATCH /servicos/{id}` continua existindo.

**Na API** (`GET /fila`, seção 10.2), com `previsao_ativa = 1`:

- operador e admin: `previsto` (ISO UTC) e `atrasado` em cada item da `ordem` e em cada carro de `em_lavagem`;
- cliente: só o próprio atendimento, em `meu`: `previsto`, `minutos_restantes` (até o `previsto` arredondado) e `atrasado`;
- com `previsao_ativa = 0` os campos vêm **nulos** e as telas não mostram nada. Os dois lados recebem `previsao_ativa`.

**Nas telas** (seção 14), com os textos unificados: cliente na fila, "Pronto por volta de 14:35" embaixo de "Posição
na fila: 3º" e "(cerca de 25 min)" na linha de baixo; lavando, o mesmo "Pronto por volta de 14:20"; atrasado, "Está
levando um pouco mais que o previsto". Operador: "Termina ~14:35" com o ícone de relógio, igual na Fila, em Em lavagem e
no cartão Próximo da fila (o leitor de tela lê "Termina por volta das 14:35"), ou o selo **Passou do tempo** (texto e
ícone, não só cor). Com algum carro atrasado, o contador da aba Em lavagem mostra também "1 passou do tempo" com o
ícone, visível de qualquer aba. Horário sempre no fuso de Recife.

---

## 9. Modelo de dados

Convenções (PostgreSQL): instantes em `TIMESTAMPTZ` (UTC; o app os lê como texto ISO com `+00:00` e sem
microssegundos, igual à API de antes); `data_agendada` em `DATE`; `horario_agendado` em `TEXT` `HH:MM` com
`CHECK` de formato; dinheiro em `*_centavos INTEGER`; `BOOLEAN` de verdade; ids `BIGINT GENERATED ALWAYS AS
IDENTITY`; `notificacoes.parametros` e `atendimento_eventos.detalhe` em `JSONB` (gravados com `Jsonb`); nada é
apagado (status e `ativo`). Nomes de pessoa ordenam com `COLLATE "pt-BR-x-icu"` (Álvaro, Bruno, érica, Zé): o
locale do banco é `C.UTF-8` (provedor `builtin`, igual ao Neon), que sozinho poria o "é" depois do "Z".

### 9.0 Controle de migrações (já existe)

```sql
CREATE TABLE schema_migracoes (
  versao      INTEGER PRIMARY KEY,
  nome        TEXT NOT NULL,
  aplicada_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Executor em `backend/app/core/migracoes.py`, lista oficial em `backend/app/core/esquema.py`: versões 1, 2, 3… sem
buraco; cada migração numa transação (o DDL do Postgres é transacional: falhou, nada fica pela metade); uma
migração aplicada **nunca** é editada; banco à frente do código impede a subida. O executor segura um
`pg_advisory_lock` de sessão enquanto roda: duas instâncias subindo juntas migram uma vez só (há teste). Sem
Alembic: o executor próprio tem poucas linhas e os testes montam o banco pelo **mesmo** executor.

Na troca do SQLite pelo PostgreSQL, as dez migrações do SQLite (v1–v10) viraram **uma** `v1` consolidada
("esquema inicial"), já com tudo o que elas criavam: não havia banco de produção a preservar.

### 9.1 Tabelas de negócio (PR "banco e migrações de negócio")

Código em `backend/app/core/esquema.py` (`V1_ESQUEMA_INICIAL`). Os dados iniciais usam
`INSERT ... ON CONFLICT DO NOTHING` sobre uma chave única (`servicos.nome`, `configuracoes.chave`): mesmo
repetido, o comando não duplica nada (os testes os regravam depois de cada `TRUNCATE`). As datas dos dados
iniciais vêm do próprio banco (`date_trunc('second', now())`).

O esquema atual, como está na v1 (os comentários de cada tabela ficam no código):

```sql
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
  CONSTRAINT usuarios_celular_e164 CHECK (celular IS NULL OR celular ~ '^\+[1-9][0-9]{6,14}$')
);

CREATE UNIQUE INDEX idx_usuarios_email ON usuarios(email);

CREATE TABLE sessoes (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  usuario_id BIGINT NOT NULL REFERENCES usuarios(id),
  token_hash TEXT NOT NULL UNIQUE,
  criada_em TIMESTAMPTZ NOT NULL,
  expira_em TIMESTAMPTZ NOT NULL,
  ultimo_uso_em TIMESTAMPTZ NOT NULL
);

CREATE INDEX idx_sessoes_usuario ON sessoes(usuario_id);

CREATE INDEX idx_sessoes_expira ON sessoes(expira_em);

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
);

CREATE UNIQUE INDEX idx_servicos_nome ON servicos(nome);

CREATE TABLE servicos_historico (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  servico_id BIGINT NOT NULL REFERENCES servicos(id),
  campo TEXT NOT NULL,
  valor_anterior TEXT,
  valor_novo TEXT,
  alterado_em TIMESTAMPTZ NOT NULL,
  usuario_id BIGINT REFERENCES usuarios(id)
);

CREATE INDEX idx_serv_hist_servico ON servicos_historico(servico_id, alterado_em);

CREATE INDEX idx_serv_hist_em ON servicos_historico(alterado_em);

CREATE TABLE atendimentos (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  origem TEXT NOT NULL CHECK (origem IN ('app','balcao')),
  usuario_id BIGINT REFERENCES usuarios(id),
  criado_por_id BIGINT NOT NULL REFERENCES usuarios(id),
  nome_cliente TEXT NOT NULL,
  celular TEXT CONSTRAINT atendimentos_celular_e164 CHECK (celular IS NULL OR celular ~ '^\+[1-9][0-9]{6,14}$'),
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
);

CREATE INDEX idx_atend_data_agendada
  ON atendimentos(data_agendada, horario_agendado, status);

CREATE INDEX idx_atend_status_chegada ON atendimentos(status, chegada_em);

CREATE INDEX idx_atend_iniciado ON atendimentos(iniciado_em);

CREATE INDEX idx_atend_entregue ON atendimentos(entregue_em);

CREATE INDEX idx_atend_placa ON atendimentos(placa);

CREATE INDEX idx_atend_usuario ON atendimentos(usuario_id);

CREATE UNIQUE INDEX idx_atend_usuario_ativo ON atendimentos(usuario_id)
  WHERE usuario_id IS NOT NULL AND status IN ('agendado','aguardando','em_lavagem','concluido');

CREATE UNIQUE INDEX idx_atend_placa_ativa ON atendimentos(placa)
  WHERE status IN ('agendado','aguardando','em_lavagem','concluido');

CREATE UNIQUE INDEX idx_atend_token ON atendimentos(token_acompanhamento)
  WHERE token_acompanhamento IS NOT NULL;

CREATE TABLE atendimento_eventos (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  atendimento_id BIGINT NOT NULL REFERENCES atendimentos(id),
  tipo TEXT NOT NULL CHECK (tipo IN ('criado','status','remarcado')),
  status_de TEXT,
  status_para TEXT,
  em TIMESTAMPTZ NOT NULL,
  usuario_id BIGINT REFERENCES usuarios(id),
  detalhe JSONB
);

CREATE INDEX idx_eventos_atend ON atendimento_eventos(atendimento_id, em);

CREATE INDEX idx_eventos_em ON atendimento_eventos(em);

CREATE INDEX idx_eventos_usuario ON atendimento_eventos(usuario_id, em);

CREATE TABLE configuracoes (
  chave TEXT PRIMARY KEY,
  valor TEXT NOT NULL,
  atualizado_em TIMESTAMPTZ NOT NULL,
  atualizado_por_id BIGINT REFERENCES usuarios(id)
);

CREATE TABLE configuracoes_historico (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  chave TEXT NOT NULL REFERENCES configuracoes(chave),
  valor_anterior TEXT,
  valor_novo TEXT NOT NULL,
  alterado_em TIMESTAMPTZ NOT NULL,
  usuario_id BIGINT REFERENCES usuarios(id),
  motivo TEXT
);

CREATE INDEX idx_config_hist_em ON configuracoes_historico(alterado_em);

CREATE INDEX idx_config_hist_chave ON configuracoes_historico(chave, alterado_em);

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
);

CREATE INDEX idx_msg_usuario ON mensagens_bot(usuario_id, criado_em);

CREATE INDEX idx_msg_atend ON mensagens_bot(atendimento_id);

CREATE INDEX idx_msg_atend_tipo ON mensagens_bot(atendimento_id, tipo, retirada_em);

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
);

CREATE INDEX idx_notif_status ON notificacoes(status, criado_em);

CREATE INDEX idx_notif_atend ON notificacoes(atendimento_id, id);

CREATE UNIQUE INDEX idx_notif_wamid ON notificacoes(wamid) WHERE wamid IS NOT NULL;

CREATE TABLE whatsapp_contatos (
  telefone TEXT PRIMARY KEY,
  wa_id TEXT NOT NULL,
  atualizado_em TIMESTAMPTZ NOT NULL
);

CREATE INDEX idx_contatos_wa_id ON whatsapp_contatos(wa_id);
```

O que mudou no modelo no PR "banco e migrações de negócio", e por quê:

| Mudança | Motivo |
|---|---|
| `origem`: `'agendamento'` → `'app'` | Nome definido para a feature: o cliente agenda pelo app; o outro valor continua `balcao` |
| `data_local`/`horario_local` → `data_agendada`/`horario_agendado` | Nome definido para a feature. No balcão, `data_agendada` é o dia da chegada (a fila é sempre do dia) e `horario_agendado` fica `NULL` |
| Agendamento pelo app exige também `horario_agendado` | Sem horário não há como contar a vaga do horário (seção 6.5) |
| `CHECK (email = lower(email))` e E.164 por expressão regular (`^\+[1-9][0-9]{6,14}$`) | O banco recusa o que o Python deveria ter normalizado |
| Tabela nova `configuracoes_historico` | Histórico de mudanças de configuração na aba do admin (seção 14); `configuracoes` só guarda o valor atual |
| Índice `idx_sessoes_expira` | Limpeza das sessões vencidas sem varrer a tabela |
| `whatsapp_avisos` em texto separado por vírgula (`concluiu,entrega`) | Mesmo formato de `dias_semana`; os nomes são os tipos de `mensagens_bot.tipo` |
| `vagas` passa de `1` para `2`; `previsao_ativa` guardada como `0`/`1` | Valores iniciais definidos para a feature; `configuracoes` é chave/valor em texto, então o interruptor continua `0`/`1` (as colunas booleanas das tabelas são `BOOLEAN`) |

**Tabelas de histórico e quem as lê** (PR "ao vivo e histórico", versão 1.1.0; nenhuma tabela nova, só leitura,
seção 10.4):

| Tabela | Quem grava | Quem lê | Índice usado |
|---|---|---|---|
| `atendimento_eventos` | Cada transição, na mesma transação (seção 6), com `usuario_id` (`NULL` = o sistema) e o `detalhe` | `GET /historico/atendimentos/{id}` (`eventos`, a linha do tempo) e o filtro `operador_id` de `GET /historico/atendimentos` | `idx_eventos_atend` e `idx_eventos_usuario` |
| `configuracoes_historico` | `PATCH /configuracoes` (uma linha por chave alterada) e o desligamento automático da previsão (`motivo`) | `GET /historico/configuracoes` | `idx_config_hist_em` |
| `servicos_historico` | `PATCH /servicos/{id}` e o `duracoes` do `PATCH /configuracoes` | `GET /historico/configuracoes` (junto com a anterior, `UNION ALL`, `id` `s<n>`) | `idx_serv_hist_em` |
| `notificacoes` | O outbox do WhatsApp (seção 12), na transação da mudança de status; o webhook atualiza o status | `GET /historico/notificacoes` (pelo `criado_em`) e `GET /historico/atendimentos/{id}` (`avisos`), nunca com o `telefone` | `idx_notif_atend`; o período varre por `criado_em` (seção 19) |

### 9.2 Configurações (linhas iniciais)

| Chave | Padrão | Faixa | Quem lê |
|---|---|---|---|
| `vagas` | `2` | 1–20 | todos |
| `prioridade_n` | `2` | 1–10; o admin muda pelo `PATCH /configuracoes` (com histórico) e a fila usa o valor salvo (seção 7) | operador, admin |
| `tolerancia_min` | `15` | 0–120 | todos |
| `previsao_ativa` | `0` | `0` ou `1`; só liga com tudo preenchido | todos |
| `abertura` / `fechamento` | `08:00` / `18:00` | HH:MM (P1) | todos |
| `intervalo_min` | `30` | 10–120 (P1) | todos |
| `dias_semana` | `1,2,3,4,5,6` | ISO, 1 = segunda (P1) | todos |
| `antecedencia_min` | `30` | 0–1440 (P3) | todos |
| `horizonte_dias` | `30` | 1–365 (P3) | todos |
| `whatsapp_avisos` | `iniciou,concluiu` | subconjunto de `iniciou`, `concluiu`, `entrega`, separados por vírgula (o `PATCH` só aceita esses 3; a leitura ainda tolera os 5 tipos de `mensagens_bot.tipo`) | admin |
| `pix_chave` | vazio | normalizada pelo tipo (celular E.164, e-mail minúsculo, CPF/CNPJ só dígitos, aleatória UUID minúsculo); vazio = sem PIX | admin (o cliente só a vê dentro da mensagem do bot) |
| `pix_tipo` | vazio | `celular`, `email`, `cpf_cnpj` ou `aleatoria` | admin |
| `pix_nome` | vazio | nome de quem recebe, 2 a 80 caracteres (obrigatório com chave) | admin |

As chaves do PIX ficam em `CONFIGURACOES_PIX`, separadas de `CONFIGURACOES_PADRAO`; as duas entram nos dados iniciais da v1.

---

## 10. API REST /api/v1

### 10.1 Convenções

- JSON em tudo (exceto SSE). Datas em ISO UTC na API; o front formata para Recife.
- Listas: `GET` com filtros na query; respostas `{"itens": [...]}` (permite paginação depois).
- Escrita exige `Content-Type: application/json`.
- **Erro padrão**:

  ```json
  {"erro": {"codigo": "horario_lotado", "mensagem": "Esse horário não tem mais vagas"}}
  ```

  `codigo` é estável (o front decide por ele); `mensagem` vai para a tela. Só o **422** acrescenta
  `"detalhes": [{"campo": "body.placa", "mensagem": "..."}]` (da validação do Pydantic ou de um
  `ErroApp(..., detalhes=[...])`, como o `previsao_incompleta`, cujo `campo` é `vagas` ou `servicos.{id}.duracao_min`).

| Status | Uso | Códigos típicos |
|---|---|---|
| 200 | Leitura ou alteração com corpo | |
| 201 | Criado (`POST`) | |
| 204 | Sem corpo (logout) | |
| 401 | Sem sessão, sessão expirada ou usuário desativado; login errado | `nao_autenticado`, `credenciais_invalidas` |
| 403 | Logado com papel errado; senha provisória ainda não trocada | `sem_permissao`, `troca_de_senha_obrigatoria` |
| 404 | Não existe **ou não é seu** | `nao_encontrado` |
| 409 | Conflito de estado | `status_mudou`, `transicao_invalida`, `fora_do_dia`, `antes_do_horario`, `desfazer_indisponivel`, `horario_lotado`, `vagas_cheias`, `fila_vazia`, `pedido_ativo`, `placa_ativa`, `email_em_uso`, `desativar_a_si_mesmo`, `ultimo_admin` |
| 415 | Escrita sem `Content-Type: application/json` | `tipo_nao_suportado` |
| 422 | Dados inválidos | `dados_invalidos`, `previsao_incompleta`, `pagamento_obrigatorio`, `fora_da_janela`, `fora_do_funcionamento`, `senha_atual_incorreta`, `senha_nova_igual`, `use_troca_propria` |
| 429 | Muitas tentativas de login (P4); header `Retry-After` em segundos | `muitas_tentativas` |
| 500 / 503 | Erro interno / banco fora | `erro_interno`, `erro_banco`, `banco_indisponivel`, `banco_incompleto` |

### 10.2 Rotas × papéis

Legenda: ✅ permitido · 🔸 permitido com recorte (descrito na coluna) · ❌ 403 · — sem sessão = 401.
Admin ⊇ operador em todas as rotas de operação (não nas rotas só de cliente).

| Método | Rota | Público | Cliente | Operador | Admin | Observação |
|---|---|---|---|---|---|---|
| GET | `/health` | ✅ | ✅ | ✅ | ✅ | `{"status":"ok"}` |
| GET | `/health/db` | ✅ | ✅ | ✅ | ✅ | 503 se o banco cair, faltar tabela (`banco_incompleto`) ou o pool esgotar; para conferir à mão (o Render usa `/health`, que não toca no banco) |
| GET | `/demo` | ✅ | ✅ | ✅ | ✅ | `{ativo, contas, senha}`: com `DEMO=true`, as contas públicas e a senha para o login (5.4) |
| POST | `/sessoes` | ✅ | ✅ | ✅ | ✅ | Login. 201, grava o cookie, devolve `{usuario, destino}` |
| GET | `/sessoes/atual` | ✅ | ✅ | ✅ | ✅ | Há sessão? Sempre 200: `{autenticado, usuario}` |
| DELETE | `/sessoes/atual` | — | ✅ | ✅ | ✅ | Logout, 204 (liberada com a troca de senha pendente) |
| POST | `/usuarios` | ✅ cria cliente | ✅ cria cliente¹ | ✅ cria cliente¹ | ✅ cria cliente¹ | Cadastro público: sempre `cliente`, `papel` no corpo é ignorado; 201 já logado; 409 `email_em_uso` |
| GET | `/usuarios/eu` | — | ✅ | ✅ | ✅ | Quem sou eu (dados do próprio usuário) |
| PATCH | `/usuarios/eu` | — | ✅ | ✅ | ✅ | Nome, celular e consentimento do próprio usuário |
| PATCH | `/usuarios/eu/senha` | — | ✅ | ✅ | ✅ | `{senha_atual?, senha_nova}`; `senha_atual` obrigatória só na troca voluntária; 422 `senha_atual_incorreta` / `senha_nova_igual`; encerra as outras sessões (liberada com a troca pendente) |
| GET | `/usuarios` | — | ❌ | ❌ | ✅ | `?papel=operador&ativo=` |
| POST | `/usuarios/equipe` | — | ❌ | ❌ | ✅ | Cria operador com senha provisória; 409 `email_em_uso` |
| PATCH | `/usuarios/{id}/senha` | — | ❌ | ❌ | ✅ | `{senha_provisoria}`: redefine a senha de operador ou cliente, marca a troca obrigatória e apaga todas as sessões dele; 422 `use_troca_propria` na própria conta; 404 se não existe |
| PATCH | `/usuarios/{id}` | — | ❌ | ❌ | ✅ | `{ativo}`: ativar/desativar; desativar apaga as sessões; 409 `desativar_a_si_mesmo` / `ultimo_admin` |
| GET | `/servicos` | — | 🔸 ativos | 🔸 ativos | ✅ `?incluir_inativos=true` | Ordem de `ordem`, depois nome |
| POST | `/servicos` | — | ❌ | ❌ | ✅ | |
| PATCH | `/servicos/{id}` | — | ❌ | ❌ | ✅ | Nesta versão só `{duracao_min}` (5 a 240; outro campo → 422), com uma linha em `servicos_historico` se mudou. Nome, preço, ativo e ordem entram no PR do painel. 404 se não existe. Depois confere o interruptor da previsão (seção 8). A tela do admin salva pelo `PATCH /configuracoes` |
| GET | `/horarios-disponiveis` | — | ✅ | ✅ | ✅ | `?data=AAAA-MM-DD` → `{data, capacidade, horarios, motivo}` (6.5); roda a varredura |
| GET | `/atendimentos` | — | 🔸 só os próprios, o mais recente primeiro | ✅ | ✅ | Equipe: `?data=&status=` (`status` repetível), na ordem da agenda; `?ativo=` nos dois; `?placa=` (só equipe; cliente → 403) busca parte da placa nos atendimentos **de hoje**, ignorando maiúsculas, hífen e espaço (sem letra nem número → 422 no campo `query.placa`). Roda a varredura |
| POST | `/atendimentos` | — | 🔸 agendamento → `agendado` | 🔸 balcão → `aguardando` | 🔸 balcão | Cliente: `{servico_id, data, horario, placa, modelo, avisar_whatsapp}`. Equipe: `{nome, placa, modelo, servico_id, celular?, consentimento_whatsapp?}`. Corpo do outro papel → 403. 409 `pedido_ativo`, `placa_ativa`, `horario_lotado`; 422 `fora_da_janela`, `fora_do_funcionamento` |
| GET | `/atendimentos/{id}` | — | 🔸 só o próprio | ✅ | ✅ | Outro cliente → 404. Roda a varredura |
| PATCH | `/atendimentos/{id}` | — | 🔸 próprio, remarcar em `agendado` | ❌ | ❌ | `{data, horario}`; mesmas validações do agendamento; fora de `agendado` → 409 `transicao_invalida` |
| PATCH | `/atendimentos/{id}/status` | — | 🔸 próprio: `agendado → cancelado` | ✅ tabela 6.2 | ✅ | `{status, status_atual?, forma_pagamento?}`; 403/409/422 conforme 6.2; `aguardando → em_lavagem` dá 409 (use `/fila/proximo`); `em_lavagem → aguardando`, `concluido → em_lavagem` e `entregue → concluido` são os desfazer do Iniciar, do Concluir e da entrega; `→ entregue` exige `forma_pagamento` (422 `pagamento_obrigatorio`). A resposta tem também `entregue_em`, `forma_pagamento` e, só na entrega do balcão, `mensagem_entrega` (o texto para copiar) |
| GET | `/fila` | — | 🔸 `{visao: "cliente", meu: {atendimento_id, status, posicao, previsto, minutos_restantes, atrasado} \| null, previsao_ativa}`: só o próprio pedido ativo (`posicao` só em `aguardando`; previsão só em `aguardando` e `em_lavagem`), nada de outro cliente | ✅ `{visao: "equipe", ordem: [{posicao, motivo, atendimento, previsto, atrasado}], em_lavagem: [atendimento + previsto, atrasado], concluidos: [atendimento + valor_a_cobrar_centavos] (todo concluído ainda não entregue, de qualquer dia, o mais recente primeiro), vagas, prioridade_n, previsao_ativa}` | ✅ | Ordem de `calcular_ordem_da_fila` (seção 7) e previsão de `calcular_previsao` (seção 8); com a previsão desligada, os campos da previsão vêm nulos. Confere o desligamento automático |
| POST | `/fila/proximo` | — | ❌ | ✅ | ✅ | "Iniciar lavagem": `{atendimento_id_esperado?}`; inicia o 1º da ordem (`transacao_imediata`) e devolve o atendimento; 409 `fila_vazia` / `vagas_cheias` / `status_mudou` (o 1º não é o esperado) |
| GET | `/mensagens` | — | 🔸 chat do próprio atendimento ativo; sem ele, o do último atendimento se foi entregue | ❌ | ❌ | `{itens: [{id, atendimento_id, tipo, texto, criado_em, pix: {chave, tipo, nome} \| null, com_pix, retirada}]}`, da mais antiga para a mais nova; as retiradas vêm com `retirada: true`, `texto: null` e `pix: null` (sem o texto original nem a chave; `com_pix` diz se ela levou PIX); sem pedido ativo, as do atendimento mais recente da conta **se ele foi entregue** (o agradecimento fica visível até o cliente agendar de novo); senão, lista vazia. A equipe não lê o chat: o "Copiar mensagem" do balcão vem na resposta da entrega (`mensagem_entrega`) |
| GET | `/eventos` | — | 🔸 visão do cliente | ✅ visão da operação | ✅ | SSE (seção 11): `estado`, `fila`, `mensagem`, `mensagem_retirada` e `ping` |
| GET | `/acompanhar/{token}` | ✅ pelo token | ✅ | ✅ | ✅ | Página pública de acompanhamento (seção 12.6): só primeiro nome, veículo, tipo, status, posição, previsão e horários. Inválido ou expirado → 404; limite por IP → 429 |
| GET | `/acompanhar/{token}/eventos` | ✅ pelo token | ✅ | ✅ | ✅ | SSE público só daquele atendimento (`acompanhamento`, `ping`) |
| GET | `/webhooks/whatsapp` | ✅ token de verificação | — | — | — | Verificação da Meta (`hub.challenge`); token errado → 403 |
| POST | `/webhooks/whatsapp` | ✅ assinatura | — | — | — | Status das mensagens (seção 12.4); `X-Hub-Signature-256` errada → 401 |
| GET | `/historico/atendimentos` | — | ❌ | ❌ | ✅ | `?de=&ate=` (regras do relatório: até 31 dias, sem nenhum = hoje), `status` (repetível), `servico_id`, `operador_id` (quem iniciou, concluiu ou entregou), `busca` (parte da placa ou do nome, sem diferença de acento; até 60 caracteres), `pagina` (≥ 1) e `por_pagina` (1–100, padrão 20) → `{itens, total, pagina, por_pagina}`, o mais recente primeiro (seção 10.4) |
| GET | `/historico/atendimentos/{id}` | — | ❌ | ❌ | ✅ | O atendimento com `eventos` (quem fez cada etapa, inclusive os desfazer) e `avisos` (WhatsApp, sem o telefone), em ordem; 404 se não existe |
| GET | `/historico/configuracoes` | — | ❌ | ❌ | ✅ | `?de=&ate=&pagina=&por_pagina=`: `configuracoes_historico` e `servicos_historico` numa lista só, a mais recente primeiro; `usuario: null` é o sistema, com o `motivo` |
| GET | `/historico/notificacoes` | — | ❌ | ❌ | ✅ | `?de=&ate=&status=&tipo=&pagina=&por_pagina=` (`status` repetível): os avisos do WhatsApp com status, motivo e tentativas, sem o telefone |
| GET | `/relatorios` | — | ❌ | ❌ | ✅ | `?de=AAAA-MM-DD&ate=AAAA-MM-DD` (dias de Recife, inclusive; sem os dois, hoje; com um só, aquele dia; no máximo 31 dias; `de > ate`, mais de 31 dias ou data inválida → 422 `dados_invalidos` no campo `query.de`/`query.ate`): `{de, ate, totais, por_dia, por_tipo, por_forma, tempos_min, por_operador}` (seção 10.3) |
| GET | `/configuracoes` | — | 🔸 públicas | 🔸 públicas + `prioridade_n` | ✅ todas + `pendencias_previsao: [{campo, mensagem}]` + `pix_chave`, `pix_tipo`, `pix_nome` + `modelo_iniciou` (o texto "iniciou" de `config/mensagens-bot.json`, para a prévia) + `whatsapp_avisos` e `whatsapp_modo` (`cloud_api` ou `console`) | Tabela 9.2, coluna "Quem lê". Valor inválido no banco cai no padrão (e vai para o log). Confere o desligamento automático da previsão |
| PATCH | `/configuracoes` | — | ❌ | ❌ | ✅ | Nesta versão `{vagas?, prioridade_n?, previsao_ativa?, duracoes?, pix_chave?, pix_tipo?, pix_nome?, whatsapp_avisos?}` (`prioridade_n`: 1 a 10, o N da fila da seção 7; fora disso → 422 no campo `body.prioridade_n`; mudar vagas, N ou o interruptor avisa a fila no tempo real) (`whatsapp_avisos`: lista de `iniciou`, `concluiu`, `entrega`, que substitui a anterior) (PIX validado pelo tipo: celular E.164, e-mail, CPF ou CNPJ com dígitos verificadores, aleatória no formato UUID; erro → 422 `dados_invalidos` no campo `body.pix_chave`, `body.pix_tipo` ou `body.pix_nome`; trocar só o tipo confere a chave guardada; chave vazia tira o PIX) (vagas 1 a 20; `duracoes` = `{"<id do tipo>": 5 a 240}`, tipo inexistente → 422 no campo `body.duracoes.<id>`; outra chave → 422 `dados_invalidos`), tudo numa transação: um valor inválido e nada é gravado. Ligar sem tudo preenchido → 422 `previsao_incompleta` com as pendências em `detalhes`. Cada chave alterada grava uma linha em `configuracoes_historico` (valor anterior, novo, quem e quando), na mesma transação. Devolve o mesmo corpo do GET |

¹ Quem já está logado e chama `POST /usuarios` cria outra conta de cliente, como um visitante
(e a sessão passa a ser a da conta nova). O front não oferece isso; a regra só garante que o papel
nunca vem do corpo.

**O que mudou nas rotas de usuário no PR "autenticação e perfis", e por quê:**

| Antes | Agora | Motivo |
|---|---|---|
| `GET /sessoes/atual` (quem sou eu, com login) | `GET /usuarios/eu` (com login) e `GET /sessoes/atual` **pública** (há sessão?) | Os dados são do usuário; `GET`/`PATCH /usuarios/eu` ficam juntos. A rota pública evita o 401 no console das telas públicas |
| `POST /usuarios` com sessão de admin cria operador | `POST /usuarios/equipe` | Um caminho só para cada coisa: `POST /usuarios` é sempre o cadastro público de cliente, sem depender de quem chama |
| `GET`/`PATCH /usuarios/{id}` para o próprio usuário | `GET`/`PATCH /usuarios/eu`; `/usuarios/{id}` só para o admin | O próprio usuário não precisa saber o seu id; o admin usa o id da lista da equipe |
| Troca de senha em `PATCH /usuarios/{id}` | `PATCH /usuarios/eu/senha` | Rota própria: confere a senha atual, conta no limite da P4 e encerra as outras sessões |
| — | **403** `troca_de_senha_obrigatoria`; **422** `senha_atual_incorreta`, `senha_nova_igual` | Senha provisória do operador e regras da troca (seção 5.1) |
| — | `PATCH /usuarios/{id}/senha` e **422** `use_troca_propria` | Recuperação de acesso pelo admin, enquanto não há "Esqueci minha senha" (seção 5.1) |
| — | **415** `tipo_nao_suportado` | Escrita sem `Content-Type: application/json` (CSRF, seção 5.2) |
| — | **409** `desativar_a_si_mesmo`, `ultimo_admin` | Regras de 5.1 com código estável para o front |

**O que mudou nas rotas de atendimento no PR "agendamento e check-in", e por quê:**

| Antes | Agora | Motivo |
|---|---|---|
| Operador e admin remarcam; `PATCH /atendimentos/{id}` muda data, horário e tipo | Só o cliente dono remarca, e só data e horário | Pedido do PR: remarcar é decisão de quem vai trazer o carro. O tipo muda cancelando e agendando de novo; a equipe cancela quando o cliente pede |
| Admin cria agendamento e balcão | Admin e operador só cadastram balcão (o corpo de agendamento dá 403) | O admin não tem pedido próprio (5.3); agendar pelo app é do cliente |
| `PATCH .../status` com `{status, forma_pagamento?}` | Também `status_atual?` | Distingue "outra pessoa mexeu" (`status_mudou`) de "transição impossível" (6.3) |
| — | **409** `fora_do_dia` | Check-in e não compareceu manual só no dia agendado |
| — | **409** `antes_do_horario` | Não compareceu manual só a partir do horário marcado (auditoria de UX: a ação não tem volta) |
| — | `aguardando → agendado` e **409** `desfazer_indisponivel` | Desfazer o "Chegou" na linha errada (só app, antes de lavar, até 2 min; 6.2) |
| — | `GET /configuracoes` (só leitura) | A tela do cliente monta os botões de data com `dias_semana`, `antecedencia_min` e `horizonte_dias`; a escrita continua no PR 10 |
| Tarefa `asyncio` a cada 60 s para o não compareceu | Varredura nas leituras (6.4) | Sem tarefa em segundo plano: o Render free dorme e o teste com relógio fixo fica simples |

**O que mudou no PR "fila com prioridade", e por quê:**

| Antes | Agora | Motivo |
|---|---|---|
| `calcular_ordem_da_fila(aguardando, ultimos_iniciados_hoje_novos, n)` | `calcular_ordem_da_fila(aguardando, iniciados, n, agora, fuso)` devolvendo `Posicao` com o motivo | A função filtra o "hoje" de Recife: a virada do dia fica testável sem banco, e a tela mostra por que cada um está na posição |
| — | `concluido → em_lavagem` (desfazer o Concluir) | O "Concluir" vai avisar o cliente no PR do SSE: o engano precisa ter volta (2 min) |
| — | `em_lavagem → aguardando` (desfazer o Iniciar) | Auditoria de UX: a ação principal da tela não tinha volta; o carro errado na vaga é corrigível em 2 min, na mesma posição |
| — | `GET /atendimentos?placa=` | Busca por placa na operação (estava na seção 19) |
| — | `iniciado_em` e `concluido_em` na resposta do atendimento | "Lavando há 12 min" e "Pronto às 10:45" |
| Front atualizava a cada 30 s | 15 s, só com a aba do navegador visível | Até o SSE do PR 7, que vai substituir o polling |

**O que mudou no PR "tempo previsto", e por quê:**

| Antes | Agora | Motivo |
|---|---|---|
| `calcular_previsao` num módulo `previsao/` | `modulos/fila/previsao.py` | Pedido do PR: no mesmo módulo da fila, que dá a ordem que ela usa |
| `PATCH /servicos/{id}` com nome, preço, minutos, ativo e ordem | Só `duracao_min` (5 a 240) | Pedido do PR: preço e ativo ficam para o painel do admin |
| `PATCH /configuracoes` com todas as chaves | Só `vagas`, `previsao_ativa` e `duracoes` (os tempos dos tipos) | O "Salvar" do tempo previsto grava tudo numa transação; as outras chaves entram com as suas telas no painel do admin |
| — | Tabela `servicos_historico` (migração v8) | Histórico do tempo de cada tipo; `configuracoes_historico.chave` tem chave estrangeira para `configuracoes` |
| Fórmula do "balde" | Simulação das vagas | Decisão de 28/11/2026: o 1º com vaga livre não espera, e um atrasado não adianta quem está atrás (seção 8) |
| — | `pendencias_previsao` no `GET /configuracoes` do admin | A tela diz o que falta antes de tentar ligar |
| — | `previsao_ativa`, `previsto`, `atrasado` e (cliente) `minutos_restantes` em `GET /fila` | O tempo previsto (seção 8) |
| — | Coluna `configuracoes_historico.motivo` (migração v7) | Registrar o "desligada automaticamente", feito pelo sistema |
| `ErroApp` sem `detalhes` | `ErroApp(..., detalhes=[...])` | O 422 `previsao_incompleta` leva a lista do que falta no formato de sempre |

**O que mudou no PR "tempo real e chatbot", e por quê:**

| Antes | Agora | Motivo |
|---|---|---|
| Front buscava a fila a cada 15 s | SSE em `GET /eventos` (seção 11); a busca periódica fica só como plano B, a cada 30 s, enquanto o SSE está desconectado | Pedido do PR: tempo real |
| `GET /fila` montava a resposta na rota | `fila/servico.py`: `montar_estado` (uma leitura) + `visao` (por papel) | O SSE e o `GET /fila` usam a mesma função: o evento `fila` tem exatamente o corpo do `GET /fila` |
| `ConexaoDep` fechava no fim da requisição | `Depends(get_conexao, scope="function")`: fecha quando a rota termina | Numa resposta em streaming, a conexão ficaria aberta enquanto o SSE durasse |
| `config/mensagens-bot.json` com 4 tipos (`agendado`, `check_in`, `iniciou`, `concluiu`) | Só `iniciou` e `concluiu` | Pedido do PR: o bot fala só quando a lavagem começa e quando termina; agendamento e check-in não geram mensagem |
| Variáveis `{nome} {placa} {modelo} {tipo_lavagem} {previsao}` | + `{valor}` e `{pix}` | A mensagem do início já diz quanto pagar e para qual chave |
| — | Chaves `pix_chave`, `pix_tipo`, `pix_nome` (v9) no `PATCH /configuracoes` | O PIX do lava-jato, cadastrado pelo admin, com histórico |
| — | `mensagens_bot.retirada_em` e os dados do PIX usados (v9) | Desfazer o Iniciar ou o Concluir retira a mensagem; o "Copiar chave PIX" não muda se a chave trocar |
| `GET /mensagens` também para a equipe | Só o cliente, no próprio atendimento ativo | A leitura da equipe ("Copiar mensagem") vem com a entrega no PR 9 |
| — | Variável `MENSAGENS_BOT` | Caminho do arquivo de textos (no Docker, `/app/config/mensagens-bot.json`) |
| `POST /fila/proximo` sem corpo | `{atendimento_id_esperado}`: o 1º da ordem precisa ser o carro que o operador viu; senão 409 `status_mudou` e nada muda | Com o tempo real, o "Próximo da fila" pode mudar no instante do toque; o operador iniciaria um carro que não viu |
| Mensagem retirada sumia do chat | `GET /mensagens`, o `estado` e o evento `mensagem_retirada` trazem a retirada com `retirada: true` (sem texto nem PIX) e `com_pix` | O cliente pode já ter pago: a tela diz "Esta mensagem foi cancelada pelo lava-jato." e "Se você já fez o PIX, avise no balcão." |
| — | `GET /configuracoes` (admin) traz `modelo_iniciou` | A prévia do PIX mostra a mensagem de início inteira e avisa quando o texto não tem `{pix}` |
| Ping `: ping` (comentário) | `event: ping` com `data: {}` | O navegador não repassa comentários ao app; com o evento, o front percebe a conexão que morreu calada (45 s sem nada → reconecta) |

**O que mudou no PR "entrega e agradecimento", e por quê:**

| Antes | Agora | Motivo |
|---|---|---|
| `concluido → entregue` planejado | Na tabela, com `forma_pagamento` obrigatória (422 `pagamento_obrigatorio`) | A entrega fecha o atendimento e registra como foi pago |
| — | `entregue → concluido` (desfazer a entrega, 2 min) | Mesmo padrão dos outros desfazer: a entrega avisa o cliente, então o engano precisa ter volta |
| `GET /fila`: `concluidos` só de hoje | Todo `concluido` ainda não entregue, de qualquer dia, com `valor_a_cobrar_centavos` | O carro pronto ontem e não retirado sumia da tela (seção 19); o operador precisa do valor para cobrar (D16: só na entrega) |
| `config/mensagem-entrega.txt` separado | Chave `entrega` em `config/mensagens-bot.json`, com variáveis por chave | Um arquivo só, validado na subida; `{valor}`, `{pix}` e `{previsao}` na entrega impedem a API de subir |
| `GET /mensagens`: vazio sem pedido ativo | Também o chat do último atendimento entregue | O cliente vê o agradecimento até agendar de novo |
| Leitura da equipe em `GET /mensagens?atendimento_id=` (planejada) | `mensagem_entrega` na resposta da entrega do balcão | O operador só precisa do texto naquele momento; o chat continua só do cliente |
| `Atendimento` sem os dados da entrega | `entregue_em` e `forma_pagamento` em toda resposta de atendimento | A tela do cliente mostra quando foi entregue |

**O que mudou no PR "painel do admin" (finanças e prioridade), e por quê:**

| Antes | Agora | Motivo |
|---|---|---|
| `GET /relatorios` planejado com tempos médios de espera e lavagem | Implementado com série por dia (inclusive os dias vazios), as 4 formas sempre presentes, permanência e `tempos_min` com média **e mediana** | Pedido do PR: gráfico por dia e um tempo típico que não seja distorcido por um carro retirado no dia seguinte |
| Período sem limite | No máximo 31 dias; `de > ate` → 422 no campo `query.ate` | Pedido do PR; a série diária fica curta e a consulta, leve |
| "Por operador" pelos eventos de cada transição | O último início e a última conclusão de cada entregue | Um início desfeito não conta para quem errou |
| `prioridade_n` só lido do banco (sem escrita) | `PATCH /configuracoes` aceita `prioridade_n` (1 a 10), grava em `configuracoes_historico` e avisa a fila no tempo real | O N da fila passa a ser do admin, pela tela |

**O que mudou no PR "ao vivo e histórico", e por quê:**

| Antes | Agora | Motivo |
|---|---|---|
| `GET /eventos-atendimento?dia=&operador_id=&placa=` e `GET /notificacoes?status=&canal=&dia=` (planejadas) | `GET /historico/atendimentos` (+ `/{id}` com a linha do tempo), `/historico/configuracoes` e `/historico/notificacoes` | Pedido do PR: período de até 31 dias em vez de um dia, filtros por status, tipo e operador, busca por placa **ou nome** e paginação no servidor; a linha do tempo de cada atendimento junta eventos e avisos |
| `POST /notificacoes/{id}/reenvio` (planejada) | Fora desta versão | Decisão do dono do produto: fica nas pendências (seção 19) |
| Aba Ao vivo com rota própria (planejada) | Sem rota nova: o SSE de `/eventos` (só enquanto a aba está aberta), `GET /atendimentos?data=` e `GET /relatorios` de hoje | O admin já recebia a fila completa pelo hub; cada evento `fila` também pede de novo os números de hoje |
| Abas do `/admin` sem URL | `/admin?aba=ao-vivo\|historico\|financas` (Configurações é o padrão, sem `aba`) | Recarregar ou mandar o link abre a mesma aba |
| — | Sem índice novo nem migração | O período tem no máximo 31 dias e os índices de `data_agendada`, `atendimento_eventos(atendimento_id, em)`, `*_historico(alterado_em)` e `notificacoes(atendimento_id, id)` já cobrem as leituras; os avisos de um período são centenas de linhas |

### 10.3 Relatórios (admin)

`GET /relatorios` (`modulos/relatorios/`: `periodo.py` puro, `servico.py` com as duas leituras e as contas
em Python). Os números financeiros **só** saem nesta rota.

- **O que conta**: só `status = 'entregue'`, pelo dia de `entregue_em` em Recife. O intervalo é
  `[de 00:00, ate+1 00:00)` de Recife, convertido para UTC em Python (uma entrega às 23:30 de Recife,
  02:30 UTC do dia seguinte, conta no dia de Recife). `concluido` sem entrega **não** entra: o pagamento só é
  registrado na entrega. Desfazer a entrega limpa `entregue_em`, e o atendimento sai do relatório sozinho.
- **Valor**: o `preco_centavos` **gravado no atendimento** quando ele foi criado (agendamento pelo app ou
  balcão). Mudar o preço de um tipo não muda o faturamento do passado; se o preço mudar entre agendar e
  entregar, vale o da hora do agendamento (o mesmo `valor_a_cobrar_centavos` que o operador cobra na entrega).
- **Período**: no máximo 31 dias; sem `de` nem `ate`, hoje; com um só, aquele dia. `de > ate`, mais de 31 dias
  ou data inválida → **422** `dados_invalidos`, com `detalhes` no campo `query.de` ou `query.ate`.
- **Resposta** (centavos inteiros; a formatação em R$ é do front):

  ```
  {de, ate,
   totais: {faturamento_centavos, atendimentos, ticket_medio_centavos},
   por_dia: [{data, faturamento_centavos, atendimentos}],          # todos os dias, inclusive os sem atendimento
   por_tipo: [{servico_id, nome, atendimentos, faturamento_centavos}],   # maior faturamento primeiro
   por_forma: [{forma, atendimentos, faturamento_centavos}],       # sempre as 4: pix, dinheiro, debito, credito
   tempos_min: {espera, lavagem, permanencia: {media, mediana}},   # minutos inteiros; null sem atendimentos
   por_operador: [{usuario_id, nome, iniciados, concluidos}]}      # quem mais fez primeiro
  ```

- **Ticket médio** = faturamento ÷ quantidade, arredondado para o centavo mais próximo (0 sem atendimentos).
- **Por tipo**: agrupa por `servico_id`; o nome é o `servico_nome` gravado (o da entrega mais recente do
  período), então renomear um tipo não reescreve o passado.
- **Tempos** (dos entregues do período): espera = `iniciado_em − chegada_em`; lavagem =
  `concluido_em − iniciado_em`; permanência = `entregue_em − chegada_em`. Média e **mediana**
  (`statistics.median`), arredondadas para minutos inteiros. A tela destaca a mediana ("tempo típico"): ela não
  é puxada por casos extremos, como o carro que fica pronto num dia e é retirado no outro. Os desfazer limpam
  as colunas, então elas guardam o que valeu.
- **Por operador**: para cada atendimento entregue do período, o **último** evento `aguardando → em_lavagem`
  (quem iniciou) e o último `em_lavagem → concluido` (quem concluiu). Um início desfeito e refeito por outra
  pessoa conta só para quem refez. O admin aparece se ele mesmo operou.

### 10.4 Histórico (admin)

`modulos/historico/` (`servico.py` com as leituras, `rotas.py`). Só leitura: o modo demonstração não bloqueia nada.

- **Período**: as mesmas regras do relatório (`completar_periodo` e `problema_do_periodo` em
  `relatorios/periodo.py`). Atendimentos pelo **dia do atendimento** (`data_agendada`; no balcão é o dia da
  chegada); mudanças e avisos pelo **instante** (`alterado_em`, `criado_em`), com o período de Recife convertido
  para UTC (`intervalo_em_utc`: um aviso às 23:30 de Recife é daquele dia).
- **Paginação**: `pagina` começa em 1, `por_pagina` de 1 a 100 (padrão 20). `total` conta tudo que passa nos
  filtros (uma consulta de contagem e outra com `LIMIT/OFFSET`); depois da última página, `itens` vem vazia.
- **Ordem**: atendimentos por dia e depois chegada (ou horário, ou criação), o mais recente primeiro; mudanças e
  avisos pelo instante, o mais recente primeiro.
- **Busca**: parte do nome sem diferença de maiúsculas e acentos (o acento sai no Python, `unicodedata`, e no
  SQL com `translate`, sem extensão no banco) **ou** parte da placa (`trecho_de_placa`: hífen e espaço não
  importam). `%` e `_` digitados são texto, não curinga.
- **Operador**: atendimentos com algum evento dele levando a `em_lavagem`, `concluido` ou `entregue`.
- **Linha do tempo**: os eventos com o nome de quem fez (`null` = o sistema, como o não compareceu automático) e o
  `detalhe` (posição e motivo da fila no início, forma de pagamento na entrega, data e horário da remarcação);
  os avisos do WhatsApp do atendimento com status e motivo. Nunca o telefone.
- **Mudanças**: `configuracoes_historico` e `servicos_historico` (tempo de cada tipo) num `UNION ALL`, com
  `id` `c<n>` ou `s<n>`; os valores vêm como foram gravados (texto) e a tela os traduz ("Ligado", "30 min",
  "seg, ter", "Lavagem iniciada").

---

## 11. Tempo real (SSE)

Código: `modulos/tempo_real/` (`hub.py`, `estado.py`, `rotas.py`).

- `GET /api/v1/eventos`: logado, qualquer papel, autenticação pelo cookie de sessão (`usuario_logado`; sem
  sessão → 401). Cabeçalhos `Content-Type: text/event-stream`, `Cache-Control: no-cache`,
  `X-Accel-Buffering: no`; **sem GZip** (não há `GZipMiddleware`: ele seguraria os eventos no buffer).
- Rota `async`. Ao conectar: `retry: 3000`, depois `event: estado` com a visão inicial daquele usuário, lida em
  thread (`anyio.to_thread.run_sync`) com uma conexão de banco aberta e fechada na hora. Enquanto espera os
  avisos, **nenhuma conexão de banco fica aberta** (por isso `ConexaoDep` usa `scope="function"`).
- A cada **20 s** sem evento, confere a sessão (em thread) e manda o evento `ping` (`data: {}`: um evento de verdade, para o
  front perceber uma conexão que morreu calada). Sessão vencida ou
  apagada, usuário desativado ou com troca de senha pendente → a conexão é encerrada. Desativar o usuário, o
  admin redefinir a senha, a troca da própria senha (fecha as outras sessões) e o logout encerram na hora
  (`hub.encerrar_usuario` / `hub.encerrar_sessao`).
- Desconexão: o Starlette cancela o gerador quando o navegador fecha; o `finally` tira a conexão do hub.
- **Hub em memória**: uma `asyncio.Queue` por conexão. O loop do servidor é guardado no `lifespan`
  (`hub.iniciar`); as rotas síncronas rodam em threads e publicam com `loop.call_soon_threadsafe`.
  **Exige 1 processo** (`uvicorn --workers 1`, como no Dockerfile): com mais, um aviso não chegaria às
  conexões do outro processo.
- Publicação **depois do commit** de toda escrita que muda a fila ou a visão do cliente: agendar, remarcar,
  cancelar, check-in e desfazer, não compareceu (manual e a varredura automática, quando marca alguém), iniciar e
  desfazer, concluir e desfazer, entregar e desfazer, balcão, `PATCH /configuracoes` com vagas, previsão ou tempos e
  `PATCH /servicos/{id}`.
- Cada aviso de fila recalcula o estado **uma vez** (`montar_estado`, numa thread) e cada conexão recebe a
  sua visão (`visao`): o cliente só o próprio atendimento, com posição e previsão, **nunca** dados de outro
  cliente; operador e admin a fila completa, no **mesmo formato do `GET /fila`** (o operador sem preço, D16).
  Avisos que chegam durante um cálculo são juntados num só.

| Evento | Para quem | Dados |
|---|---|---|
| `estado` | todos, ao conectar | `{fila: <corpo do GET /fila>}`; o cliente recebe também `mensagens` (o chat do atendimento ativo, com as retiradas marcadas) |
| `fila` | todos (recortado) | a fila mudou: o corpo do `GET /fila` daquela conexão |
| `mensagem` | só o dono | nova mensagem do bot, no formato do `GET /mensagens` |
| `mensagem_retirada` | só o dono | a mesma mensagem no formato de retirada (`retirada: true`, sem texto nem PIX): no chat, vira "Esta mensagem foi cancelada pelo lava-jato." |
| `ping` | todos | `{}` a cada 20 s sem eventos; o front reconecta depois de 45 s sem nada |

A aba **Ao vivo** do admin usa a mesma conexão (o `useTempoReal` monta só enquanto a aba está aberta). Para a
equipe, cada `fila` também invalida no front a agenda do dia e `['relatorios']`: só as consultas na tela buscam
de novo, então os números de hoje (entregas, faturamento e espera típica) acompanham as entregas sem rota nova.

Ao reconectar, o front recebe o `estado` de novo (não precisa de `Last-Event-ID`). Em `visibilitychange`
(aba voltou), o front força a reconexão.

Testes (`tests/test_tempo_real.py`): o hub (entrega só ao dono, um cálculo por aviso, publicar de outra
thread, desinscrever e encerrar); `/eventos` com httpx `AsyncClient` e um `ASGITransport` que entrega o corpo
aos pedaços (`tests/sse.py`: o do httpx junta a resposta inteira, e um SSE não termina), com o lifespan no
loop do teste e o relógio fixo: cabeçalhos e estado inicial, 401 sem sessão, operador com a fila completa
igual ao `GET /fila`, cliente A sem nada do cliente B, posição e mensagem retirada, histórico ao reconectar,
ping, sessão expirada, usuário desativado, logout e desconexão.

---

## 12. Notificações: chat, WhatsApp e console

Guia de configuração (app na Meta, templates, webhook, teste local): [`docs/WHATSAPP.md`](WHATSAPP.md).

| Canal | Quando | Como |
|---|---|---|
| `chat` | Sempre que há conta (o balcão grava e não mostra, D10) | Grava em `mensagens_bot` na transação da mudança de status e publica `event: mensagem` no SSE depois do commit |
| WhatsApp, modo console | **Padrão** (`WHATSAPP_ATIVO=false`) | `ProvedorConsole`: escreve no log; a notificação fica `registrada` e o operador envia pelo `wa.me` |
| WhatsApp, Cloud API | `WHATSAPP_ATIVO=true` (exige a verificação da empresa na Meta) | `ProvedorCloudApi`: `POST https://graph.facebook.com/{WHATSAPP_VERSAO_API}/{WHATSAPP_PHONE_NUMBER_ID}/messages` com `type: template` (httpx2 assíncrono, timeout de 10 s) |

Módulo `modulos/notificacoes`: `telefone.py` (E.164 sem o "+", só celular brasileiro), `templates.py` (parâmetros e
payload), `provedores.py` (interface `ProvedorWhatsApp` e os dois provedores), `outbox.py`, `envio.py`
(`Despachante`) e `rotas.py` (webhook).

### 12.1 Outbox

- A linha em `notificacoes` nasce **na mesma transação** da mudança de status (iniciar, concluir, entregar): se a
  mudança falhar, a notificação some junto. Aviso desligado pelo admin (`whatsapp_avisos`) não grava linha.
- Sem consentimento, sem celular ou celular que não é brasileiro → `ignorada`, com o motivo em `erro_codigo`
  (`sem_consentimento`, `sem_celular`, `celular_invalido`) e `erro`.
- Desfazer a ação antes do envio → a `pendente` vira `ignorada` (`acao_desfeita`). O que já saiu não volta.
- Status: `pendente` → `registrada` (console) ou `enviada` → `entregue` → `lida`; `falhou` e `ignorada` são finais.

### 12.2 Envio

- `BackgroundTasks` da rota, **depois** do commit, no mesmo processo (o worker único do SSE). A resposta ao
  operador não espera a Meta.
- Até 3 novas tentativas (2 s, 10 s, 30 s) para 429, 5xx, timeout, rede e os limites de taxa da Meta (130429,
  131048, 131056). Outros 4xx falham na hora, com o código e a mensagem da Meta.
- **131031** (conta bloqueada, comum sem a verificação da empresa): falha definitiva com "Conta do WhatsApp Business
  bloqueada: verifique a empresa na Meta" e um aviso no log uma vez por processo.
- Destino: o `wa_id` de `whatsapp_contatos`, senão o telefone. A Meta pode identificar o celular **sem o 9**
  depois do DDD (`5581900000042` → `558100000042`): o `wa_id` da resposta (`contacts`) ou do webhook
  (`recipient_id`) é guardado e usado nos envios seguintes.
- Na subida, as `pendente` criadas há menos de 1 h voltam para o envio.
- O token de acesso nunca vai para o log; o console mostra só os 4 últimos dígitos do número.

### 12.3 Templates (utilidade, `pt_BR`)

| Aviso | Template | Corpo | Botão de URL (index 0) |
|---|---|---|---|
| `iniciou` | `lavagem_iniciada` | `{{1}}` primeiro nome, `{{2}}` veículo, `{{3}}` tipo de lavagem, `{{4}}` "chave PIX …" ou "é só pagar na retirada, no balcão" | token de acompanhamento |
| `concluiu` | `lavagem_concluida` | `{{1}}`, `{{2}}`, `{{3}}`, `{{4}}` hora da conclusão (HH:MM, Recife) | token de acompanhamento |
| `entrega` | `veiculo_entregue` | `{{1}}`, `{{2}}`, `{{3}}`, `{{4}}` chegada, `{{5}}` entrega | — |

`whatsapp_avisos` (seção 9.2): `iniciou,concluiu` a partir da v10; a entrega vem desligada. O admin liga e desliga
cada um pelo `PATCH /configuracoes` (`whatsapp_avisos: [...]`, só admin) e vê `whatsapp_modo` no `GET`.

### 12.4 Webhook (`/api/v1/webhooks/whatsapp`, público)

- `GET`: `hub.mode=subscribe` e `hub.verify_token` igual a `WHATSAPP_TOKEN_VERIFICACAO` (comparação em tempo
  constante) → devolve `hub.challenge`; senão 403.
- `POST`: `X-Hub-Signature-256` = HMAC-SHA256 do corpo **bruto** com `WHATSAPP_SEGREDO_APP` (tempo constante);
  ausente ou errada → 401. Atualiza pelo `wamid` (`sent` → enviada, `delivered` → entregue, `read` → lida,
  `failed` → falhou com o erro). Idempotente: o status só avança. Responde 200 e avisa a fila no SSE.

### 12.5 Tela do operador

Os carros em lavagem e prontos trazem `whatsapp` (status, motivo e o texto da última mensagem de andamento, com o
link) e a fila traz `whatsapp_modo`. O card mostra ícone + texto (relógio = enviando, ✓ enviado, ✓✓ entregue, ✓✓
azul lido, ⚠ não enviado com o motivo visível e no tooltip, "Modo teste: envie pelo botão" no console).
**Enviar pelo WhatsApp** (`wa.me` com o texto e o link) aparece sempre no modo console e, na Cloud API, só em
`falhou`/`ignorada`; nos dois casos **só** com consentimento e celular.

### 12.6 Página pública de acompanhamento

- Token `secrets.token_urlsafe(16)` em `atendimentos.token_acompanhamento` (índice único), criado no check-in e no
  cadastro do balcão; desfazer o check-in mantém o token. Link: `{URL_SITE}/acompanhar/{token}`.
- `GET /acompanhar/{token}` (público): só primeiro nome, veículo, tipo de lavagem, status, posição, previsão (se
  ligada) e os horários de chegada, início e conclusão. Nunca telefone, e-mail, valores nem outro cliente.
  `Cache-Control: no-store` e `Referrer-Policy: no-referrer`.
- Expira 24 h depois da entrega (ou do cancelamento / não comparecimento). Inválido ou expirado → o mesmo 404.
- Limite por IP em memória: 60 requisições por minuto e 20 tokens errados em 10 min → 429.
- `GET /acompanhar/{token}/eventos`: SSE público, inscrito só naquele atendimento (`event: acompanhamento`).
- Front `/acompanhar/:token`: linha do tempo, status em destaque, posição e previsão, reconexão automática e o
  convite "Gostou? Crie sua conta e agende a próxima lavagem".

Celular: o front aceita `(81) 99999-9999`; o back normaliza para **E.164** (`+5581999999999`,
DDI 55 quando não informado) e recusa o que não for válido (422).

---

## 13. Mensagens do bot e de entrega

Um arquivo só, `config/mensagens-bot.json`, com **somente** três chaves e as variáveis permitidas **por chave**
(`VARIAVEIS_POR_TIPO` em `mensagens/textos.py`):

| Chave | Quando nasce | Variáveis permitidas |
|---|---|---|
| `iniciou` | `POST /fila/proximo` | `{nome} {placa} {modelo} {tipo_lavagem} {valor} {previsao} {pix} {link} {hora}` |
| `concluiu` | `em_lavagem → concluido` | `{nome} {placa} {modelo} {tipo_lavagem} {valor} {previsao} {pix} {link} {hora}` |
| `entrega` | `concluido → entregue` | **Somente** `{nome} {modelo} {placa} {tipo_lavagem} {data_entrada} {data_saida}` |

**Agendamento e check-in não geram mensagem.** A coluna `mensagens_bot.tipo` ainda aceita `agendado` e `check_in`
(a v5 já foi aplicada e não muda), mas o app não grava esses tipos.

Textos de exemplo (o dono vai trocar):

```json
{
  "iniciou": "Olá, {nome}! A lavagem do seu {modelo} ({placa}) foi iniciada e está em andamento. {previsao}\n{pix}",
  "concluiu": "Lavagem concluída! Seu {modelo} ({placa}) está pronto. Pode vir buscar o veículo.",
  "entrega": "Olá, {nome}! 🚗✨\nSeu {modelo} ({placa}) está pronto e já foi entregue.\n\nLavagem realizada: {tipo_lavagem}\nChegada: {data_entrada}\nEntrega: {data_saida}\n\nObrigado pela preferência e volte sempre!"
}
```

- `{nome}` = `nome_cliente`; `{tipo_lavagem}` = `servico_nome`; `{valor}` = o preço daquele atendimento,
  `R$ 40,00` (pt-BR, sem depender do locale).
- `{previsao}` = "Pronto por volta de 14:35." (fuso de Recife) com a previsão ligada; vazio com ela desligada
  (ou incompleta). No "iniciou", é o término previsto do carro que acabou de ir para a vaga.
- `{pix}` = com a chave cadastrada, "Se quiser adiantar o pagamento: chave PIX <chave formatada>, em nome de
  <pix_nome> ({valor})." (celular `(81) 98888-7777`, CPF `529.982.247-25`, CNPJ `11.222.333/0001-81`, e-mail e aleatória
  como estão); sem chave, vazio.
- `{link}` = `{URL_SITE}/acompanhar/{token}` (seção 12.6); `{hora}` = a hora da conclusão (HH:MM, Recife),
  vazia antes de concluir. São o texto do modo console e do botão `wa.me` do operador.
- **Variável vazia não deixa sobra**: espaços duplicados viram um, a linha perde os espaços das pontas e uma
  linha que só tinha variáveis vazias some (sem linha em branco sobrando). Linhas em branco do próprio texto ficam.
- Substituição por **regex** (`\{palavra\}`), só nas variáveis permitidas. Nada de `str.format`: um `{` solto ou
  um `{palavra` sem fechar ficam como estão.
- `{data_entrada}` = `chegada_em` (o check-in; no balcão, o cadastro, que é a chegada) e `{data_saida}` =
  `entregue_em`, no formato `DD/MM/AAAA - HH:MM` no fuso de Recife (`formatar_data_hora`).
- **Validação na subida** (`lifespan`, `mensagens/textos.py`): arquivo lido em UTF-8; JSON inválido, chave
  faltando, chave a mais, texto vazio, variável desconhecida ou **variável de outra chave** (ex.: `{valor}`, `{pix}`
  ou `{previsao}` na `entrega`: "'entrega' não pode usar {valor} (a mensagem de entrega não fala de valor, PIX nem
  previsão); permitidas em 'entrega': ..."; `{data_saida}` no `concluiu`) → `ErroMensagensBot` com o arquivo e o que
  corrigir, e a API **não sobe**. Caminho: `MENSAGENS_BOT` (vazio = `../config/mensagens-bot.json`; no Docker,
  `/app/config/mensagens-bot.json`, copiado pelo Dockerfile e montado no docker-compose).
- **Na mesma transação** da mudança de status (seção 6.3); publicada no SSE depois do commit, só para o dono.
  Cliente de balcão: grava (`usuario_id` NULL) e não mostra (D10).
- **PIX usado no envio**: com `{pix}` no texto e uma chave cadastrada, a mensagem guarda `pix_chave`, `pix_tipo` e
  `pix_nome`. O botão "Copiar chave PIX" copia essa chave (normalizada, a que o banco do cliente aceita colar),
  mesmo que o admin troque a chave depois. O cliente só vê a chave **dentro da mensagem**; o `GET /configuracoes`
  completo continua sendo do admin.
- **Desfazer**: desfazer o Iniciar retira a última "iniciou" visível do atendimento; desfazer o Concluir, a última
  "concluiu"; desfazer a entrega, a última "entrega". Retirar é marcar `retirada_em` (não apaga do banco) e publicar `mensagem_retirada`: some do chat na
  hora. Iniciar de novo gera uma mensagem nova.
- Chave PIX (`configuracoes/pix.py`): `celular` (celular brasileiro, guardado em E.164), `email`, `cpf_cnpj`
  (CPF ou CNPJ com os dígitos verificadores conferidos, guardado só com os dígitos) e `aleatoria` (UUID). Inválida
  → 422 no campo certo. Cada mudança grava uma linha em `configuracoes_historico`.
- A entrega **nunca** mostra permanência, número do atendimento, CNPJ, valores nem forma de pagamento:
  o dicionário passado ao montador (`valores_da_entrega`) **só tem as 6 chaves**, o montador só troca as variáveis da
  entrega e a mensagem não guarda PIX. Testes em `tests/test_entrega.py` conferem as 6 chaves e o texto montado com
  cada forma de pagamento.
- **Depois da entrega**, o cliente continua vendo o chat do atendimento entregue (`GET /mensagens` e o `estado` do
  SSE) até agendar de novo. **Balcão**: a mensagem é gravada (`usuario_id` NULL), não vai para chat nenhum e volta na
  resposta da entrega (`mensagem_entrega`), para o operador copiar.
- O texto entra no front com `textContent` e `white-space: pre-line` (sem HTML).
- Testes (`tests/test_chatbot.py`, com uma cópia fixa dos textos em `conftest.py`): arquivo errado na subida
  (chave faltando, a mais, variável desconhecida, texto vazio, JSON inválido, arquivo ausente), `{` solto aceito,
  o arquivo do repositório válido, UTF-8, montagem sem sobras, `{valor}`, cada tipo de chave PIX (válida e
  inválida), 422 no campo certo, histórico, PIX só no GET do admin, mensagem só no iniciar e no concluir,
  `{previsao}` ligada e desligada, `{pix}` com e sem chave, troca da chave depois do envio, balcão, desfazer e o
  chat recortado por cliente. `tests/test_entrega.py`: entregar com cada forma, 422 sem forma, 409 fora de ordem e
  repetido, 403 do cliente, desfazer dentro e fora do prazo (e depois de o cliente agendar de novo), prontos de dias
  anteriores com o valor, agradecimento com as datas de Recife (inclusive a virada do dia UTC), texto sem valor nem
  pagamento, as 6 variáveis, variável proibida impedindo a subida, chat depois da entrega e o texto do balcão.

---

## 14. Telas

Quatro telas, **uma ação principal por tela**. Todas dentro do `LayoutBase` (faixa navy da marca,
link "Pular para o conteúdo", `<main id="conteudo">`).

| Rota | Quem | Ação principal | Conteúdo |
|---|---|---|---|
| `/login` | público | **Entrar** | Abas Entrar / Criar conta com URL própria (`/login?aba=criar`); título da tela e da aba do navegador mudam com a aba ("Acesse sua conta" / "Crie sua conta"). Entrar: e-mail (`autocomplete=username`) e senha (mostrar/ocultar); em tela larga (≥ 768 px) o e-mail recebe o foco ao abrir a tela, no celular não (o teclado não abre sozinho cobrindo a tela). Cadastro: nome, e-mail, celular (`type=tel`, `inputmode=tel`, máscara `(81) 99999-9999`, exemplo na dica e não no placeholder), senha com **checklist ao vivo** da regra (8 caracteres, letra, número), "Quero receber avisos da minha lavagem pelo WhatsApp" (**desmarcado**: consentimento explícito, seção 5.1), com a dica "Você pode mudar isso quando quiser no seu perfil.". Abaixo do botão Entrar: "Esqueceu a senha? Peça ao lava-jato para redefinir" (a redefinição pelo admin já existe). E-mail já cadastrado → erro no campo + botão **Entrar com este e-mail** (troca de aba, e-mail preenchido, foco na senha). Todos os campos com `aria-required`; erro no próprio campo (no blur e no envio, foco no primeiro inválido) e erro da API numa linha perto do botão; botão "Entrando…"/"Criando conta…" durante o envio. Logado → vai para a tela do papel |
| `/trocar-senha` | qualquer papel logado | **Salvar a senha** | Obrigatória (senha provisória do operador novo ou redefinida pelo admin): "Crie sua nova senha", diz por quê conforme o papel (operador: "a senha que você recebeu do lava-jato é provisória"; cliente: "sua senha foi redefinida pelo lava-jato") e para onde vai depois, mostra a conta (e-mail), **só Senha nova (checklist ao vivo) e Confirme a senha nova** (não pede a provisória de novo); as mensagens falam em "provisória", não em "atual"; saída: **Sair e entrar com outra conta**; o resto do app redireciona para cá e o menu do usuário fica escondido (a saída é a do formulário). Voluntária ("Trocar senha" no menu do usuário): "Trocar senha", campos Senha atual, Senha nova e Confirme, com Cancelar. Cada botão de mostrar diz qual campo revela. Mesmas regras de UX do login. Depois de trocar, aviso "Senha alterada" e a tela do papel |
| `/cliente` sem pedido | cliente | **Confirmar agendamento** | "Agendar lavagem": (1) tipo de lavagem em cartões grandes (nome, preço, tempo); (2) dia em botões dos próximos 7 dias abertos ("Hoje", "Amanhã", "sex 28/11"; o primeiro já vem escolhido; "Hoje" some quando não sobra horário); (3) horários com as vagas livres, os lotados desabilitados com "Lotado" (o cartão escolhido ganha um ícone de check, não só cor); (4) placa (máscara por posição, `inputmode=text`, `autocapitalize=characters`, `autocomplete=off`) e modelo, pré-preenchidos com os do último atendimento; (5) "Me avise no WhatsApp quando meu carro ficar pronto" (5.1); (6) resumo da escolha ("Lavagem completa · hoje, 27/11 às 13:00 · R$ 50,00") logo acima de "Confirmar agendamento". Depois de agendar: aviso "Lavagem agendada para…" e foco no título. Tipo, dia e horário são rádios nativos em cartões (Tab entra no grupo, setas escolhem, lotado fica fora). Erro de horário (409/422) explica em linguagem simples, atualiza a grade e limpa o horário escolhido |
| `/cliente` com pedido | cliente | acompanhar | Cartão com o status em linguagem simples (Agendado / Na fila), dia e hora por extenso, lavagem e preço, carro e placa. Em `agendado`: horário e tolerância ("Chegue às 16:00 (tolerância até 16:15)", ver 6.4), **Remarcar** (reaproveita dia e horário, foco no título "Escolha a nova data", o horário atual aparece como "Seu horário" e desabilitado) e **Cancelar agendamento** (AlertDialog: "Voltar" vem primeiro e com o foco, a confirmação é vermelha suave). Com pedido ativo, as **etapas** Agendado → Na fila → Lavando → Pronto (`ol` com `aria-current="step"` na atual; as anteriores com ícone de check e "(feito)" para o leitor de tela). Na fila: "Posição na fila: 3º" (`GET /fila`, só a própria posição; texto sem gênero, pedido do dono do produto; o 1º lê também "Você é o próximo a lavar"), sem Remarcar nem Cancelar. Lavando: "Seu carro está sendo lavado" e a hora do início. Pronto: "Seu carro está pronto para retirada" e a hora, com a última etapa também marcada com check. A frase fica numa região `aria-live`. **Tempo previsto** (seção 8, só com a previsão ligada), logo abaixo da frase de status e em destaque: na fila, "Pronto por volta de 14:35" e "(cerca de 25 min)" embaixo; lavando, o mesmo "Pronto por volta de 14:20"; atrasado, "Está levando um pouco mais que o previsto" (nunca um horário no passado). Com a previsão desligada, nada aparece. Tempo real (seção 11): o pedido, a posição e a previsão chegam pelo SSE, com o indicador **Ao vivo** / **Reconectando…** ao lado do título; desconectado, a tela busca de novo a cada 30 s (plano B). Com 45 s sem nenhum evento (o `ping` vem a cada 20 s) ou com o `offline` do navegador, o indicador vai para Reconectando… e a conexão é reaberta; voltar para a aba reconecta sem piscar o indicador. **Mensagens** (seção 13), embaixo do cartão: a conversa do bot do pedido ativo (`MensagensDoBot.tsx`), cada balão com "Lava-jato", a hora e o texto como texto (`white-space: pre-line`); a lista é uma região `log` (`aria-live=polite`) que existe desde o início, então só as novas são lidas, sem mover o foco; sem mensagens: "As mensagens do lava-jato aparecem aqui."; a retirada (o operador desfez) fica no lugar, como "Esta mensagem foi cancelada pelo lava-jato." (com ícone), e, se era a de início com PIX, também "Se você já fez o PIX, avise no balcão."; o painel e o link do pagamento somem. Só aparecem as do próprio pedido (filtro por `atendimento_id`, além do filtro da API). Na mensagem `iniciou` com PIX, o pagamento sai do meio da frase: **Valor** em destaque, **Para** (quem recebe), **Chave** formatada e o botão principal **Copiar chave PIX** (copia a chave normalizada, sem pontuação; o botão vira "Chave copiada" por 2 s e aparece o toast "Chave PIX copiada"; se o navegador não deixar, ou se a cópia não responder em 2 s, mostra a chave num campo só leitura já selecionado, com a explicação). A lista de mensagens fica dentro de uma região `log` (a lista continua `<ol>`, com a semântica de lista). Lavando ou pronto, o cartão de status mostra "Pagamento por PIX: R$ 30,00. **Ver a chave PIX**", um link que leva o foco ao painel. Na mensagem `concluiu` que chega com a tela aberta: vibração curta (200 ms, se o aparelho tiver) e, com a aba em segundo plano, o título vira "✓ Carro pronto — lavajato inteligente" até a pessoa voltar; abrir a tela com o carro já pronto não vibra. Sem som e sem notificação push |
| `/cliente` depois da entrega | cliente | **Agendar nova lavagem** | Quando o atendimento mais recente foi entregue e não há outro: o cartão **Lavagem entregue** (ícone de festa, "Onix · ABC1D23 · entregue hoje às 09:45." e o comprovante "Lavagem completa · R$ 50,00 · pago no PIX", numa região `aria-live`; o agradecimento nunca fala de dinheiro, então o valor fica no cartão), a mensagem de agradecimento num bloco de citação com fundo neutro (`white-space: pre-line`) e o botão grande **Agendar nova lavagem**, que abre a tela de agendamento com placa e modelo pré-preenchidos e leva o foco ao título. Embaixo, o chat do atendimento entregue com a mensagem de entrega. Chega na hora pelo SSE (a `fila` muda o `meu` para nulo e a tela busca os atendimentos de novo; a `mensagem` traz o agradecimento). Se o operador desfizer, volta o "pronto para retirada" e o agradecimento vira "Esta mensagem foi cancelada pelo lava-jato." |
| `/perfil` | cliente | **Salvar** | "Meu perfil" (item do menu do usuário): nome, celular (máscara do cadastro) e "Quero receber avisos da minha lavagem pelo WhatsApp", com `PATCH /usuarios/eu` e o aviso "Perfil salvo". O e-mail aparece, sem edição |
| `/operador` | operador, admin | **Iniciar lavagem** | No topo, sempre visível, o cartão **Próximo da fila** (região própria): nome, placa, modelo, serviço, selo Novo/Retorno (texto + ícone, não só cor) e Balcão, o motivo em linguagem simples ("Prioridade: primeira visita", "Vez dos clientes que já vieram", "Ordem de chegada") e o botão grande **Iniciar lavagem** (`POST /fila/proximo`: a API escolhe o carro pela ordem; o aviso diz quem começou e traz **Desfazer** por 10 s; se a fila esvaziar, o foco vai para o cartão). Sem ninguém: "Ninguém esperando". Vagas cheias: botão com `aria-disabled` (continua focável, com o visual esmaecido) e "Todas as vagas estão ocupadas (2 de 2)" na descrição. Abaixo, **Buscar placa** (`type=search`, com o botão **Limpar busca** de 44 px, que devolve o foco ao campo): filtra todas as abas enquanto digita (parte da placa basta; maiúsculas, hífen e espaço não importam), **vai sozinha para a primeira aba que tem o carro** quando a aberta não tem, os contadores passam a contar "com essa placa" e uma região `aria-live` diz em quais abas o carro está, com um link para cada uma. Abas com contadores **Agenda do dia (n) · Fila (n) · Em lavagem (n de vagas) · Prontos (n)**; o da Agenda conta **só quem ainda falta chegar** (status `agendado`, nome acessível "n para chegar"). **Aba inicial:** a tela abre na **Fila** quando ninguém agendado falta chegar hoje e na **Agenda do dia** quando falta alguém; a escolha é feita uma vez, quando a agenda carrega, e não muda sozinha depois (o último "Chegou" não tira o operador da aba). **Agenda do dia** (por horário, só quem falta chegar: nome, placa, modelo, serviço, selo de status; "Chegou" e, só a partir do horário marcado, "Não compareceu" com AlertDialog que mostra modelo e placa; os botões levam o nome e a hora na descrição acessível; depois de uma ação, o foco vai para o próximo "Chegou" e, sem nenhum, para o resumo "Já passaram"; o aviso "Chegada registrada — <nome>" tem **Desfazer** por 10 s). Quem já chegou, faltou ou cancelou vai para a seção recolhida **Já passaram (n)** no fim da lista (`details`/`summary` nativos, resumo de 44 px, só nome, horário, carro e selo, sem ações); com a busca ativa ela abre sozinha, porque o carro procurado pode estar só ali. Sem ninguém para chegar, a lista dá lugar a "Ninguém para chegar", **Fila** (a ordem calculada, com posição, selo e motivo de cada um, a hora da chegada e, com o tempo previsto ligado, "Termina ~14:35" com o relógio; o cartão Próximo da fila mostra o mesmo), **Em lavagem** (cartões com a placa em destaque, modelo, serviço, nome e "Lavando há 12 min", que atualiza a cada minuto; com o tempo previsto ligado, "Termina ~14:20" com o relógio ou o selo **Passou do tempo** com ícone, e o "Lavando há" fica âmbar; com algum atrasado, o contador da aba mostra "1 passou do tempo" com ícone; botão grande **Concluir**, com o aviso "Pronto — <nome>" e **Desfazer** por 10 s; ação secundária **Cancelar lavagem** com AlertDialog, "Voltar" com o foco) e **Prontos** (todo concluído ainda não entregue, de qualquer dia, **o que espera há mais tempo primeiro**: cartão com a placa em destaque, o selo **Balcão** quando é cliente de balcão (avisa antes de entregar que vai precisar mandar a mensagem), modelo, serviço e nome, "Pronto há 25 min" com o ícone, que atualiza a cada minuto, ou, se ficou pronto em outro dia, o selo **Pronto desde ontem** / **Pronto desde 28/11** com ícone de calendário (texto, não só cor); "Valor a cobrar" em destaque e o botão grande **Entregar**, que abre o **Dialog de entrega**: título "Entregar <placa>", descrição com nome, carro, serviço e o valor a cobrar em destaque (o leitor de tela ouve o valor ao abrir), **Forma de pagamento (obrigatória)** em quatro cartões grandes (PIX, Dinheiro, Débito com ícone de banco, Crédito com ícone de cartão; rádios nativos, nenhum escolhido de início, o foco já no primeiro), **Confirmar entrega** (depois da escolha, "Confirmar entrega · PIX": a última olhada confirma a forma) e Voltar. Ao abrir, o botão "Entregar" solta o foco antes de o Dialog esconder o resto da página (sem isso o Chrome avisava "Blocked aria-hidden"). Confirmar sem escolher mostra "Escolha a forma de pagamento" no grupo e leva o foco a ele, sem enviar. Depois de entregar: o aviso "Entregue — <nome> (<placa>) · <forma>" com **Desfazer** por 10 s; o foco volta ao próximo "Entregar" (ou à lista). Cliente de **balcão**: o Dialog vira "Entregue — <placa>" ("Cliente de balcão: mande o agradecimento para <nome> pelo WhatsApp.") e mostra a mensagem de agradecimento; com celular **e** consentimento do WhatsApp (5.1), a ação principal (com o foco) é **Abrir no WhatsApp** (`https://wa.me/<celular>?text=<agradecimento>`, em outra aba) e **Copiar mensagem** fica secundária; sem eles, só **Copiar mensagem**, com o foco. Copiar não gera aviso (empurraria o da entrega, que tem Desfazer): o botão vira "Mensagem copiada" por 2 s e uma região `status` avisa o leitor de tela; se o navegador não deixar, o texto fica num campo já selecionado. Depois, **Voltar para Prontos** e **Desfazer entrega** (o aviso fica atrás do Dialog). O Dialog fica no nível da lista, não do cartão: o cartão some quando o carro é entregue e o Dialog continua aberto). "+ Cliente no balcão" abre um Dialog (nome, placa, modelo, tipo sem preço, celular opcional e "Cliente autorizou receber avisos pelo WhatsApp", desmarcada; "Cancelar" fecha e devolve o foco). Tempo real (seção 11): a fila chega pelo SSE direto no cache e a agenda é buscada de novo a cada aviso, com o indicador **Ao vivo** / **Reconectando…** ao lado do título; desconectado, as duas voltam a buscar a cada 30 s com a aba visível (plano B), e sempre depois de cada ação. **Iniciar lavagem** manda o carro que está no cartão (`atendimento_id_esperado`): se a fila mudou no instante do toque, a API recusa e o aviso diz "A fila mudou. Confira o próximo antes de iniciar.", com a tela já mostrando o novo próximo. Quando o "Próximo da fila" muda (evento, ação de outro operador ou a própria), o cartão ganha um realce de um instante (some sozinho; sem animação com movimento reduzido) e uma região `aria-live` anuncia "Próximo da fila agora: <nome>, <placa>." (abrir a tela não anuncia). Uma ação que chega depois da de outro operador (409 `status_mudou`) busca a lista de novo antes do aviso "Outra pessoa já mexeu neste atendimento. A tela já mostra como ficou.". O operador não vê o preço (D16: `preco_centavos` vem `null` para ele); só o valor a cobrar de cada pronto, na entrega |
| `/admin` | admin | depende da aba | **Primeira versão (PR "tempo previsto")**: título "Painel do administrador", botão **Abrir operação** (vai para `/operador`) e as abas, abrindo em **Configurações**; a aba aberta fica na URL (`/admin?aba=ao-vivo`, `historico` ou `financas`; Configurações sem `aba`), então recarregar ou mandar o link abre a mesma aba. **Ao vivo** (PR "ao vivo e histórico", só leitura): título com o indicador "Ao vivo / Reconectando…"; seis indicadores do dia (Na fila com o próximo, Lavando "n de N" com as vagas livres, Prontos, Para chegar com o próximo horário, Entregues hoje com a espera típica e Faturamento hoje), em 2 colunas no celular e 6 em tela larga; **Vagas** (um bloco por vaga: ocupada com cliente, carro, "Lavando há 12 min", barra de andamento pelo tempo do tipo, âmbar quando passou, e "Termina ~10:45"; livre com "Vaga livre"), **Prontos para retirada** (do mais antigo, com "Pronto desde ontem" e o valor a cobrar), **Fila agora** (posição, selos Novo/Retorno e Balcão, motivo, chegada e término previsto) e **Ainda vão chegar hoje** (os agendados, com as faltas do dia). Uma região `status` invisível resume a fila numa frase a cada mudança (um anúncio só, nunca um por número). **Histórico**: três seções em abas de linha (Atendimentos, Configurações, Avisos do WhatsApp), cada uma com o seletor de período, a contagem ("87 atendimentos", "Atualizando…" com a lista anterior esmaecida), tabela a partir de 768 px e cartões no celular, paginação "Anterior / Página 2 de 5 / Próxima" e os estados de carregando, vazio (com "Limpar filtros" quando há filtro) e erro. Atendimentos: busca por placa ou nome (espera 300 ms sem digitar), Status, Tipo de lavagem e Operador; **Linha do tempo** abre um Dialog com o resumo (tipo, carro, origem, valor, pagamento) e a lista em ordem dos eventos e avisos (quem fez, quando, "Posição na fila: 1º · Prioridade: primeira visita", selo **Desfeito** nos desfazer, "Sistema" no automático). Configurações: o que mudou em linguagem simples ("Tempo da Lavagem completa: 60 min → 70 min"), quem e quando. Avisos: cliente, placa, aviso, status (texto + cor) e o motivo da falha. **Finanças** (PR "painel do admin"): seletor de período em cartões de rádio (Hoje, Últimos 7 dias, Últimos 30 dias, Personalizado; o personalizado abre "De" e "Até" com `type=date`, até hoje, e valida antes de pedir: datas preenchidas, fim depois do início, até 31 dias); a linha de status diz o período que está na tela ("04/03/2027 a 10/03/2027") e "Atualizando…" enquanto chega outro (os números de outro período ficam esmaecidos, sem piscar); cartões **Faturamento** (largura toda no celular), **Atendimentos** e **Ticket médio**; **Faturamento por dia** (com 2 dias ou mais) num gráfico de barras em SVG feito à mão, sem biblioteca: `role="img"` com o título e um resumo em texto ("Melhor dia: 19/11, com R$ 590,00. 3 dias sem atendimento.") como descrição, eixo em reais "redondos", rótulos de dia em HTML e, em `details`, **Ver os valores de cada dia** com a tabela dos mesmos números; **Tempos** (espera na fila, lavagem e permanência) com a mediana em destaque e o rótulo "tempo típico", a média em texto menor ("média: 3 h 40 min") e a dica de que a mediana não é distorcida por casos extremos; tabelas **Por tipo de lavagem** e **Por forma de pagamento** (quantidade, valor e porcentagem) e **Por operador** (iniciou, concluiu), com `caption` e cabeçalho de linha. Estados: esqueleto ("Carregando o relatório…"), erro com "Tentar de novo" e "Nenhum atendimento neste período". Valores com `Intl.NumberFormat('pt-BR')` e datas em `DD/MM/AAAA`. Na aba Configurações, o cartão **Prioridade da fila** (depois do Tempo previsto, com o seu "Salvar prioridade"): "A cada N clientes novos, 1 cliente antigo" (`inputmode=numeric`, 1 a 10), o exemplo que acompanha o número ("Com N = 3, a fila chama novo, novo, novo, antigo, novo…"), erro no campo com foco nele, aviso "Prioridade da fila salva" e o "Sair sem salvar?" quando há mudança pendente. A aba Configurações tem a seção **Tempo previsto**: "Carros lavados ao mesmo tempo" (vagas, `inputmode=numeric`, 1 a 20), a lista dos tipos de lavagem (os inativos com o selo "Inativo") com o campo "Tempo (minutos)" de cada um (5 a 240; o nome acessível inclui o tipo) e o interruptor **Mostrar tempo previsto para o cliente** (Switch, com a dica de que é uma estimativa). Com pendência (calculada com o que está digitado, as mesmas regras da API), o interruptor fica com `aria-disabled` (focável, esmaecido) e embaixo aparece "Para ligar, falta:" com a lista em linguagem simples ("Informe o tempo da Lavagem completa"; vagas fora da faixa: "Carros lavados ao mesmo tempo: de 1 a 20"), ligada ao interruptor por `aria-describedby`; cada item é um botão que leva ao campo. O bloqueio só impede **ligar**: com a previsão ligada, um erro de digitação não desliga o interruptor (o campo mostra o erro e o Salvar não envia). O campo de tempo mostra a unidade "min" dentro dele. Trocar de aba não perde o que foi digitado (o conteúdo da aba fica montado) e, com alteração pendente, aparece "Há alterações no tempo previsto ainda não salvas." perto do botão. Sair da tela com alteração pendente pergunta **Sair sem salvar?** (AlertDialog: "Continuar editando" com o foco, "Sair sem salvar" em vermelho): o link "Abrir operação" e o "Trocar senha" do menu pelo `useBlocker`; o "Sair" do menu pergunta antes de encerrar a sessão (`lib/saida.ts`); fechar ou recarregar a aba mostra a caixa do próprio navegador (`beforeunload`). **Salvar tempo previsto** grava o cartão numa chamada (`PATCH /configuracoes` com vagas, interruptor e só os tempos alterados em `duracoes`); sucesso → aviso "Tempo previsto salvo"; erro de validação no próprio campo com foco nele; 422 `previsao_incompleta` marca o tipo que falta, desliga o interruptor e explica perto do botão. **Pagamento por PIX** (PR "tempo real e chatbot"; **cartão próprio, com o botão "Salvar PIX"**, separado do cartão do tempo previsto, que tem "Salvar tempo previsto": cada um manda só os seus campos, e um erro num não bloqueia o outro; "Há alterações … ainda não salvas" é de cada cartão, e o "Sair sem salvar?" diz qual deles tem mudança): **Tipo da chave** (select nativo: Sem PIX, Celular, E-mail, CPF ou CNPJ, Chave aleatória), **Chave PIX** com máscara e teclado do tipo (celular `(81) 99999-9999` com `inputmode=tel`; e-mail com `inputmode=email`; CPF `000.000.000-00` que vira CNPJ `00.000.000/0000-00` a partir do 12º dígito, `inputmode=numeric`; aleatória em minúsculas com os hífens no lugar) e **Nome de quem recebe**, com as mesmas regras da API (`lib/pix.ts`: dígito verificador do CPF/CNPJ). Erro no próprio campo, no blur e no envio, com foco no primeiro; o 422 da API (`body.pix_*`) cai no campo certo. **Prévia**: a mensagem de início inteira, num balão igual ao do chat, montada com as mesmas regras da API (`lib/mensagens.ts`) a partir de `modelo_iniciou`, com uma cliente fictícia e o preço de um tipo ativo; a frase do PIX entra quando chave e nome estão certos. Se o texto não tiver `{pix}`, um aviso diz que a chave não vai aparecer e como corrigir. **Salvar PIX** manda só os três campos do PIX, já normalizados (aviso "PIX salvo"); "Sem PIX" manda os três vazios. **Plano completo (PR 10)**: **Finanças** (Hoje/Ontem/Período), **Configurações e equipe** (tipos, vagas, N, tolerância, previsão, horário de funcionamento e dias da semana, antecedência e horizonte de agendamento, avisos de WhatsApp, operadores: criar, ativar/desativar e **redefinir a senha**, com `PATCH /usuarios/{id}/senha`) |

`/` é a página inicial pública (status da API e atalho para entrar); quem está logado vai direto para a sua tela. Depois do login, cada papel cai na sua tela
(o `destino` devolvido pela API), a não ser que precise trocar a senha provisória: aí vai antes para
`/trocar-senha`. O cabeçalho tem o **menu do usuário** (nome e papel no botão; dentro, o e-mail,
**Trocar senha** e **Sair**, sem cor de perigo: sair não é destrutivo; ao sair aparece o aviso "Você saiu da conta"). Logado, a marca leva à tela do papel; no celular, a marca vira só o ícone para o nome da pessoa caber. A sessão no front é a query `GET /sessoes/atual` do TanStack Query
(`src/lib/auth.ts`): `autenticado: false` = ninguém logado, sem 401 no console.

Telas de acesso (`/login` e `/trocar-senha`, `components/layout/TelaDeAcesso.tsx`): uma coluna de 448 px até
1023 px; a partir de 1024 px, duas colunas na largura do painel, com o texto alinhado à marca do cabeçalho e o
formulário alinhado ao menu do usuário (no login, a coluna do texto mostra o que o app faz).

Estados obrigatórios em toda lista e cartão: carregando (esqueleto), vazio (texto + ação), erro
(texto + "Tentar de novo"), e botão desabilitado com "Salvando…" durante o envio. Indicador "ao vivo /
reconectando" nas telas com SSE.

---

## 15. Design da base do front

Definido com o UI/UX Pro Max (paleta de serviço profissional "navy + azul de ação"; escala de tipo
apoiada em peso), revisado com o Impeccable (detector sem achados) e conferido no Chrome DevTools
(Lighthouse acessibilidade 100 em mobile).

| Regra | Como está no código |
|---|---|
| Mobile-first, base em 360 px | Margem lateral `px-gutter` (16 px); `max-w-conteudo` (640 px) para leitura, `max-w-painel` (1152 px) para operador/admin |
| Toque mínimo 44×44 | Token `--spacing-toque`; Button (todas as variantes), Input, Select (gatilho e opções) e Tabs com `h-11`/`min-h-11` |
| Contraste WCAG AA | Medido: texto 16,7:1, texto secundário 6,7:1, botão 5,7:1, link 7,7:1, borda de campo 3,0:1, estados ≥ 5,7:1 |
| Fonte do sistema | `system-ui, -apple-system, "Segoe UI", Roboto, ...` (nenhum download) |
| Uma paleta | Primitivos `azul-*` (marca) e `navy-*`; verde/âmbar/vermelho só para feedback |
| Tokens no Tailwind | `@theme` em `src/index.css`; componentes usam só semânticos (`bg-primary`, `text-muted-foreground`) |
| Foco visível | `:focus-visible` com contorno de 2 px na cor `--ring` e folga de 2 px; branco sobre o navy |
| Movimento reduzido | `prefers-reduced-motion: reduce` zera animações e transições; spinners usam `motion-safe:` |
| Foco ao trocar de tela | A cada navegação (não na primeira carga) o foco vai para o `h1` da tela nova (`tabindex=-1`, sem contorno): o leitor de tela anuncia onde a pessoa chegou. Vale também ao navegar pelo menu do usuário: o menu não devolve o foco ao botão (`onCloseAutoFocus`) |
| Título da aba do navegador | `useTituloDaPagina` (`src/lib/titulo.ts`): "<tela> · lavajato inteligente" em todas as telas |
| Botão durante o envio | `aria-disabled` + `aria-busy` (não `disabled`): o botão continua focável e o foco não cai no `<body>` quando a resposta chega; o formulário ignora o segundo envio. Tom mais escuro (`primary-hover`) mantém o contraste do texto "Entrando…" |
| Envio sem salto | `pointerdown` no botão de enviar suspende a validação do blur: o erro não empurra o botão e o toque não se perde |
| Dica e erro juntos | A dica (regra, exemplo) continua visível quando o erro aparece, e os dois entram no `aria-describedby` |
| Menu e abas | Itens do menu com 44 px e anel de foco sólido de 2 px no teclado (o fundo `accent` sozinho tem ~1,1:1 de contraste; `outline-hidden` do shadcn anulava o anel, por isso `focus-visible:outline-solid`); `TabsList` sem `overflow` para o anel de foco não ser cortado |
| Diálogos com gatilho | Todo Dialog/AlertDialog abre por `DialogTrigger`/`AlertDialogTrigger` (`asChild`): o botão ganha `aria-haspopup`/`aria-expanded` e o foco volta para ele ao fechar. **Exceção**: o Dialog de entrega (aba Prontos) fica na lista, controlado, porque o cartão que o abriu some ao entregar; o botão "Entregar" leva `aria-haspopup="dialog"`/`aria-expanded` à mão e, ao fechar, o foco volta a ele ou ao próximo "Entregar" |
| Efeitos depois de uma ação que troca a tela | Aviso e foco ficam na promessa (`mutateAsync().then`), não nos callbacks do `mutate`: o TanStack Query não chama esses callbacks se o componente desmontou (ex.: o formulário vira o cartão do pedido) |
| Tipografia | 14 / 16 / 18 / 22 / 28 / 34 px; corpo e campos em 16 px (sem zoom no iOS); `.numeros` com algarismos tabulares |
| Ação dos avisos (sonner) | O botão "Desfazer" do toast tem 44×44 (`[data-sonner-toast] [data-button]` em `index.css`); o padrão do sonner tinha ~24 px de altura |
| Botão com `aria-disabled` | O `Button` só esmaece com `disabled`; quem usa `aria-disabled` para manter o foco (vagas cheias) aplica o visual esmaecido na própria tela |
| Números dentro de abas e botões | Espaços explícitos fora dos `span` (`{' '}`): sem eles o nome acessível sai grudado ("Fila4na fila") |

Componentes base (shadcn/ui, estilo `radix-nova`, ajustados aos tokens): Button, Card, Input, Label,
Tabs, Checkbox, DropdownMenu, Dialog, AlertDialog (confirmação de ação destrutiva: `role=alertdialog`, foco
inicial em "Voltar", não fecha ao clicar fora), Badge (texto de 14 px e variantes só semânticas: `info`, `sucesso`,
`alerta`, `destructive`, `secondary`, `outline`) e Toaster (sonner; o "Toast" antigo do shadcn foi substituído por ele). O Magic (21st.dev)
serve só de referência visual: o código pago dele não entra no projeto.

---

## 16. Datas, fuso e dinheiro

- Gravação: `datetime.now(UTC).isoformat(timespec="seconds")` → `2026-11-26T18:30:00+00:00`, numa coluna
  `TIMESTAMPTZ`. A conexão abre com `TimeZone=UTC` e um conversor do psycopg lê `TIMESTAMPTZ` de volta como esse
  mesmo texto (e `DATE` como `AAAA-MM-DD`): a API não mudou com a troca de banco.
- "Hoje", grade de horários e relatórios: o dia local de **America/Recife** convertido em intervalo UTC em Python.
- Exibição: no front com `Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Recife' })`; no back só
  para textos do bot e de entrega (`DD/MM/AAAA - HH:MM`).
- Dinheiro: centavos no banco e na API; o front formata com `Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })`.

---

## 17. Infraestrutura: Docker, CI e deploy

### 17.1 Dockerfile (multi-stage, na raiz)

| Estágio | Base | Faz |
|---|---|---|
| `front` | `node:24-slim` | `npm ci` + `npm run build` → `dist/` |
| `api-dev` | `python:3.14-slim` + uv | Dependências de dev; usado pelo docker-compose com `--reload` |
| `producao` (padrão) | `python:3.14-slim` + uv | `uv sync --locked --no-dev`, código da API, `dist/` em `/app/static`, usuário não-root (uid 10001) |

Comando de produção: `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --timeout-graceful-shutdown 5 --proxy-headers --forwarded-allow-ips='*'`.
O uvicorn, assim, troca o `request.client` pela entrada **mais à esquerda** do `X-Forwarded-For`, que o cliente
controla; por isso os limites por IP usam `app/core/rede.py` (`ip_do_cliente`): com `PROXIES_CONFIAVEIS=N`, o IP
é a N-ésima entrada a contar da **direita** (cada proxy só acrescenta). No Render, N = 2 (Cloudflare e o proxy do
Render); 0 (padrão) usa o IP da conexão.

Toda resposta leva os cabeçalhos de segurança (`app/core/cabecalhos.py`, middleware ASGI puro, que não segura o
SSE): `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors
'none'; base-uri 'self'; object-src 'none'` (sem CSP completa por causa do Swagger em `/docs`),
`Referrer-Policy: strict-origin-when-cross-origin` (a rota que define a sua, como o acompanhamento com
`no-referrer`, vence) e `Permissions-Policy` sem câmera, microfone e localização; `Strict-Transport-Security`
só com `AMBIENTE=producao`. Sem CORS: o front e a API estão na mesma origem.
O FastAPI entrega os arquivos do React; qualquer rota que não seja arquivo cai no `index.html`,
**exceto** `/api` e `/api/*`, que respondem 404 no erro padrão.

### 17.2 docker-compose (desenvolvimento)

- `db`: `postgres:18.7` (Debian: a imagem alpine, com musl, não dá o mesmo locale), `initdb` com
  `--locale-provider=builtin --builtin-locale=C.UTF-8` (o do Neon), volume `pg_dados`, porta só em
  `127.0.0.1:${POSTGRES_PORTA_LOCAL:-5432}` e health check `pg_isready`.
- `api`: estágio `api-dev`, `DATABASE_URL` apontando para `db`, sobe depois do banco saudável; código montado em `/app/backend` e `config/` em `/app/config` (só leitura), `--reload` (com polling), porta 8000, `.env` opcional.
- `web`: `node:24-slim` com o Vite dev server na porta 5173 e proxy de `/api` para `http://api:8000`.

### 17.3 Variáveis de ambiente

Lista completa e comentada em `.env.example`: `AMBIENTE`, `TIMEZONE`, `PORT`, `DATABASE_URL`,
`BANCO_POOL_MIN`, `BANCO_POOL_MAX`, `BANCO_POOL_MAX_OCIOSA`, `BANCO_POOL_TIMEOUT`, `BANCO_TIMEOUT_CONEXAO`,
`DATABASE_URL_TESTE`, `POSTGRES_PORTA_LOCAL`, `ADMIN_EMAIL`, `ADMIN_SENHA`, `SESSAO_HORAS`,
`COOKIE_SEGURO`, `WHATSAPP_ATIVO`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_SEGREDO_APP`,
`WHATSAPP_TOKEN_VERIFICACAO`, `WHATSAPP_VERSAO_API`, `WHATSAPP_IDIOMA`, `URL_SITE`, `MENSAGENS_BOT`,
`FRONTEND_DIST`, `VITE_API_PROXY`, `PROXIES_CONFIAVEIS`, `DEMO` e `SENHA_DEMO_PUBLICA` (mais a
`RENDER_EXTERNAL_URL`, que o Render define sozinho). Impedem a subida: `WHATSAPP_ATIVO=true` sem alguma credencial
ou sem `URL_SITE`; `DEMO=true` sem `SENHA_DEMO_PUBLICA` válida; e, com `AMBIENTE=producao`, uma `DATABASE_URL`
sem `sslmode=require` (ou `verify-full`) ou uma `URL_SITE` que não seja `https://` ou aponte para `localhost`.
`URL_SITE` vazia usa a `RENDER_EXTERNAL_URL` (fora de produção, `http://localhost:5173`).

### 17.4 CI (`.github/workflows/ci.yml`)

Em `pull_request` e `push` para `main` e `develop`, três jobs em paralelo:

| Job | Passos |
|---|---|
| backend | serviço `postgres:18.7` com o locale do Neon, `uv sync --locked`, `ruff check`, `ruff format --check`, `pytest` (`DATABASE_URL_TESTE` aponta para o serviço) |
| frontend | `npm ci`, `lint`, `typecheck`, `test` (Vitest), `build` |
| docker | `docker build` da imagem de produção, sem push |

`.github/workflows/reiniciar-demo.yml` (não é check de PR): todo dia às 06:00 UTC (03:00 de Recife) e por
`workflow_dispatch`, faz o checkout da `main`, `uv sync --locked --no-dev` e roda
`scripts/reiniciar_demo.py --permitir-remoto` com os secrets `DATABASE_URL` e `SENHA_DEMO_PUBLICA` do
repositório (seção 5.4). Só roda no repositório original (forks não têm os secrets).

### 17.5 Deploy (Render)

Blueprint em `render.yaml` (Render > New > Blueprint): web service **Docker**, plano free, região `virginia` (a do
Neon), a partir da `main`, health check `/api/v1/health` (não toca no banco: o Neon dormindo não derruba a
instância), 1 instância e `autoDeployTrigger: checksPass` (só publica com os checks do GitHub verdes). Valores
fixos no arquivo: `AMBIENTE=producao`, `TIMEZONE`, `PROXIES_CONFIAVEIS=2`, `WHATSAPP_ATIVO=false` e `DEMO=true`.
Segredos com `sync: false` (o Render pede na criação e guarda só no painel): `DATABASE_URL` e
`SENHA_DEMO_PUBLICA`. `URL_SITE` fica vazia (vale a `RENDER_EXTERNAL_URL`). Sem `ADMIN_*`: na demonstração, o
admin é a conta pública, recriada todo dia (seção 5.4).

O plano free dorme após 15 min sem tráfego e acorda em ~1 min no primeiro acesso: o SSE reconecta sozinho (`retry`,
`ping` e "Reconectando…") e a varredura de "não compareceu" também roda nas leituras. O reinício diário da
demonstração roda no GitHub Actions, não no Render (o free não tem cron nem `preDeployCommand`).

Banco no **Neon** (PostgreSQL 18), na mesma região do Render:

- `DATABASE_URL` com o endpoint **direto** (sem `-pooler`): o pool fica no app, e o advisory lock da migração e
  das escritas precisa de sessão de verdade (o PgBouncer do Neon em modo transação não a garante).
  `?sslmode=require&channel_binding=require`.
- Pool pequeno (`BANCO_POOL_MIN=1`, `BANCO_POOL_MAX=5`), `check_connection` antes de entregar a conexão e
  `BANCO_POOL_MAX_OCIOSA=240` (abaixo dos 300 s em que o Neon derruba conexão ociosa). `BANCO_TIMEOUT_CONEXAO=10`
  e `BANCO_POOL_TIMEOUT=15` dão tempo para o Neon acordar; pool esgotado vira 503, não trava a requisição.
- Antes de uma migração em produção: `pg_dump --format=custom --no-owner "$DATABASE_URL" > backup.dump`
  (restaurar com `pg_restore --no-owner -d <url> backup.dump`). O Neon também guarda o histórico para
  restaurar um ponto no tempo dentro da janela do plano.

### 17.6 Conferência depois do deploy

1. `GET /api/v1/health` e `GET /api/v1/health/db` respondem 200 (`versao_schema` igual à última migração).
2. Actions > **Reiniciar demonstração** > Run workflow; depois, o login mostra o aviso e os três acessos entram.
3. Fluxo completo: operador inicia, conclui e entrega; o cliente acompanha ao vivo noutra janela.
4. IP atrás dos proxies (`PROXIES_CONFIAVEIS=2`): 6 logins errados seguidos no mesmo e-mail, cada um com um
   `X-Forwarded-For` inventado diferente, precisam dar **429** no 6º:
   `curl -s -o /dev/null -w "%{http_code}\n" -H "Content-Type: application/json" -H "X-Forwarded-For: 9.9.9.$i" -d '{"email":"cliente@demo.invalid","senha":"errada123"}' https://<servico>.onrender.com/api/v1/sessoes`
   (com `i` de 1 a 6). Se der 401 nas seis, o valor está alto demais. Se, depois de bloquear num computador,
   outra rede (o celular no 4G) também receber 429 no mesmo e-mail, está baixo demais.
5. Os cabeçalhos: `curl -sI https://<servico>.onrender.com/` mostra `strict-transport-security` e
   `x-frame-options: DENY`.

---

## 18. Git Flow e ordem das funcionalidades

Branches: `main` (produção), `develop` (integração), `feature/<nome>` (sai de e volta para `develop`),
`release/<versão>` (de `develop` para `main`), `hotfix/<nome>` (de `main`, volta para `main` e `develop`).
Commits `tipo: descrição` (`feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`). Detalhes em `CONTRIBUTING.md`.

Cada funcionalidade é **um PR para `develop`**, com testes e CI verde:

| # | Branch | Entrega |
|---|---|---|
| 1 | `feature/estrutura-inicial` | Monorepo, health, executor de migrações, Turso, front base, Docker, CI, docs |
| 2 | `feature/banco-e-migracoes` | Migrações v1–v5 da seção 9, dados iniciais e `/health/db` conferindo as tabelas |
| 3 | `feature/autenticacao-e-perfis` | Usuários, sessões, scrypt, `exigir_papel`, admin inicial, teste "toda rota protegida", `/login` e `RotaProtegida` |
| 4 | `feature/agendamento-e-checkin` | Serviços, horários disponíveis, agendar/remarcar/cancelar, check-in, balcão, transições, eventos, não compareceu, perfil do cliente |
| 5 | `feature/fila-com-prioridade` | `calcular_ordem_da_fila`, `GET /fila`, `POST /fila/proximo`, concluir/cancelar em lavagem, busca por placa |
| 6 | `feature/tempo-previsto` | `calcular_previsao` e o interruptor validado |
| 7 | `feature/tempo-real-e-chatbot` | Hub, SSE, `mensagens-bot.json` (iniciou e concluiu), PIX nas configurações, chat na tela do cliente |
| 8 | `feature/whatsapp` | Outbox `notificacoes`, provedores console e Cloud API, novas tentativas, webhook de status, `wa_id`, página pública de acompanhamento, status no card do operador, avisos escolhidos pelo admin (feito depois do PR 9) |
| 9 | `feature/entrega-e-agradecimento` | Entrega com forma de pagamento e desfazer, chave `entrega` em `mensagens-bot.json`, prontos de qualquer dia, "Copiar mensagem" do balcão, cartão "Lavagem entregue" |
| 10 | `feature/painel-admin` | Ao vivo, histórico, finanças, configurações e equipe |
| 11 | `release/1.0.0` | Deploy no Render (Blueprint), modo demonstração com reinício diário, IP do cliente atrás de proxies, `URL_SITE` validada, cabeçalhos de segurança, versão 1.0.0 e `CHANGELOG.md` |
| 12 | `hotfix/1.0.1` | A conta `cliente@demo.invalid` sem pedido hoje (dá para agendar) e o aviso da demo com o caminho para a aba Criar conta |
| 13 | `feature/ao-vivo-e-historico` | Abas Ao vivo e Histórico do admin (versão 1.1.0): fila em tempo real pelo SSE existente, `GET /historico/*` com filtros, paginação e linha do tempo, a aba na URL e o seed com histórico de configurações e avisos |

---

## 19. Pendências e riscos conhecidos

| Item | Situação |
|---|---|
| Leitura de `configuracoes_historico` | **Resolvido** no PR "ao vivo e histórico": `GET /historico/configuracoes` (com `servicos_historico`) e a seção Configurações da aba Histórico |
| Reenviar um aviso que falhou | `POST /notificacoes/{id}/reenvio` ficou fora da 1.1.0 (decisão do dono do produto). A aba Histórico mostra o aviso que falhou e o motivo; o operador ainda pode mandar pelo botão "Enviar pelo WhatsApp" do card |
| Auditoria de UX do Ao vivo e do Histórico | Telas: `/admin?aba=ao-vivo` e `/admin?aba=historico` (as três seções e o Dialog da linha do tempo), no banco da demonstração, em 360 e 1280 px pelo chrome-devtools, console sem erros nem avisos. **Corrigido:** as legendas dos indicadores eram cortadas com reticências em 1280 px ("Próximo: João Pedro …", "Todas as vagas ocup…") e passam a quebrar em até 2 linhas; no celular a aba interna "Avisos do WhatsApp" saía cortada à direita (a lista rolava sem nenhum sinal) e as três abas viram colunas iguais com o texto quebrando; o gatilho do Select do shadcn tinha 32 px (abaixo dos 44 de toque e desalinhado da busca) e as opções 28 px: agora 44 px, com o fundo do Input. **Conferido:** hierarquia (título, indicadores, blocos), estados de carregando, vazio (com "Limpar filtros") e erro com "Tentar de novo", status em texto e cor, uma região `status` só por lista, foco no Dialog e retorno ao fechar, valores de configuração em linguagem simples. **Ficou:** na tabela do Histórico, o botão "Linha do tempo" fica centralizado na linha e o texto das outras células no topo; as abas do `/admin` quebram em duas linhas em 360 px (já era assim) |
| Histórico sem índice próprio | As leituras do histórico usam os índices que já existiam (seção 10.2, "O que mudou no PR ao vivo e histórico"). Com milhares de avisos por dia, valeria `notificacoes(criado_em)`; a busca por nome com `translate` não usa índice (varre os atendimentos do período, no máximo 31 dias) |
| Esqueci minha senha | Esqueci minha senha por código no WhatsApp: entra no PR da notificação por WhatsApp. A redefinição pelo admin já existe. |
| Coluna das telas de acesso no desktop | **Resolvido** no PR "agendamento e check-in": duas colunas na largura do painel a partir de 1024 px (seção 14) |
| Auditoria de UX do PR 4: o que ficou para depois | Nota do Impeccable: 25/40 antes do polish (detector sem achados nas 4 telas, em 360 e 1280 px). Ficaram de fora, em ordem de impacto: **"próximo a chegar"** em destaque (a busca está na linha seguinte); **recolher cancelados e não compareceu** em "Mostrar encerrados"; **"Atualizado às HH:MM"** perto das abas (até o SSE); **endereço e "como chegar"** no cartão do cliente; **resumo fixo no rodapé** do agendamento no celular (hoje fica acima do botão, no fim da rolagem); o balcão **começar pela placa** e preencher um cliente de retorno; abas "Em lavagem" e "Prontos" clicáveis só para mostrar "Disponível em breve"; "Salvar" do perfil sem noção de alteração pendente; escassez de vaga ("1 vaga") sem destaque. Depois do polish a nota foi a **29/40**; a reavaliação ainda apontou: "Seu horário" com o mesmo visual de "Lotado" (merece a cor da marca); o resumo sem o carro; no operador, a hora lida duas vezes pelo leitor de tela e linhas repetidas da mesma placa (uma cancelada) com o mesmo peso |
| Auditoria de UX do PR 5 (fila com prioridade): o que ficou para depois | Nota do Impeccable (crítica com os dois subagentes, em /operador com fila, em lavagem e prontos, e /cliente nos estados na fila, lavando e pronto): **27/40** antes do polish e **28/40** depois; detector sem achados nas duas telas e em 7 estados no navegador. Polish feito: Desfazer no Iniciar lavagem, busca que troca de aba sozinha com contadores filtrados, Limpar busca, botão desabilitado com visual esmaecido, "Desfazer" do aviso com 44 px, última etapa do cliente com check, preço sem quebrar, foco no cartão quando a fila esvazia e nome acessível das abas sem palavras grudadas. Resolvido depois, no mesmo PR (decisão do dono do produto): o contador da Agenda conta só quem falta chegar e quem já passou fica em "Já passaram (n)", recolhido (antes o "0" aparecia com 3 cartões); a aba inicial é a Fila quando ninguém falta chegar; "Você é o 3º da fila" virou "Posição na fila: 3º" (o texto assumia o gênero). Ficou, em ordem de impacto: as duas ações principais separadas (**Iniciar** no topo e **Concluir** atrás de uma aba; em 1280 px, Fila e Em lavagem lado a lado); a **busca não trata O e 0** (BETO não acha BET0R12) nem busca por nome; o cartão "Próximo" repete o 1º da Fila; o motivo em azul no cartão parece link; o "·" fica sozinho no começo da linha quando ela quebra; ordem dos dados muda entre as abas (Em lavagem abre pela placa); o cliente **não sabe por que** novos passam na frente (explicar a prioridade) e não tem previsão (PR 6); o "Pronto" do cliente sem destaque nem valor a pagar |
| Auditoria de UX do PR 6 (tempo previsto): o que ficou para depois | Telas: /admin (aba Configurações), /cliente (na fila, lavando, atrasado) e /operador (Fila e Em lavagem). **UI/UX Pro Max**: faixa de 5 a 240 min ligada aos campos por `aria-describedby`, ícone no erro do tempo e minutos ("cerca de") fora da região `aria-live`. **Impeccable** (crítica com os dois subagentes, 360 e 1280 px; detector do CLI sem achados): **28/40** antes e **28/40** na reavaliação depois do primeiro polish; o segundo revisor achou outros pontos, e o P1 dele foi corrigido em seguida. Polish feito: a dica do interruptor diz que vale para o cliente **e** o operador; "cerca de" em blocos de 5 min; ligado, um erro de digitação não desliga o interruptor; pendência de vagas diz a faixa; "previsão de término" para o leitor de tela e sem espaço duplo; lista de tempos e interruptor sem caixa dentro do cartão (detector: `nested-cards`); **trocar de aba não perde o que foi digitado** (`forceMount`) e "Há alterações ainda não salvas."; esvaziar um tempo mostra o erro no blur; cada pendência é um botão que leva ao campo; "Lavando há" em âmbar quando atrasado; "(cerca de …)" sem quebrar sozinho. **Magic**: só referências (unidade "min" dentro do campo; linha rótulo + dica + interruptor). **chrome-devtools** (360 e 1280 px): Lighthouse 100 em acessibilidade e 100 em boas práticas nas três telas (SEO 63: telas logadas bloqueadas para indexação, de propósito); console sem erros; configurações feitas só pelo teclado (ordem: aba → painel → vagas → tempos → interruptor → Salvar); Slow 4G mostra "Carregando…", o esqueleto da tela e "Salvando…"; fluxo completo (2 vagas e tempos 35/70/100 → previsão ligada → 3 check-ins → cliente vê "Pronto por volta de 15:35" → Iniciar lavagem → 1º da fila, e com o tempo correndo 15:35 → 15:25 e 16:40 → 16:30). Resolvido depois, no mesmo PR (decisões do dono do produto): previsão por **simulação das vagas**; **textos unificados** ("Pronto por volta de" no cliente; "Termina ~" com relógio no operador, também no Próximo da fila); **atraso visível de qualquer aba** ("1 passou do tempo" no contador de Em lavagem); **Salvar numa chamada** (`duracoes` no `PATCH /configuracoes`); **"Sair sem salvar?"** ao sair com alteração pendente. **Nota final do Impeccable: 31/40** (crítica completa com os dois subagentes depois dessas mudanças; detector e overlay sem achados nas 3 telas, em 360 e 1280 px). Corrigido logo depois da medição: o selo "1 passou do tempo" estourava a aba Em lavagem e cobria a vizinha (agora quebra para a linha de baixo, dentro da aba); "Continuar editando" devolve o foco ao link usado; o marcador da lista "Para ligar, falta:" alinhado à primeira linha. Lighthouse depois de tudo: 100/100 em acessibilidade e boas práticas nas 3 telas, em 360 e 1280 px. Ficou também: o operador não vê **quanto** passou do tempo ("+30 min"); o cartão Em lavagem põe o "Termina ~" num lugar diferente do da Fila, e o cronômetro do "Lavando há" parece o relógio do "Termina"; "Ordem de chegada" em azul parece link; ritmo do formulário do admin (folga antes do interruptor em 360 px; linha larga e vazia em 1280 px) e "Salvar" ativo sem alteração; na tela do operador a aba pisca de Agenda para Fila ao carregar. Ficou, em ordem de impacto: o **horário não é o protagonista** no cartão do cliente (18 px abaixo da posição em 28 px) nem na fila do operador (coluna tabular no desktop); "Tempo (minutos)" repetido em cada linha mais o sufixo "min"; o "(cerca de …)" fica escondido do leitor de tela (o horário diz o mesmo); salto de layout quando a posição e a previsão chegam; o estado atrasado do cliente não dá próximo passo ("avisamos quando ficar pronto", PR 7/8); abas "Em construção" do /admin quebram 3+1 em 360 px |
| Tamanho do pacote do front | Pacote JavaScript acima de 500 kB: code splitting por tela (React.lazy nas rotas /cliente, /operador e /admin) fica para a 1.1 (a release só leva ajustes finais). |
| Escrita de serviços e configurações | `PATCH /servicos/{id}` só com `duracao_min`; `PATCH /configuracoes` com `vagas`, `prioridade_n`, `previsao_ativa`, `duracoes`, PIX e `whatsapp_avisos`, com histórico. Ainda faltam: criar tipo, preço, ativo e ordem, e as chaves `tolerancia_min`, horário de funcionamento, dias da semana, antecedência e horizonte |
| Preço do relatório é o do agendamento | O faturamento usa o `preco_centavos` copiado na criação do atendimento. Se o admin mudar o preço entre o agendamento e a entrega, o relatório (e a cobrança) seguem o preço antigo; é a regra, e a aba Finanças diz isso em uma linha |
| Relatório soma em Python | Até 31 dias de entregues numa leitura, somados em Python. Com o volume de um lava-jato (dezenas por dia) é leve; com milhares por dia, valeria agregar no SQL |
| Gráfico sem interação por teclado | As barras têm `title` (dica no hover); quem usa teclado ou leitor de tela lê o resumo e a tabela "Ver os valores de cada dia" |
| Identidade visual genérica | Continua (Impeccable, PR 4: "correto, acessível e disciplinado, mas sem autoria"; serviria a uma clínica trocando as palavras). O login ganhou a coluna "o que o app faz" em tela larga. Proposta: a placa como objeto (componente `Placa` com borda e números tabulares, estilo Mercosul) no cartão do cliente e na linha do operador, onde ela é a chave de busca |
| Ajustes menores da auditoria | Subtítulo do login fala só com o cliente; erro de senha repete o checklist; o 409 do cadastro confirma que o e-mail existe (troca consciente pela recuperação "Entrar com este e-mail") |
| Auditoria de UX do tempo real e chatbot | Corrigidos neste PR: o "Iniciar lavagem" que podia pegar outro carro (id esperado), a mensagem retirada que sumia em silêncio, o PIX preso ao Salvar do tempo previsto, o indicador "Ao vivo" mentia com a conexão morta (agora `ping` como evento, 45 s de silêncio ou `offline` → Reconectando…), piscava ao voltar para a aba, e o pagamento ficava no meio da frase do chat (agora painel com valor, recebedor, chave e o cartão de status apontando para ele). Pendentes: (1) nas abas Fila e Em lavagem, a lista reordena em silêncio quando muda por evento (só o "Próximo da fila" é realçado e anunciado); (2) o remetente "Lava-jato" é fixo (usar o nome do estabelecimento); (3) o fallback do copiar mostra `+5581…` e a mensagem mostra `(81) …`; (4) `AoVivo` anuncia "Ao vivo" a cada carga da tela; (5) estado vazio do chat não diz quando as mensagens chegam; (6) interruptor "Mostrar tempo previsto" com 28 px de altura (o rótulo também liga); (7) a tela de "pronto" não fecha a jornada (valor pago, agradecimento) — **resolvido** no PR "entrega e agradecimento" (cartão "Lavagem entregue" com comprovante e agradecimento). Da segunda crítica Impeccable (27/40; a primeira deu 25/40): (8) a mensagem cancelada não diz qual aviso foi desfeito nem o que fazer quando é o "carro pronto" (o texto pedido é genérico); (9) o toast "A fila mudou" (topo) cobre o cartão "Próximo da fila" no celular, e o realce dura só 1,8 s; (10) o valor do PIX aparece até 4 vezes no /cliente (aviso, linha Lavagem, frase do bot e painel); (11) o cartão "Tempo previsto" descreve o efeito com o interruptor desligado e o interruptor fica no fim; (12) o aviso de `{pix}` ausente fala em arquivo de configuração (linguagem de quem programa) e a prévia não mostra o painel Valor/Para/Chave; (13) sem atalhos de teclado no /operador; (14) em 360 px, as abas do /operador e do /admin quebram em duas linhas. Identidade visual segue genérica (shadcn) |
| Auditoria de UX da entrega e do agradecimento | Telas: /operador (aba Prontos e Dialog de entrega) e /cliente depois da entrega. **UI/UX Pro Max** (checklist): valor em destaque OK; escolha obrigatória clara **corrigida** (legenda "Forma de pagamento (obrigatória)"); botões de 44 px OK (Entregar e formas com 56–64 px); confirmação sem atrito OK (um Dialog, Desfazer em vez de pergunta extra); fechamento da jornada do cliente OK; contraste OK (verde do "Pronto há" 6,5:1, rótulo do valor 7,0:1, agradecimento 14,0:1); ordem de foco **corrigida** (no balcão, o formulário sumia com o botão focado: o foco vai para a próxima ação). **Impeccable** (crítica completa com os dois subagentes; detector do CLI: 1 achado, a borda lateral do agradecimento no /cliente, corrigida; overlay sem achados nas 3 vistas, em 360 e 1280 px): **29/40**. Polish feito nos P1/P2: comprovante (serviço, valor e forma) no cartão "Lavagem entregue"; **Abrir no WhatsApp** com o texto pronto no balcão com celular e consentimento; "Mensagem copiada" sem toast (não empurra mais o aviso da entrega com Desfazer); selo **Balcão** no cartão; prontos do mais antigo para o mais novo; "Confirmar entrega · <forma>"; ícones diferentes para Débito e Crédito; bloco do valor na largura da grade. **Magic** (só referência, sem código pago): "payment method selector", "checkout confirmation dialog" e "order completed card" confirmaram o desenho (total em cima, método em cartões com indicador de escolha, confirmação com o resumo, cartão de conclusão com uma próxima ação). **shadcn**: Dialog com título e descrição (o valor está na descrição), Button só com texto e ícones `aria-hidden`, Badge com ícone e texto, Card com título (`h2`), Sonner com ação "Desfazer"; o Dialog de entrega é controlado na lista (exceção registrada na seção 15). **chrome-devtools**: Lighthouse 100 em acessibilidade e 100 em boas práticas em /operador e /cliente (navegação, 360 e 1280 px) e também na aba Prontos e com o Dialog aberto (snapshot, 360 e 1280 px); SEO 63 nas telas logadas por bloqueio de indexação, de propósito; console sem erros depois de corrigir o "Blocked aria-hidden" ao abrir o Dialog; entrega feita só pelo teclado (aba → Tab até o Entregar → Enter → Espaço no PIX → Tab → Enter; Desfazer por Alt+T → Tab → Enter); fluxo com duas abas: Concluir → Entregar com PIX → o agradecimento aparece na hora no chat do cliente → Desfazer → "Esta mensagem foi cancelada pelo lava-jato.". **Ficou**, em ordem de impacto: (1) o agradecimento aparece duas vezes no /cliente (cartão e chat), como foi pedido; o Impeccable sugere deixar o texto longo só no chat; (2) "Pode vir buscar o veículo" continua no chat depois da entrega; (3) o texto de exemplo usa data em formato de registro ("30/11/2026 - 10:20") e emojis fixos (o dono vai trocar o texto); (4) o Dialog do balcão não mostra o celular quando não há consentimento; (5) carro pronto há mais de um dia não tem ação própria (ligar para o cliente); (6) sem atalhos de teclado nem entrega em lote; no celular, a aba Prontos fica a ~520 px do topo; (7) o toast fica no topo, longe do polegar; (8) cada cartão lê o nome do cliente duas vezes no leitor de tela; (9) o PIX do Dialog não mostra a chave/QR para pagar ali; (10) não há pedido de avaliação nem lembrete de volta |
| Confirmação automática do PIX | Exigiria integração com a API Pix de um banco (webhook de pagamento recebido): fora do escopo. O app só mostra a chave e o valor; quem confirma o pagamento é o balcão |
| Modelos do WhatsApp | Precisam ser criados e aprovados na Meta antes do PR 8; a aprovação leva dias |
| Limite de login em memória (P4) | Zera quando a API reinicia e vale por processo; aceitável com 1 processo |
| Hub SSE em memória | Funciona só com 1 processo (`--workers 1` no Dockerfile); escalar exige Redis ou similar. Um reinício da API derruba as conexões: o navegador reconecta em 3 s (`retry`) e recebe o `estado` completo |
| Sessão no SSE conferida a cada 20 s | Uma sessão que vence sozinha (sem logout nem desativação) fica aberta até o próximo ping, no máximo 20 s; as ações do admin e o logout encerram na hora |
| Carro concluído num dia e não entregue sumia da aba Prontos no dia seguinte (`concluidos` era só de hoje) | **Resolvido** no PR "entrega e agradecimento": a lista tem todo concluído ainda não entregue, de qualquer dia, com o selo "Pronto desde ontem" / "Pronto desde 28/11" |
| Mensagens `agendado` e `check_in` | Aceitas pelo CHECK da v5, mas o app não grava: o bot fala só no início e na conclusão. Desde o PR 8, o `PATCH` de `whatsapp_avisos` só aceita `iniciou`, `concluiu` e `entrega` (a leitura ainda tolera os 5 tipos) |
| Render free dorme | Conexões SSE caem e o primeiro acesso leva ~1 min. O não compareceu não depende de tarefa periódica: roda nas leituras (6.4). O README avisa do primeiro acesso lento |
| Ordem do `X-Forwarded-For` no Render | `PROXIES_CONFIAVEIS=2` segue o caminho cliente → Cloudflare → proxy do Render, descrito pela comunidade e não documentado pelo Render. Conferir depois do deploy (seção 17.6); se o Render mudar a cadeia, ajustar só a variável |
| Demonstração aberta | Qualquer pessoa entra como admin e pode mudar PIX, vagas e equipe até o reinício das 03:00; só o que travaria a demo é bloqueado (5.4). Com o reinício, a fila e as finanças voltam ao estado fictício todo dia |
| Agendamento do GitHub Actions | Em repositório público, o GitHub desliga workflows agendados depois de 60 dias sem atividade; o reinício também pode atrasar em horários de pico do Actions |
| Separadores "·" em outras telas | Corrigidos no resumo do agendamento e no /operador (`ItensComPonto`). Ainda usam texto corrido: o cartão do cliente (`Cliente.tsx`, lavagem, carro e "entregue") e a página pública de acompanhamento |
| Driver do Turso síncrono e sem timeout | **Resolvido** com a troca pelo PostgreSQL: psycopg 3 com timeout de conexão e de espera no pool (503 em vez de thread presa) |
| Escritas serializadas pelo advisory lock | Uma trava global (`transacao_imediata`) para tudo que confere antes de gravar: simples e correto no volume de um lava-jato; com muito volume, valeria uma trava por dia/horário |
| Suíte do backend mais lenta no Windows | Contra o Postgres do Docker Desktop, a suíte leva ~4 min 45 s (cada conexão nova custa ~20 ms); o grosso do tempo continua no scrypt das senhas |
| TypeScript 6.0 | Fixado até o typescript-eslint suportar o 7 |
| `cliente_novo` no balcão por placa | Um cliente que troca de carro conta como novo; aceito pela regra |
| Tempo previsto é uma estimativa | A simulação das vagas (seção 8) não sabe de quem ainda vai chegar e passar na frente pela prioridade, nem do tempo entre um carro e outro. A tela promete "por volta de" e arredonda para cima |
