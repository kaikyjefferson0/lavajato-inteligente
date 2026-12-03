# lavajato inteligente

[![CI](https://github.com/kaikyjefferson0/lavajato-inteligente/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/kaikyjefferson0/lavajato-inteligente/actions/workflows/ci.yml)
[![Versão 1.1.0](https://img.shields.io/badge/vers%C3%A3o-1.1.0-blue)](CHANGELOG.md)

**[▶ Demonstração ao vivo: lavajato-inteligente.onrender.com](https://lavajato-inteligente.onrender.com)**

Agendamento e fila do dia para lava-jato: o cliente marca pelo celular e acompanha o carro ao vivo, o
operador sabe quem é o próximo e o dono vê o faturamento, sem planilha nem caderno.

![Tela do operador: próximo da fila e a ordem, com clientes novos e de retorno e a previsão de término](docs/prints/operador-fila.png)

## Demonstração

A versão 1.1.0 está no ar em **[lavajato-inteligente.onrender.com](https://lavajato-inteligente.onrender.com)**,
como ambiente de demonstração:

- Os acessos dos três perfis (**administrador**, **operador** e **cliente**) aparecem na própria tela de login, com
  um botão para entrar em cada um.
- Os dados são fictícios e reiniciam todo dia de madrugada: uma fila com seis carros e as duas vagas livres para
  testar o "Iniciar lavagem", e quatro semanas de histórico na aba Finanças.
- A conta de cliente é um cliente antigo, sem pedido em aberto: ela abre com a última lavagem entregue e o botão
  "Agendar nova lavagem". Como é uma conta só para todos, quem agendar deixa o pedido para os próximos visitantes até
  o reinício. Para testar do zero, crie sua conta na aba **Criar conta**.
- Para a demonstração continuar aberta a todos, ficam desligados só: redefinir a senha de outra pessoa, desativar
  contas e trocar a senha das contas públicas.

> O site roda no plano gratuito do Render, que dorme depois de 15 minutos sem acesso: o **primeiro acesso pode
> levar cerca de 1 minuto**. Depois disso, a navegação é normal.

Dica: agende como cliente numa janela e acompanhe pelo operador em outra (ou no celular): dê o "Chegou" e veja a
fila mudar ao vivo.

## Funcionalidades

### Cliente

- Cria a conta, escolhe o tipo de lavagem, o dia e um horário com vaga; remarca ou cancela enquanto está agendado.
- Acompanha o carro ao vivo: posição na fila, "pronto por volta de", e o chat do lava-jato com a chave PIX
  e o valor para adiantar o pagamento.
- Pode pedir avisos pelo WhatsApp (só com autorização explícita).

| Agendamento | Acompanhamento |
|---|---|
| <img src="docs/prints/cliente-agendamento.png" alt="Agendamento no celular: tipo de lavagem, dia, horários com vagas e resumo" width="300"> | <img src="docs/prints/cliente-acompanhamento.png" alt="Acompanhamento no celular: carro em lavagem, previsão, PIX e chat" width="300"> |

### Página pública de acompanhamento

Cada atendimento ganha um link `/acompanhar/{token}`, enviado no aviso do WhatsApp. Funciona sem login,
inclusive para o cliente de balcão, e mostra só o primeiro nome, o carro e o andamento.

<img src="docs/prints/acompanhar-publico.png" alt="Página pública de acompanhamento no celular, com a linha do tempo do atendimento" width="300">

### Operador

- Faz o check-in de quem agendou e cadastra o cliente de balcão.
- Vê a agenda do dia, a fila na ordem certa (com o motivo de cada posição), os carros em lavagem e os prontos.
- "Iniciar lavagem" sempre chama o primeiro da ordem, respeitando as vagas; concluir, entregar com a forma de
  pagamento e desfazer o último passo.
- Em modo console, cada card mostra o status do aviso do WhatsApp e o botão **Enviar pelo WhatsApp** (`wa.me`
  com o texto e o link prontos).

![Carros em lavagem com previsão de término e o aviso do WhatsApp em modo teste](docs/prints/operador-em-lavagem-whatsapp.png)

### Admin (dono)

- Tudo o que o operador faz.
- **Finanças:** faturamento, atendimentos e ticket médio por período (até 31 dias), gráfico por dia, divisão
  por tipo de lavagem, forma de pagamento e operador, e os tempos de espera, lavagem e permanência.
- **Configurações:** vagas e tempo de cada lavagem (previsão), prioridade da fila, chave PIX e quais avisos do
  WhatsApp são enviados.

![Aba Finanças com os últimos 30 dias](docs/prints/admin-financas.png)

<details>
<summary>Configurações: tempo previsto, prioridade da fila e avisos do WhatsApp</summary>

![Configurações do admin (o cartão do PIX foi omitido do print)](docs/prints/admin-configuracoes.png)

</details>

<details>
<summary>Tela de login</summary>

![Tela de login com as abas Entrar e Criar conta](docs/prints/login.png)

</details>

## Stack

| Parte | Tecnologias |
|---|---|
| Front | React 19, TypeScript (strict), Vite, Tailwind CSS v4, shadcn/ui (Radix), React Router, TanStack Query |
| Back | Python 3.14, FastAPI, Uvicorn, Pydantic, uv |
| Banco | PostgreSQL 18 (psycopg 3 com pool): docker compose no desenvolvimento, Neon em produção, com migrações versionadas próprias |
| Tempo real | Server-Sent Events (SSE) |
| Avisos | WhatsApp Cloud API (oficial da Meta), com modo console |
| Qualidade | pytest, ruff, ESLint, Vitest, Testing Library |
| Entrega | Docker multi-stage, docker-compose, GitHub Actions; publicado no Render (Blueprint) com o banco no Neon |

A API fica em `/api/v1`, com documentação interativa em `/docs`. Em produção é um serviço só: o FastAPI
entrega a API e o React compilado na mesma origem.

## Arquitetura

```mermaid
flowchart LR
    subgraph Navegador
        SPA["React SPA<br/>cliente, operador e admin"]
        PUB["Página pública<br/>/acompanhar/token"]
    end

    subgraph API["FastAPI (1 processo)"]
        REST["REST /api/v1"]
        HUB["Hub SSE em memória"]
        OUT["Outbox de notificações"]
        DESP["Despachante<br/>com novas tentativas"]
        WH["Webhook de status<br/>assinatura conferida"]
    end

    DB[("PostgreSQL<br/>Neon em produção")]
    WA["WhatsApp Cloud API"]
    LOG["Modo console<br/>log + botão wa.me"]

    SPA -- "HTTPS + cookie de sessão" --> REST
    PUB -- "token público" --> REST
    HUB -- "SSE" --> SPA
    HUB -- "SSE" --> PUB
    REST --> DB
    REST -- "mesma transação" --> OUT
    OUT --> DB
    REST -- "depois do commit" --> HUB
    OUT --> DESP
    DESP -- "WHATSAPP_ATIVO=true" --> WA
    DESP -- "padrão" --> LOG
    WA -- "status entregue/lido" --> WH
    WH --> DB
```

O documento completo (modelo de dados, rotas × papéis, regras da fila, telas) está em
[`docs/ARQUITETURA.md`](docs/ARQUITETURA.md).

## Decisões técnicas

- **Tempo real com SSE**, não WebSocket: o fluxo é do servidor para a tela, passa por proxies comuns e o navegador
  reconecta sozinho. O hub fica em memória, por isso a API roda com 1 processo.
- **Outbox de notificações:** o aviso é gravado na mesma transação da mudança de status e enviado depois do commit,
  com até 3 novas tentativas (2 s, 10 s e 30 s) em erros temporários. O webhook da Meta só é aceito com a assinatura
  `X-Hub-Signature-256` conferida.
- **Modo console do WhatsApp por padrão:** o envio real exige a verificação empresarial da Meta (sem ela, até a
  conta de teste pode ser bloqueada). Sem a verificação, os avisos vão para o log e o operador envia cada um pelo
  `wa.me`.
- **Token público de acompanhamento:** 16 bytes aleatórios, expira 24 h depois da entrega, mostra só o necessário e
  tem limite por IP (60 requisições por minuto, 20 tokens errados em 10 min) contra varredura.
- **Faturamento pelo preço gravado no atendimento:** mudar o preço de um tipo de lavagem não reescreve o passado.
- **Dias no fuso America/Recife:** tudo é gravado em UTC e convertido só para exibir e para decidir o que é "hoje"
  e a que dia pertence uma entrega.
- **Mediana nos tempos:** um carro esquecido até o dia seguinte não distorce o "tempo típico"; a média aparece ao lado.
- **Gráfico em SVG feito à mão:** sem biblioteca de gráficos no bundle, com resumo em texto e tabela para leitor
  de tela.
- **Fila com prioridade configurável:** quem vem pela primeira vez passa na frente, mas a cada N novos (N de 1 a 10,
  escolhido pelo dono) a vez é de um cliente antigo, para ninguém esperar para sempre. A regra é uma função pura,
  testada sem banco nem relógio.

## Como rodar

### Com Docker (recomendado)

Pré-requisito: Docker Desktop.

```bash
copy .env.example .env      # no Linux/macOS: cp .env.example .env
docker compose up --build
```

O compose sobe três serviços: o PostgreSQL 18 (`db`, com o mesmo locale do Neon), a API e o front. A API só
sobe depois do banco responder e aplica as migrações na subida.

| Endereço | O quê |
|---|---|
| http://localhost:5173 | Front (Vite, com recarga automática) |
| http://localhost:8000/docs | Documentação da API |
| http://localhost:8000/api/v1/health | Saúde da API |

Para parar: `Ctrl+C` e `docker compose down`. A imagem de produção (um contêiner com o React e a API na
mesma porta):

```bash
docker build -t lavajato-inteligente .
docker run --rm -p 8000:8000 -e URL_SITE=https://seu-site.exemplo -e DATABASE_URL="postgresql://...?sslmode=require" lavajato-inteligente
```

A imagem roda com `AMBIENTE=producao`: a API só sobe com `sslmode=require` na `DATABASE_URL` e uma `URL_SITE`
`https://` que não seja `localhost` (para testar a imagem na sua máquina, passe também `-e AMBIENTE=desenvolvimento`).

### Publicação (Render + Neon)

A demonstração é essa mesma imagem, descrita no [`render.yaml`](render.yaml) (Blueprint: plano gratuito, região
Virginia, junto do Neon). Cada merge na `main` publica sozinho, só depois dos checks do CI verdes. Os segredos
(`DATABASE_URL` e `SENHA_DEMO_PUBLICA`) ficam no painel do Render e nos secrets do GitHub, nunca no repositório.
Passo a passo e a conferência depois do deploy: seções 17.5 e 17.6 do [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md).

### Sem Docker

Pré-requisitos: [uv](https://docs.astral.sh/uv/), Node.js 24 e um PostgreSQL 18. O mais simples é subir só
o banco do compose (`docker compose up -d db`); a API usa `DATABASE_URL` (padrão
`postgresql://lavajato:lavajato@127.0.0.1:5432/lavajato`).

```bash
# terminal 1: a API
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000

# terminal 2: o front
cd frontend
npm install
npm run dev
```

Abra http://localhost:5173. O Vite encaminha `/api` para a API, então o navegador vê uma origem só.

> **Windows:** se o Controle de Aplicativos do Windows bloquear os executáveis criados pelo uv, rode pelo Python:
> `uv run python -m uvicorn app.main:app --reload --port 8000` e `uv run python -m pytest`.

### Variáveis de ambiente

Todas estão comentadas no [`.env.example`](.env.example). As principais:

| Variável | Para quê |
|---|---|
| `ADMIN_EMAIL`, `ADMIN_SENHA` | Cria o admin na primeira subida (só se ainda não houver nenhum) |
| `DATABASE_URL` | PostgreSQL; padrão o do docker compose. Em produção, a URL do Neon com `sslmode=require` |
| `DATABASE_URL_TESTE` | Servidor PostgreSQL **local** onde o pytest cria o banco de cada execução |
| `BANCO_POOL_MIN`, `BANCO_POOL_MAX` | Tamanho do pool de conexões; padrão 1 e 5 |
| `TIMEZONE` | Fuso do "hoje" e das datas na tela; padrão `America/Recife` |
| `WHATSAPP_ATIVO` | `false` (padrão) = modo console; `true` exige as credenciais da Meta (veja [`docs/WHATSAPP.md`](docs/WHATSAPP.md)) |
| `URL_SITE` | Endereço usado nos links de acompanhamento; vazio no Render, vale o endereço do serviço. Em produção, só `https://` |
| `PROXIES_CONFIAVEIS` | Quantos proxies acrescentam ao `X-Forwarded-For` (Render: 2). Define o IP usado nos limites de login e de acompanhamento |
| `DEMO`, `SENHA_DEMO_PUBLICA` | Modo demonstração: o login mostra as contas públicas e a senha; os dados reiniciam todo dia |

### Dados de demonstração

Para ver as telas cheias sem cadastrar nada, crie um banco **novo** com dados fictícios:

```bash
cd backend
uv run python scripts/seed_demo.py lavajato_demo
```

O script cria o banco `lavajato_demo` no mesmo servidor de `DATABASE_URL` (com o banco do compose no ar). Depois
suba a API com `DATABASE_URL` apontando para ele, trocando só o nome do banco no fim da URL. O script cria cerca de 4 semanas
de entregas, o dia de hoje em andamento (fila, carros em lavagem, um pronto e um agendado) e estas contas, todas
com a senha `demo1234`:

| Conta | Papel |
|---|---|
| `dono@exemplo.com` | Admin |
| `carlos@exemplo.com`, `aline@exemplo.com` | Operadores |
| `marina.albuquerque@exemplo.com` | Cliente com o carro em lavagem |
| `rafael.lins@exemplo.com` | Cliente sem pedido ativo (tela de agendamento) |

> Essas contas existem **só** no banco local criado pelo `seed_demo.py`, nunca em um ambiente publicado. Os dados
> são inventados (e-mails `@exemplo.com`, celulares `(81) 90000-00xx`) e sempre os mesmos (`random.Random(42)`).
> O script se recusa a rodar (sem criar nada) se o banco já existir, com `AMBIENTE=producao`, se `DATABASE_URL`
> não for um servidor local (nunca o Neon) ou com `WHATSAPP_ATIVO=true` (os celulares fictícios podem ser de
> alguém e o seed não pode disparar envios). Se falhar no meio, apaga o banco que criou. Nada do app chama o
> script.

## Testes e qualidade

| Parte | O que roda | Comando |
|---|---|---|
| Backend | 735 testes (pytest) contra um PostgreSQL real, lint e formatação (ruff) | `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` |
| Frontend | 275 testes (Vitest + Testing Library), ESLint, TypeScript e build | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` |

Os testes do backend precisam de um PostgreSQL local (o do compose: `docker compose up -d db`). Cada execução
cria um banco próprio (`lavajato_teste_...`), limpa as tabelas entre os testes e apaga o banco no fim; o conftest
recusa servidores que não sejam locais.

O workflow **CI** do GitHub Actions roda três jobs em cada PR e em cada push para `main` e `develop`: backend
(ruff + pytest com um PostgreSQL 18 de serviço), frontend (lint, typecheck, testes e build) e o build da imagem
Docker. Um segundo workflow, **Reiniciar demonstração**, recria os dados do site publicado todo dia de madrugada (e
sob demanda, em Actions > Run workflow). Antes de abrir um PR com mudança no front, `npm run ci:linux` (na pasta
`frontend`) repete a verificação do front no mesmo Linux do CI, via Docker.

## Fluxo de trabalho

- **Git Flow:** `feature/*` sai de `develop` e volta por PR; `develop` vai para `main` por uma `release/*`.
- **Conventional Commits** em português (`feat:`, `fix:`, `docs:`, `test:`, `chore:`, `ci:`).
- **PR revisado com CI verde** antes do merge; a documentação muda no mesmo PR que a regra.

Detalhes em [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Próximos passos

- Dividir o bundle do front por rota (code splitting), na 1.1.
- Envio real pelo WhatsApp, depois da verificação empresarial na Meta e da aprovação dos templates.
- Abas **Ao vivo** e **Histórico** do admin e a gestão da equipe e dos tipos de lavagem pela tela.

## Documentação

- [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md): fonte da verdade (decisões, modelo de dados, rotas × papéis, telas)
- [`docs/WHATSAPP.md`](docs/WHATSAPP.md): avisos por WhatsApp, modo console e como ativar o envio real
- [`CONTRIBUTING.md`](CONTRIBUTING.md): Git Flow, commits e checklist do PR
- [`CHANGELOG.md`](CHANGELOG.md): o que mudou em cada versão (atual: 1.1.0)
- [`docs/PLANO-REFERENCIA.md`](docs/PLANO-REFERENCIA.md): plano do projeto antigo (só referência)

## Autor

**Kaiky Jefferson Fernandes Lima**
[linkedin.com/in/kaikyjefferson](https://www.linkedin.com/in/kaikyjefferson) ·
[github.com/kaikyjefferson0](https://github.com/kaikyjefferson0)
